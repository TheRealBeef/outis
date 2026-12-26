#!/usr/bin/env python3
""""soap" (a bar of soap with a heap of lather and rising bubbles) in every style (rounded, simple,
professional) from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/soap.py                       # every style: check sheets (no save)
    python scripts/dev/assets/items/soap.py --style simple --save # check, and save when clear

Rig coords face right, y down, ground at y 0, x 0 under the bar centre. Side view only (object_rigid): the bar's
long face with a little of its lighter top face and a pressed oval, a heap of white lather on the back left of the
top (own part: another material sticking out of the silhouette), bubbles rising from the lather (prop part, a rising
emitter: the steam preset carries them up).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, shade_split  # noqa: E402
from outis_anim import bounds, clip, even, fillet  # noqa: E402

META = dict(id="soap", name="soap", emoji="1F9FC", group="objects", subgroup="household",
            tags=["soap", "bar", "wash", "clean", "bubbles", "lather", "bath", "hygiene", "hands"], kind="object",
            template="object_rigid", size_cm={"h": 8, "w": 10, "d": 6}, drawn="side", main="soap", tier=1,
            aliases=["bar of soap", "soap bar", "bubbles"])

SKELETON = {"body": (None, 0), "foam": ("body", 2), "prop": ("body", 3)}

PROPS = {
    "rounded": {"half": 64, "front": 40, "top": 20, "rad": 22,
                "lather": ((-34, -2, 16), (-12, -6, 13), (-50, 4, 10), (8, 2, 9)),
                "bubbles": ((-24, 28, 10), (2, 24, 8), (22, 22, 7))},
    "simple": {"half": 66, "front": 38, "top": 20, "rad": 5,
               "lather": ((-34, -2, 15), (-12, -6, 12), (-50, 4, 10), (8, 2, 8)),
               "bubbles": ((-24, 27, 9.5), (2, 23, 8), (22, 21, 7))},
    "professional": {"half": 68, "front": 34, "top": 18, "rad": 9,
                     "lather": ((-34, -1, 13), (-14, -5, 11), (-50, 4, 9), (4, 2, 7.5)),
                     "bubbles": ((-24, 24, 8.5), (0, 20, 7), (18, 18, 6))},
}

BUBBLE_EMIT = {"preset": "steam", "copies": 2, "period": 2.6, "distance": 2.6, "drift": 0.06, "grow": 0.12,
               "fade": 0.35}


def joints(P):
    top = -(P["front"] + P["top"])
    return {"body": (0, -(P["front"] + P["top"]) * 0.5), "foam": (-24, top), "prop": (0, top - 40)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=None if pid == "foam" else pid, z=z,
                  emit=BUBBLE_EMIT if pid == "prop" else None)


def top_y(P):
    return -(P["front"] + P["top"])


def lather(P):
    """(cx, cy, rad) of the lather heap, sitting on the bar's top face (bottoms sink into the top)."""
    t = top_y(P) + P["top"] * 0.45
    return [(x, t - rad * 0.8 + y, rad) for x, y, rad in P["lather"]]


def bubbles(P):
    t = top_y(P)
    return [(x, t - y, rad) for x, y, rad in P["bubbles"]]


def heap(circles, step=1.5):
    """The union outline of overlapping circles in a row (a lather heap) as one polygon: the top and bottom
    profiles swept along x (the circles overlap left to right, so every upright line crosses one span)."""
    x0 = min(c[0] - c[2] for c in circles) + 0.01
    x1 = max(c[0] + c[2] for c in circles) - 0.01
    top, bot = [], []
    for k in range(int((x1 - x0) / step) + 1):
        x = min(x0 + k * step, x1)
        spans = [(cy - math.sqrt(rad * rad - (x - cx) ** 2), cy + math.sqrt(rad * rad - (x - cx) ** 2))
                 for cx, cy, rad in circles if abs(x - cx) < rad]
        top.append([round(x, 2), round(min(a for a, _ in spans), 2)])
        bot.append([round(x, 2), round(max(b for _, b in spans), 2)])
    return top + bot[::-1]


def octo(cx, cy, rad, n=8):
    return [[round(cx + rad * math.cos(math.tau * (i + 0.5) / n), 2),
             round(cy + rad * math.sin(math.tau * (i + 0.5) / n), 2)] for i in range(n)]


def draw_rounded(r, J, P):
    half, f, t = P["half"], P["front"], top_y(P)
    hull = even(fillet([[-half, t], [half, t], [half, 0], [-half, 0]], P["rad"], 8), 3)
    part(r, J, "body").poly(hull, "$soap", smooth=True)
    face = clip(hull, [[-half - 2, t - 2], [half + 2, t - 2], [half + 2, -f], [-half - 2, -f]])
    r.poly(face, "$top", stroke="none")
    r.ellipse(6, (t - f) / 2 + 1, half * 0.52, P["top"] * 0.26, "$soap", stroke="none")
    band = clip(hull, [[half - 18, -f + 2], [half + 2, -f + 2], [half + 2, 2], [half - 18, 2]])
    r.poly(band, "$soap.shade", stroke="none")
    part(r, J, "foam")
    for cx, cy, rad in lather(P):
        r.circle(cx, cy, rad, "$foam")
    part(r, J, "prop")
    for cx, cy, rad in bubbles(P):
        r.circle(cx, cy, rad, "$bubble")


def draw_simple(r, J, P):
    half, f, t = P["half"], P["front"], top_y(P)
    b = 8
    slab = [[-half + b, t], [half - b, t], [half, -f], [half, -b * 0.5], [half - b * 0.5, 0], [-half + b * 0.5, 0],
            [-half, -b * 0.5], [-half, -f]]
    part(r, J, "body").poly(fillet(slab, P["rad"], 3), "$soap")
    r.poly([[-half + b + 1, t + 2], [half - b - 1, t + 2], [half - 2, -f], [-half + 2, -f]], "$top",
           stroke="none")
    oy = (t - f) / 2 + 1
    r.poly([[x, oy + (y - oy) * 0.11 * f / half * 2.2] for x, y in octo(4, oy, half * 0.46, 12)], "$soap",
           stroke="none")
    front = [[-half + 2, -f], [half - 2, -f], [half - 2, -3], [-half + 2, -3]]
    lit, dark = shade_split(front, (half * 0.1, -1), (half + 4, -f - 4), least=6)
    if dark:
        r.poly(dark, "$soap.shade", stroke="none")
    part(r, J, "foam")
    for cx, cy, rad in lather(P):
        r.poly(octo(cx, cy, rad), "$foam")
    part(r, J, "prop")
    for cx, cy, rad in bubbles(P):
        r.poly(octo(cx, cy, rad), "$bubble")


def draw_professional(r, J, P):
    half, f, t = P["half"], P["front"], top_y(P)
    hull = even(fillet([[-half, t], [half, t], [half, 0], [-half, 0]], [P["rad"] + 4, P["rad"] + 4, 6, 6], 6), 2.5)
    part(r, J, "body").poly(hull, "$soap", smooth=True)
    face = clip(hull, [[-half - 2, t - 2], [half + 2, t - 2], [half + 2, -f], [-half - 2, -f]])
    r.poly(face, "$top", stroke="none")
    r.ellipse(6, (t - f) / 2 + 1, half * 0.5, P["top"] * 0.24, "$top.shade", stroke="none")
    r.poly(clip(hull, [[-half - 2, -9], [half + 2, -9], [half + 2, 2], [-half - 2, 2]]), "$soap.shade",
           stroke="none")
    gx, gy = -half + 9, -f + 5
    r.poly(even(fillet([[gx, gy], [gx + 30, gy - 2], [gx + 30, gy + 1.5], [gx, gy + 4]], 1.8, 4), 1.5), "#ffffff",
           smooth=True, stroke="none")
    part(r, J, "foam").poly(heap(lather(P)), "$foam")
    cx, cy, rad = lather(P)[0]
    r.poly(crescent(cx, cy, rad - 2, rad - 2, 10, 120, 3.5), "$foam.shade", smooth=True, stroke="none")
    part(r, J, "prop")
    for cx, cy, rad in bubbles(P):
        r.circle(cx, cy, rad, "$bubble")
        r.ellipse(cx - rad * 0.35, cy - rad * 0.35, rad * 0.42, rad * 0.24, "#ffffff", rotate=-45,
                  stroke="none")


COLOURS = {
    "rounded": {"soap": "#ff8099", "top": "#ffb3c2", "foam": "#ffffff", "bubble": "#dff1ff", "line": "#5c1a2a"},
    "simple": {"soap": "#ff8a9e", "top": "#ffb6c3", "foam": "#ffffff", "bubble": "#dff1ff", "line": "#7a2a40"},
    "professional": {"soap": "#d97a8c", "top": "#eba6b3", "foam": "#fbf8f6", "bubble": "#e4f1fa",
                     "line": "#573037", "foam_shade": "#e3e6ee"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Soap", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": round(10 * (y1 - y0) / (x1 - x0), 1), "w": 10, "d": 6})
    r.view("side", {})
    r.data["description"] = (f"{style.capitalize()} pink bar of soap with a pressed oval on its top and a heap of "
                             "white lather, side view; bubbles rise from the lather (emit steam).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "soap"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"soap-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
