"""Email routes: /list and /unread-state."""

import sqlite3 as _sql3
import email as email_mod
import logging
from datetime import datetime
from fastapi import Query, HTTPException, Depends
from ..imap_common import resolve_mail_folder as _resolve_mail_folder
from ..route_helpers import (
    require_owner, _q, EmailNotConfiguredError, _mail_error, _imap, _decode_header,
    _list_attachments_from_msg, _is_likely_signature_image_attachment, SCHEDULED_DB,
    _email_cache_owner_clause, _public_attachment_meta, _bs_attachment_walk, _imap_heads_structures,
    _imap_whole_messages,
)
from ..pollers import _start_poller
from src.constants import (
    EMAIL_UNREAD_INDEX_TTL_SECONDS, LEGACY_MAIL_HEADER_PREFIX, LEGACY_REMINDER_SUBJECT,
    MAIL_HEADER_PREFIX as OUTIS_MAIL_HEADER_PREFIX, REMINDER_SUBJECT_TAG as REMINDER_SUBJECT,
)
from core.jsonutil import loads_or
import asyncio as _asyncio
import time as _time
from .imap_ops import (
    _group_uid_fetch_records, _imap_search_quote, _imap_uid_fetch, _imap_uid_search, _mail_folder_role_hint,
    _message_id_chain,
)
from .index import (
    _account_cache_key, _email_index_list, _email_index_rows, _email_index_upsert, _index_written_within,
    _parse_email_list_record,
)
from .tags import (
    _email_tag_account_clause, _email_tag_owner_clause, _hide_unlinked_calendar_tags,
    _sanitize_visible_email_tags,
)
from .events import _record_email_received_events

logger = logging.getLogger(__package__)


def register(router, ctx):
    """Add /list and /unread-state to `router`; closure state shared via `ctx`."""
    _fixture_email_list = ctx._fixture_email_list
    _fixture_email_rows = ctx._fixture_email_rows
    _invalidate_imap_pool = ctx._invalidate_imap_pool
    _invalidate_list_cache = ctx._invalidate_list_cache
    _list_cache_get = ctx._list_cache_get
    _list_cache_key = ctx._list_cache_key
    _list_cache_put = ctx._list_cache_put
    _pooled_connect = ctx._pooled_connect
    _pooled_release = ctx._pooled_release

    def _schedule_recent_email_warm(*args, **kwargs):
        return ctx._schedule_recent_email_warm(*args, **kwargs)

    def _list_emails_sync(folder, limit, offset, filter_, account_id, from_addr=None, has_attachments_only=False, owner="", refresh=False, date_from="", date_to=""):
        """Sync IMAP list (to_thread). Attachment filter scans ~400 recent UIDs. SECURITY: `owner` scopes lookup."""
        conn = None
        conn_ok = False
        try:
            conn, _reused_conn = _pooled_connect(account_id, owner=owner)
            conn_ok = True
            select_status, _ = conn.select(_q(folder), readonly=True)
            if select_status != "OK":
                resolved_folder = _resolve_mail_folder(conn, folder, role=_mail_folder_role_hint(folder))
                if resolved_folder != folder:
                    retry_status, _ = conn.select(_q(resolved_folder), readonly=True)
                    if retry_status == "OK":
                        folder = resolved_folder
                        select_status = retry_status
            if select_status != "OK":
                return {"emails": [], "total": 0, "folder": folder, "error": f"Folder not found: {folder}"}

            from_clause = ""
            if from_addr:
                # escape for IMAP SEARCH
                _safe = from_addr.replace("\\", "\\\\").replace('"', '\\"')
                from_clause = f' FROM "{_safe}"'

            if filter_ == "unread":
                status, data = _imap_uid_search(conn, f"(UNSEEN{from_clause})")
            elif filter_ == "favorites":
                status, data = _imap_uid_search(conn, f"(FLAGGED{from_clause})")
            elif filter_ == "unanswered":
                status, data = _imap_uid_search(conn, f"(UNSEEN UNANSWERED{from_clause})")
            elif filter_ == "undone":
                status, data = _imap_uid_search(conn, f"(UNANSWERED{from_clause})")
            elif filter_ == "reminders":
                status, data = _imap_uid_search(
                    conn,
                    f'(OR OR HEADER {OUTIS_MAIL_HEADER_PREFIX}Kind "reminder" HEADER {LEGACY_MAIL_HEADER_PREFIX}Kind "reminder"'
                    f' OR SUBJECT "{REMINDER_SUBJECT}" SUBJECT "{LEGACY_REMINDER_SUBJECT}"{from_clause})',
                )
            elif filter_ == "pending_30d":
                from datetime import datetime as _dt, timedelta as _td
                _since = (_dt.utcnow() - _td(days=30)).strftime("%d-%b-%Y")
                status, data = _imap_uid_search(conn, f'(UNANSWERED SINCE "{_since}"{from_clause})')
            elif filter_ == "stale_30d":
                from datetime import datetime as _dt, timedelta as _td
                _before = (_dt.utcnow() - _td(days=30)).strftime("%d-%b-%Y")
                status, data = _imap_uid_search(conn, f'(UNANSWERED BEFORE "{_before}"{from_clause})')
            elif filter_ and filter_.startswith("tag:"):
                _tag_name = filter_[len("tag:"):].strip().lower()
                _tag_message_ids = []
                _tag_seq_fallback = []
                try:
                    import sqlite3 as _sql3t
                    _ct = _sql3t.connect(SCHEDULED_DB)
                    _owner_clause, _owner_params = _email_tag_owner_clause(account_id, owner)
                    _account_clause, _account_params = _email_tag_account_clause(account_id)
                    # SECURITY: owner-scope lookup (incl. mailbox aliases), else other user's UIDs leak.
                    if _tag_name == "spam":
                        rows_t = _ct.execute(
                            "SELECT message_id, uid FROM email_tags "
                            "WHERE folder=? AND spam_verdict=1 "
                            f"AND {_owner_clause} AND {_account_clause}",
                            (folder, *_owner_params, *_account_params),
                        ).fetchall()
                        for mid, uid in rows_t:
                            if uid:
                                _tag_seq_fallback.append(str(uid).strip())
                            elif mid:
                                _tag_message_ids.append(str(mid).strip())
                    else:
                        rows_t = _ct.execute(
                            "SELECT message_id, uid, tags FROM email_tags "
                            "WHERE folder=? AND tags IS NOT NULL AND tags != '' "
                            f"AND {_owner_clause} AND {_account_clause}",
                            (folder, *_owner_params, *_account_params),
                        ).fetchall()
                        _idx_flags_by_uid = {}
                        _idx_flags_by_mid = {}
                        try:
                            _uid_vals = [str(r[1]).strip() for r in rows_t if r[1]]
                            _mid_vals = [str(r[0]).strip() for r in rows_t if r[0]]
                            _idx_clauses = []
                            _idx_params = [owner or "", _account_cache_key(account_id, owner), folder]
                            if _uid_vals:
                                _idx_clauses.append("uid IN (" + ",".join("?" * len(_uid_vals)) + ")")
                                _idx_params.extend(_uid_vals)
                            if _mid_vals:
                                _idx_clauses.append("message_id IN (" + ",".join("?" * len(_mid_vals)) + ")")
                                _idx_params.extend(_mid_vals)
                            if _idx_clauses:
                                for _uid_i, _mid_i, _flags_i in _ct.execute(
                                    "SELECT uid, message_id, flags FROM email_message_index "
                                    "WHERE owner=? AND account_key=? AND folder=? AND (" + " OR ".join(_idx_clauses) + ")",
                                    _idx_params,
                                ).fetchall():
                                    if _uid_i:
                                        _idx_flags_by_uid[str(_uid_i)] = _flags_i or ""
                                    if _mid_i:
                                        _idx_flags_by_mid[str(_mid_i).strip()] = _flags_i or ""
                        except Exception as _idx_e:
                            logger.debug(f"tag filter index flag lookup skipped: {_idx_e}")
                        for r in rows_t:
                            try:
                                tg = loads_or(r[2], [])
                                flags = _idx_flags_by_mid.get(str(r[0] or "").strip()) or _idx_flags_by_uid.get(str(r[1] or "").strip()) or ""
                                row_tags = set(_sanitize_visible_email_tags(tg, is_answered="\\Answered" in flags))
                                if _tag_name in row_tags:
                                    if r[1]:
                                        _tag_seq_fallback.append(str(r[1]).strip())
                                    elif r[0]:
                                        _tag_message_ids.append(str(r[0]).strip())
                            except Exception:
                                continue
                    _ct.close()
                except Exception as _te:
                    logger.warning(f"tag filter lookup failed: {_te}")
                if not _tag_message_ids and not _tag_seq_fallback:
                    return {"emails": [], "total": 0, "folder": folder}
                def _imap_search_quote(value: str) -> str:
                    return '"' + str(value or "").replace("\\", "\\\\").replace('"', '\\"') + '"'
                _uids = set()
                for _mid in dict.fromkeys(_tag_message_ids):
                    if not _mid:
                        continue
                    st_m, data_m = _imap_uid_search(conn, f'(HEADER Message-ID {_imap_search_quote(_mid)}{from_clause})')
                    if st_m == "OK" and data_m and data_m[0]:
                        _uids.update(data_m[0].split())
                for _uid in _tag_seq_fallback:
                    if _uid:
                        _uids.add(str(_uid).encode())
                if not _uids:
                    return {"emails": [], "total": 0, "folder": folder}
                data = [b" ".join(sorted(_uids, key=lambda x: int(x) if str(x, "ascii", "ignore").isdigit() else 0))]
                status = "OK"
            elif from_clause:
                status, data = _imap_uid_search(conn, f"({from_clause.strip()})")
            else:
                status, data = _imap_uid_search(conn, "ALL")

            if status == "OK" and data and data[0] and (date_from or date_to):
                current_uids = set(data[0].split())
                for value, keyword, add_day in ((date_from, "SINCE", False), (date_to, "BEFORE", True)):
                    if not value:
                        continue
                    try:
                        parsed_date = datetime.strptime(value, "%Y-%m-%d")
                        if add_day:
                            from datetime import timedelta as _date_delta
                            parsed_date += _date_delta(days=1)
                        date_status, date_data = _imap_uid_search(
                            conn, f'{keyword} {parsed_date.strftime("%d-%b-%Y")}'
                        )
                        if date_status != "OK":
                            status, data = date_status, date_data
                            break
                        dated_uids = set(date_data[0].split()) if date_data and date_data[0] else set()
                        current_uids &= dated_uids
                    except ValueError:
                        continue
                if status == "OK":
                    data = [b" ".join(sorted(current_uids, key=lambda value: int(value)))]

            if status != "OK" or not data[0]:
                return {"emails": [], "total": 0, "folder": folder}

            uid_list = data[0].split()
            total = len(uid_list)
            uid_list = list(reversed(uid_list))
            if has_attachments_only:
                scan_window = max(400, offset + limit * 8)
                uid_list = uid_list[:scan_window]
            else:
                uid_list = uid_list[offset:offset + limit]

            _tag_by_uid = {}
            try:
                import sqlite3 as _sql3
                _c = _sql3.connect(SCHEDULED_DB)
                _uid_strs = [u.decode() for u in uid_list]
                if _uid_strs:
                    placeholders = ",".join("?" * len(_uid_strs))
                    _owner_clause, _owner_params = _email_tag_owner_clause(account_id, owner)
                    _account_clause, _account_params = _email_tag_account_clause(account_id)
                    rows = _c.execute(
                        f"SELECT uid, tags, spam_verdict FROM email_tags "
                        f"WHERE folder=? AND {_owner_clause} AND {_account_clause} AND uid IN ({placeholders})",
                        [folder, *_owner_params, *_account_params, *_uid_strs],
                    ).fetchall()
                    for r in rows:
                        try:
                            tg = loads_or(r[1], [])
                        except Exception:
                            tg = []
                        if isinstance(tg, list):
                            tg = _sanitize_visible_email_tags(tg)
                        _tag_by_uid[r[0]] = {"tags": tg, "spam": bool(r[2])}
                _c.close()
            except Exception as e:
                logger.warning(f"Tag preload failed: {e}")

            emails = []
            if uid_list:
                uid_order = [u.decode(errors="ignore") if isinstance(u, bytes) else str(u) for u in uid_list]
                cached_rows = {} if refresh else _email_index_rows(owner, account_id, folder, uid_order)
                missing_uids = [u for u in uid_order if u and u not in cached_rows]
                fetched_emails = []
                status, msg_data = "OK", []
                if missing_uids:
                    fetch_set = ",".join(missing_uids).encode()
                    try:
                        status, msg_data = _imap_uid_fetch(conn, fetch_set, "(UID FLAGS RFC822.HEADER RFC822.SIZE)")
                    except Exception as e:
                        logger.warning(f"Batch fetch failed, falling back to per-UID: {e}")
                        status, msg_data = "NO", []
                grouped = _group_uid_fetch_records(msg_data)

                if status != "OK" and not grouped:
                    return {"emails": [], "total": total, "folder": folder, "offset": offset}

                _tag_by_message_id = {}
                try:
                    header_ids = []
                    for _, raw_header in grouped:
                        if not raw_header:
                            continue
                        mid = (email_mod.message_from_bytes(raw_header).get("Message-ID", "") or "").strip()
                        if mid:
                            header_ids.append(mid)
                    if header_ids:
                        import sqlite3 as _sql3m
                        _cm = _sql3m.connect(SCHEDULED_DB)
                        _owner_clause_m, _owner_params_m = _email_tag_owner_clause(account_id, owner)
                        _account_clause_m, _account_params_m = _email_tag_account_clause(account_id)
                        _mid_ph = ",".join("?" * len(header_ids))
                        rows_m = _cm.execute(
                            f"SELECT message_id, tags, spam_verdict FROM email_tags "
                            f"WHERE folder=? AND {_owner_clause_m} AND {_account_clause_m} "
                            f"AND message_id IN ({_mid_ph})",
                            [folder, *_owner_params_m, *_account_params_m, *header_ids],
                        ).fetchall()
                        _cm.close()
                        for mid, tags_raw, spam_raw in rows_m:
                            try:
                                tags = loads_or(tags_raw, [])
                            except Exception:
                                tags = []
                            if isinstance(tags, list):
                                tags = _sanitize_visible_email_tags(tags)
                            _tag_by_message_id[(mid or "").strip()] = {
                                "tags": tags if isinstance(tags, list) else [],
                                "spam": bool(spam_raw),
                            }
                except Exception as e:
                    logger.warning(f"Message-ID tag preload failed: {e}")

                for meta_b, raw_header in grouped:
                    parsed = _parse_email_list_record(meta_b, raw_header)
                    if parsed:
                        fetched_emails.append(parsed)
                        cached_rows[parsed["uid"]] = parsed
                _email_index_upsert(owner, account_id, folder, fetched_emails)
                for uid_num in uid_order:
                    row = cached_rows.get(uid_num)
                    if not row:
                        continue
                    tag_entry = _tag_by_message_id.get((row.get("message_id") or "").strip()) or _tag_by_uid.get(uid_num, {})
                    item = dict(row)
                    item["tags"] = _sanitize_visible_email_tags(tag_entry.get("tags", []), is_answered=bool(item.get("is_answered")))
                    item["is_spam_verdict"] = tag_entry.get("spam", False)
                    emails.append(item)
                emails.sort(key=lambda x: x.get("date_epoch") or 0.0, reverse=True)

            if emails:
                try:
                    import sqlite3 as _sql3i
                    _ci = _sql3i.connect(SCHEDULED_DB)
                    _owner_clause_i, _owner_params_i = _email_tag_owner_clause(account_id, owner)
                    _account_clause_i, _account_params_i = _email_tag_account_clause(account_id)
                    uid_vals = [str(e.get("uid") or "") for e in emails if e.get("uid")]
                    mid_vals = [(e.get("message_id") or "").strip() for e in emails if e.get("message_id")]
                    clauses = []
                    params = [folder, *_owner_params_i, *_account_params_i]
                    if uid_vals:
                        clauses.append("uid IN (" + ",".join("?" * len(uid_vals)) + ")")
                        params.extend(uid_vals)
                    if mid_vals:
                        clauses.append("message_id IN (" + ",".join("?" * len(mid_vals)) + ")")
                        params.extend(mid_vals)
                    tag_by_uid = {}
                    tag_by_mid = {}
                    if clauses:
                        rows_i = _ci.execute(
                            f"SELECT uid, message_id, tags, spam_verdict FROM email_tags "
                            f"WHERE folder=? AND {_owner_clause_i} AND {_account_clause_i} AND ({' OR '.join(clauses)})",
                            params,
                        ).fetchall()
                        for uid_i, mid_i, tags_raw_i, spam_i in rows_i:
                            try:
                                tags_i = loads_or(tags_raw_i, [])
                            except Exception:
                                tags_i = []
                            if isinstance(tags_i, list):
                                tags_i = _sanitize_visible_email_tags(tags_i)
                            entry_i = {"tags": tags_i if isinstance(tags_i, list) else [], "spam": bool(spam_i)}
                            if uid_i:
                                tag_by_uid[str(uid_i)] = entry_i
                            if mid_i:
                                tag_by_mid[str(mid_i).strip()] = entry_i
                    _ci.close()
                    for e in emails:
                        tag_entry = tag_by_mid.get((e.get("message_id") or "").strip()) or tag_by_uid.get(str(e.get("uid") or ""))
                        if tag_entry:
                            e["tags"] = _sanitize_visible_email_tags(tag_entry.get("tags", []), is_answered=bool(e.get("is_answered")))
                            e["is_spam_verdict"] = tag_entry.get("spam", False)
                except Exception as e:
                    logger.debug(f"email index tag merge skipped: {e}")

                try:
                    import sqlite3 as _sql3c
                    ids = [(e.get("message_id") or "").strip() for e in emails if e.get("message_id")]
                    if ids:
                        _ccal = _sql3c.connect(SCHEDULED_DB)
                        owner_clause, owner_params = _email_cache_owner_clause(owner)
                        ph = ",".join("?" * len(ids))
                        cal_rows = _ccal.execute(
                            f"SELECT message_id, event_uids FROM email_calendar_extractions "
                            f"WHERE message_id IN ({ph}) AND {owner_clause}",
                            (*ids, *owner_params),
                        ).fetchall()
                        _ccal.close()
                        by_mid = {}
                        for mid, raw_uids in cal_rows:
                            try:
                                uids = loads_or(raw_uids, [])
                            except Exception:
                                uids = []
                            if isinstance(uids, list):
                                by_mid[(mid or "").strip()] = [str(u).strip() for u in uids if str(u).strip()]
                        for e in emails:
                            event_uids = by_mid.get((e.get("message_id") or "").strip()) or []
                            if event_uids:
                                e["calendar_event_uids"] = event_uids
                except Exception as e:
                    logger.debug(f"email calendar event link attach skipped: {e}")

                _hide_unlinked_calendar_tags(emails)
                if filter_ and filter_.startswith("tag:") and filter_ != "tag:spam":
                    _final_tag = filter_[len("tag:"):].strip().lower().replace("_", "-")
                    emails = [e for e in emails if _final_tag in (e.get("tags") or [])]
                    total = len(emails)

            if has_attachments_only:
                emails = [e for e in emails if e.get("has_attachments")]
                total = len(emails)
                emails = emails[offset:offset + limit]

            try:
                ids = [e.get("message_id", "") for e in emails if e.get("message_id")]
                if ids:
                    import sqlite3 as _sql3
                    _c = _sql3.connect(SCHEDULED_DB)
                    placeholders = ",".join("?" * len(ids))
                    owner_clause, owner_params = _email_cache_owner_clause(owner)
                    rows = _c.execute(
                        f"SELECT message_id, summary FROM email_summaries "
                        f"WHERE message_id IN ({placeholders}) AND {owner_clause}",
                        (*ids, *owner_params),
                    ).fetchall()
                    _c.close()
                    by_id = {r[0]: r[1] for r in rows}
                    for e in emails:
                        s = by_id.get(e.get("message_id", ""))
                        if s:
                            e["cached_summary"] = s
            except Exception as _summary_err:
                logger.debug(f"Bulk summary attach skipped: {_summary_err}")

            return {
                "emails": emails,
                "total": total,
                "folder": folder,
                "offset": offset,
                "sync": {
                    "source": "imap",
                    "indexed": len(cached_rows) if uid_list else 0,
                    "updated_at": datetime.utcnow().isoformat() + "Z",
                },
            }
        except EmailNotConfiguredError:
            return {"emails": [], "total": 0, "folder": folder, "offset": offset}
        except Exception as e:
            conn_ok = False
            logger.error(f"Failed to list emails: {e}")
            return {"emails": [], "total": 0, "error": _mail_error(e, folder)}
        finally:
            if conn:
                _pooled_release(account_id, conn, ok=conn_ok, owner=owner)

    def _related_thread_attachments_sync(
        folder: str,
        account_id: str | None,
        owner: str,
        current_uid: str,
        current_message_id: str,
        in_reply_to: str,
        references: str,
        limit: int = 12,
    ) -> list[dict]:
        """Visible attachments from referenced messages in folder."""
        wanted_ids = _message_id_chain(references, in_reply_to)
        current_mid = (current_message_id or "").strip()
        wanted_ids = [mid for mid in wanted_ids if mid and mid != current_mid]
        if not wanted_ids:
            return []

        related: list[dict] = []
        try:
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder), readonly=True)
                source_uids: list[str] = []
                for mid in reversed(wanted_ids[-10:]):
                    status, data = _imap_uid_search(conn, f'(HEADER Message-ID {_imap_search_quote(mid)})')
                    if status != "OK" or not data or not data[0]:
                        continue
                    for uid_b in reversed(data[0].split()[-3:]):
                        source_uid = uid_b.decode(errors="ignore")
                        if source_uid and source_uid != str(current_uid) and source_uid not in source_uids:
                            source_uids.append(source_uid)
                heads = _imap_heads_structures(conn, source_uids)
                whole = _imap_whole_messages(conn, [u for u in source_uids if u not in heads])
                for source_uid in source_uids:
                    if len(related) >= limit:
                        break
                    if source_uid in heads:
                        head, body, _size, _whole = heads[source_uid]
                        msg = email_mod.message_from_bytes(head)
                        found: list = []
                        try:
                            _bs_attachment_walk(body, "", True, found)
                        except Exception:
                            whole.update(_imap_whole_messages(conn, [source_uid]))
                        atts = _public_attachment_meta(found)
                    if source_uid not in heads or source_uid in whole:
                        msg = whole.get(source_uid)
                        if msg is None:
                            continue
                        atts = _list_attachments_from_msg(msg)
                    source_from = _decode_header(msg.get("From", ""))
                    source_subject = _decode_header(msg.get("Subject", ""))
                    source_date = msg.get("Date", "")
                    for att in atts:
                        if _is_likely_signature_image_attachment(att):
                            continue
                        enriched = dict(att)
                        enriched.update({
                            "source_uid": source_uid,
                            "source_folder": folder,
                            "source_message_id": (msg.get("Message-ID") or "").strip(),
                            "source_from": source_from,
                            "source_subject": source_subject,
                            "source_date": source_date,
                        })
                        related.append(enriched)
                        if len(related) >= limit:
                            break
        except Exception as e:
            logger.debug(f"related thread attachment lookup failed uid={current_uid}: {e}")
        return related

    @router.get("/list")
    async def list_emails(
        folder: str = Query("INBOX"),
        limit: int = Query(50),
        offset: int = Query(0),
        filter: str = Query("all"),
        from_addr: str | None = Query(None, alias="from"),
        account_id: str | None = Query(None),
        has_attachments: int = Query(0),
        date_from: str | None = Query(None),
        date_to: str | None = Query(None),
        cached_only: int = Query(0),
        cache_bust: str | None = Query(None, alias="_"),
        refresh: int = Query(0),
        owner: str = Depends(require_owner),
    ):
        """List emails. 8s cache; IMAP in worker thread."""
        started_at = _time.monotonic()
        for field_name, value in (("date_from", date_from), ("date_to", date_to)):
            if value:
                try:
                    datetime.strptime(value, "%Y-%m-%d")
                except ValueError:
                    raise HTTPException(status_code=400, detail=f"Invalid {field_name}")
        if date_from and date_to and date_from > date_to:
            raise HTTPException(status_code=400, detail="date_from must not be after date_to")
        fixture_result = _fixture_email_list(folder, limit, offset, filter, from_addr, owner, bool(has_attachments))
        if fixture_result is not None:
            return fixture_result
        manual_refresh = bool(refresh)
        if cached_only and not from_addr:
            indexed_emails, indexed_total, indexed_at = _email_index_list(
                owner, account_id, folder, filter, limit, offset, bool(has_attachments),
            )
            if indexed_total:
                _hide_unlinked_calendar_tags(indexed_emails)
                return {
                    "emails": indexed_emails,
                    "total": indexed_total,
                    "folder": folder,
                    "offset": offset,
                    "sync": {
                        "source": "index",
                        "indexed": indexed_total,
                        "updated_at": indexed_at,
                        "cached_only": True,
                    },
                }
            return {
                "emails": [],
                "total": 0,
                "folder": folder,
                "offset": offset,
                "sync": {"source": "index", "cached_only": True},
            }
        _deferred = getattr(_start_poller, '_deferred', None)
        if _deferred:
            await _deferred()
        # SECURITY: owner in cache key
        ck = _list_cache_key(account_id, folder, filter, limit, offset, from_addr or "") + (int(bool(has_attachments)), date_from or "", date_to or "", owner)
        if manual_refresh:
            _invalidate_list_cache(account_id, folder)
            _invalidate_imap_pool(account_id, owner)
        if not cache_bust and not manual_refresh:
            cached = _list_cache_get(ck)
            if cached is not None:
                _schedule_recent_email_warm(cached.get("emails") or [], folder, account_id, owner)
                cached = dict(cached)
                sync_meta = dict(cached.get("sync") or {})
                sync_meta["source"] = "memory_cache"
                cached["sync"] = sync_meta
                elapsed_ms = int((_time.monotonic() - started_at) * 1000)
                if elapsed_ms > 500:
                    logger.info(
                        "email list cache hit slow owner=%s account=%s folder=%s filter=%s limit=%s offset=%s total=%sms",
                        owner, account_id or "", folder, filter, limit, offset, elapsed_ms,
                    )
                return cached
        result = await _asyncio.to_thread(
            _list_emails_sync, folder, limit, offset, filter, account_id, from_addr,
            bool(has_attachments), owner, manual_refresh, date_from or "", date_to or "",
        )
        if result and not result.get("error"):
            if offset == 0 and not from_addr and not has_attachments and filter in ("all", "unread", "unanswered", "undone"):
                _record_email_received_events(owner, account_id, folder, result.get("emails") or [])
                _schedule_recent_email_warm(result.get("emails") or [], folder, account_id, owner)
            _list_cache_put(ck, result)
        elapsed_ms = int((_time.monotonic() - started_at) * 1000)
        if elapsed_ms > 1500:
            logger.warning(
                "Slow email list owner=%s account=%s folder=%s filter=%s limit=%s offset=%s cache_bust=%s emails=%s total=%s elapsed=%sms",
                owner, account_id or "", folder, filter, limit, offset, bool(cache_bust),
                len((result or {}).get("emails") or []), (result or {}).get("total"), elapsed_ms,
            )
        return result

    @router.get("/unread-state")
    async def unread_state(
        folder: str = Query("INBOX"),
        account_id: str | None = Query(None),
        owner: str = Depends(require_owner),
    ):
        """Cheap unread summary. Fresh index, else one UID SEARCH UNSEEN; IMAP down: stale, marked."""
        fixture_result = _fixture_email_list(folder, 1, 0, "unread", None, owner)
        if fixture_result is not None:
            return {
                "unread_count": int(fixture_result.get("total") or 0),
                "max_uid": max([int(e.get("uid") or 0) for e in _fixture_email_rows(owner)] or [0]),
                "folder": folder,
                "sync": {"source": "local"},
            }
        from src.mail.status import email_configured
        if not email_configured(owner):
            return {"unread_count": 0, "max_uid": 0, "folder": folder,
                    "sync": {"source": "none"}, "configured": False}
        index_state = None
        try:
            account_key = _account_cache_key(account_id, owner)
            conn = _sql3.connect(SCHEDULED_DB)
            try:
                row = conn.execute(
                    """
                    SELECT COUNT(*),
                           MAX(CASE WHEN uid GLOB '[0-9]*' THEN CAST(uid AS INTEGER) ELSE 0 END),
                           MAX(updated_at)
                    FROM email_message_index
                    WHERE owner=? AND account_key=? AND folder=?
                      AND (flags IS NULL OR instr(flags, '\\Seen') = 0)
                    """,
                    (owner or "", account_key, folder),
                ).fetchone()
                total_row = conn.execute(
                    "SELECT COUNT(*), MAX(updated_at) FROM email_message_index WHERE owner=? AND account_key=? AND folder=?",
                    (owner or "", account_key, folder),
                ).fetchone()
            finally:
                conn.close()
            indexed_total = int((total_row or [0])[0] or 0)
            updated_at = (total_row or [None, None])[1]
            if indexed_total:
                index_state = {
                    "unread_count": int((row or [0])[0] or 0),
                    "max_uid": int((row or [0, 0])[1] or 0),
                    "folder": folder,
                    "sync": {"source": "index", "indexed": indexed_total, "updated_at": updated_at},
                }
                if _index_written_within(updated_at, EMAIL_UNREAD_INDEX_TTL_SECONDS):
                    return index_state
        except Exception:
            logger.debug("unread-state index lookup skipped", exc_info=True)

        try:
            unread_uids = await _asyncio.to_thread(_unseen_uids_sync, folder, account_id, owner)
        except Exception as e:
            logger.debug("unread-state IMAP search failed: %s", e)
            if index_state:
                index_state["sync"]["source"] = "index_stale"
                return index_state
            return {"unread_count": 0, "max_uid": 0, "folder": folder,
                    "sync": {"source": "imap_error"}, "error": _mail_error(e)}
        return {
            "unread_count": len(unread_uids),
            "max_uid": max(unread_uids or [0]),
            "folder": folder,
            "sync": {"source": "imap_search"},
        }

    def _unseen_uids_sync(folder: str, account_id: str | None, owner: str) -> list[int]:
        """Unseen UIDs in `folder` (read-only SELECT, one SEARCH)."""
        with _imap(account_id, owner=owner) as conn:
            st, _ = conn.select(_q(folder), readonly=True)
            if st != "OK":
                raise RuntimeError(f"Folder not found: {folder}")
            st, data = _imap_uid_search(conn, "UNSEEN")
            if st != "OK":
                raise RuntimeError("UID SEARCH UNSEEN failed")
        out: list[int] = []
        for raw in ((data or [b""])[0] or b"").split():
            try:
                out.append(int(raw))
            except (TypeError, ValueError):
                continue
        return out

    ctx._related_thread_attachments_sync = _related_thread_attachments_sync
