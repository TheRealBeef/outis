"""Custom font discovery and serving from CUSTOM_FONTS_DIR."""
import os
import re
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from src.constants import CUSTOM_FONTS_DIR

FONT_EXTENSIONS = {".ttf", ".otf", ".woff", ".woff2"}
FONT_MEDIA_TYPES = {".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff", ".woff2": "font/woff2"}
FAMILY_SUFFIX_WORDS = ("Display", "Rounded", "Serif", "Sans", "Mono", "Code", "Text")


def _split_family_token(token):
    """Split compact family suffixes, keep brand names."""
    for suffix in FAMILY_SUFFIX_WORDS:
        if token.endswith(suffix) and len(token) > len(suffix):
            return f"{token[:-len(suffix)]} {suffix}"
    return re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', token)


def _derive_family(filename):
    '''Family name from filename: 'JetBrainsMono-Regular.woff2' -> 'JetBrains Mono'.'''
    name = os.path.splitext(filename)[0]
    name = re.sub(
        r'[-_ ]?(Thin|ExtraLight|UltraLight|Light|Regular|Medium|SemiBold|DemiBold|Bold|ExtraBold|UltraBold|Black|Heavy|Italic|Oblique|Variable|VF)+$',
        '', name, flags=re.IGNORECASE
    )
    name = re.sub(r'[-_]+', ' ', name).strip()
    name = " ".join(_split_family_token(part) for part in name.split())
    return name or filename


def _font_files():
    try:
        names = sorted(os.listdir(CUSTOM_FONTS_DIR))
    except OSError:
        return []
    return [f for f in names if os.path.splitext(f)[1].lower() in FONT_EXTENSIONS
            and os.path.isfile(os.path.join(CUSTOM_FONTS_DIR, f))]


def setup_font_routes():
    router = APIRouter(prefix="/api/fonts", tags=["fonts"])

    @router.get("/custom")
    async def list_custom_fonts():
        """Custom fonts grouped by family."""
        families = {}
        for f in _font_files():
            ext = os.path.splitext(f)[1].lower()
            families.setdefault(_derive_family(f), []).append({
                "file": f,
                "url": f"/api/fonts/custom/{quote(f)}",
                "format": ext.lstrip('.'),
            })
        return {"fonts": families}

    @router.get("/custom/{name}")
    async def get_custom_font(name: str):
        """One font file; listed names only (no paths)."""
        if name not in _font_files():
            raise HTTPException(status_code=404, detail="Font not found")
        ext = os.path.splitext(name)[1].lower()
        return FileResponse(os.path.join(CUSTOM_FONTS_DIR, name), media_type=FONT_MEDIA_TYPES[ext])

    return router
