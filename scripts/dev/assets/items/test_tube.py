#!/usr/bin/env python3
""""test tube" (a glass test tube of green liquid) in every style (rounded, simple, professional) from one
shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the clear glass tube with its round bottom and flared lip, the main mass), liquid (the
  chemical: its drawings are the fill levels, surface level with the ground), glass (shade / gloss laid over the
  liquid), grip (drawing-less, mid tube: where a hand holds it), prop (bubbles over the mouth: a rising emitter
  drawn only in the bubbling state); the same in every style;
- ``PROPS``: per style the tube length / radius, wall inset, lip and fill levels;
- ``draw_<style>(r, F, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states half (rest) / full / low / empty / bubbling.

    python scripts/dev/assets/items/test_tube.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/test_tube.py --style simple --save

Side view leaning 40 deg like a long thin thing on its own: the open mouth up and right, the round bottom on the
ground at the lower left. Rounded = one chunky soft glass hull, a flat liquid with a soft shade band; simple =
cut-card straight sides, a faceted bottom, one straight chord along the axis; professional = slim real-ratio
tube, hard underside shade, a pale meniscus and a white gloss streak.

Rig coords: y down, ground at y 0 (r.ground()); light from the top left. Tube frame: u along the axis from the
bottom (u 0) to the mouth (u L), v across it (v > 0 = the lower-right side).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, fillet, shade_split, soft  # noqa: E402

LENGTH_CM = 15.0
META = dict(id="test_tube", name="test tube", emoji="1F9EA", group="objects", subgroup="science",
            tags=["test tube", "tube", "chemistry", "chemical", "experiment", "lab", "laboratory", "science",
                  "scientist", "liquid", "reaction", "holdable"],
            kind="object", template="object_rigid", drawn="side", main="glass", tier=1,
            aliases=["test tube", "lab tube", "chemistry tube", "experiment"])

SKELETON = {"body": (None, 0, "body"), "liquid": ("body", 1, None), "glass": ("body", 2, None),
            "grip": ("body", 3, None), "prop": ("body", 4, "prop")}

PROPS = {
    "rounded": {"tilt": 40, "L": 150, "R": 23, "i": 6, "lp": 5, "lw": 10,
                "fill": {"plain": 0.52, "full": 0.78, "low": 0.26}, "bub": 4.8},
    "simple": {"tilt": 40, "L": 156, "R": 20, "i": 5, "lp": 4.5, "lw": 9,
               "fill": {"plain": 0.52, "full": 0.78, "low": 0.26}, "bub": 4.5},
    "professional": {"tilt": 40, "L": 170, "R": 14, "i": 3, "lp": 3, "lw": 7,
                     "fill": {"plain": 0.52, "full": 0.78, "low": 0.26}, "bub": 3.6},
}

BUBBLE_EMIT = {"preset": "steam", "copies": 2, "period": 2.2, "distance": 2.4, "drift": 0.05, "grow": 0.15,
               "fade": 0.4}

COLOURS = {
    "rounded": {"glass": "#d4ecff", "liquid": "#5cc46a", "bubble": "#effff2", "line": "#1e3f66"},
    "simple": {"glass": "#d4ecff", "liquid": "#5cc46a", "bubble": "#effff2", "line": "#3a6590"},
    "professional": {"glass": "#dcebf6", "liquid": "#4e9a58", "bubble": "#eef8f0", "line": "#3a5670"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Tube frame (u, v) -> rig px, axis tilted up to the right by ``tilt`` degrees (r.ground() centres)."""

    def __init__(self, P):
        a = math.radians(P["tilt"])
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, u, v):
        return (round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2))

    def pts(self, uv):
        return [self(u, v) for u, v in uv]


def arc_uv(R, rad, n):
    """The round bottom (centre u = R on the axis): from the upper-left side (v -rad) round the end to the
    lower-right side (v +rad), n segments."""
    out = []
    for k in range(n + 1):
        t = math.radians(-90 + 180 * k / n)
        out.append((R - rad * math.cos(t), rad * math.sin(t)))
    return out


def hull_uv(P, n):
    """Tube outline: the lip at the mouth, the upper-left side down to the bottom, the bottom arc, back up the
    lower-right side to the lip."""
    L, R, lp, lw = P["L"], P["R"], P["lp"], P["lw"]
    up = [(L, -(R + lp)), (L - lw, -(R + lp)), (L - lw - lp * 1.2, -R)]
    down = [(L - lw - lp * 1.2, R), (L - lw, R + lp), (L, R + lp)]
    return up + arc_uv(R, R, n) + down


def inner_uv(P, n):
    """The inside of the glass (convex): what the liquid fills."""
    L, R, i, lw = P["L"], P["R"], P["i"], P["lw"]
    ri = R - i
    return [(L - lw * 0.4, -ri)] + arc_uv(R, ri, n) + [(L - lw * 0.4, ri)]


def liquid_pts(F, P, inner, share):
    """The liquid in rig px: the inside below a level surface through the axis point at ``share`` of the inner
    length (the surface stays level with the ground: the tube leans, the liquid does not)."""
    i = P["i"]
    u = i + (P["L"] - P["lw"] * 0.4 - i) * share
    _, y = F(u, 0)
    win = [(-2000, y), (2000, y), (2000, 2000), (-2000, 2000)]
    return clip(F.pts(inner), win), y


def part(r, F, P, pid):
    L, R = P["L"], P["R"]
    joints = {"body": (L * 0.45, 0), "liquid": (L * 0.3, 0), "glass": (L * 0.45, 0), "grip": (L * 0.55, 0),
              "prop": (L + 10, -6)}
    parent, z, std = SKELETON[pid]
    ju, jv = joints[pid]
    j = F(ju, jv)
    if pid == "prop":
        mx, my = F(L, 0)
        j = (mx, my - 14 - P["R"] * 0.3)
    return r.part(pid, list(j), parent=parent, std=std, z=z, emit=BUBBLE_EMIT if pid == "prop" else None)


def bubble_row(F, P):
    """(x, y, radius) of the bubble row over the mouth (clear of the rim by a few outline widths)."""
    L, b = P["L"], P["bub"] * 1.25
    mx, my = F(L, 0)
    y = my - 14 - P["R"] * 0.3
    return [(mx - b * 1.6, y + b * 0.3, b), (mx + b * 0.4, y - b * 0.9, b * 0.8), (mx + b * 2.0, y + b * 0.5, b * 0.65)]


def fizz(F, P, level_y):
    """(x, y, radius) of the bubbles inside the liquid (bubbling state): along the axis below the surface."""
    out = []
    R, b = P["R"], P["bub"]
    for u, v in ((0.16, -0.25), (0.28, 0.2), (0.4, -0.1)):
        x, y = F(P["L"] * u, R * v)
        if y > level_y + b * 1.6:
            out.append((x, y, b))
    return out


def add_liquid(r, F, P, inner, one):
    """The liquid part's drawings: plain = rest level, full, low, empty (nothing), bubbling (rest + fizz)."""
    for name in ("plain", "full", "low"):
        r.draw(None if name == "plain" else name)
        pts, y = liquid_pts(F, P, inner, P["fill"][name])
        one(pts, y, False)
    r.draw("bubbling")
    pts, y = liquid_pts(F, P, inner, P["fill"]["plain"])
    one(pts, y, True)
    r.draw("empty")
    r.draw()


def add_prop(r, F, P, draw_bubble):
    part(r, F, P, "prop")
    r.draw("bubbling")
    for x, y, rad in bubble_row(F, P):
        draw_bubble(x, y, rad)
    r.draw()


def draw_rounded(r, F, P):
    R, i, L = P["R"], P["i"], P["L"]
    part(r, F, P, "body")
    hull = F.pts(hull_uv(P, 12))
    r.poly(soft(hull, [3, 3, 4] + [0] * 13 + [4, 3, 3], 72), "$glass", smooth=True)
    inner = inner_uv(P, 16)
    part(r, F, P, "liquid")

    def one(pts, y, bubbling):
        if not pts:
            return
        r.poly(pts, "$liquid", stroke="none")
        band = clip(pts, F.pts([(-50, R * 0.35), (L, R * 0.35), (L, R), (-50, R)]))
        if band:
            r.poly(band, "$liquid.shade", stroke="none")
        if bubbling:
            for x, yy, rad in fizz(F, P, y):
                r.circle(x, yy, rad, "$bubble", stroke="none")
    add_liquid(r, F, P, inner, one)
    part(r, F, P, "glass")
    band = [(L * 0.62, R * 0.45), (L - P["lw"] - 6, R * 0.45), (L - P["lw"] - 6, R - i + 1.5), (L * 0.62, R - i + 1.5)]
    r.poly(soft(F.pts(band), 3, 20), "$glass.shade", smooth=True, stroke="none")
    part(r, F, P, "grip")
    add_prop(r, F, P, lambda x, y, rad: r.circle(x, y, rad, "$bubble"))


def _octo(cx, cy, rad, n=8):
    return [(round(cx + rad * math.cos(math.tau * (k + 0.5) / n), 2),
             round(cy + rad * math.sin(math.tau * (k + 0.5) / n), 2)) for k in range(n)]


def draw_simple(r, F, P):
    R, i, L = P["R"], P["i"], P["L"]
    part(r, F, P, "body")
    hull = hull_uv(P, 5)
    r.poly(F.pts(fillet(hull, [1.5, 1.5, 0] + [1.5] * 6 + [0, 1.5, 1.5], 2)), "$glass")
    inner = inner_uv(P, 5)
    part(r, F, P, "liquid")

    def one(pts, y, bubbling):
        if not pts:
            return
        r.poly(pts, "$liquid", stroke="none")
        _, dk = shade_split(pts, F(-50, R * 0.3), F(L * 2, R * 0.3), least=3)
        if dk:
            r.poly(dk, "$liquid.shade", stroke="none")
        if bubbling:
            for x, yy, rad in fizz(F, P, y):
                r.poly(_octo(x, yy, rad), "$bubble", stroke="none")
    add_liquid(r, F, P, inner, one)
    part(r, F, P, "glass")
    band = [(L * 0.6, R * 0.42), (L - P["lw"] - 5, R * 0.42), (L - P["lw"] - 5, R - i + 1), (L * 0.6, R - i + 1)]
    r.poly(F.pts(band), "$glass.shade", stroke="none")
    part(r, F, P, "grip")
    add_prop(r, F, P, lambda x, y, rad: r.poly(_octo(x, y, rad), "$bubble"))


def draw_professional(r, F, P):
    R, i, L = P["R"], P["i"], P["L"]
    part(r, F, P, "body")
    hull = hull_uv(P, 16)
    r.poly(F.pts(fillet(hull, [1, 1, 0.5] + [0] * 17 + [0.5, 1, 1], 2)), "$glass")
    shade = [(L * 0.5, R * 0.5), (L - P["lw"] - 4, R * 0.5), (L - P["lw"] - 4, R - 0.8), (L * 0.5, R - 0.8)]
    r.poly(F.pts(shade), "$glass.shade", stroke="none")
    inner = inner_uv(P, 16)
    part(r, F, P, "liquid")

    def one(pts, y, bubbling):
        if not pts:
            return
        r.poly(pts, "$liquid", stroke="none")
        band = clip(pts, F.pts([(-50, R * 0.4), (L, R * 0.4), (L, R), (-50, R)]))
        if band:
            r.poly(band, "$liquid.shade", stroke="none")
        top = clip(pts, [(-2000, y - 1), (2000, y - 1), (2000, y + 2.4), (-2000, y + 2.4)])
        if top:
            r.poly(top, "$liquid.light", stroke="none")
        if bubbling:
            for x, yy, rad in fizz(F, P, y):
                r.circle(x, yy, rad, "$bubble", stroke="none")
    add_liquid(r, F, P, inner, one)
    part(r, F, P, "glass")
    u0, u1 = L * 0.18, L * 0.78
    r.poly(F.pts(fillet([(u0, -R * 0.62), (u1, -R * 0.62), (u1, -R * 0.36), (u0, -R * 0.36)], 1.2, 2)), "#ffffff",
           stroke="none")
    part(r, F, P, "grip")
    add_prop(r, F, P, lambda x, y, rad: r.circle(x, y, rad, "$bubble"))


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky soft glass tube with a fat lip and a flat green liquid",
        "simple": "a cut-card straight tube with a faceted bottom and a straight-chord shade",
        "professional": "a slim real-ratio glass tube with a rolled lip, a meniscus, a hard shade and a gloss "
                        "streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    F = Frame(P)
    r = Rig("Test tube", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, F, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = LENGTH_CM / P["L"]
    meta = dict(META)
    meta["size_cm"] = {"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1),
                       "d": round(2 * (P["R"] + P["lp"]) * k, 1)}
    r.asset(style=style, **meta)
    r.view("side", {})
    for name, liquid, prop in (("half", "plain", "plain"), ("full", "full", "plain"), ("low", "low", "plain"),
                               ("empty", "empty", "plain"), ("bubbling", "bubbling", "bubbling")):
        r.state(name, {"liquid": {"swap": liquid}, "prop": {"swap": prop}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} glass test tube, side view leaning 40 degrees with the open mouth "
                             f"up and right: {LOOK[style]}; clear near-white glass with a faint light-blue tint, "
                             "green liquid whose surface stays level. States half (rest) / full / low / empty and "
                             "bubbling (fizz in the liquid, bubbles rising from the mouth: steam emitter on prop). "
                             + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "test_tube"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"test_tube-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
