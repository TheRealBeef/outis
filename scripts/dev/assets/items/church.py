#!/usr/bin/env python3
"""Church (a country church seen from its long side) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: a long nave with a pitched roof, a square bell tower with a spire at its left
  end), cross (on the spire), door_l / door_r (double doors in the tower, folding about their outer jambs), bell
  (hangs in the tower's arch), the same in every style;
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states closed / open / ringing / ringing_back + the lights-on
  variant.

    python scripts/dev/assets/items/church.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/church.py --style simple --save

Styles differ by shape language: rounded = plump soft hulls, a fat spire and a fat cross; simple = cut-card blocks,
faceted arches, one straight-chord shade per block; professional = real-ratio stone church with buttresses, framed
lancet windows, panelled doors, steps and a slim spire.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, *[".."] * 4))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, even, fillet  # noqa: E402
from wedding import arch, bell_shape, chorded, half, rect, soft_poly  # noqa: E402

META = dict(id="church", name="church", emoji="26EA", group="travel_places", subgroup="place-religious",
            tags=["church", "chapel", "religion", "christian", "cross", "bell", "steeple", "building", "place"],
            kind="place", template="object_rigid", size_cm={"h": 1700, "w": 1680}, drawn="side", main="walls", tier=3,
            aliases=["village church", "parish church"])

# part id: (parent, z)
SKELETON = {"body": (None, 0), "cross": ("body", 1), "door_l": ("body", 2), "door_r": ("body", 2),
            "bell": ("body", 3)}

# tx / T / Ht = tower centre x, half width, height; te = spire overhang; S = spire tip height; cw / ch / ct = cross
# width, height, bar thickness; E = nave end x, Hn = eave height, R = ridge height, ev = eave overhang at the end,
# rin = how far the ridge end sits in from the eave end; D / dh / sill = door half width, top, foot;
# fold = an open leaf's height share (it stays under the arched head); B / b0 / b1 = bell arch
# half width, sill, top; win = window centres x, half width, sill, top
PROPS = {
    "rounded": {"tx": -48, "T": 34, "Ht": 104, "te": 9, "S": 150, "cw": 34, "ch": 40, "ct": 12, "E": 80, "Hn": 57,
                "R": 98, "ev": 9, "rin": 16, "D": 19, "dh": 47, "sill": 0, "fold": 0.8, "B": 15, "b0": 58, "b1": 91,
                "win": ((9, 35, 61), 8.5, 13, 46)},
    "simple": {"tx": -48, "T": 32, "Ht": 106, "te": 8, "S": 156, "cw": 30, "ch": 36, "ct": 9, "E": 82, "Hn": 57,
               "R": 98, "ev": 9, "rin": 14, "D": 18, "dh": 46, "sill": 0, "fold": 0.8, "B": 14, "b0": 61, "b1": 94,
               "win": ((8, 35, 62), 8, 13, 46)},
    "professional": {"tx": -54, "T": 25, "Ht": 108, "te": 4, "S": 168, "cw": 15, "ch": 24, "ct": 4, "E": 82,
                     "Hn": 52, "R": 92, "ev": 5, "rin": 5, "D": 13, "dh": 42, "sill": 6, "fold": 0.74,
                     "B": 9.5, "b0": 72, "b1": 100,
                     "win": ((-5, 29, 63), 7.5, 14, 44)},
}


def joints(P):
    tx = P["tx"]
    return {"body": (0, 0), "cross": (tx, -P["S"]), "door_l": (tx - P["D"], -P["sill"]),
            "door_r": (tx + P["D"], -P["sill"]), "bell": (tx, -P["b1"] + 4)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def shift(pts, dx):
    return [(x + dx, y) for x, y in pts]


def cross(x, foot, w, h, t):
    """A Latin cross standing on (x, foot): the bar a third of the way down."""
    a, b, top, y = w / 2, t / 2, foot - h, foot - h * 0.68
    return [(x - b, foot), (x - b, y + b), (x - a, y + b), (x - a, y - b), (x - b, y - b), (x - b, top),
            (x + b, top), (x + b, y - b), (x + a, y - b), (x + a, y + b), (x + b, y + b), (x + b, foot)]


def roof(P, t):
    """The nave's long roof slope: ridge behind the tower to the far gable, eave t below the wall top."""
    x0, x1 = P["tx"], P["E"] + P["ev"]
    return [(x0, -P["R"]), (x1 - P["rin"], -P["R"]), (x1, -P["Hn"] + t), (x0, -P["Hn"] + t)]


def spire(P, drop=0.0, inset=0.0):
    tx, w = P["tx"], P["T"] + P["te"]
    pts = [(tx - w, -P["Ht"]), (tx, -P["S"]), (tx + w, -P["Ht"])]
    return pts + ([(tx + w - inset, -P["Ht"] + drop), (tx - w + inset, -P["Ht"] + drop)] if drop else [])


def diamond(x, y, w, h):
    return [(x, y - h), (x + w, y), (x, y + h), (x - w, y)]


def doors(r, J, P, shape, draw):
    """The two leaves as halves of the doorway outline ``shape`` (about x 0)."""
    for side, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        draw(side, shift(half(shape, side), P["tx"]))


def draw_rounded(r, J, P):
    tx, T, Ht, D = P["tx"], P["T"], P["Ht"], P["D"]
    part(r, J, "body")
    r.rrect(tx, -P["Hn"] - 20, P["E"] - tx, P["Hn"] + 20, 9, "$walls.shade")
    soft_poly(r, roof(P, 7), "$roof", 8)
    r.rrect(tx - T, -Ht, 2 * T, Ht, 9, "$walls")
    soft_poly(r, [(tx - T - P["te"], -Ht + 9), (tx, -P["S"] - 8), (tx + T + P["te"], -Ht + 9)], "$roof", 9)
    xs, w, y0, y1 = P["win"]
    for c in xs:
        r.poly(arch(c - w, c + w, -y0, -y1), "$glass", stroke="none")
        r.circle(c, -(y0 + y1) / 2 + 1, w * 0.62, "$stain", stroke="none")
    r.poly(shift(arch(-P["B"], P["B"], -P["b0"], -P["b1"]), tx), "$dark", stroke="none")
    shape = arch(-D, D, 0, -P["dh"])
    r.poly(shift(shape, tx), "$inside", stroke="none")
    part(r, J, "cross")
    r.poly(even(fillet(cross(tx, -P["S"] + 8, P["cw"], P["ch"] + 8, P["ct"]), 3), 1.5), "$gold", smooth=True)

    def leaf(side, pts):
        r.poly(pts, "$door.shade" if side > 0 else "$door", stroke="none")
        r.circle(tx + side * 6.5, -20, 3, "$gold", stroke="none")
    doors(r, J, P, shape, leaf)
    part(r, J, "bell")
    x, y = J["bell"]
    r.circle(x, y + 18, 3.6, "$door", stroke="none")
    r.poly(even(fillet(bell_shape(x, y, 17.5), 2.5), 1.5), "$gold", stroke="none", smooth=True)


def draw_simple(r, J, P):
    tx, T, Ht, E, D = P["tx"], P["T"], P["Ht"], P["E"], P["D"]
    part(r, J, "body")
    chorded(r, rect(tx, -P["Hn"] - 10, E, 0), "$walls", (E, -P["Hn"] * 0.86), (E - 34, 0))
    chorded(r, roof(P, 7), "$roof", (E - 22, -P["R"]), (E - 52, -P["Hn"] + 7))
    chorded(r, rect(tx - T, -Ht, tx + T, 0), "$walls", (tx + T, -Ht * 0.62), (tx + T * 0.1, 0))
    chorded(r, spire(P, 8, 4), "$roof", (tx + T * 0.05, -P["S"]), (tx + T * 0.42, -Ht + 8))
    xs, w, y0, y1 = P["win"]
    for c in xs:
        r.poly(arch(c - w, c + w, -y0, -y1, "cut"), "$glass", stroke="none")
        r.poly(diamond(c, -(y0 + y1) / 2 + 1, w * 0.72, w * 1.15), "$stain", stroke="none")
    r.poly(shift(arch(-P["B"], P["B"], -P["b0"], -P["b1"], "cut"), tx), "$dark", stroke="none")
    shape = arch(-D, D, 0, -P["dh"], "cut")
    r.poly(shift(shape, tx), "$inside", stroke="none")
    part(r, J, "cross")
    r.poly(cross(tx, -P["S"] + 7, P["cw"], P["ch"] + 7, P["ct"]), "$gold")

    def leaf(side, pts):
        r.poly(pts, "$door.shade" if side > 0 else "$door", stroke="none")
        r.rect(tx + side * 6.5 - 2.5, -23, 5, 5.5, "$gold", stroke="none")
    doors(r, J, P, shape, leaf)
    part(r, J, "bell")
    x, y = J["bell"]
    r.rect(x - 2.6, y + 15, 5.2, 5.5, "$door", stroke="none")
    r.poly(bell_shape(x, y, 17), "$gold", stroke="none")


def draw_professional(r, J, P):
    tx, T, Ht, E, D, Hn = P["tx"], P["T"], P["Ht"], P["E"], P["D"], P["Hn"]
    part(r, J, "body")
    r.poly(rect(tx, -Hn - 4, E, 0), "$walls")
    r.poly(rect(tx + T, -Hn + 5, E, -Hn + 9), "$walls.shade", stroke="none")
    r.poly(rect(tx + T, -Hn + 5, tx + T + 6, -6), "$walls.shade", stroke="none")
    r.poly(rect(tx, -6, E + 1.5, 0), "$stone")
    rf = roof(P, 5)
    r.poly(rf, "$roof")
    r.poly([(tx + T, rf[2][1] - 6), (rf[2][0] - 0.7, rf[2][1] - 6), rf[2], (tx + T, rf[2][1])], "$roof.shade",
           stroke="none")
    r.poly([(tx + T, -P["R"] + 2), (tx + T + 9, -P["R"] + 2), (tx + T + 9, rf[2][1] - 6), (tx + T, rf[2][1] - 6)],
           "$roof.shade", stroke="none")
    r.poly([(tx + T + 20, -P["R"] + 5), (E - 20, -P["R"] + 5), (E - 20, -P["R"] + 8), (tx + T + 20, -P["R"] + 8)],
           "$roof.light", stroke="none")
    xs, w, y0, y1 = P["win"]
    for a, b in zip(xs, xs[1:]):
        c = (a + b) / 2
        r.poly([(c - 3, 0), (c - 3, -31), (c + 3, -36), (c + 3, 0)], "$stone")
    r.poly(rect(tx - T, -Ht, tx + T, 0), "$walls")
    r.poly(rect(tx + T - 6, -Ht, tx + T, 0), "$walls.shade", stroke="none")
    r.poly(rect(tx - T - 1.5, -6, tx + T + 1.5, 0), "$stone")
    r.poly(rect(tx - T - 1.5, -66, tx + T + 1.5, -62), "$stone")
    k = T * 0.7
    r.poly([(tx - T - P["te"], -Ht), (tx - k, -Ht - 11), (tx, -P["S"]), (tx + k, -Ht - 11), (tx + T + P["te"], -Ht)],
           "$roof")
    r.poly([(tx + T * 0.3, -Ht), (tx + T * 0.26, -Ht - 11), (tx, -P["S"]), (tx + k, -Ht - 11),
            (tx + T + P["te"], -Ht)], "$roof.shade", stroke="none")
    r.poly([(tx - T * 0.48, -Ht - 13), (tx - 3.2, -P["S"] + 15), (tx - 2.8, -P["S"] + 21), (tx - T * 0.32, -Ht - 13)],
           "$roof.light", stroke="none")
    r.poly(rect(tx - T - P["te"], -Ht - 1, tx + T + P["te"], -Ht + 3), "$stone")
    for c in xs:
        r.poly(arch(c - w - 2.5, c + w + 2.5, -y0 + 2, -y1 - 4, "lancet"), "$stone")
        r.poly(arch(c - w, c + w, -y0, -y1, "lancet"), "$glass")
        r.poly(rect(c - w + 0.8, -y0 - 10, c + w - 0.8, -y0 - 0.8), "$stain", stroke="none")
        r.poly(rect(c - 1.2, -y1 + 3, c + 1.2, -y0), "$stone", stroke="none")
        r.poly(rect(c - w, -y0 - 12, c + w, -y0 - 9.6), "$stone", stroke="none")
    r.poly(shift(arch(-P["B"], P["B"], -P["b0"], -P["b1"]), tx), "$dark", stroke="none")
    r.poly(shift(arch(-D - 3.5, D + 3.5, 0, -P["dh"] - 5, "lancet"), tx), "$stone")
    shape = arch(-D, D, -P["sill"], -P["dh"], "lancet")
    r.poly(shift(shape, tx), "$inside", stroke="none")
    r.poly(rect(tx - D - 6, -6, tx + D + 6, -3), "$stone")
    r.poly(rect(tx - D - 9, -3, tx + D + 9, 0), "$stone")
    part(r, J, "cross")
    r.poly(cross(tx, -P["S"] + 4, P["cw"], P["ch"] + 4, P["ct"]), "$gold")

    def leaf(side, pts):
        r.poly(pts, "$door")
        a, b = sorted((tx + side * 2.8, tx + side * (D - 2.4)))
        r.poly(rect(a, -17, b, -8.5), "$door.shade", stroke="none")
        r.poly(rect(a, -29, b, -20), "$door.shade", stroke="none")
        r.circle(tx + side * 2.6, -18.5, 1.4, "$gold", stroke="none")
    doors(r, J, P, shape, leaf)
    part(r, J, "bell")
    x, y = J["bell"]
    r.circle(x, y + 13.5, 2.2, "$door", stroke="none")
    r.poly(even(fillet(bell_shape(x, y, 13), 1.2), 1.2), "$gold", smooth=True)
    r.poly([(x - 3.9, y + 9.4), (x - 3.5, y + 3.2), (x - 1.3, y + 2.4), (x - 1.5, y + 9.4)], "$gold.light",
           stroke="none")


COLOURS = {
    "rounded": {"walls": "#fff3dc", "roof": "#3d8bff", "gold": "#ffd23f", "door": "#e8443a", "glass": "#bfe3ff",
                "stain": "#ff8fa3", "inside": "#2f4a7a", "dark": "#2f4a7a", "line": "#143468"},
    "simple": {"walls": "#fff3dc", "roof": "#3d8bff", "gold": "#ffd23f", "door": "#e8443a", "glass": "#a5d3ff",
               "stain": "#ff8fa3", "inside": "#2f4a7a", "dark": "#2f4a7a", "line": "#2b5596"},
    "professional": {"walls": "#e6e1d6", "stone": "#c4c2bd", "roof": "#4a6c96", "gold": "#e2b843", "door": "#a8453c",
                     "glass": "#8fbfe6", "stain": "#d98a7a", "inside": "#37465e", "dark": "#37465e",
                     "line": "#25497a"},
}
LIGHTS = {"rounded": {"glass": "#ffd23f", "stain": "#ff7a2e", "inside": "#ffd23f"},
          "simple": {"glass": "#ffd23f", "stain": "#ff9a2e", "inside": "#ffd23f"},
          "professional": {"glass": "#f0cf6a", "stain": "#d9843a", "inside": "#f0cf6a"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "plump soft hulls, a fat spire and round-topped windows and doors",
        "simple": "cut-card blocks, faceted arches, one straight shade per block",
        "professional": "a real-ratio stone church with buttresses, lancet windows, panelled doors and steps"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Church", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    shut = {pid: {"scale_x": 1, "scale_y": 1} for pid in ("door_l", "door_r")}
    wide = {pid: {"scale_x": 0.2, "scale_y": P["fold"]} for pid in ("door_l", "door_r")}
    r.state("closed", {**shut, "bell": {"rotate": 0}})
    r.state("open", {**wide, "bell": {"rotate": 0}})
    r.state("ringing", {**wide, "bell": {"rotate": 14}})
    r.state("ringing_back", {**wide, "bell": {"rotate": -14}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} church from its long side: {LOOK[style]}; a bell tower at the "
                             "left end with a blue spire and a golden cross, a golden bell in the tower arch, red "
                             "double doors, a long nave with a blue roof and stained-glass windows. States closed "
                             "(rest), open (doors open), ringing and ringing_back (doors open, the bell swung one "
                             "way and the other: play them in turn to ring it); variant lights on (warm "
                             "windows and doorway). "
                             "Large scenery: people stand in front of the tower doors.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3",
                                                  "church"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"church-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
