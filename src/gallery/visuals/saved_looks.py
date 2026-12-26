"""The user's saved looks (brand styles) as data, applied to any visual.

A saved look (``validate`` -> clean, stored by ``src/gallery/visual_library.py``):

    name, description
    parts        the look's own mix: a block look composition (``looks.resolve_look`` shape: base preset or null,
                 seed, colour, palette, type, treatment, layout, background, image, graphics, motion, camera,
                 enter, exit, finish, strap, timing, guard). Presets are only starting points.
    font, heading_font, heading_weight    Visuals families for every visual (blocks map faces onto them)
    logo, logo_shape                      Gallery id / wiki path, auto | circle (blocks)

Applied from ``visual_sources.prepare``: every visual gets ``defaults.Defaults.look`` -> font / heading face
(``text.heading`` override) and the composition's resolved palette as theme colours (``theme.palette`` ->
``palette_over``); blocks also get ``block_fields`` (the composition as their ``look`` + the logo).
Pure: no storage, no settings.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple
from src.gallery.visuals.words import snake as _snake

LOGO_SHAPES = ("auto", "circle")
_HEX = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
_NAME = re.compile(r"[^\w .,'()&+-]+", re.UNICODE)
OFF_WORDS = ("none", "off", "plain", "builtin", "built_in")
KEYS = ("name", "description", "parts", "font", "heading_font", "heading_weight", "logo", "logo_shape")
_CHART_KEYS = ("bg", "bg2", "text", "muted", "accent", "accent2")


def _L():
    from src.gallery.visuals import looks as L
    return L


def presets() -> Tuple[str, ...]:
    return tuple(getattr(_L(), "PRESETS", {}))


def is_builtin(name: Any) -> bool:
    """A built-in preset name or alias."""
    key = _snake(name)
    return key in presets() or key in getattr(_L(), "ALIASES", {})


def is_off(name: Any) -> bool:
    return _snake(name) in OFF_WORDS


def _bool(v: Any) -> Optional[bool]:
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "yes", "on", "1"):
        return True
    if s in ("false", "no", "off", "0"):
        return False
    raise ValueError("true or false")


def clean_name(raw: Any) -> str:
    """Display name: trimmed, no path / markup characters, at most VISUAL_SAVED_NAME_MAX."""
    from src.constants import VISUAL_SAVED_NAME_MAX
    name = _NAME.sub(" ", str(raw or "")).strip(" .")
    return re.sub(r"\s+", " ", name)[:VISUAL_SAVED_NAME_MAX].strip()


def key_of(name: Any) -> str:
    """Lookup key (case and spacing free)."""
    return re.sub(r"[\s_-]+", " ", str(name or "").strip().casefold())


def defaults() -> Dict[str, Any]:
    return {"name": "", "description": "", "parts": {}, "font": "", "heading_font": "", "heading_weight": None,
            "logo": "", "logo_shape": "auto"}


def schema() -> Dict[str, Any]:
    """Editor data: the part catalogue, fonts, defaults."""
    from src.gallery.visuals import text as T
    from src.gallery.visuals import look_parts as LP
    return {"fonts": [{"id": k, "label": T.FAMILY_LABELS.get(k, k)} for k in T.CSS_FAMILY],
            "logo_shapes": list(LOGO_SHAPES), "defaults": defaults(), "catalogue": LP.catalogue(),
            "presets": list(presets())}


_KEY_ALIASES = {"composition": "parts", "look": "parts", "mix": "parts", "heading": "heading_font",
                "body_font": "font"}


def validate(raw: Any, *, need_name: bool = True) -> Tuple[Dict[str, Any], List[str]]:
    """(clean look, errors "key: fix"). Unknown keys are errors naming the valid ones; parts are checked by the
    block look resolver. A bare composition (no ``parts`` key, slot keys at the top) is read as the parts."""
    from src.gallery.visuals import defaults as DF
    from src.gallery.visuals import look_parts as LP
    out = defaults()
    errors: List[str] = []
    if not isinstance(raw, dict):
        return out, ['look: an object like {"name": "Brand", "parts": {"base": "minimal", ...}}']
    slots = set(LP.slot_names()) | {"base", "seed", "palette", "checks"}
    loose = {k: v for k, v in raw.items() if _snake(k) in slots}
    for k, v in raw.items():
        key = _KEY_ALIASES.get(_snake(k), _snake(k))
        if _snake(k) in slots:
            continue
        try:
            if key == "name":
                out["name"] = clean_name(v)
            elif key == "description":
                out["description"] = str(v or "").strip()[:300]
            elif key == "parts":
                if v in (None, ""):
                    v = {}
                if isinstance(v, str):
                    v = {"base": v}
                if not isinstance(v, dict):
                    raise ValueError("the look's mix: {base: preset|null, slot: part, ...}")
                out["parts"] = copy.deepcopy(v)
            elif key in ("font", "heading_font"):
                if v in (None, ""):
                    out[key] = ""
                else:
                    fam = DF.font_family(v)
                    if fam is None:
                        from src.gallery.visuals import text as T
                        raise ValueError("one of theme, " + ", ".join(T.CSS_FAMILY))
                    out[key] = "theme" if _snake(v) in ("theme", "app", "default") else fam
            elif key == "heading_weight":
                if v in (None, ""):
                    out[key] = None
                else:
                    n = int(float(v))
                    if not 100 <= n <= 900:
                        raise ValueError("100-900")
                    out[key] = n
            elif key == "logo":
                out["logo"] = str(v or "").strip()[:400]
            elif key == "logo_shape":
                s = _snake(v) or "auto"
                if s not in LOGO_SHAPES:
                    raise ValueError(" or ".join(LOGO_SHAPES))
                out[key] = s
            elif key in ("version", "default", "updated", "id"):
                continue
            else:
                errors.append(_unknown_key(k, raw))
        except (ValueError, TypeError) as exc:
            errors.append(f"{k}: {exc}")
    if loose:
        out["parts"] = {**loose, **out["parts"]}
    if out["parts"]:
        errors += LP.check(out["parts"])
    if need_name and not out["name"]:
        errors.append("name: required (letters, digits, spaces)")
    return out, errors


def _unknown_key(k: Any, raw: Dict[str, Any]) -> str:
    """A key that is neither a look key nor a slot. In a bare mix (no ``name`` /
    ``parts``: an inline look) it is a misspelt slot, so the slots are named; else the look's own keys."""
    from src.gallery.visuals.looks import SLOTS
    from src.gallery.visuals.words import close
    slots = [s for s in SLOTS if s not in ("base", "label")]
    if not any(_KEY_ALIASES.get(_snake(x), _snake(x)) in ("parts", "name") for x in raw):
        return (f"{k}: unknown slot; slots: {', '.join(slots)}{close(_snake(k), slots)} "
                f"(look keys: {', '.join(KEYS)})")
    near = close(_snake(k), KEYS) or close(_snake(k), slots).replace("did you mean", "did you mean the slot")
    return f"{k}: unknown key; use {', '.join(KEYS)} (the mix goes in parts){near}"


def resolver_dict(look: Dict[str, Any]) -> Dict[str, Any]:
    """The block ``look`` value: the composition (preset ``minimal`` when the mix names no base and no slots)."""
    parts = copy.deepcopy(look.get("parts") or {})
    if not parts:
        parts = {"base": "minimal"}
    return parts


def block_fields(fields: Dict[str, Any], look: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Block recipe fields with the look's mix as ``look`` and its logo when the call has none.
    Returns (fields, keys added) so the stored spec can leave the added ones out."""
    out = dict(fields)
    added: List[str] = []
    low = {_snake(k): k for k in out}
    out[low.get("look", "look")] = resolver_dict(look)
    for key, aliases in (("logo", ("image", "picture")), ("logo_shape", ())):
        value = look.get(key)
        if value in (None, "", "auto") or any(a in low for a in (key, *aliases)):
            continue
        out[key] = value
        added.append(key)
    return out, added


def colours(look: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """The mix's resolved palette as hex (what charts, cards and scenes take from the look)."""
    if not look or not look.get("parts"):
        return {}
    try:
        _name, resolved = _L().resolve_look(copy.deepcopy(look["parts"]), [])
    except Exception:  # a mix the resolver can't read restyles nothing
        return {}
    pal = dict(_L().palette_for(resolved.get("colour") or {"kind": "theme"}, int(resolved.get("seed") or 0)))
    pal.update(resolved.get("palette") or {})
    out = {}
    for k in _CHART_KEYS:
        v = pal.get(k)
        if isinstance(v, str) and _HEX.fullmatch(v.strip()):
            out[k] = v.strip().lower()
    for k in ("surface", "text2", "good", "bad", "warn"):
        v = getattr(pal, k, None)
        if isinstance(v, str) and k not in out:
            out[k] = v.lower()
    return out


def palette_over(pal, look: Optional[Dict[str, Any]]):
    """Theme ``Palette`` with the look's colours (unset ones kept; borders / grid mixed to match)."""
    cols = (look or {}).get("_colours")
    if cols is None:
        cols = colours(look)
        if look is not None:
            look["_colours"] = cols
    if not cols:
        return pal
    from dataclasses import replace
    from src.gallery.visuals.theme import mix
    bg = cols.get("bg", pal.bg)
    text = cols.get("text", pal.text)
    over: Dict[str, str] = {}
    if "bg" in cols:
        over["bg"] = bg
    if "bg2" in cols or "bg" in cols:
        over["surface"] = cols.get("bg2") or mix(bg, text, 0.05)
        over["surface_alt"] = mix(over["surface"], text, 0.05)
    if "text" in cols:
        over["text"] = text
    if "muted" in cols:
        over["text2"] = cols["muted"]
        over["muted"] = mix(cols["muted"], bg, 0.15)
    elif "text" in cols or "bg" in cols:
        over["text2"] = mix(text, bg, 0.25)
        over["muted"] = mix(text, bg, 0.4)
    if "bg" in cols or "text" in cols:
        over["border"] = mix(bg, text, 0.2)
        over["grid"] = mix(bg, text, 0.11)
    for k in ("accent", "accent2"):
        if k in cols:
            over[k] = cols[k]
    return replace(pal, **over)


def describe() -> str:
    """Model-facing reference (visual-tool template=help about=looks)."""
    ref = getattr(_L(), "describe_looks", lambda: "")()
    return (
        "Saved looks (the user's own styles) and saved templates, per user, kept as wiki pages with history.\n"
        "Use a look: look=\"<saved name>\" on any make_graphic / draw_custom / animate_puppets call (blocks, recipes, templates, scenes, cutouts): its "
        "colours + fonts restyle the visual; blocks also take its whole mix and logo. The user's default look "
        "(if set) applies when a call names none; look=\"none\" skips it. The presets are only starting points. "
        "Tweak one for a call: look={base: \"<saved name>\", finish: [{kind: grain}]} (slots given replace its own).\n"
        "Save a look: save_look={name*, description, parts: <the mix below>, font, heading_font, "
        "heading_weight, logo (Gallery id / wiki path), logo_shape auto|circle}; default=true makes it the "
        "default; same name = new version.\n" + ref + "\n"
        "Saved templates: make a visual with save_template={name*, slots: [\"title\", \"subtitle\", "
        "{\"name\": \"photo\", \"path\": \"elements.2.src\"}]} (slot = a field path; no slots = its text and "
        "pictures), or action=save_template image_id=<Gallery id> name=... slots=[...]. Use: saved=\"<name>\" "
        "fields={slot: value} (unset slots keep the saved values; theme, look, format, wiki_page still apply).\n"
        "Other actions: list_looks, list_templates, show_look / show_template name=, set_default_look name=, "
        "delete_look / delete_template name= (to the Trash), restore_look / restore_template name=.\n"
        "A look name that is not saved is a note (rendered without it), not an error. Step by step (calls by level): "
        "about=guide_looks.")


_THEME_KEYS = {"bg": "bg", "bg2": "surface", "text": "text", "muted": "text2", "accent": "accent",
               "accent2": "accent2", "surface": "surface", "text2": "text2"}


def swatches(parts: Any, theme: str = "dark") -> Dict[str, str]:
    """Hex colour of each palette key for a mix (theme-based keys from the ``theme`` palette): the colour swatches
    the editors show next to token names."""
    from src.gallery.visuals.theme import PALETTES, DARK
    pal = PALETTES.get(str(theme or "dark").lower(), DARK)
    try:
        _n, resolved = _L().resolve_look(copy.deepcopy(parts) if isinstance(parts, dict) else {"base": "minimal"}, [])
        got = dict(resolved.get("palette") or {})
    except Exception:
        got = {}
    keys = list(getattr(_L(), "PALETTE_KEYS", ())) or list(_THEME_KEYS)
    out: Dict[str, str] = {}
    for k in keys:
        v = got.get(k)
        if isinstance(v, str) and not _HEX.fullmatch(v.strip()):
            v = getattr(pal, _THEME_KEYS.get(v.strip(), v.strip()), None)
        if not isinstance(v, str):
            v = getattr(pal, _THEME_KEYS.get(k, ""), None) or out.get("accent" if k.startswith("plate") else "text")
        if isinstance(v, str) and _HEX.fullmatch(v.strip()):
            out[k] = v.strip().lower()
    for k in ("surface", "text2", "good", "bad", "warn"):
        v = getattr(pal, k, None)
        if isinstance(v, str) and k not in out:
            out[k] = v.lower()
    return out
