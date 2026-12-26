#!/usr/bin/env python3
""""key" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the bow's centre: a dangling key sways about its ring), the same in every
  style (one piece: nothing moves);
- ``PROPS``: per style the bow ring, shaft and bit sizes;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the silver colour variant.

    python scripts/dev/assets/items/key.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/key.py --style simple --save

An old-style key standing upright on its tip: bow ring on top (a real hole: a C ring whose opening tucks under
the shaft), collar, shaft, bit sticking out to the right at the bottom. Rounded = a chunky toy key, round ring,
pill shaft, one soft block bit, flat gold with one soft crescent on the ring's lower right; simple = an
8-faceted ring, straight shaft, a bit with two square teeth, straight-chord shade; professional = a real-ratio
slender key, oval ring with a collar band, bit with ward notches, hard shade on the right + a white gloss
streak on the ring.

Rig coords: y down, ground at y 0, x 0 under the shaft; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="key", name="key", emoji="1F511", group="objects", subgroup="lock",
            tags=["key", "lock", "unlock", "password", "access", "security", "door", "gold"],
            kind="object", template="object_rigid", drawn="side", main="key", tier=1,
            aliases=["old key", "skeleton key"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"by": 136, "Rx": 41, "Ry": 40, "rx": 19, "ry": 19, "sw": 20, "collar": (-98, 12, 30),
                "bit": (4, 42, -46), "size": {"h": 7.5, "w": 3.4}},
    "simple": {"by": 138, "Rx": 37, "Ry": 38, "rx": 16, "ry": 17, "sw": 16, "collar": (-98, 11, 28),
               "bit": (4, 38, -48), "size": {"h": 7.5, "w": 3.1}},
    "professional": {"by": 145, "Rx": 30, "Ry": 33, "rx": 15, "ry": 18, "sw": 11, "collar": (-108, 9, 20),
                     "bit": (3, 31, -46), "size": {"h": 7.5, "w": 2.6}},
}

COLOURS = {
    "rounded": {"key": "#f0b040", "line": "#5a3a10"},
    "simple": {"key": "#ffd23f", "line": "#8c6512"},
    "professional": {"key": "#e2b843", "band": "#c99a2e", "line": "#5a4518", "gloss": "#ffffff"},
}
SILVER = {
    "rounded": {"key": "#b8c4d2", "line": "#3a4350"},
    "simple": {"key": "#b8c4d2", "line": "#5c6672"},
    "professional": {"key": "#c4cad1", "band": "#a4abb4", "line": "#474d55"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    return {"body": (0, -P["by"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def ring_band(cy, Rx, Ry, rx, ry, a_lo, a_hi, n=None, rot=90.0):
    """One band of a ring round (0, cy) from angle a_lo to a_hi (degrees, 0 = right, 90 = down). n = facets with a
    corner at angle rot (simple) or None (smooth: evenly spaced points, the radial ends too, so smoothing does
    not overshoot into knobs)."""
    def on_ring(ax, ay, a):
        if not n:
            return (ax * math.cos(math.radians(a)), cy + ay * math.sin(math.radians(a)))
        step = 360.0 / n
        i = math.floor((a - rot) / step)
        a0, a1 = rot + step * i, rot + step * (i + 1)
        p0 = (ax * math.cos(math.radians(a0)), ay * math.sin(math.radians(a0)))
        p1 = (ax * math.cos(math.radians(a1)), ay * math.sin(math.radians(a1)))
        t = (a - a0) / step
        return (p0[0] + (p1[0] - p0[0]) * t, cy + p0[1] + (p1[1] - p0[1]) * t)

    def arc(ax, ay):
        lo, hi = a_lo, a_hi
        if n:
            step = 360.0 / n
            corners = sorted(a for a in (rot + step * i + 360 * k for i in range(n) for k in (-1, 0, 1)) if lo < a < hi)
            angs = [lo] + corners + [hi]
        else:
            m = max(4, int((hi - lo) / 6))
            angs = [lo + (hi - lo) * i / m for i in range(m + 1)]
        return [on_ring(ax, ay, a) for a in angs]

    def bridge(p, q):
        if n:
            return []
        k = max(1, int(math.hypot(q[0] - p[0], q[1] - p[1]) / 6))
        return [(p[0] + (q[0] - p[0]) * j / (k + 1), p[1] + (q[1] - p[1]) * j / (k + 1)) for j in range(1, k + 1)]
    outer = arc(Rx, Ry)
    inner = list(reversed(arc(rx, ry)))
    pts = outer + bridge(outer[-1], inner[0]) + inner + bridge(inner[-1], outer[0])
    return [(round(x, 2), round(y, 2)) for x, y in pts]


def ring(r, cy, P, fill, n=None, rot=90.0, smooth=True):
    """The bow: a ring with a real hole, as two overlapping half bands (left and right; each a plain closed
    shape, the silhouette outline unites them, no slit)."""
    for lo, hi in ((60, 300), (-120, 120)):
        r.poly(ring_band(cy, P["Rx"], P["Ry"], P["rx"], P["ry"], lo, hi, n=n, rot=rot), fill, smooth=smooth)


def draw_rounded(r, J, P):
    cy, sw = -P["by"], P["sw"]
    part(r, J, "body")
    top = cy + P["ry"] + 3
    x0, x1, bt = P["bit"]
    ring(r, cy, P, "$key")
    r.rrect(x0 - 8, bt, x1 - x0 + 8, -bt, 9, "$key")
    r.rrect(-sw / 2, top, sw, -top, sw / 2 - 1, "$key")
    c0, ch, cw = P["collar"]
    r.rrect(-cw / 2, c0, cw, ch, ch / 2, "$key")
    r.poly(crescent(0, cy, P["Rx"] - 4, P["Ry"] - 4, -20, 95, 9), "$key.shade", smooth=True, stroke="none")
    r.rrect(x1 - 13, bt + 6, 8, -bt - 12, 4, "$key.shade", stroke="none")
    r.rrect(sw / 2 - 7, c0 + ch + 4, 4, bt - c0 - ch - 4, 2, "$key.shade", stroke="none")


def draw_simple(r, J, P):
    cy, sw = -P["by"], P["sw"]
    part(r, J, "body")
    top = cy + P["ry"] + 3
    x0, x1, bt = P["bit"]
    ring(r, cy, P, "$key", n=8, rot=90 + 22.5, smooth=False)
    band = ring_band(cy, P["Rx"], P["Ry"], P["rx"], P["ry"], -120, 120, n=8, rot=90 + 22.5)
    _, dark = chord_split(band, (-10, cy + P["Ry"] + 2), (P["Rx"] + 2, cy - 8), least=6)
    if dark:
        r.poly(dark, "$key.shade", stroke="none")
    tooth = (x1 - x0) * 0.42
    bit = [(x0 - 6, bt), (x1, bt), (x1, bt + 16), (x1 - tooth, bt + 16), (x1 - tooth, bt + 28), (x1, bt + 28),
           (x1, 0), (x0 - 6, 0)]
    r.poly(bit, "$key")
    shaft = [(-sw / 2, top), (sw / 2, top), (sw / 2, -3), (sw / 2 - 3, 0), (-sw / 2 + 3, 0), (-sw / 2, -3)]
    r.poly(shaft, "$key")
    c0, ch, cw = P["collar"]
    r.rrect(-cw / 2, c0, cw, ch, 1.5, "$key")
    _, bdark = chord_split(bit, (x0 - 6, 0), (x1, bt + 12), least=6)
    if bdark:
        r.poly(bdark, "$key.shade", stroke="none")
    r.poly([(sw / 2 - 5, top + 4), (sw / 2, top + 4), (sw / 2, bt), (sw / 2 - 5, bt)], "$key.shade", stroke="none")


def draw_professional(r, J, P):
    cy, sw = -P["by"], P["sw"]
    part(r, J, "body")
    top = cy + P["Ry"] - 3
    x0, x1, bt = P["bit"]
    # one C band (inner lines would edge two overlapping halves): a hairline slit at the bottom, closed over
    # by a stroke-none patch of the same colour and the shaft below it
    r.poly(ring_band(cy, P["Rx"], P["Ry"], P["rx"], P["ry"], 92, 448), "$key", smooth=True)
    r.rrect(-4, cy + P["ry"] + 1.2, 8, P["Ry"] - P["ry"] - 2.4, 1, "$key", stroke="none")
    bit = [(x0 - 4, bt), (x1 - 2, bt), (x1, bt + 2), (x1, bt + 11), (x1 - 9, bt + 11), (x1 - 9, bt + 17),
           (x1, bt + 17), (x1, bt + 29), (x1 - 14, bt + 29), (x1 - 14, bt + 35), (x1, bt + 35), (x1, -2),
           (x1 - 2, 0), (x0 - 4, 0)]
    r.poly(bit, "$key")
    r.rrect(-sw / 2, top, sw, -top, 2.5, "$key")
    c0, ch, cw = P["collar"]
    r.rrect(-cw / 2, c0, cw, ch, 2.5, "$band")
    r.rrect(-cw / 2 + 3, c0 + ch + 5, cw - 6, 4, 1.5, "$band")
    r.poly(crescent(0, cy, P["Rx"] - 2, P["Ry"] - 2, -25, 110, 7), "$key.shade", smooth=True, stroke="none")
    r.poly([(sw / 2 - 3.5, c0 + ch + 10), (sw / 2 - 0.5, c0 + ch + 10), (sw / 2 - 0.5, bt), (sw / 2 - 3.5, bt)],
           "$key.shade", stroke="none")
    r.poly([(x0 - 2, -5), (x1 - 2, -5), (x1 - 2, -2), (x0 - 2, -2)], "$key.shade", stroke="none")
    r.poly([(-sw / 2 + 0.5, -4), (sw / 2 - 0.5, -4), (sw / 2 - 0.5, -1.5), (-sw / 2 + 0.5, -1.5)],
           "$key.shade", stroke="none")
    r.ellipse(-P["Rx"] * 0.6, cy - P["Ry"] * 0.55, 3.0, 10, "$gloss", rotate=40, stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "chunky toy key with a thick round ring and a soft block bit",
        "simple": "cut-card key with an eight-sided ring and a two-tooth bit",
        "professional": "slender key with an oval ring, a collar band and a notched bit"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Key", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("colour", "silver", colours=SILVER[style])
    r.data["description"] = (f"{style.capitalize()} old-style gold key standing upright on its tip, ring on top, "
                             f"bit to the right: {LOOK[style]}; colour variant silver.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "key"),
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
        sheet.save(os.path.join(a.out, f"key-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
