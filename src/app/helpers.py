import base64
import hashlib
import logging
import os

from fastapi import HTTPException
from fastapi.responses import HTMLResponse
from starlette.requests import Request

from core.path_confinement import is_inside

logger = logging.getLogger(__name__)

def read_if_exists(path: str) -> str:
    """File text, or "" if missing."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""

def file_to_data_url(path: str, mime: str) -> str:
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{b64}"

def abs_join(base_dir: str, rel: str) -> str:
    return os.path.abspath(os.path.join(base_dir, rel))

def serve_html_with_nonce(request: Request, file_path: str) -> HTMLResponse:
    """Serve bundled HTML page with CSP nonce. Read failure = 500."""
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            html = f.read()
    except OSError:
        logger.exception("Failed to read page %s", file_path)
        raise HTTPException(500, "Internal server error")
    nonce = getattr(request.state, "csp_nonce", "")
    try:
        from src.app import static_versions
        html = static_versions.rewrite_html(html)
    except Exception:
        logger.warning("static URLs not versioned", exc_info=True)
        html = html.replace("{{IMPORT_MAP}}", '{"imports":{}}')
    html = html.replace("{{CSP_NONCE}}", nonce)
    html = html.replace("{{USER_KEY}}", page_user_key(request))
    # Web view prefs. Last, so user text never read as marker.
    if "{{WEB_VIEW}}" in html:
        from src.ui.web_view_prefs import page_blob
        user = getattr(request.state, "current_user", None)
        html = html.replace("{{WEB_VIEW}}", page_blob(user if isinstance(user, str) else None))
    return HTMLResponse(html)


def page_user_key(request: Request) -> str:
    """Opaque per-user localStorage key. "" if signed out."""
    user = getattr(request.state, "current_user", None)
    if not user or not isinstance(user, str):
        return ""
    return hashlib.sha256(user.encode("utf-8")).hexdigest()[:16]


def inside_base_dir(base_dir: str, path: str) -> bool:
    return is_inside(base_dir, path)
