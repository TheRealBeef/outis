"""Email feature routes (`/api/email`). Helpers: src/mail/route_helpers.py; pollers: src/mail/pollers.py.

Entry: router factory, filing reader, move undo. Routes and helpers live in the parts
(`register(router, ctx)` per concern, in route order); their names are re-exported here,
and patches on this module reach them (core/split_module.py).
"""

from core.database import like_escape
from core.lru import LRU
from core.off_loop import off_loop, spawn
import asyncio
import os
import sqlite3 as _sql3
import time
import email as email_mod
import email.header
import email.utils
import smtplib
import ssl
import json
import re
import html
import io
import zipfile
from urllib.parse import parse_qs, unquote, urlparse
from html.parser import HTMLParser as _HTMLParser
import logging
import uuid
from datetime import datetime
from pathlib import Path

from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, Query, UploadFile, File, BackgroundTasks, HTTPException, Depends, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from src.constants import DATA_DIR, EMAIL_VISIBLE_TAGS
from core.path_confinement import confine

from src.models.llm_core import llm_call_async
from src.documents.upload_limits import read_upload_limited, EMAIL_COMPOSE_UPLOAD_MAX_BYTES

from ..imap_common import (
    dedupe_unsubscribe_candidates as _dedupe_unsubscribe_candidates,
    folder_name_from_list_line as _folder_name_from_list_line, folder_role_from_name as _folder_role_from_name,
    list_imap_folders as _list_imap_folders, resolve_mail_folder as _resolve_mail_folder,
    unsubscribe_candidate_dedupe_key as _unsubscribe_candidate_dedupe_key,
)
from ..route_helpers import (
    _strip_think, _extract_reply, _apply_email_style_mechanics, require_owner, require_user,
    _assert_owns_account, _account_visible_to_owner, _q, _attach_compose_uploads, _cleanup_compose_uploads,
    _load_settings, _save_settings, _get_email_config, _send_smtp_message, _smtp_security_mode,
    _IMAP_TIMEOUT_SECONDS, _open_imap_connection, _get_valid_google_token, _xoauth2_bytes, _xoauth2_raw,
    make_oauth_state, verify_oauth_state, EmailNotConfiguredError, _mail_error, _imap_connect, _imap,
    _decode_header, _record_account_check, _account_check, _forget_account_check, _detect_sent_folder,
    _detect_drafts_folder, _extract_attachment_text, _list_attachments_from_msg,
    _is_likely_signature_image_attachment, _extract_attachment_to_disk, _extract_html, _extract_text,
    _fetch_sender_thread_context, _pre_retrieve_context, _EMAIL_REPLY_SYS_PROMPT_BASE, _POOL_HOOKS,
    _friendly_email_auth_error, _email_summary_failure_log_detail, _mail_connection_test_error,
    _mail_private_blocked, _PolicySMTP, _PolicySMTP_SSL, _generate_email_summary, EMAIL_SUMMARY_ERROR_CODE,
    EMAIL_SUMMARY_ERROR_MESSAGE, SendEmailRequest, ExtractStyleRequest, ATTACHMENTS_DIR, COMPOSE_UPLOADS_DIR,
    SCHEDULED_DB, attachment_extract_dir, _email_cache_owner_clause, email_translation_body_hash,
    _imap_attachment_parts, _imap_attachment_to_disk, _public_attachment_meta,
    _imap_attachments_bytes, _imap_inline_image_to_disk, _write_attachment,
    _bs_attachment_walk, _imap_heads_structures, _imap_whole_messages, _imap_partial_messages,
    leaf_is_attachment_text, leaf_is_body_text, zip_compress_type, _imap_reader_message,
)
from ..pollers import _start_poller
from core.request_body import json_object
from core.sse import format_sse
from src.constants import (  # noqa: E402
    EMAIL_IMAP_NOOP_SKIP_SECONDS,
    EMAIL_UNREAD_INDEX_TTL_SECONDS,
    LEGACY_MAIL_HEADER_PREFIX,
    LEGACY_REMINDER_SUBJECT,
    MAIL_HEADER_PREFIX as OUTIS_MAIL_HEADER_PREFIX,
    MAIL_ORIGIN as OUTIS_MAIL_ORIGIN,
    REMINDER_SUBJECT_TAG as REMINDER_SUBJECT,
)
from core.jsonutil import loads_or
from types import SimpleNamespace  # noqa: E402

from core.split_module import install_split_facade  # noqa: E402
from . import (  # noqa: E402
    imap_ops, index, prefs, tags, events, outgoing, state, fixtures, listing, unsubscribe, search, reading,
    attachments, export, actions, compose, sending, ai, accounts, oauth,
)
from .imap_ops import (  # noqa: E402,F401
    _FETCH_FLAGS_RE, _FETCH_SEQ_RE, _copy_and_delete_email_message, _email_move_headers, _expunge_only,
    _fetch_says_seen, _group_uid_fetch_records, _imap_search_quote, _imap_uid_fetch, _imap_uid_search,
    _mail_folder_role_hint, _message_id_chain, _move_email_message, _record_email_move_run,
    _resolve_current_email_uid, _resolve_send_config, _smtp_ready, _store_email_flag, _uid_bytes,
    _uid_exists, _uid_from_fetch_meta,
)
from .index import (  # noqa: E402,F401
    EMAIL_READ_ATTACHMENT_VERSION, _account_cache_key, _email_attachment_meta_cache_get,
    _email_attachment_meta_cache_parts_many, _email_attachment_meta_cache_put, _email_imap_search_criteria,
    _email_index_delete, _email_index_list, _email_index_rows, _email_index_search,
    _email_index_update_flags, _email_index_upsert, _email_preview_cache_get, _email_preview_cache_put,
    _email_search_terms, _imap_or_many, _index_written_within, _parse_email_list_record,
)
from .prefs import (  # noqa: E402,F401
    _AUTO_REPLY_BOOL_KEYS, _AUTO_REPLY_KEYS, _AUTO_REPLY_TEXT_KEYS, _email_style_key,
    _get_auto_reply_settings_for_account, _get_email_view_inline_images,
    _get_email_writing_style_for_account, _require_admin_for_global_email_settings,
    _set_auto_reply_settings_for_account, _set_email_view_inline_images,
    _set_email_writing_style_for_account, _update_email_settings,
)
from .tags import (  # noqa: E402,F401
    _DONE_RESPONSE_TAGS, _VISIBLE_EMAIL_TAGS, _clear_done_response_tags, _email_tag_account_clause,
    _email_tag_owner_aliases, _email_tag_owner_clause, _hide_unlinked_calendar_tags,
    _sanitize_visible_email_tags,
)
from .events import _new_email_payload, _notify_new_email, _record_email_received_events  # noqa: E402,F401
from .outgoing import (  # noqa: E402,F401
    _EMAIL_ALLOWED_TAGS, _EmailHtmlSanitizer, _MD_LINK_URL_RE, _apply_outis_headers, _envelope_recipients,
    _md_links_to_html, _md_to_email_html, _normalize_addr_field, _sanitize_email_html,
)
from .state import (  # noqa: E402,F401
    _READ_CACHE, _imap_socket_quiet, _read_cache_get, _read_cache_key, _read_cache_put, cached_email_read,
)
from .unsubscribe import _email_unsubscribe_candidate_from_msg, _parse_list_unsubscribe_header  # noqa: E402,F401
from .attachments import _safe_attachment_zip_name  # noqa: E402,F401
from .actions import _select_status  # noqa: E402,F401
from .ai import _NO_EMAIL_MODEL, _NO_EMAIL_MODEL_ERROR, _UNUSABLE_REPLY_ERROR, _ai_reply_failure  # noqa: E402,F401
from .accounts import (  # noqa: E402,F401
    _GOOGLE_OAUTH_IMAP_HOST, _GOOGLE_OAUTH_SMTP_HOST, _SERVER_OWNED_OAUTH_FIELDS, _coerce_port,
    _discover_email_account_mutation_scope, _email_account_owner_scope, _google_oauth_imap_transport_allowed,
    _google_oauth_smtp_transport_allowed, _lock_and_reload_email_account, _lock_email_account_owner_mutation,
    _normalized_mail_host,
)

logger = logging.getLogger(__name__)

_FILING_READER = None


def read_email_for_filing(uid: str, folder: str, account_id: str | None, owner: str) -> dict:
    """One message for owner; {"error": ...} on failure."""
    if _FILING_READER is None:
        return {"error": "Email is not set up."}
    return _FILING_READER(str(uid), folder or "INBOX", account_id or None, owner or "")


_LIST_CACHE_DROP = None


def undo_email_move(owner: str, step: dict) -> dict:
    """Undo ``email_move``: Message-IDs still in ``from`` go to ``to``; missing = conflict."""
    account_id = str(step.get("account_id") or "") or None
    src = str(step.get("from") or "")
    dest = str(step.get("to") or "")
    mids = [str(m) for m in step.get("message_ids") or [] if str(m or "").strip()]
    if not (src and dest and mids):
        return {"undone": 0, "conflicts": 0}
    if account_id:
        _assert_owns_account(account_id, owner)
    undone = conflicts = 0
    with _imap(account_id, owner=owner) as conn:
        if conn.select(_q(src), readonly=False)[0] != "OK":
            return {"undone": 0, "conflicts": len(mids)}
        copied = []
        for mid in mids:
            try:
                st, data = _imap_uid_search(conn, f"(HEADER Message-ID {_imap_search_quote(mid)})")
                found = data[0].split() if st == "OK" and data and data[0] else []
                if not found:
                    conflicts += 1
                    continue
                uid = found[-1]
                if conn.uid("MOVE", _uid_bytes(uid), _q(dest))[0] != "OK":
                    if conn.uid("COPY", _uid_bytes(uid), _q(dest))[0] != "OK" or \
                            conn.uid("STORE", _uid_bytes(uid), "+FLAGS", "\\Deleted")[0] != "OK":
                        conflicts += 1
                        continue
                    copied.append(uid)
                undone += 1
            except Exception:
                logger.debug("email undo move failed", exc_info=True)
                conflicts += 1
        if copied:
            _expunge_only(conn, copied)
    if undone and callable(_LIST_CACHE_DROP):
        try:
            _LIST_CACHE_DROP(account_id)
        except Exception:
            pass
    return {"undone": undone, "conflicts": conflicts}


def setup_email_routes():
    _start_poller()
    router = APIRouter(prefix="/api/email", tags=["email"])
    _READ_CACHE.clear()
    ctx = SimpleNamespace()
    for part in (state, fixtures, listing, unsubscribe, search, reading, attachments, export,
                 actions, compose, sending, ai, accounts, oauth):
        part.register(router, ctx)

    global _FILING_READER
    _FILING_READER = ctx._read_for_filing
    global _LIST_CACHE_DROP
    _LIST_CACHE_DROP = ctx._invalidate_list_cache

    return router


install_split_facade(__name__, *(f"{__name__}.{part}" for part in (
    'imap_ops',
    'index',
    'prefs',
    'tags',
    'events',
    'outgoing',
    'state',
    'fixtures',
    'listing',
    'unsubscribe',
    'search',
    'reading',
    'attachments',
    'export',
    'actions',
    'compose',
    'sending',
    'ai',
    'accounts',
    'oauth',
)))
