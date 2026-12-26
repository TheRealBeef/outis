"""Email MCP list and search (cache index first, IMAP fallback)."""

import email
import email.header
import email.utils
import re
import sqlite3
import os
import os.path
from pathlib import Path
from datetime import datetime, timedelta, timezone
from src.mail.imap_common import decode_header as _decode_header, quote_mailbox as _q
from src.constants import SCHEDULED_EMAILS_DB
from .config import (
    _CURRENT_OWNER, _EMAIL_LIST_CACHE, _b, _current_owner, _imap_connect, _list_accounts_raw, _load_config,
    _uid_from_fetch_meta,
)
from .fixtures import _fixture_list_emails, _fixture_search_emails
from .config import _fixture_email_enabled
from src.mail.imap_common import detect_sent_folder as _detect_sent_folder


def _get_cached_summaries():
    """Precomputed summaries from SQLite cache."""
    cfg = _load_config()
    db_path = cfg["cache_db"]
    if not os.path.exists(db_path):
        return {}
    try:
        conn = sqlite3.connect(db_path)
        rows = conn.execute(
            "SELECT subject, sender, summary, suggested_reply FROM email_ai"
        ).fetchall()
        conn.close()
        result = {}
        for subj, sender, summary, reply in rows:
            result[subj] = {"sender": sender, "summary": summary, "reply": reply}
        return result
    except Exception:
        return {}


def _indexed_list_rows_by_uids(account, folder: str, uids: list[str]) -> dict[str, dict]:
    """Indexed headers for live IMAP UID page."""
    owner = _current_owner()
    if not owner or not uids or not Path(SCHEDULED_EMAILS_DB).exists():
        return {}
    try:
        account_key = _account_key(account, owner)
        placeholders = ",".join("?" for _ in uids)
        conn = sqlite3.connect(str(SCHEDULED_EMAILS_DB))
        try:
            rows = conn.execute(
                f"""
                SELECT uid, message_id, subject, from_name, from_address,
                       date_iso, date_display, attachment_names, to_text
                FROM email_message_index
                WHERE owner=? AND account_key=? AND folder=?
                  AND uid IN ({placeholders})
                """,
                [owner, account_key, str(folder or "INBOX"), *uids],
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return {}
    return {
        str(uid): {
            "uid": str(uid),
            "message_id": message_id or "",
            "subject": subject or "(no subject)",
            "from": from_name or from_address or "unknown",
            "from_address": from_address or "",
            "date": date_display or date_iso or "",
            "to": to_text or "",
            "attachments": [
                {"filename": name.strip()}
                for name in str(attachment_names or "").split("\n")
                if name.strip()
            ],
        }
        for uid, message_id, subject, from_name, from_address,
        date_iso, date_display, attachment_names, to_text in rows
    }


def _indexed_latest_emails(
    folder="INBOX",
    max_results=20,
    unresponded_only=False,
    unread_only=False,
    account=None,
    date_from=None,
    date_to=None,
) -> list[dict] | None:
    """Fast inbox listing from UI header index."""
    owner = _current_owner()
    if not owner or not Path(SCHEDULED_EMAILS_DB).exists():
        return None
    try:
        if account:
            account_rows = [
                row for row in _list_accounts_raw()
                if str(row.get("id") or row.get("name") or row.get("imap_user") or "").strip()
                == str(_account_key(account, owner)).strip()
            ]
            account_keys = [str(_account_key(account, owner)).strip()]
        else:
            account_rows = _list_accounts_raw()
            account_keys = [
                str(row.get("id") or row.get("name") or row.get("imap_user") or "").strip()
                for row in account_rows
                if str(row.get("id") or row.get("name") or row.get("imap_user") or "").strip()
            ]
        if not account_keys:
            return None
        labels = {
            str(row.get("id") or row.get("name") or row.get("imap_user") or "").strip():
            (row.get("name") or row.get("imap_user") or "Mailbox")
            for row in account_rows
        }
        addresses = {
            str(row.get("id") or row.get("name") or row.get("imap_user") or "").strip():
            (row.get("imap_user") or row.get("from_address") or "")
            for row in account_rows
        }
        clauses = [
            "owner=?",
            "account_key IN (" + ",".join("?" for _ in account_keys) + ")",
            "folder=?",
        ]
        params: list = [owner, *account_keys, str(folder or "INBOX")]
        if unread_only:
            clauses.append("(flags IS NULL OR instr(flags, '\\Seen') = 0)")
        if unresponded_only:
            clauses.append("(flags IS NULL OR instr(flags, '\\Answered') = 0)")
        start, end = _search_date_bounds(date_from, date_to)
        if start is not None:
            clauses.append("date_epoch >= ?")
            params.append(start.timestamp())
        if end is not None:
            clauses.append("date_epoch < ?")
            params.append(end.timestamp())
        conn = sqlite3.connect(str(SCHEDULED_EMAILS_DB))
        try:
            rows = conn.execute(
                f"""
                SELECT account_key, uid, message_id, subject, from_name,
                       from_address, date_iso, date_display, attachment_names, to_text
                FROM email_message_index
                WHERE {' AND '.join(clauses)}
                ORDER BY date_epoch DESC
                LIMIT ?
                """,
                [*params, max(1, int(max_results or 20))],
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return None
    if not rows:
        return None
    results = []
    for account_key, uid, message_id, subject, from_name, from_address, date_iso, date_display, attachment_names, \
            to_text in rows:
        subject = subject or "(no subject)"
        results.append({
            "uid": str(uid),
            "message_id": message_id or "",
            "subject": subject,
            "from": from_name or from_address or "unknown",
            "from_address": from_address or "",
            "date": date_display or date_iso or "",
            "to": to_text or "",
            "summary": "",
            "attachments": [
                {"filename": name.strip()}
                for name in str(attachment_names or "").split("\n")
                if name.strip()
            ],
            "_account": labels.get(str(account_key), str(account_key)),
            "_account_email": addresses.get(str(account_key), ""),
            "_account_id": str(account_key),
            "_source": "index",
        })
    return results


def _list_header_page(conn, account, folder, uid_list):
    """Indexed headers first, batch remote misses; caller does per-UID fallback."""
    indexed_rows = _indexed_list_rows_by_uids(account, folder, [uid.decode() for uid in uid_list])
    headers_by_uid = {}
    missing_uids = [uid for uid in uid_list if uid.decode() not in indexed_rows]
    if missing_uids:
        try:
            uid_set = _b(",".join(uid.decode() for uid in missing_uids))
            status, msg_data = conn.uid("FETCH", uid_set, "(UID RFC822.HEADER)")
        except Exception:
            status, msg_data = "NO", []
        if status == "OK":
            for item in msg_data or []:
                if not isinstance(item, tuple) or len(item) < 2:
                    continue
                fetched_uid = _uid_from_fetch_meta(item[0])
                if fetched_uid and isinstance(item[1], bytes):
                    headers_by_uid[fetched_uid] = item[1]
    return indexed_rows, headers_by_uid


def _header_date_in_bounds(value, start, end):
    if start is None and end is None:
        return True
    try:
        try:
            sent = email.utils.parsedate_to_datetime(str(value or ""))
        except (ValueError, TypeError):
            sent = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        if sent is None:
            return False
        if sent.tzinfo is None:
            sent = sent.replace(tzinfo=timezone.utc)
        return (start is None or sent >= start) and (end is None or sent < end)
    except (ValueError, TypeError, OverflowError):
        return False


def _sent_folder(account=None) -> str:
    """The account's Sent folder (``\\Sent`` flag, else a known name)."""
    if _fixture_email_enabled():
        return "Sent"
    conn = _imap_connect(account)
    try:
        return _detect_sent_folder(conn)
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def _list_emails(folder="INBOX", max_results=20, unresponded_only=False,
                 unread_only=False, account=None, date_from=None, date_to=None, sent=False):
    """List emails newest-first, read mail included. ``sent`` = the account's Sent folder (rows carry ``_folder``
    for read_email)."""
    if sent:
        folder = _sent_folder(account)
        rows = _list_emails(folder, max_results, unresponded_only, unread_only, account, date_from, date_to)
        return [{**row, "_folder": folder} for row in rows]
    start, end = _search_date_bounds(date_from, date_to)
    max_results = max(1, int(max_results or 20))
    fixture = _fixture_list_emails(
        folder,
        max_results,
        unresponded_only,
        unread_only,
        account,
        date_from=date_from,
        date_to=date_to,
    )
    if fixture is not None:
        return fixture
    indexed = _indexed_latest_emails(
        folder=folder,
        max_results=max_results,
        unresponded_only=unresponded_only,
        unread_only=unread_only,
        account=account,
        date_from=date_from,
        date_to=date_to,
    )
    if indexed is not None:
        return indexed
    conn = None
    try:
        conn = _imap_connect(account)
        select_status, _ = conn.select(_q(folder), readonly=True)
        if select_status != "OK":
            raise ValueError(f"IMAP folder not found: {folder}")

        if unread_only and unresponded_only:
            search_cmd = "(UNSEEN UNANSWERED)"
        elif unread_only:
            search_cmd = "(UNSEEN)"
        elif unresponded_only:
            # unresponded_only alone must exclude answered mail.
            search_cmd = "(UNANSWERED)"
        else:
            search_cmd = "ALL"
        status, data = conn.uid("SEARCH", None, search_cmd + _imap_sent_date_criteria(start, end))

        if status != "OK" or not data[0]:
            return []

        uid_list = list(reversed(data[0].split()))
        if start is None and end is None:
            uid_list = uid_list[:max_results]
        cache = _get_cached_summaries()
        results = []
        page_size = min(50, max_results)
        for offset, uid in enumerate(uid_list):
            if len(results) >= max_results:
                break
            if offset % page_size == 0:
                indexed_rows, headers_by_uid = _list_header_page(
                    conn, account, folder, uid_list[offset:offset + page_size])
            uid_text = uid.decode()
            indexed = indexed_rows.get(uid_text)
            if indexed is not None:
                item = dict(indexed)
                if not _header_date_in_bounds(item.get("date"), start, end):
                    continue
                item["summary"] = cache.get(item.get("subject") or "", {}).get("summary", "")
                results.append(item)
                continue
            raw_header = headers_by_uid.get(uid_text)
            if raw_header is None:
                try:
                    status, msg_data = conn.uid("FETCH", uid, "(RFC822.HEADER)")
                    if status != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                        continue
                    raw_header = msg_data[0][1]
                except Exception:
                    continue
            try:
                msg = email.message_from_bytes(raw_header)

                subject = _decode_header(msg.get("Subject", "(no subject)"))
                sender = _decode_header(msg.get("From", "unknown"))
                date_str = msg.get("Date", "")
                message_id = msg.get("Message-ID", "")

                if not _header_date_in_bounds(date_str, start, end):
                    continue

                sender_name, sender_addr = email.utils.parseaddr(sender)
                sender_display = sender_name or sender_addr

                cached = cache.get(subject, {})
                summary = cached.get("summary", "")

                results.append({
                    "uid": uid_text,
                    "message_id": message_id,
                    "subject": subject,
                    "from": sender_display,
                    "from_address": sender_addr,
                    "date": date_str,
                    "to": _decode_header(msg.get("To", "")),
                    "summary": summary,
                })
            except Exception:
                continue

        return results
    finally:
        if conn:
            try: conn.logout()
            except Exception: pass


def _result_sort_time(result: dict) -> datetime:
    try:
        parsed = email.utils.parsedate_to_datetime(result.get("date") or "")
        if parsed:
            if parsed.tzinfo:
                parsed = parsed.astimezone().replace(tzinfo=None)
            return parsed
    except Exception:
        pass
    return datetime.min


def _list_emails_across_accounts(folder="INBOX", max_results=20,
                                 unresponded_only=False, unread_only=False,
                                 date_from=None, date_to=None, sent=False):
    """``sent`` = each account's own Sent folder."""
    fixture = _fixture_list_emails(
        "Sent" if sent else folder,
        max_results,
        unresponded_only,
        unread_only,
        None,
        date_from=date_from,
        date_to=date_to,
    )
    if fixture is not None:
        for item in fixture:
            item["_account"] = item.get("account") or "Primary Inbox"
            item["_account_email"] = item.get("account_email") or _current_owner()
            item["_account_id"] = item.get("account_id") or "primary-inbox"
            if sent:
                item["_folder"] = "Sent"
        return fixture, []
    rows = _list_accounts_raw()
    combined = []
    errors = []
    owner = _current_owner()
    cache_key = (
        owner,
        str(folder or "INBOX"),
        int(max_results or 20),
        bool(unresponded_only),
        bool(unread_only),
        str(date_from or ""),
        str(date_to or ""),
        tuple(str(row.get("id") or row.get("name") or row.get("imap_user") or "") for row in rows),
        bool(sent),
    )
    cached = _EMAIL_LIST_CACHE.get(cache_key)
    if cached:
        return [dict(item) for item in cached.get("results") or []], list(cached.get("errors") or [])

    indexed = None if sent else _indexed_latest_emails(
        folder=folder,
        max_results=max_results,
        unresponded_only=unresponded_only,
        unread_only=unread_only,
        date_from=date_from,
        date_to=date_to,
    )
    if indexed is not None:
        _EMAIL_LIST_CACHE.put(cache_key, {"results": [dict(item) for item in indexed], "errors": []})
        return indexed, []

    def _list_one_account(row: dict) -> tuple[list[dict], str | None]:
        account_selector = row.get("id") or row.get("name") or row.get("imap_user")
        account_name = row.get("name") or row.get("imap_user") or row.get("id") or "unknown"
        account_email = row.get("imap_user") or row.get("from_address") or ""
        owner_token = _CURRENT_OWNER.set(owner or None)
        try:
            account_results = _list_emails(
                folder=folder,
                max_results=max_results,
                unresponded_only=unresponded_only,
                unread_only=unread_only,
                account=account_selector,
                date_from=date_from,
                date_to=date_to,
                sent=sent,
            )
            for item in account_results:
                item["_account"] = account_name
                item["_account_email"] = account_email
                item["_account_id"] = row.get("id")
            return account_results, None
        except Exception as exc:
            return [], f"{account_name} ({account_email}): {exc}"
        finally:
            _CURRENT_OWNER.reset(owner_token)

    if len(rows) <= 1:
        for row in rows:
            account_results, error = _list_one_account(row)
            combined.extend(account_results)
            if error:
                errors.append(error)
    else:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        with ThreadPoolExecutor(max_workers=min(len(rows), 4)) as executor:
            futures = [executor.submit(_list_one_account, row) for row in rows]
            for future in as_completed(futures):
                account_results, error = future.result()
                combined.extend(account_results)
                if error:
                    errors.append(error)
    combined.sort(key=_result_sort_time, reverse=True)
    results = combined[:max_results]
    _EMAIL_LIST_CACHE.put(cache_key, {"results": [dict(item) for item in results], "errors": list(errors)})
    return results, errors


def _email_search_terms(query: str) -> list[str]:
    q = (query or "").strip()
    if not q:
        return []
    parts: list[str] = []
    consumed: list[tuple[int, int]] = []
    for match in re.finditer(r'"([^"]{1,120})"', q):
        phrase = match.group(1).strip()
        if phrase:
            parts.append(phrase)
        consumed.append((match.start(), match.end()))
    remainder = q
    for start, end in reversed(consumed):
        remainder = remainder[:start] + " " + remainder[end:]
    parts.extend(re.findall(r"[^\s,;]+", remainder))
    out: list[str] = []
    seen: set[str] = set()
    for part in parts:
        part = part.strip().strip('"').strip()
        if len(part) < 2:
            continue
        key = part.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(part)
        if len(out) >= 6:
            break
    return out


def _account_key(account: str | None, owner: str = "") -> str:
    if account:
        try:
            return str(_load_config(account).get("account_id") or account).strip() or "default"
        except Exception:
            return str(account).strip() or "default"
    return "default"


def _email_index_delete_uids(account: str | None, folder: str, uids) -> None:
    """Drop moved source rows from UI index."""
    owner = _current_owner()
    values = [str(uid).strip() for uid in (uids or []) if str(uid).strip()]
    if not owner or not values:
        return
    try:
        conn = sqlite3.connect(str(SCHEDULED_EMAILS_DB))
        try:
            placeholders = ",".join("?" for _ in values)
            conn.execute(
                f"""
                DELETE FROM email_message_index
                WHERE owner=? AND account_key=? AND folder=?
                  AND uid IN ({placeholders})
                """,
                [owner, _account_key(account, owner), str(folder or "INBOX"), *values],
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def _search_date_bounds(date_from=None, date_to=None):
    """Inclusive start / exclusive end; naive ISO = UTC."""
    bounds = []
    for name, value in (("date_from", date_from), ("date_to", date_to)):
        if value is None or value == "":
            bounds.append(None)
            continue
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            bounds.append((parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc))
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"{name} must be an ISO date or datetime") from exc
    if all(bounds) and bounds[0] >= bounds[1]:
        raise ValueError("date_from must be earlier than date_to")
    return tuple(bounds)


def _imap_sent_date_criteria(start, end):
    """Loose header-date search; exact filter after FETCH."""
    criteria = ""
    for boundary, key, padding in ((start, "SENTSINCE", -1), (end, "SENTBEFORE", 2)):
        if boundary is not None:
            try:
                day = boundary + timedelta(days=padding)
            except OverflowError:
                continue
            month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[day.month - 1]
            criteria += f' {key} {day.day:02d}-{month}-{day.year:04d}'
    return criteria


def _indexed_search_emails(query, folders=None, max_results=20, account=None,
                           date_from=None, date_to=None) -> list[dict] | None:
    """Search UI header index before IMAP."""
    terms = _email_search_terms(str(query or ""))
    if not terms:
        return []
    db_path = Path(SCHEDULED_EMAILS_DB)
    if not db_path.exists():
        return None

    owner = _current_owner()
    max_results = max(1, int(max_results or 20))
    visible_rows = _list_accounts_raw()
    account_labels = {
        str(row.get("id") or ""): (
            row.get("name") or row.get("imap_user") or row.get("from_address") or row.get("id") or ""
        )
        for row in visible_rows
    }
    account_emails = {
        str(row.get("id") or ""): (row.get("imap_user") or row.get("from_address") or "")
        for row in visible_rows
    }
    if account:
        account_keys = [_account_key(account, owner)]
    else:
        account_keys = [
            str(row.get("id") or row.get("name") or row.get("imap_user") or "").strip()
            for row in visible_rows
            if str(row.get("id") or row.get("name") or row.get("imap_user") or "").strip()
        ]
        if not account_keys:
            account_keys = [_account_key(None, owner)]

    params: list[Any] = [owner or "", *account_keys]
    account_clause = "account_key IN (" + ",".join("?" for _ in account_keys) + ")"
    folder_values = [str(folder or "").strip() for folder in (folders or []) if str(folder or "").strip()]
    folder_clause = ""
    if folder_values:
        folder_clause = "AND folder IN (" + ",".join("?" for _ in folder_values) + ")"
        params.extend(folder_values)
    date_clause = ""
    start, end = _search_date_bounds(date_from, date_to)
    if start is not None:
        date_clause += " AND date_epoch >= ?"
        params.append(start.timestamp())
    if end is not None:
        date_clause += " AND date_epoch < ?"
        params.append(end.timestamp())

    try:
        conn = sqlite3.connect(str(db_path))
        try:
            columns = {
                str(row[1]) for row in conn.execute("PRAGMA table_info(email_message_index)").fetchall()
            }
            searchable = [
                column for column in (
                    "subject", "from_name", "from_address", "to_text", "cc_text",
                    "attachment_names",
                ) if column in columns
            ]
            if not searchable:
                return None
            term_clauses = []
            query_params = list(params)
            for term in terms:
                from core.database import like_escape
                like = "%" + like_escape(term) + "%"
                term_clauses.append("(" + " OR ".join(
                    f"{column} LIKE ? ESCAPE '\\'" for column in searchable
                ) + ")")
                query_params.extend([like] * len(searchable))
            rows = conn.execute(
                f"""
                SELECT account_key, folder, uid, message_id, subject, from_name,
                       from_address, to_text, cc_text, date_iso, date_display,
                       date_epoch
                FROM email_message_index
                WHERE owner=? AND {account_clause} {folder_clause} {date_clause}
                  AND {' AND '.join(term_clauses)}
                ORDER BY date_epoch DESC
                LIMIT ?
                """,
                [*query_params, max_results],
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.OperationalError:
        return None
    except Exception:
        return None

    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    cache = _get_cached_summaries()
    for row in rows:
        (
            account_key,
            folder,
            uid,
            message_id,
            subject,
            from_name,
            from_address,
            to_text,
            cc_text,
            date_iso,
            date_display,
            _date_epoch,
        ) = row
        key = (str(account_key or ""), str(message_id or uid or ""))
        if key in seen:
            continue
        seen.add(key)
        subject = subject or "(no subject)"
        cached = cache.get(subject, {})
        out.append({
            "uid": str(uid or ""),
            "message_id": message_id or "",
            "subject": subject,
            "from": from_name or from_address or "",
            "from_address": from_address or "",
            "to": to_text or "",
            "cc": cc_text or "",
            "date": date_display or date_iso or "",
            "_folder": folder or "INBOX",
            "_account": account_labels.get(str(account_key or ""), str(account_key or "")),
            "_account_email": account_emails.get(str(account_key or ""), ""),
            "summary": cached.get("summary", ""),
            "_source": "index",
        })
    return out


def _search_emails(query, folders=None, max_results=20, account=None,
                   date_from=None, date_to=None, problems=None):
    """IMAP free-text search over FROM/SUBJECT/TEXT, many folders.

    ``problems`` (optional list) gets "folder: why" for each folder that could not be searched (an asked
    folder that won't open, a failed SEARCH), so an empty result is not "none"."""
    problems = problems if problems is not None else []
    if not query or not str(query).strip():
        return []
    start, end = _search_date_bounds(date_from, date_to)
    max_results = max(1, int(max_results or 20))
    fixture = _fixture_search_emails(
        query,
        folders=folders,
        max_results=max_results,
        account=account,
        date_from=date_from,
        date_to=date_to,
    )
    if fixture is not None:
        return fixture
    indexed = _indexed_search_emails(query, folders=folders, max_results=max_results,
                                     account=account, date_from=date_from, date_to=date_to)
    if indexed:
        return indexed
    q = str(query).replace("\\", "\\\\").replace('"', '\\"')
    search_cmd = (
        f'(OR (OR (OR FROM "{q}" SUBJECT "{q}") TEXT "{q}") '
        f'(OR HEADER Content-Disposition "{q}" HEADER Content-Type "{q}"))'
    )
    search_cmd += _imap_sent_date_criteria(start, end)
    asked = folders is not None
    if folders is None:
        folders = ["INBOX", "Sent", "Archive"]
    cache = _get_cached_summaries()
    out = []
    conn = _imap_connect(account)
    touched = []
    try:
        for folder in folders:
            try:
                status, _ = conn.select(_q(folder), readonly=True)
                if status != "OK":
                    if asked:
                        problems.append(f"{folder}: could not open the folder")
                    continue
                status, data = conn.uid("SEARCH", None, search_cmd)
                if status != "OK":
                    problems.append(f"{folder}: search refused by the server")
                    continue
                if not data or not data[0]:
                    continue
                uid_list = list(reversed(data[0].split()))
                folder_matches = 0
                for uid in uid_list:
                    try:
                        status, msg_data = conn.uid("FETCH", uid, "(RFC822.HEADER)")
                        if status != "OK":
                            continue
                        raw_header = msg_data[0][1]
                        msg = email.message_from_bytes(raw_header)
                        subject = _decode_header(msg.get("Subject", "(no subject)"))
                        sender = _decode_header(msg.get("From", "unknown"))
                        date_str = msg.get("Date", "")
                        if start is not None or end is not None:
                            sent = email.utils.parsedate_to_datetime(date_str)
                            if sent is None:
                                continue
                            if sent.tzinfo is None:
                                sent = sent.replace(tzinfo=timezone.utc)
                            if (start is not None and sent < start) or (end is not None and sent >= end):
                                continue
                        message_id = msg.get("Message-ID", "")
                        to_str = _decode_header(msg.get("To", ""))
                        cc_str = _decode_header(msg.get("Cc", ""))
                        sender_name, sender_addr = email.utils.parseaddr(sender)
                        sender_display = sender_name or sender_addr
                        cached = cache.get(subject, {})
                        out.append({
                            "uid": uid.decode(),
                            "message_id": message_id,
                            "subject": subject,
                            "from": sender_display,
                            "from_address": sender_addr,
                            "to": to_str,
                            "cc": cc_str,
                            "date": date_str,
                            "_folder": folder,
                            "summary": cached.get("summary", ""),
                        })
                        folder_matches += 1
                        if folder_matches >= max_results:
                            break
                    except Exception:
                        continue
            except Exception as exc:
                problems.append(f"{folder}: {type(exc).__name__}: {str(exc)[:160] or 'no details'}")
                continue
    finally:
        try: conn.logout()
        except Exception: pass
    return out[: max_results * len(folders)]
