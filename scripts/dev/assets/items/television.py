#!/usr/bin/env python3
""""television" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: wood cabinet + control panel + grille) + screen (std screen: the picture / dark glass)
  + dial (the channel knob, turns between states) + antenna (rabbit ears) + feet, the same in every style;
- ``PROPS``: proportions per style (cabinet, screen share, corner radius, antenna, feet);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded soft toy hull, simple straight-sided card with
  chord shades, professional real-ratio cabinet with a gloss streak);
- ``build(style)``: skeleton + drawing + metadata + the front view + states (on = picture + screen glow, off = dark
  glass, the dial turned back).

    python scripts/dev/assets/items/television.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/television.py --style simple --save

Drawn front (items table): a retro set, screen to the viewer, the right edge showing a little (the far side, in the
shade tone). Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, ellipse_points, fillet, shade_split  # noqa: E402

CAB_CM = 44
META = dict(id="television", name="television", emoji="1F4FA", group="objects", subgroup="light & video",
            tags=["television", "tv", "screen", "video", "retro", "broadcast", "watch", "telly", "set"],
            kind="object", template="object_rigid", drawn="front", main="case", tier=1,
            aliases=["tv", "telly", "tv set"])

SKELETON = {"body": (None, 0, "body"), "feet": ("body", -2, None), "antenna": ("body", -1, None),
            "screen": ("body", 2, "screen"), "dial": ("body", 3, None)}

PROPS = {
    "rounded": {"W": 168, "CH": 116, "e": 7, "rr": 22, "m": 13, "SW": 0.66, "sr": 22, "FH": 10, "AH": 50,
                "AS": 50, "rod": 3.2, "tip": 6.5, "base": 22},
    "simple": {"W": 172, "CH": 112, "e": 6, "rr": 9, "m": 11, "SW": 0.67, "sr": 12, "FH": 10, "AH": 54,
               "AS": 54, "rod": 2.6, "tip": 5.5, "base": 20},
    "professional": {"W": 176, "CH": 110, "e": 5, "rr": 6, "m": 9, "SW": 0.69, "sr": 9, "FH": 8, "AH": 58,
                     "AS": 58, "rod": 1.7, "tip": 3.6, "base": 18},
}


def cab_box(P):
    x0 = -(P["W"] + P["e"]) / 2
    y1 = -P["FH"]
    return x0, y1 - P["CH"], x0 + P["W"], y1


def screen_box(P):
    x0, y0, x1, y1 = cab_box(P)
    m = P["m"]
    return x0 + m, y0 + m, x0 + P["W"] * P["SW"], y1 - m


def panel_box(P):
    """The control panel right of the screen."""
    x0, y0, x1, y1 = cab_box(P)
    sx0, sy0, sx1, sy1 = screen_box(P)
    return sx1 + P["m"] * 0.8, sy0, x1 - P["m"], sy1


def knobs(P):
    """Dial (channel knob, its own part) and volume knob centres + radius."""
    px0, py0, px1, py1 = panel_box(P)
    cx, ph = (px0 + px1) / 2, py1 - py0
    rk = min(px1 - px0, ph) * 0.27
    return (cx, py0 + ph * 0.2), (cx, py0 + ph * 0.47), rk


def grille(P):
    """Speaker slots in the panel's lower part."""
    px0, py0, px1, py1 = panel_box(P)
    ph = py1 - py0
    top, bot = py0 + ph * 0.64, py1 - ph * 0.06
    n = 3
    step = (bot - top) / n
    return [(px0 + 5, top + i * step, px1 - 5, top + i * step + step * 0.6) for i in range(n)]


def antenna_pts(P):
    """Base centre (on the cabinet top) and the two rod ends."""
    x0, y0, x1, y1 = cab_box(P)
    bx = (x0 + x1) / 2 - 6
    base = (bx, y0)
    a = (bx - P["AS"], y0 - P["AH"])
    b = (bx + P["AS"] * 0.82, y0 - P["AH"] * 1.06)
    return base, a, b


def joints(P):
    x0, y0, x1, y1 = cab_box(P)
    (dx, dy), _, _ = knobs(P)
    sx0, sy0, sx1, sy1 = screen_box(P)
    base, _, _ = antenna_pts(P)
    return {"body": (0.0, (y0 + y1) / 2), "feet": (0.0, -P["FH"] / 2), "antenna": base,
            "screen": ((sx0 + sx1) / 2, (sy0 + sy1) / 2), "dial": (dx, dy)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def rbox(x0, y0, x1, y1, rad, n=4):
    return fillet(box(x0, y0, x1, y1), rad, n)


def picture(P, glass):
    """The picture inside ``glass`` (convex): sky (the glass), a hill, a far hill, a sun: (points, slot) list."""
    sx0, sy0, sx1, sy1 = screen_box(P)
    w, h = sx1 - sx0, sy1 - sy0
    far = clip(ellipse_points(sx0 + w * 0.78, sy1 + h * 0.08, w * 0.5, h * 0.42, 40), glass)
    near = clip(ellipse_points(sx0 + w * 0.22, sy1 + h * 0.16, w * 0.62, h * 0.48, 40), glass)
    sun = clip(ellipse_points(sx0 + w * 0.72, sy0 + h * 0.3, h * 0.14, h * 0.14, 24), glass)
    return [(sun, "$sun"), (far, "$hill.shade"), (near, "$hill")]


def legs(P):
    """Two short feet under the cabinet: (x0, x1) each."""
    x0, _, x1, _ = cab_box(P)
    cx, half = (x0 + x1) / 2, P["W"] * 0.33
    fw = P["W"] * 0.09
    return [(cx - half - fw / 2, cx - half + fw / 2), (cx + half - fw / 2, cx + half + fw / 2)]


def draw_rounded(r, J, P):
    x0, y0, x1, y1 = cab_box(P)
    e, rr = P["e"], P["rr"]
    part(r, J, "feet")
    for f0, f1 in legs(P):
        r.ellipse((f0 + f1) / 2, -P["FH"] * 0.6, (f1 - f0) / 2 + 2, P["FH"] * 0.6, "$foot")
    part(r, J, "antenna")
    base, a, b = antenna_pts(P)
    for end in (a, b):
        r.capsule([base[0] + (8 if end is b else -8), base[1] - 6], end, P["rod"], fill="$metal")
        r.circle(end[0], end[1], P["tip"], "$metal")
    r.ellipse(base[0], base[1] - 1, P["base"], P["base"] * 0.55, "$foot")
    part(r, J, "body")
    r.rrect(x0, y0, x1 + e - x0, y1 - y0, rr, "$case.shade")
    r.rrect(x0, y0, x1 - x0, y1 - y0, rr, "$case", stroke="none")
    px0, py0, px1, py1 = panel_box(P)
    r.rrect(px0, py0, px1 - px0, py1 - py0, 9, "$panel", stroke="none")
    _, (vx, vy), rk = knobs(P)
    r.circle(vx, vy, rk, "$knob", stroke="none")
    for g0, g1, g2, g3 in grille(P):
        r.rrect(g0, g1, g2 - g0, g3 - g1, (g3 - g1) / 2, "$knob", stroke="none")
    sx0, sy0, sx1, sy1 = screen_box(P)
    r.rrect(sx0, sy0, sx1 - sx0, sy1 - sy0, P["sr"], "$bezel", stroke="none")
    part(r, J, "screen")
    g = 4.5
    glass = rbox(sx0 + g, sy0 + g, sx1 - g, sy1 - g, P["sr"] - g, 6)
    r.poly(glass, "$sky", stroke="none")
    for pts, fill in picture(P, glass):
        if pts:
            r.poly(pts, fill, stroke="none")
    r.draw("off")
    r.poly(glass, "$glass", stroke="none")
    r.draw()
    part(r, J, "dial")
    (dx, dy), _, rk = knobs(P)
    r.circle(dx, dy, rk, "$knob", stroke="none")
    r.capsule([dx, dy], [dx, dy - rk * 0.72], 2.6, fill="$panel", stroke="none")


def chorded(r, pts, fill, a, b):
    """A stroke-none fill with its lower-right chord piece in the fill's shade tone."""
    r.poly(pts, fill, stroke="none")
    _, dark = shade_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, fill + ".shade", stroke="none")


def draw_simple(r, J, P):
    x0, y0, x1, y1 = cab_box(P)
    e, rr = P["e"], P["rr"]
    part(r, J, "feet")
    for f0, f1 in legs(P):
        r.poly(fillet([[f0, -P["FH"] - 2], [f1, -P["FH"] - 2], [f1 - 2, 0], [f0 + 2, 0]], 1.5, 2), "$foot")
    part(r, J, "antenna")
    base, a, b = antenna_pts(P)
    for end, off in ((a, -7), (b, 7)):
        sx, sy = base[0] + off, base[1] - 5
        dx, dy = end[0] - sx, end[1] - sy
        ln = (dx * dx + dy * dy) ** 0.5
        nx, ny = -dy / ln * P["rod"], dx / ln * P["rod"]
        r.poly([[sx + nx, sy + ny], [end[0] + nx, end[1] + ny], [end[0] - nx, end[1] - ny], [sx - nx, sy - ny]],
               "$metal")
        t = P["tip"]
        r.poly([[end[0] + t * c, end[1] + t * s] for c, s in ((1, 0), (0.5, -0.87), (-0.5, -0.87), (-1, 0),
                                                               (-0.5, 0.87), (0.5, 0.87))], "$metal")
    bw = P["base"]
    r.poly(fillet([[base[0] - bw * 0.7, base[1] - bw * 0.5], [base[0] + bw * 0.7, base[1] - bw * 0.5],
                   [base[0] + bw, base[1] + 3], [base[0] - bw, base[1] + 3]], 2, 2), "$foot")
    part(r, J, "body")
    r.poly(rbox(x0, y0, x1 + e, y1, rr, 3), "$case.shade")
    face = rbox(x0, y0, x1, y1, rr, 3)
    chorded(r, face, "$case", (x0 + P["W"] * 0.4, y1 + 1), (x1 + 1, y0 + P["CH"] * 0.4))
    px0, py0, px1, py1 = panel_box(P)
    panel = rbox(px0, py0, px1, py1, 3, 2)
    chorded(r, panel, "$panel", (px0 - 1, py1 - (py1 - py0) * 0.18), (px1 + 1, py1 - (py1 - py0) * 0.42))
    _, (vx, vy), rk = knobs(P)
    r.circle(vx, vy, rk, "$knob", stroke="none")
    for g0, g1, g2, g3 in grille(P):
        r.poly(box(g0, g1, g2, g3), "$knob", stroke="none")
    sx0, sy0, sx1, sy1 = screen_box(P)
    r.poly(rbox(sx0, sy0, sx1, sy1, P["sr"], 3), "$bezel", stroke="none")
    part(r, J, "screen")
    g = 4
    glass = rbox(sx0 + g, sy0 + g, sx1 - g, sy1 - g, P["sr"] - g, 3)
    ca, cb = (sx0 + (sx1 - sx0) * 0.45, sy1 + 1), (sx1 + 1, sy0 + (sy1 - sy0) * 0.35)
    chorded(r, glass, "$sky", ca, cb)
    for pts, fill in picture(P, glass):
        if pts:
            if fill.endswith(".shade"):
                r.poly(pts, fill, stroke="none")
            else:
                chorded(r, pts, fill, ca, cb)
    r.draw("off")
    chorded(r, glass, "$glass", ca, cb)
    r.draw()
    part(r, J, "dial")
    (dx, dy), _, rk = knobs(P)
    r.circle(dx, dy, rk, "$knob", stroke="none")
    r.poly(box(dx - 2.5, dy - rk * 0.8, dx + 2.5, dy), "$panel", stroke="none")


def gloss(sx0, sy0, k=1.0):
    """One slim diagonal gloss streak across the glass's top-left corner."""
    return [[sx0 + 6 * k, sy0 + 22 * k], [sx0 + 22 * k, sy0 + 6 * k], [sx0 + 29 * k, sy0 + 6 * k],
            [sx0 + 6 * k, sy0 + 29 * k]]


def draw_professional(r, J, P):
    x0, y0, x1, y1 = cab_box(P)
    e, rr = P["e"], P["rr"]
    part(r, J, "feet")
    for f0, f1 in legs(P):
        r.poly(fillet([[f0, -P["FH"] - 2], [f1, -P["FH"] - 2], [f1 - 1.5, 0], [f0 + 1.5, 0]], 1.2, 2), "$foot")
    part(r, J, "antenna")
    base, a, b = antenna_pts(P)
    for end, off in ((a, -6), (b, 6)):
        sx, sy = base[0] + off, base[1] - 5
        r.capsule([sx, sy], end, P["rod"] + 0.6, P["rod"], fill="$metal", stroke="none")
        r.circle(end[0], end[1], P["tip"], "$metal", stroke="none")
    bw = P["base"]
    r.path(f"M {base[0] - bw:.2f} {base[1] + 2:.2f} Q {base[0] - bw:.2f} {base[1] - bw * 0.6:.2f} {base[0]:.2f} "
           f"{base[1] - bw * 0.6:.2f} Q {base[0] + bw:.2f} {base[1] - bw * 0.6:.2f} {base[0] + bw:.2f} "
           f"{base[1] + 2:.2f} Z", "$foot")
    part(r, J, "body")
    r.poly(rbox(x0, y0, x1 + e, y1, rr), "$case.shade")
    r.poly(rbox(x0, y0, x1, y1, rr), "$case", stroke="none")
    r.poly(box(x0 + rr, y1 - 4, x1 - 1, y1 - 1), "$case.shade", stroke="none")
    px0, py0, px1, py1 = panel_box(P)
    r.poly(rbox(px0, py0, px1, py1, 3), "$panel")
    r.poly(box(px1 - 4, py0 + 3, px1 - 1.5, py1 - 3), "$panel.shade", stroke="none")
    _, (vx, vy), rk = knobs(P)
    r.circle(vx, vy, rk, "$knob")
    for g0, g1, g2, g3 in grille(P):
        r.poly(rbox(g0, g1, g2, g3, 1.2, 2), "$knob", stroke="none")
    sx0, sy0, sx1, sy1 = screen_box(P)
    r.poly(rbox(sx0, sy0, sx1, sy1, P["sr"]), "$bezel", stroke="none")
    part(r, J, "screen")
    g = 3.5
    glass = rbox(sx0 + g, sy0 + g, sx1 - g, sy1 - g, P["sr"] - g)
    r.poly(glass, "$sky")
    for pts, fill in picture(P, glass):
        if pts:
            r.poly(pts, fill)
    r.poly(gloss(sx0, sy0), "#ffffff", stroke="none")
    r.draw("off")
    r.poly(glass, "$glass")
    _, dark = shade_split(glass, (sx0 + (sx1 - sx0) * 0.4, sy1 + 1), (sx1 + 1, sy0 + (sy1 - sy0) * 0.3), least=3)
    if dark:
        r.poly(dark, "$glass.shade", stroke="none")
    r.poly(gloss(sx0, sy0), "$glass.light", stroke="none")
    r.draw()
    part(r, J, "dial")
    (dx, dy), _, rk = knobs(P)
    r.circle(dx, dy, rk, "$knob")
    r.poly(box(dx - 1.4, dy - rk * 0.82, dx + 1.4, dy - rk * 0.1), "$panel", stroke="none")


COLOURS = {
    "rounded": {"case": "#d4873e", "panel": "#b8c4d2", "knob": "#4a4f5a", "bezel": "#4a4f5a", "metal": "#b8c4d2",
                "foot": "#5d4037", "sky": "#8fd0ff", "hill": "#5cc46a", "sun": "#ffd23f", "glass": "#3a4a5e",
                "line": "#55300f"},
    "simple": {"case": "#c98a4b", "panel": "#b8c4d2", "knob": "#4a4f5a", "bezel": "#4a4f5a", "metal": "#b8c4d2",
               "foot": "#5d4037", "sky": "#8fc4ff", "hill": "#5cc46a", "sun": "#ffd23f", "glass": "#4a5a70",
               "line": "#7a4f26"},
    "professional": {"case": "#975f3c", "panel": "#c4cad1", "knob": "#555a63", "bezel": "#2e333b",
                     "metal": "#9b9ea3", "foot": "#555a63", "sky": "#8cc0e8", "hill": "#4e9a58", "sun": "#e2b843",
                     "glass": "#4a5868", "line": "#3c2618"},
}
GLOW = {"rounded": "#bfe3ff", "simple": "#b8dcff", "professional": "#b4d4ee"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the television: the shared skeleton and metadata, that style's drawing, the view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Television", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    bx0, by0, bx1, by1 = bounds(r.shapes())
    k = CAB_CM / P["CH"]
    meta = dict(META)
    meta["size_cm"] = {"h": round((by1 - by0) * k, 1), "w": round((bx1 - bx0) * k, 1), "d": 40}
    r.asset(style=style, **meta)
    r.view("front", {})
    r.state("on", {"screen": {"swap": "plain"}, "dial": {"rotate": 0}})
    r.state("off", {"screen": {"swap": "off"}, "dial": {"rotate": -60}})
    sx0, sy0, sx1, sy1 = screen_box(P)
    r.glow(J["screen"], (sy1 - sy0) * 0.62, GLOW[style], states=("on",), rays=0, parent="body", z=-5)
    r.data["description"] = (f"{style.capitalize()} television: a retro wood-cabinet set with rabbit-ear antenna, "
                             "seen from the front; states on (a sunny hill picture, the screen's light glowing round "
                             "the set) and off (dark glass, the channel dial turned back).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "television"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"television-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
