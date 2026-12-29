#!/usr/bin/env python3
"""Japanese post office in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) + the two sliding door leaves (states closed / open: each slides over the fixed
  pane beside it) + the pillar post box + a drawing-less text spot on the roof trim, the same in every style;
- ``PROPS``: proportions per style (tower, hall, entrance bay, post box);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states + the lights-on variant.

    python scripts/dev/assets/items/japanese_post_office.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/japanese_post_office.py --style simple --save

A small-town post office: a low two-storey hall with a taller sign tower on its left carrying the big red postal mark,
red roof trim, a red canopy over glass sliding doors, a red pillar post box at the right corner.
Styles differ by shape language: rounded = soft toy blocks, a fat mark with round ends, round window tiles, flat;
simple = crisp cut-card blocks, one straight-chord shade across the lower right; professional = real ratios, a shaded
return face on the tower, window bands with mullions and gloss, a notice board, a slim canopy, a small post box.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, chord_split, in_px, soft  # noqa: E402

META = dict(id="japanese_post_office", name="Japanese post office", emoji="1F3E3", group="travel_places",
            subgroup="place-building", tags=["post office", "japan", "building", "mail", "letters", "parcel", "city"],
            kind="place", template="object_rigid", drawn="side", main="wall", tier=2,
            aliases=["post office", "yubinkyoku"])
REAL_H = 950

SKELETON = {"body": (None, 0), "door_left": ("body", 1), "door_right": ("body", 1), "postbox": ("body", 2),
            "text": ("body", 3)}

# tower (x0, x1, top), hall (x1, top), trim = roof trim height, bay = entrance (x0, x1, top), box = (cx, half width, h)
PROPS = {
    "rounded": {"tower": (-88, -34, -150), "hall": (88, -102), "trim": 15, "bay": (-22, 62, -42), "box": (93, 13, 46)},
    "simple": {"tower": (-88, -36, -148), "hall": (88, -102), "trim": 13, "bay": (-22, 62, -42), "box": (93, 12, 44)},
    "professional": {"tower": (-98, -56, -138), "hall": (98, -94), "trim": 9, "bay": (-26, 46, -36),
                     "box": (84, 6.5, 24)},
}


def pane(P):
    x0, x1, _ = P["bay"]
    return (x1 - x0) / 4


def joints(P):
    x0, x1, top = P["bay"]
    mid, w = (x0 + x1) / 2, pane(P)
    hx, htop = P["hall"]
    return {"body": (0, 0), "door_left": (mid - w / 2, 0), "door_right": (mid + w / 2, 0),
            "postbox": (P["box"][0], 0), "text": ((P["tower"][1] + hx) / 2, htop)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"std": pid} if pid == "body" else {}
    return r.part(pid, list(J[pid]), parent=parent, z=z, **std)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def mark(cx, cy, w, h, t):
    """The postal mark: a top bar and, under it, a T. Two outlines, centred on (cx, cy)."""
    x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
    y2 = y0 + t * 2.15
    tee = [(x0, y2), (x1, y2), (x1, y2 + t), (cx + t / 2, y2 + t), (cx + t / 2, y1), (cx - t / 2, y1),
           (cx - t / 2, y2 + t), (x0, y2 + t)]
    return rect(x0, y0, x1, y0 + t), tee


def draw_rounded(r, J, P):
    tx0, tx1, ttop = P["tower"]
    hx, htop = P["hall"]
    x0, x1, top = P["bay"]
    w, trim = pane(P), P["trim"]
    part(r, J, "body")
    r.poly(soft(rect(tx1 - 20, htop, hx, 0), 9, 48), "$wall", smooth=True)
    r.rrect(tx1 - 20, htop - trim / 2, hx + 7 - tx1 + 20, trim, trim / 2, "$red")
    r.poly(soft(rect(tx0, ttop, tx1, 0), 12, 48), "$wall", smooth=True)
    r.rrect(tx0 - 6, ttop - 6, tx1 - tx0 + 12, trim, trim / 2, "$red")
    cx = (tx0 + tx1) / 2
    bar, tee = mark(cx, ttop + 43, 38, 44, 9)
    r.rrect(bar[0][0], bar[0][1], 38, 9, 4.5, "$red", stroke="none")
    r.poly(soft(tee, [4.4, 4.4, 4.4, 2, 4.4, 4.4, 2, 4.4], 56), "$red", stroke="none", smooth=True)
    r.rrect(cx - 10, -62, 20, 40, 9, "$window", stroke="none")
    for x in (-9, 20, 49):
        r.rrect(x - 9, htop + 15, 18, 20, 7, "$window", stroke="none")
    r.rrect(x0 - 4, top - 3, x1 - x0 + 8, -top + 3, 6, "$frame", stroke="none")
    r.rect(x0 + w, top, w * 2, -top, "$hall", stroke="none")
    r.rrect(x0 + w, -17, w * 2, 17, 2, "$counter", stroke="none")
    for x in (x0, x1 - w):
        r.rrect(x + 1, top + 2, w - 3, -top - 6, 5, "$glass", stroke="none")
    r.rrect(x0 - 9, top - 12, x1 - x0 + 18, 12, 6, "$red", stroke="none")
    for pid, x in (("door_left", x0 + w), ("door_right", x0 + 2 * w)):
        part(r, J, pid)
        r.rrect(x, top, w, -top, 1.5, "$frame", stroke="none")
        r.rrect(x + 3, top + 3, w - 6, -top - 7, 5, "$glass", stroke="none")
    part(r, J, "postbox")
    bx, bw, bh = P["box"]
    r.rrect(bx - bw + 1, -bh + 6, bw * 2 - 2, bh - 6, 5, "$red")
    r.ellipse(bx, -bh + 7, bw + 2, 8, "$red")
    r.rrect(bx - 8, -bh + 18, 16, 5.5, 2.7, "$inside", stroke="none")
    r.rrect(bx - bw, -8, bw * 2, 8, 4, "$red")


def draw_simple(r, J, P):
    tx0, tx1, ttop = P["tower"]
    hx, htop = P["hall"]
    x0, x1, top = P["bay"]
    w, trim = pane(P), P["trim"]
    a, b = (hx + 14, htop - 6), (tx0 + 46, 6)

    def cut(pts, fill, a=a, b=b, least=5):
        """The face in its colour, its part right of the one chord in the shade tone."""
        r.poly(pts, fill, stroke="none")
        for pc in chord_split(pts, a, b, least):
            if pc:
                mx, my = sum(p[0] for p in pc) / len(pc), sum(p[1] for p in pc) / len(pc)
                if (b[0] - a[0]) * (my - a[1]) - (b[1] - a[1]) * (mx - a[0]) < 0:
                    r.poly(pc, f"{fill}.shade", stroke="none")

    part(r, J, "body")
    r.poly(rect(tx1 - 10, htop, hx, 0), "$wall")
    cut(rect(tx1 - 10, htop, hx, 0), "$wall")
    r.rrect(tx1 - 10, htop - trim / 2, hx + 6 - tx1 + 10, trim, 1.5, "$red")
    r.poly(rect(tx0, ttop, tx1, 0), "$wall")
    cut(rect(tx0, ttop, tx1, 0), "$wall", (tx1 + 4, ttop + 60), (tx0 + 18, 4))
    r.rrect(tx0 - 5, ttop - 5, tx1 - tx0 + 10, trim, 1.5, "$red")
    cx = (tx0 + tx1) / 2
    for pts in mark(cx, ttop + 40, 38, 44, 8.5):
        r.poly(pts, "$red", stroke="none")
    cut(rect(cx - 10, -60, cx + 10, -22), "$window", (tx1 + 4, ttop + 60), (tx0 + 18, 4))
    for x in (-9, 20, 49):
        cut(rect(x - 10, htop + 14, x + 10, htop + 35), "$window")
    r.poly(rect(x0 - 4, top - 4, x1 + 4, 0), "$frame", stroke="none")
    r.poly(rect(x0 + w, top, x1 - w, 0), "$hall", stroke="none")
    r.poly(rect(x0 + w, -17, x1 - w, 0), "$counter", stroke="none")
    for x in (x0, x1 - w):
        r.poly(rect(x + 1, top + 2, x + w - 2, -5), "$glass", stroke="none")
    r.poly([(x0 - 6, top - 13), (x1 + 6, top - 13), (x1 + 11, top - 2), (x0 - 11, top - 2)], "$red", stroke="none")
    for pid, x in (("door_left", x0 + w), ("door_right", x0 + 2 * w)):
        part(r, J, pid)
        r.poly(rect(x, top, x + w, 0), "$frame", stroke="none")
        lit, dark = rect(x + 3, top + 3, x + w - 3, -5), [(x + w - 3, top + 14), (x + w - 3, -5), (x + 5, -5)]
        r.poly(lit, "$glass", stroke="none")
        r.poly(dark, "$glass.shade", stroke="none")
    part(r, J, "postbox")
    bx, bw, bh = P["box"]
    r.poly(rect(bx - bw + 1.5, -bh + 8, bx + bw - 1.5, 0), "$red")
    r.poly([(bx - bw - 2, -bh + 13), (bx - bw - 2, -bh + 7), (bx - bw + 5, -bh), (bx + bw - 5, -bh),
            (bx + bw + 2, -bh + 7), (bx + bw + 2, -bh + 13)], "$red")
    r.poly([(bx + bw - 1.5, -bh + 13), (bx + bw - 1.5, -1), (bx - 3, -1)], "$red.shade", stroke="none")
    r.poly(rect(bx - 7.5, -bh + 17, bx + 7.5, -bh + 22), "$inside", stroke="none")


def draw_professional(r, J, P):
    tx0, tx1, ttop = P["tower"]
    hx, htop = P["hall"]
    x0, x1, top = P["bay"]
    w, trim = pane(P), P["trim"]

    def glass(gx0, gy0, gx1, gy1, bays, fill="$window"):
        r.poly(rect(gx0, gy0, gx1, gy1), fill)
        step = (gx1 - gx0) / bays
        for k in range(1, bays):
            r.poly(rect(gx0 + k * step - 1.4, gy0, gx0 + k * step + 1.4, gy1), "$frame", stroke="none")
        r.poly([(gx0 + 2.5, gy1 - 3), (gx0 + 8, gy0 + 2.5), (gx0 + 11.5, gy0 + 2.5), (gx0 + 6, gy1 - 3)], "#ffffff",
               stroke="none")

    part(r, J, "body")
    r.poly(rect(tx1 - 6, htop, hx, 0), "$wall")
    r.poly(rect(tx1, htop + trim / 2, hx, htop + trim / 2 + 4), "$wall.shade", stroke="none")
    r.poly(rect(tx1, -5, hx, 0), "$wall.shade", stroke="none")
    r.rrect(tx1 - 6, htop - trim / 2, hx + 3 - tx1 + 6, trim, 0.8, "$red")
    r.poly(rect(tx1 - 6, htop + trim / 2 - 3.2, hx + 2, htop + trim / 2 - 0.4), "$red.shade", stroke="none")
    r.poly(rect(tx0, ttop, tx1, 0), "$wall")
    r.poly(rect(tx1 - 8, ttop, tx1 - 0.5, 0), "$wall.shade", stroke="none")
    r.poly(rect(tx0, -5, tx1, 0), "$wall.shade", stroke="none")
    r.rrect(tx0 - 3, ttop - 4, tx1 - tx0 + 6, 7, 0.8, "$red")
    cx = (tx0 + tx1 - 8) / 2
    for pts in mark(cx, ttop + 27, 25, 29, 5):
        r.poly(pts, "$red")
    glass(cx - 9, -78, cx + 9, -18, 1)
    for y in (-58, -38):
        r.poly(rect(cx - 9, y - 1.4, cx + 9, y + 1.4), "$frame", stroke="none")
    glass(-44, htop + 14, 14, htop + 34, 3)
    glass(28, htop + 14, 86, htop + 34, 3)
    r.poly(rect(-47, htop + 34, 17, htop + 37), "$frame", stroke="none")
    r.poly(rect(25, htop + 34, 89, htop + 37), "$frame", stroke="none")
    r.poly(rect(x0 - 2.5, top - 2, x1 + 2.5, 0), "$frame")
    r.poly(rect(x0 + w, top, x1 - w, 0), "$hall", stroke="none")
    r.poly(rect(x0 + w, -15, x1 - w, 0), "$counter", stroke="none")
    r.poly(rect(x0 + w, -15, x1 - w, -12), "$counter.light", stroke="none")
    for x in (x0, x1 - w):
        r.poly(rect(x + 0.8, top + 1.5, x + w - 1.6, -3), "$glass", stroke="none")
    r.poly(rect(x0 - 8, top - 9, x1 + 8, top - 2.5), "$red")
    r.poly(rect(x0 - 7, top - 5.6, x1 + 7, top - 2.8), "$red.shade", stroke="none")
    r.poly(rect(54, -34, 70, -16), "$frame")
    r.poly(rect(56.4, -31.6, 67.6, -18.4), "$paper", stroke="none")
    r.poly(rect(58.4, -29, 65.6, -25.8), "$red", stroke="none")
    for pid, x in (("door_left", x0 + w), ("door_right", x0 + 2 * w)):
        part(r, J, pid)
        r.poly(rect(x, top, x + w, 0), "$frame")
        r.poly(rect(x + 2, top + 2.2, x + w - 2, -3.4), "$glass", stroke="none")
        r.poly([(x + 3.6, -8), (x + 9.4, top + 4.5), (x + 12.4, top + 4.5), (x + 6.6, -8)], "#ffffff", stroke="none")
    part(r, J, "postbox")
    bx, bw, bh = P["box"]
    r.poly(rect(bx - bw + 0.8, -bh + 4, bx + bw - 0.8, -2), "$red")
    r.poly(rect(bx + bw * 0.35, -bh + 5, bx + bw - 1.2, -3), "$red.shade", stroke="none")
    r.poly(soft([(bx - bw - 1, -bh + 5.4), (bx - bw * 0.72, -bh + 1), (bx, -bh - 1), (bx + bw * 0.72, -bh + 1),
                 (bx + bw + 1, -bh + 5.4)], 1.2, 24), "$red", smooth=True)
    r.poly(rect(bx - bw - 0.6, -3.4, bx + bw + 0.6, 0), "$red")
    r.poly(rect(bx - 4, -bh + 8, bx + 3.4, -bh + 11), "$inside", stroke="none")


COLOURS = {
    "rounded": {"wall": "#f6f1e8", "red": "#e8443a", "window": "#bfe3ff", "glass": "#bfe3ff", "frame": "#9aa3ad",
                "inside": "#4a4f5a", "hall": "#4a4f5a",
                "counter": "#c98a4b", "line": "#3a352c"},
    "simple": {"wall": "#f1ece2", "red": "#e8443a", "window": "#bfe3ff", "glass": "#bfe3ff", "frame": "#9aa3ad",
               "inside": "#4a4f5a", "hall": "#4a4f5a",
                "counter": "#c98a4b", "line": "#5b554a"},
    "professional": {"wall": "#ebe7de", "red": "#c94a3f", "window": "#a9cbe8", "glass": "#a9cbe8",
                     "frame": "#9b9ea3", "inside": "#4a5260", "hall": "#4a5260",
                     "counter": "#cf9f6e", "paper": "#f8f6f0",
                     "line": "#4b4842"},
}
# lights on: panes, hall
LIT = {"rounded": ("#ffd23f", "#fff3dc"), "simple": ("#ffd23f", "#fff3dc"), "professional": ("#e2b843", "#f8efdc")}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft toy blocks, a fat round-ended mark, round window tiles and a chubby post box",
        "simple": "crisp cut-card blocks, square windows and one straight shade cut",
        "professional": "real ratios, a shaded tower side, window bands with mullions, a notice board and slim canopy"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Japanese post office", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    part(r, J, "text")
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1), "d": 900})
    r.view("side", {})
    slide = pane(P)
    r.state("closed", {"door_left": {"x": 0}, "door_right": {"x": 0}})
    r.state("open", {"door_left": {"x": in_px(-slide)}, "door_right": {"x": in_px(slide)}})
    r.variant("lights", "on",
              colours={"window": LIT[style][0], "glass": LIT[style][0], "hall": LIT[style][1]})
    wide = round(P["hall"][0] - P["tower"][1] - 8)
    r.data["description"] = (
        f"{style.capitalize()} Japanese post office, front facade ({LOOK[style]}): warm white walls, a sign tower on "
        "the left with the big red postal mark, red roof trim and canopy, a red pillar post box on the right; glass "
        "sliding doors (states closed / open: a counter shows inside); large scenery (stays put); variant lights on "
        f"(warm windows and hall). Part text = the middle of the hall's red roof trim, for a name (about {wide} x "
        f"{P['trim']} rig px).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "japanese_post_office"),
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
        tag = f"-{a.tag}" if a.tag else ""
        sheet.save(os.path.join(a.out, f"japanese_post_office-{name}-sheet{tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
