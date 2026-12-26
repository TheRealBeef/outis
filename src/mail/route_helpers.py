"""Shared email route helpers."""

import os
import base64
import time
import imaplib
import smtplib
import socket
import ssl
import email as email_mod
import email.header
import email.utils
import json
import re
import html
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
import mimetypes
from pathlib import Path

from fastapi import Query, HTTPException, Request
from pydantic import BaseModel
from typing import Optional, List

from core.deps import _auth_disabled, get_current_user
from core.secret_storage import decrypt as _decrypt
from src.trust.url_safety import OutboundAddressBlocked, connect_outbound_tcp
from src.mail.imap_common import (  # noqa: F401
    account_visible_to_owner as _account_visible_to_owner, decode_header as _decode_header,
    detect_sent_folder as _detect_sent_folder, expunge_only as _expunge_only, extract_text as _extract_text,
    imap_connect, is_body_text, mail_ssl_context, marked_attachment, decoded_text,
    quote_mailbox as _q, root_is_attachment as _root_is_attachment,
)
from src.constants import (
    MAIL_ATTACHMENT_TEXT_EXTENSIONS, MAIL_ATTACHMENT_TEXT_MAX_BYTES, MAIL_PARTIAL_WHOLE_BELOW_BYTES, MAIL_PREFETCH_WHOLE_BYTES,
    MAIL_HEADER_ONLY_MESSAGE_TYPES,
    ZIP_STORED_CONTENT_PREFIXES, ZIP_STORED_CONTENT_TYPES, ZIP_STORED_EXTENSIONS,
)

logger = logging.getLogger(__name__)


class EmailNotConfiguredError(RuntimeError):
    """IMAP call on send-only account (RuntimeError subclass)."""


def _xoauth2_raw(user: str, access_token: str) -> str:
    """SASL XOAUTH2 initial response, unencoded (libs base64 it)."""
    return f"user={user}\x01auth=Bearer {access_token}\x01\x01"


def _xoauth2_bytes(user: str, access_token: str) -> bytes:
    return _xoauth2_raw(user, access_token).encode()


def make_oauth_state(account_id: str, owner: str, client: str = "") -> str:
    """HMAC-signed OAuth state token (CSRF). `client="app"` returns to Android app."""
    import hmac as _hmac, hashlib as _hl, secrets as _sec
    from core.secret_storage import _load_or_create_key
    nonce = _sec.token_hex(16)
    data = {"a": account_id, "o": owner, "n": nonce}
    if client:
        data["c"] = client
    payload = json.dumps(data, separators=(",", ":"))
    sig = _hmac.new(_load_or_create_key(), payload.encode(), _hl.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}|{sig}".encode()).decode()


def verify_oauth_state(state: str) -> dict | None:
    """Verify OAuth state HMAC. Payload dict ({"a", "o", "n"}) or None."""
    import hmac as _hmac, hashlib as _hl
    from core.secret_storage import _load_or_create_key
    try:
        decoded = base64.urlsafe_b64decode(state.encode()).decode()
        payload, sig = decoded.rsplit("|", 1)
        expected = _hmac.new(_load_or_create_key(), payload.encode(), _hl.sha256).hexdigest()
        if not _hmac.compare_digest(sig, expected):
            return None
        return json.loads(payload)
    except Exception:
        return None


def _refresh_google_token(account_id: str) -> str | None:
    """Refresh Google access token and persist it."""
    import httpx
    from core.database import SessionLocal as _SL, EmailAccount as _EA
    from core.secret_storage import encrypt as _enc, decrypt as _dec
    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
    client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        return None
    db = _SL()
    try:
        row = db.get(_EA, account_id)
        if not row or not row.oauth_refresh_token:
            return None
        refresh_token = _dec(row.oauth_refresh_token or "")
        if not refresh_token:
            return None
        resp = httpx.post("https://oauth2.googleapis.com/token", data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        access_token = data["access_token"]
        row.oauth_access_token = _enc(access_token)
        row.oauth_token_expiry = str(int(time.time()) + data.get("expires_in", 3600))
        db.commit()
        return access_token
    except Exception:
        logger.warning(f"Google token refresh failed for account {account_id}")
        return None
    finally:
        db.close()


def _get_valid_google_token(account_id: str, cfg: dict) -> str | None:
    """Valid Google access token; refresh if expired/missing."""
    from core.secret_storage import decrypt as _dec
    access_token = _dec(cfg.get("oauth_access_token") or "")
    expiry_str = cfg.get("oauth_token_expiry") or ""
    if access_token and expiry_str:
        try:
            if int(expiry_str) - 60 > time.time():
                return access_token
        except (ValueError, TypeError):
            pass
    return _refresh_google_token(account_id)


def _smtp_security_mode(cfg: dict) -> str:
    raw = str(cfg.get("smtp_security") or "").strip().lower()
    if raw in {"ssl", "starttls", "none"}:
        return raw
    port = int(cfg.get("smtp_port") or 465)
    if port == 587:
        return "starttls"
    return "ssl"


MailServerAddressBlocked = OutboundAddressBlocked


def _mail_private_blocked(owner: str | None) -> bool:
    """Whether private mail destinations are denied for *owner*. Admin/single-user allowed."""
    if os.getenv("EMAIL_BLOCK_PRIVATE_IPS", "").strip().lower() == "true":
        return True
    if os.getenv("EMAIL_ALLOW_PRIVATE_IPS", "").strip().lower() == "true":
        return False
    from src.trust.security import owner_is_admin_or_single_user

    return not owner_is_admin_or_single_user((owner or "").strip() or None)


def _mail_socket_timeout(timeout):
    return socket._GLOBAL_DEFAULT_TIMEOUT if timeout is None else timeout


class _PolicyIMAP4(imaplib.IMAP4):
    """IMAP4 over policy-checked socket; resolve once (no DNS rebinding)."""

    def __init__(self, host, port, *, block_private: bool, timeout=None):
        self._block_private = block_private
        super().__init__(host, port, timeout=timeout)

    def _create_socket(self, timeout):
        if timeout is not None and not timeout:
            raise ValueError("Non-blocking socket (timeout=0) is not supported")
        return connect_outbound_tcp(
            self.host, self.port, timeout=_mail_socket_timeout(timeout), block_private=self._block_private,
        )

    def starttls(self, ssl_context=None):
        return super().starttls(ssl_context=ssl_context or mail_ssl_context())


class _PolicyIMAP4_SSL(imaplib.IMAP4_SSL):
    """IMAP4_SSL over policy-checked socket; SNI/verify use hostname."""

    def __init__(self, host, port, *, block_private: bool, timeout=None, ssl_context=None):
        self._block_private = block_private
        super().__init__(host, port, ssl_context=ssl_context or mail_ssl_context(), timeout=timeout)

    def _create_socket(self, timeout):
        sock = _PolicyIMAP4._create_socket(self, timeout)
        return self.ssl_context.wrap_socket(sock, server_hostname=self.host)


class _PolicySMTP(smtplib.SMTP):
    """SMTP over connect_outbound_tcp socket (see _PolicyIMAP4)."""

    def __init__(self, host="", port=0, *, block_private: bool, **kwargs):
        self._block_private = block_private
        super().__init__(host, port, **kwargs)

    def _get_socket(self, host, port, timeout):
        if timeout is not None and not timeout:
            raise ValueError("Non-blocking socket (timeout=0) is not supported")
        return connect_outbound_tcp(
            host, port, timeout=timeout, block_private=self._block_private,
            source_address=self.source_address,
        )

    def starttls(self, *, context=None):
        return super().starttls(context=context or mail_ssl_context())


class _PolicySMTP_SSL(smtplib.SMTP_SSL):
    """SMTP_SSL over policy-checked socket; SNI/verify use hostname."""

    def __init__(self, host="", port=0, *, block_private: bool, **kwargs):
        self._block_private = block_private
        kwargs["context"] = kwargs.get("context") or mail_ssl_context()
        super().__init__(host, port, **kwargs)

    def _get_socket(self, host, port, timeout):
        sock = _PolicySMTP._get_socket(self, host, port, timeout)
        return self.context.wrap_socket(sock, server_hostname=self._host)


def _send_smtp_message(cfg: dict, from_addr: str, recipients: list[str], message: str | bytes, timeout: int = 30) -> None:
    """SMTP send with configured transport security."""
    host = cfg["smtp_host"]
    if not host:  # No account / receive-only: typed error, never a bare connect
        raise EmailNotConfiguredError(f"SMTP is not configured for account {cfg.get('account_name') or 'default'!r}")
    port = int(cfg.get("smtp_port") or 465)
    user = cfg.get("smtp_user") or ""
    password = cfg.get("smtp_password") or ""

    def _auth_smtp(smtp):
        if cfg.get("oauth_provider") == "google":
            token = _get_valid_google_token(cfg.get("account_id"), cfg)
            if not token:
                raise RuntimeError("Google OAuth token unavailable — reconnect the account")
            smtp.ehlo()
            smtp.auth("XOAUTH2", lambda challenge=None: _xoauth2_raw(user, token), initial_response_ok=True)
        elif user and password:
            smtp.login(user, password)

    security = _smtp_security_mode(cfg)
    block_private = _mail_private_blocked(cfg.get("owner"))

    if security == "ssl":
        with _PolicySMTP_SSL(host, port, timeout=timeout, block_private=block_private) as smtp:
            _auth_smtp(smtp)
            smtp.sendmail(from_addr, recipients, message)
        return

    with _PolicySMTP(host, port, timeout=timeout, block_private=block_private) as smtp:
        if security == "starttls":
            smtp.starttls()
        _auth_smtp(smtp)
        smtp.sendmail(from_addr, recipients, message)


def _friendly_email_auth_error(protocol: str, host: str, error: object) -> str:
    """Clearer setup error for known provider auth policies."""
    raw = str(error or "")
    lower = raw.lower()
    host_lower = (host or "").lower()
    microsoft_host = any(
        marker in host_lower
        for marker in (
            "outlook.office365.com",
            "smtp.office365.com",
            "office365.com",
            "outlook.com",
            "hotmail.com",
            "live.com",
        )
    )
    microsoft_basic_auth_failure = (
        "5.7.139" in lower
        or "basic authentication is disabled" in lower
        or ("authenticate failed" in lower and microsoft_host)
        or ("authentication unsuccessful" in lower and microsoft_host)
    )
    if microsoft_basic_auth_failure:
        return (
            "Microsoft no longer accepts normal mailbox passwords for "
            "Outlook/Office 365 IMAP/SMTP in most accounts. Outis "
            "does not support Microsoft OAuth/Graph mail yet, so Outlook "
            "accounts cannot be added with this password form."
        )
    return raw[:200]


_IMAP_ABORT = imaplib.IMAP4.abort


def _mail_connection_test_error(protocol: str, host: str, error: BaseException) -> str:
    """User-facing connection-test failure; category only, never peer bytes."""
    if isinstance(error, MailServerAddressBlocked):
        return f"{protocol} server address is not allowed by this server's network policy"
    if isinstance(error, (_IMAP_ABORT, smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected)):
        return f"{protocol} server did not respond like an {protocol} server"
    if isinstance(error, ssl.SSLCertVerificationError):
        return (f"{protocol} server's certificate could not be verified. If it is your own server with a "
                "self-signed certificate, point OUTIS_MAIL_CA_FILE at that certificate")
    if isinstance(error, ssl.SSLError):
        return f"{protocol} TLS handshake failed; check the port and security setting"
    if isinstance(error, (socket.timeout, TimeoutError)):
        return f"{protocol} connection timed out"
    if isinstance(error, ConnectionRefusedError):
        return f"{protocol} connection refused"
    if isinstance(error, socket.gaierror):
        return f"{protocol} server name could not be resolved"
    if isinstance(error, OSError) and not isinstance(error, smtplib.SMTPException):
        return f"{protocol} connection failed"
    return _friendly_email_auth_error(protocol, host, error)


# Safe error category; never raw server bytes
_MAIL_AUTH_MARKERS = ("authenticationfailed", "authentication failed", "invalid credentials",
                      "login failed", "authenticate failed", "[auth]", "auth failed")
_MAIL_FOLDER_MARKERS = ("nonexistent", "trycreate", "doesn't exist", "does not exist", "no such mailbox",
                        "unknown mailbox", "mailbox not found", "illegal in state auth")
_IMAP_RESPONSE_CODE = re.compile(r"\[([A-Z][A-Z0-9-]{1,30})")


def _mail_error(error: BaseException, folder: str | None = None) -> str:
    """'Mail operation failed: <category>' for failed IMAP/SMTP call."""
    head = "Mail operation failed"
    if isinstance(error, EmailNotConfiguredError):
        return f"{head}: no email account configured"
    if isinstance(error, MailServerAddressBlocked):
        return f"{head}: server address not allowed by this server's network policy"
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return f"{head}: authentication failed"
    if isinstance(error, smtplib.SMTPResponseException):
        return f"{head}: server refused: {error.smtp_code}"
    if isinstance(error, (socket.timeout, TimeoutError, ConnectionError, socket.gaierror, ssl.SSLError,
                          smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, _IMAP_ABORT)):
        return f"{head}: server unreachable or timed out"
    if isinstance(error, imaplib.IMAP4.error):
        text = str(error)
        lower = text.lower()
        if any(m in lower for m in _MAIL_AUTH_MARKERS):
            return f"{head}: authentication failed"
        if any(m in lower for m in _MAIL_FOLDER_MARKERS):
            return f"{head}: folder {folder!r} not found" if folder else f"{head}: folder not found"
        code = _IMAP_RESPONSE_CODE.search(text)
        return f"{head}: server refused: {code.group(1)}" if code else f"{head}: server refused the command"
    if isinstance(error, OSError) and not isinstance(error, smtplib.SMTPException):
        return f"{head}: server unreachable or timed out"
    return f"{head} ({type(error).__name__})"


def _strip_think(text: str) -> str:
    """Strip think blocks; prose-strip only after real `<think>` tag."""
    if not text:
        return ""
    from src.models.text_helpers import strip_think as _central, _THINK_TAG_RE
    had_think = bool(_THINK_TAG_RE.search(text))
    return _central(text, prose=had_think, prompt_echo=True)


import re as _re_reply
_REPLY_OPEN_RE = _re_reply.compile(r"<<<\s*(?:REPLY|SUMMARY|OUTPUT)\s*>>+", _re_reply.I)
_REPLY_CLOSE_RE = _re_reply.compile(r"<<<\s*END\s*>>+", _re_reply.I)
_REPLY_ROLE_MARKER_RE = _re_reply.compile(r"</?\|(?:assistant|assistan|user|system|tool)\|>?|</\|end\|>?", _re_reply.I)
_SUMMARY_BULLET_RE = _re_reply.compile(r"^(?:[-*\u2022]\s+|\d+[.)]\s+)")


def _extract_reply(text: str) -> str:
    """Final reply: <<<REPLY>>> region, think-stripped."""
    if not text:
        return ""
    t = text
    m = _REPLY_OPEN_RE.search(t)
    if m:
        rest = t[m.end():]
        c = _REPLY_CLOSE_RE.search(rest)
        t = rest[:c.start()] if c else rest
    t = _REPLY_OPEN_RE.sub("", t)
    t = _REPLY_CLOSE_RE.sub("", t)
    t = _REPLY_ROLE_MARKER_RE.sub("", t)
    return _strip_think(t).strip()


def _build_email_summary_messages(sender: str, subject: str, body_for_llm: str) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "You are an email summarizer. Format: 1-3 short bullet points "
                "(use '- '). Cover: main point, action items, deadlines. If the "
                "email has attachments (marked '--- ATTACHMENTS ---'), USE THEIR "
                "CONTENTS - pull invoice totals, deadlines, key clauses, concrete "
                "numbers/dates from PDFs/docs into the bullets. Be terse.\n\n"
                "OUTPUT FORMAT: Put ONLY the bullet points between these exact "
                "markers, each on its own line:\n"
                "<<<SUMMARY>>>\n"
                "- ...\n"
                "<<<END>>>\n"
                "Any reasoning must come BEFORE <<<SUMMARY>>> (ideally inside "
                "<think>...</think>). Only the text between the markers is kept."
            ),
        },
        {
            "role": "user",
            "content": (
                f"From: {sender}\nSubject: {subject}\n\n{body_for_llm[:12000]}"
                "\n\n---\n\nSummarize the email. Output the bullets between "
                "<<<SUMMARY>>> and <<<END>>>."
            ),
        },
    ]


async def _generate_email_summary(
    url: str,
    model: str,
    sender: str,
    subject: str,
    body_for_llm: str,
    *,
    headers: dict | None = None,
    max_tokens: int = 8192,
    timeout: int = 180,
) -> str:
    """Interactive email summary via shared LLM adapter."""
    from src.models.llm_core import llm_call_async

    raw = await llm_call_async(
        url=url,
        model=model,
        messages=_build_email_summary_messages(sender, subject, body_for_llm),
        temperature=0.3,
        max_tokens=max_tokens,
        headers=headers,
        timeout=timeout,
        workload="foreground",
    )
    return _normalize_email_summary(raw)


async def _generate_scheduled_email_summary(
    url: str,
    model: str,
    sender: str,
    subject: str,
    body_for_llm: str,
    *,
    headers: dict | None = None,
    owner: str | None = None,
    max_tokens: int = 8192,
    timeout: int = 180,
) -> str:
    """Scheduled summary via background task candidate chain."""
    from src.models.task_endpoint import task_llm_call_async

    raw = await task_llm_call_async(
        messages=_build_email_summary_messages(sender, subject, body_for_llm),
        fallback_url=url,
        fallback_model=model,
        fallback_headers=headers,
        owner=owner,
        temperature=0.3,
        max_tokens=max_tokens,
        timeout=timeout,
    )
    return _normalize_email_summary(raw)


def _normalize_email_summary(raw) -> str:
    """Stable cache/UI summary from provider output."""
    raw_text = raw or ""
    if _REPLY_OPEN_RE.search(raw_text):
        summary = _extract_reply(raw_text)
        if summary:
            return summary

    cleaned = _strip_think(raw_text).strip()
    bullets = [
        line.strip()
        for line in cleaned.splitlines()
        if _SUMMARY_BULLET_RE.match(line.strip())
    ]
    if bullets:
        return "\n".join(bullets)
    return cleaned.strip()


EMAIL_SUMMARY_ERROR_CODE = "email_summary_unavailable"
EMAIL_SUMMARY_ERROR_MESSAGE = "Failed to summarize"


def _email_summary_failure_log_detail(exc: BaseException) -> str:
    """Provider-failure metadata without exception text."""
    detail = f"type={type(exc).__name__}"
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    if isinstance(status, int):
        detail += f" status={status}"
    return detail


def _apply_email_style_mechanics(text: str) -> str:
    """Enforce writing-style mechanics models often miss."""
    if not text:
        return ""
    return (
        text.replace("—", "--")
        .replace("–", "--")
        .replace("’", "'")
        .replace("‘", "'")
    )


def _require_auth(request: Request) -> str:
    """Reject unauthenticated callers; unconfigured auth = localhost only."""
    u = get_current_user(request)
    if u:
        return u
    if _auth_disabled():
        return ""
    auth_mgr = getattr(request.app.state, "auth_manager", None)
    if auth_mgr is not None and getattr(auth_mgr, "is_configured", False):
        raise HTTPException(401, "Not authenticated")
    client = getattr(request, "client", None)
    host = (client.host if client else "") or ""
    if host in ("127.0.0.1", "::1", "localhost"):
        return ""
    raise HTTPException(401, "Not authenticated")


def require_owner(request: Request, account_id: str | None = Query(None)) -> str:
    """Auth dep; asserts ownership of query `account_id`. Returns owner ("" single-user)."""
    owner = _require_auth(request)
    if account_id:
        _assert_owns_account(account_id, owner)
    return owner


def require_user(request: Request) -> str:
    """Auth only; avoids `require_owner`'s Query clash with path params."""
    return _require_auth(request)


def _assert_owns_account(account_id: str, owner: str) -> None:
    """Reject `account_id` owned by another user; call before IMAP/creds."""
    if not account_id or not owner:
        return
    try:
        from core.database import SessionLocal as _SL, EmailAccount as _EA
        db = _SL()
        try:
            row = db.query(_EA).filter(_EA.id == account_id).first()
            if row is None:
                raise HTTPException(404, "Account not found")
            if not _account_visible_to_owner(row, owner):
                # 404, not 403: no existence leak
                raise HTTPException(404, "Account not found")
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as e:
        # fail closed: 503
        logger.error(f"Account-owner check failed: {e}")
        raise HTTPException(503, "Account check failed")


def _attach_compose_uploads(outer: MIMEMultipart, tokens) -> None:
    """Attach staged upload tokens as MIME parts; missing skipped."""
    if not tokens:
        return
    for token in tokens:
        safe_token = Path(token).name
        path = COMPOSE_UPLOADS_DIR / safe_token
        if not path.exists():
            logger.warning(f"Attachment token not found: {safe_token}")
            continue
        ctype, encoding = mimetypes.guess_type(str(path))
        if ctype is None or encoding is not None:
            ctype = "application/octet-stream"
        maintype, subtype = ctype.split("/", 1)
        with open(path, "rb") as f:
            part = MIMEBase(maintype, subtype)
            part.set_payload(f.read())
        encoders.encode_base64(part)
        original_name = safe_token.split("_", 1)[1] if "_" in safe_token else safe_token
        part.add_header("Content-Disposition", "attachment", filename=original_name)
        outer.attach(part)


def _cleanup_compose_uploads(tokens) -> None:
    """Best-effort unlink of staged uploads."""
    if not tokens:
        return
    for token in tokens:
        try:
            (COMPOSE_UPLOADS_DIR / Path(token).name).unlink(missing_ok=True)
        except Exception:
            pass


from src.constants import DATA_DIR as _DATA_DIR, MAIL_ATTACHMENTS_DIR, SETTINGS_FILE as _SETTINGS_FILE, SCHEDULED_EMAILS_DB
DATA_DIR = Path(_DATA_DIR)
SETTINGS_FILE = Path(_SETTINGS_FILE)
ATTACHMENTS_DIR = Path(MAIL_ATTACHMENTS_DIR)
ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
COMPOSE_UPLOADS_DIR = ATTACHMENTS_DIR / "_compose"
COMPOSE_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
SCHEDULED_DB = Path(SCHEDULED_EMAILS_DB)


OWNER_SCOPED_EMAIL_CACHE_TABLES = {
    "email_summaries",
    "email_ai_replies",
    "email_translations",
    "email_calendar_extractions",
    "email_calendar_tries",
    "email_urgency_alerts",
    "sender_signatures",
}


def email_translation_body_hash(body: str) -> str:
    import hashlib as _hashlib
    normalized = (body or "").strip()
    return _hashlib.sha256(normalized.encode("utf-8", errors="ignore")).hexdigest()


def _email_cache_owner_clause(owner: str = "") -> tuple[str, tuple[str, ...]]:
    owner = (owner or "").strip()
    if owner:
        return "owner = ?", (owner,)
    return "(owner = '' OR owner IS NULL)", ()


def _ensure_sender_signatures_table(conn):
    """Owner-scoped learned sender signatures cache."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sender_signatures (
            from_address TEXT,
            owner TEXT DEFAULT '',
            signature_text TEXT,
            sample_count INTEGER,
            last_built_at TEXT NOT NULL,
            model_used TEXT,
            source TEXT,
            PRIMARY KEY (from_address, owner)
        )
    """)


def attachment_extract_dir(folder: str, uid: str, *, owner: str, account_id: str | None) -> Path:
    """Per-message attachment dir keyed by (owner, account, folder, uid), contained."""
    from src.mail.attachment_paths import attachment_scope_dir

    try:
        return attachment_scope_dir(ATTACHMENTS_DIR, folder, uid, owner=owner, account_id=account_id)
    except ValueError:
        raise HTTPException(400, "Invalid attachment location")


LEGACY_KIND_COLUMN = "odysseus_kind"


def ensure_outis_kind_column(conn) -> bool:
    """Rename legacy kind column to ``outis_kind``. True if changed; caller commits."""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(scheduled_emails)").fetchall()}
    if not cols or "outis_kind" in cols:
        return False
    if LEGACY_KIND_COLUMN in cols:
        conn.execute(f"ALTER TABLE scheduled_emails RENAME COLUMN {LEGACY_KIND_COLUMN} TO outis_kind")
        logger.info("Renamed scheduled_emails.%s to outis_kind", LEGACY_KIND_COLUMN)
    else:
        conn.execute("ALTER TABLE scheduled_emails ADD COLUMN outis_kind TEXT")
    return True


def _init_scheduled_db():
    import sqlite3
    conn = sqlite3.connect(SCHEDULED_DB)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS scheduled_emails (
            id TEXT PRIMARY KEY,
            to_addr TEXT NOT NULL,
            cc TEXT,
            bcc TEXT,
            subject TEXT,
            body TEXT NOT NULL,
            in_reply_to TEXT,
            references_hdr TEXT,
            attachments TEXT,
            send_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            error TEXT,
            owner TEXT DEFAULT '',
            account_id TEXT,
            outis_kind TEXT
        )
    """)
    ensure_outis_kind_column(conn)
    conn.execute("CREATE INDEX IF NOT EXISTS ix_scheduled_emails_owner_status ON scheduled_emails(owner, status)")
    # summary cache; SECURITY: owner-scoped rows
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_summaries (
            message_id TEXT,
            owner TEXT DEFAULT '',
            uid TEXT,
            folder TEXT,
            subject TEXT,
            sender TEXT,
            summary TEXT NOT NULL,
            model_used TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (message_id, owner)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_ai_replies (
            message_id TEXT,
            owner TEXT DEFAULT '',
            uid TEXT,
            folder TEXT,
            reply TEXT NOT NULL,
            model_used TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (message_id, owner)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_translations (
            body_hash TEXT,
            owner TEXT DEFAULT '',
            target_language TEXT DEFAULT 'English',
            uid TEXT,
            folder TEXT,
            subject TEXT,
            sender TEXT,
            translation TEXT,
            same_language INTEGER DEFAULT 0,
            model_used TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (body_hash, owner, target_language)
        )
    """)
    # SECURITY: keyed (message_id, owner); Message-IDs global
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_tags (
            message_id TEXT,
            owner TEXT DEFAULT '',
            account_id TEXT DEFAULT '',
            uid TEXT,
            folder TEXT,
            subject TEXT,
            sender TEXT,
            tags TEXT,
            spam_verdict INTEGER DEFAULT 0,
            spam_reason TEXT,
            moved_to TEXT,
            model_used TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (message_id, owner, account_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_calendar_extractions (
            message_id TEXT,
            owner TEXT DEFAULT '',
            uid TEXT,
            event_uids TEXT DEFAULT '[]',
            events_created INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            PRIMARY KEY (message_id, owner)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_calendar_tries (
            message_id TEXT,
            owner TEXT DEFAULT '',
            tries INTEGER DEFAULT 0,
            error TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (message_id, owner)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_calendar_changes (
            id TEXT PRIMARY KEY,
            owner TEXT NOT NULL DEFAULT '',
            item_id TEXT NOT NULL,
            call TEXT NOT NULL,
            message_id TEXT NOT NULL,
            uid TEXT NOT NULL,
            folder TEXT NOT NULL,
            account_id TEXT NOT NULL DEFAULT '',
            sender TEXT NOT NULL DEFAULT '',
            subject TEXT NOT NULL DEFAULT '',
            why TEXT NOT NULL DEFAULT '',
            mail_at REAL NOT NULL,
            state TEXT NOT NULL,
            run_id TEXT NOT NULL DEFAULT '',
            invitations TEXT NOT NULL DEFAULT '[]',
            at REAL NOT NULL,
            decided_at REAL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS ix_email_calendar_changes_item "
                 "ON email_calendar_changes(owner, item_id, state)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_urgency_alerts (
            message_id TEXT,
            owner TEXT DEFAULT '',
            uid TEXT,
            folder TEXT,
            subject TEXT,
            sender TEXT,
            urgency TEXT,
            reason TEXT,
            alerted INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            PRIMARY KEY (message_id, owner)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_event_seen (
            owner TEXT NOT NULL,
            account_key TEXT NOT NULL,
            folder TEXT NOT NULL,
            message_key TEXT NOT NULL,
            first_seen_at TEXT NOT NULL,
            PRIMARY KEY (owner, account_key, folder, message_key)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_message_index (
            owner TEXT NOT NULL DEFAULT '',
            account_key TEXT NOT NULL DEFAULT '',
            folder TEXT NOT NULL,
            uid TEXT NOT NULL,
            message_id TEXT,
            subject TEXT,
            from_name TEXT,
            from_address TEXT,
            to_text TEXT,
            cc_text TEXT,
            date_iso TEXT,
            date_display TEXT,
            date_epoch REAL DEFAULT 0,
            size INTEGER DEFAULT 0,
            flags TEXT DEFAULT '',
            has_attachments INTEGER DEFAULT 0,
            attachment_names TEXT DEFAULT '',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (owner, account_key, folder, uid)
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS ix_email_message_index_folder_date
        ON email_message_index(owner, account_key, folder, date_epoch DESC)
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS ix_email_message_index_message_id
        ON email_message_index(owner, account_key, message_id)
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_body_preview_cache (
            owner TEXT NOT NULL DEFAULT '',
            account_key TEXT NOT NULL DEFAULT '',
            folder TEXT NOT NULL,
            uid TEXT NOT NULL,
            message_id TEXT,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (owner, account_key, folder, uid)
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS ix_email_body_preview_message_id
        ON email_body_preview_cache(owner, account_key, message_id)
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_attachment_metadata_cache (
            owner TEXT NOT NULL DEFAULT '',
            account_key TEXT NOT NULL DEFAULT '',
            folder TEXT NOT NULL,
            uid TEXT NOT NULL,
            message_id TEXT,
            attachments_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (owner, account_key, folder, uid)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_boundaries (
            message_id TEXT PRIMARY KEY,
            uid TEXT,
            folder TEXT,
            sig_start INTEGER,
            quote_start INTEGER,
            model_used TEXT,
            created_at TEXT NOT NULL,
            turns_json TEXT
        )
    """)
    _ensure_sender_signatures_table(conn)
    conn.commit()
    conn.close()


_init_scheduled_db()


def _load_settings():
    """Saved settings.json object (no defaults)."""
    if SETTINGS_FILE.exists():
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    return {}


def _save_settings(settings):
    """Save via src.settings.store.save_settings."""
    from src.settings.store import save_settings
    save_settings(settings)


def _get_email_config(account_id: str | None = None, owner: str = "") -> dict:
    """IMAP/SMTP config: named account_id only (gone/disabled/hidden = empty, no fallback);
    no account_id = default, then first enabled; none = empty (not set up). SECURITY: pass `owner`."""
    from core.database import SessionLocal as _SL, EmailAccount as _EA

    def _owner_or_matching_legacy_account(query):
        if not owner:
            return query
        from sqlalchemy import and_, or_
        unowned = or_(_EA.owner == None, _EA.owner == "")  # noqa: E711
        same_mailbox = or_(_EA.imap_user == owner, _EA.from_address == owner)
        return query.filter(or_(_EA.owner == owner, and_(unowned, same_mailbox)))

    row = None
    try:
        db = _SL()
        try:
            if account_id:
                row = db.query(_EA).filter(_EA.id == account_id, _EA.enabled == True).first()  # noqa: E712
                # SECURITY: hidden row = not found (callers may skip owner check)
                if row is not None and owner and not _account_visible_to_owner(row, owner):
                    row = None
            # owner-scoped fallback, only when no account is named (named + gone never sends elsewhere)
            if row is None and not account_id:
                q = db.query(_EA).filter(_EA.is_default == True, _EA.enabled == True)  # noqa: E712
                q = _owner_or_matching_legacy_account(q)
                row = q.first()
            if row is None and not account_id:
                q = db.query(_EA).filter(_EA.enabled == True)  # noqa: E712
                q = _owner_or_matching_legacy_account(q)
                row = q.order_by(_EA.created_at.asc()).first()
            if row is not None:
                cfg = {
                    "account_id": row.id,
                    "account_name": row.name,
                    "owner": row.owner or owner or "",
                    "smtp_host": row.smtp_host or "",
                    "smtp_port": int(row.smtp_port or 465),
                    "smtp_security": _smtp_security_mode({"smtp_security": getattr(row, "smtp_security", ""), "smtp_port": row.smtp_port}),
                    "smtp_user": row.smtp_user or "",
                    "smtp_password": _decrypt(row.smtp_password or ""),
                    "imap_host": row.imap_host or "",
                    "imap_port": int(row.imap_port or 993),
                    "imap_user": row.imap_user or "",
                    "imap_password": _decrypt(row.imap_password or ""),
                    "imap_starttls": bool(row.imap_starttls),
                    "from_address": row.from_address or row.imap_user or "",
                    "oauth_provider": row.oauth_provider or "",
                    "oauth_access_token": row.oauth_access_token or "",
                    "oauth_refresh_token": row.oauth_refresh_token or "",
                    "oauth_token_expiry": row.oauth_token_expiry or "",
                    "display_name": row.display_name or "",
                }
                is_oauth = bool(cfg.get("oauth_provider"))
                from src.mail.status import note_state
                note_state(f"smtp:{row.id}", is_oauth or bool(cfg["smtp_host"] and cfg["smtp_user"] and cfg["smtp_password"]),
                           f"SMTP not configured for account {row.name!r}")
                note_state(f"imap:{row.id}", is_oauth or bool(cfg["imap_host"] and cfg["imap_user"] and cfg["imap_password"]),
                           f"IMAP not configured for account {row.name!r}")
                return cfg
        finally:
            db.close()
    except Exception as e:
        logger.debug(f"email_accounts lookup failed: {e}")

    return {
        "account_id": None, "account_name": "", "owner": owner or "",
        "smtp_host": "", "smtp_port": 465, "smtp_security": "ssl", "smtp_user": "", "smtp_password": "",
        "imap_host": "", "imap_port": 993, "imap_user": "", "imap_password": "", "imap_starttls": False,
        "from_address": "",
    }


def _list_email_accounts() -> list[dict]:
    """All enabled accounts, creation order (background loops)."""
    from core.database import SessionLocal as _SL, EmailAccount as _EA
    try:
        db = _SL()
        try:
            rows = (
                db.query(_EA)
                .filter(_EA.enabled == True)  # noqa: E712
                .order_by(_EA.is_default.desc(), _EA.created_at.asc())
                .all()
            )
            return [_get_email_config(r.id) for r in rows]
        finally:
            db.close()
    except Exception as e:
        logger.debug(f"_list_email_accounts failed, returning [default]: {e}")
        return [_get_email_config()]


def _coerce_imap_timeout_seconds(raw: str | None) -> int:
    try:
        value = int(raw or "30")
    except (TypeError, ValueError):
        value = 30
    return max(5, min(value, 300))


_IMAP_TIMEOUT_SECONDS = _coerce_imap_timeout_seconds(os.environ.get("OUTIS_IMAP_TIMEOUT_SECONDS"))


def _open_imap_connection(
    host: str,
    port: int,
    *,
    starttls: bool,
    timeout: int = _IMAP_TIMEOUT_SECONDS,
    owner: str | None = None,
):
    """Open IMAP connection with configured security."""
    port = int(port or 993)
    block_private = _mail_private_blocked(owner)
    if starttls and port != 993:
        conn = _PolicyIMAP4(host, port, timeout=timeout, block_private=block_private)
        try:
            conn.starttls()
        except Exception:
            try:
                conn.shutdown()
            except Exception:
                pass
            raise
    elif port == 993:
        conn = _PolicyIMAP4_SSL(host, port, timeout=timeout, block_private=block_private)
    else:
        conn = _PolicyIMAP4(host, port, timeout=timeout, block_private=block_private)
    try:
        conn.sock.settimeout(timeout)
    except Exception:
        pass
    imaplib._MAXLINE = 50_000_000
    return conn

from src.constants import EMAIL_ACCOUNT_CHECKS_FILE as _ACCOUNT_CHECKS_FILE  # noqa: E402
from src.constants import EMAIL_ACCOUNT_CHECK_SAVE_SECONDS  # noqa: E402
import threading as _threading  # noqa: E402

_ACCOUNT_CHECKS: dict[str, dict] | None = None
_ACCOUNT_CHECKS_LOCK = _threading.Lock()
_ACCOUNT_CHECKS_SAVED_AT = 0.0


def _account_checks() -> dict[str, dict]:
    global _ACCOUNT_CHECKS
    if _ACCOUNT_CHECKS is None:
        loaded: dict[str, dict] = {}
        try:
            with open(_ACCOUNT_CHECKS_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                loaded = {str(k): v for k, v in data.items()
                          if isinstance(v, dict) and isinstance(v.get("ok"), bool)}
        except FileNotFoundError:
            pass
        except Exception:
            logger.debug("email account checks not read", exc_info=True)
        _ACCOUNT_CHECKS = loaded
    return _ACCOUNT_CHECKS


def _save_account_checks(checks: dict[str, dict]) -> None:
    global _ACCOUNT_CHECKS_SAVED_AT
    _ACCOUNT_CHECKS_SAVED_AT = time.time()
    try:
        from core.atomic_io import atomic_write_json
        atomic_write_json(_ACCOUNT_CHECKS_FILE, checks)
    except Exception:
        logger.debug("email account checks not saved", exc_info=True)


def _record_account_check(account_id: str | None, ok: bool, error: str = "") -> None:
    if not account_id:
        return
    entry = {
        "ok": bool(ok),
        "error": "" if ok else str(error or "connection failed"),
        "at": time.time(),
    }
    with _ACCOUNT_CHECKS_LOCK:
        checks = _account_checks()
        old = checks.get(str(account_id)) or {}
        same = old.get("ok") == entry["ok"] and old.get("error") == entry["error"]
        checks[str(account_id)] = entry
        if not same or entry["at"] - _ACCOUNT_CHECKS_SAVED_AT >= EMAIL_ACCOUNT_CHECK_SAVE_SECONDS:
            _save_account_checks(checks)


def _account_check(account_id: str | None) -> dict | None:
    if not account_id:
        return None
    with _ACCOUNT_CHECKS_LOCK:
        return _account_checks().get(str(account_id))


def _forget_account_check(account_id: str | None) -> None:
    with _ACCOUNT_CHECKS_LOCK:
        checks = _account_checks()
        if checks.pop(str(account_id or ""), None) is not None:
            _save_account_checks(checks)


def _imap_connect(account_id: str | None = None, owner: str = "",
                  timeout: int = _IMAP_TIMEOUT_SECONDS):
    return imap_connect(_get_email_config(account_id, owner=owner), timeout=timeout)


def _imap_connect_cfg(cfg: dict, timeout: int = _IMAP_TIMEOUT_SECONDS):
    if not cfg.get("imap_host"):
        raise EmailNotConfiguredError(
            f"IMAP is not configured for account {cfg.get('account_name') or 'default'!r}"
        )
    conn = _open_imap_connection(
        cfg["imap_host"],
        cfg["imap_port"],
        starttls=bool(cfg.get("imap_starttls")),
        timeout=timeout,
        owner=cfg.get("owner"),
    )
    try:
        if cfg.get("oauth_provider") == "google":
            token = _get_valid_google_token(cfg.get("account_id"), cfg)
            if not token:
                raise RuntimeError("Google OAuth token unavailable — reconnect the account in Settings → Integrations")
            conn.authenticate("XOAUTH2", lambda x: _xoauth2_bytes(cfg["imap_user"], token))
        else:
            conn.login(cfg["imap_user"], cfg["imap_password"])
    except Exception:
        # failed auth: close socket (no fd leak)
        try:
            conn.shutdown()
        except Exception:
            pass
        raise
    return conn


from contextlib import contextmanager


_POOL_HOOKS: dict = {"connect": None, "release": None}


@contextmanager
def _imap(account_id: str | None = None, owner: str = ""):
    """IMAP connection for `with` block; pooled when set. SECURITY: pass `owner`."""
    pool_connect = _POOL_HOOKS.get("connect")
    pool_release = _POOL_HOOKS.get("release")
    if pool_connect and pool_release:
        # SECURITY: owner -> per-user pool slot
        try:
            conn, _reused = pool_connect(account_id, owner=owner)
        except TypeError:
            conn, _reused = pool_connect(account_id)
        ok = True
        try:
            yield conn
        except Exception:
            ok = False
            raise
        finally:
            try:
                try:
                    pool_release(account_id, conn, ok=ok, owner=owner)
                except TypeError:
                    pool_release(account_id, conn, ok=ok)
            except Exception:
                pass
        return
    conn = _imap_connect(account_id, owner=owner)
    try:
        yield conn
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def _detect_drafts_folder(conn):
    """Server's Drafts folder name (Gmail "[Gmail]/Drafts", else "Drafts")."""
    candidates = ("Drafts", "[Gmail]/Drafts", "Draft", "INBOX.Drafts")
    try:
        status, folders = conn.list()
        if status != "OK" or not folders:
            return "Drafts"
        names = []
        for f in folders:
            decoded = f.decode() if isinstance(f, bytes) else str(f)
            m = re.search(r'"([^"]*)"\s*$|(\S+)\s*$', decoded)
            if m:
                names.append(m.group(1) or m.group(2))
        for f in folders:
            decoded = f.decode() if isinstance(f, bytes) else str(f)
            if r"\Drafts" in decoded or r"\Draft" in decoded:
                m = re.search(r'"([^"]*)"\s*$|(\S+)\s*$', decoded)
                if m:
                    return m.group(1) or m.group(2)
        for c in candidates:
            if c in names:
                return c
    except Exception:
        pass
    return "Drafts"


def _detect_spam_folder(conn):
    """Server's Junk/Spam folder name, if any."""
    try:
        status, folders = conn.list()
        if status != "OK" or not folders:
            return None
        preferred = None
        fallback = None
        for f in folders:
            decoded = f.decode() if isinstance(f, bytes) else str(f)
            m = re.search(r'"([^"]*)"\s*$|(\S+)\s*$', decoded)
            if not m:
                continue
            name = m.group(1) or m.group(2)
            if r"\Junk" in decoded:
                preferred = name
                break
            low = name.lower()
            if low in ("junk", "spam", "junk mail", "junk e-mail") or low.endswith("/junk") or low.endswith("/spam"):
                fallback = fallback or name
        return preferred or fallback
    except Exception:
        return None


def _imap_move(uid, dest, src="INBOX", account_id: str | None = None, owner: str = ""):
    """Move one IMAP UID src -> dest. True on success."""
    c = None
    try:
        c = _imap_connect(account_id, owner=owner)
        c.select(_q(src))
        status, _ = c.uid("COPY", uid, _q(dest))
        if status != "OK":
            return False
        c.uid("STORE", uid, "+FLAGS", "\\Deleted")
        _expunge_only(c, [uid])
        return True
    except Exception as e:
        logger.warning(f"IMAP move {uid} → {dest} failed: {e}")
        return False
    finally:
        if c:
            try:
                c.logout()
            except Exception:
                pass


def _extract_attachment_text(msg, max_chars: int = 6000) -> str:
    """Readable attachment text blocks, capped at `max_chars`; "" if none."""
    if not msg or not (msg.is_multipart() or _root_is_attachment(msg)):
        return ""
    out_parts: list[str] = []
    total = 0
    import os as _os
    import tempfile as _tempfile
    for part in msg.walk():
        if part.is_multipart():
            continue
        ct = (part.get_content_type() or "").lower()
        if is_body_text(part):
            continue
        filename = part.get_filename() or ""
        if filename:
            try:
                filename = _decode_header(filename)
            except Exception:
                pass
        fname_lower = (filename or "").lower()
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        if len(payload) > MAIL_ATTACHMENT_TEXT_MAX_BYTES:
            continue
        text = ""
        try:
            if ct == "application/pdf" or fname_lower.endswith(".pdf"):
                tmp = _tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                try:
                    tmp.write(payload)
                    tmp.close()
                    from src.documents.text_extract import extract_pdf_text
                    text = extract_pdf_text(tmp.name) or ""
                finally:
                    try:
                        _os.unlink(tmp.name)
                    except Exception:
                        pass
            elif ct.startswith("text/") or fname_lower.endswith(MAIL_ATTACHMENT_TEXT_EXTENSIONS):
                text = payload.decode("utf-8", errors="replace")
        except Exception as e:
            logger.debug(f"attachment-text extract failed for {filename}: {e}")
            continue
        text = (text or "").strip()
        if not text:
            continue
        remaining = max_chars - total
        if remaining <= 0:
            break
        snippet = text[:remaining]
        out_parts.append(f"[Attachment: {filename or 'file'}]\n{snippet}")
        total += len(snippet)
        if total >= max_chars:
            break
    return "\n\n---\n\n".join(out_parts)


def _list_attachments_from_msg(msg):
    """Attachment metadata list for message."""
    attachments = []
    if not (msg.is_multipart() or _root_is_attachment(msg)):
        return attachments
    idx = 0
    for part in msg.walk():
        ct = part.get_content_type()
        is_attached_email = ct == "message/rfc822" and (marked_attachment(part) or part.get_filename())
        if part.is_multipart() and not is_attached_email:
            continue
        if is_body_text(part):
            continue
        filename = part.get_filename()
        if filename:
            filename = _decode_header(filename)
            if ct == "message/rfc822" and not re.search(r"\.[A-Za-z0-9]{1,8}$", filename):
                filename = f"{filename}.eml"
        else:
            ext = "eml" if ct == "message/rfc822" else (ct.split("/")[-1] if "/" in ct else "bin")
            filename = f"attachment_{idx}.{ext}"
        payload = part.get_payload(decode=True)
        if payload is None and ct == "message/rfc822":
            try:
                payload = part.as_bytes()
            except Exception:
                payload = b""
        size = len(payload) if payload is not None else 0
        content_id = (part.get("Content-ID") or "").strip().strip("<>")
        attachments.append({
            "index": idx,
            "filename": filename,
            "content_type": ct,
            "size": size,
            "is_inline": part.get_content_disposition() == "inline",
            "content_id": content_id,
        })
        idx += 1
    return attachments


def _is_likely_signature_image_attachment(att: dict) -> bool:
    """Match reader's inline signature/logo image filter."""
    filename = str((att or {}).get("filename") or "").lower()
    if not re.search(r"\.(png|jpe?g|gif|bmp|svg|webp)$", filename):
        return False
    size = int((att or {}).get("size") or 0)
    if re.search(r"^image\d{3,}\.(png|jpe?g|gif)$", filename):
        return True
    if re.search(r"^(signature|logo|sig|footer|banner)[-_\d]*\.(png|jpe?g|gif|svg)$", filename):
        return True
    return 0 < size < 30 * 1024


def _has_visible_attachments(msg) -> bool:
    """True only for attachments reader shows as chips."""
    return any(
        not _is_likely_signature_image_attachment(att)
        for att in _list_attachments_from_msg(msg)
    )


def _extract_attachment_to_disk(msg, index, target_dir):
    """Extract one attachment to disk; return path."""
    if not (msg.is_multipart() or _root_is_attachment(msg)):
        return None
    idx = 0
    for part in msg.walk():
        ct = part.get_content_type()
        is_attached_email = ct == "message/rfc822" and (marked_attachment(part) or part.get_filename())
        if part.is_multipart() and not is_attached_email:
            continue
        if is_body_text(part):
            continue
        if idx == index:
            filename = part.get_filename()
            if filename:
                filename = _decode_header(filename)
                if ct == "message/rfc822" and not re.search(r"\.[A-Za-z0-9]{1,8}$", filename):
                    filename = f"{filename}.eml"
            else:
                ext = "eml" if ct == "message/rfc822" else (ct.split("/")[-1] if "/" in ct else "bin")
                filename = f"attachment_{idx}.{ext}"
            safe_name = re.sub(r"[^\w\s\-.]", "_", filename).strip()
            payload = part.get_payload(decode=True)
            if payload is None and ct == "message/rfc822":
                try:
                    payload = part.as_bytes()
                except Exception:
                    payload = b""
            if payload is None:
                return None
            target_dir.mkdir(parents=True, exist_ok=True)
            filepath = target_dir / safe_name
            with open(filepath, "wb") as f:
                f.write(payload)
            return filepath
        idx += 1
    return None


def _bs_check_message_leaf(ct: str, root: bool) -> None:
    """Raise for message/* leaves Python parses into parts BODYSTRUCTURE doesn't show (caller falls back)."""
    if ct.startswith("message/") and ct not in MAIL_HEADER_ONLY_MESSAGE_TYPES and (root or ct != "message/rfc822"):
        raise ValueError(f"BODYSTRUCTURE can't mirror {ct}")


def _bs_attachment_walk(body, num: str, root: bool, out: list) -> None:
    """Mirror `_list_attachments_from_msg` walk order/rules on a BODYSTRUCTURE tree."""
    from src.organise.harvest_email import _filename, _params, _s
    if not isinstance(body, list) or not body:
        return
    if isinstance(body[0], list):  # multipart: never listed itself
        n = 0
        for child in body:
            if not isinstance(child, list):
                break
            n += 1
            _bs_attachment_walk(child, f"{num}.{n}" if num else str(n), False, out)
        return
    mtype, subtype = _s(body[0]).lower(), _s(body[1] if len(body) > 1 else "").lower()
    ct = f"{mtype}/{subtype}"
    is_msg = ct == "message/rfc822"
    _bs_check_message_leaf(ct, root)
    if (root and mtype == "text") or ct in MAIL_HEADER_ONLY_MESSAGE_TYPES:
        return
    if root:
        num = "1"
    params = _params(body[2] if len(body) > 2 else None)
    disp_at = 9 if mtype == "text" else 11 if is_msg else 8
    disp = body[disp_at] if len(body) > disp_at and isinstance(body[disp_at], list) else []
    disposition = _s(disp[0]).lower() if disp else ""
    filename = _filename(_params(disp[1] if len(disp) > 1 else None)) or _filename(params)
    encoding = _s(body[5] if len(body) > 5 else "7bit").lower() or "7bit"
    try:
        size = int(_s(body[6] if len(body) > 6 else "0") or 0)
    except ValueError:
        size = 0
    listed = (disposition == "attachment" or bool(filename)) if is_msg else \
        not (ct in ("text/plain", "text/html") and disposition != "attachment")
    if listed:
        idx = len(out)
        if filename:
            filename = _decode_header(filename)
            if is_msg and not re.search(r"\.[A-Za-z0-9]{1,8}$", filename):
                filename = f"{filename}.eml"
        else:
            ext = "eml" if is_msg else (subtype or "bin")
            filename = f"attachment_{idx}.{ext}"
        out.append({
            "index": idx,
            "filename": filename,
            "content_type": ct,
            "size": size * 57 // 78 if encoding == "base64" else size,
            "is_inline": disposition == "inline",
            "content_id": _s(body[3] if len(body) > 3 else "").strip().strip("<>"),
            "_part": num,
            "_encoding": encoding,
        })
    if is_msg and len(body) > 8 and isinstance(body[8], list) and body[8]:
        inner = body[8]
        _bs_attachment_walk(inner, num if isinstance(inner[0], list) else f"{num}.1", False, out)


def _imap_attachment_parts(conn, uid):
    """Attachment list (with `_part`/`_encoding`) from one BODYSTRUCTURE FETCH; None if absent/unparsable."""
    from src.organise.harvest_email import _bs_tokens, _bs_tree
    try:
        status, data = conn.uid("FETCH", uid if isinstance(uid, bytes) else str(uid).encode(), "(BODYSTRUCTURE)")
    except Exception:
        return None
    if status != "OK" or not data:
        return None
    body = None
    for group in _bs_tree(_bs_tokens(data)):
        if isinstance(group, list):
            for i, tok in enumerate(group[:-1]):
                if isinstance(tok, str) and tok.upper() == "BODYSTRUCTURE" and isinstance(group[i + 1], list):
                    body = group[i + 1]
    if body is None:
        return None
    out: list = []
    try:
        _bs_attachment_walk(body, "", True, out)
    except Exception:
        logger.debug("BODYSTRUCTURE walk failed", exc_info=True)
        return None
    return out


def _public_attachment_meta(parts: list) -> list:
    return [{k: v for k, v in p.items() if not k.startswith("_")} for p in parts]


def _imap_fetch_part(conn, uid, part: str, with_mime: bool = False, with_message_id: bool = False):
    """(MIME header bytes|None, raw still-encoded part bytes|None[, Message-ID]) via BODY.PEEK, one round trip."""
    items = [f"BODY.PEEK[{part}.MIME]"] if with_mime else []
    if with_message_id:
        items.insert(0, "BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)]")
    query = "(" + " ".join(items + [f"BODY.PEEK[{part}]"]) + ")"
    status, data = conn.uid("FETCH", uid if isinstance(uid, bytes) else str(uid).encode(), query)
    mime, body, head = None, None, None
    for row in (data or []) if status == "OK" else []:
        if not (isinstance(row, tuple) and len(row) >= 2):
            continue
        meta = (row[0] or b"").upper()
        if b"HEADER.FIELDS" in meta:
            head = row[1] or b""
        elif f"BODY[{part}.MIME]".encode() in meta:
            mime = row[1] or b""
        elif f"BODY[{part}]".encode() in meta:
            body = row[1] or b""
    if not with_message_id:
        return mime, body
    mid = None if head is None else (email_mod.message_from_bytes(head).get("Message-ID") or "").strip()
    return mime, body, mid


def _cached_part_matches(mime: bytes | None, hit: dict) -> bool:
    """Part headers still name the cached type/file (UID reuse guard)."""
    if not mime:
        return False
    head = email_mod.message_from_bytes(mime.rstrip(b"\r\n") + b"\r\n\r\n")
    if head.get_content_type() != hit.get("content_type"):
        return False
    name = head.get_filename()
    want = str(hit.get("filename") or "")
    return not name or _decode_header(name) == want or want.startswith(_decode_header(name))


def _decode_attachment(hit: dict, raw: bytes) -> bytes:
    if hit["_encoding"] in ("base64", "quoted-printable"):
        from email.message import Message as _Mime
        leaf = _Mime()
        leaf["Content-Transfer-Encoding"] = hit["_encoding"]
        leaf.set_payload(raw.decode("latin-1"))
        return leaf.get_payload(decode=True) or b""
    return raw


def _write_attachment(hit: dict, raw: bytes, index: int, target_dir, decoded: bool = False):
    payload = raw if decoded else _decode_attachment(hit, raw)
    safe_name = re.sub(r"[^\w\s\-.]", "_", str(hit["filename"])).strip() or f"attachment_{index}.bin"
    target_dir.mkdir(parents=True, exist_ok=True)
    filepath = target_dir / safe_name
    with open(filepath, "wb") as f:
        f.write(payload)
    return filepath


def _imap_attachment_to_disk(conn, uid, index: int, target_dir, known: list | None = None,
                             with_message_id: bool = False):
    """Save attachment `index` from selected mailbox: one part (cached part number, else BODYSTRUCTURE),
    whole message only as fallback. Returns (message_found, path|None[, Message-ID]);
    with_message_id rides on the part FETCH (no extra round trip)."""
    def done(found, path, mid=""):
        return (found, path, mid) if with_message_id else (found, path)

    def part(hit, mime: bool):
        got = _imap_fetch_part(conn, uid, hit["_part"], with_mime=mime, with_message_id=with_message_id)
        return got if with_message_id else (*got, "")

    hit = next((p for p in known or [] if p.get("index") == index and p.get("_part")), None)
    if hit is not None:
        mime, raw, mid = part(hit, True)
        if raw is not None and _cached_part_matches(mime, hit):
            return done(True, _write_attachment(hit, raw, index, target_dir), mid)
    parts = _imap_attachment_parts(conn, uid)
    if parts is not None:
        hit = next((p for p in parts if p["index"] == index), None)
        if hit is None:
            return done(True, None)
        _mime, raw, mid = part(hit, False)
        if raw is not None:
            return done(True, _write_attachment(hit, raw, index, target_dir), mid)
    status, data = conn.uid("FETCH", uid if isinstance(uid, bytes) else str(uid).encode(), "(BODY.PEEK[])")
    if status != "OK" or not data or not isinstance(data[0], tuple):
        return done(False, None)
    msg = email_mod.message_from_bytes(data[0][1])
    return done(True, _extract_attachment_to_disk(msg, index, target_dir), (msg.get("Message-ID") or "").strip())


def _fetch_groups(conn, uid_set, query: str) -> list:
    """UID FETCH -> per-message {ITEM: value} (UID str, BODY[n] bytes|None, BODYSTRUCTURE list)."""
    from src.organise.harvest_email import _bs_tokens, _bs_tree
    status, data = conn.uid("FETCH", uid_set if isinstance(uid_set, bytes) else str(uid_set).encode(), query)
    return _groups_from_data(status, data)


def _groups_from_data(status, data) -> list:
    from src.organise.harvest_email import _bs_tokens, _bs_tree
    if status != "OK" or not data:
        return []
    out = []
    for group in _bs_tree(_bs_tokens(data)):
        if not isinstance(group, list):
            continue
        items = {}
        for i in range(0, len(group) - 1, 2):
            if isinstance(group[i], str):
                items[group[i].upper()] = group[i + 1]
        out.append(items)
    return out


def _imap_attachment_parts_many(conn, uids: list) -> dict:
    """{uid: attachment parts} from one BODYSTRUCTURE FETCH; unparsable uids left out."""
    out: dict = {}
    try:
        groups = _fetch_groups(conn, ",".join(str(u) for u in uids), "(UID BODYSTRUCTURE)")
    except Exception:
        return out
    for items in groups:
        uid, body = str(items.get("UID") or ""), items.get("BODYSTRUCTURE")
        if not uid or not isinstance(body, list):
            continue
        parts: list = []
        try:
            _bs_attachment_walk(body, "", True, parts)
        except Exception:
            logger.debug("BODYSTRUCTURE walk failed", exc_info=True)
            continue
        out[uid] = parts
    return out


def _imap_parts_bytes(conn, uids: list, sections: list) -> dict:
    """{uid: {section: raw bytes}} for the same sections of several messages, one FETCH."""
    query = "(UID " + " ".join(f"BODY.PEEK[{s}]" for s in sections) + ")"
    out: dict = {}
    for items in _fetch_groups(conn, ",".join(str(u) for u in uids), query):
        uid = str(items.get("UID") or "")
        got = {s: items.get(f"BODY[{s}]".upper()) for s in sections}
        if uid and all(isinstance(v, (bytes, bytearray)) for v in got.values()):
            out[uid] = {s: bytes(v) for s, v in got.items()}
    return out


def _imap_attachments_bytes(conn, uids: list, keep=None, known=None) -> tuple[dict, list]:
    """Decoded attachments of several messages without whole-message fetches.
    keep(att) filters; known = cached parts ({uid: parts}, or a list for a single uid):
    fetched by part number with .MIME checked, BODYSTRUCTURE only for the rest.
    Returns ({uid: [(att, bytes)]}, uids needing the whole-message path)."""
    uids = [str(u) for u in uids]
    if isinstance(known, list):
        known = {uids[0]: known} if len(uids) == 1 else {}
    out: dict = {}
    cached: dict = {}
    for uid in uids:
        hits = [p for p in (known or {}).get(uid) or [] if keep is None or keep(_public_attachment_meta([p])[0])]
        if hits and all(p.get("_part") for p in hits):
            cached.setdefault(tuple(x for p in hits for x in (f"{p['_part']}.MIME", p["_part"])), []).append((uid, hits))
    for sections, rows in cached.items():
        try:
            got = _imap_parts_bytes(conn, [u for u, _ in rows], list(sections))
        except Exception:
            got = {}
        for uid, hits in rows:
            g = got.get(uid)
            if g and all(_cached_part_matches(g[f"{p['_part']}.MIME"], p) for p in hits):
                out[uid] = [(p, _decode_attachment(p, g[p["_part"]])) for p in hits]
    todo = [u for u in uids if u not in out]
    parts_by_uid = _imap_attachment_parts_many(conn, todo) if todo else {}
    wanted: dict = {}
    for uid in todo:
        parts = parts_by_uid.get(uid)
        if parts is None:
            continue
        hits = [p for p in parts if keep is None or keep(_public_attachment_meta([p])[0])]
        if not hits:
            out[uid] = []
        else:
            wanted.setdefault(tuple(p["_part"] for p in hits), []).append((uid, hits))
    for sections, rows in wanted.items():
        try:
            got = _imap_parts_bytes(conn, [u for u, _ in rows], list(sections))
        except Exception:
            logger.debug("attachment part FETCH failed", exc_info=True)
            got = {}
        for uid, hits in rows:
            if uid in got:
                out[uid] = [(p, _decode_attachment(p, got[uid][p["_part"]])) for p in hits]
    return out, [u for u in uids if u not in out]


def zip_compress_type(filename: str, content_type: str = "") -> int:
    """ZIP_STORED for already-compressed media/archives, else ZIP_DEFLATED."""
    import zipfile
    ct = (content_type or "").split(";", 1)[0].strip().lower()
    if Path(str(filename or "")).suffix.lower() in ZIP_STORED_EXTENSIONS or ct in ZIP_STORED_CONTENT_TYPES \
            or ct.startswith(ZIP_STORED_CONTENT_PREFIXES):
        return zipfile.ZIP_STORED
    return zipfile.ZIP_DEFLATED


def _imap_inline_image_to_disk(conn, uid, cid: str, target_dir, known: list | None = None):
    """Inline part by Content-ID. Returns (message_found, att|None, path|None, parts|None);
    att set + path None when found but unreadable; parts = fresh BODYSTRUCTURE list (cache it)."""
    def pick(items):
        return next((p for p in items or [] if p.get("content_id") == cid), None)

    hit = pick([p for p in known or [] if p.get("_part")])
    if hit is not None and str(hit.get("content_type") or "").lower().startswith("image/"):
        mime, raw = _imap_fetch_part(conn, uid, hit["_part"], with_mime=True)
        if raw is not None and _cached_part_matches(mime, hit):
            return True, hit, _write_attachment(hit, raw, hit["index"], target_dir), None
    parts = _imap_attachment_parts(conn, uid)
    if parts is not None:
        hit = pick(parts)
        if hit is None or not str(hit["content_type"]).lower().startswith("image/"):
            return True, hit, None, parts
        _mime, raw = _imap_fetch_part(conn, uid, hit["_part"])
        if raw is not None:
            return True, hit, _write_attachment(hit, raw, hit["index"], target_dir), parts
    status, data = conn.uid("FETCH", uid if isinstance(uid, bytes) else str(uid).encode(), "(BODY.PEEK[])")
    if status != "OK" or not data or not isinstance(data[0], tuple):
        return False, None, None, None
    msg = email_mod.message_from_bytes(data[0][1])
    hit = pick(_list_attachments_from_msg(msg))
    if hit is None or not hit["content_type"].lower().startswith("image/"):
        return True, hit, None, None
    return True, hit, _extract_attachment_to_disk(msg, hit["index"], target_dir), None


def _bs_leaf_message(body):
    """Header-only Message for one BODYSTRUCTURE leaf (type, charset/name, encoding, disposition)."""
    from email.message import Message
    from src.organise.harvest_email import _filename, _params, _s
    mtype, subtype = _s(body[0]).lower(), _s(body[1] if len(body) > 1 else "").lower()
    params = _params(body[2] if len(body) > 2 else None)
    disp_at = 9 if mtype == "text" else 8
    disp = body[disp_at] if len(body) > disp_at and isinstance(body[disp_at], list) else []
    part = Message()
    ct_params = {k: v for k, v in (("charset", params.get("charset")), ("name", _filename({"name": params.get("name"), "name*": params.get("name*")}))) if v}
    part.add_header("Content-Type", f"{mtype}/{subtype}", **ct_params)
    part["Content-Transfer-Encoding"] = _s(body[5] if len(body) > 5 else "7bit") or "7bit"
    if disp:
        fname = _filename({k: v for k, v in _params(disp[1] if len(disp) > 1 else None).items() if k.startswith("filename")})
        part.add_header("Content-Disposition", _s(disp[0]).lower(), **({"filename": fname} if fname else {}))
    return part


def _bs_leaves(body, num: str, out: list) -> None:
    """(part number, header-only Message, encoded size) per leaf, in `Message.walk()` order, attached mails included."""
    from src.organise.harvest_email import _s
    if not isinstance(body, list) or not body:
        return
    if isinstance(body[0], list):
        n = 0
        for child in body:
            if not isinstance(child, list):
                break
            n += 1
            _bs_leaves(child, f"{num}.{n}" if num else str(n), out)
        return
    ct = f"{_s(body[0])}/{_s(body[1] if len(body) > 1 else '')}".lower()
    _bs_check_message_leaf(ct, not num)
    if ct in MAIL_HEADER_ONLY_MESSAGE_TYPES:
        return
    if ct == "message/rfc822":
        inner = body[8] if len(body) > 8 and isinstance(body[8], list) and body[8] else None
        if inner is not None:
            _bs_leaves(inner, num if isinstance(inner[0], list) else f"{num}.1", out)
        return
    try:
        size = int(_s(body[6] if len(body) > 6 else "0") or 0)
    except ValueError:
        size = 0
    out.append((num, _bs_leaf_message(body), size))


def leaf_is_body_text(part, size: int = 0) -> bool:
    """Parts `_extract_text` / `_extract_html` read."""
    return is_body_text(part)


def leaf_is_attachment_text(part, size: int = 0) -> bool:
    """Parts `_extract_attachment_text` reads; drops ones surely over its cap (low decoded-size estimate)."""
    if leaf_is_body_text(part):
        return False
    ct, name = part.get_content_type(), _decode_header(part.get_filename() or "").lower()
    if not (ct == "application/pdf" or name.endswith(".pdf") or ct.startswith("text/")
            or name.endswith(MAIL_ATTACHMENT_TEXT_EXTENSIONS)):
        return False
    b64 = str(part.get("Content-Transfer-Encoding", "")).lower() == "base64"
    return (size * 0.69 if b64 else size / 3) <= MAIL_ATTACHMENT_TEXT_MAX_BYTES


def leaf_is_readable(part, size: int = 0) -> bool:
    return leaf_is_body_text(part, size) or leaf_is_attachment_text(part, size)


def _imap_heads_structures(conn, uids: list, whole_prefix: int = 0, flags: dict | None = None,
                           prefixes: dict | None = None) -> dict:
    """{uid: (full header bytes, BODYSTRUCTURE tree, RFC822.SIZE, whole message bytes|None)} from one FETCH;
    gone/unparsable uids left out. whole_prefix: also BODY.PEEK[]<0.N> in the same FETCH, so mail up to
    N bytes arrives whole (bytes set only when complete). flags: dict filled {uid: [flag, ...]} (FLAGS rides along).
    prefixes: dict filled {uid: first N bytes} for mail over N (the rest can follow as BODY[]<N.rest>)."""
    uids = [str(u) for u in uids]
    out: dict = {}
    if not uids:
        return out
    extra = f" BODY.PEEK[]<0.{whole_prefix}>" if whole_prefix > 0 else ""
    extra = (" FLAGS" if flags is not None else "") + extra
    for items in _fetch_groups(conn, ",".join(uids), f"(UID RFC822.SIZE BODYSTRUCTURE BODY.PEEK[HEADER]{extra})"):
        uid, body, head = str(items.get("UID") or ""), items.get("BODYSTRUCTURE"), items.get("BODY[HEADER]")
        if flags is not None and uid and isinstance(items.get("FLAGS"), list):
            flags[uid] = [str(f) for f in items["FLAGS"] if isinstance(f, str)]
        if uid and isinstance(body, list) and body and isinstance(head, (bytes, bytearray)):
            try:
                size = int(str(items.get("RFC822.SIZE") or 0))
            except ValueError:
                size = 0
            whole = items.get("BODY[]<0>")
            if prefixes is not None and isinstance(whole, (bytes, bytearray)) and size and 0 < len(whole) < size:
                prefixes[uid] = bytes(whole)
            whole = bytes(whole) if isinstance(whole, (bytes, bytearray)) and size and len(whole) == size else None
            out[uid] = (bytes(head), body, size, whole)
    return out


def _imap_partial_messages(conn, uids: list, want=leaf_is_body_text, heads: dict | None = None,
                           whole_below: int = MAIL_PARTIAL_WHOLE_BELOW_BYTES, prefetch_whole: bool = False,
                           prefixes: dict | None = None) -> dict:
    """{uid: Message} from selected mailbox: full header + only the leaves want(part, encoded_size) picks
    (flattened, walk order kept); a wanted single-part body comes whole. Mail under `whole_below` bytes
    comes whole (one shared FETCH beats per-part round trips). heads = `_imap_heads_structures` result
    (else fetched). prefetch_whole: small mail rides on the header FETCH (1 round trip; for few-hit
    lookups where an extra trip costs more than the prefix bytes). prefixes = `_imap_heads_structures`
    prefixes: one wanted single-part body then fetches only the bytes after its prefix.
    Missing uid = gone or unparsable structure: caller falls back to the whole message."""
    uids = [str(u) for u in uids]
    if heads is None:
        prefixes = {} if prefetch_whole else prefixes
        heads = _imap_heads_structures(
            conn, uids, whole_prefix=min(MAIL_PREFETCH_WHOLE_BYTES, whole_below) if prefetch_whole else 0,
            prefixes=prefixes)
    out: dict = {}
    wanted: dict = {}
    rest: list = []
    cut: dict = {}
    for uid in uids:
        if uid not in heads:
            continue
        head, body, total, whole = heads[uid]
        if whole is not None:
            out[uid] = email_mod.message_from_bytes(whole)
            continue
        if total and total <= whole_below:
            wanted.setdefault(("",), []).append((uid, None, None))
            continue
        if not isinstance(body[0], list):
            if _s_lower(body[0]) == "message":
                continue
            try:
                size = int(str(body[6] if len(body) > 6 else 0) or 0)
            except ValueError:
                size = 0
            if want is not None and want(_bs_leaf_message(body), size):
                if (prefixes or {}).get(uid):
                    rest.append((uid, head, total))
                else:
                    wanted.setdefault(("TEXT",), []).append((uid, head, None))
            else:
                out[uid] = email_mod.message_from_bytes(head)
            continue
        leaves: list = []
        try:
            _bs_leaves(body, "", leaves)
        except Exception:
            logger.debug("BODYSTRUCTURE walk failed", exc_info=True)
            continue
        msg = email_mod.message_from_bytes(head)
        pick = [(n, p) for n, p, size in leaves if want is not None and want(p, size)]
        msg.set_payload([p for _n, p in pick])
        if pick and (prefixes or {}).get(uid):
            cut[uid] = {}
            have = _prefix_leaf_bodies(prefixes[uid], body, {n for n, _p in pick}, cut[uid])
            for n, part in pick:
                if n in have:
                    part.set_payload(have[n].decode("ascii", "surrogateescape"))
            pick = [(n, p) for n, p in pick if n not in have]
        if not pick:
            out[uid] = msg
        else:
            wanted.setdefault(tuple(n for n, _p in pick), []).append((uid, msg, pick))
    for uid, head, _total in rest:
        if not prefixes.get(uid):
            wanted.setdefault(("TEXT",), []).append((uid, head, None))
    rest = [r for r in rest if prefixes.get(r[0])]
    pipe = _can_pipeline(conn)
    tails = [r for rs in wanted.values() for r in rs if r[2] and cut.get(r[0])]
    if not pipe and (len(tails) != 1 or sum(len(rs) for rs in wanted.values()) != 1):
        tails = []
    if not pipe and len(rest) != 1:
        for uid, head, _total in rest:
            wanted.setdefault(("TEXT",), []).append((uid, head, None))
        rest = []
    for key in list(wanted):
        wanted[key] = [r for r in wanted[key] if r not in tails]
        if not wanted[key]:
            del wanted[key]
    jobs: list = []

    def on_tail(uid, msg, pick, keys):
        def done(groups):
            got = _tails_join(next((g for g in groups if str(g.get("UID") or "") == uid), None),
                              [n for n, _p in pick], cut[uid], keys)
            if got is None:
                return [(uid, msg, pick)]
            for n, part in pick:
                part.set_payload(got[n].decode("ascii", "surrogateescape"))
            out[uid] = msg
            return []
        return done

    def on_rest(uid, start):
        def done(groups):
            tail = next((g.get(f"BODY[]<{start}>") for g in groups if str(g.get("UID") or "") == uid), None)
            if isinstance(tail, (bytes, bytearray)):
                out[uid] = email_mod.message_from_bytes(prefixes[uid] + bytes(tail))
            return []
        return done

    def on_shared(sections, rows):
        def done(groups):
            got = _parts_from_groups(groups, list(sections))
            for uid, msg, pick in rows:
                if uid not in got:
                    continue
                if msg is None:
                    out[uid] = email_mod.message_from_bytes(got[uid][""])
                elif pick is None:
                    out[uid] = email_mod.message_from_bytes(msg + got[uid]["TEXT"])
                else:
                    for n, part in pick:
                        part.set_payload(got[uid][n].decode("ascii", "surrogateescape"))
                    out[uid] = msg
            return []
        return done

    for uid, msg, pick in tails:
        query, keys = _tails_query([n for n, _p in pick], cut[uid])
        jobs.append((uid, query, on_tail(uid, msg, pick, keys)))
    for uid, _head, total in rest:
        start = len(prefixes[uid])
        jobs.append((uid, f"(UID BODY.PEEK[]<{start}.{total - start}>)", on_rest(uid, start)))
    for sections, rows in wanted.items():
        jobs.append((",".join(r[0] for r in rows), _parts_query(list(sections)), on_shared(sections, rows)))
    retry: list = []
    for (_u, _q, handler), groups in zip(jobs, _fetch_many(conn, [(u, q) for u, q, _h in jobs], pipe)):
        retry += handler(groups)
    if retry:
        again: dict = {}
        for r in retry:
            again.setdefault(tuple(n for n, _p in r[2]), []).append(r)
        for sections, rows in again.items():
            on_shared(sections, rows)(_fetch_many(conn, [(",".join(r[0] for r in rows), _parts_query(list(sections)))], False)[0])
    return out


def _can_pipeline(conn) -> bool:
    """Real imaplib connection: several commands can go out before their replies are read."""
    return isinstance(conn, imaplib.IMAP4) and all(
        hasattr(conn, a) for a in ("_command", "_command_complete", "_untagged_response"))


def _fetch_many(conn, jobs: list, pipe: bool) -> list:
    """[groups per (uid set, query)]; pipe: all UID FETCH commands sent, then replies read (1 round trip).
    A failed job gives []; a broken pipeline is drained so the connection stays in step."""
    if not pipe or len(jobs) < 2:
        out = []
        for uid_set, query in jobs:
            try:
                out.append(_fetch_groups(conn, uid_set, query))
            except Exception:
                logger.debug("partial message FETCH failed", exc_info=True)
                out.append([])
        return out
    tags = [conn._command("UID", "FETCH", str(u).encode(), q) for u, q in jobs]
    out, err = [], None
    for tag in tags:
        try:
            typ, dat = conn._command_complete("UID", tag)
            typ, dat = conn._untagged_response(typ, dat, "FETCH")
            out.append(_groups_from_data(typ, dat))
        except Exception as exc:
            err = err or exc
            out.append([])
    if err is not None and isinstance(err, imaplib.IMAP4.abort):
        raise err
    return out


def _parts_query(sections: list) -> str:
    return "(UID " + " ".join(f"BODY.PEEK[{s}]" for s in sections) + ")"


def _parts_from_groups(groups: list, sections: list) -> dict:
    out: dict = {}
    for items in groups:
        uid = str(items.get("UID") or "")
        got = {s: items.get(f"BODY[{s}]".upper()) for s in sections}
        if uid and all(isinstance(v, (bytes, bytearray)) for v in got.values()):
            out[uid] = {s: bytes(v) for s, v in got.items()}
    return out


def _tails_query(nums: list, cut: dict, overlap: int = 64) -> tuple:
    """FETCH query + reply keys: cut parts as BODY[n]<off-overlap.rest>, others whole."""
    items, keys = [], {}
    for n in nums:
        if n in cut:
            have, size = cut[n]
            off = min(len(have), size)
            k = min(off, overlap)
            items.append(f"BODY.PEEK[{n}]<{off - k}.{size - off + k}>")
            keys[n] = f"BODY[{n}]<{off - k}>"
        else:
            items.append(f"BODY.PEEK[{n}]")
            keys[n] = f"BODY[{n}]"
    return "(UID " + " ".join(items) + ")", keys


def _tails_join(g, nums: list, cut: dict, keys: dict, overlap: int = 64) -> dict | None:
    """{part: raw bytes}: prefix bytes + tail (overlap must match, length must be the BODYSTRUCTURE size)."""
    if g is None:
        return None
    out = {}
    for n in nums:
        data = g.get(keys[n].upper())
        if not isinstance(data, (bytes, bytearray)):
            return None
        data = bytes(data)
        if n in cut:
            have, size = cut[n]
            off = min(len(have), size)
            k = min(off, overlap)
            if data[:k] != have[off - k:off]:
                return None
            data = have[:off] + data[k:]
            if len(data) != size:
                return None
        out[n] = data
    return out


def _imap_parts_tails(conn, uid: str, nums: list, cut: dict) -> dict | None:
    """{part: raw bytes} in one FETCH: cut parts by their tails (`_tails_join` checks), others whole;
    None = a check failed (caller fetches whole parts)."""
    query, keys = _tails_query(nums, cut)
    groups = _fetch_many(conn, [(uid, query)], False)[0]
    return _tails_join(next((g for g in groups if str(g.get("UID") or "") == uid), None), nums, cut, keys)


def _prefix_leaf_bodies(prefix: bytes, body, want: set, cut: dict | None = None) -> dict:
    """{part number: raw encoded body} for wanted leaves complete in a cut-off message prefix:
    closing delimiter present and octets == BODYSTRUCTURE size (same bytes BODY[n] returns).
    cut: filled {part number: (its bytes in the prefix, BODYSTRUCTURE size)} for wanted leaves the prefix cuts."""
    out: dict = {}
    end = prefix.find(b"\r\n\r\n")
    if end < 0 or not want:
        return out
    try:
        _prefix_walk(prefix, prefix[:end + 2], end + 4, len(prefix), False, body, "", want, out, cut)
    except Exception:
        logger.debug("prefix part walk failed", exc_info=True)
    return out


def _prefix_walk(buf: bytes, headers: bytes, start: int, end: int, closed: bool, body, num: str,
                 want: set, out: dict, cut: dict | None = None) -> None:
    """Content [start, end) of a part with `headers`; closed = a delimiter ends it inside buf."""
    from src.organise.harvest_email import _s
    if not isinstance(body, list) or not body:
        return
    if isinstance(body[0], list):
        boundary = email_mod.message_from_bytes(headers + b"\r\n").get_boundary()
        if not boundary:
            return
        delim = b"\r\n--" + boundary.encode("latin-1")
        kids = [c for c in body if isinstance(c, list)]
        pos = buf.find(delim, start - 2, end)
        for k, child in enumerate(kids, 1):
            if pos < 0 or pos + len(delim) + 2 > end or buf[pos + len(delim):pos + len(delim) + 2] != b"\r\n":
                return
            s = pos + len(delim) + 2
            pos = buf.find(delim, s, end)
            e = pos if pos >= 0 else end
            if buf.startswith(b"\r\n", s):
                head, cs = b"", s + 2
            else:
                h = buf.find(b"\r\n\r\n", s, e)
                if h < 0:
                    return
                head, cs = buf[s:h + 2], h + 4
            _prefix_walk(buf, head, cs, e, pos >= 0, child, f"{num}.{k}" if num else str(k), want, out, cut)
        return
    if f"{_s(body[0])}/{_s(body[1] if len(body) > 1 else '')}".lower() == "message/rfc822":
        inner = body[8] if len(body) > 8 and isinstance(body[8], list) and body[8] else None
        h = buf.find(b"\r\n\r\n", start, end)
        if inner is None or h < 0:
            return
        _prefix_walk(buf, buf[start:h + 2], h + 4, end, closed, inner,
                     num if isinstance(inner[0], list) else f"{num}.1", want, out, cut)
        return
    if num not in want:
        return
    try:
        size = int(_s(body[6] if len(body) > 6 else "-1"))
    except ValueError:
        return
    if closed and end - start == size:
        out[num] = buf[start:end]
    elif not closed and end == len(buf) and cut is not None and size >= 0:
        cut[num] = (buf[start:end], size)


def _s_lower(value) -> str:
    from src.organise.harvest_email import _s
    return _s(value).lower()


def _imap_reader_message(conn, uid, flags: dict | None = None):
    """Mail reader's full view without the attachments: (Message with full header + text/html leaves,
    attachment list with `_part`/`_encoding`, RFC822.SIZE). Small mail rides whole on the header FETCH
    (1 round trip, exact sizes); else 2. flags: as `_imap_heads_structures`. None = use the whole message."""
    uid = str(uid)
    prefixes: dict = {}
    heads = _imap_heads_structures(conn, [uid], whole_prefix=MAIL_PREFETCH_WHOLE_BYTES, flags=flags, prefixes=prefixes)
    if uid not in heads:
        return None
    _head, body, size, whole = heads[uid]
    parts: list = []
    try:
        _bs_attachment_walk(body, "", True, parts)
    except Exception:
        logger.debug("BODYSTRUCTURE walk failed", exc_info=True)
        return None
    msg = _imap_partial_messages(conn, [uid], heads=heads, whole_below=MAIL_PREFETCH_WHOLE_BYTES,
                                 prefixes=prefixes).get(uid)
    if msg is None:
        return None
    if whole is not None:
        exact = _list_attachments_from_msg(msg)
        if [a["content_type"] for a in exact] != [p["content_type"] for p in parts]:
            return msg, exact, size
        parts = [{**p, **a} for p, a in zip(parts, exact)]
    return msg, parts, size


def _imap_whole_messages(conn, uids: list) -> dict:
    """{uid: Message} via BODY.PEEK[] (fallback path), one FETCH."""
    out: dict = {}
    for items in _fetch_groups(conn, ",".join(str(u) for u in uids), "(UID BODY.PEEK[])") if uids else []:
        uid, raw = str(items.get("UID") or ""), items.get("BODY[]")
        if uid and isinstance(raw, (bytes, bytearray)):
            out[uid] = email_mod.message_from_bytes(bytes(raw))
    return out


def _extract_html(msg):
    """Raw HTML body, if present."""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() == "text/html" and (part is msg or not marked_attachment(part)):
            text = decoded_text(part)
            if text:
                return text
    return None


def _fetch_sender_thread_context(sender_addr: str,
                                 exclude_uid: str = "",
                                 exclude_folder: str = "INBOX",
                                 limit: int = 3,
                                 max_chars_per_email: int = 1500,
                                 max_attachment_chars: int = 4000,
                                 account_id: str | None = None,
                                 owner: str = "") -> str:
    """Recent mail from `sender_addr` as REFERENCED MATERIAL block; never raises."""
    if not sender_addr:
        return ""
    sender_addr = sender_addr.strip().lower()
    if not sender_addr:
        return ""

    blocks: list[str] = []
    seen_uids: set[tuple[str, str]] = set()
    if exclude_uid:
        seen_uids.add((exclude_folder or "INBOX", str(exclude_uid)))

    conn = None
    try:
        conn = _imap_connect(account_id, owner=owner)
        for folder in ["INBOX", "Sent", "Archive", "Drafts"]:
            if len(blocks) >= limit:
                break
            try:
                st_sel, _ = conn.select(_q(folder), readonly=True)
                if st_sel != "OK":
                    continue
            except Exception:
                continue
            try:
                addr_escaped = sender_addr.replace('"', '\\"')
                status, sdata = conn.uid("SEARCH", None, f'(FROM "{addr_escaped}")')
                if status != "OK" or not sdata or not sdata[0]:
                    continue
                uids = [u.decode() if isinstance(u, bytes) else str(u) for u in reversed(sdata[0].split())]
            except Exception:
                continue
            uids = [u for u in uids if (folder, u) not in seen_uids]

            while uids and len(blocks) < limit:
                batch, uids = uids[:limit - len(blocks)], uids[limit - len(blocks):]
                try:
                    msgs = _imap_partial_messages(conn, batch, want=leaf_is_readable)
                    msgs.update(_imap_whole_messages(conn, [u for u in batch if u not in msgs]))
                except Exception as e:
                    logger.debug(f"sender-thread-context fetch fail uids={batch}: {e}")
                    continue
                for uid in batch:
                    seen_uids.add((folder, uid))
                    msg = msgs.get(uid)
                    if msg is None or len(blocks) >= limit:
                        continue
                    try:
                        subj = _decode_header(msg.get("Subject", "(no subject)"))
                        date_hdr = msg.get("Date", "")
                        body_text = (_extract_text(msg) or "").strip()
                        body_text = re.sub(r"\n{3,}", "\n\n", body_text)
                        if len(body_text) > max_chars_per_email:
                            body_text = body_text[:max_chars_per_email].rstrip() + "…"
                        atts_text = _extract_attachment_text(msg, max_chars=max_attachment_chars)
                    except Exception as e:
                        logger.debug(f"sender-thread-context parse fail uid={uid}: {e}")
                        continue

                    if not body_text and not atts_text:
                        continue

                    lines = [f"— {folder} · {date_hdr} · Subject: {subj}"]
                    if body_text:
                        lines.append(body_text)
                    if atts_text:
                        lines.append(atts_text)
                    blocks.append("\n".join(lines))
    except Exception as e:
        logger.warning(f"sender-thread-context: imap failed: {e}")
    finally:
        if conn:
            try: conn.close()
            except Exception: pass
            try: conn.logout()
            except Exception: pass

    if not blocks:
        return ""
    return "\n\n=====\n\n".join(blocks)


def _pre_retrieve_context(
    body: str,
    sender: str,
    account_id: str | None = None,
    owner: str = "",
) -> tuple:
    """Search past mail + contacts on inbound key terms. Returns (snippets, terms); never raises. SECURITY: terms narrowed (auto-reply path)."""
    STOPWORDS = {"dear", "hello", "hi", "hey", "thanks", "thank", "regards",
                 "best", "kind", "sincerely", "cheers", "the", "this", "that",
                 "from", "subject", "re", "fwd", "yours", "my", "our", "your"}
    context_snippets = []
    terms_list = []
    try:
        sender_addr = email.utils.parseaddr(sender or "")[1].lower()
        try:
            from src.trust.security import owner_is_admin_or_single_user
            contacts_allowed = owner_is_admin_or_single_user(owner or None)
        except Exception:
            contacts_allowed = not bool(owner)
        is_known = False
        if contacts_allowed:
            try:
                from src.entities.store import person_contacts
                for c in person_contacts(owner or None) or []:
                    contact_emails = [str(e or "") for e in (c.get("emails") or [])]
                    if any((addr or "").strip().lower() == sender_addr for addr in contact_emails):
                        is_known = True
                        break
            except Exception:
                pass
        if not is_known and sender_addr:
            try:
                with _imap(account_id, owner=owner) as _ck:
                    _ck.select("INBOX", readonly=True)
                    st_known, dk = _ck.search(None, f'(FROM "{sender_addr}")')
                    if st_known == "OK" and dk and dk[0]:
                        is_known = True
            except Exception:
                pass
        if not is_known:
            logger.info(f"Pre-retrieval skipped — unknown sender {sender_addr}")
            return [], []

        seen = set()
        multiword = []
        singleword = []
        for m in re.finditer(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b", body or ""):
            term = m.group(1).strip()
            key = term.lower()
            if key in seen:
                continue
            first = term.split()[0].lower()
            if first in STOPWORDS:
                continue
            if len(term) < 5:
                continue
            seen.add(key)
            (multiword if " " in term else singleword).append(term)
        sender_name_clean = _decode_header(sender or "").split("<")[0].strip().lower()
        ranked = [t for t in (multiword + singleword) if t.lower() != sender_name_clean]
        terms_list = ranked[:3]
        logger.info(f"Pre-retrieval terms={terms_list}")

        if not terms_list:
            return context_snippets, terms_list

        ctx_conn = None
        try:
            ctx_conn = _imap_connect(account_id, owner=owner)
            for folder in ["INBOX", "Sent", "Archive", "Drafts"]:
                try:
                    st_sel, _sd = ctx_conn.select(_q(folder), readonly=True)
                    if st_sel != "OK":
                        continue
                except Exception:
                    continue
                hits: list = []
                for term in terms_list:
                    try:
                        safe_term = term.replace('"', '').replace('\\', '')
                        st, data2 = ctx_conn.uid("SEARCH", None, "TEXT", f'"{safe_term}"')
                        if st != "OK" or not data2 or not data2[0]:
                            continue
                        all_hits = data2[0].split()
                        logger.info(f"  [{folder}] term={term!r} hits={len(all_hits)}")
                        hits += [(term, h.decode() if isinstance(h, bytes) else str(h)) for h in all_hits[-2:]]
                    except Exception as _e:
                        logger.warning(f"  search {folder} {term!r} failed: {_e}")
                        continue
                if not hits:
                    continue
                try:
                    want_uids = list(dict.fromkeys(u for _t, u in hits))
                    msgs = _imap_partial_messages(ctx_conn, want_uids, prefetch_whole=True)
                    msgs.update(_imap_whole_messages(ctx_conn, [u for u in want_uids if u not in msgs]))
                except Exception as _e:
                    logger.warning(f"  fetch {folder} hits failed: {_e}")
                    continue
                for term, huid in hits:
                    hmsg = msgs.get(huid)
                    if hmsg is None:
                        continue
                    try:
                        hsubj = _decode_header(hmsg.get("Subject", ""))
                        hfrom = _decode_header(hmsg.get("From", ""))
                        hdate = hmsg.get("Date", "")
                        hbody = _extract_text(hmsg)[:600]
                        context_snippets.append(
                            f"[{folder} match for \"{term}\"]\nFrom: {hfrom}\nDate: {hdate}\nSubject: {hsubj}\n{hbody}"
                        )
                    except Exception:
                        continue
        except Exception as _e:
            logger.warning(f"IMAP context search failed: {_e}")
        finally:
            if ctx_conn:
                try: ctx_conn.logout()
                except Exception: pass

        try:
            from src.entities.store import person_contacts
            all_contacts = person_contacts(owner or None) if contacts_allowed else []
            for term in terms_list:
                t_lower = term.lower()
                matches = [c for c in all_contacts
                           if t_lower in (c.get("name") or "").lower()
                           or any(t_lower in (e or "").lower() for e in (c.get("emails") or []))]
                for c in matches[:2]:
                    parts = [f"Name: {c.get('name','')}"]
                    if c.get("emails"):
                        parts.append(f"Email: {', '.join(c['emails'])}")
                    if c.get("phones"):
                        parts.append(f"Phone: {', '.join(c['phones'])}")
                    context_snippets.append(f"[Contact match for \"{term}\"] " + ", ".join(parts))
        except Exception:
            pass
    except Exception as e:
        logger.warning(f"Pre-retrieval failed: {e}")
    logger.info(f"Pre-retrieval snippets={len(context_snippets)}")
    return context_snippets, terms_list


_EMAIL_REPLY_SYS_PROMPT_BASE = (
    "You are drafting an email reply. Write only the reply body, no subject line, "
    "and no extra commentary. The saved WRITING STYLE below outranks generic tone guidance. "
    "If the saved style says to use a greeting/sign-off, include them. For English replies, "
    "default to 'Hi [Name]' rather than 'Hey'. Be direct and concise. Match the tone of the "
    "original email without violating the saved style.\n\n"
    "MECHANICAL STYLE RULES — CRITICAL: Never use an em dash or en dash; use -- instead. "
    "Never use curly apostrophes; write I'm, don't, we'll with straight '. Do not start "
    "with 'Hey' unless the saved style explicitly requests it.\n\n"
    "IDENTITY RULE — CRITICAL: write as the user/mailbox owner only. NEVER sign as, "
    "speak as, or imply you are the recipient, original sender, quoted sender, spouse, "
    "assistant, company, or any third party. Do not copy a name from the quoted thread "
    "into the sign-off. If a writing style below names a signature, use only that "
    "signature; otherwise omit the sign-off.\n\n"
    "CRITICAL RULE: NEVER invent facts, names, dates, phone numbers, emails, addresses, "
    "or any specifics not explicitly present in the RELEVANT CONTEXT section below or "
    "the original email itself. If the sender asks for information you don't have in "
    "the context, say plainly that you don't have it on hand — do NOT guess or fabricate. "
    "Do not promise to 'look it up' or 'get back to you soon' as a way to pad the reply. "
    "If you have no real information to offer, write a short honest reply (2-4 sentences max).\n\n"
    "OUTPUT FORMAT — IMPORTANT: Put ONLY the final email reply between these exact markers, "
    "each on its own line:\n"
    "<<<REPLY>>>\n"
    "(the reply body goes here)\n"
    "<<<END>>>\n"
    "Start with <<<REPLY>>> immediately. Do not output reasoning, planning, or notes-to-self. "
    "Only the final reply belongs between <<<REPLY>>> and <<<END>>>."
)


class SendEmailRequest(BaseModel):
    to: str
    cc: Optional[str] = None
    bcc: Optional[str] = None
    subject: str
    body: str
    body_html: Optional[str] = None
    in_reply_to: Optional[str] = None
    references: Optional[str] = None
    attachments: Optional[List[str]] = None
    account_id: Optional[str] = None
    source_uid: Optional[str] = None
    source_folder: Optional[str] = None
    draft_uid: Optional[str] = None
    draft_folder: Optional[str] = None
    outis_kind: Optional[str] = None
    wait_for_delivery: bool = False


class ExtractStyleRequest(BaseModel):
    sample_count: Optional[int] = 20
