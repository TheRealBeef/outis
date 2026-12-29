#!/usr/bin/env python3
""""folding hand fan" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the hub and its rivet, on y 0, in front) + pleat_1 ... pleat_12 (half pleats left to
  right, each with its own piece of leaf and stick, lit and shaded faces in turn) + guard_l (behind) + guard_r (in
  front), every one pivoting on the rivet;
- ``PROPS``: proportions per style (leaf radius, where the leaf starts, hub, guard widths);
- ``draw_<style>(r, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (open, half_open, closed).

    python scripts/dev/assets/items/folding_hand_fan.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/folding_hand_fan.py --style simple --save

Drawn front (the flat face). The fan folds as the real one does: every half pleat turns about the rivet until the
stack is one half pleat wide under the front guard; no drawing swaps.
Rig coords: y down, ground at y 0, x 0 on the rivet; angles from straight up, + clockwise; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, even, fillet  # noqa: E402

META = dict(id="folding_hand_fan", name="folding hand fan", emoji="1FAAD", group="objects", subgroup="clothing",
            tags=["fan", "hand fan", "folding fan", "cooling", "hot", "flutter", "dance", "accessory"],
            kind="object", template="object_rigid", drawn="front", main="leaf", tier=2,
            aliases=["fan", "hand fan", "paper fan", "folding fan"], size_cm={"h": 24, "w": 42})

N = 12          # half pleats
STEP = 12.0     # degrees each
SPAN = N * STEP
LAP = 0.8       # degrees a half pleat reaches under the next one
CLOSED = 38.0   # the folded fan leans to the right

PLEATS = [f"pleat_{i + 1}" for i in range(N)]
SKELETON = {"guard_l": 1, **{pid: 2 + i for i, pid in enumerate(PLEATS)}, "guard_r": 2 + N, "body": 3 + N}

PROPS = {
    "rounded": {"R": 132, "leaf": 60, "hub": 15, "rivet": 7, "g0": 14, "g1": 19, "band": (0.72, 0.86)},
    "simple": {"R": 136, "leaf": 62, "hub": 12, "rivet": 6, "g0": 11, "g1": 16, "band": (0.76, 0.88)},
    "professional": {"R": 142, "leaf": 68, "hub": 9, "rivet": 3.8, "g0": 7, "g1": 11, "band": (0.83, 0.90)},
}


def centre(i):
    """Angle of half pleat i's middle when open."""
    return -SPAN / 2 + STEP * (i + 0.5)


def at(P, ang, rad):
    """Point ``rad`` from the rivet at ``ang`` (from straight up, + clockwise)."""
    a = math.radians(ang)
    return [round(rad * math.sin(a), 2), round(-P["hub"] - rad * math.cos(a), 2)]


def edges(i):
    a = -SPAN / 2 + STEP * i
    return a, a + STEP


def sector(P, a0, a1, r0, r1, n=4):
    """A piece of ring between two angles; r1 is a number or a function of the angle."""
    out = r1 if callable(r1) else (lambda _a: r1)
    angs = [a0 + (a1 - a0) * j / n for j in range(n + 1)]
    return [at(P, a, out(a)) for a in angs] + [at(P, a, r0) for a in angs[::-1]]


def bar(P, ang, r0, r1, w0, w1):
    """A straight tapered stick along ``ang`` (widths across)."""
    a = math.radians(ang)
    ux, uy, nx, ny = math.sin(a), -math.cos(a), math.cos(a), math.sin(a)
    pts = []
    for rad, w in ((r0, -w0), (r1, -w1), (r1, w1), (r0, w0)):
        pts.append([round(ux * rad + nx * w / 2, 2), round(-P["hub"] + uy * rad + ny * w / 2, 2)])
    return pts


def part(r, P, pid):
    if pid == "body":
        return r.part("body", [0, -P["hub"]], std="body", z=3 + N)
    return r.part(pid, [0, -P["hub"]], parent="body", z=SKELETON[pid])


def soft_sector(P, a0, a1, r0, r1, rad, n=4):
    """sector() with its four corners rounded (rounded style)."""
    pts = sector(P, a0, a1, r0, r1, n)
    pts = pts[:n + 1] + [pts[n + 1], pts[-1]]
    corners = {0, n, n + 1, n + 2}
    return fillet(pts, [rad if j in corners else 0 for j in range(len(pts))], 8)


def tone(i):
    return "" if i % 2 == 0 else ".shade"


def tuck(i):
    """Degrees the cream band reaches over the pleat before it, so no hairline of leaf shows at the fold."""
    return 0.4 if i else 0.0


def scallop(P, i, depth):
    """Rim radius over the whole pleat (two halves) half pleat i belongs to: a soft lobe."""
    a0 = -SPAN / 2 + STEP * 2 * (i // 2)

    def rim(a):
        f = min(1.0, max(0.0, (a - a0) / (2 * STEP)))
        return P["R"] - depth + depth * math.sin(math.pi * f) ** 0.7
    return rim


def draw_rounded(r, P):
    part(r, P, "body")
    r.circle(0, -P["hub"], P["hub"], "$stick")
    r.circle(0, -P["hub"], P["rivet"], "$trim", stroke="none")
    part(r, P, "guard_l")
    a = -SPAN / 2
    r.poly(even(fillet(bar(P, a, 0, P["R"] - 5, P["g0"], P["g1"]), 6), 3), "$stick.shade", smooth=True)
    for i, pid in enumerate(PLEATS):
        part(r, P, pid)
        a0, a1 = edges(i)
        a1 += LAP
        t = tone(i)
        r.poly(soft_sector(P, a0, a1, P["leaf"] - 4, scallop(P, i, 6), 1.8), "$leaf" + t)
        r.poly(soft_sector(P, a0, a1, 10, P["leaf"], 1.0), "$stick" + t)
        b0, b1 = P["band"]
        r.poly(sector(P, a0 - tuck(i), a1, P["R"] * b0, P["R"] * b1, 3), "$trim" + t, stroke="none")
    part(r, P, "guard_r")
    r.poly(even(fillet(bar(P, SPAN / 2, 0, P["R"] - 5, P["g0"], P["g1"]), 6), 3), "$stick", smooth=True)


def facet_rim(P, i):
    """Simple's rim: one straight chord over the whole pleat."""
    a0 = -SPAN / 2 + STEP * 2 * (i // 2)

    def rim(a):
        return P["R"] * math.cos(math.radians(STEP)) / math.cos(math.radians(min(max(a - a0, 0), 2 * STEP) - STEP))
    return rim


def draw_simple(r, P):
    part(r, P, "body")
    h = P["hub"]
    r.poly([[h / math.cos(math.radians(22.5)) * math.cos(math.radians(45 * k + 22.5)),
             -h + h / math.cos(math.radians(22.5)) * math.sin(math.radians(45 * k + 22.5))] for k in range(8)], "$stick")
    r.circle(0, -h, P["rivet"], "$trim", stroke="none")
    part(r, P, "guard_l")
    r.poly(fillet(bar(P, -SPAN / 2, 0, P["R"], P["g0"], P["g1"]), 2), "$stick.shade")
    for i, pid in enumerate(PLEATS):
        part(r, P, pid)
        a0, a1 = edges(i)
        a1 += LAP
        t = tone(i)
        rim = facet_rim(P, i)
        r.poly(sector(P, a0, a1, P["leaf"] - 3, rim, 1), "$leaf" + t)
        r.poly(sector(P, a0, a1, 2, P["leaf"], 1), "$stick" + t)
        b0, b1 = P["band"]
        r.poly(sector(P, a0 - tuck(i), a1, P["R"] * b0, lambda a: rim(a) * b1, 1), "$trim" + t, stroke="none")
    part(r, P, "guard_r")
    r.poly(fillet(bar(P, SPAN / 2, 0, P["R"], P["g0"], P["g1"]), 2), "$stick")


def draw_professional(r, P):
    part(r, P, "body")
    r.circle(0, -P["hub"], P["hub"], "$stick")
    r.circle(0, -P["hub"], P["rivet"], "$trim")
    part(r, P, "guard_l")
    r.poly(fillet(bar(P, -SPAN / 2, 0, P["R"] - 3, P["g0"], P["g1"]), 2.5), "$stick.shade")
    for i, pid in enumerate(PLEATS):
        part(r, P, pid)
        a0, a1 = edges(i)
        t = tone(i)
        hi, lo = P["R"], P["R"] - 5   # fold ridges stand prouder than the valleys: a zigzag rim
        ra, rb = (lo, hi) if i % 2 == 0 else (hi, lo)

        def rim(a):
            return ra + (rb - ra) * min(1.0, (a - a0) / STEP)
        mid = centre(i)
        if i % 2 == 0:  # one stick a pleat, daylight between them
            r.poly(bar(P, mid, 0, P["leaf"] + 6, 5.5, 7), "$stick")
        r.poly(sector(P, a0, a1 + LAP, P["leaf"], rim, 2), "$leaf" + t)
        b0, b1 = P["band"]
        r.poly(sector(P, a0 - tuck(i), a1 + LAP, P["R"] * b0, P["R"] * b1, 2), "$trim" + t, stroke="none")
        if i in (2, 4):
            r.poly(sector(P, a0 + 3.5, a0 + 6.5, P["R"] * 0.56, P["R"] * 0.78, 1), "$leaf.light", stroke="none")
    part(r, P, "guard_r")
    r.poly(fillet(bar(P, SPAN / 2, 0, P["R"] - 3, P["g0"], P["g1"]), 2.5), "$stick")
    r.poly(bar(P, SPAN / 2 - 1.2, P["R"] * 0.25, P["R"] * 0.88, 1.6, 2.2), "$stick.light", stroke="none")


COLOURS = {
    "rounded": {"leaf": "#e8443a", "stick": "#f0b040", "trim": "#fff3dc", "line": "#5a1410"},
    "simple": {"leaf": "#e8443a", "stick": "#d9984f", "trim": "#fff3dc", "line": "#891710"},
    "professional": {"leaf": "#c94a3f", "stick": "#cf9f6e", "trim": "#f8efdc", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def fold(k, lean):
    """Every part's turn when the fan is k open (1 = open, 0 = one half pleat wide) about ``lean``."""
    pose = {pid: {"rotate": round(lean + centre(i) * k - centre(i), 2)} for i, pid in enumerate(PLEATS)}
    g = SPAN / 2
    pose["guard_l"] = {"rotate": round(lean - g * k + g, 2)}
    pose["guard_r"] = {"rotate": round(lean + g * k - g, 2)}
    return pose


def build(style: str) -> Rig:
    """One style of the folding hand fan: the shared skeleton and metadata, that style's drawing, view, states."""
    P = PROPS[style]
    r = Rig("Folding hand fan", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, P)
    r.view("front", {})
    r.state("open", fold(1.0, 0.0))
    r.state("half_open", fold(0.45, 18.0))
    r.state("closed", fold(0.0, CLOSED))
    r.wear("hand_r", "centre", fit="held", spot=at(P, 0, P["leaf"] * 0.3))
    r.data["description"] = (f"{style.capitalize()} red folding hand fan with a cream band and wooden sticks, "
                             "face-on, open; states open, half_open, closed (the pleats fold about the rivet). "
                             + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                  "folding_hand_fan"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"folding_hand_fan-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
