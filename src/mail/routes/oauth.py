"""Email routes: Google OAuth connect."""

from core.off_loop import off_loop
import os
import time
import html

from src.constants import FAVICON_LINK_HTML
import logging
from fastapi import Query, HTTPException, Depends, Request
from ..route_helpers import require_user, _assert_owns_account, make_oauth_state, verify_oauth_state

logger = logging.getLogger(__package__)


def register(router, ctx):
    """Add Google OAuth connect to `router`; closure state shared via `ctx`."""


    def _google_redirect_uri(request: Request) -> str:
        """Redirect URI from GOOGLE_OAUTH_REDIRECT_URI, Public URL / OAUTH_REDIRECT_BASE_URL, else Host."""
        from src.settings.env import public_base_url
        explicit = os.environ.get("GOOGLE_OAUTH_REDIRECT_URI")
        if explicit:
            return explicit
        base = public_base_url() or f"{request.url.scheme}://{request.headers.get('host', 'localhost:7000')}"
        return f"{base}/api/email/oauth/google/callback"

    @router.get("/oauth/google/authorize")
    async def google_oauth_authorize(account_id: str = Query(...), request: Request = None, owner: str = Depends(require_user),
                                     client: str = Query("")):
        """`client=app` returns `{"url"}` JSON; state marked for app hand-back."""
        import urllib.parse
        _assert_owns_account(account_id, owner)
        client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
        if not client_id:
            raise HTTPException(400, "GOOGLE_OAUTH_CLIENT_ID not set — add it to .env")
        redirect_uri = _google_redirect_uri(request)
        app_client = client == "app"
        state = make_oauth_state(account_id, owner, "app" if app_client else "")
        params = urllib.parse.urlencode({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "https://mail.google.com/ email",
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        })
        google_url = f"https://accounts.google.com/o/oauth2/v2/auth?{params}"
        if app_client:
            return {"url": google_url}
        from fastapi.responses import RedirectResponse as _RR
        return _RR(google_url)

    def _app_return_page(status: str):
        """Android return page -> `outis://email/oauth/<status>`; fixed codes, never provider text."""
        from fastapi.responses import HTMLResponse
        link = f"outis://email/oauth/{status}"
        ok = status == "ok"
        text = "Connected with Google." if ok else "Google sign-in did not finish."
        html = (
            "<!doctype html><html><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<meta http-equiv=\"refresh\" content=\"0;url={link}\">{FAVICON_LINK_HTML}<title>Outis</title></head>"
            "<body style=\"font-family:sans-serif;padding:24px\">"
            f"<p>{text}</p><p><a href=\"{link}\">Return to the app</a></p></body></html>"
        )
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    @router.get("/oauth/google/callback")
    @off_loop
    async def google_oauth_callback(
        code: str = Query(None),
        state: str = Query(None),
        error: str = Query(None),
        request: Request = None,
    ):
        import urllib.parse
        from fastapi.responses import RedirectResponse as _RRweb
        _pre = verify_oauth_state(state) if state else None
        _to_app = bool(_pre and _pre.get("c") == "app")

        def _RR(target: str):
            if not _to_app:
                return _RRweb(target)
            if "email_oauth_success=1" in target:
                return _app_return_page("ok")
            return _app_return_page(target.rsplit("email_oauth_error=", 1)[-1])

        if error:
            return _RR("/?section=integrations&email_oauth_error=google_error")
        if not code or not state:
            return _RR("/?section=integrations&email_oauth_error=missing_code")
        state_data = verify_oauth_state(state)
        if not state_data:
            return _RR("/?section=integrations&email_oauth_error=invalid_state")
        account_id = state_data.get("a", "")
        owner = state_data.get("o", "")
        client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
        client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
        redirect_uri = _google_redirect_uri(request)
        import httpx as _httpx
        try:
            resp = _httpx.post("https://oauth2.googleapis.com/token", data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            }, timeout=10)
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            logger.warning("Google token exchange failed")
            return _RR("/?section=integrations&email_oauth_error=token_exchange_failed")
        access_token = data.get("access_token", "")
        refresh_token = data.get("refresh_token", "")
        if not access_token or not refresh_token:
            logger.warning("Google token exchange omitted required offline credentials")
            return _RR("/?section=integrations&email_oauth_error=token_exchange_failed")
        expiry = str(int(time.time()) + data.get("expires_in", 3600))
        email_addr = ""
        display_name = ""
        try:
            ui = _httpx.get("https://www.googleapis.com/oauth2/v1/userinfo",
                            headers={"Authorization": f"Bearer {access_token}"}, timeout=10)
            if ui.is_success:
                ui_data = ui.json()
                email_addr = ui_data.get("email", "")
                display_name = ui_data.get("name", "")
        except Exception:
            pass
        from core.database import SessionLocal, EmailAccount
        from core.secret_storage import encrypt as _enc
        with SessionLocal() as db:
            row = db.query(EmailAccount).filter(EmailAccount.id == account_id).first()
            if not row:
                return _RR("/?section=integrations&email_oauth_error=account_not_found")
            # SECURITY: account belongs to initiating user
            if owner and row.owner and row.owner != owner:
                logger.warning("OAuth callback owner mismatch — rejecting token write")
                return _RR("/?section=integrations&email_oauth_error=ownership_error")

            # reconnect must match configured mailbox
            verified_email = (
                email_addr.strip().casefold()
                if isinstance(email_addr, str)
                else ""
            )
            configured_logins = {
                value.strip().casefold()
                for value in (row.imap_user or "", row.smtp_user or "")
                if value.strip()
            }
            if not verified_email or any(
                login != verified_email for login in configured_logins
            ):
                logger.warning(
                    "Google OAuth mailbox identity verification failed for account %s",
                    account_id,
                )
                return _RR("/?section=integrations&email_oauth_error=identity_verification_failed")

            row.oauth_provider = "google"
            row.oauth_access_token = _enc(access_token)
            row.oauth_refresh_token = _enc(refresh_token)
            row.oauth_token_expiry = expiry
            if not row.imap_host:
                row.imap_host = "imap.gmail.com"
                row.imap_port = 993
                row.imap_starttls = False
            if not row.smtp_host:
                row.smtp_host = "smtp.gmail.com"
                row.smtp_port = 587
            if email_addr:
                if not row.imap_user:
                    row.imap_user = email_addr
                if not row.smtp_user:
                    row.smtp_user = email_addr
                if not row.from_address:
                    row.from_address = email_addr
                if not row.name or row.name == row.id:
                    row.name = email_addr
            if display_name and not row.display_name:
                row.display_name = display_name
            db.commit()
        return _RR("/?section=integrations&email_oauth_success=1")
