#!/usr/bin/env python3
"""Derelict house in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: a tall gabled bay and a low wing with a sagging, holed roof), chimney (broken,
  behind the roof), door (hangs crooked, hinged at its left edge), shutter (hangs by its top hinge), weeds;
- states: closed / open (the door), windy (door half open, shutter swung out);
- ``draw_<style>(r)``: that style's own shapes; ``build(style)``: skeleton + drawing + metadata + states.

    python scripts/dev/assets/items/derelict_house.py --out <folder>            # check sheets, no save
    python scripts/dev/assets/items/derelict_house.py --style simple --save

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, shade_split  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402
import _rounded  # noqa: E402

META = dict(id="derelict_house", name="derelict house", emoji="1F3DA FE0F", group="travel_places",
            subgroup="place-building", kind="place", template="object_rigid", size_cm={"h": 760, "w": 880},
            drawn="side", main="walls", tier=2, aliases=["abandoned house", "ruined house", "old house"],
            tags=["house", "derelict", "abandoned", "ruin", "haunted", "old", "building", "place"])

# joints: door = its left (hinge) edge at the sill, shutter = the hinge at its top corner
SKELETON = {"chimney": ("body", -1), "body": (None, 0), "door": ("body", 1), "shutter": ("body", 2),
            "weeds": ("body", 3)}
JOINTS = {
    "rounded": {"body": (0, 0), "chimney": (54, -90), "door": (16, 0), "shutter": (-22, -58), "weeds": (0, 0)},
    "simple": {"body": (0, 0), "chimney": (54, -90), "door": (16, 0), "shutter": (-22, -58), "weeds": (0, 0)},
    "professional": {"body": (0, 0), "chimney": (56, -86), "door": (18, -3), "shutter": (-24, -58), "weeds": (0, 0)},
}


def turn(pts, about, deg):
    """The points turned ``deg`` clockwise about a point."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    ax, ay = about
    return [[round(ax + (x - ax) * c - (y - ay) * s, 2), round(ay + (x - ax) * s + (y - ay) * c, 2)] for x, y in pts]


def box(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def plank(cx, cy, length, width, deg):
    return turn(box(cx - length / 2, cy - width / 2, length, width), (cx, cy), deg)


def soft(r, pts, fill, rad=4.0, **kw):
    return _rounded.rpoly(r, pts, fill, rad=rad, **kw)


def draw_rounded(r, part):
    flat = {"stroke": "none"}
    part("chimney")
    soft(r, [[44, -80], [44, -128], [52, -134], [58, -122], [66, -126], [66, -80]], "$brick", rad=5)
    part("body")
    # wing: one soft hull (wall + sagging roof), the roof laid on
    soft(r, [[-10, 0], [74, 0], [74, -52], [86, -56], [76, -106], [40, -96], [-10, -106]], "$walls", rad=8)
    soft(r, [[-10, -52], [87, -55], [77, -107], [40, -97], [-10, -107]], "$roof", rad=8, **flat)
    r.capsule([-8, -92], [13, -73], 11, fill="$roof.shade", **flat)   # the bay's soft shadow on the wing roof
    soft(r, [[27, -86], [41, -88], [52, -83], [69, -88], [73, -72], [60, -73], [51, -62], [38, -67], [26, -66]],
         "$dark", rad=3, **flat)
    soft(r, plank(38, -77, 6, 25, 8), "$boards", rad=2, **flat)
    soft(r, plank(56, -76, 6, 26, 8), "$boards", rad=2, **flat)
    # bay: one soft hull, leaning a little, its roof laid on as a chevron
    soft(r, [[-70, 0], [0, 0], [-1, -80], [12, -80], [-40, -148], [-88, -76], [-74, -77]], "$walls", rad=9)
    soft(r, [[-89, -75], [-40, -150], [13, -79], [-2, -70], [-39, -122], [-74, -67]], "$roof", rad=8, **flat)
    # attic window, boarded up
    r.rrect(-52, -102, 28, 28, 8, "$dark", **flat)
    soft(r, plank(-38, -95, 38, 7, -7), "$boards", rad=3, **flat)
    soft(r, plank(-38, -82, 38, 7, 8), "$boards", rad=3, **flat)
    # lower window, glass broken
    r.rrect(-54, -58, 32, 36, 8, "$frame", **flat)
    r.rrect(-50, -54, 24, 28, 5, "$dark", **flat)
    soft(r, [[-50, -27], [-50, -46], [-43, -34], [-37, -40], [-33, -27]], "$glass", rad=2, **flat)
    # fallen plaster
    for x, y, w in ((49, -44, 12), (55, -36, 13), (48, -28, 12)):
        r.rrect(x, y, w, 6, 2, "$brick", **flat)
    # doorway
    soft(r, [[14, 0], [14, -48], [42, -48], [42, 0]], "$dark", rad=5, **flat)
    part("door")
    soft(r, turn(box(16, -45, 25, 43), (16, 0), 5), "$door", rad=5, **flat)
    r.circle(36, -20, 3, "$boards", **flat)
    part("shutter")
    soft(r, turn(box(-22, -60, 15, 38), (-22, -58), -9), "$door", rad=4, **flat)
    part("weeds")
    for x, h in ((-74, 22), (-12, 18), (72, 24)):
        soft(r, [[x - 13, 0], [x - 14, -h * 0.62], [x - 6, -h * 0.5], [x, -h], [x + 6, -h * 0.5],
                 [x + 14, -h * 0.72], [x + 13, 0]], "$weeds", rad=4)


def cut(r, pts, fill, a, b):
    """simple's one straight-chord shade on the lower right of a face."""
    _lit, dark = shade_split(pts, a, b, least=4)
    if dark:
        r.poly([list(q) for q in dark], f"{fill}.shade", stroke="none")


def draw_simple(r, part):
    flat = {"stroke": "none"}
    part("chimney")
    r.poly([[44, -80], [44, -130], [52, -130], [55, -121], [60, -126], [66, -119], [66, -80]], "$brick")
    r.poly([[56, -80], [56, -122], [60, -126], [66, -119], [66, -80]], "$brick.shade", **flat)
    part("body")
    wall = [[-10, 0], [74, 0], [76, -58], [-10, -58]]
    r.poly(wall, "$walls")
    cut(r, wall, "$walls", (40, 2), (80, -44))
    roof = [[-14, -52], [88, -54], [76, -108], [38, -95], [-14, -106]]
    r.poly(roof, "$roof")
    r.poly([[60, -53.5], [88, -54], [76, -108], [68, -105]], "$roof.shade", **flat)
    r.poly([[24, -88], [38, -84], [50, -89], [62, -74], [52, -66], [44, -72], [32, -64], [20, -74]], "$dark", **flat)
    r.poly(plank(35, -78, 6, 22, 6), "$boards", **flat)
    r.poly(plank(49, -78, 6, 19, 6), "$boards", **flat)
    bay = [[-70, 0], [0, 0], [-3, -78], [-40, -132], [-75, -78]]
    r.poly(bay, "$walls")
    r.poly([[-22, 0], [0, 0], [-2.2, -56]], "$walls.shade", **flat)
    r.poly([[-90, -70], [-40, -150], [14, -74], [4, -66], [-39, -127], [-79, -63]], "$roof")
    r.poly([[-40, -150], [14, -74], [4, -66], [-39, -127]], "$roof.shade", **flat)
    r.rect(-52, -104, 26, 28, "$dark", r=1, **flat)
    r.poly(plank(-39, -97, 38, 7, -9), "$boards", **flat)
    r.poly(plank(-39, -84, 38, 7, 6), "$boards", **flat)
    r.rect(-54, -58, 32, 36, "$frame", r=2, **flat)
    r.rect(-50, -54, 24, 28, "$dark", **flat)
    r.poly([[-50, -26], [-50, -48], [-43, -34], [-37, -42], [-32, -26]], "$glass", **flat)
    r.poly([[-26, -54], [-26, -42], [-36, -54]], "$glass", **flat)
    for x, y, w in ((48, -44, 12), (62, -44, 7), (48, -36, 6), (56, -36, 12), (50, -28, 12)):
        r.rect(x, y, w, 6, "$brick", **flat)
    r.rect(14, -48, 28, 48, "$dark", r=1, **flat)
    part("door")
    leaf = turn(box(16, -45, 24, 43), (16, 0), 5)
    r.poly(leaf, "$door", **flat)
    cut(r, leaf, "$door", (26, 2), (46, -26))
    r.rect(33, -23, 5, 5, "$boards", **flat)
    part("shutter")
    leaf = turn(box(-22, -60, 15, 38), (-22, -58), -9)
    r.poly(leaf, "$door", **flat)
    cut(r, leaf, "$door", (-20, -20), (0, -46))
    part("weeds")
    for x, h in ((-74, 22), (-12, 18), (72, 24)):
        tuft = [[x - 12, 0], [x - 16, -h * 0.7], [x - 6, -h * 0.4], [x - 1, -h], [x + 5, -h * 0.4],
                [x + 15, -h * 0.75], [x + 12, 0]]
        r.poly(tuft, "$weeds")
        r.poly([[x + 1, 0], [x + 5, -h * 0.4], [x + 15, -h * 0.75], [x + 12, 0]], "$weeds.shade", **flat)


def draw_professional(r, part):
    flat = {"stroke": "none"}
    part("chimney")
    r.poly([[48, -78], [48, -124], [52, -124], [52, -128], [57, -128], [57, -121], [61, -121], [61, -116],
            [64, -116], [64, -78]], "$brick")
    r.poly([[59, -78], [59, -121], [61, -121], [61, -116], [64, -116], [64, -78]], "$brick.shade", **flat)
    part("body")
    r.poly([[-8, 0], [76, 0], [77, -56], [-8, -56]], "$walls")
    r.poly([[-2, -50], [77, -50], [77, -43], [-2, -43]], "$walls.shade", **flat)
    r.poly([[69, -43], [77, -43], [76, 0], [69, 0]], "$walls.shade", **flat)
    # sagging roof, slates gone, rafters bare
    r.poly([[-8, -50], [30, -48], [86, -52], [76, -101], [58, -97], [38, -92], [16, -96], [-8, -102]], "$roof")
    r.poly([[-8, -58], [30, -56], [84.6, -59], [86, -52], [30, -48], [-8, -50]], "$roof.shade", **flat)
    r.poly([[2, -96], [15, -92], [15, -88], [2, -92]], "$roof.light", **flat)
    r.poly([[24, -87], [31, -87], [31, -84], [44, -84], [44, -87], [57, -88], [57, -80], [64, -80], [64, -69],
            [55, -69], [55, -64], [38, -63], [38, -68], [27, -68], [27, -75], [22, -75]], "$dark", **flat)
    for x in (32, 42, 52):
        r.poly(plank(x, -75.5, 3.2, 17, 5), "$boards", **flat)
    # bay
    r.poly([[-68, 0], [0, 0], [-2, -78], [-37, -126], [-72, -78]], "$walls")
    r.poly([[-9, 0], [0, 0], [-2, -78], [-10, -89]], "$walls.shade", **flat)
    r.poly([[-70, -73], [-37, -122], [-4, -76], [-4, -68], [-37, -114], [-69.6, -66]], "$walls.shade", **flat)
    r.poly([[-84, -68], [-37, -142], [12, -74], [6, -69], [-37, -127], [-77, -64]], "$roof")
    r.poly([[-37, -142], [12, -74], [6, -69], [-37, -127]], "$roof.shade", **flat)
    # attic window, boarded up
    r.rect(-50, -98, 26, 28, "$frame", r=1)
    r.rect(-47, -95, 20, 22, "$dark", **flat)
    for cy, deg in ((-91, -11), (-83, 5), (-75, -6)):
        r.poly(plank(-37, cy, 33, 5.4, deg), "$boards")
    # lower window, glass broken
    r.rect(-55, -57, 30, 38, "$frame", r=1)
    r.rect(-52, -54, 24, 32, "$dark", **flat)
    r.poly([[-52, -22], [-52, -42], [-48, -32], [-44, -36], [-41, -28], [-37, -31], [-34, -22]], "$glass", **flat)
    r.poly([[-28, -54], [-28, -42], [-33, -47], [-41, -54]], "$glass", **flat)
    r.poly([[-50, -24], [-50, -33], [-47, -27]], "#ffffff", **flat)
    r.rect(-57, -19, 34, 3.4, "$frame", r=0.5)
    # fallen plaster over brick, a crack in the bay wall
    for x, y, w in ((52, -40, 8), (61, -40, 5), (49, -35.5, 6), (56, -35.5, 9), (51, -31, 9), (61, -31, 6),
                    (55, -26.5, 8)):
        r.rect(x, y, w, 3.6, "$brick", **flat)
    r.poly([[-20, 0], [-16, -16], [-20, -26], [-14, -40], [-17, -26], [-13, -16], [-16, 0]], "$walls.shade", **flat)
    # doorway + sill
    r.rect(14, -47, 30, 47, "$frame")
    r.rect(17, -44, 24, 44, "$dark", **flat)
    r.rect(12, -3, 34, 3, "$frame", r=0.5)
    part("door")
    r.poly(turn(box(18, -43, 21, 38), (18, -3), 5), "$door")
    for y, h in ((-39, 13), (-22, 13)):
        r.poly(turn(box(22, y, 13, h), (18, -3), 5), "$door.shade", **flat)
    r.circle(37.5, -22, 1.7, "$boards", **flat)
    part("shutter")
    r.poly(turn(box(-24, -59, 14, 38), (-24, -58), -8), "$door")
    for y in (-54, -47, -40, -33):
        r.poly(turn(box(-21, y, 8, 3), (-24, -58), -8), "$door.shade", **flat)
    part("weeds")
    for x, h in ((-70, 20), (-6, 14), (72, 22)):
        r.poly([[x - 9, 0], [x - 14, -h * 0.62], [x - 6.5, -h * 0.34], [x - 5, -h * 0.86], [x - 0.5, -h * 0.36],
                [x + 3, -h], [x + 5, -h * 0.36], [x + 13, -h * 0.7], [x + 9, 0]], "$weeds")
        r.poly([[x + 3, 0], [x + 5, -h * 0.36], [x + 13, -h * 0.7], [x + 9, 0]], "$weeds.shade", **flat)


COLOURS = {
    "rounded": {"walls": "#a9b4c0", "roof": "#c0623a", "brick": "#e8443a", "boards": "#f0b040", "door": "#a8683a",
                "frame": "#fff3dc", "glass": "#bfe3ff", "dark": "#3f4552", "weeds": "#5cc46a", "line": "#2f3a48"},
    "simple": {"walls": "#9aa3ad", "roof": "#b5653c", "brick": "#e8443a", "boards": "#e0a860", "door": "#8f5a34",
               "frame": "#fff3dc", "glass": "#8fc4ff", "dark": "#3f4552", "weeds": "#5cc46a", "line": "#454d58"},
    "professional": {"walls": "#a6a8a8", "roof": "#7d5a48", "brick": "#b0574a", "boards": "#cf9f6e",
                     "door": "#7c5638", "frame": "#dcd8cc", "glass": "#a9cbe6", "dark": "#343840",
                     "weeds": "#5f8f55", "line": "#3d4148"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "soft rounded hulls", "simple": "straight-cut blocks with one hard shade",
        "professional": "clean clipart at real ratios"}


def build(style: str) -> Rig:
    r = Rig("Derelict house", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)

    def part(pid):
        if any(p["id"] == pid for p in r.data["parts"]):
            return r.on(pid)
        parent, z = SKELETON[pid]
        kw = {"std": pid} if pid in ("body", "door") else {}
        return r.part(pid, list(JOINTS[style][pid]), parent=parent, z=z, **kw)

    part("body")   # the root comes first; draw_<style> fills it after the chimney behind it
    DRAW[style](r, part)
    r.state("closed", {"door": {"scale_x": 1}, "shutter": {"rotate": 0}})
    r.state("open", {"door": {"scale_x": 0.25}, "shutter": {"rotate": 0}})
    r.state("windy", {"door": {"scale_x": 0.7}, "shutter": {"rotate": -16}})
    r.data["description"] = (
        f"{style.capitalize()} derelict house, front: weathered grey walls with bare brick showing, a boarded-up attic "
        "window, a broken window with a hanging shutter, a sagging brown roof with a hole and bare rafters, a broken "
        "chimney, a crooked door and weeds (states: closed / open = the door, windy = door half open and the shutter "
        f"swung out); {LOOK[style]}.")
    return r


if __name__ == "__main__":
    sys.exit(run("derelict_house", build))
