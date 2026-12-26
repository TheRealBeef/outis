"""Email routes: send, draft, schedule, staged agent drafts, contact lookup."""

from core.off_loop import off_loop
import asyncio
import email as email_mod
import email.header
import email.utils
import json
import re
import logging
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from fastapi import Query, BackgroundTasks, HTTPException, Depends, Request
from ..route_helpers import (
    require_owner, _assert_owns_account, _q, _attach_compose_uploads, _cleanup_compose_uploads,
    _get_email_config, _send_smtp_message, _mail_error, _imap, _decode_header, _detect_sent_folder,
    _detect_drafts_folder, _mail_connection_test_error, SendEmailRequest, SCHEDULED_DB,
)
from .imap_ops import _expunge_only, _resolve_send_config, _store_email_flag
from .index import _email_index_update_flags
from .tags import _clear_done_response_tags
from .outgoing import _normalize_addr_field, _sanitize_email_html, build_outgoing_message

logger = logging.getLogger(__package__)


def register(router, ctx):
    """Add send, draft, schedule, staged agent drafts, contact lookup to `router`; closure state shared via `ctx`."""
    _invalidate_list_cache = ctx._invalidate_list_cache

    @router.post("/schedule")
    @off_loop
    async def schedule_email(req: dict, owner: str = Depends(require_owner)):
        """Schedule send at ISO8601 UTC time."""
        import sqlite3
        import uuid as _uuid
        try:
            send_at = req.get("send_at")
            if not send_at:
                return {"success": False, "error": "send_at required (ISO8601 UTC)"}
            # body account_id: dep can't see it
            _acct = req.get("account_id")
            if _acct:
                _assert_owns_account(_acct, owner)
            from datetime import datetime as _dt, timezone as _tz
            try:
                parsed_at = _dt.fromisoformat(send_at.replace("Z", "+00:00"))
            except ValueError:
                return {"success": False, "error": "send_at must be ISO8601"}
            now_utc = _dt.now(_tz.utc) if parsed_at.tzinfo else _dt.utcnow()
            if parsed_at < now_utc:
                return {"success": False, "error": "send_at must be in the future"}
            if parsed_at.tzinfo:
                parsed_at = parsed_at.astimezone(_tz.utc).replace(tzinfo=None)
            send_at = parsed_at.isoformat()

            sid = _uuid.uuid4().hex[:16]
            conn = sqlite3.connect(SCHEDULED_DB)
            conn.execute("""
                INSERT INTO scheduled_emails
                (id, to_addr, cc, bcc, subject, body, in_reply_to, references_hdr, attachments, send_at, created_at, status, account_id, outis_kind, owner)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
            """, (
                sid,
                req.get("to", ""),
                req.get("cc") or None,
                req.get("bcc") or None,
                req.get("subject") or "",
                req.get("body") or "",
                req.get("in_reply_to") or None,
                req.get("references") or None,
                json.dumps(req.get("attachments") or []),
                send_at,
                datetime.utcnow().isoformat(),
                req.get("account_id") or None,
                req.get("outis_kind") or "scheduled",
                owner or "",
            ))
            conn.commit()
            conn.close()
            logger.info(f"Scheduled email {sid} for {send_at}")
            return {"success": True, "id": sid, "send_at": send_at}
        except Exception as e:
            logger.error(f"Failed to schedule email: {e}")
            return {"success": False, "error": _mail_error(e)}

    @router.get("/scheduled")
    @off_loop
    async def list_scheduled(owner: str = Depends(require_owner)):
        """List pending scheduled emails."""
        import sqlite3
        try:
            conn = sqlite3.connect(SCHEDULED_DB)
            rows = conn.execute("""
                SELECT id, to_addr, cc, subject, send_at, created_at, status, error
                FROM scheduled_emails
                WHERE status IN ('pending', 'failed') AND owner = ?
                ORDER BY send_at ASC
            """, (owner or "",)).fetchall()
            conn.close()
            return {"scheduled": [
                {
                    "id": r[0], "to": r[1], "cc": r[2], "subject": r[3],
                    "send_at": r[4], "created_at": r[5], "status": r[6], "error": r[7],
                } for r in rows
            ]}
        except Exception as e:
            logger.error(f"list_scheduled failed: {e}")
            return {"scheduled": [], "error": _mail_error(e)}

    @router.delete("/scheduled/{sid}")
    @off_loop
    async def cancel_scheduled(sid: str, owner: str = Depends(require_owner)):
        """Cancel scheduled email."""
        import sqlite3
        try:
            conn = sqlite3.connect(SCHEDULED_DB)
            conn.execute(
                "DELETE FROM scheduled_emails WHERE id = ? AND status = 'pending' AND owner = ?",
                (sid, owner or ""),
            )
            conn.commit()
            conn.close()
            return {"success": True}
        except Exception as e:
            logger.error(f"cancel_scheduled {sid!r} failed: {e}")
            return {"success": False, "error": _mail_error(e)}

    @router.get("/pending")
    async def list_pending_agent_drafts(owner: str = Depends(require_owner)):
        from src.mail import pending as mail_pending
        try:
            return {"pending": mail_pending.waiting(owner, db_path=SCHEDULED_DB)}
        except Exception as e:
            logger.error(f"list_pending_agent_drafts failed: {e}")
            return {"pending": [], "error": _mail_error(e)}

    @router.post("/pending/{sid}/approve")
    @off_loop
    async def approve_agent_draft(sid: str, request: Request, owner: str = Depends(require_owner)):
        """Approve agent draft: status -> pending, backdated send_at."""
        from src.tools.runtime.authority import require_user_approval_request
        from core.deps import is_delegated_credential
        require_user_approval_request(request)
        if is_delegated_credential(request):
            raise HTTPException(403, "API tokens cannot approve a staged email.")
        import sqlite3
        try:
            conn = sqlite3.connect(SCHEDULED_DB)
            from src.mail.pending import cutoff_iso
            hit = conn.execute(
                "SELECT account_id FROM scheduled_emails WHERE id = ? AND status = 'agent_draft' AND owner = ?",
                (sid, owner or ""),
            ).fetchone()
            if hit and hit[0] and not _get_email_config(hit[0], owner=owner).get("account_id"):
                # named account gone / off: fail the draft visibly, never send from another
                from src.constants import MAIL_ACCOUNT_MISSING_REASON
                conn.execute("UPDATE scheduled_emails SET status = 'failed', error = ? WHERE id = ? AND owner = ?",
                             (MAIL_ACCOUNT_MISSING_REASON, sid, owner or ""))
                conn.commit()
                conn.close()
                return {"success": False, "error": MAIL_ACCOUNT_MISSING_REASON}
            cur = conn.execute(
                """UPDATE scheduled_emails
                   SET status = 'pending', send_at = ?
                   WHERE id = ? AND status = 'agent_draft' AND owner = ? AND created_at >= ?""",
                (datetime.utcnow().isoformat(), sid, owner or "", cutoff_iso()),
            )
            conn.commit()
            affected = cur.rowcount
            conn.close()
        except Exception as e:
            logger.error(f"approve_agent_draft {sid!r} failed: {e}")
            return {"success": False, "error": _mail_error(e)}
        if not affected:
            from core.exceptions import StaleDecision
            raise StaleDecision(ref=f"email_sends:{sid}")
        return {"success": True}

    @router.delete("/pending/{sid}")
    @off_loop
    async def cancel_agent_draft(sid: str, owner: str = Depends(require_owner)):
        """Discard agent draft."""
        import sqlite3
        try:
            conn = sqlite3.connect(SCHEDULED_DB)
            cur = conn.execute(
                """UPDATE scheduled_emails SET status = 'cancelled'
                   WHERE id = ? AND status = 'agent_draft' AND owner = ?""",
                (sid, owner or ""),
            )
            conn.commit()
            affected = cur.rowcount
            conn.close()
        except Exception as e:
            logger.error(f"cancel_agent_draft {sid!r} failed: {e}")
            return {"success": False, "error": _mail_error(e)}
        if not affected:
            from core.exceptions import StaleDecision
            raise StaleDecision(ref=f"email_sends:{sid}")
        return {"success": True}

    @router.post("/pending/{sid}/restore")
    @off_loop
    async def restore_agent_draft(sid: str, request: Request, owner: str = Depends(require_owner)):
        """Undo Discard; draft awaits OK again. User click only."""
        from src.tools.runtime.authority import require_user_approval_request
        from core.deps import is_delegated_credential
        require_user_approval_request(request)
        if is_delegated_credential(request):
            raise HTTPException(403, "API tokens cannot restore a discarded email.")
        import sqlite3
        from src.mail.pending import cutoff_iso
        try:
            conn = sqlite3.connect(SCHEDULED_DB)
            cur = conn.execute(
                """UPDATE scheduled_emails SET status = 'agent_draft'
                   WHERE id = ? AND status = 'cancelled' AND outis_kind LIKE 'agent_%'
                     AND owner = ? AND created_at >= ?""",
                (sid, owner or "", cutoff_iso()),
            )
            conn.commit()
            affected = cur.rowcount
            conn.close()
            if not affected:
                return {"success": False, "error": "Draft not found, expired or already handled"}
            return {"success": True}
        except Exception as e:
            logger.error(f"restore_agent_draft {sid!r} failed: {e}")
            return {"success": False, "error": _mail_error(e)}

    @router.get("/resolve-contact")
    @off_loop
    async def resolve_contact(name: str = Query(..., description="Name to search for"), owner: str = Depends(require_owner)):
        """Search Sent for contact by name; returns addresses."""
        try:
            with _imap(owner=owner) as conn:
                matches = {}
                for folder in ["Sent", "INBOX", "Drafts"]:
                    try:
                        st, _ = conn.select(_q(folder), readonly=True)
                        if st != "OK":
                            continue
                        st, data = conn.search(None, "ALL")
                        if st != "OK" or not data[0]:
                            continue
                        uids = data[0].split()[-200:]
                        for uid in reversed(uids):
                            try:
                                st2, msg_data = conn.fetch(uid, "(BODY.PEEK[HEADER.FIELDS (FROM TO CC)])")
                                if st2 != "OK":
                                    continue
                                raw = msg_data[0][1] if msg_data[0] and len(msg_data[0]) > 1 else b""
                                hdr = email_mod.message_from_bytes(raw)
                                for field in ["From", "To", "Cc"]:
                                    val = _decode_header(hdr.get(field, ""))
                                    if not val:
                                        continue
                                    for part in val.split(","):
                                        part = part.strip()
                                        if name.lower() in part.lower():
                                            addr_match = re.search(r'<([^>]+)>', part)
                                            addr = addr_match.group(1) if addr_match else part
                                            addr = addr.strip().lower()
                                            if addr and "@" in addr:
                                                display = part.split("<")[0].strip().strip('"') or addr
                                                if addr not in matches:
                                                    matches[addr] = display
                            except Exception:
                                continue
                    except Exception:
                        continue
                    if len(matches) >= 10:
                        break
                results = [{"email": addr, "name": display} for addr, display in matches.items()]
                return {"contacts": results[:10], "query": name}
        except Exception as e:
            logger.error(f"resolve_contact {name!r} failed: {e}")
            return {"contacts": [], "error": _mail_error(e)}

    @router.post("/send")
    async def send_email(req: SendEmailRequest, background_tasks: BackgroundTasks, owner: str = Depends(require_owner)):
        """Queue SMTP send; returns immediately. req.account_id or default."""
        # body account_id: dep can't see it
        if req.account_id:
            _assert_owns_account(req.account_id, owner)

        try:
            cfg = _resolve_send_config(req.account_id, owner=owner)
        except Exception as e:
            logger.warning(f"No SMTP-capable account resolved: {e}")
            return {
                "success": False,
                "error_code": "no_send_account",
                "error": (
                    f"{e}. Add an SMTP server in Settings > Integrations." if req.account_id and str(e)
                    else "No mail account can send yet. Add an SMTP server in Settings > Integrations."
                ),
            }

        logger.info(
            "Sending email account=%s from=%s via=%s to=%s: subject=%r, attachments=%s",
            cfg.get("account_id") or req.account_id or "default",
            cfg.get("from_address") or cfg.get("smtp_user") or "",
            cfg.get("smtp_host") or "",
            req.to,
            req.subject,
            req.attachments,
        )
        req.to = _normalize_addr_field(req.to or "")
        req.cc = _normalize_addr_field(req.cc or "")
        req.bcc = _normalize_addr_field(req.bcc or "")
        outer, recipients = build_outgoing_message(
            cfg, to=req.to, cc=req.cc, bcc=req.bcc, subject=req.subject, body=req.body,
            body_html=req.body_html, in_reply_to=req.in_reply_to, references=req.references,
            attachments=req.attachments, outis_kind=req.outis_kind,
        )

        outer_bytes = outer.as_bytes()
        outer_str = outer.as_string()
        _from = cfg["from_address"]
        _smtp_host = cfg["smtp_host"]
        _smtp_port = cfg["smtp_port"]
        _smtp_security = cfg.get("smtp_security")
        _smtp_user = cfg["smtp_user"]
        _smtp_pw = cfg["smtp_password"]
        _recipients = list(recipients)
        _to_label = req.to
        _subject = req.subject
        _atts = list(req.attachments or [])
        _message_id = outer["Message-ID"]

        _account_id = cfg.get("account_id") or req.account_id
        _in_reply_to = (req.in_reply_to or "").strip()
        _source_uid = (req.source_uid or "").strip()
        _source_folder = (req.source_folder or "INBOX").strip() or "INBOX"
        _draft_uid = (req.draft_uid or "").strip()
        _draft_folder = (req.draft_folder or "").strip()
        _oauth_provider = cfg.get("oauth_provider") or ""
        _oauth_access_token = cfg.get("oauth_access_token") or ""
        _oauth_refresh_token = cfg.get("oauth_refresh_token") or ""
        _oauth_token_expiry = cfg.get("oauth_token_expiry") or ""

        def _deliver():
            try:
                _send_smtp_message(
                    {
                        "smtp_host": _smtp_host,
                        "smtp_port": _smtp_port,
                        "smtp_security": _smtp_security,
                        "smtp_user": _smtp_user,
                        "smtp_password": _smtp_pw,
                        "account_id": _account_id,
                        "oauth_provider": _oauth_provider,
                        "oauth_access_token": _oauth_access_token,
                        "oauth_refresh_token": _oauth_refresh_token,
                        "oauth_token_expiry": _oauth_token_expiry,
                    },
                    _from,
                    _recipients,
                    outer_str,
                )
                logger.info(
                    "Email sent account=%s from=%s via=%s to=%s: %s",
                    _account_id or "default",
                    _from,
                    _smtp_host,
                    _to_label,
                    _subject,
                )
                delivery_result = {
                    "success": True,
                    "account_id": cfg.get("account_id") or _account_id,
                    "sent_folder": None,
                    "sent_uid": None,
                    "message_id": _message_id,
                }
                try:
                    with _imap(_account_id, owner=owner) as imap:
                        sent_folder = _detect_sent_folder(imap)
                        sent_uid = None
                        sent_append_ok = False
                        append_st, append_data = imap.append(sent_folder, "\\Seen", None, outer_bytes)
                        sent_append_ok = append_st == "OK"
                        if append_st == "OK" and append_data:
                            m = re.search(rb"APPENDUID\s+\d+\s+(\d+)", append_data[0] or b"")
                            if m:
                                sent_uid = m.group(1).decode("ascii", errors="ignore")
                        if not sent_uid:
                            try:
                                st_sel, _ = imap.select(_q(sent_folder), readonly=True)
                                if st_sel == "OK":
                                    mid = (_message_id or "").strip().lstrip("<").rstrip(">").replace('"', '\\"')
                                    st_uid, uid_data = imap.uid("SEARCH", None, f'HEADER Message-ID "{mid}"')
                                    if st_uid == "OK" and uid_data and uid_data[0]:
                                        sent_uid = uid_data[0].split()[-1].decode("ascii", errors="ignore")
                            except Exception:
                                pass
                        if _source_uid:
                            try:
                                st, _sel = imap.select(_q(_source_folder), readonly=False)
                                if st == "OK" and _store_email_flag(imap, _source_uid, "\\Answered", add=True):
                                    _email_index_update_flags(owner, _account_id, _source_folder, _source_uid, "\\Answered", True)
                                    _clear_done_response_tags(owner, _account_id, _source_folder, _source_uid)
                                    _invalidate_list_cache(_account_id, _source_folder)
                                    logger.info(f"Marked source UID {_source_uid} as \\Answered in {_source_folder}")
                                else:
                                    logger.warning(f"Failed to mark source UID {_source_uid} as answered in {_source_folder}")
                            except Exception as e:
                                logger.warning(f"Failed to mark exact source UID as answered: {e}")
                        if _in_reply_to:
                            try:
                                mid = _in_reply_to.strip().lstrip("<").rstrip(">").replace('"', '\\"')
                                folder_candidates = (
                                    "INBOX",
                                    sent_folder,
                                    "Sent",
                                    "[Gmail]/Sent Mail",
                                    "Archive",
                                    "All Mail",
                                    "[Gmail]/All Mail",
                                )
                                for folder_name in dict.fromkeys(folder_candidates):
                                    try:
                                        st, _sel = imap.select(_q(folder_name), readonly=False)
                                        if st != "OK":
                                            continue
                                        st2, sd = imap.search(None, f'HEADER Message-ID "{mid}"')
                                        if st2 == "OK" and sd and sd[0]:
                                            for u in sd[0].split():
                                                imap.store(u, "+FLAGS", "\\Answered")
                                            logger.info(f"Marked source {mid[:60]!r} as \\Answered in {folder_name}")
                                            break
                                    except Exception:
                                        continue
                            except Exception as e:
                                logger.warning(f"Failed to auto-mark source as answered: {e}")
                        if _draft_uid and _draft_folder and sent_append_ok:
                            try:
                                st_draft, _ = imap.select(_q(_draft_folder), readonly=False)
                                if st_draft == "OK" and _store_email_flag(imap, _draft_uid, "\\Deleted", add=True):
                                    _expunge_only(imap, [_draft_uid])
                                    logger.info(f"Removed sent draft UID {_draft_uid} from {_draft_folder}")
                                else:
                                    logger.warning(f"Failed to remove sent draft UID {_draft_uid} from {_draft_folder}")
                            except Exception as e:
                                logger.warning(f"Failed to remove sent draft UID {_draft_uid}: {e}")
                        delivery_result = {
                            "success": True,
                            "account_id": cfg.get("account_id") or _account_id,
                            "sent_folder": sent_folder,
                            "sent_uid": sent_uid,
                            "message_id": _message_id,
                        }
                except Exception as e:
                    logger.warning(f"Failed to append to Sent: {e}")
                _cleanup_compose_uploads(_atts)
                return delivery_result
            except Exception as e:
                logger.error(f"Failed to send email to {_to_label}: {e}")
                return {
                    "success": False,
                    "error_code": "send_failed",
                    "error": f"Could not send: {_mail_connection_test_error('SMTP', _smtp_host, e)}",
                }

        if req.wait_for_delivery:
            result = await asyncio.to_thread(_deliver)
            if result.get("success"):
                return {"success": True, "queued": False, "message": f"Email sent to {req.to}", **result}
            return result

        background_tasks.add_task(_deliver)
        return {
            "success": True,
            "queued": True,
            "account_id": cfg.get("account_id") or req.account_id,
            "message": f"Email queued for {req.to}",
        }

    @router.post("/draft")
    async def save_draft(req: SendEmailRequest, owner: str = Depends(require_owner)):
        """Save draft to IMAP Drafts; append via to_thread."""
        if req.account_id:
            _assert_owns_account(req.account_id, owner)
        cfg = _get_email_config(req.account_id, owner=owner)

        _draft_html = _sanitize_email_html(req.body_html) if req.body_html else None
        _draft_has_attachments = bool(req.attachments)
        if _draft_html:
            body_container = MIMEMultipart("alternative")
            body_container.attach(MIMEText(req.body, "plain", "utf-8"))
            body_container.attach(MIMEText(_draft_html, "html", "utf-8"))
        else:
            body_container = MIMEText(req.body, "plain", "utf-8")
        msg = MIMEMultipart("mixed") if _draft_has_attachments else body_container
        if _draft_has_attachments:
            msg.attach(body_container)
            _attach_compose_uploads(msg, req.attachments)
        msg["From"] = email.utils.formataddr((cfg.get("display_name") or "", cfg["from_address"]))
        msg["To"] = req.to
        if req.cc:
            msg["Cc"] = req.cc
        if req.bcc:
            msg["Bcc"] = req.bcc
        msg["Subject"] = req.subject
        msg["Date"] = datetime.utcnow().strftime("%a, %d %b %Y %H:%M:%S +0000")

        if req.in_reply_to:
            msg["In-Reply-To"] = req.in_reply_to
        if req.references:
            msg["References"] = req.references

        _draft_acct = req.account_id

        def _do_append():
            try:
                with _imap(_draft_acct, owner=owner) as imap:
                    drafts_folder = _detect_drafts_folder(imap)
                    append_st, append_data = imap.append(drafts_folder, "\\Draft", None, msg.as_bytes())
                    if append_st != "OK":
                        return (f"IMAP APPEND failed: {append_st}", None, None)
                    draft_uid = None
                    if append_data:
                        m = re.search(rb"APPENDUID\s+\d+\s+(\d+)", append_data[0] or b"")
                        if m:
                            draft_uid = m.group(1).decode("ascii", errors="ignore")
                    old_uid = (req.draft_uid or "").strip()
                    old_folder = (req.draft_folder or "").strip()
                    if old_uid and old_folder and old_uid != (draft_uid or ""):
                        try:
                            st_old, _ = imap.select(_q(old_folder), readonly=False)
                            if st_old == "OK" and _store_email_flag(imap, old_uid, "\\Deleted", add=True):
                                _expunge_only(imap, [old_uid])
                            else:
                                logger.warning(f"Failed to replace previous draft UID {old_uid} in {old_folder}")
                        except Exception as e:
                            logger.warning(f"Failed to replace previous draft UID {old_uid}: {e}")
                return (None, drafts_folder, draft_uid)
            except Exception as e:
                return (str(e), None, None)

        err, draft_folder, draft_uid = await asyncio.to_thread(_do_append)
        if err:
            logger.error(f"Failed to save draft: {err}")
            return {"success": False, "error": err}
        logger.info(f"Draft saved: {req.subject}")
        return {"success": True, "message": "Draft saved", "draft_folder": draft_folder, "draft_uid": draft_uid}
