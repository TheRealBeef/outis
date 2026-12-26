#!/usr/bin/env python3
"""Dizzy in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: a curling swirl trail ending in a five-pointed star at its upper right), the same in
  every style; the built-in ``spin`` (its items-table motion) whirls it about the drawing centre, ``pulse`` /
  ``float`` / ``flicker`` fit too;
- ``PROPS``: proportions per style (spiral radii and turns, trail widths, star reach and ratio);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/dizzy.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/dizzy.py --style simple --save

A flat graphic effect, usable next to a character: attach it to the head part, point "top" (it stands on its
lowest point, y 0), with "at" for a side offset. Floating graphic: no ground shadow (items row).

Styles differ by shape language: rounded = a fat round tube swirl with a puffy soft star, flat (no shade, no
gloss); simple = a faceted swirl (straight segments, mitre corners) and a crisp cut-card star, one straight chord
shading the lower right of each; professional = a slim tapering swirl and a slim bevelled star, a hard shade
strip on the swirl's lower-right turns and a white gloss streak on the star.

Rig coords: y down, the lowest point on y 0 (r.ground()), x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, ribbon  # noqa: E402

META = dict(id="dizzy", name="dizzy", emoji="1F4AB", group="smileys_emotion", subgroup="emotion",
            tags=["dizzy", "dizziness", "seeing stars", "swirl", "star", "effect", "emotion symbol", "dazed"],
            kind="prop", template="object_rigid", drawn="side", main="star", tier=1)

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"r0": 9, "r1": 44, "turns": 1.25, "end": -135, "w0": 18, "w1": 10, "tip": 0, "step": 4,
                "R": 37, "k": 0.5, "fil_tip": 7, "fil_notch": 4, "rot": 8, "lead": 0.8},
    "simple": {"r0": 9, "r1": 46, "turns": 1.25, "end": -135, "w0": 15, "w1": 8, "tip": 0, "step": 36,
               "R": 31, "k": 0.48, "fil_tip": 2.5, "fil_notch": 0, "rot": 14, "lead": 0.55},
    "professional": {"r0": 7, "r1": 48, "turns": 1.45, "end": -135, "w0": 11, "w1": 3.5, "tip": 5, "step": 4,
                     "R": 30, "k": 0.41, "fil_tip": 1.2, "fil_notch": 0, "rot": 14, "lead": 0.5},
}
C0 = (0.0, -80.0)


def joints(P):
    return {"body": C0}


def part(r, J, pid, **kw):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z, **kw)


def spiral(P, step_deg=None):
    """Centre line from the inner end out to the star end: [(x, y, angle_deg), ...]."""
    a1 = P["end"]
    span = 360.0 * P["turns"]
    a0 = a1 - span
    if step_deg is None:
        pts, a = [], a0
        while a < a1:
            rr = P["r0"] + (P["r1"] - P["r0"]) * (a - a0) / span
            pts.append(a)
            a += math.degrees(P["step"] / max(rr, 4.0))
        pts.append(a1)
    else:
        n = max(2, int(round(span / step_deg)))
        pts = [a0 + span * i / n for i in range(n + 1)]
    out = []
    for a in pts:
        rr = P["r0"] + (P["r1"] - P["r0"]) * (a - a0) / span
        out.append((C0[0] + rr * math.cos(math.radians(a)), C0[1] + rr * math.sin(math.radians(a)), a))
    return out


def star_centre(P, sp):
    (x0, y0, _), (x1, y1, _) = sp[-2], sp[-1]
    d = math.hypot(x1 - x0, y1 - y0) or 1.0
    return x1 + (x1 - x0) / d * P["R"] * P["lead"], y1 + (y1 - y0) / d * P["R"] * P["lead"]


def star_corners(P, C, scale=1.0):
    cx, cy = C
    out = []
    for i in range(10):
        a = math.radians(-90 + P["rot"] + 36 * i)
        rr = P["R"] * scale * (1.0 if i % 2 == 0 else P["k"])
        out.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return out


def _angle(a, b, c):
    v1, v2 = (a[0] - b[0], a[1] - b[1]), (c[0] - b[0], c[1] - b[1])
    d = (v1[0] * v2[0] + v1[1] * v2[1]) / (math.hypot(*v1) * math.hypot(*v2))
    return math.acos(max(-1.0, min(1.0, d)))


def filleted(pts, radii, steps=7):
    """Polygon with each corner rounded by its radius (0 = sharp)."""
    out, n = [], len(pts)
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        rf = radii[i]
        if rf <= 0:
            out.append(b)
            continue
        ang = _angle(a, b, c)
        t = rf / math.tan(ang / 2)
        u1 = ((a[0] - b[0]) / math.dist(a, b), (a[1] - b[1]) / math.dist(a, b))
        u2 = ((c[0] - b[0]) / math.dist(c, b), (c[1] - b[1]) / math.dist(c, b))
        p1, p2 = (b[0] + u1[0] * t, b[1] + u1[1] * t), (b[0] + u2[0] * t, b[1] + u2[1] * t)
        bis = (u1[0] + u2[0], u1[1] + u2[1])
        bl, h = math.hypot(*bis), rf / math.sin(ang / 2)
        o = (b[0] + bis[0] / bl * h, b[1] + bis[1] / bl * h)
        q1, q2 = math.atan2(p1[1] - o[1], p1[0] - o[0]), math.atan2(p2[1] - o[1], p2[0] - o[0])
        da = (q2 - q1 + math.pi) % math.tau - math.pi
        out += [(o[0] + rf * math.cos(q1 + da * s / steps), o[1] + rf * math.sin(q1 + da * s / steps))
                for s in range(steps + 1)]
    return [(round(x, 2), round(y, 2)) for x, y in out]


def star_outline(P, C, scale=1.0):
    pts = star_corners(P, C, scale)
    return filleted(pts, [(P["fil_tip"] if i % 2 == 0 else P["fil_notch"]) * scale for i in range(10)])


def trail(P, step_deg=None):
    sp = spiral(P, step_deg)
    centre = [(x, y) for x, y, _ in reversed(sp)]
    sx, sy = star_centre(P, sp)
    x1, y1 = centre[0]
    centre.insert(0, (x1 + (sx - x1) * 0.6, y1 + (sy - y1) * 0.6))
    return sp, ribbon(centre, P["w0"], P["w1"], tip=P["tip"])


def draw_rounded(r, J, P):
    sp, tr = trail(P)
    part(r, J, "body").poly(even(tr, 3), "$star", smooth=True)
    x, y, _ = sp[0]
    r.circle(round(x, 2), round(y, 2), P["w1"] / 2, "$star")
    r.poly(star_outline(P, star_centre(P, sp)), "$star", smooth=True)


def draw_simple(r, J, P):
    sp, tr = trail(P, step_deg=P["step"])
    part(r, J, "body").poly(tr, "$star")
    C = star_centre(P, sp)
    star = star_outline(P, C)
    r.poly(star, "$star")
    # swirl: the chord through the spiral centre, lower left -> upper right; each run of the swirl on its
    # lower-right side is a strip of its own cut by the chord (one cut of the whole concave swirl would bridge
    # the gaps between its turns)
    a, b = (C0[0] - 70, C0[1] + 40), (C0[0] + 70, C0[1] - 40)
    side = lambda q: (b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0])
    n = len(sp)
    width = lambda i: P["w1"] + (P["w0"] - P["w1"]) * i / (n - 1)
    i = 0
    while i < n:
        if side(sp[i]) <= 0:
            i += 1
            continue
        j = i
        while j + 1 < n and side(sp[j + 1]) > 0:
            j += 1
        lo, hi = max(0, i - 1), min(n - 1, j + 1)
        seg = [(x, y) for x, y, _ in sp[lo:hi + 1]]
        strip = ribbon(seg, width(lo) * 0.999, width(hi) * 0.999)
        _, dark = chord_split(strip, a, b, least=6)
        if dark:
            r.poly(dark, "$star.shade", stroke="none")
        i = j + 1
    lit, dark = chord_split(star, (C[0] - 40, C[1] + 34), (C[0] + 50, C[1] - 16), least=6)
    if dark:
        r.poly(dark, "$star.shade", stroke="none")


def draw_professional(r, J, P):
    sp, tr = trail(P)
    part(r, J, "body").poly(tr, "$star", smooth=True)
    C = star_centre(P, sp)
    pts = star_corners(P, C)
    r.poly(star_outline(P, C), "$star")
    n = len(sp)
    run = []

    def flush(run):
        if len(run) < 4:
            return
        cen = [(x, y) for x, y, _, _ in run]
        out = []
        for (x, y, a, w) in run:
            ux, uy = math.cos(math.radians(a)), math.sin(math.radians(a))
            out.append((x + ux * w * 0.22, y + uy * w * 0.22))
        ws = [run[0][3] * 0.5, run[-1][3] * 0.5]
        r.poly(ribbon(even(out, 3, False), ws[0], ws[1]), "$star.shade", smooth=True, stroke="none")
        del cen
    for i, (x, y, a) in enumerate(sp):
        w = P["w1"] + (P["w0"] - P["w1"]) * i / (n - 1)
        am = (a % 360.0)
        if (am >= 340 or am <= 150) and i < n - 3:
            run.append((x, y, a, w))
        else:
            flush(run)
            run = []
    flush(run)
    light = (-math.cos(math.radians(45)), -math.sin(math.radians(45)))
    cx, cy = C
    for i in range(10):
        a, b = pts[i], pts[(i + 1) % 10]
        nx, ny = (b[1] - a[1]), -(b[0] - a[0])
        lit = (nx * light[0] + ny * light[1]) / math.hypot(nx, ny)
        if lit < -0.05:
            ins = [(cx + (x - cx) * 0.95, cy + (y - cy) * 0.95) for x, y in (a, b)]
            r.poly([(cx, cy), *ins], "$star.shade", stroke="none")
    tip = pts[8]
    ax, ay = cx + (tip[0] - cx) * 0.36, cy + (tip[1] - cy) * 0.36
    bx, by = cx + (tip[0] - cx) * 0.78, cy + (tip[1] - cy) * 0.78
    ux, uy = bx - ax, by - ay
    ul = math.hypot(ux, uy)
    px, py = uy / ul, -ux / ul
    g = [(ax + px * 1.4, ay + py * 1.4), (ax + ux * 0.5 + px * 4.4, ay + uy * 0.5 + py * 4.4),
         (bx + px * 0.9, by + py * 0.9), (ax + ux * 0.5 + px * 0.8, ay + uy * 0.5 + py * 0.8)]
    r.poly(g, "#ffffff", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"star": "#ffd23f", "line": "#5a3a10"},
    "simple": {"star": "#ffd23f", "line": "#94620f"},
    "professional": {"star": "#e2b843", "line": "#5f4614"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat round tube swirl ending in a puffy soft star",
        "simple": "faceted swirl and crisp cut-card star with straight-chord shades",
        "professional": "slim tapering swirl and bevelled star with a gloss streak"}


def _box(r):
    xs, ys = [], []
    for p in r.data["parts"]:
        for sh in p.get("shapes") or []:
            for q in sh.get("points") or []:
                xs.append(q[0])
                ys.append(q[1])
            if sh.get("shape") == "circle":
                xs += [sh["cx"] - sh["r"], sh["cx"] + sh["r"]]
                ys += [sh["cy"] - sh["r"], sh["cy"] + sh["r"]]
    return max(xs) - min(xs), max(ys) - min(ys)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Dizzy", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    w, h = _box(build_box("simple")) if style != "simple" else _box(r)
    r.asset(style=style, size_cm={"h": 24, "w": round(24 * w / h, 1)}, **META)
    r.data["description"] = (f"{style.capitalize()} dizzy: {LOOK[style]}. One piece (spin whirls it; pulse / "
                             "float / flicker fit). A flat effect symbol: attach it to a character's head part "
                             "(point top, 'at' for a side offset). No face, no ground shadow.")
    return r


def build_box(style: str) -> Rig:
    r = Rig("Dizzy", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, joints(PROPS[style]), PROPS[style])
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6", "dizzy"),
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
        sheet.save(os.path.join(a.out, f"dizzy-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
