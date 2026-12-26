#!/usr/bin/env python3
"""Cactus in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making assets
prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A desert column cactus: a tall
ribbed trunk with a domed crown and two upturned arms (right lower, left higher), standing in a low sand
mound; a pink flower opens on the crown in the "bloom" state.

    python scripts/dev/assets/items/cactus.py                        # every style: check sheets
    python scripts/dev/assets/items/cactus.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the trunk. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, even, fillet, thick  # noqa: E402

META = dict(id="cactus", name="cactus", emoji="1F335", group="animals_nature", subgroup="plant-other", tier=1,
            tags=["cactus", "saguaro", "desert", "plant", "succulent", "nature", "dry"], kind="plant",
            template="plant", size_cm=400, drawn="side", main="stem",
            aliases=["saguaro", "desert cactus", "succulent"])

SKELETON = {
    "roots": (None, 4, None), "stem_1": ("roots", 0, None), "stem_2": ("stem_1", 1, 0.1),
    "stem_3": ("stem_1", -1, 0.15), "stem_4": ("stem_2", -1, 0.2), "bloom": ("stem_2", 2, 0.25),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "stem_3": "stem_3", "stem_4": "stem_4", "bloom": "bloom"}

PROPS = {
    "rounded": {"H": 160, "tw": 25, "aw": 29, "gap": 20, "mw": 46, "mh": 13, "r0": 0.36, "r1": 0.66, "l0": 0.56,
                "l1": 0.8, "fl": 15},
    "simple": {"H": 166, "tw": 21, "aw": 25, "gap": 13, "mw": 40, "mh": 11, "r0": 0.36, "r1": 0.68, "l0": 0.56,
               "l1": 0.8, "fl": 14},
    "professional": {"H": 176, "tw": 16, "aw": 19, "gap": 12, "mw": 34, "mh": 8, "r0": 0.38, "r1": 0.69,
                     "l0": 0.57, "l1": 0.8, "fl": 12},
}


def joints(P):
    H, tw = P["H"], P["tw"]
    return {"roots": (0, 0), "stem_1": (0, -4), "stem_2": (0, -round(H * 0.48, 2)),
            "stem_3": (round(tw * 0.5, 2), -round(H * P["r0"], 2)),
            "stem_4": (-round(tw * 0.5, 2), -round(H * P["l0"], 2)), "bloom": (0, -H)}


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def arm_geom(P, side):
    """Shared arm layout: (root y, elbow column centre x, tip y) for the right (+1) / left (-1) arm."""
    H, tw, aw = P["H"], P["tw"], P["aw"]
    y0 = -H * (P["r0"] if side > 0 else P["l0"])
    yt = -H * (P["r1"] if side > 0 else P["l1"])
    ex = side * (tw + P["gap"] + aw / 2)
    return y0, ex, yt


def arm_line(P, side, rr=None, step=3):
    """Arm centre line: from inside the trunk out level, a quarter bend, then straight up to the tip."""
    y0, ex, yt = arm_geom(P, side)
    aw = P["aw"]
    rr = aw * 0.85 if rr is None else rr
    pts = [(0.0, y0 + 2)]
    cx, cy = ex - side * rr, y0 - rr
    for k in range(0, 9):
        a = math.radians(90 - k * 90 / 8)
        pts.append((cx + side * rr * math.cos(a), cy + rr * math.sin(a)))
    pts.append((ex, yt + aw / 2))
    return even([(round(x, 2), round(y, 2)) for x, y in pts], step, closed=False)


def cap_pts(cx, ytop, ybot, rx, n=10, bottom_round=True):
    """A vertical capsule outline (convex): round top from ytop, sides down to ybot (round or flat bottom)."""
    pts = [(cx + rx * math.cos(math.radians(180 + k * 180 / n)), ytop + rx + rx * math.sin(math.radians(180 + k * 180 / n)))
           for k in range(n + 1)]
    if bottom_round:
        pts += [(cx + rx * math.cos(math.radians(k * 180 / n)), ybot - rx + rx * math.sin(math.radians(k * 180 / n)))
                for k in range(n + 1)]
    else:
        pts += [(cx + rx, ybot), (cx - rx, ybot)]
    return [(round(x, 2), round(y, 2)) for x, y in pts]


def band(x0, x1, y0, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def draw_rounded(r, J, P):
    H, tw, aw, mw, mh = P["H"], P["tw"], P["aw"], P["mw"], P["mh"]
    dome = [(round(mw * math.cos(math.radians(a)), 2), round(-mh * math.sin(math.radians(a)), 2))
            for a in range(180, -1, -15)]
    part(r, J, "roots").poly(even(fillet([(-mw - 4, 0)] + dome[1:-1] + [(mw + 4, 0)], 6), 3), "$sand", smooth=True)
    r.poly(clip(band(mw * 0.35, mw, -mh, 0), [(x * 0.9, y * 0.8) for x, y in dome[1:-1]] + [(mw * 0.9, -0.5), (-mw * 0.9, -0.5)]),
           "$sand.shade", stroke="none")
    yj = -H * 0.48
    low = cap_pts(0, yj - H * 0.1, -1, tw, bottom_round=False)
    part(r, J, "stem_1").poly(even(low, 3), "$stem", smooth=True)
    r.poly(clip(band(tw * 0.42, tw, yj - H * 0.1, -1), cap_pts(0, yj - H * 0.1 + 1.5, -1, tw - 1.5,
                                                               bottom_round=False)),
           "$stem.shade", stroke="none")
    up = cap_pts(0, -H, yj + H * 0.06, tw * 0.98, bottom_round=False)
    part(r, J, "stem_2").poly(even(up, 3), "$stem", smooth=True)
    r.poly(clip(band(tw * 0.42, tw, -H, yj + H * 0.06), cap_pts(0, -H + 1.5, yj + H * 0.06, tw * 0.98 - 1.5,
                                                                bottom_round=False)),
           "$stem.shade", stroke="none")
    for pid, side in (("stem_3", 1), ("stem_4", -1)):
        y0, ex, yt = arm_geom(P, side)
        part(r, J, pid).poly(even(thick(arm_line(P, side), aw, join="round", cap="round", n=8), 3), "$stem",
                             smooth=True)
        col = cap_pts(ex, yt + 1.5, y0, aw / 2 - 1.5)
        r.poly(clip(band(ex + aw * 0.08, ex + aw, yt, y0), col), "$stem.shade", stroke="none")
    part(r, J, "bloom")
    r.draw("flower")
    fl, cy = P["fl"], -H - P["fl"] * 0.25
    for k in range(5):
        a = math.radians(-90 + (k - 2) * 38)
        r.ellipse(round(fl * 0.62 * math.cos(a), 2), round(cy + fl * 0.62 * math.sin(a), 2), fl * 0.5, fl * 0.42,
                  "$petal", rotate=math.degrees(a))
    r.circle(0, round(cy + 1, 2), fl * 0.36, "$pollen", stroke="none")
    r.draw()


def arm_block(P, side):
    y0, ex, yt = arm_geom(P, side)
    h, s = P["aw"] / 2, side
    c = P["aw"] * 0.45
    pts = [(0, y0 + h), (ex + s * (h - c), y0 + h), (ex + s * h, y0 + h - c), (ex + s * h, yt + h * 0.7),
           (ex + s * h * 0.45, yt), (ex - s * h * 0.45, yt), (ex - s * h, yt + h * 0.7), (ex - s * h, y0 - h + 2),
           (ex - s * (h + 3), y0 - h), (0, y0 - h)]
    return [(round(x, 2), round(y, 2)) for x, y in pts], (y0, ex, yt)


def column(cx, ytop, ybot, w0, w1, crown=True):
    """Straight-sided block from ybot up to ytop, faceted crown on top."""
    pts = [(cx - w0, ybot), (cx + w0, ybot)]
    if crown:
        pts += [(cx + w1, ytop + w1 * 0.85), (cx + w1 * 0.72, ytop + w1 * 0.3), (cx + w1 * 0.3, ytop),
                (cx - w1 * 0.3, ytop), (cx - w1 * 0.72, ytop + w1 * 0.3), (cx - w1, ytop + w1 * 0.85)]
    else:
        pts += [(cx + w1, ytop), (cx - w1, ytop)]
    return [(round(x, 2), round(y, 2)) for x, y in pts]


def right(pieces):
    """The chord piece on the right (shade side, light from the top left)."""
    pieces = [q for q in pieces if q]
    return max(pieces, key=lambda q: sum(x for x, _ in q) / len(q)) if pieces else []


def draw_simple(r, J, P):
    H, tw, aw, mw, mh = P["H"], P["tw"], P["aw"], P["mw"], P["mh"]
    mound = [(-mw, 0), (-mw * 0.72, -mh * 0.75), (-mw * 0.3, -mh), (mw * 0.3, -mh), (mw * 0.72, -mh * 0.75), (mw, 0)]
    part(r, J, "roots").poly(mound, "$sand")
    _, dark = chord_split(mound, (mw * 0.1, 0), (mw * 0.75, -mh * 1.3), least=5)
    if dark:
        r.poly(dark, "$sand.shade", stroke="none")
    yj = -H * 0.48
    low = column(0, yj - H * 0.1, -1, tw, tw * 0.97, crown=False)
    part(r, J, "stem_1").poly(low, "$stem")
    d1 = right(chord_split(low, (tw * 0.22, 0), (tw * 0.42, -H), least=5))
    if d1:
        r.poly(d1, "$stem.shade", stroke="none")
    up = column(0, -H, yj + H * 0.06, tw * 0.975, tw * 0.9)
    part(r, J, "stem_2").poly(up, "$stem")
    d2 = right(chord_split(up, (tw * 0.22, 0), (tw * 0.42, -H), least=5))
    if d2:
        r.poly(d2, "$stem.shade", stroke="none")
    for pid, side in (("stem_3", 1), ("stem_4", -1)):
        pts, (y0, ex, yt) = arm_block(P, side)
        part(r, J, pid).poly(pts, "$stem")
        col = [(ex - aw / 2, y0 - aw / 2), (ex - aw / 2, yt + aw * 0.35), (ex - aw * 0.22, yt),
               (ex + aw * 0.22, yt), (ex + aw / 2, yt + aw * 0.35), (ex + aw / 2, y0 + aw / 2 - aw * 0.45),
               (ex + aw * 0.05, y0 + aw / 2)] if side > 0 else \
              [(ex - aw / 2, y0 + aw / 2), (ex - aw / 2, yt + aw * 0.35), (ex - aw * 0.22, yt),
               (ex + aw * 0.22, yt), (ex + aw / 2, yt + aw * 0.35), (ex + aw / 2, y0 + aw / 2)]
        d = right(chord_split([(round(x, 2), round(y, 2)) for x, y in col], (ex + aw * 0.06, y0 + aw),
                              (ex + aw * 0.16, yt - 4), least=4))
        if d:
            r.poly(d, "$stem.shade", stroke="none")
    part(r, J, "bloom")
    r.draw("flower")
    fl, cy = P["fl"], -H - P["fl"] * 0.2
    pts = []
    for k in range(10):
        a = math.radians(-90 + k * 36)
        rad = fl if k % 2 == 0 else fl * 0.5
        pts.append((round(rad * math.cos(a), 2), round(cy + rad * math.sin(a) * 0.8, 2)))
    r.poly(pts, "$petal")
    r.poly([(round(fl * 0.3 * math.cos(math.radians(a)), 2), round(cy + fl * 0.26 * math.sin(math.radians(a)), 2))
            for a in range(0, 360, 60)], "$pollen", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    H, tw, aw, mw, mh = P["H"], P["tw"], P["aw"], P["mw"], P["mh"]
    part(r, J, "roots").path(f"M{-mw},0 C{-mw * 0.75},{-mh * 1.05} {-mw * 0.3},{-mh * 1.1} 0,{-mh * 1.05} "
                             f"C{mw * 0.35},{-mh * 1.1} {mw * 0.78},{-mh * 0.95} {mw},0 Z", "$sand")
    r.path(f"M{mw * 0.2},0 C{mw * 0.42},{-mh * 0.4} {mw * 0.5},{-mh * 0.75} {mw * 0.42},{-mh * 0.95} "
           f"C{mw * 0.72},{-mh * 0.82} {mw * 0.88},{-mh * 0.5} {mw * 0.93},0 Z", "$sand.shade", stroke="none")
    yj = -H * 0.48

    def ribs(win, x_rib, y0, y1, xr):
        r.poly(clip(band(xr, tw + 2, y1, y0), win), "$stem.shade", stroke="none")
        for x in x_rib:
            r.poly(clip(band(x - 1.3, x + 1.3, y1, y0), win), "$stem.shade", stroke="none")

    low = [(-tw * 1.06, -1), (tw * 1.06, -1), (tw, -tw * 0.6), (tw, yj - H * 0.1), (-tw, yj - H * 0.1),
           (-tw, -tw * 0.6)]
    part(r, J, "stem_1").poly(low, "$stem")
    ribs(band(-tw + 1.2, tw - 1.2, yj - H * 0.1, -1), (-tw * 0.45, tw * 0.1), -1, yj - H * 0.1, tw * 0.52)
    up = cap_pts(0, -H, yj + H * 0.06, tw * 0.97, n=14, bottom_round=False)
    part(r, J, "stem_2").poly(up, "$stem")
    inner = cap_pts(0, -H + 1.2, yj + H * 0.06, tw * 0.97 - 1.2, n=14, bottom_round=False)
    ribs(inner, (-tw * 0.45, tw * 0.1), yj + H * 0.06, -H, tw * 0.5)
    r.ellipse(round(-tw * 0.5, 2), round(-H + tw * 1.6, 2), tw * 0.14, tw * 1.0, "$stem.light", stroke="none")
    for pid, side in (("stem_3", 1), ("stem_4", -1)):
        y0, ex, yt = arm_geom(P, side)
        part(r, J, pid).poly(even(thick(arm_line(P, side, step=2.5), aw, join="round", cap="round", n=8), 2.5),
                             "$stem", smooth=True)
        col = cap_pts(ex, yt + 1.2, y0 - aw * 0.3, aw / 2 - 1.2, n=12)
        r.poly(clip(band(ex + aw * 0.14, ex + aw, yt, y0), col), "$stem.shade", stroke="none")
        r.poly(clip(band(ex - aw * 0.16 - 1.3, ex - aw * 0.16 + 1.3, yt, y0), col), "$stem.shade", stroke="none")
        r.ellipse(round(ex - aw * 0.22, 2), round(yt + aw * 1.1, 2), aw * 0.1, aw * 0.6, "$stem.light", stroke="none")
    part(r, J, "bloom")
    r.draw("flower")
    fl, cy = P["fl"], -H - P["fl"] * 0.1
    cup = [(-fl * 0.35, cy + fl * 0.2), (-fl * 0.95, cy - fl * 0.55), (-fl * 0.5, cy - fl * 0.4),
           (-fl * 0.35, cy - fl * 0.85), (0, cy - fl * 0.5), (fl * 0.35, cy - fl * 0.85), (fl * 0.5, cy - fl * 0.4),
           (fl * 0.95, cy - fl * 0.55), (fl * 0.35, cy + fl * 0.2)]
    r.poly([(round(x, 2), round(y, 2)) for x, y in cup], "$petal")
    r.poly([(round(x, 2), round(y, 2)) for x, y in [(fl * 0.05, cy + fl * 0.18), (fl * 0.35, cy - fl * 0.82),
                                                    (fl * 0.48, cy - fl * 0.4), (fl * 0.33, cy + fl * 0.18)]],
           "$petal.shade", stroke="none")
    r.ellipse(0, round(cy - fl * 0.42, 2), fl * 0.3, fl * 0.14, "$pollen", stroke="none")


COLOURS = {
    "rounded": {"stem": "#5cc46a", "sand": "#e0a85a", "petal": "#ff8fa3", "pollen": "#ffd23f", "line": "#1f4a24"},
    "simple": {"stem": "#5cc46a", "sand": "#e0aa62", "petal": "#ff8fa3", "pollen": "#ffd23f", "line": "#297032"},
    "professional": {"stem": "#4e9a58", "sand": "#cf9f6e", "petal": "#d9708a", "pollen": "#e2b843",
                     "line": "#1f3e23"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat pill trunk and bent pill arms, soft sand dome, round five-petal flower",
        "simple": "straight-sided column blocks with a faceted crown, square-elbowed arm blocks, straight chord "
                  "shade, faceted sand mound, star flower",
        "professional": "slim saguaro column with thin ribs, hard shade strip and light streak, slim upturned "
                        "arms, low sand mound, cup flower"}


def states(r):
    r.state("plain", {"bloom": {"swap": "plain"}})
    r.state("bloom", {"bloom": {"swap": "flower"}})


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Cactus", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    states(r)
    r.data["merge_outline"] = ["stem_1", "stem_2", "stem_3", "stem_4"]
    r.data["description"] = (f"{style.capitalize()} cactus (saguaro), side view: {LOOK[style]}; the sand mound "
                             "(roots) stays planted, stem_1 (lower trunk) sways from the sand, stem_2 (upper trunk "
                             "and crown), stem_3 (right arm) and stem_4 (left arm) trail it; states plain / bloom "
                             "(a flower opens on the crown, bloom part).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "cactus"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"cactus-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
