#!/usr/bin/env python3
"""Battery in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the cell's casing with its silver end caps laid on) + terminal (the plus nub on top,
  another material) + screen (the charge window: level drawings per state), the same in every style;
- ``PROPS``: proportions per style (casing, caps, terminal, window);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states full / low / empty / charging (the catalogue's
  "low battery" = state low).

    python scripts/dev/assets/items/battery.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/battery.py --style simple --save

Side view of an upright D-size cell: green casing, silver top and bottom caps, the plus terminal nub on top and a
dark charge window on the front with three level bars filling from the bottom. Rounded = one soft chunky hull with
big corners, flat with a soft shade band down the right wall; simple = a straight-sided block with small corner
cuts, one straight chord shading the lower right; professional = a real-ratio cylinder, thin colour edges between
casing and caps, a hard shade strip down the right and a white gloss streak on the left.

Rig coords: y down, ground at y 0, x 0 under the cell's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, shade_split, soft, thick  # noqa: E402

META = dict(id="battery", name="battery", emoji="1F50B", group="objects", subgroup="computer",
            tags=["battery", "cell", "power", "charge", "energy", "low battery", "charging", "electric"],
            kind="object", template="object_rigid", drawn="side", main="case", tier=1,
            aliases=["low battery", "cell", "d cell", "battery cell"])
REAL_H_CM = 6.6

SKELETON = {"body": (None, 0, "body"), "terminal": ("body", -1, None), "screen": ("body", 1, "screen")}

# casing = (half width, height); cap = (top band, bottom band) heights; term = (half width, height out of the
# casing); win = (half width, top y from the casing top, bottom y from the ground); bar gap between level bars
PROPS = {
    "rounded": {"case": (44, 132), "cap": (22, 12), "term": (16, 12), "win": (22, 44, 22), "gap": 6, "rad": 20},
    "simple": {"case": (41, 136), "cap": (20, 11), "term": (14, 11), "win": (20, 44, 22), "gap": 5, "cut": 6},
    "professional": {"case": (38, 138), "cap": (18, 10), "term": (12, 9), "win": (18, 44, 22), "gap": 4,
                     "rad": 5},
}
STATES = ("full", "low", "empty", "charging")


def joints(P):
    hw, h = P["case"]
    return {"body": (0, -h / 2), "terminal": (0, -h), "screen": (0, -(h - P["win"][1] + P["win"][2]) / 2)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def window(P):
    ww, top, bot = P["win"]
    h = P["case"][1]
    return -ww, -(h - top), ww, -bot


def bars(P, n):
    """The lowest ``n`` of three level bars inside the window (filling from the bottom)."""
    x0, y0, x1, y1 = window(P)
    g = P["gap"]
    bh = (y1 - y0 - 4 * g) / 3
    return [box(x0 + g, y1 - g - (k + 1) * bh - k * g, x1 - g, y1 - g - k * bh - k * g) for k in range(n)]


def bolt(P):
    """A lightning bolt across the window (charging)."""
    x0, y0, x1, y1 = window(P)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = (x1 - x0) * 0.42, (y1 - y0) * 0.42
    return [(cx + w * 0.35, cy - h), (cx - w * 0.75, cy + h * 0.12), (cx - w * 0.02, cy + h * 0.12),
            (cx - w * 0.35, cy + h), (cx + w * 0.75, cy - h * 0.12), (cx + w * 0.02, cy - h * 0.12)]


def plus(P, cy, s, t):
    """The plus mark (two crossing bars, one closed outline) at (0, cy), arm ``s``, bar thickness ``t``."""
    return [(-t, cy - s), (t, cy - s), (t, cy - t), (s, cy - t), (s, cy + t), (t, cy + t), (t, cy + s),
            (-t, cy + s), (-t, cy + t), (-s, cy + t), (-s, cy - t), (-t, cy - t)]


def level_drawings(r, P, frame, bar_fill, shade=None):
    """The screen part: the dark window in every drawing, bars per state (plain = full)."""
    x0, y0, x1, y1 = window(P)
    for name, n, fill in ((None, 3, "$charge"), ("low", 1, "$low"), ("empty", 0, None), ("charging", 0, None)):
        r.draw(name)
        frame(x0, y0, x1, y1)
        for b in bars(P, n):
            bar_fill(b, fill)
        if name == "charging":
            r.poly(bolt(P), "$bolt", stroke="none")
    r.draw()


def draw_rounded(r, J, P):
    hw, h = P["case"]
    ct, cb = P["cap"]
    tw, th = P["term"]
    part(r, J, "body")
    hull = soft(box(-hw, -h, hw, 0), P["rad"], 40)
    r.poly(hull, "$case", smooth=True)
    for band in (box(-hw - 2, -h - 2, hw + 2, -h + ct), box(-hw - 2, -cb, hw + 2, 2)):
        r.poly(clip(hull, band), "$metal", stroke="none")
    r.poly(clip(hull, box(hw - 16, -h + ct, hw + 2, -cb)), "$case.shade", stroke="none")
    r.poly(plus(P, -h + ct + 13, 7, 2.6), "$cream", stroke="none")
    part(r, J, "terminal")
    r.poly(soft(box(-tw, -h - th, tw, -h + 8), 6, 24), "$metal", smooth=True)
    part(r, J, "screen")
    level_drawings(r, P, lambda x0, y0, x1, y1: r.rect(x0, y0, x1 - x0, y1 - y0, "$screen", r=8, stroke="none"),
                   lambda b, fill: r.rect(b[0][0], b[0][1], b[1][0] - b[0][0], b[2][1] - b[0][1], fill, r=3,
                                          stroke="none"))


def cut_box(x0, y0, x1, y1, c):
    return [(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c), (x1 - c, y1), (x0 + c, y1), (x0, y1 - c),
            (x0, y0 + c)]


def draw_simple(r, J, P):
    hw, h = P["case"]
    ct, cb = P["cap"]
    tw, th = P["term"]
    c = P["cut"]
    part(r, J, "body")
    hull = cut_box(-hw, -h, hw, 0, c)
    r.poly(hull, "$case")
    top = clip(hull, box(-hw - 2, -h - 2, hw + 2, -h + ct))
    low = clip(hull, box(-hw - 2, -cb, hw + 2, 2))
    r.poly(top, "$metal", stroke="none")
    r.poly(low, "$metal", stroke="none")
    for face, fill, a, b in ((clip(hull, box(-hw - 2, -h + ct, hw + 2, -cb)), "$case.shade", (-hw - 4, 4),
                              (hw + 4, -h * 0.55)),
                             (top, "$metal.shade", (hw * 0.35, -h + ct + 2), (hw * 0.75, -h - 2)),
                             (low, "$metal.shade", (-hw * 0.2, 2), (hw * 0.2, -cb - 2))):
        _, dark = shade_split(face, a, b, least=5)
        if dark:
            r.poly(dark, fill, stroke="none")
    r.poly(plus(P, -h + ct + 12, 7, 2.5), "$cream", stroke="none")
    part(r, J, "terminal")
    r.poly(cut_box(-tw, -h - th, tw, -h + 4, 2), "$metal")
    part(r, J, "screen")
    level_drawings(r, P, lambda x0, y0, x1, y1: r.poly(cut_box(x0, y0, x1, y1, 3), "$screen", stroke="none"),
                   lambda bx, fill: r.poly(bx, fill, stroke="none"))


def draw_professional(r, J, P):
    hw, h = P["case"]
    ct, cb = P["cap"]
    tw, th = P["term"]
    part(r, J, "body")
    hull = soft(box(-hw, -h, hw, 0), P["rad"], 48)
    r.poly(hull, "$case", smooth=True)
    for band in (box(-hw - 2, -h - 2, hw + 2, -h + ct), box(-hw - 2, -cb, hw + 2, 2)):
        r.poly(clip(hull, band), "$metal")
        r.poly(clip(hull, box(hw - 12, band[0][1] + 0.8, hw + 2, band[2][1] - 0.8)), "$metal.shade",
               stroke="none")
    r.poly(clip(hull, box(hw - 12, -h + ct + 0.8, hw + 2, -cb - 0.8)), "$case.shade", stroke="none")
    r.capsule((-hw + 9, -h + ct + 12), (-hw + 9, -h * 0.42), 2.6, 1.1, fill="#ffffff", stroke="none")
    r.poly(plus(P, -h + ct + 12, 6, 2.0), "$cream", stroke="none")
    part(r, J, "terminal")
    r.poly(soft(box(-tw, -h - th, tw, -h + 4), 3, 28), "$metal", smooth=True)
    r.poly(box(tw * 0.35, -h - th + 1.5, tw - 1, -h), "$metal.shade", stroke="none")
    part(r, J, "screen")
    level_drawings(r, P, lambda x0, y0, x1, y1: r.rect(x0, y0, x1 - x0, y1 - y0, "$screen", r=3, stroke="none"),
                   lambda b, fill: r.rect(b[0][0], b[0][1], b[1][0] - b[0][0], b[2][1] - b[0][1], fill, r=1.5,
                                          stroke="none"))


COLOURS = {
    "rounded": {"case": "#5cc46a", "metal": "#b8c4d2", "screen": "#4a4f5a", "charge": "#c6f26a",
                "low": "#ff5a4a", "bolt": "#ffd23f", "cream": "#fff3dc", "line": "#1f4a24"},
    "simple": {"case": "#5cc46a", "metal": "#b8c4d2", "screen": "#4a4f5a", "charge": "#c6f26a",
               "low": "#ff5a4a", "bolt": "#ffd23f", "cream": "#fff3dc", "line": "#2f7a3a"},
    "professional": {"case": "#4e9a58", "metal": "#c4cad1", "screen": "#3d434c", "charge": "#a9dc6a",
                     "low": "#e0584a", "bolt": "#e2b843", "cream": "#f8efdc", "line": "#1f3d23"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft chunky hull with big corners, flat with a soft shade band down the right wall",
        "simple": "a straight-sided block with cut corners and one straight-chord shade",
        "professional": "a real-ratio cylinder with thin colour edges at the caps, a hard shade strip and a gloss "
                        "streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Battery", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    ppc = (y1 - y0) / REAL_H_CM
    r.asset(size_cm={"h": REAL_H_CM, "w": round((x1 - x0) / ppc, 1)})
    r.state("full", {"screen": {"swap": "plain"}})
    for name in STATES[1:]:
        r.state(name, {"screen": {"swap": name}})
    r.data["description"] = (
        f"{style.capitalize()} upright green battery cell (D size) with silver end caps, the plus terminal on top "
        f"and a dark charge window on the front: {LOOK[style]}. States: full (three lime level bars, rest), low "
        "(one red bar: the 'low battery' emoji), empty (dark window) and charging (a yellow bolt); 'do' a state "
        "to show the charge level change.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "battery"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"battery-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
