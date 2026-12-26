"""Card method renderers, one function per (method, variant).

``render_<method>(ctx, d)`` (schema render path) picks the variant (``cards.variant_of``) and draws the body
below ``base.header`` from ``ctx.y``; returns a footnote for anything left out. Structure only: every colour comes
from the palette (style / look), spacing scales with ``density``. Parts are tagged for ``animate``.
"""
from __future__ import annotations

import functools
import math
import re
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from src.constants import VISUAL_CARD_DENSITY, VISUAL_CARD_METHODS
from src.gallery.visuals import text as T
from src.gallery.visuals.animate import part, register, tag
from src.gallery.visuals.base import Ctx, compact_number, overflow_note
from src.gallery.visuals.canvas import Shape, baseline
from src.gallery.visuals.cards import _num, variant_of
from src.gallery.visuals.theme import SPACE, TYPE

_REG: Dict[Tuple[str, str], Callable[[Ctx, Dict], str]] = {}


def _v(method: str, variant: str):
    def deco(fn):
        _REG[(method, variant)] = fn
        return fn
    return deco


_BEAT: ContextVar = ContextVar("card_beat", default=None)
BEAT_METHODS = ("figure", "quote", "callout", "definition", "cover")
_OWN_PARTS = {("definition", "glossary")}


@contextmanager
def beat(ctx: Ctx) -> Iterator[None]:
    """Shapes drawn inside = the next part (``item:b<n>``) while a single-item card draws; nested beats join the
    outer one; a no-op otherwise."""
    st = _BEAT.get()
    if st is None or st["depth"] or st["canvas"] is not ctx.canvas:
        yield
        return
    n = st["n"]
    st["n"] += 1
    st["depth"] += 1
    try:
        with part(ctx.canvas, "item", f"b{n}", step=n):
            yield
    finally:
        st["depth"] -= 1


def _beat(fn):
    @functools.wraps(fn)
    def wrapped(ctx, *a, **kw):
        with beat(ctx):
            return fn(ctx, *a, **kw)
    return wrapped


def _entry(method: str):
    def render(ctx: Ctx, d: Dict) -> str:
        ctx.dens = VISUAL_CARD_DENSITY.get(d.get("density") or "regular", 1.0)
        variant = variant_of(method, d)
        tok = _BEAT.set({"canvas": ctx.canvas, "n": 0, "depth": 0}) \
            if method in BEAT_METHODS and (method, variant) not in _OWN_PARTS else None
        try:
            out = _REG[(method, variant)](ctx, d) or ""
        finally:
            if tok is not None:
                _BEAT.reset(tok)
        if method == "compare":
            _mark_key(ctx, d)
        return out
    render.__name__ = f"render_{method}"
    return render


# ── shared bits ───────────────────────────────────────────────────────────

def sp(ctx: Ctx, key: str) -> float:
    return round(SPACE[key] * getattr(ctx, "dens", 1.0), 1)


def pad(ctx: Ctx) -> float:
    return sp(ctx, "l")


def _rect(x, y, w, h, fill, stroke=None, sw=0, r=0.0, corners=None) -> Shape:
    return Shape("rect", dict(x=x, y=y, w=w, h=h, fill=fill, stroke=stroke, sw=sw,
                              r=max(0.0, min(r, w / 2, h / 2)), corners=corners, dash=None))


def panel(ctx: Ctx, x, y, w, h, fill=None, border=True, accent=False) -> Shape:
    stroke, sw = ctx.card_edge() if border else (None, 0)
    if accent:
        stroke, sw = ctx.p.accent, max(1.5, sw or 1.5)
    return _rect(x, y, w, h, fill or ctx.p.surface, stroke, sw, ctx.radius)


def under(ctx: Ctx, at: int, *shapes: Shape) -> None:
    ctx.canvas.shapes[at:at] = list(shapes)


def hline(ctx: Ctx, x1, x2, y, color=None, sw=1.0) -> Shape:
    return Shape("polyline", dict(points=[(x1, y), (x2, y)], stroke=color or ctx.p.border, sw=sw, dash=None,
                                  cap="butt"))


def vline(ctx: Ctx, x, y1, y2, color=None, sw=1.0) -> Shape:
    return Shape("polyline", dict(points=[(x, y1), (x, y2)], stroke=color or ctx.p.border, sw=sw, dash=None,
                                  cap="butt"))


@_beat
def text_block(ctx: Ctx, x, y, s, w, size, color, weight=400, max_lines=3, anchor="start", lh=None) -> float:
    if not s:
        return y
    return ctx.canvas.lines(x, y, ctx.wrap(s, w, size, weight, max_lines), size, color, weight, anchor, lh)


@_beat
def one_line(ctx: Ctx, x, y, s, w, size, color, weight=400, anchor="start") -> float:
    """One truncated line from ``y`` (top); returns bottom."""
    lh = T.line_height(size)
    if s:
        ctx.canvas.text(x, baseline(y, lh, size), ctx.trunc(s, w, size, weight), size, color, weight, anchor)
    return y + lh


def caps(ctx: Ctx, x, y, s, w, color, size=None, anchor="start") -> float:
    size = size or TYPE["small"]
    return one_line(ctx, x, y, str(s or "").upper(), w, size, color, 600, anchor)


@_beat
def head_text(ctx: Ctx, x, y, s, w, sizes, max_lines=2, color=None, anchor="start", ratio=1.2) -> float:
    """Heading-face text fitted to ``sizes``; returns bottom."""
    hf, hw = ctx.head or (ctx.family, 600)
    size, lines = T.fit(s, w, max_lines, sizes, hw, hf)
    return ctx.canvas.lines(x, y, lines, size, color or ctx.p.text, hw, anchor, T.line_height(size, ratio), hf)


@_beat
def value_text(ctx: Ctx, x, y, s, w, sizes, color=None, anchor="start") -> float:
    size, lines = ctx.fit(s, w, 1, sizes, 600)
    return ctx.canvas.lines(x, y, lines[:1], size, color or ctx.p.text, 600, anchor, T.line_height(size, 1.15))


HERO = (TYPE["hero"], 64, TYPE["display"], 48, 40, 34, 28)
BIG = (TYPE["display"], 48, 40, 34, 28, 24)
MID = (40, 36, 32, 28, 24, 20)
SMALLV = (28, 26, 24, 22, 20, 18)


def direction(delta: str, good: str) -> Optional[str]:
    s = str(delta or "").strip()
    if not s or good == "neutral":
        return None
    up = s.startswith("+") or s.startswith("▲") or (s[0].isdigit() and not s.startswith("0"))
    down = s.startswith("-") or s.startswith("−") or s.startswith("▼")
    if not (up or down):
        return None
    return "good" if (up and not down) == (good != "down") else "bad"


def delta_color(ctx: Ctx, delta: str, good: str) -> str:
    sense = direction(delta, good)
    return ctx.p.good if sense == "good" else ctx.p.bad if sense == "bad" else ctx.p.text2


def _delta_parts(delta: str) -> Tuple[bool, str]:
    s = str(delta or "").strip()
    up = not (s.startswith("-") or s.startswith("−") or s.startswith("▼"))
    return up, (s.lstrip("+-−▲▼ ").strip() or s)


def delta_width(ctx: Ctx, delta: str, label: str, size: float) -> float:
    w = 0.0
    if delta:
        w += size * 0.62 + SPACE["s"] + ctx.measure(_delta_parts(delta)[1], size, 600)
    if label:
        w += (SPACE["s"] if delta else 0) + ctx.measure(label, size, 400)
    return w


@_beat
def delta_row(ctx: Ctx, x, top, delta, label, good, size, max_w, anchor="start") -> float:
    """Triangle + status-coloured change + muted label; returns bottom."""
    c, p = ctx.canvas, ctx.p
    if not delta and not label:
        return top
    if anchor == "middle":
        x -= min(max_w, delta_width(ctx, delta, label, size)) / 2
    elif anchor == "end":
        x -= min(max_w, delta_width(ctx, delta, label, size))
    lh = T.line_height(size)
    base = baseline(top, lh, size)
    cx = x
    if delta:
        color = delta_color(ctx, delta, good)
        up, shown = _delta_parts(delta)
        tri, mid = size * 0.62, base - size * 0.35
        if up:
            c.polygon([(cx, mid + tri * 0.45), (cx + tri, mid + tri * 0.45), (cx + tri / 2, mid - tri * 0.5)], fill=color)
        else:
            c.polygon([(cx, mid - tri * 0.45), (cx + tri, mid - tri * 0.45), (cx + tri / 2, mid + tri * 0.5)], fill=color)
        cx += tri + SPACE["s"]
        shown = ctx.trunc(shown, max_w - (cx - x), size, 600)
        c.text(cx, base, shown, size, color, 600)
        cx += ctx.measure(shown, size, 600) + SPACE["s"]
    if label:
        rest = max_w - (cx - x)
        if rest > size * 3:
            c.text(cx, base, ctx.trunc(label, rest, size, 400), size, p.muted, 400)
    return top + lh


@_beat
def sparkline(ctx: Ctx, x, y, w, h, values: Sequence[float], color: str, dot=True, fill=0.14):
    c, p = ctx.canvas, ctx.p
    vals = [float(v) for v in values if v is not None]
    if len(vals) < 2:
        return []
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    pts = [(x + w * i / (len(vals) - 1), y + h - (v - lo) / span * h) for i, v in enumerate(vals)]
    if fill:
        c.polygon(pts + [(x + w, y + h), (x, y + h)], fill=p.tint(color, fill))
    c.polyline(pts, color, 2.5, cap="round")
    if dot:
        c.circle(pts[-1][0], pts[-1][1], 5, fill=color, stroke=p.surface, sw=2)
    return pts


def icon(ctx: Ctx, name: str, cx: float, cy: float, size: float, color: str, sw: float = 2.0) -> bool:
    from src.gallery.visuals import icons
    shapes = icons.shapes(name) if name else ()
    if not shapes:
        return False
    f = size / icons.GRID
    x0, y0 = cx - size / 2, cy - size / 2
    for pts, closed, filled in shapes:
        q = [(x0 + px * f, y0 + py * f) for px, py in pts]
        if filled and len(q) >= 3:
            ctx.canvas.polygon(q, fill=color)
            continue
        if closed and q:
            q = q + [q[0]]
        if len(q) >= 2:
            ctx.canvas.polyline(q, color, sw * f * 1.0 if sw * f > 1 else sw, cap="round")
    return True


@_beat
def icon_disc(ctx: Ctx, name: str, cx, cy, r, color=None) -> bool:
    from src.gallery.visuals import icons
    if not name or not icons.has(name):
        return False
    color = color or ctx.p.accent
    ctx.canvas.circle(cx, cy, r, fill=ctx.p.tint(color, 0.18))
    icon(ctx, name, cx, cy, r * 1.05, color, 2.0)
    return True


def mark(ctx: Ctx, kind: str, cx, cy, size):
    """yes / no / partial icon; False for text."""
    p = ctx.p
    if kind == "yes":
        ctx.icon_check(cx, cy, size * 1.1, p.good)
    elif kind == "no":
        ctx.icon_cross(cx, cy, size, p.bad)
    elif kind == "partial":
        ctx.icon_dash(cx, cy, size, p.warn)
    else:
        return False
    return True


def _mark_key(ctx: Ctx, d: Dict) -> None:
    """A small key under a comparison when its icons include the partial dash (a bare dash reads as 'no data');
    names every icon kind shown."""
    kinds = {cell_kind(v) for r in d.get("criteria") or [] for v in (r.get("values") or [])}
    if "partial" not in kinds:
        return
    c, p = ctx.canvas, ctx.p
    size = TYPE["caption"]
    lh = T.line_height(size)
    x, cy = ctx.x0 + SPACE["xs"], ctx.y + sp(ctx, "s") + lh / 2
    for k, word in (("yes", "yes"), ("partial", "partial"), ("no", "no")):
        if k not in kinds:
            continue
        mark(ctx, k, x + size * 0.5, cy, size)
        c.text(x + size * 1.5, cy + size * 0.36, word, size, p.muted, 400, "start")
        x += size * 1.5 + ctx.measure(word, size, 400) + SPACE["m"]
    ctx.y = cy + lh / 2


_YES = {"yes", "true", "y", "✓", "✔", "check", "included"}
_NO = {"no", "false", "n", "✗", "✘", "x", "none", "not included"}
_PARTIAL = {"partial", "partly", "some", "limited", "~"}


def cell_kind(v) -> str:
    if isinstance(v, bool):
        return "yes" if v else "no"
    s = str(v if v is not None else "").strip().lower()
    return "yes" if s in _YES else "no" if s in _NO else "partial" if s in _PARTIAL else "text"


def emph_index(d: Dict, labels: Sequence[str]) -> Optional[int]:
    e = d.get("emphasis")
    if e in (None, ""):
        return None
    s = str(e).strip().lower()
    low = [str(l).strip().lower() for l in labels]
    if s in low:
        return low.index(s)
    try:
        n = int(float(s))
    except ValueError:
        return None
    return n - 1 if 1 <= n <= len(labels) else None


def fmt(d: Dict, v: Any) -> str:
    if v in (None, ""):
        return ""
    n = _num(v)
    shown = compact_number(n) if n is not None and not isinstance(v, str) else str(v)
    suffix = str(d.get("suffix") or "")
    if suffix[:1].isalpha():
        suffix = " " + suffix
    return f"{d.get('prefix') or ''}{shown}{suffix}"


def sort_by(items: List[Dict], order: Optional[str], key: str = "value") -> List[Dict]:
    if order not in ("desc", "asc"):
        return list(items)
    keyed = [(i, _num(it.get(key))) for i, it in enumerate(items)]
    nums = [k for k in keyed if k[1] is not None]
    rest = [k for k in keyed if k[1] is None]
    nums.sort(key=lambda k: k[1], reverse=order == "desc")
    return [items[i] for i, _v in nums + rest]


def initials(name: str) -> str:
    words = [w for w in str(name or "").replace("-", " ").split() if w[:1].isalnum()]
    if not words:
        return "?"
    return (words[0][0] + (words[-1][0] if len(words) > 1 else "")).upper()


@_beat
def avatar(ctx: Ctx, cx, cy, r, name: str, given: str = ""):
    p = ctx.p
    ctx.canvas.circle(cx, cy, r, fill=p.accent)
    s = (given or initials(name))[:3]
    size = r * (0.8 if len(s) <= 2 else 0.62)
    ctx.canvas.text(cx, cy + size * 0.36, s, size, p.ink_on(p.accent), 600, "middle")


@_beat
def chip_row(ctx: Ctx, x, y, w, labels: Sequence[str], size=None, anchor="start") -> float:
    """Tag chips, wrapping; returns bottom."""
    size = size or TYPE["small"]
    p, c = ctx.p, ctx.canvas
    h = T.line_height(size) + 6
    gap = SPACE["s"]
    rows: List[List[Tuple[str, float]]] = [[]]
    used = 0.0
    for lab in labels:
        s = ctx.trunc(lab, w - 24, size, 400)
        cw = ctx.measure(s, size, 400) + 20
        if rows[-1] and used + cw > w:
            rows.append([])
            used = 0.0
        rows[-1].append((s, cw))
        used += cw + gap
    yy = y
    for row in rows:
        if not row:
            continue
        total = sum(cw for _s, cw in row) + gap * (len(row) - 1)
        cx = x - total if anchor == "end" else x - total / 2 if anchor == "middle" else x
        for s, cw in row:
            c.rect(cx, yy, cw, h, fill=p.surface_alt, stroke=p.border, sw=1, r=h / 2)
            c.text(cx + cw / 2, baseline(yy, h, size), s, size, p.text2, 400, "middle")
            cx += cw + gap
        yy += h + gap
    return yy - gap


def grid_cols(n: int, width: float, min_w: float, max_cols: int = 4, given: Optional[float] = None) -> int:
    if given:
        return max(1, min(int(given), n, 6))
    cols = max(1, min(max_cols, int((width + SPACE["m"]) // (min_w + SPACE["m"]))))
    if n <= cols:
        return max(1, n)
    rows = math.ceil(n / cols)
    return math.ceil(n / rows)


def arrow(ctx: Ctx, x1, y1, x2, y2, color=None, sw=2.0, head=9.0):
    color = color or ctx.p.muted
    ang = math.atan2(y2 - y1, x2 - x1)
    ctx.canvas.line(x1, y1, x2 - head * 0.6 * math.cos(ang), y2 - head * 0.6 * math.sin(ang), color, sw)
    ctx.canvas.arrow_head((x2, y2), (x1, y1), head, color)


def pill(ctx: Ctx, cx, cy, s, size, fill, ink=None, weight=600) -> float:
    """Centred pill label; returns its width."""
    w = ctx.measure(s, size, weight) + 2 * SPACE["m"]
    h = T.line_height(size) + 8
    ctx.canvas.rect(cx - w / 2, cy - h / 2, w, h, fill=fill, r=h / 2)
    ctx.canvas.text(cx, baseline(cy - h / 2, h, size), s, size, ink or ctx.p.ink_on(fill), weight, "middle")
    return w


# ── figure ────────────────────────────────────────────────────────────────

def _figure_icon(ctx: Ctx, d: Dict, right: float, top: float) -> float:
    """Icon disc in the top-right corner; returns width it took."""
    if not d.get("icon"):
        return 0.0
    r = 22
    return 2 * r + SPACE["m"] if icon_disc(ctx, d["icon"], right - r, top + r, r) else 0.0


def flat(d: Dict) -> bool:
    """No title / subtitle above the card, so the page is the card: no inner panel."""
    return not (d.get("title") or d.get("subtitle"))


@_v("figure", "stacked")
def _figure_stacked(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, P = ctx.x0, ctx.width, pad(ctx)
    plain = flat(d)
    if plain:
        x, w = x - P, w + 2 * P
    inner = w - 2 * P
    start, top = len(c.shapes), ctx.y - (P if plain else 0)
    taken = _figure_icon(ctx, d, x + w - P, top + P)
    y = text_block(ctx, x + P, top + P, d["label"], inner - taken, TYPE["lead"], p.text2, 400, 2)
    sparse = plain and not any(d.get(k) for k in ("delta", "caption", "trend", "target"))
    sizes = (round(TYPE["hero"] * 1.6), round(TYPE["hero"] * 1.3)) + HERO if sparse else HERO
    y = value_text(ctx, x + P, y + sp(ctx, "s"), d["value"], inner, sizes) + sp(ctx, "s")
    y = delta_row(ctx, x + P, y, d.get("delta", ""), d.get("delta_label", ""), d.get("good", "up"), TYPE["lead"], inner)
    if d.get("caption"):
        y = text_block(ctx, x + P, y + sp(ctx, "s"), d["caption"], inner, TYPE["body"], p.muted, 400, 4)
    if len(d.get("trend") or []) >= 2:
        y += sp(ctx, "l")
        sparkline(ctx, x + P, y, inner, 72, d["trend"], p.s(0))
        y += 72 + SPACE["xs"]
    if plain:
        ctx.y = y
        return ""
    y += P
    under(ctx, start, panel(ctx, x, top, w, y - top))
    ctx.y = y
    return ""


@_v("figure", "split")
def _figure_split(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, P = ctx.x0, ctx.width, pad(ctx)
    start, top = len(c.shapes), ctx.y
    lw = (w - 2 * P) * 0.46
    gap = sp(ctx, "xl")
    rw = w - 2 * P - lw - gap
    left, right = (x + P, x + P + lw + gap) if not d.get("flip") else (x + P + rw + gap, x + P)
    y = caps(ctx, left, top + P, d["label"], lw, p.accent)
    y = value_text(ctx, left, y + sp(ctx, "xs"), d["value"], lw, HERO)
    y = delta_row(ctx, left, y + sp(ctx, "s"), d.get("delta", ""), d.get("delta_label", ""), d.get("good", "up"),
                  TYPE["lead"], lw)
    ry = top + P
    taken = _figure_icon(ctx, d, right + rw, ry)
    if d.get("caption"):
        ry = text_block(ctx, right, ry, d["caption"], rw - taken, TYPE["lead"], p.text2, 400, 6)
    if len(d.get("trend") or []) >= 2:
        ry += sp(ctx, "m")
        sparkline(ctx, right, ry, rw, 64, d["trend"], p.s(0))
        ry += 64
    bottom = max(y, ry) + P
    mid = (x + P + lw + gap / 2) if not d.get("flip") else (x + P + rw + gap / 2)
    under(ctx, start, panel(ctx, x, top, w, bottom - top), vline(ctx, mid, top + P, bottom - P))
    ctx.y = bottom
    return ""


@_v("figure", "banner")
def _figure_banner(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, P = ctx.x0, ctx.width, pad(ctx) * 1.6
    start, top = len(c.shapes), ctx.y
    cx = x + w / 2
    y = top + P
    if d.get("icon") and icon_disc(ctx, d["icon"], cx, y + 24, 24):
        y += 48 + sp(ctx, "m")
    y = value_text(ctx, cx, y, d["value"], w - 2 * P, (TYPE["hero"] + 24,) + HERO, anchor="middle")
    y = one_line(ctx, cx, y + sp(ctx, "xs"), d["label"], w - 2 * P, TYPE["h3"], p.text2, 400, "middle")
    if d.get("delta") or d.get("delta_label"):
        y = delta_row(ctx, cx, y + sp(ctx, "s"), d.get("delta", ""), d.get("delta_label", ""), d.get("good", "up"),
                      TYPE["lead"], w - 2 * P, anchor="middle")
    if d.get("caption"):
        y = text_block(ctx, cx, y + sp(ctx, "m"), d["caption"], min(w - 2 * P, 640), TYPE["body"], p.muted, 400, 3,
                       anchor="middle")
    y += P
    under(ctx, start, panel(ctx, x, top, w, y - top))
    ctx.y = y
    return ""


@_v("figure", "chart")
def _figure_chart(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, P = ctx.x0, ctx.width, pad(ctx)
    start, top = len(c.shapes), ctx.y
    y = caps(ctx, x + P, top + P, d["label"], w * 0.6, p.text2)
    y = value_text(ctx, x + P, y + sp(ctx, "xs"), d["value"], w * 0.6, BIG)
    if d.get("delta") or d.get("delta_label"):
        delta_row(ctx, x + w - P, top + P, d.get("delta", ""), d.get("delta_label", ""), d.get("good", "up"),
                  TYPE["lead"], w * 0.4, anchor="end")
    ch = max(140.0, w * 0.28)
    chart_top = y + sp(ctx, "m")
    clip = len(c.shapes)
    sparkline(ctx, x, chart_top, w, ch, d["trend"], p.s(0), dot=True, fill=0.2)
    y = chart_top + ch
    if d.get("caption"):
        y = text_block(ctx, x + P, y + sp(ctx, "m"), d["caption"], w - 2 * P, TYPE["body"], p.muted, 400, 3)
        y += P
    del clip
    under(ctx, start, panel(ctx, x, top, w, y - top))
    ctx.y = y
    return ""


@_v("figure", "meter")
def _figure_meter(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, P = ctx.x0, ctx.width, pad(ctx)
    inner = w - 2 * P
    start, top = len(c.shapes), ctx.y
    value, target = _num(d["value"]), _num(d["target"])
    share = max(0.0, value / target) if target else 0.0
    taken = _figure_icon(ctx, d, x + w - P, top + P)
    y = text_block(ctx, x + P, top + P, d["label"], inner - taken, TYPE["lead"], p.text2, 400, 2)
    vy = y + sp(ctx, "s")
    size, lines = ctx.fit(d["value"], inner * 0.6, 1, HERO, 600)
    lh = T.line_height(size, 1.15)
    vw = ctx.measure(lines[0] if lines else "", size, 600)
    of = f"of {d['target']}"
    with beat(ctx):
        c.lines(x + P, vy, lines[:1], size, p.text, 600, lh=lh)
        c.text(x + P + vw + SPACE["m"], baseline(vy, lh, size), ctx.trunc(of, inner - vw - SPACE["m"], TYPE["h3"]),
               TYPE["h3"], p.muted, 400)
    y = vy + lh + sp(ctx, "m")
    bh = 14
    done = share >= 1
    with beat(ctx):
        c.rect(x + P, y, inner, bh, fill=p.surface_alt, r=bh / 2)
        c.rect(x + P, y, max(bh, inner * min(1.0, share)), bh, fill=p.good if done else p.accent, r=bh / 2)
        y += bh + SPACE["s"]
        c.text(x + P, baseline(y, T.line_height(TYPE["small"]), TYPE["small"]), f"{share * 100:.0f}% of target",
               TYPE["small"], p.text2, 600)
    if d.get("delta") or d.get("delta_label"):
        delta_row(ctx, x + w - P, y, d.get("delta", ""), d.get("delta_label", ""), d.get("good", "up"),
                  TYPE["small"], inner * 0.6, anchor="end")
    y += T.line_height(TYPE["small"])
    if d.get("caption"):
        y = text_block(ctx, x + P, y + sp(ctx, "s"), d["caption"], inner, TYPE["body"], p.muted, 400, 3)
    y += P
    under(ctx, start, panel(ctx, x, top, w, y - top))
    ctx.y = y
    return ""


# ── figures ───────────────────────────────────────────────────────────────

def _fig_items(d: Dict) -> List[Dict]:
    return sort_by(d["items"], d.get("order"))


def _tile(ctx: Ctx, it: Dict, x, y, inner, vsize, label_h, accent=False) -> float:
    c, p = ctx.canvas, ctx.p
    labels = ctx.wrap(it["label"], inner, TYPE["small"], 400, max_lines=2)
    c.lines(x, y + label_h - len(labels) * T.line_height(TYPE["small"]), labels, TYPE["small"], p.text2, 400)
    y += label_h + SPACE["xs"]
    y = c.lines(x, y, ctx.wrap(it["value"], inner, vsize, 600, max_lines=1), vsize, p.accent if accent else p.text,
                600, lh=T.line_height(vsize, 1.2))
    if it.get("delta") or it.get("delta_label"):
        y = delta_row(ctx, x, y + SPACE["xs"], it.get("delta", ""), it.get("delta_label", ""), it.get("good", "up"),
                      TYPE["small"], inner)
    if it.get("caption"):
        y = text_block(ctx, x, y + SPACE["xs"], it["caption"], inner, TYPE["caption"], p.muted, 400, 2)
    if len(it.get("trend") or []) >= 2:
        y += sp(ctx, "s")
        sparkline(ctx, x, y, inner, 32, it["trend"], p.s(0), dot=False, fill=0.1)
        y += 32
    return y


@_v("figures", "tiles")
def _figures_tiles(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    items = _fig_items(d)
    hl = emph_index(d, [i["label"] for i in items])
    gap, P = sp(ctx, "m"), pad(ctx)
    cols = grid_cols(len(items), ctx.width, 230, 4, d.get("per_row"))
    tile_w = (ctx.width - gap * (cols - 1)) / cols
    inner = tile_w - 2 * P
    vsize = 40
    for it in items:
        vsize = min(vsize, ctx.fit(it["value"], inner, 1, MID, 600)[0])
    for r0 in range(0, len(items), cols):
        row = items[r0:r0 + cols]
        top, start = ctx.y, len(c.shapes)
        labels = [ctx.wrap(it["label"], inner, TYPE["small"], 400, max_lines=2) for it in row]
        label_h = max(len(l) for l in labels) * T.line_height(TYPE["small"])
        bottoms = []
        for i, it in enumerate(row):
            with part(c, "item", r0 + i, step=r0 + i):
                bottoms.append(_tile(ctx, it, ctx.x0 + i * (tile_w + gap) + P, top + P, inner, vsize, label_h,
                                     accent=hl == r0 + i))
        h = max(bottoms) + P - top
        shapes = []
        for i in range(len(row)):
            tx = ctx.x0 + i * (tile_w + gap)
            pid = f"item:{r0 + i}"
            shapes.append(tag(panel(ctx, tx, top, tile_w, h, accent=hl == r0 + i), pid))
            edge = ctx.card_edge()[1] or 0
            shapes.append(tag(_rect(tx + P, top + edge + max(4.0, P * 0.4), min(48, tile_w - 2 * P), 3, p.accent,
                                    r=1.5), pid))
        under(ctx, start, *shapes)
        ctx.y = top + h + gap
    ctx.y -= gap
    return ""


@_v("figures", "strip")
def _figures_strip(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    items = _fig_items(d)
    hl = emph_index(d, [i["label"] for i in items])
    P = pad(ctx)
    cols = grid_cols(len(items), ctx.width - 2 * P, 150, 6, d.get("per_row"))
    col_w = (ctx.width - 2 * P) / cols
    inner = col_w - 2 * sp(ctx, "m")
    vsize = min(ctx.fit(it["value"], inner, 1, SMALLV + (16,), 600)[0] for it in items)
    top, start = ctx.y, len(c.shapes)
    y = top + P
    rules = []
    for r0 in range(0, len(items), cols):
        row = items[r0:r0 + cols]
        bottoms = []
        for i, it in enumerate(row):
            x = ctx.x0 + P + i * col_w + (sp(ctx, "m") if i else 0)
            with part(c, "item", r0 + i, step=r0 + i):
                yy = caps(ctx, x, y, it["label"], inner, p.text2, TYPE["caption"])
                yy = value_text(ctx, x, yy + SPACE["xs"], it["value"], inner, (vsize,),
                                color=p.accent if hl == r0 + i else None)
                if it.get("delta"):
                    yy = delta_row(ctx, x, yy + SPACE["xs"], it["delta"], "", it.get("good", "up"), TYPE["small"], inner)
            bottoms.append(yy)
        bottom = max(bottoms)
        for i in range(1, len(row)):
            rx = ctx.x0 + P + i * col_w
            rules.append(vline(ctx, rx - sp(ctx, "xs"), y, bottom))
        if r0:
            rules.append(hline(ctx, ctx.x0 + P, ctx.x0 + ctx.width - P, y - sp(ctx, "m")))
        y = bottom + 2 * sp(ctx, "m")
    y = y - 2 * sp(ctx, "m") + P
    under(ctx, start, panel(ctx, ctx.x0, top, ctx.width, y - top), *rules)
    ctx.y = y
    return ""


@_v("figures", "list")
def _figures_list(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    items = _fig_items(d)
    hl = emph_index(d, [i["label"] for i in items])
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    y = top + sp(ctx, "s")
    vw = min(w * 0.3, max(ctx.measure(i["value"], TYPE["h3"], 600) for i in items) + SPACE["m"])
    dw = min(w * 0.22, max((delta_width(ctx, i.get("delta", ""), "", TYPE["small"]) for i in items), default=0))
    lw = w - 2 * P - vw - dw - SPACE["l"]
    rules = []
    rh = T.line_height(TYPE["h3"]) + 2 * sp(ctx, "m")
    for i, it in enumerate(items):
        with part(c, "item", i, step=i):
            mid = y + rh / 2
            color = p.accent if hl == i else p.text
            c.text(x + P, mid + TYPE["body"] * 0.35, ctx.trunc(it["label"], lw, TYPE["body"]), TYPE["body"],
                   p.text2 if hl != i else p.text, 400 if hl != i else 600)
            c.text(x + w - P, mid + TYPE["h3"] * 0.35, ctx.trunc(it["value"], vw, TYPE["h3"], 600), TYPE["h3"],
                   color, 600, "end")
            if it.get("delta"):
                delta_row(ctx, x + w - P - vw - SPACE["m"], mid - T.line_height(TYPE["small"]) / 2, it["delta"], "",
                          it.get("good", "up"), TYPE["small"], dw, anchor="end")
        if i:
            rules.append(hline(ctx, x + P, x + w - P, y))
        y += rh
    y += sp(ctx, "s")
    under(ctx, start, panel(ctx, x, top, w, y - top), *rules)
    ctx.y = y
    return ""


def _unit(v: Any) -> str:
    return "".join(ch for ch in str(v) if not (ch.isdigit() or ch in ".,+- kKmMbB"))


def _largest(items: List[Dict]) -> int:
    """Lead without emphasis = the largest value when every value is a number in one unit (same prefix / suffix),
    else the first item."""
    nums = [_num(it.get("value")) for it in items]
    if any(n is None for n in nums) or len({_unit(it.get("value")) for it in items}) > 1:
        return 0
    return max(range(len(items)), key=lambda i: nums[i])


@_v("figures", "lead")
def _figures_lead(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    items = _fig_items(d)
    li = emph_index(d, [i["label"] for i in items])
    li = _largest(items) if li is None else li
    lead, rest = items[li], [it for i, it in enumerate(items) if i != li]
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    with part(c, "item", 0, step=0):
        y = caps(ctx, x + P, top + P, lead["label"], w - 2 * P, p.accent)
        y = value_text(ctx, x + P, y + SPACE["xs"], lead["value"], (w - 2 * P) * 0.7, HERO)
        y = delta_row(ctx, x + P, y + sp(ctx, "s"), lead.get("delta", ""), lead.get("delta_label", ""),
                      lead.get("good", "up"), TYPE["lead"], w - 2 * P)
        if lead.get("caption"):
            y = text_block(ctx, x + P, y + sp(ctx, "s"), lead["caption"], w - 2 * P, TYPE["body"], p.muted, 400, 2)
        if len(lead.get("trend") or []) >= 2:
            sw = min(320.0, w * 0.3)
            sparkline(ctx, x + w - P - sw, top + P + 20, sw, 72, lead["trend"], p.s(0))
    y += P
    rule_y = y
    cols = grid_cols(len(rest), w - 2 * P, 170, 5, d.get("per_row"))
    col_w = (w - 2 * P) / max(1, cols)
    inner = col_w - SPACE["m"]
    y += sp(ctx, "m")
    for r0 in range(0, len(rest), cols):
        row = rest[r0:r0 + cols]
        bottoms = []
        for i, it in enumerate(row):
            xx = x + P + i * col_w
            with part(c, "item", r0 + i + 1, step=r0 + i + 1):
                yy = one_line(ctx, xx, y, it["label"], inner, TYPE["small"], p.text2)
                yy = value_text(ctx, xx, yy, it["value"], inner, SMALLV)
                if it.get("delta"):
                    yy = delta_row(ctx, xx, yy, it["delta"], "", it.get("good", "up"), TYPE["caption"], inner)
            bottoms.append(yy)
        y = max(bottoms) + sp(ctx, "m")
    y += P - sp(ctx, "m")
    under(ctx, start, panel(ctx, x, top, w, y - top), hline(ctx, x + P, x + w - P, rule_y))
    ctx.y = y
    return ""


# ── compare ───────────────────────────────────────────────────────────────

def _cells(d: Dict) -> List[List[Any]]:
    n = len(d["options"])
    return [(list(r["values"]) + [""] * n)[:n] for r in d["criteria"]]


def _grid_table(ctx: Ctx, col_heads: List[str], row_heads: List[str], cells: List[List[Any]],
                hl_col: Optional[int] = None, hl_row: Optional[int] = None, corner: str = "",
                part_kind: str = "row", crit_rows: bool = True) -> None:
    c, p = ctx.canvas, ctx.p
    n = len(col_heads)
    size = TYPE["body"] if n <= 3 else TYPE["small"]
    px, py = sp(ctx, "m"), max(6.0, sp(ctx, "m") - 2)
    longest = max((ctx.measure(t, size, 600) for t in row_heads), default=0)
    label_w = min(max(ctx.width * 0.22, longest + 2 * px), ctx.width * 0.34)
    col_w = (ctx.width - label_w) / n
    x0, top = ctx.x0, ctx.y
    start = len(c.shapes)
    head_lines = [ctx.wrap(h, col_w - 2 * px, size, 600, max_lines=2) for h in col_heads]
    head_h = max(len(h) for h in head_lines) * T.line_height(size) + 2 * py
    if corner:
        c.lines(x0 + px, top + py, ctx.wrap(corner, label_w - 2 * px, size, 600, 2), size, p.muted, 600)
    for i, lines in enumerate(head_lines):
        c.lines(x0 + label_w + i * col_w + col_w / 2, top + py, lines, size, p.accent if i == hl_col else p.text,
                600, anchor="middle")
    y = top + head_h
    rows = []
    for ri, (rh_text, vals) in enumerate(zip(row_heads, cells)):
        lab = ctx.wrap(rh_text, label_w - 2 * px, size, 600, max_lines=3)
        prepared = []
        for v in vals:
            k = cell_kind(v)
            prepared.append((k, ctx.wrap(T.clean(v), col_w - 2 * px, size, 400, max_lines=4) if k == "text" else []))
        rh = max([len(lab)] + [max(1, len(cl)) for _k, cl in prepared]) * T.line_height(size) + 2 * py
        rows.append((y, rh))
        with part(c, part_kind, ri, step=ri + 1):
            c.lines(x0 + px, y + py, lab, size, p.accent if ri == hl_row else p.text, 600)
            for i, (k, cl) in enumerate(prepared):
                cx = x0 + label_w + i * col_w + col_w / 2
                if not mark(ctx, k, cx, y + py + T.line_height(size) / 2, size):
                    ink = tone_colour(ctx, value_tone(rh_text if crit_rows else col_heads[i], vals[i]), p.text2)
                    c.lines(cx, y + py, cl, size, ink, 400, anchor="middle")
        y += rh
    bottom = y
    shapes = [panel(ctx, x0, top, ctx.width, bottom - top)]
    last = len(rows) - 1
    low = dict(r=max(0.0, ctx.radius - 1), corners=(False, False, True, True))
    for ri, (ry, rh) in enumerate(rows):
        if ri % 2 == 1:
            shapes.append(tag(_rect(x0 + 1, ry, ctx.width - 2, rh - (1 if ri == last else 0), p.surface_alt,
                                    **(low if ri == last else {})), f"{part_kind}:{ri}"))
    if hl_col is not None:
        shapes.append(_rect(x0 + label_w + hl_col * col_w, top, col_w, bottom - top, p.tint(p.accent, 0.10),
                            p.accent, 1.5, **(dict(low, corners=(False, True, True, False)) if hl_col == n - 1 else {})))
    if hl_row is not None:
        ry, rh = rows[hl_row]
        shapes.append(_rect(x0, ry, ctx.width, rh, p.tint(p.accent, 0.10), p.accent, 1.5,
                            **(low if hl_row == last else {})))
    shapes.append(hline(ctx, x0, x0 + ctx.width, top + head_h))
    for i in range(n):
        shapes.append(vline(ctx, x0 + label_w + i * col_w, top + 1, bottom - 1, p.grid))
    under(ctx, start, *shapes)
    ctx.y = bottom


@_v("compare", "table")
def _compare_table(ctx: Ctx, d: Dict) -> str:
    _grid_table(ctx, d["options"], [r["label"] for r in d["criteria"]], _cells(d), hl_col=emph_index(d, d["options"]))
    return ""


@_v("compare", "transposed")
def _compare_transposed(ctx: Ctx, d: Dict) -> str:
    cells = _cells(d)
    t = [[cells[r][o] for r in range(len(cells))] for o in range(len(d["options"]))]
    _grid_table(ctx, [r["label"] for r in d["criteria"]], d["options"], t, hl_row=emph_index(d, d["options"]),
                crit_rows=False)
    return ""


@_v("compare", "cards")
def _compare_cards(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    opts, cells = d["options"], _cells(d)
    hl = emph_index(d, opts)
    gap, P = sp(ctx, "m"), pad(ctx)
    cols = grid_cols(len(opts), ctx.width, 240, 4, d.get("per_row"))
    cw = (ctx.width - gap * (cols - 1)) / cols
    inner = cw - 2 * P
    for r0 in range(0, len(opts), cols):
        top, start = ctx.y, len(c.shapes)
        bottoms = []
        for i, o in enumerate(opts[r0:r0 + cols]):
            oi = r0 + i
            x = ctx.x0 + i * (cw + gap) + P
            with part(c, "item", oi, step=oi):
                y = head_text(ctx, x, top + P, o, inner, (TYPE["h2"], TYPE["h3"], TYPE["lead"]), 2,
                              color=p.accent if hl == oi else None)
                y += sp(ctx, "s")
                for ri, crit in enumerate(d["criteria"]):
                    y = one_line(ctx, x, y + sp(ctx, "s"), crit["label"], inner, TYPE["caption"], p.muted)
                    v = cells[ri][oi]
                    k = cell_kind(v)
                    lh = T.line_height(TYPE["body"])
                    if mark(ctx, k, x + 9, y + lh / 2, TYPE["body"]):
                        y += lh
                    else:
                        y = text_block(ctx, x, y, T.clean(v) or "-", inner, TYPE["body"],
                                       tone_colour(ctx, value_tone(crit["label"], v), p.text), 400, 3)
            bottoms.append(y + P)
        h = max(bottoms) - top
        under(ctx, start, *[tag(panel(ctx, ctx.x0 + i * (cw + gap), top, cw, h, accent=hl == r0 + i), f"item:{r0 + i}")
                            for i in range(len(opts[r0:r0 + cols]))])
        ctx.y = top + h + gap
    ctx.y -= gap
    return ""


@_v("compare", "versus")
def _compare_versus(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    a, b = d["options"][:2]
    cells = _cells(d)
    hl = emph_index(d, [a, b])
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    mid_w = min(w * 0.3, 320)
    side_w = (w - mid_w) / 2
    top, start = ctx.y, len(c.shapes)
    hy = top + P
    ha = head_text(ctx, x + side_w - P, hy, a, side_w - 2 * P, (TYPE["h1"], TYPE["h2"], TYPE["h3"]), 2,
                   color=p.accent if hl == 0 else None, anchor="end")
    hb = head_text(ctx, x + side_w + mid_w + P, hy, b, side_w - 2 * P, (TYPE["h1"], TYPE["h2"], TYPE["h3"]), 2,
                   color=p.accent if hl == 1 else None)
    hb_ = max(ha, hb)
    pill(ctx, x + w / 2, (hy + hb_) / 2, "VS", TYPE["small"], p.accent)
    y = hb_ + sp(ctx, "l")
    rules = [hline(ctx, x + P, x + w - P, y - sp(ctx, "s"))]
    size = TYPE["body"]
    lh = T.line_height(size)
    for ri, crit in enumerate(d["criteria"]):
        va, vb = cells[ri][0], cells[ri][1]
        la = ctx.wrap(T.clean(va), side_w - 2 * P, size, 400, 3) if cell_kind(va) == "text" else []
        lb = ctx.wrap(T.clean(vb), side_w - 2 * P, size, 400, 3) if cell_kind(vb) == "text" else []
        lc = ctx.wrap(crit["label"], mid_w - SPACE["m"], TYPE["small"], 600, 2)
        rh = max(len(la), len(lb), 1, len(lc)) * lh + 2 * sp(ctx, "s")
        cy = y + sp(ctx, "s")
        with part(c, "row", ri, step=ri + 1):
            c.lines(x + w / 2, cy + (lh - T.line_height(TYPE["small"])) / 2, lc, TYPE["small"], p.muted, 600,
                    anchor="middle")
            if not mark(ctx, cell_kind(va), x + side_w - P - 10, cy + lh / 2, size):
                c.lines(x + side_w - P, cy, la, size, tone_colour(ctx, value_tone(crit["label"], va), p.text), 400,
                        anchor="end")
            if not mark(ctx, cell_kind(vb), x + side_w + mid_w + P + 10, cy + lh / 2, size):
                c.lines(x + side_w + mid_w + P, cy, lb, size, tone_colour(ctx, value_tone(crit["label"], vb), p.text),
                        400)
        y += rh
        rules.append(hline(ctx, x + P, x + w - P, y, p.grid))
    y += P - sp(ctx, "s")
    shapes = [panel(ctx, x, top, w, y - top), _rect(x + side_w, top + 1, mid_w, y - top - 2, p.surface_alt)]
    if hl is not None:
        shapes.append(_rect(x + (0 if hl == 0 else side_w + mid_w), top, side_w, y - top, p.tint(p.accent, 0.08),
                            p.accent, 1.5, ctx.radius))
    under(ctx, start, *shapes, *rules[:-1])
    ctx.y = y
    return ""


# ── ranking ───────────────────────────────────────────────────────────────

def _ranked(d: Dict) -> List[Dict]:
    items = d["items"]
    numeric = all(_num(i.get("value")) is not None for i in items)
    return sort_by(items, d.get("order") or ("desc" if numeric else "given"))


@_v("ranking", "bars")
def _ranking_bars(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    items = _ranked(d)
    hl = emph_index(d, [i["label"] for i in items])
    x, w = ctx.x0, ctx.width
    vals = [_num(i["value"]) or 0 for i in items]
    top_v = max(vals) or 1
    num_w = ctx.measure(str(len(items)), TYPE["h3"], 600) + SPACE["m"]
    label_w = min(w * 0.3, max(ctx.measure(i["label"], TYPE["body"], 600) for i in items) + SPACE["l"])
    val_w = max(ctx.measure(fmt(d, i["value"]), TYPE["body"], 600) for i in items) + SPACE["m"]
    bar_x = x + num_w + label_w
    bar_w = w - num_w - label_w - val_w
    rh = max(28.0, T.line_height(TYPE["body"]) + 2 * sp(ctx, "s"))
    y = ctx.y
    for i, it in enumerate(items):
        mid = y + rh / 2
        color = p.accent if (hl == i or (hl is None and i == 0)) else p.tint(p.accent, 0.45, p.surface)
        with part(c, "bar", i, step=i, grow="x"):
            c.text(x, mid + TYPE["h3"] * 0.35, str(i + 1), TYPE["h3"], p.muted, 600)
            c.text(x + num_w, mid + TYPE["body"] * 0.35, ctx.trunc(it["label"], label_w - SPACE["m"], TYPE["body"], 600),
                   TYPE["body"], p.text, 600)
            bw = max(4.0, bar_w * vals[i] / top_v)
            c.rect(bar_x, mid - rh * 0.3, bw, rh * 0.6, fill=color, r=4)
            c.text(bar_x + bw + SPACE["s"], mid + TYPE["body"] * 0.35, fmt(d, it["value"]), TYPE["body"], p.text2, 600)
        y += rh
        if it.get("detail"):
            y = text_block(ctx, x + num_w, y - sp(ctx, "xs"), it["detail"], label_w + bar_w, TYPE["small"], p.muted,
                           400, 1) + sp(ctx, "xs")
    ctx.y = y
    return ""


@_v("ranking", "list")
def _ranking_list(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    items = _ranked(d)
    hl = emph_index(d, [i["label"] for i in items])
    x, w = ctx.x0, ctx.width
    num_size = TYPE["h1"]
    num_w = ctx.measure(str(len(items)), num_size, 600) + sp(ctx, "l")
    val_w = max((ctx.measure(fmt(d, i.get("value")), TYPE["h3"], 600) for i in items), default=0)
    tw = w - num_w - val_w - SPACE["l"]
    y = ctx.y
    rules = []
    start = len(c.shapes)
    for i, it in enumerate(items):
        top = y + sp(ctx, "s")
        with part(c, "item", i, step=i):
            c.text(x, baseline(top, T.line_height(num_size, 1.1), num_size), str(i + 1), num_size,
                   p.accent if (hl == i or (hl is None and i == 0)) else p.muted, 600)
            ty = text_block(ctx, x + num_w, top + 4, it["label"], tw, TYPE["lead"], p.text, 600, 2)
            if it.get("detail"):
                ty = text_block(ctx, x + num_w, ty, it["detail"], tw, TYPE["small"], p.text2, 400, 2)
            if it.get("value") not in (None, ""):
                c.text(x + w, baseline(top + 4, T.line_height(TYPE["lead"]), TYPE["h3"]), fmt(d, it["value"]),
                       TYPE["h3"], p.text, 600, "end")
        y = max(ty, top + T.line_height(num_size, 1.1)) + sp(ctx, "s")
        if i < len(items) - 1:
            rules.append(hline(ctx, x + num_w, x + w, y, p.grid))
    under(ctx, start, *rules)
    ctx.y = y
    return ""


@_v("ranking", "podium")
def _ranking_podium(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    items = _ranked(d)
    x, w = ctx.x0, ctx.width
    gap = sp(ctx, "m")
    col = min((w - 2 * gap) / 3, 300)
    left = x + (w - 3 * col - 2 * gap) / 2
    heights = {0: 150.0, 1: 110.0, 2: 84.0}
    slots = [1, 0, 2]
    text_h = T.line_height(TYPE["lead"]) * 2 + T.line_height(TYPE["body"]) + sp(ctx, "s")
    base_y = ctx.y + text_h + heights[0] + SPACE["s"]
    start = len(c.shapes)
    for k, rank in enumerate(slots):
        it = items[rank]
        bx = left + k * (col + gap)
        h = heights[rank]
        fill = p.accent if rank == 0 else p.tint(p.accent, 0.5 if rank == 1 else 0.32, p.surface)
        with part(c, "item", rank, step=2 - rank):
            c.rect(bx, base_y - h, col, h, fill=fill, r=ctx.radius, corners=(True, True, False, False))
            c.text(bx + col / 2, base_y - h + 52, str(rank + 1), TYPE["display"], p.ink_on(fill), 600, "middle")
            ty = base_y - h - sp(ctx, "s") - text_h
            ty = text_block(ctx, bx + col / 2, ty + T.line_height(TYPE["body"]), it["label"], col - SPACE["m"],
                            TYPE["lead"], p.text, 600, 2, anchor="middle")
            if it.get("value") not in (None, ""):
                one_line(ctx, bx + col / 2, ty, fmt(d, it["value"]), col, TYPE["body"], p.text2, 600, "middle")
    under(ctx, start, hline(ctx, left - gap, left + 3 * col + 3 * gap, base_y, p.border, 2))
    y = base_y + sp(ctx, "l")
    for i, it in enumerate(items[3:], start=3):
        with part(c, "item", i, step=i):
            c.text(left, baseline(y, T.line_height(TYPE["body"]), TYPE["body"]), str(i + 1), TYPE["body"], p.muted, 600)
            c.text(left + 40, baseline(y, T.line_height(TYPE["body"]), TYPE["body"]),
                   ctx.trunc(it["label"], 3 * col - 160, TYPE["body"]), TYPE["body"], p.text, 400)
            if it.get("value") not in (None, ""):
                c.text(left + 3 * col + 2 * gap, baseline(y, T.line_height(TYPE["body"]), TYPE["body"]),
                       fmt(d, it["value"]), TYPE["body"], p.text2, 600, "end")
        y += T.line_height(TYPE["body"]) + sp(ctx, "s")
    ctx.y = y - (sp(ctx, "s") if len(items) > 3 else sp(ctx, "l"))
    return ""


# ── steps ─────────────────────────────────────────────────────────────────

@_v("steps", "row")
def _steps_row(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    steps = d["steps"]
    hl = emph_index(d, [s["title"] for s in steps])
    gap, P = sp(ctx, "l"), pad(ctx)
    per = min(len(steps), 5 if len(steps) != 6 else 3)
    col = (ctx.width - gap * (per - 1)) / per
    inner = col - 2 * P
    r = 20
    for r0 in range(0, len(steps), per):
        row = steps[r0:r0 + per]
        top, start = ctx.y, len(c.shapes)
        bottoms = []
        for i, s in enumerate(row):
            k = r0 + i
            x = ctx.x0 + i * (col + gap)
            with part(c, "item", k, step=k):
                ctx.badge_number(x + P + r, top + P + r, r, k + 1, fill=p.accent if hl in (None, k) else p.muted)
                y = text_block(ctx, x + P, top + P + 2 * r + sp(ctx, "m"), s["title"], inner, TYPE["lead"], p.text, 600, 3)
                if s.get("detail"):
                    y = text_block(ctx, x + P, y + SPACE["xs"], s["detail"], inner, TYPE["small"], p.text2, 400, 6)
            bottoms.append(y + P)
        h = max(bottoms) - top
        under(ctx, start, *[tag(panel(ctx, ctx.x0 + i * (col + gap), top, col, h, accent=hl == r0 + i),
                                f"item:{r0 + i}") for i in range(len(row))])
        for i in range(len(row) - 1):
            x = ctx.x0 + (i + 1) * (col + gap) - gap
            with part(c, "edge", r0 + i, step=r0 + i + 0.5):
                arrow(ctx, x + 4, top + P + r, x + gap - 3, top + P + r)
        ctx.y = top + h + gap
    ctx.y -= gap
    return ""


@_v("steps", "column")
def _steps_column(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    steps = d["steps"]
    hl = emph_index(d, [s["title"] for s in steps])
    r = 18
    tx = ctx.x0 + 2 * r + sp(ctx, "l")
    tw = ctx.x0 + ctx.width - tx
    y = ctx.y
    centres = []
    start = len(c.shapes)
    for i, s in enumerate(steps):
        cy = y + r
        with part(c, "item", i, step=i):
            ctx.badge_number(ctx.x0 + r, cy, r, i + 1, fill=p.accent if hl in (None, i) else p.muted)
            centres.append(cy)
            ty = text_block(ctx, tx, y + r - T.line_height(TYPE["lead"]) / 2, s["title"], tw, TYPE["lead"],
                            p.accent if hl == i else p.text, 600, 2)
            if s.get("detail"):
                ty = text_block(ctx, tx, ty + 2, s["detail"], tw, TYPE["small"], p.text2, 400, 3)
        y = max(ty, y + 2 * r) + sp(ctx, "l")
    under(ctx, start, *[tag(vline(ctx, ctx.x0 + r, a, b, p.border, 2), register(c, "edge", i, step=i + 0.5))
                        for i, (a, b) in enumerate(zip(centres, centres[1:]))])
    ctx.y = y - sp(ctx, "l")
    return ""


@_v("steps", "chevrons")
def _steps_chevrons(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    steps = d["steps"]
    hl = emph_index(d, [s["title"] for s in steps])
    per = min(len(steps), 6)
    for r0 in range(0, len(steps), per):
        row = steps[r0:r0 + per]
        n = len(row)
        tip = 22.0
        cw = (ctx.width + tip * (n - 1)) / n
        h = 64.0
        top = ctx.y
        bottoms = []
        for i, s in enumerate(row):
            k = r0 + i
            x = ctx.x0 + i * (cw - tip)
            first, last = i == 0 and r0 == 0, k == len(steps) - 1
            pts = [(x, top), (x + cw - tip, top), (x + cw, top + h / 2), (x + cw - tip, top + h), (x, top + h)]
            if last:
                pts = [(x, top), (x + cw, top), (x + cw, top + h), (x, top + h)]
            if not first:
                pts.append((x + tip, top + h / 2))
            ramp = 0.45 + 0.55 * (k + 1) / len(steps)
            fill = p.accent2 if hl == k else p.tint(p.accent, ramp, p.surface)
            ink = p.ink_on(fill)
            inner = cw - tip - (tip if not first else SPACE["m"]) - SPACE["s"]
            lx = x + (tip + SPACE["s"] if not first else SPACE["l"])
            with part(c, "item", k, step=k):
                c.polygon(pts, fill=fill)
                c.text(lx, top + h / 2 - 4, f"{k + 1:02d}", TYPE["caption"], ink, 600)
                c.text(lx, top + h / 2 + TYPE["body"] * 0.95, ctx.trunc(s["title"], inner, TYPE["body"], 600),
                       TYPE["body"], ink, 600)
                y = top + h + sp(ctx, "m")
                if s.get("detail"):
                    y = text_block(ctx, lx, y, s["detail"], cw - 2 * tip, TYPE["small"], p.text2, 400, 5)
            bottoms.append(y)
        ctx.y = max(bottoms) + sp(ctx, "l")
    ctx.y -= sp(ctx, "l")
    return ""


@_v("steps", "loop")
def _steps_loop(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    steps = d["steps"]
    hl = emph_index(d, [s["title"] for s in steps])
    n = len(steps)
    lab_w = min(260.0, ctx.width * 0.26)
    R = min((ctx.width - 2 * lab_w) / 2 - SPACE["xl"], 120.0 + 14 * n)
    R = max(R, 110.0)
    top = ctx.y + T.line_height(TYPE["lead"]) * 2 + T.line_height(TYPE["small"]) * 2 + SPACE["l"]
    cx, cy = ctx.x0 + ctx.width / 2, top + R
    r = 20
    pts = [(cx + R * math.sin(2 * math.pi * i / n), cy - R * math.cos(2 * math.pi * i / n)) for i in range(n)]
    gap_a = (r + 6) / R
    for i in range(n):
        a0 = 2 * math.pi * i / n + gap_a
        a1 = 2 * math.pi * (i + 1) / n - gap_a
        arc = [(cx + R * math.sin(a0 + (a1 - a0) * t / 16), cy - R * math.cos(a0 + (a1 - a0) * t / 16))
               for t in range(17)]
        with part(c, "edge", i, step=i + 0.5):
            c.polyline(arc[:-1], p.border, 2.5, cap="round")
            c.arrow_head(arc[-1], arc[-3], 10, p.muted)
    lowest = cy + R
    for i, (sx, sy) in enumerate(pts):
        s = steps[i]
        side = math.sin(2 * math.pi * i / n)
        with part(c, "item", i, step=i):
            ctx.badge_number(sx, sy, r, i + 1, fill=p.accent if hl in (None, i) else p.muted)
            if abs(side) < 0.2:
                tl = ctx.wrap(s["title"], lab_w, TYPE["lead"], 600, 2)
                dl = ctx.wrap(s.get("detail") or "", lab_w, TYPE["small"], 400, 2) if s.get("detail") else []
                bh = len(tl) * T.line_height(TYPE["lead"]) + len(dl) * T.line_height(TYPE["small"])
                ty = sy - r - SPACE["s"] - bh if sy < cy else sy + r + SPACE["s"]
                yy = c.lines(sx, ty, tl, TYPE["lead"], p.text, 600, "middle")
                yy = c.lines(sx, yy, dl, TYPE["small"], p.text2, 400, "middle")
            else:
                anchor = "start" if side > 0 else "end"
                lx = sx + (r + SPACE["m"]) * (1 if side > 0 else -1)
                yy = text_block(ctx, lx, sy - T.line_height(TYPE["lead"]) / 2, s["title"], lab_w, TYPE["lead"], p.text,
                                600, 2, anchor=anchor)
                if s.get("detail"):
                    yy = text_block(ctx, lx, yy, s["detail"], lab_w, TYPE["small"], p.text2, 400, 3, anchor=anchor)
            lowest = max(lowest, yy)
    ctx.y = lowest
    return ""


# ── timeline ──────────────────────────────────────────────────────────────

@_v("timeline", "axis")
def _timeline_axis(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    events = d["events"]
    hl = emph_index(d, [e["title"] for e in events])
    n = len(events)
    col = ctx.width / n
    inner = col - SPACE["m"]
    top = ctx.y
    date_lines = [ctx.wrap(e.get("date", ""), inner, TYPE["small"], 600, 2) for e in events]
    date_h = max(len(dl) for dl in date_lines) * T.line_height(TYPE["small"])
    axis_y = top + date_h + sp(ctx, "m") + 8
    for i in range(n - 1):
        with part(c, "edge", i, step=i + 0.5):
            c.line(ctx.x0 + col * i + col / 2, axis_y, ctx.x0 + col * (i + 1) + col / 2, axis_y, p.border, 2)
    bottoms = []
    for i, e in enumerate(events):
        cx = ctx.x0 + col * i + col / 2
        with part(c, "item", i, step=i):
            c.lines(cx, top, date_lines[i], TYPE["small"], p.accent, 600, anchor="middle")
            c.circle(cx, axis_y, 11 if hl == i else 8, fill=p.accent, stroke=p.bg, sw=3)
            y = text_block(ctx, cx, axis_y + sp(ctx, "l"), e["title"], inner, TYPE["body"], p.text, 600, 3,
                           anchor="middle")
            if e.get("detail"):
                y = text_block(ctx, cx, y + SPACE["xs"], e["detail"], inner, TYPE["small"], p.text2, 400, 5,
                               anchor="middle")
        bottoms.append(y)
    ctx.y = max(bottoms)
    return ""


@_v("timeline", "vertical")
def _timeline_vertical(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    events = d["events"]
    hl = emph_index(d, [e["title"] for e in events])
    widest = max(ctx.measure(T.clean(e.get("date", "")), TYPE["small"], 600) for e in events)
    date_w = min(max(widest, 60), ctx.width * 0.24)
    axis_x = ctx.x0 + date_w + sp(ctx, "l")
    text_x = axis_x + sp(ctx, "l")
    text_w = ctx.x0 + ctx.width - text_x
    y = ctx.y
    dots = []
    start = len(c.shapes)
    shift = baseline(0, T.line_height(TYPE["body"]), TYPE["body"]) - baseline(0, T.line_height(TYPE["small"]),
                                                                              TYPE["small"])
    for i, e in enumerate(events):
        dl = ctx.wrap(e.get("date", ""), date_w, TYPE["small"], 600, 2)
        with part(c, "item", i, step=i):
            c.lines(axis_x - sp(ctx, "l"), y + shift, dl, TYPE["small"], p.accent, 600, anchor="end")
            dot_y = y + T.line_height(TYPE["body"]) / 2
            c.circle(axis_x, dot_y, 10 if hl == i else 7, fill=p.accent, stroke=p.bg, sw=3)
            dots.append(dot_y)
            ty = text_block(ctx, text_x, y, e["title"], text_w, TYPE["body"], p.text, 600, 2)
            if e.get("detail"):
                ty = text_block(ctx, text_x, ty + 2, e["detail"], text_w, TYPE["small"], p.text2, 400, 3)
        y = max(ty, y + T.line_height(TYPE["small"]) * len(dl)) + sp(ctx, "l")
    under(ctx, start, *[tag(vline(ctx, axis_x, a, b, p.border, 2), register(c, "edge", i, step=i + 0.5))
                        for i, (a, b) in enumerate(zip(dots, dots[1:])) if b != a])
    ctx.y = y - sp(ctx, "l")
    return ""


@_v("timeline", "alternate")
def _timeline_alternate(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    events = d["events"]
    hl = emph_index(d, [e["title"] for e in events])
    n = len(events)
    col = ctx.width / n
    inner = min(col * 1.8, ctx.width / 2) - SPACE["m"]

    def block_h(e):
        h = T.line_height(TYPE["small"]) + SPACE["xs"]
        h += len(ctx.wrap(e["title"], inner, TYPE["body"], 600, 2)) * T.line_height(TYPE["body"])
        if e.get("detail"):
            h += SPACE["xs"] + len(ctx.wrap(e["detail"], inner, TYPE["small"], 400, 3)) * T.line_height(TYPE["small"])
        return h
    up_h = max((block_h(e) for i, e in enumerate(events) if i % 2 == 0), default=0)
    down_h = max((block_h(e) for i, e in enumerate(events) if i % 2 == 1), default=0)
    stem = sp(ctx, "l")
    axis_y = ctx.y + up_h + stem
    xs = [ctx.x0 + col * i + col / 2 for i in range(n)]
    txs = [min(max(x, ctx.x0 + inner / 2), ctx.x0 + ctx.width - inner / 2) for x in xs]
    for i in range(n - 1):
        with part(c, "edge", i, step=i + 0.5):
            c.line(xs[i], axis_y, xs[i + 1], axis_y, p.border, 2)
    for i, e in enumerate(events):
        x = xs[i]
        above = i % 2 == 0
        bh = block_h(e)
        with part(c, "item", i, step=i):
            c.line(x, axis_y + (-stem if above else stem) * 0.8, x, axis_y, p.border, 1.5)
            c.circle(x, axis_y, 10 if hl == i else 7, fill=p.accent, stroke=p.bg, sw=3)
            y = axis_y - stem - bh if above else axis_y + stem
            tx = txs[i]
            y = one_line(ctx, tx, y, e.get("date", ""), inner, TYPE["small"], p.accent, 600, "middle") + SPACE["xs"]
            y = text_block(ctx, tx, y, e["title"], inner, TYPE["body"], p.text, 600, 2, anchor="middle")
            if e.get("detail"):
                text_block(ctx, tx, y + SPACE["xs"], e["detail"], inner, TYPE["small"], p.text2, 400, 3, anchor="middle")
    ctx.y = axis_y + stem + down_h
    return ""


# ── breakdown ─────────────────────────────────────────────────────────────

def _shares(d: Dict) -> Tuple[List[Dict], float]:
    parts = sort_by(d["parts"], d.get("order"))
    total = sum(x["value"] for x in parts)
    if d.get("total") and d["total"] > total:
        parts = parts + [{"label": "Other", "value": d["total"] - total, "_rest": True}]
        total = d["total"]
    return parts, total or 1.0


def _part_colour(ctx: Ctx, i: int, part_: Dict, hl: Optional[int]) -> str:
    p = ctx.p
    base = p.grid if part_.get("_rest") else p.s(i)
    return base if hl is None or hl == i else p.tint(base, 0.35, p.surface)


def _legend(ctx: Ctx, x, y, w, parts, total, d, hl, cols=1) -> float:
    c, p = ctx.canvas, ctx.p
    size = TYPE["body"]
    lh = T.line_height(size) + sp(ctx, "s")
    col_w = min(w / cols, 440.0)
    rows = math.ceil(len(parts) / cols)
    for i, pt in enumerate(parts):
        cx = x + (i // rows) * col_w
        yy = y + (i % rows) * lh
        mid = yy + lh / 2
        with part(c, "slice", i, step=i):
            c.rect(cx, mid - 6, 12, 12, fill=_part_colour(ctx, i, pt, hl), r=3)
            pct = f"{pt['value'] / total * 100:.0f}%"
            vtxt = fmt(d, pt["value"])
            right = cx + col_w - SPACE["l"]
            c.text(right, mid + size * 0.35, pct, size, p.text, 600, "end")
            vw = ctx.measure(pct, size, 600) + SPACE["m"]
            if vtxt and vtxt != pct:
                c.text(right - vw, mid + size * 0.35, vtxt, size, p.muted, 400, "end")
                vw += ctx.measure(vtxt, size, 400) + SPACE["m"]
            c.text(cx + 22, mid + size * 0.35, ctx.trunc(pt["label"], col_w - 22 - vw - SPACE["l"], size), size,
                   p.text2, 400)
    return y + rows * lh


@_v("breakdown", "bar")
def _breakdown_bar(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    parts, total = _shares(d)
    hl = emph_index(d, [x["label"] for x in parts])
    x, w = ctx.x0, ctx.width
    h = 44
    y = ctx.y
    cx = x
    for i, pt in enumerate(parts):
        sw = w * pt["value"] / total
        fill = _part_colour(ctx, i, pt, hl)
        with part(c, "slice", i, step=i):
            c.rect(cx, y, max(0.0, sw - 2), h, fill=fill, r=4)
            pct = f"{pt['value'] / total * 100:.0f}%"
            if sw > ctx.measure(pct, TYPE["small"], 600) + 16:
                c.text(cx + sw / 2 - 1, y + h / 2 + TYPE["small"] * 0.35, pct, TYPE["small"], p.ink_on(fill), 600,
                       "middle")
        cx += sw
    y += h + sp(ctx, "l")
    ctx.y = _legend(ctx, x, y, w, parts, total, d, hl, cols=2 if len(parts) > 3 else 1)
    return ""


@_v("breakdown", "donut")
def _breakdown_donut(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    parts, total = _shares(d)
    hl = emph_index(d, [x["label"] for x in parts])
    x, w = ctx.x0, ctx.width
    lh = T.line_height(TYPE["body"]) + sp(ctx, "s")
    dia = min(320.0, w * 0.4, max(220.0, lh * len(parts) + 40))
    r = dia / 2
    top = ctx.y
    cx, cy = x + r, top + r
    a = 0.0
    gap = 2.0 / r
    for i, pt in enumerate(parts):
        sweep = pt["value"] / total * 2 * math.pi
        with part(c, "slice", i, step=i, grow="radial", centre=(cx, cy)):
            c.wedge(cx, cy, r, r * 0.62, a + gap / 2, max(a + gap / 2 + 0.002, a + sweep - gap / 2),
                    _part_colour(ctx, i, pt, hl))
        a += sweep
    lead = hl if hl is not None else max(range(len(parts)), key=lambda i: parts[i]["value"])
    shown = f"{parts[lead]['value'] / total * 100:.0f}%"
    vs, vl = ctx.fit(shown, r * 1.1, 1, (TYPE["h1"], TYPE["h2"], TYPE["h3"]), 600)
    c.text(cx, cy + vs * 0.1, vl[0] if vl else "", vs, p.text, 600, "middle")
    c.text(cx, cy + vs * 0.1 + T.line_height(TYPE["caption"]) + 2, ctx.trunc(parts[lead]["label"], r * 1.1,
           TYPE["caption"]), TYPE["caption"], p.muted, 400, "middle")
    lx = x + dia + SPACE["xxl"]
    legend_top = cy - len(parts) * lh / 2
    bottom = _legend(ctx, lx, legend_top, x + w - lx, parts, total, d, hl)
    ctx.y = max(top + dia, bottom)
    return ""


@_v("breakdown", "waffle")
def _breakdown_waffle(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    parts, total = _shares(d)
    hl = emph_index(d, [x["label"] for x in parts])
    raw = [pt["value"] / total * 100 for pt in parts]
    counts = [int(v) for v in raw]
    for i in sorted(range(len(raw)), key=lambda i: -(raw[i] - counts[i]))[:100 - sum(counts)]:
        counts[i] += 1
    x, w = ctx.x0, ctx.width
    side = min(360.0, w * 0.42)
    cell = side / 10
    top = ctx.y
    k = 0
    owner = [i for i, n in enumerate(counts) for _ in range(n)]
    for row in range(10):
        for colm in range(10):
            i = owner[k] if k < len(owner) else len(parts) - 1
            with part(c, "slice", i, step=i):
                c.rect(x + colm * cell + 1.5, top + row * cell + 1.5, cell - 3, cell - 3,
                       fill=_part_colour(ctx, i, parts[i], hl), r=3)
            k += 1
    lx = x + side + SPACE["xxl"]
    lh = T.line_height(TYPE["body"]) + sp(ctx, "s")
    bottom = _legend(ctx, lx, top + side / 2 - len(parts) * lh / 2, x + w - lx, parts, total, d, hl)
    c.text(lx, baseline(bottom + SPACE["s"], T.line_height(TYPE["caption"]), TYPE["caption"]), "one square = 1%",
           TYPE["caption"], p.muted, 400)
    ctx.y = max(top + side, bottom + T.line_height(TYPE["caption"]) + SPACE["s"])
    return ""


@_v("breakdown", "list")
def _breakdown_list(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    parts, total = _shares(d)
    hl = emph_index(d, [x["label"] for x in parts])
    top_share = max(pt["value"] for pt in parts) / total
    x, w = ctx.x0, ctx.width
    y = ctx.y
    for i, pt in enumerate(parts):
        share = pt["value"] / total
        with part(c, "slice", i, step=i):
            yy = one_line(ctx, x, y, pt["label"], w * 0.6, TYPE["body"], p.text if hl in (None, i) else p.text2,
                          600 if hl == i else 400)
            right = f"{share * 100:.0f}%"
            vtxt = fmt(d, pt["value"])
            c.text(x + w, baseline(y, T.line_height(TYPE["body"]), TYPE["body"]), right, TYPE["body"], p.text, 600,
                   "end")
            if vtxt and vtxt != right:
                c.text(x + w - ctx.measure(right, TYPE["body"], 600) - SPACE["m"],
                       baseline(y, T.line_height(TYPE["body"]), TYPE["body"]), vtxt, TYPE["body"], p.muted, 400, "end")
            c.rect(x, yy + 2, w, 6, fill=p.surface_alt, r=3)
            c.rect(x, yy + 2, max(6.0, w * share / top_share), 6, fill=_part_colour(ctx, i, pt, hl), r=3)
        y = yy + 8 + sp(ctx, "m")
    ctx.y = y - sp(ctx, "m")
    return ""


# ── trend ─────────────────────────────────────────────────────────────────

def _note_index(d: Dict, at: Any) -> Optional[int]:
    xs = [str(v) for v in d.get("x") or []]
    s = str(at).strip()
    if s in xs:
        return xs.index(s)
    n = _num(at)
    if n is not None and float(n).is_integer() and 1 <= n <= len(d["values"]):
        return int(n) - 1
    return None


def _chart(ctx: Ctx, d: Dict, x, y, w, h, callouts: bool) -> float:
    """Line + area with first / last x labels and note markers; returns bottom (labels included)."""
    c, p = ctx.canvas, ctx.p
    vals = [v for v in d["values"]]
    clean = [v for v in vals if v is not None]
    lo, hi = min(clean), max(clean)
    span = (hi - lo) or 1.0
    lo -= span * 0.08
    hi += span * 0.08
    n = len(vals)
    pts = [(x + w * i / max(1, n - 1), y + h - ((v if v is not None else lo) - lo) / (hi - lo) * h)
           for i, v in enumerate(vals)]
    for k in range(4):
        gy = y + h * k / 3
        c.line(x, gy, x + w, gy, p.grid, 1)
    with part(c, "series", 0, step=0, grow="x"):
        c.polygon(pts + [(x + w, y + h), (x, y + h)], fill=p.tint(p.s(0), 0.16, p.surface))
        c.polyline(pts, p.s(0), 2.5, cap="round")
        c.circle(pts[-1][0], pts[-1][1], 5, fill=p.s(0), stroke=p.surface, sw=2)
    xs = [str(v) for v in d.get("x") or []]
    bottom = y + h
    if xs:
        size = TYPE["caption"]
        ly = baseline(y + h + SPACE["xs"], T.line_height(size), size)
        c.text(x, ly, ctx.trunc(xs[0], w / 3, size), size, p.muted, 400)
        if len(xs) >= n:
            c.text(x + w, ly, ctx.trunc(xs[n - 1], w / 3, size), size, p.muted, 400, "end")
        bottom = y + h + SPACE["xs"] + T.line_height(size)
    for k, note in enumerate(d.get("notes") or []):
        i = _note_index(d, note["at"])
        if i is None:
            continue
        px_, py_ = pts[i]
        with part(c, "point", k, step=k + 1):
            c.line(px_, py_, px_, y + h, p.border, 1)
            c.circle(px_, py_, 6, fill=p.accent, stroke=p.surface, sw=2)
            if callouts:
                s = ctx.trunc(note["text"], w * 0.3, TYPE["small"], 600)
                tw = ctx.measure(s, TYPE["small"], 600) + 2 * SPACE["s"]
                bx = min(max(px_ - tw / 2, x), x + w - tw)
                by = max(y - 30, py_ - 58)
                c.line(px_, by + 26, px_, py_ - 6, p.accent, 1.5)
                c.rect(bx, by, tw, 26, fill=p.accent, r=6)
                c.text(bx + tw / 2, by + 18, s, TYPE["small"], p.ink_on(p.accent), 600, "middle")
    return bottom


def _trend_value(d: Dict) -> str:
    if d.get("value"):
        return d["value"]
    last = [v for v in d["values"] if v is not None][-1]
    return fmt(d, last)


@_v("trend", "headline")
def _trend_headline(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, P = ctx.x0, ctx.width, pad(ctx)
    start, top = len(c.shapes), ctx.y
    y = top + P
    if d.get("label"):
        y = caps(ctx, x + P, y, d["label"], w - 2 * P, p.text2)
    y = value_text(ctx, x + P, y + SPACE["xs"], _trend_value(d), (w - 2 * P) * 0.6, BIG)
    y = delta_row(ctx, x + P, y + SPACE["s"], d.get("delta", ""), d.get("delta_label", ""), d.get("good", "up"),
                  TYPE["lead"], w - 2 * P)
    y = _chart(ctx, d, x + P, y + sp(ctx, "l"), w - 2 * P, max(160.0, w * 0.22), callouts=False)
    for k, note in enumerate(d.get("notes") or []):
        y = one_line(ctx, x + P, y + SPACE["xs"], f"{note['at']}: {note['text']}", w - 2 * P, TYPE["small"], p.text2)
    y += P
    under(ctx, start, panel(ctx, x, top, w, y - top))
    ctx.y = y
    return ""


@_v("trend", "chart")
def _trend_chart(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, P = ctx.x0, ctx.width, pad(ctx)
    start, top = len(c.shapes), ctx.y
    hy = top + P
    vs = value_text(ctx, x + P, hy, _trend_value(d), w * 0.3, (TYPE["h1"], TYPE["h2"]))
    if d.get("label"):
        one_line(ctx, x + P, vs, d["label"], w * 0.3, TYPE["small"], p.muted)
    if d.get("delta") or d.get("delta_label"):
        delta_row(ctx, x + w - P, hy, d.get("delta", ""), d.get("delta_label", ""), d.get("good", "up"),
                  TYPE["body"], w * 0.4, anchor="end")
    y = _chart(ctx, d, x + P, vs + T.line_height(TYPE["small"]) + sp(ctx, "xl"), w - 2 * P, max(220.0, w * 0.3),
               callouts=True)
    y += P
    under(ctx, start, panel(ctx, x, top, w, y - top))
    ctx.y = y
    return ""


@_v("trend", "side")
def _trend_side(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, P = ctx.x0, ctx.width, pad(ctx)
    start, top = len(c.shapes), ctx.y
    cw = (w - 2 * P) * 0.62
    gap = sp(ctx, "xl")
    rw = w - 2 * P - cw - gap
    chart_x, col_x = (x + P, x + P + cw + gap) if not d.get("flip") else (x + P + rw + gap, x + P)
    ch = max(200.0, cw * 0.45)
    cb = _chart(ctx, d, chart_x, top + P + 10, cw, ch, callouts=False)
    y = top + P
    if d.get("label"):
        y = caps(ctx, col_x, y, d["label"], rw, p.text2)
    y = value_text(ctx, col_x, y + SPACE["xs"], _trend_value(d), rw, BIG)
    y = delta_row(ctx, col_x, y + SPACE["s"], d.get("delta", ""), d.get("delta_label", ""), d.get("good", "up"),
                  TYPE["body"], rw)
    for note in d.get("notes") or []:
        y += sp(ctx, "m")
        y = one_line(ctx, col_x, y, str(note["at"]), rw, TYPE["caption"], p.accent, 600)
        y = text_block(ctx, col_x, y, note["text"], rw, TYPE["small"], p.text2, 400, 2)
    bottom = max(cb, y) + P
    under(ctx, start, panel(ctx, x, top, w, bottom - top))
    ctx.y = bottom
    return ""


# ── change (before / after) ───────────────────────────────────────────────

def _side(ctx: Ctx, s: Dict, x, y, w, title: str, accent: bool, sizes) -> float:
    p = ctx.p
    y = caps(ctx, x, y, s.get("label") or title, w, p.accent if accent else p.muted)
    if s.get("value"):
        y = value_text(ctx, x, y + SPACE["xs"], s["value"], w, sizes, color=p.text if accent else p.text2)
    for it in s.get("items") or []:
        y += SPACE["xs"]
        mid = y + T.line_height(TYPE["body"]) / 2
        ctx.canvas.circle(x + 4, mid, 3, fill=p.accent if accent else p.muted)
        y = text_block(ctx, x + 16, y, it, w - 16, TYPE["body"], p.text if accent else p.text2, 400, 2)
    return y


@_v("change", "columns")
def _change_columns(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    mid = 120.0
    col = (ctx.width - mid) / 2
    top, start = ctx.y, len(c.shapes)
    sides = [("before", "Before", False), ("after", "After", True)]
    if d.get("flip"):
        sides.reverse()
    bottoms = []
    for i, (key, title, acc) in enumerate(sides):
        x = ctx.x0 + i * (col + mid)
        with part(c, "item", key, step=0 if key == "before" else 1):
            bottoms.append(_side(ctx, d[key], x + P, top + P, col - 2 * P, title, acc, BIG))
    h = max(bottoms) + P - top
    shapes = [tag(panel(ctx, ctx.x0 + i * (col + mid), top, col, h, accent=acc), f"item:{key}")
              for i, (key, _t, acc) in enumerate(sides)]
    under(ctx, start, *shapes)
    ay = top + h / 2
    ax0, ax1 = ctx.x0 + col + 14, ctx.x0 + col + mid - 14
    if d.get("flip"):
        ax0, ax1 = ax1, ax0
    with part(c, "edge", 0, step=0.5):
        arrow(ctx, ax0, ay, ax1, ay, p.accent, 3, 14)
        if d.get("change"):
            pill(ctx, ctx.x0 + col + mid / 2, ay - 30, ctx.trunc(d["change"], mid + 40, TYPE["small"], 600),
                 TYPE["small"], delta_color(ctx, d["change"], d.get("good", "up")))
    ctx.y = top + h
    return ""


@_v("change", "stacked")
def _change_stacked(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    with part(c, "item", "before", step=0):
        b = _side(ctx, d["before"], x + P, top + P, w - 2 * P, "Before", False, MID)
    bh = b + P - top
    under(ctx, start, tag(panel(ctx, x, top, w, bh, fill=p.surface_alt), "item:before"))
    gap = 64.0
    ay0 = top + bh + 8
    with part(c, "edge", 0, step=0.5):
        arrow(ctx, x + w / 2, ay0, x + w / 2, ay0 + gap - 16, p.accent, 3, 14)
        if d.get("change"):
            cw_ = ctx.measure(d["change"], TYPE["small"], 600) + 2 * SPACE["m"]
            pill(ctx, x + w / 2 + cw_ / 2 + SPACE["l"], ay0 + gap / 2 - 4, d["change"], TYPE["small"],
                 delta_color(ctx, d["change"], d.get("good", "up")))
    t2 = top + bh + gap
    s2 = len(c.shapes)
    with part(c, "item", "after", step=1):
        a = _side(ctx, d["after"], x + P, t2 + P, w - 2 * P, "After", True, BIG)
    under(ctx, s2, tag(panel(ctx, x, t2, w, a + P - t2, accent=True), "item:after"))
    ctx.y = a + P
    return ""


@_v("change", "delta")
def _change_delta(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, P = ctx.x0, ctx.width, pad(ctx) * 1.5
    top, start = ctx.y, len(c.shapes)
    cx = x + w / 2
    hero = d.get("change") or d["after"].get("value") or ""
    color = delta_color(ctx, d.get("change", ""), d.get("good", "up")) if d.get("change") else p.text
    y = value_text(ctx, cx, top + P, hero, w - 2 * P, (TYPE["hero"] + 24,) + HERO, color=color, anchor="middle")
    bv, av = d["before"].get("value") or d["before"].get("label") or "", d["after"].get("value") or d["after"].get(
        "label") or ""
    size = TYPE["h2"]
    bw, aw = ctx.measure(bv, size, 400), ctx.measure(av, size, 600)
    total = bw + aw + 80
    lx = cx - total / 2
    ly = y + sp(ctx, "m")
    base = baseline(ly, T.line_height(size), size)
    with part(c, "item", "before", step=0):
        c.text(lx, base, bv, size, p.muted, 400)
    with part(c, "edge", 0, step=0.5):
        arrow(ctx, lx + bw + 18, base - size * 0.35, lx + bw + 62, base - size * 0.35, p.accent, 2.5, 11)
    with part(c, "item", "after", step=1):
        c.text(lx + bw + 80, base, av, size, p.text, 600)
    y = ly + T.line_height(size)
    labels = (d["before"].get("label") or "Before", d["after"].get("label") or "After")
    c.text(lx + bw / 2, baseline(y, T.line_height(TYPE["caption"]), TYPE["caption"]), labels[0].upper(),
           TYPE["caption"], p.muted, 600, "middle")
    c.text(lx + bw + 80 + aw / 2, baseline(y, T.line_height(TYPE["caption"]), TYPE["caption"]), labels[1].upper(),
           TYPE["caption"], p.accent, 600, "middle")
    y += T.line_height(TYPE["caption"])
    if d["before"].get("items") or d["after"].get("items"):
        y += sp(ctx, "l")
        col = (w - 2 * P - SPACE["xl"]) / 2
        b1 = y
        for k, (key, acc) in enumerate((("before", False), ("after", True))):
            yy = y
            for it in d[key].get("items") or []:
                yy = text_block(ctx, x + w / 4 + k * w / 2, yy, it, col, TYPE["body"],
                                p.text if acc else p.text2, 400, 2, anchor="middle") + SPACE["xs"]
            b1 = max(b1, yy)
        y = b1
        under(ctx, start, vline(ctx, x + w / 2, ly + T.line_height(size) + T.line_height(TYPE["caption"])
                                + sp(ctx, "l"), y, p.grid))
    y += P
    under(ctx, start, panel(ctx, x, top, w, y - top))
    ctx.y = y
    return ""


# ── tradeoff ──────────────────────────────────────────────────────────────

def _verdict_box(ctx: Ctx, d: Dict, y: float, size=None) -> float:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    s0 = len(c.shapes)
    pid = register(c, "item", "verdict", step=1000)
    inner = ctx.width - 2 * P - 6
    yy = y + P
    with part(c, "item", "verdict"):
        yy = caps(ctx, ctx.x0 + P + 6, yy, d.get("verdict_label") or "Verdict", inner, p.accent) + SPACE["xs"]
        yy = text_block(ctx, ctx.x0 + P + 6, yy, d["verdict"], inner, size or TYPE["lead"], p.text, 400, 4)
    yy += P
    under(ctx, s0, tag(panel(ctx, ctx.x0, y, ctx.width, yy - y), pid),
          tag(_rect(ctx.x0, y, 6, yy - y, p.accent, r=3, corners=(True, False, False, True)), pid))
    return yy


def _pc_head(ctx: Ctx, x, y, w, label, color, plus: bool) -> float:
    c, p = ctx.canvas, ctx.p
    c.circle(x + 14, y + 14, 14, fill=p.tint(color, 0.18))
    (ctx.icon_plus if plus else ctx.icon_dash)(x + 14, y + 14, 16, color, 2.4)
    c.text(x + 28 + SPACE["m"], baseline(y, 28, TYPE["h3"]), ctx.trunc(label, w - 44, TYPE["h3"], 600), TYPE["h3"],
           p.text, 600)
    return y + 28


def _pc_item(ctx: Ctx, x, y, w, text, pro: bool, size=None) -> float:
    p = ctx.p
    size = size or TYPE["body"]
    mid = y + T.line_height(size) / 2
    (ctx.icon_check if pro else ctx.icon_cross)(x + 8, mid, 14, p.good if pro else p.bad, 2)
    return text_block(ctx, x + 28, y, text, w - 28, size, p.text2, 400, 4)


@_v("tradeoff", "columns")
def _tradeoff_columns(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    gap, P = sp(ctx, "l"), pad(ctx)
    col = (ctx.width - gap) / 2
    inner = col - 2 * P
    top, start = ctx.y, len(c.shapes)
    sides = [("pros", d.get("pros_label") or "Pros", p.good, True), ("cons", d.get("cons_label") or "Cons", p.bad, False)]
    if d.get("flip"):
        sides.reverse()
    bottoms = []
    for i, (key, label, color, pro) in enumerate(sides):
        x = ctx.x0 + i * (col + gap)
        with part(c, "head", key, step=0):
            y = _pc_head(ctx, x + P, top + P, inner, label, color, pro) + sp(ctx, "m")
            c.line(x + P, y, x + col - P, y, p.border, 1)
        y += sp(ctx, "m")
        for j, item in enumerate(d[key]):
            with part(c, "item", f"{key}{j}", step=1 + j + 0.5 * i):
                y = _pc_item(ctx, x + P, y, inner, item, pro) + sp(ctx, "s")
        bottoms.append(y - sp(ctx, "s") + P)
    h = max(bottoms) - top
    under(ctx, start, *[tag(panel(ctx, ctx.x0 + i * (col + gap), top, col, h), f"head:{key}")
                        for i, (key, *_r) in enumerate(sides)])
    ctx.y = top + h
    if d.get("verdict"):
        ctx.y = _verdict_box(ctx, d, ctx.y + sp(ctx, "l"))
    return ""


@_v("tradeoff", "ledger")
def _tradeoff_ledger(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    col = (w - 2 * P) / 2
    top, start = ctx.y, len(c.shapes)
    left, right = ("pros", "cons") if not d.get("flip") else ("cons", "pros")
    labels = {"pros": d.get("pros_label") or "Pros", "cons": d.get("cons_label") or "Cons"}
    colors = {"pros": p.good, "cons": p.bad}
    y = top + P
    for k, key in enumerate((left, right)):
        with part(c, "head", key, step=0):
            _pc_head(ctx, x + P + k * col + (SPACE["m"] if k else 0), y, col - SPACE["m"], labels[key], colors[key],
                     key == "pros")
    y += 28 + sp(ctx, "m")
    rules = [hline(ctx, x + P, x + w - P, y, p.border)]
    rows = max(len(d["pros"]), len(d["cons"]))
    for j in range(rows):
        yy = y + sp(ctx, "s")
        bottoms = [yy + T.line_height(TYPE["body"])]
        for k, key in enumerate((left, right)):
            items = d[key]
            if j < len(items):
                with part(c, "item", f"{key}{j}", step=1 + j + 0.5 * k):
                    bottoms.append(_pc_item(ctx, x + P + k * col + (SPACE["m"] if k else 0), yy, col - SPACE["m"],
                                            items[j], key == "pros"))
        y = max(bottoms) + sp(ctx, "s")
        rules.append(hline(ctx, x + P, x + w - P, y, p.grid))
    rule_end = y
    if d.get("verdict"):
        y += sp(ctx, "m")
        with part(c, "item", "verdict", step=1000):
            y = caps(ctx, x + P, y, d.get("verdict_label") or "Verdict", w - 2 * P, p.accent) + SPACE["xs"]
            y = text_block(ctx, x + P, y, d["verdict"], w - 2 * P, TYPE["lead"], p.text, 600, 3)
    y += P
    under(ctx, start, panel(ctx, x, top, w, y - top), vline(ctx, x + w / 2, top + P, rule_end, p.grid),
          *(rules if d.get("verdict") else rules[:-1]))
    ctx.y = y
    return ""


@_v("tradeoff", "verdict")
def _tradeoff_verdict(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    with part(c, "item", "verdict", step=0):
        y = caps(ctx, x + P, top + P, d.get("verdict_label") or "Verdict", w - 2 * P, p.accent) + SPACE["xs"]
        y = head_text(ctx, x + P, y, d["verdict"], w - 2 * P, (TYPE["h1"], 30, TYPE["h2"], TYPE["h3"]), 3)
    y += sp(ctx, "l")
    rule_y = y
    y += sp(ctx, "m")
    col = (w - 2 * P - SPACE["xl"]) / 2
    bottoms = []
    for k, key in enumerate(("pros", "cons") if not d.get("flip") else ("cons", "pros")):
        xx = x + P + k * (col + SPACE["xl"])
        yy = caps(ctx, xx, y, d.get(f"{key}_label") or key.capitalize(), col, p.good if key == "pros" else p.bad,
                  TYPE["caption"]) + SPACE["xs"]
        for j, it in enumerate(d[key]):
            with part(c, "item", f"{key}{j}", step=1 + j + 0.5 * k):
                yy = _pc_item(ctx, xx, yy, col, it, key == "pros", TYPE["small"]) + SPACE["xs"]
        bottoms.append(yy)
    y = max(bottoms) + P
    under(ctx, start, panel(ctx, x, top, w, y - top), hline(ctx, x + P, x + w - P, rule_y))
    ctx.y = y
    return ""


@_v("tradeoff", "stacked")
def _tradeoff_stacked(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    y = top + P
    rules = []
    for k, key in enumerate(("pros", "cons") if not d.get("flip") else ("cons", "pros")):
        if k:
            y += sp(ctx, "m")
            rules.append(hline(ctx, x + P, x + w - P, y))
            y += sp(ctx, "m")
        with part(c, "head", key, step=0):
            y = _pc_head(ctx, x + P, y, w - 2 * P, d.get(f"{key}_label") or key.capitalize(),
                         p.good if key == "pros" else p.bad, key == "pros") + sp(ctx, "m")
        for j, it in enumerate(d[key]):
            with part(c, "item", f"{key}{j}", step=1 + j + 0.5 * k):
                y = _pc_item(ctx, x + P, y, w - 2 * P, it, key == "pros") + sp(ctx, "s")
    y += P - sp(ctx, "s")
    under(ctx, start, panel(ctx, x, top, w, y - top), *rules)
    ctx.y = y
    if d.get("verdict"):
        ctx.y = _verdict_box(ctx, d, ctx.y + sp(ctx, "l"))
    return ""


# ── definition ────────────────────────────────────────────────────────────

@_beat
def _examples(ctx: Ctx, x, y, w, d: Dict) -> float:
    c, p = ctx.canvas, ctx.p
    for ex in d.get("examples") or []:
        y += sp(ctx, "s")
        top = y
        y = text_block(ctx, x + 16, y, ex, w - 16, TYPE["body"], p.text2, 400, 3)
        c.rect(x, top + 2, 3, y - top - 4, fill=p.accent, r=1.5)
    if d.get("related"):
        y += sp(ctx, "m")
        y = chip_row(ctx, x, y, w, d["related"])
    return y


@_v("definition", "entry")
def _definition_entry(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w = ctx.x0, ctx.width
    y = head_text(ctx, x, ctx.y, d["term"], w, (TYPE["hero"], 64, TYPE["display"], 48, 40), 2, ratio=1.1)
    meta = "  ·  ".join(s for s in (d.get("kind", ""), d.get("pronunciation", "")) if s)
    if meta:
        y = one_line(ctx, x, y + SPACE["xs"], meta, w, TYPE["lead"], p.accent, 400)
    y += sp(ctx, "m")
    c.line(x, y, x + 64, y, p.accent, 3)
    y = text_block(ctx, x, y + sp(ctx, "m"), d["definition"], w * 0.86, TYPE["h3"], p.text, 400, 6,
                   lh=T.line_height(TYPE["h3"], 1.45))
    ctx.y = _examples(ctx, x, y + sp(ctx, "s"), w * 0.86, d)
    return ""


@_v("definition", "split")
def _definition_split(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    lw = (w - 2 * P) * 0.36
    gap = sp(ctx, "xl")
    rw = w - 2 * P - lw - gap
    y = head_text(ctx, x + P, top + P, d["term"], lw, (TYPE["display"], 48, 40, 34, 28), 3, ratio=1.1)
    for s in (d.get("kind"), d.get("pronunciation")):
        if s:
            y = one_line(ctx, x + P, y + SPACE["xs"], s, lw, TYPE["body"], p.accent)
    ry = text_block(ctx, x + P + lw + gap, top + P, d["definition"], rw, TYPE["lead"], p.text, 400, 8,
                    lh=T.line_height(TYPE["lead"], 1.5))
    ry = _examples(ctx, x + P + lw + gap, ry, rw, d)
    bottom = max(y, ry) + P
    under(ctx, start, panel(ctx, x, top, w, bottom - top), vline(ctx, x + P + lw + gap / 2, top + P, bottom - P))
    ctx.y = bottom
    return ""


@_v("definition", "glossary")
def _definition_glossary(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    terms = list(d.get("terms") or [])
    if d.get("term") and d.get("definition") and d["term"].lower() not in {t["term"].lower() for t in terms}:
        terms = [{"term": d["term"], "definition": d["definition"]}] + terms
    tw = min(w * 0.3, max(ctx.measure(t["term"], TYPE["lead"], 600) for t in terms) + SPACE["l"])
    top, start = ctx.y, len(c.shapes)
    y = top + sp(ctx, "s")
    rules = []
    for i, t in enumerate(terms):
        yy = y + sp(ctx, "m")
        with part(c, "item", i, step=i):
            b1 = text_block(ctx, x + P, yy, t["term"], tw - SPACE["m"], TYPE["lead"], p.text, 600, 2)
            b2 = text_block(ctx, x + P + tw, yy + 1, t["definition"], w - 2 * P - tw, TYPE["body"], p.text2, 400, 4)
        y = max(b1, b2) + sp(ctx, "m")
        if i < len(terms) - 1:
            rules.append(hline(ctx, x + P, x + w - P, y, p.grid))
    y += sp(ctx, "s")
    under(ctx, start, panel(ctx, x, top, w, y - top), *rules)
    ctx.y = y
    return ""


# ── quote ─────────────────────────────────────────────────────────────────

@_beat
def _attribution(ctx: Ctx, x, y, w, d: Dict, anchor="start", rule=True) -> float:
    c, p = ctx.canvas, ctx.p
    if not (d.get("author") or d.get("role")):
        return y
    if rule and anchor == "start":
        c.rect(x, y + T.line_height(TYPE["lead"]) / 2 - 1, 32, 2, fill=p.accent)
        x += 32 + SPACE["m"]
        w -= 32 + SPACE["m"]
    if d.get("author"):
        y = one_line(ctx, x, y, d["author"], w, TYPE["lead"], p.text, 600, anchor)
    if d.get("role"):
        y = text_block(ctx, x, y, d["role"], w, TYPE["body"], p.muted, 400, 2, anchor=anchor)
    return y


QUOTE_SIZES = (TYPE["h1"], 30, TYPE["h2"], 22, TYPE["h3"], TYPE["lead"])


@_v("quote", "mark")
def _quote_mark(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, top = ctx.x0, ctx.width, ctx.y
    c.text(x - 4, top + 104, "“", 144, p.accent, 600)
    size, lines = ctx.fit(d["quote"], w, 8, QUOTE_SIZES, 400)
    with beat(ctx):
        y = c.lines(x, top + 80 - SPACE["s"], lines, size, p.text, 400, lh=T.line_height(size, 1.35))
    ctx.y = _attribution(ctx, x, y + sp(ctx, "l"), w, d)
    return ""


@_v("quote", "centred")
def _quote_centred(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w = ctx.x0, ctx.width
    cx = x + w / 2
    y = ctx.y + sp(ctx, "m")
    c.line(cx - 40, y, cx + 40, y, p.accent, 3)
    size, lines = ctx.fit(d["quote"], w * 0.86, 8, QUOTE_SIZES, 400)
    with beat(ctx):
        y = c.lines(cx, y + sp(ctx, "xl"), lines, size, p.text, 400, "middle", T.line_height(size, 1.4))
    y = _attribution(ctx, cx, y + sp(ctx, "l"), w, d, anchor="middle")
    y += sp(ctx, "l")
    c.line(cx - 40, y, cx + 40, y, p.accent, 3)
    ctx.y = y + sp(ctx, "m")
    return ""


@_v("quote", "bar")
def _quote_bar(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w, top = ctx.x0, ctx.width, ctx.y
    size, lines = ctx.fit(d["quote"], w - 28, 12, (TYPE["h3"], TYPE["lead"], TYPE["body"]), 400)
    with beat(ctx):
        y = c.lines(x + 28, top, lines, size, p.text, 400, lh=T.line_height(size, 1.5))
    who = ", ".join(s for s in (d.get("author", ""), d.get("role", "")) if s)
    if who:
        y = one_line(ctx, x + 28, y + sp(ctx, "s"), "— " + who, w - 28, TYPE["body"], p.text2, 600)
    c.rect(x, top, 5, y - top, fill=p.accent, r=2.5)
    ctx.y = y
    return ""


@_v("quote", "profile")
def _quote_profile(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    lw = min(260.0, w * 0.3)
    gap = sp(ctx, "xl")
    rw = w - 2 * P - lw - gap
    lx, rx = (x + P, x + P + lw + gap) if not d.get("flip") else (x + P + rw + gap, x + P)
    r = 44
    avatar(ctx, lx + lw / 2, top + P + r, r, d.get("author") or "?")
    ly = _attribution(ctx, lx + lw / 2, top + P + 2 * r + sp(ctx, "m"), lw, d, anchor="middle", rule=False)
    c.text(rx - 6, top + P + 70, "“", 96, p.tint(p.accent, 0.6, p.surface), 600)
    size, lines = ctx.fit(d["quote"], rw, 9, (TYPE["h2"], 22, TYPE["h3"], TYPE["lead"], TYPE["body"]), 400)
    with beat(ctx):
        ry = c.lines(rx, top + P + 52, lines, size, p.text, 400, lh=T.line_height(size, 1.4))
    bottom = max(ly, ry) + P
    under(ctx, start, panel(ctx, x, top, w, bottom - top))
    ctx.y = bottom
    return ""


# ── callout ───────────────────────────────────────────────────────────────

@_v("callout", "banner")
def _callout_banner(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    y = top + P
    if d.get("label"):
        y = caps(ctx, x + P + 8, y, d["label"], w - 2 * P, p.accent) + SPACE["xs"]
    y = head_text(ctx, x + P + 8, y, d["text"], w - 2 * P - 8, (TYPE["h1"], 30, TYPE["h2"], TYPE["h3"]), 4)
    if d.get("detail"):
        y = text_block(ctx, x + P + 8, y + sp(ctx, "s"), d["detail"], w - 2 * P - 8, TYPE["body"], p.text2, 400, 4)
    y += P
    under(ctx, start, panel(ctx, x, top, w, y - top, fill=p.tint(p.accent, 0.08, p.surface)),
          _rect(x, top, 8, y - top, p.accent, r=4, corners=(True, False, False, True)))
    ctx.y = y
    return ""


@_v("callout", "icon")
def _callout_icon(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    from src.gallery.visuals import icons
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    r = 36
    name = d.get("icon") if d.get("icon") and icons.has(d["icon"]) else "info"
    ix = x + P + r if not d.get("flip") else x + w - P - r
    tx = x + P + 2 * r + sp(ctx, "l") if not d.get("flip") else x + P
    tw = w - 2 * P - 2 * r - sp(ctx, "l")
    y = top + P
    if d.get("label"):
        y = caps(ctx, tx, y, d["label"], tw, p.accent) + SPACE["xs"]
    y = head_text(ctx, tx, y, d["text"], tw, (TYPE["h2"], TYPE["h3"], TYPE["lead"]), 4)
    if d.get("detail"):
        y = text_block(ctx, tx, y + sp(ctx, "s"), d["detail"], tw, TYPE["body"], p.text2, 400, 4)
    bottom = max(y, top + P + 2 * r) + P
    icon_disc(ctx, name, ix, top + P + r, r)
    under(ctx, start, panel(ctx, x, top, w, bottom - top))
    ctx.y = bottom
    return ""


@_v("callout", "headline")
def _callout_headline(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w = ctx.x0, ctx.width
    y = head_text(ctx, x, ctx.y, d["text"], w, (TYPE["hero"], 64, TYPE["display"], 48, 40, TYPE["h1"]), 4, ratio=1.15)
    if d.get("label"):
        y += sp(ctx, "l")
        c.rect(x, y + T.line_height(TYPE["small"]) / 2 - 1.5, 32, 3, fill=p.accent)
        y = caps(ctx, x + 32 + SPACE["m"], y, d["label"], w - 48, p.accent)
    if d.get("detail"):
        y = text_block(ctx, x, y + sp(ctx, "m"), d["detail"], w * 0.8, TYPE["lead"], p.text2, 400, 4)
    ctx.y = y
    return ""


# ── profile ───────────────────────────────────────────────────────────────

def _key_words(label: Any) -> set:
    return set(re.sub(r"[^a-z0-9]+", "_", str(label or "").lower()).strip("_").split("_"))


def value_tone(label: Any, v: Any, tone: Any = None) -> Optional[str]:
    """The one value-state rule (profile, digest, compare): given tone wins; 0 / false = bad; a stock-like column
    (VISUAL_CARD_LOW_KEYS) at or under VISUAL_CARD_LOW_THRESHOLD = warn."""
    from src.constants import VISUAL_CARD_LOW_KEYS, VISUAL_CARD_LOW_THRESHOLD
    if tone in ("bad", "warn", "good"):
        return tone
    if v is False:
        return "bad"
    n = None if isinstance(v, bool) else _num(v)
    if n is None:
        return None
    if n == 0:
        return "bad"
    if 0 < n <= VISUAL_CARD_LOW_THRESHOLD and _key_words(label) & set(VISUAL_CARD_LOW_KEYS):
        return "warn"
    return None


def tone_colour(ctx: Ctx, tone: Optional[str], default: str) -> str:
    p = ctx.p
    return {"bad": p.bad, "warn": p.warn, "good": p.good}.get(tone or "", default)


def _fact_colour(ctx: Ctx, f: Dict, key: bool = False) -> str:
    """value_tone, else the emphasised fact in accent."""
    p = ctx.p
    return tone_colour(ctx, value_tone(f.get("label"), f.get("value"), f.get("tone")), p.accent if key else p.text)


def fmt_value(v: Any) -> str:
    return {True: "Yes", False: "No"}.get(v, str(v)) if isinstance(v, bool) else str(v)


def portrait(ctx: Ctx, cx, cy, r, d: Dict) -> bool:
    """``avatar`` = initials (default) | none | an app icon name; False when nothing drawn."""
    a = str(d.get("avatar") or "").strip().lower()
    if not a:
        from src.constants import VISUAL_CARD_PERSON_FACTS
        labels = {re.sub(r"[^a-z0-9]+", "_", str(f.get("label") or "").lower()).strip("_") for f in d.get("facts") or []}
        a = "initials" if d.get("role") or d.get("initials") or labels & set(VISUAL_CARD_PERSON_FACTS) else "none"
    if a == "none":
        return False
    if a not in ("initials", "") and icon_disc(ctx, a, cx, cy, r):
        return True
    avatar(ctx, cx, cy, r, d["name"], d.get("initials", ""))
    return True


def _facts_grid(ctx: Ctx, x, y, w, facts: List[Dict], cols: int, hl: Optional[int] = None,
                band: bool = False) -> float:
    """Values in the heading face at >= VISUAL_CARD_FACT_VALUE_RATIO x the label size. ``band`` (one row): equal
    cells to the right edge split by dividers, values larger."""
    from src.constants import VISUAL_CARD_FACT_VALUE_RATIO
    p = ctx.p
    if not facts:
        return y
    col_w = w / cols
    base = max(TYPE["h2"], round(TYPE["caption"] * VISUAL_CARD_FACT_VALUE_RATIO))
    if band:
        base = max(base, TYPE["h1"] + 6)
    inset = SPACE["l"] if band else 0
    for r0 in range(0, len(facts), cols):
        bottoms = []
        for i, f in enumerate(facts[r0:r0 + cols]):
            fx = x + i * col_w + (inset if i else 0)
            cw = col_w - SPACE["m"] - (inset if i else 0)
            with part(ctx.canvas, "item", r0 + i, step=r0 + i):
                yy = caps(ctx, fx, y, f["label"], cw, p.muted, TYPE["caption"])
                key = hl == r0 + i
                size = round(base * 1.25) if key and band else TYPE["h1"] if key else base
                yy = head_text(ctx, fx, yy + SPACE["xs"], fmt_value(f["value"]), cw,
                               (size, TYPE["h2"], TYPE["h3"], TYPE["lead"]), 2, color=_fact_colour(ctx, f, key))
            bottoms.append(yy)
        if band:
            for i in range(1, len(facts[r0:r0 + cols])):
                ctx.canvas.shapes.append(vline(ctx, x + i * col_w, y, max(bottoms), p.grid))
        y = max(bottoms) + sp(ctx, "m")
    return y - sp(ctx, "m")


@_v("profile", "card")
def _profile_card(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    plain = flat(d)
    if plain:
        x, w = x - P, w + 2 * P
    top, start = ctx.y - (P + (SPACE["l"] if d.get("kicker") else 0) if plain else 0), len(c.shapes)
    name_sizes = (TYPE["h1"], TYPE["h2"], TYPE["h3"]) if plain else (TYPE["h2"], TYPE["h3"])
    name_lh = T.line_height(name_sizes[0])
    r = 36
    if not portrait(ctx, x + P + r, top + P + r, r, d):
        r = (name_lh + (T.line_height(TYPE["body"]) if d.get("role") else 0)) / 2
        nx = x + P
    else:
        nx = x + P + 2 * r + sp(ctx, "l")
    nw = w - (nx - x) - P
    ny = top + P + r - (name_lh + (T.line_height(TYPE["body"]) if d.get("role") else 0)) / 2
    ny = head_text(ctx, nx, ny, d["name"], nw, name_sizes, 1)
    if d.get("role"):
        ny = one_line(ctx, nx, ny, d["role"], nw, TYPE["body"], p.text2)
    y = max(ny, top + P + 2 * r)
    if d.get("about"):
        y = text_block(ctx, x + P, y + sp(ctx, "m"), d["about"], w - 2 * P, TYPE["body"], p.text2, 400, 4)
    rule_y = None
    if d.get("facts"):
        y += sp(ctx, "m")
        rule_y = y
        n = len(d["facts"])
        per = int(d.get("per_row") or (min(4, n) if n >= 3 else n))
        y = _facts_grid(ctx, x + P, y + sp(ctx, "m"), w - 2 * P, d["facts"], per,
                        emph_index(d, [f["label"] for f in d["facts"]]), band=1 < n <= per)
    if d.get("tags"):
        y = chip_row(ctx, x + P, y + sp(ctx, "m"), w - 2 * P, d["tags"])
    y += P
    rules = [hline(ctx, x + P, x + w - P, rule_y)] if rule_y else []
    if plain:
        under(ctx, start, *rules)
        ctx.y = y - P
        return ""
    under(ctx, start, panel(ctx, x, top, w, y - top), *rules)
    ctx.y = y
    return ""


@_v("profile", "side")
def _profile_side(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    lw = min(300.0, w * 0.32)
    gap = sp(ctx, "xl")
    rw = w - 2 * P - lw - gap
    lx, rx = (x + P, x + P + lw + gap) if not d.get("flip") else (x + P + rw + gap, x + P)
    r = 52
    shown = portrait(ctx, lx + lw / 2, top + P + r, r, d)
    ly = head_text(ctx, lx + lw / 2, top + P + (2 * r + sp(ctx, "m") if shown else 0), d["name"], lw,
                   (TYPE["h2"], TYPE["h3"]), 2, anchor="middle")
    if d.get("role"):
        ly = text_block(ctx, lx + lw / 2, ly, d["role"], lw, TYPE["body"], p.text2, 400, 2, anchor="middle")
    if d.get("tags"):
        ly = chip_row(ctx, lx + lw / 2, ly + sp(ctx, "m"), lw, d["tags"], anchor="middle")
    facts = list(d.get("facts") or [])
    hl = emph_index(d, [f["label"] for f in facts])
    if len(facts) >= 2:
        hero = facts.pop(hl if hl is not None else 0)
        with part(c, "item", len(facts), step=0):
            ly = caps(ctx, lx + lw / 2, ly + sp(ctx, "l"), hero["label"], lw, p.muted, TYPE["caption"], "middle")
            ly = head_text(ctx, lx + lw / 2, ly + SPACE["xs"], fmt_value(hero["value"]), lw,
                           (TYPE["display"], TYPE["h1"], TYPE["h2"]), 1, color=_fact_colour(ctx, hero, True),
                           anchor="middle")
        hl = None
    ry = top + P
    if d.get("about"):
        ry = text_block(ctx, rx, ry, d["about"], rw, TYPE["lead"], p.text, 400, 5) + sp(ctx, "m")
    rules = []
    if not d.get("about") and facts:
        rows_h = len(facts) * (T.line_height(TYPE["lead"]) + 2 * sp(ctx, "s"))
        ry = max(ry, top + P + (ly - top - P - rows_h) / 2)
    for i, f in enumerate(facts):
        with part(c, "item", i, step=i):
            yy = ry + sp(ctx, "s")
            vs = TYPE["h3"] if hl == i else TYPE["lead"]
            one_line(ctx, rx, yy + (T.line_height(vs) - T.line_height(TYPE["body"])) / 2, f["label"], rw * 0.38,
                     TYPE["body"], p.muted)
            b = text_block(ctx, rx + rw * 0.4, yy, fmt_value(f["value"]), rw * 0.6, vs, _fact_colour(ctx, f, hl == i),
                           700, 2)
        ry = b + sp(ctx, "s")
        rules.append(hline(ctx, rx, rx + rw, ry, p.grid))
    bottom = max(ly, ry) + P
    under(ctx, start, panel(ctx, x, top, w, bottom - top), *rules[:-1])
    ctx.y = bottom
    return ""


def _fact_chips(ctx: Ctx, x, y, w, facts: List[Dict]) -> float:
    """One chip per fact, spread over the width when they fit in a row; returns bottom."""
    c, p = ctx.canvas, ctx.p
    size = TYPE["body"]
    h = T.line_height(size) + 2 * SPACE["s"]
    gap = SPACE["s"]
    parts = []
    for f in facts:
        lab, val = f"{f['label']}", fmt_value(f["value"])
        lw, vw = ctx.measure(lab, size, 400), ctx.measure(val, size, 700)
        parts.append((f, lab, val, lw, vw, lw + SPACE["s"] + vw + 2 * SPACE["m"]))
    total = sum(pw for *_r, pw in parts) + gap * (len(parts) - 1)
    stretch = (w - total) / len(parts) if total <= w else 0.0
    cx, cy = x, y
    for i, (f, lab, val, lw, vw, pw) in enumerate(parts):
        pw += stretch
        if cx > x and cx + pw > x + w:
            cx, cy = x, cy + h + gap
        with part(c, "item", i, step=i):
            c.rect(cx, cy, pw, h, fill=p.surface_alt, stroke=p.border, sw=1, r=h / 2)
            c.text(cx + SPACE["m"], baseline(cy, h, size), lab, size, p.muted, 400)
            c.text(cx + pw - SPACE["m"], baseline(cy, h, size), val, size, _fact_colour(ctx, f), 700, "end")
        cx += pw + gap
    return cy + h


@_v("profile", "badge")
def _profile_badge(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    r = 28
    nx = x + P + 2 * r + sp(ctx, "m") if portrait(ctx, x + P + r, top + P + r, r, d) else x + P
    tags_w = min(w * 0.42, sum(ctx.measure(t, TYPE["small"]) + 28 for t in d.get("tags") or []))
    nw = w - (nx - x) - P - tags_w - SPACE["l"]
    ny = top + P + r - (T.line_height(TYPE["h3"]) + (T.line_height(TYPE["small"]) if d.get("role") else 0)) / 2
    ny = one_line(ctx, nx, ny, d["name"], nw, TYPE["h3"], p.text, 600)
    if d.get("role"):
        ny = one_line(ctx, nx, ny, d["role"], nw, TYPE["small"], p.text2)
    y = max(ny, top + P + 2 * r)
    if d.get("tags"):
        th = chip_row(ctx, x + w - P, top + P + r - (T.line_height(TYPE["small"]) + 6) / 2, tags_w, d["tags"],
                      anchor="end")
        y = max(y, th)
    if d.get("facts"):
        y = _fact_chips(ctx, x + P, y + sp(ctx, "m"), w - 2 * P, d["facts"])
    y += P
    under(ctx, start, panel(ctx, x, top, w, y - top))
    ctx.y = y
    return ""


# ── matrix ────────────────────────────────────────────────────────────────

def _axes_labels(ctx: Ctx, d: Dict, gx, gy, gw, gh) -> None:
    c, p = ctx.canvas, ctx.p
    size = TYPE["small"]
    if d.get("x_label"):
        c.text(gx + gw / 2, gy + gh + SPACE["m"] + size, d["x_label"], size, p.text2, 600, "middle")
    if d.get("x_low"):
        c.text(gx, gy + gh + SPACE["m"] + size, d["x_low"], size, p.muted, 400)
    if d.get("x_high"):
        c.text(gx + gw, gy + gh + SPACE["m"] + size, d["x_high"], size, p.muted, 400, "end")
    if d.get("y_label"):
        c.text(gx, gy - SPACE["m"], d["y_label"], size, p.text2, 600)
        arrow(ctx, gx - 18, gy + gh, gx - 18, gy, p.muted, 1.5, 8)
    if d.get("y_high"):
        c.text(gx - 26, gy + size, d["y_high"], TYPE["caption"], p.muted, 400, "end")
    if d.get("y_low"):
        c.text(gx - 26, gy + gh, d["y_low"], TYPE["caption"], p.muted, 400, "end")
    if d.get("x_label"):
        arrow(ctx, gx, gy + gh + 10, gx + gw, gy + gh + 10, p.muted, 1.5, 8)


def _margin_left(ctx: Ctx, d: Dict) -> float:
    widest = max([ctx.measure(d.get(k) or "", TYPE["caption"]) for k in ("y_low", "y_high")] + [0])
    return widest + 40 if widest else 32


@_v("matrix", "quadrants")
def _matrix_quadrants(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    quads = (list(d.get("quadrants") or []) + [{"title": "", "items": []}] * 4)[:4]
    ml = _margin_left(ctx, d)
    gx, gy = ctx.x0 + ml, ctx.y + (T.line_height(TYPE["small"]) + SPACE["m"] if d.get("y_label") else 0)
    gw = ctx.width - ml
    gap = sp(ctx, "s")
    cw = (gw - gap) / 2
    P = pad(ctx)

    def h_of(q):
        h = T.line_height(TYPE["h3"]) + sp(ctx, "s")
        for it in q.get("items") or []:
            h += len(ctx.wrap(it, cw - 2 * P - 16, TYPE["body"], 400, 2)) * T.line_height(TYPE["body"]) + SPACE["xs"]
        return max(h + 2 * P, 150.0)
    rh = [max(h_of(quads[0]), h_of(quads[1])), max(h_of(quads[2]), h_of(quads[3]))]
    hl = emph_index(d, [q.get("title", "") for q in quads])
    start = len(c.shapes)
    boxes = []
    for k, q in enumerate(quads):
        row, col = divmod(k, 2)
        bx, by = gx + col * (cw + gap), gy + row * (rh[0] + gap)
        strong = k == hl
        boxes.append(tag(_rect(bx, by, cw, rh[row], p.tint(p.accent, 0.12, p.surface) if strong else p.surface,
                               *ctx.card_edge(), r=ctx.radius), f"item:{k}"))
        with part(c, "item", k, step=k):
            y = one_line(ctx, bx + P, by + P, q.get("title", ""), cw - 2 * P, TYPE["h3"],
                         p.accent if strong else p.text, 600) + sp(ctx, "s")
            for it in q.get("items") or []:
                c.circle(bx + P + 4, y + T.line_height(TYPE["body"]) / 2, 3, fill=p.muted)
                y = text_block(ctx, bx + P + 16, y, it, cw - 2 * P - 16, TYPE["body"], p.text2, 400, 2) + SPACE["xs"]
    gh = rh[0] + rh[1] + gap
    under(ctx, start, *boxes)
    _axes_labels(ctx, d, gx, gy, gw, gh)
    ctx.y = gy + gh + (SPACE["m"] + T.line_height(TYPE["small"]) + 4 if d.get("x_label") or d.get("x_low") else 0)
    return ""


@_v("matrix", "plot")
def _matrix_plot(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    items = d["items"]
    ml = _margin_left(ctx, d)
    gx, gy = ctx.x0 + ml, ctx.y + (T.line_height(TYPE["small"]) + SPACE["m"] if d.get("y_label") else 0)
    gw = ctx.width - ml
    gh = min(gw * 0.62, 560.0)
    xs, ys = [i["x"] for i in items], [i["y"] for i in items]

    def scale(v, lo, hi):
        if hi == lo:
            return 0.5
        return 0.06 + 0.88 * (v - lo) / (hi - lo)
    x_lo, x_hi = (0.0, 1.0) if all(0 <= v <= 1 for v in xs) else (min(xs), max(xs))
    y_lo, y_hi = (0.0, 1.0) if all(0 <= v <= 1 for v in ys) else (min(ys), max(ys))
    c.rect(gx, gy, gw, gh, fill=p.surface, stroke=p.border, sw=1, r=ctx.radius)
    c.line(gx + gw / 2, gy + 8, gx + gw / 2, gy + gh - 8, p.grid, 1.5)
    c.line(gx + 8, gy + gh / 2, gx + gw - 8, gy + gh / 2, p.grid, 1.5)
    quads = d.get("quadrants") or []
    corners = [(gx + 14, gy + 14, "start"), (gx + gw - 14, gy + 14, "end"), (gx + 14, gy + gh - 30, "start"),
               (gx + gw - 14, gy + gh - 30, "end")]
    for k, q in enumerate(quads[:4]):
        qx, qy, anc = corners[k]
        one_line(ctx, qx, qy, q.get("title", "").upper(), gw / 2 - 28, TYPE["caption"], p.muted, 600, anc)
    for i, it in enumerate(items):
        px_ = gx + gw * scale(it["x"], x_lo, x_hi)
        py_ = gy + gh * (1 - scale(it["y"], y_lo, y_hi))
        with part(c, "point", i, step=i):
            c.circle(px_, py_, 8, fill=p.s(i % 6), stroke=p.surface, sw=2)
            right = px_ < gx + gw * 0.75
            c.text(px_ + (14 if right else -14), py_ + TYPE["small"] * 0.35,
                   ctx.trunc(it["label"], gw * 0.3, TYPE["small"], 600), TYPE["small"], p.text, 600,
                   "start" if right else "end")
    _axes_labels(ctx, d, gx, gy, gw, gh)
    ctx.y = gy + gh + (SPACE["m"] + T.line_height(TYPE["small"]) + 4 if d.get("x_label") or d.get("x_low") else 0)
    return ""


# ── outline ───────────────────────────────────────────────────────────────

@_v("outline", "indent")
def _outline_indent(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w = ctx.x0, ctx.width
    step = 28.0
    y = ctx.y
    start = len(c.shapes)
    guides = []
    counter = [0]

    def walk(node, depth) -> Tuple[float, float]:
        nonlocal y
        size = TYPE["h3"] if depth == 0 else TYPE["lead"] if depth == 1 else TYPE["body"]
        weight = 600 if depth <= 1 else 400
        nx = x + depth * step
        mid = y + T.line_height(size) / 2
        k = counter[0]
        counter[0] += 1
        with part(c, "item", k, step=k):
            if depth:
                c.circle(nx + 5, mid, 5 if depth == 1 else 3.5, fill=p.accent if depth == 1 else p.muted)
            tx = nx + (18 if depth else 0)
            label = node["label"] + (f"  {node['detail']}" if node.get("detail") else "")
            c.text(tx, baseline(y, T.line_height(size), size), ctx.trunc(node["label"], w - (tx - x), size, weight),
                   size, p.text if depth <= 1 else p.text2, weight)
            if node.get("detail"):
                lw_ = ctx.measure(node["label"], size, weight)
                rest = w - (tx - x) - lw_ - SPACE["m"]
                if rest > 60:
                    c.text(tx + lw_ + SPACE["m"], baseline(y, T.line_height(size), size),
                           ctx.trunc(node["detail"], rest, TYPE["small"]), TYPE["small"], p.muted, 400)
            del label
        y += T.line_height(size) + sp(ctx, "xs") + (sp(ctx, "s") if depth == 0 else 0)
        first_mid = last_mid = None
        for ch in node.get("children") or []:
            m_ = walk(ch, depth + 1)[0]
            first_mid = m_ if first_mid is None else first_mid
            last_mid = m_
        if last_mid is not None and depth >= 1:
            guides.append(vline(ctx, nx + 5, mid + 8, last_mid, p.border, 1.5))
        return mid, y
    walk(d["root"], 0)
    under(ctx, start, *guides)
    ctx.y = y - sp(ctx, "xs")
    return ""


@_v("outline", "columns")
def _outline_columns(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    root = d["root"]
    kids = root.get("children") or []
    x, w = ctx.x0, ctx.width
    top = ctx.y
    pw = pill(ctx, x + w / 2, top + 20, ctx.trunc(root["label"], w * 0.5, TYPE["lead"], 600), TYPE["lead"], p.accent)
    del pw
    y0 = top + 40 + sp(ctx, "l")
    n = max(1, len(kids))
    gap = sp(ctx, "m")
    cw = (w - gap * (n - 1)) / n
    bar_y = y0 - sp(ctx, "m")
    if len(kids) > 1:
        c.line(x + cw / 2, bar_y, x + w - cw / 2, bar_y, p.border, 2)
    c.line(x + w / 2, top + 40, x + w / 2, bar_y, p.border, 2)
    bottoms = []
    P = sp(ctx, "m")
    for i, k in enumerate(kids):
        bx = x + i * (cw + gap)
        start = len(c.shapes)
        c.line(bx + cw / 2, bar_y, bx + cw / 2, y0, p.border, 2)
        with part(c, "item", i, step=i):
            y = text_block(ctx, bx + P, y0 + P, k["label"], cw - 2 * P, TYPE["lead"], p.text, 600, 2)
            if k.get("detail"):
                y = text_block(ctx, bx + P, y, k["detail"], cw - 2 * P, TYPE["small"], p.muted, 400, 2)
            y += SPACE["xs"]
            for g in k.get("children") or []:
                y += SPACE["xs"]
                c.circle(bx + P + 4, y + T.line_height(TYPE["body"]) / 2, 3, fill=p.accent)
                y = text_block(ctx, bx + P + 16, y, g["label"], cw - 2 * P - 16, TYPE["body"], p.text2, 400, 2)
                for gg in g.get("children") or []:
                    y = one_line(ctx, bx + P + 32, y, gg["label"], cw - 2 * P - 32, TYPE["small"], p.muted)
        h = y + P - y0
        bottoms.append(y + P)
        under(ctx, start + 1, tag(panel(ctx, bx, y0, cw, h), f"item:{i}"),
              tag(_rect(bx, y0, cw, 4, p.accent, r=2), f"item:{i}"))
    ctx.y = max(bottoms) if bottoms else y0
    return ""


# ── relations ─────────────────────────────────────────────────────────────

def _groups(links: List[Dict]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for l in links:
        g = l.get("group") or ""
        if g and g not in out:
            out[g] = len(out)
    return out


@_v("relations", "hub")
def _relations_hub(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    links = d["links"]
    hl = emph_index(d, [l["to"] for l in links])
    groups = _groups(links)
    n = len(links)
    x, w = ctx.x0, ctx.width
    box_w = min(200.0, w * 0.2)
    box_h = 44.0
    rx = (w - box_w) / 2 - SPACE["s"]
    ry = min(220.0, rx * 0.55)
    top = ctx.y
    cx, cy = x + w / 2, top + ry + box_h / 2
    centre_w = min(260.0, ctx.measure(d["centre"], TYPE["h3"], 600) + 2 * SPACE["l"])
    for i, l in enumerate(links):
        a = 2 * math.pi * i / n
        bx, by = cx + rx * math.sin(a), cy - ry * math.cos(a)
        color = p.s(groups[l["group"]]) if l.get("group") in groups else p.accent
        with part(c, "edge", i, step=i + 0.5):
            c.line(cx, cy, bx, by, p.border, 2 if hl != i else 3)
        with part(c, "node", i, step=i + 1):
            c.rect(bx - box_w / 2, by - box_h / 2, box_w, box_h, fill=p.surface,
                   stroke=color if hl in (None, i) else p.border, sw=2 if hl == i else 1.5, r=box_h / 2)
            c.text(bx, by + TYPE["body"] * 0.35, ctx.trunc(l["to"], box_w - 24, TYPE["body"], 600), TYPE["body"],
                   p.text, 600, "middle")
            if l.get("label"):
                mx, my = (cx + bx) / 2, (cy + by) / 2
                s = ctx.trunc(l["label"], 140, TYPE["caption"], 600)
                lw_ = ctx.measure(s, TYPE["caption"], 600) + 12
                c.rect(mx - lw_ / 2, my - 10, lw_, 20, fill=p.bg, r=10)
                c.text(mx, my + TYPE["caption"] * 0.35, s, TYPE["caption"], p.text2, 600, "middle")
    with part(c, "node", "centre", step=0):
        c.rect(cx - centre_w / 2, cy - 30, centre_w, 60, fill=p.accent, r=30)
        c.text(cx, cy + TYPE["h3"] * 0.35, ctx.trunc(d["centre"], centre_w - 24, TYPE["h3"], 600), TYPE["h3"],
               p.ink_on(p.accent), 600, "middle")
    ctx.y = cy + ry + box_h / 2
    if groups:
        ctx.y = _group_key(ctx, groups, ctx.y + sp(ctx, "m"))
    return ""


def _group_key(ctx: Ctx, groups: Dict[str, int], y: float) -> float:
    c, p = ctx.canvas, ctx.p
    x = ctx.x0
    for g, k in groups.items():
        c.circle(x + 6, y + 9, 6, fill=p.s(k))
        c.text(x + 18, y + 14, g, TYPE["small"], p.text2, 400)
        x += ctx.measure(g, TYPE["small"]) + 44
    return y + 20


@_v("relations", "list")
def _relations_list(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    links = d["links"]
    hl = emph_index(d, [l["to"] for l in links])
    groups = _groups(links)
    x, w = ctx.x0, ctx.width
    cw = min(280.0, w * 0.28)
    rh = T.line_height(TYPE["body"]) + 2 * sp(ctx, "s")
    top = ctx.y
    total = rh * len(links)
    cy = top + total / 2
    lx = x + cw + 80
    for i, l in enumerate(links):
        my = top + rh * i + rh / 2
        color = p.s(groups[l["group"]]) if l.get("group") in groups else p.accent
        with part(c, "edge", i, step=i + 0.5):
            c.bezier((x + cw, cy), (x + cw + 48, cy), (lx - 48, my), (lx - 8, my), p.border, 1.5)
        with part(c, "node", i, step=i + 1):
            c.circle(lx, my, 5, fill=color)
            rel = l.get("label") or ""
            relw = min(w * 0.22, ctx.measure(rel, TYPE["small"], 400) + SPACE["m"]) if rel else 0
            if rel:
                c.text(lx + 16, my + TYPE["small"] * 0.35, ctx.trunc(rel, relw, TYPE["small"]), TYPE["small"],
                       p.muted, 400)
            c.text(lx + 16 + relw, my + TYPE["body"] * 0.35, ctx.trunc(l["to"], w - (lx - x) - relw - 24,
                                                                          TYPE["body"], 600),
                   TYPE["body"], p.accent if hl == i else p.text, 600)
    with part(c, "node", "centre", step=0):
        c.rect(x, cy - 32, cw, 64, fill=p.accent, r=ctx.radius)
        c.text(x + cw / 2, cy + TYPE["h3"] * 0.35, ctx.trunc(d["centre"], cw - 24, TYPE["h3"], 600), TYPE["h3"],
               p.ink_on(p.accent), 600, "middle")
    ctx.y = max(top + total, cy + 32)
    if groups:
        ctx.y = _group_key(ctx, groups, ctx.y + sp(ctx, "m"))
    return ""


# ── checklist ─────────────────────────────────────────────────────────────

def _check_row(ctx: Ctx, x, y, w, it: Dict, k: int) -> float:
    c, p = ctx.canvas, ctx.p
    size = TYPE["body"]
    box = 20
    mid = y + T.line_height(size) / 2
    owner_w = (ctx.measure(it["owner"], TYPE["small"], 600) + 2 * SPACE["m"]) if it.get("owner") else 0
    with part(c, "item", k, step=k):
        if it.get("done"):
            c.rect(x, mid - box / 2, box, box, fill=p.good, r=5)
            ctx.icon_check(x + box / 2, mid, 14, p.ink_on(p.good), 2.4)
        else:
            c.rect(x, mid - box / 2, box, box, fill=p.surface, stroke=p.border, sw=1.5, r=5)
        tx = x + box + SPACE["m"]
        yy = text_block(ctx, tx, y, it["text"], w - box - SPACE["m"] - owner_w - SPACE["s"], size,
                        p.muted if it.get("done") else p.text, 400 if it.get("done") else 600, 2)
        if it.get("done"):
            tw = min(ctx.measure(it["text"], size, 400), w - box - SPACE["m"] - owner_w)
            c.line(tx, mid + 1, tx + tw, mid + 1, p.muted, 1.2)
        if it.get("owner"):
            pill(ctx, x + w - owner_w / 2, mid, it["owner"], TYPE["small"], p.surface_alt, p.text2)
        if it.get("detail"):
            yy = text_block(ctx, tx, yy, it["detail"], w - box - SPACE["m"], TYPE["small"], p.text2, 400, 2)
    return yy


@_v("checklist", "checks")
def _checklist_checks(ctx: Ctx, d: Dict) -> str:
    y = ctx.y
    for k, it in enumerate(d["items"]):
        y = _check_row(ctx, ctx.x0, y, ctx.width, it, k) + sp(ctx, "m")
    ctx.y = y - sp(ctx, "m")
    done = sum(1 for i in d["items"] if i.get("done"))
    return f"{done} of {len(d['items'])} done." if done else ""


@_v("checklist", "columns")
def _checklist_columns(ctx: Ctx, d: Dict) -> str:
    items = d["items"]
    cols = int(d.get("per_row") or 2)
    cols = max(1, min(cols, 3, len(items)))
    gap = SPACE["xl"]
    cw = (ctx.width - gap * (cols - 1)) / cols
    per = math.ceil(len(items) / cols)
    top = ctx.y
    bottoms = []
    for ci in range(cols):
        y = top
        for k in range(ci * per, min(len(items), (ci + 1) * per)):
            y = _check_row(ctx, ctx.x0 + ci * (cw + gap), y, cw, items[k], k) + sp(ctx, "m")
        bottoms.append(y - sp(ctx, "m"))
    ctx.y = max(bottoms)
    done = sum(1 for i in items if i.get("done"))
    return f"{done} of {len(items)} done." if done else ""


@_v("checklist", "agenda")
def _checklist_agenda(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    items = d["items"]
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    tw = max([ctx.measure(i.get("time") or "", TYPE["lead"], 600) for i in items] + [60]) + SPACE["l"]
    top, start = ctx.y, len(c.shapes)
    y = top + sp(ctx, "s")
    rules = []
    for k, it in enumerate(items):
        yy = y + sp(ctx, "m")
        owner_w = (ctx.measure(it["owner"], TYPE["small"], 600) + 2 * SPACE["m"]) if it.get("owner") else 0
        with part(c, "item", k, step=k):
            one_line(ctx, x + P, yy, it.get("time") or f"{k + 1:02d}", tw, TYPE["lead"],
                     p.accent if it.get("time") else p.muted, 600)
            if it.get("done"):
                ctx.icon_check(x + P + tw - SPACE["m"] - 22, yy + T.line_height(TYPE["lead"]) / 2, 14, p.good, 2.2)
            b = text_block(ctx, x + P + tw, yy, it["text"], w - 2 * P - tw - owner_w - SPACE["m"], TYPE["lead"],
                           p.muted if it.get("done") else p.text, 600, 2)
            if it.get("detail"):
                b = text_block(ctx, x + P + tw, b, it["detail"], w - 2 * P - tw - owner_w, TYPE["small"], p.text2, 400, 2)
            if it.get("owner"):
                pill(ctx, x + w - P - owner_w / 2, yy + T.line_height(TYPE["lead"]) / 2, it["owner"], TYPE["small"],
                     p.surface_alt, p.text2)
        y = b + sp(ctx, "m")
        if k < len(items) - 1:
            rules.append(hline(ctx, x + P, x + w - P, y, p.grid))
    y += sp(ctx, "s")
    under(ctx, start, panel(ctx, x, top, w, y - top), vline(ctx, x + P + tw - SPACE["m"], top + P, y - P, p.border),
          *rules)
    ctx.y = y
    return ""


# ── digest ────────────────────────────────────────────────────────────────

def _key_col(d: Dict) -> Optional[int]:
    cols = d["columns"]
    if d.get("key") in cols:
        return cols.index(d["key"])
    for i in range(1, len(cols)):
        if all(_num(r[i] if i < len(r) else None) is not None for r in d["rows"]):
            return i
    return None


def _digest_rows(d: Dict) -> Tuple[List[List[Any]], Optional[int]]:
    rows = [list(r) + [""] * (len(d["columns"]) - len(r)) for r in d["rows"]]
    k = _key_col(d)
    if k is not None:
        order = d.get("order") or "desc"
        if order != "given":
            rows.sort(key=lambda r: _num(r[k]) if _num(r[k]) is not None else float("-inf"), reverse=order == "desc")
    return rows, k


def _additive(name: Any) -> bool:
    """A column whose values add up (counts, amounts, stock, revenue ...: snake_case words of the column key in
    VISUAL_CARD_ADDITIVE_KEYS); prices, ratings and averages never total."""
    from src.constants import VISUAL_CARD_ADDITIVE_KEYS
    words = set(re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_").split("_"))
    return bool(words & set(VISUAL_CARD_ADDITIVE_KEYS))


def _top_n(d: Dict, rows: List, default: int) -> int:
    """Rows a digest draws: ``top``, else all of them up to VISUAL_CARD_DIGEST_ALL_ROWS, else ``default``."""
    from src.constants import VISUAL_CARD_DIGEST_ALL_ROWS
    if d.get("top"):
        return int(d["top"])
    return len(rows) if len(rows) <= VISUAL_CARD_DIGEST_ALL_ROWS else default


def _cell(v: Any) -> str:
    n = _num(v)
    if n is not None and not isinstance(v, str):
        if float(n).is_integer() or abs(n) >= 100:
            return f"{n:,.0f}"
        return f"{n:,.2f}".rstrip("0").rstrip(".")
    return T.clean(v)


@_v("digest", "top")
def _digest_top(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    rows, k = _digest_rows(d)
    top_n = _top_n(d, rows, 5)
    shown = rows[:top_n]
    cols = d["columns"]
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    n = len(cols)
    first_w = (w - 2 * P) * (0.34 if n > 2 else 0.5)
    other_w = (w - 2 * P - first_w) / max(1, n - 1)
    colx = [x + P] + [x + P + first_w + i * other_w for i in range(n - 1)]
    top, start = ctx.y, len(c.shapes)
    y = top + P
    for i, h in enumerate(cols):
        right = i > 0
        caps(ctx, colx[i] + (other_w - SPACE["s"] if right else 0), y, h, (other_w if right else first_w) - SPACE["m"],
             p.accent if i == k else p.muted, TYPE["caption"], "end" if right else "start")
    y += T.line_height(TYPE["small"]) + sp(ctx, "s")
    rules = [hline(ctx, x + P, x + w - P, y)]
    top_v = max((_num(r[k]) or 0 for r in shown), default=0) if k is not None else 0
    rh = T.line_height(TYPE["body"]) + 2 * sp(ctx, "s")
    for ri, r in enumerate(shown):
        mid = y + rh / 2
        with part(c, "row", ri, step=ri + 1):
            if k is not None and top_v:
                bw = max(0.0, (other_w - SPACE["s"]) * (_num(r[k]) or 0) / top_v)
                c.rect(colx[k] + other_w - bw, y + 3, bw, rh - 6, fill=p.tint(p.accent, 0.16, p.surface), r=3)
            for i, v in enumerate(r[:n]):
                right = i > 0
                ink = p.text if i in (0, k) else p.text2
                if i > 0:
                    ink = tone_colour(ctx, value_tone(cols[i], v), ink)
                c.text(colx[i] + (other_w - SPACE["s"] if right else 0), mid + TYPE["body"] * 0.35,
                       ctx.trunc(_cell(v), (other_w if right else first_w) - SPACE["m"], TYPE["body"],
                                 600 if i in (0, k) else 400),
                       TYPE["body"], ink, 600 if i in (0, k) else 400,
                       "end" if right else "start")
        y += rh
        rules.append(hline(ctx, x + P, x + w - P, y, p.grid))
    if k is not None:
        add = _additive(cols[k])
        vals = [_num(r[k]) or 0 for r in rows]
        total = sum(vals) if add else sum(vals) / max(1, len(vals))
        y += sp(ctx, "s")
        c.text(colx[0], baseline(y, T.line_height(TYPE["body"]), TYPE["body"]),
               ("Total" if add else "Average") + (f" ({len(rows)} rows)" if len(rows) > len(shown) else ""),
               TYPE["body"], p.muted, 600)
        c.text(colx[k] + other_w - SPACE["s"], baseline(y, T.line_height(TYPE["body"]), TYPE["body"]),
               fmt(d, total) if (d.get("prefix") or d.get("suffix")) else _cell(total), TYPE["body"], p.text, 600, "end")
        y += T.line_height(TYPE["body"])
    y += P
    under(ctx, start, panel(ctx, x, top, w, y - top), *rules[:-1])
    ctx.y = y
    return overflow_note(len(shown), len(rows), "rows")


@_v("digest", "cards")
def _digest_cards(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    rows, k = _digest_rows(d)
    rows = rows[:int(d.get("top") or 12)]
    cols = d["columns"]
    gap, P = sp(ctx, "m"), pad(ctx)
    ncols = grid_cols(len(rows), ctx.width, 240, 4, d.get("per_row"))
    cw = (ctx.width - gap * (ncols - 1)) / ncols
    inner = cw - 2 * P
    for r0 in range(0, len(rows), ncols):
        top, start = ctx.y, len(c.shapes)
        bottoms = []
        for i, r in enumerate(rows[r0:r0 + ncols]):
            bx = ctx.x0 + i * (cw + gap)
            with part(c, "item", r0 + i, step=r0 + i):
                y = head_text(ctx, bx + P, top + P, _cell(r[0]), inner, (TYPE["h3"], TYPE["lead"]), 2)
                if k is not None:
                    y = value_text(ctx, bx + P, y + SPACE["xs"], fmt(d, r[k]) if d.get("prefix") or d.get("suffix")
                                   else _cell(r[k]), inner, SMALLV, color=tone_colour(ctx, value_tone(cols[k], r[k]),
                                                                                       p.accent))
                    y = one_line(ctx, bx + P, y, cols[k], inner, TYPE["caption"], p.muted)
                y += SPACE["s"]
                for ci in range(1, len(cols)):
                    if ci == k:
                        continue
                    lab = ctx.trunc(cols[ci], inner * 0.5, TYPE["small"])
                    c.text(bx + P, baseline(y, T.line_height(TYPE["small"]), TYPE["small"]), lab, TYPE["small"],
                           p.muted, 400)
                    c.text(bx + P + inner, baseline(y, T.line_height(TYPE["small"]), TYPE["small"]),
                           ctx.trunc(_cell(r[ci]), inner * 0.5, TYPE["small"], 600), TYPE["small"],
                           tone_colour(ctx, value_tone(cols[ci], r[ci]), p.text), 600, "end")
                    y += T.line_height(TYPE["small"])
            bottoms.append(y + P)
        h = max(bottoms) - top
        under(ctx, start, *[tag(panel(ctx, ctx.x0 + i * (cw + gap), top, cw, h), f"item:{r0 + i}")
                            for i in range(len(rows[r0:r0 + ncols]))])
        ctx.y = top + h + gap
    ctx.y -= gap
    return overflow_note(len(rows), len(d["rows"]), "rows")


@_v("digest", "summary")
def _digest_summary(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    rows, k = _digest_rows(d)
    P = pad(ctx)
    x, w = ctx.x0, ctx.width
    top, start = ctx.y, len(c.shapes)
    figs = [("Rows", f"{len(rows):,}")]
    if k is not None:
        vals = [_num(r[k]) or 0 for r in rows]
        show = (lambda v: fmt(d, v)) if d.get("prefix") or d.get("suffix") else (lambda v: _cell(v))
        if _additive(d["columns"][k]):
            figs.append((f"Total {d['columns'][k]}", show(sum(vals))))
        figs += [(f"Average {d['columns'][k]}", show(sum(vals) / max(1, len(vals)))),
                 ("Range", f"{show(min(vals))} \u2013 {show(max(vals))}")]
    cw = (w - 2 * P) / len(figs)
    y = top + P
    bottoms = []
    for i, (lab, val) in enumerate(figs):
        fx = x + P + i * cw
        with part(c, "item", i, step=i):
            yy = caps(ctx, fx, y, lab, cw - SPACE["m"], p.muted, TYPE["caption"])
            bottoms.append(value_text(ctx, fx, yy + SPACE["xs"], val, cw - SPACE["l"], SMALLV))
    y = max(bottoms) + sp(ctx, "l")
    rules = [hline(ctx, x + P, x + w - P, y)]
    y += sp(ctx, "m")
    if k is not None:
        y = caps(ctx, x + P, y, f"Top by {d['columns'][k]}", w - 2 * P, p.accent, TYPE["caption"]) + SPACE["s"]
        top_v = max((_num(r[k]) or 0 for r in rows[:3]), default=0) or 1
        for ri, r in enumerate(rows[:3]):
            with part(c, "bar", ri, step=len(figs) + ri, grow="x"):
                one_line(ctx, x + P, y, f"{ri + 1}  {_cell(r[0])}", w * 0.3, TYPE["body"], p.text, 600)
                bx = x + P + w * 0.3
                bw = (w - 2 * P - w * 0.3 - 120) * (_num(r[k]) or 0) / top_v
                c.rect(bx, y + 5, max(4.0, bw), T.line_height(TYPE["body"]) - 10,
                       fill=p.accent if ri == 0 else p.tint(p.accent, 0.5, p.surface), r=4)
                c.text(bx + bw + SPACE["s"], baseline(y, T.line_height(TYPE["body"]), TYPE["body"]), _cell(r[k]),
                       TYPE["body"], p.text2, 600)
            y += T.line_height(TYPE["body"]) + sp(ctx, "s")
    y += P - sp(ctx, "s")
    under(ctx, start, panel(ctx, x, top, w, y - top), *rules)
    ctx.y = y
    return ""


# ── cover ─────────────────────────────────────────────────────────────────

@_beat
def _cover_foot(ctx: Ctx, d: Dict, bottom: float, anchor="start"):
    c, p = ctx.canvas, ctx.p
    x, w = ctx.x0, ctx.width
    foot = "  ·  ".join(s for s in (d.get("author", ""), d.get("date", "")) if s)
    if foot:
        fy = bottom - T.line_height(TYPE["body"])
        c.line(x, fy - sp(ctx, "l"), x + w, fy - sp(ctx, "l"), p.border, 1)
        fx = x + w / 2 if anchor == "middle" else x
        c.text(fx, baseline(fy, T.line_height(TYPE["body"]), TYPE["body"]), ctx.trunc(foot, w * 0.7, TYPE["body"]),
               TYPE["body"], p.muted, 400, anchor)
    sw_, gap = 28, 6
    sx0 = x + w / 2 - (5 * sw_ + 4 * gap) / 2 if anchor == "middle" else x + w - 5 * sw_ - 4 * gap
    if anchor == "middle" and foot:
        sx0 = x + w - 5 * sw_ - 4 * gap
    for i in range(5):
        c.rect(sx0 + i * (sw_ + gap), bottom - 6, sw_, 6, fill=p.s(i), r=2)


@_beat
def _kicker(ctx: Ctx, x, y, w, s, anchor="start") -> float:
    c, p = ctx.canvas, ctx.p
    size = TYPE["body"]
    if anchor == "middle":
        return caps(ctx, x, y, s, w, p.accent, size, "middle") + sp(ctx, "l")
    c.rect(x, y + T.line_height(size) / 2 - 1, 32, 3, fill=p.accent)
    caps(ctx, x + 32 + SPACE["m"], y, s, w - 48, p.accent, size)
    return y + T.line_height(size) + sp(ctx, "l")


COVER = (64, TYPE["display"], 48, 42, TYPE["h1"])


@_v("cover", "left")
def _cover_left(ctx: Ctx, d: Dict) -> str:
    x, w = ctx.x0, ctx.width
    min_h = round(ctx.canvas.width * 0.525)
    y = ctx.y + SPACE["xl"]
    if d.get("kicker"):
        y = _kicker(ctx, x, y, w, d["kicker"])
    y = head_text(ctx, x, y, d["title"], w * 0.92, COVER, 3, ratio=1.15)
    if d.get("subtitle"):
        y = text_block(ctx, x, y + sp(ctx, "l"), d["subtitle"], w * 0.8, TYPE["h3"], ctx.p.text2, 400, 3)
    bottom = max(y + SPACE["huge"], min_h - ctx.y - SPACE["xl"])
    _cover_foot(ctx, d, bottom)
    ctx.y = bottom
    return ""


@_v("cover", "centred")
def _cover_centred(ctx: Ctx, d: Dict) -> str:
    x, w = ctx.x0, ctx.width
    cx = x + w / 2
    min_h = round(ctx.canvas.width * 0.525)
    y = ctx.y + SPACE["huge"]
    if d.get("kicker"):
        y = _kicker(ctx, cx, y, w, d["kicker"], "middle")
    y = head_text(ctx, cx, y, d["title"], w * 0.86, COVER, 3, anchor="middle", ratio=1.15)
    if d.get("subtitle"):
        y = text_block(ctx, cx, y + sp(ctx, "l"), d["subtitle"], w * 0.7, TYPE["h3"], ctx.p.text2, 400, 3,
                       anchor="middle")
    bottom = max(y + SPACE["huge"], min_h - ctx.y - SPACE["xl"])
    _cover_foot(ctx, d, bottom, "middle")
    ctx.y = bottom
    return ""


@_v("cover", "split")
def _cover_split(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    x, w = ctx.x0, ctx.width
    min_h = round(c.width * 0.525)
    lw = w * 0.58
    gap = SPACE["xxl"]
    rx = x + lw + gap
    rw = w - lw - gap
    top = ctx.y + SPACE["xl"]
    y = top
    if d.get("kicker"):
        y = _kicker(ctx, x, y, lw, d["kicker"])
    y = head_text(ctx, x, y, d["title"], lw, COVER, 4, ratio=1.12)
    bottom = max(y + SPACE["xl"], min_h - ctx.y - SPACE["xl"])
    ry = top + (T.line_height(TYPE["body"]) + sp(ctx, "l") if d.get("kicker") else 0)
    if d.get("subtitle"):
        ry = text_block(ctx, rx, ry, d["subtitle"], rw, TYPE["h3"], p.text2, 400, 6, lh=T.line_height(TYPE["h3"], 1.45))
    for s in (d.get("author"), d.get("date")):
        if s:
            ry = one_line(ctx, rx, ry + sp(ctx, "s"), s, rw, TYPE["body"], p.muted)
    bottom = max(bottom, ry + SPACE["xl"])
    c.line(x + lw + gap / 2, top, x + lw + gap / 2, bottom - SPACE["xl"], p.border, 1)
    for i in range(5):
        c.rect(x + i * 34, bottom - 6, 28, 6, fill=p.s(i), r=2)
    ctx.y = bottom
    return ""


for _name in VISUAL_CARD_METHODS:
    globals()[f"render_{_name}"] = _entry(_name)
_missing = [(m, v) for m, vs in VISUAL_CARD_METHODS.items() for v in vs if (m, v) not in _REG]
assert not _missing, _missing
