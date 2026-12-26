#!/usr/bin/env python3
"""Tomato in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the fruit, base on y 0) + cap_back (far sepals, behind) + prop (the stem, sways)
  + cap (near sepals, in front), the same in every style;
- ``PROPS``: proportions per style (half width, height, squareness, top dip, sepal / stem size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/tomato.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/tomato.py --style simple --save

Styles differ by shape language: rounded = plump soft squashed ball, soft star ruff, capsule stem, lower-right
shade crescent, no gloss; simple = faceted squashed ball (straight sides between corners), sharp star sepals,
quad stem, one straight-chord shade; professional = real-ratio oblate fruit with lobe creases, slim curled
sepals, hard shade band + white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="tomato", name="tomato", emoji="1F345", group="food_drink", subgroup="food-fruit",
            tags=["tomato", "fruit", "vegetable", "food", "red", "salad"], kind="food",
            template="object_rigid", drawn="side", main="tomato", tier=1)

SKELETON = {"body": (None, 0, "body"), "cap_back": ("body", -1, None), "prop": ("body", 1, "prop"),
            "cap": ("body", 2, None)}

PROPS = {
    "rounded": {"W": 64, "H": 100, "n": 2.0, "dip": 0.08, "L": 34, "stem": 17, "stem_w": 11,
                "size": {"h": 7.0, "w": 7.5}},
    "simple": {"W": 64, "H": 100, "n": 2.3, "dip": 0.06, "L": 36, "stem": 19, "stem_w": 9,
               "size": {"h": 7.0, "w": 7.5}},
    "professional": {"W": 63, "H": 98, "n": 2.15, "dip": 0.06, "L": 34, "stem": 18, "stem_w": 6,
                     "size": {"h": 7.0, "w": 7.5}},
}
N = 64


def _raw(P, t):
    """Outline point at angle t (0 = top centre, pi / 2 = right side, pi = bottom), before normalising."""
    W, H, n = P["W"], P["H"], P["n"]
    s, c = math.sin(t), math.cos(t)
    x = W * math.copysign(abs(s) ** (2 / n), s)
    y = -H / 2 - H / 2 * math.copysign(abs(c) ** (2 / n), c)
    d = min(t, 2 * math.pi - t)
    y += P["dip"] * H * math.exp(-(d / 0.36) ** 2)
    y -= 0.02 * H * math.exp(-((t - math.pi) / 0.3) ** 2)
    return x, y


def outline_pts(P, n=N):
    """n outline points clockwise from the top dip, scaled so the shoulders reach y -H and the base sits on y 0."""
    raw = [_raw(P, 2 * math.pi * i / n) for i in range(n)]
    lo, hi = min(y for _, y in raw), max(y for _, y in raw)
    k = P["H"] / (hi - lo)
    return [(x, (y - hi) * k) for x, y in raw]


def joints(P):
    top = outline_pts(P)[0]
    cy = top[1] + 1
    return {"body": (0, 0), "cap_back": (0, cy), "prop": (1, cy - 1), "cap": (0, cy)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def band(pts, i0, i1, c, k):
    """A crescent hugging the outline from point i0 to i1: the rim, then back pulled towards c by (1 - k) at the
    middle, tapering to nothing at both ends."""
    rim = [pts[i % len(pts)] for i in range(i0, i1 + 1)]
    m = len(rim) - 1
    inner = []
    for j, (x, y) in enumerate(rim):
        t = math.sin(math.pi * j / m)
        inner.append((x + (c[0] - x) * (1 - k) * t, y + (c[1] - y) * (1 - k) * t))
    return rim + list(reversed(inner[1:-1]))


def inset(pts, d):
    """Pull every point d px towards the centroid (keeps shade fills inside the ink)."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    out = []
    for x, y in pts:
        dx, dy = cx - x, cy - y
        m = math.hypot(dx, dy) or 1
        out.append((x + dx / m * d, y + dy / m * d))
    return out


def sepals(P, J, dirs, sy=0.45, base=8.0, width=0.3, full=0.45):
    """A star of sepals round the cap centre: (direction degrees, length share) per sepal, directions rising
    (0 = right, 90 = towards the viewer / down; y squashed by sy: the star lying on the fruit's top, seen from the
    side). Each sepal = shoulder, tip, shoulder; valleys at the base radius between them; the fan closes with a
    dome over the far side of the cap centre."""
    cx, cy = J["cap"]
    L = P["L"]

    def at(deg, rad, droop=0.0):
        a = math.radians(deg)
        return (cx + rad * math.cos(a), cy + rad * math.sin(a) * sy + droop)
    ds = [d for d, _ in dirs]
    gaps = [ds[i + 1] - ds[i] for i in range(len(ds) - 1)]
    gaps = [gaps[0]] + gaps + [gaps[-1]]
    pts = [at(ds[0] - gaps[0] * 0.5, base)]
    for i, (d, k) in enumerate(dirs):
        g0, g1 = gaps[i], gaps[i + 1]
        tip_droop = L * k * 0.22 * abs(math.cos(math.radians(d)))
        pts.append(at(d - g0 * width, base + L * k * full, tip_droop * 0.4))
        pts.append(at(d, L * k, tip_droop))
        pts.append(at(d + g1 * width, base + L * k * full, tip_droop * 0.4))
        pts.append(at(d + g1 * 0.5, base))
    a0, a1 = ds[-1] + gaps[-1] * 0.5, ds[0] - gaps[0] * 0.5 + 360
    for j in range(1, 6):
        pts.append(at(a0 + (a1 - a0) * j / 6, base))
    return pts


def stem(P, J, bend=0.3):
    """Tapered stem quad from the cap centre, leaning right."""
    sx, sy = J["prop"]
    L, sw = P["stem"], P["stem_w"]
    tip = (sx + L * bend, sy - L)
    return [(sx - sw / 2, sy + 6), (sx + sw / 2, sy + 6), (tip[0] + sw * 0.34, tip[1]), (tip[0] - sw * 0.34, tip[1])]


NEAR = [(0, 1.0), (55, 0.9), (125, 0.9), (180, 1.0)]
FAR = [(-135, 0.75), (-90, 0.6), (-45, 0.75)]


def draw_rounded(r, J, P):
    W, H = P["W"], P["H"]
    pts = outline_pts(P)
    part(r, J, "body").poly(pts, "$tomato", smooth=True)
    r.poly(band(inset(pts, 3.5), 9, 31, (-W * 0.3, -H * 0.62), 0.76), "$tomato.shade", smooth=True,
           stroke="none")
    part(r, J, "cap_back").poly(sepals(P, J, FAR, sy=0.7, base=9, width=0.36, full=0.5), "$leaf.shade",
                                smooth=True)
    sx, sy = J["prop"]
    part(r, J, "prop").capsule((sx, sy + 4), (sx + P["stem"] * 0.3, sy - P["stem"]), P["stem_w"] / 2,
                               P["stem_w"] * 0.4, "$leaf")
    part(r, J, "cap").poly(sepals(P, J, NEAR, base=12, width=0.36, full=0.55), "$leaf", smooth=True)


FACETS = (0, 5, 11, 17, 24, 29, 35, 40, 47, 53, 59)


def draw_simple(r, J, P):
    W, H = P["W"], P["H"]
    pts = outline_pts(P)
    body = [pts[i] for i in FACETS]
    part(r, J, "body").poly(body, "$tomato")
    lit, dark = chord_split(inset(body, 2.5), (-W * 0.55, -2), (W * 1.05, -H * 0.8), least=6)
    if dark:
        r.poly(dark, "$tomato.shade", stroke="none")
    part(r, J, "cap_back").poly(sepals(P, J, FAR, sy=0.7, base=8, width=0.22, full=0.4), "$leaf.shade")
    part(r, J, "prop").poly(stem(P, J), "$leaf")
    part(r, J, "cap").poly(sepals(P, J, NEAR, base=11, width=0.22, full=0.4), "$leaf")


def crease(x0, y0, x1, y1, bow, w):
    """A thin tapered crease (lobe groove) from bowing sideways by ``bow`` to, w px wide at the top: a stroke-none
    shade sliver."""
    n = 8
    left, right = [], []
    for i in range(n + 1):
        t = i / n
        x = x0 + (x1 - x0) * t + bow * math.sin(math.pi * t)
        y = y0 + (y1 - y0) * t
        h = w * (1 - t) * 0.5 + 0.3
        left.append((x - h, y))
        right.append((x + h, y))
    return left + list(reversed(right))


def draw_professional(r, J, P):
    W, H = P["W"], P["H"]
    pts = outline_pts(P, n=72)
    part(r, J, "body").poly(pts, "$tomato", smooth=True)
    r.poly(band(inset(pts, 1.5), 10, 36, (-W * 0.3, -H * 0.6), 0.72), "$tomato.shade", smooth=True, stroke="none")
    top = J["cap"][1]
    r.poly(crease(-W * 0.3, top + 5, -W * 0.46, top + H * 0.26, -W * 0.04, 3.4), "$tomato.shade", stroke="none")
    r.poly(crease(W * 0.32, top + 5, W * 0.48, top + H * 0.26, W * 0.04, 3.4), "$tomato.shade", stroke="none")
    r.ellipse(-W * 0.58, -H * 0.66, 3.4, 11.0, "#ffffff", rotate=32, stroke="none")
    part(r, J, "cap_back").poly(sepals(P, J, FAR, sy=0.7, base=7, width=0.18, full=0.5), "$leaf.shade",
                                smooth=True)
    part(r, J, "prop").poly(stem(P, J), "$leaf")
    part(r, J, "cap").poly(sepals(P, J, NEAR, base=9, width=0.18, full=0.5), "$leaf", smooth=True)


COLOURS = {
    "rounded": {"tomato": "#e8443a", "leaf": "#5cc46a", "line": "#5d1b17"},
    "simple": {"tomato": "#e8443a", "leaf": "#5cc46a", "line": "#94261f"},
    "professional": {"tomato": "#c94a3f", "leaf": "#4e9a58", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "plump soft squashed ball with a soft star ruff",
        "simple": "faceted squashed ball with sharp star sepals",
        "professional": "real-ratio oblate fruit with lobe creases, slim sepals and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Tomato", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} tomato, side view: {LOOK[style]}; "
                             "green star cap with a short stem (sways).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "tomato"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"tomato-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
