#!/usr/bin/env python3
"""Post office in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: two wings, a gabled centre block with the envelope sign), door_l / door_r (the
  double door's leaves, hinged at the jambs: states closed / open), awning (over the doors), postbox (the
  pillar box that stands at the right corner), the same in every style;
- ``PROPS``: proportions per style (wing ends and height, centre block, gable, sign, doorway, windows, pillar box);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states + the lights-on variant.

    python scripts/dev/assets/items/post_office.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/post_office.py --style simple --save

Styles differ by shape language: rounded = one soft toy hull with the faces laid on, scalloped awning, a pill
post box; simple = cut-card blocks, square windows, a faceted seal, one straight-chord shade;
professional = real ratios, corner stones, sashes with sills, panelled doors, shaded returns, gloss on the glass.

Rig coords: y down, ground at y 0, x 0 under the doorway; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]
sys.path.append(HERE)  # last: calendar.py here must not hide the standard library's

from outis_anim import Rig, bounds, chord_split, thick  # noqa: E402

META = dict(id="post_office", name="post office", emoji="1F3E4", group="travel_places", subgroup="place-building",
            tags=["post office", "post", "mail", "letter", "parcel", "building", "city", "place"], kind="place",
            template="object_rigid", drawn="side", main="walls", tier=2,
            aliases=["european post office", "mail office", "postal office"])
REAL_H = 850

SKELETON = {"body": (None, 0), "door_l": ("body", 1), "door_r": ("body", 1), "awning": ("body", 2),
            "postbox": ("body", 3)}

# x0 / x1 = wing ends, wh = wing height, cw / ch = centre block half width / height, peak = gable top, sign =
# (centre y, half width, half height), door = (half width, height), wins = window centres, win = (half width, top,
# bottom), box = (centre x, half width, height)
PROPS = {
    "rounded": {"x0": -100, "x1": 92, "wh": 76, "cw": 46, "ch": 112, "peak": 152, "sign": (-97, 31, 21),
                "door": (17, 44), "wins": (-73, 67), "win": (14, -54, -24), "box": (107, 15, 48)},
    "simple": {"x0": -102, "x1": 92, "wh": 76, "cw": 46, "ch": 112, "peak": 150, "sign": (-97, 32, 21),
               "door": (17, 44), "wins": (-75, 68), "win": (15, -54, -24), "box": (106, 13, 45)},
    "professional": {"x0": -108, "x1": 100, "wh": 76, "cw": 44, "ch": 112, "peak": 144, "sign": (-95, 28, 18.5),
                     "door": (14, 40), "wins": (-89, -63, 58.5, 83), "win": (8.5, -58, -26), "box": (111, 8.5, 35)},
}


def joints(P):
    hw, dh = P["door"]
    return {"body": (0, 0), "door_l": (-hw, -dh / 2), "door_r": (hw, -dh / 2), "awning": (0, -dh - 12),
            "postbox": (P["box"][0], 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"std": pid} if pid == "body" else {}
    return r.part(pid, list(J[pid]), parent=parent, z=z, **std)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def ngon(cx, cy, rad, n=8):
    return [(cx + rad * math.cos(2 * math.pi * (i + 0.5) / n), cy + rad * math.sin(2 * math.pi * (i + 0.5) / n))
            for i in range(n)]


def rpoly(r, pts, fill, rad=4.0, **kw):
    import _rounded
    return _rounded.rpoly(r, [list(p) for p in pts], fill, rad=rad, **kw)


def hull(P):
    x0, x1, wh, cw, ch, pk = P["x0"], P["x1"], P["wh"], P["cw"], P["ch"], P["peak"]
    return [(x0, 0), (x0, -wh), (-cw, -wh), (-cw, -ch), (0, -pk), (cw, -ch), (cw, -wh), (x1, -wh), (x1, 0)]


def gable(P, over, t):
    """The gable's roof edge: a chevron t thick with an overhang."""
    cw, ch, pk = P["cw"], P["ch"], P["peak"]
    k = (pk - ch) / cw
    y = -ch + over * k
    return [(-cw - over, y), (0, -pk), (cw + over, y), (cw + over, y + t), (0, -pk + t * 1.15), (-cw - over, y + t)]


def flap(hw, hh, cy, w, join):
    """The envelope's flap line: a V from the top corners to just under the middle."""
    return thick([(-hw, cy - hh), (0, cy + hh * 0.18), (hw, cy - hh)], w, join=join, cap="butt")


def draw_rounded(r, J, P):
    x0, x1, wh, cw = P["x0"], P["x1"], P["wh"], P["cw"]
    part(r, J, "body")
    rpoly(r, hull(P), "$walls", rad=9)
    rpoly(r, rect(x0 - 6, -wh - 7, -cw + 4, -wh + 7), "$roof", rad=6)
    rpoly(r, rect(cw - 4, -wh - 7, x1 + 6, -wh + 7), "$roof", rad=6)
    rpoly(r, gable(P, 8, 15), "$roof", rad=6)
    cy, hw, hh = P["sign"]
    r.rrect(-hw, cy - hh, 2 * hw, 2 * hh, 7, "$paper", stroke="none")
    r.poly(flap(hw - 3, hh - 3, cy, 5, "round"), "$roof", stroke="none")
    r.circle(0, cy + 2, 6.5, "$post", stroke="none")
    w, y0, y1 = P["win"]
    for x in P["wins"]:
        r.rrect(x - w, y0, 2 * w, y1 - y0, 8, "$frame", stroke="none")
        for s in (-1, 1):
            r.rrect(x + s * 6 - 4.5, y0 + 4.5, 9, y1 - y0 - 9, 4, "$glass", stroke="none")
    dw, dh = P["door"]
    r.path(f"M {-dw} 0 L {-dw} {-dh} L {dw} {-dh} L {dw} 0 Z", "$inside", stroke="none")
    for side, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        a, b = sorted((side * dw, side * 1.2))
        r.rrect(a, -dh, b - a, dh, 2, "$wood", stroke="none")
        r.rrect(a + 4, -dh + 14, b - a - 8, 12, 3, "$glass", stroke="none")
    part(r, J, "awning")
    n, aw, top, low = 5, dw + 11, -dh - 13, -dh + 3
    for i in range(n):
        x, sw = -aw + i * 2 * aw / n, 2 * aw / n
        r.path(f"M {x} {top} L {x + sw} {top} L {x + sw} {low} A {sw / 2} {sw / 2} 0 0 1 {x} {low} Z",
               "$paper" if i % 2 else "$roof", stroke="none")
    draw_box_round(r, J, P)


def draw_box_round(r, J, P):
    cx, hw, h = P["box"]
    part(r, J, "postbox")
    r.rrect(cx - hw + 1, -h + 7, 2 * hw - 2, h - 7, 6, "$post")
    r.rrect(cx - hw - 3, -h, 2 * hw + 6, 13, 6.5, "$post")
    r.rrect(cx - 9, -h + 17, 18, 5.5, 2.7, "$inside", stroke="none")
    r.rrect(cx - 7, -h + 27, 14, 10, 3, "$paper", stroke="none")


def draw_simple(r, J, P):
    x0, x1, wh, cw, ch = P["x0"], P["x1"], P["wh"], P["cw"], P["ch"]
    a, b = (-6, 6), (x1 + 6, -ch * 0.86)

    def shaded(pts, fill, least=6):
        """One face cut by the shared light line: the lit and the dark piece."""
        cut = [pc for pc in chord_split(pts, a, b, least) if pc]
        for pc in cut or [pts]:
            mx, my = sum(p[0] for p in pc) / len(pc), sum(p[1] for p in pc) / len(pc)
            low = (b[0] - a[0]) * (my - a[1]) - (b[1] - a[1]) * (mx - a[0]) > 0
            r.poly(pc, f"{fill}.shade" if low else fill, stroke="none")

    part(r, J, "body")
    r.poly(hull(P), "$walls")
    for blk in (rect(-cw, -ch, cw, 0), rect(cw, -wh, x1, 0)):
        dark = [pc for pc in chord_split(blk, a, b, 6) if pc]
        for pc in dark:
            mx, my = sum(p[0] for p in pc) / len(pc), sum(p[1] for p in pc) / len(pc)
            if (b[0] - a[0]) * (my - a[1]) - (b[1] - a[1]) * (mx - a[0]) > 0:
                r.poly(pc, "$walls.shade", stroke="none")
    r.rrect(x0 - 5, -wh - 6, -cw - x0 + 5, 12, 1.5, "$roof")
    r.rrect(cw, -wh - 6, x1 + 5 - cw, 12, 1.5, "$roof")
    g = gable(P, 8, 13)
    rpoly(r, g, "$roof", rad=1.5)
    r.poly([g[1], g[2], g[3], g[4]], "$roof.shade", stroke="none")
    cy, hw, hh = P["sign"]
    r.rrect(-hw, cy - hh, 2 * hw, 2 * hh, 2, "$paper", stroke="none")
    r.poly(flap(hw - 1, hh - 2, cy, 5, "mitre"), "$roof", stroke="none")
    r.poly(ngon(0, cy + 2, 7), "$post", stroke="none")
    w, y0, y1 = P["win"]
    for x in P["wins"]:
        r.poly(rect(x - w, y0, x + w, y1), "$frame", stroke="none")
        for s in (-1, 1):
            shaded(rect(x + s * 6.75 - 4.75, y0 + 4, x + s * 6.75 + 4.75, y1 - 4), "$glass", least=5)
    dw, dh = P["door"]
    r.poly(rect(-dw, -dh, dw, 0), "$inside", stroke="none")
    for side, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        p, q = sorted((side * dw, side * 1))
        r.poly(rect(p, -dh, q, 0), "$wood" if side < 0 else "$wood.shade", stroke="none")
        r.poly(rect(p + 4, -dh + 14, q - 4, -dh + 26), "$glass", stroke="none")
    part(r, J, "awning")
    n, aw, top, low = 5, dw + 9, -dh - 11, -dh + 5
    for i in range(n):
        u0, u1 = -1 + 2 * i / n, -1 + 2 * (i + 1) / n
        r.poly([(u0 * aw, top), (u1 * aw, top), (u1 * (aw + 5), low), (u0 * (aw + 5), low)],
               "$paper" if i % 2 else "$roof", stroke="none")
    cx, bw, h = P["box"]
    part(r, J, "postbox")
    r.poly(rect(cx - bw, -h + 6, cx + bw, 0), "$post")
    r.poly([(cx - bw - 3, -h + 11), (cx - bw - 3, -h + 4), (cx - bw + 3, -h), (cx + bw - 3, -h),
            (cx + bw + 3, -h + 4), (cx + bw + 3, -h + 11)], "$post")
    r.poly([(cx - bw * 0.1, 0), (cx + bw, -h * 0.5), (cx + bw, 0)], "$post.shade", stroke="none")
    r.poly(rect(cx - 8, -h + 14.5, cx + 8, -h + 20.5), "$inside", stroke="none")
    r.poly(rect(cx - 6, -h + 25, cx + 6, -h + 34), "$paper", stroke="none")


def draw_professional(r, J, P):
    x0, x1, wh, cw, ch, pk = P["x0"], P["x1"], P["wh"], P["cw"], P["ch"], P["peak"]
    part(r, J, "body")
    r.poly(rect(x0, -wh, x1, 0), "$walls")
    r.poly(rect(x1 - 7, -wh, x1, -7), "$walls.shade", stroke="none")
    for p, q in ((x0, -cw), (cw, x1)):
        r.poly(rect(p, -wh, q, -wh + 7), "$walls.shade", stroke="none")
    r.poly(rect(cw, -wh, cw + 6, -7), "$walls.shade", stroke="none")
    for p, q in ((x0 - 4, -cw), (cw, x1 + 4)):
        r.poly(rect(p, -wh - 6, q, -wh + 2), "$roof")
        r.poly(rect(p, -wh - 1.5, q, -wh + 2), "$roof.shade", stroke="none")
    r.poly([(-cw, 0), (-cw, -ch), (0, -pk), (cw, -ch), (cw, 0)], "$walls")
    for s in (-1, 1):  # corner stones: one toothed strip, long and short stones in turn
        teeth = [(s * (cw - (9.5 if i % 2 else 5)), y) for i in range(8) for y in (-7 - i * 12.5, -19.5 - i * 12.5)]
        r.poly([(s * cw, -7)] + teeth + [(s * cw, teeth[-1][1])], "$frame" if s < 0 else "$frame.shade",
               stroke="none")
    r.poly(gable(P, 6, 7.5), "$roof")
    g = gable(P, 6, 7.5)
    r.poly([(0, -pk + 5), (cw + 6, g[2][1] + 4.5), g[3], g[4]], "$roof.shade", stroke="none")
    r.poly(rect(x0 - 2, -7, x1 + 2, 0), "$stone")
    cy, hw, hh = P["sign"]
    r.rrect(-hw - 4, cy - hh - 4, 2 * hw + 8, 2 * hh + 8, 2, "$roof")
    r.rrect(-hw, cy - hh, 2 * hw, 2 * hh, 1.5, "$paper")
    for s in (-1, 1):
        r.poly(thick([(s * (hw - 1), cy + hh - 1), (s * 6, cy + 1)], 2.9, cap="butt"), "$paper.shade", stroke="none")
    r.poly([(-hw + 1, cy - hh + 1), (hw - 1, cy - hh + 1), (0, cy + 5)], "$roof", stroke="none")
    r.poly([(-hw + 6.5, cy - hh + 1), (hw - 6.5, cy - hh + 1), (0, cy + 0.6)], "$paper", stroke="none")
    r.circle(0, cy + 2, 4.6, "$post")
    w, y0, y1 = P["win"]
    for x in P["wins"]:
        r.poly(rect(x - w, y0, x + w, y1), "$frame")
        r.poly(rect(x - w + 2, y0 + 2, x + w - 2, y1 - 2), "$glass")
        r.poly(rect(x - 1.5, y0 + 2, x + 1.5, y1 - 2), "$frame", stroke="none")
        r.poly(rect(x - w + 2, y0 + 12, x + w - 2, y0 + 15), "$frame", stroke="none")
        r.poly([(x - w + 3, y1 - 6), (x - 2.4, y1 - 14), (x - 2.4, y1 - 10), (x - w + 3, y1 - 2.8)], "#ffffff",
               stroke="none")
        r.poly(rect(x - w - 2, y1, x + w + 2, y1 + 3.5), "$frame")
    dw, dh = P["door"]
    r.poly(rect(-dw - 4, -dh - 4, dw + 4, 0), "$frame")
    r.poly(rect(-dw, -dh, dw, 0), "$inside", stroke="none")
    r.poly(rect(-dw - 8, -3.5, dw + 8, 0), "$stone")
    for side, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        p, q = sorted((side * dw, side * 0.3))
        r.poly(rect(p, -dh, q, -3.5), "$wood")
        r.poly(rect(p + 3, -dh + 12, q - 3, -dh + 23), "$glass")
        r.poly(rect(p + 3, -11.5, q - 3, -6.5), "$wood.shade", stroke="none")
    part(r, J, "awning")
    n, aw, top, low = 7, dw + 6, -dh - 13, -dh + 2
    r.poly([(-aw, top), (aw, top), (aw + 5, low), (-aw - 5, low)], "$roof")
    for i in range(1, n, 2):
        u0, u1 = -1 + 2 * i / n, -1 + 2 * (i + 1) / n
        r.poly([(u0 * aw, top), (u1 * aw, top), (u1 * (aw + 5), low), (u0 * (aw + 5), low)], "$paper",
               stroke="none")
    cx, bw, h = P["box"]
    part(r, J, "postbox")
    r.poly(rect(cx - bw, -h + 5, cx + bw, -3), "$post")
    r.poly(rect(cx + bw * 0.45, -h + 6, cx + bw - 0.5, -3), "$post.shade", stroke="none")
    r.poly(rect(cx - bw - 1, -4.5, cx + bw + 1, 0), "$inside")
    r.path(f"M {cx - bw - 2} {-h + 7} L {cx - bw - 2} {-h + 4.5} Q {cx - bw} {-h} {cx} {-h} "
           f"Q {cx + bw} {-h} {cx + bw + 2} {-h + 4.5} L {cx + bw + 2} {-h + 7} Z", "$post")
    r.poly(rect(cx - 5, -h + 10, cx + 4, -h + 13), "$inside", stroke="none")
    r.poly(rect(cx - 4, -h + 16, cx + 3, -h + 22), "$paper", stroke="none")


COLOURS = {
    "rounded": {"walls": "#ffd23f", "roof": "#3d8bff", "paper": "#ffffff", "post": "#e8443a", "frame": "#fff3dc",
                "glass": "#bfe3ff", "wood": "#b06a34", "inside": "#4a3a30", "line": "#5a3a10"},
    "simple": {"walls": "#ffd23f", "roof": "#3d8bff", "paper": "#ffffff", "post": "#e8443a", "frame": "#fff3dc",
               "glass": "#a9d4ff", "wood": "#b8733c", "inside": "#4a3a30", "line": "#8a6510"},
    "professional": {"walls": "#e2b843", "roof": "#3a7cc4", "paper": "#f7f7f4", "post": "#c94a3f",
                     "frame": "#f8efdc", "glass": "#a9cbe6", "wood": "#975f3c", "stone": "#9b9ea3",
                     "inside": "#5d4037", "line": "#5a4a1b"},
}
# dusk: the walls dim so the lit glass stands out
LIGHTS = {"rounded": {"glass": "#fff3a6", "walls": "#d6962a", "paper": "#e6dfd2", "roof": "#2f6bc6"},
          "simple": {"glass": "#fff3a6", "walls": "#d6962a", "paper": "#e6dfd2", "roof": "#2f6bc6"},
          "professional": {"glass": "#fff0a8", "walls": "#a97f2c", "paper": "#ddd6c8", "roof": "#2c5f98"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft toy hull, a scalloped awning and a pill post box",
        "simple": "crisp cut-card blocks, square windows and one straight shade cut",
        "professional": "real ratios, corner stones, sash windows with sills, panelled doors and gloss on the glass"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Post office", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1)})
    r.view("side", {})
    r.state("closed", {"door_l": {"scale_x": 1}, "door_r": {"scale_x": 1}})
    r.state("open", {"door_l": {"scale_x": 0.18}, "door_r": {"scale_x": 0.18}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} post office, front facade ({LOOK[style]}): golden yellow walls, "
                             "blue roof edges, a big white envelope with a red seal on the gable, a striped awning "
                             "over brown double doors (states closed / open), a red pillar post box at the right "
                             "corner; large scenery (backdrop or street piece); variant lights on (dusk, warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3",
                                                  "post_office"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"post_office-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
