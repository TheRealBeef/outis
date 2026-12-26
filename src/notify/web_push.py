"""Web Push sender (RFC 8291 / 8292). Sends pass ``check_outbound_url``; 404 / 410 deletes subscription."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import secrets
import struct
import threading
import time
import uuid
from typing import Any, Iterable, Optional
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from src import constants as C

logger = logging.getLogger(__name__)

RECORD_SIZE = 4096
_KEY_LOCK = threading.Lock()
_GONE = (404, 410)


# ── base64url ─────────────────────────────────────────────────────────────

def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64u_decode(text: str) -> bytes:
    raw = str(text or "").strip().replace("+", "-").replace("/", "_").rstrip("=")
    return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))


# ── VAPID key (RFC 8292) ──────────────────────────────────────────────────

def _key_path() -> str:
    return C.WEB_PUSH_VAPID_KEY_FILE


def vapid_private_key() -> ec.EllipticCurvePrivateKey:
    """Server VAPID key; created (0600) on first use."""
    path = _key_path()
    with _KEY_LOCK:
        try:
            with open(path, "rb") as fh:
                return serialization.load_pem_private_key(fh.read(), password=None)
        except FileNotFoundError:
            pass
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(pem)
        logger.info("Web Push: VAPID key created")
        return key


def public_key_bytes(key) -> bytes:
    pub = key.public_key() if hasattr(key, "public_key") else key
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def vapid_public_key() -> str:
    """Application server key for subscribers (base64url, uncompressed P-256, 65 bytes)."""
    return b64u(public_key_bytes(vapid_private_key()))


def _subject() -> str:
    from src.settings.read import setting
    url = str(setting("app_public_url") or "").strip()
    return url if url.startswith("https://") else C.WEB_PUSH_VAPID_SUBJECT


def vapid_authorization(endpoint: str, *, key=None, now: Optional[float] = None,
                        subject: Optional[str] = None) -> str:
    """``Authorization: vapid t=<JWT>, k=<key>`` for ``endpoint`` origin."""
    key = key or vapid_private_key()
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}",
              "exp": int((now if now is not None else time.time()) + 12 * 3600),
              "sub": subject or _subject()}
    header = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{header}.{body}".encode("ascii")
    r, s = decode_dss_signature(key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"vapid t={header}.{body}.{b64u(signature)}, k={b64u(public_key_bytes(key))}"


# ── payload encryption (RFC 8291 / RFC 8188 aes128gcm) ────────────────────

def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def _keys(ecdh_secret: bytes, auth_secret: bytes, ua_public: bytes, as_public: bytes,
          salt: bytes) -> tuple[bytes, bytes]:
    ikm = _hkdf(auth_secret, ecdh_secret, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    return cek, nonce


def _public_key(raw: bytes) -> ec.EllipticCurvePublicKey:
    return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)


def encrypt(plaintext: bytes, ua_public: bytes, auth_secret: bytes, *, salt: Optional[bytes] = None,
            as_private: Optional[ec.EllipticCurvePrivateKey] = None) -> bytes:
    """One aes128gcm record for receiver ``p256dh`` / ``auth``; ``salt`` / ``as_private`` tests only."""
    salt = salt or secrets.token_bytes(16)
    as_private = as_private or ec.generate_private_key(ec.SECP256R1())
    as_public = public_key_bytes(as_private)
    secret = as_private.exchange(ec.ECDH(), _public_key(ua_public))
    cek, nonce = _keys(secret, auth_secret, ua_public, as_public, salt)
    if len(plaintext) + 17 + 86 > RECORD_SIZE:
        raise ValueError("The push payload is too large")
    record = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)
    header = salt + struct.pack("!I", RECORD_SIZE) + bytes([len(as_public)]) + as_public
    return header + record


def decrypt(body: bytes, ua_private: ec.EllipticCurvePrivateKey, auth_secret: bytes) -> bytes:
    """Receiver side; used by tests."""
    salt, idlen = body[:16], body[20]
    as_public = body[21:21 + idlen]
    secret = ua_private.exchange(ec.ECDH(), _public_key(as_public))
    cek, nonce = _keys(secret, auth_secret, public_key_bytes(ua_private), as_public, salt)
    plain = AESGCM(cek).decrypt(nonce, body[21 + idlen:], None)
    return plain.rstrip(b"\x00")[:-1]


# ── subscriptions ─────────────────────────────────────────────────────────

def clean_subscription(endpoint: Any, p256dh: Any, auth: Any) -> tuple[str, str, str]:
    """Check client subscription. ValueError with sentence."""
    url = str(endpoint or "").strip()
    if not url or len(url) > C.WEB_PUSH_ENDPOINT_MAX_CHARS:
        raise ValueError("The push endpoint is missing or too long")
    parts = urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.netloc or parts.username or parts.password:
        raise ValueError("The push endpoint must be an http(s) URL without credentials")
    try:
        key = b64u_decode(p256dh)
        _public_key(key)
    except Exception:
        raise ValueError("p256dh must be the base64url P-256 public key of the subscription") from None
    try:
        secret = b64u_decode(auth)
    except Exception:
        secret = b""
    if len(key) != 65 or len(secret) != 16:
        raise ValueError("p256dh must be 65 bytes and auth 16 bytes (base64url)")
    return url, b64u(key), b64u(secret)


def subscribe(owner: str, endpoint: Any, p256dh: Any, auth: Any, *, device_id: Optional[str] = None) -> str:
    """Store / move / refresh one subscription; returns id."""
    url, key, secret = clean_subscription(endpoint, p256dh, auth)
    from core.database import PushSubscription, SessionLocal
    with SessionLocal() as db:
        row = db.query(PushSubscription).filter(PushSubscription.endpoint == url).first()
        if row is None:
            row = PushSubscription(id=uuid.uuid4().hex, endpoint=url, owner=owner)
            db.add(row)
        row.owner, row.device_id, row.p256dh, row.auth, row.last_error = owner, device_id or None, key, secret, None
        db.flush()
        mine = (db.query(PushSubscription).filter(PushSubscription.owner == owner)
                .order_by(PushSubscription.created_at.desc()).all())
        for old in mine[C.WEB_PUSH_MAX_PER_OWNER:]:
            db.delete(old)
        db.commit()
        return row.id


def unsubscribe(owner: str, endpoint: Any) -> bool:
    from core.database import PushSubscription, SessionLocal
    with SessionLocal() as db:
        n = (db.query(PushSubscription)
             .filter(PushSubscription.owner == owner, PushSubscription.endpoint == str(endpoint or "").strip())
             .delete(synchronize_session=False))
        db.commit()
    return bool(n)


def drop_devices(device_ids: Iterable[str]) -> int:
    """Delete subscriptions of revoked device sessions."""
    ids = [d for d in device_ids if d]
    if not ids:
        return 0
    from core.database import PushSubscription, SessionLocal
    with SessionLocal() as db:
        n = (db.query(PushSubscription).filter(PushSubscription.device_id.in_(ids))
             .delete(synchronize_session=False))
        db.commit()
    return int(n or 0)


def subscriptions(owner: Optional[str]) -> list:
    """``owner`` subscriptions; None (system notice) = admins'."""
    from core.database import PushSubscription, SessionLocal
    with SessionLocal() as db:
        q = db.query(PushSubscription)
        rows = q.filter(PushSubscription.owner == owner).all() if owner else q.all()
        db.expunge_all()
    if owner:
        return rows
    from src.automations.tool_families import owner_may_use_shared_channels
    return [r for r in rows if owner_may_use_shared_channels(r.owner)]


# ── sending ───────────────────────────────────────────────────────────────

def _clip(text: Any, limit: int) -> str:
    from core.text_clip import clip
    return clip(text or "", limit)


def payload(*, source: str, title: str, body: str, feed_id=None, chat_id=None, item_id=None, url=None,
            show_content: bool = True, kind=None) -> dict:
    """Decrypted push message; ``show_content`` False = generic text."""
    out: dict[str, Any] = {"source": source}
    if show_content:
        out["title"] = _clip(title, 200)
        out["body"] = _clip(body, max(0, C.WEB_PUSH_TEXT_MAX_CHARS - len(out["title"])))
    else:
        out["title"], out["body"] = C.WEB_PUSH_HIDDEN_TITLE, C.WEB_PUSH_HIDDEN_BODY
    for key, value in (("id", feed_id), ("chat_id", chat_id), ("item_id", item_id), ("url", url),
                       ("kind", kind)):
        if value not in (None, ""):
            out[key] = value
    return out


def _outbound_ok(url: str) -> tuple[bool, str]:
    from src.notify.notifications import _outbound_ok as check
    return check(url)


def _note(sub_id: str, *, error: Optional[str]) -> None:
    from core.database import PushSubscription, SessionLocal, utcnow_naive
    try:
        with SessionLocal() as db:
            row = db.get(PushSubscription, sub_id)
            if row is not None:
                row.last_error = (error or None) and str(error)[:300]
                if not error:
                    row.last_sent_at = utcnow_naive()
                db.commit()
    except Exception:
        logger.debug("push subscription note failed", exc_info=True)


def _forget(sub_id: str) -> None:
    from core.database import PushSubscription, SessionLocal
    with SessionLocal() as db:
        db.query(PushSubscription).filter(PushSubscription.id == sub_id).delete(synchronize_session=False)
        db.commit()


async def _send_one(client, sub, data: bytes, urgency: str) -> tuple[bool, str]:
    ok, reason = _outbound_ok(sub.endpoint)
    if not ok:
        return False, f"endpoint rejected: {reason}"
    body = encrypt(data, b64u_decode(sub.p256dh), b64u_decode(sub.auth))
    headers = {"TTL": str(C.WEB_PUSH_TTL_SECONDS), "Content-Encoding": "aes128gcm",
               "Content-Type": "application/octet-stream", "Urgency": urgency,
               "Authorization": vapid_authorization(sub.endpoint)}
    resp = await client.post(sub.endpoint, content=body, headers=headers)
    if resp.status_code in _GONE:
        await asyncio.to_thread(_forget, sub.id)
        return False, f"subscription gone (HTTP {resp.status_code}), removed"
    if not resp.is_success:
        return False, f"HTTP {resp.status_code}"
    return True, ""


async def send_to_owner(owner: Optional[str], message: dict, *, urgency: str = "normal") -> tuple[bool, str]:
    """Push to every ``owner`` subscription. Returns ``(any sent, reason)``."""
    import httpx
    subs = await asyncio.to_thread(subscriptions, owner)
    if not subs:
        return False, "No app or browser has subscribed to push"
    data = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    async with httpx.AsyncClient(timeout=C.WEB_PUSH_TIMEOUT_SECONDS) as client:
        async def one(sub):
            try:
                return await _send_one(client, sub, data, urgency)
            except Exception as exc:
                return False, str(exc) or exc.__class__.__name__
        results = await asyncio.gather(*(one(s) for s in subs))
    errors = []
    for sub, (ok, error) in zip(subs, results):
        if "removed" not in error:
            await asyncio.to_thread(_note, sub.id, error=None if ok else error)
        if not ok:
            errors.append(error)
    sent = sum(1 for ok, _ in results if ok)
    if sent:
        return True, ""
    return False, "; ".join(sorted(set(errors)))[:300] or "not sent"
