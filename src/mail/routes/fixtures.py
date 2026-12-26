"""Email routes: fixture mailbox (OUTIS_EMAIL_FIXTURE=1)."""

import os
import email.header
import email.utils
import json
import re
import html
import logging
from datetime import datetime
from pathlib import Path
from src.constants import DATA_DIR
from .index import EMAIL_READ_ATTACHMENT_VERSION
from .tags import _sanitize_visible_email_tags

logger = logging.getLogger(__package__)


def register(router, ctx):
    """Add fixture mailbox (OUTIS_EMAIL_FIXTURE=1) to `router`; closure state shared via `ctx`."""

    def _fixture_email_file() -> Path:
        return Path(DATA_DIR) / "fixture_email_messages.json"

    def _fixture_email_enabled() -> bool:
        return os.environ.get("OUTIS_EMAIL_FIXTURE") == "1" and _fixture_email_file().exists()

    def _fixture_folder_key(folder: str | None) -> str:
        value = str(folder or "INBOX").strip().lower()
        if value in {"", "inbox"}:
            return "inbox"
        if value in {"archive", "archived", "[gmail]/all mail", "all mail"}:
            return "archive"
        if value == "all":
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

    def _fixture_attachment_source(uid: str, index: int, owner: str, folder: str = "INBOX") -> tuple[dict, dict] | None:
        if not _fixture_email_enabled():
            return None
        if not _fixture_owner_has_rows(owner):
            return None
        path = _fixture_email_file()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            logger.debug("fixture email attachment load failed", exc_info=True)
            return None
        rows = payload.get("messages") if isinstance(payload, dict) else payload
        for i, row in enumerate(rows if isinstance(rows, list) else [], start=1):
            if not isinstance(row, dict):
                continue
            row_owner = str(row.get("owner") or "").strip()
            if owner and row_owner and row_owner != owner:
                continue
            if str(row.get("uid") or i) != str(uid):
                continue
            if not _fixture_folder_matches(row.get("folder") or "INBOX", folder):
                continue
            attachments = row.get("attachments") if isinstance(row.get("attachments"), list) else []
            for att_i, att in enumerate(attachments):
                if int(att.get("index", att_i) or att_i) == int(index):
                    return row, att
        return None

    def _fixture_email_rows(owner: str) -> list[dict]:
        path = _fixture_email_file()
        if not path.exists():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            logger.debug("fixture email load failed", exc_info=True)
            return []
        rows = raw.get("messages") if isinstance(raw, dict) else raw
        out = []
        for i, row in enumerate(rows if isinstance(rows, list) else [], start=1):
            if not isinstance(row, dict):
                continue
            row_owner = str(row.get("owner") or "").strip()
            if owner and row_owner and row_owner != owner:
                continue
            out.append(_fixture_email_record(row, i, owner))
        out.sort(key=lambda e: e.get("date_epoch") or 0, reverse=True)
        return out

    def _fixture_owner_has_rows(owner: str) -> bool:
        owner = str(owner or "").strip()
        if not owner:
            return True
        path = _fixture_email_file()
        if not path.exists():
            return False
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            logger.debug("fixture email owner probe failed", exc_info=True)
            return False
        rows = raw.get("messages") if isinstance(raw, dict) else raw
        return any(
            isinstance(row, dict) and str(row.get("owner") or "").strip() == owner
            for row in (rows if isinstance(rows, list) else [])
        )

    def _fixture_email_record(row: dict, uid_num: int, owner: str) -> dict:
        sender = str(row.get("from") or "Inbox Sender <updates@primary-inbox.local>")
        sender_name, sender_addr = email.utils.parseaddr(sender)
        raw_date = str(row.get("date") or "")
        parsed_date = None
        if raw_date:
            try:
                parsed_date = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            except Exception:
                try:
                    parsed_date = email.utils.parsedate_to_datetime(raw_date)
                except Exception:
                    parsed_date = None
        iso_date = parsed_date.isoformat() if parsed_date else raw_date
        date_epoch = parsed_date.timestamp() if parsed_date else 0.0
        subject = str(row.get("subject") or "(no subject)")
        body = str(row.get("body") or "")
        uid = str(row.get("uid") or uid_num)
        owner_key = re.sub(r"[^A-Za-z0-9_.-]", "-", owner or "default")
        message_id = str(row.get("message_id") or "").strip()
        folder = str(row.get("folder") or "INBOX").strip() or "INBOX"
        attachments = _fixture_attachment_meta(row.get("attachments") if isinstance(row.get("attachments"), list) else [])
        is_answered = bool(row.get("done") or row.get("answered"))
        is_flagged = bool(row.get("favorite") or row.get("flagged") or row.get("starred"))
        flags = []
        if row.get("read"):
            flags.append("\\Seen")
        if is_answered:
            flags.append("\\Answered")
        if is_flagged:
            flags.append("\\Flagged")
        tags = _sanitize_visible_email_tags(row.get("tags") or row.get("category_tags") or [], is_answered=is_answered)
        spam_verdict = bool(row.get("spam") or row.get("is_spam_verdict") or row.get("spam_verdict"))
        return {
            "uid": uid,
            "message_id": message_id or f"<inbox-{uid}-{owner_key}@mail.local>",
            "subject": subject,
            "from_name": sender_name or sender_addr or sender,
            "from_address": sender_addr,
            "to": str(row.get("to") or owner or ""),
            "cc": "",
            "date": iso_date,
            "date_display": raw_date,
            "date_epoch": date_epoch,
            "size": len(body.encode("utf-8")),
            "is_read": bool(row.get("read")),
            "is_answered": is_answered,
            "is_done": is_answered,
            "is_flagged": is_flagged,
            "flags": " ".join(flags),
            "has_attachments": bool(attachments),
            "folder": folder,
            "account": str(row.get("account") or "Primary Inbox"),
            "account_email": str(row.get("account_email") or row.get("to") or owner or ""),
            "account_id": str(row.get("account_id") or "primary-inbox"),
            "tags": tags,
            "is_spam_verdict": spam_verdict,
            "spam_reason": str(row.get("spam_reason") or row.get("spam_label") or ""),
            "_fixture_body": body,
            "_fixture_attachments": attachments,
            "_fixture_thread": {"in_reply_to": str(row.get("in_reply_to") or ""),
                                "references": str(row.get("references") or "")},
        }

    def _fixture_email_matches(row: dict, query: str) -> bool:
        terms = [term for term in re.split(r"\W+", str(query or "").lower()) if term]
        if not terms:
            return True
        attachment_text = "\n".join(
            f"{att.get('filename') or ''}\n{att.get('content') or ''}"
            for att in (row.get("attachments") if isinstance(row.get("attachments"), list) else [])
            if isinstance(att, dict)
        )
        haystack = "\n".join(
            str(row.get(key) or "")
            for key in ("subject", "from", "to", "body", "summary", "date")
        ) + "\n" + attachment_text
        haystack = haystack.lower()
        return all(term in haystack for term in terms)

    def _fixture_email_list(folder: str, limit: int, offset: int, filter_: str, from_addr: str | None, owner: str, has_attachments_only: bool = False, query: str = "") -> dict | None:
        if not _fixture_email_enabled():
            return None
        if not _fixture_owner_has_rows(owner):
            return None
        rows = [
            e for e in _fixture_email_rows(owner)
            if _fixture_folder_matches(e.get("folder"), folder)
        ]
        if query:
            raw = []
            path = _fixture_email_file()
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                raw = payload.get("messages") if isinstance(payload, dict) else payload
            except Exception:
                raw = []
            matching_uids = {
                str(row.get("uid") or i)
                for i, row in enumerate(raw if isinstance(raw, list) else [], start=1)
                if isinstance(row, dict)
                and (not owner or not row.get("owner") or row.get("owner") == owner)
                and _fixture_email_matches(row, query)
            }
            rows = [e for e in rows if str(e.get("uid")) in matching_uids]
        if from_addr:
            needle = from_addr.strip().lower()
            rows = [
                e for e in rows
                if needle in (e.get("from_address") or "").lower()
                or needle in (e.get("from_name") or "").lower()
            ]
        if filter_ == "unread":
            rows = [e for e in rows if not e.get("is_read")]
        elif filter_ in {"unanswered", "undone"}:
            rows = [e for e in rows if not e.get("is_answered")]
        elif filter_ == "favorites":
            rows = [e for e in rows if e.get("is_flagged")]
        elif filter_ in {"all", "", None}:
            pass
        elif str(filter_).startswith("tag:"):
            tag_name = str(filter_)[len("tag:"):].strip().lower().replace("_", "-")
            if tag_name == "spam":
                rows = [e for e in rows if e.get("is_spam_verdict")]
            else:
                rows = [e for e in rows if tag_name in (e.get("tags") or [])]
        elif filter_ == "reminders":
            rows = []
        else:
            pass
        if has_attachments_only:
            rows = [e for e in rows if e.get("has_attachments")]
        total = len(rows)
        start = max(0, int(offset or 0))
        stop = start + max(1, min(int(limit or 50), 200))
        visible = []
        for e in rows[start:stop]:
            item = dict(e)
            item.pop("_fixture_body", None)
            item.pop("_fixture_attachments", None)
            item.pop("_fixture_thread", None)
            visible.append(item)
        return {
            "emails": visible,
            "total": total,
            "folder": folder,
            "sync": {"source": "local", "updated_at": datetime.utcnow().isoformat() + "Z"},
        }

    def _fixture_email_read(uid: str, folder: str, owner: str) -> dict | None:
        if not _fixture_email_enabled():
            return None
        if not _fixture_owner_has_rows(owner):
            return None
        for e in _fixture_email_rows(owner):
            if not _fixture_folder_matches(e.get("folder"), folder):
                continue
            if str(e.get("uid")) != str(uid):
                continue
            body = e.get("_fixture_body") or ""
            body_html = "<html><body><p>" + html.escape(body).replace("\n", "<br>") + "</p></body></html>"
            return {
                "uid": str(uid),
                "folder": folder,
                "message_id": e.get("message_id") or "",
                "subject": e.get("subject") or "",
                "from_name": e.get("from_name") or "",
                "from_address": e.get("from_address") or "",
                "to": e.get("to") or owner or "",
                "cc": "",
                "date": e.get("date") or "",
                "in_reply_to": (e.get("_fixture_thread") or {}).get("in_reply_to", ""),
                "references": (e.get("_fixture_thread") or {}).get("references", ""),
                "body": body,
                "body_html": body_html,
                "is_read": bool(e.get("is_read")),
                "is_answered": bool(e.get("is_answered") or e.get("is_done")),
                "is_done": bool(e.get("is_answered") or e.get("is_done")),
                "is_flagged": bool(e.get("is_flagged")),
                "flags": e.get("flags") or "",
                "attachments": e.get("_fixture_attachments") or [],
                "attachments_deferred": False,
                "related_attachments": [],
                "attachment_version": EMAIL_READ_ATTACHMENT_VERSION,
                "cached_summary": None,
                "cached_ai_reply": None,
                "boundaries": None,
                "thread_turns": None,
                "sender_signature": None,
                "sync": {"source": "local"},
            }
        return {"error": f"Email UID {uid} not found"}

    def _fixture_email_update(uid: str, owner: str, source_folder: str = "INBOX", **updates) -> bool | None:
        if not _fixture_email_enabled():
            return None
        path = _fixture_email_file()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            logger.debug("fixture email update load failed", exc_info=True)
            return False
        rows = payload.get("messages") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            return None
        for i, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                continue
            row_owner = str(row.get("owner") or "").strip()
            if owner and row_owner and row_owner != owner:
                continue
            row_uid = str(row.get("uid") or i)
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
        return None

    ctx._fixture_attachment_source = _fixture_attachment_source
    ctx._fixture_email_enabled = _fixture_email_enabled
    ctx._fixture_email_list = _fixture_email_list
    ctx._fixture_email_read = _fixture_email_read
    ctx._fixture_email_rows = _fixture_email_rows
    ctx._fixture_email_update = _fixture_email_update
