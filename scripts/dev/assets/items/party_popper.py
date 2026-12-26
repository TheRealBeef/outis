#!/usr/bin/env python3
"""Party popper in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the striped paper cone leaning 40 degrees, tip down-left, open mouth up-right) +
  burst (pivot at the mouth: the curly streamers shooting out; an empty-ish "packed" drawing = only the streamer
  ends peeking out) + piece_1 ... piece_4 (confetti bits round the burst, children of the burst, pivots at their
  centres: the built-in ripple bobs them in turn) + grip (drawing-less, on the cone: where a hand holds it);
- ``PROPS``: proportions per style (cone length, mouth half width, tip half width, streamer reach);
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded one soft hull + fat wavy tubes + round confetti,
  simple a straight-sided cone with a faceted mouth, zigzag ribbons and cut-card confetti, professional a slim
  real-ratio cone with gloss and thin spline curls);
- ``build(style)``: skeleton + drawing + metadata + states popped (rest) / ready (burst packed, shrunk), so
  ready -> popped bursts the streamers out of the mouth, grounded with ``r.ground()``.

    python scripts/dev/assets/items/party_popper.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/party_popper.py --style simple --save

Default motion ripple (items row): the confetti bits bob one after another. Holdable (r.wear: grip in hand_r).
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

from outis_anim import (Rig, bounds, clip, ellipse_points, even, fillet, shade_split, soft, spline,  # noqa: E402
                        thick)

META = dict(id="party_popper", name="party popper", emoji="1F389", group="activities", subgroup="event",
            tags=["party popper", "party", "celebration", "confetti", "streamers", "tada", "congratulations",
                  "birthday", "popper"], kind="prop", template="object_rigid", drawn="side", main="cone", tier=1,
            aliases=["tada", "confetti popper", "party cracker"])

SKELETON = {"body": (None, 0, "body"), "grip": ("body", 1, None), "burst": ("body", 2, "prop"),
            **{f"piece_{k}": ("burst", 3, None) for k in range(1, 5)}}

LEAN = 40.0
REAL_CM = 9.0

PROPS = {
    "rounded": {"Lc": 84, "Wm": 34, "t": 9, "e": 0.36, "reach": 62, "sw": 11},
    "simple": {"Lc": 88, "Wm": 31, "t": 6, "e": 0.34, "reach": 64, "sw": 9},
    "professional": {"Lc": 96, "Wm": 27, "t": 4, "e": 0.32, "reach": 66, "sw": 5.5},
}

_A = math.radians(LEAN)
D = (math.sin(_A), -math.cos(_A))
N = (math.cos(_A), math.sin(_A))


def T(u, v):
    """Cone frame (u along from the tip, v across, + lower right) -> rig px (tip at 0, 0 before ground())."""
    return (round(u * D[0] + v * N[0], 2), round(u * D[1] + v * N[1], 2))


def mouth(P):
    return T(P["Lc"], 0)


def mouth_ring(P, n=40, a0=0.0, a1=360.0, k=1.0):
    """Points round the mouth ellipse (k = size share), a0 -> a1 degrees (0 = the + v side, 90 = past the
    mouth)."""
    out = []
    for i in range(n + 1 if a1 - a0 < 360 else n):
        a = math.radians(a0 + (a1 - a0) * i / n)
        out.append(T(P["Lc"] + P["Wm"] * P["e"] * k * math.sin(a), P["Wm"] * k * math.cos(a)))
    return out


def cone_hull(P, n=20):
    """Tip (two corners) -> the outer half of the mouth ellipse (convex)."""
    return [T(0, P["t"]), T(0, -P["t"])] + mouth_ring(P, n, 180, 0)


def stripe(P, u0, u1, k=1.0):
    w = P["Wm"] * 1.6
    return [T(u0, -w), T(u1, -w), T(u1, w), T(u0, w)]


def streamer_paths(P):
    """Three curly streamer centre lines from inside the mouth outwards (world px): up, up-right, right."""
    mx, my = mouth(P)
    R = P["reach"]
    out = []
    for ang, wav, ln in ((-108, 1.0, 0.92), (-52, -1.0, 1.0), (4, 1.0, 0.86)):
        a = math.radians(ang)
        ux, uy = math.cos(a), math.sin(a)
        px, py = -uy, ux
        pts = []
        for i in range(7):
            s = i / 6
            d = 6 + R * ln * s
            w = wav * R * 0.13 * math.sin(math.pi * 2 * s) * min(1.0, s * 3)
            pts.append((mx + ux * d + px * w, my + uy * d + py * w))
        out.append(pts)
    return out


def confetti_spots(P):
    """Four confetti bit centres between and past the streamers (world px)."""
    mx, my = mouth(P)
    R = P["reach"]
    return [(mx + R * f * math.cos(math.radians(a)), my + R * f * math.sin(math.radians(a)))
            for a, f in ((-140, 0.78), (-80, 1.08), (-24, 1.02), (34, 0.82))]


def joints(P):
    J = {"body": T(0, 0), "grip": T(P["Lc"] * 0.34, 0), "burst": mouth(P)}
    for k, c in enumerate(confetti_spots(P), 1):
        J[f"piece_{k}"] = c
    return J


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, [round(J[pid][0], 2), round(J[pid][1], 2)], parent=parent, std=std, z=z)


STREAM = ("$red", "$blue", "$green")
BITS = ("$pink", "$purple", "$red", "$blue")


def peeks(P, frac):
    """The packed drawing: the first ``frac`` of each streamer (just the ends peeking out of the mouth)."""
    out = []
    for pts in streamer_paths(P):
        n = max(2, int(round(len(pts) * frac)))
        out.append(pts[:n])
    return out


def quad(cx, cy, w, h, deg):
    """A w x h rectangle turned ``deg`` round its centre (a confetti bit)."""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return [(round(cx + x * c - y * s, 2), round(cy + x * s + y * c, 2))
            for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]


def burst_part(r, J, P, ribbon_of, smooth=False):
    """The burst: three streamers (plain) + only their ends peeking out of the mouth (packed)."""
    part(r, J, "burst")
    for pts, col in zip(streamer_paths(P), STREAM):
        r.poly(ribbon_of(pts), col, smooth=smooth)
    r.draw("packed")
    for pts, col in zip(peeks(P, 0.34), STREAM):
        r.poly(ribbon_of(pts), col, smooth=smooth)
    r.draw()


def piece_parts(r, J, draw_bit):
    for k in range(1, 5):
        part(r, J, f"piece_{k}")
        draw_bit(k, *J[f"piece_{k}"])
        r.draw("packed")
        r.draw()


def draw_rounded(r, J, P):
    part(r, J, "body")
    raw = cone_hull(P, 16)
    hull = soft(raw, [9, 9] + [4] * 17, 48)
    r.poly(hull, "$cone", smooth=True)
    for u0, u1 in ((0.22, 0.38), (0.56, 0.72)):
        pc = clip(stripe(P, P["Lc"] * u0, P["Lc"] * u1), raw)
        if pc:
            r.poly(pc, "$stripe", stroke="none")
    r.poly(even(mouth_ring(P, 36, k=0.76), 3), "$inside", smooth=True, stroke="none")
    part(r, J, "grip")
    burst_part(r, J, P, lambda pts: even(thick(spline(pts, 5, closed=False), P["sw"]), 2.5), smooth=True)

    def bit(k, cx, cy):
        if k % 2:
            r.circle(cx, cy, 7, BITS[k - 1])
        else:
            r.capsule((cx - 6, cy + 3), (cx + 6, cy - 3), 5, fill=BITS[k - 1])
    piece_parts(r, J, bit)


def draw_simple(r, J, P):
    part(r, J, "body")
    raw = cone_hull(P, 6)
    hull = fillet(raw, [2, 2] + [2.5] * (len(raw) - 2), 3)
    r.poly(hull, "$cone")
    a, b = T(-10, P["t"] * 0.2), T(P["Lc"] + 30, P["Wm"] * 0.42)
    lit, dark = shade_split(hull, a, b, least=6)
    if dark:
        r.poly(dark, "$cone.shade", stroke="none")
    for u0, u1 in ((0.22, 0.38), (0.56, 0.72)):
        pc = clip(stripe(P, P["Lc"] * u0, P["Lc"] * u1), raw)
        if not pc:
            continue
        sl, sd = shade_split(pc, a, b, least=4)
        r.poly(sl or pc, "$stripe", stroke="none")
        if sd:
            r.poly(sd, "$stripe.shade", stroke="none")
    r.poly(mouth_ring(P, 10, k=0.76), "$inside", stroke="none")
    part(r, J, "grip")
    burst_part(r, J, P, lambda pts: thick(pts, P["sw"], join="mitre", cap="butt"))

    def bit(k, cx, cy):
        if k == 1:
            r.poly(quad(cx, cy, 11, 11, 20), BITS[0])
        elif k == 2:
            r.poly([(cx, cy - 8), (cx + 8, cy + 6), (cx - 8, cy + 6)], BITS[1])
        elif k == 3:
            r.poly(quad(cx, cy, 14, 8, -30), BITS[2])
        else:
            r.poly([(cx, cy - 8), (cx + 7, cy), (cx, cy + 8), (cx - 7, cy)], BITS[3])
    piece_parts(r, J, bit)


def draw_professional(r, J, P):
    part(r, J, "body")
    raw = cone_hull(P, 20)
    hull = fillet(raw, [1.5, 1.5] + [0] * (len(raw) - 2), 3)
    r.poly(hull, "$cone")
    a, b = T(-10, P["t"] * 0.35), T(P["Lc"] + 30, P["Wm"] * 0.5)
    for u0, u1 in ((0.18, 0.29), (0.45, 0.56), (0.72, 0.83)):
        pc = clip(stripe(P, P["Lc"] * u0, P["Lc"] * u1), raw)
        if pc:
            r.poly(pc, "$stripe", stroke="none")
    lit, dark = shade_split(hull, a, b, least=4)
    if dark:
        r.poly(dark, "$cone.shade", stroke="none")
    g = [T(P["Lc"] * f, -P["Wm"] * f * 0.62) for f in (0.3, 0.45, 0.6, 0.75)]
    r.poly(thick(g, 3.2), "$cone.light", stroke="none")
    r.poly(mouth_ring(P, 36, k=0.8), "$inside")
    mx, my = mouth(P)
    r.poly(clip(mouth_ring(P, 36, k=0.8), [T(P["Lc"] - 30, -60), T(P["Lc"] + 30, -60), T(P["Lc"] + 30, -4),
                                           T(P["Lc"] - 30, -4)]) or mouth_ring(P, 8, k=0.3),
           "$inside.shade", stroke="none")
    part(r, J, "grip")
    burst_part(r, J, P, lambda pts: thick(spline(pts, 6, closed=False), P["sw"]))

    def bit(k, cx, cy):
        if k == 2:
            r.circle(cx, cy, 4.5, BITS[1])
        else:
            r.poly(quad(cx, cy, 6, 11, (35, 0, -25, 60)[k - 1]), BITS[k - 1])
    piece_parts(r, J, bit)


COLOURS = {
    "rounded": {"cone": "#ffd23f", "stripe": "#e8443a", "inside": "#c98a1f", "red": "#e8443a", "blue": "#3d8bff",
                "green": "#5cc46a", "pink": "#ff8fa3", "purple": "#9b6bff", "line": "#5a4510"},
    "simple": {"cone": "#ffd23f", "stripe": "#e8443a", "inside": "#c98a1f", "red": "#e8443a", "blue": "#3d8bff",
               "green": "#5cc46a", "pink": "#ff8fa3", "purple": "#9b6bff", "line": "#8f6d14"},
    "professional": {"cone": "#e2b843", "stripe": "#c94a3f", "inside": "#a8822a", "red": "#c94a3f",
                     "blue": "#3a7cc4", "green": "#4e9a58", "pink": "#d97a9a", "purple": "#7b5ea8",
                     "line": "#5a491b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky toy", "simple": "crisp cut-card", "professional": "clean real-ratio"}

def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Party popper", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    pieces = [f"piece_{k}" for k in range(1, 5)]
    r.state("popped", {"burst": {"swap": "plain", "scale": 1.0}, **{p: {"swap": "plain"} for p in pieces}})
    r.state("ready", {"burst": {"swap": "packed", "scale": 0.6}, **{p: {"swap": "packed"} for p in pieces}})
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_CM / P["Lc"]
    r.asset(size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1)})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} {LOOK[style]} party popper leaning 40 degrees, mouth up and right: a golden yellow "
        "paper cone with red stripes and a darker opening, three curly streamers (red, blue, green) bursting out "
        "and four confetti bits (piece_1-4) that bob in turn (ripple); states popped (rest) and ready (streamer "
        "ends peeking out, no confetti): ready -> popped bursts it. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "party_popper"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"party_popper-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
