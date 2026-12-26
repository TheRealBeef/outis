"""Device sessions for native clients (``Authorization: Device``)."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Iterable, Optional

from src.constants import (DEVICE_NAME_MAX_CHARS, DEVICE_SESSION_IDLE_DAYS, DEVICE_SESSION_TOUCH_SECONDS,
                           DEVICE_TOKEN_PREFIX_LEN)

AUTH_SCHEME = "device"
AUTH_KIND = "device"
_TOKEN_MIN_LEN = 32
_TOKEN_MAX_LEN = 128


def _now() -> datetime:
    from core.database import utcnow_naive
    return utcnow_naive()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_from_header(value: Optional[str]) -> Optional[str]:
    """Token from ``Authorization: Device`` header, else None."""
    raw = str(value or "").strip()
    scheme, _, rest = raw.partition(" ")
    if scheme.lower() != AUTH_SCHEME:
        return None
    token = rest.strip()
    if not (_TOKEN_MIN_LEN <= len(token) <= _TOKEN_MAX_LEN) or " " in token:
        return None
    return token


def is_device_header(value: Optional[str]) -> bool:
    return str(value or "").strip().lower().startswith(AUTH_SCHEME + " ")


def _clip(value, fallback: str = "") -> str:
    from core.text_clip import one_line
    text = one_line(value or "")[:DEVICE_NAME_MAX_CHARS]
    return text or fallback


def _expired(row, now: datetime) -> bool:
    seen = row.last_seen_at or row.created_at
    return seen is None or now - seen > timedelta(days=DEVICE_SESSION_IDLE_DAYS)


def issue(owner: str, *, name: str = "", platform: str = "", app_version: str = "",
          ip: str = "") -> tuple[str, str]:
    """Create session for ``owner``. Returns ``(device_id, token)``; token never stored."""
    from core.database import DeviceSession, get_db_session
    token = secrets.token_urlsafe(32)
    device_id = uuid.uuid4().hex
    now = _now()
    with get_db_session() as db:
        db.add(DeviceSession(
            id=device_id, owner=owner, name=_clip(name, "Device"), platform=_clip(platform),
            app_version=_clip(app_version), created_at=now, last_seen_at=now, last_ip=_clip(ip) or None,
            token_prefix=token[:DEVICE_TOKEN_PREFIX_LEN], token_hash=hash_token(token)))
    return device_id, token


def authenticate(token: Optional[str], ip: str = "", users: Optional[Iterable[str]] = None) -> Optional[dict]:
    """``{"id", "owner"}`` for live token, else None. Renews session (throttled)."""
    if not token or len(token) < _TOKEN_MIN_LEN:
        return None
    from core.database import DeviceSession, get_db_session
    digest = hash_token(token)
    now = _now()
    with get_db_session() as db:
        rows = (db.query(DeviceSession)
                .filter(DeviceSession.token_prefix == token[:DEVICE_TOKEN_PREFIX_LEN],
                        DeviceSession.revoked_at.is_(None))
                .all())
        row = next((r for r in rows if hmac.compare_digest(r.token_hash, digest)), None)
        if row is None or _expired(row, now):
            return None
        if users is not None and row.owner not in set(users):
            return None
        ip = _clip(ip)
        seen = row.last_seen_at or row.created_at
        if (now - seen).total_seconds() >= DEVICE_SESSION_TOUCH_SECONDS or (ip and ip != row.last_ip):
            row.last_seen_at = now
            if ip:
                row.last_ip = ip
        return {"id": row.id, "owner": row.owner}


def _iso(value: Optional[datetime]) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(value)


def list_devices(owner: str, current_id: Optional[str] = None) -> list[dict]:
    """Owner's live devices, most recent first."""
    from core.database import DeviceSession, get_db_session
    now = _now()
    with get_db_session() as db:
        rows = (db.query(DeviceSession)
                .filter(DeviceSession.owner == owner, DeviceSession.revoked_at.is_(None))
                .all())
        live = [r for r in rows if not _expired(r, now)]
        live.sort(key=lambda r: r.last_seen_at or r.created_at, reverse=True)
        return [{
            "id": r.id, "name": r.name, "platform": r.platform, "app_version": r.app_version,
            "created_at": _iso(r.created_at), "last_seen_at": _iso(r.last_seen_at),
            "last_ip": r.last_ip or "", "current": bool(current_id) and r.id == current_id,
        } for r in live]


_REVOKE_HOOKS: list = []


def on_revoke(hook) -> None:
    if hook not in _REVOKE_HOOKS:
        _REVOKE_HOOKS.append(hook)


def _revoked(device_ids: list[str]) -> None:
    """Drop revoked devices' push subscriptions and WebView cookies."""
    if not device_ids:
        return
    import logging
    log = logging.getLogger(__name__)
    for hook in list(_REVOKE_HOOKS):
        try:
            hook(device_ids)
        except Exception:
            log.warning("Device revoke hook failed", exc_info=True)


def rename(owner: str, device_id: str, name: str) -> Optional[dict]:
    """Rename owner's live device. ``{id, name}`` or None."""
    from core.database import DeviceSession, get_db_session
    now = _now()
    with get_db_session() as db:
        row = (db.query(DeviceSession)
               .filter(DeviceSession.id == device_id, DeviceSession.owner == owner,
                       DeviceSession.revoked_at.is_(None))
               .first())
        if row is None or _expired(row, now):
            return None
        row.name = _clip(name, row.name or "Device")
        db.commit()
        return {"id": row.id, "name": row.name}


def revoke(owner: str, device_id: str) -> bool:
    """Revoke owner's device. False when not theirs or gone."""
    from core.database import DeviceSession, get_db_session
    with get_db_session() as db:
        n = (db.query(DeviceSession)
             .filter(DeviceSession.id == device_id, DeviceSession.owner == owner,
                     DeviceSession.revoked_at.is_(None))
             .update({"revoked_at": _now()}, synchronize_session=False))
    if n:
        _revoked([device_id])
    return bool(n)


def revoke_all(owner: str, except_id: Optional[str] = None) -> int:
    """Revoke all owner's devices but ``except_id``. Returns count."""
    from core.database import DeviceSession, get_db_session
    with get_db_session() as db:
        q = db.query(DeviceSession).filter(DeviceSession.owner == owner, DeviceSession.revoked_at.is_(None))
        if except_id:
            q = q.filter(DeviceSession.id != except_id)
        ids = [row.id for row in q.all()]
        n = int(q.update({"revoked_at": _now()}, synchronize_session=False) or 0)
    _revoked(ids)
    return n
