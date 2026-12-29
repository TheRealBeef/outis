#!/usr/bin/env python3
"""Light rail vehicle in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the two low-floor sections, raked cabs at both ends, front to the right) + bellows (the
  dark joint between the sections) + wheel_1 .. wheel_4 (rear and front bogie in the skirt cut-outs, joints at the
  axles) + door / door_2 (rear doorway's leaves) + door_3 / door_4 (front doorway's leaves) + pantograph (joint at
  its base) + roof_unit;
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states (off, on, open).

    python scripts/dev/assets/items/light_rail.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/light_rail.py --style simple --save

Rig coords: y down, rail top at y 0, x 0 under the bellows; light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, shade_split, spline, thick, in_px  # noqa: E402

META = dict(id="light_rail", name="light rail", emoji="1F688", group="travel_places", subgroup="transport-ground",
            tags=["light rail", "metro", "tram", "city rail", "rail", "vehicle", "transport", "commute"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 390, "w": 1350, "d": 265}, drawn="side",
            main="body", tier=2, aliases=["light rail vehicle", "city tram", "low-floor tram", "light metro"])

SKELETON = {"body": (None, 0, "body"), "bellows": ("body", -1, None), "roof_unit": ("body", -2, None),
            "pantograph": ("body", -2, None),
            "wheel_1": ("body", 2, "wheel_1"), "wheel_2": ("body", 2, "wheel_2"),
            "wheel_3": ("body", 2, "wheel_3"), "wheel_4": ("body", 2, "wheel_4"),
            "door": ("body", 1, "door"), "door_2": ("body", 1, None),
            "door_3": ("body", 1, None), "door_4": ("body", 1, None)}

# rig px: hl = half length, top / sk = roof / skirt bottom, g = half gap at the bellows, rk = how far the roof stops
# short of the nose, kn = nose tip height, wt / wb = glass ribbon, rb = roof band's lower edge, R = wheel radius,
# bc = bogie centre |x|, ws = half wheel spacing, dc / dw = doorway centre |x| / leaf width, px / pt = pantograph
# x / top, fw = front-view half width
PROPS = {
    "rounded": {"hl": 196, "top": -106, "sk": -14, "g": 9, "rk": 48, "kn": -46, "wt": -88, "wb": -54, "rb": -94,
                "R": 13, "bc": 138, "ws": 19, "dc": 67, "dw": 19, "px": -74, "pt": -134, "fw": 46},
    "simple": {"hl": 202, "top": -106, "sk": -12, "g": 8, "rk": 46, "kn": -46, "wt": -89, "wb": -56, "rb": -95,
               "R": 12, "bc": 142, "ws": 18, "dc": 66, "dw": 18, "px": -78, "pt": -136, "fw": 45},
    "professional": {"hl": 212, "top": -104, "sk": -10, "g": 7, "rk": 52, "kn": -40, "wt": -88, "wb": -56,
                     "rb": -95, "R": 10, "bc": 146, "ws": 17, "dc": 68, "dw": 17, "px": -82, "pt": -134, "fw": 44},
}
OPEN_SLIDE = 0.92


def joints(P):
    R, bc, ws, dc, dw = P["R"], P["bc"], P["ws"], P["dc"], P["dw"]
    y = (P["wt"] + P["sk"]) / 2
    return {"body": (0.0, 0.0), "bellows": (0.0, y), "roof_unit": (P["dc"] + 14, P["top"]),
            "pantograph": (P["px"], P["top"]),
            "wheel_1": (-bc - ws, -R), "wheel_2": (-bc + ws, -R), "wheel_3": (bc - ws, -R), "wheel_4": (bc + ws, -R),
            "door": (-dc - dw / 2, y), "door_2": (-dc + dw / 2, y),
            "door_3": (dc - dw / 2, y), "door_4": (dc + dw / 2, y)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(pts):
    return [(-x, y) for x, y in pts][::-1]


def end_x(hull, y):
    """The nose's x at height y on the front section's outline."""
    xs = []
    for (x0, y0), (x1, y1) in zip(hull, list(hull[1:]) + [hull[0]]):
        if (y0 - y) * (y1 - y) <= 0 and y0 != y1:
            xs.append(x0 + (x1 - x0) * (y - y0) / (y1 - y0))
    return max(xs)


def slab(hull, x0, y0, y1, inset):
    """A level band from x0 to the nose, its end following the slope ``inset`` px inside it."""
    n = 5
    ys = [y0 + (y1 - y0) * i / n for i in range(n + 1)]
    return [(x0, y0)] + [(end_x(hull, y) - inset, y) for y in ys] + [(x0, y1)]


def panes(P, gap):
    """Side panes (x0, x1) of the front section: bellows to door, door to cab."""
    dl, dr = P["dc"] - P["dw"] - gap, P["dc"] + P["dw"] + gap
    cab = P["hl"] - P["rk"] - 4
    return [(P["g"] + 8, dl), (dr, cab - gap)], cab


def doorway(P):
    return P["dc"] - P["dw"], P["wt"] - 3, 2 * P["dw"], P["sk"] - 4 - (P["wt"] - 3)


def leaves(P):
    """(part id, left x) of the four door leaves."""
    dc, dw = P["dc"], P["dw"]
    return [("door", -dc - dw), ("door_2", -dc), ("door_3", dc - dw), ("door_4", dc)]


def arch(P, s, up, slope):
    """The skirt cut-out over one bogie."""
    x, w = s * P["bc"], P["ws"] + P["R"] + 4
    return [(x - w, P["sk"]), (x - w + slope, P["sk"] - up), (x + w - slope, P["sk"] - up), (x + w, P["sk"])]


def pant_arm(P):
    x, top, pt = P["px"], P["top"], P["pt"]
    return [(x - 8, top - 2), (x + 20, top - (top - pt) * 0.45), (x - 6, pt + 2)]


def window_box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# --- rounded -------------------------------------------------------------------------------------------------------

def draw_rounded(r, J, P):
    hl, top, sk, g, wt, wb, R, fw = (P[k] for k in ("hl", "top", "sk", "g", "wt", "wb", "R", "fw"))
    h = even(fillet([(g, top), (hl - P["rk"], top), (hl, P["kn"]), (hl - 2, sk), (g, sk)], [7, 34, 26, 14, 7]), 3)
    part(r, J, "roof_unit").rrect(J["roof_unit"][0] - 32, top - 9, 64, 18, 8, "$roof")
    r.draw("front").draw()
    part(r, J, "pantograph")
    a = pant_arm(P)
    r.capsule(a[0], a[2], 5, fill="$metal").capsule((P["px"] - 24, P["pt"]), (P["px"] + 16, P["pt"]), 5, fill="$metal")
    r.rrect(P["px"] - 22, top - 7, 34, 12, 6, "$metal")
    r.draw("front")
    for s in (-1, 1):
        r.capsule((s * 10, top - 2), (s * 17, P["pt"] + 2), 5, fill="$metal")
    r.capsule((-27, P["pt"]), (27, P["pt"]), 5, fill="$metal").draw()
    part(r, J, "bellows").rrect(-g - 6, top + 5, 2 * g + 12, sk - top - 9, 4, "$bellows")
    r.rrect(-3, top + 10, 6, sk - top - 20, 3, "$bellows.shade", stroke="none")
    r.draw("front").draw()

    part(r, J, "body")
    for hull, m in ((mirror(h), mirror), (h, list)):
        r.poly(hull, "$body", smooth=True)
        r.poly(clip(hull, window_box(-hl - 5, top - 5, hl + 5, P["rb"])), "$roof", stroke="none")
        r.poly(clip(hull, window_box(-hl - 5, sk - 10.5, hl + 5, sk + 5)), "$body.shade", stroke="none")
        r.poly(m(fillet(slab(h, g + 5, wt - 3, wb + 3, 6), [8, 3, 0, 0, 0, 0, 8, 8])), "$dark", stroke="none")
    side, cab = panes(P, 6)
    for x0, x1 in side:
        for a in (x0, -x1):
            r.rrect(a, wt + 2, x1 - x0, wb - wt - 4, 7, "$window", stroke="none")
    scr = fillet(slab(h, cab, wt + 2, wb - 2, 11), [6, 3, 0, 0, 0, 0, 6, 6])
    r.poly(scr, "$window", stroke="none").poly(mirror(scr), "$window", stroke="none")
    x, y, w, dh = doorway(P)
    for s in (1, -1):
        r.rrect(x if s > 0 else -x - w, y, w, dh, 6, "$dark", stroke="none")
        r.poly(even(fillet(arch(P, s, 17, 5), [0, 12, 12, 0]), 3), "$dark", stroke="none")
    r.ellipse(hl - 12, -36, 6.5, 6, "$lamp", stroke="none").ellipse(-hl + 12, -36, 5.5, 6, "$tail", stroke="none")

    r.draw("front")
    f = even(fillet([(-fw, sk), (-fw, -52), (-fw + 9, top), (fw - 9, top), (fw, -52), (fw, sk)],
                    [14, 26, 20, 20, 26, 14]), 3)
    r.poly(f, "$body", smooth=True)
    r.poly(clip(f, window_box(-fw - 5, top - 5, fw + 5, P["rb"])), "$roof", stroke="none")
    r.poly(clip(f, window_box(-fw - 5, sk - 10.5, fw + 5, sk + 5)), "$body.shade", stroke="none")
    r.poly(even(fillet([(-fw + 12, wt - 3), (fw - 12, wt - 3), (fw - 7, wb + 5), (-fw + 7, wb + 5)], 10), 3), "$dark",
           smooth=True, stroke="none")
    r.poly(even(fillet([(-fw + 17, wt + 3), (fw - 17, wt + 3), (fw - 13, wb), (-fw + 13, wb)], 7), 3), "$window",
           smooth=True, stroke="none")
    for s in (-1, 1):
        r.ellipse(s * (fw - 14), -36, 7, 6, "$lamp", stroke="none")
    r.draw()

    for pid, x0 in leaves(P):
        part(r, J, pid).rrect(x0 + 0.8, y, P["dw"] - 1.6, dh, 5, "$door", stroke="none")
        r.rrect(x0 + 4, y + 5, P["dw"] - 8, 30, 5, "$window", stroke="none")
        r.draw("front").draw()
    for k in range(1, 5):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.56, "$metal", stroke="none")
        r.rrect(wx - R * 0.56, wy - 2, R * 1.12, 4, 2, "$tyre", stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rrect((-1 if k == 1 else 1) * (fw - 15) - 7, -20, 14, 20, 5, "$tyre")
        r.draw()


# --- simple --------------------------------------------------------------------------------------------------------

def draw_simple(r, J, P):
    hl, top, sk, g, wt, wb, R, fw = (P[k] for k in ("hl", "top", "sk", "g", "wt", "wb", "R", "fw"))
    h = fillet([(g, top), (hl - P["rk"], top), (hl - 14, -72), (hl, P["kn"]), (hl - 5, sk), (g, sk)],
               [2, 5, 4, 5, 3, 2], n=2)
    x = J["roof_unit"][0]
    part(r, J, "roof_unit").poly([(x - 34, top + 3), (x - 28, top - 9), (x + 28, top - 9), (x + 34, top + 3)], "$roof")
    r.draw("front").draw()
    part(r, J, "pantograph").poly(thick(pant_arm(P), 4.6, join="mitre", cap="butt"), "$metal")
    r.rect(P["px"] - 25, P["pt"] - 3, 40, 6, "$metal", r=0.8).rect(P["px"] - 20, top - 6, 32, 9, "$metal", r=1)
    r.draw("front")
    mid = (top + P["pt"]) / 2
    for s in (-1, 1):
        r.poly(thick([(s * 11, top - 2), (s * 19, mid), (s * 4, P["pt"] + 1)], 4.6, join="mitre", cap="butt"), "$metal")
    r.rect(-25, P["pt"] - 3, 50, 6, "$metal", r=0.8).draw()
    part(r, J, "bellows").rect(-g - 5, top + 4, 2 * g + 10, sk - top - 7, "$bellows", r=1)
    r.rect(-5.2, top + 4, 10.4, sk - top - 7, "$bellows.shade", stroke="none")
    r.draw("front").draw()

    part(r, J, "body")
    for hull, m, cut in ((mirror(h), mirror, ((-hl * 0.62, sk), (-g, -44))), (h, list, ((g + 24, sk), (hl, -46)))):
        r.poly(hull, "$body")
        r.poly(clip(hull, window_box(-hl - 5, top - 5, hl + 5, P["rb"])), "$roof", stroke="none")
        dark = shade_split(hull, *cut, least=6)[1]
        if dark:
            r.poly(dark, "$body.shade", stroke="none")
        r.poly(m(slab(h, g + 4, wt - 3, wb + 3, 5)), "$dark", stroke="none")
    side, cab = panes(P, 5)
    for x0, x1 in side:
        for a in (x0, -x1):
            r.rect(a, wt + 2, x1 - x0, wb - wt - 4, "$window", r=2, stroke="none")
    scr = slab(h, cab, wt + 2, wb - 2, 10)
    r.poly(scr, "$window", stroke="none").poly(mirror(scr), "$window", stroke="none")
    x, y, w, dh = doorway(P)
    for s in (1, -1):
        r.rect(x if s > 0 else -x - w, y, w, dh, "$dark", r=1, stroke="none")
        r.poly(arch(P, s, 16, 9), "$dark", stroke="none")
    r.poly([(hl - 20, -42), (hl - 6, -42), (hl - 7, -31), (hl - 17, -31)], "$lamp", stroke="none")
    r.poly([(-hl + 18, -42), (-hl + 6, -42), (-hl + 7, -31), (-hl + 17, -31)], "$tail", stroke="none")

    r.draw("front")
    f = fillet([(-fw + 3, sk), (-fw, -50), (-fw + 9, top), (fw - 9, top), (fw, -50), (fw - 3, sk)],
               [3, 4, 5, 5, 4, 3], n=2)
    r.poly(f, "$body")
    r.poly(clip(f, window_box(-fw - 5, top - 5, fw + 5, P["rb"])), "$roof", stroke="none")
    dark = shade_split(f, (-fw * 0.2, sk), (fw, -46), least=6)[1]
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.poly([(-fw + 12, wt - 3), (fw - 12, wt - 3), (fw - 7, wb + 1), (fw - 16, wb + 8), (-fw + 16, wb + 8),
            (-fw + 7, wb + 1)], "$dark", stroke="none")
    r.poly([(-fw + 16, wt + 2), (fw - 16, wt + 2), (fw - 12, wb - 1), (fw - 18, wb + 3), (-fw + 18, wb + 3),
            (-fw + 12, wb - 1)], "$window", stroke="none")
    for s in (-1, 1):
        r.poly([(s * (fw - 6), -41), (s * (fw - 19), -37), (s * (fw - 17), -28), (s * (fw - 7), -31)], "$lamp",
               stroke="none")
    r.draw()

    for pid, x0 in leaves(P):
        part(r, J, pid).rect(x0 + 0.7, y, P["dw"] - 1.4, dh, "$door", r=1, stroke="none")
        r.rect(x0 + 4, y + 5, P["dw"] - 8, 30, "$window", r=1.5, stroke="none")
        r.draw("front").draw()
    for k in range(1, 5):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        q = R * 0.6
        r.poly([(wx - q, wy), (wx, wy - q), (wx + q, wy), (wx, wy + q)], "$metal", stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rect((-1 if k == 1 else 1) * (fw - 15) - 6, -18, 12, 18, "$tyre", r=1.5)
        r.draw()


# --- professional --------------------------------------------------------------------------------------------------

def draw_professional(r, J, P):
    hl, top, sk, g, wt, wb, R, fw = (P[k] for k in ("hl", "top", "sk", "g", "wt", "wb", "R", "fw"))
    nose = spline([(hl - P["rk"] - 12, top), (hl - P["rk"] + 14, top + 5), (hl - 18, -74), (hl - 3, -48), (hl, -30),
                   (hl - 5, sk)], per=6, closed=False)
    h = [(g, top)] + [tuple(p) for p in nose] + [(g, sk)]
    x = J["roof_unit"][0]
    part(r, J, "roof_unit").rrect(x - 38, top - 8, 76, 12, 3, "$roof")
    r.rect(x - 28, top - 5.5, 56, 5.5, "$roof.shade", stroke="none").draw("front").draw()
    part(r, J, "pantograph").poly(thick(pant_arm(P), 3.2, join="mitre", cap="butt"), "$metal")
    r.rect(P["px"] - 25, P["pt"] - 2, 38, 4, "$metal", r=1.5).rect(P["px"] - 20, top - 4, 32, 6, "$metal", r=1)
    r.draw("front")
    mid = (top + P["pt"]) / 2
    for s in (-1, 1):
        r.poly(thick([(s * 11, top - 2), (s * 19, mid), (s * 4, P["pt"] + 1)], 3.2, join="mitre", cap="butt"), "$metal")
    r.rect(-25, P["pt"] - 2, 50, 4, "$metal", r=1.5).draw()
    part(r, J, "bellows").rect(-g - 4, top + 3, 2 * g + 8, sk - top - 5, "$bellows", r=1)
    r.rect(-2.7, top + 4, 5.4, sk - top - 7, "$bellows.shade", stroke="none")
    r.draw("front").draw()

    part(r, J, "body")
    for hull, m in ((mirror(h), mirror), (h, list)):
        r.poly(hull, "$body")
        r.poly(clip(hull, window_box(-hl - 5, top - 5, hl + 5, P["rb"])), "$roof")
        r.poly(clip(hull, window_box(-hl - 5, sk - 8, hl + 5, sk + 5)), "$body.shade", stroke="none")
        r.poly(m(slab(h, g + 3, wt - 3, wb + 3, 3.5)), "$dark", stroke="none")
    side, cab = panes(P, 4)
    split = [side[0], (side[1][0], (side[1][0] + side[1][1]) / 2 - 2), ((side[1][0] + side[1][1]) / 2 + 2, side[1][1])]
    for x0, x1 in split:
        for a in (x0, -x1):
            r.rrect(a, wt + 1, x1 - x0, wb - wt - 2, 2, "$window", stroke="none")
            r.poly([(a + 3, wt + 4), (a + 9, wt + 4), (a + 6, wb - 5), (a + 3, wb - 5)], "$window.light", stroke="none")
    scr = slab(h, cab, wt + 1, wb - 1, 8)
    r.poly(scr, "$window", stroke="none").poly(mirror(scr), "$window", stroke="none")
    r.poly([(cab + 4, wt + 4), (cab + 12, wt + 4), (cab + 8, wb - 5), (cab + 4, wb - 5)], "$window.light",
           stroke="none")
    x, y, w, dh = doorway(P)
    for s in (1, -1):
        r.rect(x if s > 0 else -x - w, y, w, dh, "$dark", r=1, stroke="none")
        r.poly(fillet(arch(P, s, 13, 5), [0, 4, 4, 0]), "$dark", stroke="none")
    for hull in (mirror(h), h):
        r.poly(clip(hull, window_box(-P["dc"] - P["dw"] - 90, top + 2, P["hl"] - 60, top + 7.4)), "$roof.light",
               stroke="none")
    r.poly([(hl - 19, -39), (hl - 5, -42), (hl - 3.5, -34), (hl - 12, -33)], "$lamp")
    r.poly([(-hl + 13, -39), (-hl + 5, -42), (-hl + 3.5, -34), (-hl + 10, -33)], "$tail")

    r.draw("front")
    f = spline([(-fw + 3, sk), (-fw, -34), (-fw + 1, -58), (-fw + 8, top + 8), (-fw * 0.6, top + 1), (0, top),
                (fw * 0.6, top + 1), (fw - 8, top + 8), (fw - 1, -58), (fw, -34), (fw - 3, sk)], per=5, closed=False)
    r.poly(f, "$body")
    r.poly(clip(f, window_box(-fw - 5, top - 5, fw + 5, P["rb"] - 1)), "$roof")
    r.poly(clip(f, window_box(-fw - 5, sk - 8, fw + 5, sk + 5)), "$body.shade", stroke="none")
    r.poly(even(fillet([(-fw + 10, wt - 5), (fw - 10, wt - 5), (fw - 5, wb), (fw - 13, wb + 10), (-fw + 13, wb + 10),
                        (-fw + 5, wb)], [5, 5, 6, 8, 8, 6]), 3), "$dark", stroke="none")
    r.poly(fillet([(-fw + 14, wt + 5), (fw - 14, wt + 5), (fw - 10, wb), (fw - 15, wb + 6), (-fw + 15, wb + 6),
                   (-fw + 10, wb)], 3), "$window", stroke="none")
    r.rect(-16, wt - 3, 32, 5.6, "$lamp", r=1, stroke="none")
    r.poly([(-fw + 18, wt + 8), (-fw + 28, wt + 8), (-fw + 22, wb + 2), (-fw + 16, wb + 2)], "$window.light",
           stroke="none")
    for s in (-1, 1):
        r.poly([(s * (fw - 4), -39), (s * (fw - 17), -34), (s * (fw - 16), -28), (s * (fw - 4), -31)], "$lamp")
    r.draw()

    for pid, x0 in leaves(P):
        part(r, J, pid).rect(x0 + 0.5, y, P["dw"] - 1, dh, "$door", r=1)
        r.rrect(x0 + 3.5, y + 5, P["dw"] - 7, 36, 1.5, "$window")
        r.draw("front").draw()
    for k in range(1, 5):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.62, "$metal")
        r.rect(wx - 2.8, wy - 2.8, 5.6, 5.6, "$dark", stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rect((-1 if k == 1 else 1) * (fw - 14) - 4.5, -16, 9, 16, "$tyre", r=1.5)
        r.draw()


COLOURS = {
    "rounded": {"body": "#5cc46a", "roof": "#fff3dc", "window": "#bfe3ff", "dark": "#4a4f5a", "door": "#fff3dc",
                "metal": "#b8c4d2", "bellows": "#6b7380", "tyre": "#575d68",
                "lamp": "#ffd23f", "tail": "#e8443a", "line": "#1f4a24"},
    "simple": {"body": "#5cc46a", "roof": "#fff3dc", "window": "#bfe3ff", "dark": "#4a4f5a", "door": "#fff3dc",
               "metal": "#b8c4d2", "bellows": "#6b7380", "tyre": "#575d68",
               "lamp": "#ffd23f", "tail": "#e8443a", "line": "#34743e"},
    "professional": {"body": "#4e9a58", "roof": "#f8efdc", "window": "#b9d6ee", "dark": "#4e555f",
                     "door": "#f8efdc", "metal": "#9b9ea3", "bellows": "#6b7380", "tyre": "#555a63",
                     "lamp": "#fff0b0", "tail": "#c94a3f",
                     "line": "#1f4527"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = {"rounded": ("#ffd84a", 21), "simple": ("#ffcf3a", 18), "professional": ("#f2c94c", 14)}


def build(style: str) -> Rig:
    """One style of the light rail vehicle: shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Light rail", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.view("front", {pid: {"swap": "front"} for pid in SKELETON})
    slide = (P["dw"] - 1) * OPEN_SLIDE
    shut = {pid: {"x": 0} for pid, _ in leaves(P)}
    r.state("off", shut)
    r.state("on", shut)
    r.state("open", {pid: {"x": in_px(slide * (-1) ** (i + 1))} for i, (pid, _) in enumerate(leaves(P))})
    colour, rad = GLOW[style]
    r.glow((P["hl"] - 8, -36), rad, colour, states=("on",), rays=0, z=-5)
    r.glow((-P["hl"] + 8, -36), rad * 0.75, COLOURS[style]["tail"], states=("on",), rays=0, z=-5, pid="glow_2")
    r.beam((P["hl"] - 14, -36), 130, colour, width=(6, 28), angle=4)
    for i, s in enumerate((-1, 1)):
        pid = ("glow", "glow_2")[i]
        r.glow((s * (P["fw"] - 13), -35), 12, colour, states=("on",), rays=0, view="front", pid=pid)
        r.data["views"]["front"][pid]["z"] = 3
        r.data["states"]["on@front"][pid]["z"] = 3
        for st in ("off", "open"):
            r.data["states"].setdefault(f"{st}@front", dict(shut))[pid] = {"swap": "plain", "z": 3}
    r.data["description"] = (f"{style.capitalize()} light rail vehicle (modern low-floor city tram): two green "
                             "sections joined by a dark bellows, raked cabs at both ends, one dark glass ribbon with "
                             "pale blue panes, cream roof and double doors, pantograph, small wheels in skirt "
                             "cut-outs; side view facing right, front view; drives with rolling wheels; states off / "
                             "on (head and tail lamps lit and glowing) / open (both double doors slid apart).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "light_rail"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"light_rail-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
