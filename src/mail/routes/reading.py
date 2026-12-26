"""Email routes: /read and message read helpers."""

from core.off_loop import spawn
import sqlite3 as _sql3
import email as email_mod
import email.header
import email.utils
import json
import logging
from fastapi import Query, Depends
from ..imap_common import resolve_mail_folder as _resolve_mail_folder
from ..route_helpers import (
    _extract_reply, _apply_email_style_mechanics, require_owner, _assert_owns_account, _q, _mail_error,
    _imap, _decode_header, _list_attachments_from_msg, _is_likely_signature_image_attachment, _extract_html,
    _extract_text, SCHEDULED_DB, _email_cache_owner_clause, _public_attachment_meta, _imap_reader_message,
)
import asyncio as _asyncio
import time as _time
from .imap_ops import _fetch_says_seen, _imap_uid_fetch, _mail_folder_role_hint, _uid_bytes
from .index import (
    EMAIL_READ_ATTACHMENT_VERSION, _email_attachment_meta_cache_get, _email_attachment_meta_cache_put,
    _email_index_rows, _email_index_update_flags, _email_preview_cache_get, _email_preview_cache_put,
)
from .state import _read_cache_get, _read_cache_key, _read_cache_put

logger = logging.getLogger(__package__)


def register(router, ctx):
    """Add /read and message read helpers to `router`; closure state shared via `ctx`."""
    _WARMING_READS = ctx._WARMING_READS
    _WARM_MAX_BYTES = ctx._WARM_MAX_BYTES
    _WARM_READ_LIMIT = ctx._WARM_READ_LIMIT
    _WARM_RECENT_SECONDS = ctx._WARM_RECENT_SECONDS
    _fixture_email_read = ctx._fixture_email_read
    _related_thread_attachments_sync = ctx._related_thread_attachments_sync
    _update_list_cache_seen = ctx._update_list_cache_seen

    def _read_email_sync(uid, folder, account_id, owner, mark_seen=False, full=False):
        """Sync IMAP read (to_thread). `mark_seen` mutates provider; failure -> `mark_seen_failed`, never error."""
        import time as _t
        _t0 = _t.monotonic()
        raw = None
        preview_bytes = 384 * 1024
        _t_select = 0.0
        _t_fetch = 0.0
        mark_seen_failed = False
        try:
            with _imap(account_id, owner=owner) as conn:
                try:
                    select_status, _ = conn.select(_q(folder), readonly=not mark_seen)
                    if select_status != "OK":
                        resolved_folder = _resolve_mail_folder(
                            conn, folder, role=_mail_folder_role_hint(folder)
                        )
                        if resolved_folder != folder:
                            select_status, _ = conn.select(
                                _q(resolved_folder), readonly=not mark_seen
                            )
                        if select_status != "OK":
                            return {"error": f"Could not open email folder: {folder}"}
                except Exception as select_exc:
                    if not mark_seen:
                        raise
                    logger.warning(
                        f"read-write SELECT rejected for {folder!r}; "
                        f"serving read-only without \\Seen: {select_exc}"
                    )
                    select_status, _ = conn.select(_q(folder), readonly=True)
                    if select_status != "OK":
                        return {"error": f"Could not open email folder: {folder}"}
                    mark_seen_failed = True
                _t_select = _t.monotonic() - _t0
                flags: dict = {}
                reader = _imap_reader_message(conn, uid, flags=flags if mark_seen else None) if full else None
                already_seen = "\\seen" in [f.lower() for f in flags.get(str(uid), [])]
                if reader is not None:
                    msg, bs_attachments, raw_size = reader
                    status, msg_data = "OK", None
                else:
                    fetch_query = "(BODY.PEEK[])" if full else f"(BODY.PEEK[HEADER] BODY.PEEK[TEXT]<0.{preview_bytes}>)"
                    if mark_seen:
                        fetch_query = "(FLAGS " + fetch_query[1:]
                    status, msg_data = _imap_uid_fetch(conn, uid, fetch_query)
                    already_seen = _fetch_says_seen(msg_data)
                _t_fetch = _t.monotonic() - _t0
                if status != "OK":
                    return {"error": f"Email UID {uid} not found"}
                if reader is not None:
                    pass
                elif full:
                    raw = msg_data[0][1]
                else:
                    header_part = b""
                    text_part = b""
                    for item in msg_data or []:
                        if not isinstance(item, tuple) or len(item) < 2:
                            continue
                        meta_b = item[0] if isinstance(item[0], bytes) else str(item[0]).encode()
                        payload = item[1] or b""
                        meta_up = meta_b.upper()
                        if b"BODY[HEADER]" in meta_up:
                            header_part = payload
                        elif b"BODY[TEXT]" in meta_up:
                            text_part = payload
                    if not header_part and msg_data and isinstance(msg_data[0], tuple):
                        header_part = msg_data[0][1] or b""
                    raw = header_part + b"\r\n" + text_part

                if reader is None:
                    msg = email_mod.message_from_bytes(raw)
                    raw_size = len(raw)

                subject = _decode_header(msg.get("Subject", "(no subject)"))
                sender = _decode_header(msg.get("From", "unknown"))
                to = _decode_header(msg.get("To", ""))
                cc = _decode_header(msg.get("Cc", ""))
                date_str = msg.get("Date", "")
                message_id = msg.get("Message-ID", "")
                in_reply_to = msg.get("In-Reply-To", "")
                references = msg.get("References", "")
                body = _extract_text(msg)
                body_html = _extract_html(msg)

                sender_name, sender_addr = email.utils.parseaddr(sender)
                parsed_date = email.utils.parsedate_to_datetime(date_str) if date_str else None
                if reader is not None:
                    attachments = _public_attachment_meta(bs_attachments)
                else:
                    attachments = _list_attachments_from_msg(msg) if full else (_email_attachment_meta_cache_get(owner, account_id, folder, uid) or [])

                if mark_seen and not mark_seen_failed and not already_seen:
                    seen_status, _ = conn.uid("STORE", _uid_bytes(uid), "+FLAGS", "(\\Seen)")
                    if seen_status != "OK":
                        # report, don't raise; body still valid
                        logger.warning(
                            f"IMAP STORE \\Seen failed for UID {uid} in {folder!r}: {seen_status}"
                        )
                        mark_seen_failed = True

            if mark_seen and not mark_seen_failed:
                _email_index_update_flags(owner, account_id, folder, uid, "\\Seen", True)
                _update_list_cache_seen(account_id, folder, uid, True)

            related_attachments = []
            if full and not any(not _is_likely_signature_image_attachment(a) for a in attachments):
                related_attachments = _related_thread_attachments_sync(
                    folder,
                    account_id,
                    owner,
                    uid,
                    message_id,
                    in_reply_to,
                    references,
                )
            if attachments:
                _email_attachment_meta_cache_put(owner, account_id, folder, uid, message_id,
                                                 bs_attachments if reader is not None else attachments)

            _t_total = _t.monotonic() - _t0
            if _t_total > 2.0:
                logger.warning(
                    f"Slow email read uid={uid} folder={folder} "
                    f"select={_t_select*1000:.0f}ms fetch={_t_fetch*1000:.0f}ms "
                    f"size={raw_size} full={full} total={_t_total*1000:.0f}ms"
                )

            cached_summary = None
            cached_ai_reply = None
            cached_boundaries = None
            try:
                import sqlite3 as _sql3
                _c = _sql3.connect(SCHEDULED_DB)
                owner_clause, owner_params = _email_cache_owner_clause(owner)
                _row = _c.execute(
                    f"SELECT summary FROM email_summaries WHERE message_id = ? AND {owner_clause}",
                    (message_id.strip(), *owner_params),
                ).fetchone()
                if _row:
                    cached_summary = _row[0]
                _row2 = _c.execute(
                    f"SELECT reply FROM email_ai_replies WHERE message_id = ? AND {owner_clause}",
                    (message_id.strip(), *owner_params),
                ).fetchone()
                if _row2:
                    cached_ai_reply = _apply_email_style_mechanics(_extract_reply(_row2[0] or ""))
                _row3 = _c.execute(
                    "SELECT sig_start, quote_start, turns_json FROM email_boundaries WHERE message_id = ?",
                    (message_id.strip(),),
                ).fetchone()
                cached_turns = None
                cached_sender_sig = None
                try:
                    if sender_addr:
                        _rs = _c.execute(
                            f"SELECT signature_text FROM sender_signatures "
                            f"WHERE from_address = ? AND {owner_clause}",
                            (sender_addr.lower().strip(), *owner_params),
                        ).fetchone()
                        if _rs and _rs[0]:
                            cached_sender_sig = _rs[0]
                except Exception:
                    pass
                if _row3:
                    cached_boundaries = {"sig_start": _row3[0], "quote_start": _row3[1]}
                    if _row3[2]:
                        try:
                            from src.mail.thread_parser import THREAD_PARSER_VERSION
                            _parsed = json.loads(_row3[2])
                            if (
                                isinstance(_parsed, dict)
                                and _parsed.get("v") == THREAD_PARSER_VERSION
                                and isinstance(_parsed.get("turns"), list)
                            ):
                                cached_turns = _parsed["turns"]
                        except Exception:
                            cached_turns = None
                _c.close()
            except Exception:
                pass

            if cached_turns is None:
                try:
                    from src.mail.thread_parser import parse_thread
                    cached_turns = parse_thread(body_html, body)
                except Exception as _pe:
                    logger.debug(f"thread parse on read failed: {_pe}")
                    cached_turns = None

            return {
                "uid": uid,
                "folder": folder,
                "message_id": message_id.strip(),
                "subject": subject,
                "from_name": sender_name or sender_addr,
                "from_address": sender_addr,
                "to": to,
                "cc": cc,
                "date": parsed_date.isoformat() if parsed_date else "",
                "in_reply_to": in_reply_to.strip(),
                "references": references.strip(),
                "body": body,
                "body_html": body_html,
                "attachments": attachments,
                "attachments_deferred": not full and not attachments,
                "related_attachments": related_attachments,
                "attachment_version": EMAIL_READ_ATTACHMENT_VERSION,
                "cached_summary": cached_summary,
                "cached_ai_reply": cached_ai_reply,
                "boundaries": cached_boundaries,
                "thread_turns": cached_turns,
                "sender_signature": cached_sender_sig,
                "mark_seen_failed": mark_seen_failed,
            }
        except Exception as e:
            logger.error(f"Failed to read email {uid}: {e}")
            return {"error": _mail_error(e, folder)}

    def _mark_email_seen_sync(uid, folder, account_id, owner):
        """Mark cached email seen; report success."""
        row = _email_index_rows(owner, account_id, folder, [str(uid)]).get(str(uid))
        if row and row.get("is_read"):
            _update_list_cache_seen(account_id, folder, uid, True)
            return True
        try:
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder), readonly=False)
                status, _ = conn.uid("STORE", _uid_bytes(uid), "+FLAGS", "(\\Seen)")
                if status != "OK":
                    return False
            _email_index_update_flags(owner, account_id, folder, uid, "\\Seen", True)
            _update_list_cache_seen(account_id, folder, uid, True)
            return True
        except Exception as e:
            logger.warning(f"mark-seen after cached read failed uid={uid}: {e}")
            return False

    def _read_for_filing(uid, folder, account_id, owner):
        if account_id:
            _assert_owns_account(account_id, owner)
        fixture = _fixture_email_read(uid, folder, owner)
        if fixture is not None:
            return fixture
        return _read_email_sync(uid, folder, account_id, owner, False, False)

    @router.get("/read/{uid}")
    async def read_email_by_uid(
        uid: str,
        folder: str = Query("INBOX"),
        account_id: str | None = Query(None),
        mark_seen: bool = Query(True),
        full: bool = Query(False),
        owner: str = Depends(require_owner),
    ):
        """Read email body. Cached 30m; IMAP in thread."""
        mark_seen = True if mark_seen is True or str(mark_seen).lower() == "true" else False
        full = True if full is True or str(full).lower() == "true" else False
        fixture_result = _fixture_email_read(uid, folder, owner)
        if fixture_result is not None:
            if account_id and not fixture_result.get("error"):
                fixture_result = {**fixture_result, "account_id": account_id}
            return fixture_result
        ck = _read_cache_key(account_id, folder, uid, owner=owner) + (int(bool(full)),)
        cached = _read_cache_get(ck)
        if cached is not None:
            if cached.get("attachment_version") != EMAIL_READ_ATTACHMENT_VERSION:
                cached = None
        if cached is not None:
            # await STORE; never withhold body
            if mark_seen and not await _asyncio.to_thread(
                _mark_email_seen_sync, uid, folder, account_id, owner
            ):
                return {**cached, "mark_seen_failed": True}
            return cached
        if not full:
            persisted = _email_preview_cache_get(owner, account_id, folder, uid)
            if persisted and persisted.get("attachment_version") == EMAIL_READ_ATTACHMENT_VERSION:
                _read_cache_put(ck, persisted)
                if mark_seen and not await _asyncio.to_thread(
                    _mark_email_seen_sync, uid, folder, account_id, owner
                ):
                    return {**persisted, "mark_seen_failed": True}
                return persisted
        result = await _asyncio.to_thread(_read_email_sync, uid, folder, account_id, owner, mark_seen, full)
        if result and not result.get("error"):
            cacheable = {k: v for k, v in result.items() if k != "mark_seen_failed"}
            _read_cache_put(ck, cacheable)
            if not full:
                _email_preview_cache_put(owner, account_id, folder, uid, cacheable)
        return result

    def _schedule_recent_email_warm(emails: list, folder: str, account_id: str | None, owner: str):
        if not emails or folder == "__scheduled__":
            return
        now = _time.time()
        selected = []
        for em in emails:
            uid = str((em or {}).get("uid") or "").strip()
            if not uid:
                continue
            try:
                epoch = float((em or {}).get("date_epoch") or 0)
            except Exception:
                epoch = 0
            if epoch and now - epoch > _WARM_RECENT_SECONDS:
                continue
            try:
                size = int((em or {}).get("size") or 0)
            except Exception:
                size = 0
            if size > _WARM_MAX_BYTES:
                continue
            ck = _read_cache_key(account_id, folder, uid, owner=owner) + (0,)
            if _read_cache_get(ck) is not None or ck in _WARMING_READS:
                continue
            _WARMING_READS.add(ck)
            selected.append((uid, ck))
            if len(selected) >= _WARM_READ_LIMIT:
                break
        if not selected:
            return

        async def _warm():
            await _asyncio.sleep(0.25)
            for uid, ck in selected:
                if _read_cache_get(ck) is not None:
                    _WARMING_READS.discard(ck)
                    continue
                try:
                    result = await _asyncio.to_thread(_read_email_sync, uid, folder, account_id, owner, False, False)
                    if result and not result.get("error"):
                        _read_cache_put(ck, result)
                except Exception as e:
                    logger.debug(f"email read warm skipped uid={uid}: {e}")
                finally:
                    _WARMING_READS.discard(ck)
                    await _asyncio.sleep(0.35)

        try:
            spawn(_warm(), name="mail-read-warm")
        except RuntimeError:
            pass

    ctx._read_for_filing = _read_for_filing
    ctx._schedule_recent_email_warm = _schedule_recent_email_warm
