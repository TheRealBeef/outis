"""Settings > Integrations > Machines (settings key ``machines``; admin only, agent-protected).

MACHINES interface (other features code against this):
- ``names() -> list[str]``: machine names, in the owner's order.
- ``get(name) -> dict | None``: one row ``{name, kind, ssh_target, port, key, notes, mac, wol_broadcast,
  wol_via, run_on_host}`` (``ssh_target`` "" = not reachable over SSH; ``port`` 0 = 22; ``key`` = Keys entry
  of kind ssh; ``mac`` "" = no Wake-on-LAN; ``run_on_host`` = the machine "Run on host" SSH reaches, at most one).
- ``host_machine() -> dict | None``: the ``run_on_host`` row.
- ``all_machines() -> list[dict]``; ``clean_setting(key, value)`` (settings check);
  ``put(row, *, replace=None)`` / ``remove(name)`` (Settings routes only).
- ``valid_session(name) -> bool``: tmux session name rule of the PC-side guard.
No agent tool reads or writes these; the agent never starts a session.
"""
from __future__ import annotations

import ipaddress
import re
from typing import Any, Dict, List, Optional

from src.constants import (CC_SESSION_NAME_RE, MACHINE_KINDS, MACHINE_NAME_RE, MACHINE_NOTES_MAX_CHARS,
                           MACHINE_WOL_BROADCAST_DEFAULT, MACHINE_WOL_VIA, MACHINES_MAX, MACHINES_SETTING)

_NAME = re.compile(MACHINE_NAME_RE)
_SESSION = re.compile(CC_SESSION_NAME_RE)
# user@host; host = DNS name / IPv4 (IPv6 not offered); never a leading "-" (ssh option)
_TARGET = re.compile(r"[a-z_][a-z0-9_.-]{0,31}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,252}[A-Za-z0-9])?")
_ENTRY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_FIELDS = ("name", "kind", "ssh_target", "port", "key", "notes", "mac", "wol_broadcast", "wol_via", "run_on_host")
_RESERVED = ("status", "projects")
_MAC = re.compile(r"[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5}|[0-9a-f]{12}")


def clean_mac(value: Any) -> str:
    """``aa:bb:cc:dd:ee:ff`` or "" (ValueError otherwise)."""
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    if not _MAC.fullmatch(raw):
        raise ValueError("MAC address must be six hex pairs, e.g. 3c:7c:3f:12:34:56")
    digits = raw.replace(":", "").replace("-", "")
    if int(digits[:2], 16) & 1:
        raise ValueError("MAC address must be a machine's own (unicast) address")
    return ":".join(digits[i:i + 2] for i in range(0, 12, 2))


def clean_broadcast(value: Any) -> str:
    """LAN broadcast for the magic packet: 255.255.255.255 or a private / link-local IPv4 ("" = default)."""
    raw = str(value or "").strip()
    if not raw or raw == MACHINE_WOL_BROADCAST_DEFAULT:
        return ""
    try:
        ip = ipaddress.IPv4Address(raw)
    except ValueError:
        raise ValueError("broadcast must be an IPv4 address (your LAN's .255 address or 255.255.255.255)") from None
    if not (ip.is_private or ip.is_link_local) or ip.is_loopback or ip.is_unspecified or ip.is_multicast:
        raise ValueError("broadcast must be a LAN address (private or link-local IPv4)")
    return raw


def _fail(what: str) -> ValueError:
    return ValueError(f"Machines: {what}")


def clean_row(row: Any) -> Dict[str, Any]:
    """One validated row; ValueError with the user message."""
    if not isinstance(row, dict):
        raise _fail("each machine must be an object")
    unknown = set(row) - set(_FIELDS)
    if unknown:
        raise _fail(f"unknown field {sorted(unknown)[0]}")
    name = str(row.get("name") or "").strip().lower()
    if not _NAME.fullmatch(name):
        raise _fail("name must be 1-32 lower-case letters, digits, _ or - (starting with a letter or digit)")
    if name in _RESERVED:
        raise _fail(f"{name} is a reserved word here; pick another name")
    kind = str(row.get("kind") or "other").strip().lower()
    if kind not in MACHINE_KINDS:
        raise _fail(f"kind of {name} must be one of {', '.join(MACHINE_KINDS)}")
    target = str(row.get("ssh_target") or "").strip()
    if target and not _TARGET.fullmatch(target):
        raise _fail(f"SSH target of {name} must be user@host (empty = no SSH)")
    try:
        port = int(row.get("port") or 0)
    except (TypeError, ValueError):
        raise _fail(f"port of {name} must be a number") from None
    if port and not 1 <= port <= 65535:
        raise _fail(f"port of {name} must be 1-65535 (0 = 22)")
    key = str(row.get("key") or "").strip()
    if key and not _ENTRY.fullmatch(key):
        raise _fail(f"Keys entry of {name} must be an entry name (letters, digits, _ . -)")
    notes = str(row.get("notes") or "").strip()
    if len(notes) > MACHINE_NOTES_MAX_CHARS or any(ord(c) < 32 and c not in "\n\t" for c in notes):
        raise _fail(f"notes of {name}: at most {MACHINE_NOTES_MAX_CHARS} characters of plain text")
    try:
        mac = clean_mac(row.get("mac"))
        bcast = clean_broadcast(row.get("wol_broadcast"))
    except ValueError as exc:
        raise _fail(f"{name}: {exc}") from None
    via = str(row.get("wol_via") or "auto").strip().lower()
    if via not in MACHINE_WOL_VIA:
        raise _fail(f"wake sender of {name} must be one of {', '.join(MACHINE_WOL_VIA)}")
    on_host = row.get("run_on_host", False)
    if not isinstance(on_host, bool):
        raise _fail(f"run_on_host of {name} must be true or false")
    return {"name": name, "kind": kind, "ssh_target": target, "port": port, "key": key, "notes": notes,
            "mac": mac, "wol_broadcast": bcast, "wol_via": via, "run_on_host": on_host}


def clean_setting(key: str, value: Any) -> List[Dict[str, Any]]:
    """Settings check for ``machines``: list of rows, unique names."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise _fail("must be a list of machines")
    if len(value) > MACHINES_MAX:
        raise _fail(f"at most {MACHINES_MAX} machines")
    out, seen = [], set()
    for row in value:
        clean = clean_row(row)
        if clean["name"] in seen:
            raise _fail(f"two machines are named {clean['name']}")
        seen.add(clean["name"])
        out.append(clean)
    hosts = [m["name"] for m in out if m["run_on_host"]]
    if len(hosts) > 1:
        raise _fail(f"only one machine can be the Run on host machine ({', '.join(hosts)})")
    return out


def all_machines() -> List[Dict[str, Any]]:
    from src.settings.read import setting
    raw = setting(MACHINES_SETTING)
    try:
        return clean_setting(MACHINES_SETTING, raw)
    except ValueError:
        out = []
        for row in raw if isinstance(raw, list) else []:
            try:
                out.append(clean_row(row))
            except ValueError:
                continue
        return out


def names() -> List[str]:
    return [m["name"] for m in all_machines()]


def get(name: Any) -> Optional[Dict[str, Any]]:
    key = str(name or "").strip().lower()
    return next((m for m in all_machines() if m["name"] == key), None)


def host_machine() -> Optional[Dict[str, Any]]:
    return next((m for m in all_machines() if m["run_on_host"]), None)


def valid_session(name: Any) -> bool:
    return isinstance(name, str) and bool(_SESSION.fullmatch(name))


def put(row: Any, *, replace: Optional[str] = None) -> Dict[str, Any]:
    """Add or change one machine (``replace`` = its old name for a rename)."""
    from src.settings.store import update_settings
    clean = clean_row(row)
    old = str(replace or clean["name"]).strip().lower()

    def mutate(current: dict) -> None:
        nonlocal clean
        rows = clean_setting(MACHINES_SETTING, current.get(MACHINES_SETTING) or [])
        idx = next((i for i, m in enumerate(rows) if m["name"] == old), None)
        if idx is not None and isinstance(row, dict):
            clean = clean_row({**rows[idx], **row})
        if clean["name"] != old and any(m["name"] == clean["name"] for m in rows):
            raise _fail(f"a machine named {clean['name']} already exists")
        if idx is None:
            if replace:
                raise _fail(f"no machine named {old}")
            rows.append(clean)
        else:
            rows[idx] = clean
        current[MACHINES_SETTING] = clean_setting(MACHINES_SETTING, rows)

    update_settings(mutate=mutate)
    return clean


def remove(name: Any) -> bool:
    from src.settings.store import update_settings
    key = str(name or "").strip().lower()
    found = [False]

    def mutate(current: dict) -> None:
        rows = clean_setting(MACHINES_SETTING, current.get(MACHINES_SETTING) or [])
        kept = [m for m in rows if m["name"] != key]
        found[0] = len(kept) != len(rows)
        current[MACHINES_SETTING] = kept

    update_settings(mutate=mutate)
    return found[0]
