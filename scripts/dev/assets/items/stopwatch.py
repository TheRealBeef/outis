#!/usr/bin/env python3
""""stopwatch" (a round hand-held stopwatch: a silver case with a white dial, a red sweep hand, a red start /
stop button on the crown stem and a lap pusher at the upper right) in every style (rounded, simple,
professional) from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: crown stem, lap pusher, case, dial, ticks; joint at the dial centre), button (the
  start / stop button on the stem, pivot at its foot: a state presses it down), hand_min (the small minute hand on
  the sub-dial, pivot at the sub-dial centre), hand_sec (the red sweep hand, pivot at the dial centre), glass
  (gloss over the hands), grip (drawing-less, case centre: where a hand holds it); the same in every style;
- ``PROPS``: per style the case radius, rim width, stem / button size, pusher angle, tick layout, sub-dial;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states running (rest) / stopped / reset: the hands turn about
  their pivots between states (stopped also holds the button pressed; reset swings the hands back to 12).

    python scripts/dev/assets/items/stopwatch.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/stopwatch.py --style simple --save

Drawn face-on (the dial is the face it is known by). Rounded = a chunky soft case with a fat button, four chunky
ticks and a soft crescent on the rim; simple = a cut-card faceted case and dial, block ticks, a straight-chord rim
shade and a faceted sub-dial; professional = real-ratio round case, twelve fine ticks, a sub-dial, a hard rim shade
and a white gloss streak on the crystal.

Rig coords: y down, ground at y 0 (the case's bottom), x 0 on the dial centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, crescent, even, fillet, shade_split, soft, in_px  # noqa: E402

HEIGHT_CM = 8.5
META = dict(id="stopwatch", name="stopwatch", emoji="23F1 FE0F", group="travel_places", subgroup="time",
            tags=["stopwatch", "timer", "time", "race", "sport", "speed", "deadline", "countdown", "seconds",
                  "holdable"],
            kind="object", template="object_rigid", drawn="side", main="metal", tier=1,
            aliases=["stopwatch", "stop watch", "timer"])

SKELETON = {"button": ("body", -1, None), "body": (None, 0, "body"), "hand_min": ("body", 1, None),
            "hand_sec": ("body", 2, None), "glass": ("body", 3, None), "grip": ("body", 4, None)}

PROPS = {
    "rounded": {"R": 62, "rim": 10, "stem": (17, 12), "button": (36, 15), "pusher": (48, 15, 14),
                "ticks": (4, 4.5, 10, 6), "sub": (0, 0), "needle": (9, 8, 5, 13, 8),
                "a_min": 30, "a_sec": 60, "press": 5},
    "simple": {"R": 62, "rim": 8, "stem": (15, 11), "button": (32, 13), "pusher": (46, 13, 13),
               "ticks": (8, 4, 9, 5), "sub": (0.45, 0.27), "needle": (7, 6.5, 3.5, 12, 6.5),
               "a_min": 40, "a_sec": 60, "press": 4},
    "professional": {"R": 62, "rim": 7, "stem": (11, 11), "button": (24, 11), "pusher": (45, 10, 11),
                     "ticks": (12, 3.5, 7, 2.6), "sub": (0.42, 0.26), "needle": (5, 4.4, 2.0, 13, 4.6),
                     "a_min": 40, "a_sec": 60, "press": 3},
}

COLOURS = {
    "rounded": {"metal": "#b8c4d2", "dial": "#fff8ec", "red": "#e8443a", "tick": "#4a4f5a", "sub": "#e3e8ee",
                "line": "#2f3a48"},
    "simple": {"metal": "#b8c4d2", "dial": "#fff8ec", "red": "#e8443a", "tick": "#4a4f5a", "sub": "#e3e8ee",
               "line": "#4c5868"},
    "professional": {"metal": "#c4cad1", "dial": "#fbfaf7", "red": "#c94a3f", "tick": "#3c424b", "sub": "#e8ebef",
                     "line": "#4a5260"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def cy(P):
    return -P["R"]


def rd(P):
    return P["R"] - P["rim"]


def polar(cx, cyy, rad, deg):
    """A point at ``rad`` from the centre, ``deg`` clockwise from 12 o'clock."""
    a = math.radians(deg)
    return (round(cx + rad * math.sin(a), 2), round(cyy - rad * math.cos(a), 2))


def rot_rect(cx, cyy, w, h, deg):
    """A w x h box centred on (cx, cy), its h axis pointing ``deg`` clockwise from 12 o'clock."""
    a = math.radians(deg)
    ux, uy = math.sin(a), -math.cos(a)
    vx, vy = math.cos(a), math.sin(a)
    pts = []
    for sw, sh in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        pts.append((round(cx + vx * sw * w / 2 + ux * sh * h / 2, 2), round(cyy + vy * sw * w / 2 + uy * sh * h / 2, 2)))
    return pts


def facet(cx, cyy, rad, n, rot=0.0):
    return [(round(cx + rad * math.cos(math.tau * k / n + rot), 2), round(cyy + rad * math.sin(math.tau * k / n + rot), 2))
            for k in range(n)]


def sub_centre(P):
    return (0.0, cy(P) + rd(P) * P["sub"][0])


def joints(P):
    sw, sh = P["stem"]
    return {"body": (0, cy(P)), "button": (0, -2 * P["R"] - sh + 1), "hand_min": sub_centre(P),
            "hand_sec": (0, cy(P)), "glass": (0, cy(P)), "grip": (0, cy(P))}


def part(r, P, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(joints(P)[pid]), parent=parent, std=std, z=z)


def needle_pts(P, deg, length, base, tip, tail):
    """A tapered hand from a short tail past the centre to its tip, pointing ``deg`` clockwise from 12."""
    c = cy(P)
    a = math.radians(deg)
    ux, uy = math.sin(a), -math.cos(a)
    vx, vy = math.cos(a), math.sin(a)
    pts = [(-tail, base * 0.45), (0, base / 2), (length, tip / 2), (length, -tip / 2), (0, -base / 2),
           (-tail, -base * 0.45)]
    return [(round(ux * s + vx * t, 2), round(c + uy * s + vy * t, 2)) for s, t in pts]


def tick_rects(P):
    n, inset, ln, w = P["ticks"]
    c, d = cy(P), rd(P)
    out = []
    for k in range(n):
        deg = 360 * k / n
        mid = d - inset - ln / 2
        x, y = polar(0, c, mid, deg)
        long_ = (k % (n // 4) == 0) if n >= 8 else True
        out.append((rot_rect(x, y, w * (1.0 if long_ else 0.8), ln * (1.0 if long_ else 0.7), deg), deg, x, y, long_))
    return out


def draw_rounded(r, P):
    R, c, d = P["R"], cy(P), rd(P)
    sw, sh = P["stem"]
    bw, bh = P["button"]
    part(r, P, "button")
    r.rrect(-bw / 2, -2 * R - sh - bh + 3, bw, bh, bh * 0.48, "$red")
    part(r, P, "body")
    pa, pw, pl = P["pusher"]
    px, py = polar(0, c, R + pl / 2 - 3, pa)
    r.poly(soft(rot_rect(px, py, pw, pl + 6, pa), 4, 24), "$metal", smooth=True)
    r.rrect(-sw / 2, -2 * R - sh, sw, sh + 8, 4, "$metal")
    r.circle(0, c, R, "$metal")
    r.poly(crescent(0, c, R - 3, R - 3, -20, 120, P["rim"] - 1), "$metal.shade", smooth=True, stroke="none")
    r.circle(0, c, d, "$dial", stroke="none")
    for pts, deg, x, y, _ in tick_rects(P):
        r.poly(soft(pts, 2.6, 16), "$tick", smooth=True, stroke="none")
    part(r, P, "hand_min")
    part(r, P, "hand_sec")
    nt, base, tip, tail, cap = P["needle"]
    r.poly(soft(needle_pts(P, P["a_sec"], d - nt, base, tip, tail), 2.2, 24), "$red", smooth=True, stroke="none")
    r.circle(0, c, cap, "$red", stroke="none")
    r.circle(0, c, cap * 0.4, "$red.shade", stroke="none")
    part(r, P, "glass")
    part(r, P, "grip")


def draw_simple(r, P):
    R, c, d = P["R"], cy(P), rd(P)
    sw, sh = P["stem"]
    bw, bh = P["button"]
    rot = math.pi / 14
    part(r, P, "button")
    r.rect(-bw / 2, -2 * R - sh - bh + 2, bw, bh, "$red", r=2.2)
    part(r, P, "body")
    pa, pw, pl = P["pusher"]
    px, py = polar(0, c, R + pl / 2 - 3, pa)
    r.poly(fillet(rot_rect(px, py, pw, pl + 6, pa), 2, 2), "$metal")
    r.rect(-sw / 2, -2 * R - sh, sw, sh + 8, "$metal", r=1.5)
    case = facet(0, c, R / math.cos(math.pi / 14), 14, rot)
    case = [(x, y) for x, y in case]
    r.poly(fillet(case, 1.5, 2), "$metal")
    _, dk = shade_split(case, (R * 0.95, c - R * 0.75), (-R * 0.55, c + R * 0.98), least=3)
    if dk:
        r.poly(dk, "$metal.shade", stroke="none")
    dial = facet(0, c, d / math.cos(math.pi / 14), 14, rot)
    r.poly(dial, "$dial", stroke="none")
    for pts, deg, x, y, _ in tick_rects(P):
        r.poly(pts, "$tick", stroke="none")
    sx, sy = sub_centre(P)
    srad = d * P["sub"][1]
    r.poly(facet(sx, sy, srad, 8, math.pi / 8), "$sub", stroke="none")
    part(r, P, "hand_min")
    a = math.radians(P["a_min"])
    r.poly([(round(sx + math.sin(a) * t * srad * 0.85 + math.cos(a) * s, 2),
             round(sy - math.cos(a) * t * srad * 0.85 + math.sin(a) * s, 2))
            for t, s in ((-0.15, -2.2), (1, -1.5), (1, 1.5), (-0.15, 2.2))], "$tick", stroke="none")
    part(r, P, "hand_sec")
    nt, base, tip, tail, cap = P["needle"]
    r.poly(needle_pts(P, P["a_sec"], d - nt, base, tip, tail), "$red", stroke="none")
    r.poly(facet(0, c, cap, 8, math.pi / 8), "$red", stroke="none")
    part(r, P, "glass")
    part(r, P, "grip")


def draw_professional(r, P):
    R, c, d = P["R"], cy(P), rd(P)
    sw, sh = P["stem"]
    bw, bh = P["button"]
    part(r, P, "button")
    r.rrect(-bw / 2, -2 * R - sh - bh + 2, bw, bh, 2.5, "$red")
    r.rect(-bw / 2 + 2.5, -2 * R - sh - bh + 4.0, bw - 5, 2.2, "$red.light", r=1.1, stroke="none")
    part(r, P, "body")
    pa, pw, pl = P["pusher"]
    px, py = polar(0, c, R + pl / 2 - 3, pa)
    r.poly(fillet(rot_rect(px, py, pw, pl + 6, pa), 1.6, 2), "$metal")
    r.rect(-sw / 2, -2 * R - sh, sw, sh + 8, "$metal", r=1.2)
    r.circle(0, c, R, "$metal")
    r.poly(crescent(0, c, R - 1.5, R - 1.5, -25, 125, P["rim"] - 1.5), "$metal.shade", stroke="none")
    r.circle(0, c, d, "$dial")
    for pts, deg, x, y, long_ in tick_rects(P):
        r.poly(pts, "$tick", stroke="none")
    sx, sy = sub_centre(P)
    srad = d * P["sub"][1]
    r.circle(sx, sy, srad, "$sub")
    for k in range(4):
        pts = rot_rect(*polar(sx, sy, srad - 3.2, 90 * k), 1.8, 4.0, 90 * k)
        r.poly(pts, "$tick", stroke="none")
    part(r, P, "hand_min")
    a = math.radians(P["a_min"])
    r.poly([(round(sx + math.sin(a) * t * srad * 0.82 + math.cos(a) * s, 2),
             round(sy - math.cos(a) * t * srad * 0.82 + math.sin(a) * s, 2))
            for t, s in ((-0.18, -1.4), (1, -0.6), (1, 0.6), (-0.18, 1.4))], "$tick", stroke="none")
    r.circle(sx, sy, 2.2, "$tick", stroke="none")
    part(r, P, "hand_sec")
    nt, base, tip, tail, cap = P["needle"]
    r.poly(needle_pts(P, P["a_sec"], d - nt, base, tip, tail), "$red", stroke="none")
    r.circle(0, c, cap, "$red", stroke="none")
    r.circle(0, c, cap * 0.42, "$tick", stroke="none")
    part(r, P, "glass")
    r.poly(crescent(0, c, R - 1.6, R - 1.6, 200, 255, P["rim"] - 3.2), "#ffffff", stroke="none")
    r.poly(crescent(0, c, d - 4, d - 4, 210, 250, 3.4), "$sub", stroke="none")
    part(r, P, "grip")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky soft silver case with a fat red button, a cream dial with four chunky ticks",
        "simple": "a cut-card faceted silver case and dial with block ticks, a faceted sub-dial and a straight-chord "
                  "shade",
        "professional": "a real-ratio silver case with twelve fine ticks, a sub-dial, a hard rim shade and a white "
                        "gloss streak on the crystal"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Stopwatch", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = HEIGHT_CM / (y1 - y0)
    meta = dict(META)
    meta["size_cm"] = {"h": HEIGHT_CM, "w": round((x1 - x0) * k, 1), "d": 1.8}
    r.asset(style=style, **meta)
    r.view("side", {})
    a_s, a_m = P["a_sec"], P["a_min"]
    r.state("running", {"hand_sec": {"rotate": 0}, "hand_min": {"rotate": 0}, "button": {"y": 0}})
    r.state("stopped", {"hand_sec": {"rotate": 150}, "hand_min": {"rotate": 60}, "button": {"y": in_px(P["press"])}})
    r.state("reset", {"hand_sec": {"rotate": -a_s}, "hand_min": {"rotate": -a_m}, "button": {"y": 0}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} hand-held stopwatch: {LOOK[style]}; a red sweep hand and a red "
                             "start / stop button on the crown stem, a lap pusher at the upper right. States running "
                             "(rest: sweep hand at 2 o'clock) / stopped (button held pressed, hand moved on to 7) / "
                             "reset (hands swing back to 12): the hands turn about their pivots between states. "
                             + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "stopwatch"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"stopwatch-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
