#!/usr/bin/env python3
"""Shower in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root on y 0: the riser pipe, its gooseneck arm and the shower head) + base (the floor flange)
  + valve (the mixer lever on the pipe, turns about its hub) + spray (a drawing-less pivot at the head's face) ->
  prop (the water: one row of drops under the head, a rain emitter whose copies fall towards the floor);
- ``PROPS``: proportions per style (pipe, arm, head, valve, drops);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (on, off).

    python scripts/dev/assets/items/shower.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/shower.py --style simple --save

States: ``off`` = the rest drawing (lever down, dry: the water row's main drawing is empty); ``on`` = lever up,
the water row swapped in (it runs). Household furniture: no prop clips;
the only clip is the water's own rain. Rig coords: y down, ground at y 0, x 0 about the middle; light from the top
left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import (Rig, bounds, crescent, even, shade_split, soft, thick)  # noqa: E402

META = dict(id="shower", name="shower", emoji="1F6BF", group="objects", subgroup="household",
            tags=["shower", "bathroom", "wash", "water", "shower head", "furniture", "fixture"], kind="object",
            template="object_rigid", drawn="side", main="metal", tier=1, aliases=["shower head", "showerhead"])

# part id: (parent, z, std); the water hangs behind the head from the spray pivot
SKELETON = {"body": (None, 0, "body"), "base": ("body", 1, None), "valve": ("body", 2, None),
            "spray": ("body", -2, None), "prop": ("spray", 0, "prop")}

PROPS = {
    "rounded": {"px": -34, "pw": 14, "top": -150, "ar": 31, "hn": 8, "hw": 31, "fy": -120, "vy": -84, "vr": 12,
                "lv": 24, "bw": 22, "bh": 11, "drop": 16, "dw": 10, "gap": 24,
                "xs": [(-19, 0.0), (0, 9.0), (19, 0.0)]},
    "simple": {"px": -30, "pw": 12, "top": -152, "ar": 24, "hn": 7, "hw": 29, "fy": -124, "vy": -84, "vr": 10,
               "lv": 22, "bw": 20, "bh": 9, "drop": 16, "dw": 9, "gap": 9,
               "xs": [(-20, 0.0), (0, 9.0), (20, 0.0)]},
    "professional": {"px": -30, "pw": 8, "top": -158, "ar": 22, "hn": 5, "hw": 27, "fy": -136, "vy": -86, "vr": 8,
                     "lv": 19, "bw": 15, "bh": 6, "drop": 13, "dw": 4.5, "gap": 7,
                     "xs": [(-20, 0.0), (-10, 8.0), (0, 0.0), (10, 8.0), (20, 0.0)]},
}
LEVER_UP = -34
OFF_TURN = 52


def head_x(P):
    return P["px"] + 2 * P["ar"]


def joints(P):
    hx = head_x(P)
    return {"body": (0.0, 0.0), "base": (P["px"], 0.0), "valve": (P["px"], P["vy"]),
            "spray": (hx, P["fy"]), "prop": (hx, P["fy"] + P["gap"])}


def emit(P):
    """Rain emitter: the row falls from under the head towards the floor (distance = x the row's drawn height)."""
    row_h = P["drop"] + max(dy for _x, dy in P["xs"])
    fall = -(P["fy"] + P["gap"]) - row_h - 8
    dist = min(4.0, fall / row_h)
    return {"preset": "rain", "copies": max(2, min(4, int(dist))), "distance": round(dist, 2)}  # rows never overlap


def part(r, J, pid, P=None):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=emit(P) if pid == "prop" else None)


def riser(P, n=10):
    """Centre line of the pipe: up from the flange, over the bend, down to the head's neck."""
    px, top, ar = P["px"], P["top"], P["ar"]
    pts = [(px, -4.0), (px, top)]
    cx = px + ar
    pts += [(cx - ar * math.cos(math.pi * i / n), top - ar * math.sin(math.pi * i / n)) for i in range(1, n + 1)]
    return pts + [(cx + ar, top + 6)]


def drop_tops(P):
    hx, y0 = head_x(P), P["fy"] + P["gap"]
    return [(hx + x, y0 + dy) for x, dy in P["xs"]]


def teardrop(x, y, L, w, n=18):
    """Evenly spaced teardrop points: soft tip at (x, y) on top, round belly below."""
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        pts.append((x + 0.5 * w * math.sin(t) * (math.sin(t / 2) ** 1.1) / 0.77, y + L * (1 - math.cos(t)) / 2))
    return pts


def lever_pts(P, w0, w1):
    """The lever centre line from the hub out to the right, tipped up (the rest = on)."""
    a = math.radians(LEVER_UP)
    vx, vy = P["px"], P["vy"]
    return [(vx, vy), (vx + P["lv"] * math.cos(a), vy + P["lv"] * math.sin(a))]


def draw_rounded(r, J, P):
    hx, fy, top = head_x(P), P["fy"], P["top"]
    part(r, J, "body")
    r.poly(even(thick(riser(P), P["pw"]), 3), "$metal", smooth=True)
    bell = [(hx - P["hn"], top + 2), (hx + P["hn"], top + 2), (hx + P["hw"], fy - 4), (hx + P["hw"], fy + 3),
            (hx - P["hw"], fy + 3), (hx - P["hw"], fy - 4)]
    r.poly(soft(bell, [5, 5, 8, 4, 4, 8], 30), "$metal", smooth=True)
    r.poly(crescent(hx, fy - 6, P["hw"] - 7, 12, -10, 85, 6), "$metal.shade", smooth=True, stroke="none")
    r.poly(even(thick([(P["px"] + 1.5, -14), (P["px"] + 1.5, top - 2)], 5.2, cap="round"), 3), "$metal.shade",
           smooth=True, stroke="none")
    part(r, J, "base")
    bw, bh = P["bw"], P["bh"]
    r.poly(soft([(P["px"] - bw, 0), (P["px"] - bw * 0.6, -bh), (P["px"] + bw * 0.6, -bh), (P["px"] + bw, 0)],
                [4, 6, 6, 4], 24), "$metal", smooth=True)
    part(r, J, "valve")
    vx, vy = J["valve"]
    a, b = lever_pts(P, 0, 0)
    r.capsule(a, b, 5.5, 4.5, fill="$metal")
    r.circle(vx, vy, P["vr"], "$metal")
    r.circle(vx + 1.5, vy + 1.5, P["vr"] - 6, "$metal.shade", stroke="none")
    part(r, J, "spray")
    part(r, J, "prop", P)
    for x, y in drop_tops(P):
        r.poly(teardrop(x, y, P["drop"], P["dw"]), "$water", smooth=True)


def facets(cx, cy, rx, ry, n, rot=0.0):
    return [(round(cx + rx * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360 * i / n)), 2)) for i in range(n)]


def draw_simple(r, J, P):
    hx, fy, top, px, pw, ar = head_x(P), P["fy"], P["top"], P["px"], P["pw"], P["ar"]
    part(r, J, "body")
    arm = [(px, -4), (px, top - ar + 6), (px + 6, top - ar), (hx - 6, top - ar), (hx, top - ar + 6), (hx, top + 4)]
    r.poly(thick(arm, pw, join="mitre", cap="butt"), "$metal")
    head = [(hx - P["hn"] - 1, top), (hx + P["hn"] + 1, top), (hx + P["hw"], fy - 2), (hx + P["hw"], fy + 3),
            (hx - P["hw"], fy + 3), (hx - P["hw"], fy - 2)]
    lit, dark = shade_split(head, (hx - 6, fy + 3), (hx + P["hw"], top + 6), least=5)
    r.poly(head, "$metal")
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")
    r.poly([(px - 0.5, -6), (px + pw / 2 - 0.8, -6), (px + pw / 2 - 0.8, top - ar + 8), (px - 0.5, top - ar + 10)],
           "$metal.shade", stroke="none")
    part(r, J, "base")
    bw, bh = P["bw"], P["bh"]
    flange = [(px - bw, 0), (px - bw + 4, -bh), (px + bw - 4, -bh), (px + bw, 0)]
    r.poly(flange, "$metal")
    lit, dark = shade_split(flange, (px - 2, 0), (px + bw, -bh - 2), least=4)
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")
    part(r, J, "valve")
    vx, vy = J["valve"]
    a, b = lever_pts(P, 0, 0)
    r.poly(thick([a, b], 9, cap="butt") , "$metal")
    hub = facets(vx, vy, P["vr"], P["vr"], 8, 22.5)
    r.poly(hub, "$metal")
    lit, dark = shade_split(hub, (vx - P["vr"], vy + P["vr"]), (vx + P["vr"], vy - P["vr"]), least=4)
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")
    part(r, J, "spray")
    part(r, J, "prop", P)
    L, w = P["drop"], P["dw"]
    for x, y in drop_tops(P):
        r.poly([(x, y), (x + w * 0.5, y + L * 0.55), (x + w * 0.42, y + L * 0.85), (x + w * 0.2, y + L),
                (x - w * 0.2, y + L), (x - w * 0.42, y + L * 0.85), (x - w * 0.5, y + L * 0.55)], "$water")


def draw_professional(r, J, P):
    hx, fy, top, px, pw = head_x(P), P["fy"], P["top"], P["px"], P["pw"]
    part(r, J, "body")
    r.poly(thick(riser(P, 14), pw), "$metal", smooth=False)
    neck = [(hx - P["hn"], top + 2), (hx + P["hn"], top + 2), (hx + P["hn"] + 5, fy - 8), (hx - P["hn"] - 5, fy - 8)]
    r.poly(neck, "$metal")
    disc = [(hx - P["hw"] + 3, fy - 9), (hx + P["hw"] - 3, fy - 9), (hx + P["hw"], fy - 6), (hx + P["hw"], fy),
            (hx - P["hw"], fy), (hx - P["hw"], fy - 6)]
    r.poly(disc, "$metal")
    r.poly([(hx - P["hw"] + 1.5, fy - 3.4), (hx + P["hw"] - 1.5, fy - 3.4), (hx + P["hw"] - 1.5, fy - 0.8),
            (hx - P["hw"] + 1.5, fy - 0.8)], "$metal.shade", stroke="none")
    r.poly([(hx + 1, top + 4), (hx + P["hn"] - 0.8, top + 4), (hx + P["hn"] + 3.6, fy - 9.5), (hx + 2, fy - 9.5)],
           "$metal.shade", stroke="none")
    r.poly([(px + 0.6, -5), (px + pw / 2 - 1, -5), (px + pw / 2 - 1, top), (px + 0.6, top)], "$metal.shade",
           stroke="none")
    r.poly([(px - pw / 2 + 1, -14), (px - 0.2, -14), (px - 0.2, top + 6), (px - pw / 2 + 1, top + 6)],
           "$metal.light", stroke="none")
    r.ellipse(hx - P["hw"] * 0.45, fy - 6.2, 8, 1.3, "#ffffff", stroke="none")
    part(r, J, "base")
    bw, bh = P["bw"], P["bh"]
    r.poly([(px - bw, 0), (px - bw + 3, -bh), (px + bw - 3, -bh), (px + bw, 0)], "$metal")
    r.poly([(px + 1, -bh + 1), (px + bw - 3.4, -bh + 1), (px + bw - 1, -1), (px + 1, -1)], "$metal.shade",
           stroke="none")
    part(r, J, "valve")
    vx, vy = J["valve"]
    r.ellipse(vx, vy, P["vr"] * 0.45, P["vr"], "$metal")
    a, b = lever_pts(P, 0, 0)
    r.capsule(a, b, 3.0, 2.2, fill="$metal")
    r.circle(vx + 1.5, vy, 4.2, "$metal")
    r.ellipse(vx + 2.5, vy + 1.5, 2.4, 1.6, "$metal.shade", stroke="none")
    part(r, J, "spray")
    part(r, J, "prop", P)
    for x, y in drop_tops(P):
        r.poly(teardrop(x, y, P["drop"], P["dw"]), "$water", smooth=True)


COLOURS = {
    "rounded": {"metal": "#b8c4d2", "water": "#5aa9ff", "line": "#2f3a48"},
    "simple": {"metal": "#b8c4d2", "water": "#5aa9ff", "line": "#4f5b6b"},
    "professional": {"metal": "#c4cad1", "water": "#5b9bd5", "line": "#4a525c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
PX_CM = 0.88


def build(style: str) -> Rig:
    """One style of the shower: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Shower", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, _y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": round(-y0 / PX_CM), "w": round((x1 - x0) / PX_CM)}, **META)
    r.view("side", {})
    for p in r.data["parts"]:
        if p["id"] == "prop":
            p.setdefault("swaps", {})["on"] = {"shapes": p["shapes"]}
            p["shapes"] = []
        elif p["id"] == "valve":
            p["rest"] = OFF_TURN
    r.state("off", {"valve": {"rotate": 0}, "prop": {"swap": "plain"}})
    r.state("on", {"valve": {"rotate": -OFF_TURN}, "prop": {"swap": "on"}})
    look = {"rounded": "a chunky toy pipe with a fat bell head", "simple": "crisp cut-card blocks, a squared "
            "gooseneck", "professional": "clean clipart at real ratios, a slim chrome riser and flat rain head"}[style]
    r.data["description"] = (f"{style.capitalize()} shower (a bathroom fixture, furniture: no motion of its own), side "
                             f"view: a chrome riser on a floor flange bending over into a shower head, a mixer lever "
                             f"on the pipe, light blue water falling from the head (rain emitter, prop under the "
                             f"drawing-less spray pivot, drawn only in the on state); states off (rest: lever down, "
                             f"dry) and on (lever up, water running: the sheet plays rain in it); a person stands under the head; {look}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "shower"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"shower-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
