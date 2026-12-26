"""Vector output for scenes drawn only from vector parts.

    reasons(d) -> [str]          why a clean scene cannot be vector ([] = it can)
    lottie_reasons(d) -> [str]   the same for the Lottie export (adds clip, z order that changes);
                                 lottie_drops(d) strips the effects players do not draw (named notes)
    to_svg(spec, *, palette=None, theme=None, style="classic", defaults=None) -> Vector
    to_lottie(spec, ...) -> Vector (``data`` = Lottie JSON bytes)
    from_request(template, fields, kind="svg", theme=None, style=None) -> (Vector | None, reasons)
    check_safe(svg_text) -> None (VectorUnsafe when something active slipped in)

Sampled, not translated: every element's props are evaluated per frame with the raster engine's own functions
(``scene._props`` / ``pivot`` / ``_text_geom``), so expressions, ``along``, storyboards, rigs and physics come out
as the WebP does. Per element: a transform translate(p) rotate scale translate(q) written as the CSS properties
translate / rotate / scale / transform (keys anywhere within a fraction of an on-screen pixel of every sample,
straight between them or eased along a cubic-bezier per keyframe where that stays as near), opacity, paint
(fill / stroke / stroke-width), geometry that changes shape (SMIL ``<animate d>``, discrete per frame like the
raster), text as embedded-font ``<text>`` states.

Size: one @keyframes per distinct body (a rig part's outline copy and its fill share it), one animation per
channel; components that never change sit on static groups and the moving run splits where separate tracks
write shorter (the pieces side by side on one group, one animation each); a channel that repeats over the
clip (scenery sway, breathing) is written once and repeated when that one repeat stays within the repeat
tolerance of every sample (a drift is not a repeat); repeated constant paths are <use> of one <defs> path;
plain rects / circles are <rect> / <circle>; fonts carry only the glyphs drawn. Discrete changes (drawing
swaps: eyes, mouths, expressions; step keys; fills to and from none) switch with step timing, never a
cross-fade. Every element's frame 0 is also written as plain attributes, so renderers without CSS animation
(rsvg-convert, thumbnails) draw the first frame.

A z order that changes over time (z keys, z "ground") is drawn as copies, each shown by step opacity in the
frames whose order puts it there (``_emit_kids``); Lottie still needs the raster for it.

Output has no scripts, no event attributes and no external references (``<use>`` only of its own ``#id``); fonts
are embedded as data: URLs (served with ``font-src data:``).
"""
from __future__ import annotations

import base64
import json
import math
import operator
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

from src.gallery.visuals import icons
from src.gallery.visuals import scene as S
from src.gallery.visuals import text as T
from src.gallery.visuals.schema import VisualError
from src.gallery.visuals.theme import hex_rgb
from src.constants import (VECTOR_CURVE_MAX_FRAMES, VECTOR_CURVE_SPANS, VECTOR_CURVE_X, VECTOR_FOLD_BIN,
                           VECTOR_FOLD_MISS, VECTOR_FOLD_STALE, VECTOR_FOLD_TRIES, VECTOR_TF_KEEP_PX)

_FAR = "M-100000 -100000"
_BLENDS = {"add": "plus-lighter", "screen": "screen", "multiply": "multiply", "soft_light": "soft-light"}
_PICTURE_KINDS = {"image": "an image element", "sprite": "a sprite sheet"}
_KAPPA = 0.5522847498


WANT: ContextVar[Optional[Dict[str, Any]]] = ContextVar("visual_vector_want", default=None)


@contextmanager
def wanting(mode: str):
    """While set, scene renders (scene, recipes, animated templates) come out as SVG when all vector."""
    state = {"mode": mode, "why": []}
    tok = WANT.set(state)
    try:
        yield state
    finally:
        WANT.reset(tok)


class NotVector(Exception):
    """Content that only the raster renderer draws (message = the reason)."""


class VectorUnsafe(ValueError):
    pass


@dataclass
class Vector:
    kind: str
    data: bytes
    width: int
    height: int
    frames: int
    duration_ms: int
    fps: float
    title: str = ""
    alt: str = ""
    notes: List[str] = field(default_factory=list)
    d: Optional[Dict[str, Any]] = None
    poster_ms: int = 0


def pick_poster(vec: Vector) -> int:
    """The poster time (ms) of an animated SVG, as scene renders pick theirs: the scene's ``poster``, else, when
    the first frame is empty (an intro from black), the frame furthest from it (the file drawn at sampled
    times); 0 = the first frame (or no rasteriser here)."""
    if vec.frames <= 1 or vec.kind != "svg":
        return 0
    given = (vec.d or {}).get("poster")
    if given is not None:
        return int(round(float(given) * 1000))
    from src.constants import VISUAL_POSTER_SAMPLES, VISUAL_POSTER_SAMPLE_PX
    from src.gallery.visuals import svgfreeze, svgraw
    if not svgraw.available():
        return 0
    import io
    from PIL import Image
    alpha = bool((vec.d or {}).get("transparent"))
    pick = S._PosterPick({}, alpha)
    frozen = svgfreeze.Frozen(vec.data)
    total = vec.duration_ms

    def look(t_ms: int):
        png = svgraw.rasterise(frozen.at(t_ms / 1000.0), width=VISUAL_POSTER_SAMPLE_PX)
        with Image.open(io.BytesIO(png)) as im:
            return im.convert("RGBA" if alpha else "RGB")
    try:
        pick.see(0, look(0), 0, 0)
        if not pick.empty:
            return 0
        n = VISUAL_POSTER_SAMPLES
        for i in range(1, n + 1):
            t_ms = int(round(total * i / (n + 1)))
            pick.see(i, look(t_ms), t_ms, 0)
    except VisualError:
        return 0
    return pick.ms()


# ── what can be vector ────────────────────────────────────────────────────

def note_source(element_id: str, text: str) -> None:
    """While a request renders, what a group stands for (``rig Kid is drawn from a picture (part images)``): a
    picture inside it is reported by that, not by its element path."""
    want = WANT.get()
    if want is not None and element_id:
        want.setdefault("sources", {})[element_id] = text


def _walk_ids(nodes, ids=()):
    for n in nodes:
        mine = ids + ((n.id,) if n.id else ())
        yield n, mine
        yield from _walk_ids(n.children, mine)


def reasons(d: Dict[str, Any]) -> List[str]:
    """Why ``d`` (clean scene) needs the raster renderer; [] = all vector."""
    out: List[str] = []
    seen = set()
    sources = (WANT.get() or {}).get("sources") or {}
    for n, ids in _walk_ids(d["nodes"]):
        why = _PICTURE_KINDS.get(n.type)
        src = next((sources[i] for i in reversed(ids) if i in sources), None) if why else None
        if src:
            if src not in seen:
                seen.add(src)
                out.append(src)
        elif why and why not in seen:
            seen.add(why)
            out.append(f"{why} ({n.path})")
    if d.get("post"):
        bad = _post_split(d["post"])[3]
        if bad:
            out.append(f"frame effects with no SVG filter ({', '.join(bad)})")
    for n in S._walk(d["nodes"]):
        fx = n.props.get("_fx")
        if fx:
            from src.gallery.visuals import effects as FX
            ok, bad = FX.vector_ok(fx)
            if not ok or (n.props.get("blur") or 0) > 0 or "blur" in n.tracks or "blur" in n.live:
                out.append(f"effects {', '.join(bad) or 'with blur'} ({n.path}) need the raster renderer")
                break
    return out


def _z_cause(d: Dict[str, Any]) -> str:
    """"" naming the elements / characters whose z changes over time."""
    cast = sorted((str(c) for c in d.get("cast") or ()), key=len, reverse=True)
    names: List[str] = []
    for n in S._walk(d["nodes"]):
        if not ("z" in n.tracks or "z" in n.live or n.props.get("_zg")):
            continue
        nid = n.id or n.path
        who = next((c for c in cast if nid == c or nid.startswith(c + "-")), nid)
        how = 'z "ground"' if n.props.get("_zg") else "z keys"
        if f"{who} {how}" not in names:
            names.append(f"{who} {how}")
    return f" (from {', '.join(names[:4])})" if names else ""


_POST_SHAPES = ("glow", "bloom", "drop_shadow", "ink")


def _post_split(post: Any) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[str],
                                    List[Dict[str, Any]]]:
    from src.gallery.visuals import effects as FX
    shapes, frame, grain, bad, over = [], [], [], [], []
    for p in post or []:
        if not isinstance(p, dict):
            continue
        kd = str(p.get("kind") or "")
        if kd in _POST_OVERLAYS:
            over.append(p)
        elif kd not in FX.CATALOGUE or p.get("_anim") or kd == "motion_blur":
            bad.append(kd or "pass")
        elif kd == "grain":
            grain.append(p)
        elif FX.svg_filter([p])[1]:
            bad.append(kd)
        else:
            (shapes if kd in _POST_SHAPES else frame).append(p)
    return shapes, frame, grain, sorted(set(bad)), over


_POST_OVERLAYS = ("_bars", "_guides")


def _overlay_svg(p: Dict[str, Any], o: "_SvgOut", W: float, H: float, k: float) -> str:
    """Camera letterbox bars / safe-area guides as shapes (effects._bars / _guides)."""
    from src.gallery.visuals import effects as FX
    from src.gallery.visuals.theme import rgb_hex
    if p["kind"] == "_guides":
        sw = _f(max(1.0, k))
        out = ""
        for share, col in ((float(p["action"]), "#ffc400"), (float(p["title"]), "#ff5a3c")):
            out += (f'<rect x="{_f(W * share)}" y="{_f(H * share)}" width="{_f(W * (1 - 2 * share))}" '
                    f'height="{_f(H * (1 - 2 * share))}" fill="none" stroke="{col}" stroke-width="{sw}"/>')
        return out
    bar = max(0.0, (H - W / float(p["ratio"])) / 2)
    if bar <= 0:
        return ""
    col = rgb_hex(FX._hex(p.get("colour"), "#000000"))
    at, dur = p.get("at"), float(p.get("duration") or 0)
    if at is None or not dur or o.count <= 1:
        h = bar if at is None or not dur else 0.0
        return (f'<rect width="{_f(W)}" height="{_f(h)}" fill="{col}"/>'
                f'<rect y="{_f(H - h)}" width="{_f(W)}" height="{_f(h)}" fill="{col}"/>') if h > 0 else ""
    idx, hs = list(range(o.count)), []
    for i in idx:
        hs.append(bar * S.ease("in_out", (i / o.fps - float(at)) / dur))
    tall = o.smil("height", idx, [_f(h) for h in hs])
    low = o.smil("y", idx, [_f(H - h) for h in hs])
    return (f'<rect width="{_f(W)}" height="{_f(hs[0])}" fill="{col}">{tall}</rect>'
            f'<rect y="{_f(H - hs[0])}" width="{_f(W)}" height="{_f(hs[0])}" fill="{col}">{tall}{low}</rect>')


def _backdrop(n, W: float, H: float) -> bool:
    """A still picture element covering the frame (background gradient / fill / grain)."""
    pr = n.props
    if n.type == "group":
        return bool(n.children) and not n.animated() and all(_backdrop(c, W, H) for c in n.children)
    return (n.type in ("rect", "gradient", "noise") and not n.animated() and float(pr.get("w") or 0) >= 0.9 * W
            and float(pr.get("h") or 0) >= 0.9 * H)


def _post_svg(d: Dict[str, Any], o: "_SvgOut", bg: str, body: str, palette) -> str:
    """bg + body wrapped in the frame stack's filters, grain as overlay rects (CSS steps between seeds)."""
    from src.gallery.visuals import effects as FX
    shapes, frame, grain, _bad, over = _post_split(d.get("post"))
    W, H = d["width"], d["height"]
    k = min(H / 1080.0, W / 1920.0 * 1.25) or 1.0
    if shapes:
        markup, _b = FX.svg_filter(shapes, f"{_SCOPE}postS", k, palette)
        if markup:
            o.defs.append(markup.replace('x="-25%" y="-25%" width="150%" height="150%"',
                                         'x="0" y="0" width="100%" height="100%"'))
            body = f'<g filter="url(#{_SCOPE}postS)">{body}</g>'
    out = bg + body
    if frame:
        markup, _b = FX.svg_filter(frame, f"{_SCOPE}postF", k, palette)
        if markup:
            o.defs.append(markup.replace('x="-25%" y="-25%" width="150%" height="150%"',
                                         'x="0" y="0" width="100%" height="100%"'))
            out = f'<g filter="url(#{_SCOPE}postF)">{out}</g>'
    for gi, p in enumerate(grain):
        fid = f"{_SCOPE}grain{gi}"
        nz = {"grain": float(p["size"]) * k * 1.3, "amount": min(1.0, float(p["strength"]) * 1.6),
              "fps": float(p.get("fps") or 0), "seed": 7 * gi}
        o.defs.append(_grain_filter(fid, nz, o))
        out += f'<rect width="{W}" height="{H}" fill="#808080" filter="url(#{fid})" style="mix-blend-mode:overlay"/>'
    for p in over:
        out += _overlay_svg(p, o, W, H, k)
    return out


def _named(d: Dict[str, Any]) -> Dict[int, str]:
    """Node -> how a person names it: its id chain (``scenery > sun``), else its element path."""
    out = {}
    for n, ids in _walk_ids(d["nodes"]):
        out[id(n)] = " > ".join(str(i) for i in ids if i and not str(i).startswith("_")) or n.path
    return out


def lottie_reasons(d: Dict[str, Any]) -> List[str]:
    """Why ``d`` cannot be Lottie at all (raster parts, an order that changes, clips); [] = it can. Softening
    effects Lottie players do not draw (blur, glow and other filters, blends, grain, frame effects) are left out
    by ``to_lottie`` with a note instead (``lottie_drops``)."""
    out = reasons(d)
    if _z_moves_anywhere(d["nodes"]):
        out.append("z order that changes over time" + _z_cause(d) + " is SVG only")
    names = _named(d)
    for n in S._walk(d["nodes"]):
        if any(n.props.get(k) is not None or k in n.tracks or k in n.live for k in S.CLIP):
            out.append(f"clip ({names.get(id(n), n.path)}) is SVG only")
            break
    return out


def lottie_drops(d: Dict[str, Any]) -> List[str]:
    """Strip from ``d`` what Lottie players do not draw and name it (notes): frame effects, grain, element effects
    and blur, blend modes. The shapes, text and motion stay."""
    names = _named(d)
    out: List[str] = []
    if d.get("post"):
        out.append("effects on the whole frame")
        d["post"] = []
    for n in list(S._walk(d["nodes"])):
        who = names.get(id(n), n.path)
        if n.props.get("_fx"):
            kinds = ", ".join(sorted({str(p.get("kind")) for p in n.props["_fx"] if isinstance(p, dict)}))
            out.append(f"{kinds or 'effects'} on {who}")
            n.props["_fx"] = None
            n.props.pop("_fx_live", None)
        if (n.props.get("blur") or 0) > 0 or "blur" in n.tracks or "blur" in n.live:
            out.append(f"blur on {who}")
            n.props["blur"] = 0
            n.tracks.pop("blur", None)
            n.live.pop("blur", None)
        if n.props.get("blend", "normal") != "normal":
            out.append(f"blend {n.props['blend']} on {who}")
            n.props["blend"] = "normal"
        kept = [c for c in n.children if c.type != "noise"]
        if len(kept) != len(n.children):
            out.append(f"film grain in {who}")
            n.children[:] = kept
    top = [c for c in d["nodes"] if c.type != "noise"]
    if len(top) != len(d["nodes"]):
        out.append("film grain")
        d["nodes"][:] = top
    return out


def _z_moves_anywhere(nodes) -> bool:
    if S._z_moves(nodes):
        return True
    return any(n.children and _z_moves_anywhere(n.children) for n in nodes)


# ── sampling ──────────────────────────────────────────────────────────────

def _needs_pivot(n: S.Node) -> bool:
    keys = ("rotate", "scale", "scale_x", "scale_y")
    if any(k in n.tracks or k in n.live for k in keys) or (n.along and n.along.get("rotate")):
        return True
    pr = n.props
    return not (abs(pr.get("rotate") or 0) < 1e-9 and all(abs((pr.get(k) if pr.get(k) is not None else 1) - 1) < 1e-9
                                                          for k in keys[1:]))


class _Rec:
    def __init__(self, n: S.Node, count: int):
        self.n = n
        self.kids = [_Rec(c, count) for c in n.children] if n.type == "group" else []
        self.vis = [False] * count
        self.seen = [False] * count
        self.tf: List[Any] = [None] * count
        self.op = [0.0] * count
        self.blur = [0.0] * count
        self.clip: List[Any] = [None] * count
        self.parts: List[List[Any]] = []
        self.part_style: List[Dict[str, Any]] = []
        self.text: List[Any] = [None] * count
        self.grad = None
        self.noise = None
        self.pivot = _needs_pivot(n)
        self.top = False
        self.lt: List[Optional[float]] = [None] * count
        self.prim: List[Any] = [None] * count
        self.reach: Optional[float] = None
        self.order: Optional[List[Any]] = [None] * count if n.type == "group" and S._z_moves(n.children) else None
        self.kid_index = {id(c): k for k, c in enumerate(n.children)} if self.order is not None else None
        self.static = not n.animated()
        self.first: Optional[int] = None


def _f(v: float, nd: int = 2) -> str:
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _pts(pts: Sequence[Tuple[float, float]], closed: bool) -> str:
    if not pts:
        return ""
    out = "M" + _f(pts[0][0]) + " " + _f(pts[0][1])
    for x, y in pts[1:]:
        out += "L" + _f(x) + " " + _f(y)
    return out + ("Z" if closed else "")


def _rect_cmds(w: float, h: float, rad: float) -> List[Any]:
    """Rounded rectangle as cubic segments from (rad, 0), clockwise (same command list for every radius > 0)."""
    if rad <= 0:
        return [("M", 0.0, 0.0), ("L", w, 0.0), ("L", w, h), ("L", 0.0, h), ("Z",)]
    k = rad * (1 - _KAPPA)
    return [("M", rad, 0.0), ("L", w - rad, 0.0), ("C", w - k, 0.0, w, k, w, rad), ("L", w, h - rad),
            ("C", w, h - k, w - k, h, w - rad, h), ("L", rad, h), ("C", k, h, 0.0, h - k, 0.0, h - rad),
            ("L", 0.0, rad), ("C", 0.0, k, k, 0.0, rad, 0.0), ("Z",)]


def _circle_cmds(r: float, cx: float = 0.0, cy: float = 0.0) -> List[Any]:
    k = r * _KAPPA
    return [("M", cx + r, cy), ("C", cx + r, cy + k, cx + k, cy + r, cx, cy + r),
            ("C", cx - k, cy + r, cx - r, cy + k, cx - r, cy), ("C", cx - r, cy - k, cx - k, cy - r, cx, cy - r),
            ("C", cx + k, cy - r, cx + r, cy - k, cx + r, cy), ("Z",)]


def _cmds_d(cmds: List[Any]) -> str:
    out = []
    for c in cmds:
        out.append(c[0] + " ".join(_f(v) for v in c[1:]))
    return "".join(out)


def _subs_cmds(subs: List[Tuple[Sequence[Tuple[float, float]], bool]]) -> List[Any]:
    cmds: List[Any] = []
    for pts, closed in subs:
        if not pts:
            continue
        cmds.append(("M", pts[0][0], pts[0][1]))
        cmds += [("L", x, y) for x, y in pts[1:]]
        if closed:
            cmds.append(("Z",))
    return cmds


def _head_pts(tip, frm, size):
    ang = math.atan2(tip[1] - frm[1], tip[0] - frm[0])
    left = (tip[0] - size * math.cos(ang - 0.42), tip[1] - size * math.sin(ang - 0.42))
    right = (tip[0] - size * math.cos(ang + 0.42), tip[1] - size * math.sin(ang + 0.42))
    back = (tip[0] - size * 0.7 * math.cos(ang), tip[1] - size * 0.7 * math.sin(ang))
    return [tip, left, back, right]


def _leaf_parts(n: S.Node, pr: Dict[str, Any], r: S._R) -> Tuple[List[Tuple[Any, ...]], List[Dict[str, Any]]]:
    """Per part (cmds, fill, stroke, stroke width) in element coords (origin at the element's x, y) + style."""
    kind = n.type
    x0, y0 = pr["x"], pr["y"]
    sw = float(pr.get("stroke_width") or 0)
    col = r.colour
    if kind == "rect":
        w, h = pr["w"], pr["h"]
        rad = max(0.0, min(pr.get("r") or 0.0, w / 2, h / 2))
        geo = _rect_cmds(w, h, rad) if w > 0 and h > 0 else []
        st = col(pr["stroke"]) if sw > 0 else None
        return [(geo, col(pr["fill"]), st, sw)], [{"cap": "butt", "join": "miter"}]
    if kind == "circle":
        rr = pr["r"]
        geo = _circle_cmds(rr) if rr > 0 else []
        st = col(pr["stroke"]) if sw > 0 else None
        return [(geo, col(pr["fill"]), st, sw)], [{"cap": "butt", "join": "miter"}]
    if kind in ("line", "arrow"):
        colour = col(pr["stroke"])
        rev = pr.get("reveal", 1)
        dash = list(pr["dash"]) if pr.get("dash") else None
        if colour is None or rev <= 0 or sw <= 0:
            empty = [([], None, None, 0.0)] * (2 if kind == "arrow" else 1)
            styles = [{"cap": "round" if kind == "line" else "butt", "join": "round", "dash": dash}]
            return empty, styles + ([{"cap": "butt", "join": "miter"}] if kind == "arrow" else [])
        x2, y2 = pr["x2"] - x0, pr["y2"] - y0
        ex, ey = x2 * rev, y2 * rev
        if kind == "line":
            return [(_subs_cmds([([(0.0, 0.0), (ex, ey)], False)]), None, colour, sw)], \
                [{"cap": "round", "join": "round", "dash": dash}]
        hs = S._head(pr)
        heads = pr.get("heads", "end")
        seg = math.hypot(ex, ey)
        sx, sy, tx, ty = 0.0, 0.0, ex, ey
        if seg > 0 and heads in ("end", "both"):
            tx, ty = ex - ex / seg * hs * 0.6, ey - ey / seg * hs * 0.6
        if seg > 0 and heads in ("start", "both"):
            sx, sy = ex / seg * hs * 0.6, ey / seg * hs * 0.6
        polys = []
        if seg > 0 and heads in ("end", "both"):
            polys.append((_head_pts((ex, ey), (0.0, 0.0), hs), True))
        if seg > 0 and heads in ("start", "both") and rev >= 1:
            polys.append((_head_pts((0.0, 0.0), (ex, ey), hs), True))
        return [(_subs_cmds([([(sx, sy), (tx, ty)], False)]), None, colour, sw),
                (_subs_cmds(polys), colour if polys else None, None, 0.0)], \
            [{"cap": "butt", "join": "miter", "dash": dash}, {"cap": "butt", "join": "miter"}]
    if kind == "path":
        subs = pr.get("_subs") or []
        fill = col(pr["fill"])
        stroke = col(pr["stroke"])
        if stroke is None and fill is None:
            stroke = col("text")
        rev = pr.get("reveal", 1)
        fill_geo = _subs_cmds([(p, True) for p, _c in subs if len(p) >= 3]) if fill and rev >= 1 else []
        if stroke and sw > 0 and rev > 0:
            if rev >= 1:
                st_geo = _subs_cmds(subs)
            else:
                st_geo = _subs_cmds([(run, False) for run in S.geom.cut(subs, rev)])
        else:
            st_geo = []
        return [(fill_geo, fill if fill_geo else None, None, 0.0), (st_geo, None, stroke if st_geo else None, sw)], \
            [{"cap": "butt", "join": "miter"}, {"cap": "round", "join": "round"}]
    if kind == "icon":
        colour = col(pr["colour"])
        f = pr["size"] / icons.GRID
        filled, lines = [], []
        for pts, closed, is_filled in icons.shapes(pr["name"]):
            q = [(x * f, y * f) for x, y in pts]
            if is_filled and len(q) >= 3:
                filled.append((q, True))
            else:
                lines.append((q, closed))
        return [(_subs_cmds(filled), colour if filled else None, None, 0.0),
                (_subs_cmds(lines), None, colour if lines else None, pr["stroke_width"] * f)], \
            [{"cap": "butt", "join": "miter"}, {"cap": "round", "join": "round"}]
    if kind == "gradient":
        w, h = pr["w"], pr["h"]
        rad = max(0.0, min(pr.get("r") or 0.0, w / 2, h / 2))
        return [(_rect_cmds(w, h, rad) if w > 0 and h > 0 else [], "grad", None, 0.0)], [{"cap": "butt",
                                                                                            "join": "miter"}]
    if kind == "noise":
        w, h = pr["w"], pr["h"]
        return [(_rect_cmds(w, h, 0.0) if w > 0 and h > 0 else [], "#808080", None, 0.0)], [{"cap": "butt",
                                                                                              "join": "miter"}]
    raise NotVector(f"{_PICTURE_KINDS.get(kind, kind)} ({n.path})")


def _grad_key(pr: Dict[str, Any], r: S._R):
    stops = tuple((round(p, 4), r.colour(c), round(o, 4)) for p, c, o in pr["stops"])
    return (stops, pr["shape"], round(pr["direction"], 2), tuple(round(v, 2) for v in S.grad_centre(pr)),
            pr["spread"], round(pr["w"], 2), round(pr["h"], 2))


def _text_state(pr: Dict[str, Any], r: S._R):
    """(family, weight, size, ((text, xs, y, anchor), ...)) in element coords; None = nothing shown."""
    if r.colour(pr["colour"]) is None:
        return None
    family, lines, top, lh, _box = S._text_geom(pr, r)
    weight = T.norm_weight(family, int(pr["weight"]))
    size = pr["size"]
    total = sum(len(ln) for ln in lines)
    show = int(round(total * max(0.0, min(1.0, pr.get("reveal", 1)))))
    x0, y0 = pr["x"], pr["y"]
    out = []
    tr = S._track_px(pr)
    for i, ln in enumerate(lines):
        if show <= 0:
            break
        part = ln[:show]
        show -= len(ln)
        if not part.strip():
            continue
        base = top + i * lh + lh / 2 + size * 0.35 - y0
        full_w = S._measure_line(ln, pr, weight, family)
        if tr:
            cx = pr["x"] - {"start": 0.0, "middle": full_w / 2, "end": full_w}[pr["anchor"]] - x0
            xs = []
            for ch in part:
                xs.append(round(cx, 2))
                cx += T.measure(ch, size, weight, family) + tr
            out.append((part, tuple(xs), round(base, 2), "start"))
            continue
        x, anchor = 0.0, pr["anchor"]
        if anchor != "start" and len(part) < len(ln):
            x, anchor = -(full_w / 2 if anchor == "middle" else full_w), "start"
        out.append((part, (round(x, 2),), round(base, 2), anchor))
    if not out:
        return None
    return family, weight, round(size, 2), tuple(out)


def _sample(rec: _Rec, t_parent: float, i: int, r: S._R):
    if rec.static:  # The frame already sampled, copied (props, pivot, order never change)
        if rec.first is None:
            _sample_one(rec, t_parent, i, r)
            rec.first = i
        else:
            _copy_frame(rec, rec.first, i, t_parent)
        return
    _sample_one(rec, t_parent, i, r)


def _copy_frame(rec: _Rec, f: int, i: int, t_parent: float):
    t = t_parent - rec.n.tshift
    rec.seen[i], rec.lt[i] = rec.seen[f], t
    rec.vis[i], rec.tf[i], rec.op[i], rec.blur[i] = rec.vis[f], rec.tf[f], rec.op[f], rec.blur[f]
    rec.clip[i], rec.text[i], rec.prim[i] = rec.clip[f], rec.text[f], rec.prim[f]
    for slot in rec.parts:
        slot[i] = slot[f]
    if rec.order is not None:
        rec.order[i] = rec.order[f]
    for k in rec.kids:
        if k.seen[f]:
            _copy_frame(k, f, i, t)


def _sample_one(rec: _Rec, t_parent: float, i: int, r: S._R):
    n = rec.n
    rec.seen[i] = True
    t = t_parent - n.tshift
    rec.lt[i] = t
    pr = S._props(n, t, r)
    op = pr.get("opacity", 1)
    sx, sy = S._scales(pr)
    clip = S._clip_rect(pr)
    if op <= 0.002 or abs(sx) <= 1e-4 or abs(sy) <= 1e-4 or (clip is not None and (clip[2] <= clip[0] or
                                                                                    clip[3] <= clip[1])):
        return
    rec.vis[i] = True
    x, y = float(pr["x"]), float(pr["y"])
    px, py = S.pivot(n, pr, r, t) if rec.pivot else (x, y)
    dx, dy, rot = x - px, y - py, float(pr.get("rotate") or 0.0)
    if rec.top and n.props.get("_attach"):
        a, b, c, dd, e, f = S._attach_m(n, pr, t, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), r)
        px, py = a * px + c * py + e, b * px + dd * py + f
        scl = math.hypot(a, b)
        rot += math.degrees(math.atan2(b, a))
        sx, sy = sx * scl, sy * scl
    rec.tf[i] = (px, py, rot, sx, sy, dx, dy)
    rec.op[i] = float(op)
    rec.blur[i] = float(pr.get("blur") or 0.0)
    rec.clip[i] = clip
    if n.type == "group":
        if rec.order is not None:
            rec.order[i] = tuple(rec.kid_index[id(c)] for c in S._ordered(n.children, t, r))
        for k in rec.kids:
            _sample(k, t, i, r)
        return
    if n.type == "text":
        rec.text[i] = (_text_state(pr, r), r.colour(pr["colour"]))
        return
    parts, styles = _leaf_parts(n, pr, r)
    if not rec.parts:
        rec.parts = [[None] * len(rec.vis) for _ in parts]
        rec.part_style = styles
    for slot, part in zip(rec.parts, parts):
        slot[i] = part
    if n.type in ("rect", "gradient", "noise"):
        w, h = float(pr["w"]), float(pr["h"])
        rec.prim[i] = ("rect", round(w, 2), round(h, 2),
                       round(max(0.0, min(pr.get("r") or 0.0, w / 2, h / 2)) if n.type != "noise" else 0.0, 2))
    elif n.type == "circle":
        rec.prim[i] = ("circle", round(float(pr["r"]), 2))
    if n.type == "noise" and rec.noise is None:
        rec.noise = {k: pr.get(k) for k in ("amount", "grain", "fps", "seed", "mono")}
        rec.noise["colour"] = r.colour(pr["colour"]) if pr.get("colour") else None
    if n.type == "gradient":
        key = _grad_key(pr, r)
        if rec.grad is None:
            rec.grad = (key, dict(pr))
        elif rec.grad[0] != key:
            raise NotVector(f"a gradient whose colours, angle or size change ({n.path})")


def _fill_gaps(vals: List[Any]) -> List[Any]:
    """Hidden frames take the nearest shown frame's value (no motion while invisible)."""
    out = list(vals)
    last = next((v for v in out if v is not None), None)
    for i, v in enumerate(out):
        if v is None:
            out[i] = last
        else:
            last = v
    return out


def _sample_all(d: Dict[str, Any], r: S._R, count: int, fps: float) -> Tuple[List[_Rec], Optional[List[Any]]]:
    from src.constants import VISUAL_SCENE_RENDER_SECONDS
    import time
    deadline = time.monotonic() + VISUAL_SCENE_RENDER_SECONDS
    recs = [_Rec(n, count) for n in d["nodes"]]
    for rec in recs:
        rec.top = True
    top = [None] * count if S._z_moves(d["nodes"]) else None
    where = {id(n): k for k, n in enumerate(d["nodes"])}
    for i in range(count):
        t = i / fps if count > 1 else 0.0
        if time.monotonic() > deadline:
            raise NotVector("sampling ran past the render time limit")
        if top is not None:
            top[i] = tuple(where[id(n)] for n in S._ordered(d["nodes"], t, r))
        for rec in recs:
            _sample(rec, t, i, r)
    return recs, top


def _slots(orders: List[Any]) -> Tuple[List[int], List[Dict[int, int]], List[int]]:
    """A z order that changes over time as one fixed drawing order with copies: (slots = kid index per drawn copy,
    one {kid: slot} per distinct order, the distinct order index per frame). Each order is matched in turn
    against the slots (greedy, in drawing order); a kid not found further on gets a new copy there."""
    filled = _fill_gaps(orders)
    distinct: List[Any] = []
    per_frame: List[int] = []
    for o_ in filled:
        if not distinct or o_ != distinct[-1]:
            if o_ in distinct:
                per_frame.append(distinct.index(o_))
                continue
            distinct.append(o_)
        per_frame.append(distinct.index(o_))
    slots: List[int] = list(distinct[0])
    sids: List[int] = list(range(len(slots)))
    assign: List[Dict[int, int]] = []
    for o_ in distinct:
        pos, got = 0, {}
        for k in o_:
            j = next((j for j in range(pos, len(slots)) if slots[j] == k), None)
            if j is None:
                slots.insert(pos, k)
                sids.insert(pos, len(sids))
                j = pos
            got[k] = sids[j]
            pos = j + 1
        assign.append(got)
    pos_of = {sids[q]: q for q in range(len(sids))}
    return slots, [{k: pos_of[s] for k, s in a.items()} for a in assign], per_frame


def _emit_kids(recs: List[_Rec], orders: Optional[List[Any]], o: "_SvgOut", zoom: float = 1.0) -> List[_El]:
    """Siblings in drawing order. When their z order changes over time, each kid is drawn at every place an order
    needs it (copies share their animations by class) and each copy is shown, by step opacity, only in the
    frames whose order puts the kid there: the raster's per-frame sort, in SVG."""
    if orders is None or all(x is None for x in orders):
        return _runs([e for k in recs for e in _emit(k, o, zoom)])
    slots, assign, per_frame = _slots(orders)
    if len(slots) - len(recs) > _Z_EXTRA_COPIES():
        raise NotVector(f"a z order that changes over time needs {len(slots) - len(recs)} extra copies (more "
                        f"than {_Z_EXTRA_COPIES()})")
    if len(assign) == 1:
        return _runs([e for k in slots for e in _emit(recs[k], o, zoom)])
    out: List[_El] = []
    for q, k in enumerate(slots):
        els = _emit(recs[k], o, zoom)
        if not els:
            continue
        vis = [(1.0 if assign[per_frame[i]].get(k) == q else 0.0,) for i in range(len(per_frame))]
        if all(v[0] for v in vis):
            out += els
            continue
        if not any(v[0] for v in vis):
            continue
        spec = _track(o, "opacity", vis, (0.5,), lambda v: _f(v[0]), [True] * len(vis))
        out += _wrap([("opacity", "0")] if not vis[0][0] else [], [spec] if spec else [], els,
                     moves=("opacity",) if spec else ())
    return out


def _runs(els: List[_El]) -> List[_El]:
    """Siblings in a row naming the same item (no part: scenery pieces) share one wrapper group carrying the tag
    (one attribute per run, not per part)."""
    out: List[_El] = []
    i = 0
    while i < len(els):
        who = els[i].get("data-outis-id") if els[i].get("data-part") is None else None
        j = i + 1
        while who and j < len(els) and els[j].get("data-outis-id") == who and els[j].get("data-part") is None:
            j += 1
        if j - i > 1:
            for e in els[i:j]:
                e.attrs = [(k, v) for k, v in e.attrs if k != "data-outis-id"]
            out.append(_El("g", [("data-outis-id", who)], [], els[i:j]))
        else:
            out.append(els[i])
        i = j
    return out


def _Z_EXTRA_COPIES() -> int:
    from src.constants import VISUAL_VECTOR_Z_EXTRA_COPIES
    return VISUAL_VECTOR_Z_EXTRA_COPIES


# ── track simplification ──────────────────────────────────────────────────

def _keep(vals: List[Any], tol: Sequence[float], gap: Optional[int] = None, xs: Optional[Sequence[float]] = None
          ) -> List[int]:
    """Indices to keep so straight-line interpolation between them stays within ``tol`` of every sample (greedy:
    from each kept sample the furthest one that every sample in between stays near the line to). ``xs``:
    sample positions when not evenly spaced (increasing). One pass per kept sample: each sample in between
    bounds the line's slope (its value +- tol), so a candidate end is checked against the running band (was
    a numpy window per step, ~8x slower on walk tracks)."""
    n = len(vals)
    if n <= 2:
        return list(range(n))
    d = len(tol)
    rows = [tuple(float(x) for x in v[:d]) for v in vals]
    X = [float(x) for x in xs] if xs is not None else [float(i) for i in range(n)]
    tl = [float(x) for x in tol]
    rng = range(d)
    keep, s = [0], 0
    while s < n - 2:
        a0, x0 = rows[s], X[s]
        lo, hi = [-math.inf] * d, [math.inf] * d
        top = n - 1 if gap is None else min(n - 1, s + gap)
        c, bad = s + 2, None
        while c <= top:
            am, dxm = rows[c - 1], X[c - 1] - x0
            if dxm <= 0:
                if any(abs(am[k] - a0[k]) > tl[k] for k in rng):
                    lo = [math.inf] * d
            else:
                for k in rng:
                    v = (am[k] - tl[k] - a0[k]) / dxm
                    if v > lo[k]:
                        lo[k] = v
                    v = (am[k] + tl[k] - a0[k]) / dxm
                    if v < hi[k]:
                        hi[k] = v
            ac, dxc = rows[c], X[c] - x0
            if dxc <= 0 or any(not (lo[k] <= (ac[k] - a0[k]) / dxc <= hi[k]) for k in rng):
                bad = c
                break
            c += 1
        if bad is not None:
            s = bad - 1
        elif top == n - 1:
            break
        else:
            s = top
        keep.append(s)
    if keep[-1] != n - 1:
        keep.append(n - 1)
    return keep


def _keep_free(vals: List[Any], tol: Sequence[float]) -> List[Tuple[int, Tuple[float, ...]]]:
    """(index, value) keys of a numeric track for straight-line interpolation within ``tol`` of every sample, a
    key's value free inside that band (not one of the samples): from each key the furthest sample the band
    of lines through every sample since is still open for; its value the middle of that band (the last key:
    the in-band value nearest its sample). Fewer keys than ``_keep`` (a path through the band skips the
    input's own small corners). Each component runs alone up to where the one before stopped."""
    n = len(vals)
    d = len(tol)
    cols = [[float(v[k]) for v in vals] for k in range(d)]
    if n <= 2:
        return [(i, tuple(c[i] for c in cols)) for i in range(n)]
    tl = [float(x) for x in tol]
    out = [(0, tuple(c[0] for c in cols))]
    s, a0 = 0, out[0][1]
    while s < n - 1:
        end = n - 1
        for k in range(d):
            col, t, z = cols[k], tl[k], a0[k]
            lo, hi = -math.inf, math.inf
            c = s + 1
            while c <= end:
                dx = c - s
                v = col[c]
                l_ = (v - t - z) / dx
                h_ = (v + t - z) / dx
                if l_ > lo:
                    lo = l_
                if h_ < hi:
                    hi = h_
                if lo > hi:
                    break
                c += 1
            end = c - 1
        dx = end - s
        val = []
        for k in range(d):
            col, t, z = cols[k], tl[k], a0[k]
            lo, hi = -math.inf, math.inf
            for c in range(s + 1, end + 1):
                q = c - s
                l_ = (col[c] - t - z) / q
                h_ = (col[c] + t - z) / q
                if l_ > lo:
                    lo = l_
                if h_ < hi:
                    hi = h_
            if end == n - 1:
                val.append(min(max(col[end], z + lo * dx), z + hi * dx))
            else:
                val.append(z + (lo + hi) * 0.5 * dx)
        out.append((end, tuple(val)))
        s, a0 = end, out[-1][1]
    return out


_CURVE_TABLE: List[Any] = []


def _curve_s(u):
    """Bezier parameter at time fraction ``u`` for the fixed x controls (dense table, interpolated)."""
    import numpy as np
    if not _CURVE_TABLE:
        s = np.linspace(0.0, 1.0, 8193)
        x1, x2 = VECTOR_CURVE_X
        _CURVE_TABLE.extend([3 * (1 - s) ** 2 * s * x1 + 3 * (1 - s) * s * s * x2 + s ** 3, s])
    return np.interp(u, _CURVE_TABLE[0], _CURVE_TABLE[1])


def _curve_fits(A, tol, s, e, ps, pe):
    """For segments s[k] -> e[k] of rows ``A`` (n, d) from value ps[k] to pe[k]: per segment. The y controls are a
    least-squares fit in tolerance units, refined once toward the worst samples, rounded to the decimals
    whose error stays a tenth of the tolerance, then checked on every sample between."""
    import numpy as np
    lens = e - s - 1
    seg = np.repeat(np.arange(len(s)), lens)
    off = np.cumsum(lens) - lens
    j = s[seg] + (np.arange(len(seg)) - off[seg]) + 1
    ss = _curve_s((j - s[seg]) / (e[seg] - s[seg]))
    b1, b2 = 3 * (1 - ss) ** 2 * ss, 3 * (1 - ss) * ss * ss
    d = (pe - ps) / tol
    dd = d[seg]
    p1, p2 = b1[:, None] * dd, b2[:, None] * dd
    c = (ss ** 3)[:, None] * dd - (A[j] - ps[seg]) / tol

    def solve(w):
        ww = w[:, None]
        red = lambda x: np.add.reduceat((x * ww).sum(1), off)  # noqa: E731
        a11, a12, a22 = red(p1 * p1), red(p1 * p2), red(p2 * p2)
        r1, r2 = -red(p1 * c), -red(p2 * c)
        det = a11 * a22 - a12 * a12
        bad = np.abs(det) <= 1e-12 * np.maximum(1e-30, a11 * a22)
        det = np.where(bad, 1.0, det)
        return (np.where(bad, VECTOR_CURVE_X[0], (a22 * r1 - a12 * r2) / det),
                np.where(bad, VECTOR_CURVE_X[1], (a11 * r2 - a12 * r1) / det))

    def worst(y1, y2):
        r = np.abs(p1 * y1[seg][:, None] + p2 * y2[seg][:, None] + c).max(1)
        return r, np.maximum.reduceat(r, off)
    y1, y2 = solve(np.ones(len(seg)))
    r, m = worst(y1, y2)
    again = (m > 0.8) & (m < 3.0)
    if again.any():
        y1b, y2b = solve(1.0 + 30.0 * (r / np.maximum(1e-12, m[seg])) ** 6)
        y1, y2 = np.where(again, y1b, y1), np.where(again, y2b, y2)
    dec = np.clip(np.ceil(np.log10(np.maximum(1e-9, np.abs(d).max(1) * 2.23))), 2, 6).astype(int)
    q = 10.0 ** dec
    y1, y2 = np.round(y1 * q) / q, np.round(y2 * q) / q
    _r, m = worst(y1, y2)
    return m <= 1.0, y1, y2, dec


def _curve_keys(vals: List[Any], tol: Sequence[float]) -> List[Tuple[int, Tuple[float, ...], str]]:
    """Keys of a numeric track as (index, value, easing text for the segment it starts, "" = straight):
    ``_keep_free``'s keys, runs of them replaced by one curved segment where every sample stays within ``tol``."""
    keys = _keep_free(vals, tol)
    if len(keys) <= VECTOR_CURVE_SPANS[0]:
        return [(i, v, "") for i, v in keys]
    import numpy as np
    d = len(tol)
    A = np.asarray([v[:d] for v in vals], dtype=float)
    T = np.asarray(tol, dtype=float)
    K = np.asarray([i for i, _v in keys])
    KV = np.asarray([v for _i, v in keys], dtype=float)
    P = len(K)
    fit: Dict[int, Tuple[int, float, float, int]] = {}
    for m in VECTOR_CURVE_SPANS:
        if m >= P:
            break
        p = np.arange(P - m)
        p = p[K[p + m] - K[p] <= VECTOR_CURVE_MAX_FRAMES]
        if not len(p):
            continue
        ok, y1, y2, dec = _curve_fits(A, T, K[p], K[p + m], KV[p], KV[p + m])
        for k in np.flatnonzero(ok).tolist():
            fit[int(p[k])] = (m, float(y1[k]), float(y2[k]), int(dec[k]))
    out: List[Tuple[int, Tuple[float, ...], str]] = []
    p = 0
    while p < P - 1:
        got = fit.get(p)
        if got is None:
            out.append((keys[p][0], keys[p][1], ""))
            p += 1
            continue
        m, y1, y2, dec = got
        out.append((keys[p][0], keys[p][1],
                    f";animation-timing-function:cubic-bezier(.33,{_f(y1, dec)},.67,{_f(y2, dec)})"))
        p += m
    out.append((keys[-1][0], keys[-1][1], ""))
    return out


def _changes(vals: List[Any]) -> List[int]:
    """Discrete track: the first frame and each frame whose value differs from the one before."""
    return [i for i, v in enumerate(vals) if i == 0 or v != vals[i - 1]]


def _const(vals: List[Any]) -> bool:
    return all(v == vals[0] for v in vals)


# ── SVG writer ────────────────────────────────────────────────────────────

class _El:
    """One element before writing: attrs (name, value), animation specs ("name timing"), kids or inner text."""
    __slots__ = ("tag", "attrs", "specs", "kids", "text", "moves")

    def __init__(self, tag: str, attrs=None, specs=None, kids=None, text: str = "", moves=()):
        self.tag, self.attrs, self.specs = tag, list(attrs or []), list(specs or [])
        self.kids: List["_El"] = list(kids or [])
        self.text, self.moves = text, set(moves)

    def get(self, name: str) -> Optional[str]:
        return next((v for k, v in self.attrs if k == name), None)

    def put(self, name: str, value: str) -> None:
        self.attrs = [(k, v) for k, v in self.attrs if k != name] + [(name, value)]


class _SvgOut:
    def __init__(self, count: int, fps: float, loop):
        self.count, self.fps = count, fps
        self.total = count / fps if count > 1 else 0.0
        self.css: List[str] = []
        self.defs: List[str] = []
        self.fonts: Dict[Tuple[str, int], Tuple[str, set]] = {}
        self.ids = 0
        self.frames: Dict[str, str] = {}
        self.classes: Dict[Tuple[str, ...], str] = {}
        self.uses: Dict[str, str] = {}
        self.curved: Dict[Tuple[Any, ...], Any] = {}
        self.tf_plans: Dict[Tuple[int, float], Any] = {}
        self.unset: set = set()
        self.cast: List[str] = []
        self.scenery: List[str] = []
        self.off: List[str] = []
        # % decimals: a tenth of a frame (a repeat is never shorter than a frame)
        self.places = max(1, int(math.ceil(math.log10(max(1, count) * 10 / 100.0))))
        if loop is True or loop is None:
            self.iters = "infinite"
        elif loop is False:
            self.iters = "1"
        else:
            self.iters = str(max(1, int(loop))) if int(loop) > 0 else "infinite"

    def new_id(self, p: str) -> str:
        self.ids += 1
        return f"{_SCOPE}{p}{self.ids:x}"

    def pct(self, pos: float) -> str:
        return _f(pos, self.places) + "%"

    def jump_frames(self) -> float:
        """Frames between a held value and its switch: one unit of the written % (a tenth of a frame or less)."""
        return 10.0 ** -self.places * self.count / 100.0

    def anim(self, prop: str, stops: List[Tuple[float, str]], steps: bool = False,
             period: Optional[float] = None) -> str:
        """Animation spec of one property: ``stops`` = (frame position, value), held to the cycle end (or one
        repeat of ``period`` frames); the keyframes are shared by every element with the same body."""
        span = period or float(self.count)
        if stops[-1][0] < span:
            stops = stops + [(span, stops[-1][1].split(";animation-timing-function")[0])]
        body = "".join(f"{self.pct(100.0 * p / span)}{{{prop + ':' if prop else ''}{v}}}" for p, v in stops)
        fn = "step-end" if steps else "linear"
        dur = _f(period / self.fps, 4) if period else ""
        key = f"{fn}{body}"
        name = self.frames.get(key)
        if name is None:
            name = f"{_SCOPE}k{len(self.frames) + 1:x}"
            self.frames[key] = name
            self.css.append(f"@keyframes {name}{{{body}}}")
        return f"{name} {fn} {dur}".rstrip()

    def cls(self, specs: Sequence[str]) -> str:
        key = tuple(specs)
        name = self.classes.get(key)
        if name is None:
            name = f"{_SCOPE}a{len(self.classes) + 1:x}"
            self.classes[key] = name
            fill = " both" if self.iters != "infinite" else ""
            dur = _f(self.total, 4)
            parts, plain = [], True
            for s in specs:
                kname, fn, *own = s.split(" ")
                if own:
                    reps = self.iters if self.iters == "infinite" else \
                        _f((self.count - 1) / self.fps / float(own[0]), 4)
                    parts.append(f"{kname} {own[0]}s {fn} {reps}{fill}")
                else:
                    parts.append(f"{kname} {dur}s {fn} {self.iters}{fill}")
                plain = plain and not own and fn == "linear"
            if plain:
                self.css.append(f".{name}{{animation-name:{','.join(s.split(' ')[0] for s in specs)}}}")
            else:
                self.css.append(f".{name}{{animation:{','.join(parts)}}}")
            if self.unset & set(specs):
                self.off.append(name)
        return name

    def base_css(self) -> str:
        """Timing every animation class shares unless its rule names its own (one clip length, linear). Under
        :where() (no specificity): scoped by the root id, it must still lose to a class rule's own shorthand
        (step timing, a periodic repeat), as the raster does."""
        if not self.classes:
            return ""
        fill = ";animation-fill-mode:both" if self.iters != "infinite" else ""
        return (f":where(#{_SCOPE} [class]){{animation-duration:{_f(self.total, 4)}s;animation-timing-function:linear;"
                f"animation-iteration-count:{self.iters}{fill}}}")

    def off_css(self) -> str:
        """Browsers that animate translate / rotate / scale drop the frame 0 transform attribute of those groups
        (it would add to them); renderers without them keep it and draw frame 0."""
        if not self.off:
            return ""
        return "@supports (translate:0){" + ",".join("." + c for c in self.off) + "{transform:none}}"

    def smil(self, attr: str, idx: List[int], vals: List[str]) -> str:
        times = ";".join(_f(i / self.count, 5) for i in idx)
        rep = "indefinite" if self.iters == "infinite" else self.iters
        return (f'<animate attributeName="{attr}" dur="{_f(self.total, 4)}s" calcMode="discrete" '
                f'keyTimes="{times}" values="{";".join(vals)}" repeatCount="{rep}" fill="freeze"/>')

    def font(self, family: str, weight: int, text: str = "") -> str:
        key = (family, weight)
        if key not in self.fonts:
            self.fonts[key] = (f"{_SCOPE}f{len(self.fonts) + 1}", set())
        name, chars = self.fonts[key]
        chars.update(text)
        return name

    def font_css(self) -> str:
        """@font-face rules: each face cut down to the characters drawn (whole file when it cannot be)."""
        out = []
        for (family, weight), (name, chars) in self.fonts.items():
            got = _font_data(T.font_path(family, weight), chars)
            if got:
                mime, raw = got
                src = f"url(data:{mime};base64,{base64.b64encode(raw).decode('ascii')})"
                out.append(f"@font-face{{font-family:{name};font-weight:{weight};src:{src}}}")
        return "".join(out)

    def write(self, els: List[_El]) -> List[str]:
        """Elements as text; constant paths drawn more than once become <use> of one <defs> path."""
        seen: Dict[str, int] = {}

        def count(es):
            for e in es:
                if e.tag == "path" and not e.text and not e.kids:
                    d = e.get("d") or ""
                    if len(d) > 24:
                        seen[d] = seen.get(d, 0) + 1
                count(e.kids)
        count(els)
        for d, n in seen.items():
            if n > 1:
                uid = self.new_id("u")
                self.uses[d] = uid
                self.defs.append(f'<path id="{uid}" d="{d}"/>')
        return [self._one(e) for e in els]

    def _one(self, e: _El) -> str:
        tag, attrs = e.tag, e.attrs
        if tag == "path" and not e.text and not e.kids and (e.get("d") or "") in self.uses:
            tag = "use"
            attrs = [("href", "#" + self.uses[e.get("d")])] + [(k, v) for k, v in attrs if k != "d"]
        if e.specs:
            attrs = attrs + [("class", self.cls(e.specs))]
        head = f"<{tag}" + "".join(f' {k}="{v}"' for k, v in attrs)
        if not e.kids and not e.text:
            return head + "/>"
        return head + ">" + e.text + "".join(self._one(k) for k in e.kids) + f"</{tag}>"


def _font_data(path: Optional[str], chars: set) -> Optional[Tuple[str, bytes]]:
    """(mime, bytes) of a font file cut down to ``chars`` (WOFF2 when brotli is installed, else WOFF); the whole
    file when it cannot be subset (no fontTools, unreadable WOFF2 without brotli)."""
    if not path or not os.path.isfile(path):
        return None
    with open(path, "rb") as fh:
        raw = fh.read()
    whole = ("font/woff2" if path.endswith(".woff2") else "font/ttf", raw)
    if not chars:
        return whole
    try:
        import io
        from fontTools import subset as FS
        from fontTools.ttLib import TTFont
        try:
            import brotli  # noqa: F401
            flavor = "woff2"
        except ImportError:
            if path.endswith(".woff2"):
                return whole
            flavor = "woff"
        import logging
        logging.getLogger("fontTools").setLevel(logging.WARNING)
        opts = FS.Options()
        opts.flavor = flavor
        opts.layout_features = ["kern", "liga", "calt"]
        opts.name_IDs = []
        opts.notdef_outline = True
        font = TTFont(io.BytesIO(raw))
        sub = FS.Subsetter(opts)
        sub.populate(text="".join(sorted(chars | {" "})))
        sub.subset(font)
        buf = io.BytesIO()
        font.flavor = flavor
        font.save(buf)
        data = buf.getvalue()
        return (f"font/{flavor}", data) if len(data) < len(raw) else whole
    except Exception:  # a font fontTools cannot cut: the whole file still draws the text
        return whole


def _jump_times(n: S.Node, props: Sequence[str]) -> List[float]:
    """Local times where a keyed track of ``props`` switches (step keys, two keys at one time)."""
    out = []
    for p in props:
        keys = n.tracks.get(p)
        if not keys or p in n.live:
            continue
        for a, b in zip(keys, keys[1:]):
            if (a[2] or "in_out") == "step" or b[0] - a[0] <= 1e-9:
                out.append(float(b[0]))
    return sorted(set(out))


def _jumps(rec: _Rec, props: Sequence[str]) -> List[bool]:
    """Per frame: True when the change from the frame before is a switch (shown frame by frame, no blend)."""
    times = _jump_times(rec.n, props)
    out = [False] * len(rec.vis)
    if not times:
        return out
    for i in range(1, len(out)):
        a, b = rec.lt[i - 1], rec.lt[i]
        if a is not None and b is not None:
            out[i] = any(a < t <= b for t in times)
    return out


def _stops(vals: List[Any], tol: Sequence[float], jumps: Optional[List[bool]], eps: float, free: bool = False,
           curve: bool = False) -> Tuple[List[Tuple[float, Any, str]], bool]:
    """(stops as (frame position, value, easing text), step timing) for a sampled track: straight runs reduced, a
    switch held until just before the frame it happens in; every change a switch -> step timing with the changes
    only. ``free`` (numeric tracks): key values anywhere within tol of the samples (``_keep_free``); ``curve``:
    runs of keys eased along one curve where that stays within tol."""
    n = len(vals)
    jumps = jumps or [False] * n
    ch = [i for i in range(1, n) if vals[i] != vals[i - 1]]
    if ch and all(jumps[i] for i in ch):
        return [(0.0, vals[0], "")] + [(float(i), vals[i], "") for i in ch], True
    out: List[Tuple[float, Any, str]] = []
    start = 0
    for i in range(1, n + 1):
        if i < n and not (jumps[i] and vals[i] != vals[i - 1]):
            continue
        run = vals[start:i]
        if curve:
            keys = _curve_keys(run, tol)
        elif free:
            keys = [(k, v, "") for k, v in _keep_free(run, tol)]
        else:
            keys = [(k, run[k], "") for k in _keep(run, tol)]
        out += [(float(start + k), v, ease) for k, v, ease in keys]
        if i < n:
            out.append((i - eps, keys[-1][1], ""))
        start = i
    return out, False


def _periods(vals: List[Any], ptol: Sequence[float]):
    """Repeat lengths in frames (fractional), shortest first, of a track that repeats over the whole clip at least
    twice (a sway, a breath, a wheel), each repeat within ``ptol`` of the one before (none when it does
    not). Every length that passes, not only the shortest: a sway whose keys the input reduced per repeat
    can pass at a wrong, shorter length (63 frames for a 74-frame grass sway), which ``_fold_miss`` then
    turns down."""
    import numpy as np
    n = len(vals)
    if n < 2 * _PERIOD_MIN_FRAMES + 1:
        return
    a = np.asarray([v[:len(ptol)] for v in vals], dtype=float)
    tol = np.asarray(ptol, dtype=float)
    if ((a.max(0) - a.min(0)) <= tol).all():
        return
    lo3 = np.minimum(np.minimum(a[:-2], a[1:-1]), a[2:]) - tol
    hi3 = np.maximum(np.maximum(a[:-2], a[1:-1]), a[2:]) + tol

    def fits(k: int, idx) -> bool:
        lo_, hi_ = lo3[idx + k - 1], hi3[idx + k - 1]
        v = a[idx]
        return not ((v < lo_) | (v > hi_)).any()
    ks = np.arange(_PERIOD_MIN_FRAMES, n // 2 + 1)
    for m in (6, 48):
        probe = np.unique(np.linspace(0, n - 2 - ks[-1], min(m, n - 1 - ks[-1])).astype(int))
        pk = probe[None, :] + ks[:, None] - 1
        v = a[probe][None, :, :]
        ks = ks[~((v < lo3[pk]) | (v > hi3[pk])).any(-1).any(-1)]
        if not len(ks):
            return
    # A drift is never a repeat. The least-squares trend of a track that repeats with length L over n samples
    # moves it at most ~18 L spread / n across the clip; more than that (+ twice the tolerance) at a lag is a
    # drift that only looks like a short repeat (skips its grids and fold)
    i = np.arange(n, dtype=float) - (n - 1) / 2.0
    trend = np.abs((i[:, None] * a).sum(0)) * 12.0 / max(1.0, float(n * n - 1))
    spread = a.max(0) - a.min(0)
    for k in ks:
        k = int(k)
        if (trend > 2 * tol + 20.0 * spread * (k + 1) / n).any():
            continue
        if not fits(k, np.arange(0, n - 1 - k)):
            continue
        best = _period_grid(a, tol, n, np.linspace(k - 1, k + 1, 41), None)
        if best is not None:
            best = _period_grid(a, tol, n, np.linspace(best[2] - 0.05, best[2] + 0.05, 41), best)
        if best is not None:
            yield best[2]


def _period_grid(a, tol, n: int, grid, best):
    """Every repeat length of ``grid`` at once -> the best (worst, mean, L) whose every sample lies within tol of
    the one a repeat before (mean squared offset; ``best`` kept unless one is lower; first wins ties), or
    ``best``."""
    import numpy as np
    Ls = grid[(grid >= _PERIOD_MIN_FRAMES) & (grid <= n / 2)]
    if not len(Ls):
        return best
    sub = np.arange(0, int(np.floor(n - 1 - Ls.max())) + 1, 7)
    if len(sub):
        x = sub[None, :] + Ls[:, None]
        lo = np.floor(x).astype(int)
        fr = (x - lo)[:, :, None]
        hi = np.minimum(lo + 1, n - 1)
        Ls = Ls[(np.abs(a[lo] * (1 - fr) + a[hi] * fr - a[sub][None, :, :]) / tol).max(axis=(1, 2)) <= 1.0]
        if not len(Ls):
            return best
    last = np.floor(n - 1 - Ls).astype(int)
    idx = np.arange(0, int(last.max()) + 1)
    x = idx[None, :] + Ls[:, None]
    lo = np.minimum(np.floor(x).astype(int), n - 1)
    fr = (x - np.floor(x))[:, :, None]
    hi = np.minimum(lo + 1, n - 1)
    off = np.abs(a[lo] * (1 - fr) + a[hi] * fr - a[idx][None, :, :]) / tol
    inside = (idx[None, :] <= last[:, None])[:, :, None]
    off = np.where(inside, off, 0.0)
    worst = off.max(axis=(1, 2))
    mean = (off ** 2).sum(axis=(1, 2)) / ((last + 1) * a.shape[1])
    ok = np.flatnonzero(worst <= 1.0)
    if not len(ok):
        return best
    j = int(ok[np.argmin(mean[ok])])
    if best is None or mean[j] < best[1]:
        return (float(worst[j]), float(mean[j]), float(Ls[j]))
    return best


_PERIOD_MIN_FRAMES = 4


def _plan(o: _SvgOut, vals: List[Any], tol: Sequence[float], fmt, jumps=None,
          ptol: Optional[Sequence[float]] = None, ktol: Optional[Sequence[float]] = None, free: bool = False,
          curve: bool = False):
    """(rows (frame position, value text), step timing, repeat length in frames or None) for a changing channel.
    With ``ptol`` a channel that repeats (each repeat within ptol of the one before) is written once and repeated
    when that is shorter: every sample of every repeat folded onto one, reduced within ``ktol``. ``free`` /
    ``curve``: see ``_stops`` (numeric values only; the easing rides on the value text)."""
    stops, steps = _stops(vals, tol, jumps, o.jump_frames(), free, curve)
    plain = ([(p, fmt(v) + ease) for p, v, ease in stops], steps, None)
    if ptol is None or any(jumps or ()) or o.iters not in ("infinite", "1"):
        return plain  # a play count above 1: the raster restarts each play, a repeat over all plays would drift
    import numpy as np
    width = len(ktol or tol)
    arr = np.asarray([v[:width] for v in vals], dtype=float)
    best_miss, stale = math.inf, 0
    for n_try, L in enumerate(_periods(vals, ptol)):
        if n_try >= VECTOR_FOLD_TRIES:
            break
        bins = max(4, int(round(L / VECTOR_FOLD_BIN)))
        ph = np.arange(len(arr)) % L
        b = np.minimum(bins - 1, (ph / L * bins).astype(int))
        cnt = np.bincount(b, minlength=bins)
        used = cnt > 0
        xs = (np.bincount(b, ph, bins)[used] / cnt[used]).tolist()
        cols = [np.bincount(b, arr[:, k], bins)[used] / cnt[used] for k in range(width)]
        pts = list(zip(*[c.tolist() for c in cols]))
        start = tuple(vals[0][:width])
        xs, pts = [0.0] + xs + [L], [start] + pts + [start]
        keep = _keep(pts, ktol or tol, gap=len(pts), xs=xs)
        rep = ([(xs[i], fmt(pts[i])) for i in keep], False, L)
        if _plan_bytes(o, rep) >= _plan_bytes(o, plain):
            continue
        miss = _fold_miss(vals, L, [xs[i] for i in keep], [pts[i] for i in keep], ptol)
        if miss <= VECTOR_FOLD_MISS:
            return rep
        if miss > 0.9 * best_miss:
            stale += 1
            if stale >= VECTOR_FOLD_STALE:
                break
        else:
            stale = 0
        best_miss = min(best_miss, miss)
    return plain


def _fold_miss(vals: List[Any], L: float, xs: List[float], pts: List[Any], ptol: Sequence[float]) -> float:
    """How far the one written repeat misses the worst sample, in repeat tolerances (above ``VECTOR_FOLD_MISS``:
    not written as a repeat). Each repeat within ptol of the one before also holds for a slow drift (a cloud
    crossing the sky at a pixel a second passed as a 4-frame repeat and stood still at its average place, px
    off by the end) and for a wrong, shorter length of a repeat the input reduced per pass."""
    import numpy as np
    a = np.asarray([v[:len(ptol)] for v in vals], dtype=float)
    ph = np.arange(len(a)) % L
    return max(float(np.abs(np.interp(ph, xs, [p[k] for p in pts]) - a[:, k]).max()) / t
               for k, t in enumerate(ptol))


def _plan_bytes(o: _SvgOut, plan) -> int:
    rows, _steps, period = plan
    span = period or float(o.count)
    return sum(len(o.pct(100.0 * p / span)) + len(v) + 12 for p, v in rows)


def _track(o: _SvgOut, prop: str, vals: List[Any], tol: Sequence[float], fmt, jumps=None) -> Optional[str]:
    """Animation spec for a sampled channel, or None when it never changes."""
    if _const(vals):
        return None
    rows, steps, period = _plan(o, vals, tol, fmt, jumps)
    return o.anim(prop, rows, steps=steps, period=period)


_TF_TOL = (0.04, 0.04, 0.05, 0.0005, 0.0005, 0.04, 0.04)
_TF_PERIOD_PX = 1.2
_TF_FOLD_PX = 0.6
_COMPS = (("T", (0, 1)), ("R", (2,)), ("S", (3, 4)), ("Q", (5, 6)))
_TF_PROPS = ("x", "y", "rotate", "scale", "scale_x", "scale_y", "path", "along")
_OP_PROPS = ("opacity", "scale", "scale_x", "scale_y")


def _comp_str(c: str, v: Sequence[float], css: bool) -> str:
    if c in "TQ":
        u, sep = ("px", ",") if css else ("", " ")
        return f"translate({_f(v[0])}{u}{sep}{_f(v[1])}{u})"
    if c == "R":
        return f"rotate({_f(v[0])}{'deg' if css else ''})"
    if _f(v[0], 4) == _f(v[1], 4):
        return f"scale({_f(v[0], 4)})"
    return f"scale({_f(v[0], 4)}{',' if css else ' '}{_f(v[1], 4)})"


def _comp_key(c: str, v: Sequence[float]) -> Tuple[float, ...]:
    """A component's values as written (same key = same text)."""
    return tuple(round(x, 4 if c == "S" else 2) + 0.0 for x in v)


def _comp_const(c: str, tfs: List[Any], ix: Sequence[int]) -> bool:
    """Every frame writes component ``c`` the same (``_comp_key``); numpy decides the clear cases (no change at all
    / a change past the rounding step), the exact keys only the rest."""
    import numpy as np
    a = np.asarray([[t[k] for k in ix] for t in tfs], dtype=float)
    span = float((a.max(0) - a.min(0)).max()) if len(a) else 0.0
    if span == 0.0:
        return True
    if span > (1e-4 if c == "S" else 1e-2):
        return False
    return _const([_comp_key(c, row) for row in a.tolist()])


def _split(comps, row: Sequence[float]):
    k = 0
    for c, cix in comps:
        yield c, row[k:k + len(cix)]
        k += len(cix)


def _tf_layers(o: _SvgOut, tfs: List[Any], jumps: List[bool], zoom: Tuple[float, float, float] = (1.0, 1.0, 1.0)
               ) -> List[Tuple[Optional[Any], List[Any]]]:
    """Transform as nested layers, outside in: (plan or None = static, components). Identity components are left
    out; the moving run is split where separate tracks write shorter (a walk's position and its rare scale
    change), components still before / after it sit on static groups."""
    flags = _tf_flags(tfs)
    comps = [cs for cs in _COMPS if cs[0] == "T" or flags["RSQ".index(cs[0])]]
    if comps and comps[0][0] == "T" and all(abs(t[0]) < 1e-9 and abs(t[1]) < 1e-9 for t in tfs):
        comps = comps[1:]
    moving = [not _comp_const(c, tfs, ix) for c, ix in comps]
    if not any(moving):
        return [(None, comps)] if comps else []
    a = moving.index(True)
    b = len(moving) - 1 - moving[::-1].index(True)
    mid = comps[a:b + 1]
    cache: Dict[Tuple[int, int], Any] = {}
    places = _places(zoom)

    def piece(i: int, j: int):
        if (i, j) not in cache:
            cs = mid[i:j]
            vals, tol, ptol, ktol = _layer_vals(tfs, cs, zoom)
            vals = _as_written(vals, cs, places)
            if not any(moving[a + i:a + j]):
                cache[(i, j)] = (None, 30)
            else:
                plan = _plan(o, vals, tol, lambda v, c=cs: _layer_css(c, v, places), jumps, ptol, ktol, free=True)
                cache[(i, j)] = (plan, _plan_bytes(o, plan) + 30)
        return cache[(i, j)]
    best = None
    m = len(mid)
    for mask in range(1 << max(0, m - 1)):
        cuts = [0] + [k + 1 for k in range(m - 1) if mask >> k & 1] + [m]
        got = [piece(cuts[k], cuts[k + 1]) for k in range(len(cuts) - 1)]
        cost = sum(c for _p, c in got) + 60 * sum(1 for k, g in enumerate(got)
                                                  if g[0] is not None and (k == 0 or got[k - 1][0] is None
                                                                           or mid[cuts[k + 1] - 1][0] == "Q"))
        if best is None or cost < best[0]:
            best = (cost, cuts)
    out = []
    if a:
        out.append((None, comps[:a]))
    cuts = best[1]
    for k in range(len(cuts) - 1):
        plan, cs = piece(cuts[k], cuts[k + 1])[0], mid[cuts[k]:cuts[k + 1]]
        if plan is not None and plan[2] is None and not plan[1]:
            key = tuple(plan[0])
            if key not in o.curved:
                vals, tol, _pt, _kt = _layer_vals(tfs, cs, zoom)
                vals = _as_written(vals, cs, places)
                curved = _plan(o, vals, tol, lambda v, c=cs: _layer_css(c, v, places), jumps, curve=True)
                o.curved[key] = curved if _plan_bytes(o, curved) < _plan_bytes(o, plan) else plan
            plan = o.curved[key]
        out.append((plan, cs))
    if b + 1 < len(comps):
        out.append((None, comps[b + 1:]))
    return out


def _tf_flags(tfs: List[Any]) -> Tuple[bool, bool, bool]:
    return (any(abs(t[2]) > 1e-6 for t in tfs), any(abs(t[3] - 1) > 1e-6 or abs(t[4] - 1) > 1e-6 for t in tfs),
            any(abs(t[5]) > 1e-6 or abs(t[6]) > 1e-6 for t in tfs))


def _layer_vals(tfs, comps, zoom: Tuple[float, float, float] = (1.0, 1.0, 1.0)):
    """(values, tolerance, repeat tolerance, fold tolerance) of a layer's components. The repeat tolerances are
    on-screen px: ``zoom`` = (largest scale above the element, that times its own, its reach in its own units), so
    a turn or scale of a big part (a tree crown under a push-in) gets a finer tolerance than a blade of grass."""
    ix = [k for _c, cix in comps for k in cix]
    outer, inner, reach = zoom
    big = max(1.0, reach)
    per = [1.0 / outer if k < 2 else math.degrees(1.0 / (big * inner)) if k == 2
           else 1.0 / (big * outer) if k < 5 else 1.0 / inner for k in ix]
    get = operator.itemgetter(*ix)
    rows = [get(t) for t in tfs] if len(ix) > 1 else [(get(t),) for t in tfs]
    return (rows, tuple(VECTOR_TF_KEEP_PX * f for f in per),
            tuple(_TF_PERIOD_PX * f for f in per), tuple(_TF_FOLD_PX * f for f in per))


def _as_written(rows, comps, places: Dict[str, int]):
    """Samples rounded to the decimals they are written with, so tracks that write the same reduce the same (one
    shared @keyframes; the rounding is the one every written key already has)."""
    import numpy as np
    a = np.asarray(rows, dtype=float)
    for k, q in enumerate(places[c] for c, cix in comps for _k in cix):
        a[:, k] = np.round(a[:, k], q)
    return list(map(tuple, a.tolist()))


def _layer_str(comps, v: Sequence[float], css: bool) -> str:
    out, k = [], 0
    for c, cix in comps:
        out.append(_comp_str(c, v[k:k + len(cix)], css))
        k += len(cix)
    return " ".join(out)


def _places(zoom: Tuple[float, float, float]) -> Dict[str, int]:
    """Decimals per component so rounding moves the drawing under _ROUND_PX on screen (more when zoomed in)."""
    outer, inner, reach = zoom
    big = max(1.0, reach)

    def need(scale: float, lo: int, hi: int) -> int:
        return max(lo, min(hi, int(math.ceil(math.log10(max(1e-9, 0.5 * scale / _ROUND_PX))))))
    return {"T": need(outer, 1, 3), "R": need(math.radians(1) * big * inner, 1, 3), "S": need(big * outer, 2, 5),
            "Q": need(inner, 1, 3)}


_ROUND_PX = 0.1


def _layer_css(comps, v: Sequence[float], places: Dict[str, int]) -> str:
    """A moving layer's stop as CSS transform properties: translate, rotate and scale apply in that order, then
    transform (the pivot shift), the order of the components."""
    out = []
    for c, w in _split(comps, v):
        d = places[c]
        if c == "T":
            out.append(f"translate:{_f(w[0], d)}px {_f(w[1], d)}px")
        elif c == "R":
            out.append(f"rotate:{_f(w[0], d)}deg")
        elif c == "S":
            out.append(f"scale:{_f(w[0], d)}" if _f(w[0], d) == _f(w[1], d) else f"scale:{_f(w[0], d)} {_f(w[1], d)}")
        else:
            out.append(f"transform:translate({_f(w[0], d)}px,{_f(w[1], d)}px)")
    return ";".join(out)


def _wrap(attrs: List[Tuple[str, str]], specs: List[str], kids: List[_El], moves=()) -> List[_El]:
    """``kids`` in a group with ``attrs`` / ``specs`` (animating ``moves``), folded into a lone kid when that draws
    the same: a static transform joins the kid's own (the kid's filter and clip live in its own coordinates);
    opacity and blend go onto a kid without its own, filter and clip (the parent's coordinates) only onto a kid
    that is not transformed."""
    if not attrs and not specs:
        return kids
    if len(kids) != 1 or "transform" in moves:
        return [_El("g", attrs, specs, kids, moves=moves)]
    kid = kids[0]
    names = {k for k, _v in attrs}
    if names == {"transform"} and not specs:
        if "transform" in kid.moves:
            return [_El("g", attrs, specs, kids)]
        own = kid.get("transform")
        kid.put("transform", attrs[0][1] + (" " + own if own else ""))
        return kids
    mine = names | set(moves)
    theirs = {k for k, _v in kid.attrs} | kid.moves
    turned = "transform" in theirs
    if "transform" in names or mine & theirs or (turned and mine & {"filter", "clip-path"}):
        return [_El("g", attrs, specs, kids, moves=moves)]
    kid.attrs = attrs + kid.attrs
    kid.specs = specs + kid.specs
    kid.moves |= set(moves)
    return kids


def _paint(c: Optional[str]) -> str:
    return c if c else "none"


def _ops(rec: _Rec) -> List[float]:
    """Own opacity per frame: 0 while hidden, held while a parent hides it (the parent's 0 covers that)."""
    return _fill_gaps([rec.op[i] if rec.vis[i] else (0.0 if rec.seen[i] else None) for i in range(len(rec.vis))])


def _reach(rec: _Rec) -> float:
    """How far the element's drawing reaches from its own origin (its units, frame it first shows)."""
    if rec.reach is None:
        r = 0.0
        if rec.n.type == "group":
            for k in rec.kids:
                if any(k.vis):
                    px, py, _a, sx, sy, qx, qy = _fill_gaps(k.tf)[0]
                    r = max(r, math.hypot(px, py) + max(abs(sx), abs(sy)) * (_reach(k) + math.hypot(qx, qy)))
        elif rec.n.type == "text":
            st = next((v[0] for v in rec.text if v and v[0]), None)
            r = float(st[2]) * max((len(ln[0]) for ln in st[3]), default=1) if st else 0.0
        else:
            for slot in rec.parts:
                cmds = next((p[0] for p in slot if p is not None and p[0]), None) or []
                for c in cmds:
                    for j in range(1, len(c) - 1, 2):
                        r = max(r, math.hypot(c[j], c[j + 1]))
        rec.reach = r
    return rec.reach


def _emit(rec: _Rec, o: _SvgOut, zoom: float = 1.0) -> List[_El]:
    """``zoom``: the largest scale the parents put on this element (a camera push-in): tolerances are on-screen."""
    if not any(rec.vis):
        return []
    n = rec.n
    tfs = _fill_gaps(rec.tf)
    ops = [round(v, 3) for v in _ops(rec)]
    inner = zoom * max(1e-3, max(max(abs(t[3]), abs(t[4])) for t in tfs))
    body = _emit_body(rec, o, inner)
    if not body:
        return []
    key = (id(rec), zoom)
    if key not in o.tf_plans:
        o.tf_plans[key] = _tf_layers(o, tfs, _jumps(rec, _TF_PROPS), (zoom, inner, _reach(rec)))
    layers: List[Tuple[Optional[List[Any]], List[Any]]] = []
    for plan, comps in o.tf_plans[key]:
        # A transform animation (Q) never beside a translate / rotate / scale one on one group: Chromium drops
        # both while they play (right when paused or sought); its own nested group instead
        if plan is not None and layers and layers[-1][0] is not None and comps[-1][0] != "Q":
            layers[-1][0].append(plan)
            layers[-1][1].extend(comps)
        else:
            layers.append(([plan] if plan is not None else None, list(comps)))
    for plans, comps in reversed(layers):
        t0 = _layer_str(comps, _layer_vals(tfs[:1], comps)[0][0], css=False)
        if plans is None:
            if t0:
                body = _wrap([("transform", t0)], [], body)
            continue
        specs = [o.anim("", rows, steps=steps, period=period) for rows, steps, period in plans]
        if comps[-1][0] != "Q":
            o.unset.update(specs)
        body = _wrap([("transform", t0)], specs, body, moves=("transform",))
    attrs: List[Tuple[str, str]] = []
    specs: List[str] = []
    if ops[0] < 0.999:
        attrs.append(("opacity", _f(ops[0], 3)))
    spec = _track(o, "opacity", [(v,) for v in ops], (0.003,), lambda v: _f(v[0], 3), _jumps(rec, _OP_PROPS))
    if spec:
        specs.append(spec)
    blurs = [b if rec.vis[i] else 0.0 for i, b in enumerate(rec.blur)]
    if any(b > 0.01 for b in blurs):
        fid = o.new_id("f")
        if _const(blurs):
            o.defs.append(f'<filter id="{fid}" x="-1" y="-1" width="3" height="3">'
                          f'<feGaussianBlur stdDeviation="{_f(blurs[0])}"/></filter>')
        else:
            idx = _changes([round(b, 2) for b in blurs])
            anim = o.smil("stdDeviation", idx, [_f(blurs[i]) for i in idx])
            o.defs.append(f'<filter id="{fid}" x="-1" y="-1" width="3" height="3">'
                          f'<feGaussianBlur stdDeviation="{_f(blurs[0])}">{anim}</feGaussianBlur></filter>')
        attrs.append(("filter", f"url(#{fid})"))
    fx = n.props.get("_fx")
    if fx and not any(b > 0.01 for b in blurs):
        from src.gallery.visuals import effects as FX
        fid = o.new_id("f")
        markup, _bad = FX.svg_filter(fx, fid, unbounded=True)
        if markup:
            o.defs.append(markup)
            attrs.append(("filter", f"url(#{fid})"))
    blend = n.props.get("blend", "normal")
    if blend in _BLENDS:
        attrs.append(("style", f"mix-blend-mode:{_BLENDS[blend]}"))
    clips = _fill_gaps(rec.clip)
    if any(c is not None for c in clips):
        cid = o.new_id("c")
        boxes = [c if c is not None else (-1e5, -1e5, 1e5, 1e5) for c in clips]
        b0 = boxes[0]
        rect = (f'<rect x="{_f(b0[0])}" y="{_f(b0[1])}" width="{_f(b0[2] - b0[0])}" '
                f'height="{_f(b0[3] - b0[1])}">')
        if not _const(boxes):
            idx = _changes([tuple(round(v, 2) for v in b) for b in boxes])
            for attr, fn in (("x", lambda b: b[0]), ("y", lambda b: b[1]), ("width", lambda b: b[2] - b[0]),
                             ("height", lambda b: b[3] - b[1])):
                rect += o.smil(attr, idx, [_f(fn(boxes[i])) for i in idx])
        o.defs.append(f'<clipPath id="{cid}" clipPathUnits="userSpaceOnUse">{rect}</rect></clipPath>')
        attrs.append(("clip-path", f"url(#{cid})"))
    out = _wrap(attrs, specs, body, moves=("opacity",) if specs else ())
    return _label(n, o, out)


def _item_of(n: S.Node, o: "_SvgOut") -> Tuple[str, str]:
    """(data-outis-id, data-part) naming what a node draws the way the call names it; ("", "") = untagged.  cutout
    cast parts (character / part), scenery pieces ``scenery:<id>``, speech ``say:<who>`` (part ``line <n>
    bubble | subtitle``), other captions ``caption:<n>``; any other route: the spec's own element ids
    (internal ids start with ``_``)."""
    nid = n.id or ""
    if n.props.get("_item") and not (o.cast or o.scenery):
        return str(n.props["_item"]), ""
    if not nid or nid.startswith("_"):
        return "", ""
    for cid in o.cast:
        if nid.startswith(cid + "-"):
            return cid, nid[len(cid) + 1:]
    if nid.startswith("caption-"):
        line = nid[len("caption-"):]
        says = n.props.get("_says")
        if says:
            num = int(line) + 1 if line.isdigit() else line
            return f"say:{says[0]}", f"line {num} {says[1]}"
        return f"caption:{line}", ""
    for sid in o.scenery:
        if nid == sid or nid.startswith(sid + "-"):
            return f"scenery:{sid}", ""
    if o.cast or o.scenery:
        return "", ""
    return nid, ""


def _strip_item(els: List[_El], who: str) -> None:
    """Below an element that carries ``who`` (no part): drop its repeats (the outermost one names the item) and
    turn its sub-ids ``<who>-<part>`` (a face's eyes, a group's own pieces) into data-part."""
    for e in els:
        tag = e.get("data-outis-id")
        if tag is not None and e.get("data-part") is None and (tag == who or tag.startswith(who + "-")):
            e.attrs = [(k, v) for k, v in e.attrs if k != "data-outis-id"]
            if tag != who:
                e.attrs.insert(0, ("data-part", tag[len(who) + 1:]))
        _strip_item(e.kids, who)


def _label(n: S.Node, o: "_SvgOut", out: List[_El]) -> List[_El]:
    """The drawn item's id on its outermost element (``_item_of``): a cutout character's part groups carry
    data-outis-id (character) / data-part (part, with its drawing variant), so a crop or a paused frame can
    be tied to what it shows. Positions are in the render report (local transforms here are not world
    positions)."""
    if not out:
        return out
    who, part = _item_of(n, o)
    if not who or (n.type != "group" and (o.cast or o.scenery)):
        return out
    if not part:
        _strip_item(out, who)
    tags = [("data-outis-id", escape(who, {'"': "&quot;"}))] + ([("data-part", escape(part, {'"': "&quot;"}))]
                                                                   if part else [])
    if len(out) == 1 and out[0].get("data-outis-id") is None:
        out[0].attrs = tags + out[0].attrs if out[0].tag == "g" else out[0].attrs + tags
        return out
    return [_El("g", tags, [], out)]


def _emit_body(rec: _Rec, o: _SvgOut, zoom: float = 1.0) -> List[_El]:
    n = rec.n
    if n.type == "group":
        return _emit_kids(rec.kids, rec.order, o, zoom)
    if n.type == "text":
        return _emit_text(rec, o)
    grad_id = None
    if rec.grad is not None:
        grad_id = _emit_gradient(rec.grad[1], o)
    out: List[_El] = []
    pj = _jumps(rec, ("fill", "stroke"))
    wj = _jumps(rec, ("stroke_width",))
    for slot, style in zip(rec.parts, rec.part_style):
        vals = _fill_gaps([p if p is not None and rec.vis[i] else None for i, p in enumerate(slot)])
        if not any(v is not None and v[0] for v in vals):
            continue
        geo = _geo_track([v[0] for v in vals])
        fills = [v[1] for v in vals]
        strokes = [v[2] for v in vals]
        widths = [round(v[3], 3) for v in vals]
        a: List[Tuple[str, str]] = []
        specs: List[str] = []
        moved: set = set()

        def paint(name, seq, grad=False):
            seq = [(f"url(#{grad_id})" if (grad and c == "grad") else _paint(c)) for c in seq]
            if not (name == "stroke" and seq[0] == "none" and _const(seq)):
                a.append((name, seq[0]))
            if _const(seq):
                return
            if any(c == "none" or c.startswith("url") for c in seq):
                spec = _track(o, name, seq, (), lambda c: c, [True] * len(seq))
            else:
                spec = _track(o, name, [tuple(hex_rgb(c)) + (c,) for c in seq], (1.5, 1.5, 1.5), lambda v: v[-1], pj)
            specs.append(spec)
            moved.add(name)
        paint("fill", fills, grad=True)
        paint("stroke", strokes)
        if any(s for s in strokes):
            a.append(("stroke-width", _f(widths[0], 3)))
            spec = _track(o, "stroke-width", [(w,) for w in widths], (0.02,), lambda v: _f(v[0], 3) + "px", wj)
            if spec:
                specs.append(spec)
                moved.add("stroke-width")
            if style.get("cap", "butt") != "butt":
                a.append(("stroke-linecap", style["cap"]))
            if style.get("join", "miter") != "miter":
                a.append(("stroke-linejoin", style["join"]))
            if style.get("dash"):
                a.append(("stroke-dasharray", " ".join(_f(max(0.5, float(q))) for q in style["dash"])))
        if len(geo) == 1:
            prim = _primitive(rec, vals[0][0])
            if prim is not None:
                out.append(_El(prim[0], prim[1] + a, specs, moves=moved))
                continue
            out.append(_El("path", [("d", geo[0][1])] + a, specs, moves=moved))
        else:
            out.append(_El("path", [("d", geo[0][1])] + a, specs, text=o.smil("d", [i for i, _d in geo],
                                                                                [d for _i, d in geo]),
                           moves=moved))
    if rec.noise is not None and out:
        fid = o.new_id("nz")
        o.defs.append(_grain_filter(fid, rec.noise, o))
        return [_El("g", [("filter", f"url(#{fid})")], kids=out)]
    return out


def _geo_track(cmds: List[Any]) -> List[Tuple[int, str]]:
    """Path data at frame 0 and at each frame it changes, written once per change (frame, d)."""
    out: List[Tuple[int, str]] = []
    for i, c in enumerate(cmds):
        if i and c == cmds[i - 1]:
            continue
        d = _cmds_d(c) if c else _FAR
        if not out or d != out[-1][1]:
            out.append((i, d))
    return out


def _primitive(rec: _Rec, cmds: List[Any]) -> Optional[Tuple[str, List[Tuple[str, str]]]]:
    """A constant rect / circle part as <rect> / <circle> (same shape as its path)."""
    prim = next((p for p in rec.prim if p is not None), None)
    if prim is None or not cmds or any(p is not None and p != prim for p in rec.prim):
        return None
    if prim[0] == "rect":
        _k, w, h, rad = prim
        attrs = [("width", _f(w)), ("height", _f(h))]
        if rad > 0:
            attrs.append(("rx", _f(rad)))
        return "rect", attrs
    return "circle", [("r", _f(prim[1]))]
def _grain_filter(fid: str, nz: Dict[str, Any], o: "_SvgOut") -> str:
    """Film grain as SVG: fractal noise (new seed ``fps`` times a second, SMIL), grey or tinted, alpha = amount,
    inside the element's shape."""
    freq = _f(0.7 / max(0.5, float(nz.get("grain") or 1.5)), 4)
    amt = _f(max(0.0, min(1.0, float(nz.get("amount") or 0.0))), 3)
    seed = int(nz.get("seed") or 0)
    fps = float(nz.get("fps") or 0.0)
    anim = ""
    if fps > 0 and o.count > 1:
        n = max(2, min(24, int(round(fps * o.total)) or 2))
        anim = (f'<animate attributeName="seed" dur="{_f(n / fps, 4)}s" calcMode="discrete" '
                f'values="{";".join(str(seed + 1 + 17 * j) for j in range(n))}" repeatCount="indefinite"/>')
    col = nz.get("colour")
    if col:
        rows = []
        for v in hex_rgb(col):
            c = v / 255.0 - 0.5
            rows.append(f"{_f(2.5 * c, 4)} 0 0 0 {_f(0.5 - 0.75 * c, 4)}")
        mat = " ".join(rows)
    else:
        mat = "2.5 0 0 0 -0.75 2.5 0 0 0 -0.75 2.5 0 0 0 -0.75"
    return (f'<filter id="{fid}" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">'
            f'<feTurbulence type="fractalNoise" baseFrequency="{freq}" numOctaves="1" seed="{seed + 1}">{anim}'
            f'</feTurbulence><feColorMatrix type="matrix" values="{mat} 0 0 0 0 {amt}"/>'
            '<feComposite in2="SourceAlpha" operator="in"/></filter>')


def _emit_gradient(pr: Dict[str, Any], o: _SvgOut) -> str:
    gid = o.new_id("lg")
    w, h = pr["w"], pr["h"]
    stops = "".join(f'<stop offset="{_f(p, 4)}" stop-color="{c}"' + (f' stop-opacity="{_f(op, 3)}"' if op < 0.999
                                                                       else "") + "/>"
                    for p, c, op in pr["_stops_resolved"])
    if pr["shape"] == "radial":
        cx, cy = S.grad_centre(pr)
        far = max(math.hypot(cx - a, cy - b) for a in (0, w) for b in (0, h)) or 1.0
        o.defs.append(f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" cx="{_f(cx)}" cy="{_f(cy)}" '
                      f'r="{_f(far * pr["spread"])}">{stops}</radialGradient>')
    else:
        a = math.radians(pr["direction"])
        ca, sa = math.cos(a), math.sin(a)
        span = (abs(w * ca) + abs(h * sa)) / 2 or 1.0
        x1, y1 = w / 2 - ca * span, h / 2 - sa * span
        x2, y2 = w / 2 + ca * span, h / 2 + sa * span
        o.defs.append(f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{_f(x1)}" y1="{_f(y1)}" '
                      f'x2="{_f(x2)}" y2="{_f(y2)}">{stops}</linearGradient>')
    return gid


def _text_svg(state, o: _SvgOut) -> str:
    family, weight, size, lines = state
    fam = o.font(family, weight, "".join(t for t, _x, _y, _a in lines))
    out = []
    for text, xs, y, anchor in lines:
        anc = "" if anchor == "start" else f' text-anchor="{anchor}"'
        out.append(f'<text x="{" ".join(_f(x) for x in xs)}" y="{_f(y)}"{anc} '
                   f'style="font:{weight} {_f(size)}px {fam}">{escape(text)}</text>')
    return "".join(out)


def _emit_text(rec: _Rec, o: _SvgOut) -> List[_El]:
    from src.constants import VISUAL_VECTOR_MAX_TEXT_STATES
    vals = _fill_gaps([v if rec.vis[i] else None for i, v in enumerate(rec.text)])
    states = [v[0] if v else None for v in vals]
    colours = [v[1] if v else None for v in vals]
    distinct: Dict[Any, int] = {}
    for s in states:
        if s is not None and s not in distinct:
            distinct[s] = len(distinct)
    if not distinct:
        return []
    if len(distinct) > VISUAL_VECTOR_MAX_TEXT_STATES:
        raise NotVector(f"text that changes in {len(distinct)} steps ({rec.n.path}; over "
                        f"{VISUAL_VECTOR_MAX_TEXT_STATES})")
    cs = [_paint(c) for c in colours]
    a = [("style", "white-space:pre"), ("fill", cs[0])]
    specs, moves = [], set()
    if not _const(cs):
        if "none" in cs:
            spec = _track(o, "fill", cs, (), lambda c: c, [True] * len(cs))
        else:
            spec = _track(o, "fill", [tuple(hex_rgb(c)) + (c,) for c in cs], (1.5, 1.5, 1.5), lambda v: v[-1],
                          _jumps(rec, ("colour",)))
        specs.append(spec)
        moves.add("fill")
    if len(distinct) == 1 and all(s is not None for s in states):
        return [_El("g", a, specs, text=_text_svg(next(iter(distinct)), o), moves=moves)]
    moved = _tracking_svg(states, o)
    if moved is not None:
        return [_El("g", a, specs, text=moved, moves=moves)]
    kids = []
    for st in distinct:
        on = [(1 if s == st else 0,) for s in states]
        spec = _track(o, "opacity", on, (0.0,), lambda v: str(v[0]), [True] * len(on))
        kids.append(_El("g", [("opacity", "0")] if not on[0][0] else [], [spec] if spec else [],
                        text=_text_svg(st, o), moves=("opacity",)))
    return [_El("g", a, specs, kids, moves=moves)]


def _tracking_svg(states: List[Any], o: "_SvgOut") -> Optional[str]:
    """States that differ only in glyph x positions (tracking_in / letter spacing): one ``<text>`` per line with
    its x list animated (SMIL, linear between kept frames) instead of a flipbook of copies. None = not that."""
    if any(st is None for st in states):
        return None
    fam, wt, size, lines0 = states[0]
    shape = [(t, len(xs), y, anc) for t, xs, y, anc in lines0]
    for st in states[1:]:
        if st[:3] != (fam, wt, size) or [(t, len(xs), y, anc) for t, xs, y, anc in st[3]] != shape:
            return None
    ff = o.font(fam, wt, "".join(t for t, _x, _y, _a in lines0))
    rep = "indefinite" if o.iters == "infinite" else o.iters
    out = []
    for li, (text, _xs, y, anchor) in enumerate(lines0):
        per = [tuple(st[3][li][1]) for st in states]
        idx = _keep(per, (0.35,) * len(per[0]))
        anc = "" if anchor == "start" else f' text-anchor="{anchor}"'
        x0 = " ".join(_f(v) for v in per[0])
        anim = ""
        if len(idx) > 1 and not _const(per):
            if idx[-1] < o.count:  # linear SMIL needs keyTimes from 0 to 1 (browsers drop it otherwise)
                idx = idx + [o.count]
            times = ";".join(_f(i / o.count, 5) for i in idx)
            vals = ";".join(" ".join(_f(v) for v in per[min(i, len(per) - 1)]) for i in idx)
            anim = (f'<animate attributeName="x" dur="{_f(o.total, 4)}s" calcMode="linear" keyTimes="{times}" '
                    f'values="{vals}" repeatCount="{rep}" fill="freeze"/>')
        out.append(f'<text x="{x0}" y="{_f(y)}"{anc} style="font:{wt} {_f(size)}px {ff}">{escape(text)}{anim}</text>')
    return "".join(out)


def check_safe(svg: str) -> None:
    """Reject anything active in generated SVG (defence in depth: every value is generated)."""
    import re
    low = svg.lower()
    for bad in ("<script", "javascript:", "<foreignobject", "<iframe", "<image", "@import", "<a ", "<a>", "<set"):
        if bad in low:
            raise VectorUnsafe(f"generated SVG contains {bad!r}")
    if re.search(r'href="(?!#[a-z0-9]+")', low) or re.search(r"<use\b(?![^>]*\shref=\"#)", low):
        raise VectorUnsafe("generated SVG links outside itself")
    if re.search(r"\son[a-z]+\s*=", low):
        raise VectorUnsafe("generated SVG contains an event attribute")
    for m in re.finditer(r"url\(([^)]{0,40})", low):
        if not (m.group(1).startswith("#") or m.group(1).startswith("data:font/")):
            raise VectorUnsafe("generated SVG references something outside itself")


# ── entry points ──────────────────────────────────────────────────────────

def _setup(spec: Any, *, palette=None, theme=None, style="classic", defaults=None):
    """(d, r, count, fps, job) with the raster engine's palette and fonts; NotVector when ``reasons``."""
    if isinstance(spec, dict) and not spec.get("_clean"):
        spec = dict(spec)
        theme = theme or spec.pop("_theme", None)
        style = spec.pop("_style", None) or style
    job, _payload = S._job(spec, theme=theme, style=style, palette=palette, images={}, defaults=defaults,
                           quality="final")
    d = job.d
    why = reasons(d)
    if why:
        raise NotVector("; ".join(why))
    r = S._R(d, job.p, {}, 1.0)
    r.font, r.app_font, r.head = job.fonts
    for n in S._walk(d["nodes"]):
        if n.type == "gradient":
            n.props["_stops_resolved"] = [(p, r.colour(c), o) for p, c, o in n.props["stops"]]
    count = d["frames"]
    return d, r, count, float(d["fps"]), job


def _with_look(spec: Any):
    """Context: the request's Defaults (look colours, heading face) while sampling, as render() sets them."""
    from contextlib import contextmanager
    from src.gallery.visuals import defaults as DF

    @contextmanager
    def ctx():
        dflt = spec.get("_defaults") if isinstance(spec, dict) else None
        tok = DF.CURRENT.set(dflt) if isinstance(dflt, DF.Defaults) else None
        htok = T.HEADING_OVER.set(DF.heading_override(dflt)) if isinstance(dflt, DF.Defaults) else None
        try:
            yield
        finally:
            if htok is not None:
                T.HEADING_OVER.reset(htok)
            if tok is not None:
                DF.CURRENT.reset(tok)
    return ctx()


_SCOPE = "\x01"
_REDUCED_MOTION_CSS = "@media (prefers-reduced-motion:reduce){#\x01 *{animation-play-state:paused!important}}"


def _scoped(svg: str) -> str:
    """The file with its own name prefix (from its content) on ids, classes, keyframes and fonts, and its generic
    rules under its root id: two Outis SVGs inlined in one page keep their own styles."""
    import hashlib
    prefix = "o" + hashlib.sha1(svg.encode("utf-8")).hexdigest()[:6]
    return svg.replace(_SCOPE, prefix)


def poster_still(svg: bytes, poster_ms: int) -> bytes:
    """Viewers asking for reduced motion see the poster frame, paused (CSS motion; SMIL ignores the query)."""
    if poster_ms <= 0:
        return svg
    text = svg.decode("utf-8")
    m = re.search(r"@media \(prefers-reduced-motion:reduce\)\{(#\w+ \*)\{animation-play-state:paused!important\}\}",
                  text)
    if not m:
        return svg
    rule = (f"@media (prefers-reduced-motion:reduce){{{m.group(1)}{{animation-play-state:paused!important;"
            f"animation-delay:-{_f(poster_ms / 1000.0, 3)}s!important}}}}")
    return (text[:m.start()] + rule + text[m.end():]).encode("utf-8")


def _first_sentence(text: str, limit: int = 120) -> str:
    """The alt text's first sentence (the SVG <title> when the visual has none)."""
    t = " ".join(str(text or "").split())
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    t = m.group(1) if m else t
    return t if len(t) <= limit else t[:limit - 1].rstrip() + "\u2026"


def _label_id(alt: str, w: Any, h: Any) -> str:
    """Short id prefix for <title> / <desc> (two inlined SVGs on one page rarely share it)."""
    import hashlib
    return "o" + hashlib.sha1(f"{alt}|{w}|{h}".encode("utf-8")).hexdigest()[:8]


def to_svg(spec: Any, *, palette=None, theme: Optional[str] = None, style: Optional[str] = "classic",
           defaults=None) -> Vector:
    """Animated (or still) SVG of an all-vector scene; NotVector names what needs the raster renderer."""
    from src.constants import VISUAL_VECTOR_HEADER
    with _with_look(spec):
        d, r, count, fps, _job = _setup(spec, palette=palette, theme=theme, style=style, defaults=defaults)
        recs, top = _sample_all(d, r, count, fps)
        o = _SvgOut(count, fps, d.get("loop", True))
        o.cast = sorted((str(c) for c in d.get("cast") or ()), key=len, reverse=True)
        o.scenery = sorted((str(c) for c in d.get("scenery") or ()), key=len, reverse=True)
        W, H = d["width"], d["height"]
        back = 0
        if d.get("post"):
            while back < len(recs) and _backdrop(recs[back].n, W, H):
                back += 1
        if top is not None:  # top-level z order over time (backdrops never move in it)
            back = 0
            under_els, body_els = [], _emit_kids(recs, top, o)
        else:
            under_els = _runs([e for rec in recs[:back] for e in _emit(rec, o)])
            body_els = _runs([e for rec in recs[back:] for e in _emit(rec, o)])
        parts = o.write(under_els + body_els)
        under, body = "".join(parts[:len(under_els)]), "".join(parts[len(under_els):])
    bg = "" if d["transparent"] else f'<rect width="{W}" height="{H}" fill="{S.resolve_colour(r.p, d["background"]) or r.p.bg}"/>'
    if d.get("post"):
        body, bg = _post_svg(d, o, bg + under, body, r.p), ""
    else:
        body = under + body
    from src.gallery.visuals import render_report
    alt_raw = render_report.realised_alt(d, S.alt_text(d))
    title = escape(d.get("title") or _first_sentence(alt_raw))
    alt = escape(alt_raw)
    css = (f"#{_SCOPE} g,#{_SCOPE} path{{transform-box:view-box;transform-origin:0 0}}" + o.font_css() + o.base_css() + "".join(o.css)
           + o.off_css())
    if count > 1:
        css += _REDUCED_MOTION_CSS
    moving = ' data-outis-animated="1"' if count > 1 else ""
    tid = _label_id(alt_raw, W, H)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" id="{_SCOPE}" viewBox="0 0 {W} {H}" width="{W}" height="{H}"'
           f'{moving} role="img" aria-labelledby="{tid}t" aria-describedby="{tid}d"><!-- {VISUAL_VECTOR_HEADER} -->'
           + f'<title id="{tid}t">{title}</title><desc id="{tid}d">{alt}</desc>'
           + f"<style>{css}</style>" + (f"<defs>{''.join(o.defs)}</defs>" if o.defs else "") + bg + body + "</svg>")
    svg = _scoped(svg)
    check_safe(svg)
    data = svg.encode("utf-8")
    dur = int(round(count * 1000 / fps)) if count > 1 else 0
    return Vector("svg", data, W, H, count, dur, fps, title=d.get("title") or "", alt=alt_raw,
                  notes=list(d.get("_notes") or []), d=d)


# ── Lottie ────────────────────────────────────────────────────────────────

def _lv(v, nd: int = 3):
    return round(float(v), nd)


def _lprop(vals: List[Any], idx: Optional[List[int]] = None, hold: bool = False):
    """Lottie property: static {a:0,k} or keyframed {a:1,k:[{t,s,...}]} (linear, or hold)."""
    if _const(vals):
        return {"a": 0, "k": vals[0]}
    idx = idx if idx is not None else list(range(len(vals)))
    keys = []
    for j, i in enumerate(idx):
        k: Dict[str, Any] = {"t": i, "s": vals[i] if isinstance(vals[i], list) else [vals[i]]}
        if j < len(idx) - 1:
            if hold:
                k["h"] = 1
            else:
                dims = len(k["s"]) if all(isinstance(v, (int, float)) for v in k["s"]) else 1
                k["i"], k["o"] = {"x": [1] * dims, "y": [1] * dims}, {"x": [0] * dims, "y": [0] * dims}
        keys.append(k)
    return {"a": 1, "k": keys}


def _rgb01(c: Optional[str]) -> List[float]:
    if not c:
        return [0, 0, 0, 1]
    rr, gg, bb = hex_rgb(c)
    return [_lv(rr / 255), _lv(gg / 255), _lv(bb / 255), 1]


def _lshape(cmds: List[Any]) -> List[Dict[str, Any]]:
    """Command list -> Lottie path values, one per subpath ({i, o, v, c}, tangents relative)."""
    subs, cur = [], None
    for c in cmds:
        if c[0] == "M":
            cur = {"v": [[c[1], c[2]]], "i": [[0, 0]], "o": [[0, 0]], "c": False}
            subs.append(cur)
        elif c[0] == "L" and cur is not None:
            cur["v"].append([c[1], c[2]])
            cur["i"].append([0, 0])
            cur["o"].append([0, 0])
        elif c[0] == "C" and cur is not None:
            px, py = cur["v"][-1]
            cur["o"][-1] = [c[1] - px, c[2] - py]
            cur["v"].append([c[5], c[6]])
            cur["i"].append([c[3] - c[5], c[4] - c[6]])
            cur["o"].append([0, 0])
        elif c[0] == "Z" and cur is not None:
            cur["c"] = True
            if len(cur["v"]) > 1 and abs(cur["v"][-1][0] - cur["v"][0][0]) < 1e-6 and \
                    abs(cur["v"][-1][1] - cur["v"][0][1]) < 1e-6:
                cur["i"][0] = cur["i"].pop()
                cur["v"].pop()
                cur["o"].pop()
    for s in subs:
        for key in ("v", "i", "o"):
            s[key] = [[_lv(a, 2), _lv(b, 2)] for a, b in s[key]]
    return subs


_EMPTY_SH = {"v": [[-100000, -100000]], "i": [[0, 0]], "o": [[0, 0]], "c": False}


def _lks(tfs: List[Any], ops: List[float], count: int, jumps: Optional[List[bool]] = None) -> Dict[str, Any]:
    """Layer transform; opacity that only switches (``jumps``: a drawing swap) holds between its keys."""
    idx = _keep(tfs, _TF_TOL)
    p = [[_lv(t[0], 2), _lv(t[1], 2)] for t in tfs]
    a = [[_lv(-t[5], 2), _lv(-t[6], 2)] for t in tfs]
    s = [[_lv(t[3] * 100, 3), _lv(t[4] * 100, 3)] for t in tfs]
    rot = [_lv(t[2], 3) for t in tfs]
    o = [_lv(v * 100, 2) for v in ops]
    ch = [i for i in range(1, count) if o[i] != o[i - 1]]
    if jumps and ch and all(jumps[i] for i in ch):
        op = _lprop(o, _changes(o), hold=True)
    else:
        op = _lprop(o, _keep([(v,) for v in ops], (0.003,)))
    return {"a": _lprop(a, idx), "p": _lprop(p, idx), "s": _lprop(s, idx), "r": _lprop(rot, idx), "o": op}


class _LottieOut:
    def __init__(self, count: int, fps: float):
        self.count, self.fps = count, fps
        self.layers: List[Dict[str, Any]] = []
        self.fonts: Dict[Tuple[str, int], Dict[str, Any]] = {}
        self.ind = 0

    def layer(self, ty: int, ks, parent: Optional[int], nm: str, **extra) -> int:
        self.ind += 1
        lay = {"ddd": 0, "ind": self.ind, "ty": ty, "nm": nm[:60], "sr": 1, "ks": ks, "ao": 0, "ip": 0,
               "op": max(1, self.count), "st": 0, "bm": 0, **extra}
        if parent is not None:
            lay["parent"] = parent
        self.layers.append(lay)
        return self.ind

    def font(self, family: str, weight: int) -> str:
        key = (family, weight)
        if key not in self.fonts:
            fam = T.SVG_FONT_NAME.get(family, family)
            name = f"{fam.replace(' ', '')}-{weight}"
            self.fonts[key] = {"fName": name, "fFamily": fam, "fStyle": str(weight), "ascent": 75,
                               "fWeight": str(weight), "origin": 0}
        return self.fonts[key]["fName"]


def _lemit(rec: _Rec, lo: _LottieOut, parent: Optional[int], parent_op: List[float],
           parent_jumps: Optional[List[bool]] = None):
    count = len(rec.vis)
    if not any(rec.vis):
        return
    tfs = _fill_gaps(rec.tf)
    own = _ops(rec)
    ops = [parent_op[i] * own[i] for i in range(count)]
    mine = _jumps(rec, _OP_PROPS)
    jumps = [a or b for a, b in zip(mine, parent_jumps)] if parent_jumps else mine
    n = rec.n
    if n.type == "group":
        ks = _lks(tfs, [1.0] * count, count)
        ind = lo.layer(3, ks, parent, n.id or n.path)
        for k in rec.kids:
            _lemit(k, lo, ind, ops, jumps)
        return
    if n.type == "text":
        _ltext(rec, lo, parent, tfs, ops)
        return
    shapes = []
    for slot, style in zip(rec.parts, rec.part_style):
        vals = _fill_gaps([p if p is not None and rec.vis[i] else None for i, p in enumerate(slot)])
        if not any(v is not None and v[0] for v in vals):
            continue
        geos = [_lshape(v[0]) if v[0] else [] for v in vals]
        most = max(1, max(len(g) for g in geos))
        items: List[Dict[str, Any]] = []
        for k in range(most):
            seq = [g[k] if k < len(g) else _EMPTY_SH for g in geos]
            items.append({"ty": "sh", "nm": f"path {k + 1}",
                          "ks": _lprop(seq, _changes([json.dumps(s) for s in seq]), hold=True)})
        fills, strokes = [v[1] for v in vals], [v[2] for v in vals]
        if any(fills):
            if rec.grad is not None:
                items.append(_lgradient(rec.grad[1]))
            else:
                cols = [_rgb01(c) for c in fills]
                items.append({"ty": "fl", "c": _lprop(cols, _changes([str(c) for c in cols])),
                              "o": _lprop([100 if c else 0 for c in fills], hold=True), "r": 1})
        if any(strokes):
            cols = [_rgb01(c) for c in strokes]
            st = {"ty": "st", "c": _lprop(cols, _changes([str(c) for c in cols])),
                  "o": _lprop([100 if c else 0 for c in strokes], hold=True),
                  "w": _lprop([_lv(v[3], 3) for v in vals], _changes([round(v[3], 3) for v in vals])),
                  "lc": 2 if style.get("cap") == "round" else 1, "lj": 2 if style.get("join") == "round" else 1,
                  "ml": 4}
            if style.get("dash"):
                dash = [max(0.5, float(q)) for q in style["dash"]]
                st["d"] = [{"n": "d" if j % 2 == 0 else "g", "nm": "dash" if j % 2 == 0 else "gap",
                            "v": {"a": 0, "k": v}} for j, v in enumerate(dash)] + \
                          [{"n": "o", "nm": "offset", "v": {"a": 0, "k": 0}}]
            items.append(st)
        items.append({"ty": "tr", "p": {"a": 0, "k": [0, 0]}, "a": {"a": 0, "k": [0, 0]},
                      "s": {"a": 0, "k": [100, 100]}, "r": {"a": 0, "k": 0}, "o": {"a": 0, "k": 100}})
        shapes.append({"ty": "gr", "nm": "part", "it": items})
    if shapes:
        lo.layer(4, _lks(tfs, ops, count, jumps), parent, n.id or n.path, shapes=list(reversed(shapes)))


def _lgradient(pr: Dict[str, Any]) -> Dict[str, Any]:
    w, h = pr["w"], pr["h"]
    stops = pr["_stops_resolved"]
    colours, alphas = [], []
    for p, c, op in stops:
        rgb = _rgb01(c)
        colours += [_lv(p, 4)] + rgb[:3]
        alphas += [_lv(p, 4), _lv(op, 3)]
    if pr["shape"] == "radial":
        cx, cy = S.grad_centre(pr)
        far = max(math.hypot(cx - a, cy - b) for a in (0, w) for b in (0, h)) or 1.0
        s, e, t = [cx, cy], [cx + far * pr["spread"], cy], 2
    else:
        a = math.radians(pr["direction"])
        ca, sa = math.cos(a), math.sin(a)
        span = (abs(w * ca) + abs(h * sa)) / 2 or 1.0
        s, e, t = [w / 2 - ca * span, h / 2 - sa * span], [w / 2 + ca * span, h / 2 + sa * span], 1
    extra = {"h": {"a": 0, "k": 0}, "a": {"a": 0, "k": 0}} if t == 2 else {}
    return {**extra, "ty": "gf", "o": {"a": 0, "k": 100}, "r": 1, "t": t, "s": {"a": 0, "k": [_lv(v, 2) for v in s]},
            "e": {"a": 0, "k": [_lv(v, 2) for v in e]}, "g": {"p": len(stops), "k": {"a": 0, "k": colours + alphas}}}


def _ltext(rec: _Rec, lo: _LottieOut, parent, tfs, ops):
    count = len(rec.vis)
    vals = _fill_gaps([v if rec.vis[i] else None for i, v in enumerate(rec.text)])
    states = [v[0] if v else None for v in vals]
    if not any(states):
        return
    holder = lo.layer(3, _lks(tfs, [1.0] * count, count), parent, (rec.n.id or rec.n.path) + " text")
    most = max(len(s[3]) for s in states if s)
    for k in range(most):
        docs, pos, lops = [], [], []
        for i, (st, v) in enumerate(zip(states, vals)):
            line = st[3][k] if st and k < len(st[3]) else None
            if line is None:
                docs.append(None)
                pos.append(pos[-1] if pos else [0, 0])
                lops.append(0.0)
                continue
            family, weight, size, _lines = st
            text, xs, y, anchor = line
            doc = {"s": _lv(size, 2), "f": lo.font(family, weight), "t": text,
                   "j": {"start": 0, "end": 1, "middle": 2}[anchor], "tr": 0, "lh": _lv(size * 1.2, 2), "ls": 0,
                   "fc": _rgb01(v[1])[:3]}
            if len(xs) > 1:
                adv = (xs[-1] - xs[0]) / max(1, len(xs) - 1)
                doc["tr"] = _lv((adv - T.measure("n", size, weight, family)) / max(1e-6, size) * 1000, 1)
            docs.append(doc)
            pos.append([_lv(xs[0], 2), _lv(y, 2)])
            lops.append(ops[i])
        first = next(dd for dd in docs if dd is not None)
        filled = _fill_gaps(docs)
        idx = _changes([json.dumps(dd, sort_keys=True) for dd in filled])
        ks = {"a": {"a": 0, "k": [0, 0]}, "p": _lprop(pos, _changes([str(p) for p in pos]), hold=True),
              "s": {"a": 0, "k": [100, 100]}, "r": {"a": 0, "k": 0},
              "o": _lprop([_lv(v * 100, 2) for v in lops], _keep([(v,) for v in lops], (0.003,)))}
        lo.layer(5, ks, holder, f"line {k + 1}", t={
            "d": {"k": [{"s": filled[i] or first, "t": i} for i in idx]},
            "p": {}, "m": {"g": 1, "a": {"a": 0, "k": [0, 0]}}, "a": []})


def to_lottie(spec: Any, *, palette=None, theme: Optional[str] = None, style: Optional[str] = "classic",
              defaults=None) -> Vector:
    """Lottie JSON (bodymovin 5.x) of an all-vector scene; text as text layers with the font's family name
    (players need the font, or show their fallback). NotVector when blur / blend / clip or raster parts."""
    with _with_look(spec):
        d, r, count, fps, _job = _setup(spec, palette=palette, theme=theme, style=style, defaults=defaults)
        why = lottie_reasons(d)
        if why:
            raise NotVector("; ".join(why))
        dropped = lottie_drops(d)
        recs, _top = _sample_all(d, r, count, fps)
        lo = _LottieOut(count, fps)
        W, H = d["width"], d["height"]
        if not d["transparent"]:
            bg = S.resolve_colour(r.p, d["background"]) or r.p.bg
            lo.layer(1, {"a": {"a": 0, "k": [0, 0]}, "p": {"a": 0, "k": [0, 0]}, "s": {"a": 0, "k": [100, 100]},
                         "r": {"a": 0, "k": 0}, "o": {"a": 0, "k": 100}}, None, "background", sc=bg, sw=W, sh=H)
        for rec in recs:
            _lemit(rec, lo, None, [1.0] * count)
    doc = {"v": "5.7.4", "fr": fps, "ip": 0, "op": max(1, count), "w": W, "h": H, "nm": d.get("title") or "visual",
           "ddd": 0, "assets": [], "layers": list(reversed(lo.layers)), "markers": []}
    if lo.fonts:
        doc["fonts"] = {"list": list(lo.fonts.values())}
    data = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    dur = int(round(count * 1000 / fps)) if count > 1 else 0
    notes = list(d.get("_notes") or [])
    if dropped:
        notes.append("Lottie players do not draw these, left out: " + "; ".join(dropped))
    return Vector("lottie", data, W, H, count, dur, fps, title=d.get("title") or "", alt=S.alt_text(d),
                  notes=notes, d=d)


def from_request(template: Any, fields: Dict[str, Any], *, kind: str = "svg", theme: Optional[str] = None,
                 style: Optional[str] = None) -> Tuple[Optional[Vector], List[str]]:
    """(vector, []) for a request the scene engine draws with vector parts only, else (None, reasons).
    ``fields`` = render fields (``visual_sources.prepare`` done, ``_defaults`` set)."""
    from src.gallery.visuals import scene_spec
    try:
        spec = scene_spec(template, fields, theme=theme, style=style)
    except VisualError:
        raise
    if spec is None:
        return None, ["a still template, raw svg or imported frames (not drawn by the scene engine)"]
    images = spec.get("_images") if isinstance(spec, dict) else None
    if images:
        return None, ["pictures in the scene"]
    try:
        out = (to_lottie if kind == "lottie" else to_svg)(spec)
    except NotVector as exc:
        return None, [str(exc)]
    return out, []


def _has_effects(fields: Any) -> bool:
    """The scene names a frame / layer effect stack (effects, fx, finish)."""
    if not isinstance(fields, dict):
        return False
    f = fields["scene"] if isinstance(fields.get("scene"), dict) else fields
    if any(f.get(k) not in (None, "", [], {}) for k in ("effects", "fx", "finish")):
        return True
    layers = f.get("layers")
    return isinstance(layers, list) and any(isinstance(L, dict) and (L.get("effects") or L.get("fx")) for L in layers)


def _effects_vector_safe(fields: Any) -> bool:
    """Every frame / layer effect the scene names has an SVG filter, so its final can be SVG (film, pixelate, ...
    keep the final raster too: no "final WITHOUT replace for the SVG" advice)."""
    from src.gallery.visuals import effects as FX
    f = fields["scene"] if isinstance(fields.get("scene"), dict) else fields
    stacks = [f.get(k) for k in ("effects", "fx", "finish")]
    stacks += [L.get("effects") or L.get("fx") for L in f.get("layers") or [] if isinstance(L, dict)]
    try:
        for raw in stacks:
            if raw in (None, "", [], {}):
                continue
            passes, _parts, errs = FX.clean(raw)
            if errs or not FX.vector_ok(passes)[0]:
                return False
    except Exception:  # noqa: BLE001  # a stack the scene check refuses later; keep the quick draft
        return True
    return True


def scene_for_request(fields: Any, *, palette=None, defaults=None) -> Optional[Vector]:
    """SVG of a scene render when ``WANT`` is set and the scene is all vector (and under the size cap); else
    None with the reason added to ``WANT["why"]``."""
    want = WANT.get()
    if not want:
        return None
    if want.get("mode") != "svg" and getattr(defaults, "quality", None) == "draft" and _has_effects(fields) \
            and _effects_vector_safe(fields):
        want["draft_raster"] = True
        want["why"].append("a draft with effects is a quick raster draft; a final with replace keeps this WebP "
                           "item; format \"svg\" renders vector-safe effects as SVG straight away")
        return None
    try:
        vec = to_svg(fields, palette=palette, defaults=defaults)
    except NotVector as exc:
        want["why"].append(str(exc))
        return None
    from src.constants import VISUAL_IMPORT_SVG_MAX_BYTES
    cap = min(S.output_cap(), VISUAL_IMPORT_SVG_MAX_BYTES)
    if len(vec.data) > cap:
        want["why"].append(f"the SVG would be {S.size_text(len(vec.data))}, over the {S.size_text(cap)} cap")
        want["svg_over"] = (len(vec.data), cap)
        return None
    return vec


def wrap_raster(raster: bytes, fmt: str, width: int, height: int, *, title: str = "", alt: str = "",
                animated: bool = False) -> bytes:
    """An SVG file holding a WebP / PNG (data: URL): an SVG Gallery item re-rendered with raster-only parts keeps
    its path, type and links (browsers play the animation inside; served with ``img-src data:``)."""
    from src.constants import VISUAL_IMPORT_SVG_MAX_BYTES, VISUAL_VECTOR_HEADER
    if fmt not in ("webp", "png"):
        raise VectorUnsafe(f"cannot wrap {fmt!r}")
    wrapped = (len(raster) + 2) // 3 * 4 + 2048
    if wrapped > VISUAL_IMPORT_SVG_MAX_BYTES:
        raise VisualError(f"The SVG holding this {fmt.upper()} would be {S.size_text(wrapped)}, over the "
                          f"{S.size_text(VISUAL_IMPORT_SVG_MAX_BYTES)} an SVG item may be (it would not read back "
                          "in): fewer frames (lower fps or shorter) or a smaller size, or leave out replace for a "
                          "new WebP item.")
    data = base64.b64encode(raster).decode("ascii")
    moving = ' data-outis-animated="1"' if animated else ""
    tid = _label_id(alt, width, height)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {int(width)} {int(height)}" width="{int(width)}" '
           f'height="{int(height)}"{moving} role="img" aria-labelledby="{tid}t" aria-describedby="{tid}d">'
           f'<!-- {VISUAL_VECTOR_HEADER} (raster inside) -->'
           + f'<title id="{tid}t">{escape(title or _first_sentence(alt))}</title><desc id="{tid}d">{escape(alt)}</desc>'
           + f'<image width="{int(width)}" height="{int(height)}" href="data:image/{fmt};base64,{data}"/></svg>')
    return svg.encode("utf-8")
