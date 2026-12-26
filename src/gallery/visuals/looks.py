"""Modular looks for the video blocks (title_card, lower_third, end_card, bumper).

A look is a composition of named parts, one vocabulary for presets, user looks and random mixes:

    {"base": preset | None, "seed": int, "colour": {...}, "palette": {...}, "type": {role: {...}},
     "treatment": {role: [part, ...]}, "layout": part, "background": part, "image": [part, ...],
     "graphics": [part, ...], "motion": {role: part}, "camera": part, "enter": part, "exit": part,
     "finish": [part, ...], "strap": part, "timing": {...}, "guard": {...}}

A part = {"kind": <name>, ...params}. ``part_catalogue()`` lists every slot, kind and param (type, range, default,
label) as JSON for editors; ``resolve_look(comp, errors)`` validates (path-named, "did you mean") and fills
defaults; ``random_look(seed)`` builds a tasteful random mix; ``describe_looks()`` is the model-facing text.
``compose.py`` turns a resolved look into scene elements; design checks (contrast, safe area, minimum hold,
layer caps) run there and in ``resolve_look``.
"""
from __future__ import annotations

import colorsys
import copy
import random
from typing import Any, Dict, List, Optional, Tuple
from src.gallery.visuals.words import close as _close, snake as _snake

ROLES = ("title", "subtitle", "kicker", "item", "number")
EASES = ("linear", "in", "out", "in_out", "back", "bounce", "expo", "step")
PALETTE_KEYS = ("bg", "bg2", "text", "muted", "accent", "accent2", "plate", "plate_text", "plate_muted")


def P(type_: str, default: Any = None, lo: Any = None, hi: Any = None, step: Any = None, choices=None,
      label: str = "") -> Dict[str, Any]:
    out: Dict[str, Any] = {"type": type_, "default": default}
    if lo is not None:
        out["min"] = lo
    if hi is not None:
        out["max"] = hi
    if step is not None:
        out["step"] = step
    if choices is not None:
        out["choices"] = list(choices)
    if label:
        out["label"] = label
    return out


def _c(default="accent", label=""):
    return P("colour", default, label=label)


_S = P("number", 0.5, 0, 1, 0.05, label="strength")
_DUR = P("number", 0.8, 0.1, 4, 0.05, label="seconds")
_EASE = P("choice", "expo", choices=EASES, label="easing")
_DIR = P("choice", "left", choices=("left", "right", "up", "down"), label="direction")
_DIR_T = P("choice", "auto", choices=("auto", "left", "right", "up", "down"), label="direction")

def _effect_rows():
    from src.gallery.visuals.effects import look_rows
    return look_rows()


_PARTS: Dict[str, Dict[str, Tuple[str, str, Dict[str, Any]]]] = {
    "colour": {
        "theme": ("App theme", "the user's app colours", {}),
        "monochrome": ("Monochrome", "one hue in many lightnesses", {
            "hue": P("number", 210, 0, 360, 1), "saturation": P("number", 0.5, 0, 1, 0.05),
            "mode": P("choice", "dark", choices=("dark", "light"))}),
        "duotone": ("Duotone", "two hues: ground and ink", {
            "hue": P("number", 230, 0, 360, 1), "hue2": P("number", 30, 0, 360, 1),
            "saturation": P("number", 0.7, 0, 1, 0.05), "mode": P("choice", "dark", choices=("dark", "light"))}),
        "complementary": ("Complementary", "a hue and its opposite as accents", {
            "hue": P("number", 200, 0, 360, 1), "saturation": P("number", 0.65, 0, 1, 0.05),
            "mode": P("choice", "dark", choices=("dark", "light"))}),
        "analogous": ("Analogous", "neighbouring hues, calm", {
            "hue": P("number", 160, 0, 360, 1), "spread": P("number", 30, 5, 90, 1),
            "saturation": P("number", 0.6, 0, 1, 0.05), "mode": P("choice", "dark", choices=("dark", "light"))}),
        "triad": ("Triad", "three hues 120 degrees apart", {
            "hue": P("number", 10, 0, 360, 1), "saturation": P("number", 0.7, 0, 1, 0.05),
            "mode": P("choice", "dark", choices=("dark", "light"))}),
        "neutral": ("Neutral + accent", "greys with one strong accent", {
            "hue": P("number", 0, 0, 360, 1), "warmth": P("number", 0, -1, 1, 0.1),
            "mode": P("choice", "dark", choices=("dark", "light"))}),
        "custom": ("Custom", "palette given in palette", {}),
    },
    "layout": {
        "centred": ("Centred stack", "logo, kicker, title, subtitle stacked in the middle", {
            "y": P("pos_y", "47%", 0.2, 0.8, label="vertical centre")}),
        "asymmetric": ("Asymmetric grid", "text block left-set at a column of a 12-column grid and set below centre (1 = the safe margin, 2-3 read as left-set, higher columns drift towards the middle and read as off-centre: use centred for a centred block)", {
            "column": P("int", 2, 1, 6, 1, label="start column of a 12-column grid"), "y": P("pos_y", "55%", 0.2, 0.8)}),
        "split": ("Split screen", "a colour panel on one side carries kicker / number, text on the other", {
            "side": P("choice", "left", choices=("left", "right")), "ratio": P("number", 0.38, 0.2, 0.6, 0.01),
            "panel": _c("accent")}),
        "giant": ("Full-bleed giant type", "the title as large as fits, the other lines small beside it; corner anchors the block", {
            "corner": P("choice", "bottom_left", choices=("bottom_left", "bottom_right", "top_left", "top_right"),
                        label="corner the block hugs: small lines in it, the title next to them on the same side"),
            "opacity": P("number", 1.0, 0.1, 1, 0.05, label="title opacity")}),
        "vertical": ("Vertical type", "title turned 90 degrees along an edge, other lines across", {
            "edge": P("choice", "left", choices=("left", "right"))}),
        "diagonal": ("Diagonal", "the whole text block tilted", {"rotate": P("number", -8, -30, 30, 1)}),
        "corner": ("Corner anchored", "text block anchored to a corner of the title-safe area", {
            "corner": P("choice", "bottom_left", choices=("bottom_left", "bottom_right", "top_left", "top_right"))}),
        "radial": ("Circular", "kicker set round a circle, title in the middle", {
            "radius": P("number", 0.3, 0.15, 0.45, 0.01, label="of height"),
            "spin": P("number", 8, -90, 90, 1, label="degrees per second")}),
        "ticker": ("Ticker", "the title runs as a marquee band; subtitle above it", {
            "speed": P("number", 120, 20, 600, 10, label="px per second at 1080p"),
            "band": _c("accent2", "band colour"), "y": P("pos_y", "62%", 0.2, 0.85)}),
        "cards": ("Stacked cards", "each line on its own card, cards offset in a staircase", {
            "offset": P("number", 28, 0, 120, 2), "card": _c("bg2", "card colour"),
            "radius": P("number", 6, 0, 40, 1)}),
        "grid": ("Modular grid", "a grid of coloured cells; text sits in some, others carry colour", {
            "cols": P("int", 4, 2, 8, 1), "rows": P("int", 3, 2, 6, 1), "gap": P("number", 6, 0, 40, 1),
            "fill": P("number", 0.35, 0, 1, 0.05, label="share of filled cells")}),
    },
    "background": {
        "none": ("None", "no background: see-through", {}),
        "solid": ("Solid", "one colour", {"colour": _c("bg")}),
        "gradient": ("Gradient", "linear gradient", {"from": _c("bg"), "to": _c("bg2"), "direction": P("number", 90, -360, 360, 1)}),
        "radial": ("Radial", "radial gradient", {"inner": _c("bg2"), "outer": _c("bg"), "cx": P("pos_x", "50%", 0, 1),
                                                 "cy": P("pos_y", "45%", 0, 1), "spread": P("number", 1.0, 0.2, 3, 0.05)}),
        "mesh": ("Soft mesh", "three blurred colour blobs drifting", {"strength": P("number", 0.6, 0, 1, 0.05),
                                                                       "drift": P("number", 0.3, 0, 2, 0.05)}),
        "noise": ("Noise field", "slow mottled texture", {"strength": P("number", 0.3, 0, 1, 0.05),
                                                          "scale": P("number", 24, 4, 120, 1),
                                                          "fps": P("number", 4, 0, 24, 1)}),
        "grid": ("Grid", "line grid", {"spacing": P("number", 64, 16, 240, 4), "strength": P("number", 0.08, 0, 1, 0.01),
                                       "colour": _c("accent"), "perspective": P("bool", False)}),
        "dots": ("Dot grid", "regular dots", {"spacing": P("number", 32, 8, 160, 2), "size": P("number", 2, 0.5, 12, 0.5),
                                               "strength": P("number", 0.25, 0, 1, 0.05), "colour": _c("muted")}),
        "stripes": ("Stripes", "diagonal stripes", {"width": P("number", 24, 4, 200, 2), "rotate": P("number", 45, -90, 90, 1),
                                                    "strength": P("number", 0.08, 0, 1, 0.01), "colour": _c("accent")}),
        "rings": ("Concentric rings", "rings round a point", {"spacing": P("number", 40, 8, 200, 2),
                                                              "strength": P("number", 0.12, 0, 1, 0.01), "colour": _c("accent"),
                                                              "cx": P("pos_x", "50%", 0, 1), "cy": P("pos_y", "50%", 0, 1)}),
        "waves": ("Waves", "flowing sine lines", {"count": P("int", 14, 3, 60, 1), "amplitude": P("number", 30, 0, 200, 2),
                                                  "strength": P("number", 0.2, 0, 1, 0.05), "colour": _c("accent"),
                                                  "speed": P("number", 0.3, 0, 3, 0.05)}),
        "flow": ("Flow lines", "noise flow field lines", {"count": P("int", 260, 40, 1200, 20), "length": P("int", 60, 10, 200, 5),
                                                         "strength": P("number", 0.35, 0, 1, 0.05), "colour": _c("accent")}),
        "voronoi": ("Voronoi", "cell edges of random points", {"cells": P("int", 40, 6, 300, 2),
                                                               "strength": P("number", 0.25, 0, 1, 0.05), "colour": _c("accent")}),
        "halftone": ("Halftone", "dots growing across the frame", {"spacing": P("number", 18, 6, 80, 1),
                                                                   "strength": P("number", 0.35, 0, 1, 0.05), "colour": _c("accent"),
                                                                   "direction": _DIR}),
        "paper": ("Paper", "flat ground with a soft shade", {"colour": _c("bg"), "shade": _c("bg2"),
                                                             "strength": P("number", 0.9, 0, 1, 0.05)}),
    },
    "image": {
        "duotone": ("Duotone", "picture in two colours", {"dark": _c("bg"), "light": _c("accent")}),
        "gradient_map": ("Gradient map", "picture lightness mapped to three colours", {"low": _c("bg"), "mid": _c("accent"), "high": _c("text")}),
        "halftone": ("Halftone", "picture as dots", {"spacing": P("number", 10, 4, 40, 1), "colour": _c("text")}),
        "posterise": ("Posterise", "few colour levels", {"levels": P("int", 4, 2, 8, 1)}),
        "blur": ("Blur", "soft background", {"radius": P("number", 8, 0, 60, 1)}),
        "mosaic": ("Mosaic", "big pixels", {"size": P("number", 24, 4, 120, 2)}),
        "scanlines": ("Scan lines", "horizontal lines across the picture", {"spacing": P("number", 4, 2, 16, 1), "strength": _S}),
        "grade": ("Colour grade", "brightness, contrast, saturation, tint", {
            "brightness": P("number", 0.9, 0.2, 1.6, 0.05), "contrast": P("number", 1.1, 0.4, 2, 0.05),
            "saturation": P("number", 0.9, 0, 2, 0.05), "tint": _c("accent"), "tint_strength": P("number", 0.1, 0, 1, 0.05)}),
        "ken_burns": ("Ken Burns", "slow push and drift across the picture", {"zoom": P("number", 0.08, 0, 0.5, 0.01),
                                                                               "drift": P("number", 30, 0, 200, 2)}),
        "parallax": ("Parallax", "picture moves less than the text (2.5D)", {"depth": P("number", 0.4, 0, 1, 0.05)}),
        "dim": ("Dim", "darken for legible text", {"strength": P("number", 0.45, 0, 0.95, 0.05)}),
    },
    "graphics": {
        "rule": ("Rule", "thin line between title and subtitle, draws on", {"width": P("number", 0.5, 0.1, 1, 0.05, label="of title width"),
                                                                            "thickness": P("number", 3, 1, 20, 0.5), "colour": _c("accent")}),
        "bar": ("Bar", "heavy bar under the title, grows", {"width": P("number", 0.55, 0.1, 1.2, 0.05), "thickness": P("number", 0.09, 0.02, 0.4, 0.01, label="of title size"),
                                                           "colour": _c("accent")}),
        "frame": ("Frame", "rectangle round the safe area, draws on", {"inset": P("number", 0.06, 0, 0.2, 0.01),
                                                                       "thickness": P("number", 2, 1, 12, 0.5), "colour": _c("text"), "strength": _S}),
        "brackets": ("Brackets", "corner brackets round the text block", {"size": P("number", 36, 8, 160, 2),
                                                                          "thickness": P("number", 3, 1, 12, 0.5), "colour": _c("accent")}),
        "arrow": ("Arrow", "arrow drawing towards the title", {"from": P("choice", "left", choices=("left", "right", "top", "bottom")),
                                                               "thickness": P("number", 3, 1, 12, 0.5), "colour": _c("accent")}),
        "divider": ("Divider", "full-width hairline above and below the text", {"thickness": P("number", 1.5, 0.5, 6, 0.5), "colour": _c("text"),
                                                                                "strength": P("number", 0.7, 0, 1, 0.05)}),
        "dots": ("Dot row", "a row of dots popping in", {"count": P("int", 7, 2, 30, 1), "size": P("number", 6, 1, 30, 0.5), "colour": _c("accent")}),
        "wave": ("Wave line", "a sine line under the text, flowing", {"amplitude": P("number", 10, 1, 60, 1), "cycles": P("number", 4, 0.5, 20, 0.5),
                                                                      "thickness": P("number", 2.5, 0.5, 10, 0.5), "colour": _c("accent")}),
        "morph": ("Morphing shape", "a shape turning from circle to square behind the title", {"size": P("number", 0.5, 0.1, 1.2, 0.05, label="of height"),
                                                                                              "colour": _c("accent2"), "strength": P("number", 0.3, 0, 1, 0.05),
                                                                                              "spin": P("number", 30, -180, 180, 5)}),
        "line_draw": ("Line drawing", "a geometric outline drawing itself (circle, triangle, square, hexagon)", {
            "shape": P("choice", "circle", choices=("circle", "triangle", "square", "hexagon")),
            "size": P("number", 0.55, 0.1, 1.2, 0.05), "thickness": P("number", 2, 0.5, 10, 0.5), "colour": _c("accent")}),
        "block_wipe": ("Block wipe", "a colour block sweeps across behind the text", {"colour": _c("accent"), "direction": _DIR,
                                                                                       "strength": P("number", 1.0, 0, 1, 0.05)}),
        "rings": ("Rings", "expanding rings from the centre", {"count": P("int", 3, 1, 8, 1), "colour": _c("accent"), "strength": _S}),
        "particles": ("Particles", "drifting specks", {"count": P("int", 36, 4, 200, 2), "size": P("number", 1.6, 0.5, 8, 0.1),
                                                       "colour": _c("text"), "strength": P("number", 0.25, 0, 1, 0.05)}),
        "light_leak": ("Light sweep", "a soft light band passing across", {"colour": _c("accent"), "strength": P("number", 0.35, 0, 1, 0.05),
                                                                           "rotate": P("number", 18, -60, 60, 1)}),
        "panels": ("Panels", "colour panels wipe across the frame before the text", {"count": P("int", 2, 1, 4, 1), "direction": _DIR}),
        "brush": ("Brush stripe", "ragged paint stripe under the title", {"colour": _c("plate"), "tilt": P("number", -1.2, -10, 10, 0.2)}),
        "halftone": ("Halftone patch", "a halftone gradient patch in a corner", {"corner": P("choice", "top_right", choices=("top_left", "top_right", "bottom_left", "bottom_right")),
                                                                                 "colour": _c("accent"), "strength": _S}),
        "stripes": ("Stripe band", "diagonal stripes in a band behind the title", {"colour": _c("accent"), "strength": P("number", 0.25, 0, 1, 0.05)}),
        "orbit": ("Orbit", "dots circling the text block", {"count": P("int", 3, 1, 12, 1), "colour": _c("accent"), "speed": P("number", 0.3, -3, 3, 0.05)}),
    },
    "motion": {
        **{k: (lbl, hlp, {}) for k, lbl, hlp in (
            ("rise", "Rise", "slides up from behind an edge"), ("drop", "Drop", "falls in from above"),
            ("scale", "Scale", "grows in"), ("rotate", "Rotate in", "turns in from an angle"),
            ("blur", "Blur in", "sharpens from a blur"), ("wipe_left", "Wipe from left", "revealed by a moving edge"),
            ("wipe_right", "Wipe from right", ""), ("wipe_up", "Wipe upwards", ""), ("wipe_down", "Wipe downwards", ""),
            ("split_flap", "Split flap", "characters flip in on tiles"), ("scramble", "Scramble", "random characters settle into the text"),
            ("typewriter", "Typewriter", "typed out"), ("tracking_in", "Tracking in", "letter spacing closes"),
            ("tracking_out", "Tracking out", "letter spacing opens"), ("colour_sweep", "Colour sweep", "an accent colour passes through"),
            ("outline_fill", "Outline to fill", "outline first, then filled"), ("underline", "Underline draw", "fades in, a line draws under"),
            ("highlight", "Highlight marker", "a marker swipe behind the text"), ("counter", "Counter roll", "digits roll into place"),
            ("fade", "Fade", "plain fade"), ("slam", "Slam", "scales down hard into place"), ("glitch", "Glitch", "colour split, sliced jumps"),
            ("jitter", "Jitter", "stop-motion shake"), ("none", "None", "already there"))},
    },
    "camera": {
        "none": ("None", "", {}),
        "push_in": ("Push in", "slow zoom in", {"amount": P("number", 0.06, 0, 0.4, 0.01)}),
        "pull_out": ("Pull out", "slow zoom out", {"amount": P("number", 0.06, 0, 0.4, 0.01)}),
        "pan": ("Pan", "slow sideways drift", {"amount": P("number", 40, 0, 400, 5), "direction": _DIR}),
        "rotate": ("Rotate", "slow turn", {"amount": P("number", 3, -30, 30, 0.5)}),
        "parallax": ("Parallax", "layers drift at different speeds (2.5D)", {"amount": P("number", 40, 0, 300, 5)}),
        "shake": ("Shake", "subtle handheld shake", {"amount": P("number", 3, 0, 20, 0.5)}),
        "float": ("Float", "gentle bobbing", {"amount": P("number", 8, 0, 60, 1)}),
    },
    "enter": {
        **{k: (lbl, hlp, {"duration": P("number", 0.6, 0.05, 3, 0.05), "colour": _c("accent"), "direction": _DIR_T})
           for k, lbl, hlp in (("cut", "Cut", "no transition"), ("fade", "Fade", "from the ground colour"),
                               ("wipe", "Wipe", "a block wipes the picture on"), ("iris", "Iris", "opens from a circle"),
                               ("slide", "Slide", "content slides in"), ("scale", "Scale", "content grows in"),
                               ("glitch", "Glitch", "flickers on"), ("flash", "Light flash", "a white flash"),
                               ("colour_block", "Colour block", "a colour block covers then reveals"),
                               ("blinds", "Blinds", "horizontal slats open"))},
    },
    "finish": _effect_rows(),
    "strap": {
        k: (lbl, hlp, {"opacity": P("number", 0.92, 0.3, 1, 0.02), "pad_x": P("number", 28, 8, 80, 1),
                       "pad_y": P("number", 16, 4, 60, 1), "radius": P("number", 4, 0, 40, 1), "accent": P("bool", True)})
        for k, lbl, hlp in (("solid", "Solid plate", "one plate, accent bar"), ("split", "Split", "name plate + role plate"),
                            ("scrim", "Scrim", "soft dark band, rule"), ("outline", "Outline", "dark plate, accent outline"),
                            ("paper", "Paper card", "light card, accent top edge"), ("brush", "Brush", "paint stripe, role tape"),
                            ("tab", "Tab", "role on a tab above the name plate"), ("underline", "Underline", "no plate, accent underline, shadowed text"),
                            ("bracket", "Bracket", "accent bracket at the side, glass plate"), ("pill", "Pill", "rounded capsule"),
                            ("ghost", "Ghost", "blurred glass plate"), ("stack", "Stack", "name and role on separate offset bars"))
    },
}
_TYPE_PARAMS = {"face": P("choice", "body", choices=("heading", "body", "serif", "mono")),
                "weight": P("int", 400, 100, 900, 100), "tracking": P("number", 0, -0.1, 1, 0.01),
                "case": P("choice", "as_is", choices=("as_is", "upper", "lower", "small_caps")),
                "size": P("number", 1, 0.5, 1.8, 0.05), "colour": _c("text"), "leading": P("number", 1.0, 0.8, 1.6, 0.02)}
_TREAT = {"outline": ("Outline", {"width": P("number", 2, 0.5, 10, 0.5), "colour": _c("accent"), "hollow": P("bool", False)}),
          "plate": ("Plate", {"colour": _c("plate"), "pad": P("number", 12, 0, 60, 1), "opacity": P("number", 0.9, 0, 1, 0.05)}),
          "highlight": ("Highlight", {"colour": _c("accent"), "opacity": P("number", 0.85, 0, 1, 0.05)}),
          "shadow": ("Shadow", {"colour": _c("#000000"), "blur": P("number", 8, 0, 40, 1), "offset": P("number", 3, 0, 20, 0.5),
                                "opacity": P("number", 0.6, 0, 1, 0.05)}),
          "glow": ("Glow", {"colour": _c("accent"), "blur": P("number", 14, 1, 60, 1), "strength": P("number", 0.6, 0, 1, 0.05)}),
          "underline": ("Underline", {"colour": _c("accent"), "thickness": P("number", 3, 1, 14, 0.5)}),
          "strike": ("Strike", {"colour": _c("accent2"), "thickness": P("number", 3, 1, 14, 0.5)}),
          "box": ("Box", {"colour": _c("accent"), "thickness": P("number", 2, 0.5, 8, 0.5), "pad": P("number", 10, 0, 60, 1)}),
          "gradient": ("Gradient fill", {"colour": _c("accent"), "strength": P("number", 0.7, 0, 1, 0.05)})}
_MOTION_PARAMS = {"unit": P("choice", "line", choices=("char", "word", "line", "block")),
                  "order": P("choice", "sequential", choices=("sequential", "reverse", "random", "centre_out")),
                  "duration": P("number", 0.8, 0.1, 4, 0.05), "stagger": P("number", 0.05, 0, 1, 0.01),
                  "ease": _EASE, "delay": P("number", 0, 0, 5, 0.05), "distance": P("number", 1.0, 0, 4, 0.1, label="travel (x line size)")}
_TIMING = {"speed": P("number", 1.0, 0.3, 3, 0.05, label="motion speed"), "start": P("number", 0.25, 0, 3, 0.05),
           "gap": P("number", 0.15, 0, 2, 0.05, label="s between roles"), "hold_min": P("number", 1.5, 0.5, 10, 0.1)}
_CHECKS = {"contrast": P("bool", True, label="Readable text colours"),
           "safe_area": P("bool", True, label="Keep inside the margins"),
           "min_hold": P("bool", True, label="Readable hold"),
           "fit": P("choice", "shrink", choices=("shrink", "wrap", "clip"),
                    label="Long lines"),
           "caps": P("bool", True, label="Limit layer counts")}
_GUARD = {"contrast": P("number", 4.5, 1, 12, 0.5), "safe": P("number", 0.1, 0.03, 0.2, 0.01), "min_hold": P("number", 1.5, 0, 10, 0.1),
          "max_graphics": P("int", 4, 0, 10, 1), "max_finish": P("int", 3, 0, 8, 1)}
_LAYOUT_COMMON = {"spacing": P("number", 8, 4, 24, 1, label="rhythm unit (px at 1080p)"),
                  "align": P("choice", "auto", choices=("auto", "left", "centre", "right")),
                  "stack_words": P("bool", False, label="one word per line, big"),
                  "logo": P("choice", "above", choices=("above", "corner", "beside", "none")),
                  "logo_scale": P("number", 1, 0.3, 2, 0.05)}
_MULTI = {"image": 4, "graphics": 6, "finish": 6}
_HELP = {("motion", k): h for k, h in (
    ("wipe_right", "revealed from the right"), ("wipe_up", "revealed from the bottom up"),
    ("wipe_down", "revealed from the top down"))}
_HELP.update({("camera", "none"): "the frame stays still", ("finish", "grain"): "fine film texture",
              ("finish", "vignette"): "darker corners", ("finish", "letterbox"): "black bars top and bottom",
              ("finish", "scanlines"): "thin dark lines like an old screen", ("finish", "glitch"): "brief digital break-up",
              ("finish", "scratches"): "old film scratches", ("finish", "flicker"): "slight brightness flicker",
              ("finish", "dust"): "specks floating in the light",
              ("treatment", "outline"): "a coloured edge round the letters", ("treatment", "plate"): "a block behind the line",
              ("treatment", "highlight"): "a marker stroke behind the line", ("treatment", "shadow"): "a soft drop shadow",
              ("treatment", "glow"): "a soft glow behind the letters", ("treatment", "underline"): "a line under the text",
              ("treatment", "strike"): "a line through the text", ("treatment", "box"): "a thin frame round the line",
              ("treatment", "gradient"): "the lower half of the letters in a second colour"})
_SLOT_LABELS = {"colour": "Colour system", "layout": "Layout", "background": "Background", "image": "Picture treatment",
                "graphics": "Graphics", "motion": "Text motion", "camera": "Camera", "enter": "Transition in",
                "exit": "Transition out", "finish": "Finish", "strap": "Name strap plate"}

# ── presets (the six built-in looks, in the same vocabulary) ──────────────
_T = lambda face, weight, tracking=0.0, case="as_is", colour="text", size=1.0: {  # noqa: E731
    "face": face, "weight": weight, "tracking": tracking, "case": case, "colour": colour, "size": size}
PRESETS: Dict[str, Dict[str, Any]] = {
    "minimal": {
        "colour": {"kind": "theme"},
        "palette": {"plate": "#14171c", "plate_text": "#f4f6f8", "plate_muted": "#b9c2cc"},
        "type": {"title": _T("heading", 700, -0.01), "subtitle": _T("body", 400, 0, colour="muted"),
                 "kicker": _T("body", 600, 0.34, "upper", "accent", 1), "item": _T("body", 500, 0.02),
                 "number": _T("heading", 800, -0.02, colour="accent")},
        "layout": {"kind": "centred", "y": "47%"},
        "background": {"kind": "gradient", "from": "bg", "to": "bg2"},
        "graphics": [{"kind": "rule"}],
        "motion": {"title": {"effect": "rise", "unit": "line", "duration": 0.9},
                   "default": {"effect": "rise", "unit": "line", "duration": 0.9}},
        "exit": {"kind": "fade", "duration": 0.6}, "finish": [], "strap": {"kind": "solid"},
    },
    "kinetic": {
        "colour": {"kind": "theme"},
        "palette": {"plate": "accent", "plate_text": "#0d0f12", "plate_muted": "#f4f6f8"},
        "type": {"title": _T("heading", 800, -0.02, "upper"), "subtitle": _T("body", 600, 0.02, colour="muted"),
                 "kicker": _T("body", 700, 0.3, "upper", "accent"), "item": _T("body", 600, 0.02),
                 "number": _T("heading", 800, -0.03, "upper", "accent")},
        "layout": {"kind": "asymmetric", "column": 1, "y": "50%", "stack_words": True, "logo": "corner", "logo_scale": 0.6},
        "background": {"kind": "solid", "colour": "bg"},
        "graphics": [{"kind": "panels", "count": 2}, {"kind": "bar"}],
        "motion": {"title": {"effect": "slam", "unit": "word", "duration": 0.32, "stagger": 0.09},
                   "default": {"effect": "rise", "unit": "word", "duration": 0.6, "stagger": 0.06}},
        "timing": {"start": 0.75}, "exit": {"kind": "slide", "duration": 0.5}, "strap": {"kind": "split"},
    },
    "cinematic": {
        "palette": {"bg": "#060606", "bg2": "#1a140c", "text": "#f4efe4", "muted": "#b3a993", "accent": "#d8a65a",
                    "accent2": "#7a5a2e", "plate": "#000000", "plate_text": "#f4efe4", "plate_muted": "#d8a65a"},
        "colour": {"kind": "custom"},
        "type": {"title": _T("heading", 600, 0.32, "upper"), "subtitle": _T("body", 400, 0.42, "upper", "muted"),
                 "kicker": _T("body", 600, 0.34, "upper", "accent"), "item": _T("body", 500, 0.04),
                 "number": _T("heading", 600, 0.1, "upper", "accent")},
        "layout": {"kind": "centred", "y": "47%", "spacing": 9},
        "background": {"kind": "radial", "inner": "bg2", "outer": "bg"},
        "graphics": [{"kind": "light_leak"}, {"kind": "rule", "thickness": 1.5, "width": 0.4}, {"kind": "particles"}],
        "motion": {"title": {"effect": "tracking_in", "unit": "line", "duration": 2.0},
                   "default": {"effect": "blur", "unit": "line", "duration": 1.4}},
        "camera": {"kind": "push_in", "amount": 0.03},
        "timing": {"gap": 0.45}, "exit": {"kind": "fade", "duration": 1.0},
        "finish": [{"kind": "vignette", "strength": 0.75}, {"kind": "grain", "strength": 0.1}, {"kind": "letterbox"}],
        "strap": {"kind": "scrim", "opacity": 0.86},
    },
    "glitch": {
        "palette": {"bg": "#05060a", "bg2": "#0d1220", "text": "#f2f6f8", "muted": "#9aa6b8", "accent": "#00e5ff",
                    "accent2": "#ff2a6d", "plate": "#070a12", "plate_text": "#f2f6f8", "plate_muted": "#7fe9ff"},
        "colour": {"kind": "custom"},
        "type": {"title": _T("heading", 800, 0.04, "upper"), "subtitle": _T("mono", 400, 0.12, "upper", "muted"),
                 "kicker": _T("body", 600, 0.34, "upper", "accent"), "item": _T("mono", 400, 0.04),
                 "number": _T("heading", 800, 0, "upper", "accent")},
        "layout": {"kind": "centred"},
        "background": {"kind": "grid", "spacing": 64, "strength": 0.05},
        "graphics": [{"kind": "rule", "width": 1.0, "thickness": 3}],
        "motion": {"title": {"effect": "glitch", "unit": "line", "duration": 0.7},
                   "default": {"effect": "typewriter", "unit": "char", "duration": 0.8}},
        "exit": {"kind": "glitch", "duration": 0.4},
        "finish": [{"kind": "scanlines", "strength": 0.25}, {"kind": "grain", "strength": 0.14, "fps": 24},
                   {"kind": "glitch", "strength": 0.35}],
        "strap": {"kind": "outline"},
    },
    "editorial": {
        "palette": {"bg": "#f2eee6", "bg2": "#e7e0d3", "text": "#16130f", "muted": "#5a5045", "accent": "#b3261e",
                    "accent2": "#16130f", "plate": "#f2eee6", "plate_text": "#16130f", "plate_muted": "#b3261e"},
        "colour": {"kind": "custom"},
        "type": {"title": _T("heading", 800, -0.03, size=1.08), "subtitle": _T("serif", 400, 0, colour="muted", size=1.05),
                 "kicker": _T("body", 700, 0.24, "upper", "accent"), "item": _T("body", 500, 0),
                 "number": _T("serif", 700, -0.02, colour="accent")},
        "layout": {"kind": "asymmetric", "column": 1, "y": "50%", "logo": "corner", "logo_scale": 0.55},
        "background": {"kind": "paper", "colour": "bg", "shade": "bg2"},
        "graphics": [{"kind": "divider"}, {"kind": "bar", "width": 0.18, "thickness": 0.05}],
        "motion": {"title": {"effect": "rise", "unit": "line", "duration": 0.9, "stagger": 0.12},
                   "default": {"effect": "fade", "unit": "line", "duration": 0.8}},
        "exit": {"kind": "fade", "duration": 0.6}, "finish": [], "strap": {"kind": "paper"},
    },
    "grunge": {
        "palette": {"bg": "#0b0a09", "bg2": "#1b1714", "text": "#ebe5d8", "muted": "#b8b0a2", "accent": "#a8121e",
                    "accent2": "#ebe5d8", "plate": "#a8121e", "plate_text": "#f3eee4", "plate_muted": "#f3eee4"},
        "colour": {"kind": "custom"},
        "type": {"title": _T("heading", 800, 0.02, "upper"), "subtitle": _T("mono", 400, 0.1, colour="muted"),
                 "kicker": _T("body", 600, 0.34, "upper"), "item": _T("mono", 400, 0.02),
                 "number": _T("heading", 800, -0.02, "upper", "accent")},
        "layout": {"kind": "asymmetric", "column": 1, "y": "50%"},
        "background": {"kind": "radial", "inner": "bg2", "outer": "bg", "cx": "40%", "cy": "50%"},
        "graphics": [{"kind": "brush"}],
        "motion": {"title": {"effect": "jitter", "unit": "line", "duration": 0.5},
                   "default": {"effect": "jitter", "unit": "line", "duration": 0.5}},
        "exit": {"kind": "glitch", "duration": 0.4},
        "finish": [{"kind": "vignette", "strength": 0.85}, {"kind": "scratches"}, {"kind": "grain", "strength": 0.3, "size": 1.8, "fps": 8}],
        "strap": {"kind": "brush"},
    },
}
_FIELD_KINDS = ("grid", "dots", "stripes", "rings", "waves", "flow", "voronoi", "halftone", "noise")
ALIASES = {"clean": "minimal", "simple": "minimal", "kinetic_type": "kinetic", "bold": "kinetic", "cinema": "cinematic",
           "film": "cinematic", "movie": "cinematic", "trailer": "cinematic", "digital": "glitch", "cyber": "glitch",
           "magazine": "editorial", "print": "editorial", "newspaper": "editorial", "dark": "grunge", "gritty": "grunge",
           "rough": "grunge"}
_DEFAULTS: Dict[str, Any] = {
    "colour": {"kind": "theme"}, "palette": {}, "layout": {"kind": "centred"},
    "background": {"kind": "gradient"}, "image": [{"kind": "dim"}, {"kind": "ken_burns"}], "graphics": [],
    "motion": {"default": {"effect": "rise"}}, "camera": {"kind": "none"}, "enter": {"kind": "cut"},
    "exit": {"kind": "fade"}, "finish": [], "strap": {"kind": "solid"}, "timing": {}, "guard": {}, "treatment": {},
    "checks": {},
    "type": {}, "seed": 0,
}
SLOTS = ("checks", "colour", "palette", "type", "treatment", "layout", "background", "image", "graphics", "motion", "camera",
         "enter", "exit", "finish", "strap", "timing", "guard", "seed", "base", "label")


# Plain wording for editors (British spelling; keys stay as they are). (slot, part, key) wins over (slot, key)
# over key.
_WORDS: Dict[Any, Tuple[str, str]] = {
    "colour": ("Colour", ""), "strength": ("Strength", "0 = off, 1 = full"), "hue": ("Hue", "position on the colour wheel"),
    "hue2": ("Second hue", ""), "saturation": ("Colour intensity", "0 = grey, 1 = vivid"),
    "mode": ("Ground", "dark or light background"), "spread": ("Spread", ""), "warmth": ("Warmth", "cool greys to warm greys"),
    "y": ("Height on screen", 'pixels from the top, a percent of the height ("47%"), or top / middle / bottom'), "column": ("Start column", "of 12 columns across the screen"),
    "side": ("Side", ""), "ratio": ("Panel width", "share of the screen"), "panel": ("Panel colour", ""),
    "corner": ("Corner", ""), "opacity": ("Opacity", "0 = invisible, 1 = solid"), "edge": ("Edge", ""),
    "rotate": ("Turn", "degrees, + = clockwise"), "radius": ("Circle size", "share of the screen height"),
    "spin": ("Turning speed", "degrees per second; 0 = still"), "speed": ("Speed", ""), "band": ("Band colour", ""),
    "offset": ("Step between cards", ""), "card": ("Card colour", ""), "cols": ("Columns", ""), "rows": ("Rows", ""),
    "gap": ("Gap", ""), "fill": ("Filled cells", "share of cells with colour"), "from": ("From colour", ""),
    "to": ("To colour", ""), "inner": ("Centre colour", ""), "outer": ("Edge colour", ""), "cx": ("Centre across", 'pixels from the left, a percent of the width ("50%"), or left / centre / right'),
    "cy": ("Centre down", 'pixels from the top, a percent of the height ("45%"), or top / middle / bottom'), "drift": ("Drift", "how far it moves"), "scale": ("Pattern size", ""),
    "fps": ("Changes per second", "0 = still"), "spacing": ("Spacing", ""), "perspective": ("Floor perspective", "lie flat towards the horizon"),
    "size": ("Size", ""), "width": ("Width", ""), "count": ("How many", ""), "amplitude": ("Wave height", ""),
    "length": ("Line length", ""), "cells": ("Number of cells", ""), "direction": ("Direction", ""),
    "shade": ("Shade colour", ""), "dark": ("Dark colour", ""), "light": ("Light colour", ""), "low": ("Shadows", ""),
    "mid": ("Mid-tones", ""), "high": ("Highlights", ""), "levels": ("Colour levels", "fewer = flatter"),
    "brightness": ("Brightness", "1 = unchanged"), "contrast": ("Contrast", "1 = unchanged"), "tint": ("Tint colour", ""),
    "tint_strength": ("Tint strength", ""), "zoom": ("Zoom", "how far it pushes in over the clip"), "depth": ("Depth", "how much slower the picture moves"),
    "thickness": ("Line thickness", ""), "inset": ("Distance from the edge", ""), "cycles": ("Waves across", ""),
    "shape": ("Shape", ""), "tilt": ("Tilt", "degrees"), "amount": ("Amount", ""), "duration": ("Length", "seconds"),
    "height": ("Bar height", "share of the screen"), "pad_x": ("Side padding", ""), "pad_y": ("Top and bottom padding", ""),
    "accent": ("Accent detail", "the coloured bar, edge or rule"), "blur": ("Softness", ""), "pad": ("Padding", ""),
    "hollow": ("Outline only", "no fill"), "face": ("Typeface", "heading, body, serif or monospaced"), "weight": ("Weight", "100 thin to 900 black"),
    "tracking": ("Letter spacing", ""), "case": ("Capitals", ""), "leading": ("Line spacing", ""),
    "unit": ("Moves by", "character, word, line or the whole block"), "order": ("Order", ""),
    "stagger": ("Delay between pieces", "seconds"), "ease": ("Easing", "how the movement starts and stops"),
    "delay": ("Start delay", "seconds"), "distance": ("Travel", "how far it moves in"),
    "align": ("Alignment", ""), "stack_words": ("One word per line", "big stacked title"), "logo": ("Logo position", ""),
    "logo_scale": ("Logo size", ""), "start": ("First text appears at", "seconds"), "hold_min": ("Shortest hold", "seconds the finished card stays"),
    "safe": ("Margin", "share of the screen kept clear at the edges"), "min_hold": ("Shortest readable hold", "seconds"),
    "max_graphics": ("Most graphic layers", ""), "max_finish": ("Most finishing layers", ""),
    "safe_area": ("Keep inside the margins", ""), "fit": ("Long lines", ""), "caps": ("Limit layer counts", ""),
    ("checks", "contrast"): ("Readable text colours", "lighten or darken text until it reads on its ground"),
    ("checks", "min_hold"): ("Readable hold", "keep the finished card on screen long enough to read"),
    ("guard", "contrast"): ("Text contrast", "how strongly text must stand out (4.5 is the web standard)"),
    ("timing", "speed"): ("Motion speed", "1 = normal, 2 = twice as fast"), ("timing", "gap"): ("Pause between lines", "seconds"),
    ("layout", "spacing"): ("Spacing rhythm", "the base gap between lines"), ("ticker", "speed"): ("Scroll speed", ""),
    ("ticker", "y"): ("Band height on screen", 'pixels from the top, a percent of the height ("62%"), or top / middle / bottom'), ("orbit", "speed"): ("Orbit speed", ""),
    ("waves", "speed"): ("Flow speed", ""), ("grid", "spacing"): ("Grid spacing", ""), ("dots", "spacing"): ("Dot spacing", ""),
    ("rule", "width"): ("Length", "share of the title width"), ("bar", "width"): ("Length", "share of the title width"),
    ("bar", "thickness"): ("Thickness", "share of the title size"), ("morph", "size"): ("Size", "share of the screen height"),
    ("line_draw", "size"): ("Size", "share of the screen height"), ("glow", "strength"): ("Glow strength", ""),
    ("treatment", "colour"): ("Colour", ""), ("letterbox", "height"): ("Bar height", "share of the screen"),
    ("grain", "size"): ("Grain size", ""), ("halftone", "spacing"): ("Dot spacing", ""), ("stripes", "width"): ("Stripe width", ""),
    ("rings", "spacing"): ("Ring spacing", ""), ("mosaic", "size"): ("Tile size", ""), ("blur", "radius"): ("Softness", ""),
    ("arrow", "from"): ("Comes from", ""), ("radial", "spread"): ("Spread", "how far the centre colour reaches"),
}
_CHOICE_WORDS = {"as_is": "As typed", "upper": "Capitals", "lower": "Lower case", "small_caps": "Small capitals",
                 "centre_out": "From the centre", "sequential": "In order", "reverse": "Reverse", "random": "Random",
                 "char": "Character", "word": "Word", "line": "Line", "block": "Whole block", "in_out": "Smooth",
                 "in": "Speeding up", "out": "Slowing down", "expo": "Fast then soft", "back": "Overshoot",
                 "bounce": "Bounce", "linear": "Even", "step": "Jump", "bottom_left": "Bottom left",
                 "bottom_right": "Bottom right", "top_left": "Top left", "top_right": "Top right", "mono": "Monospaced",
                 "heading": "Heading", "body": "Body", "serif": "Serif", "shrink": "Wrap, shrink, then shorten",
                 "wrap": "Wrap, then shorten", "clip": "As given (may run off)", "auto": "Automatic", "centre": "Centre"}


def _choice_label(v: str) -> str:
    return _CHOICE_WORDS.get(v, v.replace("_", " ").capitalize())


def _params_json(params: Dict[str, Any], slot: str = "", part: str = "") -> Dict[str, Any]:
    out = {}
    for k, v in params.items():
        label, hint = (_WORDS.get((slot, part, k)) or _WORDS.get((part, k)) or _WORDS.get((slot, k)) or _WORDS.get(k)
                       or (k.replace("_", " ").capitalize(), ""))
        d = {kk: vv for kk, vv in v.items() if kk != "label"}
        d["label"], d["hint"] = label, hint
        if str(v.get("label") or "")[:1].islower():
            d["note"] = v["label"]
        if v.get("choices"):
            d["choice_labels"] = {c: _choice_label(c) for c in v["choices"]}
        out[k] = d
    return out


def part_catalogue() -> Dict[str, Any]:
    """Every slot, kind and param as JSON (editors, describe, validation share it)."""
    slots: Dict[str, Any] = {}
    for slot, parts in _PARTS.items():
        extra = {}
        if slot == "layout":
            extra = _LAYOUT_COMMON
        if slot == "motion":
            extra = _MOTION_PARAMS
        slots[slot] = {"label": _SLOT_LABELS.get(slot, slot), "multi": slot in _MULTI,
                       "max": _MULTI.get(slot), "roles": list(ROLES) + ["logo", "default"] if slot == "motion" else None,
                       "common": _params_json(extra, slot),
                       "parts": {k: {"label": lbl, "help": hlp or _HELP.get((slot, k), ""),
                                     "params": _params_json(params, slot, k)}
                                 for k, (lbl, hlp, params) in parts.items()}}
    slots["exit"] = dict(slots["enter"], label=_SLOT_LABELS["exit"])
    slots["type"] = {"label": "Type", "multi": False, "roles": list(ROLES), "common": _params_json(_TYPE_PARAMS, "type"),
                     "parts": {}, "help": "typeface, weight, capitals and spacing for each kind of line"}
    slots["treatment"] = {"label": "Text treatment", "multi": True, "max": 3, "roles": list(ROLES), "common": {},
                          "help": "extras around a line of text",
                          "parts": {k: {"label": lbl, "help": _HELP.get(("treatment", k), ""), "params": _params_json(p, "treatment", k)}
                                    for k, (lbl, p) in _TREAT.items()}}
    slots["timing"] = {"label": "Timing", "multi": False, "roles": None, "common": _params_json(_TIMING, "timing"), "parts": {},
                       "help": "overall pace of the motion"}
    slots["checks"] = {"label": "Readability", "group": "readability", "multi": False, "roles": None,
                       "common": _params_json(_CHECKS, "checks"), "parts": {},
                       "help": "Checks that keep text readable. All on by default; switch one off to use your values exactly."}
    slots["guard"] = {"label": "Readability levels", "group": "readability", "multi": False, "roles": None,
                      "common": _params_json(_GUARD, "guard"), "parts": {},
                      "help": "The levels the readability checks work to."}
    return {"slots": slots, "palette_keys": list(PALETTE_KEYS), "presets": copy.deepcopy(PRESETS),
            "taste": {"max_graphics": 3, "max_finish": 2, "contrast": 4.5, "min_hold": 1.5}}


# ── validation ────────────────────────────────────────────────────────────

_POS_WORDS = {"x": ("width", "left / centre / right"), "y": ("height", "top / middle / bottom")}


def _check_pos(errs: List[str], path: str, spec: Dict[str, Any], val: Any, axis: str = "y") -> Any:
    """A place on screen: px, "NNpx", "NN%" of the width (x) / height (y) or a position word, kept as given
    (``y_share`` / ``x_share`` resolve it against the card); a bare 0-1 number is refused naming "NN%"."""
    from src.gallery.visuals import units as U
    lo, hi = spec.get("min"), spec.get("max")
    side, words = _POS_WORDS[axis]
    if isinstance(val, (int, float)) and not isinstance(val, bool) and 0 < val <= 1:
        errs.append(f'{path}: {val:g} is a share; a number is px: write "{val * 100:g}%" (or px, or {words})')
        return spec["default"]
    if isinstance(val, str) and (U.percent(val) is not None or U._snake(val) in (U.WORDS_Y if axis == "y"
                                                                                  else U.WORDS_X)):
        sh = U.share(val, axis, (1.0, 1.0))
        if lo is not None and not lo <= sh <= hi:
            errs.append(f"{path}: {val!r} is {sh * 100:g}% of the {side}; from {lo * 100:g}% to {hi * 100:g}%")
            return spec["default"]
        return val
    try:
        U.position(val, axis, (1920.0, 1080.0), where=path)
    except U.UnitError:
        errs.append(f'{path}: px, "NN%" of the {side} ({lo * 100:g}% to {hi * 100:g}%) or a position word '
                    f"({words}), got {val!r}")
        return spec["default"]
    return val


def _check_pos_y(errs: List[str], path: str, spec: Dict[str, Any], val: Any) -> Any:
    return _check_pos(errs, path, spec, val, "y")


def y_share(raw: Any, H: float, spec_default: str, lo: float, hi: float) -> float:
    """A checked place (``_check_pos``) as a share of ``H``, held to [lo, hi]."""
    return pos_share(raw, "y", H, spec_default, lo, hi)


def pos_share(raw: Any, axis: str, side: float, spec_default: str, lo: float, hi: float) -> float:
    """A checked place (``_check_pos``) on ``axis`` as a share of ``side`` (the card's width / height), held to
    [lo, hi]."""
    from src.gallery.visuals import units as U
    frame = (float(side), 1.0) if axis == "x" else (1.0, float(side))
    try:
        sh = U.share(spec_default if raw in (None, "") else raw, axis, frame)
    except U.UnitError:
        sh = U.share(spec_default, axis, frame)
    return max(lo, min(hi, sh))


def _check_param(errs: List[str], path: str, spec: Dict[str, Any], val: Any) -> Any:
    t = spec["type"]
    if t in ("pos_x", "pos_y"):
        return _check_pos(errs, path, spec, val, t[-1])
    if t in ("number", "int"):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            try:
                val = float(str(val).strip())
            except (TypeError, ValueError):
                errs.append(f"{path}: expected a number ({spec.get('min')} to {spec.get('max')}), got {val!r}")
                return spec["default"]
        lo, hi = spec.get("min"), spec.get("max")
        if lo is not None and val < lo or hi is not None and val > hi:
            lab = str(spec.get("label") or "")
            errs.append(f"{path}: {val:g} is out of range ({lo:g} to {hi:g}"
                        + (", a whole number" if t == "int" else "") + (f": {lab}" if lab[:1].islower() else "") + ")")
            val = min(hi, max(lo, val)) if lo is not None and hi is not None else spec["default"]
        return int(round(val)) if t == "int" else float(val)
    if t == "bool":
        return val if isinstance(val, bool) else _snake(val) in ("true", "yes", "1", "on")
    if t == "choice":
        v = _snake(val)
        if v not in spec["choices"]:
            errs.append(f"{path}: {val!r} is not one of {', '.join(spec['choices'])}" + _close(v, spec["choices"]))
            return spec["default"]
        return v
    if t == "colour":
        from src.gallery.visuals.scene import _V as SV
        chk = SV()
        s = str(val or "").strip()
        if s in PALETTE_KEYS or s == "auto" and spec.get("default") == "auto":
            return s
        out = chk.colour(path, s, allow_none=False)
        if out is None:
            errs.append(f"{path}: a palette key ({', '.join(PALETTE_KEYS)}), theme token or #rrggbb, got {val!r}")
            return spec["default"]
        return out
    return str(val)[:200]


def _part(errs: List[str], path: str, slot: str, raw: Any, table: Dict[str, Tuple]) -> Optional[Dict[str, Any]]:
    if isinstance(raw, str):
        raw = {"kind": raw}
    if not isinstance(raw, dict):
        errs.append(f"{path}: expected {{\"kind\": ...}} (one of {', '.join(table)})")
        return None
    kind = _snake(raw.get("kind") or raw.get("type") or "")
    if kind not in table:
        errs.append(f"{path}.kind: {kind or '(missing)'!r}: one of {', '.join(table)}" + _close(kind, table))
        return None
    params = table[kind][-1]
    if slot == "layout":
        params = {**_LAYOUT_COMMON, **params}
    out: Dict[str, Any] = {"kind": kind}
    for k, val in raw.items():
        kk = _snake(k)
        if kk in ("kind", "type"):
            continue
        if kk not in params:
            errs.append(f"{path}.{k}: {kind} has no {k!r}; it takes {', '.join(params) or 'no params'}"
                        + _close(kk, params))
            continue
        out[kk] = _check_param(errs, f"{path}.{kk}", params[kk], val)
    for k, spec in params.items():
        out.setdefault(k, spec["default"])
    return out


def _motion(errs: List[str], path: str, raw: Any) -> Optional[Dict[str, Any]]:
    if isinstance(raw, str):
        raw = {"effect": raw}
    if not isinstance(raw, dict):
        errs.append(f"{path}: expected {{\"effect\": ..., \"unit\": ..., ...}}")
        return None
    eff = _snake(raw.get("effect") or raw.get("kind") or "rise")
    if eff not in _PARTS["motion"]:
        errs.append(f"{path}.effect: {eff!r}: one of {', '.join(_PARTS['motion'])}" + _close(eff, _PARTS["motion"]))
        eff = "rise"
    out: Dict[str, Any] = {"effect": eff}
    for k, val in raw.items():
        kk = _snake(k)
        if kk in ("effect", "kind"):
            continue
        if kk not in _MOTION_PARAMS:
            errs.append(f"{path}.{k}: motion takes effect, {', '.join(_MOTION_PARAMS)}" + _close(kk, _MOTION_PARAMS))
            continue
        out[kk] = _check_param(errs, f"{path}.{kk}", _MOTION_PARAMS[kk], val)
    for k, spec in _MOTION_PARAMS.items():
        out.setdefault(k, spec["default"])
    return out


def _flat(errs: List[str], path: str, raw: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not isinstance(raw, dict):
        if raw not in (None, ""):
            errs.append(f"{path}: expected an object with {', '.join(params)}")
        raw = {}
    for k, val in raw.items():
        kk = _snake(k)
        if kk not in params:
            errs.append(f"{path}.{k}: takes {', '.join(params)}" + _close(kk, params))
            continue
        out[kk] = _check_param(errs, f"{path}.{kk}", params[kk], val)
    return out


def _merge(base: Dict[str, Any], over: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, val in (over or {}).items():
        if isinstance(val, dict) and isinstance(out.get(k), dict) and k not in ("layout", "background", "camera",
                                                                                "enter", "exit", "strap", "colour"):
            out[k] = _merge(out[k], val)
        elif isinstance(val, dict) and isinstance(out.get(k), dict) and _snake(val.get("kind")) in ("", _snake(out[k].get("kind"))):
            out[k] = _merge(out[k], val)
        else:
            out[k] = copy.deepcopy(val)
    return out


def resolve_look(spec: Any, errors: Optional[List[str]] = None,
                 notes: Optional[List[str]] = None) -> Tuple[str, Dict[str, Any]]:
    """(preset name or "custom", clean look). ``spec`` = preset name / alias, or a composition (``base`` + slots).
    Errors are path-named (look.graphics[1].kind: ...) and appended to ``errors``; bad values fall back."""
    errs = errors if errors is not None else []
    comp: Dict[str, Any] = {}
    if isinstance(spec, dict):
        comp = {_snake(k): v for k, v in spec.items()}
        base = comp.pop("base", None)
    else:
        base = spec or "minimal"
    name = "custom"
    raw: Dict[str, Any] = copy.deepcopy(_DEFAULTS)
    if base not in (None, "", "none", "blank"):
        b = _snake(base)
        b = ALIASES.get(b, b)
        if b not in PRESETS:
            errs.append(f"look.base: {base!r}: one of {', '.join(PRESETS)}" + _close(b, PRESETS))
            b = "minimal"
        raw = _merge(raw, PRESETS[b])
        name = b if not comp else "custom"
    bad = [k for k in comp if k not in SLOTS]
    for k in bad:
        errs.append(f"look.{k}: unknown slot; slots: {', '.join(s for s in SLOTS if s not in ('base', 'label'))}"
                    + _close(k, SLOTS))
    if "colour" in comp and "palette" not in comp:
        raw["palette"] = {}
    raw = _merge(raw, {k: v for k, v in comp.items() if k not in bad})
    look: Dict[str, Any] = {"name": name, "seed": int(raw.get("seed") or 0) if str(raw.get("seed") or "0").lstrip("-").isdigit() else 0}
    look["colour"] = _part(errs, "look.colour", "colour", raw.get("colour"), _PARTS["colour"]) or {"kind": "theme"}
    pal = raw.get("palette") or {}
    look["palette"] = {}
    for k, val in (pal.items() if isinstance(pal, dict) else []):
        kk = _snake(k)
        if kk not in PALETTE_KEYS:
            errs.append(f"look.palette.{k}: keys are {', '.join(PALETTE_KEYS)}" + _close(kk, PALETTE_KEYS))
            continue
        look["palette"][kk] = _check_param(errs, f"look.palette.{kk}", _c(), val)
    look["type"] = {}
    for role in ROLES:
        r = (raw.get("type") or {}).get(role, {})
        look["type"][role] = {**{k: s["default"] for k, s in _TYPE_PARAMS.items()},
                              **_ROLE_TYPE_DEFAULTS.get(role, {}), **_flat(errs, f"look.type.{role}", r, _TYPE_PARAMS)}
    for role in (raw.get("type") or {}):
        if role not in ROLES:
            errs.append(f"look.type.{role}: roles are {', '.join(ROLES)}")
    look["treatment"] = {}
    for role, parts in (raw.get("treatment") or {}).items():
        if role not in ROLES:
            errs.append(f"look.treatment.{role}: roles are {', '.join(ROLES)}")
            continue
        parts = parts if isinstance(parts, list) else [parts]
        tbl = {k: (lbl, p) for k, (lbl, p) in _TREAT.items()}
        look["treatment"][role] = [p for i, x in enumerate(parts[:3])
                                   if (p := _part(errs, f"look.treatment.{role}[{i}]", "treatment", x, tbl))]
    for slot in ("layout", "background", "camera", "strap"):
        look[slot] = _part(errs, f"look.{slot}", slot, raw.get(slot), _PARTS[slot]) or \
            _part([], "", slot, _DEFAULTS.get(slot) or {"kind": next(iter(_PARTS[slot]))}, _PARTS[slot])
    for slot in ("enter", "exit"):
        look[slot] = _part(errs, f"look.{slot}", slot, raw.get(slot) or {"kind": "cut"}, _PARTS["enter"]) or \
            _part([], "", slot, {"kind": "fade"}, _PARTS["enter"])
    guard = {**{k: s["default"] for k, s in _GUARD.items()}, **_flat(errs, "look.guard", raw.get("guard"), _GUARD)}
    look["guard"] = guard
    look["checks"] = checks_of(raw.get("checks"), errs, "look.checks")
    for slot in ("image", "graphics", "finish"):
        items = raw.get(slot) or []
        items = items if isinstance(items, list) else [items]
        cap = {"graphics": guard["max_graphics"], "finish": guard["max_finish"]}.get(slot, _MULTI[slot]) \
            if look["checks"]["caps"] else _MULTI.get(slot, 6) * 2
        if len(items) > cap and notes is not None:
            notes.append(f"{len(items)} {slot} layers given; the first {cap} are used (readability levels allow "
                         f"{cap}; switch the layer limit off to use them all).")
        look[slot] = [p for i, x in enumerate(items[:cap]) if (p := _part(errs, f"look.{slot}[{i}]", slot, x, _PARTS[slot]))]
    look["motion"] = {}
    mot = raw.get("motion") or {}
    if not isinstance(mot, dict):
        errs.append("look.motion: expected {role: {effect, unit, order, duration, stagger, ease, delay}}")
        mot = {}
    for role, m in mot.items():
        if role not in ROLES + ("logo", "default"):
            errs.append(f"look.motion.{role}: roles are {', '.join(ROLES + ('logo', 'default'))}")
            continue
        out = _motion(errs, f"look.motion.{role}", m)
        if out:
            look["motion"][role] = out
    look["motion"].setdefault("default", _motion([], "", {"effect": "rise"}))
    look["timing"] = {**{k: s["default"] for k, s in _TIMING.items()}, **_flat(errs, "look.timing", raw.get("timing"), _TIMING)}
    return name, look


def checks_of(raw: Any, errs: Optional[List[str]] = None, path: str = "checks",
              base: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Design checks: "off" / false = all off, "on" / true = all on, or a dict of single switches (over ``base``)."""
    errs = errs if errs is not None else []
    out = dict(base) if base else {k: s["default"] for k, s in _CHECKS.items()}
    if raw in (None, "", {}):
        return out
    if isinstance(raw, bool) or str(raw).strip().lower() in ("off", "on", "none", "all", "false", "true"):
        on = raw is True or str(raw).strip().lower() in ("on", "all", "true")
        return {k: (("shrink" if on else "clip") if k == "fit" else on) for k in _CHECKS}
    out.update(_flat(errs, path, raw, _CHECKS))
    return out


def checks_off(checks: Dict[str, Any]) -> List[str]:
    """Names of the checks switched off (for the result note)."""
    return [k for k, s in _CHECKS.items() if checks.get(k) != s["default"]]


_ROLE_TYPE_DEFAULTS = {"title": {"face": "heading", "weight": 800}, "subtitle": {"colour": "muted"},
                       "kicker": {"case": "upper", "tracking": 0.3, "weight": 600, "colour": "accent"},
                       "number": {"face": "heading", "weight": 800, "colour": "accent"}}


# ── colour systems ────────────────────────────────────────────────────────

def _hex(h: float, l: float, s: float) -> str:
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def palette_for(colour: Dict[str, Any], seed: int = 0) -> Dict[str, str]:
    """Palette keys from a colour system (theme / custom -> theme tokens; the rest computed from hues)."""
    kind = colour.get("kind", "theme")
    if kind in ("theme", "custom"):
        return {"bg": "bg", "bg2": "surface", "text": "text", "muted": "text2", "accent": "accent",
                "accent2": "accent2", "plate": "#14171c", "plate_text": "#f4f6f8", "plate_muted": "#b9c2cc"}
    rnd = random.Random(seed)
    h = float(colour.get("hue", 0)) + (rnd.uniform(-12, 12) if seed else 0)
    s = float(colour.get("saturation", 0.6))
    dark = colour.get("mode", "dark") == "dark"
    if kind == "monochrome":
        h2, h3 = h, h
    elif kind == "duotone":
        h2 = float(colour.get("hue2", h + 180))
        h3 = h2
    elif kind == "complementary":
        h2, h3 = h + 180, h + 150
    elif kind == "analogous":
        sp = float(colour.get("spread", 30))
        h2, h3 = h + sp, h - sp
    elif kind == "triad":
        h2, h3 = h + 120, h + 240
    else:
        warm = float(colour.get("warmth", 0))
        return {"bg": _hex(30 if warm > 0 else 220, 0.07 if dark else 0.95, abs(warm) * 0.25),
                "bg2": _hex(30 if warm > 0 else 220, 0.12 if dark else 0.89, abs(warm) * 0.25),
                "text": "#f2f2f0" if dark else "#141414", "muted": "#a3a3a0" if dark else "#5a5a58",
                "accent": _hex(h, 0.55, 0.8), "accent2": _hex(h + 30, 0.5, 0.6), "plate": "#141414" if dark else "#f7f7f5",
                "plate_text": "#f2f2f0" if dark else "#141414", "plate_muted": _hex(h, 0.65 if dark else 0.4, 0.7)}
    if dark:
        return {"bg": _hex(h, 0.07, s * 0.5), "bg2": _hex(h, 0.14, s * 0.55), "text": _hex(h, 0.95, s * 0.2),
                "muted": _hex(h, 0.72, s * 0.25), "accent": _hex(h2, 0.6, s), "accent2": _hex(h3, 0.55, s * 0.9),
                "plate": _hex(h, 0.1, s * 0.4), "plate_text": _hex(h, 0.96, s * 0.15), "plate_muted": _hex(h2, 0.7, s)}
    return {"bg": _hex(h, 0.95, s * 0.35), "bg2": _hex(h, 0.88, s * 0.4), "text": _hex(h, 0.1, s * 0.4),
            "muted": _hex(h, 0.35, s * 0.3), "accent": _hex(h2, 0.45, s), "accent2": _hex(h3, 0.4, s * 0.9),
            "plate": _hex(h, 0.97, s * 0.2), "plate_text": _hex(h, 0.1, s * 0.4), "plate_muted": _hex(h2, 0.4, s)}


# ── random mixes ──────────────────────────────────────────────────────────

def random_look(seed: int, base: Optional[str] = None) -> Dict[str, Any]:
    """A tasteful random composition: one colour system, one layout, one background, 0-3 graphics (at most one
    busy), 0-2 finish layers, matched motion. Deterministic per seed."""
    rnd = random.Random(int(seed))
    faces = ["heading", "body", "serif", "mono"]
    kind_c = rnd.choice(["monochrome", "duotone", "complementary", "analogous", "triad", "neutral"])
    colour = {"kind": kind_c, "hue": rnd.randrange(0, 360), "mode": rnd.choice(["dark", "dark", "light"]),
              "saturation": round(rnd.uniform(0.35, 0.85), 2)}
    if kind_c == "duotone":
        colour["hue2"] = (colour["hue"] + rnd.choice([40, 150, 180, 210])) % 360
    if kind_c == "neutral":
        colour = {"kind": "neutral", "hue": colour["hue"], "mode": colour["mode"], "warmth": round(rnd.uniform(-1, 1), 1)}
    layout = rnd.choice(list(_PARTS["layout"]))
    title_face = rnd.choice(["heading", "heading", "serif", "body"])
    upper = rnd.random() < 0.5
    comp: Dict[str, Any] = {
        "base": base, "seed": int(seed), "colour": colour,
        "type": {"title": {"face": title_face, "weight": rnd.choice([600, 700, 800]),
                           "tracking": round(rnd.choice([-0.02, 0.0, 0.06, 0.2]) if upper else rnd.choice([-0.03, -0.01, 0.0]), 2),
                           "case": "upper" if upper else "as_is"},
                 "subtitle": {"face": rnd.choice(faces), "weight": 400, "tracking": rnd.choice([0, 0.04, 0.2]),
                              "case": rnd.choice(["as_is", "as_is", "upper"])},
                 "kicker": {"face": rnd.choice(["body", "mono"]), "case": "upper", "tracking": 0.3}},
        "layout": {"kind": layout},
        "background": {"kind": rnd.choice(["solid", "gradient", "radial", "mesh", "noise", "grid", "dots", "stripes",
                                           "rings", "waves", "flow", "voronoi", "halftone", "paper"])},
    }
    if comp["background"]["kind"] in _FIELD_KINDS:
        comp["background"]["strength"] = round(rnd.uniform(0.07, 0.18), 2)
    busy = {"particles", "panels", "rings", "orbit", "stripes", "halftone"}
    calm = [k for k in _PARTS["graphics"] if k not in busy and k not in ("brush",)]
    graphics = rnd.sample(calm, rnd.randint(0, 2))
    if rnd.random() < 0.5:
        graphics.append(rnd.choice(sorted(busy)))
    comp["graphics"] = [{"kind": g} for g in graphics]
    effects = [k for k in _PARTS["motion"] if k not in ("none", "counter")]
    t_eff = rnd.choice(effects)
    comp["motion"] = {
        "title": {"effect": t_eff, "unit": rnd.choice(["char", "word", "line"]) if t_eff not in ("typewriter", "scramble", "split_flap")
                  else "char", "order": rnd.choice(["sequential", "sequential", "reverse", "random", "centre_out"]),
                  "duration": round(rnd.uniform(0.5, 1.2), 2), "stagger": round(rnd.uniform(0.02, 0.09), 2),
                  "ease": rnd.choice(["expo", "out", "in_out", "back"])},
        "default": {"effect": rnd.choice(["fade", "rise", "blur", "wipe_left", "typewriter", "tracking_in"]),
                    "unit": "line", "duration": round(rnd.uniform(0.5, 1.0), 2)}}
    comp["camera"] = {"kind": rnd.choice(["none", "none", "push_in", "pull_out", "pan", "float", "parallax"])}
    comp["enter"] = {"kind": rnd.choice(["cut", "fade", "wipe", "iris", "slide", "scale", "flash", "colour_block", "blinds"])}
    comp["exit"] = {"kind": rnd.choice(["fade", "wipe", "slide", "scale", "iris", "cut"])}
    fin = rnd.sample(["grain", "vignette", "letterbox", "scanlines", "dust", "chromatic", "bloom", "light_leak"], rnd.randint(0, 2))
    comp["finish"] = [{"kind": f} for f in fin]
    comp["strap"] = {"kind": rnd.choice(list(_PARTS["strap"]))}
    return comp


def _brief(name: str, spec: Dict[str, Any]) -> str:
    """One param for describe_looks with its type and range, e.g. ``column int 1..6``."""
    t, lo, hi = spec.get("type"), spec.get("min"), spec.get("max")
    if t in ("number", "int"):
        out = name + (" int" if t == "int" else "") + (f" {lo:g}..{hi:g}" if lo is not None and hi is not None else "")
    elif t == "choice":
        out = f"{name} " + "|".join(spec.get("choices") or ())
    elif t == "colour":
        out = name if "colour" in name else f"{name} colour"
    elif t == "bool":
        out = f"{name} bool"
    elif t in ("pos_x", "pos_y"):
        words = "top|middle|bottom" if t == "pos_y" else "left|centre|right"
        out = f'{name} px|"NN%"|{words} {lo * 100:g}%..{hi * 100:g}%'
    else:
        out = name
    note = spec.get("note") or ""
    return out + (f" ({note})" if note and note not in (name, f"{name} colour") else "")


def describe_looks() -> str:
    """Model-facing reference: slots, kinds, params (compact)."""
    cat = part_catalogue()
    lines = ["look: a preset (" + ", ".join(PRESETS) + ") or a composition {base: preset|null, seed, slot: part, ...}; "
             "a part = {kind, ...params}; unnamed params take defaults; colours = palette keys (" + ", ".join(PALETTE_KEYS)
             + "), theme tokens or #rrggbb."]
    for slot, s in cat["slots"].items():
        head = f"{slot}" + (" (list)" if s["multi"] else "") + (f" per role {'|'.join(s['roles'])}" if s.get("roles") else "")
        common = ", ".join(_brief(k, p) for k, p in (s.get("common") or {}).items())
        briefs = {k: ", ".join(_brief(n, p) for n, p in v["params"].items()) for k, v in s["parts"].items()}
        if len(briefs) > 1 and len(set(briefs.values())) == 1 and not common:
            common, briefs = next(iter(briefs.values())), dict.fromkeys(briefs, "")
        parts = "; ".join(f"{k}({b})" if b else k for k, b in briefs.items())
        lines.append(f"  {head}: " + (f"[{common}] " if common else "") + parts)
    lines.append('Example: {"base": "editorial", "layout": {"kind": "split", "side": "right"}, "background": {"kind": '
                 '"halftone"}, "motion": {"title": {"effect": "wipe_up", "unit": "word", "order": "centre_out"}}, '
                 '"finish": [{"kind": "grain", "strength": 0.06}]}. Design checks keep contrast, safe margins and a '
                 'readable hold whatever the mix (checks: "off" or {name: false} for exact values).')
    return "\n".join(lines)
