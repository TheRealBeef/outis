#!/usr/bin/env python3
"""Rock in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making assets prompt):
SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A single grey boulder on the ground: a flat base,
a high crown left of centre, a level sitting top and a lower shoulder on the right.

- ``SKELETON``: body (root, on y 0) and seat (drawing-less, on the level top: where someone sits or a bird lands);
- ``PROPS``: the height of the level top and the outline per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the sandstone colour variant.

    python scripts/dev/assets/items/rock.py                        # every style: check sheets
    python scripts/dev/assets/items/rock.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the middle. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, convex, fillet, soft, split_pieces  # noqa: E402

META = dict(id="rock", name="rock", emoji="1FAA8", group="travel_places", subgroup="place-building", tier=2,
            tags=["rock", "stone", "boulder", "nature", "grey", "seat"], kind="prop", template="object_rigid",
            drawn="side", main="rock")
SIZE = {"h": 50, "w": 75, "d": 55}

SKELETON = {"body": (None, 0), "seat": ("body", 1)}

PROPS = {
    "rounded": {
        "seat": (-14, -112),
        "hull": [(-84, 0), (-92, -34), (-72, -84), (-44, -113), (14, -113), (36, -78), (74, -72), (92, -30),
                 (82, 0)],
    },
    "simple": {
        "seat": (-14, -112),
        "hull": [(-78, 0), (-88, -30), (-68, -82), (-40, -112), (16, -112), (42, -80), (70, -66), (88, -24), (78, 0)],
    },
    "professional": {
        "seat": (-12, -110),
        "hull": [(-80, 0), (-88, -12), (-84, -40), (-70, -62), (-62, -88), (-38, -108), (-10, -111), (20, -109),
                 (38, -92), (46, -76), (70, -64), (80, -42), (88, -18), (82, 0)],
    },
}


def joints(P):
    return {"body": (0, 0), "seat": P["seat"]}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = pid if pid == "body" else None
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def patch(r, pts, hull, fill):
    """A face kept inside the hull (the hull may be concave: one polygon per piece)."""
    for pc in split_pieces(clip(hull, convex(pts))):
        r.poly(pc, fill, stroke="none")


def draw_rounded(r, J, P):
    hull = soft(P["hull"], 20, count=64)
    part(r, J, "body").poly(hull, "$rock", smooth=True)
    # the soft lower-right shade, up the shoulder to the outline
    lobe = [(58 + 64 * math.cos(math.tau * i / 48), -10 + 48 * math.sin(math.tau * i / 48)) for i in range(48)]
    patch(r, lobe, hull, "$rock.shade")
    # dimples
    r.capsule([-54, -62], [-44, -74], 4.5, fill="$rock.shade", stroke="none")
    r.ellipse(-50, -34, 7, 5, "$rock.shade", stroke="none")
    r.ellipse(6, -84, 6, 4.5, "$rock.shade", stroke="none")


def draw_simple(r, J, P):
    hull = P["hull"]
    part(r, J, "body").poly(hull, "$rock")
    # the faces turned from the light: cut by straight chords
    patch(r, [(16, -112), (4, -66), (26, 0), (120, 0), (120, -112)], hull, "$rock.shade")
    # chips on the lit face
    r.poly([(-58, -56), (-42, -64), (-38, -57), (-54, -49)], "$rock.shade", stroke="none")
    r.poly([(-40, -22), (-22, -26), (-20, -19), (-36, -15)], "$rock.shade", stroke="none")


def draw_professional(r, J, P):
    hull = fillet(P["hull"], 4)
    part(r, J, "body").poly(hull, "$rock")
    # the level top catches the light
    patch(r, [(-68, -80), (-62, -120), (60, -120), (38, -92), (10, -86)], hull, "$rock.light")
    # right-hand faces (two overlapping pieces, bent at the middle) and the undercut
    patch(r, [(10, -86), (38, -92), (120, -92), (120, -40), (22, -48)], hull, "$rock.shade")
    patch(r, [(22, -50), (120, -50), (120, 0), (20, 0), (6, -18)], hull, "$rock.shade")
    patch(r, [(-90, -9), (-50, -13), (-8, -7), (21, 0), (-90, 0)], hull, "$rock.shade")
    # the shoulder's own lit top
    patch(r, [(46, -76), (70, -64), (76, -52), (50, -54), (36, -66)], hull, "$rock")
    # cracks: thin wedges
    r.poly([(-28, -83), (-23, -84), (-26, -68), (-18, -52), (-22, -38), (-23, -52), (-31, -69)], "$rock.shade",
           stroke="none")
    r.poly([(-22, -56), (-8, -46), (-20, -51)], "$rock.shade", stroke="none")
    r.poly([(-70, -44), (-54, -38), (-48, -28), (-57, -35)], "$rock.shade", stroke="none")


COLOURS = {
    "rounded": {"rock": "#9aa3ad", "line": "#2f3740"},
    "simple": {"rock": "#9aa3ad", "line": "#474f59"},
    "professional": {"rock": "#9b9ea3", "line": "#3c3f44"},
}
BROWN = {
    "rounded": {"rock": "#c98a4b", "line": "#4f3015"},
    "simple": {"rock": "#c98a4b", "line": "#775027"},
    "professional": {"rock": "#b08a66", "line": "#47372a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one fat soft hull with a soft lower-right shade and a few dimples",
        "simple": "a faceted cut-card block with one straight-cut shade face and two chips",
        "professional": "an angular boulder with a lit top face, shaded right faces and fine cracks"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Rock", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    part(r, J, "seat")
    r.view("side", {})
    r.variant("colour", "brown", colours=BROWN[style])
    r.data["description"] = (f"{style.capitalize()} rock, a knee-high boulder on the ground, side: {LOOK[style]}; "
                             "stays put (no moving parts); part seat = the level top, where someone sits or an "
                             "animal stands; colour variant brown (sandstone; grey default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3",
                                                  "rock"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"rock-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
