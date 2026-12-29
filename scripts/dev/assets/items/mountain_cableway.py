#!/usr/bin/env python3
"""Mountain cableway in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets): a cabin hanging from a cable that climbs from a valley mast to a tower high on a
ridge, a snowy peak behind.

- ``SKELETON``: ridge (root: the ground) + peak (the summit behind) + mast (valley end) + tower (upper end) + cable;
  body (the carriage, joint on the cable: slides along it) > cabin (std prop: hanger and cabin, pivot on the
  carriage pin, so it swings) > door (slides) and seat (drawing-less spot on the cabin floor for passengers);
- ``PROPS``: proportions per style (cable ends, hanger, cabin, door, slide);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states + colour variants.

    python scripts/dev/assets/items/mountain_cableway.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/mountain_cableway.py --style simple --save

States: ``riding`` (rest, half way), ``valley`` (lower end), ``boarding`` (lower end, door open), ``summit`` (upper
end), ``cabin_only`` (carriage and cabin on a short piece of cable, no mountain: to fly across a scene).

Rig coords: y down, ground at y 0; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, convex, even, fillet, in_px, shade_split, split_pieces, thick  # noqa: E402

META = dict(id="mountain_cableway", name="mountain cableway", emoji="1F6A0", group="travel_places",
            subgroup="transport-air",
            tags=["mountain cableway", "cable car", "gondola", "ropeway", "ski lift", "alps", "mountain", "cabin",
                  "vehicle", "transport"],
            kind="vehicle", template="object_rigid", size_cm={"h": 1050, "w": 1300}, drawn="side", main="body",
            tier=2, aliases=["mountain cable car", "cableway"])

SKELETON = {"ridge": (None, -4, None), "peak": ("ridge", -6, None), "mast": ("ridge", -5, None),
            "tower": ("ridge", -5, None), "cable": ("ridge", -2, None), "body": ("ridge", 0, "body"),
            "cabin": ("body", 1, "prop"), "door": ("cabin", 2, "door"), "seat": ("cabin", 3, None)}
SCENERY = ("ridge", "peak", "mast", "tower", "cable")

# lo / hi cable ends, x the carriage at rest, hang pin to roof, hw / h cabin half width and height, wt / wb window
# top and foot under the roof, dw door width, open the door's slide, slide px along the cable, peak summit
PROPS = {
    "rounded": {"lo": (-112, -106), "hi": (104, -166), "x": -18, "hang": 32, "hw": 44, "h": 62, "wt": 14, "wb": 36,
                "dw": 25, "open": 27.8, "slide": 34, "peak": (4, -206)},
    "simple": {"lo": (-112, -106), "hi": (104, -168), "x": -18, "hang": 34, "hw": 43, "h": 58, "wt": 13, "wb": 34,
               "dw": 24, "open": 26.7, "slide": 36, "peak": (14, -208)},
    "professional": {"lo": (-114, -106), "hi": (104, -172), "x": -18, "hang": 40, "hw": 41, "h": 51, "wt": 9,
                     "wb": 31, "dw": 22, "open": 26, "slide": 40, "peak": (22, -210)},
}


def slope(P):
    (x0, y0), (x1, y1) = P["lo"], P["hi"]
    return math.atan2(y0 - y1, x1 - x0)


def cable_y(P, x):
    return P["lo"][1] - (x - P["lo"][0]) * math.tan(slope(P))


def along(P, u, v=0.0):
    """A point u px up the cable from the carriage, v px square to it (down = positive)."""
    a = slope(P)
    return (P["x"] + u * math.cos(a) + v * math.sin(a), cable_y(P, P["x"]) - u * math.sin(a) + v * math.cos(a))


def roof_y(P):
    return cable_y(P, P["x"]) + P["hang"]


def joints(P):
    x, y = P["x"], cable_y(P, P["x"])
    top = roof_y(P)
    return {"ridge": (0.0, 0.0), "peak": (P["peak"][0], 0.0), "mast": (P["lo"][0], -18.0),
            "tower": (P["hi"][0], -70.0), "cable": tuple(P["lo"]), "body": (x, y), "cabin": (x, y + 6),
            "door": (x, top + P["h"] / 2), "seat": (x, top + P["h"] - 6)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def bar(P, u0, v0, u1, v1):
    """A box in the cable's own frame."""
    return [along(P, u, v) for u, v in box(u0, v0, u1, v1)]


def fir(x, y, h, w, tiers):
    """A fir outline standing at (x, y)."""
    right, left = [], []
    for i in range(tiers):
        yy, ww = y - h + h * (i + 1) / tiers, w * (0.6 + 0.4 * (i + 1) / tiers) / 2
        right.append((x + ww, yy))
        left.append((x - ww, yy))
        if i < tiers - 1:
            right.append((x + ww * 0.45, yy))
            left.append((x - ww * 0.45, yy))
    return [(x, y - h)] + right + left[::-1]


def cut(r, subject, window, fill, **kw):
    """The part of an outline inside a window, one poly per piece."""
    for pc in split_pieces(clip(subject, window)):
        r.poly(pc, fill, stroke="none", **kw)


def snow(P, y, zig, amp):
    """The snow cap's window: from above the summit down to a zigzag edge at y."""
    cx, top = P["peak"]
    n = len(zig)
    return [(cx - 60, top - 20), (cx + 60, top - 20)] + [(cx + 60 - 120 * i / (n - 1), top + y + amp * k)
                                                         for i, k in enumerate(zig)]


def alone(r, draw):
    """Scenery has an empty drawing for the state without the mountain."""
    draw()
    r.draw("gone").draw()


# --------------------------------------------------------------------------------------------------- rounded
def soft(pts, rad, step=3):
    return even(fillet(pts, rad, 8), step)


def draw_rounded(r, J, P):
    px, py = P["peak"]
    x, y = J["body"]
    top, hw, h = roof_y(P), P["hw"], P["h"]
    part(r, J, "ridge")

    def ground():
        r.poly(soft([(-130, 0), (-130, -24), (-30, -24), (48, -34), (84, -76), (126, -76), (130, 0)],
                    [10, 12, 20, 24, 18, 18, 10]), "$grass", smooth=True)
        for tx, th, tw in ((56, 32, 28), (86, 46, 36)):
            r.poly(soft(fir(tx, -8, th, tw, 1), 7), "$tree", smooth=True, stroke="none")
        r.ellipse(-62, -11, 26, 5, "$grass.shade", stroke="none")
    alone(r, ground)
    part(r, J, "peak")

    def peak():
        hull = soft([(-84, -14), (px - 17, py + 4), (px + 17, py + 4), (64, -40), (64, -14)], [8, 20, 20, 12, 8])
        r.poly(hull, "$rock", smooth=True)
        cut(r, even(snow(P, 36, [0, 1, 0, 1, 0, 1, 0], 11), 4), convex(hull), "$snow", smooth=True)
    alone(r, peak)
    for pid, foot, w in (("mast", -16, 9), ("tower", -68, 12)):
        ex, ey = P["lo" if pid == "mast" else "hi"]
        part(r, J, pid)

        def post():
            r.capsule((ex, foot), (ex, ey + 2), w + 2, w, "$metal")
            r.capsule((ex - 9, ey + 1), (ex + 9, ey + 1), 10, 10, "$metal")
        alone(r, post)
    part(r, J, "cable")
    alone(r, lambda: r.capsule(P["lo"], P["hi"], 5, 5, "$steel"))
    part(r, J, "body")
    r.draw("alone").capsule(along(P, -74), along(P, 74), 5, 5, "$steel")
    for name in ("alone", None):
        r.draw(name) if name else r.draw()
        r.poly(soft(bar(P, -22, -5, 22, 8), 6), "$steel", smooth=True)
        for u in (-13, 13):
            r.circle(*along(P, u, -4), 6.5, "$metal")
    part(r, J, "cabin")
    r.capsule((x, y + 4), (x, top + 8), 9, 9, "$steel")
    r.rrect(x - 21, top - 6, 42, 14, 6, "$steel")
    hull = soft([(x - hw, top), (x + hw, top), (x + hw, top + h), (x - hw, top + h)], [21, 21, 25, 25])
    r.poly(hull, "$body", smooth=True)
    cut(r, hull, [(x - 90, top - 9), (x + 90, top - 9), (x + 90, top + 9), (x - 90, top + 9)], "$roof")
    d = P["dw"] / 2
    for s in (-1, 1):
        a, b = sorted((x + s * (d + 5), x + s * (hw - 6)))
        r.rrect(a, top + P["wt"], b - a, P["wb"] - P["wt"], 7, "$window", stroke="none")
    r.rrect(x - d, top + P["wt"] - 2, 2 * d, h - P["wt"] - 4, 6, "$steel", stroke="none")
    part(r, J, "door")
    r.rrect(x - d + 1.8, top + P["wt"] - .2, 2 * d - 3.6, h - P["wt"] - 7.6, 5, "$body", stroke="none")
    r.rrect(x - d + 5.5, top + P["wt"] + 3.6, 2 * d - 11, P["wb"] - P["wt"] - 2, 4, "$window", stroke="none")
    part(r, J, "seat")


# ---------------------------------------------------------------------------------------------------- simple
def shaded(r, pts, fill, a, b):
    """One straight chord of shade on the lower right."""
    dark = shade_split(pts, a, b, least=6)[1]
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, fill + ".shade", stroke="none")


def draw_simple(r, J, P):
    px, py = P["peak"]
    x, y = J["body"]
    top, hw, h = roof_y(P), P["hw"], P["h"]
    part(r, J, "ridge")

    def ground():
        g = [(-130, 0), (-128, -24), (-30, -24), (52, -34), (84, -76), (126, -76), (130, 0)]
        r.poly(fillet(g, 3, n=2), "$grass")
        cut(r, [(10, 0), (128, -52), (130, 0)], convex(g), "$grass.shade")
        for tx, th, tw in ((58, 34, 26), (90, 50, 34)):
            r.poly(fir(tx, -6, th, tw, 2), "$tree", stroke="none")
    alone(r, ground)
    part(r, J, "peak")

    def peak():
        hull = [(-72, -14), (px - 40, py + 74), (px - 30, py + 48), (px, py), (px + 30, py + 48), (px + 42, py + 60),
                (px + 74, py + 134), (px + 74, -14)]
        r.poly(fillet(hull, 3, n=2), "$rock")
        shaded(r, hull, "$rock", (px, py + 2), (px + 18, -14))
        cut(r, snow(P, 40, [0, 1, 0, 1, 0, 1, 0], 13), convex(hull), "$snow")
    alone(r, peak)
    for pid, foot, w0, w1 in (("mast", -16, 6.5, 4.5), ("tower", -68, 10, 5)):
        ex, ey = P["lo" if pid == "mast" else "hi"]
        part(r, J, pid)

        def post():
            r.poly([(ex - w0, foot), (ex - w1, ey), (ex + w1, ey), (ex + w0, foot)], "$metal")
            r.rect(ex - 13, ey - 4, 26, 9, "$metal", r=1)
        alone(r, post)
    part(r, J, "cable")
    alone(r, lambda: r.poly(thick([P["lo"], P["hi"]], 5, join="mitre", cap="butt"), "$steel"))
    part(r, J, "body")
    r.draw("alone").poly(thick([along(P, -76), along(P, 76)], 5, join="mitre", cap="butt"), "$steel")
    for name in ("alone", None):
        r.draw(name) if name else r.draw()
        r.poly([along(P, *q) for q in ((-24, -4), (24, -4), (16, 9), (-16, 9))], "$steel")
        for u in (-14, 14):
            r.circle(*along(P, u, -4), 6, "$metal")
    part(r, J, "cabin")
    r.rect(x - 4, y + 2, 8, top - y, "$steel")
    r.poly([(x - 10, top - 9), (x + 10, top - 9), (x + 24, top + 3), (x - 24, top + 3)], "$steel")
    hull = fillet([(x - hw + 9, top), (x + hw - 9, top), (x + hw, top + P["wb"]), (x + hw - 7, top + h),
                   (x - hw + 7, top + h), (x - hw, top + P["wb"])], 3, n=2)
    r.poly(hull, "$body")
    shaded(r, hull, "$body", (x - 14, top + h), (x + hw, top + P["wb"] + 3))
    cut(r, hull, box(x - 90, top - 9, x + 90, top + 8), "$roof")
    d = P["dw"] / 2
    for s in (-1, 1):
        r.poly([(x + s * (d + 5), top + P["wt"]), (x + s * (hw - 12), top + P["wt"]),
                (x + s * (hw - 6.5), top + P["wb"]), (x + s * (d + 5), top + P["wb"])], "$window", stroke="none")
    r.rect(x - d, top + P["wt"] - 2, 2 * d, h - P["wt"] - 2, "$steel", stroke="none")
    part(r, J, "door")
    r.rect(x - d + 1.8, top + P["wt"] - .2, 2 * d - 3.6, h - P["wt"] - 5.6, "$body", stroke="none")
    r.rect(x - d + 5.5, top + P["wt"] + 3.5, 2 * d - 11, P["wb"] - P["wt"] - 2.5, "$window", stroke="none")
    part(r, J, "seat")


# ---------------------------------------------------------------------------------------------- professional
def draw_professional(r, J, P):
    px, py = P["peak"]
    x, y = J["body"]
    top, hw, h = roof_y(P), P["hw"], P["h"]
    part(r, J, "ridge")

    def ground():
        g = [(-130, 0), (-129, -17), (-104, -22), (-66, -21), (-30, -26), (8, -27), (44, -36), (62, -52), (80, -72),
             (90, -77), (124, -76), (128, -48), (126, -28), (131, 0)]
        r.poly(fillet(g, 2, n=2), "$grass")
        r.poly([(34, 0), (46, -16), (60, -22), (72, -42), (86, -48), (98, -62), (125, -58), (127.4, -48),
                (125.4, -28), (130, 0)], "$rock")
        r.poly([(80, 0), (90, -20), (104, -28), (112, -44), (126.6, -46), (125.4, -28), (130, 0)], "$rock.shade",
               stroke="none")
        for tx, th, tw in ((-60, 28, 17), (-40, 38, 21), (16, 34, 19)):
            r.poly(fir(tx, -4, th, tw, 3), "$tree", stroke="none")
    alone(r, ground)
    part(r, J, "peak")

    def peak():
        def at(*pts):
            return [(px + a, py + b) for a, b in pts]
        r.poly(at((-104, 190), (-84, 156), (-72, 130), (-58, 112), (-50, 86), (-36, 62), (-28, 54), (-14, 20), (-6, 12),
                  (0, 0), (8, 11), (15, 15), (25, 42), (36, 54), (46, 84), (58, 100), (68, 128), (76, 150), (76, 190)),
               "$rock")
        r.poly(at((0, 0), (8, 11), (15, 15), (25, 42), (36, 54), (46, 84), (58, 100), (68, 128), (76, 150), (76, 190),
                  (30, 190), (18, 140), (24, 104), (6, 66), (9, 34)), "$rock.shade", stroke="none")
        r.poly(at((-21, 37), (-14, 20), (-6, 12), (0, 0), (8, 11), (15, 15), (25, 42), (19, 36), (12, 53), (5, 38),
                  (-5, 51), (-11, 38), (-17, 47)), "$snow")
        r.poly(at((0, 2), (7.4, 12), (14, 16), (23.6, 40), (19, 34.5), (12, 51), (5.6, 37), (8, 26)),
               "$snow.shade", stroke="none")
    alone(r, peak)
    for pid, foot, w0, w1, n in (("mast", -14, 9.5, 6, 3), ("tower", -68, 12, 6, 4)):
        ex, ey = P["lo" if pid == "mast" else "hi"]
        part(r, J, pid)

        def post():
            rungs = [i / n for i in range(1, n)]
            for q in rungs:
                w = w0 + (w1 - w0) * q
                r.rect(ex - w, foot + (ey - foot) * q - 1.7, 2 * w, 3.4, "$metal.shade", stroke="none")
            for s in (-1, 1):
                r.poly(thick([(ex + s * w0, foot), (ex + s * w1, ey)], 3.6, join="mitre", cap="butt"), "$metal")
            r.rect(ex - 12, ey - 2, 24, 6, "$metal", r=1.5)
        alone(r, post)
    part(r, J, "cable")

    def cable():
        r.poly(thick([P["lo"], P["hi"]], 3, join="mitre", cap="butt"), "$steel")
    alone(r, cable)
    part(r, J, "body")
    r.draw("alone").poly(thick([along(P, -78), along(P, 78)], 3, join="mitre", cap="butt"), "$steel")
    for name in ("alone", None):
        r.draw(name) if name else r.draw()
        for u in (-19, -7, 7, 19):
            r.circle(*along(P, u, -4.4), 4.2, "$metal")
        r.poly(fillet([along(P, *q) for q in ((-25, -3.4), (25, -3.4), (20, 4), (7, 9), (-7, 9), (-20, 4))], 2, n=2),
               "$steel")
    part(r, J, "cabin")
    r.poly(fillet([(x - 3.4, y + 1), (x + 3.4, y + 1), (x + 3, top - 9), (x + 20, top + 2), (x - 20, top + 2),
                   (x - 3, top - 9)], [3, 3, 2, 1, 1, 2], n=3), "$metal")
    r.circle(x, y + 5, 2.2, "$steel", stroke="none")
    hull = fillet([(x - hw + 5, top), (x + hw - 5, top), (x + hw, top + P["wb"] + 3), (x + hw - 4, top + h),
                   (x - hw + 4, top + h), (x - hw, top + P["wb"] + 3)], [6, 6, 3, 5, 5, 3], n=4)
    r.poly(hull, "$body")
    cut(r, hull, box(x - 90, top + h - 7, x + 90, top + h + 2), "$body.shade")
    for pc in split_pieces(clip(hull, box(x - 90, top - 9, x + 90, top + 5))):
        r.poly(pc, "$roof")
    r.rrect(x - hw + 12, top + 1, 34, 3.2, 1.5, "#ffffff", stroke="none")
    cut(r, hull, box(x - 90, top + P["wb"] + 4.6, x + 90, top + P["wb"] + 8.2), "$roof")
    d = P["dw"] / 2
    for s in (-1, 1):
        k = (d + 4 + hw - 6) / 2
        r.poly([(x + s * (d + 4), top + P["wt"]), (x + s * (k - 1.2), top + P["wt"]),
                (x + s * (k - 1.2), top + P["wb"]), (x + s * (d + 4), top + P["wb"])], "$window")
        r.poly([(x + s * (k + 1.2), top + P["wt"]), (x + s * (hw - 7.6), top + P["wt"]),
                (x + s * (hw - 4), top + P["wb"]), (x + s * (k + 1.2), top + P["wb"])], "$window")
    r.poly([(x - d - 11, top + P["wt"] + 2), (x - d - 7, top + P["wt"] + 2), (x - d - 9, top + P["wb"] - 3),
            (x - d - 12.4, top + P["wb"] - 3)], "#ffffff", stroke="none")
    r.rect(x - d, top + P["wt"] - 1.5, 2 * d, h - P["wt"] - 2, "$steel", r=1.5, stroke="none")
    part(r, J, "door")
    r.rrect(x - d, top + P["wt"] - 1.5, 2 * d, h - P["wt"] - 2, 1.5, "$body")
    for s in (-1, 1):
        r.rrect(x + s * d / 2 - 3.6, top + P["wt"] + 1, 7.2, h - P["wt"] - 10, 1, "$window")
    part(r, J, "seat")


COLOURS = {
    "rounded": {"body": "#e8443a", "roof": "#fff3dc", "window": "#bfe3ff", "metal": "#b8c4d2", "steel": "#5b626e",
                "rock": "#9aa3ad", "snow": "#ffffff", "grass": "#5cc46a", "tree": "#2f8f4a", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "roof": "#fff3dc", "window": "#bfe3ff", "metal": "#b8c4d2", "steel": "#5b626e",
               "rock": "#9aa3ad", "snow": "#ffffff", "grass": "#5cc46a", "tree": "#2f8f4a", "line": "#8f2a22"},
    "professional": {"body": "#c94a3f", "roof": "#f8efdc", "window": "#b9d6ee", "metal": "#c4cad1",
                     "steel": "#555a63", "rock": "#9b9ea3", "snow": "#ffffff", "grass": "#6aa765", "tree": "#3f7d4a",
                     "line": "#541d19"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def poses(P):
    """Every state's pose: how far up the cable the carriage is, the door, the scenery."""
    a, s = slope(P), P["slide"]
    down = -(roof_y(P) + P["h"])

    def at(u, door=0.0, only=False):
        x, y = (-P["x"], down) if only else (u * math.cos(a), -u * math.sin(a))
        pose = {pid: {"swap": "gone" if only else "plain"} for pid in SCENERY}
        pose["body"] = {"swap": "alone" if only else "plain", "x": in_px(round(x, 2)), "y": in_px(round(y, 2))}
        pose["door"] = {"x": in_px(round(door, 2))}
        return pose
    return {"riding": at(0), "valley": at(-s), "boarding": at(-s, P["open"]), "summit": at(s),
            "cabin_only": at(0, 0, True)}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Mountain cableway", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, joints(P), P)
    for pid in SCENERY:
        r.mark(pid, still="place")
    r.view("side", {})
    for name, pose in poses(P).items():
        r.state(name, pose)
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (
        f"{style.capitalize()} mountain cableway: a red cable car cabin (cream roof, big windows, a sliding door) hangs "
        "from a carriage on a cable that climbs to the right, from a valley mast to a tower high on a green ridge; a "
        "grey snow-capped peak behind; side view; colour variants blue, yellow. sway swings the cabin under the "
        "cable, the mountain stays still. States: riding (rest, half way up), valley (lower end), boarding (lower "
        "end, door open), summit (upper end): the cabin glides along the cable between them. cabin_only = the cabin "
        "on a short piece of cable, no mountain: use it to travel (float, drift) across a scene, placed up in the "
        "air. Part seat = the spot on the cabin floor.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I4",
                                                  "mountain_cableway"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mountain_cableway-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
