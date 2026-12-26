#!/usr/bin/env python3
"""Moon in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root on y 0: the moon; drawings plain = the crescent, disc = the whole face) + phase (the
  unlit side laid over the disc, one drawing per phase, empty by default), the same in every style;
- ``PROPS``: proportions per style (radius, crescent depth / tilt, craters);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the phase states (new ... waning crescent, crescent).

    python scripts/dev/assets/items/moon.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/moon.py --style simple --save

Styles differ by shape language: rounded = soft yellow crescent / disc with round craters, a soft lower crescent
shade, thick deep ink; simple = faceted crescent / 12-facet disc, hexagon craters, a straight-chord shade;
professional = smooth restrained pale-yellow crescent / disc, oval craters, hard shade + gloss streak, thin ink.
No face (a moon face is a face element attached to it). Sky prop at a nominal size (sky table: moon h 100).

Rig coords: y down, the lowest rim point on y 0, x 0 under the disc centre; light from the top left. Phases follow
the northern-hemisphere look: waxing lit on the right, waning lit on the left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="moon", name="moon", emoji="1F311", group="travel_places", subgroup="sky & weather",
            tags=["moon", "sky", "night", "lunar", "phase"], kind="prop", template="object_rigid",
            size_cm={"h": 100, "w": 100}, drawn="front", main="moon", tier=1, aliases=["crescent moon"])

SKELETON = {"body": (None, 0), "phase": ("body", 1)}

PHASES = {
    "new": ("all", 0.0),
    "waxing crescent": (-1, 0.55),
    "first quarter": (-1, 0.0),
    "waxing gibbous": (-1, -0.55),
    "full": (0, 0.0),
    "waning gibbous": (1, -0.55),
    "last quarter": (1, 0.0),
    "waning crescent": (1, 0.55),
}

PROPS = {
    "rounded": {"R": 60, "depth": 0.6, "tilt": -20,
                "craters": [(205, 0.5, 0.2), (130, 0.55, 0.13), (340, 0.45, 0.15)],
                "ccraters": [(165, 0.74, 0.15), (220, 0.8, 0.1)]},
    "simple": {"R": 60, "depth": 0.56, "tilt": -20,
               "craters": [(205, 0.5, 0.19), (125, 0.58, 0.12), (340, 0.45, 0.15)],
               "ccraters": [(165, 0.74, 0.14), (222, 0.8, 0.1)]},
    "professional": {"R": 60, "depth": 0.52, "tilt": -20,
                     "craters": [(190, 0.45, 0.16), (125, 0.6, 0.1), (330, 0.5, 0.13), (35, 0.55, 0.07)],
                     "ccraters": [(170, 0.76, 0.12), (205, 0.8, 0.07), (140, 0.78, 0.06)]},
}


def centre(P):
    return (0.0, -P["R"])


def joints(P):
    c = centre(P)
    return {"body": (0, 0), "phase": c}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, z=z, **({"std": pid} if pid == "body" else {}))


def at(P, ang_deg, d):
    cx, cy = centre(P)
    a = math.radians(ang_deg)
    return (round(cx + d * math.cos(a), 2), round(cy + d * math.sin(a), 2))


def crescent_pts(P, n, inset=0.0):
    """The moon's crescent: the rim from 60 round the left to 300 degrees (turned by tilt), the inner edge pulled
    in by depth at the middle, tapering to sharp horns (outis_anim.crescent)."""
    cx, cy = centre(P)
    rr = P["R"] - inset
    return crescent(cx, cy, rr, rr, 60, 300, P["R"] * P["depth"] - inset, n, rotate=P["tilt"])


def dark_pts(P, side, k, n_rim, n_term, inset=0.0):
    """Unlit side of a phase: the rim over the dark side (top -> bottom) and the terminator back (a half ellipse,
    bulging k of the radius into the lit side)."""
    cx, cy = centre(P)
    R = P["R"] - inset
    if side == "all":
        return [at(P, 180 * i / n_rim, R) for i in range(2 * n_rim)]
    rim = [at(P, 270 - 180 * i / n_rim, R) if side < 0 else at(P, -90 + 180 * i / n_rim, R) for i in range(n_rim + 1)]
    term = []
    for i in range(1, n_term):
        b = math.radians(90 - 180 * i / n_term)
        term.append((round(cx - side * k * R * math.cos(b), 2), round(cy + R * math.sin(b), 2)))
    return rim + term


def phase_name(s):
    return s.replace(" ", "_")


def draw_phases(r, J, P, n_rim, n_term, smooth, stroke="none"):
    part(r, J, "phase")
    for name, (side, k) in PHASES.items():
        if side == 0:
            continue
        r.draw(phase_name(name))
        kw = {} if stroke is None else {"stroke": stroke}
        r.poly(dark_pts(P, side, k, n_rim, n_term), "$dark", smooth=smooth and side != "all", **kw)
    r.draw()


def crater_at(P, ang, d, rad):
    x, y = at(P, ang, P["R"] * d)
    return x, y, P["R"] * rad


def draw_rounded(r, J, P):
    cx, cy = centre(P)
    R = P["R"]
    part(r, J, "body")
    r.poly(crescent_pts(P, 28), "$moon", smooth=True)
    r.poly(crescent(cx, cy, R - 2, R - 2, 75, 165, R * 0.2, 16), "$moon.shade", smooth=True, stroke="none")
    for ang, d, rad in P["ccraters"]:
        x, y, rr = crater_at(P, ang, d, rad)
        r.ellipse(x, y, rr, rr * 0.9, "$moon.shade", stroke="none")
    r.draw("disc")
    r.circle(cx, cy, R, "$moon")
    r.poly(crescent(cx, cy, R - 2, R - 2, -30, 140, R * 0.26, 24), "$moon.shade", smooth=True, stroke="none")
    for ang, d, rad in P["craters"]:
        x, y, rr = crater_at(P, ang, d, rad)
        r.ellipse(x, y, rr, rr * 0.9, "$moon.shade", stroke="none")
    r.draw()
    draw_phases(r, J, P, 24, 12, True)


def hexagon(x, y, rr):
    return [(round(x + rr * math.cos(math.radians(30 + 60 * i)), 2), round(y + rr * math.sin(math.radians(30 + 60 * i)), 2))
            for i in range(6)]


def draw_simple(r, J, P):
    cx, cy = centre(P)
    R = P["R"]
    part(r, J, "body")
    cres = crescent_pts(P, 8)
    r.poly(cres, "$moon")
    _lit, dark = chord_split(cres, (cx - R, cy + R * 0.72), (cx + R, cy + R * 0.3), least=6)
    if dark:
        r.poly(dark, "$moon.shade", stroke="none")
    for ang, d, rad in P["ccraters"]:
        r.poly(hexagon(*crater_at(P, ang, d, rad)), "$moon.shade", stroke="none")
    r.draw("disc")
    facets = [at(P, 30 * i, R) for i in range(12)]
    r.poly(facets, "$moon")
    for ang, d, rad in P["craters"]:
        r.poly(hexagon(*crater_at(P, ang, d, rad)), "$moon.shade", stroke="none")
    _lit, dark = chord_split([at(P, 30 * i, R - 1.5) for i in range(12)], (cx - R * 0.2, cy + R),
                             (cx + R, cy - R * 0.2), least=6)
    if dark:
        r.poly(dark, "$moon.shade", stroke="none")
    r.draw()
    draw_phases(r, J, P, 6, 4, False)


def gloss(P, a0, a1, d, w):
    n = 8
    out = [at(P, a0 + (a1 - a0) * i / n, P["R"] * d) for i in range(n + 1)]
    out += [at(P, a0 + (a1 - a0) * i / n, P["R"] * (d - w * math.sin(math.pi * i / n))) for i in range(n - 1, 0, -1)]
    return out


def draw_professional(r, J, P):
    cx, cy = centre(P)
    R = P["R"]
    part(r, J, "body")
    r.poly(crescent_pts(P, 28), "$moon", smooth=True)
    r.poly(crescent(cx, cy, R - 1.5, R - 1.5, 60, 170, R * 0.16, 16), "$moon.shade", smooth=True, stroke="none")
    for ang, d, rad in P["ccraters"]:
        x, y, rr = crater_at(P, ang, d, rad)
        r.ellipse(x, y, rr, rr * 0.8, "$moon.shade", stroke="none")
    r.poly(gloss(P, 222, 250, 0.9, 0.07), "#ffffff", smooth=True, stroke="none")
    r.draw("disc")
    r.circle(cx, cy, R, "$moon")
    r.poly(crescent(cx, cy, R - 1.5, R - 1.5, -20, 150, R * 0.2, 24), "$moon.shade", smooth=True, stroke="none")
    for ang, d, rad in P["craters"]:
        x, y, rr = crater_at(P, ang, d, rad)
        r.ellipse(x, y, rr, rr * 0.8, "$moon.shade", stroke="none")
    r.poly(gloss(P, 198, 234, 0.84, 0.08), "#ffffff", smooth=True, stroke="none")
    r.draw()
    draw_phases(r, J, P, 24, 12, True)


COLOURS = {
    "rounded": {"moon": "#ffe066", "dark": "#5d6b8a", "line": "#5a3a10"},
    "simple": {"moon": "#ffd23f", "dark": "#66728c", "line": "#94620f"},
    "professional": {"moon": "#e8cf7a", "dark": "#5b6475", "line": "#5f4614"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft chunky crescent with round craters", "simple": "faceted crescent with hexagon craters",
        "professional": "smooth pale crescent with oval craters and a gloss streak"}


def add_states(r):
    r.state("crescent", {"body": {"swap": "plain"}, "phase": {"swap": "plain"}})
    for name, (side, _k) in PHASES.items():
        r.state(name, {"body": {"swap": "disc"}, "phase": {"swap": "plain" if side == 0 else phase_name(name)}})


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Moon", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    add_states(r)
    r.data["description"] = (f"{style.capitalize()} moon: {LOOK[style]}; state = the phase (new, waxing crescent, "
                             "first quarter, waxing gibbous, full, waning gibbous, last quarter, waning crescent: "
                             "the whole disc with the unlit side blue-grey; crescent = the plain crescent). No face. "
                             "Sky prop at a nominal size: scale it in the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch2b", "moon"),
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
        sheet.save(os.path.join(a.out, f"moon-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
