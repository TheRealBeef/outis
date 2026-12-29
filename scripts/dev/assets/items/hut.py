#!/usr/bin/env python3
"""Hut in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: clay wall + thatched roof) + door (hinged at its left edge: states closed / open),
  the same in every style;
- ``PROPS``: proportions per style (wall, eaves, apex, door, window);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states.

    python scripts/dev/assets/items/hut.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/hut.py --style simple --save

Styles differ by shape language: rounded = a plump haystack dome with a fringe of big lobes, bun on top, arched door;
simple = a straight cone cut from card with a zigzag hem, flared tuft, one straight-chord shade; professional = a real
round hut: thatch in courses with a ragged edge, wattle posts in the clay wall, plank door in a timber frame.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, even, fillet, spline, split_pieces  # noqa: E402

META = dict(id="hut", name="hut", emoji="1F6D6", group="travel_places", subgroup="place-building",
            tags=["hut", "building", "thatched", "cabin", "village", "place"], kind="place", template="object_rigid",
            size_cm={"h": 400, "w": 450}, drawn="side", main="thatch", tier=2,
            aliases=["thatched hut", "roundhouse", "mud hut"])

SKELETON = {"body": (None, 0), "door": ("body", 1)}

# ww = wall half width, wh = wall top, eave = roof half width, hem = roof's lower edge, apex = thatch top, top = tuft top,
# door = (left x, width, height), win = (centre x, centre y, half size)
PROPS = {
    "rounded": {"ww": 62, "wh": 84, "eave": 80, "hem": 73, "apex": 145, "top": 162, "door": (-42, 38, 57),
                "win": (28, -36, 12)},
    "simple": {"ww": 64, "wh": 84, "eave": 92, "hem": 73, "apex": 141, "top": 162, "door": (-40, 32, 59),
               "win": (28, -36, 11)},
    "professional": {"ww": 66, "wh": 88, "eave": 93, "hem": 77, "apex": 148, "top": 162, "door": (-37, 30, 62),
                     "win": (29, -40, 11)},
}


def joints(P):
    return {"body": (0, 0), "door": (P["door"][0], -P["door"][2] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def soft(pts, rad, step=4):
    return even(fillet(pts, rad), step)


def arch(x, w, h):
    return f"M {x} 0 L {x} {-h + w / 2} A {w / 2} {w / 2} 0 0 1 {x + w} {-h + w / 2} L {x + w} 0 Z"


def draw_rounded(r, J, P):
    ww, ev, hem, ap = P["ww"], P["eave"], -P["hem"], -P["apex"]
    part(r, J, "body")
    r.poly(soft([[-ww + 3, 0], [ww - 3, 0], [ww, -P["wh"]], [-ww, -P["wh"]]], 11), "$clay", smooth=True)
    lobes = [(-ev + 10, 17), (-ev / 2 + 4, 19), (0, 20), (ev / 2 - 4, 19), (ev - 10, 17)]
    for x, rx in lobes[1:4]:
        r.ellipse(x, hem + 9, rx, 13, "$clay.shade", stroke="none")
    r.ellipse(0, -P["top"] + 12, 15, 13, "$thatch")
    half = spline([[0, ap], [30, ap + 9], [58, ap + 36], [ev - 1, hem - 14], [ev + 7, hem]], per=8, closed=False)
    r.poly(even([[-x, y] for x, y in reversed(half)] + half[1:], 4), "$thatch", smooth=True)
    for x, rx in lobes:
        r.ellipse(x, hem, rx, 14, "$thatch")
    # the one soft shade: down the right flank into the last lobes
    r.poly(even(spline([[34, ap + 18], [51, ap + 36], [63, ap + 49], [ev - 7, hem - 13], [ev, hem], [ev - 7, hem + 8],
                        [ev - 20, hem + 7], [57, hem - 8], [48, ap + 47]], per=6), 3),
           "$thatch.shade", stroke="none", smooth=True)
    r.rrect(-14, ap - 3, 28, 7, 3.5, "$rope", stroke="none")
    x, y, s = P["win"]
    r.circle(x, y, s, "$door", stroke="none").circle(x, y, s - 5, "$dark", stroke="none")
    dx, dw, dh = P["door"]
    r.path(arch(dx, dw, dh), "$dark", stroke="none")
    part(r, J, "door")
    r.path(arch(dx, dw, dh), "$door", stroke="none")
    r.circle(dx + dw - 9, -dh * 0.42, 3.4, "$thatch", stroke="none")


def zigzag(x0, x1, y, n, depth, y_of=None):
    """Teeth from x0 to x1: tips `depth` below y (y_of(x) lifts them along a curve)."""
    out = []
    for i in range(2 * n + 1):
        x = x0 + (x1 - x0) * i / (2 * n)
        out.append([round(x, 2), round((y_of(x) if y_of else y) + (depth if i % 2 else 0), 2)])
    return out


def draw_simple(r, J, P):
    ww, wh, ev, hem, ap, top = P["ww"], -P["wh"], P["eave"], -P["hem"], -P["apex"], -P["top"]
    part(r, J, "body")
    r.poly(fillet([[-ww, wh], [ww, wh], [ww - 5, 0], [-ww + 5, 0]], 3), "$clay")
    r.poly([[ww * 0.3, 0], [ww - 1, -46], [ww - 5, 0]], "$clay.shade", stroke="none")
    r.poly([[-ww + 1, wh], [ww - 1, wh], [ww - 2, hem + 16], [-ww + 2, hem + 16]], "$clay.shade", stroke="none")
    r.poly(fillet([[-16, top], [-5, top + 5], [5, top], [16, top + 3], [8, ap + 6], [-8, ap + 6]], 1.5), "$thatch")
    hem_line = zigzag(ev, -ev, hem, 7, 13)
    cone = [[-9, ap], [9, ap]] + hem_line
    r.poly(cone, "$thatch")
    window = [[16, ap - 5], [ev + 30, ap - 5], [ev + 30, 0], [ev * 0.36, 0]]
    for pc in split_pieces(clip(cone, window)):
        r.poly(pc, "$thatch.shade", stroke="none")
    # the upper course's hem: a zigzag shadow across the cone
    y = ap + 36
    w = 9 + (ev - 9) * (y - ap) / (hem - ap) - 5
    up = zigzag(-w, w, y - 5, 4, 9)
    lo = zigzag(-w - 2, w + 2, y + 1, 4, 9)
    r.poly(up + lo[::-1], "$thatch.shade", stroke="none")
    r.poly([[-10, ap - 3], [10, ap - 3], [11, ap + 4], [-11, ap + 4]], "$rope", stroke="none")
    x, y, s = P["win"]
    r.rrect(x - s, y - s, 2 * s, 2 * s, 1.5, "$door", stroke="none")
    r.rrect(x - s + 4.5, y - s + 4.5, 2 * s - 9, 2 * s - 9, 0, "$dark", stroke="none")
    dx, dw, dh = P["door"]
    r.rrect(dx, -dh, dw, dh, 2, "$dark", stroke="none")
    part(r, J, "door")
    r.rrect(dx, -dh, dw, dh, 2, "$door", stroke="none")
    r.poly([[dx + dw * 0.35, 0], [dx + dw, -dh * 0.55], [dx + dw, 0]], "$door.shade", stroke="none")
    r.rrect(dx + dw - 9, -dh * 0.5 - 2.5, 5, 5, 0.5, "$thatch", stroke="none")


RAG = [0, 4.5, 1, 6, 2, 5, 0.5, 5.5, 1.5, 4]   # the thatch's uneven straw ends


def ragged(half, y, sag, step=5.2):
    """A course's lower edge, left to right: a shallow arc (the round eave seen from the front) with straw ends."""
    n = int(round(2 * half / step))
    return [[round(-half + 2 * half * i / n, 2),
             round(y + sag * (1 - (2 * i / n - 1) ** 2) + (0 if i in (0, n) else RAG[i % len(RAG)]), 2)]
            for i in range(n + 1)]


def draw_professional(r, J, P):
    ww, wh, ev, hem, ap, top = P["ww"], -P["wh"], P["eave"], -P["hem"], -P["apex"], -P["top"]
    part(r, J, "body")
    r.poly([[-ww, wh], [ww, wh], [ww, 0], [-ww, 0]], "$clay")
    r.poly([[ww - 13, wh], [ww - 0.5, wh], [ww - 0.5, -5], [ww - 13, -5]], "$clay.shade", stroke="none")
    r.poly([[-ww + 0.5, wh]] + ragged(ww - 0.5, hem + 6, 3) + [[ww - 0.5, wh]], "$clay.shade", stroke="none")
    for x in (-58, 6, 47):
        r.rrect(x, wh + 4, 4.5, -wh - 4, 0, "$wood")
    r.rrect(-ww - 3, -6, 2 * ww + 6, 6, 1.5, "$stone")

    def edge(y):
        """Half width of the roof at y: a cone with a slight inward sweep."""
        t = (y - ap) / (hem - ap)
        return 7 + (ev - 7) * (0.86 * t + 0.14 * t * t)
    # tuft
    r.poly([[-6, ap + 4], [-10, top + 5], [-5.5, top + 7], [-3, top], [1, top + 5], [5, top + 1], [6.5, top + 6],
            [10.5, top + 4], [6, ap + 4]], "$thatch")
    ys = [ap + (hem - ap) * i / 8 for i in range(9)]
    left = [[-edge(y), y] for y in ys]
    r.poly(left + ragged(ev, hem, 3)[1:-1] + [[-x, y] for x, y in reversed(left)], "$thatch")
    roof = left + ragged(ev, hem, 3)[1:-1] + [[-x, y] for x, y in reversed(left)]
    # shaded right flank, lit left flank
    for pc in split_pieces(clip(roof, [[5, ap - 1], [ev + 5, ap - 1], [ev + 5, 0], [ev * 0.62, 0]])):
        r.poly(pc, "$thatch.shade", stroke="none")
    # courses: the ragged shadow under each layer
    for y in (ap + 24, ap + 48):
        h = edge(y) - 1.5
        a = ragged(h, y, 4)
        b = [[x, yy + 3.2] for x, yy in a]
        r.poly(a + b[::-1], "$straw", stroke="none")
    # lit straw streaks at the top left
    for y0, y1, k in ((ap + 7, ap + 21, 0.62), (ap + 33, ap + 45, 0.7), (ap + 33, ap + 43, 0.44),
                      (ap + 57, ap + 69, 0.76), (ap + 57, ap + 67, 0.52)):
        x0, x1 = -edge(y0) * k, -edge(y1) * k
        r.poly([[x0 - 0.6, y0], [x0 + 0.8, y0], [x1 + 2, y1], [x1 - 1.6, y1]], "$thatch.light", stroke="none")
    r.rrect(-8, ap - 2, 16, 5, 1.5, "$rope")
    x, y, s = P["win"]
    r.rrect(x - s, y - s, 2 * s, 2 * s, 1, "$wood")
    r.rrect(x - s + 3, y - s + 3, 2 * s - 6, 2 * s - 6, 0, "$dark", stroke="none")
    r.rrect(x - 1.2, y - s + 3, 2.4, 2 * s - 6, 0, "$wood", stroke="none")
    dx, dw, dh = P["door"]
    r.rrect(dx - 4, -dh - 4, dw + 8, dh + 4, 1, "$wood")
    r.rrect(dx, -dh, dw, dh, 0, "$dark", stroke="none")
    part(r, J, "door")
    r.rrect(dx, -dh, dw, dh, 0, "$door")
    for i in (1, 2):
        r.rrect(dx + dw * i / 3 - 1.4, -dh + 1, 2.8, dh - 2, 0, "$door.shade", stroke="none")
    for y in (-dh + 9, -14):
        r.rrect(dx + 1, y, dw - 2, 4.5, 0, "$wood", stroke="none")
    r.circle(dx + dw - 5, -dh * 0.47, 1.9, "$thatch", stroke="none")


COLOURS = {
    "rounded": {"thatch": "#ffc53d", "clay": "#d98a4e", "door": "#8a4f2a", "rope": "#e8643a", "dark": "#4a2f1e",
                "line": "#5a3a10"},
    "simple": {"thatch": "#f5bd3c", "clay": "#cf8a55", "door": "#8f5730", "rope": "#c8553a", "dark": "#4a3020",
               "line": "#8a6212"},
    "professional": {"thatch": "#d6ae52", "straw": "#957331", "clay": "#bd8a63", "wood": "#7f5636",
                     "door": "#9c6a43", "rope": "#8c5a34", "stone": "#9b9184", "dark": "#38291f",
                     "line": "#54421b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Hut", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("closed", {"door": {"scale_x": 1}})
    r.state("open", {"door": {"scale_x": 0.18}})
    look = {"rounded": "a plump haystack dome with a lobed fringe and an arched door",
            "simple": "a straight cone with a zigzag hem, one hard shade facet",
            "professional": "clean clipart at real ratios, thatch in ragged courses, wattle posts, plank door"}[style]
    r.data["description"] = (f"{style.capitalize()} hut, front: round clay hut with a golden thatched roof tied in a "
                             f"tuft, wooden door (states closed / open); {look}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3", "hut"),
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
        sheet.save(os.path.join(a.out, f"hut-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
