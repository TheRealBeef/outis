"""One effect catalogue (post-processing) for every visual.

Scopes: ``frame`` (scene ``effects`` / ``finish``: run on each finished frame), ``group`` / ``element`` (``effects``
on any element, group or layer: run on that element's own picture, alpha kept), ``clip`` (edit_video clip
``effects``: ffmpeg filters where one exists). The look catalogue's finish slot is built from this table.

A stack = a list of names or {kind, ...params}. Every number param is animatable: a number, keys
[[t, value], [t, value, ease]] (or {"keys": [...]}), or a maths expression of t ("4 + 3*sin(t)"). Text is kept
crisp by the distorting effects (``text: "exclude"``, default): the pixels round lettering are put back after the
effect. A string that is not an effect name is a saved stack (``resolve_refs`` inlines it before validation).

Levels: L1 names; L2 params; L3 keyed / expression params, per element or group; L4 saved stacks.

API: ``CATALOGUE``, ``KINDS``, ``LAYER_KINDS``; ``clean(raw, path, scope) -> (stack, layer_parts, errors)``;
``apply(stack, img, t, i, d)``; ``frame_post(job, img, t, i)``; ``apply_layer(stack, layer, t, ctx)``;
``pad(stack, k)``; ``draw_motion(...)``; ``element_layers``; ``look_rows()``; ``svg_filter(stack)``;
``ffmpeg_filters(stack, W, H, fps)``; ``prepass(fields)``; ``resolve_refs(fields, owner)``; ``level_of(raw)``;
``describe(topic)``; ``clean_saved(data)``.
"""
from __future__ import annotations

import copy
import math
import re
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional, Tuple
from src.gallery.visuals.words import close as _close, snake as _snake

SCOPES = ("frame", "group", "element", "clip")
_ALL = ("frame", "group", "element")


def _p(type_: str, default: Any = None, lo: Any = None, hi: Any = None, step: Any = None, choices=None,
       label: str = "", hint: str = "") -> Dict[str, Any]:
    out: Dict[str, Any] = {"type": type_, "default": default}
    for k, val in (("min", lo), ("max", hi), ("step", step)):
        if val is not None:
            out[k] = val
    if choices is not None:
        out["choices"] = list(choices)
    if label:
        out["label"] = label
    if hint:
        out["hint"] = hint
    return out


GRADES: Dict[str, Dict[str, float]] = {
    "none": {},
    "warm": {"temperature": 0.25, "saturation": 1.08, "lift": 0.02},
    "cool": {"temperature": -0.25, "saturation": 0.95},
    "teal_orange": {"temperature": 0.12, "split": 0.35, "contrast": 1.12, "saturation": 1.12},
    "bleach": {"saturation": 0.45, "contrast": 1.3, "gain": 1.04},
    "noir": {"saturation": 0.0, "contrast": 1.35, "gamma": 0.92},
    "sepia": {"saturation": 0.0, "sepia": 1.0, "contrast": 1.05},
    "pastel": {"saturation": 0.75, "lift": 0.12, "contrast": 0.85},
    "night": {"temperature": -0.4, "exposure": -0.6, "saturation": 0.7, "gamma": 0.9},
    "golden": {"temperature": 0.3, "tint": 0.04, "exposure": 0.05, "saturation": 1.1},
}
LIGHT = _p("number", 315, 0, 360, 5, label="Light from", hint="degrees; 0 = right, 90 = below, 270 = above")
TEXT = _p("choice", "exclude", choices=("exclude", "include"), label="Text",
          hint="exclude keeps lettering crisp (the effect skips text)")
_S = _p("number", 0.5, 0, 1, 0.05, label="Strength")
_POS_HINT = 'px, "NN%" or a position word'
_X = _p("pos", "50%", -0.5, 1.5, label="Across", hint=_POS_HINT)
_Y = _p("pos", "50%", -0.5, 1.5, label="Down", hint=_POS_HINT)
_X["axis"], _Y["axis"] = "x", "y"


def _pos(default: str, axis: str, label: str, lo: float = -0.5, hi: float = 1.5, length: bool = False):
    out = _p("len" if length else "pos", default, lo, hi, label=label,
             hint=('px or "NN%" of the height' if length else _POS_HINT))
    out["axis"] = axis
    return out


def E(label: str, hlp: str, params: Dict[str, Any], scopes=_ALL + ("clip",), *, layer: bool = False,
      time: bool = False, svg: Any = False, ffmpeg: bool = False, text: bool = False, pads: bool = False):
    """Catalogue row. layer: drawn as compose layers at frame scope (vector-friendly); time: changes on its own
    over time; svg: True = stays vector in SVG output, "frame" = vector on the frame only (drawn as layers there,
    raster on an element or group), False = rasterises; ffmpeg: has an ffmpeg filter; text: takes the text
    exclude switch; pads: grows the element's picture (shadow, glow)."""
    if text:
        params = {**params, "text": TEXT}
    return {"label": label, "help": hlp, "params": params, "scopes": tuple(scopes), "layer": layer, "time": time,
            "svg": svg, "ffmpeg": ffmpeg, "text": text, "pads": pads}


CATALOGUE: Dict[str, Dict[str, Any]] = {
    "blur": E("Blur", "gaussian blur, soft focus", {
        "radius": _p("number", 6, 0, 200, 0.5, label="Radius", hint="px")}, svg=True, ffmpeg=True, pads=True),
    "motion_blur": E("Motion blur", "smear along the movement (from the real motion) or one direction", {
        "mode": _p("choice", "motion", choices=("motion", "direction"), label="From",
                   hint="motion = the element's real movement; direction = angle + length"),
        "shutter": _p("number", 0.5, 0.05, 3, 0.05, label="Shutter", hint="frames of movement blurred"),
        "samples": _p("int", 6, 2, 16, 1, label="Samples"),
        "angle": _p("number", 0, -360, 360, 1, label="Angle", hint="degrees (direction mode)"),
        "length": _p("number", 24, 0, 300, 1, label="Length", hint="px (direction mode)")}, ffmpeg=True, pads=True),
    "zoom_blur": E("Zoom blur", "radial streaks out from a centre", {
        "amount": _p("number", 0.08, 0, 0.6, 0.01, label="Amount", hint="share the picture grows"),
        "x": _X, "y": _Y, "samples": _p("int", 8, 2, 16, 1, label="Samples")}),
    "tilt_shift": E("Tilt-shift", "a sharp band, blur above and below (miniature look)", {
        "focus": _pos("55%", "y", "Sharp band at", 0, 1),
        "band": _pos("25%", "y", "Band height", 0, 1, length=True),
        "radius": _p("number", 10, 0, 80, 0.5, label="Blur", hint="px"),
        "feather": _p("number", 0.2, 0.01, 1, 0.01, label="Feather")}, ffmpeg=False),
    "depth_of_field": E("Depth of field", "blur by distance from a focus depth (element depth or layers; cutout scenery has depths)", {
        "focus": _p("number", 0, -1, 50, 0.1, label="Focus depth", hint="0 = the camera plane, or an element / character id; key it for a focus pull"),
        "strength": _p("number", 3, 0, 40, 0.5, label="Blur per depth", hint="about px per depth unit near the focus; things behind it soften less"),
        "max": _p("number", 18, 0, 120, 1, label="Most blur", hint="px")}, scopes=("frame",), svg=True),
    "bloom": E("Bloom", "bright parts glow softly", {
        "threshold": _p("number", 0.75, 0, 1, 0.01, label="From brightness"),
        "radius": _p("number", 18, 1, 120, 1, label="Spread", hint="px"),
        "strength": _p("number", 0.5, 0, 2, 0.05, label="Strength")}, svg=True, ffmpeg=False),
    "glow": E("Glow", "a soft halo round the shapes", {
        "radius": _p("number", 12, 1, 120, 1, label="Spread", hint="px"),
        "strength": _p("number", 0.8, 0, 2, 0.05, label="Strength"),
        "colour": _p("colour", "auto", label="Colour", hint="auto = the shapes' own colours")},
        svg=True, pads=True),
    "chromatic": E("Chromatic aberration", "red and blue fringes pulled apart", {
        "amount": _p("number", 3, 0, 40, 0.5, label="Offset", hint="px at the edge"),
        "mode": _p("choice", "radial", choices=("radial", "shift"), label="Mode",
                   hint="radial = grows to the edges like a lens; shift = the same offset everywhere")},
        svg=True, ffmpeg=True),
    "lens_flare": E("Lens flare", "a light source with ghosts across the lens", {
        "x": _pos("80%", "x", "Light across"), "y": _pos("20%", "y", "Light down"),
        "strength": _p("number", 0.7, 0, 2, 0.05, label="Strength"), "size": _p("number", 1, 0.2, 4, 0.05, label="Size"),
        "colour": _p("colour", "#ffd9a0", label="Colour"), "ghosts": _p("int", 5, 0, 10, 1, label="Ghosts")},
        scopes=("frame", "group")),
    "halation": E("Halation", "warm red glow round highlights, like film", {
        "threshold": _p("number", 0.75, 0, 1, 0.01, label="From brightness"),
        "radius": _p("number", 10, 1, 80, 1, label="Spread", hint="px"),
        "strength": _p("number", 0.6, 0, 2, 0.05, label="Strength"),
        "colour": _p("colour", "#ff4a1c", label="Colour")}),
    "light_leak": E("Light leak", "warm light bleeding in from an edge", {
        "strength": _p("number", 0.3, 0, 1, 0.05, label="Strength"), "colour": _p("colour", "#ff9a3c", label="Colour")},
        layer=True, time=True, svg="frame"),
    "god_rays": E("God rays", "light shafts streaming out from a bright source", {
        "source": _p("choice", "auto", choices=("auto", "point"), label="Source",
                     hint="auto = the brightest spot; point = x, y"),
        "x": _pos("50%", "x", "Source across"), "y": _pos("15%", "y", "Source down"),
        "strength": _p("number", 0.6, 0, 2, 0.05, label="Strength"),
        "length": _p("number", 0.5, 0.05, 1, 0.01, label="Length"),
        "threshold": _p("number", 0.6, 0, 1, 0.01, label="From brightness")}, scopes=("frame", "group")),
    "vignette": E("Vignette", "darker corners", {"strength": _p("number", 0.6, 0, 1, 0.05, label="Strength")},
                  layer=True, svg=True, ffmpeg=True),
    "grain": E("Film grain", "fine moving film texture", {
        "strength": _p("number", 0.1, 0, 0.5, 0.01, label="Strength"), "size": _p("number", 1.4, 0.5, 6, 0.1, label="Size"),
        "fps": _p("number", 12, 0, 30, 1, label="Changes per second")}, layer=True, time=True, svg=True, ffmpeg=True),
    "sharpen": E("Sharpen", "crisper edges (unsharp mask)", {
        "amount": _p("number", 0.8, 0, 4, 0.05, label="Amount"), "radius": _p("number", 2, 0.3, 20, 0.1, label="Radius", hint="px")},
        svg=True, ffmpeg=True),
    "grade": E("Colour grade", "a colour look over the whole picture", {
        "preset": _p("choice", "none", choices=tuple(GRADES), label="Preset"),
        "strength": _p("number", 1.0, 0, 1, 0.05, label="Strength"),
        "exposure": _p("number", 0.0, -2, 2, 0.05, label="Exposure", hint="stops"),
        "contrast": _p("number", 1.0, 0.3, 2, 0.05, label="Contrast", hint="1 = unchanged"),
        "saturation": _p("number", 1.0, 0, 2, 0.05, label="Colour intensity", hint="1 = unchanged"),
        "temperature": _p("number", 0.0, -1, 1, 0.05, label="Warmth", hint="below 0 cooler, above warmer"),
        "tint": _p("number", 0.0, -1, 1, 0.05, label="Tint", hint="below 0 green, above magenta"),
        "lift": _p("number", 0.0, -0.3, 0.3, 0.01, label="Shadows lift"),
        "gamma": _p("number", 1.0, 0.4, 2.5, 0.05, label="Mid-tones", hint="1 = unchanged"),
        "gain": _p("number", 1.0, 0.5, 1.6, 0.02, label="Highlights", hint="1 = unchanged")}, svg=True, ffmpeg=True),
    "curves": E("Curves", "tone curves: points [[in, out], ...] 0..1 per channel", {
        "master": _p("points", None, label="All channels"), "red": _p("points", None, label="Red"),
        "green": _p("points", None, label="Green"), "blue": _p("points", None, label="Blue")}, svg=True, ffmpeg=True),
    "levels": E("Levels", "black / white points and mid-tones", {
        "in_black": _p("number", 0, 0, 1, 0.01, label="Input black"), "in_white": _p("number", 1, 0, 1, 0.01, label="Input white"),
        "gamma": _p("number", 1, 0.1, 5, 0.05, label="Mid-tones"),
        "out_black": _p("number", 0, 0, 1, 0.01, label="Output black"), "out_white": _p("number", 1, 0, 1, 0.01, label="Output white")},
        svg=True, ffmpeg=True),
    "hue_sat": E("Hue / saturation", "turn the hues, change colour intensity and lightness", {
        "hue": _p("number", 0, -180, 180, 1, label="Hue turn", hint="degrees"),
        "saturation": _p("number", 1, 0, 3, 0.05, label="Saturation", hint="1 = unchanged"),
        "lightness": _p("number", 0, -1, 1, 0.02, label="Lightness")}, svg=True, ffmpeg=True),
    "lut": E("LUT", "a .cube colour lookup table", {
        "cube": _p("text", "", label="Cube file text", hint=".cube contents (LUT_3D_SIZE up to 33); saved stacks keep it"),
        "strength": _p("number", 1, 0, 1, 0.05, label="Strength")}),
    "pixelate": E("Pixelate", "big square pixels", {"size": _p("number", 12, 2, 200, 1, label="Block size", hint="px")},
                  ffmpeg=True),
    "pixel_art": E("Pixel art", "low-res grid aligned to the canvas, limited palette, hard edges", {
        "size": _p("number", 8, 1, 200, 1, label="Pixel size", hint="scene px (a whole number of output px)"),
        "colours": _p("text", "", label="Palette", hint="#hex colours separated by spaces; empty keeps the colours"),
        "alpha": _p("choice", "cut", choices=("cut", "keep", "step"), label="Edges",
                    hint="cut = hard pixel edges, keep = soft cover, step = hard edges at the layer's own opacity "
                         "(shadows)"),
        "ink": _p("text", "", label="Outline colour", hint="#hex: wins any cell it covers nearly half of")},
        scopes=_ALL, pads=True),
    "posterise": E("Posterise", "fewer colour steps", {"levels": _p("int", 5, 2, 32, 1, label="Steps per channel")},
                   svg=True, ffmpeg=True),
    "ink": E("Ink outline", "a drawn line round the shapes", {
        "width": _p("number", 2.5, 0.5, 14, 0.5, label="Line width", hint="pixels at 1080p"),
        "colour": _p("colour", "#1b1612", label="Ink colour"),
        "from": _p("choice", "shapes", choices=("shapes", "edges", "both"), label="Lines from",
                   hint="shapes = outer outline, edges = every colour edge"),
        "wobble": _p("number", 0.0, 0, 4, 0.1, label="Wobble", hint="pixels; pairs with line boil")},
        svg=True, ffmpeg=True, text=True, pads=True),
    "line_boil": E("Line boil", "hand-drawn wobble that redraws a few times a second", {
        "amount": _p("number", 2.5, 0.2, 8, 0.1, label="Wobble", hint="pixels at 1080p"),
        "rate": _p("number", 8, 1, 24, 1, label="Redraws per second", hint="8 to 12 reads hand-drawn"),
        "size": _p("number", 18, 4, 120, 1, label="Wobble size", hint="larger = slower bends")}, time=True, text=True),
    "cel": E("Cel shading", "flat light bands and a shadow edge away from the light", {
        "bands": _p("int", 3, 2, 6, 1, label="Light bands", hint="fewer = flatter"),
        "shadow": _p("number", 0.5, 0, 1, 0.05, label="Shadow strength"),
        "width": _p("number", 14, 1, 80, 1, label="Shadow edge width", hint="pixels at 1080p"), "light": LIGHT},
        text=True),
    "form_shade": E("Form shading", "a shadow edge away from the light (and a lit rim) round the shapes' outline", {
        "light": LIGHT, "width": _p("number", 10, 0.5, 200, 0.5, label="Shadow width", hint="scene px"),
        "strength": _p("number", 0.3, 0, 1, 0.05, label="Strength"),
        "bands": _p("int", 1, 1, 3, 1, label="Steps", hint="1 = one hard edge, 3 = softer steps"),
        "softness": _p("number", 0, 0, 50, 0.5, label="Softness", hint="scene px"),
        "colour": _p("colour", "#3a2c5a", label="Shadow colour"),
        "highlight": _p("number", 0, 0, 1, 0.05, label="Lit rim"),
        "highlight_colour": _p("colour", "#fff6e0", label="Rim colour"),
        "inset": _p("number", 0, 0, 50, 0.5, label="Inset", hint="scene px: start inside an outline this wide")},
        scopes=_ALL, svg=True),
    "rim": E("Rim light", "a bright edge on the side facing the light", {
        "width": _p("number", 7, 1, 40, 0.5, label="Edge width", hint="pixels at 1080p"),
        "strength": _p("number", 0.8, 0, 1, 0.05, label="Strength"),
        "colour": _p("colour", "#fff3d6", label="Rim colour"), "light": LIGHT}, text=True),
    "paper": E("Paper texture", "paper grain and fibres under the drawing", {
        "strength": _p("number", 0.35, 0, 1, 0.05, label="Strength"),
        "grain": _p("number", 1.0, 0.3, 4, 0.1, label="Grain size"),
        "colour": _p("colour", "#efe6d2", label="Paper colour"), "fibres": _p("bool", True, label="Fibres")}),
    "drop_shadow": E("Drop shadow", "a soft shadow under the shapes", {
        "dx": _p("number", 6, -200, 200, 1, label="Across", hint="px"), "dy": _p("number", 8, -200, 200, 1, label="Down", hint="px"),
        "blur": _p("number", 8, 0, 100, 0.5, label="Softness", hint="px"),
        "colour": _p("colour", "#000000", label="Colour"), "opacity": _p("number", 0.5, 0, 1, 0.05, label="Opacity")},
        svg=True, pads=True),
    "warp": E("Warp", "displace the picture: noise, wave, ripple or swirl", {
        "mode": _p("choice", "noise", choices=("noise", "wave", "ripple", "swirl"), label="Mode"),
        "amount": _p("number", 6, 0, 200, 0.5, label="Amount", hint="px (swirl: degrees)"),
        "size": _p("number", 80, 4, 2000, 1, label="Size", hint="px of one bend"),
        "speed": _p("number", 0.5, 0, 10, 0.05, label="Speed", hint="cycles per second"),
        "x": _X, "y": _Y}, svg=True, time=True, text=True),
    "crt": E("CRT", "old screen: scan lines, curved glass, glow", {
        "strength": _p("number", 0.5, 0, 1, 0.05, label="Strength"),
        "curvature": _p("number", 0.12, 0, 0.5, 0.01, label="Curvature"),
        "spacing": _p("number", 3, 2, 12, 1, label="Line spacing", hint="px")}, ffmpeg=False),
    "scanlines": E("Scan lines", "thin dark lines like an old screen", {
        "strength": _p("number", 0.22, 0, 1, 0.02, label="Strength"), "spacing": _p("number", 4, 2, 16, 1, label="Spacing")},
        layer=True, svg=True, ffmpeg=True),
    "glitch": E("Glitch", "digital break-up: shifted slices, split colour, flashes of bars", {
        "strength": _S, "rate": _p("number", 9, 1, 30, 1, label="Changes per second"),
        "slices": _p("int", 6, 1, 24, 1, label="Slices"), "split": _p("number", 6, 0, 60, 1, label="Colour split", hint="px")},
        time=True),
    "letterbox": E("Letterbox", "black bars top and bottom", {"height": _p("number", 0.11, 0.02, 0.25, 0.01, label="Bar height")},
                   layer=True, svg=True, ffmpeg=True),
    "scratches": E("Scratches", "old film scratches", {"strength": _S}, layer=True, time=True, svg="frame"),
    "flicker": E("Flicker", "slight brightness flicker", {"strength": _p("number", 0.12, 0, 0.6, 0.02, label="Strength")},
                 layer=True, time=True, ffmpeg=True, svg="frame"),
    "dust": E("Dust", "specks floating in the light", {"count": _p("int", 36, 4, 200, 2, label="Specks"), "strength": _S},
              layer=True, time=True, svg="frame"),
    "film": E("Film", "grain, flicker, gate weave and the odd scratch", {
        "grain": _p("number", 0.12, 0, 0.6, 0.01, label="Grain"),
        "flicker": _p("number", 0.05, 0, 0.4, 0.01, label="Flicker"),
        "weave": _p("number", 0.8, 0, 6, 0.1, label="Gate weave", hint="pixels the frame drifts"),
        "scratches": _p("number", 0.3, 0, 1, 0.05, label="Scratches"),
        "vignette": _p("number", 0.35, 0, 1, 0.05, label="Vignette"),
        "fps": _p("number", 24, 1, 60, 1, label="Changes per second")}, time=True, ffmpeg=True),
}
KINDS = tuple(CATALOGUE)
LAYER_KINDS = tuple(k for k, e in CATALOGUE.items() if e["layer"])
GROUPS = {"blur": ("blur", "motion_blur", "zoom_blur", "tilt_shift", "depth_of_field"),
          "light": ("bloom", "glow", "chromatic", "lens_flare", "halation", "light_leak", "god_rays", "vignette"),
          "colour": ("grade", "curves", "levels", "hue_sat", "lut", "posterise"),
          "texture": ("grain", "paper", "film", "dust", "scratches", "flicker", "sharpen", "pixelate", "pixel_art"),
          "drawing": ("ink", "line_boil", "cel", "form_shade", "rim", "drop_shadow", "warp"),
          "screen": ("crt", "scanlines", "glitch", "letterbox")}
ALIASES = {"gaussian": "blur", "gaussian_blur": "blur", "soft_focus": "blur", "defocus": "blur",
           "radial_blur": "zoom_blur", "zoom": "zoom_blur", "radial": "zoom_blur", "miniature": "tilt_shift",
           "tiltshift": "tilt_shift", "dof": "depth_of_field", "focus": "depth_of_field", "focus_pull": "depth_of_field",
           "motionblur": "motion_blur", "smear": "motion_blur", "shine": "bloom", "halo": "glow", "outer_glow": "glow",
           "chromatic_aberration": "chromatic", "rgb_split": "chromatic", "aberration": "chromatic", "flare": "lens_flare",
           "lensflare": "lens_flare", "leak": "light_leak", "light_leaks": "light_leak", "godrays": "god_rays",
           "light_rays": "god_rays", "sun_rays": "god_rays", "rays": "god_rays", "film_grain": "grain", "noise": "grain",
           "unsharp": "sharpen", "colour_grade": "grade", "color_grade": "grade", "grading": "grade", "curve": "curves",
           "tone_curve": "curves", "level": "levels", "hue": "hue_sat", "hue_saturation": "hue_sat",
           "saturation": "hue_sat", "colour_lut": "lut", "cube": "lut", "mosaic": "pixelate", "pixels": "pixelate",
           "posterize": "posterise", "poster": "posterise", "edge": "ink", "edges": "ink", "outline": "ink",
           "ink_outline": "ink", "chalk": "ink", "lines": "ink", "boil": "line_boil", "lineboil": "line_boil",
           "wobble": "line_boil", "toon": "cel", "cel_shading": "cel", "rim_light": "rim", "rimlight": "rim",
           "texture": "paper", "paper_texture": "paper", "film_look": "film", "shadow": "drop_shadow",
           "dropshadow": "drop_shadow", "displace": "warp", "displacement": "warp", "distort": "warp", "wave": "warp",
           "ripple": "warp", "swirl": "warp", "tv": "crt", "old_tv": "crt", "scan_lines": "scanlines",
           "glitch_bars": "glitch", "datamosh": "glitch", "bars": "letterbox", "cinema": "letterbox",
           "scratch": "scratches"}
_ALIAS_PARAMS = {"wave": {"mode": "wave"}, "ripple": {"mode": "ripple"}, "swirl": {"mode": "swirl"},
                 "edges": {"from": "edges"}, "edge": {"from": "edges"}}
_TIME_NAMES = ("t", "dur")


def kind_of(raw: Any) -> str:
    """Catalogue kind of a name / object ("" when none)."""
    k = _snake(raw.get("kind") or raw.get("type") or raw.get("effect") or "") if isinstance(raw, dict) else _snake(raw)
    k = ALIASES.get(k, k)
    return k if k in CATALOGUE else ""


# ── validation ────────────────────────────────────────────────────────────

def _colour(errs: List[str], path: str, val: Any) -> Optional[str]:
    from src.gallery.visuals.scene import _V
    chk = _V()
    out = chk.colour(path, val, allow_none=False)
    if out is None or chk.errors:
        errs.append(f"{path}: a #rrggbb colour or theme token (accent, text, bg, ...), got {val!r}")
        return None
    return out


def _number(errs: List[str], path: str, spec: Dict[str, Any], val: Any) -> Optional[float]:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        try:
            val = float(str(val).strip().removesuffix("px"))
        except (TypeError, ValueError):
            errs.append(f"{path}: a number from {spec['min']:g} to {spec['max']:g}, keys [[t, value], ...] or an "
                        f"expression of t, got {val!r}")
            return None
    if math.isnan(val) or math.isinf(val):
        errs.append(f"{path}: a finite number")
        return None
    if not spec["min"] <= val <= spec["max"]:
        errs.append(f"{path}: {val:g} is out of range ({spec['min']:g} to {spec['max']:g})")
        val = min(spec["max"], max(spec["min"], val))
    return int(round(val)) if spec["type"] == "int" else float(val)


@lru_cache(maxsize=256)
def _expr(src: str):
    from src.gallery.visuals.expr import compile_expr
    return compile_expr(src, _TIME_NAMES)


def _keys(errs: List[str], path: str, spec: Dict[str, Any], raw: Any) -> Optional[List[List[Any]]]:
    from src.gallery.visuals.scene import EASINGS
    out: List[List[Any]] = []
    for j, k in enumerate(raw):
        if not isinstance(k, (list, tuple)) or len(k) not in (2, 3):
            errs.append(f"{path}[{j}]: a key is [t, value] or [t, value, ease]")
            return None
        try:
            t = float(k[0])
        except (TypeError, ValueError):
            errs.append(f"{path}[{j}]: time (seconds) first: time must be seconds or "
                        f"{{beat|downbeat|bar|onset|marker}}, got {k[0]!r}")
            return None
        v = _number(errs, f"{path}[{j}]", spec, k[1])
        if v is None:
            return None
        ease = _snake(k[2]) if len(k) == 3 else "in_out"
        if ease not in EASINGS:
            errs.append(f"{path}[{j}]: easing one of {', '.join(EASINGS)}" + _close(ease, EASINGS))
            ease = "in_out"
        out.append([max(0.0, t), v, ease])
    if not out:
        errs.append(f"{path}: at least one key [t, value]")
        return None
    out.sort(key=lambda k: k[0])
    return out


def _param(errs: List[str], path: str, spec: Dict[str, Any], val: Any) -> Tuple[Any, Optional[Dict[str, Any]]]:
    """(value, animation or None). Animation = {"keys": [[t, v, ease]]} or {"expr": src} (number params)."""
    t = spec["type"]
    if t in ("number", "int"):
        if isinstance(val, dict) and "keys" in val:
            val = val["keys"]
        if isinstance(val, list):
            keys = _keys(errs, path, spec, val)
            return (keys[0][1], {"keys": keys}) if keys else (spec["default"], None)
        if isinstance(val, str):
            from src.gallery.visuals.expr import ExprError, looks_like_expr
            if looks_like_expr(val):
                try:
                    e = _expr(val.strip())
                    first = e.eval({"t": 0.0, "dur": 1.0})
                except ExprError as exc:
                    errs.append(f"{path}: bad expression {val[:60]!r}: {exc} (it may read t and dur)")
                    return spec["default"], None
                v = min(spec["max"], max(spec["min"], first))
                if "t" in e.names or "dur" in e.names:
                    return (int(round(v)) if t == "int" else float(v)), {"expr": val.strip()}
                val = first
        v = _number(errs, path, spec, val)
        return (spec["default"] if v is None else v), None
    if t == "bool":
        return (val if isinstance(val, bool) else _snake(val) in ("true", "yes", "1", "on")), None
    if t == "choice":
        v = _snake(val)
        if v not in spec["choices"]:
            errs.append(f"{path}: {val!r} is not one of {', '.join(spec['choices'])}" + _close(v, spec["choices"]))
            return spec["default"], None
        return v, None
    if t == "colour":
        if _snake(val) == "auto" and spec["default"] == "auto":
            return "auto", None
        return (_colour(errs, path, val) or spec["default"]), None
    if t == "points":
        return _points(errs, path, val), None
    if t == "text":
        from src import constants as C
        s = str(val or "")
        if len(s) > C.VISUAL_EFFECT_TEXT_MAX:
            errs.append(f"{path}: at most {C.VISUAL_EFFECT_TEXT_MAX} characters")
            s = ""
        return s, None
    return val, None


def _points(errs: List[str], path: str, val: Any) -> Optional[List[List[float]]]:
    if val in (None, "", []):
        return None
    if not isinstance(val, list) or not all(isinstance(q, (list, tuple)) and len(q) == 2 for q in val) or len(val) > 16:
        errs.append(f"{path}: points [[in, out], ...] from 0 to 1 (2 to 16), e.g. [[0, 0], [0.5, 0.6], [1, 1]]")
        return None
    try:
        pts = sorted([max(0.0, min(1.0, float(a))), max(0.0, min(1.0, float(b)))] for a, b in val)
    except (TypeError, ValueError):
        errs.append(f"{path}: numbers from 0 to 1")
        return None
    return pts


def _frame_pos(errs: List[str], path: str, spec: Dict[str, Any], val: Any, frame, notes) -> Any:
    """A point param (px, "NNpx", "NN%", position words) or a length ("len": px or "NN%"), also as keys [[t, v]] or
    an expression of t in px, as a share of the frame side (the passes work in shares). None after an error."""
    from src.gallery.visuals import units as U
    axis = spec.get("axis", "x")
    side = float(frame[0] if axis == "x" else frame[1])

    def one(v: Any, where: str) -> Any:
        if isinstance(v, str):
            from src.gallery.visuals.expr import looks_like_expr
            if not U.is_unit(v) and looks_like_expr(v) and not U._PX.match(v):
                return f"({v.strip()})/{side:g}"
        try:
            if spec["type"] == "len":
                if isinstance(v, str) and U._snake(v) in U.WORDS_X:
                    raise U.UnitError(f"{where}: {v!r} names a place; {U.OFFSET_HELP}")
                px = U.offset(v, axis, frame, where=where)
            else:
                px = U.position(v, axis, frame, where=where, nobox="an effect point is not a box")
        except U.UnitError as exc:
            errs.append(str(exc))
            return None
        if notes is not None and isinstance(v, (int, float)):
            note = U.fraction_note(where, v)
            if note:
                notes.append(note)
        sh = px / side if side else 0.0
        if not spec["min"] - 1e-9 <= sh <= spec["max"] + 1e-9:
            errs.append(f"{where}: {v!r} is {sh * 100:.0f}% of the frame {'width' if axis == 'x' else 'height'}; "
                        f"from {spec['min'] * 100:g}% to {spec['max'] * 100:g}%")
            return None
        return sh
    if isinstance(val, dict) and "keys" in val:
        val = val["keys"]
    if isinstance(val, list):
        out = []
        for j, k in enumerate(val):
            if isinstance(k, (list, tuple)) and len(k) in (2, 3):
                got = one(k[1], f"{path}[{j}]")
                if got is None:
                    return None
                out.append([k[0], got, *k[2:]])
            else:
                out.append(k)
        return out
    return one(val, path)


def clean_part(raw: Any, path: str, errs: List[str], scope: str = "frame", frame=None,
               notes: Optional[List[str]] = None) -> Optional[Dict[str, Any]]:
    """One effect {kind, params...} with defaults filled (``_anim`` = animated params); None (+ error).
    ``frame`` = (width, height) the point params are given in (default the 1920 x 1080 frame)."""
    from src.gallery.visuals import units as U
    frame = frame or U.frame_for()
    word = _snake(raw) if isinstance(raw, str) else ""
    if isinstance(raw, str):
        raw = {"kind": raw}
    if not isinstance(raw, dict):
        errs.append(f"{path}: an effect name ({', '.join(KINDS[:8])}, ...) or {{\"kind\": ..., params}}")
        return None
    given = _snake(raw.get("kind") or raw.get("type") or raw.get("effect") or "")
    kind = ALIASES.get(given, given)
    if kind not in CATALOGUE:
        errs.append(f"{path}.kind: {given or '(missing)'!r} is not an effect: one of {', '.join(KINDS)} (or a "
                    "saved effect stack's name)" + _close(given, KINDS + tuple(ALIASES)))
        return None
    row = CATALOGUE[kind]
    if scope not in row["scopes"]:
        errs.append(f"{path}: {kind} works on {', '.join(row['scopes'])}, not on {'a ' + scope if scope != 'frame' else 'the frame'}")
        return None
    params = row["params"]
    out: Dict[str, Any] = {"kind": kind}
    anim: Dict[str, Any] = {}
    seen = set()
    for k, val in {**_ALIAS_PARAMS.get(word or given, {}), **raw}.items():
        kk = _snake(k)
        if kk in ("kind", "type", "effect"):
            continue
        if kk not in params:
            errs.append(f"{path}.{kk}: {kind} takes {', '.join(params) or 'no settings'}" + _close(kk, params))
            continue
        seen.add(kk)
        spec = params[kk]
        if spec["type"] in ("pos", "len"):
            val = _frame_pos(errs, f"{path}.{kk}", spec, val, frame, notes)
            spec = {**spec, "type": "number", "default": _frame_pos([], "", spec, spec["default"], frame, None)}
            if val is None:
                out[kk] = _frame_pos([], "", params[kk], params[kk]["default"], frame, None)
                continue
        out[kk], a = _param(errs, f"{path}.{kk}", spec, val)
        if a:
            anim[kk] = a
    for k, spec in params.items():
        if k not in out:
            out[k] = (_frame_pos([], "", spec, spec["default"], frame, None) if spec["type"] in ("pos", "len")
                      else spec["default"])
    if kind == "grade" and out["preset"] != "none":
        for k, val in GRADES[out["preset"]].items():
            if k not in seen:
                out[k] = val
    if kind == "lut" and out.get("cube"):
        try:
            _parse_cube(out["cube"])
        except ValueError as exc:
            errs.append(f"{path}.cube: {exc}")
    if kind == "lut" and not out.get("cube"):
        errs.append(f"{path}.cube: the .cube file's text (LUT_3D_SIZE n, then n^3 lines 'r g b'); or save the "
                    "stack once and use its name")
    if anim:
        out["_anim"] = anim
    return out


def clean(raw: Any, path: str = "effects", scope: str = "frame", frame=None,
          notes: Optional[List[str]] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """(stack of passes, frame layer parts for compose, errors). Frame scope: still vignette / grain / letterbox /
    scan lines / scratches / flicker / dust / light leak become drawn layers (vector-friendly); keyed ones and
    every other kind run as passes on the finished frame."""
    from src import constants as C
    errs: List[str] = []
    if raw in (None, "", [], False):
        return [], [], errs
    items = raw if isinstance(raw, list) else [raw]
    if len(items) > C.VISUAL_EFFECTS_MAX:
        errs.append(f"{path}: at most {C.VISUAL_EFFECTS_MAX} effects, got {len(items)}")
        items = items[:C.VISUAL_EFFECTS_MAX]
    passes: List[Dict[str, Any]] = []
    layers: List[Dict[str, Any]] = []
    for i, it in enumerate(items):
        part = clean_part(it, f"{path}[{i}]", errs, scope, frame, notes)
        if not part:
            continue
        if scope == "frame" and part["kind"] in LAYER_KINDS and not part.get("_anim"):
            layers.append(part)
        else:
            passes.append(part)
    return passes, layers, errs


def stack_of(raw: Any, path: str, scope: str, errs: List[str], frame=None,
             notes: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Element / group stack (all passes)."""
    passes, _l, e = clean(raw, path, scope, frame, notes)
    errs += e
    return passes


def element_layers(parts: List[Dict[str, Any]], W: int, H: int, seed: int = 0) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Frame layer kinds -> scene elements through compose.finish (the look slot's builders)."""
    if not parts:
        return [], []
    from src.gallery.visuals import compose as K

    class _Shim:
        transparent = False

        def __init__(self):
            self.W, self.H, self.seed = W, H, int(seed)
            self.u = min(H / 1080.0, W / 1920.0 * 1.25)
            self.look = {"finish": [{k: v for k, v in p.items() if not k.startswith("_")} for p in parts]}

        def px(self, n):
            return round(float(n) * self.u, 2)

        def c(self, key):
            return str(key)
    return K.finish(_Shim()), []


def look_rows() -> Dict[str, Tuple[str, str, Dict[str, Any]]]:
    """The look catalogue's finish slot: kind -> (label, help, params); frame-scope kinds with plain params."""
    out = {}
    for k, row in CATALOGUE.items():
        if "frame" not in row["scopes"] or any(s["type"] in ("points", "text") for s in row["params"].values()):
            continue
        out[k] = (row["label"], row["help"], {n: s for n, s in row["params"].items()})
    return out


# ── time ──────────────────────────────────────────────────────────────────

def at(part: Dict[str, Any], t: float, dur: float = 0.0) -> Dict[str, Any]:
    """Params at time ``t`` (animated ones evaluated, clamped to the param range)."""
    anim = part.get("_anim")
    if not anim:
        return part
    from src.gallery.visuals.scene import ease
    out = dict(part)
    specs = CATALOGUE[part["kind"]]["params"]
    for k, a in anim.items():
        spec = specs[k]
        if "keys" in a:
            ks = a["keys"]
            if t <= ks[0][0]:
                v = ks[0][1]
            elif t >= ks[-1][0]:
                v = ks[-1][1]
            else:
                j = next(n for n in range(1, len(ks)) if ks[n][0] >= t)
                (t0, v0, e0), (t1, v1, _e) = ks[j - 1], ks[j]
                v = v0 + (v1 - v0) * ease(e0, (t - t0) / (t1 - t0) if t1 > t0 else 1.0)
        else:
            try:
                v = _expr(a["expr"]).eval({"t": t, "dur": dur or 1.0})
            except Exception:  # noqa: BLE001
                v = spec["default"]
                if spec["type"] in ("pos", "len"):
                    from src.gallery.visuals import units as U
                    v = U.percent(v) if U.percent(v) is not None else 0.5
        v = min(spec["max"], max(spec["min"], float(v)))
        out[k] = int(round(v)) if spec["type"] == "int" else v
    return out


def is_live(stack: Any) -> bool:
    """Changes over time on its own (keys, expressions, boil, grain ...): the element is redrawn each frame."""
    return bool(stack) and any(p.get("_anim") or CATALOGUE.get(p["kind"], {}).get("time") for p in stack)


# ── shared raster helpers ─────────────────────────────────────────────────

def _np():
    import numpy as np
    return np


def _u(d: Dict[str, Any]) -> float:
    if d.get("u"):
        return float(d["u"])
    return min(d.get("height", 1080) / 1080.0, d.get("width", 1920) / 1920.0 * 1.25) or 1.0


def _rng(seed: int):
    return _np().random.default_rng(int(seed) & 0xFFFFFFFF)


def _seed(d: Dict[str, Any]) -> int:
    return int(d.get("_seed") or 0)


@lru_cache(maxsize=16)
def _smooth_noise(w: int, h: int, cell: float, seed: int):
    """(h, w) float32 noise in -1..1, features about ``cell`` px (low-res random, bicubic upsampled)."""
    np = _np()
    from PIL import Image
    gw, gh = max(2, int(math.ceil(w / cell)) + 2), max(2, int(math.ceil(h / cell)) + 2)
    g = (_rng(seed).random((gh, gw), dtype=np.float32) * 255).astype(np.uint8)
    up = Image.fromarray(g, "L").resize((int(gw * cell), int(gh * cell)), Image.Resampling.BICUBIC)
    a = np.asarray(up, dtype=np.float32)[:h, :w] / 127.5 - 1.0
    if a.shape != (h, w):
        a = np.pad(a, ((0, h - a.shape[0]), (0, w - a.shape[1])), mode="edge")
    return a


def _hex(c: Any, fallback: str) -> Tuple[int, int, int]:
    from src.gallery.visuals.theme import hex_rgb
    try:
        return hex_rgb(c if str(c or "").startswith("#") else fallback)
    except (ValueError, TypeError):
        return hex_rgb(fallback)


def _col(d: Dict[str, Any], c: Any, fallback: str) -> Tuple[int, int, int]:
    """A colour param as RGB: #hex, or a theme token through the render's palette."""
    if not str(c or "").startswith("#") and d.get("_pal") is not None:
        from src.gallery.visuals.scene import resolve_colour
        try:
            c = resolve_colour(d["_pal"], c) or fallback
        except Exception:  # noqa: BLE001
            c = fallback
    return _hex(c, fallback)


def _bg_rgb(d: Dict[str, Any]) -> Tuple[int, int, int]:
    return _hex(d.get("_bg_hex") or "#000000", "#000000")


def _lum(f):
    np = _np()
    return f[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], dtype=np.float32)


def _mask(arr, d: Dict[str, Any], alpha=None):
    """bool mask of drawn shapes: alpha > 0.5, else colour distance from the background colour."""
    np = _np()
    if alpha is not None:
        return alpha > 127
    bg = np.array(_bg_rgb(d), dtype=np.int16)
    return np.abs(arr[..., :3].astype(np.int16) - bg).sum(axis=2) > 36


def _edges(arr):
    np = _np()
    lum = _lum(arr)
    gx = np.zeros_like(lum)
    gy = np.zeros_like(lum)
    gx[:, 1:-1] = lum[:, 2:] - lum[:, :-2]
    gy[1:-1, :] = lum[2:, :] - lum[:-2, :]
    return np.hypot(gx, gy) > 40


def _grow(mask, px: float):
    """Dilate a bool mask by ``px`` (square, radius at least 1, at most 30): box sums from running totals,
    one pass per axis (fast at any radius)."""
    np = _np()
    r = min(30, max(1, int(round(px))))
    m = mask.astype(np.int32)
    for axis in (0, 1):
        n = m.shape[axis]
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r + 1, r)
        c = np.cumsum(np.pad(m, pad), axis=axis)
        hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
        lo = np.take(c, np.arange(0, n), axis=axis)
        m = ((hi - lo) > 0).astype(np.int32)
    return m.astype(bool)


def _shift_mask(mask, dx: int, dy: int):
    np = _np()
    out = np.zeros_like(mask)
    h, w = mask.shape
    xs, xd = (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
    ys, yd = (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
    out[yd, xd] = mask[ys, xs]
    return out


def _light_vec(deg: float) -> Tuple[float, float]:
    a = math.radians(deg)
    return math.cos(a), math.sin(a)


def _premul(rgb, alpha):
    np = _np()
    f = rgb.astype(np.float32)
    if alpha is None:
        return f, None
    a = alpha.astype(np.float32) / 255.0
    return f * a[..., None], a


def _unpremul(f, a):
    np = _np()
    if a is None:
        return np.clip(f, 0, 255).astype(np.uint8), None
    safe = np.maximum(a, 1e-4)[..., None]
    rgb = np.clip(np.where(a[..., None] > 1e-4, f / safe, 0), 0, 255).astype(np.uint8)
    return rgb, np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)


def _gauss(rgb, alpha, radius: float):
    """Gaussian blur, premultiplied when there is alpha (no dark fringes)."""
    np = _np()
    from PIL import Image, ImageFilter
    if radius <= 0.05:
        return rgb, alpha
    if alpha is None:
        return np.asarray(Image.fromarray(np.ascontiguousarray(rgb), "RGB").filter(ImageFilter.GaussianBlur(radius))).copy(), None
    im = Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA").convert("RGBa")
    a = np.asarray(im.filter(ImageFilter.GaussianBlur(radius)).convert("RGBA"))
    return a[..., :3].copy(), a[..., 3].copy()


def _gauss_f(f, radius: float):
    """Blur a float (h, w[, c]) array 0..255 through PIL (8-bit)."""
    np = _np()
    from PIL import Image, ImageFilter
    if radius <= 0.05:
        return f
    u8 = np.clip(f, 0, 255).astype(np.uint8)
    mode = "L" if u8.ndim == 2 else "RGB"
    return np.asarray(Image.fromarray(np.ascontiguousarray(u8), mode).filter(ImageFilter.GaussianBlur(radius)), dtype=np.float32)


def _screen(a, b):
    return 255.0 - (255.0 - a) * (255.0 - b) / 255.0


def _gather(rgb, alpha, sx, sy):
    np = _np()
    h, w = rgb.shape[:2]
    sx = np.clip(np.rint(sx), 0, w - 1).astype(np.intp)
    sy = np.clip(np.rint(sy), 0, h - 1).astype(np.intp)
    return rgb[sy, sx], (alpha[sy, sx] if alpha is not None else None)


def _grid(h: int, w: int):
    np = _np()
    return np.mgrid[0:h, 0:w].astype(np.float32)


def _shift_edge(f, dx: float, dy: float):
    """Shift an array by whole pixels, edges repeated."""
    np = _np()
    dx, dy = int(round(dx)), int(round(dy))
    if not dx and not dy:
        return f
    h, w = f.shape[:2]
    pad = ((abs(dy), abs(dy)), (abs(dx), abs(dx))) + (((0, 0),) if f.ndim == 3 else ())
    p = np.pad(f, pad, mode="edge")
    return p[abs(dy) - dy: abs(dy) - dy + h, abs(dx) - dx: abs(dx) - dx + w]


# ── the effects ───────────────────────────────────────────────────────────

def _fx_blur(rgb, alpha, p, t, d):
    return _gauss(rgb, alpha, p["radius"] * _u(d))


def _fx_motion_dir(rgb, alpha, p, t, d):
    np = _np()
    ln = p["length"] * _u(d)
    if ln < 1:
        return rgb, alpha
    n = int(max(2, min(24, ln / 2 + 1)))
    ca, sa = math.cos(math.radians(p["angle"])), math.sin(math.radians(p["angle"]))
    f, a = _premul(rgb, alpha)
    acc = np.zeros_like(f)
    acc_a = np.zeros_like(a) if a is not None else None
    for k in range(n):
        s = (k / (n - 1) - 0.5) * ln
        acc += _shift_edge(f, ca * s, sa * s)
        if a is not None:
            acc_a += _shift_edge(a, ca * s, sa * s)
    return _unpremul(acc / n, acc_a / n if a is not None else None)


def _fx_motion_blur(rgb, alpha, p, t, d):
    if p["mode"] == "direction":
        return _fx_motion_dir(rgb, alpha, p, t, d)
    return rgb, alpha


def _scale_about(f, cx: float, cy: float, s: float):
    """Scale an (h, w, c) float array about (cx, cy) by s (bilinear, PIL per channel)."""
    np = _np()
    from PIL import Image
    h, w = f.shape[:2]
    inv = 1.0 / s
    coeffs = (inv, 0.0, cx - cx * inv, 0.0, inv, cy - cy * inv)
    chans = [np.asarray(Image.fromarray(f[..., c].astype(np.float32), "F").transform(
        (w, h), Image.Transform.AFFINE, coeffs, resample=Image.Resampling.BILINEAR), dtype=np.float32)
        for c in range(f.shape[2])]
    return np.stack(chans, axis=2)


def _fx_zoom_blur(rgb, alpha, p, t, d):
    np = _np()
    amt = p["amount"]
    if amt <= 0.001:
        return rgb, alpha
    h, w = rgb.shape[:2]
    f, a = _premul(rgb, alpha)
    full = np.dstack([f, a[..., None] * 255]) if a is not None else f
    cx, cy = p["x"] * w, p["y"] * h
    n = int(p["samples"])
    acc = np.zeros_like(full)
    for k in range(n):
        acc += _scale_about(full, cx, cy, 1.0 + amt * k / max(1, n - 1))
    acc /= n
    if a is not None:
        return _unpremul(acc[..., :3], acc[..., 3] / 255.0)
    return np.clip(acc, 0, 255).astype(np.uint8), None


def _fx_tilt_shift(rgb, alpha, p, t, d):
    np = _np()
    h = rgb.shape[0]
    brgb, balpha = _gauss(rgb, alpha, p["radius"] * _u(d))
    y = np.arange(h, dtype=np.float32) / max(1, h - 1)
    wgt = np.clip((np.abs(y - p["focus"]) - p["band"] / 2) / max(0.01, p["feather"]), 0, 1)[:, None]
    out = rgb.astype(np.float32) * (1 - wgt[..., None]) + brgb.astype(np.float32) * wgt[..., None]
    a2 = None
    if alpha is not None:
        a2 = np.clip(alpha.astype(np.float32) * (1 - wgt) + balpha.astype(np.float32) * wgt, 0, 255).astype(np.uint8)
    return np.clip(out, 0, 255).astype(np.uint8), a2


def _bright(rgb, thr: float):
    np = _np()
    f = rgb.astype(np.float32)
    k = np.clip((_lum(f) - thr * 255) / max(1.0, 255 - thr * 255), 0, 1)
    return f * k[..., None]


def _fx_bloom(rgb, alpha, p, t, d):
    """The threshold sits above the frame's wide bright areas (90th brightness percentile: a sky is not a
    highlight) and the light above it is scaled to the frame's own brightest pixels (so white clouds / sun
    always feed the glow fully); the blurred highlights are screened on, wider with strength, and the lift
    on dark pixels is capped: strength 1 is a clear glow round the brightest things, never a milky frame."""
    np = _np()
    f = rgb.astype(np.float32)
    lum = _lum(f) / 255.0
    sub = lum[::4, ::4]
    p90, hi = (float(v) for v in np.percentile(sub, (90, 99.7)))
    thr = max(float(p["threshold"]), p90 + 0.02)
    thr = min(thr, max(hi - 0.08, float(p["threshold"]) * 0.8))
    span = max(0.04, hi - thr)
    w = np.clip((lum - thr) / span, 0, 1)
    w = w * w * (3 - 2 * w)
    s = max(0.0, float(p["strength"]))
    rad = p["radius"] * _u(d) * (0.8 + 0.8 * min(s, 2.0))
    glow = _gauss_f(f * w[..., None], rad) * min(3.5, s * 2.6)
    glow *= (0.25 + 0.75 * lum)[..., None]
    f = 255.0 - (255.0 - f) * (255.0 - np.clip(glow, 0, 255)) / 255.0
    return np.clip(f, 0, 255).astype(np.uint8), alpha


def _fx_halation(rgb, alpha, p, t, d):
    np = _np()
    lum = _lum(rgb)
    k = np.clip((lum - p["threshold"] * 255) / max(1.0, 255 - p["threshold"] * 255), 0, 1) * 255
    g = _gauss_f(k, p["radius"] * _u(d)) / 255.0
    col = np.array(_col(d, p["colour"], "#ff4a1c"), dtype=np.float32)
    out = _screen(rgb.astype(np.float32), np.clip(g[..., None] * col * p["strength"], 0, 255))
    return np.clip(out, 0, 255).astype(np.uint8), alpha


def _fx_glow(rgb, alpha, p, t, d):
    np = _np()
    rad = p["radius"] * _u(d)
    m = _mask(rgb, d, alpha)
    f = rgb.astype(np.float32)
    if p["colour"] != "auto":
        src = np.zeros_like(f) + np.array(_col(d, p["colour"], "#ffffff"), dtype=np.float32)
    else:
        src = f
    if alpha is None:
        g = _gauss_f(src * m[..., None], rad)
        return np.clip(_screen(f, np.clip(g * p["strength"], 0, 255)), 0, 255).astype(np.uint8), None
    a = alpha.astype(np.float32) / 255.0
    gp = _gauss_f(src * a[..., None], rad)
    ga = np.clip(_gauss_f(alpha.astype(np.float32), rad) / 255.0 * p["strength"], 0, 1)
    gcol = np.where(ga[..., None] > 1e-4, gp / np.maximum(_gauss_f(alpha.astype(np.float32), rad)[..., None] / 255.0, 1e-4), 0)
    out_a = a + ga * (1 - a)
    out = (f * a[..., None] + np.clip(gcol, 0, 255) * ga[..., None] * (1 - a[..., None])) / np.maximum(out_a, 1e-4)[..., None]
    return np.clip(out, 0, 255).astype(np.uint8), np.clip(out_a * 255 + 0.5, 0, 255).astype(np.uint8)


def _fx_chromatic(rgb, alpha, p, t, d):
    np = _np()
    h, w = rgb.shape[:2]
    amt = p["amount"] * _u(d)
    if amt < 0.3:
        return rgb, alpha
    out = rgb.copy()
    if p["mode"] == "shift":
        out[..., 0] = _shift_edge(rgb[..., 0], amt, 0)
        out[..., 2] = _shift_edge(rgb[..., 2], -amt, 0)
        return out, alpha
    yy, xx = _grid(h, w)
    cx, cy = w / 2, h / 2
    k = amt / (max(w, h) / 2)
    for ch, s in ((0, 1 - k), (2, 1 + k)):
        sx = np.clip(np.rint(cx + (xx - cx) * s), 0, w - 1).astype(np.intp)
        sy = np.clip(np.rint(cy + (yy - cy) * s), 0, h - 1).astype(np.intp)
        out[..., ch] = rgb[sy, sx, ch]
    return out, alpha


def _fx_lens_flare(rgb, alpha, p, t, d):
    np = _np()
    from PIL import Image, ImageDraw
    h, w = rgb.shape[:2]
    s = min(w, h) * p["size"]
    sx, sy = p["x"] * w, p["y"] * h
    cx, cy = w / 2, h / 2
    col = _col(d, p["colour"], "#ffd9a0")
    im = Image.new("RGB", (w, h), (0, 0, 0))
    dr = ImageDraw.Draw(im)
    r0 = s * 0.06
    dr.ellipse((sx - r0, sy - r0, sx + r0, sy + r0), fill=col)
    dr.ellipse((sx - r0 * 6, sy - r0 * 0.12, sx + r0 * 6, sy + r0 * 0.12), fill=col)
    tints = ((255, 170, 90), (120, 200, 255), (190, 255, 160), (255, 120, 200), (255, 230, 140))
    for g in range(int(p["ghosts"])):
        k = 0.45 + g * 0.38
        gx, gy = sx + (cx - sx) * k * 2, sy + (cy - sy) * k * 2
        rr = s * (0.02 + 0.035 * ((g * 7) % 5) / 4)
        c2 = tints[g % len(tints)]
        dr.ellipse((gx - rr, gy - rr, gx + rr, gy + rr), fill=tuple(int(v * 0.45) for v in c2))
    f = _gauss_f(np.asarray(im, dtype=np.float32), max(1.0, s * 0.012))
    halo = _gauss_f(np.asarray(im, dtype=np.float32), max(2.0, s * 0.08))
    light = np.clip((f * 0.9 + halo * 1.6) * p["strength"], 0, 255)
    return np.clip(_screen(rgb.astype(np.float32), light), 0, 255).astype(np.uint8), alpha


def _fx_god_rays(rgb, alpha, p, t, d):
    np = _np()
    from PIL import Image
    h, w = rgb.shape[:2]
    q = 4 if min(w, h) > 400 else 2
    small = np.asarray(Image.fromarray(np.ascontiguousarray(rgb), "RGB").resize((max(1, w // q), max(1, h // q)),
                                                                                Image.Resampling.BILINEAR))
    src = _bright(small, p["threshold"])
    sh, sw = src.shape[:2]
    cx, cy = p["x"] * sw, p["y"] * sh
    if p["source"] == "auto":
        lum = _lum(src)
        if lum.max() <= 0:
            return rgb, alpha
        ys, xs = np.nonzero(lum >= lum.max() * 0.85)
        cx, cy = float(xs.mean()), float(ys.mean())
    n = 16
    acc = np.zeros_like(src)
    for k in range(n):
        acc += _scale_about(src, cx, cy, 1.0 + p["length"] * 1.5 * k / n) * (1 - k / n)
    acc = acc / (n / 2) * p["strength"]
    big = np.asarray(Image.fromarray(np.clip(acc, 0, 255).astype(np.uint8), "RGB").resize((w, h), Image.Resampling.BILINEAR),
                     dtype=np.float32)
    return np.clip(_screen(rgb.astype(np.float32), big), 0, 255).astype(np.uint8), alpha


@lru_cache(maxsize=8)
def _vig(w: int, h: int):
    np = _np()
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2)) / math.sqrt(2)
    return np.clip((r - 0.35) / 0.65, 0, 1) ** 1.6


def _fx_vignette(rgb, alpha, p, t, d):
    np = _np()
    h, w = rgb.shape[:2]
    f = rgb.astype(np.float32) * (1.0 - _vig(w, h) * p["strength"])[..., None]
    return np.clip(f, 0, 255).astype(np.uint8), alpha


def _fx_grain(rgb, alpha, p, t, d):
    np = _np()
    from PIL import Image
    h, w = rgb.shape[:2]
    step = int(math.floor(t * p["fps"] + 1e-6)) if p["fps"] > 0 else 0
    cell = max(1.0, p["size"] * _u(d))
    gh, gw = max(1, int(h / cell) + 1), max(1, int(w / cell) + 1)
    g = _rng(_seed(d) * 131 + step * 7919).standard_normal((gh, gw)).astype(np.float32)
    g8 = np.clip(g * 40 + 128, 0, 255).astype(np.uint8)
    g = np.asarray(Image.fromarray(g8, "L").resize((w, h), Image.Resampling.BILINEAR), dtype=np.float32) - 128
    f = rgb.astype(np.float32) + g[..., None] * (p["strength"] * 2.2)
    return np.clip(f, 0, 255).astype(np.uint8), alpha


def _fx_sharpen(rgb, alpha, p, t, d):
    np = _np()
    from PIL import Image, ImageFilter
    im = Image.fromarray(np.ascontiguousarray(rgb), "RGB").filter(
        ImageFilter.UnsharpMask(radius=max(0.3, p["radius"] * _u(d)), percent=int(p["amount"] * 100), threshold=1))
    return np.asarray(im).copy(), alpha


def _fx_grade(rgb, alpha, p, t, d):
    np = _np()
    f = rgb.astype(np.float32) / 255.0
    src = f.copy()
    f *= 2.0 ** p["exposure"]
    temp, tint = p["temperature"], p["tint"]
    f[..., 0] *= 1 + 0.18 * temp
    f[..., 2] *= 1 - 0.18 * temp
    f[..., 1] *= 1 - 0.12 * tint
    f = p["gain"] * (f + p["lift"] * (1 - f))
    f = np.clip(f, 0, None) ** (1.0 / max(0.05, p["gamma"]))
    f = (f - 0.5) * p["contrast"] + 0.5
    lum = f @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    f = lum[..., None] + (f - lum[..., None]) * p["saturation"]
    if p.get("split"):
        k = float(p["split"])
        lo, hi = np.clip(1 - lum * 2, 0, 1)[..., None], np.clip(lum * 2 - 1, 0, 1)[..., None]
        f += k * 0.12 * (lo * np.array([-0.6, 0.15, 0.5], dtype=np.float32) + hi * np.array([0.5, 0.1, -0.5], dtype=np.float32))
    if p.get("sepia"):
        k = float(p["sepia"])
        f = f * (1 - k) + lum[..., None] * np.array([1.07, 0.74, 0.43], dtype=np.float32) * k
    s = float(p["strength"])
    f = src * (1 - s) + f * s
    return (np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8), alpha


def _curve_lut(pts) -> Any:
    np = _np()
    x = np.arange(256, dtype=np.float32) / 255.0
    if not pts:
        return np.arange(256, dtype=np.uint8)
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    return np.clip(np.interp(x, xs, ys) * 255 + 0.5, 0, 255).astype(np.uint8)


def _fx_curves(rgb, alpha, p, t, d):
    np = _np()
    master = _curve_lut(p.get("master"))
    out = np.empty_like(rgb)
    for c, key in enumerate(("red", "green", "blue")):
        out[..., c] = _curve_lut(p.get(key))[master[rgb[..., c]]]
    return out, alpha


def _levels_lut(p) -> Any:
    np = _np()
    x = np.arange(256, dtype=np.float32) / 255.0
    lo, hi = p["in_black"], max(p["in_black"] + 1e-3, p["in_white"])
    y = np.clip((x - lo) / (hi - lo), 0, 1) ** (1.0 / max(0.05, p["gamma"]))
    y = p["out_black"] + y * (p["out_white"] - p["out_black"])
    return np.clip(y * 255 + 0.5, 0, 255).astype(np.uint8)


def _fx_levels(rgb, alpha, p, t, d):
    return _levels_lut(p)[rgb], alpha


def _hue_matrix(deg: float):
    """RGB hue rotation (luminance kept), the SVG feColorMatrix hueRotate matrix."""
    np = _np()
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[0.213 + c * 0.787 - s * 0.213, 0.715 - c * 0.715 - s * 0.715, 0.072 - c * 0.072 + s * 0.928],
                     [0.213 - c * 0.213 + s * 0.143, 0.715 + c * 0.285 + s * 0.140, 0.072 - c * 0.072 - s * 0.283],
                     [0.213 - c * 0.213 - s * 0.787, 0.715 - c * 0.715 + s * 0.715, 0.072 + c * 0.928 + s * 0.072]],
                    dtype=np.float32)


def _fx_hue_sat(rgb, alpha, p, t, d):
    np = _np()
    f = rgb.astype(np.float32)
    if abs(p["hue"]) > 0.01:
        f = f @ _hue_matrix(p["hue"]).T
    lum = _lum(f)[..., None]
    f = lum + (f - lum) * p["saturation"]
    if p["lightness"] > 0:
        f = f + (255 - f) * p["lightness"]
    elif p["lightness"] < 0:
        f = f * (1 + p["lightness"])
    return np.clip(f, 0, 255).astype(np.uint8), alpha


@lru_cache(maxsize=8)
def _parse_cube(text: str):
    """(n, (n, n, n, 3) float32 table indexed [b][g][r]) from .cube text; ValueError with a fix."""
    np = _np()
    from src import constants as C
    n, rows, lo, hi = 0, [], [0.0, 0.0, 0.0], [1.0, 1.0, 1.0]
    text = str(text)
    if len(text) > C.VISUAL_LUT_MAX_SIZE ** 3 * C.VISUAL_LUT_MAX_LINE_BYTES:
        raise ValueError(f"cube text too long: at most LUT_3D_SIZE {C.VISUAL_LUT_MAX_SIZE} "
                         f"(~{C.VISUAL_LUT_MAX_LINE_BYTES} characters per row)")

    def _three(s, key):
        vals = s.split()[1:]
        try:
            out = [float(v) for v in vals]
        except ValueError:
            out = []
        if len(out) != 3:
            raise ValueError(f"{key} needs three numbers, e.g. '{key} 0 0 0'")
        return out

    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("#") or s.upper().startswith("TITLE"):
            continue
        up = s.upper()
        if up.startswith("LUT_3D_SIZE"):
            try:
                n = int(s.split()[1])
            except (IndexError, ValueError):
                raise ValueError("LUT_3D_SIZE needs one whole number, e.g. 'LUT_3D_SIZE 17'")
            if not 2 <= n <= C.VISUAL_LUT_MAX_SIZE:
                raise ValueError(f"LUT_3D_SIZE {n}: 2 to {C.VISUAL_LUT_MAX_SIZE}")
            continue
        if up.startswith("DOMAIN_MIN"):
            lo = _three(s, "DOMAIN_MIN")
            continue
        if up.startswith("DOMAIN_MAX"):
            hi = _three(s, "DOMAIN_MAX")
            continue
        if up.startswith("LUT_1D"):
            raise ValueError("1D LUTs are not supported: give a 3D .cube (LUT_3D_SIZE)")
        parts = s.split()
        if len(parts) != 3:
            raise ValueError(f"bad line {s[:40]!r}: three numbers per line")
        try:
            rows.append([float(v) for v in parts])
        except ValueError:
            raise ValueError(f"bad line {s[:40]!r}: three numbers per line")
    if not n:
        raise ValueError("no LUT_3D_SIZE line")
    if len(rows) != n ** 3:
        raise ValueError(f"LUT_3D_SIZE {n} needs {n ** 3} rows, got {len(rows)}")
    tab = np.array(rows, dtype=np.float32).reshape(n, n, n, 3)
    lo_a, hi_a = np.array(lo, dtype=np.float32), np.array(hi, dtype=np.float32)
    tab = (tab - lo_a) / np.maximum(hi_a - lo_a, 1e-6)
    return n, np.clip(tab, 0, 1)


def _fx_lut(rgb, alpha, p, t, d):
    np = _np()
    if not p.get("cube"):
        return rgb, alpha
    n, tab = _parse_cube(p["cube"])
    f = rgb.astype(np.float32) / 255.0 * (n - 1)
    i0 = np.floor(f).astype(np.intp)
    i1 = np.minimum(i0 + 1, n - 1)
    w = f - i0
    r0, g0, b0 = i0[..., 0], i0[..., 1], i0[..., 2]
    r1, g1, b1 = i1[..., 0], i1[..., 1], i1[..., 2]
    wr, wg, wb = w[..., 0:1], w[..., 1:2], w[..., 2:3]
    c00 = tab[b0, g0, r0] * (1 - wr) + tab[b0, g0, r1] * wr
    c01 = tab[b1, g0, r0] * (1 - wr) + tab[b1, g0, r1] * wr
    c10 = tab[b0, g1, r0] * (1 - wr) + tab[b0, g1, r1] * wr
    c11 = tab[b1, g1, r0] * (1 - wr) + tab[b1, g1, r1] * wr
    c0 = c00 * (1 - wg) + c10 * wg
    c1 = c01 * (1 - wg) + c11 * wg
    out = (c0 * (1 - wb) + c1 * wb) * 255
    s = p["strength"]
    out = rgb.astype(np.float32) * (1 - s) + out * s
    return np.clip(out + 0.5, 0, 255).astype(np.uint8), alpha


def _fx_pixelate(rgb, alpha, p, t, d):
    np = _np()
    from PIL import Image
    h, w = rgb.shape[:2]
    b = max(2.0, p["size"] * _u(d))
    sw, sh = max(1, int(round(w / b))), max(1, int(round(h / b)))
    if alpha is None:
        im = Image.fromarray(np.ascontiguousarray(rgb), "RGB").resize((sw, sh), Image.Resampling.BOX)
        return np.asarray(im.resize((w, h), Image.Resampling.NEAREST)).copy(), None
    im = Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA").convert("RGBa")
    im = im.resize((sw, sh), Image.Resampling.BOX).resize((w, h), Image.Resampling.NEAREST).convert("RGBA")
    a = np.asarray(im)
    return a[..., :3].copy(), a[..., 3].copy()


def _fx_pixel_art(rgb, alpha, p, t, d):
    from src.gallery.visuals.rig_render import pixel_art
    cut = "step" if p["alpha"] == "step" else p["alpha"] == "cut"
    return pixel_art(rgb, alpha, p["size"] * _u(d), p["colours"], cut, d.get("_xy") or (0, 0),
                     int(d.get("_ss") or 1), p.get("ink") or "")


def _fx_posterise(rgb, alpha, p, t, d):
    np = _np()
    n = max(2, int(p["levels"]))
    lut = (np.round(np.arange(256) / 255.0 * (n - 1)) / (n - 1) * 255).astype(np.uint8)
    return lut[rgb], alpha


def _boxsum(mask, r: int):
    """Count of set pixels in the (2r+1)^2 window round each pixel (running sums, any radius)."""
    np = _np()
    m = mask.astype(np.int32)
    for axis in (0, 1):
        n = m.shape[axis]
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r + 1, r)
        c = np.cumsum(np.pad(m, pad), axis=axis)
        m = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis) - np.take(c, np.arange(0, n), axis=axis)
    return m


def _grad(f):
    np = _np()
    gx = np.zeros_like(f)
    gy = np.zeros_like(f)
    gx[:, 1:-1] = f[:, 2:] - f[:, :-2]
    gy[1:-1, :] = f[2:, :] - f[:-2, :]
    return np.hypot(gx, gy)


def _fx_ink(rgb, alpha, p, t, d):
    np = _np()
    wpx = max(0.5, p["width"] * _u(d))
    col = np.array(_col(d, p["colour"], "#1b1612"), dtype=np.uint8)
    h, w = rgb.shape[:2]
    hard = np.zeros((h, w), dtype=bool)
    if p["from"] in ("shapes", "both"):
        if alpha is not None:
            hard |= _grad(alpha.astype(np.float32)) > 110
        else:
            hard |= _grad(_lum(rgb)) > 70
    if p["from"] in ("edges", "both"):
        e = _grad(_lum(rgb)) > 40
        hard |= e if alpha is None else e & (alpha > 127)
    if not hard.any():
        return rgb, alpha
    r = int(round(wpx / 2 - 1))
    lines = _grow(hard, r) if r >= 1 else hard
    sw = max(2.0, wpx)
    reach = max(6, int(round(5 * sw)))
    near = max(3, int(round(1.5 * sw)))
    lines &= (_boxsum(lines, reach) - _boxsum(lines, near)) > 2 * sw
    if alpha is None:
        b = int(math.ceil(sw)) + 2
        lines[:b, :] = False
        lines[-b:, :] = False
        lines[:, :b] = False
        lines[:, -b:] = False
    if p["wobble"] > 0:
        nx = _smooth_noise(w, h, 22.0, _seed(d) + 5) * p["wobble"]
        yy, xx = np.mgrid[0:h, 0:w]
        lines = lines[np.clip(yy + np.rint(nx).astype(int), 0, h - 1), np.clip(xx - np.rint(nx).astype(int), 0, w - 1)]
    out = rgb.copy()
    out[lines] = col
    if alpha is not None:
        alpha = alpha.copy()
        alpha[lines] = 255
    return out, alpha


def _fx_line_boil(rgb, alpha, p, t, d):
    np = _np()
    h, w = rgb.shape[:2]
    u = _u(d)
    amt = max(0.75, p["amount"] * u)
    step = int(math.floor(t * p["rate"] + 1e-6))
    cell = max(4.0, p["size"] * u)
    seed = (_seed(d) * 7919 + step * 104729) & 0xFFFFFF
    yy, xx = _grid(h, w)
    return _gather(rgb, alpha, xx + _smooth_noise(w, h, cell, seed) * amt, yy + _smooth_noise(w, h, cell, seed + 1) * amt)


def _fx_cel(rgb, alpha, p, t, d):
    """Shading in steps: smooth shading snapped to ``bands`` levels round its local base, flat fills kept; a
    shadow band along the shapes' edges away from the light."""
    np = _np()
    from PIL import Image, ImageFilter
    m = _mask(rgb, d, alpha)
    f = rgb.astype(np.float32)
    lum = _lum(f)
    rad = max(2, int(round(14 * _u(d))))
    base = np.asarray(Image.fromarray(np.clip(lum, 0, 255).astype(np.uint8), "L").filter(ImageFilter.BoxBlur(rad)),
                      dtype=np.float32)
    step = 255.0 / (int(p["bands"]) * 2)
    q = base + np.round((lum - base) / step) * step
    q = np.where(_grow(_edges(rgb), rad), lum, q)
    ratio = np.where(lum > 1, np.clip(q, 0, 255) / np.maximum(lum, 1), 1.0)
    banded = np.clip(f * ratio[..., None], 0, 255)
    lx, ly = _light_vec(p["light"])
    wpx = max(1.0, p["width"] * _u(d))
    tones = []
    for mult, dark in ((1.0, 0.6), (2.2, 0.28)):
        dx, dy = int(round(-lx * wpx * mult)), int(round(-ly * wpx * mult))
        band = m & ~_shift_mask(m, -dx, -dy)
        if alpha is None:
            band &= _grow(_edges(rgb), wpx * mult + 1)
        tones.append((_grow(band, 1) & m, dark))
    mid, shade = tones[1][0] & ~tones[0][0], tones[0][0]
    banded[mid] *= (1.0 - tones[1][1] * p["shadow"])
    banded[shade] *= (1.0 - tones[0][1] * p["shadow"])
    return np.where(m[..., None], banded, f).astype(np.uint8), alpha


def _fx_form_shade(rgb, alpha, p, t, d):
    """Multiply toward the shadow colour inside the outline's far edge (``bands`` steps across ``width``), screen
    toward the rim colour on the lit edge; the SVG twin in ``svg_filter``."""
    np = _np()
    m = (alpha.astype(np.float32) / 255.0) if alpha is not None else _mask(rgb, d, None).astype(np.float32)
    lx, ly = _light_vec(p["light"])
    u = _u(d)
    f = rgb.astype(np.float32)
    col = np.array(_col(d, p["colour"], "#3a2c5a"), dtype=np.float32) / 255.0
    n = max(1, int(p["bands"]))
    i0 = p["inset"] * u
    inner = _shift_zero(m, lx * i0, ly * i0) * m if i0 > 0 else m
    for b in range(1, n + 1):
        w = p["width"] * u * b / n + i0
        band = np.clip(inner - _shift_zero(m, lx * w, ly * w), 0, 1)
        if p["softness"] > 0:
            band = np.clip(_gauss_f(band * 255, p["softness"] * u) / 255.0, 0, 1) * m
        a = (band * p["strength"] / n)[..., None]
        f = f * (1 - a + a * col)
    if p["highlight"] > 0:
        w = p["width"] * u * 0.6 + i0
        lit = _shift_zero(m, -lx * i0, -ly * i0) * m if i0 > 0 else m
        rim = np.clip(lit - _shift_zero(m, -lx * w, -ly * w), 0, 1)
        hc = np.array(_col(d, p["highlight_colour"], "#fff6e0"), dtype=np.float32) / 255.0
        a = (rim * p["highlight"])[..., None]
        f = 255 - (255 - f) * (1 - a * hc)
    return np.clip(f + 0.5, 0, 255).astype(np.uint8), alpha


def _fx_rim(rgb, alpha, p, t, d):
    np = _np()
    m = _mask(rgb, d, alpha)
    lx, ly = _light_vec(p["light"])
    wpx = max(2.0, p["width"] * _u(d))
    dx, dy = int(round(lx * wpx)), int(round(ly * wpx))
    rim = m & ~_shift_mask(m, -dx, -dy)
    if alpha is None:
        rim &= _grow(_edges(rgb), wpx + 1)
    col = np.array(_col(d, p["colour"], "#fff3d6"), dtype=np.float32)
    f = rgb.astype(np.float32)
    s = float(p["strength"])
    f[rim] = f[rim] * (1 - s) + (255 - (255 - f[rim]) * (255 - col) / 255) * s
    return np.clip(f, 0, 255).astype(np.uint8), alpha


@lru_cache(maxsize=8)
def _paper_tex(w: int, h: int, grain: float, fibres: bool, seed: int):
    np = _np()
    tex = _smooth_noise(w, h, 90.0 * grain, seed) * 0.5 + _smooth_noise(w, h, 12.0 * grain, seed + 7) * 0.3 \
        + (_rng(seed + 3).random((h, w), dtype=np.float32) - 0.5) * 0.4
    if fibres:
        from PIL import Image, ImageDraw
        im = Image.new("L", (w, h), 0)
        dr = ImageDraw.Draw(im)
        r = _rng(seed + 11)
        for _ in range(int(w * h / 9000)):
            x, y = r.random() * w, r.random() * h
            ang, ln = r.random() * math.pi, (8 + r.random() * 30) * grain
            dr.line((x, y, x + math.cos(ang) * ln, y + math.sin(ang) * ln), fill=int(60 + r.random() * 80), width=1)
        tex = tex + np.asarray(im, dtype=np.float32) / 255.0 * 0.6
    tex -= tex.mean()
    return np.clip(tex / (np.abs(tex).max() + 1e-6), -1, 1).astype(np.float32)


def _fx_paper(rgb, alpha, p, t, d):
    np = _np()
    h, w = rgb.shape[:2]
    tex = _paper_tex(w, h, round(p["grain"], 2), bool(p["fibres"]), _seed(d))
    s = float(p["strength"])
    f = rgb.astype(np.float32)
    col = np.array(_col(d, p["colour"], "#efe6d2"), dtype=np.float32)
    lum = _lum(f)[..., None] / 255.0
    f = f * (1 - s * 0.5 * lum) + f * col / 255.0 * (s * 0.5 * lum)
    f = f * (1.0 + tex[..., None] * 0.22 * s)
    return np.clip(f, 0, 255).astype(np.uint8), alpha


def _fx_drop_shadow(rgb, alpha, p, t, d):
    np = _np()
    u = _u(d)
    m = (alpha.astype(np.float32) / 255.0) if alpha is not None else _mask(rgb, d, None).astype(np.float32)
    sh = _shift_edge(m, p["dx"] * u, p["dy"] * u) if alpha is None else _shift_zero(m, p["dx"] * u, p["dy"] * u)
    sh = _gauss_f(sh * 255, p["blur"] * u) / 255.0 * p["opacity"]
    col = np.array(_col(d, p["colour"], "#000000"), dtype=np.float32)
    f = rgb.astype(np.float32)
    if alpha is None:
        k = (sh * (1 - m))[..., None]
        return np.clip(f * (1 - k) + col * k, 0, 255).astype(np.uint8), None
    a = m
    out_a = a + sh * (1 - a)
    out = (f * a[..., None] + col * (sh * (1 - a))[..., None]) / np.maximum(out_a, 1e-4)[..., None]
    return np.clip(out, 0, 255).astype(np.uint8), np.clip(out_a * 255 + 0.5, 0, 255).astype(np.uint8)


def _shift_zero(f, dx: float, dy: float):
    np = _np()
    dx, dy = int(round(dx)), int(round(dy))
    out = np.zeros_like(f)
    h, w = f.shape[:2]
    xs, xd = (slice(0, max(0, w - dx)), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, max(0, w + dx)))
    ys, yd = (slice(0, max(0, h - dy)), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, max(0, h + dy)))
    if abs(dx) < w and abs(dy) < h:
        out[yd, xd] = f[ys, xs]
    return out


def _fx_warp(rgb, alpha, p, t, d):
    np = _np()
    h, w = rgb.shape[:2]
    u = _u(d)
    amt, size, ph = p["amount"] * (u if p["mode"] != "swirl" else 1.0), max(4.0, p["size"] * u), 2 * math.pi * p["speed"] * t
    if amt <= 0.01:
        return rgb, alpha
    yy, xx = _grid(h, w)
    mode = p["mode"]
    if mode == "noise":
        a1 = _smooth_noise(w, h, size, _seed(d) + 17) * math.pi * 2
        a2 = _smooth_noise(w, h, size, _seed(d) + 29) * math.pi * 2
        return _gather(rgb, alpha, xx + amt * np.sin(a1 + ph), yy + amt * np.cos(a2 + ph))
    if mode == "wave":
        return _gather(rgb, alpha, xx + amt * np.sin(2 * math.pi * yy / size + ph), yy)
    cx, cy = p["x"] * w, p["y"] * h
    dx, dy = xx - cx, yy - cy
    r = np.hypot(dx, dy) + 1e-6
    if mode == "ripple":
        k = amt * np.sin(2 * math.pi * r / size - ph)
        return _gather(rgb, alpha, xx + dx / r * k, yy + dy / r * k)
    R = max(w, h) * 0.5
    ang = np.radians(amt) * np.clip(1 - r / R, 0, 1) ** 2 * (math.cos(ph) if p["speed"] > 0 else 1.0)
    c, s = np.cos(ang), np.sin(ang)
    return _gather(rgb, alpha, cx + dx * c - dy * s, cy + dx * s + dy * c)


def _fx_crt(rgb, alpha, p, t, d):
    np = _np()
    h, w = rgb.shape[:2]
    s = p["strength"]
    yy, xx = _grid(h, w)
    nx, ny = xx / (w / 2) - 1, yy / (h / 2) - 1
    k = p["curvature"]
    r2 = nx * nx + ny * ny
    sx, sy = (nx * (1 + k * r2) + 1) * w / 2, (ny * (1 + k * r2) + 1) * h / 2
    out, a2 = _gather(rgb, alpha, sx, sy)
    outside = (sx < 0) | (sx > w - 1) | (sy < 0) | (sy > h - 1)
    f = out.astype(np.float32)
    gap = max(2.0, p["spacing"] * _u(d))
    rows = (np.mod(yy, gap) < gap * 0.45)
    f *= (1 - rows * 0.45 * s)[..., None]
    cols = np.mod(xx, 3).astype(np.intp)
    mask = np.ones_like(f)
    for ch in range(3):
        mask[..., ch] -= (cols != ch) * 0.18 * s
    f *= mask
    f = _screen(f, np.clip(_gauss_f(_bright(np.clip(f, 0, 255).astype(np.uint8), 0.6), 3 * _u(d)) * s, 0, 255))
    f *= (1.0 - _vig(w, h) * 0.5 * s)[..., None]
    f[outside] = 0
    if a2 is not None:
        a2 = a2.copy()
        a2[outside] = 0
    return np.clip(f, 0, 255).astype(np.uint8), a2


def _fx_glitch(rgb, alpha, p, t, d):
    np = _np()
    h, w = rgb.shape[:2]
    step = int(math.floor(t * p["rate"] + 1e-6))
    r = _rng((_seed(d) * 977 + step) * 2654435761)
    s = p["strength"]
    if r.random() > 0.35 + 0.6 * s:
        return rgb, alpha
    out = rgb.copy()
    a2 = alpha.copy() if alpha is not None else None
    u = _u(d)
    for _ in range(int(p["slices"])):
        y0 = int(r.random() * h)
        hh = max(1, int(r.random() * h * 0.08 * (0.3 + s)))
        dx = int((r.random() - 0.5) * 2 * w * 0.08 * s)
        sl = slice(y0, min(h, y0 + hh))
        out[sl] = np.roll(out[sl], dx, axis=1)
        if a2 is not None:
            a2[sl] = np.roll(a2[sl], dx, axis=1)
    sp = int(round(p["split"] * u * (0.5 + r.random())))
    if sp:
        out[..., 0] = np.roll(out[..., 0], sp, axis=1)
        out[..., 2] = np.roll(out[..., 2], -sp, axis=1)
    if r.random() < s * 0.6:
        y0, hh = int(r.random() * h), max(2, int(6 * u))
        col = np.array([(255, 40, 120), (0, 230, 255), (255, 230, 0)][int(r.random() * 3)], dtype=np.float32)
        band = out[y0:y0 + hh].astype(np.float32)
        out[y0:y0 + hh] = np.clip(_screen(band, col * 0.7), 0, 255).astype(np.uint8)
    return out, a2


def _fx_scanlines(rgb, alpha, p, t, d):
    np = _np()
    h = rgb.shape[0]
    gap = max(3.0, p["spacing"] * _u(d))
    rows = (np.mod(np.arange(h, dtype=np.float32), gap) < max(1.0, gap * 0.35)).astype(np.float32)
    f = rgb.astype(np.float32) * (1 - rows * p["strength"])[:, None, None]
    return np.clip(f, 0, 255).astype(np.uint8), alpha


def _fx_letterbox(rgb, alpha, p, t, d):
    h = rgb.shape[0]
    n = int(round(h * p["height"]))
    out = rgb.copy()
    out[:n] = 0
    out[h - n:] = 0
    if alpha is not None:
        alpha = alpha.copy()
        alpha[:n] = 255
        alpha[h - n:] = 255
    return out, alpha


def _fx_scratches(rgb, alpha, p, t, d):
    np = _np()
    h, w = rgb.shape[:2]
    r = _rng(_seed(d) * 53 + int(t * 12) * 7)
    f = rgb.astype(np.float32)
    for _ in range(3):
        if r.random() < p["strength"]:
            x = int(r.random() * w)
            wd = max(1, int(round(1.5 * _u(d))))
            f[:, x:x + wd] = f[:, x:x + wd] * 0.4 + 235 * 0.6
    return np.clip(f, 0, 255).astype(np.uint8), alpha


def _fx_flicker(rgb, alpha, p, t, d):
    np = _np()
    r = _rng(_seed(d) * 61 + int(t * 12))
    f = rgb.astype(np.float32) * (1 - p["strength"] * r.random())
    return np.clip(f, 0, 255).astype(np.uint8), alpha


def _fx_dust(rgb, alpha, p, t, d):
    np = _np()
    from PIL import Image, ImageDraw
    h, w = rgb.shape[:2]
    r = _rng(_seed(d) * 71 + 5)
    im = Image.new("L", (w, h), 0)
    dr = ImageDraw.Draw(im)
    u = _u(d)
    for i in range(int(p["count"])):
        x = (r.random() * w + 30 * u * math.sin(t * 0.3 + i)) % w
        y = (r.random() * h - 12 * u * t) % h
        rr = (1.2 + 1.6 * r.random()) * u
        dr.ellipse((x - rr, y - rr, x + rr, y + rr), fill=int(255 * p["strength"] * 0.5 * r.random()))
    g = _gauss_f(np.asarray(im, dtype=np.float32), 0.8 * u)
    return np.clip(_screen(rgb.astype(np.float32), g[..., None]), 0, 255).astype(np.uint8), alpha


def _fx_light_leak(rgb, alpha, p, t, d):
    np = _np()
    h, w = rgb.shape[:2]
    yy, xx = _grid(h, w)
    a = math.radians(20)
    g = (xx / w * math.cos(a) + yy / h * math.sin(a))
    k = np.clip(1 - g / 0.35, 0, 1) * 0.9 * p["strength"] * (0.7 + 0.3 * math.sin(t * 0.8))
    col = np.array(_col(d, p["colour"], "#ff9a3c"), dtype=np.float32)
    return np.clip(_screen(rgb.astype(np.float32), col * k[..., None]), 0, 255).astype(np.uint8), alpha


def _fx_film(rgb, alpha, p, t, d):
    np = _np()
    h, w = rgb.shape[:2]
    step = int(math.floor(t * p["fps"] + 1e-6))
    r = _rng((_seed(d) * 31 + step) * 2654435761)
    f = rgb.astype(np.float32)
    if p["weave"] > 0:
        dx = int(round((r.random() - 0.5) * 2 * p["weave"] * _u(d)))
        dy = int(round((r.random() - 0.5) * 2 * p["weave"] * _u(d)))
        if dx or dy:
            f = np.roll(f, (dy, dx), axis=(0, 1))
            if alpha is not None:
                alpha = np.roll(alpha, (dy, dx), axis=(0, 1))
    if p["flicker"] > 0:
        f *= 1.0 + (r.random() - 0.5) * 2 * p["flicker"]
    if p["vignette"] > 0:
        f *= (1.0 - _vig(w, h) * p["vignette"])[..., None]
    if p["grain"] > 0:
        g = r.standard_normal((h // 2 + 1, w // 2 + 1)).astype(np.float32)
        g = np.repeat(np.repeat(g, 2, axis=0), 2, axis=1)[:h, :w]
        f += g[..., None] * (p["grain"] * 60.0)
    if p["scratches"] > 0 and r.random() < p["scratches"]:
        for _ in range(1 + int(r.random() * 2)):
            x = int(r.random() * w)
            wd = max(1, int(round(_u(d))))
            f[:, x:x + wd] = f[:, x:x + wd] * 0.4 + 235 * 0.6
    return np.clip(f, 0, 255).astype(np.uint8), alpha


def _fx_depth_of_field(rgb, alpha, p, t, d):
    return rgb, alpha


def _bars(rgb, alpha, p, t, d):
    """Camera letterbox (staging.py), drawn after every effect."""
    h, w = rgb.shape[:2]
    bar = max(0.0, (h - w / float(p["ratio"])) / 2)
    if p.get("at") is not None and p.get("duration"):
        from src.gallery.visuals.scene import ease
        bar *= ease("in_out", (t - p["at"]) / p["duration"])
    n = int(round(bar))
    if n <= 0:
        return rgb, alpha
    col = _hex(p.get("colour"), "#000000")
    rgb = rgb.copy()
    rgb[:n] = col
    rgb[h - n:] = col
    if alpha is not None:
        alpha = alpha.copy()
        alpha[:n] = 255
        alpha[h - n:] = 255
    return rgb, alpha


def _guides(rgb, alpha, p, t, d):
    """Camera safe areas (staging.py, drafts), drawn last."""
    h, w = rgb.shape[:2]
    rgb = rgb.copy()
    for share, val in ((p["action"], (255, 196, 0)), (p["title"], (255, 90, 60))):
        x0, y0, x1, y1 = int(w * share), int(h * share), int(w * (1 - share)), int(h * (1 - share))
        rgb[y0, x0:x1] = val
        rgb[y1 - 1, x0:x1] = val
        rgb[y0:y1, x0] = val
        rgb[y0:y1, x1 - 1] = val
    return rgb, alpha


_RUN: Dict[str, Callable] = {k: globals()["_fx_" + k] for k in KINDS}
_RUN.update({"_bars": _bars, "_guides": _guides})


# ── running a stack ───────────────────────────────────────────────────────

def _run(stack, rgb, alpha, t: float, d: Dict[str, Any], text_mask=None):
    np = _np()
    dur = float(d.get("dur") or 0.0)
    remap = d.get("_remap")
    for part in stack:
        p = at(part, t, dur)
        if remap is not None:
            p = remap(p, rgb.shape[1], rgb.shape[0])
        before = (rgb, alpha) if text_mask is not None and p.get("text") == "exclude" else None
        rgb, alpha = _RUN[p["kind"]](rgb, alpha, p, t, d)
        if before is not None:
            keep = text_mask(p)
            if keep is not None and keep.shape == rgb.shape[:2]:
                rgb = np.where(keep[..., None], before[0], rgb)
                if alpha is not None and before[1] is not None:
                    alpha = np.where(keep, before[1], alpha)
    return rgb, alpha


def apply(passes: List[Dict[str, Any]], img, t: float, i: int, d: Dict[str, Any], text_alpha=None):
    """Run a frame stack on one finished frame (PIL RGB / RGBA); same mode back. ``text_alpha``: the frame's
    lettering (bool (h, w)); text-excluding effects put those pixels back."""
    if not passes:
        return img
    np = _np()
    from PIL import Image
    rgba = img.mode == "RGBA"
    arr = np.asarray(img.convert("RGBA" if rgba else "RGB"))
    alpha = arr[..., 3].copy() if rgba else None
    rgb = arr[..., :3].copy()
    tm = None
    if text_alpha is not None and text_alpha.any():
        u = _u(d)
        cache: Dict[int, Any] = {}

        def tm(p):
            reach = 2 + {"line_boil": p.get("amount", 0), "ink": p.get("width", 0) + p.get("wobble", 0),
                         "warp": min(p.get("amount", 0), 40), "cel": p.get("width", 0), "rim": p.get("width", 0)
                         }.get(p["kind"], 0)
            key = int(math.ceil(reach * u))
            if key not in cache:
                cache[key] = _grow(text_alpha, key)
            return cache[key]
    rgb, alpha = _run(passes, rgb, alpha, t, d, tm)
    if rgba:
        return Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA")
    return Image.fromarray(np.ascontiguousarray(rgb), "RGB")


def pad(stack: Any, k: float) -> float:
    """Canvas px an element's picture grows by (shadow offset + softness, glow, blur, direction smear)."""
    if not stack:
        return 0.0
    out = 0.0
    for p0 in stack:
        p = {**p0, **{n: max(a["keys"], key=lambda q: abs(q[1]))[1] if "keys" in a else CATALOGUE[p0["kind"]]["params"][n]["max"]
                      for n, a in (p0.get("_anim") or {}).items()}}
        kd = p["kind"]
        if kd == "blur":
            out += p["radius"] * 3
        elif kd == "drop_shadow":
            out += max(abs(p["dx"]), abs(p["dy"])) + p["blur"] * 3
        elif kd == "glow":
            out += p["radius"] * 3
        elif kd == "ink":
            out += p["width"] + p["wobble"] + 1
        elif kd == "motion_blur" and p["mode"] == "direction":
            out += p["length"] / 2
        elif kd == "warp" and p["mode"] != "swirl":
            out += min(p["amount"], 200)
        elif kd == "line_boil":
            out += p["amount"] + 1
        elif kd == "pixel_art":
            out += p["size"] * 2
    from src import constants as C
    return min(out, C.VISUAL_EFFECT_PAD_MAX) * k


def apply_layer(stack: List[Dict[str, Any]], layer, t: float, ctx: Dict[str, Any], text_alpha=None):
    """Run an element / group stack on its RGBA picture (canvas px; ``ctx`` u = canvas px per scene px)."""
    if not stack:
        return layer
    np = _np()
    from PIL import Image
    arr = np.asarray(layer.convert("RGBA"))
    rgb, alpha = arr[..., :3].copy(), arr[..., 3].copy()
    tm = None
    if text_alpha is not None:
        def tm(p, _m=text_alpha):
            m = _m() if callable(_m) else _m
            if m is None or not m.any():
                return None
            return _grow(m, 2 + (p.get("amount") or p.get("width") or 0) * float(ctx.get("u") or 1))
    if ctx.get("_to_px") and all(ctx.get("_frame") or ()):
        ctx = {**ctx, "_remap": _layer_points(ctx)}
    rgb, alpha = _run([p for p in stack if not (p["kind"] == "motion_blur" and p["mode"] == "motion")],
                      rgb, alpha, t, ctx, tm)
    return Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA")


def _layer_points(ctx: Dict[str, Any]):
    """An element / group effect's points (shares of the frame, in the parent's coordinates) as shares of the
    element's own picture (canvas px at ``_xy``, ``_to_px`` = parent -> canvas)."""
    W, H = ctx["_frame"]
    to_px, (lx, ly) = ctx["_to_px"], ctx.get("_xy") or (0, 0)

    def remap(p: Dict[str, Any], w: int, h: int) -> Dict[str, Any]:
        specs = CATALOGUE[p["kind"]]["params"]
        if not any(s["type"] in ("pos", "len") for s in specs.values()) or not w or not h:
            return p
        q = dict(p)
        if "x" in specs and specs["x"]["type"] == "pos":
            cx, cy = to_px(p["x"] * W, p["y"] * H)
            q["x"], q["y"] = (cx - lx) / w, (cy - ly) / h
        if "focus" in specs and specs["focus"]["type"] == "pos":
            y0 = to_px(0.0, p["focus"] * H)[1]
            y1 = to_px(0.0, (p["focus"] + p["band"]) * H)[1]
            q["focus"], q["band"] = (y0 - ly) / h, abs(y1 - y0) / h
        return q
    return remap


def motion_part(stack: Any) -> Optional[Dict[str, Any]]:
    for p in stack or []:
        if p["kind"] == "motion_blur" and p["mode"] == "motion":
            return p
    return None


def draw_motion(img, n, t: float, m, r, draw) -> None:
    """Real motion blur for one element: drawn at ``samples`` times across the shutter, averaged (premultiplied),
    then composited. ``draw`` = scene._draw_node (called with r._fx_motion set so it draws normally)."""
    np = _np()
    from PIL import Image
    from src.gallery.visuals.scene import _composite
    part = at(motion_part(n.props.get("_fx")), t, r.d.get("duration") or 0.0)
    fps = float(r.d.get("fps") or 24)
    span = part["shutter"] / fps
    acc = None
    box = None
    r._fx_motion = True

    def at_time(tt):
        tmp = Image.new("RGBA", img.size, (0, 0, 0, 0))
        draw(tmp, n, max(0.0, tt), m, r)
        return tmp, tmp.getchannel("A").getbbox()
    try:
        first, b0 = at_time(t - span)
        last, b1 = at_time(t)
        ns = int(part["samples"])
        if b0 and b1:
            far = max(abs(b0[0] - b1[0]), abs(b0[1] - b1[1]), abs(b0[2] - b1[2]), abs(b0[3] - b1[3]))
            ns = int(min(32, max(ns, math.ceil(far / 2.0) + 1)))
        for k in range(ns):
            if k == 0:
                tmp, b = first, b0
            elif k == ns - 1:
                tmp, b = last, b1
            else:
                tmp, b = at_time(t - span * (1 - k / (ns - 1)))
            if b is None:
                continue
            box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
            pm = np.asarray(tmp.convert("RGBa"), dtype=np.float32)
            acc = pm if acc is None else acc + pm
    finally:
        r._fx_motion = False
    if acc is None or box is None:
        return
    acc = acc[box[1]:box[3], box[0]:box[2]] / ns
    layer = Image.fromarray(np.clip(acc + 0.5, 0, 255).astype(np.uint8), "RGBa").convert("RGBA")
    _composite(img, layer, box[0], box[1])


def _text_only(nodes):
    """Shallow copies of the tree keeping only text (and the groups round it), no effects."""
    import dataclasses
    out = []
    for n in nodes:
        if n.type == "text":
            out.append(dataclasses.replace(n, props={k: v for k, v in n.props.items() if k not in ("_fx",)}))
        elif n.type == "group" and n.children:
            kids = _text_only(n.children)
            if kids:
                out.append(dataclasses.replace(n, children=kids, props={k: v for k, v in n.props.items() if k != "_fx"}))
    return out


def text_mask_of(nodes, t: float, m, r, size) -> Optional[Any]:
    """bool (h, w) of the lettering among ``nodes`` drawn through ``m`` onto a ``size`` canvas (None: no text)."""
    np = _np()
    from PIL import Image
    from src.gallery.visuals.scene import _draw_node, _ordered
    kids = _text_only(nodes)
    if not kids:
        return None
    lay = Image.new("RGBA", size, (0, 0, 0, 0))
    for c in _ordered(kids, t, r):
        _draw_node(lay, c, t, m, r)
    return np.asarray(lay.getchannel("A")) > 24


def frame_post(job, img, t: float, i: int):
    """scene._Job.frame's last step: the frame stack (real motion blur from sub-frames, lettering kept crisp)."""
    from src.gallery.visuals.scene import resolve_colour
    np = _np()
    post = job.d["post"]
    d = {"width": job.width, "height": job.height, "_seed": 0, "dur": job.d.get("duration") or 0.0,
         "_bg_hex": None if job.rgba else (resolve_colour(job.p, job.d["background"]) or job.p.bg)}
    if getattr(job, "draft", False):
        post = draft_stack(post)
        if not post:
            return img
    mp = motion_part(post)
    if mp is not None and getattr(job, "draw_at", None) is not None and job.count > 1:
        p = at(mp, t, d["dur"])
        span = p["shutter"] / job.fps
        ns = int(p["samples"])
        acc = np.asarray(img.convert("RGBA"), dtype=np.float32)
        for k in range(1, ns):
            acc += np.asarray(job.draw_at(max(0.0, t - span * k / max(1, ns - 1))).convert("RGBA"), dtype=np.float32)
        from PIL import Image
        img = Image.fromarray(np.clip(acc / ns + 0.5, 0, 255).astype(np.uint8), "RGBA").convert(img.mode)
    text = None
    if any(p.get("text") == "exclude" for p in post):
        if not hasattr(job, "_fx_text_nodes"):
            job._fx_text_nodes = _text_only(job.d["nodes"])
        if job._fx_text_nodes:
            from PIL import Image
            from src.gallery.visuals.scene import _draw_node, _ordered
            lay = Image.new("RGBA", job.base.size, (0, 0, 0, 0))
            for c in _ordered(job._fx_text_nodes, t, job.r):
                _draw_node(lay, c, t, job.m, job.r)
            a = lay.getchannel("A")
            if job.ss > 1:
                a = a.reduce(job.ss)
            if a.size != (job.width, job.height):
                a = a.resize((job.width, job.height))
            text = np.asarray(a) > 24
    if getattr(job, "draft", False) and job.width * job.height > 200_000:
        from PIL import Image
        full = img.size
        half = (max(1, full[0] // 2), max(1, full[1] // 2))
        d.update(width=half[0], height=half[1], _draft=True)
        if text is not None:
            text = np.asarray(Image.fromarray(text.astype(np.uint8) * 255, "L").resize(half)) > 127
        out = apply(post, img.resize(half, Image.Resampling.BILINEAR), t, i, d, text)
        return out.resize(full, Image.Resampling.BILINEAR)
    return apply(post, img, t, i, d, text)


DRAFT_SKIP = ("bloom", "halation", "lens_flare", "god_rays")


def draft_stack(post: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The frame stack a draft runs: light passes dropped, line boil held at 4 redraws a second."""
    out = []
    for p in post:
        if p["kind"] in DRAFT_SKIP:
            continue
        if p["kind"] == "line_boil" and "rate" not in (p.get("_anim") or {}):
            p = {**p, "rate": min(4, p.get("rate") or 4)}
        out.append(p)
    return out


# ── pre-pass: depth of field, layer effects, scene ``effects`` ────────────

def prepass(fields: Any) -> Tuple[Any, List[str]]:
    """Before staging: scene ``effects`` joins ``finish`` (one frame stack); ``depth_of_field`` becomes blur per
    depth (element ``depth`` / ``layers``; keyed focus = a focus pull); layer ``effects`` wrap the layer's
    elements in a group with that stack. (fields, notes); same object back when none of it is present."""
    if not isinstance(fields, dict):
        return fields, []
    inner_key = "scene" if isinstance(fields.get("scene"), dict) else None
    f = fields["scene"] if inner_key else fields
    low = {_snake(k): k for k in f}
    has_fx = "effects" in low or "fx" in low
    layers = f.get(low.get("layers", "layers"))
    lay_fx = isinstance(layers, list) and any(isinstance(L, dict) and ("effects" in L or "fx" in L) for L in layers)
    fin_raw = f.get(low["finish"]) if "finish" in low else None
    if not has_fx and not lay_fx and not _names_dof(fin_raw):
        return fields, []
    notes: List[str] = []
    f = dict(f)
    if has_fx:
        raw = f.pop(low.get("effects") or low["fx"])
        if "effects" in low and "fx" in low:
            f.pop(low["fx"], None)
        fin = f.pop(low["finish"], None) if "finish" in low else None
        joined = ([] if fin in (None, "", []) else fin if isinstance(fin, list) else [fin]) + \
                 ([] if raw in (None, "", []) else raw if isinstance(raw, list) else [raw])
        f["finish"] = joined
    fin = f.get("finish")
    items = fin if isinstance(fin, list) else ([fin] if fin not in (None, "") else [])
    dof = [it for it in items if kind_of(it) == "depth_of_field"]
    if dof:
        errs: List[str] = []
        raw_dof = _resolve_refs_early(dof[-1], fields, f, errs)
        part = clean_part(_focus_ids(raw_dof, f.get("elements"), errs), "effects.depth_of_field", errs, "frame") \
            if not errs else None
        if errs:
            from src.gallery.visuals.schema import VisualError
            from src.gallery.visuals.library_refs import route_label
            raise VisualError(f"Invalid {route_label(f)}:\n- " + "\n- ".join(errs))
        f["finish"] = [it for it in items if kind_of(it) != "depth_of_field"]
        f = _depth_blur(f, part, notes)
        fnote = _focus_note(raw_dof, part)
        if fnote:
            notes.append(fnote)
    layers = f.get("layers")
    if isinstance(layers, list):
        new = []
        for L in layers:
            if isinstance(L, dict) and ("effects" in L or "fx" in L) and isinstance(L.get("elements"), list):
                L = dict(L)
                stack = L.pop("effects", None) or L.pop("fx", None)
                L.pop("fx", None)
                L["elements"] = [{"type": "group", "id": f"_fx_{_snake(L.get('name') or 'layer')}"[:60],
                                  "children": L["elements"], "effects": stack}]
            new.append(L)
        f["layers"] = new
    return ({**fields, "scene": f} if inner_key else f), notes


def _resolve_refs_early(raw: Any, fields: Dict[str, Any], f: Dict[str, Any], errs: List[str]) -> Any:
    """Time refs ({beat: n}, {marker: x}, ...) in a depth_of_field item to seconds now: the pre-pass cleans it
    before staging resolves the other effect keys (same resolver, same markers)."""
    from src.gallery.visuals import soundsync as SS
    if not SS.has_refs(raw):
        return raw
    marks: List[Dict[str, Any]] = []
    for src in (f, fields):
        mk = src.get("markers")
        if isinstance(mk, list):
            try:
                marks += SS.clean_markers(mk)
            except SS.SoundError:
                pass
            break
    marks += list(fields.get("_markers") or f.get("_markers") or [])
    marks += list(SS.MARKERS.get() or [])
    marks.sort(key=lambda m: m["t"])
    try:
        return SS.resolve_times(raw, marks, "effects.depth_of_field")
    except SS.SoundError as exc:
        errs.append(str(exc))
        return raw


_FOCUS_LABELS = {"characters": 0.0, "character": 0.0, "cast": 0.0, "camera": 0.0}
_FOCUS_VARS = {"t", "dur", "p", "i", "n", "pi", "tau"}


def _focus_ids(raw: Any, els: Any, errs: Optional[List[str]] = None) -> Any:
    """depth_of_field ``focus`` (or a focus key's value) may name an element or a cutout character: its depth
    (characters 0)."""
    if not isinstance(raw, dict):
        return raw
    fk = next((k for k in raw if _snake(k) == "focus"), None)
    if fk is None:
        return raw
    depths: Dict[str, float] = {}

    def scan(items: Any, under: Optional[float]) -> None:
        for e in items if isinstance(items, list) else []:
            if not isinstance(e, dict):
                continue
            dv = _depth_value(e.get("depth", 0)) if under is None else under
            dv = dv if dv is not None else 0.0
            if e.get("id"):
                depths.setdefault(str(e["id"]), dv)
            if e.get("type") == "group" and str(e.get("id") or "").startswith(("_cast", "_piece_")):
                scan(e.get("children"), dv)
    scan(els, None)

    def depth_of(name: Any) -> Any:
        if not isinstance(name, str):
            return name
        if name in depths:
            return depths[name]
        hit = next((v for k, v in depths.items() if k.startswith(name + "-")), None)
        if hit is not None:
            return hit
        if _snake(name) in _FOCUS_LABELS:
            return _FOCUS_LABELS[_snake(name)]
        if errs is not None and re.fullmatch(r"[A-Za-z][\w -]*", name) and name.strip().lower() not in _FOCUS_VARS:
            names = list(dict.fromkeys(k.split("-")[0] for k in depths if not k.startswith("_")))
            msg = (f"effects.depth_of_field.focus: no element {name!r}; use an element / character id ("
                   + ", ".join(names[:16]) + (", ..." if len(names) > 16 else "") + "), the depth label "
                   "\"characters\" (0), or a depth number -1 to 50")
            if msg not in errs:
                errs.append(msg)
            return 0.0
        return name

    val = raw[fk]
    if isinstance(val, list):
        val = [[k[0], depth_of(k[1]), *k[2:]] if isinstance(k, (list, tuple)) and len(k) >= 2 else k for k in val]
    else:
        val = depth_of(val)
    return {**raw, fk: val}


def _names_dof(fin: Any) -> bool:
    items = fin if isinstance(fin, list) else [fin]
    return any(kind_of(it) == "depth_of_field" for it in items if it not in (None, ""))


def _depth_value(dv: Any) -> Optional[float]:
    if isinstance(dv, str) and _snake(dv) in ("screen", "fixed", "hud"):
        return None
    try:
        return float(dv)
    except (TypeError, ValueError):
        return None


_DOF_BAND = 0.25
_DOF_NEAR = 0.2


def _focus_note(raw: Any, part: Dict[str, Any]) -> str:
    fk = next((k for k in raw if _snake(k) == "focus"), None) if isinstance(raw, dict) else None
    if fk is None:
        return ""
    keys = (part.get("_anim") or {}).get("focus", {}).get("keys")
    named = raw[fk]
    if keys and isinstance(named, list) and len(named) == len(keys) and any(
            isinstance(n, (list, tuple)) and len(n) > 1 and isinstance(n[1], str) for n in named):
        bits = [f"{t:g}s " + (f"{n[1]} (depth {v:g})" if isinstance(n, (list, tuple)) and isinstance(n[1], str)
                               else f"depth {v:g}") for (t, v, _e), n in zip(keys, named)]
        return "depth_of_field: focus " + " -> ".join(bits) + "; things behind the focus soften less than things in front"
    if isinstance(named, str) and isinstance(part.get("focus"), (int, float)):
        return f"depth_of_field: focus {named} (depth {part['focus']:g})"
    return ""


def _blur_for(part: Dict[str, Any], depth: float):
    """blur value or keys for an element at ``depth`` (focus keyed -> blur keyed, with the crossing kept)."""
    strength, most = part["strength"], part["max"]

    def b(focus):
        if abs(depth - focus) <= _DOF_BAND:
            return 0.0
        inv = abs(1.0 / max(_DOF_NEAR, 1.0 + focus) - 1.0 / max(_DOF_NEAR, 1.0 + depth))
        return round(min(most, 4.0 * strength * inv), 3)
    a = (part.get("_anim") or {})
    if "focus" in a and "keys" in a["focus"]:
        ks = a["focus"]["keys"]
        out = []
        for j, (t, v, e) in enumerate(ks):
            out.append([t, b(v), e])
            if j + 1 < len(ks):
                t1, v1 = ks[j + 1][0], ks[j + 1][1]
                if (v - depth) * (v1 - depth) < 0:
                    tc = t + (t1 - t) * (depth - v) / (v1 - v)
                    out.append([round(tc, 4), 0.0, e])
        return out
    if "focus" in a:
        return [[round(t, 3), b(at(part, t)["focus"]), "linear"] for t in [x * 0.25 for x in range(0, 121)]]
    return b(part["focus"])


def _depth_blur(f: Dict[str, Any], part: Dict[str, Any], notes: List[str]) -> Dict[str, Any]:
    def wrap(els, depth, extra=None):
        bl = _blur_for(part, depth)
        g = {"type": "group", "children": els, **(extra or {})}
        if isinstance(bl, list):
            g["animate"] = {"blur": bl}
        elif bl > 0.05:
            g["blur"] = bl
        else:
            return None
        return g
    els = f.get("elements")
    if isinstance(els, list):
        out = []
        some = any(isinstance(e, dict) and "depth" in e for e in els)
        run: List[Any] = []

        def flush():
            if run:
                g = wrap(list(run), 0.0) if some else None
                out.extend([g] if g is not None else run)
                run.clear()
        for e in els:
            if not (isinstance(e, dict) and "depth" in e):
                run.append(e)
                continue
            flush()
            dv = _depth_value(e.get("depth"))
            if dv is None:
                out.append(e)
                continue
            inner = {k: v for k, v in e.items() if k != "depth"}
            g = wrap([inner], dv, {"depth": e["depth"]})
            out.append(g or e)
        flush()
        f["elements"] = out
    layers = f.get("layers")
    if isinstance(layers, list):
        new = []
        for L in layers:
            if isinstance(L, dict) and isinstance(L.get("elements"), list):
                dv = _depth_value(L.get("depth", 0))
                if dv is not None:
                    g = wrap(L["elements"], dv)
                    if g is not None:
                        L = {**L, "elements": [g]}
            new.append(L)
        f["layers"] = new
    if not (isinstance(els, list) and any(isinstance(e, dict) and "depth" in e for e in els)) and not layers:
        notes.append("depth_of_field: nothing has a depth (give elements depth or use layers), so no blur; "
                     "tilt_shift blurs by height without depths")
    return f


# ── saved stacks ──────────────────────────────────────────────────────────

def clean_saved(data: Any) -> Dict[str, Any]:
    """A saved effect stack {name, description, effects, scope} (validated); ValueError with fixes."""
    from src import constants as C
    if not isinstance(data, dict):
        raise ValueError('an effect stack is {"name": "Dreamy", "effects": ["bloom", {"kind": "grade", "preset": "pastel"}]}')
    name = re.sub(r"[^\w .,'()&+-]+", "", str(data.get("name") or ""), flags=re.UNICODE).strip()[:C.VISUAL_SAVED_NAME_MAX]
    if not name:
        raise ValueError("name: required (a short name to use it by)")
    if kind_of(name):
        raise ValueError(f"name: {name!r} is a built-in effect; pick another name")
    raw = data.get("effects") if data.get("effects") is not None else data.get("stack")
    scope = _snake(data.get("scope") or "frame")
    if scope not in ("frame", "group", "element"):
        raise ValueError("scope: frame, group or element")
    if not isinstance(raw, list) or not raw:
        raise ValueError('effects: a list of effect names or {kind, ...params}')
    if any(isinstance(it, str) and not kind_of(it) for it in raw):
        raise ValueError("effects: built-in effect names only inside a saved stack (no stacks in stacks)")
    _passes, _layers, errs = clean(raw, "effects", scope)
    if errs:
        raise ValueError("; ".join(errs[:6]))
    return {"name": name, "description": str(data.get("description") or "")[:300], "scope": scope,
            "effects": copy.deepcopy(raw)}


def _stack_names(raw: Any) -> List[str]:
    items = raw if isinstance(raw, list) else [raw]
    out = []
    for it in items:
        if isinstance(it, str) and it.strip() and not kind_of(it):
            out.append(it.strip())
        elif isinstance(it, dict) and isinstance(it.get("stack") or it.get("saved"), str):
            out.append(str(it.get("stack") or it.get("saved")).strip())
    return out


_FX_KEYS = ("effects", "fx", "finish")


def _walk_stacks(obj: Any, fn: Callable[[Any], Any], depth: int = 0):
    """Replace every effects / finish value in a request (any shape) by fn(value)."""
    if depth > 40:
        return obj
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if _snake(k) in _FX_KEYS and v not in (None, "", []):
                out[k] = fn(v)
            else:
                out[k] = _walk_stacks(v, fn, depth + 1)
        return out
    if isinstance(obj, list):
        return [_walk_stacks(v, fn, depth + 1) for v in obj]
    return obj


def has_refs(fields: Any) -> bool:
    found = []
    _walk_stacks(fields, lambda v: found.extend(_stack_names(v)) or v)
    return bool(found)


def resolve_refs(fields: Any, owner: Optional[str]) -> Tuple[Any, List[str]]:
    """Saved effect stacks named in any effects / finish list -> their effects inlined (from the owner's
    library). Same object back when nothing names one; VisualError names the missing stack and the choices."""
    if not has_refs(fields):
        return fields, []
    from src.gallery import visual_library as VL
    from src.gallery.visuals.schema import VisualError
    notes: List[str] = []

    def inline(v):
        items = v if isinstance(v, list) else [v]
        out = []
        for it in items:
            names = _stack_names([it])
            if not names:
                out.append(it)
                continue
            item = VL.get(owner, "effect", names[0])
            if item is None:
                raise VisualError(f"effects: {names[0]!r} is neither an effect ({', '.join(KINDS[:10])}, ...) nor a "
                                  "saved effect stack. " + VL.unknown("effect", names[0], owner))
            out += copy.deepcopy(item.get("effects") or [])
            notes.append(f"effect stack {item['name']!r}: {len(item.get('effects') or [])} effect(s)")
        return out
    return _walk_stacks(fields, inline), notes


# ── vector output: SVG filters ────────────────────────────────────────────

def _f(v: float) -> str:
    return f"{float(v):.4g}"


def svg_filter(stack: List[Dict[str, Any]], fid: str = "fx", k: float = 1.0, palette=None,
               unbounded: bool = False) -> Tuple[Optional[str], List[str]]:
    """(``<filter>`` markup or None, kinds with no SVG filter). Plain values only (keyed / expression params are
    listed as unsupported: the caller rasterises them). ``k`` = output px per scene px; ``palette`` resolves theme
    colour tokens. Numbers and #hex colours only reach the markup. ``unbounded``: the filter region is the whole
    user space (an element's glow / shadow reaches past a box relative to its own size: a short text's halo was
    cut flat), else 25 % round the element's box."""
    from src.gallery.visuals.theme import rgb_hex
    d = {"_pal": palette}
    prims: List[str] = []
    bad: List[str] = []
    cur = "SourceGraphic"
    n = 0

    def nid():
        nonlocal n
        n += 1
        return f"r{n}"
    for p in stack or []:
        kd = p["kind"]
        if CATALOGUE[kd]["svg"] is not True or p.get("_anim") or (kd == "motion_blur"):
            bad.append(kd)
            continue
        out = nid()
        if kd == "blur":
            prims.append(f'<feGaussianBlur in="{cur}" stdDeviation="{_f(p["radius"] * k / 2)}" result="{out}"/>')
        elif kd == "drop_shadow":
            col = rgb_hex(_col(d, p["colour"], "#000000"))
            prims.append(f'<feDropShadow in="{cur}" dx="{_f(p["dx"] * k)}" dy="{_f(p["dy"] * k)}" '
                         f'stdDeviation="{_f(p["blur"] * k / 2)}" flood-color="{col}" flood-opacity="{_f(p["opacity"])}" result="{out}"/>')
        elif kd in ("glow", "bloom"):
            rad = (p["radius"]) * k * 0.8
            b, m = nid(), nid()
            if kd == "glow" and p["colour"] != "auto":
                col = rgb_hex(_col(d, p["colour"], "#ffffff"))
                prims += [f'<feFlood flood-color="{col}" result="{m}c"/>',
                          f'<feComposite in="{m}c" in2="{cur}" operator="in" result="{m}"/>',
                          f'<feGaussianBlur in="{m}" stdDeviation="{_f(rad)}" result="{b}"/>']
            else:
                prims.append(f'<feGaussianBlur in="{cur}" stdDeviation="{_f(rad)}" result="{b}"/>')
            prims += [f'<feComponentTransfer in="{b}" result="{b}s"><feFuncA type="linear" slope="{_f(min(2.5, p["strength"] * 1.5))}"/></feComponentTransfer>',
                      f'<feMerge result="{out}"><feMergeNode in="{b}s"/><feMergeNode in="{cur}"/></feMerge>']
        elif kd == "hue_sat":
            prims.append(f'<feColorMatrix in="{cur}" type="hueRotate" values="{_f(p["hue"])}" result="{out}h"/>')
            prims.append(f'<feColorMatrix in="{out}h" type="saturate" values="{_f(min(1, p["saturation"]))}" result="{out}"/>'
                         if p["saturation"] <= 1 else
                         f'<feColorMatrix in="{out}h" type="matrix" values="{_sat_matrix(p["saturation"])}" result="{out}"/>')
        elif kd in ("levels", "curves", "posterise"):
            funcs = _transfer(p)
            prims.append(f'<feComponentTransfer in="{cur}" result="{out}">{funcs}</feComponentTransfer>')
        elif kd == "grade":
            slope = 2.0 ** p["exposure"] * p["gain"] * p["contrast"]
            icpt = 0.5 - 0.5 * p["contrast"] + p["lift"]
            r_s, b_s = slope * (1 + 0.18 * p["temperature"]), slope * (1 - 0.18 * p["temperature"])
            g_s = slope * (1 - 0.12 * p["tint"])
            prims.append(f'<feComponentTransfer in="{cur}" result="{out}t">'
                         f'<feFuncR type="gamma" amplitude="{_f(r_s)}" exponent="{_f(1 / p["gamma"])}" offset="{_f(icpt)}"/>'
                         f'<feFuncG type="gamma" amplitude="{_f(g_s)}" exponent="{_f(1 / p["gamma"])}" offset="{_f(icpt)}"/>'
                         f'<feFuncB type="gamma" amplitude="{_f(b_s)}" exponent="{_f(1 / p["gamma"])}" offset="{_f(icpt)}"/>'
                         '</feComponentTransfer>')
            prims.append(f'<feColorMatrix in="{out}t" type="matrix" values="{_sat_matrix(p["saturation"])}" result="{out}"/>')
        elif kd == "sharpen":
            a = p["amount"]
            prims.append(f'<feConvolveMatrix in="{cur}" order="3" kernelMatrix="0 {_f(-a)} 0 {_f(-a)} {_f(1 + 4 * a)} '
                         f'{_f(-a)} 0 {_f(-a)} 0" preserveAlpha="true" result="{out}"/>')
        elif kd == "warp" and p["mode"] == "noise" and p["speed"] == 0:
            prims += [f'<feTurbulence type="fractalNoise" baseFrequency="{_f(1 / max(4, p["size"] * k))}" numOctaves="2" seed="3" result="{out}n"/>',
                      f'<feDisplacementMap in="{cur}" in2="{out}n" scale="{_f(p["amount"] * k * 2)}" xChannelSelector="R" yChannelSelector="G" result="{out}"/>']
        elif kd == "ink":
            col = rgb_hex(_col(d, p["colour"], "#1b1612"))
            prims += [f'<feMorphology in="SourceAlpha" operator="dilate" radius="{_f(p["width"] * k)}" result="{out}d"/>',
                      f'<feFlood flood-color="{col}" result="{out}f"/>',
                      f'<feComposite in="{out}f" in2="{out}d" operator="in" result="{out}o"/>',
                      f'<feMerge result="{out}"><feMergeNode in="{out}o"/><feMergeNode in="{cur}"/></feMerge>']
        elif kd == "chromatic":
            a = p["amount"] * k
            prims += [f'<feColorMatrix in="{cur}" type="matrix" values="1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0" result="{out}r"/>',
                      f'<feOffset in="{out}r" dx="{_f(-a)}" result="{out}ro"/>',
                      f'<feColorMatrix in="{cur}" type="matrix" values="0 0 0 0 0 0 1 0 0 0 0 0 0 0 0 0 0 0 1 0" result="{out}g"/>',
                      f'<feColorMatrix in="{cur}" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 1 0 0 0 0 0 1 0" result="{out}b"/>',
                      f'<feOffset in="{out}b" dx="{_f(a)}" result="{out}bo"/>',
                      f'<feBlend in="{out}ro" in2="{out}g" mode="screen" result="{out}rg"/>',
                      f'<feBlend in="{out}rg" in2="{out}bo" mode="screen" result="{out}"/>']
        elif kd == "form_shade":
            lx, ly = _light_vec(p["light"])
            col = rgb_hex(_col(d, p["colour"], "#3a2c5a"))
            bands = max(1, int(p["bands"]))
            last = cur
            i0 = p["inset"] * k
            src = "SourceAlpha"
            if i0 > 0:
                prims += [f'<feOffset in="SourceAlpha" dx="{_f(lx * i0)}" dy="{_f(ly * i0)}" result="{out}io"/>',
                          f'<feComposite in="{out}io" in2="SourceAlpha" operator="in" result="{out}in"/>',
                          f'<feOffset in="SourceAlpha" dx="{_f(-lx * i0)}" dy="{_f(-ly * i0)}" result="{out}lo"/>',
                          f'<feComposite in="{out}lo" in2="SourceAlpha" operator="in" result="{out}ln"/>']
                src = f"{out}in"
            for b in range(1, bands + 1):
                w = p["width"] * k * b / bands + i0
                q = f"{out}b{b}"
                prims += [f'<feOffset in="SourceAlpha" dx="{_f(lx * w)}" dy="{_f(ly * w)}" result="{q}o"/>',
                          f'<feComposite in="{src}" in2="{q}o" operator="out" result="{q}m"/>']
                mask = f"{q}m"
                if p["softness"] > 0:
                    prims += [f'<feGaussianBlur in="{q}m" stdDeviation="{_f(p["softness"] * k)}" result="{q}s"/>',
                              f'<feComposite in="{q}s" in2="SourceAlpha" operator="in" result="{q}i"/>']
                    mask = f"{q}i"
                prims += [f'<feComponentTransfer in="{mask}" result="{q}a"><feFuncA type="linear" '
                          f'slope="{_f(p["strength"] / bands)}"/></feComponentTransfer>',
                          f'<feFlood flood-color="{col}" result="{q}c"/>',
                          f'<feComposite in="{q}c" in2="{q}a" operator="in" result="{q}t"/>',
                          f'<feBlend in="{q}t" in2="{last}" mode="multiply" result="{q}r"/>']
                last = f"{q}r"
            if p["highlight"] > 0:
                w = p["width"] * k * 0.6 + i0
                hc = rgb_hex(_col(d, p["highlight_colour"], "#fff6e0"))
                lit = f"{out}ln" if i0 > 0 else "SourceAlpha"
                prims += [f'<feOffset in="SourceAlpha" dx="{_f(-lx * w)}" dy="{_f(-ly * w)}" result="{out}ho"/>',
                          f'<feComposite in="{lit}" in2="{out}ho" operator="out" result="{out}hm"/>',
                          f'<feComponentTransfer in="{out}hm" result="{out}ha"><feFuncA type="linear" '
                          f'slope="{_f(p["highlight"])}"/></feComponentTransfer>',
                          f'<feFlood flood-color="{hc}" result="{out}hc"/>',
                          f'<feComposite in="{out}hc" in2="{out}ha" operator="in" result="{out}ht"/>',
                          f'<feBlend in="{out}ht" in2="{last}" mode="screen" result="{out}hr"/>']
                last = f"{out}hr"
            prims.append(f'<feComposite in="{last}" in2="SourceAlpha" operator="in" result="{out}"/>')
        elif kd == "grain":
            prims += [f'<feTurbulence type="fractalNoise" baseFrequency="{_f(0.9 / max(0.5, p["size"] * k))}" numOctaves="1" seed="7" result="{out}n"/>',
                      f'<feColorMatrix in="{out}n" type="matrix" values="0 0 0 0 0.5 0 0 0 0 0.5 0 0 0 0 0.5 0 0 0 {_f(p["strength"] * 2)} 0" result="{out}g"/>',
                      f'<feBlend in="{cur}" in2="{out}g" mode="overlay" result="{out}x"/>',
                      f'<feComposite in="{out}x" in2="SourceAlpha" operator="in" result="{out}"/>']
        elif kd in ("vignette", "letterbox", "scanlines"):
            bad.append(kd)
            n -= 1
            continue
        else:
            bad.append(kd)
            n -= 1
            continue
        cur = out
    if not prims:
        return None, bad
    region = (f'filterUnits="userSpaceOnUse" x="{-_FILTER_REACH}" y="{-_FILTER_REACH}" width="{2 * _FILTER_REACH}" '
              f'height="{2 * _FILTER_REACH}"' if unbounded else 'x="-25%" y="-25%" width="150%" height="150%"')
    return (f'<filter id="{fid}" {region} color-interpolation-filters="sRGB">'
            + "".join(prims) + "</filter>"), bad


_FILTER_REACH = 100000


def _sat_matrix(s: float) -> str:
    r, g, b = 0.2126, 0.7152, 0.0722
    rows = [[r + (1 - r) * s, g - g * s, b - b * s], [r - r * s, g + (1 - g) * s, b - b * s], [r - r * s, g - g * s, b + (1 - b) * s]]
    return " ".join(" ".join(_f(v) for v in row) + " 0 0" for row in rows) + " 0 0 0 1 0"


def _transfer(p: Dict[str, Any]) -> str:
    np = _np()
    if p["kind"] == "posterise":
        n = int(p["levels"])
        vals = " ".join(_f(i / (n - 1)) for i in range(n))
        return "".join(f'<feFunc{c} type="discrete" tableValues="{vals}"/>' for c in "RGB")
    if p["kind"] == "levels":
        lut = _levels_lut(p)[:: 255 // 16] / 255.0
        vals = " ".join(_f(v) for v in lut)
        return "".join(f'<feFunc{c} type="table" tableValues="{vals}"/>' for c in "RGB")
    master = _curve_lut(p.get("master"))
    out = ""
    for c, key in zip("RGB", ("red", "green", "blue")):
        lut = _curve_lut(p.get(key))[master][:: 255 // 16].astype(np.float32) / 255.0
        out += f'<feFunc{c} type="table" tableValues="{" ".join(_f(v) for v in lut)}"/>'
    return out


def vector_ok(stack: Any) -> Tuple[bool, List[str]]:
    """(every effect maps to SVG, the ones that force raster)."""
    _m, bad = svg_filter(stack or [])
    bad = [b for b in bad if b not in ("vignette", "letterbox", "scanlines")]
    return not bad, bad


# ── video clips: ffmpeg filters ───────────────────────────────────────────

def ffmpeg_filters(stack: List[Dict[str, Any]], W: int, H: int, fps: float) -> Tuple[List[str], List[str]]:
    """(filters for a clip's chain, notes for effects with no ffmpeg equivalent / keyed params). Values are
    numbers from the validated stack only (no text from the call reaches the graph)."""
    u = min(H / 1080.0, W / 1920.0 * 1.25) or 1.0
    out: List[str] = []
    notes: List[str] = []
    for p0 in stack or []:
        kd = p0["kind"]
        p = p0
        if p0.get("_anim"):
            notes.append(f"{kd}: keyed / expression settings use their first value in a video clip")
        if not CATALOGUE[kd]["ffmpeg"]:
            notes.append(f"{kd}: no video filter; left out of this clip (use it inside a draw_custom / animate_puppets animation)")
            continue
        if kd == "blur":
            out.append(f"gblur=sigma={_f(max(0.1, p['radius'] * u / 2))}")
        elif kd == "motion_blur":
            if p["mode"] == "motion":
                out.append(f"tmix=frames={int(max(2, min(8, round(p['shutter'] * 2 + 1))))}")
            else:
                out.append(f"avgblur=sizeX={int(max(1, p['length'] * u / 2))}:sizeY=1")
        elif kd == "chromatic":
            a = int(round(p["amount"] * u))
            out.append(f"rgbashift=rh={-a}:bh={a}")
        elif kd == "vignette":
            out.append(f"vignette=angle={_f(0.2 + p['strength'] * 0.6)}")
        elif kd == "grain":
            out.append(f"noise=alls={int(min(100, p['strength'] * 160))}:allf=t")
        elif kd == "sharpen":
            sz = int(max(3, min(13, round(p["radius"] * u) * 2 + 1)))
            out.append(f"unsharp={sz}:{sz}:{_f(min(5, p['amount'] * 1.5))}")
        elif kd == "grade":
            out.append(f"eq=brightness={_f(max(-1, min(1, p['lift'] + p['exposure'] * 0.25)))}:contrast={_f(p['contrast'])}"
                       f":saturation={_f(p['saturation'])}:gamma={_f(p['gamma'])}")
            if abs(p["temperature"]) > 0.01 or abs(p["tint"]) > 0.01:
                t, g = p["temperature"], p["tint"]
                out.append(f"colorchannelmixer=rr={_f(1 + 0.18 * t)}:gg={_f(1 - 0.12 * g)}:bb={_f(1 - 0.18 * t)}")
            if p["strength"] < 0.999:
                notes.append("grade: strength under 1 is applied at full strength in a video clip")
        elif kd == "curves":
            def pts(v):
                return " ".join(f"{_f(a)}/{_f(b)}" for a, b in (v or [])) or "0/0 1/1"
            out.append(f"curves=master='{pts(p.get('master'))}':red='{pts(p.get('red'))}':green='{pts(p.get('green'))}'"
                       f":blue='{pts(p.get('blue'))}'")
        elif kd == "levels":
            out.append(f"colorlevels=rimin={_f(p['in_black'])}:gimin={_f(p['in_black'])}:bimin={_f(p['in_black'])}"
                       f":rimax={_f(p['in_white'])}:gimax={_f(p['in_white'])}:bimax={_f(p['in_white'])}"
                       f":romin={_f(p['out_black'])}:gomin={_f(p['out_black'])}:bomin={_f(p['out_black'])}"
                       f":romax={_f(p['out_white'])}:gomax={_f(p['out_white'])}:bomax={_f(p['out_white'])}")
            if abs(p["gamma"] - 1) > 0.01:
                out.append(f"eq=gamma={_f(p['gamma'])}")
        elif kd == "hue_sat":
            out.append(f"hue=h={_f(p['hue'])}:s={_f(p['saturation'])}:b={_f(p['lightness'] * 3)}")
        elif kd == "pixelate":
            b = int(max(2, round(p["size"] * u)))
            out.append(f"scale=iw/{b}:ih/{b}:flags=area,scale=iw*{b}:ih*{b}:flags=neighbor")
        elif kd == "posterise":
            step = 256 // max(2, int(p["levels"]))
            ex = f"trunc(val/{step})*{step}"
            out.append(f"lutrgb=r='{ex}':g='{ex}':b='{ex}'")
        elif kd == "ink":
            out.append("edgedetect=mode=colormix:high=0.3:low=0.1")
        elif kd == "scanlines":
            gap = int(max(2, round(p["spacing"] * u)))
            k = _f(1 - p["strength"])
            out.append(f"geq=r='r(X,Y)*if(lt(mod(Y,{gap}),1),{k},1)':g='g(X,Y)*if(lt(mod(Y,{gap}),1),{k},1)'"
                       f":b='b(X,Y)*if(lt(mod(Y,{gap}),1),{k},1)'")
        elif kd == "letterbox":
            out.append(f"drawbox=x=0:y=0:w=iw:h=ih*{_f(p['height'])}:color=black:t=fill,"
                       f"drawbox=x=0:y=ih*{_f(1 - p['height'])}:w=iw:h=ih*{_f(p['height'])}:color=black:t=fill")
        elif kd == "flicker":
            out.append(f"eq=brightness='{_f(p['strength'] * 0.3)}*(random(0)-0.5)':eval=frame")
        elif kd == "film":
            out.append(f"noise=alls={int(min(100, p['grain'] * 120))}:allf=t")
            if p["vignette"] > 0:
                out.append(f"vignette=angle={_f(0.2 + p['vignette'] * 0.6)}")
            if p["flicker"] > 0:
                out.append(f"eq=brightness='{_f(p['flicker'] * 0.5)}*(random(0)-0.5)':eval=frame")
    return out, notes


# ── levels and docs ───────────────────────────────────────────────────────

def level_of(raw: Any) -> int:
    """Agent level of one effects value: 1 names, 2 params, 3 keyed / expression params, 4 saved stack names."""
    if raw in (None, "", [], False):
        return 0
    from src.gallery.visuals.expr import looks_like_expr
    lv = 0
    for it in raw if isinstance(raw, list) else [raw]:
        if isinstance(it, str):
            lv = max(lv, 1 if kind_of(it) else 4)
        elif isinstance(it, dict):
            if it.get("stack") or it.get("saved"):
                lv = max(lv, 4)
                continue
            params = {k: v for k, v in it.items() if _snake(k) not in ("kind", "type", "effect")}
            if kind_of(it) == "depth_of_field":
                fk = next((k for k in params if _snake(k) == "focus"), None)
                if fk is not None and _focus_by_names(params[fk]):
                    params.pop(fk)
            keyed = any(isinstance(v, list) and _snake(k) not in ("master", "red", "green", "blue") or isinstance(v, dict)
                        or isinstance(v, str) and looks_like_expr(v) and "t" in v for k, v in params.items())
            lv = max(lv, 3 if keyed else 2 if params else 1)
    return lv


def _focus_by_names(v: Any) -> bool:
    """A focus given as an element / character name, or keys [[t, name], ...] with names only."""
    def name(x):
        return isinstance(x, str) and x.strip() != "t" and re.fullmatch(r"[A-Za-z][\w-]*", x.strip()) is not None
    if isinstance(v, str):
        return name(v)
    return isinstance(v, list) and bool(v) and all(
        isinstance(k, (list, tuple)) and len(k) >= 2 and name(k[1]) for k in v)


def needs(fields: Any) -> Dict[str, int]:
    """{"effects": level} for the level memory (frame, element and group stacks; element stacks are L3)."""
    best = [0]

    def see(v, el=False):
        best[0] = max(best[0], level_of(v), 3 if el and level_of(v) else 0)
        return v

    if isinstance(fields, dict):
        for k in ("effects", "fx", "finish"):
            if k in fields:
                see(fields[k])
        for k in ("elements", "layers", "characters"):
            _walk_stacks(fields.get(k), lambda v: see(v, True))
    return {"effects": best[0]} if best[0] > 1 else {}


_TOPIC_WORDS = ("effects", "effect", "post", "post_processing", "postprocessing", "filters", "finish", "style",
                "styles", "style_passes", "passes")
_TOPIC_ALIASES = ("gaussian_blur", "radial_blur", "dof", "focus_pull", "chromatic_aberration", "lensflare",
                  "light_leaks", "godrays", "film_grain", "colour_grade", "color_grade", "hue_saturation",
                  "posterize", "ink_outline", "boil", "cel_shading", "rim_light", "drop_shadow", "glitch_bars")


def wants_topic(topic: str) -> bool:
    t = _snake(topic)
    return t in _TOPIC_WORDS or t in KINDS or t in _TOPIC_ALIASES or t.startswith("effects_") and t[8:] in GROUPS


def describe(topic: str = "effects") -> str:
    """visual-tool about=effects (or effects_<group> / one effect name)."""
    t = _snake(topic)
    t = t[8:] if t.startswith("effects_") else ALIASES.get(t, t)
    if t in CATALOGUE:
        return _one(t) + "\n\n" + _how()
    if t in GROUPS:
        return "\n".join(_one(k) for k in GROUPS[t]) + "\n\n" + _how()
    rows = [f"- {g}: {', '.join(ks)}" for g, ks in GROUPS.items()]
    return ("effects: post-processing on the frame, a group / layer or one element. One list of names or "
            "{kind, ...params}, run in order.\n" + "\n".join(rows) + "\n\n" + _how()
            + "\nabout=<effect> (e.g. about=bloom) lists its settings; about=effects_<group> a group (effects_light).")


def _one(kind: str) -> str:
    row = CATALOGUE[kind]
    bits = []
    for name, spec in row["params"].items():
        if spec["type"] == "choice":
            bits.append(f"{name} {'|'.join(spec['choices'])} (default {spec['default']})")
        elif spec["type"] in ("number", "int"):
            bits.append(f"{name} {spec['min']:g}..{spec['max']:g} (default {spec['default']:g})")
        elif spec["type"] == "points":
            bits.append(f"{name} [[in, out], ...]")
        elif spec["type"] in ("pos", "len"):
            bits.append(f"{name} {spec['hint']} (default {spec['default']})")
        else:
            bits.append(f"{name} ({spec['type']}, default {spec['default']})")
    where = ", ".join(row["scopes"])
    if kind == "depth_of_field":
        vec = "vector: kept (a blur per depth, rack focus too)"
    elif kind == "warp":
        vec = "vector: kept only still (speed 0), else rasterises"
    elif row["svg"] == "frame":
        vec = "vector: kept on the frame, rasterises on an element or group"
    else:
        vec = "vector: kept" if row["svg"] else "vector: rasterises"
    vid = "video clip: yes" if row["ffmpeg"] else "video clip: no"
    extra = " Grade presets: " + ", ".join(GRADES) + "." if kind == "grade" else ""
    return f"- {kind}: {row['help']}. {'; '.join(bits) or 'no settings'}. On: {where}. {vec}; {vid}.{extra}"


def _how() -> str:
    return (
        "Where: scene \"effects\": [...] (whole frame; \"finish\" is the same list); any element or group "
        "\"effects\": [...] (that element only); layers [{name, depth, effects, elements}]; edit_video clip "
        "\"effects\" (video / image / animation clips, ffmpeg filters).\n"
        "Levels: L1 names \"effects\": [\"bloom\", \"grain\"]; a rack focus by names (focus takes an element or "
        "character id, e.g. \"fox\", \"hills\", or the label \"characters\"; cutout scenery has depths: sky 9, "
        "hills 3, characters 0, front grass -0.15; an unknown name is an error listing the ids; key times may be "
        "{\"beat\": 5}): {\"kind\": \"depth_of_field\", \"focus\": [[0, \"hills\"], [2, \"fox\"]]}. "
        "L2 settings {\"kind\": \"glow\", \"radius\": 20}. "
        "L3 keyed or maths: {\"kind\": \"blur\", \"radius\": [[0, 12], [1.5, 0]]} (focus in), "
        "{\"kind\": \"depth_of_field\", \"focus\": [[0, 0], [2, 6]]} (focus pull across depth numbers), "
        "{\"kind\": \"warp\", \"amount\": \"4 + 3*sin(t)\"}; per element: {\"type\": \"text\", ..., \"effects\": [\"glow\"]}. "
        "L4 saved stacks: save_effects={\"name\": \"Dreamy\", \"effects\": [...]} on any make tool once, then "
        "\"effects\": [\"Dreamy\"] anywhere.\n"
        "Text stays crisp: line_boil, ink, cel, rim and warp skip lettering (text: \"include\" to boil it too). "
        "motion_blur mode motion smears along the real movement (element / group / frame; costs a few extra "
        "draws). Vector (SVG) output keeps blur, drop_shadow, glow, bloom, colour (grade, levels, curves, hue_sat, "
        "posterise), sharpen, ink, form_shade, chromatic, grain, vignette, scanlines, letterbox, depth_of_field and "
        "still warp (speed 0); on the frame also light_leak, dust, scratches, flicker; keyed or maths settings (not "
        "a depth_of_field focus) and "
        "anything else make the output a raster with a note.")
