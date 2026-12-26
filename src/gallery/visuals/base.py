"""Shared visual frame (header, body, footer). Page height set after body; layouts never guess heights."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

from src.gallery.visuals import text as T
from src.gallery.visuals.canvas import Canvas, baseline
from src.gallery.visuals.theme import SPACE, TYPE, Palette, Style, band_fill, style as _style

PAD = SPACE["xxl"]
RADIUS = 12
ACCENT_BAR = 4


@dataclass
class Ctx:
    canvas: Canvas
    p: Palette
    x0: float
    width: float
    y: float
    family: str = "mono"
    style: Optional[Style] = None
    head: Optional[Tuple[str, int]] = None

    @property
    def radius(self) -> float:
        return self.style.radius if self.style else RADIUS

    def card_edge(self):
        """(stroke colour or None, width) of card in style."""
        st = self.style
        if st is None or st.card_stroke == "border":
            return self.p.border, (st.stroke_width if st else 1)
        if st.card_stroke == "accent":
            return self.p.tint(self.p.accent, 0.7, self.p.bg), st.stroke_width
        return None, 0

    # ── text helpers ──────────────────────────────────────────────────────────

    def measure(self, s: str, size: float, weight: int = 400) -> float:
        return T.measure(s, size, weight, self.family)

    def wrap(self, s: str, width: float, size: float, weight: int = 400, max_lines: int = 0) -> List[str]:
        return T.wrap(s, width, size, weight, self.family, max_lines)

    def fit(self, s: str, width: float, max_lines: int, sizes: Sequence[float], weight: int = 400):
        return T.fit(s, width, max_lines, sizes, weight, self.family)

    def trunc(self, s: str, width: float, size: float, weight: int = 400) -> str:
        return T.truncate(T.clean(s), width, size, weight, self.family)

    # ── drawing helpers ───────────────────────────────────────────────────────

    def card(self, x, y, w, h, fill=None, border=True, r=None):
        stroke, sw = self.card_edge() if border else (None, 0)
        self.canvas.rect(x, y, w, h, fill=fill or self.p.surface, stroke=stroke, sw=sw,
                         r=self.radius if r is None else r)

    def icon_check(self, cx, cy, s, color, sw=2.2):
        self.canvas.polyline([(cx - s * 0.45, cy + s * 0.02), (cx - s * 0.12, cy + s * 0.34),
                              (cx + s * 0.48, cy - s * 0.34)], color, sw, cap="round")

    def icon_cross(self, cx, cy, s, color, sw=2.2):
        h = s * 0.36
        self.canvas.line(cx - h, cy - h, cx + h, cy + h, color, sw, cap="round")
        self.canvas.line(cx - h, cy + h, cx + h, cy - h, color, sw, cap="round")

    def icon_dash(self, cx, cy, s, color, sw=2.2):
        self.canvas.line(cx - s * 0.36, cy, cx + s * 0.36, cy, color, sw, cap="round")

    def icon_plus(self, cx, cy, s, color, sw=2.2):
        self.canvas.line(cx - s * 0.36, cy, cx + s * 0.36, cy, color, sw, cap="round")
        self.canvas.line(cx, cy - s * 0.36, cx, cy + s * 0.36, color, sw, cap="round")

    def badge_number(self, cx, cy, r, n, fill=None, size=None):
        fill = fill or self.p.accent
        self.canvas.circle(cx, cy, r, fill=fill)
        size = size or round(r * 0.95)
        self.canvas.text(cx, cy + size * 0.35, str(n), size, self.p.ink_on(fill), 600, "middle")


def new_ctx(p: Palette, width: float, family: str, style_name: str = "") -> Ctx:
    canvas = Canvas(width, 0, p.bg, family)
    return Ctx(canvas=canvas, p=p, x0=PAD, width=width - 2 * PAD, y=PAD, family=family,
               style=_style(style_name))


def header(ctx: Ctx, title: str = "", subtitle: str = "", kicker: str = "") -> None:
    """Accent rule, kicker, title, subtitle; cursor moves below."""
    c, p = ctx.canvas, ctx.p
    st = ctx.style
    bar = ACCENT_BAR if st is None else st.accent_bar
    band_at = len(c.shapes)
    if bar:
        c.rect(0, 0, c.width, bar, fill=p.accent)
        c.shapes[-1].data["role"] = "accent_bar"
    if st is not None and st.header_band and (title or subtitle or kicker):
        ctx.y = max(ctx.y, bar + SPACE["xl"])
    if kicker:
        size = TYPE["small"]
        line = ctx.trunc(kicker.upper(), ctx.width, size, 600)
        c.text(ctx.x0, baseline(ctx.y, T.line_height(size), size), line, size, p.accent, 600)
        ctx.y += T.line_height(size) + SPACE["xs"]
    if title:
        hf, hw = ctx.head or (ctx.family, 600)
        size, lines = T.fit(title, ctx.width, 2, (TYPE["h1"], 30, TYPE["h2"]), hw, hf)
        ctx.y = c.lines(ctx.x0, ctx.y, lines, size, p.text, hw, lh=T.line_height(size, 1.25), family=hf)
    if subtitle:
        if title:
            ctx.y += SPACE["xs"]
        size = TYPE["lead"]
        lines = ctx.wrap(subtitle, ctx.width, size, 400, max_lines=3)
        ctx.y = c.lines(ctx.x0, ctx.y, lines, size, p.text2, 400)
    if st is not None and st.header_band and (title or subtitle or kicker):
        from src.gallery.visuals.canvas import Shape
        ctx.y += SPACE["l"]
        band = Shape("rect", dict(x=0, y=bar, w=c.width, h=ctx.y - bar, fill=band_fill(p), stroke=None, sw=0,
                                  r=0, corners=None, dash=None))
        band.data["role"] = "accent_bar"
        c.shapes.insert(band_at, band)
    if title or subtitle or kicker:
        ctx.y += SPACE["xl"]


def footer(ctx: Ctx, note: str = "") -> None:
    """Footer note, then page height."""
    c, p = ctx.canvas, ctx.p
    if note:
        ctx.y += SPACE["l"]
        size = TYPE["caption"]
        lines = ctx.wrap(note, ctx.width, size, 400, max_lines=3)
        ctx.y = c.lines(ctx.x0, ctx.y, lines, size, p.muted, 400)
    c.height = math.ceil(ctx.y + PAD)
    for shape in c.shapes:
        if shape.data.get("role") == "accent_bar":
            shape.data["w"] = c.width


def overflow_note(shown: int, total: int, noun: str = "items") -> str:
    """Footnote for items left out (legibility limits)."""
    if total <= shown:
        return ""
    n = total - shown
    if n == 1 and noun.endswith("s"):
        noun = noun[:-1]
    return f"{n} more {noun} not shown."


def join_notes(*notes: str) -> str:
    return " ".join(n.strip() for n in notes if n and n.strip())


def compact_number(v: float, decimals: int = 1) -> str:
    """1,284 / 12.9K / 4.2M style tick and value labels."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v)
    if math.isnan(x) or math.isinf(x):
        return "-"
    a = abs(x)
    for limit, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e4, "K")):
        if a >= limit:
            s = f"{x / limit:.{decimals}f}".rstrip("0").rstrip(".")
            return s + suffix
    if a >= 1000:
        return f"{x:,.0f}"
    if x == int(x):
        return str(int(x))
    s = f"{x:.2f}".rstrip("0").rstrip(".")
    return s


def nice_ticks(lo: float, hi: float, count: int = 5) -> List[float]:
    """Round tick values covering [lo, hi] (always includes 0 when in range)."""
    if hi < lo:
        lo, hi = hi, lo
    if hi == lo:
        hi = lo + (abs(lo) or 1)
    span = hi - lo
    raw = span / max(1, count)
    mag = 10 ** math.floor(math.log10(raw))
    step = mag
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            step = m * mag
            break
    start = math.floor(lo / step) * step
    end = math.ceil(hi / step) * step
    ticks = []
    v = start
    while v <= end + step * 1e-6:
        ticks.append(round(v, 10))
        v += step
    return ticks
