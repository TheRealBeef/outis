"""Email MCP blocked-sender list."""

import email
import email.header
import email.utils
import json
from pathlib import Path
from datetime import datetime
from .config import DATA_DIR, _current_owner, _normalize_fixture_account_selector


def _blocked_senders_file() -> Path:
    return DATA_DIR / "email_blocked_senders.json"


def _normalize_email_address(value: str | None) -> str:
    name, addr = email.utils.parseaddr(str(value or ""))
    return (addr or name or str(value or "")).strip().lower()


def _blocked_senders_payload() -> dict:
    path = _blocked_senders_file()
    if not path.exists():
        return {"owners": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"owners": {}}
    if not isinstance(raw, dict):
        return {"owners": {}}
    owners = raw.get("owners")
    if not isinstance(owners, dict):
        raw["owners"] = {}
    return raw


def _write_blocked_senders_payload(payload: dict) -> None:
    path = _blocked_senders_file()
    from core.atomic_io import atomic_write_text
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(str(path), json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def _blocked_sender_entries(owner: str | None = None) -> list[dict]:
    payload = _blocked_senders_payload()
    owner_key = str(owner or _current_owner() or "default").strip() or "default"
    entries = payload.get("owners", {}).get(owner_key, [])
    return entries if isinstance(entries, list) else []


def _blocked_sender_set(owner: str | None = None) -> set[str]:
    out = set()
    for entry in _blocked_sender_entries(owner):
        if isinstance(entry, dict):
            addr = _normalize_email_address(entry.get("sender"))
        else:
            addr = _normalize_email_address(str(entry))
        if addr:
            out.add(addr)
    return out


def _sender_is_blocked(sender: str | None, owner: str | None = None) -> bool:
    addr = _normalize_email_address(sender)
    return bool(addr and addr in _blocked_sender_set(owner))


def _add_blocked_sender(sender: str, reason: str = "", account: str | None = None) -> tuple[bool, str]:
    addr = _normalize_email_address(sender)
    if not addr or "@" not in addr:
        return False, "No valid sender email address provided."
    owner_key = str(_current_owner() or "default").strip() or "default"
    payload = _blocked_senders_payload()
    owners = payload.setdefault("owners", {})
    entries = owners.setdefault(owner_key, [])
    if not isinstance(entries, list):
        entries = []
        owners[owner_key] = entries
    for entry in entries:
        if isinstance(entry, dict) and _normalize_email_address(entry.get("sender")) == addr:
            return False, f"{addr} is already blocked."
    entries.append({
        "sender": addr,
        "reason": str(reason or "").strip(),
        "account": str(account or "").strip(),
        "created_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
    })
    _write_blocked_senders_payload(payload)
    return True, f"Blocked sender {addr}."


def _list_blocked_senders(account: str | None = None) -> dict:
    entries = []
    selector = _normalize_fixture_account_selector(account)
    for entry in _blocked_sender_entries():
        if isinstance(entry, dict):
            sender = _normalize_email_address(entry.get("sender"))
            entry_account = str(entry.get("account") or "").strip()
            if selector and selector not in {
                _normalize_fixture_account_selector(entry_account),
                str(entry_account).strip().lower(),
            }:
                continue
            if sender:
                entries.append({
                    "sender": sender,
                    "reason": str(entry.get("reason") or "").strip(),
                    "account": entry_account,
                    "created_at": str(entry.get("created_at") or "").strip(),
                })
        else:
            sender = _normalize_email_address(str(entry))
            if sender:
                entries.append({"sender": sender, "reason": "", "account": "", "created_at": ""})
    entries.sort(key=lambda item: (item.get("created_at") or "", item.get("sender") or ""), reverse=True)
    return {"success": True, "blocked_senders": entries}


def _unblock_sender(sender: str, account: str | None = None) -> dict:
    addr = _normalize_email_address(sender)
    if not addr or "@" not in addr:
        return {"success": False, "error": "No valid sender email address provided."}
    owner_key = str(_current_owner() or "default").strip() or "default"
    payload = _blocked_senders_payload()
    owners = payload.setdefault("owners", {})
    entries = owners.get(owner_key, [])
    if not isinstance(entries, list):
        entries = []
    selector = _normalize_fixture_account_selector(account)
    kept = []
    removed = []
    for entry in entries:
        entry_sender = _normalize_email_address(entry.get("sender") if isinstance(entry, dict) else str(entry))
        entry_account = str(entry.get("account") or "").strip() if isinstance(entry, dict) else ""
        account_matches = not selector or selector in {
            _normalize_fixture_account_selector(entry_account),
            str(entry_account).strip().lower(),
        }
        if entry_sender == addr and account_matches:
            removed.append(entry)
        else:
            kept.append(entry)
    owners[owner_key] = kept
    if not removed:
        return {"success": False, "error": f"{addr} is not currently blocked."}
    _write_blocked_senders_payload(payload)
    return {"success": True, "sender": addr, "removed": len(removed)}
