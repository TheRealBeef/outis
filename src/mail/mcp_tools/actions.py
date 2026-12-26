"""Email MCP flag / move / delete / manage_email / block actions."""

import json
from src.mail.imap_common import (
    expunge_only as _expunge_only, folder_role_from_name as _folder_role_from_name, quote_mailbox as _q,
    resolve_mail_folder as _resolve_folder,
)
from src.constants import MANAGE_EMAIL_ACTIONS
from .config import (
    _b, _current_owner, _fixture_email_enabled, _fixture_email_file, _imap_connect, _load_config,
    _uid_fetch_rows, _uids_from_fetch_rows,
)
from .blocked import _add_blocked_sender, _list_blocked_senders, _normalize_email_address, _unblock_sender
from .fixtures import (
    _fixture_email_action_target, _fixture_email_record, _fixture_folder_matches, _fixture_list_emails,
    _fixture_row_matches_account, _fixture_update_email,
)
from .listing import _email_index_delete_uids, _search_emails
from .reading import _read_email


def _set_flag(uid, folder, flag, add=True, account=None):
    """Add/remove IMAP flag."""
    if _fixture_email_action_target(uid=uid, folder=folder, account=account) is not None:
        if flag == "\\Seen":
            return _fixture_update_email(uid=uid, source_folder=folder, account=account, read=bool(add))
        if flag == "\\Answered":
            return _fixture_update_email(uid=uid, source_folder=folder, account=account, answered=bool(add), done=bool(add))
        if flag == "\\Flagged":
            return _fixture_update_email(uid=uid, source_folder=folder, account=account, favorite=bool(add))
        if flag == "\\Deleted" and add:
            return _fixture_update_email(uid=uid, source_folder=folder, account=account, folder="Trash")
        return True
    conn = _imap_connect(account)
    conn.select(_q(folder))
    op = "+FLAGS" if add else "-FLAGS"
    try:
        status, data = conn.uid("STORE", _b(uid), op, flag)
        if add and flag == "\\Deleted":
            _expunge_only(conn, [uid])
        return status == "OK" and bool(data and data[0])
    except Exception:
        return False
    finally:
        conn.logout()


def _bulk_set_flag(uids, folder, flag, add=True, account=None):
    """Add/remove IMAP flag on many UIDs, one STORE. Returns count attempted."""
    if not uids:
        return 0
    if _fixture_email_enabled():
        changed = 0
        for uid in uids:
            if flag == "\\Seen":
                if _fixture_update_email(uid=uid, source_folder=folder, account=account, read=bool(add)):
                    changed += 1
            elif flag == "\\Answered":
                if _fixture_update_email(uid=uid, source_folder=folder, account=account, answered=bool(add), done=bool(add)):
                    changed += 1
            elif flag == "\\Flagged":
                if _fixture_update_email(uid=uid, source_folder=folder, account=account, favorite=bool(add)):
                    changed += 1
            elif add and flag == "\\Deleted":
                if _fixture_update_email(uid=uid, source_folder=folder, account=account, deleted=True):
                    changed += 1
        return changed
    conn = _imap_connect(account)
    touched = []
    try:
        conn.select(_q(folder))
        op = "+FLAGS" if add else "-FLAGS"
        msg_set = ",".join(str(u) for u in uids)
        try:
            status, data = conn.uid("FETCH", _b(msg_set), "(UID)")
        except Exception:
            return 0
        touched = _uid_fetch_rows(data)
        if status != "OK" or not touched:
            return 0
        status, data = conn.uid("STORE", _b(msg_set), op, flag)
        if add and flag == "\\Deleted":
            _expunge_only(conn, uids)
        if status != "OK":
            return 0
    finally:
        conn.logout()
    return len(touched)


def _bulk_move(uids, source_folder, dest_folder, account=None, role: str = ""):
    """Move many messages, one connection."""
    if not uids:
        return 0
    if _fixture_email_enabled():
        changed = 0
        fixture_dest = dest_folder
        if role == "junk":
            fixture_dest = "Junk"
        elif role == "archive":
            fixture_dest = "Archive"
        elif role == "trash":
            fixture_dest = "Trash"
        for uid in uids:
            if _fixture_update_email(
                uid=uid,
                source_folder=source_folder,
                account=account,
                folder=fixture_dest,
            ):
                changed += 1
        return changed
    conn = _imap_connect(account)
    moved = 0
    try:
        conn.select(_q(source_folder))
        dest_folder = _resolve_folder(conn, dest_folder, role or _folder_role_from_name(dest_folder))
        msg_set = ",".join(str(u) for u in uids)
        try:
            status, data = conn.uid("FETCH", _b(msg_set), "(UID)")
        except Exception:
            return 0
        existing_uids = _uids_from_fetch_rows(data)
        if not existing_uids:
            return 0
        dest_arg = _q(dest_folder)
        status, _ = conn.uid("MOVE", _b(msg_set), dest_arg)
        if status != "OK":
            status, _ = conn.uid("COPY", _b(msg_set), dest_arg)
            if status != "OK":
                return 0
            status, _ = conn.uid("STORE", _b(msg_set), "+FLAGS", "\\Deleted")
            if status != "OK":
                return 0
            _expunge_only(conn, existing_uids)

        conn.select(_q(source_folder))
        _, remaining_data = conn.uid("FETCH", _b(msg_set), "(UID)")
        remaining_uids = _uids_from_fetch_rows(remaining_data)
        for uid in (str(value) for value in uids):
            if uid not in remaining_uids:
                continue
            conn.uid("MOVE", _b(uid), dest_arg)

        conn.select(_q(source_folder))
        _, remaining_data = conn.uid("FETCH", _b(msg_set), "(UID)")
        remaining_uids = _uids_from_fetch_rows(remaining_data)
        copied = []
        for uid in (str(value) for value in uids):
            if uid not in remaining_uids:
                continue
            single_status, _ = conn.uid("COPY", _b(uid), dest_arg)
            if single_status != "OK":
                continue
            single_status, _ = conn.uid("STORE", _b(uid), "+FLAGS", "\\Deleted")
            if single_status == "OK":
                copied.append(uid)
        if copied:
            _expunge_only(conn, copied)

        conn.select(_q(source_folder))
        _, final_data = conn.uid("FETCH", _b(msg_set), "(UID)")
        moved_uids = existing_uids - _uids_from_fetch_rows(final_data)
        moved = len(moved_uids)
        _email_index_delete_uids(account, source_folder, moved_uids)
    finally:
        conn.logout()
    return moved


def _search_uids(folder="INBOX", criteria="UNSEEN", account=None):
    """UIDs for IMAP search (UNSEEN, ALL, ANSWERED)."""
    if _fixture_email_enabled():
        crit = str(criteria or "ALL").strip().upper()
        rows = _fixture_list_emails(
            folder,
            max_results=10000,
            unread_only=(crit == "UNSEEN"),
            account=account,
        ) or []
        if crit == "ANSWERED":
            rows = [row for row in rows if row.get("is_done")]
        elif crit == "UNANSWERED":
            rows = [row for row in rows if not row.get("is_done")]
        return [str(row.get("uid")) for row in rows if row.get("uid")]
    conn = _imap_connect(account)
    try:
        conn.select(_q(folder), readonly=True)
        status, data = conn.uid("SEARCH", None, criteria)
        if status != "OK" or not data or not data[0]:
            return []
        return data[0].split()
    finally:
        conn.logout()


def _move_message(uid, source_folder, dest_folder, account=None, role: str = ""):
    """IMAP MOVE, else copy + delete."""
    conn = _imap_connect(account)
    conn.select(_q(source_folder))
    try:
        dest_folder = _resolve_folder(conn, dest_folder, role or _folder_role_from_name(dest_folder))
        try:
            status, data = conn.uid("FETCH", _b(uid), "(UID)")
        except Exception:
            return False
        existing = _uid_fetch_rows(data)
        if status != "OK" or not existing:
            return False
        dest_arg = _q(dest_folder)
        status, _ = conn.uid("MOVE", _b(uid), dest_arg)
        if status == "OK":
            return True
        status, _ = conn.uid("COPY", _b(uid), dest_arg)
        if status != "OK":
            return False
        status, _ = conn.uid("STORE", _b(uid), "+FLAGS", "\\Deleted")
        if status != "OK":
            return False
        _expunge_only(conn, [uid])
        ok = True
    finally:
        conn.logout()
    return ok


def _delete_email(uid, folder="INBOX", permanent=False, account=None):
    """Trash by default; permanent=True expunges."""
    if _fixture_email_action_target(uid=uid, folder=folder, account=account) is not None:
        if permanent:
            return _fixture_update_email(uid=uid, source_folder=folder, account=account, deleted=True)
        return _fixture_update_email(uid=uid, source_folder=folder, account=account, folder="Trash")
    cfg = _load_config(account)
    if permanent:
        return _set_flag(uid, folder, "\\Deleted", add=True, account=account)
    return _move_message(uid, folder, cfg["trash_folder"], account=account, role="trash")


_MANAGE_EMAIL_FLAGS = {
    "read": ("\\Seen", True, "marked read"),
    "unread": ("\\Seen", False, "marked unread"),
    "favorite": ("\\Flagged", True, "marked favorite"),
    "unfavorite": ("\\Flagged", False, "marked not favorite"),
    "done": ("\\Answered", True, "marked done"),
    "undone": ("\\Answered", False, "marked not done"),
}


def _manage_email_uids(arguments: dict) -> list[str]:
    raw = arguments.get("uids")
    if isinstance(raw, (str, int)):
        raw = [raw]
    return [str(uid).strip() for uid in (raw or []) if str(uid or "").strip()]


def _format_blocked_senders(account=None) -> str:
    entries = _list_blocked_senders(account=account).get("blocked_senders") or []
    if not entries:
        return "No blocked email senders."
    lines = [f"Blocked email senders ({len(entries)}):"]
    for i, entry in enumerate(entries, 1):
        line = f"{i}. {entry.get('sender') or '(unknown sender)'}"
        details = []
        if entry.get("account"):
            details.append(f"account: {entry['account']}")
        if entry.get("reason"):
            details.append(f"reason: {entry['reason']}")
        if entry.get("created_at"):
            details.append(f"blocked: {entry['created_at']}")
        if details:
            line += " — " + "; ".join(details)
        lines.append(line)
    return "\n".join(lines)


def _manage_email(arguments: dict, account=None) -> str:
    """Run one manage_email action; return text result."""
    action = str(arguments.get("action") or "").strip().lower()
    if action not in MANAGE_EMAIL_ACTIONS:
        return f"Error: unknown manage_email action {action!r}. Use one of: {', '.join(MANAGE_EMAIL_ACTIONS)}."
    if action == "list_blocked":
        return _format_blocked_senders(account)
    if action == "unblock":
        result = _unblock_sender(sender=arguments.get("sender", ""), account=account)
        if not result.get("success"):
            return f"Unblock sender failed: {result.get('error', 'unknown error')}"
        return f"Unblocked sender {result.get('sender')} ({result.get('removed', 1)} rule(s) removed)."
    folder = arguments.get("folder") or ("Archive" if action == "unarchive" else "INBOX")
    uids = _manage_email_uids(arguments)
    if action == "block":
        result = _block_sender(
            sender=arguments.get("sender"),
            uids=uids,
            folder=folder,
            account=account,
            reason=arguments.get("reason", ""),
            move_existing=bool(arguments.get("move_existing", True)),
        )
        if not result.get("success"):
            return f"Block sender failed: {result.get('error') or '; '.join(result.get('errors') or ['unknown error'])}"
        lines = []
        if result.get("blocked"):
            lines.append("Blocked sender(s): " + ", ".join(result["blocked"]))
        if result.get("already_blocked"):
            lines.append("Already blocked: " + ", ".join(result["already_blocked"]))
        lines.append(f"Moved {result.get('moved_to_junk', 0)} current message(s) to Junk.")
        if result.get("moved_uids"):
            lines.append("Moved UIDs: " + ", ".join(result["moved_uids"][:20]))
        lines.append("Future matching fixture mail will appear in Junk; real IMAP routing depends on provider-side filters or Outis polling.")
        return "\n".join(lines)
    if bool(arguments.get("all_unread", False)):
        uids = [str(uid.decode() if isinstance(uid, bytes) else uid) for uid in _search_uids(folder, "UNSEEN", account=account)]
    if not uids:
        return "No messages selected (pass uids or all_unread=true)."
    requested_n = len(uids)
    try:
        if action in _MANAGE_EMAIL_FLAGS:
            flag, add, verb = _MANAGE_EMAIL_FLAGS[action]
            changed_n = _bulk_set_flag(uids, folder, flag, add=add, account=account)
        elif action == "archive":
            changed_n = _bulk_move(uids, folder, _load_config(account)["archive_folder"], account=account, role="archive")
            verb = "archived"
        elif action == "unarchive":
            changed_n = _bulk_move(uids, folder, "INBOX", account=account, role="inbox")
            verb = "moved back to INBOX"
        elif action == "junk":
            junk_folder = _load_config(account).get("junk_folder") or "Junk"
            changed_n = _bulk_move(uids, folder, junk_folder, account=account, role="junk")
            verb = "moved to Junk"
        else:
            changed_n = _bulk_move(uids, folder, _load_config(account)["trash_folder"], account=account, role="trash")
            verb = "moved to Trash"
    except Exception as e:
        return f"manage_email {action} failed after partial work: {e}"
    if changed_n <= 0:
        return (
            f"Error: no requested emails were {verb}. The {requested_n} UID(s) may be stale, "
            f"in another folder than {folder}, or the mail server rejected the change."
        )
    suffix = "" if changed_n == requested_n else f" ({changed_n} of {requested_n} requested UIDs matched)"
    return f"Done — {changed_n} email(s) {verb}{suffix}."


def _block_sender(sender=None, uids=None, folder="INBOX", account=None, reason="", move_existing=True) -> dict:
    selected_uids = [str(uid) for uid in (uids or []) if str(uid or "").strip()]
    senders: set[str] = set()
    if sender:
        addr = _normalize_email_address(sender)
        if addr:
            senders.add(addr)
    for uid in selected_uids:
        item = _read_email(uid=uid, folder=folder, account=account)
        if isinstance(item, dict) and not item.get("error"):
            addr = _normalize_email_address(item.get("from_address") or item.get("from"))
            if addr:
                senders.add(addr)
    if not senders:
        return {"success": False, "error": "No valid sender address found to block."}

    blocked = []
    already = []
    errors = []
    for addr in sorted(senders):
        changed, message = _add_blocked_sender(addr, reason=reason, account=account)
        if changed:
            blocked.append(addr)
        elif "already blocked" in message:
            already.append(addr)
        else:
            errors.append(message)

    moved = 0
    moved_uids: list[str] = []
    if move_existing:
        if _fixture_email_enabled():
            path = _fixture_email_file()
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                rows = payload.get("messages") if isinstance(payload, dict) else payload
            except Exception:
                rows = []
                payload = {}
            owner = _current_owner()
            changed = False
            for index, row in enumerate(rows if isinstance(rows, list) else [], start=1):
                if not isinstance(row, dict):
                    continue
                row_owner = str(row.get("owner") or "").strip()
                if owner and row_owner and row_owner != owner:
                    continue
                if not _fixture_folder_matches(row.get("folder") or "INBOX", folder):
                    continue
                row_sender = _normalize_email_address(row.get("from"))
                if row_sender not in senders:
                    continue
                rendered = _fixture_email_record(row, index, owner or row_owner)
                if account and not _fixture_row_matches_account(rendered, account):
                    continue
                row["folder"] = "Junk"
                moved += 1
                moved_uids.append(str(row.get("uid") or index))
                changed = True
            if changed:
                path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        else:
            cfg = _load_config(account)
            junk_folder = cfg.get("junk_folder") or "Junk"
            candidate_uids = list(selected_uids)
            if not candidate_uids:
                for addr in senders:
                    try:
                        hits = _search_emails(addr, folders=[folder], max_results=50, account=account)
                    except Exception:
                        hits = []
                    candidate_uids.extend(str(hit.get("uid")) for hit in hits if hit.get("uid"))
            seen = set()
            candidate_uids = [uid for uid in candidate_uids if not (uid in seen or seen.add(uid))]
            if candidate_uids:
                moved = _bulk_move(candidate_uids, folder, junk_folder, account=account, role="junk")
                moved_uids = candidate_uids[:moved]

    return {
        "success": not errors,
        "blocked": blocked,
        "already_blocked": already,
        "errors": errors,
        "moved_to_junk": moved,
        "moved_uids": moved_uids,
    }
