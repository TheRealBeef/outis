#!/usr/bin/env python3
"""Department store in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: a wide block, a raised centre with the bag sign, display windows with goods),
  door_l / door_r (glass leaves that slide apart: states closed / open), flag_l / flag_r (roof flags on their poles),
  the same in every style;
- ``PROPS``: proportions per style (half width, wall height, centre block, doorway, flag poles);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states + the lights-on variant.

    python scripts/dev/assets/items/department_store.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/department_store.py --style simple --save

Styles differ by shape language: rounded = one soft toy hull with a round-topped centre, pill windows and scalloped
awnings, flat; simple = cut-card blocks, a centre with cut corners, straight awnings, one straight-chord shade per
block; professional = real ratios (cornices, string courses, a segmental pediment, pilasters), under-eave shade, gloss
streaks on the display glass.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, in_px, shade_split  # noqa: E402

META = dict(id="department_store", name="department store", emoji="1F3EC", group="travel_places",
            subgroup="place-building", tags=["department store", "store", "shop", "shopping", "building", "city"],
            kind="place", template="object_rigid", size_cm={"h": 2700, "w": 3900}, drawn="side", main="walls", tier=2,
            aliases=["shopping centre", "mall", "big store"])

# part id: (parent, z); the door leaves run in front of the fixed glass beside the doorway
SKELETON = {"body": (None, 0), "door_l": ("body", 1), "door_r": ("body", 1), "flag_l": ("body", -1),
            "flag_r": ("body", -1)}

# W / H half width and height of the block, C / T of the centre, D doorway half width, S how far a leaf slides
PROPS = {
    "rounded": {"W": 122, "H": 126, "C": 41, "T": 172, "D": 14, "S": 12, "dh": 38, "fx": 74, "pole": 44},
    "simple": {"W": 122, "H": 126, "C": 40, "T": 170, "D": 14, "S": 12, "dh": 38, "fx": 74, "pole": 44},
    "professional": {"W": 126, "H": 124, "C": 37, "T": 164, "D": 13, "S": 11, "dh": 35, "fx": 72, "pole": 42},
}


def joints(P):
    return {"body": (0, 0), "door_l": (-P["D"] / 2, 0), "door_r": (P["D"] / 2, 0),
            "flag_l": (-P["fx"] - 28, -P["H"]), "flag_r": (P["fx"], -P["H"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def spread(x0, x1, n, w):
    """Left edges of n windows w wide spread evenly from x0 to x1."""
    gap = (x1 - x0 - n * w) / (n + 1)
    return [x0 + gap + i * (w + gap) for i in range(n)]


def wings(P):
    return (-P["W"], -P["C"]), (P["C"], P["W"])


def chord(r, pts, a, b, fill):
    """The dark lower-right piece of a face, cut by one straight line."""
    _lit, dark = shade_split(pts, a, b, least=7)
    if dark:
        r.poly(dark, f"{fill}.shade", stroke="none")


# ---- rounded -------------------------------------------------------------------------------------------------------

def draw_rounded(r, J, P):
    W, H, C, T, D = P["W"], P["H"], P["C"], P["T"], P["D"]
    part(r, J, "body")
    r.rrect(-W, -H, W * 2, H, 14, "$walls")
    r.rrect(-W - 5, -H - 6, W * 2 + 10, 14, 7, "$trim")
    r.path(f"M {-C} 0 L {-C} {-T + C} Q {-C} {-T} 0 {-T} Q {C} {-T} {C} {-T + C} L {C} 0 Z", "$walls")
    for x0, x1 in wings(P):
        for y in (-108, -82):
            for x in spread(x0, x1, 3, 17):
                r.rrect(x, y, 17, 19, 6, "$window", stroke="none")
        a, b = x0 + 8, x1 - 8
        r.rrect(a, -44, b - a, 38, 7, "$window", stroke="none")
        dress_round(r, a + 18 if x0 < 0 else b - 18)
        if x0 < 0:
            bag(r, b - 18, -9, 20, 15, "$goods", 3.4)
        else:
            gift(r, a + 18, -9, 20)
        w = (b - a + 6) / 5
        xs = [a - 3 + i * w for i in range(5)]
        lobes = " ".join(f"Q {x + w} -35 {x + w / 2} -35 Q {x} -35 {x} -42" for x in reversed(xs))
        r.path(f"M {xs[0]} -56 L {xs[-1] + w} -56 L {xs[-1] + w} -42 {lobes} Z", "$awning", stroke="none")
        for x in xs[1::2]:
            r.path(f"M {x} -56 L {x + w} -56 L {x + w} -42 Q {x + w} -35 {x + w / 2} -35 Q {x} -35 {x} -42 Z", "$trim",
                   stroke="none")
    r.circle(0, -134, 25, "$trim", stroke="none")
    bag(r, 0, -121, 27, 21, "$accent", 4.4)
    r.rrect(-26, -98, 52, 26, 9, "$window", stroke="none")
    r.rrect(-D - P["S"] - 2, -P["dh"] - 3, (D + P["S"] + 2) * 2, P["dh"] + 3, 5, "$window", stroke="none")
    r.rect(-D, -P["dh"], D * 2, P["dh"], "$inside", stroke="none")
    r.rrect(-34, -54, 68, 15, 7, "$awning", stroke="none")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        x = -D if s < 0 else 0
        r.rrect(x, -P["dh"], D, P["dh"], 3, "$trim", stroke="none")
        r.rrect(x + 3, -P["dh"] + 4, D - 6, P["dh"] - 8, 3, "$pane", stroke="none")
    for s, pid in ((-1, "flag_l"), (1, "flag_r")):
        part(r, J, pid)
        x, y = J[pid]
        r.capsule([x, y + 4], [x, y - P["pole"]], 3.4, 3.4, "$pole")
        top = y - P["pole"] + 1
        r.path(f"M {x} {top} Q {x + 8} {top - 4} {x + 15} {top} Q {x + 22} {top + 4} {x + 29} {top} L {x + 29} {top + 17} "
               f"Q {x + 22} {top + 21} {x + 15} {top + 17} Q {x + 8} {top + 13} {x} {top + 17} Z", "$accent")


def dress_round(r, x):
    r.path(f"M {x - 5} -31 L {x + 5} -31 Q {x + 3} -23 {x + 9} -11 Q {x + 10} -8 {x + 7} -8 L {x - 7} -8 "
           f"Q {x - 10} -8 {x - 9} -11 Q {x - 3} -23 {x - 5} -31 Z", "$accent", stroke="none")


# ---- shared goods (small flat pictures, stroke none) ----------------------------------------------------------------

def bag(r, x, y, w, h, fill, t, crisp=False):
    """A carrier bag standing on y, w x h, with an arched handle t thick."""
    hw, k = w / 2, w * 0.24
    if crisp:
        r.poly([(x - k - t / 2, y - h + 1), (x - k - t / 2, y - h - k), (x - k * 0.5, y - h - k * 1.6),
                (x + k * 0.5, y - h - k * 1.6), (x + k + t / 2, y - h - k), (x + k + t / 2, y - h + 1),
                (x + k - t / 2, y - h + 1), (x + k - t / 2, y - h - k + t * 0.4), (x + k * 0.3, y - h - k * 1.6 + t),
                (x - k * 0.3, y - h - k * 1.6 + t), (x - k + t / 2, y - h - k + t * 0.4), (x - k + t / 2, y - h + 1)],
               fill, stroke="none")
    else:
        n = 14
        out = [(x + (k + t / 2) * math.cos(math.pi * (1 + i / n)),
                y - h - k * 0.4 + (k * 1.3 + t / 2) * math.sin(math.pi * (1 + i / n))) for i in range(n + 1)]
        inn = [(x + (k - t / 2) * math.cos(math.pi * (1 + i / n)),
                y - h - k * 0.4 + (k * 1.3 - t / 2) * math.sin(math.pi * (1 + i / n))) for i in range(n, -1, -1)]
        r.poly([(x - k - t / 2, y - h + 1)] + out + [(x + k + t / 2, y - h + 1), (x + k - t / 2, y - h + 1)] + inn
               + [(x - k + t / 2, y - h + 1)], fill, stroke="none")
    r.poly([(x - hw * 0.86, y - h), (x + hw * 0.86, y - h), (x + hw, y), (x - hw, y)], fill, stroke="none")


def gift(r, x, y, w, lid=6.0, t=6.8):
    r.rect(x - w * 0.42, y - w * 0.75, w * 0.84, w * 0.75, "$gift", stroke="none")
    r.rect(x - w / 2, y - w * 0.75 - lid, w, lid + 1.5, "$gift", stroke="none")
    r.rect(x - t / 2, y - w * 0.75 - lid, t, w * 0.75 + lid, "$trim", stroke="none")


# ---- simple --------------------------------------------------------------------------------------------------------

def draw_simple(r, J, P):
    W, H, C, T, D = P["W"], P["H"], P["C"], P["T"], P["D"]
    part(r, J, "body")
    r.rrect(-W, -H, W * 2, H, 3, "$walls")
    r.rect(-W - 5, -H - 6, W * 2 + 10, 12, "$trim", r=1.5)
    centre = [(-C, 0), (-C, -T + 20), (-C + 20, -T), (C - 20, -T), (C, -T + 20), (C, 0)]
    r.poly(centre, "$walls")
    for x0, x1 in wings(P):
        chord(r, rect(x0, -H + 6, x1, 0), (x1, -H * 0.62), (x0 + (x1 - x0) * 0.35, 0), "$walls")
    chord(r, centre, (C, -T * 0.72), (-C * 0.2, 0), "$walls")
    for x0, x1 in wings(P):
        left = x0 < 0
        for y in (-108, -82):
            for x in spread(x0, x1, 3, 17):
                r.rect(x, y, 17, 19, "$window", r=1.5, stroke="none")
        a, b = x0 + 8, x1 - 8
        r.rect(a, -44, b - a, 38, "$window", r=1.5, stroke="none")
        d = a + 18 if left else b - 18
        r.poly([(d - 5, -31), (d + 5, -31), (d + 3.5, -22), (d + 10, -8), (d - 10, -8), (d - 3.5, -22)], "$accent",
               stroke="none")
        if left:
            bag(r, b - 18, -8, 20, 15, "$goods", 3.4, crisp=True)
        else:
            gift(r, a + 18, -8, 20)
        n, lo, hi = 5, (b - a + 8) / 5, (b - a - 2) / 5
        r.poly([(a + 1, -57), (b - 1, -57), (b + 4, -36), (a - 4, -36)], "$awning", stroke="none")
        for i in range(1, n, 2):
            r.poly([(a + 1 + i * hi, -57), (a + 1 + (i + 1) * hi, -57), (a - 4 + (i + 1) * lo, -36),
                    (a - 4 + i * lo, -36)], "$trim", stroke="none")
    r.poly([(25 * math.cos(math.pi * (k + 0.5) / 4), -132 + 25 * math.sin(math.pi * (k + 0.5) / 4)) for k in range(8)],
           "$trim", stroke="none")
    bag(r, 0, -119, 27, 21, "$accent", 4.4, crisp=True)
    r.rect(-26, -98, 52, 26, "$window", r=1.5, stroke="none")
    r.rect(-D - P["S"] - 2, -P["dh"] - 3, (D + P["S"] + 2) * 2, P["dh"] + 3, "$window", stroke="none")
    r.rect(-D, -P["dh"], D * 2, P["dh"], "$inside", stroke="none")
    r.poly([(-29, -57), (29, -57), (34, -40), (-34, -40)], "$awning", stroke="none")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        x = -D if s < 0 else 0
        r.rect(x, -P["dh"], D, P["dh"], "$trim", stroke="none")
        r.rect(x + 3, -P["dh"] + 4, D - 6, P["dh"] - 8, "$pane", stroke="none")
    for s, pid in ((-1, "flag_l"), (1, "flag_r")):
        part(r, J, pid)
        x, y = J[pid]
        top = y - P["pole"]
        r.rect(x - 3.4, top, 6.8, P["pole"] + 4, "$pole")
        r.poly([(x + 1, top + 1), (x + 30, top + 1), (x + 23, top + 10), (x + 30, top + 19), (x + 1, top + 19)],
               "$accent")


# ---- professional -------------------------------------------------------------------------------------------------

def draw_professional(r, J, P):
    W, H, C, T, D = P["W"], P["H"], P["C"], P["T"], P["D"]
    part(r, J, "body")
    r.poly(rect(-W, -H, W, 0), "$walls")
    r.poly(rect(-W - 4, -H - 5, W + 4, -H + 3), "$trim")
    r.poly(rect(-W, -H + 3, W, -H + 7.5), "$walls.shade", stroke="none")
    for y in (-93, -67):
        r.poly(rect(-W, y, W, y + 4), "$trim", stroke="none")
    n, rise = 12, 17
    arc = [(-C + 2 * C * i / n, -T + rise * (1 - math.sin(math.pi * i / n))) for i in range(n + 1)]
    r.poly([(-C, 0)] + arc + [(C, 0)], "$walls")
    r.poly(rect(C - 6, -T + rise + 5, C, 0), "$walls.shade", stroke="none")
    for x0, x1 in wings(P):
        left = x0 < 0
        for y in (-111, -85):
            for x in spread(x0 + 3, x1 - 3, 4, 13):
                r.rect(x, y, 13, 18, "$window")
        a, b = x0 + 7, x1 - 7
        r.poly(rect(a, -44, b, -6), "$window")
        r.poly([(a + 28, -34), (a + 36, -34), (a + 20, -8), (a + 12, -8)] if not left else
               [(b - 36, -34), (b - 28, -34), (b - 44, -8), (b - 52, -8)], "#ffffff", stroke="none")
        mannequin(r, a + 14 if left else b - 14)
        if left:
            bag(r, b - 16, -7, 17, 12, "$goods", 3.4)
        else:
            gift(r, a + 16, -7, 17, lid=4.0, t=4.0)
        k, lo, hi = 7, (b - a + 6) / 7, (b - a) / 7
        r.poly([(a, -56), (b, -56), (b + 3, -38), (a - 3, -38)], "$awning")
        for i in range(1, k, 2):
            r.poly([(a + i * hi, -56), (a + (i + 1) * hi, -56), (a - 3 + (i + 1) * lo, -38), (a - 3 + i * lo, -38)],
                   "$trim", stroke="none")
    cap = [(x * 1.07, y - 4) for x, y in arc] + [(x, y + 3) for x, y in reversed(arc)]
    r.poly(cap, "$trim")
    r.circle(0, -134, 18.5, "$trim")
    bag(r, 0, -124, 20, 15, "$accent", 3.2)
    r.poly(rect(-24, -106, 24, -70), "$window")
    for x in (-9, 9):
        r.rect(x - 1.7, -106, 3.4, 36, "$trim", stroke="none")
    r.rect(-24, -90, 48, 3.4, "$trim", stroke="none")
    r.poly([(-21, -95), (-14, -103), (-11, -103), (-21, -92)], "#ffffff", stroke="none")
    e = D + P["S"] + 1
    r.poly(rect(-e, -P["dh"] - 3, e, 0), "$window")
    r.poly(rect(-D, -P["dh"], D, 0), "$inside", stroke="none")
    r.poly([(-e - 1, -54), (e + 1, -54), (e + 5, -40), (-e - 5, -40)], "$awning")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        x = -D if s < 0 else 0
        r.rect(x, -P["dh"], D, P["dh"], "$trim")
        r.rect(x + 2.6, -P["dh"] + 3, D - 5.2, P["dh"] - 6, "$pane", stroke="none")
    for s, pid in ((-1, "flag_l"), (1, "flag_r")):
        part(r, J, pid)
        x, y = J[pid]
        top = y - P["pole"]
        r.rect(x - 1.8, top, 3.6, P["pole"] + 2, "$pole")
        r.path(f"M {x + 1} {top + 2} Q {x + 9} {top - 2} {x + 15} {top + 2} Q {x + 21} {top + 6} {x + 28} {top + 2} "
               f"L {x + 28} {top + 18} Q {x + 21} {top + 22} {x + 15} {top + 18} Q {x + 9} {top + 14} {x + 1} {top + 18} Z",
               "$accent")


def mannequin(r, x):
    """A dressed shop dummy: a pale neck and stand, a fitted red dress."""
    r.rect(x - 1.8, -36, 3.6, 29, "$trim", stroke="none")
    r.poly([(x - 5.5, -32), (x + 5.5, -32), (x + 3.2, -23), (x + 8, -10), (x - 8, -10), (x - 3.2, -23)], "$accent",
           stroke="none")


COLOURS = {
    "rounded": {"walls": "#ff9a3c", "trim": "#fff3dc", "awning": "#5cc46a", "window": "#bfe3ff", "accent": "#e8443a",
                "goods": "#9b6bff", "gift": "#ff8fa3", "inside": "#ffe08a", "pole": "#b8c4d2", "line": "#5a2f0c"},
    "simple": {"walls": "#ff9a2e", "trim": "#fff3dc", "awning": "#5cc46a", "window": "#bfe3ff", "accent": "#e8443a",
               "goods": "#9b6bff", "gift": "#ff8fa3", "inside": "#ffe08a", "pole": "#b8c4d2", "line": "#96560f"},
    "professional": {"walls": "#d59a5e", "trim": "#f8efdc", "awning": "#4e9a58", "window": "#a9cbe8",
                     "accent": "#c94a3f", "goods": "#7b5ea8", "gift": "#d98a9a", "inside": "#f0d48a",
                     "pole": "#c4cad1", "line": "#563716"},
}
for _c in COLOURS.values():
    _c["pane"] = _c["window"]  # the door glass stays day blue when the lights are on
LIGHTS = {s: {"window": "#ffd23f" if s != "professional" else "#ecc75e"} for s in COLOURS}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy hull with a round-topped centre and scalloped awnings",
        "simple": "crisp cut-card blocks, a centre with cut corners and one straight shade cut on each block",
        "professional": "real ratios with cornices, string courses, a curved pediment and gloss on the glass"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Department store", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("closed", {"door_l": {"x": 0}, "door_r": {"x": 0}})
    r.state("open", {"door_l": {"x": in_px(-P["S"])}, "door_r": {"x": in_px(P["S"])}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} department store, front facade: {LOOK[style]}; sandstone walls, "
                             "a shopping bag sign, striped awnings over display windows with goods, two roof flags; "
                             "states closed / open (the glass doors slide apart); variant lights on (warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "department_store"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    bad = 0
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"department_store-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
        bad += bool(found)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
