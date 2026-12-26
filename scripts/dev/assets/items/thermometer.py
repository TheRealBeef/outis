#!/usr/bin/env python3
""""thermometer" (an upright weather thermometer: a glass tube on a round bulb of red liquid) in every style
(rounded, simple, professional) from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root: the clear glass tube + bulb, the red bulb fill and the scale ticks), column (the red
  column, pivot at the bulb centre: states scale it up / down, so a state change rises or falls smoothly), glass
  (shade / gloss laid over the column and bulb), grip (drawing-less, mid tube: where a hand holds it); the same in
  every style;
- ``PROPS``: per style the height, tube / bulb radius, wall inset, column width and offset, tick layout;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states mild (rest) / hot / cold.

    python scripts/dev/assets/items/thermometer.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/thermometer.py --style simple --save

Drawn upright (a weather instrument is read standing; the column rises up the tube). Rounded = one chunky soft
glass hull with a fat bulb, a few chunky ticks and a soft crescent on the bulb; simple = cut-card straight tube
with a faceted bulb, a straight-chord shade on the bulb and a strip down the glass; professional = slim real-ratio
tube, thin fine ticks, a hard bulb shade and white gloss streaks.

Rig coords: y down, ground at y 0 (the bulb's bottom), x 0 on the tube's axis; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, crescent, fillet, shade_split, soft  # noqa: E402

HEIGHT_CM = 30.0
META = dict(id="thermometer", name="thermometer", emoji="1F321 FE0F", group="travel_places",
            subgroup="sky & weather",
            tags=["thermometer", "temperature", "weather", "heat", "hot", "cold", "fever", "degrees", "climate",
                  "holdable"],
            kind="object", template="object_rigid", drawn="side", main="glass", tier=1,
            aliases=["thermometer", "temperature", "weather thermometer"])

SKELETON = {"body": (None, 0, "body"), "column": ("body", 1, None), "glass": ("body", 2, None),
            "grip": ("body", 3, None)}

PROPS = {
    "rounded": {"H": 170, "Rt": 16, "Rb": 27, "i": 7, "cw": 10, "cx": 3.5,
                "ticks": (-12.5, -3.2, 0.62, 4, 5.5), "lv": {"mild": 0.5, "hot": 0.9, "cold": 0.3}},
    "simple": {"H": 172, "Rt": 14, "Rb": 24, "i": 6, "cw": 9, "cx": 2.0,
               "ticks": (-11.0, -3.8, 0.7, 5, 4.6), "lv": {"mild": 0.5, "hot": 0.9, "cold": 0.3}},
    "professional": {"H": 180, "Rt": 9.5, "Rb": 16, "i": 3.2, "cw": 5.5, "cx": -1.2,
                     "ticks": (2.8, 8.0, 0.6, 9, 2.4), "lv": {"mild": 0.5, "hot": 0.9, "cold": 0.3}},
}

COLOURS = {
    "rounded": {"glass": "#d4ecff", "liquid": "#e8443a", "tick": "#4a4f5a", "line": "#1e3f66"},
    "simple": {"glass": "#d4ecff", "liquid": "#e8443a", "tick": "#4a4f5a", "line": "#3a6590"},
    "professional": {"glass": "#dcebf6", "liquid": "#c94a3f", "tick": "#5a6270", "line": "#3a5670"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def geo(P):
    """Shared numbers: bulb centre y, tube junction y, inner top y, the column's mild top y."""
    H, Rt, Rb, i = P["H"], P["Rt"], P["Rb"], P["i"]
    cy = -Rb
    yj = cy - math.sqrt(Rb * Rb - Rt * Rt)
    top_in = -H + i + P["cw"] * 0.5
    span = cy - top_in
    return {"cy": cy, "yj": yj, "top_in": top_in, "span": span,
            "lvl": {k: cy - span * v for k, v in P["lv"].items()}}


def hull_pts(P, n_cap, n_bulb, flat_top=False):
    """Glass outline: the top (a round cap, or flat for simple), down the right side, round the bulb, up the
    left side."""
    H, Rt, Rb = P["H"], P["Rt"], P["Rb"]
    g = geo(P)
    pts = []
    if flat_top:
        pts += [(-Rt, -H), (Rt, -H)]
    else:
        ccy = -H + Rt
        for k in range(n_cap + 1):
            a = math.pi + math.pi * k / n_cap
            pts.append((Rt * math.cos(a), ccy + Rt * math.sin(a)))
    a0 = -math.acos(Rt / Rb)
    a1 = math.pi + math.acos(Rt / Rb)
    pts.append((Rt, g["yj"]))
    for k in range(1, n_bulb):
        a = a0 + (a1 - a0) * k / n_bulb
        pts.append((Rb * math.cos(a), g["cy"] + Rb * math.sin(a)))
    pts.append((-Rt, g["yj"]))
    return [(round(x, 2), round(y, 2)) for x, y in pts]


def facet_circle(cx, cy, rad, n, rot=0.0):
    return [(round(cx + rad * math.cos(math.tau * k / n + rot), 2), round(cy + rad * math.sin(math.tau * k / n + rot), 2))
            for k in range(n)]


def part(r, P, pid):
    g = geo(P)
    joints = {"body": (0, -P["H"] * 0.45), "column": (P["cx"], g["cy"]), "glass": (0, -P["H"] * 0.45),
              "grip": (0, -P["H"] * 0.5)}
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(joints[pid]), parent=parent, std=std, z=z)


def ticks(P):
    """of each tick: long and short in turn, from just over the bulb to near the top."""
    g = geo(P)
    x0, x1, short, n, th = P["ticks"]
    ya, yb = g["yj"] - th * 1.6, g["top_in"] + th * 1.2
    out = []
    for k in range(n):
        y = ya + (yb - ya) * k / (n - 1)
        w = (x1 - x0) if k % 2 == 0 else (x1 - x0) * short
        x = x0 if x0 < 0 else x0
        if x0 < 0 and k % 2:
            x = x1 - w
        out.append((round(x, 2), round(y - th / 2, 2), round(w, 2), th))
    return out


def column_rect(P, cap_round):
    """The column's mild drawing: from inside the bulb (bulb centre) up to the mild level."""
    g = geo(P)
    x0 = P["cx"] - P["cw"] / 2
    top = g["lvl"]["mild"]
    return x0, top, P["cw"], g["cy"] + 2 - top


def state_scales(P):
    g = geo(P)
    mild = g["cy"] - g["lvl"]["mild"]
    return {k: round((g["cy"] - g["lvl"][k]) / mild, 3) for k in ("mild", "hot", "cold")}


def draw_rounded(r, P):
    g = geo(P)
    Rb, i = P["Rb"], P["i"]
    part(r, P, "body")
    r.poly(soft(hull_pts(P, 10, 24), 5, 64), "$glass", smooth=True)
    r.circle(0, g["cy"], Rb - i, "$liquid", stroke="none")
    for x, y, w, h in ticks(P):
        r.rect(x, y, w, h, "$tick", r=h / 2, stroke="none")
    part(r, P, "column")
    x, y, w, h = column_rect(P, True)
    r.rect(x, y, w, h, "$liquid", r=w / 2, stroke="none")
    part(r, P, "glass")
    r.poly(crescent(0, g["cy"], Rb - i - 1.5, Rb - i - 1.5, -15, 115, 6.5), "$liquid.shade", smooth=True,
           stroke="none")
    part(r, P, "grip")


def draw_simple(r, P):
    g = geo(P)
    Rt, Rb, i = P["Rt"], P["Rb"], P["i"]
    part(r, P, "body")
    hull = hull_pts(P, 0, 10, flat_top=True)
    r.poly(fillet(hull, [2.2, 2.2] + [1.2] * (len(hull) - 2), 2), "$glass")
    strip = [(Rt - 6.0, -P["H"] + 4), (Rt - 1.4, -P["H"] + 4), (Rt - 1.4, g["yj"] + 1), (Rt - 6.0, g["yj"] + 1)]
    r.poly(strip, "$glass.shade", stroke="none")
    bulb = facet_circle(0, g["cy"], Rb - i, 10, math.pi / 10)
    r.poly(bulb, "$liquid", stroke="none")
    for x, y, w, h in ticks(P):
        r.rect(x, y, w, h, "$tick", stroke="none")
    part(r, P, "column")
    x, y, w, h = column_rect(P, False)
    r.rect(x, y, w, h, "$liquid", stroke="none")
    part(r, P, "glass")
    _, dk = shade_split(bulb, (-Rb, g["cy"] + Rb * 0.55), (Rb, g["cy"] - Rb * 0.25), least=3)
    if dk:
        r.poly(dk, "$liquid.shade", stroke="none")
    part(r, P, "grip")


def draw_professional(r, P):
    g = geo(P)
    Rt, Rb, i, H = P["Rt"], P["Rb"], P["i"], P["H"]
    part(r, P, "body")
    r.poly(fillet(hull_pts(P, 12, 28), 2, 3), "$glass")
    r.circle(0, g["cy"], Rb - i, "$liquid", stroke="none")
    for x, y, w, h in ticks(P):
        r.rect(x, y, w, h, "$tick", stroke="none")
    part(r, P, "column")
    x, y, w, h = column_rect(P, True)
    r.rect(x, y, w, h, "$liquid", r=w / 2, stroke="none")
    part(r, P, "glass")
    r.poly(crescent(0, g["cy"], Rb - i - 0.6, Rb - i - 0.6, -20, 120, 4.2), "$liquid.shade", stroke="none")
    gx = -Rt + 2.2
    r.rect(gx, -H + Rt + 4, 2.6, (g["yj"] - 8) - (-H + Rt + 4), "#ffffff", r=1.3, stroke="none")
    r.poly(crescent(0, g["cy"], Rb - i - 3, Rb - i - 3, 200, 250, 2.6), "#ffffff", stroke="none")
    part(r, P, "grip")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky soft glass tube on a fat round bulb with a few chunky ticks",
        "simple": "a cut-card straight tube on a faceted bulb with block ticks and a straight-chord shade",
        "professional": "a slim real-ratio glass tube with fine ticks, a hard bulb shade and white gloss streaks"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Thermometer", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = HEIGHT_CM / (y1 - y0)
    meta = dict(META)
    meta["size_cm"] = {"h": HEIGHT_CM, "w": round((x1 - x0) * k, 1), "d": round((x1 - x0) * k, 1)}
    r.asset(style=style, **meta)
    r.view("side", {})
    sc = state_scales(P)
    for name in ("mild", "hot", "cold"):
        r.state(name, {"column": {"scale_y": sc[name]}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} upright weather thermometer: {LOOK[style]}; clear near-white "
                             "glass with a faint light-blue tint, a round bulb of red liquid and a red column up "
                             "the tube beside dark grey scale ticks. States mild (rest, column half way) / hot "
                             "(column near the top) / cold (column low): the column rises and falls smoothly "
                             "between them. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "thermometer"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"thermometer-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
