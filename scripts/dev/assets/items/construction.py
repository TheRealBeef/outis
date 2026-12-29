#!/usr/bin/env python3
"""Construction (a road-works barrier) in every style from one shared structure (the asset prompt, Manual/Agent/
Guides/Making assets).

- ``SKELETON``: body (root on y 0: the two trestles) + board_top, board_low (orange and white diagonal stripes) and
  lamp_r, lamp_l (amber warning lamps over the trestles), the same in every style;
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes;
- views front (rest: the striped face) and side (end-on: the A-shaped trestle, one lamp hides the other);
- states off (rest) / on (lamps lit; the beacon clip flashes glow and glow_2 in turn).

    python scripts/dev/assets/items/construction.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/construction.py --style simple --save

Rounded = pill boards on pill posts with bubble lamps; simple = cut-card boards on flared feet, faceted lamps, straight
chord shades; professional = thin steel trestles, slim boards with bolts and gloss, round lenses on battery boxes.

Rig coords: y down, ground at y 0, light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, shade_split  # noqa: E402

META = dict(id="construction", name="construction", emoji="1F6A7", group="travel_places",
            subgroup="transport-ground",
            tags=["construction", "road works", "roadworks", "barrier", "barricade", "road closed", "building site",
                  "work in progress", "street", "road", "warning", "warning light"],
            kind="prop", template="object_rigid", size_cm={"h": 120, "w": 135, "d": 60}, drawn="front",
            main="board", tier=2)

# part: (parent, z)
SKELETON = {"body": (None, 0), "board_low": ("body", 2), "board_top": ("body", 3), "lamp_r": ("body", 1),
            "lamp_l": ("body", 1)}

# w half width of the boards, px the trestles' x, pw post width, top / low = (y, height) of each board, ly the lamp's
# foot, lr its half width, lh its height, n stripes per board, sw stripe width, lean the stripe's slant over the board,
# foot half spread of a trestle seen end-on, bd board thickness end-on
PROPS = {
    "rounded": {"w": 86, "px": 54, "pw": 14, "top": (-121, 40), "low": (-62, 34), "ly": -119, "lr": 16, "lh": 35,
                "n": 4, "sw": 21, "lean": 20, "foot": 30, "bd": 13},
    "simple": {"w": 88, "px": 56, "pw": 12, "top": (-122, 40), "low": (-66, 32), "ly": -120, "lr": 14, "lh": 34,
               "n": 4, "sw": 21, "lean": 24, "foot": 32, "bd": 10},
    "professional": {"w": 90, "px": 60, "pw": 6, "top": (-120, 34), "low": (-68, 28), "ly": -120, "lr": 11.5,
                     "lh": 38, "n": 6, "sw": 14, "lean": 26, "foot": 33, "bd": 5},
}


def joints(P):
    mid = {k: P[k][0] + P[k][1] / 2 for k in ("top", "low")}
    return {"body": (0.0, 0.0), "board_top": (0.0, mid["top"]), "board_low": (0.0, mid["low"]),
            "lamp_r": (-P["px"], float(P["ly"])), "lamp_l": (P["px"], float(P["ly"]))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, z=z, **({"std": "body"} if pid == "body" else {}))


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def stripes(P, key, hull):
    """The white bands of a board (one slant on both boards), cut to its hull."""
    y, h = P[key]
    step, lean = 2 * P["w"] / P["n"], P["lean"] * h / P["top"][1]
    out = []
    for i in range(-1, P["n"] + 1):
        x = -P["w"] + step * (i + 0.5) - P["sw"] / 2 - lean / 2
        band = clip([(x + lean, y - 1), (x + lean + P["sw"], y - 1), (x + P["sw"], y + h + 1), (x, y + h + 1)], hull)
        if band and max(p[0] for p in band) - min(p[0] for p in band) > P["sw"] * 0.6:
            out.append(band)
    return out


def end_on(P, y, side):
    """x of a trestle leg's centre at height y, seen end-on (side -1 back, 1 front)."""
    apex = P["ly"] + 4
    return side * (4 + (P["foot"] - 4) * (y - apex) / -apex)


# --------------------------------------------------------------------------------------------------- rounded
def draw_rounded(r, J, P):
    pw = P["pw"]
    part(r, J, "body")
    for x in (-P["px"], P["px"]):
        r.rrect(x - pw / 2, P["ly"] - 2, pw, -P["ly"] + 2, pw / 2, "$metal")
        r.rrect(x - 21, -14, 42, 14, 7, "$metal")
    r.draw("side")
    top = P["ly"] + 4
    r.rrect(-20, -43, 40, 11, 5.5, "$metal.shade")
    for s in (-1, 1):
        r.capsule([s * 3, top], [s * (P["foot"] - 1), -8], 8, fill="$metal" if s > 0 else "$metal.shade")
    r.draw()
    for key in ("low", "top"):
        y, h = P[key]
        part(r, J, f"board_{key}")
        r.rrect(-P["w"], y, 2 * P["w"], h, 15, "$board")
        hull = fillet(box(-P["w"] + 1, y, 2 * P["w"] - 2, h), 19, 8)
        for band in stripes(P, key, hull):
            r.poly(band, "$stripe", stroke="none")
        r.draw("side")
        for s in (-1, 1):
            a, b = end_on(P, y + 6, s) + s * 9, end_on(P, y + h - 6, s) + s * 9
            r.capsule([a, y + 6], [b, y + h - 6], P["bd"] / 2, fill="$board" if s > 0 else "$board.shade")
        r.draw()

    def lamp(cx, col):
        y, lr, lh = P["ly"], P["lr"], P["lh"]
        r.poly(even(fillet([(cx - lr, y - 5), (cx - lr, y - lh), (cx + lr, y - lh), (cx + lr, y - 5)],
                           [4, lr, lr, 4], 8), 3), col, smooth=True)
        r.rrect(cx - lr - 3, y - 9, 2 * lr + 6, 11, 5, "$metal")

    lamps(r, J, lamp)


def lamps(r, J, lamp, end=None):
    """Both lamps: off (rest) and on, face-on and end-on (the near one hides the far one)."""
    for pid in ("lamp_r", "lamp_l"):
        part(r, J, pid)
        lamp(J[pid][0], "$lamp")
        r.draw("on")
        lamp(J[pid][0], "$lit")
        for name, col in (("side", "$lamp"), ("on@side", "$lit")):
            r.draw(name)
            if pid == "lamp_r":
                end(col) if end else lamp(0, col)
        r.draw()


# ---------------------------------------------------------------------------------------------------- simple
def shaded(r, pts, a, b, fill, least=6):
    _lit, dark = shade_split(pts, a, b, least=least)
    if dark:
        r.poly(dark, fill, stroke="none")


def draw_simple(r, J, P):
    pw = P["pw"]
    part(r, J, "body")
    for x in (-P["px"], P["px"]):
        r.rect(x - pw / 2, P["ly"] - 2, pw, -P["ly"] - 4, "$metal", r=1)
        r.rect(x + 1, P["ly"] - 2, pw / 2 - 1, -P["ly"] - 6, "$metal.shade", stroke="none")
        foot = [(x - 11, -12), (x + 11, -12), (x + 20, 0), (x - 20, 0)]
        r.poly(fillet(foot, 1.5, 3), "$metal")
        shaded(r, foot, (x + 2, 1), (x + 12, -13), "$metal.shade", 3)
    r.draw("side")
    top = P["ly"] + 2
    r.rect(-19, -42, 38, 9, "$metal.shade", r=1)
    for s in (-1, 1):
        f = P["foot"]
        r.poly([(s * -3, top), (s * 9, top), (s * (f + 6), 0), (s * (f - 9), 0)],
               "$metal" if s > 0 else "$metal.shade")
    r.draw()
    for key in ("low", "top"):
        y, h = P[key]
        w = P["w"]
        part(r, J, f"board_{key}")
        hull = fillet(box(-w, y, 2 * w, h), 4, 3)
        r.poly(hull, "$board")
        bands = stripes(P, key, hull)
        for band in bands:
            r.poly(band, "$stripe", stroke="none")
        a, b = (w - 46, y + h + 1), (w + 1, y + h * 0.1)
        shaded(r, hull, a, b, "$board.shade")
        dark = shade_split(hull, a, b, least=6)[1]
        for band in bands:
            bit = clip(band, dark)
            if len(bit) > 2 and min(max(q) - min(q) for q in zip(*bit)) > 6:
                r.poly(bit, "$stripe.shade", stroke="none")
        r.draw("side")
        for s in (-1, 1):
            a, b, t = end_on(P, y, s) + s * 7, end_on(P, y + h, s) + s * 7, P["bd"]
            r.poly([(a, y), (a + s * t, y), (b + s * t, y + h), (b, y + h)], "$board" if s > 0 else "$board.shade")
        r.draw()

    def lamp(cx, col):
        y, lr, lh = P["ly"], P["lr"], P["lh"]
        lens = [(cx - lr, y - 6), (cx - lr, y - lh * 0.62), (cx - lr * 0.55, y - lh), (cx + lr * 0.55, y - lh),
                (cx + lr, y - lh * 0.62), (cx + lr, y - 6)]
        r.poly(lens, col)
        shaded(r, lens, (cx - 2, y - 5), (cx + lr + 1, y - lh * 0.72), f"{col}.shade", 4)
        r.rect(cx - lr - 3, y - 9, 2 * lr + 6, 10, "$metal", r=1.2)

    lamps(r, J, lamp)


# ---------------------------------------------------------------------------------------------- professional
def draw_professional(r, J, P):
    pw = P["pw"]
    part(r, J, "body")
    for x in (-P["px"], P["px"]):
        r.rect(x - pw / 2, P["ly"] - 2, pw, -P["ly"] - 1, "$metal")
        r.rect(x + pw * 0.08, P["ly"], pw * 0.42, -P["ly"] - 6, "$metal.shade", stroke="none")
        r.poly(fillet([(x - 11, -5), (x + 11, -5), (x + 14, 0), (x - 14, 0)], 1.4, 3), "$rubber")
    r.draw("side")
    top = P["ly"] + 1
    for s in (-1, 1):
        f, t = P["foot"], pw / 2
        r.poly([(s * 2 - t, top), (s * 2 + t, top), (s * f + t, -3), (s * f - t, -3)],
               "$metal" if s > 0 else "$metal.shade")
        r.poly(fillet([(s * f - 6, -5), (s * f + 6, -5), (s * f + 8, 0), (s * f - 8, 0)], 1.2, 3), "$rubber")
    r.rect(-20, -34, 40, 4, "$metal", r=1)
    r.rect(-6, top - 3, 12, 8, "$metal", r=1.5)
    r.draw()
    for key in ("low", "top"):
        y, h = P[key]
        w = P["w"]
        part(r, J, f"board_{key}")
        hull = fillet(box(-w, y, 2 * w, h), 3, 4)
        r.poly(hull, "$board")
        bands = stripes(P, key, hull)
        for band in bands:
            r.poly(band, "$stripe")
        under = box(-w - 1, y + h - 5.5, 2 * w + 2, 7)
        r.poly(clip(under, hull), "$board.shade", stroke="none")
        for band in bands:
            bit = clip(band, under)
            if len(bit) > 2:
                r.poly(bit, "$stripe.shade", stroke="none")
        r.rect(-w + 4, y + 3, 10, 2.6, "#ffffff", r=1.3, stroke="none")
        for x in (-P["px"], P["px"]):
            r.ellipse(x, y + h / 2, 3, 3, "$metal")
        r.draw("side")
        for s in (-1, 1):
            a, b, t = end_on(P, y, s) + s * 4, end_on(P, y + h, s) + s * 4, P["bd"]
            r.poly([(a, y), (a + s * t, y), (b + s * t, y + h), (b, y + h)], "$board" if s > 0 else "$board.shade")
        r.draw()

    def lamp(cx, col):
        y, lr, lh = P["ly"], P["lr"], P["lh"]
        cy = y - lh + lr
        r.rect(cx - 8, y - 15, 16, 16, "$box", r=1.5)
        r.rect(cx + 3, y - 14, 4, 14, "$box.shade", stroke="none")
        r.circle(cx, cy, lr, "$box")
        r.circle(cx, cy, lr - 2.4, col)
        r.ellipse(cx - 3.4, cy - 3.8, 3.6, 1.5, "#ffffff", rotate=-40, stroke="none")

    def side_lamp(col):
        y, lr, lh = P["ly"], P["lr"], P["lh"]
        cy = y - lh + lr
        r.rect(-5.5, y - 15, 11, 16, "$box", r=1.5)
        for s in (-1, 1):
            r.poly(even(fillet([(s * 2, cy - lr + 2), (s * 8.5, cy - lr * 0.55), (s * 8.5, cy + lr * 0.55),
                                (s * 2, cy + lr - 2)], 4, 6), 2), col, smooth=True)
        r.rect(-3.2, cy - lr, 6.4, 2 * lr, "$box", r=1.5)

    lamps(r, J, lamp, side_lamp)


COLOURS = {
    "rounded": {"board": "#ff7a2e", "stripe": "#ffffff", "metal": "#9aa3ad", "lamp": "#f0a030", "lit": "#ffe14a",
                "line": "#5f260a"},
    "simple": {"board": "#ff8a2e", "stripe": "#ffffff", "metal": "#9aa3ad", "lamp": "#eda02c", "lit": "#ffe14a",
               "line": "#9a4410"},
    "professional": {"board": "#d9783a", "stripe": "#f6f8fa", "metal": "#9b9ea3", "rubber": "#5a5f68",
                     "box": "#e2b843", "lamp": "#cf8420", "lit": "#ffe58a", "line": "#5a2c12"},
}
GLOW = {"rounded": ("#ffc62e", 21, 8), "simple": ("#ffbe2a", 20, 8), "professional": ("#f2b632", 16, 12)}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "two pillowy boards on pill posts, bubble lamps",
        "simple": "two cut-card boards on flared feet, faceted lamps, one straight shade",
        "professional": "two slim bolted boards on steel trestles with rubber feet, round lamps on battery boxes"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Construction", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    parts = list(SKELETON)
    r.view("front", {})
    r.view("side", {pid: {"swap": "side"} for pid in parts})
    for view, off, on in (("", "plain", "on"), ("@side", "side", "on@side")):
        r.state(f"off{view}", {pid: {"swap": off} for pid in ("lamp_r", "lamp_l")})
        r.state(f"on{view}", {pid: {"swap": on} for pid in ("lamp_r", "lamp_l")})
    col, rad, rays = GLOW[style]
    y = P["ly"] - (P["lh"] - P["lr"] if style == "professional" else P["lh"] * 0.58)
    for pid, lamp in (("glow", "lamp_r"), ("glow_2", "lamp_l")):
        r.glow((J[lamp][0], y), rad, col, states=("on",), rays=rays, parent="body", z=-2, pid=pid)
        r.glow((0, y), rad, col, states=("on",), rays=rays, pid=pid, view="side")
    r.ground()
    r.data["description"] = (
        f"{style.capitalize()} road-works barrier seen face-on: {LOOK[style]}, orange with white diagonal stripes. "
        "Stands still. Views front (the striped face) and side (end-on, for a barrier across a road that runs left to "
        "right). States off (rest) / on (amber warning lamps lit; motion beacon flashes them in turn). About 1.2 m "
        "tall with its lamps: set several in a row to close a road.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "construction"),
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
        sheet.save(os.path.join(a.out, f"construction-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
