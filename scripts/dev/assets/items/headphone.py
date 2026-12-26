#!/usr/bin/env python3
""""headphone" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole headset: headband arch, sliders, ear cups and cushions; one rigid piece),
  piece_1-4 (sound arcs: empty main drawings, drawing "waves" for the ``playing`` state; ``ripple`` bobs them in
  turn: 1 / 2 right of the right cup, 3 / 4 left of the left cup) and wear (drawing-less, the band's inner top: the
  point that rests on a wearer's head top), the same in every style;
- ``PROPS``: per style the cup size and spacing, slider, band thickness and arch height, cushion and arc sizes;
- ``draw_<style>(r, J, P)``: that style's own construction, front (drawn) and side (one cup face-on, the band
  edge-on) drawings;
- ``build(style)``: skeleton + drawing + metadata + views (front, side) + states (quiet, playing).

    python scripts/dev/assets/items/headphone.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/headphone.py --style simple --save

Drawn front (the face headphones are known by): a headband arch over two ear cups standing on y 0, charcoal
cushions on the cups' inner sides and under the band top, silver sliders where the band meets the cups. Rounded =
fat soft arch, egg cups with one soft lower-right shade, no gloss; simple = a faceted arch (straight segments,
mitred), octagon cup blocks cut by a straight-chord shade; professional = a slim real-ratio band, oval cups with a
hard lower-right shade and a white gloss streak.

Worn (attach): the anchor is the middle between the cups' bottoms (x 0, y 0), so
``attach {"to": <person>, "part": "head", "point": "centre", "at": [0, about a third of the head height down]}``
sets the cups over the ears and the band over the head top (front view on a front-facing person, side view on a
side-facing one); scale it so the arch's inner width matches the head width. ``wear`` marks the band's inner top.

Rig coords: y down, the cups' bottoms on y 0, x 0 between the cups; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, even, fillet, shade_split, thick  # noqa: E402

META = dict(id="headphone", name="headphone", emoji="1F3A7", group="objects", subgroup="music",
            tags=["headphone", "headphones", "headset", "earphones", "music", "listening", "audio", "sound",
                  "wearable", "headwear", "accessory"],
            kind="object", template="object_rigid", drawn="front", main="shell", tier=1)

SKELETON = {"body": (None, 0, "body"), "piece_1": ("body", 2, None), "piece_2": ("body", 2, None),
            "piece_3": ("body", 2, None), "piece_4": ("body", 2, None), "wear": ("body", 3, None)}

PROPS = {
    "rounded": {"cx": 70, "cw": 24, "ch": 74, "sl": 14, "sw": 12, "bt": 18, "ry": 78, "pw": 14, "pt": 12,
                "a1": 26, "a2": 54, "at": 9, "sr": (38, 38), "sb": 26},
    "simple": {"cx": 70, "cw": 23, "ch": 72, "sl": 14, "sw": 11, "bt": 16, "ry": 80, "pw": 13, "pt": 10,
               "a1": 22, "a2": 44, "at": 8, "sr": (36, 37), "sb": 24},
    "professional": {"cx": 66, "cw": 20, "ch": 66, "sl": 18, "sw": 8, "bt": 10, "ry": 84, "pw": 12, "pt": 10,
                     "a1": 18, "a2": 34, "at": 5, "sr": (33, 34), "sb": 18},
}


def height(P):
    return P["ch"] + P["sl"] + P["ry"] + P["bt"] / 2


def slider_top(P):
    return -P["ch"] - P["sl"]


def joints(P):
    ys = slider_top(P)
    cy = -P["ch"] / 2
    out = {"body": (0.0, cy), "wear": (0.0, ys - P["ry"] + P["bt"] / 2 + P["pt"])}
    for k, (sgn, rad) in enumerate(((1, P["a1"]), (1, P["a2"]), (-1, P["a1"]), (-1, P["a2"])), 1):
        out[f"piece_{k}"] = (sgn * (P["cx"] + P["cw"] + rad), cy)
    return out


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arch(P, rx, ry, a0=0.0, a1=1.0, n=24):
    """Points along the band's centre arch (an upper half ellipse over the slider tops), from share a0 to a1."""
    ys = slider_top(P)
    pts = []
    for i in range(n + 1):
        th = math.pi + math.pi * (a0 + (a1 - a0) * i / n)
        pts.append((rx * math.cos(th), ys + ry * math.sin(th)))
    return pts


def arc_pts(cx, cy, rad, sgn, span=38, n=8):
    """A sound arc right (sgn 1) or left (sgn -1) of the point (cx, cy)."""
    pts = []
    for i in range(n + 1):
        th = math.radians(-span + 2 * span * i / n)
        pts.append((cx + sgn * rad * math.cos(th), cy + rad * math.sin(th)))
    return pts


def waves(r, J, P, side_edge, shape):
    """The four sound arcs, each its own part, drawn only in drawing "waves" (front) / "waves@side"."""
    cy = -P["ch"] / 2
    edge = P["cx"] + P["cw"]
    for k, (sgn, rad) in enumerate(((1, P["a1"]), (1, P["a2"]), (-1, P["a1"]), (-1, P["a2"])), 1):
        part(r, J, f"piece_{k}")
        r.draw("waves")
        shape(arc_pts(sgn * edge, cy, rad, sgn))
        r.draw("waves@side")
        shape(arc_pts(sgn * side_edge, -P["sr"][1], rad, sgn))
        r.draw()


def side_joints(P):
    """piece_k pivots in the side view (the arcs round the one cup)."""
    edge = P["sr"][0]
    return {f"piece_{k}": {"joint_x": sgn * (edge + rad), "joint_y": -P["sr"][1]}
            for k, (sgn, rad) in enumerate(((1, P["a1"]), (1, P["a2"]), (-1, P["a1"]), (-1, P["a2"])), 1)}


def draw_rounded(r, J, P):
    cx, cw, ch, bt = P["cx"], P["cw"], P["ch"], P["bt"]
    ys, cy = slider_top(P), -ch / 2
    part(r, J, "body")
    r.poly(even(thick(arch(P, cx, P["ry"] - bt / 2 - P["pt"] / 2 + 3, 0.28, 0.72), P["pt"]), 3), "$pad", smooth=True)
    r.poly(even(thick(arch(P, cx, P["ry"]), bt), 3), "$shell", smooth=True)
    for sgn in (-1, 1):
        x = sgn * cx
        r.capsule((x, ys + 4), (x, -ch + 6), P["sw"] / 2, fill="$metal")
        r.ellipse(x - sgn * (cw - 2), cy, P["pw"], ch / 2 - 6, "$pad")
        r.ellipse(x, cy, cw, ch / 2, "$shell")
        r.poly(crescent(x, cy, cw - 6, ch / 2 - 6, -35, 95, 13), "$shell.shade", smooth=True, stroke="none")
    sx, sy = P["sr"]
    H = height(P)
    r.draw("side")
    r.capsule((0, ys + 4), (0, -H + P["sb"] / 2), P["sb"] / 2, fill="$shell")
    r.capsule((0, ys + 6), (0, -2 * sy + 8), P["sw"] / 2 + 1, fill="$metal")
    r.ellipse(-14, -sy, sx - 6, sy - 3, "$pad")
    r.ellipse(0, -sy, sx, sy, "$shell")
    r.poly(crescent(0, -sy, sx - 7, sy - 7, -35, 95, 15), "$shell.shade", smooth=True, stroke="none")
    r.draw()
    waves(r, J, P, sx, lambda pts: r.poly(even(thick(pts, P["at"]), 2.5), "$shell", smooth=True))
    part(r, J, "wear")


def octagon(cx, cy, a, b, k=0.32):
    return [(cx - a * (1 - k), cy - b), (cx + a * (1 - k), cy - b), (cx + a, cy - b * (1 - k)),
            (cx + a, cy + b * (1 - k)), (cx + a * (1 - k), cy + b), (cx - a * (1 - k), cy + b),
            (cx - a, cy + b * (1 - k)), (cx - a, cy - b * (1 - k))]


def draw_simple(r, J, P):
    cx, cw, ch, bt = P["cx"], P["cw"], P["ch"], P["bt"]
    ys, cy = slider_top(P), -ch / 2
    part(r, J, "body")
    r.poly(thick(arch(P, cx, P["ry"] - bt / 2 - P["pt"] / 2 + 3, 0.3, 0.7, n=4), P["pt"], join="mitre", cap="butt"),
           "$pad")
    band = arch(P, cx, P["ry"], n=8)
    band = [(band[0][0], band[0][1] + 6)] + band + [(band[-1][0], band[-1][1] + 6)]
    r.poly(thick(band, bt, join="mitre", cap="butt"), "$shell")
    for sgn in (-1, 1):
        x = sgn * cx
        r.rect(x - P["sw"] / 2, ys + 2, P["sw"], P["sl"] + 6, "$metal", r=1.5)
        px = x - sgn * (cw - 2)
        r.poly(fillet(octagon(px, cy, P["pw"], ch / 2 - 6, 0.25), 2), "$pad")
        cup = octagon(x, cy, cw, ch / 2)
        r.poly(fillet(cup, 2), "$shell")
        _, dark = shade_split(cup, (x - cw * 0.2, cy + ch * 0.6), (x + cw * 1.2, cy - ch * 0.15), least=6)
        if dark:
            r.poly(dark, "$shell.shade", stroke="none")
    sx, sy = P["sr"]
    H = height(P)
    r.draw("side")
    sb = P["sb"]
    r.poly(fillet([(-sb / 2, ys + 6), (-sb / 2 + 1, -H + 4), (-sb / 2 + 5, -H), (sb / 2 - 5, -H), (sb / 2 - 1, -H + 4),
                   (sb / 2, ys + 6)], 2), "$shell")
    r.rect(-P["sw"] / 2, ys + 2, P["sw"], P["sl"] + 10, "$metal", r=1.5)
    r.poly(fillet(octagon(-8, -sy, sx - 4, sy - 2), 2), "$pad")
    cup = octagon(0, -sy, sx, sy, 0.3)
    r.poly(fillet(cup, 2), "$shell")
    _, dark = shade_split(cup, (-sx * 0.2, 0.2 * sy), (sx * 1.2, -sy * 1.3), least=6)
    if dark:
        r.poly(dark, "$shell.shade", stroke="none")
    r.draw()
    waves(r, J, P, sx, lambda pts: r.poly(thick(pts[::2], P["at"], join="mitre", cap="butt"), "$shell"))
    part(r, J, "wear")


def draw_professional(r, J, P):
    cx, cw, ch, bt = P["cx"], P["cw"], P["ch"], P["bt"]
    ys, cy = slider_top(P), -ch / 2
    part(r, J, "body")
    r.poly(thick(arch(P, cx, P["ry"] - bt / 2 - P["pt"] / 2 + 2, 0.25, 0.75, n=30), P["pt"]), "$pad")
    r.poly(thick(arch(P, cx, P["ry"], n=36), bt), "$shell")
    for sgn in (-1, 1):
        x = sgn * cx
        r.rect(x - P["sw"] / 2, ys - 2, P["sw"], P["sl"] + 8, "$metal", r=2)
        r.rrect(x - sgn * (cw - 1) - P["pw"], cy - ch / 2 + 6, 2 * P["pw"], ch - 12, P["pw"] * 0.9, "$pad")
        r.ellipse(x, cy, cw, ch / 2, "$shell")
        r.poly(crescent(x, cy, cw - 2, ch / 2 - 2, -20, 90, 7), "$shell.shade", stroke="none")
        r.poly(crescent(x, cy, cw - 6, ch / 2 - 7, 195, 245, 4), "#ffffff", smooth=True, stroke="none")
    r.poly(thick(arch(P, cx, P["ry"] - 1, 0.3, 0.42, n=8), 2.6), "$shell.light", stroke="none")
    sx, sy = P["sr"]
    H = height(P)
    r.draw("side")
    sb = P["sb"]
    r.rrect(-sb / 2, -H, sb, H + ys + 8, sb * 0.45, "$shell")
    r.rect(-P["sw"] / 2, ys - 2, P["sw"], P["sl"] + 12, "$metal", r=2)
    r.ellipse(-10, -sy, sx - 4, sy - 2, "$pad")
    r.ellipse(0, -sy, sx, sy, "$shell")
    r.ring(0, -sy, sx * 0.62, sx * 0.5, "$shell.shade", stroke="none")
    r.poly(crescent(0, -sy, sx - 3, sy - 3, -20, 90, 9), "$shell.shade", stroke="none")
    r.poly(crescent(0, -sy, sx - 8, sy - 8, 195, 245, 5), "#ffffff", smooth=True, stroke="none")
    r.draw()
    waves(r, J, P, sx, lambda pts: r.poly(thick(pts, P["at"]), "$shell"))
    part(r, J, "wear")


COLOURS = {
    "rounded": {"shell": "#e8443a", "pad": "#5a5f68", "metal": "#b8c4d2", "line": "#5a1410"},
    "simple": {"shell": "#e8443a", "pad": "#5a5f68", "metal": "#b8c4d2", "line": "#8a2219"},
    "professional": {"shell": "#c94a3f", "pad": "#5a5f68", "metal": "#c4cad1", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat soft arch, chunky egg cups over charcoal cushions, a soft lower-right shade",
        "simple": "a faceted arch of straight segments, octagon cup blocks cut by a straight-chord shade",
        "professional": "a slim band with a padded top, oval cups on silver sliders, a hard shade and a white gloss "
                        "streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Headphone", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    w = 2 * (P["cx"] + P["cw"])
    size = {"h": 20, "w": round(20 * w / height(P), 1), "d": round(20 * 2 * P["sr"][0] / height(P), 1)}
    r.asset(style=style, size_cm=size, **META)
    r.view("front", {})
    r.view("side", {"body": {"swap": "side"}, **side_joints(P)})
    pieces = [f"piece_{k}" for k in (1, 2, 3, 4)]
    r.state("quiet", {p: {"swap": "plain"} for p in pieces})
    r.state("playing", {p: {"swap": "waves"} for p in pieces})
    r.state("quiet@side", {p: {"swap": "plain"} for p in pieces})
    r.state("playing@side", {p: {"swap": "waves@side"} for p in pieces})
    r.wear("head", "top", fit={"simple": 1.25}.get(style, 1.15))
    r.data["description"] = (
        f"{style.capitalize()} over-ear headphones seen from the front: {LOOK[style]}; side view = one cup face-on "
        "with the band edge-on. One rigid piece; states quiet / playing (sound arcs piece_1-4 beside the cups; "
        "the default ripple bobs them in turn while playing). " + r.wear_text() + " It also lies on a table on its own.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "headphone"),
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
        sheet.save(os.path.join(a.out, f"headphone-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
