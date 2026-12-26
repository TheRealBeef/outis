"""Email routes: spam unflag, unsubscribe scan / execute / cleanup."""

from core.off_loop import off_loop
import sqlite3 as _sql3
import email as email_mod
import email.header
import email.utils
import re
import logging
from email.mime.text import MIMEText
from fastapi import Query, HTTPException, Depends
from ..imap_common import (
    dedupe_unsubscribe_candidates as _dedupe_unsubscribe_candidates, expunge_only as _expunge_only,
    resolve_mail_folder as _resolve_mail_folder,
)
from ..route_helpers import (
    require_owner, _assert_owns_account, _q, _send_smtp_message, _mail_error, _imap, _decode_header,
    SCHEDULED_DB, EmailNotConfiguredError,
)
import asyncio as _asyncio
from .imap_ops import (
    _copy_and_delete_email_message, _email_move_headers, _group_uid_fetch_records, _imap_search_quote,
    _imap_uid_fetch, _imap_uid_search, _move_email_message, _record_email_move_run, _resolve_send_config,
    _store_email_flag, _uid_from_fetch_meta,
)
from .index import _email_index_delete
from .tags import _email_tag_account_clause, _email_tag_owner_clause
from .outgoing import _apply_outis_headers

logger = logging.getLogger(__package__)


def _parse_list_unsubscribe_header(value: str | None, post_value: str | None = None, *,
                                   authenticated: bool = False) -> list[dict]:
    """Shared parser; one-click only when DKIM-vouched (``authenticated``)."""
    from src.mail.unsubscribe import parse_list_unsubscribe_header
    return parse_list_unsubscribe_header(value, post_value, authenticated=authenticated,
                                         one_click_executable=False)


def _email_unsubscribe_candidate_from_msg(msg, uid: str, folder: str, *, spam_cached: dict | None = None) -> dict | None:
    sender = _decode_header(msg.get("From", ""))
    sender_name, sender_addr = email.utils.parseaddr(sender)
    subject = _decode_header(msg.get("Subject", "(no subject)"))
    list_id = _decode_header(msg.get("List-Id", ""))
    precedence = (msg.get("Precedence") or "").strip().lower()
    auto_submitted = (msg.get("Auto-Submitted") or "").strip().lower()
    from src.mail.unsubscribe import one_click_authenticated
    methods = _parse_list_unsubscribe_header(msg.get("List-Unsubscribe"), msg.get("List-Unsubscribe-Post"),
                                             authenticated=one_click_authenticated(msg))
    has_unsub = bool(methods)
    reasons: list[str] = []
    score = 0
    if has_unsub:
        score += 45
        reasons.append("has unsubscribe header")
    if list_id:
        score += 20
        reasons.append("mailing-list header")
    if precedence in {"bulk", "junk", "list"}:
        score += 20
        reasons.append(f"precedence={precedence}")
    if auto_submitted and auto_submitted != "no":
        score += 10
        reasons.append(f"auto-submitted={auto_submitted}")
    if spam_cached and spam_cached.get("spam"):
        score += 35
        if spam_cached.get("reason"):
            reasons.append(str(spam_cached.get("reason")))
        else:
            reasons.append("previously classified as spam")
    subj_l = (subject or "").lower()
    if re.search(r"\b(unsubscribe|newsletter|sale|discount|offer|promo|limited time)\b", subj_l):
        score += 10
        reasons.append("promotional subject")
    executable = [m for m in methods if m.get("executable")]
    if score < 45 or not has_unsub:
        return None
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
        "recommended_method": executable[0] if executable else (methods[0] if methods else None),
        "spam_reason": (spam_cached or {}).get("reason") or "",
    }


def register(router, ctx):
    """Add spam unflag, unsubscribe scan / execute / cleanup to `router`; closure state shared via `ctx`."""
    _fixture_email_enabled = ctx._fixture_email_enabled
    _invalidate_list_cache = ctx._invalidate_list_cache

    @router.post("/{uid}/unflag-spam")
    @off_loop
    async def unflag_spam(uid: str, owner: str = Depends(require_owner)):
        """User override: not spam."""
        try:
            owner_clause, owner_params = _email_tag_owner_clause(None, owner)
            _c = _sql3.connect(SCHEDULED_DB)
            _c.execute(
                f"UPDATE email_tags SET spam_verdict=0, spam_reason='' WHERE uid=? AND {owner_clause}",
                [uid, *owner_params],
            )
            _c.commit()
            _c.close()
            return {"ok": True}
        except Exception as e:
            logger.error(f"unflag-spam failed: {e}")
            return {"ok": False, "error": _mail_error(e)}

    def _unsubscribe_spam_cache(owner: str, account_id: str | None, folder: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        try:
            conn = _sql3.connect(SCHEDULED_DB)
            try:
                owner_clause, owner_params = _email_tag_owner_clause(account_id, owner)
                account_clause, account_params = _email_tag_account_clause(account_id)
                rows = conn.execute(
                    "SELECT uid, message_id, spam_verdict, spam_reason FROM email_tags "
                    "WHERE folder=? AND "
                    f"{owner_clause} AND {account_clause}",
                    (folder, *owner_params, *account_params),
                ).fetchall()
            finally:
                conn.close()
            for uid, message_id, spam_verdict, spam_reason in rows:
                payload = {"spam": bool(spam_verdict), "reason": spam_reason or ""}
                if uid:
                    out[str(uid)] = payload
                if message_id:
                    out[str(message_id).strip()] = payload
        except Exception:
            logger.debug("unsubscribe spam cache lookup skipped", exc_info=True)
        return out

    def _scan_unsubscribe_candidates_sync(folder: str, account_id: str | None, owner: str, limit: int, max_scan: int) -> dict:
        folder = folder or "INBOX"
        limit = max(1, min(int(limit or 25), 500))
        requested_max_scan = int(max_scan or 0)
        max_scan = max(limit, min(requested_max_scan or 500, 500))
        spam_cache = _unsubscribe_spam_cache(owner, account_id, folder)
        candidates: list[dict] = []
        with _imap(account_id, owner=owner) as conn:
            st, _ = conn.select(_q(folder), readonly=True)
            if st != "OK":
                return {"success": False, "error": f"Folder not found: {folder}", "candidates": []}
            st, data = _imap_uid_search(conn, "ALL")
            if st != "OK":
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
                fetch_set = ",".join(str(u) for u in batch_uids)
                try:
                    st, batch = _imap_uid_fetch(conn, fetch_set, "(UID RFC822.HEADER)")
                except Exception:
                    st, batch = "NO", []
                if st == "OK":
                    fetched_any = True
                    msg_data.extend(batch or [])
                    continue
                # some providers reject multi-UID FETCH; degrade, don't fail
                for uid in batch_uids:
                    try:
                        single_status, single = _imap_uid_fetch(conn, str(uid), "(UID RFC822.HEADER)")
                    except Exception:
                        single_status, single = "NO", []
                    if single_status == "OK":
                        fetched_any = True
                        msg_data.extend(single or [])
            if not fetched_any:
                return {"success": False, "error": "Failed to fetch email headers", "candidates": []}
        fetch_records = _group_uid_fetch_records(msg_data)
        for meta_b, raw_header in fetch_records:
            uid = _uid_from_fetch_meta(meta_b)
            if not uid:
                continue
            try:
                msg = email_mod.message_from_bytes(raw_header or b"")
            except Exception:
                continue
            mid = (msg.get("Message-ID") or "").strip()
            spam_info = spam_cache.get(uid) or (spam_cache.get(mid) if mid else None) or {}
            candidate = _email_unsubscribe_candidate_from_msg(msg, uid, folder, spam_cached=spam_info)
            if candidate:
                candidates.append(candidate)
        def _uid_sort_value(candidate: dict) -> int:
            try:
                return int(candidate.get("uid") or 0)
            except Exception:
                return 0
        raw_total = len(candidates)
        candidates = _dedupe_unsubscribe_candidates(candidates)
        candidates.sort(key=lambda c: (int(c.get("score") or 0), int(c.get("duplicate_count") or 1), _uid_sort_value(c)), reverse=True)
        return {
            "success": True,
            "candidates": candidates[:limit],
            "total": len(candidates),
            "raw_total": raw_total,
            "scanned": len(uids),
            "scan_mode": "bounded",
            "has_more": bool(len(uids) >= max_scan),
            "folder": folder,
            "account_id": account_id or "",
        }

    def _unsubscribe_sender_uids_sync(
        folder: str,
        account_id: str | None,
        owner: str,
        sender: str,
    ) -> list[str]:
        """Source-folder mail from sender carrying List-Unsubscribe."""
        _, sender_addr = email.utils.parseaddr(str(sender or ""))
        sender_key = (sender_addr or str(sender or "")).strip().lower()
        if not sender_key:
            return []
        found: list[str] = []
        with _imap(account_id, owner=owner) as conn:
            st, _ = conn.select(_q(folder), readonly=True)
            if st != "OK":
                return []
            st, data = _imap_uid_search(conn, f'FROM {_imap_search_quote(sender_key)}')
            if st != "OK" or not data or not data[0]:
                return []
            raw_uids = []
            for raw_uid in data[0].split():
                try:
                    raw_uids.append(int(raw_uid))
                except Exception:
                    continue
            for start in range(0, len(raw_uids), 200):
                fetch_set = ",".join(str(uid) for uid in raw_uids[start:start + 200])
                st, msg_data = _imap_uid_fetch(conn, fetch_set, "(UID RFC822.HEADER)")
                if st != "OK":
                    continue
                for meta_b, raw_header in _group_uid_fetch_records(msg_data):
                    uid = _uid_from_fetch_meta(meta_b)
                    if not uid or not raw_header:
                        continue
                    try:
                        msg = email_mod.message_from_bytes(raw_header)
                    except Exception:
                        continue
                    candidate = _email_unsubscribe_candidate_from_msg(msg, uid, folder)
                    if candidate and str(candidate.get("from_address") or "").strip().lower() == sender_key:
                        found.append(uid)
        return found

    @router.get("/unsubscribe/scan")
    async def scan_unsubscribe_candidates(
        folder: str = Query("INBOX"),
        account_id: str | None = Query(None),
        limit: int = Query(25),
        max_scan: int = Query(500),
        owner: str = Depends(require_owner),
    ):
        """Review-only scan for unsubscribe candidates."""
        if account_id:
            _assert_owns_account(account_id, owner)
        if _fixture_email_enabled():
            return {"success": True, "candidates": [], "total": 0, "scanned": 0, "folder": folder, "sync": {"source": "local"}}
        try:
            return await _asyncio.to_thread(_scan_unsubscribe_candidates_sync, folder, account_id, owner, limit, max_scan)
        except EmailNotConfiguredError:
            return {"success": True, "candidates": [], "total": 0, "scanned": 0, "folder": folder, "configured": False}
        except Exception as e:
            logger.error(f"unsubscribe scan failed: {e}")
            return {"success": False, "error": _mail_error(e, folder), "candidates": []}

    @router.post("/unsubscribe/execute")
    def execute_unsubscribe(data: dict, owner: str = Depends(require_owner)):
        """Execute approved unsubscribe (mailto only). Header re-read server-side; client input untrusted."""
        uid = str((data or {}).get("uid") or "").strip()
        folder = str((data or {}).get("folder") or "INBOX").strip() or "INBOX"
        account_id = (data or {}).get("account_id") or None
        method_index = int((data or {}).get("method_index") or 0)
        move_to_spam = bool((data or {}).get("move_to_spam"))
        if not uid:
            raise HTTPException(400, "Missing uid")
        if account_id:
            _assert_owns_account(account_id, owner)
        try:
            with _imap(account_id, owner=owner) as conn:
                st, _ = conn.select(_q(folder), readonly=True)
                if st != "OK":
                    return {"success": False, "error": f"Folder not found: {folder}"}
                st, msg_data = _imap_uid_fetch(conn, uid, "(UID RFC822.HEADER)")
            if st != "OK" or not msg_data:
                return {"success": False, "error": "Email not found"}
            raw_header = b""
            for item in msg_data or []:
                if isinstance(item, tuple) and len(item) >= 2:
                    raw_header = item[1] or b""
                    break
            msg = email_mod.message_from_bytes(raw_header)
            candidate = _email_unsubscribe_candidate_from_msg(msg, uid, folder)
            if not candidate:
                return {"success": False, "error": "No unsubscribe header found for this email"}
            methods = [m for m in (candidate.get("methods") or []) if m.get("kind") == "mailto" and m.get("executable")]
            if not methods:
                return {"success": False, "error": "This email only has web unsubscribe links; use Link Unsubscribe", "candidate": candidate}
            method = methods[method_index] if 0 <= method_index < len(methods) else methods[0]
            target = str(method.get("target") or "").strip()
            if not target or "\r" in target or "\n" in target:
                return {"success": False, "error": "Invalid unsubscribe address"}
            cfg = _resolve_send_config(account_id, owner=owner)
            subject = str(method.get("subject") or "unsubscribe")[:200]
            body = str(method.get("body") or "unsubscribe")[:1000]
            msg_out = MIMEText(body or "unsubscribe", "plain", "utf-8")
            msg_out["From"] = email.utils.formataddr((cfg.get("display_name") or "", cfg["from_address"]))
            msg_out["To"] = target
            msg_out["Subject"] = subject
            msg_out["Message-ID"] = email.utils.make_msgid(domain="outis.local")
            _apply_outis_headers(msg_out, "unsubscribe", uid)
            _send_smtp_message(cfg, cfg["from_address"], [target], msg_out.as_string())
            moved = False
            deleted = False
            delete_error = ""
            run = None
            headers = {uid: {"message_id": (msg.get("Message-ID") or "").strip(),
                             "subject": _decode_header(msg.get("Subject") or "") or "(no subject)",
                             "from": _decode_header(msg.get("From") or "")}}
            if move_to_spam:
                junk = "Junk"
                try:
                    with _imap(account_id, owner=owner) as conn:
                        conn.select(_q(folder))
                        junk = _resolve_mail_folder(conn, "Junk", "junk")
                        moved = _move_email_message(conn, uid, junk, role="junk")
                    if moved:
                        _email_index_delete(owner, account_id, folder, uid)
                        _invalidate_list_cache(account_id)
                        run = _record_email_move_run(owner, account_id, folder, junk, [uid], headers,
                                                     change="moved")
                except Exception:
                    logger.debug("unsubscribe move-to-spam skipped", exc_info=True)
            else:
                trash = "Trash"
                permanent = False
                try:
                    with _imap(account_id, owner=owner) as conn:
                        conn.select(_q(folder))
                        trash = _resolve_mail_folder(conn, "Trash", "trash")
                        deleted = _move_email_message(conn, uid, trash, role="trash")
                        if not deleted:
                            deleted = permanent = _store_email_flag(conn, uid, "\\Deleted", add=True)
                            if deleted:
                                _expunge_only(conn, [uid])
                    if deleted:
                        _email_index_delete(owner, account_id, folder, uid)
                        _invalidate_list_cache(account_id)
                        run = _record_email_move_run(owner, account_id, folder, trash,
                                                     [] if permanent else [uid], headers,
                                                     change="deleted",
                                                     permanent=[uid] if permanent else [])
                except Exception as exc:
                    delete_error = "Email was unsubscribed but could not be moved to Trash"
                    logger.debug("unsubscribe delete skipped uid=%s: %s", uid, exc, exc_info=True)
            return {
                "success": True,
                "method": method,
                "candidate": candidate,
                "moved_to_spam": moved,
                "deleted": deleted,
                **({"run": run} if run else {}),
                **({"delete_error": delete_error} if delete_error else {}),
            }
        except ValueError as e:
            return {"success": False, "error": str(e)}
        except Exception as e:
            logger.error(f"unsubscribe execute failed uid={uid}: {e}")
            return {"success": False, "error": _mail_error(e, folder)}

    @router.post("/unsubscribe/cleanup")
    def cleanup_unsubscribe_candidates(data: dict, owner: str = Depends(require_owner)):
        """Move reviewed candidates to Junk, Trash, or both."""
        folder = str((data or {}).get("folder") or "INBOX").strip() or "INBOX"
        account_id = (data or {}).get("account_id") or None
        action = str((data or {}).get("action") or "").strip().lower()
        raw_uids = (data or {}).get("uids") or []
        scope = str((data or {}).get("scope") or "").strip().lower()
        sender = str((data or {}).get("sender") or "").strip()
        if action not in {"junk", "delete", "junk_delete"}:
            raise HTTPException(400, "Unsupported cleanup action")
        if account_id:
            _assert_owns_account(account_id, owner)
        uids: list[str] = []
        seen = set()
        for raw_uid in raw_uids:
            uid = str(raw_uid or "").strip()
            if not uid or uid in seen:
                continue
            if not uid.isdigit():
                continue
            seen.add(uid)
            uids.append(uid)
        if scope == "sender_unsubscribe":
            if not sender:
                raise HTTPException(400, "Missing sender for sender unsubscribe cleanup")
            try:
                sender_uids = _unsubscribe_sender_uids_sync(folder, account_id, owner, sender)
            except Exception:
                logger.debug("sender unsubscribe scan failed", exc_info=True)
                sender_uids = []
            for uid in sender_uids:
                if uid not in seen:
                    seen.add(uid)
                    uids.append(uid)
        if not uids:
            if scope == "sender_unsubscribe":
                return {
                    "success": True,
                    "action": action,
                    "changed": 0,
                    "failed": 0,
                    "cleaned_uids": [],
                }
            return {"success": False, "error": "No email UIDs provided", "changed": 0, "failed": 0}
        role = "junk" if action in {"junk", "junk_delete"} else "trash"
        target = "Junk" if action in {"junk", "junk_delete"} else "Trash"
        changed = 0
        failed = 0
        cleaned_uids: list[str] = []
        headers: dict = {}
        try:
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder))
                headers = _email_move_headers(conn, uids)
                target = _resolve_mail_folder(conn, target, role)
                for uid in uids:
                    try:
                        moved = (
                            _copy_and_delete_email_message(conn, uid, target, role=role)
                            if action == "junk_delete"
                            else _move_email_message(conn, uid, target, role=role)
                        )
                        if moved:
                            changed += 1
                            cleaned_uids.append(uid)
                            _email_index_delete(owner, account_id, folder, uid)
                        else:
                            failed += 1
                    except Exception:
                        failed += 1
                        logger.debug("unsubscribe cleanup failed for uid=%s", uid, exc_info=True)
            if changed:
                _invalidate_list_cache(account_id)
            run = _record_email_move_run(owner, account_id, folder, target, cleaned_uids, headers,
                                         change="deleted" if role == "trash" else "moved")
            return {
                "success": True,
                "action": action,
                "changed": changed,
                "failed": failed,
                "cleaned_uids": cleaned_uids,
                **({"run": run} if run else {}),
            }
        except Exception as e:
            logger.error(f"unsubscribe cleanup failed: {e}")
            run = _record_email_move_run(owner, account_id, folder, target, cleaned_uids, headers,
                                         change="deleted" if role == "trash" else "moved")
            return {
                "success": False,
                "error": _mail_error(e, folder),
                "changed": changed,
                "failed": failed,
                "cleaned_uids": cleaned_uids,
                **({"run": run} if run else {}),
            }
