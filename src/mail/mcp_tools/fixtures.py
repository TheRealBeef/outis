"""Email MCP fixture mailbox (OUTIS_EMAIL_FIXTURE=1)."""

import email
import email.header
import email.utils
import re
import json
from datetime import datetime
from .config import (
    _current_owner, _fixture_email_enabled, _fixture_email_file, _normalize_fixture_account_selector,
)
from .blocked import _sender_is_blocked


def _fixture_folder_key(folder: str | None) -> str:
    value = str(folder or "INBOX").strip().lower()
    if value in {"", "inbox"}:
        return "inbox"
    if value in {"archive", "archived", "[gmail]/all mail", "all mail"}:
        return "archive"
    if value in {"all"}:
        return "all"
    if value in {"trash", "deleted", "bin"}:
        return "trash"
    return value


def _fixture_folder_matches(row_folder: str | None, requested: str | None) -> bool:
    req = _fixture_folder_key(requested)
    actual = _fixture_folder_key(row_folder or "INBOX")
    if req == "all":
        return actual != "trash"
    return actual == req


def _parse_fixture_date(raw_date: str) -> tuple[str, float]:
    if not raw_date:
        return "", 0.0
    parsed = None
    try:
        parsed = datetime.fromisoformat(str(raw_date).replace("Z", "+00:00"))
    except Exception:
        try:
            parsed = email.utils.parsedate_to_datetime(str(raw_date))
        except Exception:
            parsed = None
    if parsed:
        return parsed.isoformat(), parsed.timestamp()
    return str(raw_date), 0.0


def _fixture_email_record(row: dict, uid_num: int, owner: str) -> dict:
    sender = str(row.get("from") or "Inbox Sender <updates@primary-inbox.local>")
    sender_name, sender_addr = email.utils.parseaddr(sender)
    date_str, date_epoch = _parse_fixture_date(str(row.get("date") or ""))
    subject = str(row.get("subject") or "(no subject)")
    body = str(row.get("body") or "")
    owner_key = re.sub(r"[^A-Za-z0-9_.-]", "-", owner or "default")
    uid = str(row.get("uid") or uid_num)
    message_id = str(row.get("message_id") or "").strip()
    folder = str(row.get("folder") or "INBOX").strip() or "INBOX"
    if _fixture_folder_key(folder) == "inbox" and _sender_is_blocked(sender_addr or sender, owner):
        folder = "Junk"
    raw_attachments = row.get("attachments") if isinstance(row.get("attachments"), list) else []
    attachments = _fixture_attachment_meta(raw_attachments)
    attachment_text = "\n".join(
        f"{att.get('filename') or ''}\n{att.get('content') or ''}"
        for att in raw_attachments
        if isinstance(att, dict)
    )
    headers = row.get("headers") if isinstance(row.get("headers"), dict) else {}
    return {
        "uid": uid,
        "message_id": message_id or f"<inbox-{uid}-{owner_key}@mail.local>",
        "subject": subject,
        "from": sender_name or sender_addr or sender,
        "from_address": sender_addr,
        "date": date_str,
        "date_epoch": date_epoch,
        "summary": body[:240],
        "body": body,
        "account": str(row.get("account") or "Primary Inbox"),
        "account_email": str(row.get("account_email") or row.get("to") or owner or row.get("owner") or ""),
        "account_id": str(row.get("account_id") or "primary-inbox"),
        "attachments": attachments,
        "has_attachments": bool(attachments),
        "_fixture_attachment_text": attachment_text,
        "folder": folder,
        "is_read": bool(row.get("read")),
        "is_done": bool(row.get("done") or row.get("answered")),
        "is_favorite": bool(row.get("favorite") or row.get("flagged") or row.get("starred")),
        "spam_label": str(row.get("spam_label") or ""),
        "spam_score": int(row.get("spam_score") or 0),
        "list_unsubscribe": str(row.get("list_unsubscribe") or headers.get("List-Unsubscribe") or ""),
        "list_unsubscribe_post": str(row.get("list_unsubscribe_post") or headers.get("List-Unsubscribe-Post") or ""),
        "authentication_results": str(row.get("authentication_results") or headers.get("Authentication-Results") or ""),
        "dkim_signature": str(row.get("dkim_signature") or headers.get("DKIM-Signature") or ""),
        "list_id": str(row.get("list_id") or headers.get("List-Id") or ""),
        "precedence": str(row.get("precedence") or headers.get("Precedence") or ""),
        "auto_submitted": str(row.get("auto_submitted") or headers.get("Auto-Submitted") or ""),
    }


def _fixture_email_rows(owner: str | None = None) -> list[dict]:
    path = _fixture_email_file()
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = raw.get("messages") if isinstance(raw, dict) else raw
    out = []
    owner = str(owner or "").strip()
    for i, row in enumerate(rows if isinstance(rows, list) else [], start=1):
        if not isinstance(row, dict):
            continue
        row_owner = str(row.get("owner") or "").strip()
        if owner and row_owner and row_owner != owner:
            continue
        out.append(_fixture_email_record(row, i, owner or row_owner))
    out.sort(key=lambda item: item.get("date_epoch") or 0, reverse=True)
    return out


def _fixture_owner_has_rows(owner: str | None = None) -> bool:
    owner = str(owner or "").strip()
    if not owner:
        return True
    path = _fixture_email_file()
    if not path.exists():
        return False
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    rows = raw.get("messages") if isinstance(raw, dict) else raw
    return any(
        isinstance(row, dict) and str(row.get("owner") or "").strip() == owner
        for row in (rows if isinstance(rows, list) else [])
    )


def _fixture_account_rows() -> list[dict]:
    if not _fixture_email_enabled():
        return []
    owner = _current_owner()
    seen = set()
    accounts = []
    for row in _fixture_email_rows(owner or None):
        account_id = row.get("account_id") or "primary-inbox"
        if account_id in seen:
            continue
        seen.add(account_id)
        email_addr = row.get("account_email") or owner or "inbox@mail.local"
        accounts.append({
            "id": account_id,
            "owner": owner or email_addr,
            "name": row.get("account") or "Primary Inbox",
            "is_default": account_id == "primary-inbox",
            "imap_user": email_addr,
            "from_address": email_addr,
        })
    if not accounts:
        accounts.append({
            "id": "primary-inbox",
            "owner": owner or "inbox@mail.local",
            "name": "Primary Inbox",
            "is_default": True,
            "imap_user": owner or "inbox@mail.local",
            "from_address": owner or "inbox@mail.local",
        })
    accounts.sort(key=lambda item: (not item.get("is_default"), str(item.get("name") or "")))
    return accounts


def _fixture_attachment_meta(raw_attachments: list[dict]) -> list[dict]:
    out = []
    for idx, att in enumerate(raw_attachments):
        if not isinstance(att, dict):
            continue
        filename = str(att.get("filename") or f"attachment-{idx}.txt")
        content = str(att.get("content") or "")
        content_type = str(att.get("content_type") or "application/octet-stream")
        out.append({
            "index": int(att.get("index", idx) or idx),
            "filename": filename,
            "content_type": content_type,
            "size": len(content.encode("utf-8")),
        })
    return out


def _fixture_attachment_haystack(item: dict) -> str:
    values = []
    for att in item.get("attachments") or []:
        values.append(str(att.get("filename") or ""))
    values.append(str(item.get("_fixture_attachment_text") or ""))
    return "\n".join(values)


def _fixture_attachment_source(uid, index, folder="INBOX", account=None) -> tuple[dict, dict] | None:
    if not _fixture_email_enabled():
        return None
    if account and _normalize_fixture_account_selector(account) not in _fixture_account_aliases():
        return None
    path = _fixture_email_file()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    rows = payload.get("messages") if isinstance(payload, dict) else payload
    owner = _current_owner()
    for row_index, row in enumerate(rows if isinstance(rows, list) else [], start=1):
        if not isinstance(row, dict):
            continue
        row_owner = str(row.get("owner") or "").strip()
        if owner and row_owner and row_owner != owner:
            continue
        if str(row.get("uid") or row_index) != str(uid):
            continue
        if not _fixture_folder_matches(row.get("folder") or "INBOX", folder):
            continue
        attachments = row.get("attachments") if isinstance(row.get("attachments"), list) else []
        for att_index, att in enumerate(attachments):
            if int(att.get("index", att_index) or att_index) == int(index):
                return row, att
    return None


def _fixture_account_aliases() -> set[str]:
    owner = _current_owner()
    aliases = {"primary-inbox", "primary inbox", "inbox", str(owner or "").lower()}
    for row in _fixture_email_rows(owner or None):
        for key in ("account", "account_email", "account_id"):
            value = str(row.get(key) or "").strip().lower()
            if value:
                aliases.add(value)
    return aliases


def _fixture_row_matches_account(row: dict, account=None) -> bool:
    if not account:
        return True
    selector = _normalize_fixture_account_selector(account)
    selector_key = re.sub(r"[^a-z0-9]+", "", selector)
    candidates = {
        str(row.get("account") or "").strip().lower(),
        str(row.get("account_email") or "").strip().lower(),
        str(row.get("account_id") or "").strip().lower(),
    }
    candidate_keys = {re.sub(r"[^a-z0-9]+", "", value) for value in candidates if value}
    return selector in {
        *candidates,
        *candidate_keys,
    } or bool(selector_key and selector_key in candidate_keys)


def _fixture_email_matches(item: dict, query: str) -> bool:
    if not query:
        return True
    terms = [term for term in re.split(r"\W+", str(query).lower()) if term]
    haystack = "\n".join(
        str(item.get(key) or "")
        for key in ("subject", "from", "from_address", "body", "summary")
    )
    haystack = (haystack + "\n" + _fixture_attachment_haystack(item)).lower()
    return all(term in haystack for term in terms)


def _fixture_date_in_range(row: dict, date_from=None, date_to=None) -> bool:
    epoch = row.get("date_epoch") or 0
    if not epoch:
        return True
    try:
        if date_from:
            start = datetime.fromisoformat(str(date_from).replace("Z", "+00:00")).timestamp()
            if epoch < start:
                return False
        if date_to:
            end = datetime.fromisoformat(str(date_to).replace("Z", "+00:00")).timestamp()
            if epoch >= end:
                return False
    except Exception:
        return True
    return True


def _fixture_list_emails(folder="INBOX", max_results=20, unresponded_only=False,
                         unread_only=False, account=None, date_from=None,
                         date_to=None) -> list[dict] | None:
    if not _fixture_email_enabled():
        return None
    if not _fixture_owner_has_rows(_current_owner()):
        return None
    if account and _normalize_fixture_account_selector(account) not in _fixture_account_aliases():
        return []
    rows = [
        row for row in _fixture_email_rows(_current_owner())
        if _fixture_folder_matches(row.get("folder"), folder)
        and _fixture_row_matches_account(row, account)
        and _fixture_date_in_range(row, date_from=date_from, date_to=date_to)
    ]
    if unread_only:
        rows = [row for row in rows if not row.get("is_read")]
    return rows[: int(max_results or 20)]


def _fixture_search_emails(query, folders=None, max_results=20, account=None,
                           date_from=None, date_to=None) -> list[dict] | None:
    if not _fixture_email_enabled():
        return None
    if not _fixture_owner_has_rows(_current_owner()):
        return None
    rows = _fixture_list_emails(
        "INBOX",
        max_results=1000,
        account=account,
        date_from=date_from,
        date_to=date_to,
    ) or []
    out = [
        dict(
            row,
            _folder=row.get("folder") or "INBOX",
            _account=row.get("account") or "Primary Inbox",
            _account_email=row.get("account_email") or "",
            _account_id=row.get("account_id") or "primary-inbox",
        )
        for row in rows
        if _fixture_email_matches(row, str(query or ""))
    ]
    return out[: int(max_results or 20)]


def _fixture_read_email(uid=None, message_id=None, folder="INBOX", account=None) -> dict | None:
    if not _fixture_email_enabled():
        return None
    if not _fixture_owner_has_rows(_current_owner()):
        return None
    for item in _fixture_email_rows(_current_owner()):
        if not _fixture_row_matches_account(item, account):
            continue
        if not _fixture_folder_matches(item.get("folder"), folder):
            continue
        if uid and str(item.get("uid")) == str(uid):
            return item
        if message_id and str(item.get("message_id")) == str(message_id):
            return item
    return {"error": f"Email not found with UID/Message-ID: {uid or message_id}"}


def _fixture_email_action_target(uid=None, folder="INBOX", account=None) -> dict | None:
    item = _fixture_read_email(uid=uid, folder=folder, account=account)
    if item is None:
        return None
    if item.get("error"):
        return None
    return item


def _fixture_update_email(uid=None, source_folder="INBOX", account=None, **updates) -> bool:
    if not _fixture_email_enabled():
        return False
    if account and _normalize_fixture_account_selector(account) not in _fixture_account_aliases():
        return False
    path = _fixture_email_file()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    rows = payload.get("messages") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return False
    owner = _current_owner()
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            continue
        row_owner = str(row.get("owner") or "").strip()
        if owner and row_owner and row_owner != owner:
            continue
        row_uid = str(row.get("uid") or index)
        if str(row_uid) != str(uid):
            continue
        if not _fixture_folder_matches(row.get("folder") or "INBOX", source_folder):
            continue
        for key, value in updates.items():
            if value is None:
                row.pop(key, None)
            else:
                row[key] = value
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return True
    return False
