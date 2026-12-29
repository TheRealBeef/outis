#!/usr/bin/env python3
"""Pile of poo in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the wide bottom coil) + head (the middle coil, which carries the face) + tip (the
  top coil with its curled point, pivot where it sits on the head) + eye_r (both eyes; the face kit derives blink /
  expressions) + mouth + prop (stink wisps, a steam emitter drawn only in the smelly state);
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states + face drawings (``_faces.add``).

    python scripts/dev/assets/items/pile_of_poo.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/pile_of_poo.py --style simple --save

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import (Rig, bounds, clip, convex, crescent, even, ribbon, shade_split, spline,  # noqa: E402
                        split_pieces)

META = dict(id="pile_of_poo", name="pile of poo", emoji="1F4A9", group="smileys_emotion", subgroup="face-costume",
            tags=["poo", "poop", "dung", "turd", "smelly", "funny", "face"], kind="character",
            template="object_rigid", drawn="front", main="poo", tier=3, aliases=["poop", "poo", "dung heap"])
H_CM = 14.0

SKELETON = {"body": (None, 0, "body"), "head": ("body", 2, "head"), "tip": ("head", 3, None),
            "eye_r": ("head", 5, "eye_r"), "mouth": ("head", 6, "mouth"), "prop": ("body", 9, "prop")}

# base / face: (centre x, centre y, rx, ry) of the two lower coils; eye: (half gap, y, rx, ry); wisp: (width, height)
PROPS = {
    "rounded": {"base": (0, -23, 64, 23), "face": (0, -58, 48, 28), "tip_y": -81, "eye": (18, -63, 5.4, 7.2),
                "mouth": (-48, 13), "wisp": (6.5, 24)},
    "simple": {"base": (0, -20, 64, 20), "face": (0, -54, 47, 25), "tip_y": -77, "eye": (17, -57, 5.0, 6.4),
               "mouth": (-43, 12), "wisp": (6, 24)},
    "professional": {"base": (0, -19, 66, 19), "face": (0, -51, 49, 22), "tip_y": -70, "eye": (15, -54.5, 3.6, 5.0),
                     "mouth": (-42, 11), "wisp": (4.2, 26)},
}
WISP_X = (-56, 50)


def joints(P):
    return {"body": (0.0, P["base"][1]), "head": (0.0, P["face"][1] + P["face"][3] * 0.7),
            "tip": (0.0, float(P["tip_y"])), "eye_r": (0.0, float(P["eye"][1])), "mouth": (0.0, float(P["mouth"][0])),
            "prop": (0.0, float(P["tip_y"] - 14))}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    emit = {"preset": "steam", "copies": 2, "distance": 2.4} if pid == "prop" else None
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=emit)


def oval(cx, cy, rx, ry, n=40):
    return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]


def shade(r, pts, fill="$poo.shade"):
    for pc in split_pieces(pts):
        r.poly(pc, fill, stroke="none")


def eyes(r, J, P, light):
    """Both eyes on one part, with the closed drawing the face kit starts from."""
    gap, y, rx, ry = P["eye"]
    part(r, J, "eye_r")
    for s in (-1, 1):
        r.ellipse(s * gap, y, rx, ry, "$eye", stroke="none")
        if light:
            r.circle(s * gap + rx * 0.3, y - ry * 0.35, light, "#ffffff", stroke="none")
    r.draw("closed")
    for s in (-1, 1):
        r.line([[s * gap - rx * 1.2, y], [s * gap, y + ry * 0.55], [s * gap + rx * 1.2, y]], "$eye", rx * 0.6)
    r.draw()


def smile(r, J, P, width, smooth=True):
    part(r, J, "mouth")
    y, w = P["mouth"]
    r.line([[-w, y - w * 0.22], [-w * 0.5, y + w * 0.18], [0, y + w * 0.32], [w * 0.5, y + w * 0.18],
            [w, y - w * 0.22]], "$eye", width, smooth=smooth)


def wisps(r, J, P, smooth=True):
    """Two wavy stink wisps, one each side of the tip: drawn in the smelly state only."""
    part(r, J, "prop")
    w, h = P["wisp"]
    r.draw("smelly")
    for x in WISP_X:
        y = P["tip_y"] - 4
        n = 14 if smooth else 3
        line = [(x + 5 * math.sin(2 * math.pi * i / n) if smooth else x + (5 if i % 2 else -4), y - h * i / n)
                for i in range(n + 1)]
        if smooth:  # thin at both ends, fullest in the middle
            half = [w * (0.2 + 0.3 * math.sin(math.pi * i / n)) for i in range(n + 1)]
            pts = [(px - k, py) for (px, py), k in zip(line, half)]
            pts += [(px + k, py) for (px, py), k in reversed(list(zip(line, half)))]
            r.poly(pts, "$stink", smooth=True, stroke="none")
        else:
            r.poly([(px - w / 2, py) for px, py in line] + [(px + w / 2, py) for px, py in reversed(line)], "$stink",
                   stroke="none")
    r.draw()


def draw_rounded(r, J, P):
    bx, by, brx, bry = P["base"]
    fx, fy, frx, fry = P["face"]
    part(r, J, "body")
    r.ellipse(bx, by, brx, bry, "$poo")
    inside = oval(bx, by, brx - 4, bry - 4)
    shade(r, clip(oval(fx, fy + 5, frx + 1, fry), inside))
    r.poly(crescent(bx, by, brx - 4, bry - 4, -10, 95, 8), "$poo.shade", smooth=True, stroke="none")
    part(r, J, "head")
    r.ellipse(fx, fy, frx, fry, "$poo")
    ty = P["tip_y"]
    shade(r, clip(oval(0, ty - 3, 32, 14), oval(fx, fy, frx - 4, fry - 4)))
    r.poly(crescent(fx, fy, frx - 4, fry - 4, -10, 85, 7), "$poo.shade", smooth=True, stroke="none")
    part(r, J, "tip")
    r.ellipse(0, ty - 8, 30, 15, "$poo")
    curl = [(-20, ty - 13), (-9, ty - 27), (1, ty - 38), (5, ty - 49), (14, ty - 46), (20, ty - 36), (21, ty - 24),
            (22, ty - 12), (0, ty - 5)]
    r.poly(even(spline(curl), 5), "$poo", smooth=True)
    eyes(r, J, P, 2.4)
    smile(r, J, P, 4.0)
    wisps(r, J, P)


def slab(cx, cy, rx, ry, tilt):
    """Cut-card coil: a ten-sided slab, its right end lifted by tilt px."""
    k = [(-0.74, -1), (0.72, -1), (0.94, -0.62), (1, 0.0), (0.93, 0.6), (0.7, 1), (-0.72, 1), (-0.94, 0.6), (-1, 0.05),
         (-0.94, -0.58)]
    return [(cx + rx * x, cy + ry * y - tilt * x) for x, y in k]


def draw_simple(r, J, P):
    bx, by, brx, bry = P["base"]
    fx, fy, frx, fry = P["face"]
    ty = P["tip_y"]
    base, face = slab(bx, by, brx, bry, 0), slab(fx, fy, frx, fry, 1.5)
    top = [(-31, ty - 7), (-26, ty - 16), (-12, ty - 20), (-1, ty - 30), (3, ty - 43), (15, ty - 35), (20, ty - 20),
           (30, ty - 14), (32, ty - 5), (24, ty + 5), (-24, ty + 5)]
    part(r, J, "body")
    r.poly(base, "$poo")
    _lit, dark = shade_split(base, (bx + brx, by - bry * 0.7), (bx + brx * 0.35, by + bry), least=5)
    shade(r, dark)
    shade(r, clip([(x, y + 6) for x, y in face], [(x * 0.95, by + (y - by) * 0.9) for x, y in base]))
    part(r, J, "head")
    r.poly(face, "$poo")
    _lit, dark = shade_split(face, (fx + frx, fy - fry * 0.7), (fx + frx * 0.45, fy + fry), least=5)
    shade(r, dark)
    band = [(-29, ty), (31, ty), (25, ty + 10), (-23, ty + 10)]
    shade(r, clip(band, convex(face)))
    part(r, J, "tip")
    r.poly(top, "$poo")
    r.poly([(20, ty - 20), (30, ty - 14), (32, ty - 5), (24, ty + 5), (9, ty + 5)], "$poo.shade", stroke="none")
    eyes(r, J, P, 0)
    smile(r, J, P, 3.4, smooth=False)
    wisps(r, J, P, smooth=False)


def coil(cx, cy, rx, ry, tilt):
    """Soft-serve coil: fuller at the lower left, its right end lifted by tilt px."""
    k = [(-0.55, -0.86), (0.0, -1.0), (0.58, -0.92), (0.93, -0.5), (1.0, 0.05), (0.86, 0.62), (0.5, 0.94), (0, 1.0),
         (-0.55, 0.98), (-0.9, 0.68), (-1.0, 0.12), (-0.88, -0.46)]
    return spline([(cx + rx * x, cy + ry * y - tilt * x) for x, y in k])


def draw_professional(r, J, P):
    bx, by, brx, bry = P["base"]
    fx, fy, frx, fry = P["face"]
    ty = P["tip_y"]
    base, face = coil(bx, by, brx, bry, 0), coil(fx, fy, frx, fry, 3)
    part(r, J, "body")
    r.poly(base, "$poo")
    inside = convex(coil(bx, by, brx - 1.5, bry - 1.5, 0))
    shade(r, clip([(x + 2, y + 5) for x, y in face], inside))
    r.poly(crescent(bx, by, brx - 3, bry - 2.5, -8, 84, 7), "$poo.shade", smooth=True, stroke="none")
    r.poly(crescent(bx, by, brx - 7, bry - 6, 178, 222, 4), "$poo.light", smooth=True, stroke="none")
    part(r, J, "head")
    r.poly(face, "$poo")
    top = [(-32, ty - 5), (-26, ty - 14), (-13, ty - 20), (-3, ty - 28), (2, ty - 38), (1, ty - 49), (12, ty - 44),
           (19, ty - 33), (21, ty - 23), (29, ty - 16), (33, ty - 7), (26, ty + 2), (4, ty + 6), (-22, ty + 4)]
    shade(r, clip([(x * 0.98 + 1, y + 4) for x, y in oval(0, ty - 3, 32, 10)],
                  convex(coil(fx, fy, frx - 1.5, fry - 1.5, 3))))
    r.poly(crescent(fx, fy, frx - 3, fry - 3, -8, 100, 7, rotate=-3), "$poo.shade", smooth=True, stroke="none")
    r.poly(crescent(fx, fy, frx - 6, fry - 5, 180, 222, 4, rotate=-3), "$poo.light", smooth=True, stroke="none")
    part(r, J, "tip")
    r.poly(spline(top), "$poo")
    r.poly(spline([(10, ty - 41), (17, ty - 32), (19, ty - 22), (27, ty - 15), (31, ty - 7), (25, ty), (6, ty + 4),
                   (18, ty - 6), (17, ty - 15), (11, ty - 24), (13, ty - 33)]), "$poo.shade", stroke="none")
    r.poly(ribbon(even(spline([(-23, ty - 9), (-14, ty - 15), (-4, ty - 22)], closed=False), 3, False), 3.6, 1.6),
           "$poo.light", smooth=True, stroke="none")
    eyes(r, J, P, 1.4)
    smile(r, J, P, 2.2)
    wisps(r, J, P)


COLOURS = {
    "rounded": {"poo": "#c47a35", "eye": "#33190a", "stink": "#7fbf4d", "line": "#4f2a0e"},
    "simple": {"poo": "#b97338", "eye": "#33190a", "stink": "#86b84e", "line": "#6e401b"},
    "professional": {"poo": "#975f3c", "eye": "#24140c", "stink": "#86a95c", "line": "#452a19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat overlapping blobs, a soft curled tip, catchlight eyes",
        "simple": "cut-card slabs with straight sides, a pointed tip, straight-chord shades, plain dot eyes",
        "professional": "smooth sagging coils, small oval eyes, hard shades and light gloss streaks"}


def _body(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Pile of poo", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm={"h": H_CM, "w": H_CM}, **META)
    DRAW[style](r, joints(P), P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.data["asset"]["size_cm"] = {"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0), 1)}
    r.state("plain", {"prop": {"swap": "plain"}})
    r.state("smelly", {"prop": {"swap": "smelly"}})
    return r


def build(style: str) -> Rig:
    """One style: the shared skeleton and metadata, that style's drawing, view, states, face."""
    import _faces
    r = _faces.add(_body(style), style)
    r.view("front", {})  # after the face kit, else the drawn view's own mouth gets a "front" swap
    r.data["description"] = (
        f"{style.capitalize()} pile of poo face-on: three stacked brown coils, widest at the ground, the top one ending "
        "in a curled tip (part tip, turns where it sits), a friendly face on the middle coil (part head). States plain "
        "(rest) and smelly (pale green stink wisps rise on both sides: steam emitter on the prop part). Its own face "
        f"parts (eye_r, brow_r, mouth) blink, smile and talk. {LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "pile_of_poo"),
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
        sheet.save(os.path.join(a.out, f"pile_of_poo-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
