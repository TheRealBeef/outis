#!/usr/bin/env python3
"""Mountain railway in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets): a rack railcar climbing its track on a grassy ridge under a snowy peak.

- ``SKELETON``: hill (root: the ridge with the rack track) + peak (the summit behind) + body (the car, joint on
  the rail under its middle) + frame (underframe and snowplough), wheel_1 (rear), wheel_2 (front), wheel_3 (the
  cogwheel between them) and door, all on the car;
- ``PROPS``: proportions per style (slope, car, windows, wheels, ridge and peak);
- ``draw_<style>(r, J, P)``: that style's own shapes; the car is drawn in its own frame (u along the rail, v up
  from it, ``Frame``) and set on the slope;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states.

    python scripts/dev/assets/items/mountain_railway.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/mountain_railway.py --style simple --save

States: ``climbing`` (rest, half way up), ``valley`` (the lower end), ``boarding`` (the lower end, door open),
``summit`` (the upper end), ``ground`` (the car alone, level on its wheels: driving across a scene).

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

from outis_anim import Rig, clip, convex, even, fillet, in_px, shade_split, split_pieces  # noqa: E402

META = dict(id="mountain_railway", name="mountain railway", emoji="1F69E", group="travel_places",
            subgroup="transport-ground",
            tags=["mountain railway", "rack railway", "cog railway", "train", "railcar", "alps", "mountain", "rail",
                  "vehicle", "transport"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 840, "w": 1080, "d": 860}, drawn="side",
            main="body", tier=2, aliases=["rack railway", "cog railway", "funicular"])

SKELETON = {"hill": (None, -4, None), "peak": ("hill", -5, None), "body": ("hill", 0, "body"),
            "frame": ("body", -2, None), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "wheel_3": ("body", -1, "wheel_3"), "door": ("body", 1, "door")}

PROPS = {
    "rounded": {"deg": 16, "rail": (0, -50), "x0": -120, "x1": 120, "hl": 66, "roof": -80, "sk": -15, "R": 10.5,
                "ax": 38, "cog": 7.5, "wt": -62, "wb": -39, "band": -68, "lean": 7, "peak": (66, -186),
                "fw": 32, "slide": 32, "dw": 20, "dx": -30},
    "simple": {"deg": 16, "rail": (0, -50), "x0": -122, "x1": 122, "hl": 66, "roof": -78, "sk": -14, "R": 10,
               "ax": 40, "cog": 8, "wt": -61, "wb": -38, "band": -67, "lean": 8, "peak": (68, -188),
               "fw": 31, "slide": 36, "dw": 19, "dx": -30},
    "professional": {"deg": 17, "rail": (0, -51), "x0": -122, "x1": 122, "hl": 68, "roof": -74, "sk": -13, "R": 9,
                     "ax": 42, "cog": 8, "wt": -59, "wb": -36, "band": -65, "lean": 6, "peak": (70, -190),
                     "fw": 29, "slide": 38, "dw": 17, "dx": -30},
}


class Frame:
    """Draws in a tilted frame: u along the rail (uphill = right), v from the rail (up = negative)."""

    def __init__(self, r, at, deg):
        self.r, self.at, self.c, self.s = r, at, math.cos(math.radians(deg)), math.sin(math.radians(deg))

    def p(self, u, v):
        return (self.at[0] + u * self.c + v * self.s, self.at[1] - u * self.s + v * self.c)

    def poly(self, pts, fill, rad=0.0, soft=False, **kw):
        if rad:
            pts = fillet(pts, rad)
        if soft:
            return self.r.poly([self.p(*q) for q in even(pts, 3)], fill, smooth=True, **kw)
        return self.r.poly([self.p(*q) for q in pts], fill, **kw)

    def box(self, u0, v0, u1, v1, fill, rad=0.0, soft=False, **kw):
        return self.poly([(u0, v0), (u1, v0), (u1, v1), (u0, v1)], fill, rad, soft, **kw)

    def circle(self, u, v, rad, fill, **kw):
        return self.r.circle(*self.p(u, v), rad, fill, **kw)


def joints(P):
    f = Frame(None, P["rail"], P["deg"])
    return {"hill": (0.0, 0.0), "peak": (P["peak"][0], 0.0), "body": tuple(P["rail"]), "frame": f.p(0, -10),
            "wheel_1": f.p(-P["ax"], -P["R"]), "wheel_2": f.p(P["ax"], -P["R"]),
            "wheel_3": f.p(0, -P["cog"] - 2.5), "door": f.p(P["dx"], P["sk"] - 24)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def rail_y(P, x, drop=0.0):
    """Height of the slope (rail line, ``drop`` lower) at x."""
    return P["rail"][1] - (x - P["rail"][0]) * math.tan(math.radians(P["deg"])) + drop


def car_hull(P):
    """Side outline of the car (u, v): both ends lean in above the waist."""
    hl, top, sk, n = P["hl"], P["roof"], P["sk"], P["lean"]
    return [(-hl + n, top), (hl - n, top), (hl, P["wb"] + 4), (hl, sk), (-hl, sk), (-hl, P["wb"] + 4)]


def panes(P):
    """Window boxes (u0, u1): one behind the door, two before it, clear of the leaning ends."""
    a, b = P["dx"] - P["dw"] / 2, P["dx"] + P["dw"] / 2
    hl, g = P["hl"], 6
    w = (hl - 13 - (b + g) - g) / 2
    return [(-hl + 12, a - g + 1), (b + g, b + g + w), (b + 2 * g + w, b + 2 * g + 2 * w)]


def cog(at, rad, tooth, n=8):
    """A cogwheel outline round ``at``."""
    pts = []
    for i in range(n):
        for d, q in ((-0.30, rad), (-0.17, rad + tooth), (0.17, rad + tooth), (0.30, rad)):
            a = 2 * math.pi * (i + d) / n
            pts.append((at[0] + q * math.sin(a), at[1] - q * math.cos(a)))
    return pts


def ridge(P, drop):
    """The ridge under the track: the sloping top, a cliff on the right, a low toe on the left."""
    x0, x1 = P["x0"], P["x1"]
    return [(x0, rail_y(P, x0, drop)), (x1, rail_y(P, x1, drop)), (x1 + 2, 0), (x0 - 2, 0)]


def fir(x, y, h, w, tiers=2):
    """A fir tree outline standing at (x, y)."""
    pts, left = [(x, y - h)], []
    for i in range(tiers):
        yy = y - h + h * (i + 1) / tiers
        ww = w * (0.68 + 0.32 * (i + 1) / tiers) / 2 if tiers > 1 else w / 2
        pts.append((x + ww, yy))
        left.append((x - ww, yy))
        if i < tiers - 1:
            pts.append((x + ww * 0.45, yy))
            left.append((x - ww * 0.45, yy))
    return pts + left[::-1]


def put(r, subject, window, fill, soft=False, **kw):
    """The part of an outline inside a convex window, one poly per piece."""
    got = clip(subject, window)
    for pc in split_pieces(got) if got else []:
        r.poly(even(pc, 3) if soft else pc, fill, smooth=soft, **kw)


def below(y):
    return [(-300, y), (300, y), (300, 20), (-300, 20)]


def snow_window(cx, top, y, zig, amp):
    """Snow line across a peak: the band from above the summit down to a zigzag edge at y."""
    n = len(zig)
    edge = [(cx + 60 - 120 * i / (n - 1), y + amp * k) for i, k in enumerate(zig)]
    return [(cx - 60, top - 20), (cx + 60, top - 20)] + edge


# --------------------------------------------------------------------------------------------------- rounded
def soft_poly(r, pts, fill, rad, **kw):
    return r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **kw)


def rounded_peak(r, pts, cx, top, snow):
    hull = even(fillet(pts, [16, 18, 12, 8, 8, 14]), 3)
    r.poly(hull, "$rock", smooth=True)
    put(r, even(snow_window(cx, top, snow, [0, 1, 0, 1, 0, 1, 0], 10), 4), convex(hull), "$snow", stroke="none")


def draw_rounded(r, J, P):
    px, py = P["peak"]
    part(r, J, "hill")
    hull = even(fillet(ridge(P, 7), [8, 14, 8, 6]), 3)
    r.poly(hull, "$grass", smooth=True)
    for x, h, w in ((58, 40, 32), (90, 52, 38)):
        soft_poly(r, fir(x, -7, h, w, 1), "$tree", 7, stroke="none")
    r.ellipse(-18, -13, 20, 7, "$grass.shade", stroke="none")
    f = Frame(r, P["rail"], P["deg"])
    e0, e1 = (P["x0"] + 9) / f.c, (P["x1"] - 9) / f.c
    f.box(e0, 0, e1, 7, "$steel", 3.4, soft=True)
    n = 10
    for i in range(n):
        u = e0 + 9 + (e1 - e0 - 18) * i / (n - 1)
        f.circle(u, 3.6, 3.1, "$metal", stroke="none")
    r.draw("front")
    soft_poly(r, [(-92, 0), (-74, -44), (-40, -82), (40, -82), (74, -44), (92, 0)], "$grass", [8, 22, 20, 20, 22, 8])
    r.poly([(-24, -4), (-15, -78), (15, -78), (24, -4)], "$metal", stroke="none")
    for y in (-10, -24, -37):
        w = 25 + (y + 4) * 0.12
        r.capsule((-w, y), (w, y), 3.6, fill="$steel", stroke="none")
    for x, h, w in ((-62, 34, 28), (62, 38, 30)):
        soft_poly(r, fir(x, -7, h, w, 1), "$tree", 7, stroke="none")
    r.draw("gone").draw("gone@front").draw()
    part(r, J, "peak")
    rounded_peak(r, [(px - 90, -20), (px - 19, py + 2), (px + 15, py + 2), (px + 38, py + 56), (px + 52, py + 98),
                     (px + 52, -20)], px, py, py + 40)
    r.draw("front")
    rounded_peak(r, [(-74, -20), (-6, py + 2), (30, py + 2), (50, py + 58), (64, py + 104), (74, -20)], 14, py, py + 40)
    r.draw("gone").draw("gone@front").draw()
    part(r, J, "body")
    f.poly(car_hull(P), "$body", [18, 18, 8, 11, 11, 8], soft=True)
    hl = P["hl"]
    car = even(fillet(car_hull(P), [18, 18, 8, 11, 11, 8]), 3)
    top = clip(car, [(-hl - 9, P["roof"] - 9), (hl + 9, P["roof"] - 9), (hl + 9, P["band"]), (-hl - 9, P["band"])])
    f.poly(top, "$roof", stroke="none")
    f.box(-hl + 7, P["sk"] - 11, hl - 7, P["sk"] - 5, "$roof", 3, stroke="none")
    for a, b in panes(P):
        f.box(a, P["wt"], b, P["wb"], "$window", 6, soft=True, stroke="none")
    d0, d1 = P["dx"] - P["dw"] / 2, P["dx"] + P["dw"] / 2
    f.box(d0, P["wt"] - 2, d1, P["sk"] - 3, "$dark", 4, stroke="none")
    f.circle(hl - 14, P["wb"] + 10, 5, "$lamp", stroke="none")
    fw = P["fw"]
    r.draw("front")
    g = Frame(r, P["rail"], 0)
    g.box(-fw, P["roof"], fw, P["sk"], "$body", 15, soft=True)
    g.box(-fw + 5, P["roof"] + 4, fw - 5, P["band"], "$roof", 5, stroke="none")
    g.box(-fw + 7, P["wt"], fw - 7, P["wb"], "$window", 7, soft=True, stroke="none")
    for s in (-1, 1):
        g.circle(s * (fw - 11), P["wb"] + 11, 5, "$lamp", stroke="none")
    r.draw()
    part(r, J, "frame")
    f.poly([(-hl + 10, -17), (hl - 2, -17), (hl + 4, -5), (-hl + 10, -7)], "$steel", 3, soft=True)
    r.draw("front")
    g.box(-fw + 4, -18, fw - 4, -5, "$steel", 5, soft=True)
    r.draw()
    part(r, J, "door")
    f.box(d0 + 1.6, P["wt"] - .4, d1 - 1.6, P["sk"] - 4.6, "$leaf", 3, stroke="none")
    f.box(d0 + 5, P["wt"] + 3.5, d1 - 5, P["wb"] + 2, "$window", 3, stroke="none")
    r.draw("front").draw()
    for k in (1, 2):
        x, y = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(x, y, P["R"], "$steel")
        r.circle(x, y, P["R"] * 0.52, "$metal", stroke="none")
        r.circle(x, y - P["R"] * 0.52, 3.2, "$steel", stroke="none")
        s = -1 if k == 1 else 1
        r.draw("front")
        g.box(s * (fw - 12) - 5.5, -19, s * (fw - 12) + 5.5, 0, "$steel", 4.5, soft=True)
        r.draw()
    part(r, J, "wheel_3")
    r.poly(even(fillet(cog(J["wheel_3"], P["cog"] - 1, 3.6), 1.2), 1.5), "$gold", smooth=True)
    r.circle(*J["wheel_3"], 3.2, "$steel", stroke="none")
    r.draw("front").draw()


# ---------------------------------------------------------------------------------------------------- simple
def simple_peak(r, pts, cx, top, snow, cut):
    r.poly(fillet(pts, 3, n=2), "$rock")
    dark = shade_split(pts, *cut, least=6)[1]
    if dark:
        r.poly(dark, "$rock.shade", stroke="none")
    cap = snow_window(cx, top, snow, [0, 1, 0, 1, 0, 1, 0], 11)
    put(r, cap, convex(pts), "$snow", stroke="none")


def draw_simple(r, J, P):
    px, py = P["peak"]
    part(r, J, "hill")
    hull = ridge(P, 7)
    r.poly(fillet(hull, 3, n=2), "$grass")
    dark = shade_split(hull, (-40, 0), (P["x1"] + 2, -52), least=6)[1]
    if dark:
        r.poly(dark, "$grass.shade", stroke="none")
    for x, h, w in ((56, 38, 28), (90, 52, 34)):
        r.poly(fir(x, -6, h, w, 2), "$tree", stroke="none")
    f = Frame(r, P["rail"], P["deg"])
    e0, e1 = (P["x0"] + 6) / f.c, (P["x1"] - 6) / f.c
    n = 12
    for i in range(n):
        u = e0 + 8 + (e1 - e0 - 16) * i / (n - 1)
        f.box(u - 4.5, 5, u + 4.5, 12, "$metal", stroke="none")
    f.box(e0, 0, e1, 6, "$steel")
    r.draw("front")
    m = [(-94, 0), (-70, -50), (-40, -82), (40, -82), (70, -50), (94, 0)]
    r.poly(fillet(m, 3, n=2), "$grass")
    dark = shade_split(m, (10, 0), (80, -60), least=6)[1]
    if dark:
        r.poly(dark, "$grass.shade", stroke="none")
    for y in (-8, -21, -33, -44):
        w = 29 + y * 0.14
        r.rect(-w, y - 3, 2 * w, 6, "$wood", stroke="none")
    for s in (-1, 1):
        r.poly([(s * 23 - 2.8, 0 - 2), (s * 15 - 2.5, -78), (s * 15 + 2.5, -78), (s * 23 + 2.8, -2)], "$metal",
               stroke="none")
    for x, h, w in ((-60, 34, 26), (60, 38, 28)):
        r.poly(fir(x, -6, h, w, 2), "$tree", stroke="none")
    r.draw("gone").draw("gone@front").draw()
    part(r, J, "peak")
    simple_peak(r, [(px - 84, -20), (px - 24, py + 46), (px, py), (px + 26, py + 48), (px + 36, py + 60),
                    (px + 53, py + 112), (px + 53, -20)], px, py, py + 38, ((px, py + 2), (px + 14, -18)))
    r.draw("front")
    simple_peak(r, [(-76, -20), (-24, py + 50), (12, py), (42, py + 52), (54, py + 66), (76, -20)], 12, py, py + 38,
                ((12, py + 2), (30, -18)))
    r.draw("gone").draw("gone@front").draw()
    part(r, J, "body")
    hl = P["hl"]
    car = fillet(car_hull(P), [5, 5, 3, 3, 3, 3], n=2)
    f.poly(car, "$body")
    dark = shade_split(car, (-hl * 0.15, P["sk"]), (hl, P["wb"] + 6), least=6)[1]
    if dark:
        f.poly(dark, "$body.shade", stroke="none")
    f.poly(clip(car, [(-hl - 9, P["roof"] - 9), (hl + 9, P["roof"] - 9), (hl + 9, P["band"]), (-hl - 9, P["band"])]),
           "$roof", stroke="none")
    for a, b in panes(P):
        f.box(a, P["wt"], b, P["wb"], "$window", stroke="none")
    d0, d1 = P["dx"] - P["dw"] / 2, P["dx"] + P["dw"] / 2
    f.box(d0, P["wt"] - 2, d1, P["sk"] - 3, "$dark", stroke="none")
    f.box(hl - 13, P["wb"] + 6, hl - 4, P["wb"] + 14, "$lamp", stroke="none")
    fw = P["fw"]
    r.draw("front")
    g = Frame(r, P["rail"], 0)
    fh = fillet([(-fw + 5, P["roof"]), (fw - 5, P["roof"]), (fw, P["wb"] + 4), (fw, P["sk"]), (-fw, P["sk"]),
                 (-fw, P["wb"] + 4)], [4, 4, 3, 3, 3, 3], n=2)
    g.poly(fh, "$body")
    dark = shade_split(fh, (-fw * 0.3, P["sk"]), (fw, P["wb"] + 4), least=6)[1]
    if dark:
        g.poly(dark, "$body.shade", stroke="none")
    g.poly(clip(fh, [(-60, P["roof"] - 9), (60, P["roof"] - 9), (60, P["band"]), (-60, P["band"])]), "$roof",
           stroke="none")
    g.box(-fw + 7, P["wt"], fw - 7, P["wb"], "$window", stroke="none")
    for s in (-1, 1):
        g.box(s * (fw - 10) - 4.5, P["wb"] + 7, s * (fw - 10) + 4.5, P["wb"] + 15, "$lamp", stroke="none")
    r.draw()
    part(r, J, "frame")
    f.poly([(-hl + 8, -16), (hl, -16), (hl + 7, -4), (hl - 10, -4), (hl - 14, -8), (-hl + 8, -8)], "$steel")
    r.draw("front")
    g.poly([(-fw + 6, -16), (fw - 6, -16), (fw - 1, -4), (-fw + 1, -4)], "$steel")
    r.draw()
    part(r, J, "door")
    f.box(d0 + 1.6, P["wt"] - .4, d1 - 1.6, P["sk"] - 4.6, "$leaf", stroke="none")
    f.box(d0 + 4.5, P["wt"] + 3, d1 - 4.5, P["wb"] + 1, "$window", stroke="none")
    r.draw("front").draw()
    for k in (1, 2):
        x, y = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(x, y, P["R"], "$steel")
        q = P["R"] * 0.62
        r.poly([(x - q, y - q * .2), (x - q * .2, y - q), (x + q, y + q * .2), (x + q * .2, y + q)], "$metal",
               stroke="none")
        s = -1 if k == 1 else 1
        r.draw("front")
        g.box(s * (fw - 11) - 5, -18, s * (fw - 11) + 5, 0, "$steel", 1.5)
        r.draw()
    part(r, J, "wheel_3")
    r.poly(cog(J["wheel_3"], P["cog"] - 1.5, 4), "$gold")
    r.poly([(J["wheel_3"][0] + 3.6 * math.cos(a * math.pi / 3), J["wheel_3"][1] + 3.6 * math.sin(a * math.pi / 3))
            for a in range(6)], "$steel", stroke="none")
    r.draw("front").draw()


# ---------------------------------------------------------------------------------------------- professional
def pro_peak(r, pts, face, cap, dark_cap):
    r.poly(pts, "$rock")
    r.poly(face, "$rock.shade", stroke="none")
    r.poly(cap, "$snow")
    r.poly(dark_cap, "$snow.shade", stroke="none")


def draw_professional(r, J, P):
    px, py = P["peak"]
    part(r, J, "hill")
    x0, x1 = P["x0"], P["x1"]
    top = [(x0, rail_y(P, x0, 9)), (x1, rail_y(P, x1, 9))]
    r.poly(fillet(top + [(x1 + 1, -46), (x1 - 2, -28), (x1 + 3, 0), (x0 - 2, 0)], 2, n=2), "$grass")
    # the rock cut under the grass on the downhill face
    r.poly([(24, 0), (38, -26), (56, -34), (70, -52), (88, -50), (x1 - 1, -62), (x1 + .5, -46), (x1 - 2.5, -28),
            (x1 + 2, 0)], "$rock")
    r.poly([(74, 0), (82, -22), (98, -30), (x1 - 2, -44), (x1 - 2.5, -28), (x1 + 2, 0)], "$rock.shade", stroke="none")
    for x, h, w in ((-22, 32, 18), (4, 40, 22)):
        r.poly(fir(x, -3, h, w, 3), "$tree", stroke="none")
    f = Frame(r, P["rail"], P["deg"])
    e0, e1 = (x0 + 3) / f.c, (x1 - 3) / f.c
    f.box(e0, 6, e1, 10, "$rock.light", stroke="none")
    n = 20
    for i in range(n):
        u = e0 + 6 + (e1 - e0 - 12) * i / (n - 1)
        f.box(u - 3, 3.4, u + 3, 8, "$wood", stroke="none")
    f.box(e0, 0, e1, 3.6, "$metal")
    r.draw("front")
    m = [(-95, 0), (-84, -22), (-70, -44), (-52, -66), (-36, -80), (34, -84), (52, -68), (68, -48), (84, -24), (95, 0)]
    r.poly(fillet(m, 3, n=2), "$grass")
    put(r, [(56, 0), (62, -26), (74, -44), (110, -60), (110, 0)], convex(m), "$rock", stroke="none")
    for y in (-5, -14, -23, -31, -39, -46):
        w = 28 + y * 0.14
        r.rect(-w, y - 2, 2 * w, 4, "$wood", stroke="none")
    for s in (-1, 1):
        r.poly([(s * 21 - 1.8, -1), (s * 14 - 1.4, -80), (s * 14 + 1.4, -80), (s * 21 + 1.8, -1)], "$metal",
               stroke="none")
    r.poly([(-2.4, -1), (-1.6, -80), (1.6, -80), (2.4, -1)], "$steel", stroke="none")
    for x, h, w in ((-62, 38, 21), (52, 36, 20)):
        r.poly(fir(x, -4, h, w, 3), "$tree", stroke="none")
    r.draw("gone").draw("gone@front").draw()
    part(r, J, "peak")

    def peak(cx, left, right):
        pts = [(cx + left, -20), (cx - 46, py + 78), (cx - 34, py + 52), (cx - 26, py + 46), (cx - 12, py + 16),
               (cx - 5, py + 9), (cx, py), (cx + 7, py + 9), (cx + 13, py + 12), (cx + 24, py + 36),
               (cx + 34, py + 44), (cx + right - 6, py + 84), (cx + right, py + 104), (cx + right, -20)]
        face = pts[6:] + [(cx + 22, -20), (cx + 12, py + 96), (cx + 18, py + 70), (cx + 4, py + 44),
                          (cx + 7, py + 26)]
        cap = pts[2:11] + [(cx + 26, py + 50), (cx + 20, py + 40), (cx + 12, py + 58), (cx + 4, py + 42),
                           (cx - 6, py + 54), (cx - 13, py + 42), (cx - 24, py + 62)]
        dark = [(cx, py + 2), (cx + 6.5, py + 10), (cx + 12, py + 13), (cx + 23, py + 37), (cx + 32, py + 44),
                (cx + 26, py + 49), (cx + 20, py + 39), (cx + 12, py + 56), (cx + 5, py + 42), (cx + 7, py + 26)]
        pro_peak(r, pts, face, cap, dark)
    peak(px, -92, 53)
    r.draw("front")
    peak(10, -86, 64)
    r.draw("gone").draw("gone@front").draw()
    part(r, J, "body")
    hl = P["hl"]
    car = fillet(car_hull(P), [7, 7, 3, 2, 2, 3], n=3)
    f.poly(car, "$body")
    f.poly(clip(car, [(-hl - 9, P["roof"] - 9), (hl + 9, P["roof"] - 9), (hl + 9, P["band"]), (-hl - 9, P["band"])]),
           "$roof")
    f.box(-hl + 1, P["sk"] - 7, hl - 1, P["sk"] - 1, "$body.shade", stroke="none")
    f.box(-hl + 1, P["wb"] + 5, hl - 1, P["wb"] + 8.5, "$roof", stroke="none")
    f.box(-hl + 14, P["roof"] + 2.2, 6, P["roof"] + 5.2, "$roof.light", 1.4, stroke="none")
    for a, b in panes(P):
        f.box(a, P["wt"], b, P["wb"], "$window", 2)
        f.poly([(a + 2.5, P["wt"] + 2.5), (a + 7.5, P["wt"] + 2.5), (a + 5.5, P["wb"] - 5), (a + 2.5, P["wb"] - 5)],
               "$window.light", stroke="none")
    d0, d1 = P["dx"] - P["dw"] / 2, P["dx"] + P["dw"] / 2
    f.box(d0, P["wt"] - 2, d1, P["sk"] - 2, "$dark", 1.5, stroke="none")
    f.box(hl - 9, P["wb"] + 11, hl - 2.5, P["wb"] + 17, "$lamp", 2)
    fw = P["fw"]
    r.draw("front")
    g = Frame(r, P["rail"], 0)
    fh = fillet([(-fw + 4, P["roof"]), (fw - 4, P["roof"]), (fw, P["wb"] + 4), (fw, P["sk"]), (-fw, P["sk"]),
                 (-fw, P["wb"] + 4)], [6, 6, 2, 2, 2, 2], n=3)
    g.poly(fh, "$body")
    g.poly(clip(fh, [(-60, P["roof"] - 9), (60, P["roof"] - 9), (60, P["band"]), (-60, P["band"])]), "$roof")
    g.box(-fw + 1, P["sk"] - 7, fw - 1, P["sk"] - 1, "$body.shade", stroke="none")
    g.box(-fw + 1, P["wb"] + 5, fw - 1, P["wb"] + 8.5, "$roof", stroke="none")
    for a, b in ((-fw + 6, -1.5), (1.5, fw - 6)):
        g.box(a, P["wt"], b, P["wb"], "$window", 2)
    g.poly([(-fw + 9, P["wt"] + 2.5), (-fw + 15, P["wt"] + 2.5), (-fw + 12.5, P["wb"] - 5), (-fw + 9, P["wb"] - 5)],
           "$window.light", stroke="none")
    for s in (-1, 1):
        g.box(s * (fw - 9) - 3.8, P["wb"] + 10.5, s * (fw - 9) + 3.8, P["wb"] + 16, "$lamp", 2)
    r.draw()
    part(r, J, "frame")
    f.poly([(-hl + 6, -14), (hl - 1, -14), (hl + 6, -3), (hl - 8, -3), (hl - 13, -7), (-hl + 6, -7)], "$metal")
    r.draw("front")
    g.poly([(-fw + 5, -14), (fw - 5, -14), (fw, -3), (0, -6), (-fw, -3)], "$metal")
    r.draw()
    part(r, J, "door")
    f.box(d0 - .5, P["wt"] - 2.5, d1 + .5, P["sk"] - 2, "$leaf", 1.5)
    f.box(d0 + 3, P["wt"] + 1, d1 - 3, P["wb"] + 1, "$window", 1.5)
    r.draw("front").draw()
    for k in (1, 2):
        x, y = J[f"wheel_{k}"]
        R = P["R"]
        part(r, J, f"wheel_{k}")
        r.circle(x, y, R, "$steel")
        r.circle(x, y, R * 0.66, "$metal")
        for i in range(3):
            a = -math.pi / 2 + i * math.pi * 2 / 3
            r.circle(x + R * .4 * math.cos(a), y + R * .4 * math.sin(a), 1.5, "$steel", stroke="none")
        s = -1 if k == 1 else 1
        r.draw("front")
        g.box(s * (fw - 10) - 4, -16, s * (fw - 10) + 4, 0, "$steel", 1.5)
        r.draw()
    part(r, J, "wheel_3")
    r.poly(cog(J["wheel_3"], P["cog"] - 1.5, 3.4, 10), "$gold")
    r.circle(*J["wheel_3"], 2.6, "$steel", stroke="none")
    r.draw("front").draw()


COLOURS = {
    "rounded": {"body": "#e8443a", "roof": "#fff3dc", "window": "#bfe3ff", "leaf": "#e8443a", "metal": "#9aa3ad",
                "steel": "#5b626e", "dark": "#5b626e", "gold": "#ffd23f", "lamp": "#ffd23f", "rock": "#9aa3ad",
                "snow": "#ffffff", "grass": "#5cc46a", "tree": "#2f8f4a", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "roof": "#fff3dc", "window": "#bfe3ff", "leaf": "#e8443a", "metal": "#9aa3ad",
               "steel": "#5b626e", "dark": "#5b626e", "gold": "#ffd23f", "lamp": "#ffd23f", "rock": "#9aa3ad",
               "snow": "#ffffff", "grass": "#5cc46a", "tree": "#2f8f4a", "wood": "#5b626e", "line": "#8f2a22"},
    "professional": {"body": "#c94a3f", "roof": "#f8efdc", "window": "#b9d6ee", "leaf": "#c94a3f",
                     "metal": "#9b9ea3", "steel": "#555a63", "dark": "#555a63", "gold": "#e2b843",
                     "lamp": "#e2b843", "rock": "#9b9ea3", "snow": "#ffffff", "grass": "#6aa765", "tree": "#3f7d4a",
                     "wood": "#555a63", "line": "#541d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def poses(P, front=False):
    """Every state's pose: where the car stands on the slope (or level on the ground), its wheels and its door."""
    a = math.radians(P["deg"])
    rx, ry = P["rail"]
    shown = "front" if front else "plain"

    def at(slide, door=0.0, level=False):
        turn = math.degrees(slide / P["R"])
        cturn = math.degrees(slide / P["cog"])
        x, y = (-rx, -ry) if level else (0.0 if front else slide * math.cos(a), -slide * math.sin(a))
        ground = "gone" if level else shown
        gone = {"swap": ground, **({"fade": True} if level else {})}
        return {"hill": dict(gone), "peak": dict(gone),
                "body": {"x": in_px(round(x, 2)), "y": in_px(round(y, 2)),
                         "rotate": P["deg"] if level and not front else 0},
                "wheel_1": {"rotate": round(turn, 1)}, "wheel_2": {"rotate": round(turn, 1)},
                "wheel_3": {"rotate": round(cturn, 1)},
                "door": {"x": in_px(round(door * math.cos(a), 2)), "y": in_px(round(-door * math.sin(a), 2))}}
    s = P["slide"]
    if front:
        s_door = 0.0
    else:
        s_door = P["dw"] + 1
    return {"climbing": at(0), "valley": at(-s), "boarding": at(-s, s_door), "summit": at(s), "ground": at(0, 0, True)}


def build(style: str) -> Rig:
    """One style: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    r = Rig("Mountain railway", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, joints(P), P)
    for pid in ("hill", "peak"):
        r.mark(pid, still="place")
    r.view("side", {})
    r.view("front", {pid: {"swap": "front"} for pid in SKELETON})
    for name, pose in poses(P).items():
        r.state(name, pose)
    for name, pose in poses(P, front=True).items():
        for pid in SKELETON:
            pose.setdefault(pid, {})["swap"] = pose.get(pid, {}).get("swap", "front")
        if name != "ground":
            for k in (1, 2, 3):
                pose[f"wheel_{k}"]["rotate"] = 0
        r.state(f"{name}@front", pose)
    r.data["description"] = (
        f"{style.capitalize()} mountain railway: a short red rack railcar (cream roof, big windows, a cogwheel "
        "between its wheels, a snowplough) climbing to the right on a sloping rack track over a green ridge with fir "
        "trees, a grey snow-capped peak behind; side view facing right, front view. States: climbing (rest, half way "
        "up), valley (at the lower end), boarding (lower end, door open), summit (at the upper end): the car rolls "
        "along the slope between them. ground = the car alone, level on its wheels, no mountain: use it to travel "
        "across a scene or on a railway track (drive plays there).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I4",
                                                  "mountain_railway"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mountain_railway-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
