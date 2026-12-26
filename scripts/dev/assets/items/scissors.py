#!/usr/bin/env python3
""""scissors" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the back half, blade leaning right + finger loop lower left) + blade (the front
  half, its joint on the screw, so closing turns it about the pivot), the same in every style;
- ``PROPS``: proportions per style (open angle, blade length / width, shank, loop size / offset);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (open, closed).

    python scripts/dev/assets/items/scissors.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/scissors.py --style simple --save

Drawn side (the flat face): standing on the finger loops, blades up, open in an X. Each half is built in an
upright frame (a = along the blade, up; b = across, right), leaned by the open half-angle; the front half is the
back half mirrored. Closed = the front half turned 2 x half-angle about the screw onto the back half's line.
Loops are C rings whose opening tucks under the shank (a real hole, like the mug handle).
Rig coords: y down, ground at y 0, x 0 on the screw; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, in_px  # noqa: E402

META = dict(id="scissors", name="scissors", emoji="2702 FE0F", group="objects", subgroup="office",
            tags=["scissors", "cut", "cutting", "snip", "craft", "office", "tool"], kind="object",
            template="object_rigid", drawn="side", main="handle", tier=1,
            aliases=["shears", "snips", "cut", "cutting tool"])

SKELETON = {"body": (None, 0), "blade": ("body", 1)}

PROPS = {
    "rounded": {"al": 13, "L": 92, "W": 22, "S": 14, "sw": 16, "rx": 25, "ry": 22, "g": 11, "off": 22,
                "gap": 50, "hub": 7, "h": 14},
    "simple": {"al": 13, "L": 104, "W": 18, "S": 14, "sw": 13, "rx": 22, "ry": 19, "g": 9, "off": 19,
               "gap": 50, "hub": 5.5, "h": 17},
    "professional": {"al": 14, "L": 120, "W": 13, "S": 18, "sw": 9, "rx": 21, "ry": 15, "g": 6.5, "off": 18,
                     "gap": 44, "hub": 4, "h": 21},
}


def lean(P, side, pts):
    """Upright-frame points (a up the blade, b across) -> rig px about the screw: leaned by the half-angle to the
    right (side 1, the back half) or mirrored (side -1, the front half)."""
    al = math.radians(P["al"])
    out = []
    for a, b in pts:
        x = b * math.cos(al) + a * math.sin(al)
        y = b * math.sin(al) - a * math.cos(al)
        out.append([round(side * x, 2), round(y, 2)])
    return out


def loop_centre(P):
    return (-P["S"] - P["ry"] * 0.62, -P["off"])


def loop_mid(P, rx, ry):
    """Ring angle (deg, the C's own parameter) that points from the loop centre at the screw: the opening."""
    ca, cb = loop_centre(P)
    return math.degrees(math.atan2(-ca / ry, -cb / rx))


def ring_pt(P, t, rad_x, rad_y):
    ca, cb = loop_centre(P)
    return (ca + rad_y * math.sin(math.radians(t)), cb + rad_x * math.cos(math.radians(t)))


def loop_c(P, n=24, rx=None, ry=None, g=None, facets=None):
    """A C ring (outer arc, inner arc back) round the loop centre, its opening towards the screw (the shank
    closes it), in the upright frame."""
    rx, ry, g = rx or P["rx"], ry or P["ry"], g or P["g"]
    mid = loop_mid(P, rx, ry)
    a0, a1 = mid + P["gap"] / 2, mid + 360 - P["gap"] / 2
    k = facets or n
    angs = [a0 + (a1 - a0) * i / k for i in range(k + 1)]
    outer = [ring_pt(P, t, rx, ry) for t in angs]
    inner = [ring_pt(P, t, rx - g, ry - g) for t in angs]
    return outer + inner[::-1]


def shank(P, w=None, a_top=10.0, rx=None, ry=None, g=None, over=4.0):
    """The shank from just under the blade down into the loop: its foot closes the C's opening (a straight
    edge across the top of the hole), reaching a little round each C end."""
    w = w or P["sw"]
    rx, ry, g = rx or P["rx"], ry or P["ry"], g or P["g"]
    mid = loop_mid(P, rx, ry)
    e0, e1 = mid + P["gap"] / 2 + over, mid - P["gap"] / 2 - over
    o0, i0 = ring_pt(P, e0, rx, ry), ring_pt(P, e0, rx - g, ry - g)
    o1, i1 = ring_pt(P, e1, rx, ry), ring_pt(P, e1, rx - g, ry - g)
    ca, cb = loop_centre(P)

    def side(p):
        return (-ca) * (p[1] - cb) - (-cb) * (p[0] - ca)
    tp, tm = (a_top, w / 2), (a_top, -w / 2)
    if side(tp) < side(tm):
        tp, tm = tm, tp
    if side(o0) < side(o1):
        o0, i0, o1, i1 = o1, i1, o0, i0
    return [tm, tp, o0, i0, i1, o1]


class Pen:
    """Collects one part's shapes so the whole drawing can be lifted onto the ground line before emitting."""

    def __init__(self):
        self.items = []

    def add(self, kind, pts, fill, **kw):
        self.items.append((kind, pts, fill, kw))

    def emit(self, r, dy):
        for kind, pts, fill, kw in self.items:
            if kind == "circle":
                cx, cy, rad = pts
                r.circle(cx, cy + dy, rad, fill, **kw)
            else:
                r.poly([[x, round(y + dy, 2)] for x, y in pts], fill, **kw)

    def low(self):
        return max(p[1] for kind, pts, _, _ in self.items if kind == "poly" for p in pts)


def split(pts, a, b):
    """Shade piece of pts on the right of the line a -> b (rig px)."""
    return [list(p) for p in chord_split(pts, a, b, least=6)[1]]


def r_blade(P):
    L, W = P["L"], P["W"]
    pts = [(-4, -W * 0.3)]
    for i in range(9):
        pts.append((L * 0.82 * i / 8, -W * 0.3))
    for i in range(1, 12):
        t = math.radians(180 - 180 * i / 11)
        pts.append((L * 0.82 + W * 0.36 * math.sin(t) * 1.15, W * 0.06 + W * 0.36 * math.cos(t)))
    for i in range(1, 8):
        s = i / 8
        pts.append((L * 0.82 * (1 - s), W * 0.42 + W * 0.3 * math.sin(math.pi * (1 - s) * 0.9) * 0.6))
    pts.append((-4, W * 0.5))
    return pts


def draw_half_rounded(pen, P, side, metal):
    pen.add("poly", lean(P, side, r_blade(P)), metal, smooth=True)
    pen.add("poly", lean(P, side, loop_c(P)), "$handle", smooth=True)
    pen.add("poly", lean(P, side, shank(P)), "$handle", smooth=True)


def draw_rounded(r, J, P, dy):
    r.part("body", list(J["body"]), std="body", z=0)
    pen = Pen()
    draw_half_rounded(pen, P, 1, "$metal.shade")
    pen.emit(r, dy)
    r.part("blade", list(J["blade"]), parent="body", z=1)
    pen = Pen()
    draw_half_rounded(pen, P, -1, "$metal")
    pen.add("circle", (0, 0, P["hub"]), "$screw", stroke="none")
    pen.emit(r, dy)


def s_blade(P):
    L, W = P["L"], P["W"]
    return [(-4, -W * 0.25), (L, -W * 0.25), (L, W * 0.05), (L * 0.55, W * 0.62), (L * 0.12, W * 0.62), (-4, W * 0.5)]


def draw_half_simple(pen, P, side, metal):
    bl = lean(P, side, s_blade(P))
    pen.add("poly", bl, metal)
    L, W = P["L"], P["W"]
    a, b = lean(P, side, [(-4, W * 0.18), (L * 1.05, W * 0.18)])
    if side < 0:
        a, b = b, a
    pen.add("poly", split(bl, a, b), f"{metal}.shade" if not metal.endswith("shade") else metal, stroke="none")
    ring = lean(P, side, loop_c(P, facets=7))
    pen.add("poly", ring, "$handle")
    pen.add("poly", lean(P, side, shank(P)), "$handle")
    ca, cb = loop_centre(P)
    c1, c2 = lean(P, side, [(ca - P["ry"] * 1.3, cb - P["rx"] * 0.2), (ca + P["ry"] * 0.2, cb + P["rx"] * 1.3)])
    if side < 0:
        c1, c2 = c2, c1
    pen.add("poly", split(ring, c2, c1) if side > 0 else split(ring, c1, c2), "$handle.shade", stroke="none")


def draw_simple(r, J, P, dy):
    r.part("body", list(J["body"]), std="body", z=0)
    pen = Pen()
    draw_half_simple(pen, P, 1, "$metal")
    pen.emit(r, dy)
    r.part("blade", list(J["blade"]), parent="body", z=1)
    pen = Pen()
    draw_half_simple(pen, P, -1, "$metal")
    h = P["hub"]
    pen.add("poly", [[h * math.cos(math.radians(45 * i + 22.5)), h * math.sin(math.radians(45 * i + 22.5))]
                     for i in range(8)], "$screw", stroke="none")
    pen.emit(r, dy)


def p_blade(P):
    L, W = P["L"], P["W"]
    pts = [(-6, -W * 0.28)]
    for i in range(1, 9):
        s = i / 8
        pts.append((L * s, -W * 0.28 + W * 0.22 * max(0.0, (s - 0.7) / 0.3) ** 2))
    for i in range(1, 10):
        s = 1 - i / 10
        pts.append((L * s, -W * 0.06 + W * 0.78 * math.sin(math.pi / 2 * (1 - s) ** 0.7) * (1 - 0.25 * (1 - s))))
    pts.append((-6, W * 0.52))
    return pts


def draw_half_professional(pen, P, side, metal, big=1.0):
    L, W = P["L"], P["W"]
    bl = p_blade(P)
    pen.add("poly", lean(P, side, bl), metal, smooth=True)
    bev = [(2, -W * 0.22), (L * 0.85, -W * 0.18), (L * 0.85, -W * 0.02), (2, W * 0.02)]
    pen.add("poly", lean(P, side, bev), f"{metal}.shade" if not metal.endswith("shade") else "$metal",
            stroke="none")
    if not metal.endswith("shade"):
        gl = [(L * 0.12, W * 0.34), (L * 0.6, W * 0.3), (L * 0.6, W * 0.38), (L * 0.12, W * 0.44)]
        pen.add("poly", lean(P, side, gl), "$metal.light", stroke="none")
    rx, ry, g = P["rx"] * big, P["ry"] * big, P["g"]
    ring = loop_c(P, n=28, rx=rx, ry=ry, g=g)
    pen.add("poly", lean(P, side, ring), "$handle", smooth=True)
    pen.add("poly", lean(P, side, shank(P, rx=rx, ry=ry, g=g)), "$handle")
    ca, cb = loop_centre(P)
    sh = [(ca + (ry - g * 0.45) * math.sin(math.radians(t)), cb + (rx - g * 0.45) * math.cos(math.radians(t)))
          for t in range(200, 341, 10)]
    sh += [(ca + (ry - 1.2) * math.sin(math.radians(t)), cb + (rx - 1.2) * math.cos(math.radians(t)))
           for t in range(340, 199, -10)]
    pen.add("poly", lean(P, side, sh), "$handle.shade", smooth=True, stroke="none")
    gl = [(ca + (ry - g * 0.5) * math.sin(math.radians(t)), cb + (rx - g * 0.5) * math.cos(math.radians(t)))
          for t in range(110, 161, 10)]
    gl += [(ca + (ry - g * 0.2) * math.sin(math.radians(t)), cb + (rx - g * 0.2) * math.cos(math.radians(t)))
           for t in range(160, 109, -10)]
    pen.add("poly", lean(P, side, gl), "$handle.light", smooth=True, stroke="none")


def draw_professional(r, J, P, dy):
    r.part("body", list(J["body"]), std="body", z=0)
    pen = Pen()
    draw_half_professional(pen, P, 1, "$metal.shade", big=1.12)
    pen.emit(r, dy)
    r.part("blade", list(J["blade"]), parent="body", z=1)
    pen = Pen()
    draw_half_professional(pen, P, -1, "$metal")
    pen.add("circle", (0, 0, P["hub"]), "$screw", stroke="none")
    pen.add("circle", (-P["hub"] * 0.3, -P["hub"] * 0.3, P["hub"] * 0.35), "$metal.light", stroke="none")
    pen.emit(r, dy)


COLOURS = {
    "rounded": {"handle": "#e8443a", "metal": "#b8c4d2", "screw": "#9aa3ad", "line": "#5a1410"},
    "simple": {"handle": "#e8443a", "metal": "#b8c4d2", "screw": "#4a4f5a", "line": "#891710"},
    "professional": {"handle": "#c94a3f", "metal": "#c4cad1", "screw": "#9b9ea3", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
HALF = {"rounded": draw_half_rounded, "simple": draw_half_simple, "professional": draw_half_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def ground(style, P, upright=False):
    """Lift so the lowest loop stands on y 0: the screw's y (upright: the closed pose, no lean)."""
    if upright:
        P = dict(P, al=0)
    pen = Pen()
    HALF[style](pen, P, 1, "$metal")
    if style == "professional":
        pen = Pen()
        draw_half_professional(pen, P, 1, "$metal", big=1.12)
    return -pen.low()


def build(style: str) -> Rig:
    """One style of the scissors: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    dy = ground(style, P)
    J = {"body": (0.0, round(dy, 2)), "blade": (0.0, round(dy, 2))}
    r = Rig("Scissors", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P, dy)
    meta = dict(META)
    meta["size_cm"] = {"h": P["h"]}
    r.asset(style=style, **meta)
    r.view("side", {})
    # closed: the back half turns upright about the screw, the front half onto it; the upright loops hang a
    # little lower than the leaned ones, so the body lifts by that much (the loops stay on the ground)
    lift = ground(style, P, upright=True) - dy
    r.state("open", {"body": {"rotate": 0, "y": 0}, "blade": {"rotate": 0}})
    r.state("closed", {"body": {"rotate": -P["al"], "y": in_px(round(lift, 2))}, "blade": {"rotate": 2 * P["al"]}})
    look = {"rounded": "chunky blunt-tipped kids'", "simple": "crisp cut-card", "professional": "slim real"}[style]
    r.data["description"] = (f"{style.capitalize()} {look} scissors with silver blades and red finger loops, "
                             "standing on the loops, open; states open and closed (the front blade turns "
                             "about the screw).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "scissors"),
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
        sheet.save(os.path.join(a.out, f"scissors-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
