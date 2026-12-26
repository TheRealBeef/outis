"""Email MCP read and attachments."""

import email
import email.header
import email.utils
import re
import sys
import os
import os.path
from pathlib import Path
from src.mail.imap_common import (
    decode_header as _decode_header, extract_text as _extract_text, is_body_text, quote_mailbox as _q,
)
from src.constants import MAIL_ATTACHMENTS_DIR
from .config import _b, _current_owner, _imap_connect, _list_accounts_raw, _load_config
from .fixtures import _fixture_attachment_source, _fixture_read_email


def _list_attachments_from_msg(msg):
    if not msg.is_multipart() and msg.get_content_maintype() == "text":
        return []
    attachments = []
    idx = 0
    for part in msg.walk():
        if part.is_multipart():
            continue
        ct = part.get_content_type()
        if is_body_text(part):
            continue
        filename = part.get_filename()
        if filename:
            filename = _decode_header(filename)
        else:
            filename = f"attachment_{idx}"
        payload = part.get_payload(decode=True)
        size = len(payload) if payload else 0
        attachments.append({
            "index": idx,
            "filename": filename,
            "content_type": ct,
            "size": size,
        })
        idx += 1
    return attachments


def _extract_attachment_to_disk(msg, index, target_dir):
    if not msg.is_multipart() and msg.get_content_maintype() == "text":
        return None
    idx = 0
    for part in msg.walk():
        if part.is_multipart():
            continue
        if is_body_text(part):
            continue
        if idx == index:
            return _write_part_to_disk(part, idx, target_dir)
        idx += 1
    return None


def _write_part_to_disk(part, idx, target_dir):
    filename = part.get_filename()
    if filename:
        filename = _decode_header(filename)
    else:
        filename = f"attachment_{idx}"
    safe_name = re.sub(r"[^\w\s\-.]", "_", filename).strip()
    payload = part.get_payload(decode=True)
    if not payload:
        return None
    os.makedirs(target_dir, exist_ok=True)
    filepath = os.path.join(target_dir, safe_name)
    with open(filepath, "wb") as f:
        f.write(payload)
    return filepath


def _uid_str(uid) -> str:
    return uid.decode() if isinstance(uid, (bytes, bytearray)) else str(uid)


def _bs_attachment_leaves(body) -> list:
    """[(part number, header-only leaf Message, encoded size)] in `_list_attachments_from_msg` order."""
    from src.mail.route_helpers import _bs_leaf_message, _bs_leaves, leaf_is_body_text
    if not isinstance(body[0], list):
        leaf = _bs_leaf_message(body)
        if leaf.get_content_maintype() == "text":
            return []
        try:
            size = int(str(body[6] if len(body) > 6 else 0) or 0)
        except ValueError:
            size = 0
        return [("1", leaf, size)]
    leaves: list = []
    _bs_leaves(body, "", leaves)
    return [leaf for leaf in leaves if not leaf_is_body_text(leaf[1])]


def _heads_and_leaves(conn, uid: str):
    """(heads, attachment leaves, prefixes) from one FETCH (small mail whole in it); None = whole-message path."""
    from src.constants import MAIL_PREFETCH_WHOLE_BYTES
    from src.mail.route_helpers import _imap_heads_structures
    prefixes: dict = {}
    heads = _imap_heads_structures(conn, [uid], whole_prefix=MAIL_PREFETCH_WHOLE_BYTES, prefixes=prefixes)
    if uid not in heads:
        return None
    try:
        return heads, _bs_attachment_leaves(heads[uid][1]), prefixes
    except Exception:
        return None


def _imap_read_parts(conn, uid: str):
    """(Message with full header + body text leaves, attachment list) for `_read_email`; None = whole-message path."""
    from src.constants import MAIL_PREFETCH_WHOLE_BYTES
    from src.mail.route_helpers import _imap_partial_messages
    got = _heads_and_leaves(conn, uid)
    if got is None:
        return None
    heads, leaves, prefixes = got
    msg = _imap_partial_messages(conn, [uid], heads=heads, whole_below=MAIL_PREFETCH_WHOLE_BYTES,
                                 prefixes=prefixes).get(uid)
    if msg is None:
        return None
    if heads[uid][3] is not None:
        return msg, _list_attachments_from_msg(msg)
    attachments = []
    for idx, (_num, leaf, size) in enumerate(leaves):
        name = leaf.get_filename()
        b64 = str(leaf.get("Content-Transfer-Encoding", "")).lower() == "base64"
        attachments.append({
            "index": idx,
            "filename": _decode_header(name) if name else f"attachment_{idx}",
            "content_type": leaf.get_content_type(),
            "size": size * 57 // 78 if b64 else size,
        })
    return msg, attachments


def _imap_attachment_part(conn, uid: str, index: int):
    """Attachment `index` as a leaf Message with payload (one part FETCH; small mail rides whole on the header FETCH).
    ("msg", Message) = whole message; ("part", leaf|None); None = whole-message path."""
    from src.mail.route_helpers import _imap_fetch_part
    got = _heads_and_leaves(conn, uid)
    if got is None:
        return None
    heads, leaves, _prefixes = got
    if heads[uid][3] is not None:
        return "msg", email.message_from_bytes(heads[uid][3])
    if not 0 <= index < len(leaves):
        return "part", None
    num, leaf, _size = leaves[index]
    _mime, raw = _imap_fetch_part(conn, uid, num)
    if raw is None:
        return None
    leaf.set_payload(raw.decode("ascii", "surrogateescape"))
    return "part", leaf


def _read_email(uid=None, message_id=None, folder="INBOX", account=None):
    """Full email by UID or Message-ID."""
    fixture = _fixture_read_email(uid=uid, message_id=message_id, folder=folder, account=account)
    if fixture is not None:
        return fixture
    cfg = _load_config(account)
    conn = None
    try:
        # sign-in / folder failure = could not check, never "not found"
        try:
            conn = _imap_connect(account)
        except Exception as exc:
            return {"error": f"Could not sign in to the mail account: {exc}", "unchecked": True}
        try:
            status, detail = conn.select(_q(folder), readonly=True)
        except Exception as exc:
            status, detail = "NO", [str(exc).encode()]
        if status != "OK":
            why = (detail[0].decode(errors="replace") if detail and isinstance(detail[0], bytes)
                   else str(detail[0] if detail else "")) or "no details"
            return {"error": f"Could not open folder {folder}: {why}", "unchecked": True}

        if message_id and not uid:
            status, data = conn.uid("SEARCH", None, f'(HEADER Message-ID "{message_id}")')
            if status != "OK" or not data[0]:
                return {"error": f"Email not found with Message-ID: {message_id}"}
            uid = data[0].split()[-1]

        if not uid:
            return {"error": "No UID or Message-ID provided"}

        uid = _uid_str(uid)
        partial = _imap_read_parts(conn, uid)
        if partial is not None:
            msg, attachments = partial
        else:
            status, msg_data = conn.uid("FETCH", _b(uid), "(BODY.PEEK[])")
            if status != "OK":
                return {"error": f"Failed to fetch email UID {uid}"}
            if not msg_data or not msg_data[0] or not isinstance(msg_data[0], tuple) or len(msg_data[0]) < 2:
                return {"error": (
                    f"Email not found with UID {uid} in folder {folder}. "
                    "UIDs are folder-specific; use the account and folder from the selected search/list result."
                )}
            msg = email.message_from_bytes(msg_data[0][1])
            attachments = _list_attachments_from_msg(msg)

        subject = _decode_header(msg.get("Subject", "(no subject)"))
        sender = _decode_header(msg.get("From", "unknown"))
        date_str = msg.get("Date", "")
        message_id_header = msg.get("Message-ID", "")
        body = _extract_text(msg)

        sender_name, sender_addr = email.utils.parseaddr(sender)

        return {
            "uid": uid,
            "account": cfg.get("account_name") or cfg.get("imap_user") or "default",
            "account_email": cfg.get("imap_user") or cfg.get("from_address") or "",
            "account_id": cfg.get("account_id"),
            "message_id": message_id_header,
            "subject": subject,
            "from": sender_name or sender_addr,
            "from_address": sender_addr,
            "date": date_str,
            "body": body,
            "attachments": attachments,
        }
    finally:
        if conn:
            try: conn.logout()
            except Exception: pass


def _read_email_across_accounts(uid=None, message_id=None, folder="INBOX"):
    fixture = _fixture_read_email(uid=uid, message_id=message_id, folder=folder, account=None)
    if fixture is not None:
        return fixture
    rows = _list_accounts_raw()
    matches = []
    errors = []
    unchecked = []
    for row in rows:
        account_selector = row.get("id") or row.get("name") or row.get("imap_user")
        account_name = row.get("name") or row.get("imap_user") or row.get("id") or "unknown"
        account_email = row.get("imap_user") or row.get("from_address") or ""
        result = _read_email(
            uid=uid,
            message_id=message_id,
            folder=folder,
            account=account_selector,
        )
        if "error" in result:
            errors.append(f"{account_name} <{account_email}>: {result['error']}")
            if result.get("unchecked"):
                unchecked.append(account_name)
            continue
        matches.append(result)
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        accounts = ", ".join(
            f"{m.get('account')} <{m.get('account_email')}>" for m in matches
        )
        return {
            "error": (
                f"UID {uid or message_id} exists in multiple accounts: {accounts}. "
                "Call read_email again with the account name/email."
            )
        }
    if unchecked and len(unchecked) == len(rows):
        return {"error": f"Could not check any account: {'; '.join(errors)}", "unchecked": True}
    if unchecked:
        return {"error": (f"Email not found in the accounts checked; could not check "
                          f"{', '.join(unchecked)}. Details: {'; '.join(errors)}")}
    return {"error": f"Email not found in any configured account. Checked: {'; '.join(errors)}"}


def _attachment_dir(folder, uid, account_id) -> Path:
    """Owner/account-scoped extraction dir; ``folder`` untrusted, never a path part."""
    from src.mail.attachment_paths import attachment_scope_dir

    return attachment_scope_dir(
        MAIL_ATTACHMENTS_DIR, folder, uid, owner=_current_owner(), account_id=account_id,
    )


def _download_attachment(uid, index, folder="INBOX", account=None):
    """Extract attachment; return local path."""
    fixture = _fixture_attachment_source(uid, index, folder=folder, account=account)
    if fixture is not None:
        _row, att = fixture
        filename = str(att.get("filename") or f"attachment-{index}.txt")
        safe_name = re.sub(r"[^\w\s\-.]", "_", filename).strip() or f"attachment-{index}.txt"
        content = str(att.get("content") or "")
        target_dir = _attachment_dir(folder, uid, _row.get("account_id") or account)
        path = target_dir / safe_name
        size = len(content.encode("utf-8"))
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode("utf-8"))
            size = path.stat().st_size
        except Exception as exc:
            print(f"fixture attachment write failed for {path}: {exc}", file=sys.stderr)
        return {
            "path": str(path),
            "filename": safe_name,
            "size": size,
            "content": content,
            "content_type": str(att.get("content_type") or "application/octet-stream"),
        }
    conn = None
    got = None
    try:
        conn = _imap_connect(account)
        conn.select(_q(folder), readonly=True)
        got = _imap_attachment_part(conn, _uid_str(uid), int(index))
        if got is None:
            status, msg_data = conn.uid("FETCH", _b(uid), "(BODY.PEEK[])")
    finally:
        if conn:
            try: conn.logout()
            except Exception: pass
    if got is None:
        if status != "OK":
            return {"error": f"Failed to fetch email UID {uid}"}
        got = "msg", email.message_from_bytes(msg_data[0][1])

    target_dir = _attachment_dir(folder, uid, _load_config(account).get("account_id") or account)
    kind, src = got
    if kind == "msg":
        filepath = _extract_attachment_to_disk(src, index, target_dir)
    else:
        filepath = _write_part_to_disk(src, index, target_dir) if src is not None else None
    if not filepath:
        return {"error": f"Attachment index {index} not found"}
    size = os.path.getsize(filepath)
    from src.mail.attachment_text import attachment_text
    return {"path": filepath, "filename": os.path.basename(filepath), "size": size,
            **attachment_text(filepath)}
