"""Admin Custom CSS per theme."""
from fastapi import APIRouter, HTTPException, Request

from core.middleware import is_admin_request, require_admin
from src.ui import theme_css
from src.constants import THEME_CSS_MAX_CHARS


def setup_theme_css_routes():
    router = APIRouter(prefix="/api/themes", tags=["themes"])

    @router.get("/custom-css")
    async def get_custom_css(request: Request):
        return {"themes": theme_css.load_all(), "can_edit": is_admin_request(request),
                "max_chars": THEME_CSS_MAX_CHARS}

    @router.put("/custom-css/{name}")
    async def put_custom_css(name: str, body: dict, request: Request):
        require_admin(request)
        try:
            data = theme_css.set_css(name, (body or {}).get("css", ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        key = theme_css.validate_theme_name(name)
        return {"name": key, "css": data.get(key, "")}

    return router
