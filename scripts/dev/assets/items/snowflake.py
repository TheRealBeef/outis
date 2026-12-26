#!/usr/bin/env python3
"""Snowflake in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole crystal standing on its lower arm tip at y 0), the same in every style;
- ``PROPS``: proportions per style (arm reach, arm / branch widths, branch places, centre size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the white colour variant.

    python scripts/dev/assets/items/snowflake.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/snowflake.py --style simple --save

Styles differ by shape language: rounded = six chunky pill arms with ball tips, one stubby pill V each, a round
hub, flat (no shade, no gloss); simple = cut-card crystal: straight-sided arms with pointed tips, one tapered V
each, a hexagon hub, the lower-right half of every arm and of the hub in one hard shade; professional = slim real
dendrite: two branch pairs per arm, a hexagonal plate with a pale inner facet, hard bevel shade on the lower-right
side of each arm and a white gloss streak on the plate.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="snowflake", name="snowflake", emoji="2744", group="travel_places", subgroup="sky & weather",
            tags=["snowflake", "snow", "winter", "cold", "ice", "weather", "frost"], kind="prop",
            template="object_rigid", size_cm={"h": 1.0, "w": 0.87}, drawn="side", main="ice", tier=1,
            aliases=["snow flake", "snow crystal"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"reach": 64, "aw": 9.5, "bw": 6, "branches": [(0.5, 21, 38)], "hub": 21, "tip": 14, "ball": 9.5},
    "simple": {"reach": 74, "aw": 6.5, "bw": 5.5, "branches": [(0.55, 24, 50)], "hub": 19, "tip": 11},
    "professional": {"reach": 75, "aw": 3.6, "bw": 2.6, "branches": [(0.42, 20, 58), (0.68, 14, 58)], "hub": 17,
                     "tip": 8},
}
ARMS = [90 + 60 * k for k in range(6)]


def centre(P):
    return 0.0, -(P["reach"] + P.get("ball", 0))


def joints(P):
    return {"body": centre(P)}


def at(C, ang, along, across=0.0):
    """Point ``along`` the arm at angle ``ang`` from the centre C, ``across`` it (+ = clockwise side)."""
    a = math.radians(ang)
    d, n = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
    return C[0] + d[0] * along + n[0] * across, C[1] + d[1] * along + n[1] * across


def shade_side(ang):
    """+1 / -1: the arm's side facing the lower right (light from the top left)."""
    a = math.radians(ang)
    n = (-math.sin(a), math.cos(a))
    return 1 if n[0] + n[1] > 0 else -1


def hexagon(C, r, rot=90):
    return [(C[0] + r * math.cos(math.radians(rot + 60 * k)), C[1] + r * math.sin(math.radians(rot + 60 * k)))
            for k in range(6)]


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def draw_rounded(r, J, P):
    C = J["body"]
    part(r, J, "body")
    for ang in ARMS:
        r.capsule(C, at(C, ang, P["reach"]), P["aw"], fill="$ice")
        for s, length, off in P["branches"]:
            base = at(C, ang, P["reach"] * s)
            for sg in (-1, 1):
                tip = (base[0] + length * math.cos(math.radians(ang + sg * off)),
                       base[1] + length * math.sin(math.radians(ang + sg * off)))
                r.capsule(base, tip, P["bw"], fill="$ice")
        r.circle(*at(C, ang, P["reach"]), P["ball"], "$ice")
    r.circle(*C, P["hub"], "$ice")
    r.circle(*C, P["hub"] * 0.52, "$frost", stroke="none")


def arm_poly(C, ang, P):
    L, w, t = P["reach"], P["aw"], P["tip"]
    return [at(C, ang, 0, -w), at(C, ang, L - t, -w), at(C, ang, L, 0), at(C, ang, L - t, w), at(C, ang, 0, w)]


def branch_poly(base, ang, length, w, tip):
    a = math.radians(ang)
    d, n = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))

    def p(u, v):
        return base[0] + d[0] * u + n[0] * v, base[1] + d[1] * u + n[1] * v
    return [p(-w, -w), p(length - tip, -w * 0.75), p(length, 0), p(length - tip, w * 0.75), p(-w, w)]


def draw_simple(r, J, P):
    C = J["body"]
    part(r, J, "body")
    for ang in ARMS:
        r.poly(arm_poly(C, ang, P), "$ice")
        for s, length, off in P["branches"]:
            base = at(C, ang, P["reach"] * s)
            for sg in (-1, 1):
                r.poly(branch_poly(base, ang + sg * off, length, P["bw"], P["tip"] * 0.7), "$ice")
    r.poly(hexagon(C, P["hub"]), "$ice")
    for ang in ARMS:
        s = shade_side(ang)
        L, w, t = P["reach"], P["aw"], P["tip"]
        r.poly([at(C, ang, P["hub"] * 0.5, 0), at(C, ang, L, 0), at(C, ang, L - t, s * w),
                at(C, ang, P["hub"] * 0.5, s * w)], "$ice.shade", stroke="none")
    hx = hexagon(C, P["hub"])
    r.poly([hx[5], hx[0], hx[1], hx[2]], "$ice.shade", stroke="none")
    r.poly(hexagon(C, P["hub"] * 0.42), "$frost", stroke="none")


def dendrite(C, ang, P):
    """One arm and its branches as ONE outline (no seams where branches meet the arm): up the -side, round the
    tip, back down the +side; every branch inserted where its edges meet the arm's edge."""
    L, w, t, bw = P["reach"], P["aw"], P["tip"], P["bw"]
    side = [(0.0, w)]
    for frac, length, off in sorted(P["branches"]):
        d, o = L * frac, math.radians(off)
        cu, su = math.cos(o), math.sin(o)

        def b(u, v):
            return d + u * cu - v * su, u * su + v * cu
        root_lo = b((w - bw * cu) / su, bw)
        root_hi = b((w + bw * cu) / su, -bw)
        tt = t * 0.8
        side += [root_lo, b(length - tt, bw * 0.75), b(length, 0), b(length - tt, -bw * 0.75), root_hi]
    side.append((L - t, w))
    pts = [at(C, ang, a, -c) for a, c in side] + [at(C, ang, L, 0)] + [at(C, ang, a, c) for a, c in reversed(side)]
    return pts


def draw_professional(r, J, P):
    C = J["body"]
    part(r, J, "body")
    L, w, t = P["reach"], P["aw"], P["tip"]
    for ang in ARMS:
        r.poly(dendrite(C, ang, P), "$ice")
    for ang in ARMS:
        s = shade_side(ang)
        r.poly([at(C, ang, P["hub"] * 0.8, s * w * 0.1), at(C, ang, L - 3, s * 0.4), at(C, ang, L - t, s * w * 0.85),
                at(C, ang, P["hub"] * 0.8, s * w * 0.85)], "$ice.shade", stroke="none")
    r.poly(hexagon(C, P["hub"]), "$ice")
    hx = hexagon(C, P["hub"])
    r.poly([hx[5], hx[0], hx[1], hx[2]], "$ice.shade", stroke="none")
    r.poly(hexagon(C, P["hub"] * 0.6), "$frost")
    r.ellipse(C[0] - P["hub"] * 0.3, C[1] - P["hub"] * 0.32, P["hub"] * 0.26, P["hub"] * 0.09, "#ffffff",
              rotate=-40, stroke="none")


COLOURS = {
    "rounded": {"ice": "#5cb4ff", "frost": "#eef8ff", "line": "#0f3a66"},
    "simple": {"ice": "#7cc4f5", "frost": "#eef8ff", "line": "#235a85"},
    "professional": {"ice": "#7fb0d8", "frost": "#e6f1fa", "line": "#2c4a63"},
}
WHITE = {
    "rounded": {"ice": "#f4f8fc", "frost": "#bfe3ff", "line": "#3a5670"},
    "simple": {"ice": "#f4f8fc", "frost": "#bfe3ff", "line": "#4a6680"},
    "professional": {"ice": "#f2f5f8", "frost": "#cfe3f2", "line": "#4a5f72"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky pill arms with ball tips and a round hub",
        "simple": "straight-sided arms with pointed tips, a hexagon hub, hard half shade",
        "professional": "slim branched arms, a hexagonal plate, bevel shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Snowflake", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "white", colours=WHITE[style])
    r.data["description"] = f"{style.capitalize()} snowflake, six arms: {LOOK[style]}; colour variant white."
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "snowflake"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"snowflake-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
