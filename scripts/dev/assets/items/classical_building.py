#!/usr/bin/env python3
"""Classical building in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0), roof (tiles and roof ornaments), door_l / door_r (hinged on the outer jambs);
- ``PROPS``: proportions per style (widths, levels, column places, door size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states + the lights-on variant.

    python scripts/dev/assets/items/classical_building.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/classical_building.py --style simple --save

A Greek temple front (museum, theatre, monument): a low wide portico of warm sandstone, columns before a dark hall,
tall double doors in the middle bay, a terracotta tiled gable with ornaments on its three corners.
Rounded = four fat pill columns, cushion capitals, ball ornaments; simple = cut-card tapered columns, block ornaments,
a straight shade cut on each block; professional = six fluted columns with swelling shafts, a frieze of triglyphs, a
sunk pediment, leaf ornaments, panelled doors.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, shade_split, soft  # noqa: E402

META = dict(id="classical_building", name="classical building", emoji="1F3DB FE0F", group="travel_places",
            subgroup="place-building",
            tags=["classical", "building", "temple", "museum", "monument", "columns", "greek", "roman", "theatre",
                  "history"],
            kind="place", template="object_rigid", drawn="side", main="stone", tier=2,
            aliases=["museum", "greek temple", "roman temple", "monument"])
REAL_H = 1400

SKELETON = {"body": (None, 0), "door_l": ("body", 1), "door_r": ("body", 1), "roof": ("body", 2)}

# w: hall half width, sw: lowest step, ew: beam, rw: eaves, floor / cap / top / peak: levels, cols: right half
PROPS = {
    "rounded": {"w": 80, "sw": 108, "ew": 94, "rw": 104, "floor": -22, "cap": -88, "top": -108, "peak": -150,
                "cols": (33, 76), "cr": 9.5, "dw": 12, "dh": 52},
    "simple": {"w": 82, "sw": 110, "ew": 96, "rw": 106, "floor": -20, "cap": -88, "top": -108, "peak": -148,
               "cols": (30, 78), "cr": 10, "dw": 14, "dh": 52},
    "professional": {"w": 88, "sw": 116, "ew": 99, "rw": 107, "floor": -18, "cap": -92, "top": -111, "peak": -146,
                     "cols": (22, 55, 88), "cr": 7, "dw": 11.5, "dh": 52},
}


def joints(P):
    y = P["floor"] - P["dh"] / 2
    return {"body": (0, 0), "roof": (0, P["top"]), "door_l": (-P["dw"], y), "door_r": (P["dw"], y)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def cols(P):
    return sorted([-x for x in P["cols"]] + list(P["cols"]))


def draw_rounded(r, J, P):
    w, sw, ew, rw, fl, cap, top, peak = (P[k] for k in ("w", "sw", "ew", "rw", "floor", "cap", "top", "peak"))
    cr, dw, dh = P["cr"], P["dw"], P["dh"]
    part(r, J, "body")
    r.rrect(-w, cap - 6, w * 2, fl - cap + 12, 4, "$hall")
    for hw, y0, y1 in ((sw, -12, 0), (sw - 9, fl, -10)):
        r.rrect(-hw, y0, hw * 2, y1 - y0, 5.5, "$stone")
    r.rrect(-sw + 9, -12, (sw - 9) * 2, 4, 2, "$stone.shade", stroke="none")
    r.rect(-dw, fl - dh, dw * 2, dh, "$inside", stroke="none")
    for x in cols(P):
        r.poly(soft([(x - cr + 1.5, cap), (x + cr - 1.5, cap), (x + cr + 1, fl), (x - cr - 1, fl)], 3, 28), "$stone",
               smooth=True)
        r.rrect(x - cr - 3, fl - 7, cr * 2 + 6, 8, 4, "$stone")
        r.rrect(x - cr - 4, cap - 3, cr * 2 + 8, 10, 5, "$stone")
    r.rrect(-ew, top, ew * 2, cap - top, 7, "$stone")
    r.rrect(-ew + 8, cap - 6, (ew - 8) * 2, 5.5, 2.7, "$stone.shade", stroke="none")
    part(r, J, "roof")
    r.poly(soft([(-rw, top + 3), (rw, top + 3), (0, peak)], [7, 7, 10], 44), "$roof", smooth=True)
    r.poly(soft([(-rw + 32, top - 4), (rw - 32, top - 4), (0, peak + 14)], [4, 4, 6], 36), "$stone", smooth=True,
           stroke="none")
    for x, y in ((-rw + 6, top - 5), (rw - 6, top - 5), (0, peak + 1)):
        r.circle(x, y, 8, "$roof")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        r.rect(min(0, s * dw), fl - dh, dw, dh, "$door", stroke="none")
        r.rrect(s * 6 - 2.9, fl - dh + 7, 5.8, dh - 14, 2.9, "$door.shade", stroke="none")


def draw_simple(r, J, P):
    w, sw, ew, rw, fl, cap, top, peak = (P[k] for k in ("w", "sw", "ew", "rw", "floor", "cap", "top", "peak"))
    cr, dw, dh = P["cr"], P["dw"], P["dh"]

    def cut(pts, fill, a, b, least=5):
        """A block with its lower right cut off in the shade tone by the line a -> b."""
        r.poly(pts, fill)
        dark = shade_split(pts, a, b, least)[1]
        if dark:
            r.poly(dark, f"{fill}.shade", stroke="none")

    part(r, J, "body")
    r.poly(rect(-w, cap - 6, w, fl + 6), "$hall")
    cut(rect(-sw, -10, sw, 0), "$stone", (sw - 26, 0), (sw - 14, -10))
    cut(rect(-sw + 10, fl, sw - 10, -10), "$stone", (sw - 40, -10), (sw - 28, fl))
    r.poly(rect(-dw - 5, fl - dh - 6, dw + 5, fl), "$stone.shade", stroke="none")
    r.poly(rect(-dw, fl - dh, dw, fl), "$inside", stroke="none")
    for x in cols(P):
        cut([(x - cr + 2, cap + 7), (x + cr - 2, cap + 7), (x + cr, fl - 6), (x - cr, fl - 6)], "$stone",
            (x + 1, fl - 6), (x + cr - 2, cap + 16))
        r.poly(rect(x - cr - 3, fl - 7, x + cr + 3, fl), "$stone")
        r.poly([(x - cr - 5, cap - 1), (x + cr + 5, cap - 1), (x + cr + 5, cap + 3), (x + cr - 1, cap + 9),
                (x - cr + 1, cap + 9), (x - cr - 5, cap + 3)], "$stone")
    r.poly(rect(-ew, top, ew, cap), "$stone")
    for x in (-78, -52, -26, 0, 26, 52, 78):
        r.poly(rect(x - 5, top + 7, x + 5, cap - 4), "$stone.shade", stroke="none")
    part(r, J, "roof")
    r.poly([(-rw, top + 3), (-rw, top - 3), (0, peak), (rw, top - 3), (rw, top + 3)], "$roof")
    r.poly([(4, peak + 8), (rw - 3, top - 2), (rw - 3, top + 1), (rw - 34, top + 1)], "$roof.shade", stroke="none")
    tym = [(-rw + 32, top - 4), (rw - 32, top - 4), (0, peak + 12)]
    r.poly(tym, "$stone", stroke="none")
    r.poly(shade_split(tym, (10, top - 4), (36, peak + 14), 5)[1], "$stone.shade", stroke="none")
    for x, y in ((-rw + 5, top - 3), (rw - 5, top - 3), (0, peak + 4)):
        r.poly([(x - 6, y + 2), (x - 8, y - 6), (x, y - 14), (x + 8, y - 6), (x + 6, y + 2)], "$roof")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        x0 = min(0, s * dw)
        r.poly(rect(x0, fl - dh, x0 + dw, fl), "$door", stroke="none")
        r.poly(rect(x0 + dw - 6, fl - dh, x0 + dw, fl), "$door.shade", stroke="none")


def draw_professional(r, J, P):
    w, sw, ew, rw, fl, cap, top, peak = (P[k] for k in ("w", "sw", "ew", "rw", "floor", "cap", "top", "peak"))
    cr, dw, dh = P["cr"], P["dw"], P["dh"]
    part(r, J, "body")
    r.poly(rect(-w, cap - 4, w, fl + 4), "$hall")
    r.poly(rect(-w, cap, w, cap + 9), "$hall.shade", stroke="none")
    for hw, y0, y1 in ((sw, -6, 0), (sw - 6, -12, -6), (sw - 12, fl, -12)):
        r.poly(rect(-hw, y0, hw, y1), "$stone")
        r.poly(rect(-hw + 0.6, y0 + 2.5, hw - 0.6, y1 - 0.4), "$stone.shade", stroke="none")
    r.poly([(-dw - 3.5, fl), (-dw - 3, fl - dh - 3), (-dw - 5, fl - dh - 3), (-dw - 5, fl - dh - 7),
            (dw + 5, fl - dh - 7), (dw + 5, fl - dh - 3), (dw + 3, fl - dh - 3), (dw + 3.5, fl)], "$stone")
    r.poly(rect(-dw, fl - dh, dw, fl), "$inside", stroke="none")
    for x in cols(P):
        n, y0, y1 = cr * 0.8, cap + 8, fl - 4
        mid = y0 + (y1 - y0) * 0.6
        r.poly([(x - n, y0), (x + n, y0), (x + cr * 0.96, mid), (x + cr, y1), (x - cr, y1), (x - cr * 0.96, mid)],
               "$stone")
        r.poly([(x + n * 0.32, y0 + 0.5), (x + n - 0.5, y0 + 0.5), (x + cr - 0.5, y1 - 0.5), (x + cr * 0.36, y1 - 0.5)],
               "$stone.shade", stroke="none")
        r.poly(rect(x - 3.1, y0 + 3, x - 0.1, y1 - 3), "$stone.shade", stroke="none")
        r.poly(rect(x - cr - 2, fl - 4, x + cr + 2, fl), "$stone")
        r.poly([(x - n, y0), (x - cr - 2.5, cap + 4), (x + cr + 2.5, cap + 4), (x + n, y0)], "$stone")
        r.poly(rect(x - cr - 3, cap, x + cr + 3, cap + 4), "$stone")
    r.poly(rect(-ew, top, ew, cap), "$stone")
    r.poly(rect(-ew + 0.6, cap - 4, ew - 0.6, cap - 0.9), "$stone.shade", stroke="none")
    for i in range(-5, 6):
        for d in (-2.6, 2.6):
            r.poly(rect(i * 17.4 + d - 1.5, top + 3.5, i * 17.4 + d + 1.5, cap - 6), "$stone.shade", stroke="none")
    part(r, J, "roof")
    r.poly([(-rw, top + 1), (-rw, top - 4), (0, peak), (rw, top - 4), (rw, top + 1)], "$roof")
    r.poly([(-rw + 8, top - 4.6), (-5, peak + 3.4), (-5, peak + 6.4), (-rw + 18, top - 4.6)], "$roof.light",
           stroke="none")
    r.poly([(-rw + 24, top - 3.5), (0, peak + 8), (rw - 24, top - 3.5)], "$stone")
    r.poly([(-rw + 40, top - 3.8), (0, peak + 13), (rw - 40, top - 3.8)], "$stone.shade", stroke="none")
    for x, y in ((-rw + 4, top - 4), (rw - 4, top - 4), (0, peak + 2)):
        r.poly([(x - 3, y + 1), (x - 6.5, y - 5), (x - 4.5, y - 8.5), (x - 2.6, y - 7), (x, y - 13), (x + 2.6, y - 7),
                (x + 4.5, y - 8.5), (x + 6.5, y - 5), (x + 3, y + 1)], "$roof")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        x0 = min(0, s * dw)
        r.poly(rect(x0, fl - dh, x0 + dw, fl), "$door")
        for y0, y1 in ((fl - dh + 4, fl - dh + 22), (fl - 26, fl - 4)):
            r.poly(rect(x0 + 2.8, y0, x0 + dw - 2.8, y1), "$door.shade", stroke="none")


COLOURS = {
    "rounded": {"stone": "#f7d689", "hall": "#5d7fb8", "inside": "#38507c", "door": "#a85f2c", "roof": "#f0703a",
                "line": "#553c10"},
    "simple": {"stone": "#efcf8c", "hall": "#6780ab", "inside": "#3c4f73", "door": "#9a5a30", "roof": "#e8663a",
               "line": "#84652c"},
    "professional": {"stone": "#d9c49a", "hall": "#66748c", "inside": "#36404f", "door": "#855335",
                     "roof": "#bf6a45", "line": "#5c4a2c"},
}
LIGHTS = {"rounded": {"hall": "#ff9a2e", "inside": "#ffe98a"}, "simple": {"hall": "#f2a63c", "inside": "#ffe07a"},
          "professional": {"hall": "#d39a4a", "inside": "#f3dc95"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "four fat soft columns, cushion capitals, ball ornaments on the roof",
        "simple": "four cut-card tapered columns, block ornaments, straight shade cuts",
        "professional": "six fluted columns, a carved frieze, a sunk pediment and leaf ornaments on the roof"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Classical building", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1)})
    r.view("side", {})
    r.state("closed", {"door_l": {"scale_x": 1}, "door_r": {"scale_x": 1}})
    r.state("open", {"door_l": {"scale_x": 0.2}, "door_r": {"scale_x": 0.2}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} classical building (Greek temple, museum), front ({LOOK[style]}): "
                             "sandstone columns on wide steps before a dark hall, terracotta gable roof, tall brown "
                             "double doors; large scenery; states closed / open (the doors), variant lights on (the "
                             "hall lit warm).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "classical_building"),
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
        sheet.save(os.path.join(a.out, f"classical_building-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
