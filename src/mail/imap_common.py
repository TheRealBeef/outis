"""Mail helpers shared by the web routes (routes / route_helpers) and the agent's mail tools (mcp_server), so
both see the same accounts, folders and text.

No FastAPI here; ``imap_connect`` imports the connection policy from route_helpers lazily.
"""
from __future__ import annotations

import email.header
import html
import logging
import re
import ssl

from src.constants import MAIL_CA_FILE

logger = logging.getLogger(__name__)

_LIST_NAME_RE = re.compile(r'"([^"]*)"\s*$|(\S+)\s*$')

_ROLE_FLAGS = {
    "trash": ("\\Trash",),
    "archive": ("\\Archive", "\\All"),
    "junk": ("\\Junk",),
    "sent": ("\\Sent",),
    "drafts": ("\\Drafts",),
    "starred": ("\\Flagged",),
}
_ROLE_NAMES = {
    "trash": ("Trash", "[Gmail]/Trash", "[Google Mail]/Trash", "Bin", "[Gmail]/Bin", "Deleted Messages",
              "Deleted Items"),
    "archive": ("Archive", "Archives", "[Gmail]/All Mail", "[Google Mail]/All Mail", "All Mail"),
    "junk": ("Junk", "Spam", "[Gmail]/Spam", "[Google Mail]/Spam"),
    "sent": ("Sent", "[Gmail]/Sent Mail", "[Google Mail]/Sent Mail", "Sent Mail", "Sent Items", "INBOX.Sent"),
    "drafts": ("Drafts", "[Gmail]/Drafts", "[Google Mail]/Drafts", "Draft", "INBOX.Drafts"),
    "starred": ("Starred", "[Gmail]/Starred", "[Google Mail]/Starred", "Flagged"),
}
_SENT_CANDIDATES = ("Sent", "[Gmail]/Sent Mail", "Sent Mail", "Sent Items", "INBOX.Sent")


def _field(row, key: str) -> str:
    value = row.get(key) if isinstance(row, dict) else getattr(row, key, None)
    return str(value or "").strip()


def account_visible_to_owner(row, owner: str) -> bool:
    """Owner may use the account: owns it, or an ownerless legacy row whose mailbox is theirs.
    Case-insensitive. ``row``: ORM row or dict."""
    want = str(owner or "").strip().casefold()
    row_owner = _field(row, "owner").casefold()
    if row_owner:
        return row_owner == want
    return bool(want) and want in {_field(row, "imap_user").casefold(), _field(row, "from_address").casefold()}


def mail_ssl_context() -> ssl.SSLContext:
    """Verifying TLS for mail servers; trusts ``OUTIS_MAIL_CA_FILE`` on top of the public CAs."""
    context = ssl.create_default_context()
    if MAIL_CA_FILE:
        context.load_verify_locations(cafile=MAIL_CA_FILE)
    return context


def expunge_only(conn, uids) -> bool:
    """Expunge only `uids`, never other clients' \\Deleted mail. False: nothing expunged."""
    mine = [u.decode() if isinstance(u, bytes) else str(u) for u in uids if u]
    if not mine:
        return True
    caps = {str(c).upper() for c in (getattr(conn, "capabilities", None) or ())}
    if "UIDPLUS" in caps:
        try:
            if conn.uid("EXPUNGE", ",".join(mine).encode())[0] == "OK":
                return True
        except Exception:
            logger.debug("UID EXPUNGE failed; trying the guarded EXPUNGE", exc_info=True)
    status, data = conn.uid("SEARCH", None, "DELETED")
    if status != "OK":
        logger.warning("Could not list \\Deleted mail; not expunging %d message(s)", len(mine))
        return False
    flagged = [u.decode(errors="ignore") if isinstance(u, bytes) else str(u)
               for u in ((data[0] or b"").split() if data and data[0] else [])]
    others = [u for u in flagged if u not in set(mine)]
    if others:
        others_set = ",".join(others).encode()
        if conn.uid("STORE", others_set, "-FLAGS", "\\Deleted")[0] != "OK":
            logger.warning("Other \\Deleted mail could not be unflagged; not expunging")
            return False
        try:
            conn.expunge()
        finally:
            conn.uid("STORE", others_set, "+FLAGS", "\\Deleted")
        return True
    conn.expunge()
    return True


def quote_mailbox(name: str) -> str:
    """Quote IMAP mailbox name (escape ``\\`` and ``"``)."""
    return '"' + (name or "").replace("\\", "\\\\").replace('"', '\\"') + '"'


def folder_name_from_list_line(line) -> str | None:
    decoded = line.decode() if isinstance(line, bytes) else str(line)
    match = _LIST_NAME_RE.search(decoded)
    if not match:
        return None
    return match.group(1) or match.group(2)


def list_imap_folders(conn) -> tuple[list, list[str]]:
    """(LIST lines, folder names); empty on any error."""
    try:
        status, folders = conn.list()
        if status != "OK" or not folders:
            return [], []
        names = [name for name in (folder_name_from_list_line(f) for f in folders) if name]
        return folders, names
    except Exception:
        return [], []


def resolve_mail_folder(conn, preferred: str, role: str = "") -> str:
    """Provider folder for a role (Gmail [Gmail]/Bin, [Gmail]/Spam ...); ``preferred`` when nothing fits."""
    folders, names = list_imap_folders(conn)
    if preferred and preferred in names:
        return preferred
    flags = _ROLE_FLAGS.get(role, ())
    for f in folders:
        decoded = f.decode() if isinstance(f, bytes) else str(f)
        if any(flag in decoded for flag in flags):
            name = folder_name_from_list_line(f)
            if name:
                return name
    lower_map = {n.lower(): n for n in names}
    for candidate in _ROLE_NAMES.get(role, ()):
        found = lower_map.get(candidate.lower())
        if found:
            return found
    return preferred


def folder_role_from_name(name: str) -> str:
    lower = (name or "").lower()
    if "trash" in lower or "bin" in lower or "deleted" in lower:
        return "trash"
    if "spam" in lower or "junk" in lower:
        return "junk"
    if "archive" in lower or "all mail" in lower:
        return "archive"
    return ""


def detect_sent_folder(conn) -> str:
    """Server's Sent folder: ``\\Sent`` LIST flag, else a known name, else 'Sent'."""
    folders, names = list_imap_folders(conn)
    for f in folders:
        decoded = f.decode() if isinstance(f, bytes) else str(f)
        if r"\Sent" in decoded:
            name = folder_name_from_list_line(f)
            if name:
                return name
    for candidate in _SENT_CANDIDATES:
        if candidate in names:
            return candidate
    return "Sent"


def decode_header(raw) -> str:
    if not raw:
        return ""
    try:
        return str(email.header.make_header(email.header.decode_header(raw)))
    except Exception:
        decoded = []
        for data, charset in email.header.decode_header(raw):
            if isinstance(data, bytes):
                try:
                    decoded.append(data.decode(charset or "utf-8", errors="replace"))
                except (LookupError, ValueError):
                    decoded.append(data.decode("utf-8", errors="replace"))
            else:
                decoded.append(data)
        return "".join(decoded)


def root_is_attachment(msg) -> bool:
    """Single-part non-text mail (bare PDF / image body) = one attachment, no body text."""
    return not msg.is_multipart() and msg.get_content_maintype() != "text"


def _html_to_text(raw_html: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.I)
    text = re.sub(r"</(?:p|div|li|tr|h[1-6])\s*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text)


def decoded_text(part) -> str:
    """Decoded text of one part; an unknown charset label is read as UTF-8."""
    payload = part.get_payload(decode=True)
    if not payload:
        return ""
    try:
        return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    except (LookupError, ValueError):
        return payload.decode("utf-8", errors="replace")


def marked_attachment(part) -> bool:
    return part.get_content_disposition() == "attachment"


def is_body_text(part) -> bool:
    """Part read as message text, not listed as a file."""
    return part.get_content_type() in ("text/plain", "text/html") and not marked_attachment(part)


def extract_text(msg) -> str:
    """Plain-text body: text/plain parts, else the first HTML part as text."""
    if root_is_attachment(msg):
        return ""
    if not msg.is_multipart():
        text = decoded_text(msg)
        if text and msg.get_content_type() == "text/html":
            text = _html_to_text(text)
        return text.strip()
    text_parts = []
    for part in msg.walk():
        ct = part.get_content_type()
        if marked_attachment(part):
            continue
        if ct == "text/plain":
            text = decoded_text(part)
            if text:
                text_parts.append(text)
        elif ct == "text/html" and not text_parts:
            text = decoded_text(part)
            if text:
                text_parts.append(_html_to_text(text).strip())
    return "\n".join(text_parts)


def unsubscribe_candidate_dedupe_key(candidate: dict) -> tuple[str, str, str]:
    list_id = str(candidate.get("list_id") or "").strip().lower()
    method = candidate.get("recommended_method") or {}
    method_kind = str(method.get("kind") or "").strip().lower()
    method_target = str(method.get("target") or "").strip().lower()
    sender = str(candidate.get("from_address") or "").strip().lower()
    # sender is identity; tokenized per-message links would repeat
    if sender:
        return ("sender", sender, "")
    if list_id:
        return ("list", list_id, method_target)
    if method_target:
        return ("method", method_kind, method_target)
    return ("sender", "", str(candidate.get("subject") or "").strip().lower())


def dedupe_unsubscribe_candidates(candidates: list[dict]) -> list[dict]:
    """One candidate per sender / list; highest score wins, counts and uids kept."""
    deduped: dict[tuple[str, str, str], dict] = {}
    for candidate in candidates or []:
        key = unsubscribe_candidate_dedupe_key(candidate)
        uid = str(candidate.get("uid") or "")
        existing = deduped.get(key)
        if not existing:
            deduped[key] = {**candidate, "duplicate_count": 1, "duplicate_uids": [uid]}
            continue
        existing["duplicate_count"] = int(existing.get("duplicate_count") or 1) + 1
        if uid:
            existing.setdefault("duplicate_uids", []).append(uid)
        if int(candidate.get("score") or 0) > int(existing.get("score") or 0):
            deduped[key] = {**candidate, "duplicate_count": existing.get("duplicate_count"),
                            "duplicate_uids": existing.get("duplicate_uids")}
    return list(deduped.values())


def _note_unreached(cfg: dict, exc: BaseException) -> None:
    """Server not reached (refused, DNS, timeout; not TLS / login / policy) inside an automation run: the run ends
    skipped, not failed (src/automations/scheduler/context.py note_unreachable)."""
    import ssl
    from src.mail import route_helpers as rh
    if not isinstance(exc, OSError) or isinstance(exc, (ssl.SSLError, PermissionError, rh.MailServerAddressBlocked)):
        return
    try:
        from src.automations.scheduler.context import note_unreachable
        note_unreachable(f"Mail server {cfg.get('imap_host') or ''}".strip(), type(exc).__name__)
    except Exception:
        pass


def imap_connect(cfg: dict, *, timeout):
    """Logged-in IMAP connection for a resolved account config, with the web's connection
    policy (TLS by port / STARTTLS, private-address rule, Google OAuth). Records the result
    for the account's health dot. Send-only accounts raise EmailNotConfiguredError, unrecorded."""
    from src.mail import route_helpers as rh
    try:
        conn = rh._imap_connect_cfg(cfg, timeout=timeout)
    except rh.EmailNotConfiguredError:
        raise
    except Exception as e:
        rh._record_account_check(cfg.get("account_id"), False,
                                 rh._mail_connection_test_error("IMAP", cfg.get("imap_host") or "", e))
        _note_unreached(cfg, e)
        raise
    rh._record_account_check(cfg.get("account_id"), True)
    return conn
