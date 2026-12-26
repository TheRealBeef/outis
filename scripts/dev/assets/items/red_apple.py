#!/usr/bin/env python3
"""Red apple in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) + prop (stem and leaf, sways), the same in every style;
- ``PROPS``: proportions per style (half width, height, lobe dip, stem / leaf size);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + the green colour variant.

    python scripts/dev/assets/items/red_apple.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/red_apple.py --style simple --save

Styles differ by shape language: rounded = plump ball, soft round shade, capsule stem, bean leaf, no gloss;
simple = faceted body (straight sides, V dip) with one hard shade facet, quad stem, kite leaf, darker-red ink;
professional = real apple ratio, curved hard shade + white gloss streak, slim stem, leaf with a midrib.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="red_apple", name="red apple", emoji="1F34E", group="food_drink", subgroup="food-fruit",
            tags=["apple", "fruit", "food", "red", "healthy"], kind="food", template="object_rigid",
            size_cm={"h": 10, "w": 9, "d": 9}, drawn="side", main="apple", tier=1, aliases=["apple"])

SKELETON = {"body": (None, 0), "prop": ("body", 2)}

PROPS = {
    "rounded": {"w": 58, "h": 102, "dip": 0.15, "flat": 0.92, "stem": 20, "stem_w": 12, "leaf": 34},
    "simple": {"w": 58, "h": 104, "dip": 0.13, "flat": 0.7, "stem": 26, "stem_w": 9, "leaf": 36},
    "professional": {"w": 56, "h": 104, "dip": 0.12, "flat": 0.82, "stem": 24, "stem_w": 6.5, "leaf": 36},
}
N = 72


def _raw(P, a):
    """Outline point at angle a (0 = top dip, pi / 2 = right side, pi = bottom), before normalising."""
    w, h = P["w"], P["h"]
    c = math.cos(a)
    cb = c if c >= 0 else -(abs(c) ** P["flat"])
    x = w * math.sin(a) * (1 + 0.07 * c) * (0.97 if math.sin(a) < 0 else 1)
    y = -h / 2 - h / 2 * cb
    y += P["dip"] * h * 1.6 * math.exp(-(min(a, 2 * math.pi - a) / 0.42) ** 2)
    y -= 0.035 * h * math.exp(-((a - math.pi) / 0.28) ** 2)
    return x, y


def outline_pts(P):
    """N outline points clockwise from the top dip, scaled so the shoulders reach y -h and the base sits on y 0."""
    raw = [_raw(P, 2 * math.pi * i / N) for i in range(N)]
    lo, hi = min(y for _, y in raw), max(y for _, y in raw)
    k = P["h"] / (hi - lo)
    return [(x, (y - hi) * k) for x, y in raw]


def joints(P):
    top = outline_pts(P)[0]
    return {"body": (0, 0), "prop": (top[0] + 1, top[1] + 2)}


def band(P, a0, a1, c, k, inset=0.0):
    """A crescent hugging the outline from angle a0 to a1 (fractions of a turn): the rim, then back along the rim
    pulled towards c by (1 - k) at the middle, tapering to nothing at both ends. inset moves it off the edge."""
    pts = outline_pts(P)
    idx = list(range(round(a0 * N), round(a1 * N) + 1))
    rim, inner = [], []
    n = len(idx) - 1
    for j, i in enumerate(idx):
        x, y = pts[i % N]
        dx, dy = c[0] - x, c[1] - y
        d = math.hypot(dx, dy) or 1
        x, y = x + dx / d * inset, y + dy / d * inset
        t = math.sin(math.pi * j / n)
        rim.append((x, y))
        inner.append((x + (c[0] - x) * (1 - k) * t, y + (c[1] - y) * (1 - k) * t))
    return rim + list(reversed(inner[1:-1]))


def stem(P, J, bend=0.3):
    """Tapered stem quad standing in the dip, leaning right."""
    sx, sy = J["prop"]
    L, sw = P["stem"], P["stem_w"]
    tip = (sx + L * bend, sy - L)
    return [(sx - sw / 2, sy + 3), (sx + sw / 2, sy + 3), (tip[0] + sw * 0.3, tip[1]), (tip[0] - sw * 0.3, tip[1])]


def leaf(P, J, sharp=False):
    """Leaf growing from the stem's middle, up and to the right: (points, midrib line)."""
    sx, sy = J["prop"]
    L = P["leaf"]
    ax, ay = sx + P["stem"] * 0.3 * 0.4 + 1, sy - P["stem"] * 0.4
    ang = math.radians(-24)
    ca, sa = math.cos(ang), math.sin(ang)

    def at(u, v):
        return (ax + u * L * ca - v * L * sa, ay + u * L * sa + v * L * ca)
    if sharp:
        pts = [at(0, 0), at(0.42, -0.26), at(1, 0), at(0.42, 0.2)]
    else:
        pts = [at(0, 0), at(0.25, -0.2), at(0.6, -0.24), at(1, 0), at(0.62, 0.2), at(0.25, 0.16)]
    return pts, [at(0.08, 0), at(0.5, -0.02), at(0.85, 0)]


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def chord_shade(P, a0, a1):
    """Hard straight-edged shade: the rim from angle a0 to a1 (fractions of a turn), closed by a straight chord."""
    pts = outline_pts(P)
    return [pts[i % N] for i in range(round(a0 * N), round(a1 * N) + 1)]


FACETS = (0, 5, 10, 16, 23, 30, 36, 42, 49, 56, 62, 67)


def faceted(P):
    pts = outline_pts(P)
    return [pts[i] for i in FACETS]


def draw_simple(r, J, P):
    pts = outline_pts(P)
    part(r, J, "body").poly(faceted(P), "$apple")
    r.poly([pts[i] for i in FACETS if 10 <= i <= 36], "$apple.shade", stroke="none")
    part(r, J, "prop").poly(stem(P, J), "$stem")
    r.poly(leaf(P, J, sharp=True)[0], "$leaf")


def draw_professional(r, J, P):
    w, h = P["w"], P["h"]
    part(r, J, "body").poly(outline_pts(P), "$apple", smooth=True)
    r.poly(band(P, 0.13, 0.5, (-w * 0.35, -h * 0.62), 0.76), "$apple.shade", smooth=True)
    r.ellipse(-w * 0.6, -h * 0.64, w * 0.075, h * 0.15, "#ffffff", rotate=24, stroke="none")
    part(r, J, "prop").poly(stem(P, J), "$stem")
    pts, rib = leaf(P, J)
    r.poly(pts, "$leaf", smooth=True)
    r.line(rib, "$leaf.shade", 1.5)


COLOURS = {
    "rounded": {"apple": "#e8443a", "stem": "#c98a4b", "leaf": "#5cc46a", "line": "#5d1b17"},
    "simple": {"apple": "#e8443a", "stem": "#c98a4b", "leaf": "#5cc46a", "line": "#94261f"},
    "professional": {"apple": "#c94a3f", "stem": "#975f3c", "leaf": "#4e9a58", "line": "#501d19"},
}
GREEN = {
    "rounded": {"apple": "#5cc46a", "leaf": "#3d8f4a", "line": "#254e2a"},
    "simple": {"apple": "#5cc46a", "leaf": "#3d8f4a", "line": "#2f6e38"},
    "professional": {"apple": "#4e9a58", "leaf": "#356b3c", "line": "#1f3e23"},
}
DRAW = {"rounded": None, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    if style == "rounded":
        sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
        import _rounded
        return _rounded.build("red_apple")
    P = PROPS[style]
    J = joints(P)
    r = Rig("Red apple", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "green", colours=GREEN[style])
    body = "faceted" if style == "simple" else "round"
    r.data["description"] = (f"{style.capitalize()} red apple, side view: {body} body with a top "
                             "dip, brown stem and one green leaf (sways); colour variant green.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c",
                                                  "red_apple"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"red_apple-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
