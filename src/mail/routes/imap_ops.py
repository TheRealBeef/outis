"""Email routes: IMAP UID helpers, flag / move ops, SMTP send config, move runs."""

import email as email_mod
import re
import logging
from ..imap_common import (
    expunge_only as _expunge_only, folder_role_from_name as _folder_role_from_name, resolve_mail_folder as _resolve_mail_folder,
)
from ..route_helpers import _q, _get_email_config, _decode_header

logger = logging.getLogger(__package__)


def _mail_folder_role_hint(name: str) -> str:
    lower = (name or "").strip().lower()
    if lower in {"archive", "archives", "all mail", "archive / all mail"}:
        return "archive"
    if lower in {"sent", "sent mail", "sent items", "outbox"}:
        return "sent"
    if lower in {"draft", "drafts"}:
        return "drafts"
    if lower in {"starred", "favorites", "flagged"}:
        return "starred"
    if lower in {"junk", "spam"}:
        return "junk"
    if lower in {"trash", "bin", "deleted", "deleted items", "deleted messages"}:
        return "trash"
    return ""


def _uid_bytes(uid: str | bytes) -> bytes:
    return uid if isinstance(uid, bytes) else str(uid).encode()


def _uid_exists(conn, uid: str, *, strict: bool = False) -> bool:
    try:
        status, data = conn.uid("FETCH", _uid_bytes(uid), "(UID)")
        if status == "OK":
            for part in data or []:
                meta = part[0] if isinstance(part, tuple) else part
                meta_b = meta if isinstance(meta, bytes) else str(meta).encode()
                if re.search(rb"\bUID\s+\d+\b", meta_b):
                    return True
        status, data = conn.uid("SEARCH", None, f"UID {uid}")
        if strict and status != "OK":
            raise RuntimeError("Email UID lookup failed")
        return status == "OK" and bool(data and data[0] and _uid_bytes(uid) in data[0].split())
    except Exception:
        if strict:
            raise
        return False




def _resolve_current_email_uid(conn, uid: str, message_id: str | None = None) -> str:
    """Resolve stale cached UID via RFC Message-ID."""
    uid = str(uid or "").strip()
    if uid and _uid_exists(conn, uid, strict=True):
        return uid
    message_id = str(message_id or "").strip()
    if not message_id:
        return ""
    try:
        status, data = _imap_uid_search(conn, f"(HEADER Message-ID {_imap_search_quote(message_id)})")
        if status != "OK":
            raise RuntimeError("Email Message-ID lookup failed")
        if status == "OK" and data and data[0]:
            matches = data[0].split()
            if matches:
                return matches[-1].decode(errors="ignore") if isinstance(matches[-1], bytes) else str(matches[-1])
    except Exception:
        logger.debug("Could not resolve stale email UID by Message-ID", exc_info=True)
        raise
    return ""


def _imap_uid_search(conn, criteria: str):
    return conn.uid("SEARCH", None, criteria)


def _imap_uid_fetch(conn, uid_set: str | bytes, query: str):
    return conn.uid("FETCH", _uid_bytes(uid_set), query)


def _imap_search_quote(value: str) -> str:
    return '"' + str(value or "").replace("\\", "\\\\").replace('"', '\\"') + '"'


def _message_id_chain(*values: str) -> list[str]:
    seen = set()
    out = []
    for value in values:
        for mid in re.findall(r"<[^>]+>", value or ""):
            if mid not in seen:
                seen.add(mid)
                out.append(mid)
    return out


def _uid_from_fetch_meta(meta_b: bytes) -> str:
    m = re.search(rb"\bUID\s+(\d+)\b", meta_b)
    return m.group(1).decode() if m else ""


_FETCH_SEQ_RE = re.compile(rb"^(\d+)\s+\(")


def _group_uid_fetch_records(msg_data) -> list:
    """Group UID FETCH response into per-message (meta, payload); keeps bare Gmail FLAGS."""
    grouped: list = []
    for part in (msg_data or []):
        if isinstance(part, tuple):
            meta_b = part[0] if isinstance(part[0], (bytes, bytearray)) else str(part[0]).encode()
            if _FETCH_SEQ_RE.match(meta_b):
                grouped.append((meta_b, part[1]))
            elif grouped:
                cur_meta, cur_payload = grouped[-1]
                grouped[-1] = (cur_meta + b" " + meta_b, cur_payload or part[1])
        elif isinstance(part, (bytes, bytearray)) and grouped:
            cur_meta, cur_payload = grouped[-1]
            grouped[-1] = (cur_meta + b" " + bytes(part), cur_payload)
    return grouped


_FETCH_FLAGS_RE = re.compile(rb"FLAGS \(([^)]*)\)", re.I)


def _fetch_says_seen(msg_data) -> bool:
    """FETCH response FLAGS include \\Seen (meta or bare trailing part)."""
    for part in msg_data or []:
        meta = part[0] if isinstance(part, tuple) else part
        if not isinstance(meta, (bytes, bytearray)):
            continue
        m = _FETCH_FLAGS_RE.search(meta)
        if m and b"\\seen" in m.group(1).lower():
            return True
    return False


def _smtp_ready(cfg: dict) -> bool:
    if not cfg.get("smtp_host") or not cfg.get("smtp_user"):
        return False
    return bool(cfg.get("smtp_password") or cfg.get("oauth_provider"))


def _resolve_send_config(account_id: str | None = None, owner: str = "") -> dict:
    """Outbound SMTP account: explicit pick, else first SMTP-capable owned account."""
    cfg = _get_email_config(account_id, owner=owner)
    if _smtp_ready(cfg):
        return cfg
    if account_id:
        raise ValueError(f"Email account {cfg.get('account_name') or account_id} has no SMTP configured")
    try:
        from core.database import SessionLocal as _SL, EmailAccount as _EA
        from sqlalchemy import and_, or_
        db = _SL()
        try:
            q = db.query(_EA).filter(_EA.enabled == True)  # noqa: E712
            if owner:
                unowned = or_(_EA.owner == None, _EA.owner == "")  # noqa: E711
                same_mailbox = or_(_EA.imap_user == owner, _EA.from_address == owner)
                q = q.filter(or_(_EA.owner == owner, and_(unowned, same_mailbox)))
            for row in q.order_by(_EA.is_default.desc(), _EA.created_at.asc()).all():
                trial = _get_email_config(account_id=row.id, owner=owner)
                if _smtp_ready(trial):
                    return trial
        finally:
            db.close()
    except Exception as e:
        logger.debug(f"SMTP-capable account fallback failed: {e}")
    raise ValueError("No SMTP-capable email account configured")


def _store_email_flag(conn, uid: str, flag: str, add: bool = True) -> bool:
    if not _uid_exists(conn, uid):
        return False
    op = "+FLAGS" if add else "-FLAGS"
    status, _ = conn.uid("STORE", _uid_bytes(uid), op, flag)
    return status == "OK"


def _move_email_message(conn, uid: str, dest: str, role: str = "") -> bool:
    dest = _resolve_mail_folder(conn, dest, role or _folder_role_from_name(dest))
    if not _uid_exists(conn, uid):
        return False
    status, _ = conn.uid("MOVE", _uid_bytes(uid), _q(dest))
    if status == "OK":
        return True
    status, _ = conn.uid("COPY", _uid_bytes(uid), _q(dest))
    if status != "OK":
        return False
    status, _ = conn.uid("STORE", _uid_bytes(uid), "+FLAGS", "\\Deleted")
    if status == "OK":
        _expunge_only(conn, [uid])
        return True
    return False


def _copy_and_delete_email_message(conn, uid: str, dest: str, role: str = "") -> bool:
    """Keep Junk copy; remove original from folder."""
    dest = _resolve_mail_folder(conn, dest, role or _folder_role_from_name(dest))
    if not _uid_exists(conn, uid):
        return False
    status, _ = conn.uid("COPY", _uid_bytes(uid), _q(dest))
    if status != "OK":
        return False
    status, _ = conn.uid("STORE", _uid_bytes(uid), "+FLAGS", "\\Deleted")
    if status == "OK":
        _expunge_only(conn, [uid])
        return True
    return False


def _email_move_headers(conn, uids: list[str]) -> dict[str, dict]:
    """{uid: {"message_id", "subject", "from"}} for ``uids`` in selected folder."""
    out: dict[str, dict] = {}
    for i in range(0, len(uids), 200):
        chunk = ",".join(uids[i:i + 200])
        try:
            st, data = _imap_uid_fetch(conn, chunk, "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID SUBJECT FROM)])")
        except Exception:
            logger.debug("email move headers not read", exc_info=True)
            continue
        if st != "OK":
            continue
        for part in data or []:
            if not isinstance(part, tuple) or len(part) < 2:
                continue
            meta = part[0] if isinstance(part[0], bytes) else str(part[0]).encode()
            uid = _uid_from_fetch_meta(meta)
            if not uid:
                continue
            msg = email_mod.message_from_bytes(part[1] or b"")
            out[uid] = {"message_id": (msg.get("Message-ID") or "").strip(),
                        "subject": _decode_header(msg.get("Subject") or "") or "(no subject)",
                        "from": _decode_header(msg.get("From") or "")}
    return out


def _record_email_move_run(owner: str, account_id: str | None, folder: str, dest: str,
                           moved: list[str], headers: dict[str, dict], *, change: str,
                           permanent: list[str] = ()) -> dict | None:
    """Finished "Bulk changes" run for ``folder`` -> ``dest`` (``permanent``: no undo)."""
    if not moved and not permanent:
        return None
    try:
        from src.data import housekeeping_runs as hr
        items, mids = [], []
        for uid in moved:
            h = headers.get(uid) or {}
            items.append(hr.item(change, h.get("subject") or f"Email {uid}", before=folder, after=dest, kind="email"))
            if h.get("message_id"):
                mids.append(h["message_id"])
        for uid in permanent:
            h = headers.get(uid) or {}
            items.append(hr.item("deleted", h.get("subject") or f"Email {uid}", before=folder,
                                 after="deleted for good (no Trash folder)", kind="email"))
        if not account_id:
            # pin account so later default change can't redirect Undo
            try:
                account_id = _get_email_config(None, owner=owner).get("account_id") or None
            except Exception:
                account_id = None
        undo = [{"op": "email_move", "account_id": account_id or "", "from": dest, "to": folder,
                 "message_ids": mids}] if mids else []
        n = len(moved)
        result = f"Moved {n} email{'' if n == 1 else 's'} from {folder} to {dest}." if n else ""
        if permanent:
            result = (result + f" Deleted {len(permanent)} for good.").strip()
        return hr.record_run(owner, "bulk_tidy", hr.new_record("email", items, undo), result=result)
    except Exception:
        logger.warning("email bulk change: run not recorded", exc_info=True)
        return None
