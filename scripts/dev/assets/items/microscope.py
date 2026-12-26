#!/usr/bin/env python3
"""Microscope in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: horseshoe base + C arm, one hull) + stage (dark plate jutting forward from the arm;
  a spot a slide or a small thing sits on) + slide (pale glass on the stage) + tube (body tube, inclined, pivot
  where the arm holds it) with eyepiece (dark cap, top left) and objective (silver nose over the stage) + knob
  (focus knob on the arm) + lamp (light housing on the base under the stage) + glow (state on / focus), the same
  in every style;
- ``PROPS``: proportions per style (base, arm width, tube width, stage, knob);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states off / on / focus (+ glow) + the white colour variant.

    python scripts/dev/assets/items/microscope.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/microscope.py --style simple --save

Side view of a student light microscope facing right: the arm at the back (left) curving forward to hold the
inclined body tube, eyepiece up on the left, objective down on the right over the stage, a lamp on the base under
the stage. Rounded = chunky soft hull and a fat pill tube, flat with one soft shade band; simple = straight-sided
cut-card base, mitred arm, faceted knob, one straight-chord shade; professional = real-ratio slim arm, thin colour
edges, ring details, hard shade and a white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the drawing's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft, thick, in_px  # noqa: E402

META = dict(id="microscope", name="microscope", emoji="1F52C", group="objects", subgroup="science",
            tags=["microscope", "science", "lab", "laboratory", "biology", "lens", "magnify", "research",
                  "experiment", "school"],
            kind="object", template="object_rigid", drawn="side", main="frame", tier=1,
            aliases=["light microscope", "lab microscope"])
REAL_HEIGHT_CM = 35.0

SKELETON = {"body": (None, 0, "body"), "tube": ("body", -2, None), "eyepiece": ("tube", -3, None),
            "objective": ("tube", -3, None), "stage": ("body", 2, None), "slide": ("stage", 3, None),
            "knob": ("body", 4, None), "lamp": ("body", 1, None)}

PROPS = {
    "rounded": {"eye": (-34, -186), "obj": (24, -106), "tube": (12, 76, 15), "eyepiece": (18, 11),
                "objective": (74, 9, 6.5), "arm": [(-40, -16), (-46, -84), (-42, -128), (-20, -150)], "arm_w": 26,
                "base": (-62, 56, 22), "stage": (-50, 62, -80, 13), "slide": (6, 44, 5), "knob": (1, 14),
                "lamp": (24, 11, 22, 5)},
    "simple": {"eye": (-32, -186), "obj": (24, -106), "tube": (12, 78, 13), "eyepiece": (18, 10),
               "objective": (76, 8, 5.5), "arm": [(-40, -16), (-44, -86), (-38, -128), (-18, -148)], "arm_w": 22,
               "base": (-60, 56, 20), "stage": (-48, 60, -80, 11), "slide": (6, 42, 5), "knob": (1, 12),
               "lamp": (24, 10, 22, 4)},
    "professional": {"eye": (-30, -188), "obj": (22, -104), "tube": (14, 80, 10), "eyepiece": (18, 8),
                     "objective": (78, 6.5, 4.2), "arm": [(-36, -12), (-40, -86), (-35, -128), (-16, -148)],
                     "arm_w": 17, "base": (-58, 54, 13), "stage": (-46, 58, -80, 8), "slide": (6, 40, 3.5),
                     "knob": (1, 10), "lamp": (22, 8, 24, 3.5)},
}


def axis(P):
    (ex, ey), (ox, oy) = P["eye"], P["obj"]
    L = math.hypot(ox - ex, oy - ey)
    d = ((ox - ex) / L, (oy - ey) / L)
    n = (-d[1], d[0])
    if n[0] < 0:
        n = (-n[0], -n[1])
    return L, d, n


def at(P, u, v=0.0):
    """Tube frame -> rig px: u along the tube from the eyepiece top, v across (+ = the right / shaded side)."""
    _L, d, n = axis(P)
    ex, ey = P["eye"]
    return (round(ex + u * d[0] + v * n[0], 2), round(ey + u * d[1] + v * n[1], 2))


def joints(P):
    arm = P["arm"]
    kx, ky = arm[P["knob"][0]]
    return {"body": (0.0, -60.0), "tube": arm[-1], "eyepiece": at(P, P["eyepiece"][0]),
            "objective": at(P, P["objective"][0]), "stage": (arm[1][0], P["stage"][2] + P["stage"][3] / 2),
            "slide": ((P["slide"][0] + P["slide"][1]) / 2, P["stage"][2]), "knob": (kx, ky),
            "lamp": (P["lamp"][0], -P["base"][2]), "lens": (P["lamp"][0], -P["base"][2] - P["lamp"][2])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def tube_pts(P, u0, u1, w0, w1=None):
    w1 = w0 if w1 is None else w1
    return [at(P, u0, -w0), at(P, u1, -w1), at(P, u1, w1), at(P, u0, w0)]


def draw_rounded(r, J, P):
    x0, x1, bh = P["base"]
    part(r, J, "body")
    base = soft([(x0, 0), (x0 + 6, -bh), (x1 - 6, -bh), (x1, 0)], 9, 30)
    arm = thick(P["arm"], P["arm_w"], join="round", cap="round")
    r.poly(base, "$frame", smooth=True)
    r.poly(even(arm, 3), "$frame", smooth=True)
    r.poly(soft([(x0 + 14, -9), (x1 - 14, -9), (x1 - 16, -4), (x0 + 16, -4)], 2.5, 16), "$frame.shade",
           stroke="none")
    u0, u1, tw = P["tube"]
    part(r, J, "tube")
    r.capsule(at(P, u0 + tw * 0.6), at(P, u1 - tw * 0.4), tw, fill="$frame")
    r.poly(soft([at(P, u0 + 10, tw * 0.35), at(P, u1 - 8, tw * 0.35), at(P, u1 - 8, tw - 5), at(P, u0 + 10, tw - 5)],
                3, 18), "$frame.shade", stroke="none")
    el, ew = P["eyepiece"]
    part(r, J, "eyepiece")
    r.capsule(at(P, 4), at(P, el), ew, fill="$dark")
    ou, ow0, ow1 = P["objective"]
    part(r, J, "objective")
    r.poly(soft(tube_pts(P, ou - 6, axis(P)[0], ow0, ow1), 4, 20), "$metal", smooth=True)
    sx0, sx1, sy, st = P["stage"]
    part(r, J, "stage")
    r.rrect(sx0, sy, sx1 - sx0, st, st / 2, "$dark")
    gx0, gx1, gt = P["slide"]
    part(r, J, "slide")
    r.rrect(gx0, sy - gt, gx1 - gx0, gt + 2, 2, "$glass")
    ki, kr = P["knob"]
    part(r, J, "knob")
    kx, ky = J["knob"]
    r.circle(kx, ky, kr, "$metal")
    r.capsule((kx, ky - kr * 0.55), (kx, ky + kr * 0.55), kr * 0.22, fill="$metal.shade", stroke="none")
    lx, lw, lh, lry = P["lamp"]
    part(r, J, "lamp")
    for name, fill in ((None, "$bulb_off"), ("on", "$bulb_on")):
        r.draw(name)
        r.rrect(lx - lw, -bh - lh, 2 * lw, lh + 4, 5, "$metal")
        r.ellipse(lx, -bh - lh + lry + 3, lw - 4, lry, fill, stroke="none")
    r.draw()


def cut(pts, c):
    return fillet(pts, c, 1)


def chord(r, pts, a, b, fill, least=4):
    _, dark = shade_split(pts, a, b, least=least)
    if dark:
        r.poly(dark, fill, stroke="none")


def draw_simple(r, J, P):
    x0, x1, bh = P["base"]
    part(r, J, "body")
    base = cut([(x0, 0), (x0 + 8, -bh), (x1 - 8, -bh), (x1, 0)], 3)
    arm = thick(P["arm"], P["arm_w"], join="mitre", cap="butt")
    r.poly(base, "$frame")
    r.poly(arm, "$frame")
    chord(r, base, (x0, -bh * 0.35), (x1, -bh * 0.55), "$frame.shade")
    u0, u1, tw = P["tube"]
    part(r, J, "tube")
    tube = cut(tube_pts(P, u0, u1, tw), 2.5)
    r.poly(tube, "$frame")
    chord(r, tube, at(P, u0 - 2, tw * 0.2), at(P, u1 + 2, tw * 0.45), "$frame.shade")
    el, ew = P["eyepiece"]
    part(r, J, "eyepiece")
    r.poly(cut(tube_pts(P, 0, el + 4, ew), 2), "$dark")
    ou, ow0, ow1 = P["objective"]
    part(r, J, "objective")
    obj = cut(tube_pts(P, ou - 6, axis(P)[0], ow0, ow1), 2)
    r.poly(obj, "$metal")
    sx0, sx1, sy, st = P["stage"]
    part(r, J, "stage")
    r.poly(cut([(sx0, sy), (sx1, sy), (sx1, sy + st), (sx0, sy + st)], 2.5), "$dark")
    gx0, gx1, gt = P["slide"]
    part(r, J, "slide")
    r.poly([(gx0, sy - gt), (gx1, sy - gt), (gx1, sy + 1), (gx0, sy + 1)], "$glass")
    ki, kr = P["knob"]
    part(r, J, "knob")
    kx, ky = J["knob"]
    knob = [(kx + kr * math.cos(math.radians(22.5 + 45 * i)), ky + kr * math.sin(math.radians(22.5 + 45 * i)))
            for i in range(8)]
    r.poly(knob, "$metal")
    chord(r, knob, (kx - kr, ky + kr * 0.2), (kx + kr, ky - kr * 0.1), "$metal.shade", least=3)
    r.poly([(kx - 2.6, ky - kr * 0.6), (kx + 2.6, ky - kr * 0.6), (kx + 2.6, ky + kr * 0.6), (kx - 2.6, ky + kr * 0.6)],
           "$dark", stroke="none")
    lx, lw, lh, lry = P["lamp"]
    part(r, J, "lamp")
    lamp = cut([(lx - lw, -bh + 3), (lx - lw, -bh - lh), (lx + lw, -bh - lh), (lx + lw, -bh + 3)], 2)
    for name, fill in ((None, "$bulb_off"), ("on", "$bulb_on")):
        r.draw(name)
        r.poly(lamp, "$metal")
        r.poly([(lx - lw + 3, -bh - lh + 3), (lx + lw - 3, -bh - lh + 3), (lx + lw - 3, -bh - lh + 3 + 2 * lry),
                (lx - lw + 3, -bh - lh + 3 + 2 * lry)], fill, stroke="none")
    r.draw()


def draw_professional(r, J, P):
    x0, x1, bh = P["base"]
    part(r, J, "body")
    base = soft([(x0, 0), (x0 + 3, -bh * 0.55), (x0 + 12, -bh), (x1 - 12, -bh), (x1 - 3, -bh * 0.55), (x1, 0)],
                3, 40)
    arm = thick(P["arm"], P["arm_w"], join="round", cap="round")
    r.poly(base, "$frame", smooth=True)
    r.poly(arm, "$frame")
    r.poly([(x0 + 4, -bh * 0.38), (x1 - 4, -bh * 0.38), (x1 - 1.5, -1.2), (x0 + 1.5, -1.2)], "$frame.shade",
           stroke="none")
    a = P["arm"]
    r.poly(thick([(a[0][0] + 4, a[0][1] - bh - 4), (a[1][0] + 4.5, a[1][1]), (a[2][0] + 4, a[2][1] + 4)], 4.5,
                 join="round"), "$frame.shade", stroke="none")
    u0, u1, tw = P["tube"]
    part(r, J, "tube")
    r.poly(soft(tube_pts(P, u0, u1, tw), 2, 40), "$frame", smooth=True)
    r.poly([at(P, u0 + 2, tw * 0.35), at(P, u1 - 2, tw * 0.35), at(P, u1 - 2, tw - 1.2), at(P, u0 + 2, tw - 1.2)],
           "$frame.shade", stroke="none")
    r.capsule(at(P, u0 + 8, -tw * 0.55), at(P, u0 + 30, -tw * 0.55), 1.5, fill="#ffffff", stroke="none")
    r.poly(tube_pts(P, u1 - 10, u1 - 4, tw + 1.5), "$metal")
    el, ew = P["eyepiece"]
    part(r, J, "eyepiece")
    r.poly(soft(tube_pts(P, 0, el + 4, ew), 1.5, 24), "$dark", smooth=True)
    r.poly(tube_pts(P, 0.5, 3.5, ew - 1), "$dark.light", stroke="none")
    ou, ow0, ow1 = P["objective"]
    part(r, J, "objective")
    L = axis(P)[0]
    r.poly(soft(tube_pts(P, ou - 6, L, ow0, ow1), 1.5, 24), "$metal", smooth=True)
    r.poly([at(P, ou, ow0 * 0.3), at(P, L - 1, ow1 * 0.3), at(P, L - 1, ow1 - 0.8), at(P, ou, ow0 - 0.8)],
           "$metal.shade", stroke="none")
    r.poly(tube_pts(P, ou + 6, ou + 9, ow0 - 0.4, ow0 - 0.7), "$band", stroke="none")
    sx0, sx1, sy, st = P["stage"]
    part(r, J, "stage")
    r.rrect(sx0, sy, sx1 - sx0, st, 1.5, "$dark")
    r.poly([(sx0 + 2, sy + st * 0.55), (sx1 - 1, sy + st * 0.55), (sx1 - 1, sy + st - 0.8), (sx0 + 2, sy + st - 0.8)],
           "$dark.shade", stroke="none")
    gx0, gx1, gt = P["slide"]
    part(r, J, "slide")
    r.poly([(gx0, sy - gt), (gx1, sy - gt), (gx1, sy + 0.5), (gx0, sy + 0.5)], "$glass")
    r.poly([((gx0 + gx1) / 2 - 4, sy - gt + 0.6), ((gx0 + gx1) / 2 + 4, sy - gt + 0.6),
            ((gx0 + gx1) / 2 + 4, sy - 0.6), ((gx0 + gx1) / 2 - 4, sy - 0.6)], "$specimen", stroke="none")
    ki, kr = P["knob"]
    part(r, J, "knob")
    kx, ky = J["knob"]
    r.circle(kx, ky, kr, "$metal")
    r.circle(kx, ky, kr * 0.45, "$metal.shade", stroke="none")
    r.capsule((kx - kr * 0.55, ky - kr * 0.5), (kx - kr * 0.1, ky - kr * 0.78), 1.3, fill="#ffffff", stroke="none")
    lx, lw, lh, lry = P["lamp"]
    part(r, J, "lamp")
    for name, fill in ((None, "$bulb_off"), ("on", "$bulb_on")):
        r.draw(name)
        r.poly(soft([(lx - lw, -bh + 2), (lx - lw + 1, -bh - lh), (lx + lw - 1, -bh - lh), (lx + lw, -bh + 2)],
                    1.5, 24), "$metal", smooth=True)
        r.poly([(lx + 1, -bh - lh + 2 * lry + 3), (lx + lw - 1.5, -bh - lh + 2 * lry + 3), (lx + lw - 1, -bh),
                (lx + 1, -bh)], "$metal.shade", stroke="none")
        r.ellipse(lx, -bh - lh + lry + 1.5, lw - 2, lry, fill, stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"frame": "#3d8bff", "metal": "#b8c4d2", "dark": "#555a63", "glass": "#bfe3ff",
                "bulb_off": "#e8eef6", "bulb_on": "#fff3a6", "line": "#143468"},
    "simple": {"frame": "#3d8bff", "metal": "#b8c4d2", "dark": "#555a63", "glass": "#bfe3ff",
               "bulb_off": "#e8eef6", "bulb_on": "#fff3a6", "line": "#235399"},
    "professional": {"frame": "#3a7cc4", "metal": "#c4cad1", "dark": "#5a5f68", "glass": "#d6ebf7",
                     "specimen": "#c94a3f", "band": "#c94a3f", "bulb_off": "#e3ecf3", "bulb_on": "#fbefb0",
                     "line": "#17324e"},
}
VARIANTS = {
    "white": {"rounded": {"frame": "#eef1f5", "line": "#3a4452"},
              "simple": {"frame": "#eef1f5", "line": "#56606e"},
              "professional": {"frame": "#eef0f3", "line": "#3a4250"}},
}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one chunky soft hull, a fat pill tube, a big round focus knob, flat with soft shade bands",
        "simple": "straight-sided cut-card base, mitred arm and block tube, an octagon knob, one chord shade",
        "professional": "slim real-ratio arm on a bevelled foot, collar and magnification band, ridged knob, "
                        "thin colour edges, hard shade and gloss streaks"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Microscope", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    dx, dy = r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    ppc = (y1 - y0) / REAL_HEIGHT_CM
    r.asset(size_cm={"h": REAL_HEIGHT_CM, "w": round((x1 - x0) / ppc, 1)})
    r.state("off", {"lamp": {"swap": "plain"}, "tube": {"y": 0}, "knob": {"rotate": 0}})
    r.state("on", {"lamp": {"swap": "on"}, "tube": {"y": 0}, "knob": {"rotate": 0}})
    r.state("focus", {"lamp": {"swap": "on"}, "tube": {"y": in_px(5)}, "knob": {"rotate": 120}})
    lx, ly = J["lens"]
    r.glow((round(lx + dx, 2), round(ly + dy, 2)), P["lamp"][1], GLOW[style], states=("on", "focus"), rays=0,
           parent="body", z=-1)
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    r.data["description"] = (
        f"{style.capitalize()} blue student light microscope, side view facing right: {LOOK[style]}. The arm at "
        "the back holds the inclined body tube (part 'tube': eyepiece up on the left, objective down over the "
        "stage); the dark stage carries a glass slide (part 'slide'; the part 'stage' is a spot small things sit "
        "on); a lamp on the base under the stage. States off (rest, lamp dark), on (lamp lit + glow; flicker "
        "wavers it) and focus (lamp lit, the tube lowered 5 px and the focus knob turned). Colour variant white.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "microscope"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"microscope-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
