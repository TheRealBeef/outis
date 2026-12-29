#!/usr/bin/env python3
"""monorail (a two-car straddle monorail on its raised concrete beam) in every style (rounded, simple,
professional) from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the two car hulls with skirts that straddle the beam, and the gangway between them) +
  underframe (the dark space behind the wheel arches) + wheel_1 .. wheel_4 (tyres rolling on the beam's top, rear to
  front, each joint at its axle) + door / door_2 (one sliding door per car over a dark doorway) + beam (the concrete
  guideway beam) + column_1 / column_2 (its columns);
- ``PROPS``: proportions per style (car and beam length, nose, windows, arches, doors, columns, front widths);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states.

    python scripts/dev/assets/items/monorail.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/monorail.py --style simple --save

States: ``off`` (the rest drawing), ``on`` (headlights glow), ``open`` (doors slid back), ``car`` (the train alone,
at its height above the ground, no beam) and ``track`` (the beam and columns alone). The beam belongs to the rig, so it
travels with a driving train: for a train passing along a still beam, lay ``track`` copies end to end across the
frame and drive one ``car`` copy in front of them, all at one size and ground line.

Rig coords: y down, ground at y 0, x 0 under the middle; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, in_px, shade_split, spline, split_pieces  # noqa: E402

META = dict(id="monorail", name="monorail", emoji="1F69D", group="travel_places", subgroup="transport-ground",
            tags=["monorail", "elevated train", "straddle monorail", "rail", "vehicle", "transport", "city",
                  "guideway"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 760, "w": 1520, "d": 310}, drawn="side",
            main="body", tier=2, aliases=["elevated railway", "straddle-beam train"])

SKELETON = {"body": (None, 0, "body"), "column_1": ("body", -6, None), "column_2": ("body", -6, None),
            "beam": ("body", -5, None), "underframe": ("body", -3, None),
            "wheel_1": ("body", -2, "wheel_1"), "wheel_2": ("body", -2, "wheel_2"),
            "wheel_3": ("body", -2, "wheel_3"), "wheel_4": ("body", -2, "wheel_4"),
            "door": ("body", 1, "door"), "door_2": ("body", 1, None)}
CAR = ("body", "underframe", "wheel_1", "wheel_2", "wheel_3", "wheel_4", "door", "door_2")
TRACK = ("beam", "column_1", "column_2")

# rig px: hl = half train length, g = half gangway width, T = roof, S = skirt bottom, bt / bb = beam top / bottom,
# bl = half beam length, R = wheel radius, wx = wheel |x| (inner, outer), aw / at = wheel arch half width / top, win =
# window top / bottom, band = stripe top / bottom, dx / dw = door centre |x| / width, cx / cw = column |x| / half
# width, hw = front half width, sl = half width of the skirt slot, bw = half beam width
PROPS = {
    "rounded": {"hl": 192, "g": 9, "T": -210, "S": -100, "bt": -112, "bb": -74, "bl": 204, "R": 15,
                "wx": (50, 138), "aw": 21, "at": -145, "win": (-194, -168), "band": (-161, -149), "dx": 88,
                "dw": 30, "cx": 112, "cw": 14, "hw": 45, "sl": 15, "bw": 16},
    "simple": {"hl": 194, "g": 8, "T": -208, "S": -100, "bt": -110, "bb": -76, "bl": 208, "R": 14,
               "wx": (48, 136), "aw": 19, "at": -141, "win": (-193, -166), "band": (-159, -148), "dx": 87,
               "dw": 28, "cx": 114, "cw": 13, "hw": 43, "sl": 13, "bw": 14},
    "professional": {"hl": 200, "g": 6, "T": -206, "S": -98, "bt": -108, "bb": -76, "bl": 212, "R": 12,
                     "wx": (45, 136), "aw": 16, "at": -135, "win": (-192, -164), "band": (-156.5, -150.5), "dx": 85,
                     "dw": 26, "cx": 118, "cw": 11, "hw": 42, "sl": 12, "bw": 13},
}


def joints(P):
    a, b = P["wx"]
    y = P["bt"] - P["R"]
    return {"body": (0.0, float(P["S"])), "underframe": (0.0, P["at"]), "beam": (0.0, P["bt"]),
            "column_1": (-P["cx"], 0.0), "column_2": (P["cx"], 0.0),
            "wheel_1": (-b, y), "wheel_2": (-a, y), "wheel_3": (a, y), "wheel_4": (b, y),
            "door": (-P["dx"], P["win"][0]), "door_2": (P["dx"], P["win"][0])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def flip(pts):
    return [(-x, y) for x, y in reversed(pts)]


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def skirt_edge(P, arch):
    """The front car's lower edge, right to left, with its two wheel arches (``arch(cx)``: the notch's points)."""
    a, b = P["wx"]
    return [*arch(b), *arch(a), (P["g"], P["S"])]


def cut(hull, window):
    """A flat face of a hull inside a convex window, one piece per closed area."""
    return split_pieces(clip(hull, window))


def lay(r, hull, window, fill, **kw):
    for pc in cut(hull, window):
        r.poly(pc, fill, **{"stroke": "none", **kw})


def door_box(P, s):
    return s * P["dx"] - P["dw"] / 2, P["win"][0] - 3, P["dw"], P["at"] - P["win"][0] + 2


def panes(P, gap, end):
    """Side windows of the front car (x0, x1), the door between them; ``end`` = where the windscreen starts."""
    d0, d1 = P["dx"] - P["dw"] / 2 - gap, P["dx"] + P["dw"] / 2 + gap
    return [(P["g"] + gap + 3, d0), (d1, end - gap)]


# ── rounded ───────────────────────────────────────────────────────────────
def draw_rounded(r, J, P):
    T, S, R, g, hl = P["T"], P["S"], P["R"], P["g"], P["hl"]
    for k, s in ((1, -1), (2, 1)):
        x = s * P["cx"]
        part(r, J, f"column_{k}")
        r.rrect(x - P["cw"], P["bb"] - 8, 2 * P["cw"], -P["bb"] + 8, 7, "$beam")
        r.rrect(x - P["cw"] - 9, P["bb"] - 10, 2 * P["cw"] + 18, 22, 10, "$beam")
        r.rrect(x + 3, P["bb"] + 12, P["cw"] - 3, -P["bb"] - 18, 5, "$beam.shade", stroke="none")
        r.draw("front")
        if k == 2:
            y = P["bb"] - 10
            r.rrect(-19, y + 2, 38, -y - 2, 7, "$beam")
            r.rrect(-31, y, 62, 22, 10, "$beam")
            r.rrect(5, P["bb"] + 12, 14, -P["bb"] - 18, 5, "$beam.shade", stroke="none")
        r.draw()
    part(r, J, "beam")
    r.rrect(-P["bl"], P["bt"], 2 * P["bl"], P["bb"] - P["bt"], 9, "$beam")
    r.rrect(-P["bl"] + 4, P["bb"] - 13, 2 * P["bl"] - 8, 11, 5, "$beam.shade", stroke="none")
    r.draw("front").rrect(-P["bw"], P["bt"], 2 * P["bw"], P["bb"] - P["bt"], 6, "$beam").draw()
    part(r, J, "underframe")
    r.rrect(-hl + 34, P["at"] - 6, 2 * hl - 68, P["bt"] - P["at"] + 2, 6, "$dark", stroke="none")
    r.draw("front").rrect(-P["sl"] - 4, P["at"] - 6, 2 * P["sl"] + 8, 30, 5, "$dark", stroke="none").draw()
    for k in range(1, 5):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre", stroke="none")
        tri = [(wx + R * 0.68 * math.cos(a), wy + R * 0.68 * math.sin(a)) for a in (-math.pi / 2, math.pi / 6,
                                                                               math.pi * 5 / 6)]
        r.poly(even(fillet(tri, 4), 2), "$hub", smooth=True, stroke="none")
        r.draw("front")
        if k == 4:
            r.rrect(-10, P["bt"] - 2 * R, 20, 2 * R, 7, "$tyre", stroke="none")
        r.draw()

    def arch(cx):
        aw, at = P["aw"], P["at"]
        return [(cx + aw, S), (cx + aw, at), (cx - aw, at), (cx - aw, S)]
    pts = [(g, S), (g, T), (hl - 56, T), (hl, -156), (hl - 6, S), *skirt_edge(P, arch)[:-1]]
    rad = [4, 12, 40, 24, 12] + [6, 18, 18, 6] * 2
    car = even(fillet(pts, rad), 3)
    part(r, J, "body")
    for h in (flip(car), car):
        r.poly(h, "$body", smooth=True)
    r.rrect(-g - 3, T + 12, 2 * g + 6, S - T - 18, 5, "$dark", stroke="none")
    r.rrect(-g - 3, T + 12, 2 * g + 6, S - T - 18, 5, "$gang")
    end = hl - 54
    for s, h in ((-1, flip(car)), (1, car)):
        lay(r, h, box(-hl - 4, S - 10.5, hl + 4, S + 3), "$body.shade")
        lay(r, h, box(-hl - 4, P["band"][0], hl + 4, P["band"][1]), "$band")
        for a, b in panes(P, 8, end):
            x0 = a if s > 0 else -b
            r.rrect(x0, P["win"][0], b - a, P["win"][1] - P["win"][0], 8, "$window", stroke="none")
        ws = [(end, P["win"][0]), (hl - 44, P["win"][0]), (hl - 19, P["win"][1]), (end, P["win"][1])]
        ws = even(fillet(ws if s > 0 else flip(ws), 6), 3)
        r.poly(ws, "$window", smooth=True, stroke="none")
        x, y, w, hh = door_box(P, s)
        r.rrect(x, y, w, hh, 6, "$dark", stroke="none")
    r.ellipse(hl - 13, -138, 7, 6, "$lamp", stroke="none")
    r.ellipse(-hl + 13, -138, 6, 6, "$tail", stroke="none")
    r.draw("front")
    hw, sl = P["hw"], P["sl"]
    fpts = [(-hw + 4, T), (hw - 4, T), (hw, S), (sl, S), (sl, P["bt"] - 18), (-sl, P["bt"] - 18), (-sl, S), (-hw, S)]
    fh = even(fillet(fpts, [24, 24, 11, 5, 5, 5, 5, 11]), 3)
    r.poly(fh, "$body", smooth=True)
    lay(r, fh, box(-hw - 4, S - 9, hw + 4, S + 3), "$body.shade")
    lay(r, fh, box(-hw - 4, P["band"][0], hw + 4, P["band"][1]), "$band")
    r.rrect(-hw + 12, P["win"][0], 2 * hw - 24, P["win"][1] - P["win"][0] + 2, 11, "$window", stroke="none")
    for s in (-1, 1):
        r.circle(s * (hw - 14), -138, 7, "$lamp", stroke="none")
    r.draw()
    for pid, s in (("door", -1), ("door_2", 1)):
        x, y, w, hh = door_box(P, s)
        part(r, J, pid).rrect(x, y, w, hh, 6, "$door", stroke="none")
        r.rrect(x + 7, y + 6, w - 14, 20, 5, "$window", stroke="none")
        r.draw("front").draw()


# ── simple ────────────────────────────────────────────────────────────────
def draw_simple(r, J, P):
    T, S, R, g, hl = P["T"], P["S"], P["R"], P["g"], P["hl"]
    for k, s in ((1, -1), (2, 1)):
        x, cw, bb = s * P["cx"], P["cw"], P["bb"]
        part(r, J, f"column_{k}")

        def column(cx, half, top):
            r.poly([(cx - top, bb - 6), (cx + top, bb - 6), (cx + top, bb + 5), (cx + half, bb + 19), (cx + half + 2, 0),
                    (cx - half - 2, 0), (cx - half, bb + 19), (cx - top, bb + 5)], "$beam")
            r.poly([(cx + 2, bb + 1), (cx + top - 1, bb + 1), (cx + top - 1, bb + 5), (cx + half - 1, bb + 19),
                    (cx + half + 1, -1), (cx + 2, -1)], "$beam.shade", stroke="none")
        column(x, cw, cw + 11)
        r.draw("front")
        if k == 2:
            column(0, 15, 27)
        r.draw()
    part(r, J, "beam")
    r.rect(-P["bl"], P["bt"], 2 * P["bl"], P["bb"] - P["bt"], "$beam", r=2)
    r.rect(-P["bl"] + 1, P["bb"] - 12, 2 * P["bl"] - 2, 11, "$beam.shade", stroke="none")
    r.draw("front").rect(-P["bw"], P["bt"], 2 * P["bw"], P["bb"] - P["bt"], "$beam", r=2).draw()
    part(r, J, "underframe")
    r.rect(-hl + 36, P["at"] - 6, 2 * hl - 72, P["bt"] - P["at"] + 2, "$dark", stroke="none")
    r.draw("front").rect(-P["sl"] - 4, P["at"] - 6, 2 * P["sl"] + 8, 26, "$dark", stroke="none").draw()
    for k in range(1, 5):
        wx, wy = J[f"wheel_{k}"]
        q = R * 0.55
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre", stroke="none")
        r.poly([(wx - q, wy - q), (wx + q, wy - q), (wx + q, wy + q), (wx - q, wy + q)], "$hub", stroke="none")
        r.draw("front")
        if k == 4:
            r.rect(-9, P["bt"] - 2 * R, 18, 2 * R, "$tyre", r=2, stroke="none")
        r.draw()

    def arch(cx):
        aw, at = P["aw"], P["at"]
        return [(cx + aw + 5, S), (cx + aw, at + 9), (cx + aw - 9, at), (cx - aw + 9, at), (cx - aw, at + 9),
                (cx - aw - 5, S)]
    pts = [(g, S), (g, T), (hl - 58, T), (hl - 26, -188), (hl, -150), (hl, -128), (hl - 12, S),
           *skirt_edge(P, arch)[:-1]]
    car = fillet(pts, [2, 3, 6, 5, 5, 4, 3] + [1] * 12, n=2)
    part(r, J, "body")
    for h in (flip(car), car):
        r.poly(h, "$body")
    end = hl - 56
    for s, h in ((-1, flip(car)), (1, car)):
        m = s * (g + hl) / 2
        for pc in split_pieces(shade_split(h, (m - 50, S), (m + 92, -156), least=6)[1]):
            r.poly(pc, "$body.shade", stroke="none")
        lay(r, h, box(-hl - 4, P["band"][0], hl + 4, P["band"][1]), "$band")
        for a, b in panes(P, 7, end):
            r.rect(a if s > 0 else -b, P["win"][0], b - a, P["win"][1] - P["win"][0], "$window", r=2, stroke="none")
        ws = [(end, P["win"][0]), (hl - 37, P["win"][0]), (hl - 31, -185), (hl - 18, P["win"][1]), (end, P["win"][1])]
        r.poly(ws if s > 0 else flip(ws), "$window", stroke="none")
        x, y, w, hh = door_box(P, s)
        r.rect(x, y, w, hh, "$dark", r=2, stroke="none")
    r.rect(-g - 3, T + 10, 2 * g + 6, S - T - 16, "$gang", r=1)
    r.poly([(hl - 18, -142), (hl - 5, -142), (hl - 5, -131), (hl - 18, -131)], "$lamp", stroke="none")
    r.rect(-hl + 5, -142, 11, 11, "$tail", stroke="none")
    r.draw("front")
    hw, sl = P["hw"], P["sl"]
    top = P["bt"] - 16
    fh = fillet([(-hw + 13, T), (hw - 13, T), (hw - 1, T + 16), (hw, -128), (hw - 5, S), (sl, S), (sl, top), (-sl, top),
                 (-sl, S), (-hw + 5, S), (-hw, -128), (-hw + 1, T + 16)], [4, 4, 4, 3, 3, 1, 1, 1, 1, 3, 3, 4], n=2)
    r.poly(fh, "$body")
    for pc in split_pieces(shade_split(fh, (-hw * 0.4, S), (hw + 2, -160), least=6)[1]):
        r.poly(pc, "$body.shade", stroke="none")
    lay(r, fh, box(-hw - 4, P["band"][0], hw + 4, P["band"][1]), "$band")
    r.poly([(-hw + 14, P["win"][0]), (hw - 14, P["win"][0]), (hw - 9, P["win"][1] + 2), (-hw + 9, P["win"][1] + 2)],
           "$window", stroke="none")
    for s in (-1, 1):
        r.rect(s * (hw - 13) - 6, -142, 12, 11, "$lamp", r=1, stroke="none")
    r.draw()
    for pid, s in (("door", -1), ("door_2", 1)):
        x, y, w, hh = door_box(P, s)
        part(r, J, pid).rect(x, y, w, hh, "$door", r=2, stroke="none")
        r.rect(x + 6, y + 6, w - 12, 20, "$window", r=1.5, stroke="none")
        r.draw("front").draw()


# ── professional ──────────────────────────────────────────────────────────
def draw_professional(r, J, P):
    T, S, R, g, hl = P["T"], P["S"], P["R"], P["g"], P["hl"]
    for k, s in ((1, -1), (2, 1)):
        bb = P["bb"]
        part(r, J, f"column_{k}")

        def column(cx, half, top):
            edge = spline([(cx + top, bb + 4), (cx + half + 2, bb + 14), (cx + half, bb + 26)], per=5, closed=False)
            left = [(2 * cx - x, y) for x, y in reversed(edge)]
            r.poly([(cx - top, bb - 4), (cx + top, bb - 4), *edge, (cx + half, -5), (cx - half, -5), *left], "$beam")
            r.rect(cx - half - 5, -6, 2 * half + 10, 6, "$beam", r=1)
            r.poly([(cx + half * 0.3, bb + 5), (cx + top - 1, bb + 5), *[(x - 0.6, y) for x, y in edge],
                    (cx + half - 0.6, -6.5), (cx + half * 0.3, -6.5)], "$beam.shade", stroke="none")
        column(s * P["cx"], P["cw"], P["cw"] + 10)
        r.draw("front")
        if k == 2:
            column(0, 13, 26)
        r.draw()
    part(r, J, "beam")
    r.rect(-P["bl"], P["bt"], 2 * P["bl"], P["bb"] - P["bt"], "$beam", r=1)
    r.rect(-P["bl"] + 0.8, P["bb"] - 9, 2 * P["bl"] - 1.6, 8.2, "$beam.shade", stroke="none")
    r.draw("front").rect(-P["bw"], P["bt"], 2 * P["bw"], P["bb"] - P["bt"], "$beam", r=1)
    r.rect(P["bw"] * 0.35, P["bt"] + 1, P["bw"] * 0.6, P["bb"] - P["bt"] - 2, "$beam.shade", stroke="none").draw()
    part(r, J, "underframe")
    r.rect(-hl + 40, P["at"] - 6, 2 * hl - 80, P["bt"] - P["at"] + 3, "$dark", stroke="none")
    r.draw("front").rect(-P["sl"] - 4, P["at"] - 6, 2 * P["sl"] + 8, 22, "$dark", stroke="none").draw()
    for k in range(1, 5):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre", stroke="none")
        r.circle(wx, wy, R * 0.6, "$hub", stroke="none")
        for a in (45, 135):
            c, s = math.cos(math.radians(a)) * R * 0.46, math.sin(math.radians(a)) * R * 0.46
            r.capsule((wx - c, wy - s), (wx + c, wy + s), 2.6, fill="$tyre", stroke="none")
        r.draw("front")
        if k == 4:
            r.rect(-8, P["bt"] - 2 * R, 16, 2 * R, "$tyre", r=2, stroke="none")
        r.draw()

    def arch(cx):
        aw, at = P["aw"], P["at"]
        return [(cx + aw, S), *spline([(cx + aw, at + 14), (cx + aw * 0.72, at + 4), (cx, at), (cx - aw * 0.72, at + 4),
                                       (cx - aw, at + 14)], per=5, closed=False), (cx - aw, S)]
    nose = spline([(hl - 66, T), (hl - 44, T + 5), (hl - 22, -180), (hl - 5, -150), (hl, -128), (hl - 5, -108),
                   (hl - 14, S)], per=7, closed=False)
    car = [(g, S), (g, T + 3), (g + 3, T), *nose, *skirt_edge(P, arch)[:-1]]
    part(r, J, "body")
    for h in (flip(car), car):
        r.poly(h, "$body")
    r.rect(-g - 2, T + 6, 2 * g + 4, S - T - 11, "$gang", r=1)
    r.rect(-2.7, T + 9, 5.4, S - T - 17, "$gang.shade", stroke="none")
    end = hl - 62
    for s, h in ((-1, flip(car)), (1, car)):
        lay(r, h, box(-hl - 4, S - 9, hl + 4, S + 3), "$body.shade")
        lay(r, h, box(-hl - 4, P["band"][0], hl + 4, P["band"][1]), "$band", stroke=None)
        x0 = 18 if s > 0 else -hl + 66
        r.rrect(x0, T + 4, hl - 84, 5.4, 2.7, "$body.light", stroke="none")
        for a, b in panes(P, 5, end):
            n = 2 if b - a > 34 else 1
            w = (b - a - 4 * (n - 1)) / n
            for i in range(n):
                q = a + i * (w + 4)
                r.rrect(q if s > 0 else -q - w, P["win"][0], w, P["win"][1] - P["win"][0], 3, "$window")
        ws = [(end, P["win"][0]), *spline([(hl - 41, P["win"][0]), (hl - 28, -180), (hl - 18, P["win"][1])], per=5,
                                          closed=False), (end, P["win"][1])]
        ws = ws if s > 0 else flip(ws)
        r.poly(ws, "$window")
        x = end if s > 0 else -hl + 36
        r.poly([(x + 5, -188), (x + 14, -188), (x + 9, -168), (x + 5, -168)], "#ffffff", stroke="none", opacity=0.6)
        x, y, w, hh = door_box(P, s)
        r.rect(x, y, w, hh, "$dark", r=2, stroke="none")
    r.poly([(hl - 17, -141), (hl - 6, -141), (hl - 4, -132), (hl - 17, -132)], "$lamp")
    r.poly([(-hl + 14, -141), (-hl + 6, -141), (-hl + 4, -132), (-hl + 14, -132)], "$tail")
    r.draw("front")
    hw, sl = P["hw"], P["sl"]
    side = spline([(0, T), (hw * 0.62, T + 2), (hw - 7, T + 14), (hw, -160), (hw, -122), (hw - 3, S)], per=6,
                  closed=False)
    top = P["bt"] - 14
    fh = [*side, (sl, S), (sl, top), (-sl, top), (-sl, S), *[(-x, y) for x, y in reversed(side)][:-1]]
    r.poly(fh, "$body")
    lay(r, fh, box(-hw - 4, S - 9, hw + 4, S + 3), "$body.shade")
    lay(r, fh, box(-hw - 4, P["band"][0], hw + 4, P["band"][1]), "$band", stroke=None)
    y0, y1 = P["win"][0], P["win"][1] + 3
    r.poly(fillet([(-hw + 12, y0), (hw - 12, y0), (hw - 7, y1), (-hw + 7, y1)], 5, n=3), "$window")
    r.poly([(-hw + 17, y0 + 4), (-hw + 28, y0 + 4), (-hw + 21, y1 - 5), (-hw + 15, y1 - 5)], "#ffffff", stroke="none",
           opacity=0.6)
    for s in (-1, 1):
        r.rrect(s * (hw - 13) - 6.5, -141, 13, 8, 3, "$lamp")
    r.draw()
    for pid, s in (("door", -1), ("door_2", 1)):
        x, y, w, hh = door_box(P, s)
        part(r, J, pid).rect(x, y, w, hh, "$door", r=2)
        r.rect(x + 5, y + 5, w - 10, 24, "$window", r=2)
        r.draw("front").draw()


COLOURS = {
    "rounded": {"body": "#e8443a", "band": "#fff3dc", "window": "#bfe3ff", "door": "#ffd23f", "beam": "#b8c4d2",
                "gang": "#6b7380", "dark": "#4a4f5a", "tyre": "#6b7380", "hub": "#d5dce4", "lamp": "#ffd23f",
                "tail": "#ff8fa3", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "band": "#fff3dc", "window": "#bfe3ff", "door": "#ffd23f", "beam": "#b8c4d2",
               "gang": "#6b7380", "dark": "#4a4f5a", "tyre": "#6b7380", "hub": "#d5dce4", "lamp": "#ffd23f",
               "tail": "#ff8fa3", "line": "#8f231c"},
    "professional": {"body": "#c94a3f", "band": "#f8efdc", "window": "#b9d6ee", "door": "#e2b843",
                     "beam": "#c4cad1", "gang": "#6b7380", "dark": "#3f444d", "tyre": "#6b7380", "hub": "#d5dce4",
                     "lamp": "#f8efdc", "tail": "#e58f86", "line": "#541c17"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_R = {"rounded": 16, "simple": 15, "professional": 13}
LOOK = {"rounded": "soft red toy cars with round noses over a chunky pale beam",
        "simple": "crisp red card cars with faceted noses, square windows and a straight shade cut",
        "professional": "red cars at real ratios with curved noses, a cream stripe, colour edges and gloss streaks"}


def states(r, P):
    """off / on / open / car / track, in the side view and (``@front``) the front view; every state sets every part."""
    slide = -(P["dw"] + 3)
    for view in ("", "front"):
        shown = {pid: {"swap": view or "plain", "x": 0} if pid.startswith("door") else {"swap": view or "plain"}
                 for pid in SKELETON}

        def without(pids):
            return {pid: {**p, "swap": "none"} if pid in pids else dict(p) for pid, p in shown.items()}
        poses = {"off": without(()), "on": without(()), "open": without(()), "car": without(TRACK),
                 "track": without(CAR)}
        if not view:
            for d in ("door", "door_2"):
                poses["open"][d] = {"swap": "plain", "x": in_px(slide)}
        for name, pose in poses.items():
            r.state(f"{name}@{view}" if view else name, pose)


def build(style: str) -> Rig:
    """One style of the monorail: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Monorail", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    for pid in TRACK:
        r.mark(pid, still="place")
    for p in r.data["parts"]:
        for name in ("none", "none@front"):
            p.setdefault("swaps", {})[name] = {"shapes": []}
    r.view("side", {})
    r.view("front", {pid: {"swap": "front"} for pid in SKELETON})
    states(r, P)
    r.glow((P["hl"] - 11, -137), GLOW_R[style], GLOW[style], states=("on",), rays=0, parent="body", z=3)
    for pid, s in (("glow", -1), ("glow_2", 1)):
        if pid == "glow_2":
            r.glow((P["hl"] - 11, -137), 1, GLOW[style], states=("on",), rays=0, parent="body", z=3, pid=pid)
            next(p for p in r.data["parts"] if p["id"] == pid)["swaps"]["on"] = {"shapes": []}
        r.glow((s * (P["hw"] - 13), -137), GLOW_R[style], GLOW[style], states=("on",), rays=0, pid=pid, view="front")
    r.data["description"] = (
        f"{style.capitalize()} monorail (a two-car straddle monorail on its raised concrete beam): {LOOK[style]}; side "
        "view facing right with a sloped nose at both ends, a grey gangway between the cars, a yellow sliding door in "
        "each car and tyres rolling on the beam, two columns below; front view with the skirts straddling the beam. "
        "States off / on (headlights glowing) / open (doors slid back) / car (the train alone at its height, no beam) "
        "/ track (the beam and columns alone). The beam travels with a driving train, so for a train passing along a "
        "still beam use two or more copies at one size and ground line: state track copies side by side, end to end "
        "across the frame (still), and in front of them one in state car that drives.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "monorail"),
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
        sheet.save(os.path.join(a.out, f"monorail-{name}-sheet{'-' + a.tag if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
