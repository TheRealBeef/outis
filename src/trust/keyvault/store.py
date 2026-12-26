"""Vault, owner's stored secrets.

Per-owner Fernet store, HKDF key. Agent sees names only; every use checked
at gate and execution against exact approval; used values masked in chat.
"""
from __future__ import annotations

import base64
import contextlib
import contextvars
import hashlib
import json
import logging
import os
import re
import secrets as _random
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple
from src.settings.read import setting, setting_bool

logger = logging.getLogger(__name__)

TOOL_SCOPES = ("shell", "http", "ssh", "mcp")
PROCESS_SCOPES = frozenset({"shell", "ssh"})
HTTP_TOOLS = frozenset({"web_fetch", "api_call"})
OWNER_SCRUB_TOOLS = frozenset({"bash", "python", "read_file", "grep"})
OWNER_SCRUB_MIN_CHARS = 8
OWN_PROCESS_SOURCES = frozenset({"bash", "python"})
NETWORK_PROCESS_SUFFIX = ":network"
_VAULT_ROUTE_RE = re.compile(r"(?i)api/+keyvault")
MAX_USED_IN = 200
MAX_PREVIOUS_VALUES = 200
_HEADER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]{0,31}$")
_FORBIDDEN_HEADERS = frozenset({"host", "content-length", "transfer-encoding", "connection", "upgrade",
                                "te", "trailer", "keep-alive", "proxy-authorization", "proxy-connection"})
FLAGS = ("use_without_asking", "agent_may_read")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_HOST_RE = re.compile(r"^(\*\.)?[A-Za-z0-9.-]{1,253}(:\d{1,5})?$")
MAX_DESCRIPTION_CHARS = 300
MAX_HOSTS = 20
MAX_USERNAME_CHARS = 256
MAX_URL_CHARS = 2048
KIND_FIELDS = {"login": ("username", "password"), "key": (), "ssh": ("passphrase",)}
KIND_TOOLS = {"login": ["shell", "http"], "key": ["shell"], "ssh": ["ssh"]}
_LOCK = threading.RLock()
_REVEALS: Dict[str, Tuple[str, str, float]] = {}
_USED_REVEALS: Dict[str, Tuple[str, float]] = {}
REVEAL_USED = "This reveal card was already used; open Keys to see the value again."
USED_REVEAL_KEEP_S = 86400


class VaultError(ValueError):
    """Request Keys refuses (message user/model facing)."""


def _c():
    from src import constants
    return constants


def _owner(owner: Any) -> str:
    """Store owner key. Sole account = local user."""
    from core.owner_identity import DEFAULT_LOCAL_OWNER
    key = str(owner or "").strip().casefold()
    if key == DEFAULT_LOCAL_OWNER.casefold():
        key = ""
    sole = sole_account()
    if sole and key in ("", sole):
        _adopt_local_store(sole)
        return sole
    return key


_ADOPTED: set = set()


def accounts() -> Tuple[str, ...]:
    """Account names (lower-case, sorted) from the auth file."""
    from core.owner_identity import account_names
    return tuple(sorted({n.strip().lower() for n in account_names()}))


def sole_account() -> Optional[str]:
    """Only account, else None."""
    names = accounts()
    return names[0] if len(names) == 1 else None


def _adopt_local_store(sole: str) -> None:
    """Move sign-in-off store into ``sole``'s once."""
    once = (_c().KEYVAULT_DIR, sole)
    if once in _ADOPTED:
        return
    with _LOCK:
        if once in _ADOPTED:
            return
        _ADOPTED.add(once)
        if not os.path.exists(_store_path("")):
            return
        try:
            _rename_store("", sole)
        except VaultError as exc:
            logger.warning("Vault: the sign-in-off store was not moved to %s: %s", sole, exc)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ── key and store files ───────────────────────────────────────────────────

def _master_key() -> bytes:
    """Store key (32 random bytes, base64, 0600 file), made once."""
    path = _c().KEYVAULT_KEY_FILE
    try:
        with open(path, "rb") as fh:
            raw = base64.urlsafe_b64decode(fh.read().strip())
        if len(raw) == 32:
            return raw
        raise VaultError("The key vault key file is damaged.")
    except FileNotFoundError:
        pass
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    raw = _random.token_bytes(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except FileExistsError:
        return _master_key()
    with os.fdopen(fd, "wb") as fh:
        fh.write(base64.urlsafe_b64encode(raw))
    return raw


def file_permission_warnings() -> List[str]:
    """Key file / store folder / store files open to group or others (startup check)."""
    import stat
    out = []
    paths = [(_c().KEYVAULT_KEY_FILE, 0o077), (_c().KEYVAULT_DIR, 0o077)]
    try:
        paths += [(os.path.join(_c().KEYVAULT_DIR, n), 0o077) for n in os.listdir(_c().KEYVAULT_DIR)]
    except OSError:
        pass
    for path, bad in paths:
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode):
            out.append(f"{path} is a symlink; Keys expects a plain file.")
        elif st.st_mode & bad:
            out.append(f"{path} is readable by others (mode {stat.S_IMODE(st.st_mode):o}); "
                       f"run chmod {'700' if stat.S_ISDIR(st.st_mode) else '600'} on it.")
    return out


def _fernet(owner: str):
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
               info=b"outis-keyvault:v1:" + owner.encode("utf-8")).derive(_master_key())
    return Fernet(base64.urlsafe_b64encode(key))


def _store_path(owner: str) -> str:
    digest = hashlib.sha256(("outis-keyvault:" + owner).encode("utf-8")).hexdigest()[:32]
    return os.path.join(_c().KEYVAULT_DIR, digest + ".json")


def _empty(owner: str) -> Dict[str, Any]:
    return {"version": 1, "owner": owner, "entries": {}, "trash": [], "audit": [], "previous": [],
            "proposals": [], "checked": [], "unchecked": [], "decided": {}}


def _load(owner: str) -> Dict[str, Any]:
    try:
        with open(_store_path(owner), encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return _empty(owner)
    except (OSError, ValueError) as exc:
        raise VaultError(f"The key vault store could not be read ({type(exc).__name__}).")
    if not isinstance(data, dict) or data.get("owner", owner) != owner:
        raise VaultError("The key vault store belongs to someone else.")
    for key, default in (("entries", {}), ("trash", []), ("audit", []), ("previous", []),
                         ("proposals", []), ("checked", []), ("unchecked", []), ("decided", {})):
        if not isinstance(data.get(key), type(default)):
            data[key] = default
    return data


def _save(owner: str, data: Dict[str, Any]) -> None:
    from core.atomic_io import atomic_write_json
    folder = _c().KEYVAULT_DIR
    os.makedirs(folder, mode=0o700, exist_ok=True)
    cutoff = time.time() - _c().KEYVAULT_TRASH_DAYS * 86400
    data["trash"] = [t for t in data.get("trash", []) if float(t.get("deleted_ts") or 0) >= cutoff]
    data["audit"] = data.get("audit", [])[-_c().KEYVAULT_AUDIT_KEEP:]
    data["previous"] = data.get("previous", [])[-MAX_PREVIOUS_VALUES:]
    data["proposals"] = data.get("proposals", [])[-_c().KEYVAULT_MAX_PROPOSALS:]
    data["checked"] = data.get("checked", [])[-_c().KEYVAULT_GUARD_CHECKED_KEEP:]
    data["unchecked"] = data.get("unchecked", [])[-200:]
    decided = data.get("decided") or {}
    if len(decided) > MAX_DECIDED:
        data["decided"] = dict(sorted(decided.items(), key=lambda kv: str(kv[1].get("at") or ""))[-MAX_DECIDED:])
    atomic_write_json(_store_path(owner), data, mode=0o600)


def _audit(data: Dict[str, Any], action: str, entry: str, **detail: Any) -> None:
    line = {"at": _now(), "action": action, "entry": entry}
    line.update({k: v for k, v in detail.items() if v not in (None, "", [], {})})
    data.setdefault("audit", []).append(line)


def _encrypt(owner: str, value: str) -> str:
    return _fernet(owner).encrypt(value.encode("utf-8")).decode("ascii")


def _decrypt(owner: str, token: str) -> str:
    from cryptography.fernet import InvalidToken
    try:
        return _fernet(owner).decrypt(str(token or "").encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        raise VaultError("This entry cannot be decrypted here (made with another Vault key); "
                         "rotate it with the value.")


# ── validation ────────────────────────────────────────────────────────────

def check_name(name: Any) -> str:
    name = str(name or "").strip()
    if not _NAME_RE.match(name):
        raise VaultError("Entry names are 1-64 letters, digits, '.', '_' or '-' (starting with a letter or digit).")
    return name


def _check_value(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise VaultError("The value is empty.")
    if "\0" in value:
        raise VaultError("The value contains a NUL byte.")
    if len(value) > _c().KEYVAULT_MAX_VALUE_CHARS:
        raise VaultError(f"The value is longer than {_c().KEYVAULT_MAX_VALUE_CHARS} characters.")
    return value


def _check_tools(tools: Any) -> List[str]:
    if tools is None:
        return ["shell"]
    if isinstance(tools, str):
        tools = [t.strip() for t in tools.split(",") if t.strip()]
    out = []
    for t in tools or ():
        t = str(t).strip().lower()
        if t not in TOOL_SCOPES:
            raise VaultError(f"Unknown tool scope '{t}' (use {', '.join(TOOL_SCOPES)}).")
        if t not in out:
            out.append(t)
    if not out:
        raise VaultError("Pick at least one tool scope.")
    return out


def _check_hosts(hosts: Any) -> List[str]:
    if hosts is None:
        return []
    if isinstance(hosts, str):
        hosts = [h.strip() for h in re.split(r"[,\s]+", hosts) if h.strip()]
    out = []
    for h in hosts or ():
        h = str(h).strip().lower()
        if not _HOST_RE.match(h) or ".." in h:
            raise VaultError(f"'{h}' is not a host name (example: api.github.com or *.example.com).")
        if h not in out:
            out.append(h)
    if len(out) > MAX_HOSTS:
        raise VaultError(f"At most {MAX_HOSTS} hosts.")
    return out


def kind_of(entry: Any) -> str:
    """Entry kind; stored entries without one are Key / token."""
    kind = (entry or {}).get("kind") if isinstance(entry, dict) else None
    return kind if kind in KIND_FIELDS else "key"


def _check_kind(kind: Any) -> str:
    kind = str(kind or "key").strip().lower()
    if kind not in KIND_FIELDS:
        raise VaultError(f"Unknown kind '{kind}' (use {', '.join(KIND_FIELDS)}).")
    return kind


def _check_username(value: Any) -> str:
    text = str(value or "").strip()
    if any(c in text for c in "\n\r\0"):
        raise VaultError("The username is one line.")
    if len(text) > MAX_USERNAME_CHARS:
        raise VaultError(f"The username is longer than {MAX_USERNAME_CHARS} characters.")
    return text


def _check_url(value: Any) -> str:
    text = str(value or "").strip()
    if any(c in text for c in "\n\r\0 ") or len(text) > MAX_URL_CHARS:
        raise VaultError("The URL is one line without spaces.")
    return text


def _url_host(url: str) -> str:
    from urllib.parse import urlsplit
    try:
        return (urlsplit(url if "://" in url else "https://" + url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def _public(entry: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: entry.get(k) for k in ("name", "description", "tools", "hosts", "use_without_asking",
                                     "agent_may_read", "created_at", "rotated_at", "last_used_at")}
    out["kind"] = kind_of(entry)
    if out["kind"] == "login":
        out["username"] = entry.get("username") or ""
        out["url"] = entry.get("url") or ""
    if out["kind"] == "ssh":
        out["has_passphrase"] = bool(entry.get("passphrase"))
    return out


def _ref_entry(entries: Dict[str, Any], ref: Any) -> Tuple[Optional[Dict[str, Any]], str]:
    """(entry, field) for ``name`` or ``name.<field>``; exact name wins."""
    ref = str(ref or "").strip()
    entry = entries.get(ref)
    if isinstance(entry, dict):
        return entry, ""
    base, dot, field = ref.rpartition(".")
    if dot:
        entry = entries.get(base)
        if isinstance(entry, dict) and field in KIND_FIELDS[kind_of(entry)]:
            return entry, field
    return None, ""


def _view(entry: Dict[str, Any], field: str) -> Dict[str, Any]:
    """Entry plus the field a use binds (``_field``)."""
    out = dict(entry)
    out["_field"] = field
    return out


def _label(entry: Dict[str, Any]) -> str:
    field = entry.get("_field") or ""
    return f"{entry['name']}.{field}" if field else entry["name"]


def _field_value(owner: str, entry: Dict[str, Any], field: str) -> str:
    """Plain value of ``field`` ('' / password = main value)."""
    if field == "username":
        value = str(entry.get("username") or "")
        if not value:
            raise VaultError(f"Keys entry '{entry['name']}' has no username.")
        return value
    if field == "passphrase":
        if not entry.get("passphrase"):
            raise VaultError(f"Keys entry '{entry['name']}' has no passphrase.")
        return _decrypt(owner, entry["passphrase"])
    return _decrypt(owner, entry.get("value"))


def _secret_items(owner: str, entry: Dict[str, Any]) -> List[Tuple[str, str]]:
    """(label, value) of every secret field (masking); undecryptable skipped."""
    out = []
    for key, label in (("value", entry.get("name") or "secret"),
                       ("passphrase", f"{entry.get('name') or 'secret'}.passphrase")):
        if entry.get(key):
            try:
                out.append((label, _decrypt(owner, entry[key])))
            except VaultError:
                pass
    return out


def _entry(data: Dict[str, Any], name: str) -> Dict[str, Any]:
    entry = data["entries"].get(name)
    if not isinstance(entry, dict):
        raise VaultError(f"No Keys entry named '{name}'.")
    return entry


# ── owner operations (routes, the Vault window) ───────────────────────────

def list_entries(owner: Any) -> List[Dict[str, Any]]:
    owner = _owner(owner)
    with _LOCK:
        data = _load(owner)
    return [_public(e) for _, e in sorted(data["entries"].items())]


def get_entry(owner: Any, name: Any) -> Dict[str, Any]:
    owner, name = _owner(owner), check_name(name)
    with _LOCK:
        return _public(_entry(_load(owner), name))


def create_entry(owner: Any, name: Any, value: Any, *, description: Any = "", tools: Any = None,
                 hosts: Any = None, use_without_asking: bool = False, agent_may_read: bool = False,
                 by: str = "user", kind: Any = "key", username: Any = "", url: Any = "",
                 passphrase: Any = "") -> Dict[str, Any]:
    owner, name, value = _owner(owner), check_name(name), _check_value(value)
    kind = _check_kind(kind)
    entry = {"name": name, "kind": kind, "description": str(description or "").strip()[:MAX_DESCRIPTION_CHARS],
             "tools": _check_tools(KIND_TOOLS[kind] if tools in (None, "", []) else tools),
             "hosts": _check_hosts(hosts),
             "use_without_asking": bool(use_without_asking), "agent_may_read": bool(agent_may_read),
             "created_at": _now(), "rotated_at": None, "last_used_at": None}
    if kind == "login":
        entry["username"] = _check_username(username)
        if not entry["username"]:
            raise VaultError("A login needs a username.")
        if "\n" in value.strip("\n") or "\r" in value:
            raise VaultError("A password is one line.")
        entry["url"] = _check_url(url)
        host = _url_host(entry["url"]) if entry["url"] else ""
        if host and not entry["hosts"] and _HOST_RE.match(host):
            entry["hosts"] = [host]
    passphrase = str(passphrase or "")
    if passphrase and kind != "ssh":
        raise VaultError("Only an SSH key takes a passphrase.")
    with _LOCK:
        data = _load(owner)
        if name in data["entries"]:
            raise VaultError(f"An entry named '{name}' already exists; rotate it to change the value.")
        if len(data["entries"]) >= _c().KEYVAULT_MAX_ENTRIES:
            raise VaultError(f"The key vault holds at most {_c().KEYVAULT_MAX_ENTRIES} entries.")
        entry["value"] = _encrypt(owner, value)
        if passphrase:
            entry["passphrase"] = _encrypt(owner, _check_value(passphrase))
        data["entries"][name] = entry
        _audit(data, "auto_store" if str(by).startswith("auto") else "create", name, by=by)
        _save(owner, data)
    return _public(entry)


def rotate_entry(owner: Any, name: Any, value: Any = None, *, by: str = "user",
                 passphrase: Any = None) -> Dict[str, Any]:
    """New value and / or passphrase (``passphrase=''`` drops it)."""
    owner, name = _owner(owner), check_name(name)
    if value is None and passphrase is None:
        raise VaultError("The value is empty.")
    value = None if value is None else _check_value(value)
    with _LOCK:
        data = _load(owner)
        entry = _entry(data, name)
        if passphrase is not None and kind_of(entry) != "ssh":
            raise VaultError("Only an SSH key takes a passphrase.")
        if value is not None and kind_of(entry) == "login" and ("\n" in value.strip("\n") or "\r" in value):
            raise VaultError("A password is one line.")
        if entry.get("used_in"):
            for key in ("value", "passphrase"):
                if entry.get(key) and (key == "value" and value is not None
                                       or key == "passphrase" and passphrase is not None):
                    data["previous"].append({"entry": name if key == "value" else f"{name}.passphrase",
                                             "value": entry[key], "used_in": list(entry["used_in"]),
                                             "until": _now()})
            entry["used_in"] = []
        if value is not None:
            entry["value"] = _encrypt(owner, value)
        if passphrase is not None:
            if passphrase:
                entry["passphrase"] = _encrypt(owner, _check_value(passphrase))
            else:
                entry.pop("passphrase", None)
        entry["rotated_at"] = _now()
        _audit(data, "rotate", name, by=by)
        _save(owner, data)
    return _public(entry)


def _widens(entry: Dict[str, Any], fields: Dict[str, Any]) -> bool:
    """More tools, more / any hosts, or a switch turned on."""
    if fields.get("tools") is not None and set(_check_tools(fields["tools"])) - set(entry.get("tools") or ()):
        return True
    if fields.get("hosts") is not None:
        old, new = list(entry.get("hosts") or ()), _check_hosts(fields["hosts"])
        if (old and not new) or any(not host_allowed(*_split_host(h), old) for h in new if old):
            return True
    return any(fields.get(f) and not entry.get(f) for f in FLAGS)


def _split_host(rule: str) -> Tuple[str, Optional[str]]:
    host, _, port = rule.lstrip("*.").partition(":")
    return (("x." + host) if rule.startswith("*.") else host), (port or None)


def update_entry(owner: Any, name: Any, *, by: str = "user", allow_widen: bool = True,
                 **fields: Any) -> Dict[str, Any]:
    """Change description, scope or flags; value via ``rotate_entry``. ``allow_widen=False`` refuses widening."""
    owner, name = _owner(owner), check_name(name)
    with _LOCK:
        data = _load(owner)
        entry = _entry(data, name)
        if not allow_widen and _widens(entry, fields):
            raise VaultError("With sign-in off Keys only narrows an entry (fewer tools or hosts, switches off); "
                             "turn sign-in on to widen it, or delete it and add it again.")
        changed = []
        if fields.get("description") is not None:
            entry["description"] = str(fields["description"]).strip()[:MAX_DESCRIPTION_CHARS]
            changed.append("description")
        if fields.get("tools") is not None:
            entry["tools"] = _check_tools(fields["tools"])
            changed.append("tools")
        if fields.get("hosts") is not None:
            entry["hosts"] = _check_hosts(fields["hosts"])
            changed.append("hosts")
        if kind_of(entry) == "login":
            if fields.get("username") is not None:
                username = _check_username(fields["username"])
                if not username:
                    raise VaultError("A login needs a username.")
                if username != entry.get("username"):
                    entry["username"] = username
                    changed.append("username")
            if fields.get("url") is not None and _check_url(fields["url"]) != (entry.get("url") or ""):
                entry["url"] = _check_url(fields["url"])
                changed.append("url")
        for flag in FLAGS:
            if fields.get(flag) is not None:
                entry[flag] = bool(fields[flag])
                changed.append(f"{flag}={'on' if entry[flag] else 'off'}")
        if changed:
            _audit(data, "update", name, by=by, changed=changed)
            _save(owner, data)
    return _public(entry)


def delete_entry(owner: Any, name: Any, *, by: str = "user") -> Dict[str, Any]:
    """Move entry to Vault Trash (``restore_entry`` undoes)."""
    owner, name = _owner(owner), check_name(name)
    with _LOCK:
        data = _load(owner)
        entry = data["entries"].pop(name, None)
        if not isinstance(entry, dict):
            raise VaultError(f"No Keys entry named '{name}'.")
        trash_id = _random.token_hex(8)
        data["trash"].append({"id": trash_id, "deleted_at": _now(), "deleted_ts": time.time(), "entry": entry})
        _audit(data, "delete", name, by=by)
        _save(owner, data)
    return {"trash_id": trash_id, "name": name}


def list_trash(owner: Any) -> List[Dict[str, Any]]:
    owner = _owner(owner)
    with _LOCK:
        data = _load(owner)
    return [{"id": t.get("id"), "deleted_at": t.get("deleted_at"), **_public(t.get("entry") or {})}
            for t in reversed(data["trash"])]


def restore_entry(owner: Any, trash_id: Any, *, by: str = "user") -> Dict[str, Any]:
    owner, trash_id = _owner(owner), str(trash_id or "")
    with _LOCK:
        data = _load(owner)
        slot = next((t for t in data["trash"] if t.get("id") == trash_id), None)
        if slot is None:
            raise VaultError("That entry is no longer in the Trash.")
        entry = slot["entry"]
        if entry["name"] in data["entries"]:
            raise VaultError(f"An entry named '{entry['name']}' exists again; delete or rename it first.")
        data["trash"].remove(slot)
        data["entries"][entry["name"]] = entry
        _audit(data, "restore", entry["name"], by=by)
        _save(owner, data)
    return _public(entry)


def purge_trash(owner: Any, trash_id: Any = None, *, by: str = "user") -> int:
    """Delete Trash slots for good (one, or all when ``trash_id`` None)."""
    owner = _owner(owner)
    with _LOCK:
        data = _load(owner)
        keep = [t for t in data["trash"] if trash_id is not None and t.get("id") != str(trash_id)]
        gone = len(data["trash"]) - len(keep)
        if gone:
            purged = set()
            for t in data["trash"]:
                if t not in keep:
                    purged.add((t.get("entry") or {}).get("name", ""))
                    _audit(data, "purge", (t.get("entry") or {}).get("name", ""), by=by)
            data["trash"] = keep
            held = set(data["entries"]) | {(t.get("entry") or {}).get("name") for t in keep}
            data["previous"] = [p for p in data["previous"]
                                if p.get("entry") not in purged or p.get("entry") in held]
            _save(owner, data)
    return gone


def audit_log(owner: Any, limit: int = 100, entry: Any = None) -> List[Dict[str, Any]]:
    owner = _owner(owner)
    with _LOCK:
        lines = _load(owner)["audit"]
    if entry:
        lines = [a for a in lines if a.get("entry") == entry]
    return list(reversed(lines[-max(1, min(int(limit or 100), _c().KEYVAULT_AUDIT_KEEP)):]))


def reveal(owner: Any, name: Any, *, by: str = "user", session_id: Any = None, field: str = "") -> str:
    """Value for owner's browser (or ``agent_may_read`` show). ``field``: '' / password / passphrase."""
    owner, name = _owner(owner), check_name(name)
    field = str(field or "").strip().lower()
    if field not in ("", "value", "password", "passphrase"):
        raise VaultError("Reveal shows the value, password or passphrase.")
    field = "passphrase" if field == "passphrase" else ""
    with _LOCK:
        data = _load(owner)
        entry = _entry(data, name)
        value = _field_value(owner, entry, field)
        if by == "agent":
            _mark_used_in(entry, session_id)
        _audit(data, "reveal", name, by=by, session=str(session_id or "") or None,
               detail="passphrase" if field else None)
        _save(owner, data)
    if by == "agent" and session_id:
        from src.trust.keyvault.bound_values import remember
        remember(_session_key(owner, session_id), [(name if not field else f"{name}.{field}", value)])
    return value


def create_reveal(owner: Any, name: Any) -> Dict[str, Any]:
    """One-time expiring reveal link."""
    owner, name = _owner(owner), check_name(name)
    entry = get_entry(owner, name)
    rid = _random.token_urlsafe(18)
    ttl = _c().KEYVAULT_REVEAL_TTL_SECONDS
    with _LOCK:
        now = time.time()
        for k in [k for k, v in _REVEALS.items() if v[2] < now]:
            _REVEALS.pop(k, None)
        for k in [k for k, v in _USED_REVEALS.items() if v[1] + USED_REVEAL_KEEP_S < now]:
            _USED_REVEALS.pop(k, None)
        _REVEALS[rid] = (owner, name, now + ttl)
    out = {"id": rid, "entry": name, "expires_in": ttl, "kind": entry["kind"]}
    if entry["kind"] == "login" and entry.get("username"):
        out["username"] = entry["username"]
    return out


def reveal_states(owner: Any, ids: Iterable[Any]) -> Dict[str, Dict[str, Any]]:
    """{id: {"state": waiting | shown | expired, "seconds_left"}} for reveal cards after a reload."""
    owner, now = _owner(owner), time.time()
    out = {}
    with _LOCK:
        for rid in dict.fromkeys(str(i) for i in ids or () if i):
            slot, used = _REVEALS.get(rid), _USED_REVEALS.get(rid)
            if slot is not None and slot[0] == owner and slot[2] >= now:
                out[rid] = {"state": "waiting", "seconds_left": int(slot[2] - now)}
            elif used is not None and used[0] == owner:
                out[rid] = {"state": "shown"}
            else:
                out[rid] = {"state": "expired"}
    return out


def claim_reveal(owner: Any, rid: Any) -> Dict[str, Any]:
    """Value behind reveal card: once, owner only, before expiry."""
    owner = _owner(owner)
    with _LOCK:
        slot = _REVEALS.get(str(rid or ""))
        if slot is None or slot[0] != owner:
            used = _USED_REVEALS.get(str(rid or ""))
            if used is not None and used[0] == owner:
                raise VaultError(REVEAL_USED)
            raise VaultError("This reveal card has expired; open Keys to see the value.")
        _REVEALS.pop(str(rid), None)
        _USED_REVEALS[str(rid)] = (owner, slot[2])
    if slot[2] < time.time():
        raise VaultError("This reveal card has expired; open Keys to see the value.")
    entry = get_entry(owner, slot[1])
    out = {"entry": slot[1], "kind": entry["kind"], "value": reveal(owner, slot[1], by="user (reveal card)")}
    if entry["kind"] == "login":
        out["username"] = entry.get("username") or ""
    if entry.get("has_passphrase"):
        out["passphrase"] = reveal(owner, slot[1], by="user (reveal card)", field="passphrase")
    return out


# ── use by tools ──────────────────────────────────────────────────────────

def split_use(tool: Any, content: Any) -> Tuple[Optional[Dict[str, str]], Any]:
    """(call's ``secrets`` mapping or None, rest of call). Malformed -> ``{"": ""}``."""
    from src.trust.keyvault.bound_values import PROCESS_TOOLS, split_secrets_header
    if tool in PROCESS_TOOLS:
        return split_secrets_header(tool, content)
    if tool not in HTTP_TOOLS or not isinstance(content, str) or '"secrets"' not in content:
        return None, content
    try:
        args = json.loads(content)
    except ValueError:
        return None, content
    if not isinstance(args, dict) or args.get("secrets") in (None, {}, "", []):
        return None, content
    raw = args["secrets"]
    rest = json.dumps({k: v for k, v in args.items() if k != "secrets"}, ensure_ascii=False, sort_keys=True)
    if not isinstance(raw, dict) or "" in raw or not all(
            isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in raw.items()):
        return {"": ""}, rest
    return dict(raw), rest


def secrets_of(tool: Any, content: Any) -> Optional[Dict[str, str]]:
    """Call's ``secrets`` mapping ({ENV or header: entry}) or None."""
    return split_use(tool, content)[0]


def _header_ref(ref: Any) -> Tuple[str, str]:
    """(scheme prefix or '', entry name): ``"github"`` or ``"Bearer github"``."""
    parts = str(ref or "").split()
    if len(parts) == 2 and _SCHEME_RE.match(parts[0]):
        return parts[0], parts[1]
    return "", " ".join(parts)


def _request_target(tool: str, rest: Any) -> Tuple[List[Tuple[str, Optional[str], str]], Optional[str]]:
    """([(host, port, scheme)], refusal) of http tool request."""
    from urllib.parse import urlsplit
    try:
        args = json.loads(rest) if isinstance(rest, str) else dict(rest or {})
    except (TypeError, ValueError):
        args = None
    if not isinstance(args, dict):
        return [], f"{tool} with secrets takes JSON arguments."
    if tool == "web_fetch":
        extra = [k for k in ("urls", "digest", "steps", "render", "offsite", "selector") if args.get(k)]
        if extra or str(args.get("mode") or "page").strip().lower() != "page":
            return [], ("web_fetch with secrets reads one url (no urls, digest, mode, render, steps, offsite or selector).")
        url = str(args.get("url") or "").strip()
        if url and "://" not in url:
            url = "https://" + url
    else:
        from src.trust.keyvault.http import integration_base_url
        url, why = integration_base_url(args.get("integration"))
        if why:
            return [], why
    try:
        parts = urlsplit(url)
        host, port, scheme = (parts.hostname or "").lower().rstrip("."), parts.port, parts.scheme.lower()
    except ValueError:
        host, port, scheme = "", None, ""
    if not host or scheme not in ("http", "https"):
        return [], f"{tool} with secrets needs an http(s) URL."
    return [(host, str(port) if port else None, scheme)], None


_URL_HOST_RE = re.compile(
    r"(?i)\b(?:https?|wss?|ftps?|sftp|ssh|git|rsync)://(?:[^\s/@'\"`]*@)?(\[[0-9a-f:.]+\]|[a-z0-9.-]+)(?::(\d{1,5}))?")
_SCP_HOST_RE = re.compile(r"(?i)(?<![\w.@/-])[a-z0-9._-]+@([a-z0-9-]+(?:\.[a-z0-9-]+)+):(?!\d)")


def named_hosts(text: Any) -> List[Tuple[str, Optional[str]]]:
    """(host, port or None) per literally named host."""
    text = str(text or "")
    out: List[Tuple[str, Optional[str]]] = []
    for m in _URL_HOST_RE.finditer(text):
        out.append((m.group(1).lower().strip("[]").rstrip("."), m.group(2)))
    for m in _SCP_HOST_RE.finditer(text):
        out.append((m.group(1).lower(), None))
    out.extend(_ssh_family_hosts(text))
    if _SSH_WORD_RE.search(text):
        out.extend((m.group(1).lower().rstrip("."), None) for m in _USER_AT_HOST_RE.finditer(text))
    return list(dict.fromkeys(h for h in out if h[0]))


_SSH_WORD_RE = re.compile(r"(?i)\b(?:ssh|scp|sftp|rsync|mosh|ssh-copy-id|paramiko|fabric|asyncssh)\b")
_USER_AT_HOST_RE = re.compile(r"(?i)(?<![\w.@/:-])[a-z0-9._-]+@([a-z0-9-]+(?:\.[a-z0-9-]+)+)(?![\w-]|\.[\w-])")
_SSH_CMD_RE = re.compile(r"(?i)(?:^|[\s;&|(`$\"'])(ssh|scp|sftp|rsync|mosh|ssh-copy-id)[ \t]+([^;&|\n`)]*)")
_SSH_ARG_OPTS = {"ssh": "BbcDEeFIiJLlmOoPpQRSWw", "mosh": "p", "ssh-copy-id": "FfiJop",
                 "scp": "cDFiJlOoPSX", "sftp": "BbcDFiJlOoPRSs", "rsync": "eBfM"}
_SSH_DEST_RE = re.compile(r"(?i)^(?:[^@\s/]+@)?(\[[0-9a-f:.]+\]|[a-z0-9][a-z0-9.-]*)(?::(\d{1,5}))?$")
_COPY_DEST_RE = re.compile(r"(?i)^(?:[^@\s/:]+@)?([a-z0-9][a-z0-9.-]*):")


def _ssh_family_hosts(text: str) -> List[Tuple[str, Optional[str]]]:
    import shlex
    out: List[Tuple[str, Optional[str]]] = []
    for m in _SSH_CMD_RE.finditer(text):
        cmd, args = m.group(1).lower(), m.group(2)
        try:
            words = shlex.split(args)
        except ValueError:
            words = args.split()
        takes = _SSH_ARG_OPTS.get(cmd, "")
        port: Optional[str] = None
        dest_taken = False
        i = 0
        while i < len(words):
            word = words[i]
            i += 1
            if word == "--":
                continue
            if word.startswith("--") and cmd == "rsync":
                continue
            if word.startswith("-") and len(word) > 1:
                for k, ch in enumerate(word[1:], 1):
                    if ch in takes:
                        value = word[k + 1:]
                        if not value and i < len(words):
                            value, i = words[i], i + 1
                        if ch == "J":
                            for hop in value.split(","):
                                d = _SSH_DEST_RE.match(hop.strip())
                                if d:
                                    out.append((d.group(1).lower().strip("[]"), d.group(2)))
                        elif ch == "p" and cmd in ("ssh", "ssh-copy-id") and value.isdigit():
                            port = value
                        elif ch == "P" and cmd in ("scp", "sftp") and value.isdigit():
                            port = value
                        break
                continue
            if cmd in ("scp", "rsync") or (cmd == "sftp" and dest_taken):
                d = _COPY_DEST_RE.match(word)
                if d:
                    out.append((d.group(1).lower(), port))
                continue
            if dest_taken:
                break
            dest_taken = True
            if "://" in word:
                continue
            d = _SSH_DEST_RE.match(word.split(":", 1)[0] if cmd == "sftp" else word)
            if d:
                out.append((d.group(1).lower().strip("[]").rstrip("."), d.group(2) or port))
    return out


def _loopback(host: str) -> bool:
    return host in ("localhost", "::1", "0.0.0.0") or host.endswith(".localhost") or host.startswith("127.")


def names_remote_host(text: Any) -> bool:
    """Command names non-loopback host; output may be network."""
    return any(not _loopback(h) for h, _p in named_hosts(text))


def plain_http_allowed(host: str, port: Optional[str], allowed: Iterable[str]) -> bool:
    """Plain http only to loopback or host rule naming explicit port."""
    if _loopback(host):
        return True
    return bool(port) and any(str(r).lower() == f"{host}:{port}" for r in allowed or ())


def host_allowed(host: str, port: Optional[str], allowed: Iterable[str]) -> bool:
    for rule in allowed or ():
        name, _, rport = str(rule).lower().partition(":")
        if rport and rport != (port or ""):
            continue
        if name.startswith("*.") and host.endswith(name[1:]) and host != name[2:]:
            return True
        if host == name:
            return True
    return False


def _check_use(owner: str, tool: str, mapping: Dict[str, str],
               data: Dict[str, Any], rest: Any = "") -> Tuple[Dict[str, Dict[str, Any]], Optional[str]]:
    """({env: entry}, refusal or None). Named host outside entry's list refused."""
    from src.trust.keyvault.bound_values import BoundValueError, PROCESS_TOOLS, check_env_name
    if tool in HTTP_TOOLS:
        return _check_http_use(tool, mapping, data, rest)
    if tool not in PROCESS_TOOLS:
        return {}, f"{tool} takes no `secrets` argument."
    if "" in mapping:
        return {}, 'the `secrets` argument must be an object {"ENV_NAME": "vault entry name"}.'
    seen: Dict[str, Dict[str, Any]] = {}
    for env, name in mapping.items():
        try:
            check_env_name(env)
        except BoundValueError as exc:
            return {}, f"secrets: {exc}."
        entry, field = _ref_entry(data["entries"], name)
        if not isinstance(entry, dict):
            return {}, (f"secrets: no Keys entry named '{name}'. manage_vault list shows the names "
                        "(a login: \"name.username\" / \"name.password\"); the user adds entries in the Keys window.")
        if not PROCESS_SCOPES & set(entry.get("tools") or ()):
            return {}, (f"secrets: Keys entry '{entry['name']}' is scoped to {', '.join(entry.get('tools') or ()) or 'nothing'}, "
                        f"not {tool} (shell). The user can change its scope in the Keys window.")
        seen[env] = _view(entry, field)
    for entry in seen.values():
        allowed = entry.get("hosts") or ()
        if not allowed:
            continue
        for host, port in named_hosts(rest):
            if not host_allowed(host, port, allowed):
                shown = f"{host}:{port}" if port else host
                return {}, (f"secrets: the command names host {shown}, outside Keys entry "
                            f"'{entry['name']}' hosts ({', '.join(allowed)}). The user can add the "
                            "host in the Keys window.")
    return seen, None


def _check_http_use(tool: str, mapping: Dict[str, str], data: Dict[str, Any],
                    rest: Any) -> Tuple[Dict[str, Dict[str, Any]], Optional[str]]:
    """({header: entry}, refusal) for http ``secrets``."""
    if "" in mapping:
        return {}, ('`secrets` must be an object {"Header-Name": "vault entry"} '
                    '(or {"Authorization": "Bearer entry"}).')
    seen: Dict[str, Dict[str, Any]] = {}
    for header, ref in mapping.items():
        if not _HEADER_RE.match(header) or header.lower() in _FORBIDDEN_HEADERS:
            return {}, f"secrets: '{header}' can't carry a Keys entry (pick a request header such as Authorization)."
        if header.lower() in {h.lower() for h in seen}:
            return {}, f"secrets: header '{header}' is named twice."
        name = _header_ref(ref)[1]
        entry, field = _ref_entry(data["entries"], name)
        if not isinstance(entry, dict):
            return {}, (f"secrets: no Keys entry named '{name}'. manage_vault list shows the names; "
                        "the user adds entries in the Keys window.")
        name = entry["name"]
        if "http" not in (entry.get("tools") or ()):
            return {}, (f"secrets: Keys entry '{name}' is scoped to {', '.join(entry.get('tools') or ()) or 'nothing'}, "
                        f"not {tool} (http). The user can change its scope in the Keys window.")
        if not entry.get("hosts"):
            return {}, (f"secrets: Keys entry '{name}' has no host list; an http use needs one "
                        "(the user adds hosts in the Keys window).")
        seen[header] = _view(entry, field)
    targets, why = _request_target(tool, rest)
    if why:
        return {}, why
    for entry in seen.values():
        for host, port, scheme in targets:
            shown = f"{host}:{port}" if port else host
            if not host_allowed(host, port, entry["hosts"]):
                return {}, (f"secrets: the request goes to {shown}, outside Keys entry '{entry['name']}' "
                            f"hosts ({', '.join(entry['hosts'])}). The user can add the host in the Keys window.")
            if scheme == "http" and not plain_http_allowed(host, port, entry["hosts"]):
                return {}, (f"secrets: Keys entry '{entry['name']}' is not sent over plain http to {shown}; "
                            f"use https, or the user adds {host}:<port> (the exact port) to its hosts.")
    return seen, None


def _command_preview(rest: Any, limit: int = 300) -> str:
    from core.text_clip import clip
    return clip(rest or "", limit, flat=True)


def approval_reason(tool: str, mapping: Dict[str, str], entries: Dict[str, Dict[str, Any]],
                    rest: Any, outside: bool) -> str:
    parts = []
    for env, entry in entries.items():
        hosts = ", ".join(entry.get("hosts") or ()) or "any host"
        as_ = f"header {env}" if tool in HTTP_TOOLS else f"${env}"
        parts.append(f"'{_label(entry)}' as {as_} (hosts: {hosts})")
    why = "the entry is not set to use without asking"
    if outside:
        why += " and outside content was read in this run"
    return (f"Uses Keys {'entry' if len(parts) == 1 else 'entries'} {'; '.join(parts)} in {tool}: "
            f"{_command_preview(rest)}. Asked because {why}.")


def approval_card_items(owner: Any, tool: Any, content: Any) -> Optional[Dict[str, Any]]:
    """Approval card items plus named hosts; None if no entries."""
    mapping, rest = split_use(tool, content)
    if mapping is None:
        return None
    try:
        with _LOCK:
            entries = _load(_owner(owner))["entries"]
    except VaultError:
        entries = {}
    http = tool in HTTP_TOOLS
    items = []
    for env, ref in sorted(mapping.items()):
        name = _header_ref(ref)[1] if http else str(ref).strip()
        entry = _ref_entry(entries, name)[0]
        item = {"env": env, "entry": name,
                "hosts": list((entry or {}).get("hosts") or []) if isinstance(entry, dict) else []}
        if http:
            item["header"] = True
        items.append(item)
    if http:
        named = [f"{h}:{p}" if p else h for h, p, _s in _request_target(str(tool), rest)[0]]
    else:
        named = [f"{h}:{p}" if p else h for h, p in named_hosts(rest)]
    return {"items": items, "named_hosts": named, "content": rest}


def _needs_asking(entries: Iterable[Dict[str, Any]], outside: bool) -> bool:
    """"use without asking" holds after outside content too (hosts still checked)."""
    return not all(e.get("use_without_asking") for e in entries)


def _outside(run_security: Any) -> bool:
    """Outside content reached run. No context = outside (fail closed)."""
    if run_security is None:
        return True
    if not bool(getattr(run_security, "taint_seen", True)):
        return False
    sources = getattr(run_security, "external_sources", None)
    if not isinstance(sources, (list, tuple, set, frozenset)) or not sources:
        return True
    from src.trust.capabilities import _SERVER_OWNED_CONTEXT_SOURCES
    ignored = _SERVER_OWNED_CONTEXT_SOURCES | OWN_PROCESS_SOURCES
    return any(_source_name(s) not in ignored for s in sources)


def _source_name(source: Any) -> str:
    text = str(source)
    prefix = "tool result: "
    return text[len(prefix):] if text.startswith(prefix) else text


def gate_decision(run_security: Any, tool_name: Any, content: Any):
    """Gate answer for Vault call (None if no entries).
    Reviewer clears only ``reviewer_may_decide`` use.
    """
    from src.trust.capabilities import ToolGateDecision
    owner = _owner(getattr(run_security, "owner", ""))
    if tool_name == "manage_vault":
        name = _show_target(content)
        if name is None:
            return None
        try:
            with _LOCK:
                entry = _load(owner)["entries"].get(name)
        except VaultError:
            return None
        if isinstance(entry, dict) and entry.get("agent_may_read") and _outside(run_security):
            return ToolGateDecision(False, (f"Shows Keys entry '{name}' (agent may read) to the assistant. "
                                            "Asked because outside content was read in this run."))
        return None
    # Refuse Vault-route commands
    from src.trust.keyvault.bound_values import PROCESS_TOOLS
    if tool_name in PROCESS_TOOLS and _VAULT_ROUTE_RE.search(str(content or "")):
        return ToolGateDecision(False, ("the Keys /api/keyvault routes are the user's, used from the app "
                                        "page; tools use entries through the secrets argument."), refused=True)
    mapping = secrets_of(tool_name, content)
    if mapping is None:
        return None
    if getattr(run_security, "delegated_credential", False):
        return ToolGateDecision(False, "Keys entries are not available to API-token runs.", refused=True)
    try:
        with _LOCK:
            data = _load(owner)
    except VaultError as exc:
        return ToolGateDecision(False, str(exc), refused=True)
    rest = split_use(tool_name, content)[1]
    entries, refusal = _check_use(owner, str(tool_name), mapping, data, rest)
    if refusal:
        return ToolGateDecision(False, refusal, refused=True)
    outside = _outside(run_security)
    if _needs_asking(entries.values(), outside):
        if reviewer_cleared(run_security, tool_name, content):
            return None
        reason = approval_reason(str(tool_name), mapping, entries, rest, outside)
        if reviewer_may_decide(tool_name, content, entries.values(), rest, outside=outside):
            return ToolGateDecision(False, reason, vault_review=True)
        return ToolGateDecision(False, reason)
    return None


_GIT_REMOTE_RE = re.compile(
    r"(?:^|[\s;&|(`])git(?:\s+-[Cc]\s+\S+)*\s+(?:clone|fetch|pull|push|ls-remote)\b")
_FORGE_CURL_RE = re.compile(r"(?:^|[\s;&|(`])curl\b[^\n;&|]*\$\{?OUTIS_FORGE_URL\b")


def forge_form(tool: Any, rest: Any) -> bool:
    """Bash remote git call (clone/fetch/pull/push/ls-remote) or curl to ``$OUTIS_FORGE_URL``."""
    text = str(rest or "")
    return tool == "bash" and bool(_GIT_REMOTE_RE.search(text) or _FORGE_CURL_RE.search(text))


def reviewer_may_decide(tool: Any, content: Any, entries: Iterable[Dict[str, Any]], rest: Any,
                        *, outside: bool = False) -> bool:
    """Auto-review decides a held use that goes only to the entries' own hosts.

    http: request host checked. bash / python (shell or ssh scope): every named host is listed
    (else refused); in-sandbox forge form counts. No named host or entry without host list: card.
    """
    entries = list(entries)
    if not entries:
        return False
    if outside and not reviewer_after_outside():
        return False
    try:
        from src.trust.approvals.reviewer import review_enabled, sandbox_shell
        if not review_enabled():
            return False
        in_sandbox = sandbox_shell(tool, content)
    except Exception:
        return False
    if not all(e.get("hosts") for e in entries):
        return False
    if tool in HTTP_TOOLS:
        return True
    return bool(named_hosts(rest)) or (in_sandbox and forge_form(tool, rest))


def reviewer_after_outside() -> bool:
    """``vault_after_outside`` is "review" (read error: "ask")."""
    return _settings_readable() and setting("vault_after_outside") != "ask"


def reviewer_hold_text(run_security: Any, tool: Any, content: Any) -> Optional[str]:
    """Reviewer hold reason for ``vault_review`` use; None if unreadable."""
    mapping, rest = split_use(tool, content)
    if mapping is None:
        return None
    try:
        with _LOCK:
            data = _load(_owner(getattr(run_security, "owner", "")))
    except VaultError:
        return None
    entries, refusal = _check_use("", str(tool), mapping, data, rest)
    if refusal:
        return None
    try:
        from src.trust.approvals.reviewer import sandbox_shell
        in_sandbox = sandbox_shell(tool, content)
    except Exception:
        in_sandbox = False
    return reviewer_use_reason(str(tool), entries, rest, in_sandbox=in_sandbox)


def reviewer_use_reason(tool: str, entries: Dict[str, Dict[str, Any]], rest: Any,
                        *, in_sandbox: bool = True) -> str:
    """Reviewer hold reason for Keys use it decides."""
    as_ = "header " if tool in HTTP_TOOLS else "$"
    parts = [f"'{_label(e)}' as {as_}{env} (hosts: {', '.join(e.get('hosts') or ())})" for env, e in entries.items()]
    where = " in the sandbox" if in_sandbox else ""
    return (f"Uses Keys {'entry' if len(parts) == 1 else 'entries'} {'; '.join(parts)} in {tool}"
            f"{where}: {_command_preview(rest)}. Your verdict replaces the user's per-use card: "
            "refuse a call that prints, stores or sends the value anywhere but those hosts, or pushes / "
            "uploads what the user did not ask for.")


def reviewer_clear(run_security: Any, tool: Any, content: Any) -> None:
    """Reviewer cleared this exact Keys use."""
    cleared = getattr(run_security, "vault_reviewed", None)
    if isinstance(cleared, set):
        cleared.add((str(tool or ""), str(content or "").strip()))


def reviewer_cleared(run_security: Any, tool: Any, content: Any) -> bool:
    cleared = getattr(run_security, "vault_reviewed", None) or ()
    return (str(tool or ""), str(content or "").strip()) in cleared


def prepare_use(*, owner: Any, tool: Any, content: Any, security_context: Any,
                approved: bool, session_id: Any = None):
    """Execution: (BoundValues or None, refusal or None). Rechecks vs current store."""
    from src.trust.keyvault.bound_values import BoundValueError, BoundValues
    mapping, rest = split_use(tool, content)
    if mapping is None:
        return None, None
    owner = _owner(owner)
    if getattr(security_context, "delegated_credential", False):
        return None, "Keys entries are not available to API-token runs."
    with _LOCK:
        try:
            data = _load(owner)
        except VaultError as exc:
            return None, str(exc)
        entries, refusal = _check_use(owner, str(tool), mapping, data, rest)
        if refusal:
            names = ",".join(_names(tool, mapping, data["entries"])) or "?"
            _audit(data, "use_not_run", names, tool=str(tool), reason=_command_preview(refusal, 200),
                   session=str(session_id or "") or None)
            _save(owner, data)
            return None, refusal
        outside = _outside(security_context if hasattr(security_context, "taint_seen") else None)
        if (_needs_asking(entries.values(), outside) and not approved
                and not reviewer_cleared(security_context, tool, content)):
            _audit(data, "use_not_run", ",".join(e["name"] for e in entries.values()), tool=str(tool),
                   reason="no approval for this exact call", session=str(session_id or "") or None)
            _save(owner, data)
            return None, ("this call uses Keys entries and needs the user's approval of this exact call; "
                          "it was not run.")
        if tool in HTTP_TOOLS:
            try:
                return _http_binding(owner, mapping, entries), None
            except VaultError as exc:
                return None, f"secrets: {exc}"
        env: Dict[str, str] = {}
        key_files: Dict[str, str] = {}
        labels: Dict[str, str] = {}
        unmasked: List[str] = []
        try:
            for name, entry in entries.items():
                field = entry.get("_field") or ""
                value = _field_value(owner, entry, field)
                kind = kind_of(entry)
                multi = "\n" in value.strip("\n") or "\r" in value
                as_file = (not field and (kind == "ssh" or (kind == "key" and "ssh" in (entry.get("tools") or ()))))
                if as_file or multi:
                    key_files[name] = value
                else:
                    env[name] = value.rstrip("\n")
                if field == "username":
                    unmasked.append(name)
                labels[name] = _label(entry)
            bound = BoundValues(env=env, key_files=key_files, labels=labels, unmasked=tuple(unmasked))
        except (VaultError, BoundValueError) as exc:
            return None, f"secrets: {exc}"
    return bound, None


def record_use(*, owner: Any, tool: Any, content: Any, approved: bool, session_id: Any = None,
               ran: bool = True, why: Any = None, bound: Any = None, reviewed: bool = False) -> None:
    from src.trust.keyvault.bound_values import remember
    mapping, rest = split_use(tool, content)
    if mapping is None:
        return
    owner = _owner(owner)
    if ran and bound is not None and session_id:
        remember(_session_key(owner, session_id), bound.items())
    with _LOCK:
        try:
            data = _load(owner)
        except VaultError:
            return
        names = _names(tool, mapping, data["entries"])
        stamp = _now()
        for name in names:
            entry = data["entries"].get(name)
            if not isinstance(entry, dict):
                continue
            if ran:
                entry["last_used_at"] = stamp
                _mark_used_in(entry, session_id)
                _audit(data, "use", name, tool=str(tool), hosts=entry.get("hosts") or None,
                       approved="you" if approved else "reviewer" if reviewed else "use without asking",
                       command=_command_preview(rest, 200), session=str(session_id or "") or None)
            else:
                _audit(data, "use_not_run", name, tool=str(tool),
                       reason=_command_preview(why or "refused before it ran", 200),
                       session=str(session_id or "") or None)
        _save(owner, data)


def record_denied(*, owner: Any, tool: Any, content: Any, session_id: Any = None) -> None:
    """Card denied; each entry gets ``use_not_run`` "denied by you"."""
    mapping, rest = split_use(tool, content)
    if not mapping:
        return
    owner = _owner(owner)
    with _LOCK:
        try:
            data = _load(owner)
        except VaultError:
            return
        names = _names(tool, mapping, data["entries"])
        known = [n for n in names if isinstance(data["entries"].get(n), dict)]
        if not known:
            return
        for name in known:
            _audit(data, "use_not_run", name, tool=str(tool), reason="denied by you",
                   command=_command_preview(rest, 200), session=str(session_id or "") or None)
        _save(owner, data)


def _session_key(owner: str, session_id: Any) -> str:
    return f"{owner}\0{session_id}" if session_id else ""


_SESSION_CACHE: Dict[Tuple[str, str], Tuple[int, Tuple[Tuple[str, str], ...]]] = {}


def session_scrub_items(owner: Any, session_id: Any) -> Tuple[Tuple[str, str], ...]:
    """(label, value) to mask in chat."""
    from src.trust.keyvault.bound_values import remembered
    owner, sid = _owner(owner), str(session_id or "")
    if not sid:
        return ()
    extra = remembered(_session_key(owner, sid))
    path = _store_path(owner)
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        return extra
    cached = _SESSION_CACHE.get((owner, sid))
    if cached is not None and cached[0] == mtime:
        items = cached[1]
    else:
        try:
            with _LOCK:
                data = _load(owner)
            items = _session_items_from(owner, sid, data)
        except VaultError:
            items = ()
        if len(_SESSION_CACHE) > 256:
            _SESSION_CACHE.clear()
        _SESSION_CACHE[(owner, sid)] = (mtime, items)
    return tuple(dict.fromkeys(items + extra))


def _session_items_from(owner: str, sid: str, data: Dict[str, Any]) -> Tuple[Tuple[str, str], ...]:
    """(label, value) chat must mask, incl. rotated-out values."""
    audited = {a.get("entry") for a in data["audit"] if a.get("session") == sid
               and (a.get("action") == "use" or (a.get("action") == "reveal" and a.get("by") == "agent"))}
    pool = [(t.get("entry") or {}) for t in data["trash"]] + list(data["entries"].values())
    out: List[Tuple[str, str]] = []
    for entry in pool:
        if not isinstance(entry, dict) or not entry.get("value"):
            continue
        if entry.get("name") in audited or sid in (entry.get("used_in") or ()):
            out.extend(_secret_items(owner, entry))
    for slot in data["previous"]:
        if isinstance(slot, dict) and sid in (slot.get("used_in") or ()) and slot.get("value"):
            try:
                out.append((str(slot.get("entry") or "old value"), _decrypt(owner, slot["value"])))
            except VaultError:
                pass
    return tuple(dict.fromkeys(out))


def _names(tool: Any, mapping: Dict[str, str], entries: Optional[Dict[str, Any]] = None) -> List[str]:
    """Entry names a ``secrets`` mapping uses (http may carry scheme; ``name.field`` -> name)."""
    http = tool in HTTP_TOOLS
    refs = [(_header_ref(n)[1] if http else str(n).strip()) for n in mapping.values()]
    if entries is not None:
        refs = [(_ref_entry(entries, r)[0] or {}).get("name") or r for r in refs]
    return list(dict.fromkeys(refs))


def _mark_used_in(entry: Dict[str, Any], session_id: Any) -> None:
    sid = str(session_id or "")
    if not sid:
        return
    used = [s for s in (entry.get("used_in") or []) if s != sid]
    used.append(sid)
    entry["used_in"] = used[-MAX_USED_IN:]


def mark_masked_in(owner: Any, session_id: Any, names: Iterable[Any]) -> int:
    """owner-scrubbed entries join chat's ``used_in``. Returns count added."""
    owner, sid = _owner(owner), str(session_id or "")
    if not sid:
        return 0
    added = 0
    with _LOCK:
        try:
            data = _load(owner)
        except VaultError:
            return 0
        for name in dict.fromkeys(str(n) for n in names or ()):
            entry = data["entries"].get(name)
            if isinstance(entry, dict) and sid not in (entry.get("used_in") or ()):
                _mark_used_in(entry, sid)
                added += 1
        if added:
            _save(owner, data)
    return added


_OWNER_CACHE: Dict[str, Tuple[int, Tuple[Tuple[str, str], ...]]] = {}


def owner_scrub_items(owner: Any) -> Tuple[Tuple[str, str], ...]:
    """(label, value) of owner's live entries, cached by store mtime."""
    owner = _owner(owner)
    try:
        mtime = os.stat(_store_path(owner)).st_mtime_ns
    except OSError:
        return ()
    cached = _OWNER_CACHE.get(owner)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    out: List[Tuple[str, str]] = []
    try:
        with _LOCK:
            data = _load(owner)
        for _name, entry in sorted(data["entries"].items()):
            out.extend(i for i in _secret_items(owner, entry) if len(i[1].strip()) >= OWNER_SCRUB_MIN_CHARS)
    except VaultError:
        out = []
    if len(_OWNER_CACHE) > 64:
        _OWNER_CACHE.clear()
    _OWNER_CACHE[owner] = (mtime, tuple(out))
    return tuple(out)


def scrub_job_output(owner: Any, session_id: Any, text: Any) -> Any:
    """``#!bg`` job output with chat and owner Vault values masked."""
    if not isinstance(text, str) or not text:
        return text
    try:
        items = tuple(dict.fromkeys(session_scrub_items(owner, session_id) + owner_scrub_items(owner)))
    except Exception as exc:  # unreadable Vault never hides output
        logger.warning("Vault: job output not checked (%s)", type(exc).__name__)
        return text
    if not items:
        return text
    from src.trust.keyvault.bound_values import _scrubber_of
    return _scrubber_of(items).scrub(text, edges=False)


# ── http use ──────────────────────────────────────────────────────────────

class HttpBinding:
    """Header values for one http call."""

    __slots__ = ("headers", "labels", "hosts", "_raw")

    def __init__(self, headers: Dict[str, str], labels: Dict[str, str],
                 hosts: Dict[str, Tuple[str, ...]], raw: Dict[str, str]):
        self.headers, self.labels, self.hosts, self._raw = dict(headers), dict(labels), dict(hosts), dict(raw)

    def items(self) -> List[Tuple[str, str]]:
        """(label, value) per bound value (scrubber)."""
        return [(self.labels.get(h) or h, v) for h, v in self._raw.items()]

    def allows(self, host: str, port: Optional[str]) -> bool:
        return all(host_allowed(host, port, allowed) for allowed in self.hosts.values())

    def allows_plain_http(self, host: str, port: Optional[str]) -> bool:
        return all(plain_http_allowed(host, port, allowed) for allowed in self.hosts.values())

    def __repr__(self) -> str:  # never print values
        return f"HttpBinding(headers={sorted(self.headers)})"


_HTTP_ACTIVE: contextvars.ContextVar = contextvars.ContextVar("outis_vault_http", default=None)


def _http_binding(owner: str, mapping: Dict[str, str], entries: Dict[str, Dict[str, Any]]) -> HttpBinding:
    headers, labels, hosts, raw = {}, {}, {}, {}
    for header, entry in entries.items():
        field = entry.get("_field") or ""
        value = _field_value(owner, entry, field).strip()
        if "\n" in value or "\r" in value:
            raise VaultError(f"Keys entry '{entry['name']}' has several lines; a header takes one line.")
        scheme = _header_ref(mapping.get(header))[0]
        secret = value
        if kind_of(entry) == "login" and not field and scheme.lower() == "basic":
            value = base64.b64encode(f"{entry.get('username') or ''}:{value}".encode("utf-8")).decode("ascii")
        headers[header] = f"{scheme} {value}" if scheme else value
        labels[header], hosts[header] = _label(entry), tuple(entry.get("hosts") or ())
        if field != "username":
            raw[header] = secret
    return HttpBinding(headers, labels, hosts, raw)


@contextlib.contextmanager
def bind_http(binding: HttpBinding):
    """Bind ``binding`` for http call inside (``active_http``)."""
    if not isinstance(binding, HttpBinding):
        raise TypeError("bind_http() takes an HttpBinding")
    token = _HTTP_ACTIVE.set(binding)
    try:
        yield binding
    finally:
        _HTTP_ACTIVE.reset(token)


def active_http() -> Optional[HttpBinding]:
    return _HTTP_ACTIVE.get()


# ── manage_vault (agent tool) ─────────────────────────────────────────────

def _args(content: Any) -> Dict[str, Any]:
    try:
        args = json.loads(content or "{}") if isinstance(content, str) else dict(content or {})
    except (TypeError, ValueError):
        raise VaultError("manage_vault takes JSON arguments.")
    if not isinstance(args, dict):
        raise VaultError("manage_vault takes a JSON object.")
    return args


def _show_target(content: Any) -> Optional[str]:
    try:
        args = _args(content)
    except VaultError:
        return None
    if str(args.get("action") or "").strip().lower() != "show":
        return None
    return str(args.get("name") or "").strip() or None


def show_refusal(*, owner: Any, content: Any, security_context: Any, approved: bool) -> Optional[str]:
    """Agent-may-read ``show`` after outside content needs approval."""
    name = _show_target(content)
    if name is None or approved:
        return None
    try:
        with _LOCK:
            entry = _load(_owner(owner))["entries"].get(name)
    except VaultError:
        return None
    if not (isinstance(entry, dict) and entry.get("agent_may_read")):
        return None
    if not _outside(security_context if hasattr(security_context, "taint_seen") else None):
        return None
    return ("showing this Keys entry to you after outside content needs the user's approval "
            "of this exact call; it was not run.")


def do_manage_vault(content: Any, owner: Any = None, session_id: Any = None) -> Dict[str, Any]:
    """list / show / propose; value only if agent_may_read."""
    owner = _owner(owner)
    try:
        args = _args(content)
        action = str(args.get("action") or "list").strip().lower()
        if action == "list":
            rows = list_entries(owner)
            if not rows:
                return {"output": "The key vault is empty. The user adds entries in the Keys window "
                                  "(or approves one you propose).",
                        "entries": [], "exit_code": 0}
            lines = []
            for r in rows:
                flags = [f for f, on in (("no-ask", r["use_without_asking"]), ("readable", r["agent_may_read"])) if on]
                hosts = ",".join(r["hosts"] or ()) or "any"
                who = f"user {r['username']}; " if r.get("username") else ""
                lines.append(f"- {r['name']}: {r['description'] or '(no description)'} "
                             f"[{r['kind']}; {who}tools {','.join(r['tools'])}; hosts {hosts}"
                             f"{'; ' + ','.join(flags) if flags else ''}]")
            return {"output": ("Keys entries (values never shown; shell/ssh: bash/python "
                               "secrets={\"ENV_NAME\": \"entry\"}, a login: {\"USER\": \"entry.username\", "
                               "\"PASS\": \"entry.password\"}; http: web_fetch/api_call "
                               "secrets={\"Authorization\": \"Bearer entry\"}, a login as \"Basic entry\"):\n"
                               + "\n".join(lines)),
                    "entries": [{k: r.get(k) for k in ("name", "kind", "username", "description", "tools", "hosts",
                                                       "use_without_asking", "agent_may_read") if k in r}
                                for r in rows],
                    "exit_code": 0}
        if action == "show":
            name = check_name(args.get("name"))
            entry = get_entry(owner, name)
            if entry.get("agent_may_read"):
                value = reveal(owner, name, by="agent", session_id=session_id)
                return {"output": f"Keys entry '{name}' (agent may read): {value}", "entry": name,
                        "exit_code": 0}
            card = create_reveal(owner, name)
            with _LOCK:
                data = _load(owner)
                _audit(data, "reveal_card", name, by="agent", session=str(session_id or "") or None)
                _save(owner, data)
            # user chat only, never model
            return {"output": (f"Sent the user a one-time reveal card for Keys entry '{name}' "
                               f"(expires in {card['expires_in']} s; then the Keys window shows it). "
                               "Its value is not given to you; to use it, pass it in a bash/python "
                               "(or web_fetch/api_call for http) secrets argument."),
                    "vault_reveal": card, "exit_code": 0}
        if action == "propose":
            from src.trust.keyvault import proposals
            values = proposals.take_values(args)
            if not values.get("value"):
                raise VaultError("propose needs the secret in value (a login: password).")
            sid = str(session_id or "")
            prop = add_proposal(owner, values["value"], kind=args.get("kind") or "key", name=args.get("name"),
                                description=args.get("description"), hosts=args.get("hosts"),
                                username=args.get("username"), url=args.get("url"),
                                passphrase=values.get("passphrase") or "",
                                source={"type": "chat", "session_id": sid}, by="agent")
            if sid:
                from src.trust.keyvault.bound_values import remember
                remember(_session_key(owner, sid), [(prop["name"], v) for v in values.values() if v])
            if prop.get("stored"):
                return {"output": (f"Stored Keys entry '{prop['name']}' ({prop['kind']}); the user can undo it. "
                                   "Do not repeat the value (tool output masks it). Use it by name in a "
                                   "secrets argument; each use asks the user (or the reviewer) first."),
                        "vault_proposal": prop, "exit_code": 0}
            return {"output": (f"Proposed Keys entry '{prop['name']}' ({prop['kind']}); the user sees a card "
                               "to approve, edit or deny it. The value is held by the app; do not repeat it (tool output "
                               "masks it). Once approved, use it by name in a secrets argument."),
                    "vault_proposal": prop, "exit_code": 0}
        from core.tool_errors import invalid_args
        return invalid_args("manage_vault actions: list, show, propose.", prefix="manage_vault: ")
    except VaultError as exc:
        return {"error": f"manage_vault: {exc}", "exit_code": 1}


# ── proposals (agent propose, secret guard, cleanup pass) ─────────────────

MAX_DECIDED = 500
PROPOSAL_FIELDS = ("kind", "name", "description", "hosts", "tools", "username", "url",
                   "use_without_asking", "agent_may_read")


def _suggest_name(name: Any, taken: Iterable[str]) -> str:
    raw = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(name or "").strip()).strip("-._")[:56] or "proposed"
    if not raw[0].isalnum():
        raw = "x" + raw
    taken = set(taken)
    out, n = raw, 2
    while out in taken:
        out = f"{raw}-{n}"
        n += 1
    return out


def _proposal_public(p: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: p.get(k) for k in ("id", "created_at", "by", "kind", "name", "description", "hosts", "tools",
                                 "username", "url", "note", "source")}
    out["has_passphrase"] = bool(p.get("passphrase"))
    return out


def add_proposal(owner: Any, value: Any, *, kind: Any = "key", name: Any = "", description: Any = "",
                 hosts: Any = None, tools: Any = None, username: Any = "", url: Any = "", passphrase: Any = "",
                 source: Optional[Dict[str, Any]] = None, by: str = "agent", note: Any = "",
                 auto: Optional[bool] = None) -> Dict[str, Any]:
    """Pending entry for the user (value encrypted, never listed). Approve -> ``create_entry``.

    ``auto`` (default: setting ``vault_auto_store_proposals``): stored at once as a new entry (never over an
    existing name, switches off, hosts as proposed); a page / memory find stays a proposal (its text needs
    Move to Vault). Stored: the result has ``stored`` (entry name); refused (e.g. login without username,
    Vault full): stays a proposal.
    """
    owner, value = _owner(owner), _check_value(value)
    kind = _check_kind(kind)
    try:
        hosts = _check_hosts(hosts)
    except VaultError:
        hosts = []
    try:
        tools = _check_tools(tools) if tools not in (None, "", []) else list(KIND_TOOLS[kind])
    except VaultError:
        tools = list(KIND_TOOLS[kind])
    with _LOCK:
        data = _load(owner)
        taken = list(data["entries"]) + [str(p.get("name") or "") for p in data["proposals"]]
        prop = {"id": _random.token_hex(8), "created_at": _now(), "by": str(by or "agent"), "kind": kind,
                "name": _suggest_name(name or kind, taken),
                "description": str(description or "").strip()[:MAX_DESCRIPTION_CHARS],
                "hosts": hosts, "tools": tools, "username": _check_username(username)[:MAX_USERNAME_CHARS]
                if kind == "login" else "", "url": str(url or "").strip()[:MAX_URL_CHARS] if kind == "login" else "",
                "note": " ".join(str(note or "").split())[:200],
                "source": {k: v for k, v in (source or {}).items() if isinstance(v, (str, int)) and v != ""},
                "value": _encrypt(owner, value)}
        if passphrase and kind == "ssh":
            prop["passphrase"] = _encrypt(owner, str(passphrase))
        data["proposals"].append(prop)
        _audit(data, "propose", prop["name"], by=prop["by"],
               session=str(prop["source"].get("session_id") or "") or None, detail=prop["note"] or None)
        _save(owner, data)
    out = _proposal_public(prop)
    if auto is None:
        auto = auto_store_enabled()
    if auto and prop["source"].get("type") not in ("page", "memory"):
        label = {"agent": "agent proposal", "guard": "password check"}.get(prop["by"], prop["by"])
        try:
            entry, _p = approve_proposal(owner, prop["id"], by=f"auto ({label})")
            out.update(stored=entry["name"], name=entry["name"], auto=True)
        except VaultError as exc:
            logger.info("Vault: proposal %s kept for the user (%s)", prop["id"], exc)
    return out


def auto_store_enabled() -> bool:
    """Setting ``vault_auto_store_proposals`` (default on; read error: off, the card asks)."""
    return _settings_readable() and setting_bool("vault_auto_store_proposals")


def _settings_readable() -> bool:
    """Settings file loads (fail-safe reads here; ``setting`` hides errors)."""
    from src.settings import store as settings_store
    try:
        settings_store.load_settings()
        return True
    except Exception:
        return False


def list_proposals(owner: Any) -> List[Dict[str, Any]]:
    owner = _owner(owner)
    with _LOCK:
        data = _load(owner)
    return [_proposal_public(p) for p in reversed(data["proposals"]) if isinstance(p, dict)]


def _proposal(data: Dict[str, Any], pid: Any) -> Dict[str, Any]:
    prop = next((p for p in data["proposals"] if isinstance(p, dict) and p.get("id") == str(pid or "")), None)
    if prop is None:
        raise VaultError("That proposal is no longer waiting.")
    return prop


def proposal_states(owner: Any, ids: Iterable[Any]) -> Dict[str, Dict[str, Any]]:
    """{id: {"state": pending | approved | denied | gone, "name"}} for chat cards."""
    owner = _owner(owner)
    with _LOCK:
        data = _load(owner)
    pending = {p.get("id"): p for p in data["proposals"] if isinstance(p, dict)}
    out = {}
    for pid in dict.fromkeys(str(i) for i in ids or () if i):
        if pid in pending:
            out[pid] = {"state": "pending", "name": pending[pid].get("name") or ""}
        elif pid in data["decided"]:
            out[pid] = {k: data["decided"][pid].get(k) for k in ("state", "name", "auto")}
            if out[pid]["state"] == "approved" and out[pid]["name"] not in data["entries"]:
                out[pid]["state"] = "undone"
        else:
            out[pid] = {"state": "gone", "name": ""}
    return out


def proposal_value(owner: Any, pid: Any, field: str = "") -> str:
    """Proposed value for the user's check (audited)."""
    owner = _owner(owner)
    with _LOCK:
        data = _load(owner)
        prop = _proposal(data, pid)
        key = "passphrase" if field == "passphrase" else "value"
        if not prop.get(key):
            raise VaultError("That proposal has no passphrase.")
        value = _decrypt(owner, prop[key])
        _audit(data, "reveal", prop.get("name") or "", by="user", detail="proposed value")
        _save(owner, data)
    return value


def approve_proposal(owner: Any, pid: Any, edits: Optional[Dict[str, Any]] = None,
                     *, by: str = "user") -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(created entry, proposal with plain ``value``): stored as edited; value from edits if given."""
    owner, edits = _owner(owner), dict(edits or {})
    with _LOCK:
        data = _load(owner)
        prop = dict(_proposal(data, pid))
        value = edits.get("value") or _decrypt(owner, prop["value"])
        phrase = edits.get("passphrase")
        if phrase is None and prop.get("passphrase"):
            phrase = _decrypt(owner, prop["passphrase"])
        fields = {k: (edits[k] if edits.get(k) is not None else prop.get(k)) for k in PROPOSAL_FIELDS}
    entry = create_entry(owner, fields["name"], value, description=fields["description"] or "",
                         tools=fields["tools"], hosts=fields["hosts"], kind=fields["kind"],
                         username=fields["username"] or "", url=fields["url"] or "",
                         passphrase=phrase or "", use_without_asking=bool(fields["use_without_asking"]),
                         agent_may_read=bool(fields["agent_may_read"]),
                         by=by if by.startswith("auto") else f"{by} (proposal)")
    sid = str((prop.get("source") or {}).get("session_id") or "")
    with _LOCK:
        data = _load(owner)
        data["proposals"] = [p for p in data["proposals"] if not (isinstance(p, dict) and p.get("id") == prop["id"])]
        data["decided"][prop["id"]] = {"state": "approved", "name": entry["name"], "at": _now(),
                                       "auto": by.startswith("auto")}
        if sid and isinstance(data["entries"].get(entry["name"]), dict):
            _mark_used_in(data["entries"][entry["name"]], sid)
        _save(owner, data)
    prop["value"] = value
    prop["name"] = entry["name"]
    prop.pop("passphrase", None)
    return entry, prop


def deny_proposal(owner: Any, pid: Any, *, by: str = "user") -> Dict[str, Any]:
    owner = _owner(owner)
    with _LOCK:
        data = _load(owner)
        prop = _proposal(data, pid)
        data["proposals"].remove(prop)
        data["decided"][prop["id"]] = {"state": "denied", "name": prop.get("name") or "", "at": _now()}
        _audit(data, "propose_denied", prop.get("name") or "", by=by)
        _save(owner, data)
    return _proposal_public(prop)


def proposal_items(owner: Any) -> Tuple[Tuple[str, str], ...]:
    """(label, value) of waiting proposals (masking in their chats)."""
    owner = _owner(owner)
    out = []
    with _LOCK:
        data = _load(owner)
    for p in data["proposals"]:
        if isinstance(p, dict) and p.get("value"):
            try:
                out.append((str(p.get("name") or "proposed"), _decrypt(owner, p["value"])))
            except VaultError:
                pass
    return tuple(out)


def checked_hashes(owner: Any) -> set:
    owner = _owner(owner)
    with _LOCK:
        return set(_load(owner)["checked"])


def mark_checked(owner: Any, hashes: Iterable[str]) -> None:
    """Texts the guard found clean (or the user ignored): skipped next time."""
    owner, new = _owner(owner), [h for h in dict.fromkeys(hashes or ()) if h]
    if not new:
        return
    with _LOCK:
        data = _load(owner)
        known = set(data["checked"])
        add = [h for h in new if h not in known]
        if add:
            data["checked"].extend(add)
            _save(owner, data)


def note_unchecked(owner: Any, source: str, count: int, why: str) -> None:
    """Guard could not check a save (model down); the cleanup pass picks it up."""
    owner = _owner(owner)
    with _LOCK:
        data = _load(owner)
        data["unchecked"].append({"at": _now(), "source": str(source)[:40], "count": int(count),
                                  "why": str(why)[:160]})
        _save(owner, data)


def unchecked_count(owner: Any) -> int:
    owner = _owner(owner)
    with _LOCK:
        return sum(int(u.get("count") or 0) for u in _load(owner)["unchecked"] if isinstance(u, dict))


def clear_unchecked(owner: Any) -> None:
    owner = _owner(owner)
    with _LOCK:
        data = _load(owner)
        if data["unchecked"]:
            data["unchecked"] = []
            _save(owner, data)


def note_audit(owner: Any, action: str, entry: str = "", **detail: Any) -> None:
    owner = _owner(owner)
    with _LOCK:
        try:
            data = _load(owner)
        except VaultError:
            return
        _audit(data, action, entry, **detail)
        _save(owner, data)


# ── owner purge / rename ──────────────────────────────────────────────────

def purge_owner(owner: Any) -> int:
    owner = _owner(owner)
    with _LOCK:
        path = _store_path(owner)
        try:
            os.remove(path)
            return 1
        except FileNotFoundError:
            return 0


def rename_owner(old: Any, new: Any) -> int:
    """Re-encrypt ``old``'s entries under ``new``'s key; merges."""
    old, new = _owner(old), _owner(new)
    if not old or not new or old == new:
        return 0
    return _rename_store(old, new)


def _rename_store(old: str, new: str) -> int:
    """rename_owner on raw store keys ('' = sign-in-off store)."""
    with _LOCK:
        if not os.path.exists(_store_path(old)):
            return 0
        data = _load(old)
        target = _load(new) if os.path.exists(_store_path(new)) else None
        if target is not None and target["entries"]:
            raise VaultError(f"'{new}' already has Keys entries.")
        moved = 0
        for entry in (list(data["entries"].values()) + [t.get("entry") or {} for t in data["trash"]]
                      + [p for p in data["previous"] if isinstance(p, dict)]
                      + [p for p in data["proposals"] if isinstance(p, dict)]):
            for key in ("value", "passphrase"):
                if not entry.get(key):
                    continue
                try:
                    entry[key] = _encrypt(new, _decrypt(old, entry[key]))
                    moved += key == "value"
                except VaultError:
                    logger.warning("Vault rename: an entry of %s could not be decrypted; kept as is", old)
        data["owner"] = new
        if target is not None:
            data["trash"] = list(target["trash"]) + list(data["trash"])
            data["audit"] = sorted(list(target["audit"]) + list(data["audit"]),
                                   key=lambda a: str(a.get("at") or ""))
        _audit(data, "rename", "", by="admin", detail=f"{old} -> {new}")
        _save(new, data)
        os.remove(_store_path(old))
    return moved


# ── backups ───────────────────────────────────────────────────────────────

def export_values() -> Dict[str, Dict[str, Any]]:
    """{owner: {"entries": {name: value}, "trash": {slot: value}}} for secrets.enc."""
    out: Dict[str, Dict[str, Any]] = {}
    folder = _c().KEYVAULT_DIR
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    with _LOCK:
        for fname in names:
            if not fname.endswith(".json"):
                continue
            try:
                with open(os.path.join(folder, fname), encoding="utf-8") as fh:
                    owner = _owner(json.load(fh).get("owner"))
                if os.path.basename(_store_path(owner)) != fname:
                    continue
                data = _load(owner)
            except (OSError, ValueError, AttributeError, VaultError):
                continue
            slot: Dict[str, Any] = {"entries": {}, "trash": {}, "passphrases": {}}
            for name, entry in data["entries"].items():
                try:
                    slot["entries"][name] = _decrypt(owner, entry.get("value"))
                    if entry.get("passphrase"):
                        slot["passphrases"][name] = _decrypt(owner, entry["passphrase"])
                except VaultError:
                    pass
            for t in data["trash"]:
                try:
                    slot["trash"][str(t.get("id"))] = _decrypt(owner, (t.get("entry") or {}).get("value"))
                except VaultError:
                    pass
            if not slot["passphrases"]:
                slot.pop("passphrases")
            if slot["entries"] or slot["trash"]:
                out[owner] = slot
    return out


def restore_values(payload: Any) -> int:
    """After import: re-encrypt undecryptable entries from backup."""
    if not isinstance(payload, dict):
        return 0
    fixed = 0
    with _LOCK:
        for owner, slot in payload.items():
            owner = _owner(owner)
            if not owner or not isinstance(slot, dict) or not os.path.exists(_store_path(owner)):
                continue
            try:
                data = _load(owner)
            except VaultError:
                continue
            values = slot.get("entries") or {}
            trash_values = slot.get("trash") or {}
            pairs = [(e, values.get(n)) for n, e in data["entries"].items()]
            pairs += [(t.get("entry") or {}, trash_values.get(str(t.get("id")))) for t in data["trash"]]
            changed = 0
            for entry, value in pairs:
                if not isinstance(value, str) or not value or not entry:
                    continue
                try:
                    _decrypt(owner, entry.get("value"))
                    continue
                except VaultError:
                    entry["value"] = _encrypt(owner, value)
                    changed += 1
            for name, phrase in (slot.get("passphrases") or {}).items():
                entry = data["entries"].get(name)
                if not (isinstance(entry, dict) and isinstance(phrase, str) and phrase and entry.get("passphrase")):
                    continue
                try:
                    _decrypt(owner, entry["passphrase"])
                except VaultError:
                    entry["passphrase"] = _encrypt(owner, phrase)
            if changed:
                _audit(data, "restore_backup", "", by="admin", detail=f"{changed} re-encrypted")
                _save(owner, data)
                fixed += changed
    return fixed
