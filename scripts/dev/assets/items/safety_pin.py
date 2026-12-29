#!/usr/bin/env python3
""""safety pin" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the fixed arm; round coils add their rear turn) + pin (the sprung arm with the front turn,
  pivot at the coil's centre, sharp tip under the clasp) + clasp (the cap on the fixed arm's end, over the tip) +
  grip (drawing-less, mid fixed arm: the hand point), the same in every style;
- ``PROPS``: per style the length, wire half width, coil radius, arm spread and clasp size;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the states closed / open + the clasp colours.

    python scripts/dev/assets/items/safety_pin.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/safety_pin.py --style simple --save

Flat side to the viewer, leaning at 40 degrees: the coil at the lower left on the ground, the clasp up and right.
Local coords: u from the coil's centre (0) to the clasp's far end (L), v across (+ = lower right, the sprung arm's
side). The sprung arm turns about the coil's centre, so its turn of wire stays round the coil in every frame.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="safety_pin", name="safety pin", emoji="1F9F7", group="objects", subgroup="household",
            tags=["safety pin", "pin", "fastener", "clasp", "sewing", "diaper pin", "nappy pin", "wire", "punk"],
            kind="object", template="object_rigid", drawn="side", main="metal", tier=2,
            aliases=["nappy pin", "diaper pin"])

SKELETON = {"body": (None, 0, "body"), "pin": ("body", 1, None), "clasp": ("body", 3, None),
            "grip": ("body", 4, None)}

ANGLE = 40.0
OPEN = 28
REAL_L = 4.5

# L: coil centre to clasp end; h: wire half width; R: coil radius (wire centre); G: arm centre line at the clasp;
# C: clasp length; W: clasp half width; S: how far the clasp's sleeve runs down the fixed arm; n: coil corners
PROPS = {
    "rounded": {"L": 190, "h": 8, "R": 25, "G": 25, "C": 58, "W": 43, "S": 20, "n": 40},
    "simple": {"L": 190, "h": 6.5, "R": 23, "G": 25, "C": 52, "W": 38, "S": 18, "n": 8},
    "professional": {"L": 205, "h": 3.6, "R": 14, "G": 19, "C": 44, "W": 27, "S": 17, "n": 48},
}

COLOURS = {
    "rounded": {"metal": "#b8c4d2", "cap": "#9fb0c4", "line": "#2f3a48"},
    "simple": {"metal": "#b8c4d2", "cap": "#9fb0c4", "line": "#465264"},
    "professional": {"metal": "#c4cad1", "cap": "#aeb5be", "line": "#4c5158", "gloss": "#ffffff"},
}
CAPS = {
    "rounded": {"blue": "#3d8bff", "pink": "#ff8fa3", "yellow": "#ffd23f"},
    "simple": {"blue": "#3d8bff", "pink": "#ff8fa3", "yellow": "#ffd23f"},
    "professional": {"blue": "#3a7cc4", "pink": "#d9899a", "yellow": "#e2b843"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def F(pts):
    """Local (u, v) -> rig px: turned to ANGLE (before r.ground() moves the whole drawing)."""
    a = math.radians(ANGLE)
    c, s = math.cos(a), math.sin(a)
    return [(round(u * c + v * s, 2), round(-u * s + v * c, 2)) for u, v in pts]


def turn(pts, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return [(u * c - v * s, u * s + v * c) for u, v in pts]


def part(r, pid, u, v=0.0):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(F([(u, v)])[0]), parent=parent, std=std, z=z)


def ngon(rad, n):
    """A regular outline whose flats (or rim) touch ``rad``, one flat facing +v."""
    k = rad / math.cos(math.pi / n)
    return [(k * math.cos(2 * math.pi * (i + 0.5) / n + math.pi / 2),
             k * math.sin(2 * math.pi * (i + 0.5) / n + math.pi / 2)) for i in range(n)]


def slope(P, end):
    """Degrees that bring the arm's centre line from R at the coil to G at u = end."""
    return math.degrees(math.asin(P["G"] / math.hypot(end, P["R"])) - math.atan2(P["R"], end))


def wire(P, end, point=0.0):
    """One turn of the coil with a straight arm leaving it on the +v side: (outline, hole). The arm ends at ``end``,
    the last ``point`` px tapering to a tip."""
    R, h = P["R"], P["h"]
    ring = ngon(R + h, P["n"])
    out = []
    for i, p in enumerate(ring):
        q = ring[(i + 1) % len(ring)]
        inside = p[0] > 0 and p[1] > R - h
        if not inside:
            out.append(p)
        if not inside and q[0] <= 0 < p[0]:
            continue
        if p[1] < R - h <= q[1] and q[0] > 0:
            t = (R - h - p[1]) / (q[1] - p[1])
            out.append((p[0] + (q[0] - p[0]) * t, R - h))
            tip = [(end - point, R - h), (end, R - h * 0.12), (end, R + h * 0.12), (end - point, R + h)] if point \
                else [(end, R - h), (end, R + h)]
            out += tip
    return out, ngon(R - h, P["n"])


def flip(pts):
    return [(u, -v) for u, v in reversed(pts)]


def arms(r, P, rear, smooth=False):
    """The fixed arm (its turn of the coil behind, in the ``rear`` fill) and the sprung arm in front."""
    kw = {"smooth": True} if smooth else {}

    def line(pts):
        return even(pts, 5) if smooth else pts
    end = P["L"] - P["C"] * 0.5
    out, hole = wire(P, end)
    k = slope(P, end)
    part(r, "body", 0)
    if P["n"] < 12:  # a faceted rear turn would show its corners behind the front one when the pin opens
        R, h = P["R"], P["h"]
        r.poly(F(flip(turn([(0, R + h), (h * 1.3, R - h), (end, R - h), (end, R + h)], k))), rear)
    else:
        r.poly(F(line(flip(turn(out, k)))), rear, holes=[F(flip(turn(hole, k)))], **kw)
    tip = P["L"] - P["C"] * 0.3
    out, hole = wire(P, tip, P["C"] * 0.68)
    k = slope(P, tip)
    part(r, "pin", 0)
    r.poly(F(line(turn(out, k))), "$metal", holes=[F(turn(hole, k))], **kw)
    return k


def cap(P, near=1.0):
    """The clasp's corners: a sleeve down the fixed arm (-v), a wide mouth and a domed far end."""
    L, C, W, S, G, h = (P[k] for k in ("L", "C", "W", "S", "G", "h"))
    b = L - C
    return [(b - S, -W * near), (L - C * 0.42, -W), (L, -W * 0.5), (L, W * 0.5), (L - C * 0.42, W), (b, W * near),
            (b, -G + h + 6), (b - S, -G + h + 6)]


def draw_rounded(r, P):
    arms(r, P, "$metal.shade", smooth=True)
    part(r, "clasp", P["L"] - P["C"] / 2)
    hull = soft(cap(P), [9, 20, 20, 20, 20, 14, 7, 9], 60)
    r.poly(F(hull), "$cap", smooth=True)
    L, W, C = P["L"], P["W"], P["C"]
    mid = (L - C * 0.62, 0)
    rim = sorted((p for p in hull if p[1] > -W * 0.1 and p[0] > L - C * 0.8),
                 key=lambda p: math.atan2(p[1] - mid[1], p[0] - mid[0]))
    n = len(rim) - 1

    def pull(p, k):
        return p[0] + (mid[0] - p[0]) * k, p[1] + (mid[1] - p[1]) * k
    r.poly(F([pull(p, 0.05) for p in rim]
             + [pull(p, 0.05 + 0.27 * math.sin(math.pi * i / n) ** 0.8) for i, p in enumerate(rim)][::-1][1:-1]),
           "$cap.shade", stroke="none")


def draw_simple(r, P):
    k = arms(r, P, "$metal.shade")
    R, h = P["R"], P["h"]
    e = P["L"] - P["C"] * 1.2
    r.poly(F(turn([(-6, R + 1), (e, R + 1), (e, R + h - 1.5), (-6, R + h - 1.5)], k)), "$metal.shade", stroke="none")
    part(r, "clasp", P["L"] - P["C"] / 2)
    c = cap(P)
    hull = fillet(c, [3, 4, 4, 4, 4, 4, 2, 3], 3)
    r.poly(F(hull), "$cap")
    _, dark = shade_split(F([(u, v) for u, v in cap({**P, "W": P["W"] - 1.5, "L": P["L"] - 1.5, "C": P["C"] - 3})][1:6]),
                          F([(P["L"] - P["C"], P["W"] * 0.25)])[0], F([(P["L"], -P["W"] * 0.1)])[0], least=5)
    if dark:
        r.poly(dark, "$cap.shade", stroke="none")


def draw_professional(r, P):
    k = arms(r, P, "$metal.shade")
    R, h, L, C, W = (P[x] for x in ("R", "h", "L", "C", "W"))
    a0 = math.degrees(math.atan2(R - h, 2 * math.sqrt(R * h)))
    sector = [turn([(q, 0)], a0 + t)[0] for q, ts in ((R - h + 0.7, (-24, -12, 0, 12, 24)),
                                                     (R + h - 0.7, (6, 0, -8, -16, -24))) for t in ts]
    r.poly(F(turn(sector, k)), "$metal", stroke="none")  # covers the hairline from the coil's hole to its rim
    e = L - C * 1.25
    r.poly(F(turn([(0, R + 0.9), (e, R + 0.9), (e, R + h - 0.8), (0, R + h - 0.8)], k)), "$metal.shade", stroke="none")
    part(r, "clasp", L - C / 2)
    hull = fillet(cap(P, 0.94), [4, 14, 13, 13, 14, 3, 5, 3], 6)
    r.poly(F(hull), "$cap")
    lip = clip(hull, [(L - C - 1, W * 0.5), (L + 2, W * 0.5), (L + 2, W + 2), (L - C - 1, W + 2)])
    r.poly(F(lip), "$cap.shade", stroke="none")
    r.poly(F(fillet([(L - C - 8, -W * 0.72), (L - C * 0.4, -W * 0.76), (L - C * 0.2, -W * 0.56), (L - C * 0.4, -W * 0.6),
                     (L - C - 8, -W * 0.58)], 1.2, 3)), "$gloss", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "fat soft wire, a round coil and a chunky domed clasp",
        "simple": "straight-cut wire, a faceted coil and a block clasp with one chord shade",
        "professional": "slim steel wire at real ratios, a small coil and a pressed clasp with a folded lip and a "
                        "gloss streak"}


def _make(style):
    P = PROPS[style]
    r = Rig("Safety pin", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    part(r, "grip", P["L"] * 0.45, -P["G"])
    r.ground()
    return r


def build(style: str) -> Rig:
    r = _make(style)
    x0, y0, x1, y1 = bounds(_make("simple").shapes())
    P = PROPS["simple"]
    k = REAL_L / (P["L"] + P["R"] + P["h"])
    r.asset(style=style, size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 0.4}, **META)
    r.view("side", {})
    r.state("closed", {"pin": {"rotate": 0}})
    r.state("open", {"pin": {"rotate": OPEN}})
    for name, colour in CAPS[style].items():
        r.variant("colour", name, colours={"cap": colour})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} steel safety pin, flat side to the viewer, leaning at 40 degrees with the coil on the "
        f"ground and the clasp up and right: {LOOK[style]}. States closed (the tip under the clasp) / open (the sharp "
        "arm swung out about the coil). Colour variants blue, pink and yellow give it a coloured clasp (nappy pin). "
        "Own motion shake. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "safety_pin"),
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
        sheet.save(os.path.join(a.out, f"safety_pin-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
