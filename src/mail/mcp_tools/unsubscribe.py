"""Email MCP unsubscribe and spam scans."""

import email
import email.header
import email.utils
from email.message import EmailMessage
import re
from src.mail.imap_common import (
    decode_header as _decode_header, dedupe_unsubscribe_candidates as _dedupe_unsubscribe_candidates,
    quote_mailbox as _q,
)
from .config import _b, _fixture_email_enabled, _imap_connect, _uid_from_fetch_meta
from .fixtures import _fixture_list_emails, _fixture_read_email
from .actions import _delete_email
from .sending import _send_email


def _parse_list_unsubscribe_header(value: str | None, post_value: str | None = None, *,
                                   authenticated: bool = False) -> list[dict]:
    """Shared unsubscribe parser; one-click only if DKIM-vouched."""
    from src.mail.unsubscribe import parse_list_unsubscribe_header
    return parse_list_unsubscribe_header(value, post_value, authenticated=authenticated,
                                         one_click_executable=True)


def _one_click_unsubscribe(url: str) -> dict:
    """RFC 8058 one-click POST through public-URL guard."""
    import httpx
    from src.constants import EMAIL_ONE_CLICK_UNSUBSCRIBE_TIMEOUT_SECONDS
    from src.trust.outbound_fetch import BlockedOutboundURL, post_public_form
    try:
        status = post_public_form(
            url, {"List-Unsubscribe": "One-Click"}, EMAIL_ONE_CLICK_UNSUBSCRIBE_TIMEOUT_SECONDS,
        )
    except BlockedOutboundURL:
        return {"ok": False, "blocked": True, "error": "Unsubscribe link is not a public HTTPS address; it was not contacted"}
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"One-click request failed: {type(exc).__name__}"}
    if 200 <= status < 300:
        return {"ok": True, "status": status}
    return {"ok": False, "status": status, "error": f"One-click request returned HTTP {status}"}


def _user_link_result(url: str, candidate: dict, reason: str = "") -> dict:
    return {
        "success": False,
        "requires_user_link": True,
        "url": url,
        "candidate": candidate,
        "instructions": (
            (f"{reason}. " if reason else "")
            + "This unsubscribe page needs a real browser, which the agent does not have: give the user "
            "the exact URL to open themselves. Do not fetch it or any other link."
        ),
    }


def _email_unsubscribe_candidate_from_msg(msg, uid: str, folder: str) -> dict | None:
    sender = _decode_header(msg.get("From", ""))
    sender_name, sender_addr = email.utils.parseaddr(sender)
    subject = _decode_header(msg.get("Subject", "(no subject)"))
    list_id = _decode_header(msg.get("List-Id", ""))
    precedence = (msg.get("Precedence") or "").strip().lower()
    auto_submitted = (msg.get("Auto-Submitted") or "").strip().lower()
    from src.mail.unsubscribe import one_click_authenticated
    methods = _parse_list_unsubscribe_header(msg.get("List-Unsubscribe"), msg.get("List-Unsubscribe-Post"),
                                             authenticated=one_click_authenticated(msg))
    if not methods:
        return None
    reasons: list[str] = ["has unsubscribe header"]
    score = 45
    if list_id:
        score += 20
        reasons.append("mailing-list header")
    if precedence in {"bulk", "junk", "list"}:
        score += 20
        reasons.append(f"precedence={precedence}")
    if auto_submitted and auto_submitted != "no":
        score += 10
        reasons.append(f"auto-submitted={auto_submitted}")
    if re.search(r"\b(unsubscribe|newsletter|sale|discount|offer|promo|limited time)\b", (subject or "").lower()):
        score += 10
        reasons.append("promotional subject")
    executable = [m for m in methods if m.get("executable")]
    return {
        "uid": str(uid),
        "folder": folder,
        "message_id": (msg.get("Message-ID") or "").strip(),
        "subject": subject,
        "from_name": sender_name or sender_addr,
        "from_address": sender_addr,
        "list_id": list_id,
        "score": min(score, 100),
        "reasons": reasons[:5],
        "methods": methods,
        "can_execute": bool(executable),
        "recommended_method": executable[0] if executable else methods[0],
    }


def _fixture_unsubscribe_candidate_from_row(row: dict, folder: str) -> dict | None:
    msg = EmailMessage()
    from_header = str(row.get("from") or row.get("from_address") or "")
    if row.get("from_address") and "<" not in from_header:
        from_header = f"{from_header} <{row.get('from_address')}>"
    if from_header:
        msg["From"] = from_header
    if row.get("subject"):
        msg["Subject"] = str(row.get("subject") or "")
    if row.get("message_id"):
        msg["Message-ID"] = str(row.get("message_id") or "")
    if row.get("list_unsubscribe"):
        msg["List-Unsubscribe"] = str(row.get("list_unsubscribe") or "")
    if row.get("list_unsubscribe_post"):
        msg["List-Unsubscribe-Post"] = str(row.get("list_unsubscribe_post") or "")
    for key, header in (("authentication_results", "Authentication-Results"), ("dkim_signature", "DKIM-Signature")):
        if row.get(key):
            msg[header] = str(row.get(key) or "")
    if row.get("list_id"):
        msg["List-Id"] = str(row.get("list_id") or "")
    if row.get("precedence"):
        msg["Precedence"] = str(row.get("precedence") or "")
    if row.get("auto_submitted"):
        msg["Auto-Submitted"] = str(row.get("auto_submitted") or "")
    return _email_unsubscribe_candidate_from_msg(msg, str(row.get("uid") or ""), folder)


def _scan_unsubscribe_candidates(folder="INBOX", account=None, limit=25, max_scan=500) -> dict:
    limit = max(1, min(int(limit or 25), 500))
    requested_max_scan = int(max_scan or 0)
    max_scan = max(limit, min(requested_max_scan or 500, 500))
    folder = folder or "INBOX"
    candidates: list[dict] = []
    if _fixture_email_enabled():
        fixture_limit = max_scan if max_scan is not None else 1000000
        rows = _fixture_list_emails(folder=folder, max_results=fixture_limit, account=account) or []
        for row in rows:
            candidate = _fixture_unsubscribe_candidate_from_row(row, folder)
            if candidate:
                candidates.append(candidate)
        raw_total = len(candidates)
        candidates = _dedupe_unsubscribe_candidates(candidates)
        candidates.sort(
            key=lambda c: (
                int(c.get("score") or 0),
                int(c.get("duplicate_count") or 1),
                int(c.get("uid") or 0),
            ),
            reverse=True,
        )
        return {
            "success": True,
            "candidates": candidates[:limit],
            "total": len(candidates),
            "raw_total": raw_total,
            "scanned": len(rows),
            "folder": folder,
            "account": account or "",
        }
    conn = _imap_connect(account)
    try:
        status, _ = conn.select(_q(folder), readonly=True)
        if status != "OK":
            return {"success": False, "error": f"Folder not found: {folder}", "candidates": []}
        status, data = conn.uid("SEARCH", None, "ALL")
        if status != "OK":
            return {"success": False, "error": "Failed to search email headers", "candidates": []}
        if not data or not data[0]:
            return {"success": True, "candidates": [], "total": 0, "scanned": 0, "folder": folder}
        uids = []
        for raw_uid in data[0].split():
            try:
                uids.append(int(raw_uid))
            except Exception:
                continue
        uids = sorted(uids, reverse=True)
        if max_scan is not None:
            uids = uids[:max_scan]
        if not uids:
            return {"success": True, "candidates": [], "total": 0, "scanned": 0, "folder": folder}
        msg_data = []
        fetched_any = False
        for start in range(0, len(uids), 100):
            batch_uids = uids[start:start + 100]
            try:
                status, batch = conn.uid("FETCH", _b(",".join(str(u) for u in batch_uids)), "(UID RFC822.HEADER)")
            except Exception:
                status, batch = "NO", []
            if status == "OK":
                fetched_any = True
                msg_data.extend(batch or [])
                continue
            for uid in batch_uids:
                try:
                    single_status, single = conn.uid("FETCH", _b(str(uid)), "(UID RFC822.HEADER)")
                except Exception:
                    single_status, single = "NO", []
                if single_status == "OK":
                    fetched_any = True
                    msg_data.extend(single or [])
    finally:
        try:
            conn.logout()
        except Exception:
            pass
    if not fetched_any:
        return {"success": False, "error": "Failed to fetch email headers", "candidates": []}
    for item in msg_data or []:
        if not isinstance(item, tuple) or len(item) < 2:
            continue
        meta_b = item[0] if isinstance(item[0], bytes) else str(item[0]).encode()
        uid = _uid_from_fetch_meta(meta_b)
        if not uid:
            continue
        try:
            msg = email.message_from_bytes(item[1] or b"")
        except Exception:
            continue
        candidate = _email_unsubscribe_candidate_from_msg(msg, uid, folder)
        if candidate:
            candidates.append(candidate)
    raw_total = len(candidates)
    candidates = _dedupe_unsubscribe_candidates(candidates)
    candidates.sort(key=lambda c: (int(c.get("score") or 0), int(c.get("duplicate_count") or 1), int(c.get("uid") or 0)), reverse=True)
    return {
        "success": True,
        "candidates": candidates[:limit],
        "total": len(candidates),
        "raw_total": raw_total,
        "scanned": len(uids),
        "scan_mode": "bounded",
        "has_more": bool(len(uids) >= max_scan),
        "folder": folder,
        "account": account or "",
    }


def _unsubscribe_email(uid, folder="INBOX", account=None, method_index=0) -> dict:
    uid = str(uid or "").strip()
    if not uid:
        return {"success": False, "error": "uid is required"}
    if _fixture_email_enabled():
        fixture = _fixture_read_email(uid=uid, folder=folder, account=account)
        if fixture is not None:
            candidate = _fixture_unsubscribe_candidate_from_row(fixture, folder)
            if not candidate:
                return {"success": False, "error": "No List-Unsubscribe header found"}
            methods = candidate.get("methods") or []
            method_index = int(method_index or 0)
            method = methods[method_index] if 0 <= method_index < len(methods) else (candidate.get("recommended_method") or methods[0])
            if method.get("kind") == "url":
                if not method.get("one_click"):
                    return _user_link_result(method.get("target"), candidate)
                return {"success": True, "fixture": True, "method": method, "candidate": candidate,
                        "one_click": True, "deleted": bool(_delete_email(uid, folder=folder, account=account))}
            if method.get("kind") != "mailto" or not method.get("executable"):
                return {"success": False, "error": "Unsupported unsubscribe method", "candidate": candidate}
            return {
                "success": True,
                "fixture": True,
                "method": method,
                "candidate": candidate,
                "pending": True,
            }
    conn = _imap_connect(account)
    try:
        status, _ = conn.select(_q(folder), readonly=True)
        if status != "OK":
            return {"success": False, "error": f"Folder not found: {folder}"}
        status, msg_data = conn.uid("FETCH", _b(uid), "(UID RFC822.HEADER)")
    finally:
        try:
            conn.logout()
        except Exception:
            pass
    if status != "OK" or not msg_data:
        return {"success": False, "error": f"Email not found: {uid}"}
    raw_header = b""
    for item in msg_data or []:
        if isinstance(item, tuple) and len(item) >= 2:
            raw_header = item[1] or b""
            break
    msg = email.message_from_bytes(raw_header)
    candidate = _email_unsubscribe_candidate_from_msg(msg, uid, folder)
    if not candidate:
        return {"success": False, "error": "No List-Unsubscribe header found"}
    methods = candidate.get("methods") or []
    method_index = int(method_index or 0)
    method = methods[method_index] if 0 <= method_index < len(methods) else (candidate.get("recommended_method") or methods[0])
    if method.get("kind") == "url":
        if not method.get("one_click"):
            return _user_link_result(method.get("target"), candidate)
        posted = _one_click_unsubscribe(method.get("target"))
        if not posted.get("ok"):
            if posted.get("blocked"):
                return {"success": False, "error": posted["error"], "candidate": candidate}
            return _user_link_result(method.get("target"), candidate, posted.get("error") or "")
        return {
            "success": True,
            "method": method,
            "candidate": candidate,
            "one_click": True,
            "http_status": posted.get("status"),
            "deleted": bool(_delete_email(uid, folder=folder, account=account)),
        }
    if method.get("kind") != "mailto" or not method.get("executable"):
        return {"success": False, "error": "Unsupported unsubscribe method", "candidate": candidate}
    result = _send_email(
        to=method.get("target"),
        subject=method.get("subject") or "unsubscribe",
        body=method.get("body") or "unsubscribe",
        account=account,
        kind="unsubscribe",
    )
    if "error" in result:
        return {"success": False, "error": result["error"], "candidate": candidate}
    deleted = False
    if not result.get("pending"):
        deleted = bool(_delete_email(uid, folder=folder, account=account))
    return {
        "success": True,
        "method": method,
        "candidate": candidate,
        "send_result": result,
        "pending": bool(result.get("pending")),
        "deleted": deleted,
    }


def _spam_candidate_from_fixture(row: dict) -> dict | None:
    score = int(row.get("spam_score") or 0)
    label = str(row.get("spam_label") or "").strip()
    body = str(row.get("body") or "")
    reasons = []
    for marker in re.findall(r"Red flags for training:\s*([^.\n]+)", body, flags=re.IGNORECASE):
        reasons.extend(part.strip() for part in marker.split(",") if part.strip())
    if label:
        reasons.insert(0, label.replace("_", " "))
    if score <= 0 and not reasons:
        return None
    return {
        "uid": row.get("uid"),
        "subject": row.get("subject"),
        "from": row.get("from"),
        "from_address": row.get("from_address"),
        "date": row.get("date"),
        "account": row.get("account"),
        "account_email": row.get("account_email"),
        "folder": row.get("folder"),
        "spam_score": score,
        "spam_label": label,
        "reasons": reasons[:5],
        "attachments": row.get("attachments") or [],
    }


def _scan_spam(folder="INBOX", account=None, limit=10, max_scan=100) -> dict:
    if _fixture_email_enabled():
        rows = _fixture_list_emails(folder=folder, max_results=max_scan, account=account) or []
        candidates = []
        for row in rows:
            candidate = _spam_candidate_from_fixture(row)
            if candidate:
                candidates.append(candidate)
        candidates.sort(key=lambda item: (int(item.get("spam_score") or 0), item.get("date") or ""), reverse=True)
        return {"success": True, "scanned": len(rows), "candidates": candidates[: int(limit or 10)]}

    result = _scan_unsubscribe_candidates(folder=folder, account=account, limit=limit, max_scan=max_scan)
    if not result.get("success"):
        return result
    candidates = []
    for item in result.get("candidates") or []:
        reasons = item.get("reasons") or []
        candidates.append({
            "uid": item.get("uid"),
            "subject": item.get("subject"),
            "from": item.get("from"),
            "from_address": item.get("from_address"),
            "date": item.get("date"),
            "folder": item.get("folder") or folder,
            "spam_score": 5,
            "spam_label": "unsubscribe_candidate",
            "reasons": reasons[:5],
            "attachments": [],
        })
    return {"success": True, "scanned": result.get("scanned", 0), "candidates": candidates[: int(limit or 10)]}
