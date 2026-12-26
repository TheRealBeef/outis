"""Email routes: email config, accounts, connection tests."""

from core.off_loop import off_loop
import logging
from starlette.concurrency import run_in_threadpool
from fastapi import Query, HTTPException, Depends, Request
from src.constants import DATA_DIR
from ..route_helpers import (
    require_owner, require_user, _assert_owns_account, _account_visible_to_owner, _load_settings,
    _get_email_config, _smtp_security_mode, _IMAP_TIMEOUT_SECONDS, _open_imap_connection,
    _get_valid_google_token, _xoauth2_bytes, _xoauth2_raw, _record_account_check, _account_check,
    _forget_account_check, _mail_connection_test_error, _mail_private_blocked, _PolicySMTP, _PolicySMTP_SSL,
)
from .imap_ops import _resolve_send_config
from .prefs import (
    _AUTO_REPLY_KEYS, _get_auto_reply_settings_for_account, _get_email_view_inline_images,
    _require_admin_for_global_email_settings, _set_auto_reply_settings_for_account,
    _set_email_view_inline_images, _update_email_settings,
)

logger = logging.getLogger(__package__)


_GOOGLE_OAUTH_IMAP_HOST = "imap.gmail.com"
_GOOGLE_OAUTH_SMTP_HOST = "smtp.gmail.com"
_SERVER_OWNED_OAUTH_FIELDS = {
    "oauth_provider",
    "oauth_access_token",
    "oauth_refresh_token",
    "oauth_token_expiry",
}


def _normalized_mail_host(value) -> str:
    """Normalize mail hostname for exact provider comparison."""
    return str(value or "").strip().lower().rstrip(".")


def _google_oauth_imap_transport_allowed(port: int, starttls: bool) -> bool:
    return (port == 993 and not starttls) or (port == 143 and starttls)


def _google_oauth_smtp_transport_allowed(port: int, security: str) -> bool:
    return (port == 465 and security == "ssl") or (port == 587 and security == "starttls")


def _coerce_port(value, default):
    """Coerce user port to int. Returns ``(port, error)``; blank -> ``default``."""
    if value in (None, ""):
        return default, None
    try:
        return int(value), None
    except (TypeError, ValueError):
        return None, f"Invalid port {value!r}; must be a whole number"


def _lock_email_account_owner_mutation(db, *owners: str) -> None:
    from core.database import lock_email_account_owner_mutations

    lock_email_account_owner_mutations(db, *owners)


def _email_account_owner_scope(query, owner: str):
    """Restrict query to one normalized owner partition."""
    from core.database import EmailAccount
    from sqlalchemy import or_

    if owner:
        return query.filter(EmailAccount.owner == owner)
    return query.filter(or_(EmailAccount.owner == None, EmailAccount.owner == ""))  # noqa: E711


def _discover_email_account_mutation_scope(account_id: str, owner: str) -> str:
    """Initial lock key; fail closed before mutation."""
    from core.database import EmailAccount, SessionLocal

    with SessionLocal() as db:
        try:
            row = db.get(EmailAccount, account_id)
            if row is None or (owner and not _account_visible_to_owner(row, owner)):
                raise HTTPException(404, "Account not found")
            return row.owner or ""
        except HTTPException:
            raise
        except Exception as exc:
            logger.error("Account-owner mutation check failed: %s", exc)
            raise HTTPException(503, "Account check failed")


def _lock_and_reload_email_account(db, account_id: str, owner: str, scope: str):
    """Lock, reload, revalidate account; retry if owner moved."""
    from core.database import EmailAccount

    owner_scopes = {scope or ""}
    while True:
        _lock_email_account_owner_mutation(db, *owner_scopes)
        row = db.get(EmailAccount, account_id, populate_existing=True)
        if row is None or (owner and not _account_visible_to_owner(row, owner)):
            raise HTTPException(404, "Account not found")

        current_scope = row.owner or ""
        if current_scope in owner_scopes or db.get_bind().dialect.name == "sqlite":
            return row

        db.rollback()
        owner_scopes.add(current_scope)


def register(router, ctx):
    """Add email config, accounts, connection tests to `router`; closure state shared via `ctx`."""

    @router.get("/config")
    @off_loop
    async def get_email_config(
        account_id: str | None = Query(None),
        owner: str = Depends(require_user),
    ):
        """Email config, passwords masked."""
        if account_id is not None and not isinstance(account_id, str):
            account_id = None
        if account_id:
            _assert_owns_account(account_id, owner)
        cfg = _get_email_config(account_id, owner=owner)
        cfg["smtp_password"] = "***" if cfg["smtp_password"] else ""
        cfg["imap_password"] = "***" if cfg["imap_password"] else ""
        cfg.pop("oauth_access_token", None)
        cfg.pop("oauth_refresh_token", None)
        cfg.pop("oauth_token_expiry", None)
        settings = _load_settings()
        auto_reply_settings = _get_auto_reply_settings_for_account(settings, account_id)
        cfg["email_auto_summarize"] = bool(settings.get("email_auto_summarize", False))
        cfg["email_auto_reply"] = bool(auto_reply_settings.get("email_auto_reply", False))
        cfg["email_auto_tag"] = bool(settings.get("email_auto_tag", False))
        cfg["email_auto_spam"] = bool(settings.get("email_auto_spam", False))
        cfg["email_auto_calendar"] = bool(settings.get("email_auto_calendar", False))
        cfg["email_auto_reply_start"] = auto_reply_settings.get("email_auto_reply_start", "")
        cfg["email_auto_reply_end"] = auto_reply_settings.get("email_auto_reply_end", "")
        cfg["email_auto_reply_subject"] = auto_reply_settings.get("email_auto_reply_subject", "(Away) {subject}")
        cfg["email_auto_reply_message"] = auto_reply_settings.get("email_auto_reply_message", "")
        cfg["email_auto_reply_cooldown"] = auto_reply_settings.get("email_auto_reply_cooldown", "period")
        cfg["email_auto_reply_scope"] = auto_reply_settings.get("email_auto_reply_scope", "account" if account_id else "all")
        cfg["email_auto_reply_account_id"] = auto_reply_settings.get("email_auto_reply_account_id", account_id or "")
        cfg["email_auto_reply_exclude_automated"] = bool(auto_reply_settings.get("email_auto_reply_exclude_automated", True))
        cfg["email_auto_reply_pause_notifications"] = bool(auto_reply_settings.get("email_auto_reply_pause_notifications", False))
        cfg["email_view_inline_images"] = _get_email_view_inline_images(settings, account_id)
        cfg["email_translate_language"] = settings.get("email_translate_language", "English")
        cfg["email_calendar_changes"] = settings.get("email_calendar_changes", "ask")
        return cfg

    @router.put("/config")
    @off_loop
    async def update_email_config(
        data: dict,
        account_id: str | None = Query(None),
        owner: str = Depends(require_owner),
    ):
        """Update email config. Flags in settings.json; creds in default account; passwords only when non-empty."""
        if account_id:
            _assert_owns_account(account_id, owner)

        bool_keys = [
            "email_auto_summarize", "email_auto_tag", "email_auto_spam", "email_auto_calendar",
        ]
        global_keys = {k: k for k in bool_keys}
        global_keys.update({k: k for k in ("email_translate_language", "email_calendar_changes")})
        if not account_id:
            global_keys["email_view_inline_images"] = "email_view_inline_images"
            global_keys.update({k: k for k in _AUTO_REPLY_KEYS if k != "email_auto_reply_enabled_at"})
        _require_admin_for_global_email_settings(owner, data, global_keys)
        if "email_translate_language" in data:
            from src.settings.schema import validate as _validate_setting
            try:
                data["email_translate_language"] = _validate_setting(
                    "email_translate_language", str(data["email_translate_language"] or "").strip() or "English")
            except ValueError as exc:
                raise HTTPException(400, str(exc))

        if "email_calendar_changes" in data:
            from src.settings.schema import validate as _validate_setting
            try:
                data["email_calendar_changes"] = _validate_setting("email_calendar_changes", data["email_calendar_changes"])
            except ValueError as exc:
                raise HTTPException(400, str(exc))

        def _apply(settings):
            for key in bool_keys:
                if key in data:
                    settings[key] = bool(data[key])
            if "email_view_inline_images" in data:
                _set_email_view_inline_images(settings, bool(data["email_view_inline_images"]), account_id)
            for key in ("email_translate_language", "email_calendar_changes"):
                if key in data:
                    settings[key] = data[key]
            _set_auto_reply_settings_for_account(settings, data, account_id)
        settings = _update_email_settings(_apply)

        from core.database import SessionLocal, EmailAccount
        import uuid as _uuid
        with SessionLocal() as db:
            _lock_email_account_owner_mutation(db, owner)
            q = db.query(EmailAccount).filter(EmailAccount.is_default == True)  # noqa: E712
            q = _email_account_owner_scope(q, owner)
            row = q.first()
            if row is None:
                row = EmailAccount(id=_uuid.uuid4().hex, owner=owner, name="Default", is_default=True, enabled=True)
                db.add(row)
            field_map = {
                "smtp_host": "smtp_host", "smtp_port": "smtp_port", "smtp_user": "smtp_user",
                "smtp_security": "smtp_security", "imap_host": "imap_host", "imap_port": "imap_port", "imap_user": "imap_user",
                "imap_starttls": "imap_starttls", "email_from": "from_address",
            }
            for in_key, col_name in field_map.items():
                if in_key in data:
                    val = data[in_key]
                    if col_name.endswith("_port") and val in (None, ""):
                        continue
                    if col_name.endswith("_port"):
                        val = int(val)
                    setattr(row, col_name, val)
            from core.secret_storage import encrypt as _enc
            if data.get("imap_password"):
                row.imap_password = _enc(data["imap_password"])
            if data.get("smtp_password"):
                row.smtp_password = _enc(data["smtp_password"])
            clear_q = db.query(EmailAccount).filter(EmailAccount.id != row.id)
            clear_q = _email_account_owner_scope(clear_q, owner)
            clear_q.update({EmailAccount.is_default: False})
            db.commit()
        return {"success": True}


    @router.get("/urgency-state")
    @off_loop
    async def get_email_urgency_state(owner: str = Depends(require_user)):
        from pathlib import Path as _P
        import json as _json
        from src.mail.status import email_configured
        if not email_configured(owner):
            return {"total_unread": 0, "total_urgent": 0, "max_score": 0, "per_uid": {}, "configured": False}
        _slug = "".join(c if (c.isalnum() or c in "-_.@") else "_" for c in (owner or "default"))
        path = _P(DATA_DIR) / f"email_urgency_state_{_slug}.json"
        if not path.exists():
            return {"total_unread": 0, "total_urgent": 0, "max_score": 0, "per_uid": {}}
        try:
            data = _json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {"total_unread": 0, "total_urgent": 0, "max_score": 0, "per_uid": {}}
        data.pop("notified_uids", None)
        return data


    @router.get("/accounts")
    @off_loop
    async def list_email_accounts(owner: str = Depends(require_user)):
        """List accounts, creds masked."""
        from core.database import SessionLocal, EmailAccount
        from sqlalchemy import and_, or_
        with SessionLocal() as db:
            out = []
            # SECURITY: user's accounts only; plus legacy unowned rows matching mailbox
            q = db.query(EmailAccount)
            if owner:
                unowned = or_(EmailAccount.owner == None, EmailAccount.owner == "")  # noqa: E711
                same_mailbox = or_(EmailAccount.imap_user == owner, EmailAccount.from_address == owner)
                q = q.filter(or_(EmailAccount.owner == owner, and_(unowned, same_mailbox)))
            for r in q.order_by(
                EmailAccount.is_default.desc(), EmailAccount.created_at.asc()
            ).all():
                out.append({
                    "id": r.id,
                    "name": r.name,
                    "is_default": bool(r.is_default),
                    "enabled": bool(r.enabled),
                    "imap_host": r.imap_host or "",
                    "imap_port": int(r.imap_port or 993),
                    "imap_user": r.imap_user or "",
                    "imap_starttls": bool(r.imap_starttls),
                    "smtp_host": r.smtp_host or "",
                    "smtp_port": int(r.smtp_port or 465),
                    "smtp_security": _smtp_security_mode({"smtp_security": getattr(r, "smtp_security", ""), "smtp_port": r.smtp_port}),
                    "smtp_user": r.smtp_user or "",
                    "from_address": r.from_address or "",
                    "has_imap_password": bool(r.imap_password),
                    "has_smtp_password": bool(r.smtp_password),
                    "oauth_provider": r.oauth_provider or "",
                    "display_name": r.display_name or "",
                    "last_check": _account_check(r.id),
                })
            try:
                _resolve_send_config(None, owner=owner)
                can_send = True
            except Exception:
                can_send = False
            from src.mail.status import email_configured
            return {"accounts": out, "can_send": can_send, "configured": email_configured(owner)}

    @router.post("/accounts")
    @off_loop
    async def create_email_account(data: dict, owner: str = Depends(require_owner)):
        """Create email account."""
        from core.database import SessionLocal, EmailAccount
        from core.secret_storage import encrypt as _enc
        import uuid as _uuid
        name = (data.get("name") or "").strip()
        if not name:
            return {"ok": False, "error": "name required"}
        imap_port, port_err = _coerce_port(data.get("imap_port"), 993)
        if port_err:
            return {"ok": False, "error": port_err}
        smtp_port, port_err = _coerce_port(data.get("smtp_port"), 465)
        if port_err:
            return {"ok": False, "error": port_err}
        with SessionLocal() as db:
            _lock_email_account_owner_mutation(db, owner)
            row = EmailAccount(
                id=_uuid.uuid4().hex,
                name=name,
                is_default=bool(data.get("is_default", False)),
                enabled=bool(data.get("enabled", True)),
                imap_host=(data.get("imap_host") or "").strip(),
                imap_port=imap_port,
                imap_user=(data.get("imap_user") or "").strip(),
                imap_password=_enc(data.get("imap_password") or ""),
                imap_starttls=bool(data.get("imap_starttls", imap_port == 143)),
                smtp_host=(data.get("smtp_host") or "").strip(),
                smtp_port=smtp_port,
                smtp_security=_smtp_security_mode({"smtp_security": data.get("smtp_security"), "smtp_port": smtp_port}),
                smtp_user=(data.get("smtp_user") or "").strip(),
                smtp_password=_enc(data.get("smtp_password") or ""),
                from_address=(data.get("from_address") or "").strip(),
                display_name=(data.get("display_name") or "").strip(),
                # SECURITY: stamp creator for owner filtering
                owner=owner,
            )
            # one-default invariant, scoped to this user
            scope_q = _email_account_owner_scope(db.query(EmailAccount), owner)
            existing_count = scope_q.count()
            if row.is_default or existing_count == 0:
                scope_q.update({EmailAccount.is_default: False})
                row.is_default = True
            db.add(row)
            db.commit()
            return {"ok": True, "id": row.id}

    @router.put("/accounts/{account_id}")
    @off_loop
    async def update_email_account(account_id: str, data: dict, owner: str = Depends(require_user)):
        """Update account. Passwords overwrite only if non-empty."""
        _assert_owns_account(account_id, owner)
        from core.database import SessionLocal, EmailAccount
        with SessionLocal() as db:
            row = db.get(EmailAccount, account_id)
            if not row:
                return {"ok": False, "error": "Account not found"}
            for key in ("name", "imap_host", "imap_user", "smtp_host", "smtp_user", "from_address", "display_name"):
                if key in data:
                    setattr(row, key, (data[key] or "").strip())
            for key in ("imap_port", "smtp_port"):
                if data.get(key) not in (None, ""):
                    port, port_err = _coerce_port(data.get(key), None)
                    if port_err:
                        return {"ok": False, "error": port_err}
                    setattr(row, key, port)
            if "smtp_security" in data:
                row.smtp_security = _smtp_security_mode({"smtp_security": data.get("smtp_security"), "smtp_port": data.get("smtp_port") or row.smtp_port})
            for key in ("imap_starttls", "enabled"):
                if key in data:
                    setattr(row, key, bool(data[key]))
            from core.secret_storage import encrypt as _enc
            if data.get("imap_password"):
                row.imap_password = _enc(data["imap_password"])
            if data.get("smtp_password"):
                row.smtp_password = _enc(data["smtp_password"])
            db.commit()
            _forget_account_check(row.id)
            return {"ok": True, "id": row.id}

    @router.delete("/accounts/{account_id}")
    @off_loop
    async def delete_email_account(account_id: str, owner: str = Depends(require_user)):
        initial_scope = _discover_email_account_mutation_scope(account_id, owner)
        from core.database import SessionLocal, EmailAccount
        with SessionLocal() as db:
            row = _lock_and_reload_email_account(
                db, account_id, owner, initial_scope
            )
            row_scope = row.owner or ""
            was_default = bool(row.is_default)
            _forget_account_check(account_id)
            db.delete(row)
            db.flush()
            if was_default:
                promote_q = db.query(EmailAccount).filter(
                    EmailAccount.id != account_id,
                    EmailAccount.enabled == True,  # noqa: E712
                )
                promote_q = _email_account_owner_scope(promote_q, row_scope)
                promote = promote_q.order_by(
                    EmailAccount.created_at.asc(), EmailAccount.id.asc()
                ).first()
                if promote:
                    promote.is_default = True
            # delete + promotion one commit: no split-commit race
            db.commit()
        # unsent rows of this account: failed with reason, never sent from another (drops Needs you)
        from src.constants import MAIL_ACCOUNT_REMOVED_REASON
        from src.mail import pending as mail_pending
        from ..route_helpers import SCHEDULED_DB
        try:
            closed = mail_pending.fail_for_account(account_id, MAIL_ACCOUNT_REMOVED_REASON, db_path=SCHEDULED_DB)
        except Exception as e:
            logger.error("Closing unsent mail of removed account failed: %s", e)
            closed = {"scheduled": 0, "drafts": 0}
        return {"ok": True, "not_sent": closed}

    @router.get("/accounts/{account_id}/pending")
    @off_loop
    async def account_pending_counts(account_id: str, owner: str = Depends(require_user)):
        """Unsent rows removing this account would stop: {scheduled, drafts}."""
        _discover_email_account_mutation_scope(account_id, owner)
        from src.mail import pending as mail_pending
        from ..route_helpers import SCHEDULED_DB
        return mail_pending.for_account(account_id, db_path=SCHEDULED_DB)

    def _test_mail_connections(body: dict, owner: str) -> dict:
        """Blocking IMAP/SMTP test (threadpool); outbound policy for `owner`."""
        imap_result = {"ok": False}
        smtp_result = None

        imap_host = (body.get("imap_host") or "").strip()
        imap_port, imap_port_err = _coerce_port(body.get("imap_port"), 993)
        imap_user = (body.get("imap_user") or "").strip()
        imap_pass = body.get("imap_password") or ""
        imap_starttls = bool(body.get("imap_starttls"))
        oauth_provider = body.get("oauth_provider") or ""

        google_token = None
        google_token_loaded = False

        def _google_token():
            nonlocal google_token, google_token_loaded
            if not google_token_loaded:
                google_token = _get_valid_google_token(body.get("account_id"), body)
                google_token_loaded = True
            if not google_token:
                raise RuntimeError("Google OAuth token unavailable — reconnect the account")
            return google_token

        if imap_port_err:
            imap_result = {"ok": False, "error": imap_port_err}
        elif not (imap_host and imap_user and (imap_pass or oauth_provider == "google")):
            imap_result = {"ok": False, "error": "Need IMAP host, username, and password"}
        elif oauth_provider == "google" and _normalized_mail_host(imap_host) != _GOOGLE_OAUTH_IMAP_HOST:
            imap_result = {"ok": False, "error": "Google OAuth IMAP requires imap.gmail.com"}
        elif oauth_provider == "google" and not _google_oauth_imap_transport_allowed(imap_port, imap_starttls):
            imap_result = {"ok": False, "error": "Google OAuth IMAP requires TLS on port 993 or STARTTLS on port 143"}
        else:
            try:
                imap_kwargs = {
                    "starttls": imap_starttls,
                    "timeout": _IMAP_TIMEOUT_SECONDS,
                    "owner": owner,
                }
                conn = _open_imap_connection(
                    imap_host,
                    imap_port,
                    **imap_kwargs,
                )
                try:
                    if oauth_provider == "google":
                        token = _google_token()
                        conn.authenticate("XOAUTH2", lambda x: _xoauth2_bytes(imap_user, token))
                    else:
                        conn.login(imap_user, imap_pass)
                    imap_result = {"ok": True}
                finally:
                    try: conn.logout()
                    except Exception: pass
            except Exception as e:
                imap_result = {"ok": False, "error": _mail_connection_test_error("IMAP", imap_host, e)}

        smtp_host = (body.get("smtp_host") or "").strip()
        smtp_port, smtp_port_err = _coerce_port(body.get("smtp_port"), 465)
        if smtp_host and smtp_port_err:
            smtp_result = {"ok": False, "error": smtp_port_err}
        elif oauth_provider == "google" and smtp_host and _normalized_mail_host(smtp_host) != _GOOGLE_OAUTH_SMTP_HOST:
            smtp_result = {"ok": False, "error": "Google OAuth SMTP requires smtp.gmail.com"}
        elif (
            oauth_provider == "google"
            and smtp_host
            and not _google_oauth_smtp_transport_allowed(
                smtp_port,
                _smtp_security_mode({"smtp_security": body.get("smtp_security"), "smtp_port": smtp_port}),
            )
        ):
            smtp_result = {"ok": False, "error": "Google OAuth SMTP requires TLS on port 465 or STARTTLS on port 587"}
        elif smtp_host:
            smtp_security = _smtp_security_mode({"smtp_security": body.get("smtp_security"), "smtp_port": smtp_port})
            smtp_user = (body.get("smtp_user") or imap_user).strip()
            smtp_pass = body.get("smtp_password") or imap_pass
            smtp = None
            try:
                if smtp_security == "ssl":
                    smtp = _PolicySMTP_SSL(
                        smtp_host,
                        smtp_port,
                        timeout=10,
                        block_private=_mail_private_blocked(owner),
                    )
                else:
                    smtp = _PolicySMTP(smtp_host, smtp_port, timeout=10, block_private=_mail_private_blocked(owner))
                    if smtp_security == "starttls":
                        try:
                            smtp.starttls()
                        except Exception:
                            try:
                                smtp.close()
                            except Exception:
                                pass
                            smtp = None
                            raise
                if oauth_provider == "google":
                    token = _google_token()
                    smtp.ehlo()
                    smtp.auth("XOAUTH2", lambda challenge=None: _xoauth2_raw(smtp_user, token), initial_response_ok=True)
                else:
                    smtp.login(smtp_user, smtp_pass)
                smtp_result = {"ok": True}
            except Exception as e:
                smtp_result = {"ok": False, "error": _mail_connection_test_error("SMTP", smtp_host, e)}
            finally:
                if smtp is not None:
                    try:
                        smtp.quit()
                    except Exception:
                        try:
                            smtp.close()
                        except Exception:
                            pass

        return {
            "ok": imap_result["ok"] and (smtp_result is None or smtp_result["ok"]),
            "imap": imap_result,
            "smtp": smtp_result,
        }

    @router.post("/accounts/test")
    async def test_account_config(req: Request, owner: str = Depends(require_user)):
        """Test IMAP (+ optional SMTP) creds; per-protocol status. `account_id`: stored creds."""
        try:
            body = await req.json()
        except Exception:
            return {"ok": False, "imap": {"ok": False, "error": "invalid request body"}}

        acc_id = body.get("account_id")
        records_check = bool(acc_id) and not any(
            k != "account_id" and v not in (None, "") for k, v in body.items()
        )
        if acc_id:
            _assert_owns_account(acc_id, owner)
            from core.database import SessionLocal, EmailAccount
            from core.secret_storage import decrypt as _decrypt
            with SessionLocal() as db:
                row = db.get(EmailAccount, acc_id)
                if not row:
                    return {"ok": False, "imap": {"ok": False, "error": "Account not found"}}
                saved_body = {
                    "imap_host": row.imap_host or "",
                    "imap_port": row.imap_port or 993,
                    "imap_user": row.imap_user or "",
                    "imap_password": _decrypt(row.imap_password or ""),
                    "imap_starttls": bool(row.imap_starttls),
                    "smtp_host": row.smtp_host or "",
                    "smtp_port": row.smtp_port or 465,
                    "smtp_security": _smtp_security_mode({"smtp_security": getattr(row, "smtp_security", ""), "smtp_port": row.smtp_port}),
                    "smtp_user": row.smtp_user or "",
                    "smtp_password": _decrypt(row.smtp_password or ""),
                    "oauth_provider": row.oauth_provider or "",
                    "oauth_access_token": row.oauth_access_token or "",
                    "oauth_refresh_token": row.oauth_refresh_token or "",
                    "oauth_token_expiry": row.oauth_token_expiry or "",
                    "account_id": acc_id,
                }
                for key, value in body.items():
                    if key == "account_id" or key in _SERVER_OWNED_OAUTH_FIELDS:
                        continue
                    if value not in (None, ""):
                        saved_body[key] = value
                body = saved_body
        else:
            # OAuth only for saved owner-checked account, never inline
            body = {key: value for key, value in body.items() if key not in _SERVER_OWNED_OAUTH_FIELDS}

        result = await run_in_threadpool(_test_mail_connections, body, owner)
        if records_check:
            imap_part = result.get("imap") or {}
            smtp_part = result.get("smtp") or None
            if (body.get("imap_host") or "").strip():
                ok = bool(result.get("ok"))
                err = imap_part.get("error") if not imap_part.get("ok") else (smtp_part or {}).get("error")
            else:
                ok = bool(smtp_part and smtp_part.get("ok"))
                err = (smtp_part or {}).get("error") or "No IMAP or SMTP server set"
            _record_account_check(acc_id, ok, err or "")
            result["last_check"] = _account_check(acc_id)
        return result

    @router.post("/accounts/{account_id}/set-default")
    @off_loop
    async def set_default_account(account_id: str, owner: str = Depends(require_user)):
        initial_scope = _discover_email_account_mutation_scope(account_id, owner)
        from core.database import SessionLocal, EmailAccount
        with SessionLocal() as db:
            row = _lock_and_reload_email_account(
                db, account_id, owner, initial_scope
            )
            clear_q = _email_account_owner_scope(
                db.query(EmailAccount), row.owner or ""
            )
            clear_q.update({EmailAccount.is_default: False})
            row.is_default = True
            db.commit()
            return {"ok": True}
