"""LaTeX export themes. The look lives in real class files under ``LATEX_THEMES_DIR`` (``outis-<theme>.cls`` +
the shared ``outis-base.sty`` / ``outis-load.tex``); this module is the catalogue (names, labels,
variations) and builds the ``\\documentclass`` line for a choice.

A variation is a named set of three axes: colour (neutral / accent / app), fonts (serif / sans / theme) and
density (comfortable / compact / twocolumn)."""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C

_THEMES: Dict[str, Tuple[str, str, str, str]] = {
    "classic": ("Classic", "Book serif, centred title, small-caps headings.", "serif", "sans"),
    "modern": ("Modern", "Sans headings, accent bar and numbered tiles, zebra tables.", "sans", "serif"),
    "academic": ("Academic", "Journal article: numbered sections, abstract-style lead, References.", "serif", "sans"),
    "tufte": ("Tufte", "Wide margin with notes beside the text, italic headings.", "serif", "sans"),
    "memo": ("Memo", "Colour band with the title, detail table, compact sans.", "sans", "serif"),
    "briefing": ("Briefing", "Colour band, question under the title, contents box, strong bottom line.",
                 "sans", "serif"),
}
_REPORT_BLURB = {
    "classic": "Title page, contents, numbered sections, sources and an About appendix.",
    "modern": "Banded title page, contents, numbered section tiles, sources, appendix.",
    "academic": "Article layout with contents, numbered sections, References, appendix.",
    "tufte": "Title page, contents, margin notes, sources, appendix.",
    "briefing": "Banded first page with the question, contents box, sources, appendix.",
}
KIND_THEMES: Dict[str, Tuple[str, ...]] = {
    "document": ("classic", "modern", "academic", "tufte", "memo"),
    "report": ("classic", "modern", "academic", "tufte", "briefing"),
}
_VARIATIONS: Dict[str, Tuple[str, str, str, str]] = {
    "neutral": ("Neutral", "neutral", "natural", "comfortable"),
    "accent": ("Accent", "accent", "other", "comfortable"),
    "app": ("App theme, compact", "app", "theme", "compact"),
    "print": ("Two-column print", "neutral", "natural", "twocolumn"),
}
VARIATIONS = C.LATEX_VARIATION_IDS
assert set(VARIATIONS) == set(_VARIATIONS) and set(_THEMES) == set(C.LATEX_THEME_IDS)
SHARED_FILES = ("outis-base.sty", "outis-load.tex")

# Bundled fonts (resources/latex/fonts, scripts/dev/latex_fonts.py): every job and every exported zip carries the
# files its theme x variation uses, so the sandbox, a local build and the user's own build typeset the same PDF.
# family -> (files, licence file in fonts/licenses). Keep in step with the chains in outis-base.sty.
FONT_FAMILIES: Dict[str, Tuple[Tuple[str, ...], str]] = {
    "pagella": (("texgyrepagella-regular.otf", "texgyrepagella-bold.otf", "texgyrepagella-italic.otf",
                 "texgyrepagella-bolditalic.otf"), "TeXGyre-GUST-FONT-LICENSE.txt"),
    "termes": (("texgyretermes-regular.otf", "texgyretermes-bold.otf", "texgyretermes-italic.otf",
                "texgyretermes-bolditalic.otf"), "TeXGyre-GUST-FONT-LICENSE.txt"),
    "heros": (("texgyreheros-regular.otf", "texgyreheros-bold.otf", "texgyreheros-italic.otf",
               "texgyreheros-bolditalic.otf"), "TeXGyre-GUST-FONT-LICENSE.txt"),
    "libertinus": (("LibertinusSerif-Regular.otf", "LibertinusSerif-Semibold.otf", "LibertinusSerif-Italic.otf",
                    "LibertinusSerif-SemiboldItalic.otf"), "Libertinus-OFL.txt"),
    "garamond": (("EBGaramond-Regular.otf", "EBGaramond-Bold.otf", "EBGaramond-Italic.otf",
                  "EBGaramond-BoldItalic.otf"), "EBGaramond-OFL.txt"),
    "sourcesans": (("SourceSansPro-Regular.otf", "SourceSansPro-Semibold.otf", "SourceSansPro-RegularIt.otf",
                    "SourceSansPro-SemiboldIt.otf"), "SourceSansPro-OFL.txt"),
    "worksans": (("WorkSans-Regular.ttf", "WorkSans-SemiBold.ttf"), "WorkSans-OFL-1.1.txt"),
    "figtree": (("Figtree-SemiBold.ttf", "Figtree-Bold.ttf"), "Figtree-OFL-1.1.txt"),
    "firacode": (("FiraCode-Regular.ttf", "FiraCode-SemiBold.ttf"), "FiraCode-OFL-1.1.txt"),
    "firamono": (("FiraMono-Regular.otf", "FiraMono-Bold.otf", "FiraMono-Oblique.otf", "FiraMono-BoldOblique.otf"),
                 "FiraMono-OFL.txt"),
    "libertinusmath": (("LibertinusMath-Regular.otf",), "Libertinus-OFL.txt"),
    "lmmath": (("latinmodern-math.otf",), "LatinModern-GUST-FONT-LICENSE.txt"),
}
THEME_FONTS: Dict[str, Tuple[str, str]] = {
    "classic": ("pagella", "sourcesans"), "modern": ("libertinus", "sourcesans"),
    "academic": ("libertinus", "heros"), "tufte": ("garamond", "sourcesans"),
    "memo": ("termes", "heros"), "briefing": ("pagella", "sourcesans"),
}
FONTS_DIR = "fonts"
_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


class ThemeError(ValueError):
    pass


def kind_of(research: bool) -> str:
    return "report" if research else "document"


def axes(theme: str, variation: str) -> Dict[str, str]:
    """{colour, fonts, density} of ``variation`` in ``theme``."""
    label, colour, fonts, density = _VARIATIONS[variation]
    _l, _b, natural, other = _THEMES[theme]
    font = {"natural": natural, "other": other}.get(fonts, fonts)
    return {"colour": colour, "fonts": font, "density": density}


def variation_label(theme: str, variation: str) -> str:
    label = _VARIATIONS[variation][0]
    if variation == "accent":
        label += ", " + axes(theme, variation)["fonts"]
    return label


def catalogue(kind: Optional[str] = None) -> Dict[str, Any]:
    """{kinds: {kind: [{id, label, blurb, variations: [{id, label, colour, fonts, density, thumb}]}]}}."""
    kinds = [kind] if kind in KIND_THEMES else list(C.LATEX_KINDS)
    out: Dict[str, List[Dict[str, Any]]] = {}
    for k in kinds:
        rows = []
        for t in KIND_THEMES[k]:
            label, blurb, _n, _o = _THEMES[t]
            rows.append({"id": t, "label": label, "blurb": _REPORT_BLURB.get(t, blurb) if k == "report" else blurb,
                         "variations": [{"id": v, "label": variation_label(t, v), **axes(t, v),
                                         "thumb": thumb_url(k, t, v)} for v in VARIATIONS]})
        out[k] = rows
    return {"kinds": out, "defaults": {k: default_choice(k) for k in kinds}}


def thumb_name(kind: str, theme: str, variation: str) -> str:
    return f"{kind}-{theme}-{variation}.png"


def thumb_url(kind: str, theme: str, variation: str) -> Optional[str]:
    name = thumb_name(kind, theme, variation)
    return f"{C.LATEX_THUMBS_URL}/{name}" if os.path.isfile(os.path.join(C.LATEX_THUMBS_DIR, name)) else None


def default_choice(kind: str) -> Dict[str, str]:
    """Settings default for ``kind`` (latex_<kind>_theme / _variation), checked against the catalogue."""
    theme, variation = C.LATEX_DEFAULT_THEME[kind], C.LATEX_DEFAULT_VARIATION
    try:
        from src.settings.read import setting
        theme = str(setting(f"latex_{kind}_theme") or theme)
        variation = str(setting(f"latex_{kind}_variation") or variation)
    except Exception:
        pass
    if theme not in KIND_THEMES[kind]:
        theme = C.LATEX_DEFAULT_THEME[kind]
    if variation not in _VARIATIONS:
        variation = C.LATEX_DEFAULT_VARIATION
    return {"theme": theme, "variation": variation}


def resolve(kind: str, theme: Optional[str], variation: Optional[str]) -> Tuple[str, str]:
    """(theme, variation): given values checked, blanks from the settings default."""
    if kind not in KIND_THEMES:
        raise ThemeError(f"kind is one of {', '.join(KIND_THEMES)}")
    d = default_choice(kind)
    theme = str(theme or "").strip().lower() or d["theme"]
    variation = str(variation or "").strip().lower() or d["variation"]
    if theme not in KIND_THEMES[kind]:
        raise ThemeError(f"theme for a {kind} is one of {', '.join(KIND_THEMES[kind])}")
    if variation not in _VARIATIONS:
        raise ThemeError(f"variation is one of {', '.join(VARIATIONS)}")
    return theme, variation


def hex6(value: Optional[str], default: str) -> str:
    m = _HEX.match(str(value or "").strip())
    return m.group(1).upper() if m else default


def paper_accent(hex_value: str) -> str:
    """App accent made dark enough for text on white (WCAG 4.5:1)."""
    r, g, b = (int(hex_value[i:i + 2], 16) for i in (0, 2, 4))

    def lum(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    for _ in range(40):
        ratio = 1.05 / (0.2126 * lum(r) + 0.7152 * lum(g) + 0.0722 * lum(b) + 0.05)
        if ratio >= 4.5:
            break
        r, g, b = int(r * 0.92), int(g * 0.92), int(b * 0.92)
    return f"{r:02X}{g:02X}{b:02X}"


def class_line(kind: str, theme: str, variation: str, *, accent: Optional[str] = None, ink: Optional[str] = None,
               paper: str = "a4") -> str:
    """``\\documentclass[...]{outis-<theme>}`` for the choice; app colours from ``accent`` / ``ink``."""
    a = axes(theme, variation)
    acc = paper_accent(hex6(accent, C.LATEX_APP_ACCENT))
    ink_hex = hex6(ink, C.LATEX_APP_INK)
    opts = [f"colour={a['colour']}", f"fonts={a['fonts']}", f"density={a['density']}", f"kind={kind}",
            f"accent={acc}", f"ink={ink_hex}", "paper=" + ("letterpaper" if paper == "letter" else "a4paper")]
    return "\\documentclass[" + ",".join(opts) + "]{outis-" + theme + "}"


def font_families(theme: str, variation: str) -> List[str]:
    """Families a compile of ``theme`` / ``variation`` loads (text, headings, mono, maths)."""
    serif, sans = THEME_FONTS[theme]
    fonts = axes(theme, variation)["fonts"]
    if fonts == "theme":
        return ["worksans", "figtree", "firacode", "lmmath"]
    if fonts == "serif":
        return [serif, sans, "firamono", "libertinusmath"]
    return [sans, "firamono", "lmmath"]


def font_files(theme: str, variation: str) -> Dict[str, bytes]:
    """{"fonts/<file>": bytes} incl. licence texts; files missing on disk are left out (TeX falls back)."""
    base = os.path.join(C.LATEX_THEMES_DIR, FONTS_DIR)
    out: Dict[str, bytes] = {}
    for fam in font_families(theme, variation):
        files, licence = FONT_FAMILIES[fam]
        for name in files + (os.path.join("licenses", licence),):
            path = os.path.join(base, name)
            if os.path.isfile(path):
                with open(path, "rb") as fh:
                    out[f"{FONTS_DIR}/{name.replace(os.sep, '/')}"] = fh.read()
    return out


def theme_files(theme: str) -> Dict[str, bytes]:
    """{file name: bytes} a compile of ``theme`` needs beside main.tex."""
    out = {}
    for name in (f"outis-{theme}.cls", *SHARED_FILES):
        with open(os.path.join(C.LATEX_THEMES_DIR, name), "rb") as fh:
            out[name] = fh.read()
    return out
