#!/usr/bin/env python3
"""Hospital in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0), the same in every style (one rigid piece of scenery: nothing moves);
- ``PROPS``: proportions per style (wing / tower half widths and heights);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the lights-on variant.

    python scripts/dev/assets/items/hospital.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/hospital.py --style simple --save

The look in every style: a tall central block with a red cross sign over the entrance, two lower wings either side,
an entrance canopy over dark glass doors, rows of pale blue windows. Styles differ by shape language:
rounded = one soft toy hull, round window tiles, a round sign disc, round-topped door, flat;
simple = crisp stepped blocks, square windows, one straight-chord shade across the lower right;
professional = real-ratio blocks with parapets, a shaded return face on the tower, window grid with sills,
a gloss streak on the glass, a slim canopy on posts.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, soft  # noqa: E402

META = dict(id="hospital", name="hospital", emoji="1F3E5", group="travel_places",
            subgroup="place-building", tags=["hospital", "building", "clinic", "medical", "health", "city"],
            kind="place", template="object_rigid", size_cm={"h": 2400, "w": 3300, "d": 2400}, drawn="side",
            main="wall", tier=1, aliases=["clinic", "infirmary", "medical centre"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"ww": 100, "wh": 92, "tw": 40, "th": 150},
    "simple": {"ww": 100, "wh": 90, "tw": 38, "th": 148},
    "professional": {"ww": 104, "wh": 84, "tw": 36, "th": 152},
}


def joints(P):
    return {"body": (0, 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def cross(cx, cy, s, t):
    """A plus sign: arm half length s, half thickness t."""
    return [(cx - t, cy - s), (cx + t, cy - s), (cx + t, cy - t), (cx + s, cy - t), (cx + s, cy + t),
            (cx + t, cy + t), (cx + t, cy + s), (cx - t, cy + s), (cx - t, cy + t), (cx - s, cy + t),
            (cx - s, cy - t), (cx - t, cy - t)]


def big(poly, least=6.0):
    return len(poly) > 2 and min(max(p[k] for p in poly) - min(p[k] for p in poly) for k in (0, 1)) >= least


def draw_rounded(r, J, P):
    ww, wh, tw, th = P["ww"], P["wh"], P["tw"], P["th"]
    part(r, J, "body")
    hull = [(-ww, 0), (-ww, -wh), (-tw, -wh), (-tw, -th), (tw, -th), (tw, -wh), (ww, -wh), (ww, 0)]
    r.poly(soft(hull, [8, 16, 8, 16, 16, 8, 16, 8], count=72), "$wall", smooth=True)
    for side in (-1, 1):
        for cx in (side * (tw + 16), side * (ww - 19)):
            for y in (-wh + 16, -wh + 46):
                r.rrect(cx - 8, y, 16, 20, 6, "$window", stroke="none")
    for cx in (-16, 16):
        r.rrect(cx - 9, -th + 58, 18, 18, 6, "$window", stroke="none")
    r.circle(0, -th + 28, 19, "$sign", stroke="none")
    r.poly(soft(cross(0, -th + 28, 14, 5), 2, count=40), "$cross", stroke="none", smooth=True)
    r.path("M -15 0 L -15 -22 Q -15 -36 0 -36 Q 15 -36 15 -22 L 15 0 Z", "$door", stroke="none")
    r.rrect(-26, -46, 52, 10, 5, "$roof", stroke="none")


def draw_simple(r, J, P):
    ww, wh, tw, th = P["ww"], P["wh"], P["tw"], P["th"]
    part(r, J, "body")
    a, b = (-ww * 0.2, 10), (ww + 10, -th * 0.72)
    blocks = [rect(-ww, -wh, -tw + 1, 0), rect(tw - 1, -wh, ww, 0), rect(-tw, -th, tw, 0)]
    hull = [(-ww, 0), (-ww, -wh), (-tw, -wh), (-tw, -th), (tw, -th), (tw, -wh), (ww, -wh), (ww, 0)]
    r.poly(hull, "$wall")
    for blk in blocks:
        _, dark = chord_split(blk, a, b, least=6)
        if dark:
            r.poly(dark, "$wall.shade", stroke="none")
    r.rrect(-tw - 4, -th - 6, tw * 2 + 8, 8, 1.2, "$roof")
    r.rrect(-ww - 3, -wh - 6, ww - tw + 3, 8, 1.2, "$roof")
    r.rrect(tw, -wh - 6, ww - tw + 3, 8, 1.2, "$roof")
    wins = []
    for side in (-1, 1):
        for cx in (side * (tw + 18), side * (ww - 20)):
            for y in (-wh + 14, -wh + 44):
                wins.append(rect(cx - 10, y, cx + 10, y + 20))
    for cx in (-15, 15):
        wins.append(rect(cx - 9, -th + 60, cx + 9, -th + 78))
    for win in wins:
        lit, dark = chord_split(win, a, b, least=6)
        if not big(dark) or not big(lit):
            lit, dark = (win, []) if big(lit) or not dark else ([], win)
        if lit:
            r.poly(lit, "$window", stroke="none")
        if dark:
            r.poly(dark, "$window.shade", stroke="none")
    r.rrect(-19, -th + 10, 38, 38, 3, "$sign", stroke="none")
    r.poly(cross(0, -th + 29, 14, 5), "$cross", stroke="none")
    r.poly(rect(-14, -34, 14, 0), "$door", stroke="none")
    r.poly(rect(-26, -44, 26, -36), "$roof", stroke="none")


def draw_professional(r, J, P):
    ww, wh, tw, th = P["ww"], P["wh"], P["tw"], P["th"]
    face = tw * 0.62
    part(r, J, "body")
    hull = [(-ww, 0), (-ww, -wh), (-tw, -wh), (-tw, -th), (tw, -th), (tw, -wh), (ww, -wh), (ww, 0)]
    r.poly(hull, "$wall")
    r.poly(rect(face, -th, tw, -10), "$wall.shade", stroke="none")
    r.poly(rect(-ww, -10, ww, 0), "$wall.shade", stroke="none")
    r.rrect(-tw - 3, -th - 5, tw * 2 + 6, 6, 1, "$roof")
    r.rrect(-ww - 2, -wh - 5, ww - tw + 2, 6, 1, "$roof")
    r.rrect(tw, -wh - 5, ww - tw + 2, 6, 1, "$roof")
    for side in (-1, 1):
        x0, x1 = (-ww + 9, -tw - 7) if side < 0 else (tw + 7, ww - 9)
        r.poly(rect(x0, -wh + 12, x1, -wh + 30), "$window")
        r.poly(rect(x0, -wh + 40, x1, -wh + 58), "$window")
        for y in (-wh + 12, -wh + 40):
            for k in (1, 2):
                x = x0 + (x1 - x0) * k / 3
                r.poly(rect(x - 1.6, y, x + 1.6, y + 18), "$wall", stroke="none")
        r.poly([(x0 + 3, -wh + 26), (x0 + 9, -wh + 14), (x0 + 13, -wh + 14), (x0 + 6, -wh + 28)], "#ffffff",
               stroke="none")
    for y in (-th + 56, -th + 82):
        r.poly(rect(-tw + 7, y, face - 5, y + 18), "$window")
        x = (-tw + 7 + face - 5) / 2
        r.poly(rect(x - 1.6, y, x + 1.6, y + 18), "$wall", stroke="none")
    r.rrect(-20, -th + 10, 36, 36, 2.5, "$sign")
    r.poly(cross(-2, -th + 28, 13, 4.5), "$cross")
    r.poly(rect(-15, -36, 11, 0), "$door")
    r.poly(rect(-3.6, -35, -0.4, 0), "$roof", stroke="none")
    r.poly(rect(-30, -46, 26, -40), "$roof")
    for x in (-27, 23):
        r.poly(rect(x - 1.5, -40, x + 1.5, 0), "$roof")


COLOURS = {
    "rounded": {"wall": "#f4f6f9", "sign": "#ffffff", "cross": "#e8443a", "window": "#bfe3ff",
                "roof": "#9aa3ad", "door": "#4a4f5a", "line": "#2f3a48"},
    "simple": {"wall": "#eef1f5", "sign": "#ffffff", "cross": "#e8443a", "window": "#bfe3ff",
               "roof": "#9aa3ad", "door": "#4a4f5a", "line": "#4a5563"},
    "professional": {"wall": "#e9ecef", "sign": "#ffffff", "cross": "#c94a3f", "window": "#a9cbe8",
                     "roof": "#9b9ea3", "door": "#4a5868", "line": "#3d4550"},
}
LIGHTS = {
    "rounded": {"window": "#ffd23f"},
    "simple": {"window": "#ffd23f"},
    "professional": {"window": "#e2b843"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft rounded toy building with round window tiles, a round red-cross sign and a round-topped door",
        "simple": "crisp stepped blocks with square windows, a red-cross sign panel and one straight shade cut",
        "professional": "a tall central block with a shaded side face, two lower wings with window bands, a red-cross "
                        "sign and an entrance canopy on posts"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Hospital", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} hospital, front facade: {LOOK[style]}; white walls, pale blue "
                             "glass; large scenery (a backdrop or street piece); variant lights on (warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "hospital"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"hospital-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
