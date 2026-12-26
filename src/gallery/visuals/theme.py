"""Visual design tokens."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple


GRID = 8
SPACE = {"xs": 4, "s": 8, "m": 16, "l": 24, "xl": 32, "xxl": 48, "huge": 64}

TYPE = {
    "caption": 13,
    "small": 14,
    "body": 16,
    "lead": 18,
    "h3": 20,
    "h2": 26,
    "h1": 34,
    "display": 56,
    "hero": 72,
}
LINE_HEIGHT = 1.4

FONT_FAMILIES = ("mono", "sans")


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    surface: str
    surface_alt: str
    border: str
    grid: str
    text: str
    text2: str
    muted: str
    accent: str
    accent2: str
    good: str
    bad: str
    warn: str
    series: Tuple[str, ...] = field(default_factory=tuple)
    on_dark: str = "#ffffff"
    on_light: str = "#111418"

    def s(self, index: int) -> str:
        """Categorical colour ``index`` (fixed order, never cycled past 8)."""
        return self.series[min(max(index, 0), len(self.series) - 1)]

    def ink_on(self, fill: str) -> str:
        """Readable text colour on filled mark."""
        return self.on_light if luminance(fill) > 0.36 else self.on_dark

    def tint(self, color: str, amount: float, base: str = "") -> str:
        """``color`` mixed into ``base`` (default surface); opaque."""
        return mix(base or self.surface, color, amount)


# slot order = CVD safety; never re-order or cycle
_SERIES_LIGHT = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948")
_SERIES_DARK = ("#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767")

DARK = Palette(
    name="dark",
    bg="#1e2228",
    surface="#282c34",
    surface_alt="#2f343e",
    border="#3e4552",
    grid="#373d48",
    text="#eef1f5",
    text2="#bfc6d1",
    muted="#98a1ae",
    accent="#9cdef2",
    accent2="#e06c75",
    good="#4cc764",
    bad="#f2727a",
    warn="#e0a43a",
    series=_SERIES_DARK,
)

LIGHT = Palette(
    name="light",
    bg="#f3f4f6",
    surface="#ffffff",
    surface_alt="#f4f5f7",
    border="#d6d9de",
    grid="#e4e6ea",
    text="#1b1f24",
    text2="#434a55",
    muted="#5f6772",
    accent="#0f6f8c",
    accent2="#b8424c",
    good="#1a7f37",
    bad="#c0262f",
    warn="#8a5a00",
    series=_SERIES_LIGHT,
)

PALETTES: Dict[str, Palette] = {"dark": DARK, "light": LIGHT}


# ── styles ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Style:
    name: str
    label: str
    desc: str
    accent_bar: int = 4
    radius: int = 12
    card_stroke: str = "border"
    stroke_width: float = 1.0
    header_band: bool = False
    colors: Dict[str, Dict[str, str]] = field(default_factory=dict)


STYLES: Dict[str, Style] = {s.name: s for s in (
    Style("classic", "Classic", "the default: accent rule on top, bordered rounded cards"),
    Style("minimal", "Minimal", "no rule, borderless soft cards, small corners",
          accent_bar=0, radius=6, card_stroke="none",
          colors={"dark": {"surface": "#252930", "surface_alt": "#2b3038"},
                  "light": {"surface": "#f8f9fa", "surface_alt": "#eef0f2", "bg": "#ffffff"}}),
    Style("outline", "Outline", "cards drawn as accent outlines on the page, square corners",
          accent_bar=2, radius=2, card_stroke="accent", stroke_width=1.5,
          colors={"dark": {"surface": "#1e2228", "surface_alt": "#252a31"},
                  "light": {"surface": "#f3f4f6", "surface_alt": "#e9ebee"}}),
    Style("bold", "Bold", "thick accent rule, title on a tinted band, large rounded cards",
          accent_bar=10, radius=18, card_stroke="none", header_band=True),
    Style("ocean", "Ocean", "deep blue page with a teal accent",
          colors={"dark": {"bg": "#16202a", "surface": "#1d2b38", "surface_alt": "#233444", "border": "#2f4457",
                           "grid": "#29394a", "accent": "#5fd4c4", "accent2": "#7aa7ff"},
                  "light": {"bg": "#eef5f8", "surface": "#ffffff", "surface_alt": "#f0f6f9", "border": "#cddde6",
                            "grid": "#dde8ee", "accent": "#0b6e66", "accent2": "#2a5fc0"}}),
    Style("ember", "Ember", "warm page with an amber accent",
          colors={"dark": {"bg": "#211c19", "surface": "#2c2521", "surface_alt": "#342c27", "border": "#4a3f38",
                           "grid": "#3c332d", "accent": "#f2b56b", "accent2": "#e8806b"},
                  "light": {"bg": "#f8f3ee", "surface": "#fffbf7", "surface_alt": "#f6efe8", "border": "#e2d5c8",
                            "grid": "#ece2d8", "accent": "#9a4d00", "accent2": "#b23a2e"}}),
)}
DEFAULT_STYLE = "classic"


def style(name: str) -> Style:
    return STYLES.get(str(name or DEFAULT_STYLE).lower(), STYLES[DEFAULT_STYLE])


def palette(name: str, style_name: str = "") -> Palette:
    """Theme palette with style overrides."""
    from dataclasses import replace
    base = PALETTES.get(str(name or "dark").lower(), DARK)
    over = style(style_name).colors.get(base.name) if style_name else None
    out = replace(base, **over) if over else base
    from src.gallery.visuals.defaults import CURRENT
    d = CURRENT.get()
    if d is not None and d.look:
        from src.gallery.visuals.saved_looks import palette_over
        out = palette_over(out, d.look)
    return out


def band_fill(p: Palette) -> str:
    """Header band colour for ``header_band`` styles."""
    return mix(p.bg, p.accent, 0.09)


# ── colour maths (sRGB) ───────────────────────────────────────────────────

def hex_rgb(color: str) -> Tuple[int, int, int]:
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def rgb_hex(rgb: Tuple[float, float, float]) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in rgb)


def mix(a: str, b: str, amount: float) -> str:
    """``amount`` of ``b`` over ``a`` (0 -> a, 1 -> b)."""
    ra, rb = hex_rgb(a), hex_rgb(b)
    t = max(0.0, min(1.0, float(amount)))
    return rgb_hex(tuple(ra[i] + (rb[i] - ra[i]) * t for i in range(3)))


def luminance(color: str) -> float:
    def ch(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = hex_rgb(color)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def text_tokens(p: Palette) -> List[Tuple[str, str]]:
    """(token name, colour) per text token, for contrast checks."""
    return [("text", p.text), ("text2", p.text2), ("muted", p.muted),
            ("accent", p.accent), ("good", p.good), ("bad", p.bad), ("warn", p.warn)]
