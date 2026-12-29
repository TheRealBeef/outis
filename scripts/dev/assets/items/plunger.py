#!/usr/bin/env python3
""""plunger" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the rubber lip on the floor, never moves) + cup (the rubber dome, pivot on the lip, squashes)
  + handle (wooden stick with its rubber collar, slides down with the dome's top) + grip (drawing-less: the holding
  hand), the same in every style;
- ``PROPS``: per style the sizes; ``draw_<style>(r, P)``: that style's own construction;
- states ``up`` (rest) and ``pressed`` (the dome flattened and bulging, the handle down by the height it lost).

    python scripts/dev/assets/items/plunger.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/plunger.py --style simple --save

Side view, standing upright on its cup (the wide mouth holds it up, so it does not lean). Rounded = a fat bell with a
pill lip and a chunky pill stick; simple = a faceted cut-card cup with one straight-chord shade; professional = a
real-ratio cup with a stepped lip and collar, a slim turned stick, thin colour edges, shade and a gloss streak.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, fillet, in_px, shade_split, soft  # noqa: E402

META = dict(id="plunger", name="plunger", emoji="1FAA0", group="objects", subgroup="household",
            tags=["plunger", "toilet", "bathroom", "plumber", "plumbing", "unclog", "blocked drain", "suction",
                  "force cup", "household"],
            kind="object", template="object_rigid", drawn="side", main="rubber", tier=2,
            aliases=["toilet plunger", "force cup", "sink plunger"])

SKELETON = {"body": (None, 0), "cup": ("body", 1), "handle": ("body", 2), "grip": ("handle", 3)}

# H height, W lip width, l lip height, D dome height above the lip, wd dome's widest half, T stick width,
# cw / ch collar half width / height
PROPS = {
    "rounded": {"H": 164, "W": 68, "l": 13, "D": 40, "wd": 30.5, "T": 16, "cw": 14, "ch": 16},
    "simple": {"H": 168, "W": 66, "l": 10, "D": 38, "wd": 29, "T": 13, "cw": 11.5, "ch": 15},
    "professional": {"H": 180, "W": 60, "l": 7, "D": 36, "wd": 26.5, "T": 8.5, "cw": 8, "ch": 15},
}
COLOURS = {
    "rounded": {"rubber": "#e8443a", "wood": "#f0b060", "line": "#5a1410"},
    "simple": {"rubber": "#e8443a", "wood": "#d9a05c", "line": "#8f2a22"},
    "professional": {"rubber": "#c94a3f", "wood": "#cf9f6e", "line": "#571f1a"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"h": 48.0, "w": 18.0, "d": 18.0}
PRESS = 0.58
BULGE = 1.1
GRIP = 0.8


def mirror(right):
    """A symmetric closed outline from its right side (bottom -> top)."""
    return list(right) + [(-x, y) for x, y in reversed(right)]


def skeleton(r, P, pid):
    parent, z = SKELETON[pid]
    top = -(P["l"] + P["D"])
    y = {"body": 0, "cup": -P["l"] * 0.6, "handle": top, "grip": -P["H"] * GRIP}[pid]
    r.part(pid, [0, y], parent=parent, std="body" if pid == "body" else None, z=z)


def dome(P, profile):
    """The dome's outline from (share of wd, share of D) pairs, bottom -> top; it starts inside the lip."""
    base = -P["l"] * 0.6
    return mirror([(k * P["wd"], base - t * (P["D"] + P["l"] * 0.4)) for k, t in profile])


def draw_rounded(r, P):
    H, W, l, T, cw, ch = (P[k] for k in ("H", "W", "l", "T", "cw", "ch"))
    top = -(l + P["D"])
    skeleton(r, P, "body")
    r.capsule([-W / 2 + l / 2, -l / 2], [W / 2 - l / 2, -l / 2], l / 2, fill="$rubber")
    skeleton(r, P, "cup")
    d = soft(dome(P, [(0.92, 0), (1.0, 0.35), (0.86, 0.72), (0.42, 1.0)]), [4, 12, 14, 8, 8, 14, 12, 4], 44)
    r.poly(d, "$rubber", smooth=True)
    wd = P["wd"]
    r.poly(soft([(wd * 0.46, top + 5), (wd * 0.8, top + 13), (wd * 0.95, top + 27), (wd * 0.9, -l * 0.95),
                 (wd * 0.5, -l * 0.95), (wd * 0.62, top + 26)], [1, 10, 10, 3, 3, 12], 36),
           "$rubber.shade", stroke="none", smooth=True)
    skeleton(r, P, "handle")
    r.capsule([0, top - 6], [0, -H + T / 2], T / 2, fill="$wood")
    r.rrect(T * 0.1, -H + T * 0.6, T * 0.34, H + top - ch - T * 0.6 + 8, T * 0.17, "$wood.shade", stroke="none")
    r.rrect(-cw, top - ch + 4, 2 * cw, ch, 6, "$rubber")


def draw_simple(r, P):
    H, W, l, T, cw, ch = (P[k] for k in ("H", "W", "l", "T", "cw", "ch"))
    top = -(l + P["D"])
    skeleton(r, P, "body")
    r.poly(fillet(mirror([(W / 2, 0), (W / 2 - 1.5, -l)]), 1.5, 2), "$rubber")
    r.poly([(W * 0.125, -1), (W / 2 - 1, -1), (W / 2 - 1.8, -l), (W * 0.165, -l)], "$rubber.shade", stroke="none")
    skeleton(r, P, "cup")
    d = dome(P, [(0.98, 0), (1.0, 0.42), (0.8, 0.8), (0.36, 1.0)])
    r.poly(fillet(d, 2.5, 2), "$rubber")
    _lit, dark = shade_split([(x * 0.97, y) for x, y in d], (P["wd"] * 0.34, -l * 0.5), (P["wd"] * 0.8, top),
                             least=4)
    if dark:
        r.poly(dark, "$rubber.shade", stroke="none")
    skeleton(r, P, "handle")
    r.poly(fillet(mirror([(T / 2, top), (T / 2 * 0.86, -H)]), [0, 2.5, 2.5, 0], 2), "$wood")
    r.poly([(0, top), (T * 0.42, top), (T * 0.37, -H + 2), (0, -H + 2)], "$wood.shade",
           stroke="none")
    r.poly(fillet(mirror([(cw * 1.15, top + 4), (cw * 0.85, top + 4 - ch)]), 2, 2), "$rubber")
    r.poly([(cw * 0.2, top + 3), (cw * 1.0, top + 3), (cw * 0.72, top + 5.5 - ch), (cw * 0.2, top + 5.5 - ch)],
           "$rubber.shade", stroke="none")


def draw_professional(r, P):
    H, W, l, T, cw, ch = (P[k] for k in ("H", "W", "l", "T", "cw", "ch"))
    top, wd = -(l + P["D"]), P["wd"]
    skeleton(r, P, "body")
    r.poly(fillet(mirror([(W / 2, 0), (W / 2, -l * 0.55), (wd * 0.96, -l)]), [1.6, 1.6, 0, 0, 1.6, 1.6], 4), "$rubber")
    r.poly([(W * 0.2, -0.8), (W / 2 - 1.2, -0.8), (W / 2 - 1.2, -l * 0.5), (wd * 0.9, -l + 0.6), (W * 0.23, -l + 0.6)],
           "$rubber.shade", stroke="none")
    skeleton(r, P, "cup")
    prof = [(0.95, 0), (1.0, 0.22), (0.98, 0.45), (0.87, 0.68), (0.65, 0.86), (0.32, 1.0)]
    d = fillet(dome(P, prof), [0] + [6] * 4 + [2, 2] + [6] * 4 + [0], 4)
    r.poly(d, "$rubber")
    right = d[:len(d) // 2]
    r.poly([(x * 0.97, y) for x, y in right] + [(x * 0.52, y) for x, y in reversed(right)], "$rubber.shade",
           stroke="none")
    r.poly(soft([(-wd * 0.8, -l - P["D"] * 0.28), (-wd * 0.74, -l - P["D"] * 0.55), (-wd * 0.5, -l - P["D"] * 0.78),
                 (-wd * 0.42, -l - P["D"] * 0.72), (-wd * 0.6, -l - P["D"] * 0.52), (-wd * 0.66, -l - P["D"] * 0.28)],
                1.5, 24), "$rubber.light", stroke="none", smooth=True)
    skeleton(r, P, "handle")
    k = T / 2
    r.poly(fillet(mirror([(k, top), (k, -H + 18), (k * 1.15, -H + 8), (k * 0.9, -H)]),
                  [0, 5, 4, 3.5, 3.5, 4, 5, 0], 4), "$wood")
    r.poly([(k * 0.3, top), (k * 0.86, top), (k * 0.86, -H + 18), (k * 0.95, -H + 8), (k * 0.6, -H + 3),
            (k * 0.3, -H + 6)], "$wood.shade", stroke="none")
    r.rect(-k * 0.65, -H + 12, 2.2, H + top - 12, "$wood.light", stroke="none")
    r.poly(fillet(mirror([(cw * 1.25, top + 3), (cw, top - 2), (cw * 0.92, top + 3 - ch)]), 1.6, 3), "$rubber")
    r.poly([(cw * 0.35, top + 2), (cw * 1.1, top + 2), (cw * 0.88, top - 2), (cw * 0.8, top + 4 - ch),
            (cw * 0.35, top + 4 - ch)], "$rubber.shade", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a fat soft bell with a pill lip on a chunky pill stick",
        "simple": "a faceted cut-card cup on a straight tapered stick, one chord shade",
        "professional": "a real-ratio cup with a stepped lip and collar on a slim turned stick, thin colour edges, "
                        "a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Plunger", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    skeleton(r, P, "grip")
    r.ground()
    down = round((P["D"] + P["l"] * 0.4) * (1 - PRESS), 2)
    r.state("up", {"cup": {"scale_x": 1, "scale_y": 1}, "handle": {"y": in_px(0)}})
    r.state("pressed", {"cup": {"scale_x": BULGE, "scale_y": PRESS}, "handle": {"y": in_px(down)}})
    r.asset(style=style, size_cm=dict(SIZE), **META)
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} plunger standing upright on its cup: {LOOK[style]}; red rubber cup "
                             "and collar, light-brown wooden handle. States up and pressed (the cup squashes flat, the "
                             "handle goes down): do them in turn to plunge. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "plunger"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"plunger-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
