#!/usr/bin/env python3
"""Sun in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root on y 0, the disc) + prop (the ray ring behind it, pivot at the disc centre: sway turns
  the rays), the same in every style;
- ``PROPS``: proportions per style (disc radius, ray count / length / width, gap);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/sun.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/sun.py --style simple --save

Styles differ by shape language: rounded = round yellow disc, 8 chunky orange pill rays, soft lower-right crescent,
thick deep ink; simple = 12-facet disc with a straight-chord shade, 8 sharp triangle rays, mid-dark ink;
professional = smooth restrained-yellow disc, 16 slim rays (long / short), hard shade crescent + white gloss streak.
No face (the emoji's sun has none). Sky things have no real size: size_cm is a nominal sky-prop size.

Rig coords: y down, the lowest ray tip on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent as shared_crescent  # noqa: E402

META = dict(id="sun", name="sun", emoji="2600 FE0F", group="travel_places", subgroup="sky & weather",
            tags=["sun", "sky", "weather", "sunny", "summer"], kind="prop", template="object_rigid",
            size_cm={"h": 100, "w": 100}, drawn="front", main="sun", tier=1, aliases=["sunshine"])

SKELETON = {"body": (None, 0), "prop": ("body", -1)}

PROPS = {
    "rounded": {"R": 50, "n": 8, "L": 84, "gap": 11, "w": 15, "short": 1.0},
    "simple": {"R": 48, "n": 8, "L": 84, "gap": 8, "w": 22, "short": 1.0},
    "professional": {"R": 46, "n": 16, "L": 84, "gap": 6, "w": 11, "short": 0.6},
}


def centre(P):
    return (0.0, -P["L"])


def joints(P):
    return {"body": (0, 0), "prop": centre(P)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def at(P, ang_deg, d, side=0.0):
    """Point d from the centre along angle ang (0 = right, 90 = down), shifted side across it."""
    cx, cy = centre(P)
    a = math.radians(ang_deg)
    return (cx + d * math.cos(a) - side * math.sin(a), cy + d * math.sin(a) + side * math.cos(a))


def rays(P):
    """(angle, base distance, tip distance, base width) per ray; ray 0 points straight down (the tip on y 0)."""
    out = []
    for i in range(P["n"]):
        ang = 90 + 360 * i / P["n"]
        base = P["R"] + P["gap"]
        tip = P["L"] if i % 2 == 0 else base + (P["L"] - base) * P["short"]
        out.append((ang, base, tip, P["w"] * (1 if i % 2 == 0 else 0.85)))
    return out


def crescent(P, a0, a1, k, n=24, inset=0.0):
    """Crescent along the disc rim from angle a0 to a1 (degrees), its inner edge pulled in by (1 - k) of the
    radius: the shared outis_anim.crescent on the disc."""
    rr = P["R"] - inset
    cx, cy = centre(P)
    return shared_crescent(cx, cy, rr, rr, a0, a1, rr * (1 - k), n)


def draw_rounded(r, J, P):
    cx, cy = centre(P)
    part(r, J, "prop")
    for ang, base, tip, w in rays(P):
        rad = w / 2
        r.capsule(list(at(P, ang, base + rad)), list(at(P, ang, tip - rad)), rad, fill="$ray")
    part(r, J, "body").circle(cx, cy, P["R"], "$sun")
    r.poly(crescent(P, -30, 140, 0.72, inset=1.5), "$sun.shade", smooth=True, stroke="none")


def draw_simple(r, J, P):
    part(r, J, "prop")
    for ang, base, tip, w in rays(P):
        r.poly([at(P, ang, base, -w / 2), at(P, ang, tip), at(P, ang, base, w / 2)], "$ray")
    facets = [at(P, 15 + 30 * i, P["R"]) for i in range(12)]
    part(r, J, "body").poly(facets, "$sun")
    r.poly([at(P, 15 + 30 * i, P["R"] - 1.5) for i in range(4)], "$sun.shade", stroke="none")


def draw_professional(r, J, P):
    cx, cy = centre(P)
    part(r, J, "prop")
    for ang, base, tip, w in rays(P):
        r.poly([at(P, ang, base, -w / 2), at(P, ang, (base + tip) / 2, -w * 0.32), at(P, ang, tip),
                at(P, ang, (base + tip) / 2, w * 0.32), at(P, ang, base, w / 2)], "$ray")
    part(r, J, "body").circle(cx, cy, P["R"], "$sun")
    r.poly(crescent(P, -20, 150, 0.78, inset=1.5), "$sun.shade", smooth=True, stroke="none")
    g = [at(P, 200 + 50 * i / 8, P["R"] * 0.74) for i in range(9)]
    g += [at(P, 200 + 50 * i / 8, P["R"] * (0.74 - 0.14 * math.sin(math.pi * i / 8))) for i in range(8, -1, -1)][1:-1]
    r.poly(g, "#ffffff", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"sun": "#ffd23f", "ray": "#ff7a2e", "line": "#5a3a10"},
    "simple": {"sun": "#ffd23f", "ray": "#ff9a2e", "line": "#94620f"},
    "professional": {"sun": "#e2b843", "ray": "#d9843a", "line": "#5f4614"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "round disc with eight chunky pill rays", "simple": "faceted disc with eight sharp triangle rays",
        "professional": "smooth disc with sixteen slim rays, long and short, and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Sun", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} sun: {LOOK[style]} behind it (part prop: sway turns the rays). "
                             "No face. Sky prop at a nominal size: scale it in the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "sun"),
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
        sheet.save(os.path.join(a.out, f"sun-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
