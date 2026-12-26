"""Email routes: flags, archive, delete, move, folders, answered."""

from core.off_loop import off_loop
import re
import logging
from datetime import datetime
from fastapi import Query, Depends
from ..imap_common import list_imap_folders as _list_imap_folders, resolve_mail_folder as _resolve_mail_folder
from ..route_helpers import (
    require_owner, _assert_owns_account, _q, _get_email_config, _mail_error, _imap, _detect_sent_folder,
    EmailNotConfiguredError,
)
from src.constants import (
    LEGACY_MAIL_HEADER_PREFIX, LEGACY_REMINDER_SUBJECT, MAIL_HEADER_PREFIX as OUTIS_MAIL_HEADER_PREFIX,
    REMINDER_SUBJECT_TAG as REMINDER_SUBJECT,
)
import asyncio as _asyncio
from .imap_ops import (
    _email_move_headers, _expunge_only, _move_email_message, _record_email_move_run,
    _resolve_current_email_uid, _store_email_flag, _uid_bytes, _uid_exists,
)
from .index import _email_index_delete, _email_index_update_flags
from .tags import _clear_done_response_tags

logger = logging.getLogger(__package__)


def _select_status(result) -> str:
    """IMAP SELECT status ("OK" when reply has none)."""
    if isinstance(result, tuple) and result:
        status = result[0]
        return status.decode(errors="replace") if isinstance(status, bytes) else str(status)
    return "OK"


def register(router, ctx):
    """Add flags, archive, delete, move, folders, answered to `router`; closure state shared via `ctx`."""
    _fixture_email_enabled = ctx._fixture_email_enabled
    _fixture_email_update = ctx._fixture_email_update
    _folder_cache_get = ctx._folder_cache_get
    _folder_cache_get_stale = ctx._folder_cache_get_stale
    _folder_cache_put = ctx._folder_cache_put
    _invalidate_list_cache = ctx._invalidate_list_cache

    @router.post("/mark-unread/{uid}")
    @off_loop
    async def mark_unread(uid: str, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Mark unread (clear \\Seen)."""
        try:
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder))
                if not _store_email_flag(conn, uid, "\\Seen", add=False):
                    return {"success": False, "error": "Email not found"}
            _email_index_update_flags(owner, account_id, folder, uid, "\\Seen", False)
            _invalidate_list_cache(account_id, folder)
            return {"success": True}
        except Exception as e:
            logger.error(f"Failed to mark unread {uid}: {e}")
            return {"success": False, "error": _mail_error(e, folder)}

    @router.post("/flag/{uid}")
    @off_loop
    async def flag_email(uid: str, folder: str = Query("INBOX"), account_id: str | None = Query(None),
                         on: bool = Query(True), owner: str = Depends(require_owner)):
        """Toggle \\Flagged (star). `on` true/false."""
        fixture_ok = _fixture_email_update(uid, owner, source_folder=folder, favorite=bool(on))
        if fixture_ok is not None:
            return {"success": bool(fixture_ok), "flagged": bool(on), **({} if fixture_ok else {"error": "Email not found"})}
        try:
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder))
                if not _store_email_flag(conn, uid, "\\Flagged", add=bool(on)):
                    return {"success": False, "error": "Email not found"}
            _email_index_update_flags(owner, account_id, folder, uid, "\\Flagged", bool(on))
            _invalidate_list_cache(account_id, folder)
            return {"success": True, "flagged": bool(on)}
        except Exception as e:
            logger.error(f"Failed to flag {uid}: {e}")
            return {"success": False, "error": _mail_error(e, folder)}

    @router.post("/mark-read/{uid}")
    @off_loop
    async def mark_read(uid: str, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Mark read (set \\Seen)."""
        fixture_ok = _fixture_email_update(uid, owner, source_folder=folder, read=True)
        if fixture_ok is not None:
            return {"success": bool(fixture_ok), **({} if fixture_ok else {"error": "Email not found"})}
        try:
            with _imap(account_id, owner=owner) as conn:
                if _select_status(conn.select(_q(folder))) != "OK":
                    return {"success": False, "error": f"Mail operation failed: folder {folder!r} not found"}
                if not _store_email_flag(conn, uid, "\\Seen", add=True):
                    return {"success": False, "error": "Email not found"}
            _email_index_update_flags(owner, account_id, folder, uid, "\\Seen", True)
            _invalidate_list_cache(account_id, folder)
            return {"success": True}
        except Exception as e:
            logger.error(f"Failed to mark read {uid}: {e}")
            return {"success": False, "error": _mail_error(e, folder)}

    @router.post("/archive/{uid}")
    def archive_email(uid: str, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Move to Archive."""
        fixture_ok = _fixture_email_update(uid, owner, source_folder=folder, folder="Archive")
        if fixture_ok is not None:
            return {"success": bool(fixture_ok), **({} if fixture_ok else {"error": "Email not found"})}
        try:
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder))
                if not _move_email_message(conn, uid, "Archive", role="archive"):
                    return {"success": False, "error": "Email not found"}
            _email_index_delete(owner, account_id, folder, uid)
            _invalidate_list_cache(account_id)
            return {"success": True}
        except Exception as e:
            logger.error(f"Failed to archive email {uid}: {e}")
            return {"success": False, "error": _mail_error(e, folder)}

    @router.delete("/delete/{uid}")
    @off_loop
    async def delete_email(uid: str, folder: str = Query("INBOX"), account_id: str | None = Query(None), message_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Move to Trash."""
        logger.info(
            "Email delete requested uid=%s folder=%s account=%s message_id=%s fixture=%s",
            uid, folder, account_id or "default", bool(message_id), bool(_fixture_email_enabled()),
        )
        fixture_ok = _fixture_email_update(uid, owner, source_folder=folder, folder="Trash")
        if fixture_ok is not None:
            logger.info("Email delete fixture result uid=%s success=%s", uid, fixture_ok)
            return {"success": bool(fixture_ok), **({} if fixture_ok else {"error": "Email not found"})}
        try:
            with _imap(account_id, owner=owner) as conn:
                select_status, _ = conn.select(_q(folder), readonly=False)
                if select_status != "OK":
                    return {"success": False, "error": "Could not open email folder"}
                resolved_uid = _resolve_current_email_uid(conn, uid, message_id)
                if not resolved_uid:
                    logger.info("Email delete already absent uid=%s folder=%s message_id=%s", uid, folder, bool(message_id))
                    _email_index_delete(owner, account_id, folder, str(uid))
                    _invalidate_list_cache(account_id, folder)
                    return {"success": True, "already_deleted": True}
                trash_folder = _resolve_mail_folder(conn, "Trash", "trash")
                # no Trash: create one; never permanent delete
                _, folder_names = _list_imap_folders(conn)
                if trash_folder not in folder_names:
                    try:
                        if conn.create(_q("Trash"))[0] == "OK":
                            trash_folder = "Trash"
                    except Exception:
                        pass
                headers = _email_move_headers(conn, [resolved_uid])
                if not _move_email_message(conn, resolved_uid, trash_folder, role="trash"):
                    logger.warning("Email delete Trash move failed uid=%s resolved_uid=%s folder=%s trash=%s", uid, resolved_uid, folder, trash_folder)
                    return {"success": False, "error": "Could not move email to Trash"}
            _email_index_delete(owner, account_id, folder, resolved_uid)
            if resolved_uid != str(uid):
                _email_index_delete(owner, account_id, folder, str(uid))
            _invalidate_list_cache(account_id)
            run = _record_email_move_run(owner, account_id, folder, trash_folder, [resolved_uid], headers, change="deleted")
            return {"success": True, **({"run": run} if run else {})}
        except Exception as e:
            logger.error(f"Failed to delete email {uid}: {e}")
            return {"success": False, "error": _mail_error(e, folder)}

    @router.delete("/delete-permanent/{uid}")
    @off_loop
    async def delete_email_permanent(uid: str, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Permanent delete (no Trash)."""
        try:
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder))
                if not _store_email_flag(conn, uid, "\\Deleted", add=True):
                    return {"success": False, "error": "Email not found"}
                if not _expunge_only(conn, [uid]):
                    return {"success": False, "error": "The mail server did not remove the email; try again"}
            _email_index_delete(owner, account_id, folder, uid)
            _invalidate_list_cache(account_id, folder)
            return {"success": True}
        except Exception as e:
            logger.error(f"Failed to permanently delete email {uid}: {e}")
            return {"success": False, "error": _mail_error(e, folder)}

    @router.post("/delete-bulk")
    def delete_email_bulk(data: dict, owner: str = Depends(require_owner)):
        """Batch to Trash on one IMAP conn."""
        payload = data or {}
        folder = str(payload.get("folder") or "INBOX").strip() or "INBOX"
        account_id = payload.get("account_id") or None
        if account_id:
            _assert_owns_account(account_id, owner)
        uids = []
        seen = set()
        for raw_uid in payload.get("uids") or []:
            uid = str(raw_uid or "").strip()
            if uid and uid not in seen and uid.isdigit():
                seen.add(uid)
                uids.append(uid)
        if not uids:
            return {"success": False, "error": "No email UIDs provided", "deleted_uids": [], "failed_uids": []}
        allow_permanent = payload.get("allow_permanent") is True
        deleted_uids = []
        failed_uids = []
        needs_permanent_uids: list = []
        headers: dict = {}
        permanent_uids: list = []
        trash_folder = "Trash"
        try:
            with _imap(account_id, owner=owner) as conn:
                select_status, _ = conn.select(_q(folder), readonly=False)
                if select_status != "OK":
                    return {"success": False, "error": "Could not open email folder", "deleted_uids": [], "failed_uids": uids}
                trash_folder = _resolve_mail_folder(conn, "Trash", "trash")
                _, folder_names = _list_imap_folders(conn)
                if trash_folder not in folder_names:
                    try:
                        if conn.create(_q("Trash"))[0] == "OK":
                            trash_folder = "Trash"
                    except Exception:
                        pass
                expunge_uids: list = []
                headers = _email_move_headers(conn, uids)
                for uid in uids:
                    try:
                        if not _uid_exists(conn, uid):
                            failed_uids.append(uid)
                            continue
                        status, _ = conn.uid("MOVE", _uid_bytes(uid), _q(trash_folder))
                        if status != "OK":
                            copy_status, _ = conn.uid("COPY", _uid_bytes(uid), _q(trash_folder))
                            if copy_status != "OK":
                                if not allow_permanent:
                                    needs_permanent_uids.append(uid)
                                    continue
                                store_status, _ = conn.uid("STORE", _uid_bytes(uid), "+FLAGS", "\\Deleted")
                                if store_status != "OK":
                                    failed_uids.append(uid)
                                    continue
                                expunge_uids.append(uid)
                                permanent_uids.append(uid)
                                _email_index_delete(owner, account_id, folder, uid)
                                continue
                            else:
                                store_status, _ = conn.uid("STORE", _uid_bytes(uid), "+FLAGS", "\\Deleted")
                                if store_status != "OK":
                                    failed_uids.append(uid)
                                    continue
                                expunge_uids.append(uid)
                        deleted_uids.append(uid)
                        _email_index_delete(owner, account_id, folder, uid)
                    except Exception:
                        failed_uids.append(uid)
                        logger.debug("Bulk email delete failed for uid=%s", uid, exc_info=True)
                if expunge_uids:
                    # Never other clients' \Deleted mail
                    _expunge_only(conn, expunge_uids)
            if deleted_uids or permanent_uids:
                _invalidate_list_cache(account_id, folder)
            run = _record_email_move_run(owner, account_id, folder, trash_folder, deleted_uids, headers,
                                         change="deleted", permanent=permanent_uids)
            return {"success": True, "deleted_uids": deleted_uids + permanent_uids, "failed_uids": failed_uids,
                    "permanent_uids": permanent_uids, "needs_permanent_uids": needs_permanent_uids,
                    **({"run": run} if run else {})}
        except Exception as e:
            logger.error(f"Failed to bulk delete emails: {e}")
            run = _record_email_move_run(owner, account_id, folder, trash_folder, deleted_uids, headers,
                                         change="deleted", permanent=permanent_uids)
            done = deleted_uids + permanent_uids
            return {"success": False, "error": _mail_error(e, folder), "deleted_uids": done,
                    "failed_uids": [u for u in uids if u not in done and u not in needs_permanent_uids],
                    "permanent_uids": permanent_uids, "needs_permanent_uids": needs_permanent_uids,
                    **({"run": run} if run else {})}

    @router.delete("/outis/reminders")
    @off_loop
    async def delete_outis_reminder_emails(
        account_id: str | None = Query(None),
        permanent: bool = Query(False),
        owner: str = Depends(require_owner),
    ):
        """Delete Outis reminder emails."""
        if account_id:
            _assert_owns_account(account_id, owner)
        deleted = 0
        folders_checked = []
        try:
            cfg = _get_email_config(account_id, owner=owner)
            own_addrs = [
                (cfg.get("from_address") or "").strip(),
                (cfg.get("smtp_user") or "").strip(),
                (cfg.get("imap_user") or "").strip(),
            ]
            own_addrs = [a for i, a in enumerate(own_addrs) if a and a not in own_addrs[:i]]

            def _search_quote(value: str) -> str:
                return '"' + (value or "").replace("\\", "\\\\").replace('"', '\\"') + '"'

            def _search_uids(conn, criteria: str):
                st, data = conn.uid("SEARCH", None, criteria)
                return set(data[0].split()) if st == "OK" and data and data[0] else set()

            failed = 0
            errors: list = []
            with _imap(account_id, owner=owner) as conn:
                sent_folder = _detect_sent_folder(conn)
                trash_folder = ""
                if not permanent:
                    trash_folder = _resolve_mail_folder(conn, "Trash", "trash")
                    _, folder_names = _list_imap_folders(conn)
                    if trash_folder not in folder_names:
                        trash_folder = ""
                        try:
                            if conn.create(_q("Trash"))[0] == "OK":
                                trash_folder = "Trash"
                        except Exception:
                            pass
                candidates = ["INBOX", sent_folder, "All Mail", "[Gmail]/All Mail"]
                seen = set()
                for folder_name in candidates:
                    if not folder_name or folder_name in seen:
                        continue
                    seen.add(folder_name)
                    try:
                        st, _ = conn.select(_q(folder_name))
                        if st != "OK":
                            continue
                        folders_checked.append(folder_name)
                        uids = set()
                        for _prefix in (OUTIS_MAIL_HEADER_PREFIX, LEGACY_MAIL_HEADER_PREFIX):
                            uids.update(_search_uids(conn, f'(HEADER {_prefix}Kind {_search_quote("reminder")})'))
                        for _subject in (REMINDER_SUBJECT, LEGACY_REMINDER_SUBJECT):
                            uids.update(_search_uids(conn, f'(SUBJECT {_search_quote(_subject)})'))
                        for addr in own_addrs:
                            addr_q = _search_quote(addr)
                            for _subject in (REMINDER_SUBJECT, LEGACY_REMINDER_SUBJECT):
                                uids.update(_search_uids(conn, f'(FROM {addr_q} SUBJECT {_search_quote(_subject)})'))
                            uids.update(_search_uids(conn, f'(FROM {addr_q} SUBJECT {_search_quote("Reminder:")})'))
                        if not uids:
                            continue
                        flagged = []
                        for uid in sorted(uids, key=lambda b: int(b)):
                            if not permanent:
                                if not trash_folder or folder_name == trash_folder:
                                    failed += 1
                                    continue
                                copy_st, _ = conn.uid("COPY", uid, _q(trash_folder))
                                if copy_st != "OK":
                                    failed += 1
                                    continue
                            store_st, _ = conn.uid("STORE", uid, "+FLAGS", "\\Deleted")
                            if store_st != "OK":
                                failed += 1
                                continue
                            flagged.append(uid)
                        if flagged:
                            _expunge_only(conn, flagged)
                            deleted += len(flagged)
                    except Exception as e:
                        logger.warning(f"Skipped reminder cleanup in {folder_name!r}: {e}")
                        errors.append(folder_name)
            _invalidate_list_cache(account_id)
            out = {"success": not failed and not errors, "deleted": deleted, "failed": failed,
                   "folders_checked": folders_checked}
            if failed or errors:
                parts = []
                if failed:
                    parts.append(f"{failed} reminder email(s) could not be moved to Trash and were kept")
                if errors:
                    parts.append("cleanup failed in " + ", ".join(errors))
                out["error"] = "; ".join(parts)
            return out
        except Exception as e:
            logger.error(f"delete_outis_reminder_emails failed: {e}")
            return {"success": False, "error": _mail_error(e)}

    @router.post("/move/{uid}")
    @off_loop
    async def move_email(uid: str, folder: str = Query("INBOX"), dest: str = Query(...), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Move to another folder."""
        fixture_ok = _fixture_email_update(uid, owner, source_folder=folder, folder=dest)
        if fixture_ok is not None:
            return {"success": bool(fixture_ok), **({} if fixture_ok else {"error": f"Failed to move to {dest}"})}
        try:
            with _imap(account_id, owner=owner) as conn:
                if _select_status(conn.select(_q(folder))) != "OK":
                    return {"success": False, "error": f"Mail operation failed: folder {folder!r} not found"}
                if not _move_email_message(conn, uid, dest):
                    return {"success": False, "error": f"Failed to move to {dest!r}: no such folder, "
                                                       "no such email, or the server refused the move"}
            _email_index_delete(owner, account_id, folder, uid)
            _invalidate_list_cache(account_id)
            return {"success": True}
        except Exception as e:
            logger.error(f"Failed to move email {uid} to {dest}: {e}")
            return {"success": False, "error": _mail_error(e, folder)}

    @router.get("/folders")
    async def list_folders(
        account_id: str | None = Query(None),
        cached_only: int = Query(0),
        owner: str = Depends(require_owner),
    ):
        """List IMAP folders."""
        if _fixture_email_enabled():
            return {"folders": ["INBOX", "Archive", "Sent"], "sync": {"source": "local"}}
        cached = _folder_cache_get(account_id, owner)
        if cached is not None:
            payload = dict(cached)
            sync_meta = dict(payload.get("sync") or {})
            sync_meta["source"] = "folder_cache"
            payload["sync"] = sync_meta
            return payload
        if cached_only:
            stale = _folder_cache_get_stale(account_id, owner)
            if stale:
                payload = dict(stale)
                sync_meta = dict(payload.get("sync") or {})
                sync_meta["source"] = "folder_cache_stale"
                payload["sync"] = sync_meta
                return payload
            return {
                "folders": ["INBOX", "Sent", "Archive"],
                "sync": {"source": "folder_cached_only_fallback"},
            }

        def _list_folders_sync():
            with _imap(account_id, owner=owner) as conn:
                status, folders = conn.list()
            # Refused LIST = error, not cached
            if (status.decode() if isinstance(status, bytes) else status) != "OK":
                import imaplib
                raise imaplib.IMAP4.error(" ".join(
                    f.decode(errors="replace") if isinstance(f, bytes) else str(f) for f in (folders or [])))
            result = []
            for f in folders or []:
                decoded = f.decode() if isinstance(f, bytes) else f
                match = re.search(r'"([^"]*)"$|(\S+)$', decoded)
                if match:
                    name = match.group(1) or match.group(2)
                    result.append(name)
            return {
                "folders": result,
                "sync": {
                    "source": "imap",
                    "updated_at": datetime.utcnow().isoformat() + "Z",
                    "status": status.decode() if isinstance(status, bytes) else status,
                },
            }

        try:
            payload = await _asyncio.wait_for(_asyncio.to_thread(_list_folders_sync), timeout=8.0)
            _folder_cache_put(account_id, owner, payload)
            return payload
        except _asyncio.TimeoutError:
            logger.warning(f"list_folders timed out for account={account_id or 'default'} owner={owner}")
            stale = _folder_cache_get_stale(account_id, owner)
            if stale:
                payload = dict(stale)
                sync_meta = dict(payload.get("sync") or {})
                sync_meta["source"] = "folder_cache_stale"
                sync_meta["warning"] = "Folder list timed out"
                payload["sync"] = sync_meta
                return payload
            return {
                "folders": ["INBOX", "Sent", "Archive"],
                "error": "Folder list timed out",
                "sync": {"source": "folder_timeout_fallback"},
            }
        except EmailNotConfiguredError:
            return {"folders": [], "configured": False}
        except Exception as e:
            logger.error(f"list_folders failed: {e}")
            return {"folders": [], "error": _mail_error(e)}

    @router.post("/mark-answered/{uid}")
    @off_loop
    async def mark_answered(uid: str, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Mark answered (set \\Answered)."""
        try:
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder))
                if not _store_email_flag(conn, uid, "\\Answered", add=True):
                    return {"success": False, "error": "Email not found"}
            _email_index_update_flags(owner, account_id, folder, uid, "\\Answered", True)
            _clear_done_response_tags(owner, account_id, folder, uid)
            _invalidate_list_cache(account_id, folder)
            return {"success": True}
        except Exception as e:
            logger.error(f"Failed to mark answered {uid}: {e}")
            return {"success": False, "error": _mail_error(e, folder)}

    @router.post("/clear-answered/{uid}")
    @off_loop
    async def clear_answered(uid: str, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Clear \\Answered."""
        try:
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder))
                if not _store_email_flag(conn, uid, "\\Answered", add=False):
                    return {"success": False, "error": "Email not found"}
            _email_index_update_flags(owner, account_id, folder, uid, "\\Answered", False)
            _invalidate_list_cache(account_id, folder)
            return {"success": True}
        except Exception as e:
            logger.error(f"Failed to clear answered {uid}: {e}")
            return {"success": False, "error": _mail_error(e, folder)}
