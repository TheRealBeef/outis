#!/usr/bin/env python3
"""railway_track (a stretch of railway track) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the ballast bed, sleepers and both rails, one rigid piece) + deck (drawing-less
  spot on the near rail's top: a train attaches there, attach {"to": id, "part": "deck"});
- ``PROPS``: per style the bed edges, the sleeper row and the two rails;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + variant (sleepers wood / concrete).

    python scripts/dev/assets/items/railway_track.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/railway_track.py --style simple --save

A ground strip for scenery: a short straight piece seen from the side and a little above (the near embankment face,
the top of the bed with its row of sleepers, the far rail and the near rail); scenes tile it along the ground line
under a train. No default motion and no natural state.

Styles differ by shape language: rounded = one soft ballast hull, chunky round-cornered sleepers, pill rails, flat
colours with the embankment face in the shade tone; simple = a cut-card trapezoid bed, straight block sleepers,
bar rails, one straight-chord shade on the lower right; professional = real-ratio bed with a shaded slope, sleepers
with their end faces, rails with a dark web, a lit head and a gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, even, fillet, shade_split  # noqa: E402

META = dict(id="railway_track", name="railway track", emoji="1F6E4 FE0F", group="travel_places",
            subgroup="transport-ground",
            tags=["railway", "railroad", "track", "rails", "sleepers", "ties", "train track", "ground strip",
                  "scenery"],
            kind="place", template="object_rigid", size_cm={"h": 100, "w": 430, "d": 300}, drawn="side",
            main="ballast", tier=1, aliases=["railroad track", "train track", "rail track", "railway line"])

SKELETON = {"body": (None, 0), "deck": ("body", 2)}

PROPS = {
    "rounded": {"hw": 120, "sh": -12, "top": -56, "inset": (6, 16), "n": 7, "sw": 18, "s_near": -15, "s_far": -53,
                "far": (-45, 5, 3), "near": (-27, 6, 4)},
    "simple": {"hw": 120, "sh": -12, "top": -56, "inset": (6, 16), "n": 7, "sw": 17, "s_near": -15, "s_far": -53,
               "far": (-45, 7, 0), "near": (-27, 8, 0)},
    "professional": {"hw": 120, "sh": -10, "top": -56, "inset": (6, 16), "n": 8, "sw": 13, "s_near": -13,
                     "s_far": -53, "far": (-45, 4, 3), "near": (-27, 5, 4)},
}


def joints(P):
    return {"body": (0, 0), "deck": (0, P["near"][0])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def bed(P):
    """The bed outline: foot, shoulder, far edge (near face = foot -> shoulder)."""
    hw, sh, top = P["hw"], P["sh"], P["top"]
    i0, i1 = P["inset"]
    return [(-hw, 0), (hw, 0), (hw - i0, sh), (hw - i1, top), (-hw + i1, top), (-hw + i0, sh)]


def face(P):
    """The near embankment face (foot to shoulder)."""
    hw, sh = P["hw"], P["sh"]
    i0 = P["inset"][0]
    return [(-hw, 0), (hw, 0), (hw - i0, sh), (-hw + i0, sh)]


def sleeper_xs(P):
    n, hw, i1 = P["n"], P["hw"], P["inset"][1]
    span = 2 * (hw - i1) - P["sw"] - 10
    return [round(-span / 2 + span * k / (n - 1), 2) for k in range(n)]


def rail_x(P):
    return P["hw"] - P["inset"][1] + 2


def draw_rounded(r, J, P):
    part(r, J, "body")
    r.poly(even(fillet(bed(P), 9), 3), "$ballast", smooth=True)
    r.poly(even(fillet(face(P), [9, 9, 0, 0]), 3), "$ballast.shade", smooth=True, stroke="none")
    sw = P["sw"]
    for x in sleeper_xs(P):
        r.rrect(x - sw / 2, P["s_far"], sw, P["s_near"] - P["s_far"], 5, "$wood", stroke="none")
    rx = rail_x(P)
    for key in ("far", "near"):
        y, head, web = P[key]
        r.rrect(-rx, y + head - 1, 2 * rx, web + 1, (web + 1) / 2, "$steel.shade", stroke="none")
        r.rrect(-rx, y, 2 * rx, head, head / 2, "$steel", stroke="none")
    part(r, J, "deck")


def draw_simple(r, J, P):
    part(r, J, "body")
    pts = bed(P)
    r.poly(pts, "$ballast")
    _, dark = shade_split(pts, (P["hw"] * 0.15, 0), (P["hw"], P["top"] * 0.7), least=6)
    if dark:
        r.poly(dark, "$ballast.shade", stroke="none")
    sw = P["sw"]
    for x in sleeper_xs(P):
        r.rect(x - sw / 2, P["s_far"], sw, P["s_near"] - P["s_far"], "$wood", r=1.5, stroke="none")
    rx = rail_x(P)
    for key in ("far", "near"):
        y, head, web = P[key]
        r.rect(-rx, y, 2 * rx, head, "$steel", stroke="none")
    part(r, J, "deck")


def draw_professional(r, J, P):
    part(r, J, "body")
    r.poly(bed(P), "$ballast")
    r.poly(face(P), "$ballast.shade", stroke="none")
    sw = P["sw"]
    for x in sleeper_xs(P):
        r.poly([(x - sw / 2, P["s_far"]), (x + sw / 2, P["s_far"]), (x + sw / 2, P["s_near"]),
                (x - sw / 2, P["s_near"])], "$wood")
        r.poly([(x - sw / 2, P["s_near"] - 3), (x + sw / 2, P["s_near"] - 3), (x + sw / 2, P["s_near"]),
                (x - sw / 2, P["s_near"])], "$wood.shade", stroke="none")
    rx = rail_x(P)
    for key in ("far", "near"):
        y, head, web = P[key]
        r.poly([(-rx, y + head), (rx, y + head), (rx, y + head + web), (-rx, y + head + web)], "$steel.shade")
        r.poly([(-rx, y), (rx, y), (rx, y + head), (-rx, y + head)], "$steel")
    y, head, _ = P["near"]
    r.poly([(-rx + 6, y + 0.8), (-rx + 70, y + 0.8), (-rx + 66, y + 3.8), (-rx + 6, y + 3.8)], "$steel.light",
           stroke="none")
    part(r, J, "deck")


COLOURS = {
    "rounded": {"ballast": "#8d96a1", "wood": "#c98a4b", "steel": "#dbe2ea", "line": "#2f3a48"},
    "simple": {"ballast": "#8d96a1", "wood": "#c98a4b", "steel": "#dbe2ea", "line": "#4a5260"},
    "professional": {"ballast": "#9b9ea3", "wood": "#975f3c", "steel": "#d6dce3", "line": "#3a3f47"},
}
CONCRETE = {"rounded": {"wood": "#dfe3e8"}, "simple": {"wood": "#dfe3e8"}, "professional": {"wood": "#d0d4d9"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft grey ballast hull, chunky round-cornered sleepers and pill rails",
        "simple": "a cut-card trapezoid bed with one straight shade cut, block sleepers and bar rails",
        "professional": "a real-ratio ballast bed with a shaded slope, sleepers with end faces and steel rails with "
                        "a dark web and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("RailwayTrack", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.variant("sleepers", "concrete", colours=CONCRETE[style])
    r.data["description"] = (
        f"{style.capitalize()} railway track, a straight 4 m stretch seen from the side and a little above: "
        f"{LOOK[style]}; grey stone ballast, brown wooden sleepers, silver steel rails. A ground strip for scenery: "
        "tile it along the ground line or lay it on a ground layer under a train; the part deck is the near rail's "
        "top (attach {\"to\": <train>, \"part\": \"deck\"} stands the train on it). No default motion, no states. "
        "Variant sleepers: concrete (pale grey sleepers).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "railway_track"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"railway_track-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
