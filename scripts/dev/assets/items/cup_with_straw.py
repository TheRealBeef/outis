#!/usr/bin/env python3
""""cup with straw" (a take-away soft-drink cup: red paper cup, white band, white lid, bendy yellow straw) in
every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the cup) + lid (snapped on the rim) + straw (through the lid, its pivot at
  the lid hole);
- ``PROPS``: proportions per style (cup height, rim / foot half widths, lid lip / dome, straw rise / bend / width);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view.

    python scripts/dev/assets/items/cup_with_straw.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/cup_with_straw.py --style simple --save

Default motion: pulse (food). A closed cold drink shows no fizz or steam (no emitter). Rig coords: y down, ground
at y 0, x 0 under the cup centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, soft, thick  # noqa: E402

META = dict(id="cup_with_straw", name="cup with straw", emoji="1F964", group="food_drink", subgroup="drink",
            tags=["cup", "straw", "soda", "soft drink", "cola", "milkshake", "drink", "take-away"], kind="food",
            template="object_rigid", size_cm={"h": 24, "w": 10.5}, drawn="side", main="cup", tier=1,
            aliases=["soda cup", "soft drink", "takeaway cup", "milkshake"])

SKELETON = {"body": (None, 0, "body"), "straw": ("body", 1, None), "lid": ("body", 2, None)}

PROPS = {
    "rounded": {"h": 90, "top": 39, "foot": 29, "lip": 10, "over": 3, "dome": 9, "sx": 6, "rise": 38, "bend": 19,
                "ang": 48, "sw": 10, "b0": 0.36, "b1": 0.62, "sag": 4},
    "simple": {"h": 96, "top": 37, "foot": 26, "lip": 9, "over": 3, "dome": 8, "sx": 6, "rise": 40, "bend": 18,
               "ang": 48, "sw": 8, "b0": 0.36, "b1": 0.6, "sag": 4},
    "professional": {"h": 102, "top": 35, "foot": 23, "lip": 7, "over": 2.5, "dome": 7, "sx": 7, "rise": 42,
                     "bend": 17, "ang": 46, "sw": 5.5, "b0": 0.38, "b1": 0.6, "sag": 3.5},
}


def lid_top(P):
    return -P["h"] - P["lip"]


def straw_line(P):
    """The straw's centre line: up from inside the lid, then the bent arm out to the right."""
    x, y0 = P["sx"], lid_top(P) + 2
    yk = lid_top(P) - P["dome"] - P["rise"]
    a = math.radians(P["ang"])
    return [(x, y0), (x, yk), (round(x + P["bend"] * math.sin(a), 2), round(yk - P["bend"] * math.cos(a), 2))]


def joints(P):
    return {"body": (0.0, -P["h"] * 0.5), "lid": (0.0, lid_top(P)),
            "straw": (float(P["sx"]), lid_top(P) - P["dome"] * 0.6)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def wall_x(P, y):
    """The wall's right side x at height y (y < 0): straight taper from the foot to the rim."""
    return P["foot"] + (P["top"] - P["foot"]) * (-y / P["h"])


def cup_pts(P):
    h, t, f = P["h"], P["top"], P["foot"]
    return [(-t, -h), (t, -h), (f, 0), (-f, 0)]


def band_pts(P, inset=0.0, n=10):
    """The paper band round the middle: top and bottom edges bowed down a little (a cylinder seen from above)."""
    h, s = P["h"], P["sag"]
    ya, yb = -h * P["b1"], -h * P["b0"]

    def edge(y, rev):
        xa = wall_x(P, y) - inset
        pts = [(round(-xa + 2 * xa * j / n, 2), round(y + s * math.sin(math.pi * j / n), 2)) for j in range(n + 1)]
        return pts[::-1] if rev else pts
    return edge(ya, False) + [(wall_x(P, yb + s * 0) - inset, yb)] + edge(yb, True)[1:]


def shade_strip(P, w0, w1, y_top, y_bot, n=8):
    out, back = [], []
    for j in range(n + 1):
        y = y_top + (y_bot - y_top) * j / n
        x = wall_x(P, y)
        w = w0 + (w1 - w0) * j / n
        out.append((round(x, 2), round(y, 2)))
        back.append((round(x - w, 2), round(y, 2)))
    return out + back[::-1]


def lid_pts(P, dome_n=12):
    """Lid outline: the lip (a little wider than the rim) and the low dome over it, one closed shape."""
    h, t, o, lip, dome = P["h"], P["top"], P["over"], P["lip"], P["dome"]
    yt = lid_top(P)
    rx = t - 5
    arc = [(round(rx * math.cos(math.pi + math.pi * j / dome_n), 2),
            round(yt - dome * math.sin(math.pi * j / dome_n), 2)) for j in range(dome_n + 1)]
    return [(-t - o, yt + 1), (-rx, yt)] + arc[1:-1] + [(rx, yt), (t + o, yt + 1), (t + o, -h + 3), (-t - o, -h + 3)]


def draw_rounded(r, J, P):
    h, t = P["h"], P["top"]
    part(r, J, "body")
    r.poly(soft(cup_pts(P), [10, 10, 12, 12], 30), "$cup", smooth=True)
    r.poly(soft(band_pts(P, 1.5), 3, 26), "$band", smooth=True, stroke="none")
    r.poly(soft(shade_strip(P, 17, 13, -h + 2, -3), 5, 24), "$cup.shade", smooth=True, stroke="none")
    yb1, yb0 = -h * P["b1"] + P["sag"] + 1, -h * P["b0"] - 0.5
    r.poly(soft(shade_strip(P, 16, 15, yb1, yb0, 4), 3, 14), "$band.shade", smooth=True, stroke="none")
    part(r, J, "straw")
    r.poly(even(thick(straw_line(P), P["sw"], join="round", cap="round", n=8), 3), "$straw", smooth=True)
    part(r, J, "lid")
    r.poly(soft(lid_pts(P), [5, 3, 0, 3, 5, 5, 5], 34), "$lid", smooth=True)
    yt = lid_top(P)
    r.poly(soft([(t - 16, yt + 1), (t + P["over"], yt + 1), (t + P["over"], -h + 3), (t - 16, -h + 3)], 4, 16),
           "$lid.shade", smooth=True, stroke="none")


def draw_simple(r, J, P):
    h, t, f = P["h"], P["top"], P["foot"]
    part(r, J, "body")
    wall = cup_pts(P)
    a, b = (f * 0.25, 0), (t * 0.75, -h)
    r.poly(wall, "$cup")
    _, dark = chord_split(wall, a, b, least=6)
    if dark:
        r.poly(dark, "$cup.shade", stroke="none")
    ya, yb = -h * P["b1"], -h * P["b0"]
    bnd = [(-wall_x(P, ya) + 1, ya), (wall_x(P, ya) - 1, ya), (wall_x(P, yb) - 1, yb), (-wall_x(P, yb) + 1, yb)]
    lit, dark = chord_split(bnd, a, b, least=4)
    r.poly(lit or bnd, "$band", stroke="none")
    if dark:
        r.poly(dark, "$band.shade", stroke="none")
    part(r, J, "straw")
    r.poly(thick(straw_line(P), P["sw"], join="mitre", cap="butt"), "$straw")
    part(r, J, "lid")
    o, lip, dome = P["over"], P["lip"], P["dome"]
    yt, rx = lid_top(P), t - 5
    lid = [(-t - o, -h + 3), (-t - o, yt + 1), (-rx, yt), (-rx * 0.6, yt - dome), (rx * 0.6, yt - dome), (rx, yt),
           (t + o, yt + 1), (t + o, -h + 3)]
    r.poly(lid, "$lid")
    _, dark = chord_split(lid, (t * 0.35, -h + 3), (t + o, yt - dome * 0.5), least=4)
    if dark:
        r.poly(dark, "$lid.shade", stroke="none")


def draw_professional(r, J, P):
    h, t, f = P["h"], P["top"], P["foot"]
    part(r, J, "body")
    r.poly(soft(cup_pts(P), [2, 2, 4, 4], 40), "$cup", smooth=True)
    r.poly(band_pts(P, 0.5), "$band", smooth=True)
    r.poly(shade_strip(P, 12, 8, -h + 2, -3, 8), "$cup.shade", stroke="none")
    yb1, yb0 = -h * P["b1"] + P["sag"] + 0.8, -h * P["b0"] - 0.8
    r.poly(shade_strip(P, 11.5, 10.5, yb1, yb0, 4), "$band.shade", stroke="none")
    gx = -wall_x(P, -h * 0.85) + 7
    r.poly(soft([(gx, -h + 7), (gx + 5, -h + 7), (gx + 4.5, -h * 0.66), (gx + 1.4, -h * 0.66)], 2, 16),
           "$cup.light", smooth=True, stroke="none")
    part(r, J, "straw")
    line = straw_line(P)
    r.poly(even(thick(line, P["sw"], join="round", cap="butt", n=8), 2.5), "$straw", smooth=True)
    (x, _), (xk, yk), _ = line
    for k in (4, 9, 14):
        y = yk + k
        r.poly([(x - P["sw"] / 2 + 0.6, y), (x + P["sw"] / 2 - 0.6, y), (x + P["sw"] / 2 - 0.6, y + 2.4),
                (x - P["sw"] / 2 + 0.6, y + 2.4)], "$straw.shade", stroke="none")
    part(r, J, "lid")
    yt, o = lid_top(P), P["over"]
    r.poly(soft(lid_pts(P, 16), [2, 1, 0, 1, 2, 2, 2], 60), "$lid", smooth=True)
    r.poly([(t * 0.42, yt + 1.5), (t + o - 0.8, yt + 1.5), (t + o - 0.8, -h + 2), (t * 0.42, -h + 2)], "$lid.shade",
           stroke="none")


COLOURS = {
    "rounded": {"cup": "#e8443a", "band": "#fff3dc", "lid": "#fff3dc", "straw": "#ffd23f", "line": "#5a1410"},
    "simple": {"cup": "#e8443a", "band": "#fff3dc", "lid": "#fff3dc", "straw": "#ffd23f", "line": "#8a2a22"},
    "professional": {"cup": "#c94a3f", "band": "#f3f5f7", "lid": "#f3f5f7", "straw": "#e2b843", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the cup with straw: the shared skeleton and metadata, that style's drawing and view."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Cup with straw", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.data["description"] = (f"{style.capitalize()} take-away soft-drink cup: red paper cup with a white band, white "
                             "lid and a bendy yellow straw, side view; pulses (food).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "cup_with_straw"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"cup_with_straw-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
