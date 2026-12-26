"""Visual defaults (font, light / dark, fps, format) from the Visuals settings and the user's app theme.

Public: ``resolve(owner) -> Defaults``; ``font_family(value, owner) -> family id``; ``heading_of(family)``;
``with_defaults(fields, owner)`` adds them to render fields as ``_defaults`` (never stored in a spec);
``current()`` inside a render; ``text_font(size, heading=, font=, owner=)`` -> Pillow font for overlays.
Per-call ``font`` / ``theme`` / ``fps`` / ``format`` always win; the settings fill the gaps; setting "theme" font and
"app" theme follow the user's saved app theme (prefs ``theme``: ``font`` + ``colors.bg`` / preset name).
"""
from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from src.gallery.visuals import text as T


@dataclass
class Defaults:
    font: str = "worksans"
    heading: Tuple[str, int] = ("figtree", 800)
    app_font: str = "worksans"
    theme: str = "dark"
    fps: float = 15
    fmt: str = "webp"
    notes: Dict[str, str] = field(default_factory=dict)
    look: Optional[Dict[str, Any]] = None
    quality: str = "final"

    def as_fields(self) -> Dict[str, Any]:
        return {"font": self.font, "heading_font": self.heading[0], "heading_weight": self.heading[1],
                "theme": self.theme, "fps": self.fps, "format": self.fmt}


def _setting(key: str):
    from src.settings.read import setting
    try:
        return setting(key)
    except Exception:
        from src.settings.store import DEFAULT_SETTINGS
        return DEFAULT_SETTINGS.get(key)


def theme_record(owner: Optional[str]) -> Dict[str, Any]:
    """The user's saved app theme ({name, colors, font, ...}) or {}."""
    try:
        from src.data.owner_data import prefs_user
        from src.settings.routes.prefs import _load_for_user
        rec = (_load_for_user(prefs_user(owner or "")) or {}).get("theme")
    except Exception:
        return {}
    return rec if isinstance(rec, dict) else {}


def _norm(value: Any) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return T.FAMILY_ALIASES.get(key, key)


def app_font(owner: Optional[str]) -> str:
    """Visuals family of the user's app theme font (custom / unknown faces -> the app default)."""
    from src.constants import VISUAL_APP_DEFAULT_FONT, VISUAL_APP_FONT_FAMILY
    face = _norm(theme_record(owner).get("font") or VISUAL_APP_DEFAULT_FONT)
    return VISUAL_APP_FONT_FAMILY.get(face, VISUAL_APP_FONT_FAMILY[VISUAL_APP_DEFAULT_FONT])


def app_mode(owner: Optional[str]) -> str:
    """'light' or 'dark' from the saved app theme (background luminance, else preset name)."""
    from src.constants import VISUAL_LIGHT_THEME_PRESETS
    from src.gallery.visuals.theme import luminance
    rec = theme_record(owner)
    bg = (rec.get("colors") or {}).get("bg") if isinstance(rec.get("colors"), dict) else None
    if isinstance(bg, str) and re.fullmatch(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})", bg.strip()):
        return "light" if luminance(bg.strip()) > 0.4 else "dark"
    return "light" if str(rec.get("name") or "") in VISUAL_LIGHT_THEME_PRESETS else "dark"


def font_family(value: Any, owner: Optional[str] = None) -> Optional[str]:
    """Family id for a font value: "theme" -> the app theme's; aliases; None when unknown or empty."""
    key = _norm(value)
    if not key:
        return None
    if key in ("theme", "app", "default"):
        return app_font(owner)
    return key if key in T.CSS_FAMILY else None


def heading_of(family: str) -> Tuple[str, int]:
    """(family, weight) for headings in ``family`` (Work Sans -> Figtree 800, like the app)."""
    return T.heading(family)


def resolve(owner: Optional[str] = None, look: Optional[Dict[str, Any]] = None) -> Defaults:
    """Settings + app theme for ``owner``; ``look`` (a saved look) sets font / heading face and colours."""
    from src.constants import VISUAL_DEFAULT_FORMAT, VISUAL_FORMATS, VISUAL_SCENE_DEFAULT_FPS, VISUAL_SCENE_MAX_FPS
    out = Defaults()
    out.app_font = app_font(owner)
    want = _setting("image_visual_font") or "theme"
    out.font = out.app_font if _norm(want) in ("theme", "app", "default") else (font_family(want) or out.app_font)
    out.notes["font"] = f"setting {want}"
    out.heading = heading_of(out.font)
    mode = str(_setting("image_visual_theme") or "app").strip().lower()
    out.theme = app_mode(owner) if mode not in ("dark", "light") else mode
    out.notes["theme"] = f"setting {mode}"
    try:
        fps = float(_setting("image_visual_fps") or VISUAL_SCENE_DEFAULT_FPS)
    except (TypeError, ValueError):
        fps = VISUAL_SCENE_DEFAULT_FPS
    out.fps = max(1.0, min(float(VISUAL_SCENE_MAX_FPS), fps))
    from src.constants import VISUAL_FORMAT_CHOICES
    fmt = str(_setting("image_visual_format") or VISUAL_DEFAULT_FORMAT).strip().lower()
    out.fmt = fmt if fmt in VISUAL_FORMATS or fmt in VISUAL_FORMAT_CHOICES else VISUAL_DEFAULT_FORMAT
    if look:
        _apply_look(out, look)
    return out


def _apply_look(out: Defaults, look: Dict[str, Any]) -> None:
    out.look = look
    name = look.get("name") or "look"
    if look.get("font"):
        out.font = out.app_font if look["font"] == "theme" else look["font"]
        out.notes["font"] = f"look {name}"
    out.heading = heading_of(out.font)
    if look.get("heading_font"):
        fam = out.app_font if look["heading_font"] == "theme" else look["heading_font"]
        out.heading = (fam, int(look.get("heading_weight") or heading_of(fam)[1]))
    elif look.get("heading_weight"):
        out.heading = (out.heading[0], int(look["heading_weight"]))


def heading_override(d: Optional[Defaults]):
    """{body family: (heading family, weight)} for ``text.HEADING_OVER`` while ``d``'s look renders."""
    if d is None or not d.look or not (d.look.get("heading_font") or d.look.get("heading_weight")):
        return None
    return {d.font: d.heading}


CURRENT: ContextVar[Optional[Defaults]] = ContextVar("visual_defaults", default=None)


def current() -> Defaults:
    """Defaults of the render in progress (``visuals.render``), else the settings with no user."""
    return CURRENT.get() or resolve(None)


def of_fields(fields: Any) -> Defaults:
    """``fields["_defaults"]`` (from ``with_defaults``), else ``current()``."""
    d = fields.get("_defaults") if isinstance(fields, dict) else None
    return d if isinstance(d, Defaults) else current()


def resolved_of(d: Defaults) -> Dict[str, Any]:
    """The defaults a render used, stored with its spec (``_resolved``) so exports, thumbnails and video clips
    re-render it the same after the Visuals settings change."""
    return {"font": d.font, "heading": list(d.heading), "app_font": d.app_font, "theme": d.theme, "fps": d.fps}


def pin(d: Defaults, stored: Dict[str, Any]) -> None:
    """Put a stored render's ``resolved_of`` values back on ``d`` (unknown / bad values left as resolved now)."""
    if stored.get("font") in T.CSS_FAMILY:
        d.font = stored["font"]
    if stored.get("app_font") in T.CSS_FAMILY:
        d.app_font = stored["app_font"]
    head = stored.get("heading")
    if isinstance(head, (list, tuple)) and len(head) == 2 and head[0] in T.CSS_FAMILY:
        d.heading = (head[0], int(head[1]))
    if stored.get("theme") in ("dark", "light"):
        d.theme = stored["theme"]
    if isinstance(stored.get("fps"), (int, float)) and stored["fps"] > 0:
        d.fps = float(stored["fps"])
    d.notes["pinned"] = "stored render"


def with_defaults(fields: Dict[str, Any], owner: Optional[str] = None,
                  look: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Render fields plus ``_defaults`` for ``owner`` (callers store the fields without it)."""
    return {**(fields or {}), "_defaults": resolve(owner, look)}


def text_font(size: float, *, heading: bool = False, font: Any = None, owner: Optional[str] = None,
              weight: Optional[int] = None, defaults: Optional[Defaults] = None):
    """Pillow font for overlay / title text (video text clips): ``font`` (per clip) else the Visuals font;
    ``heading`` = that face's heading cut (Work Sans -> Figtree 800)."""
    d = defaults or resolve(owner)
    family = (d.app_font if _norm(font) in ("theme", "app") else font_family(font)) or d.font
    if heading:
        family, w = heading_of(family)
        weight = weight or w
    return T.font(family, int(weight or 400), size)
