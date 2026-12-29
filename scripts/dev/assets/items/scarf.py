#!/usr/bin/env python3
"""Scarf in every style (rounded, simple, professional) from one shared structure.

- ``SKELETON``: body (root: the wrap round the neck + the knot), prop (the long front end, pivot in the knot), tail
  (the short end behind it, same pivot area) and wear (drawing-less: the point at a person's collar);
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (hanging, windblown) + colour variants.

    python scripts/dev/assets/items/scarf.py [--style simple] [--out DIR] [--tag=-r1] [--save]

Drawn front, as worn: a thick wrap with its opening on top, a loose knot, two striped ends with a fringe.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, crescent, fillet, in_px, shade_split, soft  # noqa: E402

META = dict(id="scarf", name="scarf", emoji="1F9E3", group="objects", subgroup="clothing",
            tags=["scarf", "winter", "warm", "cold", "wool", "knitted", "neck", "clothing", "wearable"],
            kind="object", template="object_rigid", drawn="front", main="scarf", tier=2,
            aliases=["winter scarf", "woolly scarf", "neck scarf"])
REAL_H = 75

# part id: (parent, z, std); both ends hang behind the knot, the short one behind the long one
SKELETON = {"body": (None, 0, "body"), "prop": ("body", -1, "prop"), "tail": ("body", -2, None),
            "wear": ("body", 1, None)}

# H height; lw / lh wrap; kx / kw / kh knot centre, width, height; an end = (angle, length, width at the knot,
# width at the hem), angle > 0 leans to the viewer's left; fr fringe length; wy wear spot below the top
PROPS = {
    "rounded": {"H": 160, "lw": 112, "lh": 58, "kx": -6, "kw": 40, "kh": 46, "front": (9, 0, 34, 44),
                "back": (-19, 88, 32, 40), "fr": 15, "wy": -17, "wind": (-50, -38)},
    "simple": {"H": 164, "lw": 98, "lh": 52, "kx": -5, "kw": 34, "kh": 42, "front": (7, 0, 28, 38),
               "back": (-16, 90, 26, 34), "fr": 14, "wy": 5, "wind": (-50, -38)},
    "professional": {"H": 172, "lw": 82, "lh": 46, "kx": -4, "kw": 27, "kh": 36, "front": (5, 0, 23, 31),
                     "back": (-12, 98, 22, 29), "fr": 13, "wy": 4, "wind": (-50, -38)},
}
COLOURS = {
    "rounded": {"scarf": "#e8443a", "stripe": "#fff3dc", "line": "#5a1410"},
    "simple": {"scarf": "#e8443a", "stripe": "#fff3dc", "line": "#8a2219"},
    "professional": {"scarf": "#c94a3f", "stripe": "#f8efdc", "line": "#521d18"},
}
VARIANTS = {
    "blue": {"rounded": {"scarf": "#3d8bff", "line": "#143468"}, "simple": {"scarf": "#3d8bff", "line": "#22508f"},
             "professional": {"scarf": "#3a7cc4", "line": "#17324f"}},
    "green": {"rounded": {"scarf": "#5cc46a", "line": "#1f4a24"}, "simple": {"scarf": "#5cc46a", "line": "#2c6b36"},
              "professional": {"scarf": "#4e9a58", "line": "#1f3e23"}},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 1.15, "simple": 1.0, "professional": 0.72}


def joints(P):
    y = -P["H"] + P["lh"] * 0.72
    return {"body": (0.0, -P["H"] + P["lh"] / 2), "prop": (float(P["kx"]), y), "tail": (P["kx"] + 4.0, y),
            "wear": (0.0, -P["H"] + P["wy"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, [round(J[pid][0], 2), round(J[pid][1], 2)], parent=parent, std=std, z=z)


class End:
    """One hanging end in its own frame: u across, v down from the joint, turned by its angle."""

    def __init__(self, P, J, pid, key):
        self.ang, self.len, self.w0, self.w1 = P[key]
        self.x, self.y = J[pid]
        self.fr = P["fr"]
        a = math.radians(self.ang)
        self.c, self.s = math.cos(a), math.sin(a)
        if not self.len:  # reaches the ground line: the hem's lower corner on y 0
            self.len = (-self.y - self.w1 / 2 * abs(self.s)) / self.c

    def at(self, u, v):
        return (round(self.x + u * self.c - v * self.s, 2), round(self.y + u * self.s + v * self.c, 2))

    def pts(self, uv):
        return [self.at(u, v) for u, v in uv]

    def half(self, v):
        return (self.w0 + (self.w1 - self.w0) * max(0.0, min(1.0, v / self.len))) / 2

    def cloth(self, m=0.0):
        """The end without its fringe (m = inset at the sides)."""
        b = self.len - self.fr
        return [(-self.half(0) + m, 0), (self.half(0) - m, 0), (self.half(b) - m, b), (-self.half(b) + m, b)]

    def band(self, v0, v1, m):
        return self.pts([(-self.half(v0) + m, v0), (self.half(v0) - m, v0), (self.half(v1) - m, v1),
                         (-self.half(v1) + m, v1)])

    def outline(self, n, dip):
        """Cloth + fringe in one hull; the fringe's lower edge has n strands with notches dip deep."""
        w, L = self.half(self.len), self.len
        hem = []
        for i in range(n):
            a, b = w - 2 * w * i / n, w - 2 * w * (i + 1) / n
            t = (a - b) * 0.2
            hem += [(a - t, L), (b + t, L)]
            if i < n - 1:
                hem.append((b, L - dip))
        return self.pts([(-self.half(0), 0), (self.half(0), 0), (w, L - dip)] + hem + [(-w, L - dip)])

    def under_knot(self, P, reach, m):
        """The knot's shade on the top of the end."""
        return self.band(0, P["lh"] * 0.28 + 6 + reach, m)

    def slits(self, n, wd, top, low):
        w = self.half(self.len)
        out = []
        for i in range(1, n):
            u = -w + 2 * w * i / n
            out.append(self.pts([(u - wd / 2, self.len - self.fr + top), (u + wd / 2, self.len - self.fr + top),
                                 (u + wd / 2, self.len - low), (u - wd / 2, self.len - low)]))
        return out


def wrap_pts(P):
    """The wrap seen from the front: rim on top, full sides, a sagging lower edge."""
    T, w, h = -P["H"], P["lw"] / 2, P["lh"]
    right = [(w * 0.66, T), (w * 0.95, T + h * 0.22), (w, T + h * 0.55), (w * 0.72, T + h * 0.88), (w * 0.24, T + h)]
    return right + [(-x, y) for x, y in reversed(right)]


def knot_pts(P):
    x, w, h = P["kx"], P["kw"] / 2, P["kh"]
    y1 = -P["H"] + P["lh"] + 6
    y0 = y1 - h
    return [(x - w * 0.72, y0), (x + w * 0.86, y0 + 1), (x + w, y0 + h * 0.5), (x + w * 0.84, y1), (x - w * 0.84, y1),
            (x - w, y0 + h * 0.45)]


def wrap_stripe(P, x, wd, m):
    """A stripe right across the wrap at x (rim to lower edge, following the turn of the cloth), m inside the hull."""
    T, h, s = -P["H"], P["lh"], 1 if x > 0 else -1
    bow = [(x - 7 * s, T - 4), (x + 4 * s, T + h * 0.3), (x + 4 * s, T + h * 0.62), (x - 10 * s, T + h + 6)]
    k = P["lw"] / 2
    window = [(px * (1 - m / k), T + h / 2 + (y - T - h / 2) * (1 - 2 * m / h)) for px, y in wrap_pts(P)]
    return clip([(px - wd / 2, y) for px, y in bow] + [(px + wd / 2, y) for px, y in reversed(bow)], window)


def knot_shade(P, k, dx, m):
    """The knot's shade on the wrap beside it, kept inside the wrap."""
    T, h, w = -P["H"], P["lh"], P["lw"] / 2
    window = [(px * (1 - m / w), T + h / 2 + (y - T - h / 2) * (1 - 2 * m / h)) for px, y in wrap_pts(P)]
    return clip([(x + dx, y) for x, y in k], window)


def opening(P, ry, n=28):
    T, w = -P["H"], P["lw"] / 2
    cy = T + P["lh"] * 0.17
    return [(round(w * 0.6 * math.cos(2 * math.pi * i / n), 2), round(cy + ry * math.sin(2 * math.pi * i / n), 2))
            for i in range(n)]


def draw_rounded(r, J, P):
    for pid, key, tone in (("tail", "back", ".shade"), ("prop", "front", "")):
        part(r, J, pid)
        e = End(P, J, pid, key)
        r.poly(soft(e.outline(4, 4), 4, count=80), "$scarf" + tone, smooth=True)
        b = e.len - e.fr
        r.poly(e.band(b - 20, b - 6, 1), "$stripe" + tone, stroke="none")
        for s in e.slits(4, 4.2, 0, 3):
            r.poly(s, "$line", stroke="none", opacity=0.5)
        if not tone:
            r.poly(e.under_knot(P, 7, 2), "$scarf.shade", stroke="none")
    part(r, J, "body")
    r.poly(soft(wrap_pts(P), 18, count=60), "$scarf", smooth=True)
    r.poly(opening(P, 6), "$line", stroke="none", opacity=0.6)
    for x in (-0.66, 0.62):
        r.poly(soft(wrap_stripe(P, P["lw"] / 2 * x, 14, 2), 1.5, count=40), "$stripe", stroke="none")
    k = soft(knot_pts(P), 13, count=40)
    r.poly(knot_shade(P, k, 7, 2), "$scarf.shade", stroke="none")
    r.poly(k, "$scarf", smooth=True)
    part(r, J, "wear")


def draw_simple(r, J, P):
    for pid, key, tone in (("tail", "back", ".shade"), ("prop", "front", "")):
        part(r, J, pid)
        e = End(P, J, pid, key)
        r.poly(e.outline(4, 6), "$scarf" + tone)
        b = e.len - e.fr
        for v in (b - 13, b - 28):
            r.poly(e.band(v, v + 8, 1.5), "$stripe" + tone, stroke="none")
        if not tone:
            r.poly(e.under_knot(P, 7, 1.5), "$scarf.shade", stroke="none")
    part(r, J, "body")
    hull = fillet(wrap_pts(P), 4)
    r.poly(hull, "$scarf")
    w, T, h = P["lw"] / 2, -P["H"], P["lh"]
    _, dark = shade_split(wrap_pts(P), (w * 0.2, T + h + 1), (w + 1, T + h * 0.4), least=6)
    if dark:
        r.poly(dark, "$scarf.shade", stroke="none")
    r.poly([(-w * 0.6, T + 9), (-w * 0.44, T + 4), (w * 0.44, T + 4), (w * 0.6, T + 9), (w * 0.4, T + 15),
            (-w * 0.4, T + 15)], "$line", stroke="none")
    for x in (-0.68, 0.6):
        r.poly(wrap_stripe(P, w * x, 10, 1.5), "$stripe", stroke="none")
    k = knot_pts(P)
    r.poly(knot_shade(P, k, 7, 1.5), "$scarf.shade", stroke="none")
    r.poly(fillet(k, 3), "$scarf")
    part(r, J, "wear")


def draw_professional(r, J, P):
    for pid, key, tone in (("tail", "back", ".shade"), ("prop", "front", "")):
        part(r, J, pid)
        e = End(P, J, pid, key)
        r.poly(e.outline(6, 4), "$scarf" + tone)
        b = e.len - e.fr
        for v, d in ((b - 10, 6), (b - 20, 6), (b - 27, 3)):
            r.poly(e.band(v, v + d, 1.2), "$stripe" + tone, stroke="none")
        for s in e.slits(6, 2.2, 1, 3):
            r.poly(s, "$line", stroke="none", opacity=0.55)
        if not tone:
            h0, h1 = e.half(8), e.half(b)
            r.poly(e.pts([(h0 - 5, 8), (h0 - 1, 8), (h1 - 1, b - 28), (h1 - 6, b - 28)]), "$scarf.shade", stroke="none")
            r.poly(e.pts([(-h0 + 3, 24), (-h0 + 5.5, 24), (-h1 + 7, b - 34), (-h1 + 4.5, b - 34)]), "$scarf.light",
                   stroke="none")
            r.poly(e.under_knot(P, 4, 1), "$scarf.shade", stroke="none")
    part(r, J, "body")
    w, T, h = P["lw"] / 2, -P["H"], P["lh"]
    hull = soft(wrap_pts(P), 14, count=72)
    r.poly(hull, "$scarf", smooth=True)
    r.poly(opening(P, 5), "$line", stroke="none")
    r.poly(crescent(0, T + h * 0.5, w - 3, h * 0.44, 10, 80, 5), "$scarf.shade", stroke="none")
    for x in (-0.7, 0.62):
        r.poly(wrap_stripe(P, w * x, 6, 1), "$stripe", stroke="none")
    k = soft(knot_pts(P), 8, count=44)
    r.poly(knot_shade(P, k, 4, 1), "$scarf.shade", stroke="none")
    r.poly(k, "$scarf", smooth=True)
    r.poly([(P["kx"] - 6, T + h * 0.45), (P["kx"] - 3.5, T + h * 0.45), (P["kx"] - 4.5, T + h * 0.85),
            (P["kx"] - 6.5, T + h * 0.85)], "$scarf.light", stroke="none")
    part(r, J, "wear")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky soft wrap with a blob knot, one wide cream stripe per end and a stubby fringe",
        "simple": "a cut-card wrap with straight sides, two cream stripes per end and a zigzag fringe",
        "professional": "a wool scarf at real ratios with fine cream stripes, a soft fold and a fine fringe"}


def lift(P, J):
    """How far the root moves so the blown ends' lowest point stands on y 0."""
    low = -P["H"] + P["lh"] + 6.0
    for pid, key, turn in (("prop", "front", P["wind"][0]), ("tail", "back", P["wind"][1])):
        e = End(P, J, pid, key)
        a = math.radians(turn)
        for x, y in e.outline(3, 5):
            low = max(low, e.y + (x - e.x) * math.sin(a) + (y - e.y) * math.cos(a))
    return round(-low, 2)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Scarf", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), 1)}, **META)
    r.state("hanging", {"prop": {"rotate": 0}, "tail": {"rotate": 0}, "body": {"y": 0}})
    r.state("windblown", {"prop": {"rotate": P["wind"][0]}, "tail": {"rotate": P["wind"][1]},
                          "body": {"y": in_px(lift(P, J))}})
    for name, by in VARIANTS.items():
        r.variant("colour", name, colours=by[style])
    r.wear("spine", "top", fit=FIT[style])
    r.data["description"] = (
        f"{style.capitalize()} red knitted scarf seen from the front as worn, the wrap on top, two fringed ends "
        f"hanging from a loose knot: {LOOK[style]}; colour variants blue, green. States hanging (rest) and windblown "
        "(both ends fly out to the right); sway (default) swings the long end from the knot. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                  "scarf"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"scarf-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
