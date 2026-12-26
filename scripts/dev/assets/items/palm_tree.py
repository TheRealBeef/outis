#!/usr/bin/env python3
"""A palm tree in rounded / simple / professional from one shared structure (Manual/ Agent/Guides/Making assets
prompt): SKELETON, PROPS per style, one shared frond layout (FRONDS), draw_<style>(r, J, P), build(style). A
tall curved trunk in three swaying pieces on a still root flare, a crown of drooping fronds (far pair in the
shade tone behind, near left / right / top groups in front) round a coconut cluster; states rest / windy
(the crown blown over to the right).

    python scripts/dev/assets/items/palm_tree.py                        # every style: check sheets
    python scripts/dev/assets/items/palm_tree.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the trunk base. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even  # noqa: E402

META = dict(id="palm_tree", name="palm tree", emoji="1F334", group="animals_nature", subgroup="plant-other",
            tier=1, tags=["palm", "tree", "plant", "tropical", "beach", "island", "coconut", "nature"], kind="plant",
            template="plant", size_cm={"h": 1000, "w": 860}, drawn="side", main="leaf",
            aliases=["palm", "coconut palm", "coconut tree"])

SKELETON = {
    "roots": (None, -1, None), "stem_1": ("roots", 0, None), "stem_2": ("stem_1", 0, 0.08),
    "stem_3": ("stem_2", 0, 0.15), "frond_far": ("stem_3", -2, 0.3), "bloom": ("stem_3", 6, 0.22),
    "frond_l": ("stem_3", 3, 0.28), "leaf": ("stem_3", 4, 0.26), "frond_top": ("stem_3", 5, 0.32),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "stem_3": "stem_3", "leaf": "leaf", "bloom": "bloom"}
TRUNK = ("roots", "stem_1", "stem_2", "stem_3")

PROPS = {
    "rounded": {"Hc": 118, "cx": 16, "bow": -18, "wb": 11, "wt": 8, "L": 66, "W": 0.3, "seg": 6, "nut": 8.5},
    "simple": {"Hc": 124, "cx": 16, "bow": -16, "wb": 12, "wt": 8.5, "L": 66, "W": 0.32, "seg": 6, "nut": 7.5},
    "professional": {"Hc": 136, "cx": 18, "bow": -16, "wb": 8, "wt": 5.5, "L": 66, "W": 0.24, "seg": 8,
                     "nut": 6.2},
}

FRONDS = {
    "frond_far": [(-128, 0.82, 0.62), (-50, 0.86, 0.66)],
    "frond_l": [(-172, 1.0, 0.72), (158, 0.74, 0.42)],
    "leaf": [(-8, 1.0, 0.72), (24, 0.76, 0.42)],
    "frond_top": [(-96, 0.6, 0.36)],
}
NUTS = [(-0.95, 1.0), (0.9, 1.15), (0.0, 1.75)]


def bez(P, t):
    """The trunk's centre line: a quadratic curve from the ground up to the crown root (bowing left)."""
    x0, y0, x1, y1, x2, y2 = 0.0, 0.0, P["bow"], -P["Hc"] * 0.55, P["cx"], -P["Hc"]
    u = 1 - t
    return (u * u * x0 + 2 * u * t * x1 + t * t * x2, u * u * y0 + 2 * u * t * y1 + t * t * y2)


def tangent(P, t):
    a, b = bez(P, max(0.0, t - 0.01)), bez(P, min(1.0, t + 0.01))
    d = math.dist(a, b) or 1.0
    return (b[0] - a[0]) / d, (b[1] - a[1]) / d


def half(P, t):
    return P["wb"] + (P["wt"] - P["wb"]) * t


def joints(P):
    J = {"roots": (0, 0), "stem_1": bez(P, 0.04), "stem_2": bez(P, 0.36), "stem_3": bez(P, 0.68)}
    c = bez(P, 1.0)
    for pid in ("frond_far", "frond_l", "leaf", "frond_top"):
        J[pid] = c
    J["bloom"] = (c[0], c[1] + 4)
    J["_c"] = c
    return {k: (round(v[0], 2), round(v[1], 2)) if isinstance(v, tuple) else v for k, v in J.items()}


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def _r(p):
    return (round(p[0], 2), round(p[1], 2))


def frond(C, spec, P, n=12, teeth=0, depth=0.5, root=0.0):
    """One frond from the crown root C: (outline, lower half). Centre line = straight out at the angle, bent down by
    droop x t^2; width widest near the middle, a narrow root and a pointed tip; teeth = leaflet notches per edge
    (0 = a smooth blade). The lower half (the side that hangs down) is the shade side."""
    a_deg, k, droop = spec
    L = P["L"] * k
    a = math.radians(a_deg)
    ca, sa = math.cos(a), math.sin(a)
    Wm = P["W"] * P["L"] * (0.55 + 0.45 * k)

    def at(t):
        return (C[0] + L * (root + (1 - root) * t) * ca, C[1] + L * (root + (1 - root) * t) * sa + droop * L * t * t)

    def nrm(t):
        dx, dy = L * ca, L * sa + 2 * droop * L * t
        d = math.hypot(dx, dy) or 1.0
        return -dy / d, dx / d

    def w(t):
        return Wm / 2 * max(0.0, math.sin(math.pi * (0.1 + 0.9 * t))) ** 0.75

    def edge(sign):
        if not teeth:
            ts = [(i / n, 1.0) for i in range(n)]
        else:
            ts = [(0.0, 1.0)]
            step = 0.86 / teeth
            for j in range(teeth):
                t0 = 0.1 + j * step
                ts += [(t0, 1 - depth), (min(0.97, t0 + step * 0.92), 1.12)]
        out = []
        for t, f in ts:
            (x, y), (nx, ny) = at(t), nrm(t)
            out.append(_r((x + nx * w(t) * f * sign, y + ny * w(t) * f * sign)))
        return out

    up, down = edge(1), edge(-1)
    tip = _r(at(1.0))
    outline = up + [tip] + list(reversed(down))
    rib = [_r(at(i / 6)) for i in range(7)]
    lower = down if sum(p[1] for p in down) > sum(p[1] for p in up) else up
    return outline, lower + [tip] + list(reversed(rib))


def crown_fronds(P, J, pid):
    return FRONDS[pid]


def draw_rounded(r, J, P):
    C = J["_c"]
    part(r, J, "roots").ellipse(0, -5, P["wb"] + 7, 7, "$bark")
    segs = P["seg"]
    owner = {"stem_1": (0.0, 0.36), "stem_2": (0.36, 0.68), "stem_3": (0.68, 1.0)}
    for pid in ("stem_1", "stem_2", "stem_3"):
        part(r, J, pid)
        t0, t1 = owner[pid]
        for i in range(segs):
            ta, tb = i / segs, (i + 1) / segs
            tm = (ta + tb) / 2
            if not (t0 - 1e-6 <= tm < t1 + 1e-6 or (pid == "stem_3" and tm >= 1)):
                continue
            (x, y), (tx, ty) = bez(P, tm), tangent(P, tm)
            seg_len = math.dist(bez(P, ta), bez(P, tb))
            rot = math.degrees(math.atan2(ty, tx)) + 90
            r.ellipse(x, y, half(P, tm) + 1.5, seg_len * 0.66, "$bark", rotate=rot)
        if pid == "stem_3":
            r.ellipse(C[0], C[1] + 2, P["wt"] + 3, P["wt"] + 2, "$bark")
    part(r, J, "frond_far")
    for spec in FRONDS["frond_far"]:
        r.poly(even(frond(C, spec, P)[0], 3), "$leaf.shade", smooth=True)
    part(r, J, "bloom")
    bx, by = J["bloom"]
    R = P["nut"]
    for i, (dx, dy) in enumerate(NUTS):
        r.circle(bx + dx * R, by + dy * R, R, "$nut.shade" if i == 0 else "$nut")
    for pid in ("frond_l", "leaf", "frond_top"):
        part(r, J, pid)
        for spec in FRONDS[pid]:
            r.poly(even(frond(C, spec, P)[0], 3), "$leaf", smooth=True)


def facets(cx, cy, rr, n=8, rot=22.5):
    return [_r((cx + rr * math.cos(math.radians(rot + 360 * i / n)), cy + rr * math.sin(math.radians(rot + 360 * i / n))))
            for i in range(n)]


def draw_simple(r, J, P):
    C = J["_c"]
    fl = P["wb"] + 7
    part(r, J, "roots").poly([[-fl, 0], [-P["wb"] + 1, -9], [P["wb"] - 1, -9], [fl, 0]], "$bark")
    segs = P["seg"]
    owner = {"stem_1": (0.0, 0.36), "stem_2": (0.36, 0.68), "stem_3": (0.68, 1.01)}
    for pid in ("stem_1", "stem_2", "stem_3"):
        part(r, J, pid)
        t0, t1 = owner[pid]
        shade = []
        for i in range(segs):
            ta, tb = i / segs, (i + 1) / segs
            if not t0 - 1e-6 <= (ta + tb) / 2 < t1:
                continue
            (xa, ya), (xb, yb) = bez(P, max(0.0, ta - 0.02)), bez(P, tb)
            (tx, ty) = tangent(P, (ta + tb) / 2)
            nx, ny = -ty, tx
            wa, wb = half(P, ta) * 0.74, half(P, tb) * 1.12
            quad = [_r((xa - nx * wa, ya - ny * wa)), _r((xb - nx * wb, yb - ny * wb)),
                    _r((xb + nx * wb, yb + ny * wb)), _r((xa + nx * wa, ya + ny * wa))]
            r.poly(quad, "$bark")
            shade.append((quad, (xa, ya), (xb, yb), nx, ny, wa, wb))
        for quad, (xa, ya), (xb, yb), nx, ny, wa, wb in shade:
            r.poly([_r((xa + nx * wa * 0.25, ya + ny * wa * 0.25)), _r((xb + nx * wb * 0.3, yb + ny * wb * 0.3)),
                    _r((xb + nx * (wb - 1.2), yb + ny * (wb - 1.2))), _r((xa + nx * (wa - 1), ya + ny * (wa - 1)))],
                   "$bark.shade", stroke="none")
    part(r, J, "frond_far")
    for spec in FRONDS["frond_far"]:
        r.poly(frond(C, spec, P, n=4, teeth=3, depth=0.45)[0], "$leaf.shade")
    part(r, J, "bloom")
    bx, by = J["bloom"]
    R = P["nut"]
    for i, (dx, dy) in enumerate(NUTS):
        nut = facets(bx + dx * R, by + dy * R, R)
        r.poly(nut, "$nut.shade" if i == 0 else "$nut")
    for pid in ("frond_l", "leaf", "frond_top"):
        part(r, J, pid)
        for spec in FRONDS[pid]:
            outline, lower = frond(C, spec, P, n=4, teeth=3, depth=0.45)
            r.poly(outline, "$leaf")
            r.poly(lower, "$leaf.shade", stroke="none")


# ── professional (clipart): slim pinnate fronds (many leaflet notches) with the hanging half in the shade
# tone (its edge = the midrib), a smooth tapered curved trunk with thin shade ring creases and a shade strip,
# coconuts with a shade crescent and one gloss streak ──

def draw_professional(r, J, P):
    C = J["_c"]
    fl = P["wb"] + 8
    part(r, J, "roots").path(f"M{-fl},0 C{-fl + 6},-1 {-P['wb']},-4 {-P['wb'] + 0.5},-12 L{P['wb'] - 0.5},-12 "
                             f"C{P['wb']},-4 {fl - 6},-1 {fl},0 Z", "$bark")
    owner = {"stem_1": (0.0, 0.4), "stem_2": (0.32, 0.72), "stem_3": (0.64, 1.0)}
    for pid in ("stem_1", "stem_2", "stem_3"):
        part(r, J, pid)
        t0, t1 = owner[pid]
        ts = [t0 + (t1 - t0) * i / 8 for i in range(9)]
        left, right = [], []
        for t in ts:
            (x, y), (tx, ty) = bez(P, t), tangent(P, t)
            nx, ny = -ty, tx
            w = half(P, t) * (0.82 if t in (ts[0], ts[-1]) and t not in (0.0, 1.0) else 1.0)
            left.append(_r((x - nx * w, y - ny * w)))
            right.append(_r((x + nx * w, y + ny * w)))
        r.poly(left + list(reversed(right)), "$bark")
        strip = []
        for t in ts[1:-1]:
            (x, y), (tx, ty) = bez(P, t), tangent(P, t)
            nx, ny = -ty, tx
            w = half(P, t)
            strip.append((x + nx * (w - 1.0), y + ny * (w - 1.0)))
        r.poly([_r(p) for p in strip] + [_r((x - 3.2, y)) for x, y in reversed(strip)], "$bark.shade",
               stroke="none")
        k = 4
        for i in range(k):
            t = t0 + (t1 - t0) * (i + 0.5) / k
            (x, y), (tx, ty) = bez(P, t), tangent(P, t)
            nx, ny = -ty, tx
            w = half(P, t) - 1.2
            r.poly([_r((x - nx * w, y - ny * w)), _r((x + nx * w, y + ny * w)),
                    _r((x + nx * w + tx * 2.6, y + ny * w + ty * 2.6)),
                    _r((x - nx * w + tx * 2.6, y - ny * w + ty * 2.6))], "$bark.shade", stroke="none")
        if pid == "stem_3":
            r.ellipse(C[0], C[1] + 2, P["wt"] + 2.5, P["wt"] + 1.5, "$bark")
    part(r, J, "frond_far")
    for spec in FRONDS["frond_far"]:
        outline, lower = frond(C, spec, P, n=10, teeth=7, depth=0.6)
        r.poly(outline, "$leaf.shade")
    part(r, J, "bloom")
    bx, by = J["bloom"]
    R = P["nut"]
    for i, (dx, dy) in enumerate(NUTS):
        cx, cy = bx + dx * R, by + dy * R
        r.circle(cx, cy, R, "$nut.shade" if i == 0 else "$nut")
        if i:
            r.poly(crescent(cx, cy, R - 1, R - 1, -20, 150, R * 0.35), "$nut.shade", smooth=True, stroke="none")
    gx, gy = bx + NUTS[2][0] * R, by + NUTS[2][1] * R
    r.ellipse(gx - R * 0.35, gy - R * 0.45, R * 0.45, R * 0.22, "$nut.light", rotate=-35, stroke="none")
    for pid in ("frond_l", "leaf", "frond_top"):
        part(r, J, pid)
        for spec in FRONDS[pid]:
            outline, lower = frond(C, spec, P, n=10, teeth=7, depth=0.6)
            r.poly(outline, "$leaf")
            r.poly(lower, "$leaf.shade", stroke="none")
    (x0, y0) = C
    r.ellipse(x0 - 3, y0 - P["L"] * 0.3, 1.6, P["L"] * 0.09, "$leaf.light", rotate=-8, stroke="none")


COLOURS = {
    "rounded": {"leaf": "#5cc46a", "bark": "#d49a58", "nut": "#8a5426", "line": "#1f4a24"},
    "simple": {"leaf": "#5cc46a", "bark": "#d49a58", "nut": "#9a5f30", "line": "#297032"},
    "professional": {"leaf": "#4e9a58", "bark": "#cf9f6e", "nut": "#7a4b2a", "line": "#1f3e23"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat soft-tipped leaf blobs on a bumpy trunk of stacked egg segments, round coconuts",
        "simple": "sawtooth-edged straight-sided fronds, stepped trapezoid trunk blocks, chord shades, faceted nuts",
        "professional": "slim pinnate fronds with a shaded hanging half, smooth curved ringed trunk, glossy nuts"}
WINDY = {"stem_1": 2, "stem_2": 4, "stem_3": 6, "frond_far": 16, "frond_l": 30, "leaf": 12, "frond_top": 28,
         "bloom": 6}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Palm tree", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.data["merge_outline"] = list(TRUNK)
    r.state("rest", {pid: {"rotate": 0} for pid in WINDY})
    r.state("windy", {pid: {"rotate": deg} for pid, deg in WINDY.items()})
    r.data["description"] = (f"{style.capitalize()} palm tree, side view: {LOOK[style]}; still root flare, curved "
                             "trunk (stem_1 / stem_2 / stem_3) sways from its base, crown fronds (frond_far behind "
                             "in shade, frond_l, leaf, frond_top) and coconuts (bloom) trail it; states rest / windy "
                             "(crown blown over to the right).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "palm_tree"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"palm_tree-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
