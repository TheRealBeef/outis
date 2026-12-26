"""Structured scene spec -> still or animated raster (``visual-tool`` ``scene``).

Public API (stable; animated templates / recipes, visual-tool, from_workspace and video overlays call these):

    validate(spec) -> d
        Clean scene dict or ``VisualError`` (path-named fixes, then the reference). ``spec`` = a scene
        ({width, height, background, elements, keyframes, duration, fps, loop, ...}) or a storyboard (``states``).
        ``d["refs"]`` = image + sprite refs the caller decodes into ``images`` ({ref: PIL RGBA});
        ``d["sprite_refs"]`` = the sprite subset (decode up to VISUAL_SCENE_SPRITE_SIDE, not IMAGE_SIDE).
        ``d["frames"]``, ``d["fps"]``, ``d["duration"]``, ``d["width"]``, ``d["height"]``, ``d["transparent"]``.
    iter_frames(spec_or_d, *, theme="dark", style="classic", palette=None, images=None, alpha=None,
                deadline=None) -> Iterator[(PIL.Image, duration_ms)]
        One frame at a time, nothing kept but the static base. RGB, or RGBA (transparent canvas) with
        ``alpha=True`` or ``background: "none"`` (video overlays). ``deadline`` = time.monotonic() limit.
    render_scene(spec_or_d, out=None, *, fmt="webp", theme="dark", style="classic", palette=None, images=None,
                 alpha=None, max_bytes=None, lossy="auto", lossy_above=None) -> Rendered
        Streams frames straight into the encoder (``encode.FrameWriter``; memory flat at any frame count).
        ``out`` = file path (written to ``<path>.part`` then renamed) or a seekable binary file; None -> bytes in
        ``Rendered.data``. ``fmt`` webp | png (APNG). lossy "auto": lossless first, re-rendered as lossy WebP
        (VISUAL_SCENE_LOSSY_QUALITIES) once it passes or is projected past ``lossy_above`` (default
        VISUAL_SCENE_LOSSY_ABOVE); True = lossy only, False = lossless only. Over ``max_bytes`` (default the
        setting image_visual_max_mb) -> VisualError. Whole call bounded by VISUAL_SCENE_RENDER_SECONDS.
    render_rgba_frames(spec_or_d, dest_dir, *, theme=..., style=..., palette=None, images=None, start=1)
        -> {frames, fps, width, height, duration}: transparent RGBA PNGs dest/00001.png ... (ffmpeg %05d).
    describe() -> model-facing reference. alt_text(d) -> alt text.

Elements: rect, circle, line, arrow, path, text, icon, image, sprite, group, repeat. Numbers may be maths
expressions (``expr.py``: t, dur, i, n, j, m). Motion: ``animate`` tracks, scene ``keyframes``, ``along`` a path,
``stagger`` (group / repeat), storyboard ``states`` (``storyboard.py``). Pillow only; supersampled, then reduced.
"""
from __future__ import annotations

import functools
import io
import math
import os
import re
import time
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals import geom, icons
from src.gallery.visuals import text as T
from src.gallery.visuals.words import matches as _matches
from src.gallery.visuals.expr import Expr, ExprError, compile_expr, help_text, looks_like_expr
from src.gallery.visuals.schema import VisualError
from src.gallery.visuals.theme import Palette, hex_rgb, mix, rgb_hex
from src.gallery.visuals import units as U


def C_FRAME() -> Tuple[int, int]:
    from src import constants as c
    return c.VISUAL_FRAME_DEFAULT


def C_ZGROUND() -> str:
    from src import constants as c
    return c.VISUAL_Z_GROUND

TYPES = ("rect", "circle", "line", "arrow", "path", "text", "icon", "image", "sprite", "gradient", "noise", "group",
         "repeat")
NUMERIC = ("x", "y", "x2", "y2", "w", "h", "r", "size", "opacity", "scale", "scale_x", "scale_y", "rotate", "z",
           "reveal", "stroke_width", "frame", "value", "blur", "tracking", "clip_x", "clip_y", "clip_w", "clip_h")
BLENDS = ("normal", "add", "screen", "multiply", "soft_light")
CLIP = ("clip_x", "clip_y", "clip_w", "clip_h")
COLOURS = ("fill", "stroke", "colour")
EASINGS = ("linear", "in", "out", "in_out", "step", "back", "bounce", "expo")
TOKENS = ("bg", "surface", "surface_alt", "border", "grid", "text", "text2", "muted", "accent", "accent2",
          "good", "bad", "warn", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8")
NAMES = ("t", "dur", "i", "n", "j", "m")
FONTS = ("theme",) + tuple(T.CSS_FAMILY)


def _font_name(value: Any, element: bool = False) -> Optional[str]:
    key = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    key = T.FAMILY_ALIASES.get(key, key)
    if key in ("app", "default"):
        key = "theme"
    if key in FONTS or element and key == "heading":
        return key
    return None
_NAMED = {"white": "#ffffff", "black": "#000000", "blue": "s1", "orange": "s2", "green": "s3", "yellow": "s4",
          "pink": "s5", "purple": "s7", "red": "s8", "grey": "muted", "gray": "muted"}
_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_NONE = ("none", "transparent")

REQ = ...
_COMMON = {"x": 0.0, "y": 0.0, "opacity": 1.0, "scale": 1.0, "scale_x": 1.0, "scale_y": 1.0, "rotate": 0.0, "z": 0.0,
           "blur": 0.0, "blend": "normal", "clip_x": None, "clip_y": None, "clip_w": None, "clip_h": None}
SHAPES: Dict[str, Dict[str, Any]] = {
    "rect": {"w": REQ, "h": REQ, "r": 0.0, "fill": "surface", "stroke": None, "stroke_width": 1.0},
    "circle": {"r": REQ, "fill": "accent", "stroke": None, "stroke_width": 1.0},
    "line": {"x2": REQ, "y2": REQ, "stroke": "text2", "stroke_width": 2.0, "dash": None, "reveal": 1.0},
    "arrow": {"x2": REQ, "y2": REQ, "stroke": "accent", "stroke_width": 2.0, "dash": None, "head": None,
              "heads": "end", "reveal": 1.0},
    "path": {"d": REQ, "fill": None, "stroke": None, "stroke_width": 2.0, "reveal": 1.0},
    "text": {"text": REQ, "size": 16.0, "weight": 400, "anchor": "top_left", "colour": "text",
             "font": None, "width": None, "reveal": 1.0, "value": None, "decimals": 0, "tracking": 0.0,
             "leading": 1.4},
    "icon": {"name": REQ, "size": 24.0, "colour": "text", "stroke_width": 2.0},
    "image": {"ref": REQ, "w": REQ, "h": REQ, "fit": "cover", "r": 0.0},
    "sprite": {"ref": REQ, "w": None, "h": None, "cols": None, "rows": None, "frame_w": None, "frame_h": None,
               "count": None, "frames": None, "fps": None, "loop": True, "frame": None, "flip_x": False,
               "flip_y": False, "smooth": True},
    "gradient": {"w": REQ, "h": REQ, "r": 0.0, "stops": REQ, "shape": "linear", "direction": 90.0, "centre": None,
                 "spread": 1.0},
    "noise": {"w": REQ, "h": REQ, "amount": 0.12, "grain": 1.5, "fps": 12.0, "seed": 0.0, "mono": True,
              "colour": None},
    "group": {"children": REQ, "stagger": 0.0, "start": 0.0},
    "repeat": {"count": REQ, "children": REQ, "stagger": 0.0},
}
_ALIASES = {"color": "colour", "width": "w", "height": "h", "radius": "r", "cx": "x", "cy": "y", "x1": "x",
            "y1": "y", "label": "text", "content": "text", "icon": "name", "src": "ref", "image_id": "ref",
            "sheet": "ref", "path": "ref", "elements": "children", "element": "children", "template": "children",
            "rotation": "rotate", "angle": "rotate", "alpha": "opacity", "font_size": "size",
            "line_width": "stroke_width", "linewidth": "stroke_width", "kind": "type", "keys": "animate", "tracks": "animate", "animation": "animate",
            "easing": "ease", "times": "count", "frame_width": "frame_w", "frame_height": "frame_h",
            "columns": "cols", "flip": "flip_x", "delay": "stagger", "follow": "along", "motion_path": "along",
            "pivot": "origin", "transform_origin": "origin", "z_index": "z", "zindex": "z", "sx": "scale_x",
            "sy": "scale_y", "scalex": "scale_x", "scaley": "scale_y", "center": "centre"}
_TYPE_ALIASES = {"rectangle": "rect", "box": "rect", "ellipse": "circle", "dot": "circle", "label": "text",
                 "g": "group", "img": "image", "polyline": "path", "polygon": "path", "spritesheet": "sprite",
                 "sprite_sheet": "sprite", "loop": "repeat", "grid": "repeat", "for": "repeat",
                 "linear_gradient": "gradient", "radial_gradient": "gradient", "grain": "noise", "film_grain": "noise"}
_GRADIENT_KINDS = ("linear", "radial")
_BLEND_ALIASES = {"additive": "add", "lighten": "screen", "plus": "add", "darken": "multiply", "none": "normal",
                  "over": "normal", "overlay": "soft_light", "softlight": "soft_light"}
BOXED = ("rect", "circle", "text", "icon", "image", "sprite", "gradient", "noise")
UNIT_PROPS = ("x", "y", "x2", "y2", "w", "h", "r", "size", "clip_x", "clip_y", "clip_w", "clip_h")
_HEADS = ("end", "start", "both")
_FITS = ("cover", "contain", "stretch")
_RANGE = {"opacity": (0, 1), "reveal": (0, 1), "scale": (-20, 20), "scale_x": (-20, 20), "scale_y": (-20, 20),
          "r": (0, None), "w": (0, None), "h": (0, None),
          "size": (1, C.VISUAL_SCENE_TEXT_SIZE_MAX), "stroke_width": (0, 4000), "frame": (0, None), "along": (0, 1), "blur": (0, 200),
          "tracking": (-0.5, 3), "clip_w": (0, None), "clip_h": (0, None)}
_STATIC_NUM = {"amount": (0, 1), "grain": (0.5, 64), "seed": (0, 1e6), "spread": (0.01, 10),
               "direction": (-3600, 3600), "leading": (0.6, 3)}
_EXAMPLE = ('{"width": 640, "height": 360, "duration": 2, "elements": [{"type": "circle", "id": "dot", "x": 80, '
            '"y": 180, "r": 24, "anchor": "centre", "animate": {"x": [[0, 80], [2, 560]]}}, {"type": "text", '
            '"x": "centre", "y": 40, "text": "Hello", "anchor": "top", "size": 28}]}')
_EXPR_EXAMPLE = '"x": "80 + 400*t/dur", "y": "180 + 40*sin(2*pi*t)"'


def _snake(k: Any) -> str:
    if isinstance(k, str):
        return _snake_str(k)
    return _snake_str(str(k or ""))


@functools.lru_cache(maxsize=4096)
def _snake_str(k: str) -> str:
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", k.strip())
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _close(word: str, options) -> str:
    from src.gallery.visuals.words import close
    return close(word, options, 0.72)


@dataclass
class Node:
    type: str
    props: Dict[str, Any]
    tracks: Dict[str, List[Tuple[float, Any, str]]]
    children: List["Node"]
    id: str = ""
    origin: Optional[Tuple[float, float]] = None
    live: Dict[str, Expr] = field(default_factory=dict)
    env: Dict[str, float] = field(default_factory=dict)
    tshift: float = 0.0
    along: Optional[Dict[str, Any]] = None
    path: str = ""
    times: Dict[str, List[float]] = field(default_factory=dict)

    def animated(self) -> bool:
        if self.props.get("_attach"):
            return True
        if self.tracks or self.live or self.along or self.props.get("_fx_live"):
            return True
        if self.type == "noise" and (self.props.get("fps") or 0) > 0:
            return True
        if self.type == "sprite" and self.props.get("_cells") != 1 and (self.props.get("fps") or 0) > 0 \
                and self.props.get("frame") is None:
            return True
        return any(c.animated() for c in self.children)


class _V:
    def __init__(self, dur: Optional[float] = None):
        self.errors: List[str] = []
        self.more = 0
        self.ignored: List[str] = []
        self.notes: List[str] = []
        self.count = 0
        self.env: Dict[str, float] = {"i": 0.0, "n": 1.0, "j": 0.0, "m": 1.0}
        self.dur = dur
        self.needs_dur: List[str] = []
        self.frame: Tuple[float, float] = tuple(float(a) for a in C_FRAME())
        self.quiet = False

    def unit(self, path: str, prop: str, val: Any, box: Optional[float] = None, frac: float = 0.0,
             nobox: str = U.OFFSCREEN_NO_BOX):
        """A position / size in the shared units (px, "NN%", words) -> px; other values as given."""
        if not U.is_unit(val):
            if (prop in UNIT_PROPS or prop == "width") and not self.quiet:
                note = U.fraction_note(path, val)
                if note and len(self.notes) < 12:
                    self.notes.append(note)
            return val
        try:
            if prop in ("w", "h", "r", "size", "clip_w", "clip_h", "width"):
                return U.length(val, "x" if prop in ("w", "clip_w", "width") else "y", self.frame, where=path)
            if prop in ("x2", "y2"):
                nobox = U.OFFSCREEN_POINT
            return U.position(val, "x" if prop in ("x", "x2", "clip_x") else "y", self.frame, where=path,
                              box=box, anchor_frac=frac, nobox=nobox)
        except U.UnitError as exc:
            self.err("", str(exc))
            return None

    @staticmethod
    def scale_word(prop: str, val: Any) -> Any:
        """Scale / scale_x / scale_y take the scale words (tiny 0.5 ... huge 1.7)."""
        if prop in ("scale", "scale_x", "scale_y") and isinstance(val, str) and _snake(val) in U.SCALE_WORDS:
            return U.SCALE_WORDS[_snake(val)]
        return val

    def err(self, path: str, msg: str):
        if len(self.errors) < 12:
            self.errors.append(f"{path}: {msg}" if path else msg)
        else:
            self.more += 1

    def _expr(self, path: str, v: str, live: bool):
        try:
            e = compile_expr(v, NAMES)
        except ExprError as exc:
            pos = ("; or, as a position, " + U.POSITION_HELP) if path.rsplit(".", 1)[-1] in ("x", "y", "x2", "y2", "cx", "cy") \
                else ""
            self.err(path, f"bad expression {v[:80]!r}: {exc}. Allowed: {help_text(NAMES)}. "
                           f"Example: {_EXPR_EXAMPLE}{pos}")
            return None
        if "t" in e.names and not live:
            self.err(path, f"{v[:80]!r} reads t, which is not allowed here (key times / values, sizes, fps are "
                           "fixed; use t in an element's own number, e.g. \"x\": \"80 + 400*t/dur\")")
            return None
        if "t" in e.names:
            if "dur" in e.names and self.dur is None:
                self.needs_dur.append(path)
            return e
        if "dur" in e.names and self.dur is None:
            self.err(path, "dur is the scene duration: set \"duration\" (seconds) to use it here")
            return None
        try:
            return e.eval({**self.env, "dur": self.dur or 0.0})
        except ExprError as exc:
            self.err(path, f"{v[:80]!r}: {exc}" + (f" (i={self.env['i']:g})" if "i" in e.names else ""))
            return None

    def num(self, path: str, v: Any, lo: Optional[float] = None, hi: Optional[float] = None, live: bool = False):
        """float (or Expr when ``live`` and it reads t); None after an error."""
        if isinstance(v, bool) or not isinstance(v, (int, float, str)):
            self.err(path, f"expected a number or a maths expression string, got {type(v).__name__}")
            return None
        if isinstance(v, str) and looks_like_expr(v):
            out = self._expr(path, v, live)
            if out is None or isinstance(out, Expr):
                return out
        else:
            try:
                out = float(str(v).strip().removesuffix("px").removesuffix("°").strip()) if isinstance(v, str) \
                    else float(v)
            except ValueError:
                self.err(path, f"expected a number, got {v!r}")
                return None
        if math.isnan(out) or math.isinf(out):
            self.err(path, "expected a finite number")
            return None
        if lo is not None and out < lo or hi is not None and out > hi:
            self.err(path, f"{out:g} is out of range ({lo:g} to {hi:g})" if hi is not None and lo is not None
                     else f"must be <= {hi:g}" if lo is None else f"must be >= {lo:g}")
            return None
        return out

    def colour(self, path: str, v: Any, allow_none: bool = True) -> Any:
        s = str(v or "").strip()
        low = s.lower().replace("-", "_")
        if allow_none and low in _NONE:
            return None
        low = {"series1": "s1", "series2": "s2", "series3": "s3", "series4": "s4", "series5": "s5",
               "series6": "s6", "series7": "s7", "series8": "s8", "background": "bg", "foreground": "text",
               "ink": "text", "primary": "accent", "secondary": "accent2"}.get(low, low)
        if low in TOKENS:
            return low
        if low in _NAMED:
            return _NAMED[low]
        if _HEX.match(s):
            return s.lower()
        self.err(path, f"unknown colour {s!r}: use a theme token ({', '.join(TOKENS)}), #rrggbb"
                       + (" or none" if allow_none else "") + _close(low, TOKENS + tuple(_NAMED)))
        return None


class _ScaledColour:
    """Live colour: a scale at an expression of t (evaluated per frame like a live number)."""
    __slots__ = ("src", "names", "expr", "fitted", "first")

    def __init__(self, expr: Expr, fitted, first: str):
        self.src, self.names, self.expr, self.fitted, self.first = expr.src, expr.names, expr, fitted, first

    def eval(self, env) -> str:
        return self.fitted.colour(self.expr.eval(env))


class _ScaledKey:
    """Track key of a scaled colour: tweens between keys of the same scale go through the value (colour from the
    scale each frame), not through the two colours."""
    __slots__ = ("fitted", "sig", "value")

    def __init__(self, fitted, sig: str, value: float):
        self.fitted, self.sig, self.value = fitted, sig, value

    def colour(self) -> str:
        return self.fitted.colour(self.value)

    def __eq__(self, other):
        return isinstance(other, _ScaledKey) and other.sig == self.sig and other.value == self.value

    def __hash__(self):
        return hash((self.sig, self.value))


def _scaled_colour(v: "_V", path: str, raw: Dict[str, Any], key: bool = False) -> Any:
    """{scale: palette | stops | {...}, value: number or expression, min (0), max (1), range fixed|log|symmetric,
    centre, reverse} -> '#rrggbb', or a live _ScaledColour when value reads t; ``key`` (track keys): a
    _ScaledKey (fixed value)."""
    from src.gallery.visuals import colourscale as CS
    low = {_snake(k): x for k, x in raw.items()}
    errs: List[str] = []
    scale = low.get("scale", low.get("palette"))
    if isinstance(scale, list) or isinstance(scale, dict) and scale.get("stops"):
        stops = scale if isinstance(scale, list) else scale["stops"]
        if any(not str(s[1] if isinstance(s, (list, tuple)) else s).startswith("#") for s in stops):
            v.err(path + ".scale", "scene scale stops take #rrggbb colours (or a palette name)")
            return None
    spec = CS.clean(scale, path=path + ".scale", errs=errs, min=low.get("min"), max=low.get("max"),
                    range=low.get("range"), centre=low.get("centre", low.get("center")), reverse=low.get("reverse"))
    for e in errs:
        where, _sep, msg = e.partition(": ")
        v.err(where, msg)
    if spec["mode"] in ("auto", "frame", "percentile"):
        spec = {**spec, "mode": "fixed"}
    lo = spec["min"] if spec["min"] is not None else (0.0 if spec["mode"] != "log" else 1.0)
    hi = spec["max"] if spec["max"] is not None else (1.0 if spec["mode"] != "log" else 10.0)
    if "value" not in low:
        v.err(path, 'colour from a scale needs value, e.g. {"scale": "viridis", "value": "0.5 + 0.5*sin(t)"}')
        return None
    val = v.num(path + ".value", low["value"], live=not key)
    if errs or val is None:
        return None
    try:
        fitted = CS.fit(spec, [[lo, hi]])
    except VisualError as exc:
        v.err(path, str(exc))
        return None
    if key:
        import json as _json
        sig = _json.dumps({k: x for k, x in spec.items() if k != "_clean"}, sort_keys=True, default=str) + f"{lo}:{hi}"
        return _ScaledKey(fitted, sig, float(val))
    if isinstance(val, Expr):
        try:
            first = fitted.colour(val.eval({**v.env, "t": 0.0, "dur": v.dur or 0.0}))
        except ExprError:
            first = fitted.colour(lo)
        return _ScaledColour(val, fitted, first)
    return fitted.colour(val)


def resolve_colour(p: Palette, c: Any) -> Optional[str]:
    if c is None:
        return None
    if c.startswith("#"):
        return rgb_hex(hex_rgb(c))
    if c.startswith("s") and c[1:].isdigit():
        return p.s(int(c[1:]) - 1)
    return getattr(p, c)


# ── validation ────────────────────────────────────────────────────────────

def _keys(v: _V, path: str, raw: Any) -> List[Tuple[float, Any, str]]:
    """[[t, value], ...] | [{t, value, ease}] | {"0": v, "1.5": v}."""
    if isinstance(raw, dict):
        raw = [[k, val] for k, val in raw.items()]
    if not isinstance(raw, list) or not raw:
        v.err(path, "expected a list of keys like [[0, 10], [1.5, 200]] (time in seconds, value)")
        return []
    from src.constants import VISUAL_SCENE_MAX_KEYS
    if len(raw) > VISUAL_SCENE_MAX_KEYS:
        v.err(path, f"too many keys ({len(raw)}, max {VISUAL_SCENE_MAX_KEYS}); for smooth motion use an "
                    f"expression ({_EXPR_EXAMPLE}) or along a path")
        return []
    out = []
    for i, key in enumerate(raw):
        kp = f"{path}[{i}]"
        ease = ""
        if isinstance(key, dict):
            low = {_snake(k): val for k, val in key.items()}
            t = low.get("t", low.get("at", low.get("time")))
            val = low.get("v", low.get("value", low.get("to")))
            ease = str(low.get("ease") or low.get("easing") or "")
        elif isinstance(key, (list, tuple)) and len(key) in (2, 3):
            t, val = key[0], key[1]
            ease = str(key[2]) if len(key) == 3 else ""
        else:
            v.err(kp, "a key is [time, value], [time, value, ease] or {\"t\": time, \"v\": value}")
            continue
        if t is None or val is None:
            v.err(kp, "a key needs a time (t) and a value (v)")
            continue
        tt = v.num(kp + ".t", t, 0)
        if ease and _snake(ease) not in EASINGS:
            v.err(kp + ".ease", f"unknown easing {ease!r}: one of {', '.join(EASINGS)}" + _close(_snake(ease),
                                                                                                  EASINGS))
        if tt is not None:
            out.append((tt, val, _snake(ease)))
    out.sort(key=lambda k: k[0])
    return out


def _track_values(v: _V, path: str, prop: str, keys, box=None) -> List[Tuple[float, Any, str]]:
    out = []
    for i, (t, val, ease) in enumerate(keys):
        kp = f"{path}[{i}]"
        if prop in COLOURS and isinstance(val, dict):
            sk = _scaled_colour(v, kp, val, key=True)
            if sk is not None:
                out.append((t, sk, ease))
        elif prop in COLOURS:
            out.append((t, v.colour(kp, val), ease))
        else:
            lo, hi = _RANGE.get(prop, (None, None))
            val = v.scale_word(prop, val)
            if prop in UNIT_PROPS:
                bx, fr = (box(prop) if box else (None, 0.0))
                val = v.unit(kp, prop, val, bx, fr)
                if val is None:
                    continue
            n = v.num(kp, val, lo, hi)
            if n is not None:
                out.append((t, n, ease))
    return out


def _track_props(etype: str, along: bool = False) -> Tuple[str, ...]:
    allowed = set(_COMMON) | set(SHAPES[etype])
    out = tuple(p for p in NUMERIC + COLOURS if p in allowed)
    return out + (("along",) if along else ())


def _along(v: _V, path: str, raw: Any) -> Optional[Dict[str, Any]]:
    """along: {d | points, start, end, ease, from, to, rotate, loop} -> sampler + timing."""
    if isinstance(raw, str):
        raw = {"d": raw}
    elif isinstance(raw, list):
        raw = {"points": raw}
    if not isinstance(raw, dict):
        v.err(path, 'expected {"d": "M 40 200 C 200 40 440 360 600 200", "rotate": true} or {"points": '
                    '[[x, y], ...]}')
        return None
    low = {_snake(k): val for k, val in raw.items()}
    d = low.get("d") or low.get("path")
    if not d and isinstance(low.get("points"), list):
        try:
            d = "M" + " L".join(f"{float(a)} {float(b)}" for a, b in low["points"])
            if low.get("closed"):
                d += " Z"
        except (TypeError, ValueError):
            v.err(path + ".points", "expected [[x, y], ...]")
            return None
    if not d:
        v.err(path, "needs d (SVG path data) or points [[x, y], ...]")
        return None
    try:
        subs = geom.parse(str(d))
    except geom.PathError as exc:
        v.err(path + ".d", f"{exc}. Commands: M L H V C S Q T A Z")
        return None
    out: Dict[str, Any] = {"sampler": geom.Sampler(subs), "d": str(d)[:20000]}
    out["start"] = v.num(path + ".start", low.get("start", 0), 0) or 0.0
    end = low.get("end", low.get("until"))
    if end is None and low.get("duration") is not None:
        dd = v.num(path + ".duration", low["duration"], 0)
        end = out["start"] + (dd or 0)
    out["end"] = None if end is None else v.num(path + ".end", end, 0)
    if out["end"] is not None and out["end"] <= out["start"]:
        v.err(path + ".end", f"must be after start ({out['start']:g}s)")
    out["from"] = v.num(path + ".from", low.get("from", 0), 0, 1) or 0.0
    to = v.num(path + ".to", low.get("to", 1), 0, 1)
    out["to"] = 1.0 if to is None else to
    ease = _snake(low.get("ease") or "linear")
    if ease not in EASINGS:
        v.err(path + ".ease", f"unknown easing {ease!r}: one of {', '.join(EASINGS)}")
        ease = "linear"
    out["ease"] = ease
    out["rotate"] = bool(low.get("rotate", low.get("orient", False)))
    loop = low.get("loop", False)
    out["loop"] = loop if isinstance(loop, bool) else int(v.num(path + ".loop", loop, 1, 10000) or 1)
    known = {"d", "path", "points", "closed", "start", "end", "until", "duration", "from", "to", "ease", "rotate",
             "orient", "loop"}
    v.ignored += [f"{path}.{k}" + _close(k, known) for k in low if k not in known]
    return out


def _frames_list(v: _V, path: str, raw: Any) -> Optional[List[int]]:
    """Sprite frame order: [3, 4, 5], [[0, 7]] / "0-7" ranges (inclusive)."""
    if isinstance(raw, str) and re.fullmatch(r"\s*\d+\s*-\s*\d+\s*", raw):
        a, b = (int(x) for x in raw.split("-"))
        raw = [[a, b]]
    if isinstance(raw, dict):
        raw = [[raw.get("from", raw.get("start", 0)), raw.get("to", raw.get("end", 0))]]
    if not isinstance(raw, list) or not raw:
        v.err(path, 'expected cell numbers [0, 1, 2, 3] or a range "0-7" (row by row, from 0)')
        return None
    out: List[int] = []
    for i, x in enumerate(raw):
        if isinstance(x, (list, tuple)) and len(x) == 2:
            a, b = v.num(f"{path}[{i}][0]", x[0], 0), v.num(f"{path}[{i}][1]", x[1], 0)
            if a is None or b is None:
                continue
            step = 1 if b >= a else -1
            out += list(range(int(a), int(b) + step, step))
        else:
            n = v.num(f"{path}[{i}]", x, 0)
            if n is not None:
                out.append(int(n))
    from src.constants import VISUAL_SCENE_MAX_SPRITE_CELLS
    if len(out) > VISUAL_SCENE_MAX_SPRITE_CELLS * 4:
        v.err(path, f"{len(out)} frames listed; max {VISUAL_SCENE_MAX_SPRITE_CELLS * 4}")
        return None
    return out or None


def _stops(v: _V, path: str, raw: Any) -> List[Tuple[float, Any, float]]:
    """Gradient stops: [colour, ...] (even) | [[pos 0-1, colour, opacity?], ...] | [{at, colour, opacity}]."""
    if not isinstance(raw, list) or len(raw) < 2:
        v.err(path, 'expected 2+ stops: ["#101820", "accent"] or [[0, "#000000", 0], [1, "#000000", 0.8]]')
        return []
    out = []
    for i, s in enumerate(raw):
        sp = f"{path}[{i}]"
        pos, col, op = None, None, 1.0
        if isinstance(s, dict):
            low = {_snake(k): x for k, x in s.items()}
            pos, col = low.get("at", low.get("pos", low.get("offset"))), low.get("colour", low.get("color"))
            op = low.get("opacity", low.get("alpha", 1.0))
        elif isinstance(s, (list, tuple)) and len(s) in (2, 3):
            pos, col = s[0], s[1]
            op = s[2] if len(s) == 3 else 1.0
        else:
            col = s
        p_ = i / (len(raw) - 1) if pos is None else v.num(sp + ".at", pos, 0, 1)
        o_ = v.num(sp + ".opacity", op, 0, 1)
        c_ = v.colour(sp, col, allow_none=True)
        if p_ is None or o_ is None:
            continue
        if c_ is None:
            c_, o_ = "bg", 0.0
        out.append((p_, c_, o_))
    out.sort(key=lambda x: x[0])
    return out


def _node(v: _V, raw: Any, path: str, depth: int) -> Optional[Node]:
    quiet_was = v.quiet
    try:
        return _build_node(v, raw, path, depth)
    finally:
        v.quiet = quiet_was


def _build_node(v: _V, raw: Any, path: str, depth: int) -> Optional[Node]:
    from src.constants import VISUAL_SCENE_MAX_DURATION, VISUAL_SCENE_MAX_NODES
    v.count += 1
    if v.count > VISUAL_SCENE_MAX_NODES:
        if v.count == VISUAL_SCENE_MAX_NODES + 1:
            v.err(path, f"over {VISUAL_SCENE_MAX_NODES} elements after repeats (memory guard); use fewer or "
                        "smaller repeats")
        return None
    if not isinstance(raw, dict):
        v.err(path, 'an element is an object like {"type": "rect", "x": 10, "y": 10, "w": 100, "h": 40}')
        return None
    path = str(raw.get("_path") or path)
    quiet_was = v.quiet
    v.quiet = quiet_was or str(raw.get("id") or "").startswith("_")
    low: Dict[str, Any] = {}
    for k, val in raw.items():
        if k == "_path":
            continue
        key = _snake(k)
        # Angle is rotate everywhere; on a gradient that is ambiguous, so it is refused
        if key == "angle" and _TYPE_ALIASES.get(_snake(raw.get("type", "")), _snake(raw.get("type", ""))) == "gradient":
            v.err(f"{path}.angle", GRADIENT_ANGLE_HELP)
            continue
        low[_ALIASES.get(key, key)] = val
    raw_type = _snake(low.pop("type", ""))
    etype = _TYPE_ALIASES.get(raw_type, raw_type)
    if etype in BOXED and "anchor" not in low and {_snake(k) for k in raw} & {"cx", "cy"}:
        low["anchor"] = "centre"
    if etype == "gradient":
        if raw_type == "radial_gradient" and "shape" not in low:
            low["shape"] = "radial"
    if "clip" in low:
        c = low.pop("clip")
        if isinstance(c, (list, tuple)) and len(c) == 4:
            for k, val in zip(CLIP, c):
                low.setdefault(k, val)
        elif isinstance(c, dict):
            for k in ("x", "y", "w", "h"):
                if k in c:
                    low.setdefault("clip_" + k, c[k])
        elif c not in (None, "", False):
            v.err(path + ".clip", "expected [x, y, w, h] (only the part inside shows; same coordinates as x, y)")
    if etype not in TYPES:
        near = _matches(etype, list(TYPES) + list(_TYPE_ALIASES), 1, 0.6)
        hint = f"; did you mean {_TYPE_ALIASES.get(near[0], near[0])!r}?" if near and etype else ""
        v.err(path + ".type", f"unknown element type {etype or '(missing)'!r}: one of {', '.join(TYPES)}" + hint)
        return None
    if etype in ("rect", "circle", "path") and "fill" not in low and "colour" in low:
        low["fill"] = low.pop("colour")
    if etype in ("line", "arrow") and "stroke" not in low and "colour" in low:
        low["stroke"] = low.pop("colour")
    if etype == "text" and "w" in low:
        low["width"] = low.pop("w")
    if etype == "icon" and "size" not in low and "w" in low:
        low["size"] = low.pop("w")
    if etype == "text" and "colour" not in low and "fill" in low:
        low["colour"] = low.pop("fill")
    if etype == "text" and low.get("text") in (None, "") and low.get("value") not in (None, ""):
        low["text"] = "{}"
    if etype == "icon" and "colour" not in low and "stroke" in low:
        low["colour"] = low.pop("stroke")
    if etype == "rect" and "r" not in low and "rx" in low:
        low["r"] = low.pop("rx")
    if etype == "repeat" and isinstance(low.get("children"), dict):
        low["children"] = [low["children"]]
    if etype == "path" and "d" not in low and isinstance(low.get("points"), list):
        pts = low.pop("points")
        try:
            low["d"] = "M" + " L".join(f"{float(a)} {float(b)}" for a, b in pts) + (
                " Z" if raw_type == "polygon" or low.pop("closed", False) else "")
        except (TypeError, ValueError):
            v.err(path + ".points", "expected [[x, y], ...]")
            return None
    spec = {**_COMMON, **SHAPES[etype]}
    spec.pop("anchor", None)
    props: Dict[str, Any] = {}
    live: Dict[str, Expr] = {}
    offscreen: Dict[str, Tuple[str, Any]] = {}
    for prop, default in spec.items():
        val = low.get(prop)
        p = f"{path}.{prop}"
        if val is None or val == "":
            if default is REQ:
                hint = {"repeat": ' (e.g. {"type": "repeat", "count": 5, "element": {"type": "circle", '
                                  '"x": "60 + 100*i", "y": 100, "r": 20}})',
                        "sprite": ' (Gallery image id or wiki path of the sheet)'}.get(etype, "")
                v.err(p, f"required for {etype}" + (hint if prop in ("children", "count", "ref") else ""))
            else:
                props[prop] = default
            continue
        if prop in COLOURS and isinstance(val, dict):
            out = _scaled_colour(v, p, val)
            if isinstance(out, _ScaledColour):
                live[prop] = out
                props[prop] = out.first
            else:
                props[prop] = out
        elif prop in COLOURS:
            props[prop] = v.colour(p, val)
        elif prop in NUMERIC:
            lo, hi = _RANGE.get(prop, (None, None))
            if prop in ("x", "y") and isinstance(val, str) and _snake(val) in U.OFFSCREEN:
                offscreen[prop] = (p, val)
                props[prop] = 0.0
                continue
            if prop in UNIT_PROPS:
                val = v.unit(p, prop, val)
                if val is None:
                    props[prop] = 0.0 if default in (REQ, None) else default
                    continue
            if prop == "z" and _snake(val) == C_ZGROUND():
                props["z"], props["_zg"] = 0.0, True
                continue
            val = v.scale_word(prop, val)
            out = v.num(p, val, lo, hi, live=True)
            if isinstance(out, Expr):
                live[prop] = out
                props[prop] = 0.0 if default in (REQ, None) else default
            else:
                props[prop] = out
        elif prop in _STATIC_NUM:
            lo, hi = _STATIC_NUM[prop]
            props[prop] = v.num(p, val, lo, hi)
        elif prop == "centre":
            props[prop] = _origin(v, p, val, etype)
        elif prop == "stops":
            props[prop] = _stops(v, p, val)
        elif prop == "shape":
            kd = _snake(val)
            if kd not in _GRADIENT_KINDS:
                v.err(p, f"one of {', '.join(_GRADIENT_KINDS)}")
            props[prop] = kd if kd in _GRADIENT_KINDS else "linear"
        elif prop == "blend":
            b = _snake(val)
            b = _BLEND_ALIASES.get(b, b)
            if b not in BLENDS:
                v.err(p, f"one of {', '.join(BLENDS)}" + _close(b, BLENDS))
            props[prop] = b if b in BLENDS else "normal"
        elif prop == "mono":
            props[prop] = bool(val) if not isinstance(val, str) else _snake(val) in ("true", "yes", "1")
        elif prop in ("head", "weight", "stagger", "decimals", "fps", "frame_w", "frame_h", "start"):
            lo, hi = {"weight": (100, 900), "stagger": (0, 60), "decimals": (0, 6), "fps": (0, 120),
                      "start": (0, VISUAL_SCENE_MAX_DURATION),
                      "frame_w": (1, None), "frame_h": (1, None)}.get(prop, (None, None))
            props[prop] = v.num(p, val, lo, hi)
        elif prop in ("cols", "rows", "count"):
            from src.constants import VISUAL_SCENE_MAX_SPRITE_CELLS, VISUAL_SCENE_REPEAT_MAX
            hi = VISUAL_SCENE_REPEAT_MAX if etype == "repeat" else VISUAL_SCENE_MAX_SPRITE_CELLS
            n = v.num(p, val, 0 if etype == "repeat" else 1, hi)
            props[prop] = None if n is None else int(n)
        elif prop == "frames":
            props[prop] = _frames_list(v, p, val)
        elif prop in ("flip_x", "flip_y", "smooth"):
            props[prop] = bool(val) if not isinstance(val, str) else _snake(val) in ("true", "yes", "1", "x")
        elif prop == "loop":
            if isinstance(val, bool):
                props[prop] = val
            else:
                n = v.num(p, val, 0, 10000)
                props[prop] = int(n) if n is not None else True
        elif prop in ("heads", "fit"):
            choices = {"heads": _HEADS, "fit": _FITS}[prop]
            c = _snake(val)
            if c not in choices:
                v.err(p, f"one of {', '.join(choices)}")
            props[prop] = c if c in choices else default
        elif prop == "font":
            f = _font_name(val, element=True)
            if f is None:
                v.err(p, f"one of {', '.join(FONTS + ('heading',))}")
            props[prop] = f
        elif prop == "width":
            props[prop] = v.num(p, v.unit(p, "width", val), 1)
        elif prop == "dash":
            if not isinstance(val, list) or not 1 <= len(val) <= 6:
                v.err(p, "expected a list like [6, 4] (dash, gap)")
            else:
                nums = [v.num(f"{p}[{i}]", n, 0.5, 200) for i, n in enumerate(val)]
                props[prop] = [n for n in nums if n is not None] or None
        elif prop == "text":
            props[prop] = T.clean(val, 600)
        elif prop == "d":
            try:
                subs = geom.parse(str(val))
            except geom.PathError as exc:
                v.err(p, f"{exc}. Commands: M L H V C S Q T A Z (lower case = relative)")
                subs = []
            props["_subs"] = subs
            props[prop] = str(val)[:20000]
        elif prop == "name":
            name = _snake(val).replace("_", "-")
            if not icons.has(name):
                close = [n for n in icons.names() if name and len(n) > 2 and (name in n or n in name)][:8]
                v.err(p, f"unknown icon {name!r}" + (f"; close: {', '.join(close)}" if close else
                                                     "; use app icon names such as mail, calendar, check, "
                                                     "search, settings, user, star, bell, file-text"))
            props[prop] = name
        elif prop == "ref":
            props[prop] = str(val).strip()[:400]
        elif prop == "children":
            if not isinstance(val, list):
                v.err(p, "expected a list of elements" if etype == "group" else
                      "expected an element object (or a list of them) to repeat")
                props[prop] = []
            elif depth >= _max_depth():
                v.err(p, f"groups / repeats nest at most {_max_depth()} deep")
                props[prop] = []
            else:
                props[prop] = val
    if etype == "sprite":
        _sprite_check(v, path, props)
    _anchor_props(v, path, etype, low, props)
    box_of = _box_fn(etype, props)
    for prop, (p, val) in offscreen.items():
        bx, fr = box_of(prop)
        got = v.unit(p, prop, val, bx, fr, nobox=_nobox(etype))
        props[prop] = got if got is not None else 0.0
    given_clip = [k for k in CLIP if low.get(k) not in (None, "")]
    if given_clip and len(given_clip) < 4:
        v.err(path + ".clip", "needs all of x, y, w, h: clip [x, y, w, h]")
    if etype == "noise" and low.get("blend") in (None, ""):
        props["blend"] = "soft_light"
    origin = _origin(v, path + ".origin", low.get("origin"), etype)
    fx_raw = low.get("effects", low.get("fx"))
    if fx_raw not in (None, "", [], False):
        from src.gallery.visuals import effects as FX
        fx_errs: List[str] = []
        stack = FX.stack_of(fx_raw, path + ".effects", "group" if etype in ("group", "repeat") else "element", fx_errs,
                            v.frame, v.notes)
        for e in fx_errs:
            v.err("", e)
        if stack:
            props["_fx"], props["_fx_live"], props["_fx_mb"] = stack, FX.is_live(stack), FX.motion_part(stack) is not None
    along = _along(v, path + ".along", low["along"]) if low.get("along") not in (None, "", {}) else None
    if isinstance(raw.get("_stack_layer"), str):
        props["_layer"] = raw["_stack_layer"]
    if raw.get("_ground_order") in ("rank", "feet"):
        props["_go"] = raw["_ground_order"]
    says = raw.get("_says")
    if isinstance(says, (list, tuple)) and len(says) == 2:
        props["_says"] = (str(says[0]), str(says[1]))
    if isinstance(raw.get("_item"), str):
        props["_item"] = raw["_item"]
    known = set(spec) | {"stack_layer", "ground_order", "anchor", "id", "origin", "animate", "ease", "_subs", "rx", "points", "closed", "along", "_path", "clip",
                         "effects", "fx", "attach", "_says", "_item", "says", "item"}
    if low.get("attach") not in (None, "", [], False):
        from src.gallery.visuals import attach as AT
        evs, a_errs = AT.parse(low["attach"], path + ".attach", None, str(low.get("id") or ""),
                               point_default="joint", frame=v.frame)
        for e in a_errs[:4]:
            v.err("", e)
        if evs:
            props["_attach"] = evs
            if evs[0].get("z") is not None and low.get("z") in (None, ""):
                props["z"] = float(evs[0]["z"])
    v.ignored += [f"{path}.{k}" + _close(k, known - {"_subs", "_path"}) for k in low if k not in known][:20]
    ease = _snake(low.get("ease") or "")
    if ease and ease not in EASINGS:
        v.err(path + ".ease", f"unknown easing {ease!r}: one of {', '.join(EASINGS)}" + _close(ease, EASINGS))
        ease = ""
    tracks: Dict[str, List] = {}
    anim = low.get("animate")
    if anim not in (None, "", {}, []):
        if not isinstance(anim, dict):
            v.err(path + ".animate", 'expected {prop: [[t, value], ...]}, e.g. {"x": [[0, 0], [1, 200]], '
                                     '"opacity": [[0, 0], [0.5, 1]]}')
        else:
            allowed = _track_props(etype, along is not None)
            anim = {_ALIASES.get(_snake(k), _snake(k)): val for k, val in anim.items()}
            track_ease = _snake(anim.pop("ease", "") or "") or ease
            if track_ease and track_ease not in EASINGS:
                v.err(path + ".animate.ease", f"unknown easing: one of {', '.join(EASINGS)}")
                track_ease = ""
            for prop, keys in anim.items():
                tp = f"{path}.animate.{prop}"
                if etype == "text" and prop == "fill":
                    prop = "colour"
                if prop not in allowed:
                    v.err(tp, f"{etype} cannot animate {prop!r}; it can animate {', '.join(allowed)}"
                          + _close(prop, allowed))
                    continue
                if prop in live:
                    v.err(tp, f"{prop} is already an expression of t; use either the expression or keys")
                    continue
                if isinstance(keys, str) and looks_like_expr(keys):
                    v.err(tp, f"animate takes keys, not maths: put the expression on the element itself, "
                              f"\"{prop}\": \"{keys[:60]}\" (outside animate)")
                    continue
                vals = _track_values(v, tp, prop, _keys(v, tp, keys), box_of)
                if vals:
                    tracks[prop] = [(t, val, e or track_ease) for t, val, e in vals]
    children: List[Node] = []
    v.quiet = quiet_was
    if etype == "group":
        for i, c in enumerate(props.get("children") or []):
            n = _node(v, c, f"{path}.children[{i}]", depth + 1)
            if n is not None:
                children.append(n)
    elif etype == "repeat":
        children = _repeat(v, path, props, depth)
        etype = "group"
    stagger = props.pop("stagger", 0.0) or 0.0
    if stagger:
        for k, c in enumerate(children):
            c.tshift += k * stagger
    props.pop("children", None)
    start = props.pop("start", 0.0) or 0.0
    if etype == "group":
        props.pop("count", None)
    return Node(etype, props, tracks, children, str(low.get("id") or "")[:60], origin, live, dict(v.env),
                float(start), along, path)


GRADIENT_ANGLE_HELP = ("angle is ambiguous on a gradient: direction = the way the colours run (degrees, + clockwise, "
                       "0 = left to right, 90 = top to bottom) or rotate = turns the whole box")
ANCHORS = {k: U.anchor_frac(k) for k in U.ANCHORS}
_ORIGIN_HELP = ('origin (pivot of rotate / scale; default the box centre) is a point of the element\'s own box (centre, '
                'top, bottom, left, right, top_left, top_right, bottom_left, bottom_right, baseline_left, baseline, '
                'baseline_right: a text\'s first-line baseline, else the bottom), xy (the placed x, y point), start / '
                'end on a line, [x, y] (a point in the parent\'s coordinates: px, "NN%" of the frame or position '
                'words) or {"anchor": "bottom", "dx": 0, "dy": -4} (dx / dy: px, "NNpx" or "NN%" of the frame)')


def _origin_axis(v: _V, path: str, raw: Any, axis: str = "x"):
    """One origin coordinate: a position in the parent's coordinates (px, "NN%" of the frame, a word)."""
    raw = v.unit(path, axis, raw)
    if raw is None:
        return None
    n = v.num(path, raw)
    return None if n is None else ("abs", n)


def _origin_offset(v: _V, path: str, raw: Any, axis: str) -> float:
    """Origin dx / dy: px, "NNpx" or "NN%" of the frame (width for dx, height for dy)."""
    if U.is_offset(raw):
        try:
            return U.offset(raw, axis, v.frame, where=path)
        except U.UnitError as exc:
            v.err("", str(exc))
            return 0.0
    if isinstance(raw, str) and _snake(raw) in (U.WORDS_X if axis == "x" else U.WORDS_Y):
        v.err(path, f"{raw!r} names a place; {U.OFFSET_HELP}")
        return 0.0
    return v.num(path, raw) or 0.0


def _origin(v: _V, path: str, raw: Any, etype: str):
    """Pivot spec -> None (box centre) | ((kind_x, val_x), (kind_y, val_y), dx, dy); kinds abs | frac | xy | end."""
    if raw in (None, "", {}, []):
        return None
    dx = dy = 0.0
    if isinstance(raw, dict):
        low = {_snake(k): x for k, x in raw.items()}
        dx, dy = (_origin_offset(v, f"{path}.{k}", low.get(k, 0), axis) for k, axis in (("dx", "x"), ("dy", "y")))
        at = low.get("at")
        unknown = [k for k in low if k not in ("anchor", "dx", "dy", "at")]
        if unknown:
            v.err(path, f"unknown key {unknown[0]!r}: " + _ORIGIN_HELP)
            return None
        if at is not None:
            raw = at
        else:
            raw = low.get("anchor", "xy")
    if isinstance(raw, str):
        name = _snake(raw)
        if name == "xy" or name == "start" and etype in ("line", "arrow"):
            return (("xy", 0.0), ("xy", 0.0), dx, dy)
        if name == "end" and etype in ("line", "arrow"):
            return (("end", 0.0), ("end", 0.0), dx, dy)
        if name in ANCHORS:
            fx, fy = ANCHORS[name]
            if etype == "text" and U.ANCHORS[name][1] is None:
                return (("frac", fx), ("base", 0.0), dx, dy)
            return (("frac", fx), ("frac", fy), dx, dy)
        v.err(path, f"unknown anchor {raw!r}" + _close(name, tuple(ANCHORS) + ("xy",)) + ". " + _ORIGIN_HELP)
        return None
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        ax, ay = _origin_axis(v, path + "[0]", raw[0], "x"), _origin_axis(v, path + "[1]", raw[1], "y")
        return None if ax is None or ay is None else (ax, ay, dx, dy)
    v.err(path, _ORIGIN_HELP)
    return None


def _anchor_props(v: _V, path: str, etype: str, low: Dict[str, Any], props: Dict[str, Any]) -> None:
    """``anchor`` (units.py words) -> text side / vertical, or the box fraction other kinds shift by at draw time
    (``_props``); ``valign`` / ``align`` are refused with the anchor words."""
    for gone in ("valign", "align", "text_anchor"):
        if gone in low:
            v.err(f"{path}.{gone}", f"{gone} is not a key: x, y are the anchor point of the text block; "
                                    + U.ANCHOR_HELP)
    raw = low.get("anchor")
    if etype not in BOXED:
        if raw not in (None, ""):
            v.err(path + ".anchor", f"a {etype} is placed by its own points (x, y{', x2, y2' if etype in ('line', 'arrow') else ''}); "
                                    "anchor works on rect, circle, text, icon, image, sprite, gradient, noise")
        return
    try:
        word = U.anchor(raw, where=path + ".anchor")
    except U.UnitError as exc:
        v.err("", str(exc))
        word = "top_left"
    props["_anchor"] = word
    if etype == "text":
        props["anchor"], props["valign"] = U.text_anchor(word)
    else:
        props["_anc"] = U.anchor_frac(word)


def _nobox(etype: str) -> str:
    """Why an element kind has no fixed box (an offscreen word's refusal says it)."""
    if etype == "text":
        return "a text's box is measured when it is drawn (no fixed w / h)"
    if etype in ("line", "arrow", "path", "group", "repeat"):
        return f"a {etype} is placed by its own points, not a box"
    return U.OFFSCREEN_NO_BOX


def _box_fn(etype: str, props: Dict[str, Any]):
    """prop -> (static box size on that axis or None, anchor fraction) for offscreen words."""
    def size(axis: str) -> Optional[float]:
        try:
            if etype == "circle":
                return 2.0 * float(props["r"])
            if etype == "icon":
                return float(props["size"])
            if etype in ("rect", "image", "gradient", "noise", "sprite"):
                val = props.get("w" if axis == "x" else "h")
                return None if val is None else float(val)
        except (TypeError, ValueError, KeyError):
            return None
        return None

    def box(prop: str):
        axis = "x" if prop in ("x", "x2", "clip_x") else "y"
        fx, fy = props.get("_anc") or (0.0, 0.0)
        return size(axis), (fx if axis == "x" else fy)
    return box


def _max_depth() -> int:
    from src.constants import VISUAL_SCENE_MAX_DEPTH
    return VISUAL_SCENE_MAX_DEPTH


def _repeat(v: _V, path: str, props: Dict[str, Any], depth: int) -> List[Node]:
    count = props.get("count") or 0
    tpls = props.get("children") or []
    saved = dict(v.env)
    out: List[Node] = []
    for i in range(count):
        v.env = {"i": float(i), "n": float(count), "j": saved["i"], "m": saved["n"]}
        before = len(v.errors) + v.more
        for q, tpl in enumerate(tpls):
            n = _node(v, tpl, f"{path}.element" + (f"[{q}]" if len(tpls) > 1 else ""), depth + 1)
            if n is not None:
                if n.id:
                    n.id = f"{n.id}-{i}"
                out.append(n)
        if len(v.errors) + v.more > before:
            v.errors[-1] += f" (at i={i})" if not v.errors[-1].endswith(")") else ""
            break
    v.env = saved
    return out


def _sprite_check(v: _V, path: str, props: Dict[str, Any]):
    from src.constants import VISUAL_SCENE_SPRITE_FPS
    if props.get("fps") is None:
        props["fps"] = float(VISUAL_SCENE_SPRITE_FPS)
    cells = None
    if props.get("cols") and props.get("rows"):
        cells = props["cols"] * props["rows"]
    if props.get("count"):
        cells = props["count"] if cells is None else min(cells, props["count"])
    order = props.get("frames")
    if order and cells is not None and max(order) >= cells:
        v.err(path + ".frames", f"cell {max(order)} is past the sheet's {cells} cells (numbered from 0, row by row)")
    props["_cells"] = len(order) if order else cells
    if not any(props.get(k) for k in ("cols", "rows", "frame_w", "frame_h")):
        v.err(path, 'say how to slice the sheet: cols and rows (e.g. "cols": 8, "rows": 1) or frame_w / frame_h '
                    '(cell size in sheet pixels)')


def _apply_keyframes(v: _V, raw: Any, nodes: List[Node]):
    """Scene ``keyframes``: [{t, id, prop: value, ease?}] merged into element tracks (scene time)."""
    if raw in (None, "", []):
        return
    if not isinstance(raw, list):
        v.err("keyframes", 'expected a list like [{"t": 0, "id": "box", "x": 10}, {"t": 1, "id": "box", "x": 300}]')
        return
    by_id: Dict[str, Tuple[Node, float]] = {}

    def walk(ns, shift):
        for n in ns:
            s = shift + n.tshift
            if n.id:
                by_id[n.id] = (n, s)
            walk(n.children, s)
    walk(nodes, 0.0)
    for i, kf in enumerate(raw):
        p = f"keyframes[{i}]"
        if not isinstance(kf, dict):
            v.err(p, "expected {t, id, prop: value}")
            continue
        low = {_ALIASES.get(_snake(k), _snake(k)): val for k, val in kf.items()}
        t = v.num(p + ".t", low.pop("t", low.pop("at", low.pop("time", None))), 0) if any(
            k in low for k in ("t", "at", "time")) else None
        target = str(low.pop("id", low.pop("target", "")) or "")
        ease = _snake(low.pop("ease", "") or "")
        if t is None:
            v.err(p, "needs t (seconds)")
            continue
        hit = by_id.get(target)
        if hit is None:
            v.err(p + ".id", f"no element with id {target!r}" + (
                _close(target, by_id) + f"; ids: {', '.join(list(by_id)[:12])}" if by_id else "; give elements an id"))
            continue
        node, shift = hit
        allowed = _track_props(node.type, node.along is not None)
        for prop, val in low.items():
            if node.type == "text" and prop == "fill":
                prop = "colour"
            if prop not in allowed:
                v.err(f"{p}.{prop}", f"{node.type} cannot animate {prop!r}; it can animate {', '.join(allowed)}"
                      + _close(prop, allowed))
                continue
            vals = _track_values(v, f"{p}.{prop}", prop, [(t - shift, val, ease)])
            if vals:
                node.tracks.setdefault(prop, []).extend(vals)
                node.tracks[prop].sort(key=lambda k: k[0])


def _sprite_cycle(n: Node) -> float:
    pr = n.props
    if n.type != "sprite" or not pr.get("_cells") or not pr.get("fps") or pr.get("frame") is not None:
        return 0.0
    loop = pr.get("loop", True)
    plays = 1 if loop is True or loop is False else max(1, int(loop))
    return pr["_cells"] * plays / pr["fps"]


def _last_key(nodes: List[Node]) -> float:
    out = 0.0
    for n in nodes:
        own = 0.0
        for keys in n.tracks.values():
            own = max(own, keys[-1][0])
        if n.along:
            own = max(own, n.along["end"] or 0.0, n.along["start"])
        own = max(own, _sprite_cycle(n), _last_key(n.children))
        out = max(out, own + n.tshift)
    return out


def _unknown_length(nodes: List[Node]) -> List[str]:
    """Paths of motion with no length of its own (t-expressions, along without end, sprites without a count)."""
    out = []
    for n in nodes:
        if n.live:
            out.append(f"{n.path}.{next(iter(n.live))}")
        if n.along and n.along["end"] is None and "along" not in n.tracks:
            out.append(n.path + ".along")
        if n.type == "sprite" and n.animated() and not _sprite_cycle(n) and "frame" not in n.tracks:
            out.append(n.path)
        out += _unknown_length(n.children)
    return out


def _walk(nodes: List[Node]):
    for n in nodes:
        yield n
        yield from _walk(n.children)


def _finish(nodes: List[Node]):
    for n in _walk(nodes):
        for prop in [p for p, keys in n.tracks.items() if all(k[1] == keys[0][1] for k in keys)]:
            n.props[prop] = n.tracks.pop(prop)[0][1]
            if isinstance(n.props[prop], _ScaledKey):
                n.props[prop] = n.props[prop].colour()
        n.times = {prop: [k[0] for k in keys] for prop, keys in n.tracks.items()}
    _freeze_ground(nodes)
    _sort_static_z(nodes)


def _has_picture(n: Node) -> bool:
    """An image / sprite in it (z "ground" waits for the loaded picture)."""
    return any(c.type in ("image", "sprite") for c in _walk([n]))


def _freeze_ground(nodes: List[Node], r: Optional["_R"] = None) -> None:
    """Z "ground" on siblings that never move becomes their fixed visible bottom edge (static order, SVG friendly);
    a moving one keeps the per-frame sort. ``r`` None = validation: siblings with a picture wait for the
    render (``r`` with the pictures loaded: their transparent margin does not count)."""
    ground = [c for c in nodes if c.props.get("_zg")]
    still = bool(ground) and not any(c.animated() for c in ground)
    if still and r is None and any(map(_has_picture, ground)):
        for c in ground:
            c.props["_zg_wait"] = True
        still = False
    if still:
        rr = r or _R({"duration": 0.0}, None, {}, 1.0)
        try:
            vals = []
            for c in ground:
                b = _node_bbox(c, rr, 0.0, pad=False, visible=True)
                vals.append(b[3] if b else 0.0)
        except Exception:  # noqa: BLE001
            vals = None
        if vals is not None:
            for c, z in zip(ground, vals):
                c.props["z"] = float(z)
                c.props.pop("_zg", None)
                c.props["_zg_frozen"] = True
    for c in nodes:
        if c.children:
            _freeze_ground(c.children, r)


_PICTURE_KEYS = ("image", "ref", "src", "id", "generate")


def _is_picture(raw: Any) -> bool:
    """A background that is a picture: {image | generate: ...} or a string that is no colour (Gallery id / path)."""
    if isinstance(raw, dict):
        return any(k in raw for k in _PICTURE_KEYS)
    if not isinstance(raw, str) or not raw.strip():
        return False
    s = raw.strip()
    low = s.lower().replace("-", "_")
    if low in _NONE or low in TOKENS or low in _NAMED or _HEX.match(s) or low in (
            "background", "foreground", "ink", "primary", "secondary") or re.match(r"^series[1-8]$", low):
        return False
    return "/" in s or "." in s or bool(re.match(r"^[0-9a-f-]{16,}$", low))


def _background_picture(v: "_V", raw: Any, W: int, H: int) -> List[Dict[str, Any]]:
    """Picture background -> elements under the scene's own: image (fit cover), optional blur, slow zoom, and a
    dim layer for legible text. {image, fit, blur, opacity, dim (0-1), dim_colour, zoom (scale gained over the
    scene, e.g. 0.06)}."""
    spec = {"image": raw} if isinstance(raw, str) else {_snake(k): x for k, x in raw.items()}
    ref = next((spec[k] for k in _PICTURE_KEYS if k != "generate" and isinstance(spec.get(k), str)
                and spec[k].strip()), None)
    if ref is None:
        v.err("background", 'a picture background needs image (Gallery image id or wiki path), e.g. '
                            '{"image": "Attachments/sky.png", "dim": 0.4}; {"generate": "prompt"} is turned into '
                            'an image id by the make tool before the scene is read')
        return []
    img: Dict[str, Any] = {"type": "image", "ref": ref, "x": 0, "y": 0, "w": W, "h": H,
                           "fit": spec.get("fit") or "cover", "_path": "background"}
    for k in ("blur", "opacity"):
        if spec.get(k) not in (None, ""):
            img[k] = spec[k]
    zoom = v.num("background.zoom", spec.get("zoom"), 0, 1) if spec.get("zoom") not in (None, "") else None
    if zoom:
        img["scale"] = f"1 + {zoom:g}*t/max(dur, 0.01)"
    out = [img]
    dim = v.num("background.dim", spec.get("dim"), 0, 1) if spec.get("dim") not in (None, "") else None
    if dim:
        out.append({"type": "rect", "x": 0, "y": 0, "w": W, "h": H, "fill": spec.get("dim_colour") or "#000000",
                    "opacity": dim, "_path": "background.dim"})
    return out


def background_elements(raw: Any, W: float, H: float, colour: Any = "bg") -> List[Dict[str, Any]]:
    """A scene's ``background`` as plain elements, for drawing a scene inside another (a colour: one full-frame
    rect; a picture: ``colour`` under its image and dim layers; none: nothing)."""
    if _is_picture(raw):
        under = [] if str(colour or "").strip().lower() in _NONE else [
            {"type": "rect", "x": 0, "y": 0, "w": W, "h": H, "fill": colour}]
        return under + [{k: x for k, x in e.items() if k != "_path"} for e in _background_picture(_V(), raw, W, H)]
    if raw is None or str(raw).strip().lower() in _NONE:
        return []
    return [{"type": "rect", "x": 0, "y": 0, "w": W, "h": H, "fill": raw}]


def validate(fields: Any) -> Dict[str, Any]:
    """Clean scene dict or VisualError (paths + fixes, then the reference)."""
    from src import constants as c
    if isinstance(fields, dict) and fields.get("_clean") is True and "nodes" in fields:
        return fields
    from src.gallery.visuals import staging
    from src.gallery.visuals import effects as FX
    from src.gallery.visuals import layering
    if isinstance(fields, dict) and U.version(fields) < c.VISUAL_UNITS_VERSION and "units" in fields:
        fields = U.upgrade_scene(fields)
    fields, unit_errs = U.resolve_scene(fields)
    if unit_errs:
        from src.gallery.visuals.library_refs import route_label
        raise VisualError(f"Invalid {route_label(fields)}:\n- " + "\n- ".join(unit_errs[:12]))
    rel_pairs = _relation_pairs(fields)
    fields = layering.expand(fields)
    fields, eff_notes = FX.prepass(fields)
    fields = staging.expand(fields)
    src = fields
    if isinstance(fields, dict) and isinstance(fields.get("scene"), dict):
        fields = {**{k: val for k, val in fields.items() if k != "scene"}, **fields["scene"]}
    if not isinstance(fields, dict):
        raise VisualError("scene must be a JSON object. Example: " + _EXAMPLE)
    notes: List[str] = []
    from src.gallery.visuals import storyboard
    if storyboard.is_storyboard(fields):
        fields, notes = storyboard.compile_states(fields)
    from src.gallery.visuals import motion_fx
    fields, fx_notes = motion_fx.expand(fields)
    notes = list(notes) + fx_notes
    low = {_snake(k): val for k, val in fields.items()}
    pre = _V()
    dur_raw = None
    if low.get("duration") not in (None, ""):
        dur_raw = pre.num("duration", low.get("duration"), 0, c.VISUAL_SCENE_MAX_DURATION)
    v = _V(dur_raw)
    v.quiet = bool(fields.get("_compiled"))
    v.errors += pre.errors
    v.notes += notes + eff_notes
    if "frames" in low and "elements" not in low:
        v.err("frames", "a scene has no frames list: animate elements with animate tracks, expressions of t, "
                        "along or keyframes (frame-by-frame drawings: use svg with frames)")
    dw, dh = c.VISUAL_SCENE_DEFAULT_SIZE
    width = v.num("width", low.get("width", dw), c.VISUAL_SCENE_MIN_SIDE, c.VISUAL_SCENE_MAX_SIDE) or dw
    height = v.num("height", low.get("height", dh), c.VISUAL_SCENE_MIN_SIDE, c.VISUAL_SCENE_MAX_SIDE) or dh
    width, height = int(round(width)), int(round(height))
    v.frame = (float(width), float(height))
    if width * height > c.VISUAL_SCENE_MAX_PIXELS:
        v.err("width", f"{width}x{height} is over {c.VISUAL_SCENE_MAX_PIXELS} pixels; make it smaller")
    bg_raw = low.get("background", low.get("bg", "bg"))
    bg_els: List[Dict[str, Any]] = []
    if _is_picture(bg_raw):
        bg_els, bg_raw = _background_picture(v, bg_raw, width, height), low.get("background_colour", "bg")
    background = v.colour("background", bg_raw, allow_none=True)
    transparent = background is None and str(bg_raw or "").strip().lower() in _NONE
    background = background or "bg"
    raw_els = low.get("elements")
    if not isinstance(raw_els, list) or not raw_els:
        v.err("elements", "required: a list of elements. Example: " + _EXAMPLE)
        raw_els = []
    raw_els = bg_els + raw_els
    nodes = [n for n in (_node(v, e, f"elements[{i}]", 0) for i, e in enumerate(raw_els)) if n is not None]
    _apply_keyframes(v, low.get("keyframes"), nodes)
    _attach_check(v, nodes)
    fps = v.num("fps", low.get("fps", c.VISUAL_SCENE_DEFAULT_FPS), 1, c.VISUAL_SCENE_MAX_FPS) \
        or c.VISUAL_SCENE_DEFAULT_FPS
    last = _last_key(nodes)
    if dur_raw is None:
        duration = last
        open_ended = _unknown_length(nodes)
        if duration <= 0 and open_ended:
            v.err("duration", f"set duration (seconds): {open_ended[0]} moves with time but has no end of its own")
        if v.needs_dur and duration <= 0:
            v.err(v.needs_dur[0], "reads dur: set \"duration\" (seconds)")
    else:
        duration = dur_raw
        if last > duration + 1e-6 and not fields.get("_duration_exact"):
            if last - duration >= 1.0 / max(1e-6, float(fps)):
                v.notes.append(f"duration raised from {duration:g}s to {last:g}s (last key)")
            duration = last
    if duration > c.VISUAL_SCENE_MAX_DURATION:
        v.err("duration", f"{duration:g}s is over {c.VISUAL_SCENE_MAX_DURATION:g}s; shorten it or move keys earlier")
    animated = duration > 0 and (any(n.animated() for n in nodes)
                                 or FX.is_live(fields.get("_post")))
    frames = max(2, int(round(duration * fps))) if animated else 1
    if frames > c.VISUAL_SCENE_MAX_FRAMES:
        v.err("fps", f"{frames} frames (duration {duration:g}s x {fps:g} fps) is over {c.VISUAL_SCENE_MAX_FRAMES}; "
                     "lower fps or duration")
    loop = low.get("loop", True)
    if not isinstance(loop, bool):
        n = v.num("loop", loop, 0, 1000)
        loop = int(n) if n is not None else True
    walked = list(_walk(nodes))
    refs = sorted({n.props["ref"] for n in walked if n.type in ("image", "sprite") and n.props.get("ref")})
    sprite_refs = sorted({n.props["ref"] for n in walked if n.type == "sprite" and n.props.get("ref")})
    if len(refs) > c.VISUAL_SCENE_MAX_IMAGES:
        v.err("elements", f"{len(refs)} different images / sprite sheets; max {c.VISUAL_SCENE_MAX_IMAGES}")
    font = _font_name(low.get("font")) if low.get("font") not in (None, "") else None
    if low.get("font") not in (None, "") and font is None:
        v.err("font", f"one of {', '.join(FONTS)} (default: the Visuals font setting, the app theme's)")
    if v.errors:
        more = f"\n- ... and {v.more} more" if v.more else ""
        from src.gallery.visuals.library_refs import reference, route_label
        raise VisualError(f"Invalid {route_label(fields)}:\n- " + "\n- ".join(v.errors) + more
                          + reference("scene", describe(full=False)))
    _finish(nodes)
    known = {"width", "height", "background", "bg", "elements", "keyframes", "fps", "duration", "loop", "title",
             "alt", "font", "theme", "style", "frames", "scene", "format", "note", "_defaults", "_images",
             "background_colour", "poster", "staged", "post", "staging_notes", "sounds",
             "layered", "layer_notes", "units", "unit_notes", "compiled", "tie_ids", "tie_ground", "scenery_ids",
             "alt_timed", "route", "duration_exact"}
    v.ignored = [k + _close(_snake(k), known) for k in fields if _snake(k) not in known] + v.ignored
    poster = None
    if low.get("poster") not in (None, ""):
        poster = v.num("poster", low.get("poster"), 0, max(duration, 0.0))
    rich = any(n.type in ("noise", "gradient", "image") or (n.props.get("blur") or 0) > 0 or "blur" in n.tracks
               for n in walked)
    stacking = stacking_order(nodes, float(duration)) if (fields.get("_layered") or _orders(nodes)) else ""
    if stacking:
        v.notes.append(stacking)
    tie_ids = fields.get("_tie_ids")
    if tie_ids is not None or not fields.get("_compiled"):
        v.notes += tie_notes(nodes, float(duration), rel_pairs | {frozenset((a, b)) for a in fields.get("_tie_ground") or []
                                                                  for b in fields.get("_tie_ground") or [] if a != b}
                             | {frozenset(p) for p in fields.get("_tie_pairs") or [] if len(p) == 2},
                             None if tie_ids is None else set(tie_ids),
                             "list order" if tie_ids is None else "the cast order")
    return {"_clean": True, "width": width, "height": height, "background": background, "transparent": transparent,
            "rich": rich, "poster": poster,
            "nodes": nodes, "fps": fps, "duration": float(duration), "frames": frames, "loop": loop, "font": font,
            "refs": refs, "sprite_refs": sprite_refs, "count": len(walked),
            "title": T.clean(low.get("title") or "", 200), "alt": T.clean(low.get("alt") or "", 400),
            "_ignored": v.ignored[:20], "_notes": list(fields.get("_unit_notes") or []) + v.notes + list(fields.get("_staging_notes") or []) + list(fields.get("_layer_notes") or []),
            "_src": src,
            "post": fields.get("_post") or None, "sounds": fields.get("_sounds") or None,
            "stacking": stacking,
            "cast": list(tie_ids or []), "alt_timed": bool(fields.get("_alt_timed")),
            "scenery": [str(x) for x in fields.get("_scenery_ids") or []]}


def describe(full: bool = True) -> str:
    """Model-facing reference (about=scene); ``full`` False = without the engine guide (validation errors)."""
    from src import constants as c
    w, h = c.VISUAL_SCENE_DEFAULT_SIZE
    return "\n".join([
        "scene: your own drawing, still or animated (concept / help animations; never a fake app screenshot).",
        f"  width, height: px (default {w}x{h}, {c.VISUAL_SCENE_MIN_SIDE}-{c.VISUAL_SCENE_MAX_SIDE}); "
        "background: colour, none (transparent) or a picture (Gallery id / wiki path, or {image, fit, dim 0-1, "
        "blur, zoom (slow push-in, e.g. 0.06)}; {\"generate\": \"prompt\"} makes one with the image model when "
        "image generation is on: photographic backdrops / textures, not shapes you can draw); font: " + "|".join(FONTS) + " (default: the Visuals setting, "
        "normally the app theme font); title; alt (describe it)",
        "  elements required. Depth: layer background|midground (default)|foreground|top or a declared one; inside "
        "a layer z = absolute depth (a number: higher = in front, whatever the list order; \"ground\" = by its "
        "visible bottom (lowest drawn part), lower on screen = in front); same z: above / below \"<id>\", then list order (later on top); "
        "front / back true (about=layers). " + U.DRAW_ORDER_HELP + " The result names the final order per layer. "
        "Every element: type, id?, x, y ((0, 0) = top-left, +y down; a number = px, \"NN%\" = percent of the "
        "frame, or words: x left_edge|left|centre|right|right_edge, y top_edge|top|middle|bottom|bottom_edge, "
        "offscreen_left|right|top|bottom), anchor (which point of the box x, y are: top_left (default)|top|"
        "top_right|left|centre|right|bottom_left|bottom|bottom_right|baseline_left|baseline|baseline_right), "
        "opacity 0-1, scale, scale_x, scale_y (multipliers -20..20 or tiny|small|medium|large|huge; negative "
        "mirrors), rotate (degrees, + clockwise), origin (pivot, "
        "default the box centre: see Pivots), z, animate?, along?, blur (px, soft focus / "
        "glow), blend normal|add|screen|multiply|soft_light (add / screen a blurred copy = glow), clip [x, y, w, h] "
        "(only that part shows: masked reveals; animate clip_w etc. for wipes)",
        "  rect: x, y, w*, h* (px, \"NN%\" or full|three_quarters|two_thirds|half|third|quarter|fifth|tenth of the "
        "frame), r (corner), fill (default surface), stroke, stroke_width",
        "  circle: x, y, r* (anchor centre, or cx, cy: x, y = the centre), fill (default accent), stroke, stroke_width",
        "  line / arrow: x, y -> x2*, y2*, stroke, stroke_width, dash [6, 4], reveal 0-1 (draws on); "
        "arrow: heads end|start|both, head (size)",
        "  path: d* (SVG path: M L H V C S Q T A Z) or points [[x, y], ...] (px, \"NN%\" or words), offset by x, y; "
        "fill, stroke, "
        "stroke_width, reveal (stroke draws on, fill at 1)",
        "  text: text*, x, y = the anchor point of the words' block (lines align to the anchor's side; baseline_* = "
        "the first line's baseline), size (16; px or \"NN%\" of the frame height), "
        "weight 100-900, colour (default text), w (wrap width), reveal (types it out), "
        "font (any scene font or heading = the theme's heading face), tracking (letter spacing, em: 0.3 = wide "
        "caps; animatable), leading (line height, 1.4); "
        "value (number / expression) + decimals: shown in place of {} in text (counters: \"value\": \"100*t/dur\", "
        "\"text\": \"{}%\")",
        "  icon: name* (app icons: mail, calendar, check, search, settings, user, star, bell, file-text, ...), "
        "x, y, size (24), colour, stroke_width",
        "  image: ref* (Gallery image id or wiki file path), x, y, w*, h*, fit cover|contain|stretch, r",
        "  sprite: ref* (sprite sheet: Gallery id or wiki path), slice by cols + rows or frame_w + frame_h "
        "(sheet px), count (cells used), frames [cells] or \"0-7\" (row by row from 0; default all), fps "
        f"(default {c.VISUAL_SCENE_SPRITE_FPS}), loop, or animate frame (cell number into frames); x, y, "
        "w, h (default cell size), flip_x, flip_y, smooth (false = pixel art)",
        "  gradient: x, y, w*, h*, stops* ([colour, ...] or [[at 0-1, colour, opacity 0-1], ...]), shape "
        "linear|radial, direction (linear: degrees the colours run, + clockwise, 0 = left to right, 90 = top to "
        "bottom, default), centre (radial: as origin, an anchor word of its box (default centre), [x, y] in the "
        "parent or {anchor, dx, dy}), spread, r (corner; w/2 = circle): skies, vignettes, light sweeps; angle is "
        "refused here (say direction or rotate)",
        "  noise: x, y, w*, h*, amount (0.12), grain (px, 1.5), fps (new pattern per second, 12; 0 = still), "
        "colour, seed: film grain (blend soft_light by default)",
        "  group: children* (coordinates relative to the group's x, y); moves / fades / turns / scales them "
        f"together, nests {c.VISUAL_SCENE_MAX_DEPTH} deep (joints: see Hierarchy); stagger s: child k starts k*s "
        "seconds later; start s: the group's own clock (its keys, its children's t) starts s seconds into the "
        "scene (a scene within the scene)",
        "  repeat: count*, element* (or a list): copies with i = 0..count-1 and n = count in its expressions "
        "(nested repeat: outer index j, count m); stagger s delays copy i by i*s; ids get -i",
        "  colours: theme tokens " + ", ".join(TOKENS) + " (follow dark / light), #rrggbb, none; or from a data "
        "scale: {scale: palette (viridis, magma, coolwarm, ...) | {stops: [#rrggbb, ...]}, value: number or "
        "expression (e.g. \"0.5 + 0.5*sin(t)\", \"i/n\"), min (0), max (1), range fixed|log|symmetric}",
        "Numbers may be maths strings: numbers, t (seconds, element's own time), dur (duration), i, n, j, m, "
        "+ - * / ^ %, sin cos tan asin acos atan atan2 abs min max lerp clamp floor ceil round sqrt exp log sign, "
        "rand(x) (repeatable 0-1: flicker / jitter, e.g. rand(floor(t*12))), noise(x) (smooth -1..1 wobble), "
        f"pi, tau. A number reading t moves every frame ({_EXPR_EXAMPLE}); key times / values may use i, n, dur.",
        "Animation (omit for a still): animate {prop: [[t, value], ...]} per element (before the first key the "
        "first value holds, after the last the last), or scene keyframes [{t, id, prop: value}]. Props: x, y, x2, "
        "y2, w, h, r, size, opacity, scale, scale_x, scale_y, rotate, z, reveal, stroke_width, frame, value, blur, "
        "tracking, clip_x, clip_y, clip_w, clip_h, fill, stroke, colour. ease: "
        + "|".join(EASINGS) + " (default in_out; per element, per animate block or per key [t, value, ease]).",
        "  along: {d (path) or points, start (s), end (s, default duration), ease (default linear), from 0-1, "
        "to 0-1, rotate (turn to the path), loop}: the element's centre follows the path; or animate along "
        "[[t, 0-1], ...].",
        "Storyboard instead of tracks: states [{t, elements: [...]}, ...] (+ elements always shown, step, "
        "transition, hold, ease): an id in consecutive states tweens its numbers and colours; new ids fade in, "
        "missing ones fade out; a changed type / text / icon / path cross-fades.",
        f"  duration: seconds (default the last key, max {c.VISUAL_SCENE_MAX_DURATION:g}); fps (default "
        f"{c.VISUAL_SCENE_DEFAULT_FPS}, max {c.VISUAL_SCENE_MAX_FPS}; max {c.VISUAL_SCENE_MAX_FRAMES} frames); "
        "loop: true (default) | false | play count; poster: seconds of the Gallery thumbnail frame (default the first "
        "frame, or the fullest one when the first is empty). Keep the first frame readable unless it is an intro.",
        "Example: " + _EXAMPLE,
    ] + (_GUIDE if full else []))


from src.constants import VISUAL_SCENE_DRAFT_FPS as _DRAFT_FPS, VISUAL_SCENE_DRAFT_SIDE as _DRAFT_SIDE  # noqa: E402
_GUIDE = [
    "ENGINE GUIDE (read this instead of test scenes):",
    "Keys or expressions (per prop, one or the other): keys = animate {prop: [[t, value], ...]} (values are "
    "numbers / colours, never maths strings): beats at set times (appear, go from A to B, hold, pose change); "
    "between keys the value eases (default in_out). Expressions = the prop itself is a maths string of t, "
    "\"rotate\": \"8*sin(2*pi*t/1.2)\": cycles and steady motion (sway, bob, orbit, drift, flicker). Mix by "
    "nesting: an outer group with keys (where the character goes), inner parts with expressions (how it moves).",
    "Not animatable: type, text, d (use storyboard states to cross-fade), origin, font.",
    "Easing: in_out (default: slow, fast, slow) | linear (constant speed: travel, spins) | in (speeds up: falls, "
    "launches) | out (slows down: landings, arrivals) | step (jump at the next key: z swaps, pose swaps) | back "
    "(overshoot and settle) | bounce (drops) | expo (fast start, long soft landing). The ease on key k shapes "
    "the move from key k to k+1.",
    "Pivots: rotate / scale turn about the box centre (a group: the box around its children) unless origin = an "
    "anchor word (that point of the element's own box, moves with it) | xy (the placed x, y point; a path / "
    "group origin) | start / end (line ends) | [x, y] (a fixed point in the parent's coordinates, same units as "
    "x, y) | {anchor, dx, dy}. Grass, flags, doors and limbs turn at their base or joint, not their middle.",
    "Hierarchy: a group's children are drawn in its coordinates; its x, y, rotate, scale, scale_x / scale_y, "
    "opacity carry to everything inside, nested groups compose (a thigh group holding a shin group: the shin "
    "follows the thigh and adds its own bend). Joint idiom: group x, y = the joint, origin xy, parts drawn "
    "around (0, 0). z: absolute depth inside the layer (group children compare inside their group); animate z "
    "with step keys, or z \"ground\", to pass behind / in front.",
    "Worked examples:",
    "  grass from its root: {\"type\": \"repeat\", \"count\": 12, \"element\": {\"type\": \"path\", \"d\": "
    "\"M 0 0 Q 5 -22 1 -44\", \"x\": \"60 + 150*i\", \"y\": 760, \"stroke\": \"#2e7d32\", \"stroke_width\": 5, "
    "\"origin\": \"xy\", \"rotate\": \"7*sin(2*pi*t/2.3 + i*0.8) + 3*noise(t + i)\"}}",
    "  leg with knee: {\"type\": \"group\", \"id\": \"fox\", \"x\": \"100 + 700*t/dur\", \"y\": 700, \"children\": "
    "[{\"type\": \"rect\", \"x\": -45, \"y\": -30, \"w\": 90, \"h\": 40, \"r\": 16, \"fill\": \"#e8862f\"}, "
    "{\"type\": \"group\", \"id\": \"thigh\", \"x\": 25, \"y\": 5, \"origin\": \"xy\", \"rotate\": "
    "\"28*sin(2*pi*t/0.5)\", \"children\": [{\"type\": \"rect\", \"x\": -6, \"y\": 0, \"w\": 12, \"h\": 30, "
    "\"r\": 6, \"fill\": \"#c96b1d\"}, {\"type\": \"group\", \"id\": \"shin\", \"x\": 0, \"y\": 28, \"origin\": "
    "\"xy\", \"rotate\": \"20 + 20*sin(2*pi*t/0.5 - 1.2)\", \"children\": [{\"type\": \"rect\", \"x\": -5, \"y\": "
    "0, \"w\": 10, \"h\": 26, \"r\": 5, \"fill\": \"#c96b1d\"}]}]}]}",
    "  pause, then chase (keys on the outer group): \"animate\": {\"x\": [[0, 100], [1.2, 100, \"in\"], "
    "[5, 1300]]} (in = it speeds up from the pause); face left: \"scale_x\": -1; two characters: different stride periods, phases and "
    "hop heights, never the same expression.",
    "  squash on landing: \"origin\": \"bottom\", \"animate\": {\"scale_y\": [[0.9, 1], [1, 0.7, \"out\"], "
    "[1.25, 1, \"back\"]], \"scale_x\": [[0.9, 1], [1, 1.25, \"out\"], [1.25, 1]]}",
    "  swap front / back: \"animate\": {\"z\": [[0, -1, \"step\"], [0.25, 1, \"step\"], [0.5, -1]]}",
    f"Speed: render with quality draft (shorter side {_DRAFT_SIDE} px, at most {_DRAFT_FPS} fps, "
    "fast) while trying ideas, check the preview, then one quality final with replace=<image id>.",
    "Guide with calls by level: about=guide_scenes (draw order and layers: about=guide_layers; templates and "
    "recipes first: about=guide_recipes). Axes, units, rotation sign, pivots and depth on every surface: "
    "about=coordinates.",
]


# ── easing / interpolation ────────────────────────────────────────────────

def ease(name: str, u: float) -> float:
    u = max(0.0, min(1.0, u))
    if name == "linear":
        return u
    if name == "in":
        return u ** 3
    if name == "out":
        return 1 - (1 - u) ** 3
    if name == "step":
        return 0.0 if u < 1 else 1.0
    if name == "expo":
        return 1.0 if u >= 1 else 1 - 2 ** (-10 * u)
    if name == "back":
        c1 = 1.70158
        return 1 + (c1 + 1) * (u - 1) ** 3 + c1 * (u - 1) ** 2
    if name == "bounce":
        n, d = 7.5625, 2.75
        if u < 1 / d:
            return n * u * u
        if u < 2 / d:
            u -= 1.5 / d
            return n * u * u + 0.75
        if u < 2.5 / d:
            u -= 2.25 / d
            return n * u * u + 0.9375
        u -= 2.625 / d
        return n * u * u + 0.984375
    return 4 * u ** 3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2


def value_at(keys: List[Tuple[float, Any, str]], t: float, p: Optional[Palette] = None,
             times: Optional[List[float]] = None):
    """Track value at ``t``; colours mixed in sRGB."""
    if t <= keys[0][0]:
        return keys[0][1]
    if t >= keys[-1][0]:
        return keys[-1][1]
    k = bisect_right(times if times is not None else [q[0] for q in keys], t)
    (t0, v0, e0), (t1, v1, _e1) = keys[k - 1], keys[min(k, len(keys) - 1)]
    u = ease(e0 or "in_out", (t - t0) / (t1 - t0) if t1 > t0 else 1.0)
    if isinstance(v0, (int, float)) and isinstance(v1, (int, float)):
        return v0 + (v1 - v0) * u
    if isinstance(v0, _ScaledKey) and isinstance(v1, _ScaledKey) and v0.sig == v1.sig:
        return v0.fitted.colour(v0.value + (v1.value - v0.value) * u)
    if isinstance(v0, _ScaledKey):
        v0 = v0.colour()
    if isinstance(v1, _ScaledKey):
        v1 = v1.colour()
    if p is not None:
        a, b = resolve_colour(p, v0), resolve_colour(p, v1)
        if a is None or b is None:
            return v1 if u >= 0.5 else v0
        return mix(a, b, u)
    return v1 if u >= 0.5 else v0


# ── rendering ─────────────────────────────────────────────────────────────

class _R:
    def __init__(self, d: Dict[str, Any], p: Palette, images: Dict[str, Any], k: float):
        from src.gallery.visuals.sprites import Sheets
        self.d, self.p, self.images, self.k = d, p, images, k
        self.sheets = Sheets(images)
        self.font, self.head, self.app_font = "worksans", ("figtree", 800), "worksans"
        self.cells: Dict[int, list] = {}
        self.layers: Dict[Any, Any] = {}
        self.vis: Dict[Any, Any] = {}
        self.warps: Dict[str, Any] = {}
        self.warps_px = 0

    def colour(self, c) -> Optional[str]:
        if c is None:
            return None
        if isinstance(c, str) and c.startswith("#") and len(c) == 7 and c == c.lower():
            return c
        return resolve_colour(self.p, c)


def _sprite_cells(n: Node, r: _R):
    hit = r.cells.get(id(n))
    if hit is not None:
        return hit
    from src.gallery.visuals import sprites
    pr = n.props
    sheet = r.images.get(pr["ref"])
    if sheet is None:
        raise VisualError(f"{n.path}: sprite sheet {pr['ref']!r} could not be loaded: use a Gallery image id or a "
                          "wiki file path you can see")
    boxes = sprites.cells(sheet.size, pr.get("cols"), pr.get("rows"), pr.get("frame_w"), pr.get("frame_h"),
                          pr.get("count"))
    order = pr.get("frames") or list(range(len(boxes)))
    bad = [k for k in order if k >= len(boxes)]
    if bad:
        raise VisualError(f"{n.path}.frames: cell {bad[0]} is past the sheet's {len(boxes)} cells "
                          f"({sheet.width}x{sheet.height} px sliced)")
    r.cells[id(n)] = (boxes, order)
    return boxes, order


def _props(n: Node, t: float, r: _R) -> Dict[str, Any]:
    out = dict(n.props)
    for prop, keys in n.tracks.items():
        out[prop] = value_at(keys, t, r.p if prop in COLOURS else None, n.times.get(prop))
        if isinstance(out[prop], _ScaledKey):
            out[prop] = out[prop].colour()
    if n.live:
        env = {**n.env, "t": t, "dur": r.d["duration"]}
        for prop, e in n.live.items():
            try:
                val = e.eval(env)
            except ExprError as exc:
                raise VisualError(f"{n.path}.{prop}: {e.src!r}: {exc} at t={t:g}s; guard it (e.g. max(t, 0.01))")
            lo, hi = _RANGE.get(prop, (None, None))
            out[prop] = min(hi, val) if hi is not None and val > hi else max(lo, val) if lo is not None else val
    if n.type == "sprite" and (out.get("w") is None or out.get("h") is None):
        boxes, _order = _sprite_cells(n, r)
        b = boxes[0]
        cw, ch = b[2] - b[0], b[3] - b[1]
        if out.get("w") is None and out.get("h") is None:
            out["w"], out["h"] = float(cw), float(ch)
        elif out.get("w") is None:
            out["w"] = out["h"] * cw / max(1, ch)
        else:
            out["h"] = out["w"] * ch / max(1, cw)
    if n.type == "text":
        out["_family"], out["weight"] = _face(out, r)
    anc = out.get("_anc")
    if anc is not None:
        out["_ax"], out["_ay"] = out["x"], out["y"]
        fx, fy = anc
        if n.type == "circle":
            out["x"] += (0.5 - fx) * 2.0 * out["r"]
            out["y"] += (0.5 - fy) * 2.0 * out["r"]
        else:
            w, h = (out["size"], out["size"]) if n.type == "icon" else (out.get("w") or 0.0, out.get("h") or 0.0)
            out["x"] -= fx * w
            out["y"] -= fy * h
    if n.along:
        _place_along(n, out, t, r)
    return out


def _face(pr: Dict[str, Any], r: "_R") -> Tuple[str, int]:
    """(family, weight) of a text: element font, else the scene's; "heading" = the heading face."""
    f = pr.get("font")
    weight = int(pr.get("weight") or 400)
    if f == "heading":
        fam, w = r.head
        return fam, max(weight, w)
    if f == "theme":
        return r.app_font, weight
    return (f or r.font), weight


def _along_u(a: Dict[str, Any], t: float, dur: float) -> float:
    start, end = a["start"], a["end"] if a["end"] is not None else max(dur, a["start"] + 1e-6)
    span = max(1e-6, end - start)
    raw = (t - start) / span
    loop = a["loop"]
    if loop is True and raw > 0:
        raw = raw - math.floor(raw) if raw < 1e9 else 0.0
    elif not isinstance(loop, bool) and raw > 0:
        raw = min(raw, float(loop))
        raw = 1.0 if raw >= loop else raw - math.floor(raw)
    return ease(a["ease"], max(0.0, min(1.0, raw)))


def _place_along(n: Node, out: Dict[str, Any], t: float, r: _R):
    a = n.along
    u = out["along"] if "along" in out else _along_u(a, t, r.d["duration"])
    u = a["from"] + (a["to"] - a["from"]) * u
    px, py, heading = a["sampler"].at(u)
    box = _bbox(n, out, r, t)
    dx, dy = px - (box[0] + box[2]) / 2, py - (box[1] + box[3]) / 2
    out["x"] += dx
    out["y"] += dy
    if n.type in ("line", "arrow"):
        out["x2"] += dx
        out["y2"] += dy
    if a["rotate"]:
        out["rotate"] = (out.get("rotate") or 0.0) + heading


def _clip_rect(pr: Dict[str, Any]):
    if any(pr.get(k) is None for k in CLIP):
        return None
    return pr["clip_x"], pr["clip_y"], pr["clip_x"] + max(0.0, pr["clip_w"]), pr["clip_y"] + max(0.0, pr["clip_h"])


def _text_of(pr: Dict[str, Any]) -> str:
    s = pr.get("text") or ""
    if pr.get("value") is not None:
        num = f"{pr['value']:.{int(pr.get('decimals') or 0)}f}"
        s = s.replace("{}", num) if "{}" in s else num
    return s


def _text_lines(pr: Dict[str, Any], family: str) -> List[str]:
    s = _text_of(pr)
    if pr.get("width"):
        lines: List[str] = []
        for para in s.split("\n"):
            lines += T.wrap(para, pr["width"], pr["size"], int(pr["weight"]), family) or [""]
        return lines
    return s.split("\n")


def _track_px(pr: Dict[str, Any]) -> float:
    return float(pr.get("tracking") or 0.0) * pr["size"]


def _measure_line(ln: str, pr: Dict[str, Any], weight: int, family: str) -> float:
    tr = _track_px(pr)
    if not tr:
        return T.measure(ln, pr["size"], weight, family)
    return sum(T.measure(ch, pr["size"], weight, family) for ch in ln) + tr * max(0, len(ln) - 1)


def _text_geom(pr: Dict[str, Any], r: _R):
    family = pr.get("_family") or r.font
    lines = _text_lines(pr, family)
    size = pr["size"]
    lh = T.line_height(size, float(pr.get("leading") or 1.4))
    block = lh * len(lines)
    va = pr.get("valign", "baseline")
    if va == "baseline":
        top = pr["y"] - (lh / 2 + size * 0.35)
    elif va == "top":
        top = pr["y"]
    elif va == "middle":
        top = pr["y"] - block / 2
    else:
        top = pr["y"] - block
    widths = [_measure_line(ln, pr, int(pr["weight"]), family) for ln in lines]
    wmax = max(widths) if widths else 0
    x0 = {"start": pr["x"], "middle": pr["x"] - wmax / 2, "end": pr["x"] - wmax}[pr["anchor"]]
    return family, lines, top, lh, (x0, top, x0 + wmax, top + block)


def _alpha_frac(src, box=None) -> Optional[Tuple[float, float, float, float]]:
    """drawn (alpha) bounds of picture ``src`` (or its ``box`` crop) as fractions 0..1; None = empty."""
    part = src.crop(box) if box is not None else src
    if part.mode not in ("RGBA", "LA", "PA") and "transparency" not in part.info:
        return 0.0, 0.0, 1.0, 1.0
    a = part.convert("RGBA").getchannel("A").point(lambda v: 255 if v >= C.VISUAL_GROUND_VISIBLE_ALPHA else 0)
    b = a.getbbox()
    if b is None:
        return None
    w, h = max(1, part.width), max(1, part.height)
    return b[0] / w, b[1] / h, b[2] / w, b[3] / h


def _picture_visible(n: Node, pr: Dict[str, Any], r: _R, t: float):
    """An image / sprite's drawn content box in parent coords (its transparent margin left out); the whole box when
    the picture is not loaded here (validation, vector); None = nothing drawn."""
    x, y, w, h = pr["x"], pr["y"], pr["w"], pr["h"]
    whole = (x, y, x + w, y + h)
    src = r.images.get(pr.get("ref"))
    if src is None:
        return whole
    key = (pr["ref"], n.type)
    if n.type == "sprite":
        from src.gallery.visuals import sprites
        boxes, order = _sprite_cells(n, r)
        cell = boxes[sprites.pick(order, t, pr.get("fps") or 0.0, pr.get("loop", True), pr.get("frame"))]
        key = (pr["ref"], tuple(cell))
        if key not in r.vis:
            r.vis[key] = _alpha_frac(src, tuple(cell))
        f = r.vis[key]
        if f is None:
            return None
        if pr.get("flip_x"):
            f = (1 - f[2], f[1], 1 - f[0], f[3])
        if pr.get("flip_y"):
            f = (f[0], 1 - f[3], f[2], 1 - f[1])
        return x + f[0] * w, y + f[1] * h, x + f[2] * w, y + f[3] * h
    if key not in r.vis:
        r.vis[key] = _alpha_frac(src)
    f = r.vis[key]
    if f is None:
        return None
    sw, sh = max(1, src.width), max(1, src.height)
    fit = pr.get("fit")
    if fit == "stretch":
        return x + f[0] * w, y + f[1] * h, x + f[2] * w, y + f[3] * h
    k = min(w / sw, h / sh) if fit == "contain" else max(w / sw, h / sh)
    ox, oy = (w - sw * k) / 2, (h - sh * k) / 2
    return (max(x, x + ox + f[0] * sw * k), max(y, y + oy + f[1] * sh * k),
            min(x + w, x + ox + f[2] * sw * k), min(y + h, y + oy + f[3] * sh * k))


def _bbox(n: Node, pr: Dict[str, Any], r: _R, t: float, pad: bool = True,
          visible: bool = False) -> Tuple[float, float, float, float]:
    """Untransformed bounds in parent coords (incl. stroke; ``pad`` False = the shape's own box, for anchors);
    ``t`` = this node's local time. ``visible`` = what is drawn (z "ground"): a picture's opaque content, an
    icon's glyph, a group without its hidden children and gradient / noise fills; None = nothing."""
    sw = (pr.get("stroke_width") or 0) if pad else 0
    kind = n.type
    if visible and kind in ("image", "sprite"):
        return _picture_visible(n, pr, r, t)
    if visible and kind == "icon":
        pts = [q for sub, _c, _f in icons.shapes(pr["name"]) for q in sub]
        if pts:
            f = pr["size"] / icons.GRID
            x0, y0, x1, y1 = geom.bounds(pts)
            p = pr["stroke_width"] * f / 2 if pad else 0
            return pr["x"] + x0 * f - p, pr["y"] + y0 * f - p, pr["x"] + x1 * f + p, pr["y"] + y1 * f + p
    if kind in ("rect", "image"):
        return pr["x"] - sw, pr["y"] - sw, pr["x"] + pr["w"] + sw, pr["y"] + pr["h"] + sw
    if kind in ("sprite", "gradient", "noise"):
        return pr["x"], pr["y"], pr["x"] + pr["w"], pr["y"] + pr["h"]
    if kind == "circle":
        rr = pr["r"] + sw
        return pr["x"] - rr, pr["y"] - rr, pr["x"] + rr, pr["y"] + rr
    if kind in ("line", "arrow"):
        p = (sw + (_head(pr) if kind == "arrow" else 0) + 1) if pad else 0
        return (min(pr["x"], pr["x2"]) - p, min(pr["y"], pr["y2"]) - p,
                max(pr["x"], pr["x2"]) + p, max(pr["y"], pr["y2"]) + p)
    if kind == "path":
        pts = [q for sub, _c in pr.get("_subs") or [] for q in sub]
        if not pts:
            return pr["x"], pr["y"], pr["x"] + 1, pr["y"] + 1
        x0, y0, x1, y1 = geom.bounds(pts)
        p = sw + 1 if pad else 0
        return pr["x"] + x0 - p, pr["y"] + y0 - p, pr["x"] + x1 + p, pr["y"] + y1 + p
    if kind == "text":
        x0, y0, x1, y1 = _text_geom(pr, r)[4]
        p = 2 if pad else 0
        return x0 - p, y0 - p, x1 + p, y1 + p
    if kind == "icon":
        p = pr["stroke_width"] * pr["size"] / 24 if pad else 0
        return pr["x"] - p, pr["y"] - p, pr["x"] + pr["size"] + p, pr["y"] + pr["size"] + p
    if kind == "group":
        kids = [c for c in n.children if not (visible and c.type in ("gradient", "noise"))]
        boxes = [_node_bbox(c, r, t - c.tshift, pad, visible) for c in kids]
        boxes = [b for b in boxes if b]
        if not boxes and visible:
            return None
        if not boxes:
            return pr["x"], pr["y"], pr["x"] + 1, pr["y"] + 1
        return (pr["x"] + min(b[0] for b in boxes), pr["y"] + min(b[1] for b in boxes),
                pr["x"] + max(b[2] for b in boxes), pr["y"] + max(b[3] for b in boxes))
    return pr["x"], pr["y"], pr["x"] + 1, pr["y"] + 1


# ── transforms: affine (a, b, c, d, e, f): X = a*x + c*y + e, Y = b*x + d*y + f ───

_ID = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul(m, n):
    """m after n."""
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + c * b2, b * a2 + d * b2, a * c2 + c * d2, b * c2 + d * d2, a * e2 + c * f2 + e,
            b * e2 + d * f2 + f)


def _ap(m, x: float, y: float) -> Tuple[float, float]:
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def _move(m, dx: float, dy: float):
    """m after a shift by (dx, dy) (children of a group at x, y)."""
    return m[0], m[1], m[2], m[3], m[0] * dx + m[2] * dy + m[4], m[1] * dx + m[3] * dy + m[5]


def _size_of(m) -> float:
    """Linear size factor (sqrt |det|): stroke widths, blur."""
    return math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))


def _axis(m) -> bool:
    return abs(m[1]) < 1e-9 and abs(m[2]) < 1e-9


def _similar(m) -> bool:
    """Rotation + uniform scale (+ mirror): circles stay circles."""
    return (abs(m[0] - m[3]) < 1e-9 and abs(m[1] + m[2]) < 1e-9) or \
        (abs(m[0] + m[3]) < 1e-9 and abs(m[1] - m[2]) < 1e-9)


def _is_shift(m, k: float) -> bool:
    return _axis(m) and abs(m[0] - k) < 1e-9 and abs(m[3] - k) < 1e-9


def _scales(pr: Dict[str, Any]) -> Tuple[float, float]:
    s = pr.get("scale", 1.0)
    return s * pr.get("scale_x", 1.0), s * pr.get("scale_y", 1.0)


def _plain(pr: Dict[str, Any]) -> bool:
    sx, sy = _scales(pr)
    return abs(sx - 1) < 1e-6 and abs(sy - 1) < 1e-6 and abs(pr.get("rotate", 0)) < 1e-6 \
        and pr.get("opacity", 1) >= 0.999


def pivot(n: Node, pr: Dict[str, Any], r: _R, t: float) -> Tuple[float, float]:
    """Pivot of rotate / scale in the parent's coordinates (``origin``; default the box centre)."""
    o = n.origin
    if o is None:
        b = _bbox(n, pr, r, t)
        return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    (kx, vx), (ky, vy), dx, dy = o
    box = []

    def axis(kind, val, i):
        if kind == "abs":
            return val
        if kind == "xy":
            return pr.get("_ax", pr["x"]) if i == 0 else pr.get("_ay", pr["y"])
        if kind == "end":
            return pr["x2"] if i == 0 else pr["y2"]
        if kind == "base":
            _f, _l, top, lh, _b = _text_geom(pr, r)
            return top + lh / 2 + pr["size"] * 0.35
        if not box:
            box.extend(_bbox(n, pr, r, t, pad=False))
        return box[i] + val * (box[i + 2] - box[i])
    return axis(kx, vx, 0) + dx, axis(ky, vy, 1) + dy


def _local(n: Node, pr: Dict[str, Any], r: _R, t: float):
    """Element's own transform (parent coords -> parent coords) or None when it has none."""
    sx, sy = _scales(pr)
    deg = pr.get("rotate", 0.0) or 0.0
    if abs(sx - 1) < 1e-9 and abs(sy - 1) < 1e-9 and abs(deg) < 1e-9:
        return None
    px, py = pivot(n, pr, r, t)
    a = math.radians(deg)
    cs, sn = math.cos(a), math.sin(a)
    m0, m1, m2, m3 = cs * sx, sn * sx, -sn * sy, cs * sy
    return m0, m1, m2, m3, px - (m0 * px + m2 * py), py - (m1 * px + m3 * py)


def _node_bbox(n: Node, r: _R, t: float, pad: bool = True, visible: bool = False):
    """Bounds in parent coords after the element's own transform. ``visible`` = drawn content only (see _bbox);
    None when nothing of it shows (opacity 0, empty picture)."""
    pr = _props(n, t, r)
    if visible and (pr.get("opacity", 1) or 0) <= 1e-3:
        return None
    box = _bbox(n, pr, r, t, pad, visible)
    if box is None:
        return None
    loc = _local(n, pr, r, t)
    if loc is None:
        return box
    return geom.bounds([_ap(loc, x, y) for x, y in ((box[0], box[1]), (box[2], box[1]), (box[2], box[3]),
                                                    (box[0], box[3]))])


def _px_bounds(m, box) -> Tuple[float, float, float, float]:
    return geom.bounds([_ap(m, x, y) for x, y in ((box[0], box[1]), (box[2], box[1]), (box[2], box[3]),
                                                  (box[0], box[3]))])


def _head(pr) -> float:
    return pr.get("head") or max(8.0, pr["stroke_width"] * 4)


def _arrow_head(draw, tip, frm, size, colour, k):
    ang = math.atan2(tip[1] - frm[1], tip[0] - frm[0])
    left = (tip[0] - size * math.cos(ang - 0.42), tip[1] - size * math.sin(ang - 0.42))
    right = (tip[0] - size * math.cos(ang + 0.42), tip[1] - size * math.sin(ang + 0.42))
    back = (tip[0] - size * 0.7 * math.cos(ang), tip[1] - size * 0.7 * math.sin(ang))
    draw.polygon([(q[0] * k, q[1] * k) for q in (tip, left, back, right)], fill=colour)


_VECTOR = ("rect", "circle", "line", "arrow", "path", "icon")


def _single_paint(n: Node, pr: Dict[str, Any]) -> bool:
    """One fill and nothing over it: a fade can blend straight onto an opaque canvas."""
    if pr.get("stroke") is not None and (pr.get("stroke_width") or 0) > 0:
        return False
    if n.type == "circle":
        return pr.get("fill") is not None
    if n.type == "rect":
        return pr.get("fill") is not None and not pr.get("r")
    if n.type == "path":
        return pr.get("fill") is not None and len(pr.get("_subs") or ()) == 1 and pr.get("reveal", 1) >= 1
    return False


def _ink(r: _R, c, alpha: Optional[float]):
    col = r.colour(c)
    if col is None or alpha is None:
        return col
    rr, gg, bb = hex_rgb(col)
    return rr, gg, bb, int(round(255 * alpha))


def _round_rect_pts(x: float, y: float, w: float, h: float, rad: float, px: float) -> List[Tuple[float, float]]:
    """Outline of a (rounded) rectangle, clockwise; ``px`` = pixels per unit (arc detail)."""
    if rad <= 0:
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    segs = max(2, min(16, int(rad * px / 2)))
    out = []
    for cx, cy, a0 in ((x + w - rad, y + rad, -90), (x + w - rad, y + h - rad, 0), (x + rad, y + h - rad, 90),
                       (x + rad, y + rad, 180)):
        for i in range(segs + 1):
            a = math.radians(a0 + 90 * i / segs)
            out.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    return out


def _draw_vec(img, n: Node, pr: Dict[str, Any], m, r: _R, alpha: Optional[float] = None):
    """Vector element straight through affine ``m`` (logical -> pixels); ``alpha`` = blend a fade onto an RGB
    canvas (one-paint shapes only)."""
    from PIL import ImageDraw
    from src.gallery.visuals.canvas import _stroke
    draw = ImageDraw.Draw(img, "RGBA") if alpha is not None else ImageDraw.Draw(img)
    kind = n.type
    sw = pr.get("stroke_width") or 0
    s = _size_of(m)
    if kind == "rect":
        fill, stroke = _ink(r, pr["fill"], alpha), _ink(r, pr["stroke"], alpha)
        x, y, w, h = pr["x"], pr["y"], pr["w"], pr["h"]
        rad = min(pr["r"], w / 2, h / 2)
        width = max(1, int(round(sw * s))) if stroke and sw > 0 else 0
        if _axis(m):
            (x0, y0), (x1, y1) = _ap(m, x, y), _ap(m, x + w, y + h)
            box = (min(x0, x1), min(y0, y1), max(x0, x1) - 1, max(y0, y1) - 1)
            if box[2] <= box[0] or box[3] <= box[1]:
                return
            if rad > 0:
                draw.rounded_rectangle(box, radius=rad * min(abs(m[0]), abs(m[3])), fill=fill,
                                       outline=stroke if width else None, width=width)
            else:
                draw.rectangle(box, fill=fill, outline=stroke if width else None, width=width)
            return
        pts = [_ap(m, a, b) for a, b in _round_rect_pts(x, y, w, h, rad, s)]
        if fill:
            draw.polygon(pts, fill=fill)
        if width:
            _stroke(draw, pts + [pts[0]], stroke, sw * s, 1, None, "butt")
    elif kind == "circle":
        fill, stroke = _ink(r, pr["fill"], alpha), _ink(r, pr["stroke"], alpha)
        rr = pr["r"]
        if rr <= 0:
            return
        width = max(1, int(round(sw * s))) if stroke and sw > 0 else 0
        cx, cy = _ap(m, pr["x"], pr["y"])
        if _similar(m) or _axis(m):
            rx, ry = (rr * s, rr * s) if _similar(m) else (rr * abs(m[0]), rr * abs(m[3]))
            draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=fill, outline=stroke if width else None,
                         width=width)
            return
        steps = max(24, min(256, int(rr * s)))
        pts = [_ap(m, pr["x"] + rr * math.cos(2 * math.pi * i / steps), pr["y"] + rr * math.sin(2 * math.pi * i / steps))
               for i in range(steps)]
        if fill:
            draw.polygon(pts, fill=fill)
        if width:
            _stroke(draw, pts + [pts[0]], stroke, sw * s, 1, None, "butt")
    elif kind in ("line", "arrow"):
        colour = r.colour(pr["stroke"])
        rev = pr.get("reveal", 1)
        if colour is None or rev <= 0 or sw <= 0:
            return
        x1, y1, x2, y2 = pr["x"], pr["y"], pr["x2"], pr["y2"]
        ex, ey = x1 + (x2 - x1) * rev, y1 + (y2 - y1) * rev
        dash = [q * s for q in pr["dash"]] if pr.get("dash") else None
        if kind == "arrow":
            hs = _head(pr)
            heads = pr.get("heads", "end")
            seg = math.hypot(ex - x1, ey - y1)
            sx, sy, tx, ty = x1, y1, ex, ey
            if seg > 0 and heads in ("end", "both"):
                tx, ty = ex - (ex - x1) / seg * hs * 0.6, ey - (ey - y1) / seg * hs * 0.6
            if seg > 0 and heads in ("start", "both"):
                sx, sy = x1 + (ex - x1) / seg * hs * 0.6, y1 + (ey - y1) / seg * hs * 0.6
            _stroke(draw, [_ap(m, sx, sy), _ap(m, tx, ty)], colour, sw * s, 1, dash, "butt")
            if seg > 0 and heads in ("end", "both"):
                _arrow_head(draw, _ap(m, ex, ey), _ap(m, x1, y1), hs * s, colour, 1)
            if seg > 0 and heads in ("start", "both") and rev >= 1:
                _arrow_head(draw, _ap(m, x1, y1), _ap(m, ex, ey), hs * s, colour, 1)
        else:
            _stroke(draw, [_ap(m, x1, y1), _ap(m, ex, ey)], colour, sw * s, 1, dash, "round")
    elif kind == "path":
        ox, oy = pr["x"], pr["y"]
        subs = [([_ap(m, q[0] + ox, q[1] + oy) for q in pts], closed) for pts, closed in pr.get("_subs") or []]
        fill = _ink(r, pr["fill"], alpha)
        stroke = r.colour(pr["stroke"])
        if stroke is None and fill is None:
            stroke = r.colour("text")
        rev = pr.get("reveal", 1)
        if fill and rev >= 1:
            for pts, _closed in subs:
                if len(pts) >= 3:
                    draw.polygon(pts, fill=fill)
        if stroke and sw > 0 and rev > 0:
            for run in geom.cut(subs, rev):
                _stroke(draw, run, stroke, sw * s, 1, None, "round")
    elif kind == "icon":
        colour = r.colour(pr["colour"])
        if colour is None:
            return
        f = pr["size"] / icons.GRID
        for pts, closed, filled in icons.shapes(pr["name"]):
            q = [_ap(m, x * f + pr["x"], y * f + pr["y"]) for x, y in pts]
            if filled and len(q) >= 3:
                draw.polygon(q, fill=colour)
                continue
            if closed:
                q = q + [q[0]]
            _stroke(draw, q, colour, pr["stroke_width"] * f * s, 1, None, "round")


def _draw_text(img, pr: Dict[str, Any], dx: float, dy: float, r: _R):
    """Text, untransformed; logical point (x, y) lands at ((x + dx) k, (y + dy) k)."""
    from PIL import ImageDraw
    k = r.k
    draw = ImageDraw.Draw(img)
    colour = r.colour(pr["colour"])
    if colour is None:
        return
    family, lines, top, lh, _box = _text_geom(pr, r)
    total = sum(len(ln) for ln in lines)
    show = int(round(total * max(0.0, min(1.0, pr.get("reveal", 1)))))
    weight = T.norm_weight(family, int(pr["weight"]))
    font = T.font(family, weight, pr["size"] * k)
    anchor = {"start": "ls", "middle": "ms", "end": "rs"}[pr["anchor"]]
    for i, ln in enumerate(lines):
        if show <= 0:
            break
        part = ln[:show]
        show -= len(ln)
        base = top + i * lh + lh / 2 + pr["size"] * 0.35
        full_w = _measure_line(ln, pr, weight, family)
        tr = _track_px(pr)
        if tr:
            cx = pr["x"] - {"start": 0.0, "middle": full_w / 2, "end": full_w}[pr["anchor"]]
            for ch in part:
                try:
                    draw.text(((cx + dx) * k, (base + dy) * k), ch, font=font, fill=colour, anchor="ls")
                except (ValueError, TypeError):
                    draw.text(((cx + dx) * k, (base - pr["size"] + dy) * k), ch, font=font, fill=colour)
                cx += T.measure(ch, pr["size"], weight, family) + tr
            continue
        x = pr["x"]
        if pr["anchor"] != "start" and len(part) < len(ln):
            x = pr["x"] - (full_w / 2 if pr["anchor"] == "middle" else full_w)
            anchor_now = "ls"
        else:
            anchor_now = anchor
        try:
            draw.text(((x + dx) * k, (base + dy) * k), part, font=font, fill=colour, anchor=anchor_now)
        except (ValueError, TypeError):
            draw.text(((x + dx) * k, (base - pr["size"] + dy) * k), part, font=font, fill=colour)


def _image_layer(n: Node, pr: Dict[str, Any], r: _R):
    from PIL import Image, ImageDraw, ImageOps
    src = r.images.get(pr["ref"])
    if src is None:
        raise VisualError(f"image {pr['ref']!r} could not be loaded: use a Gallery image id or a wiki file path "
                          "you can see")
    w, h = max(1, int(round(pr["w"] * r.k))), max(1, int(round(pr["h"] * r.k)))
    if pr.get("fit") == "contain":
        pic = ImageOps.contain(src, (w, h), Image.Resampling.LANCZOS)
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        layer.paste(pic, ((w - pic.width) // 2, (h - pic.height) // 2))
    elif pr.get("fit") == "stretch":
        layer = src.resize((w, h), Image.Resampling.LANCZOS)
    else:
        layer = ImageOps.fit(src, (w, h), Image.Resampling.LANCZOS)
    layer = layer.convert("RGBA")
    if pr.get("r"):
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=pr["r"] * r.k, fill=255)
        alpha = layer.getchannel("A")
        from PIL import ImageChops
        layer.putalpha(ImageChops.multiply(alpha, mask))
    return layer


def grad_centre(pr: Dict[str, Any]) -> Tuple[float, float]:
    """A radial gradient's centre in its own box (scene units from the box's top-left): ``centre`` as origin reads
    it (an anchor word of the box, "xy", [x, y] in the parent, {anchor, dx, dy}); default the box centre.
    ``pr`` x, y = the drawn box's top-left."""
    o = pr.get("centre")
    w, h = pr["w"], pr["h"]
    if o is None:
        return w / 2, h / 2
    (kx, vx), (ky, vy), dx, dy = o

    def axis(kind, val, i):
        if kind == "abs":
            return val - (pr["x"] if i == 0 else pr["y"])
        if kind == "xy":
            return (pr.get("_ax", pr["x"]) - pr["x"]) if i == 0 else (pr.get("_ay", pr["y"]) - pr["y"])
        return val * (w if i == 0 else h)
    return axis(kx, vx, 0) + dx, axis(ky, vy, 1) + dy


def _gradient_layer(pr: Dict[str, Any], r: _R):
    """RGBA gradient of the element's size (cached per look: moving it only pastes)."""
    import numpy as np
    from PIL import Image, ImageDraw
    w, h = max(1, int(round(pr["w"] * r.k))), max(1, int(round(pr["h"] * r.k)))
    stops = [(p, r.colour(c), o) for p, c, o in pr["stops"]]
    gcx, gcy = grad_centre(pr)
    key = ("g", w, h, tuple(stops), pr["shape"], round(pr["direction"], 2), round(gcx, 2), round(gcy, 2),
           pr["spread"], round(pr.get("r") or 0, 2))
    hit = r.layers.get(key)
    if hit is not None:
        return hit
    pos = [p for p, _c, _o in stops]
    rgb = [hex_rgb(c) for _p, c, _o in stops]
    cols = [[c[i] for c in rgb] for i in range(3)] + [[o * 255 for _p, _c, o in stops]]
    radial = pr["shape"] == "radial"
    if radial:
        cx, cy = gcx * r.k, gcy * r.k
        far = max(math.hypot(cx - a, cy - b) for a in (0, w) for b in (0, h)) or 1.0
        xr = np.arange(w, dtype=np.float32) - cx
    else:
        a = math.radians(pr["direction"])
        ca, sa = math.cos(a), math.sin(a)
        span = (abs(w * ca) + abs(h * sa)) / 2 or 1.0
        xs = (np.arange(w, dtype=np.float32) - w / 2) * ca / (2 * span) + 0.5
    out = np.empty((h, w, 4), dtype=np.uint8)
    rng = np.random.default_rng(7)
    band = max(1, (1 << 19) // w)
    for y0 in range(0, h, band):
        y1 = min(h, y0 + band)
        yy = np.arange(y0, y1, dtype=np.float32)
        if radial:
            u = np.hypot(xr[None, :], (yy - cy)[:, None]) / np.float32(far * pr["spread"])
        else:
            u = xs[None, :] + ((yy - h / 2) * sa / (2 * span))[:, None]
        np.clip(u, 0, 1, out=u)
        dith = rng.uniform(-1.5, 1.5, u.shape).astype(np.float32)
        for i, col in enumerate(cols):
            ch = np.interp(u, pos, col).astype(np.float32)
            ch += dith
            np.clip(ch, 0, 255, out=ch)
            out[y0:y1, :, i] = ch
    layer = Image.fromarray(out, "RGBA")
    if pr.get("r"):
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=pr["r"] * r.k, fill=255)
        from PIL import ImageChops
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
    if len(r.layers) > 64:
        r.layers.clear()
    r.layers[key] = layer
    return layer


def _noise_layer(pr: Dict[str, Any], r: _R, t: float):
    """Film grain: grey (or tinted) noise, new pattern ``fps`` times a second (0 = still)."""
    import numpy as np
    from PIL import Image
    w, h = max(1, int(round(pr["w"] * r.k))), max(1, int(round(pr["h"] * r.k)))
    g = max(0.5, pr.get("grain") or 1.5) * r.k
    gw, gh = max(1, int(round(w / g))), max(1, int(round(h / g)))
    tick = int(math.floor(t * pr["fps"])) if pr.get("fps") else 0
    key = ("n", w, h, g, tick, pr.get("seed"), pr.get("amount"), pr.get("colour"), pr.get("mono", True))
    hit = r.layers.get(key)
    if hit is not None:
        return hit
    rng = np.random.default_rng((int(pr.get("seed") or 0) * 1_000_003 + tick) & 0xFFFFFFFF)
    amt = float(pr.get("amount") or 0.0)
    if pr.get("colour"):
        base = np.array(hex_rgb(r.colour(pr["colour"])), dtype=np.float32)
        v = rng.random((gh, gw, 1), dtype=np.float32)
        rgb = 128 + (base[None, None, :] - 128) * v
    elif pr.get("mono", True):
        rgb = np.repeat(rng.random((gh, gw, 1), dtype=np.float32) * 255, 3, axis=2)
    else:
        rgb = rng.random((gh, gw, 3), dtype=np.float32) * 255
    alpha = np.full((gh, gw, 1), 255 * amt, dtype=np.float32)
    small = Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA")
    smooth = g >= 2 or r.k < 2
    out = small.resize((w, h), Image.Resampling.BILINEAR if smooth else Image.Resampling.NEAREST)
    for old in [x for x in r.layers if x[0] == "n" and x[4] != tick]:
        del r.layers[old]
    r.layers[key] = out
    return out


def _blur_layer(layer, radius: float, fast: bool = False):
    """Gaussian blur (premultiplied); big radii blur a reduced copy and scale back. ``fast``: reduce twice as far
    (fewer taps)."""
    from PIL import Image, ImageFilter
    if radius <= 0.3:
        return layer
    pm = layer.convert("RGBa")
    f = (int(radius // 3) if radius > 6 else 1) if fast else int(radius // 4) if radius > 8 else 1
    if f > 1 and min(pm.size) // f >= 4:
        small = pm.resize((max(1, pm.width // f), max(1, pm.height // f)), Image.Resampling.BOX)
        small = small.filter(ImageFilter.GaussianBlur(radius / f))
        pm = small.resize(pm.size, Image.Resampling.BILINEAR)
    else:
        pm = pm.filter(ImageFilter.GaussianBlur(radius))
    return pm.convert("RGBA")


def _sprite_layer(n: Node, pr: Dict[str, Any], r: _R, t: float):
    from src.gallery.visuals import sprites
    boxes, order = _sprite_cells(n, r)
    frame = pr.get("frame")
    idx = sprites.pick(order, t, pr.get("fps") or 0.0, pr.get("loop", True), frame)
    size = (max(1, int(round(pr["w"] * r.k))), max(1, int(round(pr["h"] * r.k))))
    return r.sheets.cell(pr["ref"], boxes[idx], size, bool(pr.get("flip_x")), bool(pr.get("flip_y")),
                         bool(pr.get("smooth", True)))


def _composite(dst, layer, x: int, y: int, blend: str = "normal"):
    """Paste RGBA ``layer`` at pixel (x, y), clipped; RGB dst = opaque, RGBA dst = alpha over. ``blend`` add /
    screen / multiply / soft_light mix the colours (RGBA dst: in its colour channels, alpha as normal)."""
    from PIL import Image
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dst.width, x + layer.width), min(dst.height, y + layer.height)
    if x1 <= x0 or y1 <= y0:
        return
    part = layer.crop((x0 - x, y0 - y, x1 - x, y1 - y))
    if blend != "normal":
        from PIL import ImageChops
        base = dst.crop((x0, y0, x1, y1))
        src_rgb, alpha = part.convert("RGB"), part.getchannel("A")
        base_rgb = base.convert("RGB") if base.mode != "RGB" else base
        mixed = {"add": ImageChops.add, "screen": ImageChops.screen, "multiply": ImageChops.multiply,
                 "soft_light": ImageChops.soft_light}[blend](base_rgb, src_rgb)
        out = Image.composite(mixed, base_rgb, alpha)
        if dst.mode == "RGB":
            dst.paste(out, (x0, y0))
        else:
            blended = out.convert("RGBA")
            blended.putalpha(ImageChops.lighter(base.getchannel("A"), alpha) if blend != "multiply"
                             else base.getchannel("A"))
            plain = Image.alpha_composite(base, part)
            dst.paste(Image.composite(blended, plain, base.getchannel("A")), (x0, y0))
        return
    if dst.mode == "RGB":
        dst.paste(part, (x0, y0), part)
    else:
        base = dst.crop((x0, y0, x1, y1))
        dst.paste(Image.alpha_composite(base, part), (x0, y0))


def _z_of(n: Node, t: float, r: _R) -> float:
    if n.props.get("_zg"):
        b = _node_bbox(n, r, t - n.tshift, pad=False, visible=True)
        return float(b[3]) if b else 0.0
    if "z" in n.tracks:
        return float(value_at(n.tracks["z"], t - n.tshift, None, n.times.get("z")))
    if "z" in n.live:
        try:
            return float(n.live["z"].eval({**n.env, "t": t - n.tshift, "dur": r.d["duration"]}))
        except ExprError:
            return 0.0
    return float(n.props.get("z") or 0.0)


def _z_moves(nodes: List[Node]) -> bool:
    return any("z" in c.tracks or "z" in c.live or c.props.get("_zg") for c in nodes)


def _ordered(nodes: List[Node], t: float, r: _R) -> List[Node]:
    """Siblings in draw order: by z (moving z sorted per frame), ties keep list order. Static z is sorted once
    at validation."""
    if not _z_moves(nodes):
        return nodes
    return sorted(nodes, key=lambda c: _z_of(c, t, r))


def _sort_static_z(nodes: List[Node]):
    """In place: siblings with fixed z sorted once (stable)."""
    if not _z_moves(nodes) and any(c.props.get("z") for c in nodes):
        nodes.sort(key=lambda c: c.props.get("z") or 0.0)
    for c in nodes:
        if c.children:
            _sort_static_z(c.children)


def _px_box(n: Node, pr: Dict[str, Any], m, r: _R, t: float) -> Optional[Tuple[float, float, float, float]]:
    """Pixel bounds of ``n`` drawn through ``m`` (its own transform included); groups: union of the children."""
    if n.type != "group":
        return _px_bounds(m, _bbox(n, pr, r, t))
    mc = _move(m, pr["x"], pr["y"])
    boxes = []
    for c in n.children:
        ct = t - c.tshift
        cp = _props(c, ct, r)
        if cp.get("opacity", 1) <= 0.002:
            continue
        loc = _local(c, cp, r, ct)
        b = _px_box(c, cp, mc if loc is None else _mul(mc, loc), r, ct)
        if b is not None:
            if (cp.get("blur") or 0) > 0.01:
                pad = cp["blur"] * 3 * _size_of(mc)
                b = (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)
            boxes.append(b)
    if not boxes:
        return None
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def _layer_for(box, pad: float, limit):
    """(layer, x, y) for pixel ``box`` + ``pad``, cut to ``limit`` (canvas + margin); None when empty."""
    from PIL import Image
    x0, y0 = math.floor(box[0] - pad), math.floor(box[1] - pad)
    x1, y1 = math.ceil(box[2] + pad), math.ceil(box[3] + pad)
    if limit is not None:
        x0, y0 = max(x0, math.floor(limit[0])), max(y0, math.floor(limit[1]))
        x1, y1 = min(x1, math.ceil(limit[2])), min(y1, math.ceil(limit[3]))
    if x1 <= x0 or y1 <= y0:
        return None
    return Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0)), x0, y0


def _opaque(img) -> bool:
    """Every px of RGBA ``img`` fully opaque (remembered on the image: cached pictures)."""
    hit = getattr(img, "_outis_opaque", None)
    if hit is None:
        hit = img.mode == "RGB" or img.mode == "RGBA" and img.getchannel("A").getextrema()[0] == 255
        try:
            img._outis_opaque = hit
        except AttributeError:
            pass
    return hit


def _warp(src, a, out_limit=None, fast=False):
    """Affine ``a`` (src pixel -> canvas pixel) applied to RGBA ``src`` -> (layer, x, y); premultiplied, bicubic
    (bilinear when ``fast``: drafts). Only the part of ``src`` the layer samples is converted (none when
    opaque: premultiplying changes nothing); an unrotated, unflipped enlargement resamples its inside with
    ``resize`` (separable: ~3x faster, the same bicubic taps) and only the edge rows / columns through the
    affine transform (a px whose centre maps outside ``src`` stays clear, as before)."""
    from PIL import Image
    w, h = src.size
    x0, y0, x1, y1 = _px_bounds(a, (0, 0, w, h))
    if out_limit is not None:
        x0, y0 = max(x0, out_limit[0]), max(y0, out_limit[1])
        x1, y1 = min(x1, out_limit[2]), min(y1, out_limit[3])
    nx, ny = math.floor(x0), math.floor(y0)
    size = (max(1, math.ceil(x1) - nx), max(1, math.ceil(y1) - ny))
    if x1 <= x0 or y1 <= y0:
        return None, nx, ny
    A, B, C, D, E, F = a
    det = A * D - B * C
    if abs(det) < 1e-12:
        return None, nx, ny
    data = [D / det, -C / det, (D * (nx - E) - C * (ny - F)) / det,
            -B / det, A / det, (-B * (nx - E) + A * (ny - F)) / det]
    rs = Image.Resampling.BILINEAR if fast else Image.Resampling.BICUBIC
    sup = 2 if not fast else 1
    fx0, fy0, fx1, fy1 = _src_box(data, size)
    cx0, cy0 = max(0, math.floor(fx0) - sup - 1), max(0, math.floor(fy0) - sup - 1)
    cx1, cy1 = min(w, math.ceil(fx1) + sup + 1), min(h, math.ceil(fy1) + sup + 1)
    if cx1 <= cx0 or cy1 <= cy0:
        return None, nx, ny
    part = src if (cx0, cy0, cx1, cy1) == (0, 0, w, h) else src.crop((cx0, cy0, cx1, cy1))
    opaque = _opaque(src)
    if not opaque:
        part = part.convert("RGBa")
    data[2] -= cx0
    data[5] -= cy0
    if abs(B) < 1e-12 and abs(C) < 1e-12 and A >= 1.0 and D >= 1.0:
        out = _warp_axis(part, data, size, rs, sup)
    else:
        out = _affine(part, size, tuple(data), rs)
    return (out if opaque else out.convert("RGBA")), nx, ny


def _affine(part, size, data, rs):
    """``transform`` on premultiplied (RGBa) or opaque RGBA px as they are (PIL's own call premultiplies RGBA
    again: two passes that change nothing on opaque px)."""
    from PIL import Image
    if part.mode != "RGBA":
        return part.transform(size, Image.Transform.AFFINE, data, resample=rs)
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    out.im.transform((0, 0) + tuple(size), part.im, Image.Transform.AFFINE, data, rs, 1)
    return out


def _resize(part, size, rs, box):
    """``resize`` the same way (no premultiply round trip on opaque RGBA px)."""
    if part.mode != "RGBA":
        return part.resize(size, rs, box=box)
    return part._new(part.im.resize(tuple(size), rs, box))


def _src_box(data, size):
    """Source-px box the centres of a ``size`` layer map to through inverse affine ``data``."""
    xs, ys = [], []
    for u, v in ((0.5, 0.5), (size[0] - 0.5, 0.5), (0.5, size[1] - 0.5), (size[0] - 0.5, size[1] - 0.5)):
        xs.append(data[0] * u + data[1] * v + data[2])
        ys.append(data[3] * u + data[4] * v + data[5])
    return min(xs), min(ys), max(xs), max(ys)


def _warp_axis(part, data, size, rs, sup):
    """An axis-aligned enlargement of ``part`` into a ``size`` layer: px whose filter taps all fall inside ``part``
    by ``resize``, the rim by the transform (edge taps clamp there, resize renormalises)."""
    from PIL import Image
    sx, ox, sy, oy = data[0], data[2], data[4], data[5]
    W, H = size
    pw, ph = part.size

    def span(s, o, n, lo, hi):
        a = math.ceil((lo + sup + 0.5 - o) / s - 0.5)
        b = math.floor((hi - sup - 0.5 - o) / s - 0.5) + 1
        return max(0, a), min(n, b)
    u0, u1 = span(sx, ox, W, 0.0, float(pw))
    v0, v1 = span(sy, oy, H, 0.0, float(ph))
    if u1 - u0 < 8 or v1 - v0 < 8:
        return _affine(part, size, tuple(data), rs)
    out = Image.new(part.mode, size, (0, 0, 0, 0))
    box = (sx * u0 + ox, sy * v0 + oy, sx * u1 + ox, sy * v1 + oy)
    out.paste(_resize(part, (u1 - u0, v1 - v0), rs, box), (u0, v0))
    for ra, rb, ca, cb in ((0, v0, 0, W), (v1, H, 0, W), (v0, v1, 0, u0), (v0, v1, u1, W)):
        if rb > ra and cb > ca:
            d = (data[0], data[1], data[2] + data[0] * ca, data[3], data[4], data[5] + data[4] * ra)
            out.paste(_affine(part, (cb - ca, rb - ra), d, rs), (ca, ra))
    return out


def _warp_kept(n: Node, pic, a, limit, r: "_R"):
    """``_warp`` of a picture element, kept per element while picture, transform and limit stay the same (a still
    camera: the sky / ground layers warped once, not every frame). Kept warps are bounded by
    VISUAL_SCENE_WARP_KEEP_PX; the entry holds ``pic`` so its id names it."""
    from src import constants as C
    fast = bool(getattr(r, "draft", False)) or n.type == "gradient"
    key = (id(pic), tuple(a), tuple(limit) if limit is not None else None, fast)
    kept = r.warps.get(n.path)
    if kept is not None and kept[0] == key:
        return kept[2]
    out = _warp(pic, a, limit, key[3])
    px = out[0].width * out[0].height if out[0] is not None else 0
    if kept is not None:
        r.warps_px -= kept[3]
        del r.warps[n.path]
    if px and px <= C.VISUAL_SCENE_WARP_KEEP_PX:
        while r.warps and r.warps_px + px > C.VISUAL_SCENE_WARP_KEEP_PX:
            r.warps_px -= r.warps.pop(next(iter(r.warps)))[3]
        r.warps[n.path] = (key, pic, out, px)
        r.warps_px += px
    return out


def _pad_layer(layer, lx: int, ly: int, pad: int):
    from PIL import Image
    if pad <= 0:
        return layer, lx, ly
    out = Image.new("RGBA", (layer.width + 2 * pad, layer.height + 2 * pad), (0, 0, 0, 0))
    out.paste(layer, (pad, pad))
    return out, lx - pad, ly - pad


def _clip_mask(layer, lx: int, ly: int, rect, m):
    """Zero alpha outside clip ``rect`` (parent logical coords) drawn through ``m``."""
    from PIL import Image, ImageChops, ImageDraw
    mask = Image.new("L", layer.size, 0)
    x0, y0, x1, y1 = rect
    if _axis(m):
        (a, b), (c, d) = _ap(m, x0, y0), _ap(m, x1, y1)
        a, c = sorted((round(a) - lx, round(c) - lx))
        b, d = sorted((round(b) - ly, round(d) - ly))
        if c > a and d > b:
            ImageDraw.Draw(mask).rectangle((a, b, c - 1, d - 1), fill=255)
    else:
        pts = [(px - lx, py - ly) for px, py in (_ap(m, x0, y0), _ap(m, x1, y0), _ap(m, x1, y1), _ap(m, x0, y1))]
        ImageDraw.Draw(mask).polygon(pts, fill=255)
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
    return layer


def _limit(img, m, bpad: float = 0.0) -> Tuple[float, float, float, float]:
    """Canvas bounds plus a margin (blur bleeds in from outside)."""
    pad = max(64 * max(1.0, _size_of(m)), 2 * bpad)
    return -pad, -pad, img.width + pad, img.height + pad


def _draw_node(img, n: Node, t: float, m, r: _R):
    """Draw ``n`` at parent time ``t`` (its own time = t - tshift) through affine ``m`` (parent coords ->
    canvas pixels). Vector shapes go straight through the composed transform; text off a plain shift, pictures,
    and anything blurred / blended / clipped / faded with more than one paint use a layer."""
    if n.props.get("_fx_mb") and not getattr(r, "_fx_motion", False):
        from src.gallery.visuals import effects as FX
        return FX.draw_motion(img, n, t, m, r, _draw_node)
    t = t - n.tshift
    pr = _props(n, t, r)
    op = pr.get("opacity", 1)
    if op <= 0.002:
        return
    if n.props.get("_attach"):
        m = _attach_m(n, pr, t, m, r)
    sx, sy = _scales(pr)
    if abs(sx) <= 1e-4 or abs(sy) <= 1e-4:
        return
    clip = _clip_rect(pr)
    if clip is not None and (clip[2] <= clip[0] or clip[3] <= clip[1]):
        return
    loc = _local(n, pr, r, t)
    mn = m if loc is None else _mul(m, loc)
    blur = float(pr.get("blur") or 0.0)
    blend = pr.get("blend", "normal")
    fx = pr.get("_fx")
    effects = blur > 0.01 or blend != "normal" or clip is not None or bool(fx)
    bpad = blur * 3 * _size_of(m) if blur > 0.01 else 0.0
    fx_text = None
    if fx:
        from src.gallery.visuals import effects as FX
        bpad += FX.pad(fx, _size_of(m))
    limit = _limit(img, m, bpad)
    k = r.k
    if n.type == "group":
        mc = _move(mn, pr["x"], pr["y"])
        if not effects and op >= 0.999:
            for c in _ordered(n.children, t, r):
                _draw_node(img, c, t, mc, r)
            return
        box = _px_box(n, pr, mn, r, t)
        made = _layer_for(box, bpad, limit) if box is not None else None
        if made is None:
            return
        layer, lx, ly = made
        inner = (mc[0], mc[1], mc[2], mc[3], mc[4] - lx, mc[5] - ly)
        for c in _ordered(n.children, t, r):
            _draw_node(layer, c, t, inner, r)
        if fx and any(p.get("text") == "exclude" for p in fx):
            fx_text = (lambda: FX.text_mask_of(n.children, t, inner, r, layer.size))
    elif n.type in _VECTOR:
        fade = op < 0.999
        if not effects and (not fade or img.mode == "RGB" and _single_paint(n, pr)):
            _draw_vec(img, n, pr, mn, r, op if fade else None)
            return
        made = _layer_for(_px_bounds(mn, _bbox(n, pr, r, t)), bpad, limit)
        if made is None:
            return
        layer, lx, ly = made
        _draw_vec(layer, n, pr, (mn[0], mn[1], mn[2], mn[3], mn[4] - lx, mn[5] - ly), r)
    elif n.type == "text":
        if not effects and op >= 0.999 and _is_shift(mn, k):
            _draw_text(img, pr, mn[4] / k, mn[5] / k, r)
            return
        b = _bbox(n, pr, r, t)
        tx, ty = math.floor(b[0] * k), math.floor(b[1] * k)
        made = _layer_for((tx, ty, b[2] * k, b[3] * k), 0, None)
        if made is None:
            return
        local, tx, ty = made
        _draw_text(local, pr, -tx / k, -ty / k, r)
        a = _mul(mn, (1 / k, 0.0, 0.0, 1 / k, tx / k, ty / k))
        if _is_shift(a, 1.0):
            layer, lx, ly = local, int(round(a[4])), int(round(a[5]))
        else:
            layer, lx, ly = _warp(local, a, limit, getattr(r, "draft", False))
            if layer is None:
                return
        layer, lx, ly = _pad_layer(layer, lx, ly, int(math.ceil(bpad)))
    else:
        pic = (_image_layer(n, pr, r) if n.type == "image" else _sprite_layer(n, pr, r, t) if n.type == "sprite"
               else _gradient_layer(pr, r) if n.type == "gradient" else _noise_layer(pr, r, t))
        a = _mul(mn, (1 / k, 0.0, 0.0, 1 / k, pr["x"], pr["y"]))
        if _is_shift(a, 1.0):
            layer, lx, ly = pic, int(round(a[4])), int(round(a[5]))
            if op < 0.999 or clip is not None or bpad:
                layer = pic.copy()
        else:
            layer, lx, ly = _warp_kept(n, pic, a, limit, r)
            if layer is None:
                return
            if op < 0.999 or clip is not None or fx:
                layer = layer.copy()
        layer, lx, ly = _pad_layer(layer, lx, ly, int(math.ceil(bpad)))
    if blur > 0.01:
        layer = _blur_layer(layer, blur * _size_of(m), fast=getattr(r, "draft", False))
    if fx:
        layer = FX.apply_layer(fx, layer, t, {"u": _size_of(m), "_seed": len(n.path), "dur": r.d.get("duration") or 0.0,
                                              "_pal": r.p, "_xy": (lx, ly), "_ss": getattr(r, "ss", 1),
                                              "_to_px": (lambda X, Y, _m=m: _ap(_m, X, Y)),
                                              "_frame": (float(r.d.get("width") or 0), float(r.d.get("height") or 0))},
                               fx_text)
    if clip is not None:
        layer = _clip_mask(layer, lx, ly, clip, m)
    if op < 0.999:
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * op + 0.5)))
    _composite(img, layer, lx, ly, blend)


def _palette(palette, theme, style) -> Palette:
    if palette is not None:
        return palette
    from src.gallery.visuals.theme import palette as make, style as find
    return make(theme or "dark", find(style or "classic").name)


def _with_defaults(spec: Any, defaults=None):
    """(clean d, Defaults): ``defaults`` or ``spec["_defaults"]`` or the settings; their fps fills a missing fps."""
    from src.gallery.visuals.defaults import Defaults, current
    if isinstance(spec, dict) and spec.get("_clean") is True:
        dflt = defaults or spec.get("_dflt") or current()
        return spec, dflt
    dflt = defaults
    if dflt is None and isinstance(spec, dict) and isinstance(spec.get("_defaults"), Defaults):
        dflt = spec["_defaults"]
    dflt = dflt or current()
    if isinstance(spec, dict):
        inner = spec.get("scene") if isinstance(spec.get("scene"), dict) else {}
        if "fps" not in spec and "fps" not in inner:
            spec = {**spec, "fps": dflt.fps}
    d = validate(spec)
    d["_dflt"] = dflt
    return d, dflt


def quality_of(value: Any, dflt=None) -> str:
    """draft | final: the call's value, else ``Defaults.quality``, else final."""
    from src.constants import VISUAL_SCENE_QUALITIES
    for q in (value, getattr(dflt, "quality", None)):
        q = str(q or "").strip().lower()
        if q in VISUAL_SCENE_QUALITIES or q == "check":
            return q
    return "final"


class _Job:
    """One render's fixed state: output size / fps / frame count (draft or final), the static base and the
    static runs between moving elements (cached layers). ``frame(i)`` draws frame i; same pixels in any
    process."""

    def __init__(self, d: Dict[str, Any], p: Palette, images: Dict[str, Any], rgba: bool,
                 fonts: Tuple[str, str, Tuple[str, int]], quality: str, out: Optional[Tuple[float, float]] = None):
        from src import constants as c
        self.d, self.p, self.images, self.rgba, self.fonts, self.quality = d, p, images, rgba, fonts, quality
        W, H = d["width"], d["height"]
        f, fps, count = 1.0, d["fps"], d["frames"]
        self.draft = quality in ("draft", "check") and count > 1
        if self.draft:
            check = quality == "check"
            f = min(1.0, (c.VISUAL_SCENE_CHECK_SIDE if check else c.VISUAL_SCENE_DRAFT_SIDE) / max(1, min(W, H)))
            fps = min(fps, float(c.VISUAL_SCENE_CHECK_FPS if check else c.VISUAL_SCENE_DRAFT_FPS))
            count = max(2, int(round(d["duration"] * fps)))
        elif out and count > 1:
            f, fps = float(out[0]), float(out[1])
            count = max(2, int(round(d["duration"] * fps)))
        elif out:
            f = float(out[0])
        self.scale, self.fps, self.count = f, fps, count
        self.width, self.height = max(1, int(round(W * f))), max(1, int(round(H * f)))
        self.ss = 1 if self.draft else c.VISUAL_SCENE_SUPERSAMPLE
        self._ready = False

    def ms(self, i: int) -> int:
        step = 1000.0 / self.fps
        return int(round((i + 1) * step)) - int(round(i * step))

    def t(self, i: int) -> float:
        return i / self.fps if self.count > 1 else 0.0

    def _prepare(self):
        from PIL import Image
        d, ss = self.d, self.ss
        r = _R(d, self.p, self.images, float(ss) * self.scale)
        r.font, r.app_font, r.head = self.fonts
        r.draft = self.draft
        r.ss = ss
        self.r = r
        self.m = (r.k, 0.0, 0.0, r.k, 0.0, 0.0)
        size = (self.width * ss, self.height * ss)
        if self.rgba and not d.get("_keep_bg"):
            base = Image.new("RGBA", size, (0, 0, 0, 0))
        elif self.rgba:
            base = Image.new("RGBA", size, resolve_colour(self.p, d["background"]) or self.p.bg)
        else:
            base = Image.new("RGB", size, resolve_colour(self.p, d["background"]) or self.p.bg)
        nodes: List[Node] = d["nodes"]
        if any(n.props.get("_zg") for n in _walk(nodes)):
            _freeze_ground(nodes, _R(d, self.p, self.images, 1.0))
            _sort_static_z(nodes)
        self.order_moves = _z_moves(nodes)
        static = 0
        if not self.order_moves:
            while static < len(nodes) and not nodes[static].animated():
                static += 1
        for n in nodes[:static]:
            _draw_node(base, n, 0.0, self.m, r)
        self.base, self.static = base, static
        rest, tail = list(nodes[static:]), []
        while not self.order_moves and rest and _tail_ok(rest[-1]):
            tail.insert(0, rest.pop())
        self.steps = self._runs(rest) if not self.order_moves else [("node", n) for n in nodes]
        self.tail = self._tail(tail)
        self._ready = True

    def _tail(self, nodes: List[Node]):
        """Still pictures over everything (vignettes, grain): drawn at output size after the supersample
        reduce (a quarter of the pixels; they need no anti-aliasing)."""
        if not nodes:
            return []
        r1 = _R(self.d, self.p, self.images, self.scale)
        r1.font, r1.app_font, r1.head = self.fonts
        m1 = (self.scale, 0.0, 0.0, self.scale, 0.0, 0.0)
        self.r1, self.m1 = r1, m1
        steps, run = [], []
        for n in nodes + [None]:
            if n is not None and n.props.get("blend", "normal") == "normal":
                run.append(n)
                continue
            if run:
                steps.append(("layer",) + self._flat(run, (self.width, self.height), m1, r1))
                run = []
            if n is not None:
                steps.append(("node", n))
        return steps

    def _runs(self, nodes: List[Node]):
        """Moving elements stay per frame; runs of still ones (normal blend) draw once into a cached layer."""
        steps, run = [], []

        def close():
            if not run:
                return
            if len(run) == 1 and run[0].type in _VECTOR:
                steps.append(("node", run[0]))
            else:
                steps.append(("layer",) + self._flat(run, self.base.size, self.m, self.r))
            run.clear()
        for n in nodes:
            if not n.animated() and n.props.get("blend", "normal") == "normal":
                run.append(n)
                continue
            close()
            steps.append(("node", n))
        close()
        return steps

    def _flat(self, run: List[Node], size, m, r):
        from PIL import Image
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        for n in run:
            _draw_node(layer, n, 0.0, m, r)
        box = layer.getchannel("A").getbbox()
        if box is None:
            return None, 0, 0
        return layer.crop(box), box[0], box[1]

    def frame(self, i: int):
        if not self._ready:
            self._prepare()
        t = self.t(i)
        img = self.draw_at(t)
        if self.d.get("post"):
            from src.gallery.visuals import effects
            img = effects.frame_post(self, img, t, i)
        return img

    def draw_at(self, t: float):
        """The frame at time ``t`` before frame effects (sub-frames for motion blur use it too)."""
        moving = self.static < len(self.d["nodes"])
        from src.gallery.visuals.canvas import agg_image
        img = agg_image(self.base) if moving else self.base
        if self.order_moves:
            for n in _ordered(self.d["nodes"], t, self.r):
                _draw_node(img, n, t, self.m, self.r)
        else:
            for step in self.steps:
                if step[0] == "node":
                    _draw_node(img, step[1], t, self.m, self.r)
                elif step[1] is not None:
                    _composite(img, step[1], step[2], step[3])
        if self.ss > 1:
            img = img.convert("RGBa").reduce(self.ss).convert("RGBA") if self.rgba else img.reduce(self.ss)
        if img.size != (self.width, self.height):
            img = img.resize((self.width, self.height))
        for step in self.tail:
            if step[0] == "node":
                _draw_node(img, step[1], t, self.m1, self.r1)
            elif step[1] is not None:
                _composite(img, step[1], step[2], step[3])
        return img


def _tail_ok(n: Node) -> bool:
    """A still, untransformed picture layer (gradient / noise / image): fine at output size."""
    pr = n.props
    return not n.animated() and n.type in ("gradient", "noise", "image") and _plain({**pr, "opacity": 1}) \
        and (pr.get("blur") or 0) <= 0.01 and pr.get("clip_w") is None and n.along is None


def _job(spec: Any, *, theme=None, style="classic", palette=None, images=None, alpha=None, defaults=None,
         quality=None, out=None) -> Tuple[_Job, Dict[str, Any]]:
    """(job, payload for render processes). ``out`` : (scale, fps) of the output."""
    from src.gallery.visuals.defaults import heading_of
    d, dflt = _with_defaults(spec, defaults)
    p = _palette(palette, theme or dflt.theme, style)
    app = dflt.app_font
    font = app if d["font"] == "theme" else (d["font"] or dflt.font)
    fonts = (font, app, heading_of(font))
    rgba = d["transparent"] if alpha is None else bool(alpha)
    q = quality_of(quality, dflt)
    job = _Job(d, p, images or {}, rgba, fonts, q, out)
    job.dflt = dflt
    payload = {"src": d.get("_src"), "palette": p, "images": images or {}, "rgba": rgba, "fonts": fonts,
               "quality": q, "defaults": dflt, "heading": T.HEADING_OVER.get(), "out": out}
    return job, payload


def job_from_payload(payload: Dict[str, Any]) -> _Job:
    """Render process side: the same job from its payload (scene validated again: expressions are closures)."""
    from src.gallery.visuals import defaults as DF
    DF.CURRENT.set(payload["defaults"])
    T.HEADING_OVER.set(payload["heading"])
    d, _dflt = _with_defaults(payload["src"], payload["defaults"])
    return _Job(d, payload["palette"], payload["images"], payload["rgba"], payload["fonts"], payload["quality"],
                payload.get("out"))


def _frames(job: _Job, payload: Dict[str, Any], deadline: Optional[float], workers: Optional[int]):
    """(frame, ms) in order: render processes when the work is big enough, else this one."""
    from src.constants import VISUAL_SCENE_RENDER_SECONDS
    from src.gallery.visuals import render_pool

    def late(i):
        return VisualError(f"Rendering stopped at frame {i + 1} of {job.count}: over the "
                           f"{VISUAL_SCENE_RENDER_SECONDS}s render limit. Lower fps, duration or size, or use "
                           "quality draft while trying ideas.")
    done = 0
    n = render_pool.workers_for(job.count, job.width * job.height, workers)
    if n > 1 and payload.get("src") is not None:
        try:
            for frame in render_pool.frames(payload, job.count, n, deadline):
                if deadline is not None and time.monotonic() > deadline:
                    raise late(done)
                yield frame, job.ms(done)
                done += 1
            return
        except render_pool.Unavailable:
            pass
        except render_pool.Late as exc:
            raise late(exc.frame)
    for i in range(done, job.count):
        if deadline is not None and time.monotonic() > deadline:
            raise late(i)
        yield job.frame(i), job.ms(i)


def iter_frames(spec: Any, *, theme: Optional[str] = None, style: Optional[str] = "classic",
                palette: Optional[Palette] = None, images: Optional[Dict[str, Any]] = None,
                alpha: Optional[bool] = None, deadline: Optional[float] = None,
                defaults=None, quality: Optional[str] = None,
                workers: Optional[int] = None, out=None) -> Iterator[Tuple[Any, int]]:
    """Yield (PIL frame, duration ms) one at a time; RGBA on a transparent canvas when ``alpha``.
    Font / theme / fps not in the spec come from ``defaults`` (``defaults.Defaults``; default the settings).
    ``quality`` draft = shorter side <= VISUAL_SCENE_DRAFT_SIDE, fps <= VISUAL_SCENE_DRAFT_FPS (default
    ``Defaults.quality``, else final). ``workers``: render processes (None = auto, 1 = this process only)."""
    job, payload = _job(spec, theme=theme, style=style, palette=palette, images=images, alpha=alpha,
                        defaults=defaults, quality=quality, out=out)
    yield from _frames(job, payload, deadline, workers)


def world_transform(spec: Any, id: str, t: float = 0.0, *, defaults=None) -> Tuple[float, ...]:
    """Affine (a, b, c, d, e, f) from element ``id``'s own frame (group: its children's coordinates; shape: the
    coordinates its x, y are given in, its own rotate / scale applied) to scene px: X = a*x + c*y + e,
    Y = b*x + d*y + f. KeyError when no element has that id."""
    d, dflt = _with_defaults(spec, defaults)
    r = _R(d, _palette(None, dflt.theme, "classic"), {}, 1.0)
    r.font, r.app_font = dflt.font, dflt.app_font
    r.head = (dflt.heading[0], dflt.heading[1])

    def walk(nodes, tt, m):
        for n in nodes:
            nt = tt - n.tshift
            pr = _props(n, nt, r)
            if n.props.get("_attach"):
                m = _attach_m(n, pr, nt, m, r)
            loc = _local(n, pr, r, nt)
            mn = m if loc is None else _mul(m, loc)
            if n.type == "group":
                mc = _move(mn, pr["x"], pr["y"])
                if n.id == id:
                    return mc
                hit = walk(n.children, nt, mc)
                if hit is not None:
                    return hit
            elif n.id == id:
                return mn
        return None
    out = walk(d["nodes"], float(t), _ID)
    if out is None:
        raise KeyError(id)
    return out


def _attach_check(v: _V, nodes: List[Node]) -> None:
    """Attach targets are element ids in this scene, and no loops."""
    ids = {n.id: n for n in _walk(nodes) if n.id}
    for n in _walk(nodes):
        for e in n.props.get("_attach") or ():
            if e["to"] not in ids:
                v.err(e["where"] + ".to", f"no element has id {e['to']!r}; ids: {', '.join(sorted(ids)) or '(none)'}"
                      + _close(e["to"], tuple(ids)))
    for n in _walk(nodes):
        seen, cur = [n.id or n.path], n
        while cur is not None and cur.props.get("_attach"):
            nxt = ids.get(cur.props["_attach"][0]["to"])
            if nxt is None:
                break
            if (nxt.id or nxt.path) in seen:
                v.err(n.path + ".attach", "attach goes round in a loop (" + " -> ".join(seen + [nxt.id]) + ")")
                break
            seen.append(nxt.id or nxt.path)
            cur = nxt


def _el_point(n: Node, pr: Dict[str, Any], point: str) -> Tuple[float, float]:
    """An attach point on a shape element, in its frame: its own x, y ("joint"), or the top / centre / bottom
    middle of its box (rect / image / sprite: x, y = top left; circle: x, y = centre; text: x, y = the
    baseline anchor). A face, hat or label attached to a moving circle / text block sits on it."""
    x, y = float(pr.get("x", 0.0) or 0.0), float(pr.get("y", 0.0) or 0.0)
    if point == "joint":
        return x, y
    if point == "grip":
        point = "centre"
    if n.type in ("rect", "image", "sprite", "gradient"):
        w, h = float(pr.get("w", 0.0) or 0.0), float(pr.get("h", 0.0) or 0.0)
        return x + w / 2, y + {"top": 0.0, "centre": h / 2, "bottom": h}.get(point, 0.0)
    if n.type == "circle":
        rr = float(pr.get("r", 0.0) or 0.0)
        return x, y + {"top": -rr, "centre": 0.0, "bottom": rr}.get(point, 0.0)
    if n.type == "text":
        sz = float(pr.get("size", 0.0) or 0.0)
        anchor = str(pr.get("anchor") or "start")
        wide = len(str(pr.get("text") or "")) * sz * 0.55
        cx = x + {"start": wide / 2, "end": -wide / 2}.get(anchor, 0.0)
        return cx, y + {"top": -sz, "centre": -sz * 0.35, "bottom": 0.0}.get(point, 0.0)
    return x, y


def _find_world(r: _R, target: str, t: float, depth: int = 0, point: str = ""):
    """Canvas affine of element ``target``'s own frame at time t (attach-aware), cached per (id, t). ``point``: the
    frame moved to that point of the element (``_el_point``)."""
    from src import constants as c
    cache = r.__dict__.setdefault("_attach_cache", {})
    key = (target, round(t, 5), point)
    if key in cache:
        return cache[key]
    if depth > c.ATTACH_MAX_DEPTH:
        return None
    base = (r.k, 0.0, 0.0, r.k, 0.0, 0.0)

    def walk(nodes, tt, m):
        for n in nodes:
            nt = tt - n.tshift
            pr = _props(n, nt, r)
            if n.props.get("_attach"):
                m2 = _attach_m(n, pr, nt, m, r, depth + 1)
            else:
                m2 = m
            loc = _local(n, pr, r, nt)
            mn = m2 if loc is None else _mul(m2, loc)
            if n.type == "group":
                mc = _move(mn, pr["x"], pr["y"])
                if n.id == target:
                    return mc
                hit = walk(n.children, nt, mc)
                if hit is not None:
                    return hit
            elif n.id == target:
                return _move(mn, *_el_point(n, pr, point)) if point else mn
        return None
    out = walk(r.d["nodes"], t, base)
    if len(cache) > 20000:
        cache.clear()
    cache[key] = out
    return out


def _attach_m(n: Node, pr: Dict[str, Any], t: float, m, r: _R, depth: int = 0):
    """The parent transform for an attached element at time t: its own x, y point sits on the target's frame point
    ``at`` (target-frame px), turned / scaled with the target per follow; before the first attach as placed;
    after a detach it keeps the world place it had."""
    from src.gallery.visuals import attach as AT
    evs = n.props["_attach"]
    e = AT.active(evs, t)
    when = t
    if e is None:
        e = AT.last_ended(evs, t)
        if e is None:
            return m
        when = e["t1"]
    w = _find_world(r, e["to"], when, depth, e.get("point") or "joint")
    if w is None:
        return m
    rot, scl = AT.flags(e["follow"])
    dx, dy = e["at"]
    px, py = _ap(w, dx, dy)
    if rot and scl:
        lin = w[:4]
    else:
        sx = math.hypot(w[0], w[1]) / max(1e-9, r.k)
        ang = math.atan2(w[1], w[0])
        sc = (sx if scl else 1.0) * r.k
        if rot:
            lin = (math.cos(ang) * sc, math.sin(ang) * sc, -math.sin(ang) * sc, math.cos(ang) * sc)
        else:
            lin = (sc, 0.0, 0.0, sc)
    own = pr if when == t else _props(n, when, r)
    ox, oy = float(own.get("x", 0.0) or 0.0), float(own.get("y", 0.0) or 0.0)
    a, b, c2, d = lin
    return a, b, c2, d, px - (a * ox + c2 * oy), py - (b * ox + d * oy)


def world_point(spec: Any, id: str, t: float = 0.0, point: Tuple[float, float] = (0.0, 0.0),
                *, defaults=None) -> Tuple[float, float]:
    """Scene px of ``point`` in element ``id``'s own frame at time ``t`` (see ``world_transform``)."""
    return _ap(world_transform(spec, id, t, defaults=defaults), float(point[0]), float(point[1]))


@dataclass
class Rendered:
    fmt: str
    width: int
    height: int
    frames: int
    duration_ms: int
    bytes: int
    lossy: bool = False
    quality: Optional[int] = None
    alpha: bool = False
    notes: List[str] = field(default_factory=list)
    poster_ms: int = 0
    draft: bool = False
    fps: float = 0.0
    data: Optional[bytes] = None
    path: Optional[str] = None
    d: Optional[Dict[str, Any]] = None


def output_cap() -> int:
    """Encoded size cap in bytes (setting image_visual_max_mb)."""
    from src.constants import BYTES_PER_MB, VISUAL_OUTPUT_MAX_MB_DEFAULT, VISUAL_OUTPUT_MAX_MB_RANGE
    try:
        from src.settings.read import setting_int
        mb = setting_int("image_visual_max_mb", *VISUAL_OUTPUT_MAX_MB_RANGE)
    except Exception:
        mb = VISUAL_OUTPUT_MAX_MB_DEFAULT
    return int(mb) * BYTES_PER_MB


def _mb(n: int) -> str:
    """Bytes as a number of MB ('12.5')."""
    return f"{n / 1024 ** 2:.1f}".rstrip("0").rstrip(".")


def size_text(n: int) -> str:
    """Bytes as '12.5 MB' / '300 KB'."""
    return f"{_mb(n)} MB" if n >= 1024 ** 2 else f"{max(1, round(n / 1024))} KB"


class _PosterPick:
    """Poster time: the scene's ``poster``, else (when the first frame is empty: intros from black) the frame
    furthest from the first one; 0 = the first frame."""

    def __init__(self, d: Dict[str, Any], rgba: bool):
        self.given = d.get("poster")
        self.rgba = rgba
        self.first = None
        self.empty = False
        self.best = (0.5, 0)  # (difference, ms): a frame must differ by more than this

    def _small(self, frame):
        return (frame.getchannel("A") if self.rgba else frame.convert("L")).reduce(8)

    def see(self, i: int, frame, start_ms: int, ms: int):
        if self.given is not None or (i > 0 and not self.empty):
            return
        from PIL import ImageChops, ImageStat
        small = self._small(frame)
        if i == 0:
            self.first = small
            self.empty = ImageStat.Stat(small).stddev[0] < 3.0
            return
        diff = ImageStat.Stat(ImageChops.difference(small, self.first)).mean[0]
        if diff > self.best[0] + 0.05:
            self.best = (diff, start_ms + ms // 2)

    def ms(self) -> int:
        if self.given is not None:
            return int(round(self.given * 1000))
        return int(self.best[1]) if self.empty else 0


def render_scene(spec: Any, out: Any = None, *, fmt: Optional[str] = None, theme: Optional[str] = None,
                 style: Optional[str] = "classic", palette: Optional[Palette] = None,
                 images: Optional[Dict[str, Any]] = None, alpha: Optional[bool] = None,
                 max_bytes: Optional[int] = None, lossy: Any = "auto", lossy_above: Optional[int] = None,
                 defaults=None, quality: Optional[str] = None, workers: Optional[int] = None) -> Rendered:
    """Validate + render + encode, streaming (see module doc). ``quality`` draft | final (default
    ``Defaults.quality``, else final); ``workers`` render processes (None = auto)."""
    from src import constants as c
    from src.gallery.visuals.encode import FrameWriter, TooBig, norm_format
    job, payload = _job(spec, theme=theme, style=style, palette=palette, images=images, alpha=alpha,
                        defaults=defaults, quality=quality)
    d, dflt = job.d, job.dflt
    fmt = norm_format(fmt or dflt.fmt)
    rgba = job.rgba
    cap = int(max_bytes or output_cap())
    above = min(cap, int(lossy_above or c.VISUAL_SCENE_LOSSY_ABOVE))
    qualities = c.VISUAL_SCENE_LOSSY_QUALITIES
    rich_skip = lossy == "auto" and fmt == "webp" and d.get("rich") and d["frames"] > 1
    if rich_skip:
        lossy = True  # grain / gradients / photos / blur: lossless never fits, skip that pass
    if job.draft and fmt == "webp":
        passes = [(False, c.VISUAL_SCENE_DRAFT_QUALITY, cap)]
    elif fmt == "png" or lossy is False:
        passes = [(True, None, cap)]
    elif lossy is True:
        passes = [(False, q, cap) for q in ((c.VISUAL_SCENE_RICH_QUALITY,) if rich_skip else ()) + tuple(qualities)]
        if rich_skip and job.width * job.height > c.VISUAL_SCENE_ANIM_TARGET_ABOVE_PX and len(passes) > 1:
            target = int(c.VISUAL_SCENE_ANIM_TARGET_BPS * max(1.0, float(d.get("duration") or 0)))
            passes[0] = (False, passes[0][1], min(cap, target))
    else:
        passes = [(True, None, above)] + [(False, q, cap) for q in qualities]
    count, W, H = job.count, job.width, job.height
    method = 4 if count * W * H <= c.VISUAL_WEBP_ANIM_FAST_WORK and not job.draft else 0
    deadline = time.monotonic() + c.VISUAL_SCENE_RENDER_SECONDS
    tmp = None
    if out is None:
        fp = io.BytesIO()
    elif isinstance(out, (str, os.PathLike)):
        tmp = os.fspath(out) + ".part"
        fp = open(tmp, "w+b")
    else:
        fp = out
    start = fp.tell()
    notes = list(d["_notes"])
    done = None
    try:
        for k, (lossless, q, limit) in enumerate(passes):
            last = k == len(passes) - 1
            fp.seek(start)
            fp.truncate()
            writer = None
            total_ms = 0
            look = _PosterPick(d, rgba)
            try:
                for i, (frame, ms) in enumerate(_frames(job, payload, deadline, workers)):
                    look.see(i, frame, total_ms, ms)
                    if writer is None:
                        writer = FrameWriter(fp, fmt, frame.size, alpha=rgba, loop=d["loop"], lossless=lossless,
                                             quality=q or 85, method=method, max_bytes=limit,
                                             lossy_method=0 if job.draft else 4)
                    writer.add(frame, ms)
                    total_ms += ms
                    if not last and writer.flushed > c.VISUAL_SCENE_PROJECT_AFTER:
                        projected = writer.projected(count)
                        if projected is not None and projected > limit * 1.25:
                            writer._cancel()
                            raise TooBig(int(projected))
                size = writer.close()
            except TooBig as exc:
                if not last:
                    continue
                what = "animation" if count > 1 else "image"
                how = (f"even as lossy WebP (quality {q})" if not lossless else
                       "as APNG (format webp can fall back to lossy)" if fmt == "png" else "lossless")
                raise VisualError(f"The {what} is over {size_text(cap)} {how} (reached {size_text(exc.written)}): "
                                  "fewer frames (lower fps or shorter), a smaller size or less moving detail. "
                                  f"Cap: Settings > Roles > Image > Options > Advanced > Max visual size ({size_text(cap)}).")
            if job.draft:
                from src.gallery.visuals.effects import DRAFT_SKIP
                skipped = sorted({p["kind"] for p in d.get("post") or [] if p.get("kind") in DRAFT_SKIP})
                enc = f"lossy WebP quality {q}" if q is not None else \
                    ("APNG" if fmt == "png" else "lossless WebP")
                notes.append(f"draft render ({W}x{H}, {job.fps:g} fps, {enc}"
                             + (f"; {', '.join(skipped)} left out, frame effects at half size" if skipped else "")
                             + f"); quality final renders {d['width']}x{d['height']} at {d['fps']:g} fps")
            elif not lossless:
                notes.append(f"encoded as lossy WebP (quality {q})" + (
                    ": grain, gradients, pictures or blur" if rich_skip else f": lossless was over {size_text(above)}"))
            done = Rendered(fmt=fmt, width=W, height=H, frames=count, duration_ms=total_ms if count > 1 else 0,
                            bytes=size, lossy=not lossless, quality=q, alpha=rgba, notes=notes, d=d,
                            poster_ms=look.ms() if count > 1 else 0, draft=job.draft, fps=job.fps)
            break
    except BaseException:
        if tmp:
            fp.close()
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise
    if out is None:
        done.data = fp.getvalue()
    elif tmp:
        fp.close()
        os.replace(tmp, os.fspath(out))
        done.path = os.fspath(out)
    return done


def render_rgba_frames(spec: Any, dest: Any, *, theme: Optional[str] = None, style: Optional[str] = "classic",
                       palette: Optional[Palette] = None, images: Optional[Dict[str, Any]] = None,
                       start: int = 1, defaults=None, size: Optional[Tuple[int, int]] = None,
                       fps: Optional[float] = None, cancel: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """RGBA PNG frames ``dest/00001.png`` ... (ffmpeg image2 pattern %05d) for video tracks: on the scene's own
    ``background`` when it gives one , else transparent (an overlay). -> {frames, fps, width, height,
    duration}. ``images`` default: ``spec["_images"]`` (visual_sources.prepare). ``size`` (box the frames
    fit, aspect kept) / ``fps`` = the video's, drawn at that size (vector content stays sharp, no upscale,
    no doubled frames). The time limit grows with the pass's pixel rate (pixels x frames against the 480p
    preview pass, up to VIDEO_RGBA_RENDER_MAX_SECONDS: a scene that previews in time renders at full size
    too); ``cancel()`` true stops it between frames (VisualError)."""
    if isinstance(spec, dict) and images is None and "_images" in spec:
        images = spec.get("_images") or {}
        spec = {k: v for k, v in spec.items() if k != "_images"}
    d, dflt = _with_defaults(spec, defaults)
    if isinstance(spec, dict) and spec.get("background") not in (None, "") and not d.get("transparent"):
        d = {**d, "_keep_bg": True}
    os.makedirs(os.fspath(dest), exist_ok=True)
    out = None
    if size or fps:
        k = min(size[0] / d["width"], size[1] / d["height"]) if size else 1.0
        out = (k, float(fps or d["fps"]))
    deadline = time.monotonic() + rgba_limit(d, out)
    n, w, h = 0, d["width"], d["height"]
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor
    from src.constants import VIDEO_FRAME_WRITE_THREADS
    pending: deque = deque()
    with ThreadPoolExecutor(VIDEO_FRAME_WRITE_THREADS) as pool:
        for n, (frame, _ms) in enumerate(iter_frames(d, theme=theme, style=style, palette=palette, images=images,
                                                     alpha=True, deadline=deadline, defaults=dflt, quality="final",
                                                     out=out),
                                         start=1):
            if cancel is not None and cancel():
                raise VisualError("render cancelled")
            pending.append(pool.submit(frame.save, os.path.join(os.fspath(dest), f"{n + start - 1:05d}.png"),
                                       compress_level=1))
            while len(pending) > 2 * VIDEO_FRAME_WRITE_THREADS:
                pending.popleft().result()
            w, h = frame.size
        while pending:
            pending.popleft().result()
    rate = out[1] if out and d["frames"] > 1 else d["fps"]
    return {"frames": n, "fps": rate, "width": w, "height": h, "duration": d["duration"]}


def rgba_limit(d: Dict[str, Any], out: Optional[Tuple[float, float]] = None) -> float:
    """Seconds a video frame pass of validated scene ``d`` may take: VISUAL_SCENE_RENDER_SECONDS for the preview's
    pixel rate (VIDEO_RGBA_REF_PIXELS at the scene's fps), more in proportion to pixels x frames, at most
    VIDEO_RGBA_RENDER_MAX_SECONDS. ``out`` = (scale, fps) of the pass."""
    from src.constants import VISUAL_SCENE_RENDER_SECONDS, VIDEO_RGBA_REF_PIXELS, VIDEO_RGBA_RENDER_MAX_SECONDS
    k, rate = (out[0], out[1] / max(1e-6, float(d["fps"]))) if out else (1.0, 1.0)
    load = float(d["width"]) * k * float(d["height"]) * k * rate / VIDEO_RGBA_REF_PIXELS
    return min(VIDEO_RGBA_RENDER_MAX_SECONDS, VISUAL_SCENE_RENDER_SECONDS * max(1.0, load))


PIECE_PREFIX = "_piece_"
PIECE_SPAN = "__s"


def _orders(nodes: List[Node]) -> bool:
    """True when any top-level element (or a group child) sets z."""
    return any("z" in n.tracks or "z" in n.live or n.props.get("_zg") or n.props.get("z") for n in _walk(nodes))


def _label(n: Node) -> str:
    """A readout name: the id up to its first "-" (a character's parts read as the character), else the kind."""
    if n.id and not n.id.startswith("_"):
        return n.id.split("-", 1)[0].split("~", 1)[0] or n.id
    if n.type == "text" and n.props.get("text"):
        return f"text {str(n.props['text'])[:20]!r}"
    if n.type == "group" and n.children:
        inner = {_label(k) for k in n.children}
        if len(inner) == 1 and not next(iter(inner)).startswith("("):
            return inner.pop()
    return f"({n.type})"


def _zword(n: Node) -> str:
    go = n.props.get("_go")
    if go == "feet":
        return " (z ground, by its feet)"
    if go == "rank" and "z" in n.tracks:
        keys = n.tracks["z"]
        when = [f"{k[0] + n.tshift:g} s" for a, k in zip(keys, keys[1:]) if k[1] != a[1]]
        return " (by ground line" + (f"; reorders at {', '.join(when[:3])}" if when else "") + ")"
    if n.props.get("_zg"):
        return " (z ground)" if n.props.get("_zg_wait") else " (z ground, per frame)"
    if n.props.get("_zg_frozen"):
        return " (z ground)"
    if "z" in n.tracks and all(isinstance(k[1], (int, float)) for k in n.tracks["z"]):
        keys = n.tracks["z"]
        later = [f"{k[1]:g} from {k[0] + n.tshift:g} s" for a, k in zip(keys, keys[1:]) if k[1] != a[1]]
        more = f", ... {len(later) - 3} more" if len(later) > 3 else ""
        return f" (z {keys[0][1]:g}" + "".join(f"; {x}" for x in later[:3]) + more + ")"
    if "z" in n.tracks or "z" in n.live:
        return " (z animated; order at 0 s)"
    z = n.props.get("z")
    return f" (z {z:g})" if z else ""


def stacking_order(nodes: List[Node], duration: float = 0.0) -> str:
    """The final draw order per layer at 0 s, back to front, as one line for the result / alt text (an agent checks
    depth without rendering). Internal wrappers (camera planes, layer groups) are looked through; runs of
    one name (a character's parts) read once."""
    from src import constants as c
    r = _R({"duration": duration}, None, {}, 1.0)
    rows: List[Tuple[str, List[str]]] = []

    def put(layer: str, name: str):
        if rows and rows[-1][0] == layer:
            if not rows[-1][1] or rows[-1][1][-1] != name:
                rows[-1][1].append(name)
        else:
            rows.append((layer, [name]))

    def walk(members: List[Node], layer: Optional[str]):
        try:
            got = _ordered(members, 0.0, r)
        except Exception:  # noqa: BLE001
            got = members
        for n in got:
            lay = layer or str(n.props.get("_layer") or c.LAYER_DEFAULT)
            if n.type == "group" and n.id.startswith(PIECE_PREFIX):
                put(lay, n.id[len(PIECE_PREFIX):].split(PIECE_SPAN, 1)[0] + _zword(n))
                continue
            if n.type == "group" and n.id.startswith("_"):
                inner = n.id[len("_layer_"):] if n.id.startswith("_layer_") else None
                walk(list(n.children), inner or layer)
                continue
            put(lay, _label(n) + _zword(n))
    walk(list(nodes), None)
    if not rows:
        return ""
    parts = []
    for layer, names in rows:
        more = f", ... {len(names) - 12} more" if len(names) > 12 else ""
        parts.append(f"{layer}: " + ", ".join(names[:12]) + more)
    return "stacking (back to front): " + "; ".join(parts)


def _relation_pairs(fields: Any) -> set:
    """Unordered id pairs joined by above / below anywhere in the raw scene."""
    out: set = set()

    def scan(x):
        if isinstance(x, dict):
            low = {_snake(k): val for k, val in x.items()}
            for k in ("above", "below"):
                if low.get("id") not in (None, "") and isinstance(low.get(k), str) and low[k]:
                    out.add(frozenset((str(low["id"]).split("-", 1)[0], low[k].split("-", 1)[0])))
            if low.get("id") not in (None, "") and (low.get("front") is True or low.get("back") is True):
                out.add(frozenset((str(low["id"]).split("-", 1)[0],)))
            for val in x.values():
                scan(val)
        elif isinstance(x, list):
            for val in x:
                scan(val)
    scan(fields)
    return out


def tie_notes(nodes: List[Node], duration: float, rel_pairs: set, only: Optional[set] = None,
              order: str = "list order") -> List[str]:
    """Pairs in one layer that overlap at a sampled frame with the same fixed z (or none) and no above / below /
    front / back between them: list order decides, so say so (capped). Only elements with an id (a note can
    name them); moving z and z "ground" are skipped (they decide by themselves). ``only``: labels to check
    (a cutout: its cast)."""
    from src import constants as c
    r = _R({"duration": duration}, None, {}, 1.0)
    rows: Dict[str, List[Node]] = {}

    def walk(members: List[Node], layer: Optional[str]):
        for n in members:
            lay = layer or str(n.props.get("_layer") or c.LAYER_DEFAULT)
            if n.type == "group" and n.id.startswith("_") and not n.id.startswith(PIECE_PREFIX):
                inner = n.id[len("_layer_"):] if n.id.startswith("_layer_") else None
                walk(list(n.children), inner or layer)
                continue
            rows.setdefault(lay, []).append(n)
    walk(list(nodes), None)
    n_t = 1 if duration <= 0 else c.VISUAL_TIE_SAMPLES
    times = [duration * k / max(1, n_t - 1) for k in range(n_t)] if n_t > 1 else [0.0]
    found: List[str] = []
    seen: set = set()
    for lay, members in rows.items():
        named: Dict[str, Any] = {}
        for n in members:
            name = (n.id[len(PIECE_PREFIX):].split(PIECE_SPAN, 1)[0] if n.id.startswith(PIECE_PREFIX)
                    else _label(n))
            if only is not None and name not in only or name.startswith(("(", "text ")):
                continue
            if name not in named and len(named) >= c.VISUAL_TIE_MAX_ITEMS:
                continue
            moving = "z" in n.tracks or "z" in n.live or n.props.get("_zg") or n.props.get("_zg_frozen")
            z = None if moving else float(n.props.get("z") or 0.0)
            boxes = []
            for t in times:
                try:
                    b = _node_bbox(n, r, t - n.tshift, pad=False, visible=True)
                except Exception:  # noqa: BLE001
                    b = None
                boxes.append(b)
            if name in named:
                row = named[name]
                row[0] = row[0] if row[0] == z else None
                row[1] = [p if q is None else q if p is None else (min(p[0], q[0]), min(p[1], q[1]),
                                                                    max(p[2], q[2]), max(p[3], q[3]))
                          for p, q in zip(row[1], boxes)]
            else:
                named[name] = [z, boxes]
        cand = [(k, z, bx) for k, (z, bx) in named.items() if z is not None]
        for i in range(len(cand)):
            for j in range(i + 1, len(cand)):
                (a, za, ba), (b, zb, bb) = cand[i], cand[j]
                key = frozenset((a, b))
                if a == b or za != zb or key in seen or key in rel_pairs or frozenset((a,)) in rel_pairs \
                        or frozenset((b,)) in rel_pairs:
                    continue
                if any(p is not None and q is not None and min(p[2], q[2]) - max(p[0], q[0]) > 0.5
                       and min(p[3], q[3]) - max(p[1], q[1]) > 0.5 for p, q in zip(ba, bb)):
                    seen.add(key)
                    zs = f"the same z ({za:g})" if za else "no z on either"
                    found.append(f"{a} and {b} overlap in {lay} with {zs}; {order} put {b} in front. "
                                 "Give them different z values.")
    if len(found) > c.VISUAL_TIE_MAX_NOTES:
        found = found[:c.VISUAL_TIE_MAX_NOTES] + [f"... {len(found) - c.VISUAL_TIE_MAX_NOTES} more overlapping "
                                                  "pairs decided by list order"]
    return found


def alt_text(d: Dict[str, Any]) -> str:
    if d.get("alt"):
        if d.get("alt_timed") and d["frames"] > 1:
            return f"{d['alt'].rstrip('.')[:388]}. {d['duration']:.1f} s."
        return d["alt"][:400]
    kind = "Animation" if d["frames"] > 1 else "Illustration"
    head = f"{kind}: {d['title']}" if d.get("title") else kind
    words = [n.props.get("text", "") for n in _walk(d["nodes"]) if n.type == "text"]
    words = [w for w in words if w and w != d.get("title") and "{}" not in w][:6]
    detail = ", ".join(words)
    if d["frames"] > 1:
        detail = (detail + "; " if detail else "") + f"{d['duration']:g}s"
    if d.get("stacking"):
        detail = (detail + "; " if detail else "") + d["stacking"]
    return " ".join(f"{head}. {detail}".split())[:600] if detail else head
