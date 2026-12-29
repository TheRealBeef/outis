"""How a rig is drawn: render options a style sheet switches on (rig key ``render``).

Options (all optional; ``clean(raw) -> (opts, errors)``, ``options(rig)`` = defaults + the rig's own)::

    outline   silhouette (default: one outline round the whole posed body, drawn under every part, no seams)
              | parts | none outline_width (rig px; default the rig's line width) | outline_weight (share of
              the asset's size; wins) outline_colour ("auto": a dark tone of each shape's fill, a lighter
              rim on very dark fills), inner_lines (0-1: thin per-shape lines on top of the silhouette,
              share of its width) inner_edges all (default: every outlined shape keeps its inner line) |
              colour (only where the colour changes: muzzle, inner ear, sock, hand on sleeve; seams inside
              one outline group (haunch on hips, leg segments, tail pieces) get none: ``colour_edges``
              | pixel (the character renders on a low-res grid aligned to the canvas, quantised to the rig's
              own palette, nearest-neighbour scaled up: forces the raster renderer) line_weight,
              line_colour, icon_fill (colour or none), accent ([slots]), dot_colour (tiny shapes; default
              the line colour); a fill "$ink" is the line colour as a solid shape (line_icon: a dot at any
              size); pixel_cells (the asset's size in cells), pixel_palette (rig | free) paper_shadow (0-1:
              per-part drop shadow, papercraft layers), paper_offset / paper_blur (share of the asset's
              size), grain (0-1: paper fibres inside shapes, vector), edge (0-1: irregular cut edge)
              ground_shadow ellipse (default: the soft ellipse under the feet) | long | none: the ONE ground
              shadow kind long_shadow (0-1 opacity, with ground_shadow long: the posed silhouette as one
              flat cast shadow, sheared away from ``light`` and flattened on the ground), long_shadow_length
              (1 = 45 degrees), long_shadow_height (flattening), long_shadow_colour

Colour tones: "$slot.shade" / "$slot.light" in a shape's fill = that slot's shadow / highlight tone (a rig colour
"<slot>_shade" / "<slot>_light" wins over the derived mix). Everything stays vector except ``mode: pixel``
(``form_shade`` and ``paper_shadow`` are SVG filters). Pure: no storage.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals.theme import hex_rgb, mix, rgb_hex
from src.gallery.visuals.words import close as _close, snake as _snake

OUTLINES = ("silhouette", "parts", "none")
SHADES = ("none", "tone", "light")
MODES = ("fill", "line_icon", "pixel")
PALETTES = ("rig", "free")
_INK = "#1b1612"
AUTO_OUTLINE = "auto"
AUTO_DARKEN = 0.4
AUTO_RIM_BELOW = 0.22
AUTO_RIM_MIX = 0.32
RIM_FILL_SHARE = 0.5
_ICON_CASING = 1.7
INK_SLOT = "ink"
SPEC: Dict[str, Tuple[str, Any, Any, Any]] = {
    "outline": ("choice", "silhouette", OUTLINES, None),
    "outline_width": ("number", None, 0.0, 40.0),
    "outline_weight": ("number", None, 0.0, 0.1),
    "outline_colour": ("colour", None, None, None),
    # 1 = the outline ink never melts into the dark theme (lifted to a lighter tone of its hue by the
    # outline_dark check's own measure) and very dark fills get a lighter rim of their own
    "outline_lift": ("number", 0.0, 0.0, 2.0),
    "inner_lines": ("number", 0.0, 0.0, 1.0),
    "inner_edges": ("choice", "all", ("all", "colour"), None),
    "shade": ("choice", "tone", SHADES, None),
    "light": ("number", 315.0, 0.0, 360.0),
    "shade_scope": ("choice", "whole", ("whole", "part"), None),
    "shade_amount": ("number", 0.35, 0.0, 1.0),
    "shade_size": ("number", 0.05, 0.005, 0.3),
    "shade_bands": ("int", 1, 1, 3),
    "shade_soft": ("number", 0.0, 0.0, 0.1),
    "shade_colour": ("colour", "#3a2c5a", None, None),
    "highlight": ("number", 0.0, 0.0, 1.0),
    "highlight_colour": ("colour", "#fff6e0", None, None),
    "mode": ("choice", "fill", MODES, None),
    "line_weight": ("number", 0.02, 0.002, 0.1),
    "line_colour": ("colour", None, None, None),
    "icon_fill": ("colour", "#ffffff", None, None),
    "accent": ("slots", [], None, None),
    "dot_colour": ("colour", None, None, None),
    "pixel_cells": ("int", 40, 8, 256),
    "pixel_palette": ("choice", "rig", PALETTES, None),
    "paper_shadow": ("number", 0.0, 0.0, 1.0),
    "paper_offset": ("number", 0.012, 0.0, 0.1),
    "paper_blur": ("number", 0.01, 0.0, 0.1),
    "grain": ("number", 0.0, 0.0, 1.0),
    "edge": ("number", 0.0, 0.0, 1.0),
    "ground_shadow": ("choice", "ellipse", C.ASSET_GROUND_SHADOWS, None),
    "long_shadow": ("number", 0.16, 0.0, 1.0),
    "long_shadow_length": ("number", 1.0, 0.1, 3.0),
    "long_shadow_height": ("number", 0.3, 0.05, 1.0),
    "long_shadow_colour": ("colour", "#1f3a5f", None, None),
}
_ALIASES = {"outline_color": "outline_colour", "shade_color": "shade_colour", "highlight_color": "highlight_colour",
            "line_color": "line_colour", "style": "mode", "lines": "outline", "shading": "shade",
            "drop_shadow": "paper_shadow", "texture": "grain", "cells": "pixel_cells", "palette": "pixel_palette"}
_MODE_ALIASES = {"icon": "line_icon", "line": "line_icon", "lineicon": "line_icon", "outline": "line_icon",
                 "pixels": "pixel", "pixel_art": "pixel", "sprite": "pixel", "normal": "fill", "flat": "fill"}


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _is_colour(v: Any) -> bool:
    import re
    return isinstance(v, str) and bool(v.startswith("$") or re.match(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$", v)
                                       or re.match(r"^[a-z][a-z0-9_]{0,19}$", v))


def clean(raw: Any, where: str = "render") -> Tuple[Dict[str, Any], List[str]]:
    """(the given options, cleaned; errors "path: fix")."""
    if raw in (None, "", {}):
        return {}, []
    if not isinstance(raw, dict):
        return {}, [f'{where}: an object like {{"outline": "silhouette", "shade": "light"}} (keys: {", ".join(SPEC)})']
    out: Dict[str, Any] = {}
    errs: List[str] = []
    for k0, v in raw.items():
        k = _ALIASES.get(_snake(k0), _snake(k0))
        if k not in SPEC:
            errs.append(f"{where}.{k0}: unknown render option; use {', '.join(SPEC)}" + _close(k, SPEC))
            continue
        typ, _d, lo, hi = SPEC[k]
        if typ == "choice":
            s = _snake(v)
            s = _MODE_ALIASES.get(s, s) if k == "mode" else s
            if s not in lo:
                errs.append(f"{where}.{k}: one of {', '.join(lo)}" + _close(s, lo))
            else:
                out[k] = s
        elif typ in ("number", "int"):
            n = _num(v)
            if n is None or not lo <= n <= hi:
                errs.append(f"{where}.{k}: a number {lo:g}-{hi:g}")
            else:
                out[k] = int(round(n)) if typ == "int" else n
        elif typ == "colour":
            if k == "icon_fill" and _snake(v) in ("none", "transparent"):
                out[k] = "none"
            elif _is_colour(v):
                out[k] = v
            else:
                errs.append(f"{where}.{k}: a colour: #rrggbb, $slot (rig colour) or a theme token")
        elif typ == "slots":
            vals = [v] if isinstance(v, str) else v
            if not isinstance(vals, list) or not all(isinstance(x, str) for x in vals):
                errs.append(f'{where}.{k}: colour slot names like ["shirt"] (shapes in them keep their colour)')
            else:
                out[k] = [_snake(x.lstrip("$")) for x in vals][:8]
    return out, errs


def options(rig: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: s[1] for k, s in SPEC.items()}
    meta = rig.get("asset") or {}
    style = meta.get("style")
    if style:
        from src.gallery.visuals.asset_styles import render_defaults
        out.update(render_defaults(style, meta.get("kind")))
    out.update(rig.get("render") or {})
    return out


def coat(rig: Dict[str, Any], slot: str, colour: str) -> None:
    """A catalogue colour / skin / hair param set ``slot`` to ``colour``. Styles that paint non-accent slots paper
    (line_icon) would hide it, so the slot joins the accent slots (keeps its colour) and, on a dark coat,
    the tiny-shape dots (eyes, nose) turn paper so they still show."""
    opts = options(rig)
    if opts["mode"] != "line_icon" or any(slot == a or slot.startswith(a + "_") for a in opts["accent"]):
        return
    ren = rig.setdefault("render", {})
    ren["accent"] = list(dict.fromkeys(list(opts["accent"]) + [slot]))
    if _hex(colour) and sum(hex_rgb(colour)) / 3 < 96 and not opts["dot_colour"]:
        ren["dot_colour"] = opts["icon_fill"] if opts["icon_fill"] != "none" else "#ffffff"


def is_plain(opts: Dict[str, Any]) -> bool:
    """Drawn shape by shape as before (no texture, edge or icon pass)."""
    return opts["mode"] != "line_icon" and not opts["grain"] and not opts["edge"]


# ── sizes and colours ─────────────────────────────────────────────────────

def asset_size(rig: Dict[str, Any]) -> float:
    """The asset's longest side in rig px (line weights and textures scale with it)."""
    from src.gallery.visuals import assets as AS
    x0, y0, x1, y1 = AS.fit_box(rig)
    return max(1.0, x1 - x0, y1 - y0)


def resolve(rig: Dict[str, Any], c: Any, over: Optional[Dict[str, str]] = None,
            opts: Optional[Dict[str, Any]] = None) -> Any:
    """``$slot`` / ``$slot.shade`` / ``$slot.light`` -> a colour (theme tokens pass through)."""
    if not (isinstance(c, str) and c.startswith("$")):
        return c
    slot, _dot, tone = c[1:].partition(".")
    cols = {**(rig.get("colours") or {}), **(over or {})}
    if tone in ("shade", "light"):
        own = cols.get(f"{slot}_{tone}")
        if own:
            return own
        base = cols.get(slot, "text")
        return tone_of(base, tone, opts or options(rig))
    if slot == INK_SLOT and slot not in cols:
        o = opts or options(rig)
        col = o["line_colour"] or (rig.get("line") or {}).get("colour")
        return resolve(rig, col, over, o) if col and col != c else _INK
    return cols.get(slot, "text")


def _hex(c: Any) -> bool:
    return isinstance(c, str) and c.startswith("#") and len(c) in (4, 7)


def auto_outline(fill: Any, fallback: Any) -> Any:
    """Outline colour "auto" for one shape: a dark tone of its fill, or a lighter rim for a very dark fill;
    ``fallback`` when the fill is not a hex colour (theme token, none)."""
    if not _hex(fill):
        return fallback
    r, g, b = hex_rgb(fill)
    light = (max(r, g, b) + min(r, g, b)) / 510.0
    if light < AUTO_RIM_BELOW:
        return mix(rgb_hex((r, g, b)), "#ffffff", AUTO_RIM_MIX)
    return rgb_hex(tuple(c * AUTO_DARKEN for c in (r, g, b)))


def _lab(rgb: Tuple[float, float, float]) -> Tuple[float, float, float]:
    c = [x / 255.0 for x in rgb]
    c = [((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92 for x in c]
    xyz = (0.4124 * c[0] + 0.3576 * c[1] + 0.1805 * c[2], 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2],
           0.0193 * c[0] + 0.1192 * c[1] + 0.9505 * c[2])
    f = [t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116 for t in (xyz[0] / 0.9505, xyz[1], xyz[2] / 1.089)]
    return 116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])


def dark_delta(colour: Any) -> float:
    """CIELAB delta E of a colour from the dark theme's ground (ASSET_SHEET_DARK); 99 for a non-hex colour (theme
    token)."""
    if not _hex(colour):
        return 99.0
    a, b = _lab(hex_rgb(colour)), _lab(hex_rgb(C.ASSET_SHEET_DARK))
    return math.dist(a, b)


def lift_dark(colour: Any, need: Optional[float] = None) -> Any:
    """``colour`` lifted toward a lighter tone of its own hue (mixed toward white in small steps) until it stands
    ``need`` delta E from the dark ground (default: the outline_dark check's threshold +
    ASSET_OUTLINE_LIFT_MARGIN), so an outline stays a visible ring on the dark theme; unchanged when it
    already does or is not a hex colour."""
    need = C.ASSET_OUTLINE_DARK_DE + C.ASSET_OUTLINE_LIFT_MARGIN if need is None else need
    if not _hex(colour) or dark_delta(colour) >= need:
        return colour
    base = rgb_hex(hex_rgb(colour))
    for i in range(1, 21):
        c = mix(base, "#ffffff", i * 0.04)
        if dark_delta(c) >= need:
            return c
    return mix(base, "#ffffff", 0.8)


def dark_rim(fill: Any) -> Any:
    need = max(C.ASSET_OUTLINE_DARK_DE + C.ASSET_OUTLINE_LIFT_MARGIN,
               dark_delta(fill) + C.ASSET_OUTLINE_DARK_DE * RIM_FILL_SHARE)
    return lift_dark(fill, need)


def tone_of(base: Any, tone: str, opts: Dict[str, Any], step: float = 1.0) -> Any:
    """Shadow tone (multiply toward ``shade_colour``) / highlight tone (screen toward ``highlight_colour``) of
    ``base``, the same maths as the ``form_shade`` effect; theme tokens are left alone."""
    if not _hex(base):
        return base
    b = hex_rgb(base)
    if tone == "shade":
        c = hex_rgb(opts["shade_colour"] if _hex(opts["shade_colour"]) else "#3a2c5a")
        s = opts["shade_amount"] * step
        return rgb_hex(tuple(b[i] * (1 - s + s * c[i] / 255.0) for i in range(3)))
    c = hex_rgb(opts["highlight_colour"] if _hex(opts["highlight_colour"]) else "#fff6e0")
    s = (opts["highlight"] or 0.35) * step
    return rgb_hex(tuple(255 - (255 - b[i]) * (1 - s * c[i] / 255.0) for i in range(3)))


def outline_of(rig: Dict[str, Any], opts: Dict[str, Any], over: Optional[Dict[str, str]] = None,
               size: Optional[float] = None) -> Tuple[Optional[str], float]:
    """(colour, width rig px) of the outline; colour None = no outline."""
    line = rig.get("line") or {}
    col = opts["outline_colour"] or line.get("colour")
    width = line.get("width", 0.0) if line else 0.0
    if opts["outline_width"] is not None:
        width = opts["outline_width"]
    if opts["mode"] == "pixel" and (line or opts["outline_weight"] is not None):
        width = (size if size is not None else asset_size(rig)) / opts["pixel_cells"]
    elif opts["outline_weight"] is not None:
        width = opts["outline_weight"] * (size if size is not None else asset_size(rig))
    if opts["outline"] == "none" or not width:
        return None, 0.0
    if not col:
        col = "$line" if "line" in (rig.get("colours") or {}) else _INK
    out = resolve(rig, col, over, opts)
    if opts.get("outline_lift"):  # Never melts into the dark theme
        lift = float(opts["outline_lift"])
        out = lift_dark(out, None if lift <= 1 else (C.ASSET_OUTLINE_DARK_DE + C.ASSET_OUTLINE_LIFT_MARGIN) * lift)
    return out, float(width)


# ── geometry ──────────────────────────────────────────────────────────────

def _area(pts) -> float:
    return 0.5 * sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))


def _resample(pts, step: float):
    out = []
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        k = max(1, int(L / step))
        for j in range(k):
            u = j / k
            out.append((a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u))
    return out


def _rand(seed: float):
    """Deterministic 0-1 numbers from a seed (same drawing every frame and every run)."""
    x = math.sin(seed * 12.9898 + 78.233) * 43758.5453
    while True:
        x = math.sin(x * 12.9898 + 78.233) * 43758.5453
        yield x - math.floor(x)


def _seed_of(pts, i: int) -> float:
    return round(pts[0][0], 1) * 0.731 + round(pts[0][1], 1) * 1.37 + i * 3.1 + len(pts) * 0.17


def _rough(pts, amount: float, size: float, seed: float):
    """Irregular cut edge: resampled, moved along the normals by smooth noise."""
    step = max(1.0, size * 0.025)
    rs = _resample(pts, step)
    if len(rs) < 6:
        return pts
    r = _rand(seed)
    ph = [next(r) * math.tau for _ in range(3)]
    span = math.sqrt(abs(_area(pts)))
    amp = amount * size * 0.012 * max(0.0, min(1.0, (span / size - 0.04) / 0.1))
    if amp < 0.05:
        return pts
    n = len(rs)
    cnt = _area(rs)
    sign = 1.0 if cnt > 0 else -1.0
    out = []
    for i, p in enumerate(rs):
        a, b = rs[i - 1], rs[(i + 1) % n]
        ex, ey = b[0] - a[0], b[1] - a[1]
        L = math.hypot(ex, ey) or 1.0
        nx, ny = sign * ey / L, -sign * ex / L
        u = i / n * math.tau
        w = (math.sin(u * 3 + ph[0]) * 0.5 + math.sin(u * 7 + ph[1]) * 0.3 + math.sin(u * 13 + ph[2]) * 0.2)
        out.append((p[0] + nx * w * amp, p[1] + ny * w * amp))
    return out


def _inside(pts, x: float, y: float) -> bool:
    c = False
    n = len(pts)
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i - 1], pts[i]
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / ((y1 - y0) or 1e-9) + x0:
            c = not c
    return c


def small_k(opts: Dict[str, Any], size: float) -> float:
    """0.3-1 by the drawn size in scene px (``_scale`` x asset size; 1 when unknown): a cut edge's jitter and paper
    grain fade on small drawings (a cast in a scene), where full-size noise reads as spikes and scratches."""
    sc = opts.get("_scale")
    if not sc:
        return 1.0
    return max(0.3, min(1.0, (size * sc - 60.0) / 420.0))


def _fibres(pts, base: str, amount: float, size: float, seed: float, sx: float, soft: float = 1.0
            ) -> List[Dict[str, Any]]:
    """Paper fibres inside a shape: two path elements (light, dark) of short strokes (``soft`` < 1 on small
    drawings: fewer, fainter; dark fibres only a touch darker than the paper)."""
    if not _hex(base):
        return []
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    area = abs(_area(pts))
    unit = size * 0.06
    count = int(min(36, amount * soft * area / (unit * unit) * 2.5))
    if count < 1:
        return []
    r = _rand(seed + 7.7)
    L = size * 0.012
    segs: List[List[str]] = [[], []]
    tries = 0
    made = 0
    while made < count and tries < count * 6:
        tries += 1
        x = min(xs) + next(r) * (max(xs) - min(xs))
        y = min(ys) + next(r) * (max(ys) - min(ys))
        if not _inside(pts, x, y):
            continue
        a = next(r) * math.pi
        dx, dy = math.cos(a) * L * (0.5 + next(r)), math.sin(a) * L * 0.6
        segs[made % 2].append(f"M{sx * (x - dx):.2f} {y - dy:.2f}L{sx * (x + dx):.2f} {y + dy:.2f}")
        made += 1
    w = round(max(0.4, size * 0.0035), 2)
    out = []
    for d, col in zip(segs, (mix(base, "#ffffff", 0.22), mix(base, "#000000", 0.08))):
        if d:
            out.append({"type": "path", "d": "".join(d), "fill": "none", "stroke": col, "stroke_width": w,
                        "opacity": round(min(1.0, 0.35 + 0.5 * amount) * (0.5 + 0.5 * soft), 2)})
    return out


# ── one shape -> scene elements ───────────────────────────────────────────

def _el(pts, sx: float, closed: bool) -> Dict[str, Any]:
    el: Dict[str, Any] = {"type": "path", "points": [[round(sx * x, 2), round(y, 2)] for x, y in pts]}
    if closed:
        el["closed"] = True
    return el


def glow_on_dark(els: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Its halo discs (see-through, one centre) become ``C.PROP_GLOW_DARK["rings"]`` concentric discs whose summed
    opacity falls smoothly from ``core`` inside the inner disc (x ``inner`` of its radius) to nothing at the
    outer one (power ``falloff``), in the hue at full brightness; rays get denser (x ``rays``). Three hard
    tinted discs over charcoal read as a muddy olive disc; a soft bright falloff reads as light."""
    import colorsys
    k = C.PROP_GLOW_DARK

    def bright(c: str) -> str:
        h, s_, _v = colorsys.rgb_to_hsv(*[x / 255.0 for x in hex_rgb(c)])
        return rgb_hex(tuple(round(x * 255) for x in colorsys.hsv_to_rgb(h, min(1.0, s_ * k["saturate"]), 1.0)))

    def see(el: Dict[str, Any]) -> bool:
        op = el.get("opacity")
        return isinstance(op, (int, float)) and op < 1 and _hex(el.get("fill")) and len(el.get("points") or ()) >= 3

    def centre(el):
        pts = el["points"]
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)

    def radius(el, c):
        return max(math.hypot(p[0] - c[0], p[1] - c[1]) for p in el["points"])
    halo = [e for e in els if see(e)]
    discs: List[Dict[str, Any]] = []
    if halo:
        big = max(halo, key=lambda e: radius(e, centre(e)))
        c0, r0 = centre(big), radius(big, centre(big))
        discs = [e for e in halo if math.hypot(centre(e)[0] - c0[0], centre(e)[1] - c0[1]) < 0.08 * r0
                 and radius(e, c0) > 0.5 * r0]
    out: List[Dict[str, Any]] = []
    if len(discs) >= 2:
        inner = min(discs, key=lambda e: radius(e, c0))
        r_in, colour = radius(inner, c0) * k["inner"], bright(inner["fill"])
        n = max(2, int(k["rings"]))
        prev = 0.0
        for i in range(n):
            u = 1.0 - (i + 0.5) / n
            want = k["core"] * (1.0 - u) ** k["falloff"]
            a = 1.0 - (1.0 - want) / (1.0 - prev) if prev < 1 else 0.0
            prev = want
            f = (r_in + (r0 - r_in) * (1.0 - i / n)) / max(1e-6, radius(inner, c0))
            out.append({**inner, "points": [[round(c0[0] + (p[0] - c0[0]) * f, 2), round(c0[1] + (p[1] - c0[1]) * f, 2)]
                                            for p in inner["points"]],
                        "fill": colour, "opacity": round(max(0.0, a), 4)})
    for el in els:
        if el in discs:
            continue
        el = dict(el)
        if el.get("children"):
            el["children"] = glow_on_dark(el["children"])
        if see(el):
            el["fill"] = bright(el["fill"])
            el["opacity"] = round(min(0.95, el["opacity"] * k["rays"]), 3)
        out.append(el)
    return out


def shape_elements(rig: Dict[str, Any], sh: Dict[str, Any], i: int, *, mirror: bool = False,
                   colours: Optional[Dict[str, str]] = None, opts: Optional[Dict[str, Any]] = None,
                   size: Optional[float] = None) -> List[Dict[str, Any]]:
    """Scene path elements of one clean rig shape (rig coords, x mirrored when ``mirror``)."""
    from src.gallery.visuals.rigs import shape_points
    opts = opts or options(rig)
    sx = -1.0 if mirror else 1.0
    line = rig.get("line") or {}
    icon = opts["mode"] == "line_icon"
    need_size = not is_plain(opts) or opts["outline_weight"] is not None or opts["mode"] == "pixel"
    if need_size and size is None:
        size = asset_size(rig)
    size = size or 1.0
    fill = resolve(rig, sh.get("fill"), colours, opts)
    if opts["outline"] == "parts" and not icon:
        stroke = resolve(rig, sh.get("stroke", line.get("colour") if sh["shape"] != "line" else None), colours, opts)
        sw = sh.get("stroke_width", line.get("width", 0) if stroke else 0)
    else:
        ocol, ow = outline_of(rig, opts, colours, size)
        own = sh.get("stroke")
        stroke = None if own in ("none",) or ocol is None else (resolve(rig, own, colours, opts) if own else ocol)
        sw = ow if stroke else 0
        if own and own != "none" and sh.get("stroke_width") is not None and stroke:
            sw = sh["stroke_width"]
        if opts["outline"] == "none":
            stroke, sw = None, 0
        if stroke == AUTO_OUTLINE:
            stroke = auto_outline(fill, resolve(rig, line.get("colour"), colours, opts) or _INK)
        elif stroke and opts.get("outline_lift") and _hex(fill) and _hex(stroke) and dark_delta(fill) < \
                C.ASSET_OUTLINE_DARK_DE + C.ASSET_OUTLINE_LIFT_MARGIN and \
                not str(sh.get("fill") or "").startswith("$hair"):
            stroke = dark_rim(fill)
    if icon:
        lw = opts["line_weight"] * size
        ink = resolve(rig, opts["line_colour"] or line.get("colour") or _INK, colours, opts)
        if ink in (None, "none"):
            ink = _INK
    out: List[Dict[str, Any]] = []
    for k, (pts, closed) in enumerate(shape_points(sh)):
        seed = _seed_of(pts, i * 7 + k)
        if closed and opts["edge"] and len(pts) >= 3:
            pts = _rough(pts, opts["edge"] * small_k(opts, size), size, seed)
        if not closed:
            el = _el(pts, sx, False)
            el["stroke"] = ink if icon else resolve(rig, sh.get("stroke") or sh.get("fill") or line.get("colour"),
                                                    colours, opts)
            el["stroke_width"] = round(lw, 2) if icon else sh.get("width", sh.get("stroke_width", 2))
            if sh.get("opacity") is not None:
                el["opacity"] = sh["opacity"]
            if icon and opts["icon_fill"] != "none":
                case = _el(pts, sx, False)
                case["stroke"], case["stroke_width"] = opts["icon_fill"], round(lw * _ICON_CASING, 2)
                out.append(case)
            out.append(el)
            continue
        if icon:
            el = _el(pts, sx, True)
            area = abs(_area(pts)) if len(pts) >= 3 else 0.0
            slot = str(sh.get("fill") or "")[1:].split(".")[0] if str(sh.get("fill") or "").startswith("$") else ""
            if slot == INK_SLOT or area < (lw * 2.2) ** 2 and fill not in (None, "none"):
                el["fill"] = resolve(rig, opts["dot_colour"], colours, opts) if opts["dot_colour"] else ink
                out.append(el)
                continue
            accent = slot and any(slot == a or slot.startswith(a + "_") for a in opts["accent"])
            el["fill"] = fill if accent else opts["icon_fill"]
            if sh.get("stroke") == "none" and line or el["fill"] == "none":
                out.append(el)
                el = _el(pts, sx, True)
                el["fill"] = "none"
            el["stroke"], el["stroke_width"] = ink, round(lw, 2)
            out.append(el)
            continue
        el = _el(pts, sx, True)
        el["fill"] = fill if fill is not None else "none"
        if stroke and sw:
            el["stroke"], el["stroke_width"] = stroke, sw
        if sh.get("opacity") is not None:
            el["opacity"] = sh["opacity"]
        out.append(el)
        if sh.get("holes") and stroke and sw:
            out += _hole_edges(sh, el, stroke, sw, sx, opts)
        if opts["grain"] and _hex(fill) and len(pts) >= 3:
            out += _fibres(pts, fill, opts["grain"], size, seed, sx, small_k(opts, size))
    return out


def _hole_edges(sh: Dict[str, Any], el: Dict[str, Any], stroke: Any, sw: float, sx: float,
                opts: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A poly with holes is one bridged outline; its own stroke would draw the cut. In silhouette mode it keeps the
    stroke for the outline copy (``split_outline``) and a fill-only copy covers the thin inner line along
    the cut; the outline and each hole get their edge as separate closed lines (the inner line width there;
    none without inner lines). Other modes: the shape loses its stroke, the loops carry it."""
    from src.gallery.visuals.rigs import shape_loops
    silhouette = opts["outline"] == "silhouette"
    w = sw * float(opts.get("inner_lines") or 0.0) if silhouette else sw
    out: List[Dict[str, Any]] = []
    if silhouette:
        cover = {k: v for k, v in el.items() if k not in ("stroke", "stroke_width")}
        out.append(cover)
    else:
        el.pop("stroke", None)
        el.pop("stroke_width", None)
    if w > 0:
        for loop in shape_loops(sh):
            line = _el(list(loop) + [loop[0]], sx, False)
            line.update(fill="none", stroke=stroke, stroke_width=round(w, 3))
            out.append(line)
    return out


# ── whole character (cutout._emit) ────────────────────────────────────────

_LIMB_ROOTS = ("arm_upper_l", "arm_upper_r", "leg_upper_l", "leg_upper_r", "wing_l", "wing_r")


def silhouette_groups(rig: Dict[str, Any]) -> Dict[str, str]:
    """Part id -> outline group. Silhouette mode: the body (root and everything hanging off it) is one group; each
    limb chain (upper arm / leg, wing and its children) and each extra root (grass blades) is its own, so a near
    leg shows its edge over the body and a far one sits behind the body's edge, with no seams inside a chain.
    The caller draws each group's outline just under its lowest part; a limb root listed in ``merge_outline``
    joins its parent's group (blends into the body). Parts mode: the rig's ``merge_outline`` parts as one group."""
    opts = options(rig)
    if opts["outline"] == "silhouette" or opts["mode"] == "line_icon" and opts["icon_fill"] != "none":
        out: Dict[str, str] = {}
        blend = set(rig.get("merge_outline") or [])
        for p in rig["parts"]:
            if _unlined(p):
                continue
            own = not p["parent"] or (p["std"] in _LIMB_ROOTS and p["id"] not in blend)
            out[p["id"]] = p["id"] if own else out.get(p["parent"], p["id"])
        return out
    if opts["outline"] == "parts":
        return {pid: "_merged" for pid in rig.get("merge_outline") or []}
    return {}


def _unlined(p: Dict[str, Any]) -> bool:
    """Every shape of the part (main drawing and swaps) is stroke none and at least one is see-through (a light's
    glow): it joins no outline group, so the group's ring is never drawn under it."""
    shapes = list((p.get("drawing") or {}).get("shapes") or [])
    for d in (p.get("swaps") or {}).values():
        shapes += list((d or {}).get("shapes") or [])
    return bool(shapes) and all(s.get("stroke") == "none" for s in shapes) and \
        any((s.get("opacity") if s.get("opacity") is not None else 1.0) < 1.0 for s in shapes)


def _slot_of(fill: Any) -> Optional[str]:
    """Base colour slot of a fill ("$fur.shade" -> "fur"; a hex stays itself)."""
    if not isinstance(fill, str):
        return None
    return fill[1:].split(".")[0] if fill.startswith("$") else fill.lower()


def colour_edges(rig: Dict[str, Any]) -> Dict[str, Any]:
    """``inner_edges: colour`` on a validated rig (a copy when it changes anything).

    ``inner_lines`` gives every outlined shape a thin edge, so overlapping pieces of one outline group (haunch on
    hips, leg segments, tail_1 / tail_2, an arm root on the torso) read as jointed panels. Here the rig's own
    inner lines go off (``inner_lines`` 0) and a thin open line (inner share x outline width; the outline colour,
    or with outline_colour auto the auto tone of the darker of the two fills) goes round each outlined shape whose
    colour slot differs from what it lies on: the part's first shape, or for a part's first shape its parent's
    when both share an outline group. Same slot (``$fur`` on ``$fur.shade``) or the same colour = a seam: no
    line. Borderless shapes (``stroke: none``: gloss, eyes, stripes) stay borderless, except fills in
    ``ASSET_EDGE_FEATURE_SLOTS`` (belly, inner ear, muzzle, bib), which always get the edge. Was the builder
    helper scripts/dev/assets/items/_clipart.py (packs saved with it carry ``inner_lines`` 0: no change)."""
    import copy
    from src.gallery.visuals import rigs as R
    opts = options(rig)
    share = float(opts.get("inner_lines") or 0.0)
    if opts.get("inner_edges") != "colour" or share <= 0 or opts["outline"] != "silhouette":
        return rig
    _c, ow = outline_of(rig, opts, None, asset_size(rig))
    width = round(ow * share, 3)
    rig = copy.deepcopy(rig)
    rig["render"] = {**(rig.get("render") or {}), "inner_lines": 0}
    if width <= 0:
        return rig
    groups = silhouette_groups(rig)
    by_id = {p["id"]: p for p in rig["parts"]}
    feats = set(C.ASSET_EDGE_FEATURE_SLOTS)

    def outlined(sh: Dict[str, Any]) -> bool:
        return (sh.get("shape") != "line" and (sh.get("stroke") != "none" or _slot_of(sh.get("fill")) in feats)
                and sh.get("fill") not in (None, "none") and sh.get("opacity") is None)

    def base_fill(shapes: List[Dict[str, Any]]) -> Optional[str]:
        return next((s.get("fill") for s in shapes if s.get("shape") != "line"), None)

    def edge_colour(a: Any, b: Any) -> str:
        cols = [c for c in (resolve(rig, f, None, opts) for f in (a, b)) if _hex(c)]
        if not cols:
            return "$line"
        if len(cols) == 2 and cols[0].lower() == cols[1].lower():
            return ""
        if opts.get("outline_colour") not in (None, AUTO_OUTLINE):
            return str(opts["outline_colour"])
        return auto_outline(min(cols, key=lambda c: sum(hex_rgb(c))), "$line")

    def drawing_of(part: Dict[str, Any], swap: Optional[str]) -> List[Dict[str, Any]]:
        d = (part.get("swaps") or {}).get(swap) if swap else part.get("drawing")
        return (d or {}).get("shapes") or []

    for p in rig["parts"]:
        parent = by_id.get(p.get("parent"))
        shared = parent is not None and groups.get(p["id"]) == groups.get(parent["id"])
        for swap in [None] + list(p.get("swaps") or {}):
            shapes = drawing_of(p, swap)
            gfill = base_fill(drawing_of(parent, swap) or drawing_of(parent, None)) if shared else None
            out: List[Dict[str, Any]] = []
            for k, sh in enumerate(shapes):
                out.append(sh)
                if not outlined(sh):
                    continue
                under = gfill if k == 0 else base_fill(shapes)
                if under is None or _slot_of(sh.get("fill")) == _slot_of(under):
                    continue
                colour = edge_colour(sh.get("fill"), under)
                if not colour:
                    continue
                for pts in R.shape_loops(sh):
                    if len(pts) >= 3:
                        out.append({"shape": "line", "points": [[round(x, 2), round(y, 2)] for x, y in
                                                                  list(pts) + [pts[0]]],
                                    "stroke": colour, "width": width})
            shapes[:] = out
    return rig


def split_outline(kids: List[Dict[str, Any]], rig: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Outline copies of a part's filled shapes (outline colour, twice the width: an expanded shape) for the
    under-layer; the shapes keep thin inner lines (``inner_lines``) or none (in place)."""
    inner = options(rig)["inner_lines"]
    out = []
    for k in kids:
        if (k.get("type") == "path" and k.get("closed") and k.get("stroke") not in (None, "none")
                and k.get("fill") not in (None, "none") and k.get("opacity") is None):
            sw = float(k.get("stroke_width") or 0)
            out.append({**k, "fill": k["stroke"], "stroke_width": 2 * sw})
            if inner > 0:
                k["stroke_width"] = round(sw * inner, 3)
            else:
                k.pop("stroke", None)
                k.pop("stroke_width", None)
    return out


def edge_frames(rig: Dict[str, Any], frames: List[Dict[str, Any]], groups: Dict[str, str]) -> Dict[str, Dict[int, float]]:
    """{part: {frame: 1 = its edge shows, but not at its joints; 2 = all round}} for the parts that ask (``edge`` on
    the part or in the frame's pose)."""
    out: Dict[str, Dict[int, float]] = {}
    for p in rig["parts"]:
        pid, own = p["id"], float(p.get("edge") or 0.0)
        if pid not in groups:
            continue
        on = {}
        for fi, fr in enumerate(frames):
            v = float((fr["pose"].get(pid) or {}).get("edge", own))
            if v >= 0.5:
                on[fi] = 2.0 if v >= 1.5 else 1.0
        if on:
            out[pid] = on
    return out


def overlap_edges(rig: Dict[str, Any], lined: List[Tuple[Dict[str, Any], str, set, List[Dict[str, Any]], float]],
                  edged: Dict[str, Dict[int, float]], times: List[float]) -> List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]:
    """Parts of one outline group that show their edge where they lie over each other (a part's ``edge``, or a clip's
    ``edge`` channel): [(part element, what goes just under it)], its outline ring and, at the joint with a
    neighbour drawn before it, that neighbour's fill again, so a chain keeps running through its joints.
    ``lined``: (element, part, frames it shows in, outline copies, facing) in drawing order; ``edged``: ``edge_frames``."""
    by_id = {p["id"]: p for p in rig["parts"]}
    out = []
    before: List[Tuple[Dict[str, Any], str, set, List[Dict[str, Any]], float]] = []
    for row in lined:
        el, pid, shown, ring, face = row
        mine = edged.get(pid) or {}
        on = shown & set(mine)
        if on and ring:
            extra = [_only(el, "-edge", _rewrap(el, ring), on, times)]
            for other, oid, seen, _ring, oface in before:
                both = {fi for fi in on & seen if mine[fi] < 2.0}
                child = by_id[pid] if by_id[pid]["parent"] == oid else by_id[oid] if by_id[oid]["parent"] == pid else None
                if child is None or not both or oface != face:
                    continue
                cx, cy = child["joint"][0] * face, child["joint"][1]
                sw = max(float(k.get("stroke_width") or 0.0) for k in ring) / 2
                fills = [k for k in _paths(other) if k.get("closed") and k.get("fill") not in (None, "none")]
                own = [k for k in _paths(el) if k.get("closed") and k.get("fill") not in (None, "none")]
                room = [_room_round(k["points"], cx, cy) for k in fills[:1] + own[:1]]
                reach = max(room + [0.0]) + sw * C.RIG_EDGE_JOINT_PAST
                kids = []
                for k in fills:
                    pts = _in_disc(k["points"], cx, cy, reach)
                    if len(pts) >= 3:
                        kids.append({**{a: b for a, b in k.items() if a not in ("animate", "stroke", "stroke_width")},
                                     "points": pts})
                if kids:
                    extra.append(_only(other, f"-join-{pid}", _rewrap(other, kids), both, times))
            out.append((el, extra))
        before.append(row)
    return out


def _paths(el: Dict[str, Any]) -> List[Dict[str, Any]]:
    kids = el["children"][0]["children"]
    if len(kids) == 1 and kids[0].get("type") == "group" and "scale_x" in kids[0]:
        kids = kids[0]["children"]
    return [k for k in kids if k.get("type") == "path"]


def _rewrap(el: Dict[str, Any], kids: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """``kids`` in the place of a part element's own shapes (its squash group kept)."""
    inner = el["children"][0]["children"]
    if len(inner) == 1 and inner[0].get("type") == "group" and "scale_x" in inner[0]:
        kids = [{**inner[0], "children": kids}]
    return [{**el["children"][0], "children": kids}]


def _only(el: Dict[str, Any], tail: str, children: List[Dict[str, Any]], on: set, times: List[float]
          ) -> Dict[str, Any]:
    """A copy of a part element with other shapes, seen in the frames ``on``."""
    out = {**el, "id": el["id"] + tail, "children": children, "animate": {k: v for k, v in (
        el.get("animate") or {}).items() if k != "opacity"}}
    out.pop("opacity", None)
    out.pop("effects", None)
    keys = [[times[0], 1.0 if 0 in on else 0.0, "step"]]
    for i in range(1, len(times)):
        v = 1.0 if i in on else 0.0
        if v != keys[-1][1]:
            keys.append([round((times[i - 1] + times[i]) / 2, 4), v, "step"])
    if len(keys) > 1:
        out["animate"]["opacity"] = keys
    out["opacity"] = keys[0][1]
    return out


def _room_round(pts: List[List[float]], cx: float, cy: float) -> float:
    """How far (cx, cy) is from the nearest edge of the outline round it (0 outside it)."""
    if not _inside(pts, cx, cy):
        return 0.0
    best = math.inf
    for (x0, y0), (x1, y1) in zip(pts, list(pts[1:]) + [pts[0]]):
        dx, dy = x1 - x0, y1 - y0
        u = max(0.0, min(1.0, ((cx - x0) * dx + (cy - y0) * dy) / max(1e-9, dx * dx + dy * dy)))
        best = min(best, math.hypot(x0 + u * dx - cx, y0 + u * dy - cy))
    return best


def round_root(rig: Dict[str, Any], part: Dict[str, Any], drawing: Dict[str, Any]) -> Dict[str, Any]:
    """The drawing with its root end rounded off at the joint where a body runs on from its parent (as wide there, same
    outline group; no limb on a trunk): a bend there turns no corner out past the parent's back. At rest it looks the same: only what the parent covers."""
    par = next((p for p in rig["parts"] if p["id"] == part.get("parent")), None)
    shapes = drawing.get("shapes") or []
    top = shapes[0] if shapes else {}
    under = ((par or {}).get("drawing") or {}).get("shapes") or [{}]
    if par is None or top.get("shape") != "poly" or under[0].get("shape") != "poly" \
            or top.get("fill") != under[0].get("fill") or len(top["points"]) < C.RIG_ROOT_MIN_POINTS:
        return drawing
    jx, jy = part["joint"]
    kid = next((p for p in rig["parts"] if p.get("parent") == part["id"]), None)
    ways = [(jx - par["joint"][0], jy - par["joint"][1])] + (
        [(kid["joint"][0] - jx, kid["joint"][1] - jy)] if kid is not None else [])
    ways = [(x / d, y / d) for x, y in ways for d in [math.hypot(x, y)] if d > 1e-6]
    ax, ay = sum(w[0] for w in ways), sum(w[1] for w in ways)
    r = max(_room_round(top["points"], jx, jy), _room_round(under[0]["points"], jx, jy)) * C.RIG_ROOT_ROUND
    n = math.hypot(ax, ay)
    if r <= 0 or n < 1e-6:
        return drawing
    wide = [max([abs((x - jx) * ay - (y - jy) * ax) / n for x, y in s["points"]
                 if abs((x - jx) * ax + (y - jy) * ay) / n < r] + [0.0]) for s in (top, under[0])]
    if min(wide) < C.RIG_ROOT_LIKE * max(wide):
        return drawing
    pts, cut = [], False
    for x, y in top["points"]:
        d = math.hypot(x - jx, y - jy)
        if d > r and (x - jx) * ax + (y - jy) * ay < 0 and _inside(under[0]["points"], x, y):
            x, y, cut = jx + (x - jx) * r / d, jy + (y - jy) * r / d, True
        pts.append([round(x, 2), round(y, 2)])
    return {**drawing, "shapes": [{**top, "points": pts}] + list(shapes[1:])} if cut else drawing


def _in_disc(pts: List[List[float]], cx: float, cy: float, r: float, n: int = 24) -> List[List[float]]:
    """The outline cut to a disc."""
    got = [tuple(p) for p in pts]
    for i in range(n):
        a = math.tau * i / n
        ux, uy = math.cos(a), math.sin(a)
        keep, prev = [], got[-1] if got else None
        for q in got:
            d0 = (prev[0] - cx) * ux + (prev[1] - cy) * uy - r
            d1 = (q[0] - cx) * ux + (q[1] - cy) * uy - r
            if (d0 <= 0) != (d1 <= 0):
                u = d0 / (d0 - d1)
                keep.append((prev[0] + (q[0] - prev[0]) * u, prev[1] + (q[1] - prev[1]) * u))
            if d1 <= 0:
                keep.append(q)
            prev = q
        got = keep
        if len(got) < 3:
            return []
    return [[round(x, 2), round(y, 2)] for x, y in got]


def part_effects(rig: Dict[str, Any], k: float) -> List[Dict[str, Any]]:
    """Effects on every part group: light shading per part (``shade_scope: part``) and the papercraft drop
    shadow (each layer casts one on those below; scene px, away from the light). [] when off."""
    opts = options(rig)
    out = shade_effects(rig, k) if opts["shade_scope"] == "part" else []
    if not opts["paper_shadow"]:
        return out
    size = asset_size(rig) * k
    a = math.radians(opts["light"])
    from src import constants as C
    off = max(opts["paper_offset"] * size, C.ASSET_PAPER_MIN_OFFSET_PX)
    return out + [{"kind": "drop_shadow", "dx": round(-math.cos(a) * off, 2), "dy": round(-math.sin(a) * off, 2),
                   "blur": round(max(opts["paper_blur"] * size, off * 0.8), 2), "colour": "#000000",
                   "opacity": round(opts["paper_shadow"], 2)}]


def shade_effects(rig: Dict[str, Any], k: float) -> List[Dict[str, Any]]:
    """``form_shade`` for the light shading (scene px), [] when off."""
    opts = options(rig)
    if opts["shade"] != "light" or opts["mode"] == "line_icon":
        return []
    size = asset_size(rig) * k
    _c, ow = outline_of(rig, opts, None, size / k) if opts["outline"] == "silhouette" else (None, 0.0)
    return [{"kind": "form_shade", "light": opts["light"], "width": round(opts["shade_size"] * size, 2),
             "inset": round(min(50.0, ow * k), 2),
             "strength": opts["shade_amount"], "bands": opts["shade_bands"],
             "softness": round(opts["shade_soft"] * size, 2),
             "colour": opts["shade_colour"] if _hex(opts["shade_colour"]) else "#3a2c5a",
             "highlight": opts["highlight"],
             "highlight_colour": opts["highlight_colour"] if _hex(opts["highlight_colour"]) else "#fff6e0"}]


def palette(rig: Dict[str, Any], over: Optional[Dict[str, str]] = None) -> List[str]:
    """The rig's colours, their tones in use and its outline colour: the pixel style's palette (hex only)."""
    opts = options(rig)
    cols = {**(rig.get("colours") or {}), **(over or {})}
    out = []
    for c in cols.values():
        if _hex(c):
            out.append(c)
            if opts["shade"] == "light":
                for b in range(1, max(1, int(opts["shade_bands"])) + 1):
                    out.append(tone_of(c, "shade", opts, b / max(1, int(opts["shade_bands"]))))
                if opts["shade_soft"]:
                    out.append(tone_of(c, "shade", opts, 0.5))
                if opts["highlight"]:
                    out.append(tone_of(c, "light", opts))
    todo, marks = [rig.get("parts") or []], set()
    while todo:
        node = todo.pop()
        if isinstance(node, dict):
            todo.extend(node.values())
        elif isinstance(node, list):
            todo.extend(node)
        elif isinstance(node, str) and node.startswith("$") and node.endswith((".shade", ".light")):
            marks.add(node)
    out.extend(c for c in (resolve(rig, m, over, opts) for m in sorted(marks)) if _hex(c))
    ocol, _w = outline_of(rig, opts, over, 1.0)
    if _hex(ocol):
        out.append(ocol)
    seen = []
    for c in out:
        c = rgb_hex(hex_rgb(c))
        if c not in seen:
            seen.append(c)
    return seen[:64]


def body_wrap(els: List[Dict[str, Any]], rig: Dict[str, Any], k: float, gid: str,
              over: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """The character's body (ground shadow apart) in one group with the whole-silhouette effects: light shading
    (``form_shade``, SVG filter) and the pixel style (``pixel_art``: grid = the asset's size / pixel_cells,
    aligned to the canvas so motion snaps to it, the rig's palette; raster). The ground shadow snaps to the same
    grid with its own soft alpha."""
    opts = options(rig)
    if opts["ground_shadow"] != "ellipse" and len(els) > 1 and els[0].get("id") is None:
        ground = _hide(els[0])
        els = [ground] + ([long_shadow(els[1:], opts, els[0], gid)] if opts["ground_shadow"] == "long" else []) \
            + els[1:]
    stack = shade_effects(rig, k) if opts["shade_scope"] == "whole" else []
    pixel = opts["mode"] == "pixel"
    if not els or not (stack or pixel):
        return els
    shadow = [e for e in els[:1] if e.get("id") is None]
    body = els[len(shadow):]
    out = list(shadow)
    if pixel:
        cell = max(1.0, round(asset_size(rig) * k / opts["pixel_cells"], 3))
        cols = " ".join(palette(rig, over)) if opts["pixel_palette"] == "rig" else ""
        ocol, _w = outline_of(rig, opts, over, 1.0)
        stack = stack + [{"kind": "pixel_art", "size": cell, "colours": cols, "alpha": "cut",
                          **({"ink": ocol} if cols and _hex(ocol) else {})}]
        if shadow:
            out = [{"type": "group", "children": shadow,
                    "effects": [{"kind": "pixel_art", "size": cell, "colours": "", "alpha": "step"}]}]
    out.append({"type": "group", "id": gid, "children": body, "effects": stack})
    return out


# ── long shadow ───────────────────────────────────────────────────────────

def _hide(el: Dict[str, Any]) -> Dict[str, Any]:
    """A copy of the ground shadow element drawn invisible (opacity 0 on every shape)."""
    out = {k: v for k, v in el.items() if k != "children"}
    if el.get("children"):
        out["children"] = [_hide(c) for c in el["children"]]
    elif el.get("type") not in ("group", None):
        out["opacity"] = 0
    return out


def shear_parts(c: float, sy: float) -> Tuple[float, float, float, float]:
    """[[1, c], [0, sy]] (x' = x + c * y, y' = sy * y) as rotate phi . scale (sx, sy) . rotate theta, the
    transforms scene groups have (degrees, scales): (phi, sx, sy, theta)."""
    m00, m01, m10, m11 = 1.0, c, 0.0, sy
    e, f, g, h = (m00 + m11) / 2, (m00 - m11) / 2, (m10 + m01) / 2, (m10 - m01) / 2
    q, r = math.hypot(e, h), math.hypot(f, g)
    a1, a2 = math.atan2(g, f), math.atan2(h, e)
    return math.degrees((a2 + a1) / 2), q + r, q - r, math.degrees((a2 - a1) / 2)


def _flat_copy(els: List[Dict[str, Any]], colour: str) -> List[Dict[str, Any]]:
    out = []
    for e in els:
        if not isinstance(e, dict) or e.get("type") in ("face", "image", "sprite", "text"):
            continue
        c = {k: v for k, v in e.items() if k != "effects"}
        if c.get("id"):
            c["id"] = f"{c['id']}-ls"
        if c.get("fill") not in (None, "none"):
            c["fill"] = colour
        if c.get("stroke") not in (None, "none"):
            c["stroke"] = colour
        for key in ("children", "elements"):
            if isinstance(c.get(key), list):
                c[key] = _flat_copy(c[key], colour)
        out.append(c)
    return out


def long_shadow(body: List[Dict[str, Any]], opts: Dict[str, Any], ground: Dict[str, Any], gid: str
                ) -> Dict[str, Any]:
    """The character's flat cast shadow: the posed silhouette in one colour, sheared away from the light and
    flattened onto the ground (pivot = the ground shadow's point, so it follows the character), one opacity."""
    a = math.radians(opts["light"])
    away = -1.0 if math.cos(a) > 1e-6 else 1.0
    c = -away * opts["long_shadow_length"] * opts["long_shadow_height"]
    phi, s1, s2, theta = shear_parts(c, opts["long_shadow_height"])
    gx, gy = float(ground.get("x", 0.0)), float(ground.get("y", 0.0))
    anim = ground.get("animate") or {}
    back = {k: [[kk[0], -kk[1]] + list(kk[2:]) for kk in v] for k, v in anim.items() if k in ("x", "y")}
    colour = opts["long_shadow_colour"] if _hex(opts["long_shadow_colour"]) else "#1f3a5f"
    inner = {"type": "group", "x": -gx, "y": -gy, "children": _flat_copy(body, colour)}
    if back:
        inner["animate"] = back
    out = {"type": "group", "id": f"{gid}-long-shadow", "x": gx, "y": gy, "origin": "xy", "rotate": round(phi, 4),
           "scale_x": round(s1, 5), "scale_y": round(s2, 5), "opacity": round(opts["long_shadow"], 3),
           "children": [{"type": "group", "x": 0, "y": 0, "origin": "xy", "rotate": round(theta, 4),
                         "children": [inner]}]}
    fwd = {k: v for k, v in anim.items() if k in ("x", "y")}
    if fwd:
        out["animate"] = fwd
    return out


# ── pixel_art effect (effects.py row; numpy on an RGBA layer) ─────────────

def pixel_grid(cast: Dict[str, Tuple[Dict[str, Any], float]]) -> Dict[str, Tuple[float, float]]:
    """One cell size for every pixel-style asset of a cast ({id: (rig, k)}), so two sprites in one frame share a
    grid. With real sizes (2+ assets with size_cm) the cell is the reference person's height
    (ASSET_PIXEL_REF_CM) / its style's pixel_cells, and an asset under ASSET_PIXEL_MIN_CELLS tall is
    enlarged to that (breaks real scale on purpose: a mug of 4 cells is a speck); else the biggest asset's
    own cell. {id: (that asset's pixel_cells on the shared grid, size multiplier)}; {} when no asset is
    pixel style."""
    from src import constants as C
    from src.gallery.visuals import assets as AS
    pix = {cid: (rig, k) for cid, (rig, k) in cast.items() if options(rig)["mode"] == "pixel"}
    if not pix:
        return {}
    real = {cid: AS.real_height_cm(rig) for cid, (rig, k) in pix.items()}
    sized = sum(1 for _cid, (rig, _k) in cast.items() if AS.real_height_cm(rig)) >= 2
    cands = []
    for cid, (rig, k) in pix.items():
        x0, y0, x1, y1 = AS.fit_box(rig)
        if sized and real[cid]:
            cands.append(max(1.0, y1 - y0) * k / real[cid] * C.ASSET_PIXEL_REF_CM / options(rig)["pixel_cells"])
    if not cands:
        cands = [asset_size(rig) * k / options(rig)["pixel_cells"] for rig, k in pix.values()]
        sized = False
    cell = max(1.0, sorted(cands)[len(cands) // 2])
    out = {}
    for cid, (rig, k) in pix.items():
        x0, y0, x1, y1 = AS.fit_box(rig)
        tall = max(1.0, y1 - y0) * k / cell
        mult = C.ASSET_PIXEL_MIN_CELLS / tall if sized and tall < C.ASSET_PIXEL_MIN_CELLS else 1.0
        out[cid] = (round(asset_size(rig) * k * mult / cell, 4), mult)
    return out


def pixel_art(rgb, alpha, size_px: float, colours: str, cut: bool, origin=(0, 0), ss: int = 1, ink: str = ""):
    """Low-res grid aligned to the canvas (cells of ``size_px`` canvas px, a whole number of output px),
    premultiplied average per cell, colours snapped to ``colours`` (hex list; empty = kept), alpha cut at half
    cover (``cut``) or averaged; nearest-neighbour back to full size."""
    import numpy as np
    h, w = rgb.shape[:2]
    ss = max(1, int(ss))
    b = max(ss, int(round(size_px / ss)) * ss)
    ox, oy = int(origin[0]), int(origin[1])
    cxa = (np.arange(w) + ox) // b
    cya = (np.arange(h) + oy) // b
    c0x, c0y = int(cxa[0]), int(cya[0])
    cx, cy = cxa - c0x, cya - c0y
    nx, ny = int(cx[-1]) + 1, int(cy[-1]) + 1
    idx = (cy[:, None] * nx + cx[None, :]).ravel()
    a = (alpha.astype(np.float32) / 255.0) if alpha is not None else np.ones((h, w), np.float32)
    af = a.ravel()
    full = float(b * b)
    asum = np.bincount(idx, weights=af, minlength=nx * ny)
    cov = np.clip(asum / full, 0.0, 1.0)
    col = np.zeros((nx * ny, 3), np.float32)
    for ch in range(3):
        col[:, ch] = np.bincount(idx, weights=rgb[..., ch].astype(np.float32).ravel() * af, minlength=nx * ny)
    col /= np.maximum(asum, 1e-6)[:, None]
    pal = [hex_rgb(c) for c in colours.split() if _hex(c)] if colours else []
    if pal:
        P = np.array(pal, np.float32)
        dist = ((col[:, None, :] - P[None, :, :]) ** 2).sum(-1)
        # Snap only to palette colours drawn in that cell (each px snapped first), so an edge cell between
        # cream and orange never turns into an unrelated palette colour (green eye, pink nose)
        px = rgb.reshape(-1, 3).astype(np.float32)
        near = np.empty(px.shape[0], np.int64)
        for i0 in range(0, px.shape[0], 262144):
            chunk = px[i0:i0 + 262144]
            near[i0:i0 + 262144] = ((chunk[:, None, :] - P[None, :, :]) ** 2).sum(-1).argmin(1)
        seen = np.bincount(idx * len(pal) + near, weights=af, minlength=nx * ny * len(pal)).reshape(nx * ny, -1)
        dist = np.where(seen >= 0.08 * full, dist, np.inf)
        dist[~np.isfinite(dist).any(1)] = 0.0
        pick = dist.argmin(1)
        if _hex(ink):  # The outline wins a cell it covers nearly half of (a white cat's
            ii = int(((P - np.array(hex_rgb(ink), np.float32)) ** 2).sum(-1).argmin())
            pick = np.where(seen[:, ii] >= 0.45 * full, ii, pick)
        col = P[pick]
    if cut == "step":
        peak = float(cov.max()) if cov.size else 0.0
        acell = np.where(cov >= 0.5 * peak, round(peak * 255.0), 0.0)
    elif cut:
        acell = np.where(cov >= 0.5, 255.0, 0.0)
    else:
        acell = np.round(cov * 255.0)
    out_rgb = col[idx].reshape(h, w, 3)
    out_a = acell[idx].reshape(h, w)
    return np.clip(out_rgb + 0.5, 0, 255).astype(np.uint8), out_a.astype(np.uint8)
