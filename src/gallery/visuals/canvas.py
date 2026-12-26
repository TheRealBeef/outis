"""Tiny scene graph, SVG and PNG backends. Colours opaque hex only: PNG never composites alpha."""
from __future__ import annotations

import base64
import functools
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

from src.gallery.visuals import text as T

Point = Tuple[float, float]

_MAX_WORK_PIXELS = 48_000_000


@dataclass
class Shape:
    kind: str
    data: Dict = field(default_factory=dict)


class Canvas:
    def __init__(self, width: float, height: float, background: str, family: str = "mono"):
        self.width = float(width)
        self.height = float(height)
        self.background = background
        self.family = family if family in T.CSS_FAMILY else "mono"
        self.shapes: List[Shape] = []
        self.weights_used: Dict[Tuple[str, int], set] = {}
        self.title = ""
        self.desc = ""
        self.gradient: Optional[Dict] = None

    # ── primitives ────────────────────────────────────────────────────────────

    def rect(self, x, y, w, h, fill=None, stroke=None, sw=1.0, r=0.0, corners=None, dash=None):
        """``corners`` = (tl, tr, br, bl) booleans for partial rounding."""
        if w <= 0 or h <= 0:
            return
        self.shapes.append(Shape("rect", dict(x=x, y=y, w=w, h=h, fill=fill, stroke=stroke, sw=sw,
                                              r=max(0.0, min(r, w / 2, h / 2)), corners=corners, dash=dash)))

    def line(self, x1, y1, x2, y2, stroke, sw=1.0, dash=None, cap="butt"):
        self.shapes.append(Shape("polyline", dict(points=[(x1, y1), (x2, y2)], stroke=stroke, sw=sw,
                                                  dash=dash, cap=cap)))

    def polyline(self, points: Sequence[Point], stroke, sw=1.0, dash=None, cap="round"):
        if len(points) >= 2:
            self.shapes.append(Shape("polyline", dict(points=list(points), stroke=stroke, sw=sw,
                                                      dash=dash, cap=cap)))

    def polygon(self, points: Sequence[Point], fill=None, stroke=None, sw=1.0):
        if len(points) >= 3:
            self.shapes.append(Shape("polygon", dict(points=list(points), fill=fill, stroke=stroke, sw=sw)))

    def curve(self, points: Sequence[Point], stroke, sw=1.0, dash=None):
        """Smooth curve through ``points`` (Catmull-Rom as cubic Beziers)."""
        pts = list(points)
        if len(pts) < 2:
            return
        if len(pts) == 2:
            self.polyline(pts, stroke, sw, dash)
            return
        segs = []
        for i in range(len(pts) - 1):
            p0 = pts[i - 1] if i > 0 else pts[i]
            p1, p2 = pts[i], pts[i + 1]
            p3 = pts[i + 2] if i + 2 < len(pts) else p2
            c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
            c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
            segs.append((p1, c1, c2, p2))
        self.shapes.append(Shape("bezier", dict(segs=segs, stroke=stroke, sw=sw, dash=dash)))

    def bezier(self, p1: Point, c1: Point, c2: Point, p2: Point, stroke, sw=1.0, dash=None):
        self.shapes.append(Shape("bezier", dict(segs=[(p1, c1, c2, p2)], stroke=stroke, sw=sw, dash=dash)))

    def circle(self, cx, cy, r, fill=None, stroke=None, sw=1.0):
        self.shapes.append(Shape("circle", dict(cx=cx, cy=cy, r=r, fill=fill, stroke=stroke, sw=sw)))

    def wedge(self, cx, cy, r_outer, r_inner, a0, a1, fill):
        """Annular sector; angles in radians, 0 = 12 o'clock, clockwise."""
        if a1 - a0 <= 1e-6:
            return
        self.shapes.append(Shape("wedge", dict(cx=cx, cy=cy, ro=r_outer, ri=r_inner, a0=a0, a1=a1, fill=fill)))

    def text(self, x, y, s, size, fill, weight=400, anchor="start", family=None):
        """Single line of text; ``y`` is the baseline."""
        s = str(s or "")
        if not s:
            return
        fam = family or self.family
        weight = T.norm_weight(fam, weight)
        self.weights_used.setdefault((fam, weight), set()).update(s)
        self.shapes.append(Shape("text", dict(x=x, y=y, s=s, size=size, fill=fill, weight=weight,
                                              anchor=anchor, family=fam)))

    def lines(self, x, top, lines: Sequence[str], size, fill, weight=400, anchor="start", lh=None,
              family=None) -> float:
        """Draw wrapped lines from ``top``; returns bottom."""
        lh = lh or T.line_height(size)
        for i, line in enumerate(lines):
            self.text(x, baseline(top + i * lh, lh, size), line, size, fill, weight, anchor, family)
        return top + lh * len(lines)

    def arrow_head(self, tip: Point, frm: Point, size: float, fill: str):
        ang = math.atan2(tip[1] - frm[1], tip[0] - frm[0])
        left = (tip[0] - size * math.cos(ang - 0.42), tip[1] - size * math.sin(ang - 0.42))
        right = (tip[0] - size * math.cos(ang + 0.42), tip[1] - size * math.sin(ang + 0.42))
        back = (tip[0] - size * 0.7 * math.cos(ang), tip[1] - size * 0.7 * math.sin(ang))
        self.polygon([tip, left, back, right], fill=fill)

    # ── SVG ───────────────────────────────────────────────────────────────────

    def to_svg(self, embed_fonts: bool = True) -> str:
        w, h = _n(self.width), _n(self.height)
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
               f'viewBox="0 0 {w} {h}" role="img" font-family="{escape(T.CSS_FAMILY[self.family], _ATTR)}">']
        if self.title:
            out.append(f"<title>{escape(self.title)}</title>")
        if self.desc:
            out.append(f"<desc>{escape(self.desc)}</desc>")
        if embed_fonts:
            css = _font_face_css(self.weights_used)
            if css:
                out.append(f"<style>{css}</style>")
        out.append(f'<rect width="{w}" height="{h}" fill="{self.background}"/>')
        if self.gradient:
            out.append(_svg_gradient(self.gradient, w, h))
        out.extend(_tagged_runs(self))
        out.append("</svg>")
        return "".join(out)

    # ── PNG ───────────────────────────────────────────────────────────────────

    def to_png(self, scale: float = 2.0) -> bytes:
        return self.to_raster("png", scale)

    def to_raster(self, fmt: str = "png", scale: float = 2.0) -> bytes:
        """``png`` or ``webp`` (lossless) bytes."""
        from src.gallery.visuals.encode import encode_still
        return encode_still(self.to_image(scale), fmt)

    def to_image(self, scale: float = 2.0):
        from PIL import Image, ImageDraw
        ss = 2
        while ss > 1 and (self.width * scale * ss) * (self.height * scale * ss) > _MAX_WORK_PIXELS:
            ss -= 1
        while scale > 1 and (self.width * scale) * (self.height * scale) > _MAX_WORK_PIXELS:
            scale -= 0.5
        k = scale * ss
        size = (max(1, int(round(self.width * k))), max(1, int(round(self.height * k))))
        img = Image.new("RGB", size, self.background)
        if self.gradient:
            img = _png_gradient(self.gradient, size)
        draw = ImageDraw.Draw(img)
        for shape in self.shapes:
            _png_shape(draw, shape, k)
        if ss > 1:
            img = img.resize((max(1, int(round(self.width * scale))), max(1, int(round(self.height * scale)))),
                             Image.Resampling.LANCZOS)
        return img


def _svg_gradient(g: Dict, w: str, h: str) -> str:
    """full-page gradient rect (objectBoundingBox units; angle 0 = left to right, 90 = down)."""
    c0, c1 = g["stops"]
    stops = f'<stop offset="0" stop-color="{c0}"/><stop offset="1" stop-color="{c1}"/>'
    if g.get("kind") == "radial":
        r = 0.5 * float(g.get("spread", 1.0))
        grad = (f'<radialGradient id="pageg" cx="{_n(g.get("cx", 0.5))}" cy="{_n(g.get("cy", 0.45))}" '
                f'r="{_n(r)}">{stops}</radialGradient>')
    else:
        grad = (f'<linearGradient id="pageg" gradientTransform="rotate({_n(g.get("angle", 90))} 0.5 0.5)">'
                f'{stops}</linearGradient>')
    return f'<defs>{grad}</defs><rect width="{w}" height="{h}" fill="url(#pageg)"/>'


def _png_gradient(g: Dict, size):
    """The same gradient as an RGB image (numpy)."""
    import numpy as np
    from PIL import Image
    from src.gallery.visuals.theme import hex_rgb
    W, H = size
    c0 = np.array(hex_rgb(g["stops"][0]), dtype=np.float32)
    c1 = np.array(hex_rgb(g["stops"][1]), dtype=np.float32)
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
    if g.get("kind") == "radial":
        cx, cy = float(g.get("cx", 0.5)) * W, float(g.get("cy", 0.45)) * H
        r = max(1.0, 0.5 * float(g.get("spread", 1.0)) * math.hypot(W, H) / math.sqrt(2))
        t = np.hypot(xs - cx, ys - cy) / r
    else:
        a = math.radians(float(g.get("angle", 90)))
        ca, sa = math.cos(a), math.sin(a)
        half = max(1.0, (abs(W * ca) + abs(H * sa)) / 2)
        t = 0.5 + ((xs - W / 2) * ca + (ys - H / 2) * sa) / (2 * half)
    t = np.clip(t, 0, 1)[..., None]
    arr = (c0 + (c1 - c0) * t).round().astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def baseline(top: float, lh: float, size: float) -> float:
    """Baseline that centres capitals in a line box."""
    return top + lh / 2 + size * 0.35


# ── SVG helpers ───────────────────────────────────────────────────────────

_ATTR = {'"': "&quot;"}


def _n(v: float) -> str:
    s = f"{float(v):.2f}".rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def _paint(fill, stroke, sw, dash=None, cap=None) -> str:
    parts = [f'fill="{fill}"' if fill else 'fill="none"']
    if stroke:
        parts.append(f'stroke="{stroke}" stroke-width="{_n(sw)}"')
        if dash:
            parts.append(f'stroke-dasharray="{" ".join(_n(d) for d in dash)}"')
        if cap:
            parts.append(f'stroke-linecap="{cap}" stroke-linejoin="round"')
    return " ".join(parts)


def _rounded_path(x, y, w, h, r, corners) -> str:
    tl, tr, br, bl = corners
    rtl, rtr, rbr, rbl = (r if c else 0 for c in (tl, tr, br, bl))
    d = [f"M{_n(x + rtl)} {_n(y)}", f"H{_n(x + w - rtr)}"]
    if rtr:
        d.append(f"A{_n(rtr)} {_n(rtr)} 0 0 1 {_n(x + w)} {_n(y + rtr)}")
    d.append(f"V{_n(y + h - rbr)}")
    if rbr:
        d.append(f"A{_n(rbr)} {_n(rbr)} 0 0 1 {_n(x + w - rbr)} {_n(y + h)}")
    d.append(f"H{_n(x + rbl)}")
    if rbl:
        d.append(f"A{_n(rbl)} {_n(rbl)} 0 0 1 {_n(x)} {_n(y + h - rbl)}")
    d.append(f"V{_n(y + rtl)}")
    if rtl:
        d.append(f"A{_n(rtl)} {_n(rtl)} 0 0 1 {_n(x + rtl)} {_n(y)}")
    return "".join(d) + "Z"


def _polar(cx, cy, r, a) -> Point:
    return cx + r * math.sin(a), cy - r * math.cos(a)


def _tagged_runs(canvas) -> List[str]:
    """Shapes of one animation part (charts: bar / series / slice / point, diagrams: node / edge, cards: item) in
    one <g data-outis-id="<kind>:<name>"> (animate._item_name: series / category / slice as the call named
    it); the rest as drawn."""
    from src.gallery.visuals.animate import _item_name
    parts = getattr(canvas, "anim_parts", None) or {}
    out: List[str] = []
    run_pid, run = None, []

    def flush():
        if not run:
            return
        if run_pid:
            who = _item_name(run_pid, parts)
            out.append(f'<g data-outis-id="{escape(who, _ATTR)}">' + "".join(run) + "</g>")
        else:
            out.extend(run)
    for shape in canvas.shapes:
        pid = shape.data.get("_part")
        if pid != run_pid:
            flush()
            run_pid, run = pid, []
        run.append(_svg_shape(shape, canvas.family))
    flush()
    return out


def _svg_shape(shape: Shape, root: str = "mono") -> str:
    d = shape.data
    k = shape.kind
    if k == "rect":
        paint = _paint(d["fill"], d["stroke"], d["sw"], d.get("dash"))
        if d["corners"] and d["r"]:
            return f'<path d="{_rounded_path(d["x"], d["y"], d["w"], d["h"], d["r"], d["corners"])}" {paint}/>'
        rx = f' rx="{_n(d["r"])}"' if d["r"] else ""
        return (f'<rect x="{_n(d["x"])}" y="{_n(d["y"])}" width="{_n(d["w"])}" height="{_n(d["h"])}"'
                f'{rx} {paint}/>')
    if k == "polyline":
        pts = " ".join(f"{_n(x)},{_n(y)}" for x, y in d["points"])
        return f'<polyline points="{pts}" {_paint(None, d["stroke"], d["sw"], d.get("dash"), d.get("cap") or "butt")}/>'
    if k == "polygon":
        pts = " ".join(f"{_n(x)},{_n(y)}" for x, y in d["points"])
        return f'<polygon points="{pts}" {_paint(d["fill"], d["stroke"], d["sw"])}/>'
    if k == "bezier":
        segs = d["segs"]
        path = [f"M{_n(segs[0][0][0])} {_n(segs[0][0][1])}"]
        for _p1, c1, c2, p2 in segs:
            path.append(f"C{_n(c1[0])} {_n(c1[1])} {_n(c2[0])} {_n(c2[1])} {_n(p2[0])} {_n(p2[1])}")
        return f'<path d="{"".join(path)}" {_paint(None, d["stroke"], d["sw"], d.get("dash"), "round")}/>'
    if k == "circle":
        return (f'<circle cx="{_n(d["cx"])}" cy="{_n(d["cy"])}" r="{_n(d["r"])}" '
                f'{_paint(d["fill"], d["stroke"], d["sw"])}/>')
    if k == "wedge":
        cx, cy, ro, ri, a0, a1 = d["cx"], d["cy"], d["ro"], d["ri"], d["a0"], d["a1"]
        if a1 - a0 >= 2 * math.pi - 1e-6:
            a1 = a0 + 2 * math.pi - 1e-4
        large = 1 if a1 - a0 > math.pi else 0
        p0, p1 = _polar(cx, cy, ro, a0), _polar(cx, cy, ro, a1)
        path = f"M{_n(p0[0])} {_n(p0[1])}A{_n(ro)} {_n(ro)} 0 {large} 1 {_n(p1[0])} {_n(p1[1])}"
        if ri > 0:
            q1, q0 = _polar(cx, cy, ri, a1), _polar(cx, cy, ri, a0)
            path += f"L{_n(q1[0])} {_n(q1[1])}A{_n(ri)} {_n(ri)} 0 {large} 0 {_n(q0[0])} {_n(q0[1])}Z"
        else:
            path += f"L{_n(cx)} {_n(cy)}Z"
        return f'<path d="{path}" fill="{d["fill"]}"/>'
    if k == "text":
        anchor = {"start": "start", "middle": "middle", "end": "end"}[d["anchor"]]
        fam = ""
        weight = f' font-weight="{d["weight"]}"' if d["weight"] != 400 else ""
        return (f'<text x="{_n(d["x"])}" y="{_n(d["y"])}" font-size="{_n(d["size"])}"{weight}{fam} '
                f'fill="{d["fill"]}" text-anchor="{anchor}" xml:space="preserve"'
                f'{_family_attr(d["family"], root)}>{escape(d["s"])}</text>')
    return ""


def _family_attr(family: str, root: str = "mono") -> str:
    """font-family attribute when a text's face differs from the <svg> root's."""
    if family == root or family not in T.CSS_FAMILY:
        return ""
    return f' font-family="{escape(T.CSS_FAMILY[family], _ATTR)}"'


def _font_face_css(used: Dict[Tuple[str, int], set]) -> str:
    """@font-face rules carrying only the glyphs drawn (the vector writer's subsetting), under the face's real
    family name."""
    rules = []
    for (family, weight), chars in sorted(used.items()):
        rule = _face_rule(family, weight, "".join(sorted(chars)))
        if rule:
            rules.append(rule)
    return "".join(rules)


@functools.lru_cache(maxsize=64)
def _face_rule(family: str, weight: int, chars: str) -> str:
    from src.gallery.visuals.vector import _font_data
    got = _font_data(T.font_path(family, weight), set(chars))
    if not got:
        return ""
    mime, raw = got
    fmt = {"font/woff2": "woff2", "font/woff": "woff", "font/ttf": "truetype"}.get(mime, "truetype")
    return (f"@font-face{{font-family:'{T.SVG_FONT_NAME[family]}';font-weight:{weight};"
            f"src:url(data:{mime};base64,{base64.b64encode(raw).decode('ascii')}) format('{fmt}');}}")


# ── PNG helpers ───────────────────────────────────────────────────────────

def _dash_segments(points: Sequence[Point], dash: Sequence[float]) -> List[List[Point]]:
    """Split a polyline into dash segments (logical units)."""
    out: List[List[Point]] = []
    pattern = [max(0.5, float(v)) for v in dash] or [4.0, 4.0]
    idx, left, on = 0, pattern[0], True
    cur: List[Point] = [points[0]]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        seg = math.hypot(x2 - x1, y2 - y1)
        pos = 0.0
        while seg - pos > left:
            pos += left
            t = pos / seg
            pt = (x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
            if on:
                cur.append(pt)
                out.append(cur)
            cur = [pt]
            on = not on
            idx = (idx + 1) % len(pattern)
            left = pattern[idx]
        left -= seg - pos
        if on:
            cur.append((x2, y2))
        else:
            cur = [(x2, y2)]
    if on and len(cur) >= 2:
        out.append(cur)
    return out


def _bezier_points(segs, steps: int = 24) -> List[Point]:
    pts: List[Point] = []
    for p1, c1, c2, p2 in segs:
        for i in range(steps + (1 if (p1, c1, c2, p2) == segs[-1] else 0)):
            t = i / steps
            mt = 1 - t
            x = mt ** 3 * p1[0] + 3 * mt * mt * t * c1[0] + 3 * mt * t * t * c2[0] + t ** 3 * p2[0]
            y = mt ** 3 * p1[1] + 3 * mt * mt * t * c1[1] + 3 * mt * t * t * c2[1] + t ** 3 * p2[1]
            pts.append((x, y))
    return pts


_NO_FACE = (0.0, 0.0, 0.0, 1e-9)


@functools.lru_cache(maxsize=1)
def _agg():
    """matplotlib's Agg rasteriser (a requirement: research charts), loaded on first use."""
    from matplotlib.backend_bases import GraphicsContextBase
    from matplotlib.backends._backend_agg import RendererAgg
    from matplotlib.path import Path
    from matplotlib.transforms import Affine2D
    return RendererAgg, GraphicsContextBase, Path, Affine2D


def agg_image(base):
    """An RGBA copy of ``base`` whose pixels live in an Agg renderer's buffer: fine strokes on it are drawn
    straight in (only the covered spans blended), not through a box-sized coverage mask (PIL's mask fill
    walks every px of the box, ~2.5 ns a px even where the mask is 0). PIL draws on it as usual. A plain
    copy when ``base`` is not RGBA."""
    from PIL import Image
    if base.mode != "RGBA":
        return base.copy()
    RendererAgg = _agg()[0]
    ren = RendererAgg(base.width, base.height, 72)
    img = Image.frombuffer("RGBA", base.size, ren, "raw", "RGBA", 0, 1)
    img.readonly = 0
    img._outis_agg = ren
    img.paste(base, (0, 0))
    return img


def _fine_gc(colour, width: float):
    gc = _agg()[1]()
    gc.set_joinstyle("round")
    gc.set_capstyle("round")
    gc.set_antialiased(True)
    gc.set_snap(False)
    gc.set_foreground(colour)
    gc.set_linewidth(width)
    return gc


def _fine_path(ren, scaled: Sequence[Point], colour, width: float, x0: float, y0: float, H: int):
    """Draw the round-joined line on Agg renderer ``ren`` (its px = canvas px -, ``H`` rows)."""
    import numpy as np
    _R, _GC, Path, Affine2D = _agg()
    to_buf = Affine2D().translate(-x0, -y0).scale(1.0, -1.0).translate(0.0, H)
    v = np.asarray(scaled, dtype=float)
    if float(np.abs(v - v[0]).max()) < 1e-6:
        ren.draw_path(_fine_gc(colour, 0.0), Path.circle((float(v[0][0]), float(v[0][1])), width / 2.0), to_buf,
                      colour)
        return
    codes = None
    if len(v) > 3 and float(np.abs(v[-1] - v[0]).max()) < 1e-6:
        codes = np.full(len(v), Path.LINETO, dtype=Path.code_type)
        codes[0], codes[-1] = Path.MOVETO, Path.CLOSEPOLY
    path = Path(v, codes)
    path.should_simplify = False
    # a face clear in 8 bits (paints nothing) keeps Agg from clipping the line to the buffer + 1 px before
    # stroking: a wide line whose middle runs off the edge would be lost
    ren.draw_path(_fine_gc(colour, width), path, to_buf, _NO_FACE)


def _stroke_fine(draw, scaled: Sequence[Point], color: str, width: float) -> bool:
    """A round-joined, round-capped thick line with exact-coverage edges (Agg's stroker and anti-aliased rasteriser
    at the canvas resolution). PIL's wide lines lose up to a third of their width on diagonals and snap
    every joint to whole px: silhouette outlines (expanded-shape copies) jittered thin / thick along curves.
    On an ``agg_image`` it is drawn straight in; else as a coverage mask painted through ``draw``. Was a 4x
    mask of segment quads plus a disc per vertex: ~width/step overdraw on dense outlines, 16x the px to fill
    and reduce. A closed run (last point = first) joins round instead of capping twice (Agg sums coverage
    where two caps' edges meet). False (caller draws the plain way) when the box passes
    VISUAL_STROKE_FINE_MAX_PX."""
    from PIL import Image
    from src import constants as C
    from PIL import ImageColor
    h = width / 2.0
    xs, ys = [p[0] for p in scaled], [p[1] for p in scaled]
    x0, y0 = math.floor(min(xs) - h - 1), math.floor(min(ys) - h - 1)
    x1, y1 = math.ceil(max(xs) + h + 1), math.ceil(max(ys) + h + 1)
    W, H = x1 - x0, y1 - y0
    if W * H > C.VISUAL_STROKE_FINE_MAX_PX:
        return False
    target = getattr(getattr(draw, "_image", None), "_outis_agg", None)
    if target is not None:
        r, g, b = ImageColor.getrgb(color)[:3]
        _fine_path(target, scaled, (r / 255.0, g / 255.0, b / 255.0, 1.0), width, 0.0, 0.0,
                   draw._image.height)
        return True
    ren = _agg()[0](W, H, 72)
    _fine_path(ren, scaled, (1.0, 1.0, 1.0, 1.0), width, x0, y0, H)
    cover = Image.frombuffer("RGBA", (W, H), memoryview(ren), "raw", "RGBA", 0, 1).getchannel("A")
    draw.bitmap((x0, y0), cover, fill=color)
    return True


def _stroke(draw, points: Sequence[Point], color, sw, k, dash=None, cap="butt"):
    width = max(1, int(round(sw * k)))
    runs = _dash_segments(points, dash) if dash else [list(points)]
    for run in runs:
        scaled = [(x * k, y * k) for x, y in run]
        if len(scaled) < 2:
            continue
        if cap == "round" and width > 2 and len(scaled) > 2 and isinstance(color, str) and len(color) != 9 and \
                _stroke_fine(draw, scaled, color, sw * k):
            continue
        if cap == "round" and width > 2 and len(scaled) > 2:
            draw.line(scaled, fill=color, width=width)
            r = (width - 1) / 2
            for x, y in scaled:
                draw.ellipse((x - r, y - r, x + r, y + r), fill=color)
            continue
        draw.line(scaled, fill=color, width=width, joint="curve")
        if cap == "round" and width > 2:
            r = width / 2
            for x, y in (scaled[0], scaled[-1]):
                draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def _png_shape(draw, shape: Shape, k: float):
    d = shape.data
    kind = shape.kind
    if kind == "rect":
        box = (d["x"] * k, d["y"] * k, (d["x"] + d["w"]) * k - 1, (d["y"] + d["h"]) * k - 1)
        width = max(1, int(round(d["sw"] * k))) if d["stroke"] else 0
        if d.get("dash") and d["stroke"]:
            if d["fill"]:
                draw.rounded_rectangle(box, radius=d["r"] * k, fill=d["fill"]) if d["r"] else draw.rectangle(box, fill=d["fill"])
            x, y, w, h = d["x"], d["y"], d["w"], d["h"]
            _stroke(draw, [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], d["stroke"], d["sw"], k, d["dash"])
            return
        if d["r"]:
            corners = tuple(bool(c) for c in d["corners"]) if d["corners"] else None
            draw.rounded_rectangle(box, radius=d["r"] * k, fill=d["fill"], outline=d["stroke"], width=width,
                                   corners=corners)
        else:
            draw.rectangle(box, fill=d["fill"], outline=d["stroke"], width=width)
    elif kind == "polyline":
        _stroke(draw, d["points"], d["stroke"], d["sw"], k, d.get("dash"), d.get("cap") or "butt")
    elif kind == "polygon":
        pts = [(x * k, y * k) for x, y in d["points"]]
        draw.polygon(pts, fill=d["fill"], outline=None)
        if d["stroke"]:
            _stroke(draw, list(d["points"]) + [d["points"][0]], d["stroke"], d["sw"], k)
    elif kind == "bezier":
        _stroke(draw, _bezier_points(d["segs"]), d["stroke"], d["sw"], k, d.get("dash"), "round")
    elif kind == "circle":
        cx, cy, r = d["cx"] * k, d["cy"] * k, d["r"] * k
        width = max(1, int(round(d["sw"] * k))) if d["stroke"] else 0
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=d["fill"], outline=d["stroke"], width=width)
    elif kind == "wedge":
        steps = max(8, int((d["a1"] - d["a0"]) / (math.pi / 90)))
        outer = [_polar(d["cx"], d["cy"], d["ro"], d["a0"] + (d["a1"] - d["a0"]) * i / steps) for i in range(steps + 1)]
        if d["ri"] > 0:
            inner = [_polar(d["cx"], d["cy"], d["ri"], d["a1"] - (d["a1"] - d["a0"]) * i / steps) for i in range(steps + 1)]
        else:
            inner = [(d["cx"], d["cy"])]
        draw.polygon([(x * k, y * k) for x, y in outer + inner], fill=d["fill"])
    elif kind == "text":
        f = T.font(d["family"], d["weight"], d["size"] * k)
        anchor = {"start": "ls", "middle": "ms", "end": "rs"}[d["anchor"]]
        try:
            draw.text((d["x"] * k, d["y"] * k), d["s"], font=f, fill=d["fill"], anchor=anchor)
        except (ValueError, TypeError):
            draw.text((d["x"] * k, (d["y"] - d["size"]) * k), d["s"], font=f, fill=d["fill"])
