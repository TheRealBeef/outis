#!/usr/bin/env python3
""""footprints" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets). A flat ground decal: a left and a right bare-foot print pressed into
mud, lying on the ground seen from a scene's raised side angle (walking right, the depth squashed), the
right print a stride ahead and nearer. No motion, no ground shadow (it is a mark on the ground): a scene
lays it on its ground line (footsteps on a path, a beach).

- ``SKELETON``: body (root: the left / rear print) + print_r (the right / leading print), the same in every style;
- ``PROPS``: per style the sole size, toe set and stride offset;
- ``draw_<style>(r, P, T, view, pid)``: that style's own construction, the prints laid out top-down (world
  coords, toes forward) and mapped by the view transform ``T`` (one view: side, the ground decal; a top-down view
  would be 2-3 x taller than the decal, and every view keeps one height);
- ``build(style)``: skeleton + drawing + metadata + colour variants (brown mud / grey dust).

    python scripts/dev/assets/items/footprints.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/footprints.py --style simple --save

Each print is a hollow: the far (upper-left) inner wall in the shade tone, the floor lit (light falls in). Rounded = chunky soft
soles with fat round toes, flat; simple = faceted cut-card soles and toes, one straight-chord shade wall;
professional = real-ratio soles (narrow arch, round heel), toe ovals by size, a shade wall and a lit floor rim.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft, spline  # noqa: E402

META = dict(id="footprints", name="footprints", emoji="1F463", group="people_body", subgroup="person-symbol",
            tags=["footprints", "footprint", "footsteps", "tracks", "prints", "barefoot", "walk", "trail",
                  "ground decal", "mud"],
            kind="prop", template="object_rigid", drawn="side", main="print", tier=1,
            aliases=["footsteps", "foot prints", "tracks", "barefoot prints"])

SKELETON = {"body": (None, 0, "body"), "print_r": ("body", 1, None)}
VIEWS = ("side",)
SIDE_K = 0.6
SOLE_CM = 21.0

SOLE = [(2, 0), (12, -3), (17, -12), (17.5, -26), (18.5, -40), (21, -56), (24, -70), (24.5, -82), (20, -92),
        (10, -98), (-2, -100), (-14, -98), (-22, -92), (-25.5, -82), (-23.5, -70), (-16.5, -60), (-11.5, -50),
        (-10.5, -38), (-13, -26), (-16, -14), (-13.5, -4), (-6, 0)]

PROPS = {
    "rounded": {"sx": 1.25, "sy": 0.94, "dx": 44, "ahead": 60,
                "toes": [(-16, -132, 13, 14), (2, -139, 9, 9.5), (15, -134, 8, 8.5), (25, -124, 7, 7.5),
                         (30.5, -113, 6.5, 6.5)]},
    "simple": {"sx": 1.12, "sy": 0.98, "dx": 38, "ahead": 60, "chord": (0.62, 0.12),
               "toes": [(-14, -119, 10, 11.5), (2.5, -125, 6.8, 7.5), (14.5, -120, 6, 6.6), (23.5, -110, 5.4, 5.8),
                        (29, -99, 5, 5.2)]},
    "professional": {"sx": 1.0, "sy": 1.0, "dx": 41, "ahead": 56, "floor": 0.84,
                     "toes": [(-14, -116, 8.5, 10.5), (0.5, -121, 5.2, 6.4), (10.5, -118.5, 4.6, 5.6),
                              (18.5, -112, 4.2, 5), (24.5, -103, 3.8, 4.4)]},
}


def part(r, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, [0, 0], parent=parent, std=std, z=z)


def ell(cx, cy, rx, ry, n=20, start=0.0):
    return [(cx + rx * math.cos(start + 2 * math.pi * i / n), cy + ry * math.sin(start + 2 * math.pi * i / n))
            for i in range(n)]


class Prints:
    """The two prints in top-down world coords (X right, Y up = forward negative) and a view transform per view,
    grounded (lowest point on y 0, box centred on x 0) so both views stand on the ground line."""

    def __init__(self, P):
        self.P = P
        self.place = {"body": (-P["dx"], 0.0, -1), "print_r": (P["dx"], -P["ahead"], 1)}
        self.off = {}
        allpts = []
        for pid in self.place:
            allpts += self.world(pid, self.sole_base()) + [q for t in self.toes_base() for q in self.world(pid, t)]
        for view in VIEWS:
            pts = [self._raw(view, p) for p in allpts]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            self.off[view] = (-(min(xs) + max(xs)) / 2, -max(ys))

    def sole_base(self):
        return [(x * self.P["sx"], y * self.P["sy"]) for x, y in SOLE]

    def toes_base(self, n=20):
        sx, sy = self.P["sx"], self.P["sy"]
        return [ell(cx * sx, cy * sy, rx, ry, n) for cx, cy, rx, ry in self.P["toes"]]

    def world(self, pid, pts):
        """Base right-foot points -> world: the left foot mirrors (big toes on the inner side), heel centred under
        the sole's middle."""
        X, Y, side = self.place[pid]
        mid = -50 * self.P["sy"]
        return [(X + (x if side > 0 else -x), Y + y - mid) for x, y in pts]

    @staticmethod
    def _raw(view, p):
        x, y = p
        return (x, y) if view == "front" else (-y, x * SIDE_K)

    def __call__(self, view, pid, pts):
        return self.w(view, self.world(pid, pts))

    def w(self, view, pts):
        """World points -> the view's rig px."""
        dx, dy = self.off[view]
        return [(round(x + dx, 2), round(y + dy, 2)) for x, y in (self._raw(view, p) for p in pts)]


def _shift(pts, cx, cy, k, ox, oy):
    return [(cx + (x - cx) * k + ox, cy + (y - cy) * k + oy) for x, y in pts]


# ── rounded: chunky soft soles (one soft hull each), fat round toes overlapping into one lobed pad (the thick
# ink would fill narrow gaps between them); flat brown, no inner shading (only big round objects shade), no
# gloss ──

def draw_rounded(r, P, T, view, pid):
    pr = Pr(P)
    r.poly(even(T(view, pid, soft(pr.sole_base(), 7, 40)), 3), "$print", smooth=True)
    for toe in pr.toes_base(24):
        r.poly(T(view, pid, toe), "$print", smooth=True)


def draw_simple(r, P, T, view, pid):
    base = Pr(P).sole_base()
    keep = [0, 2, 3, 5, 7, 8, 10, 12, 13, 15, 17, 19, 20]
    sole = T(view, pid, fillet([base[i] for i in keep], 2.2, 2))
    r.poly(sole, "$print")
    x0, y0, x1, y1 = _box(sole)
    w, h = x1 - x0, y1 - y0
    wall, _floor = shade_split(sole, (x0 - 2, y0 + h * P["chord"][0]), (x1 + 2, y0 + h * P["chord"][1]), least=6)
    if wall:
        r.poly(wall, "$print.shade", stroke="none")
    for cx, cy, rx, ry in P["toes"]:
        toe = ell(cx * P["sx"], cy * P["sy"], rx, ry, 7, start=-math.pi / 2)
        r.poly(T(view, pid, fillet(toe, 1.2, 2)), "$print")


def draw_professional(r, P, T, view, pid):
    pr = Pr(P)
    sole = T(view, pid, spline(pr.sole_base()[::2], per=5))
    r.poly(sole, "$print")
    x0, y0, x1, y1 = _box(sole)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = x1 - x0, y1 - y0
    k = P["floor"]
    r.poly(_shift(sole, cx, cy, 0.97, 0.3, 0.3), "$print.shade", stroke="none")
    r.poly(_shift(sole, cx, cy, k, w * (1 - k) * 0.42, h * (1 - k) * 0.42), "$print.light", stroke="none")
    r.poly(_shift(sole, cx, cy, k, w * (1 - k) * 0.3, h * (1 - k) * 0.25), "$print", stroke="none")
    for t in pr.toes_base(18):
        r.poly(T(view, pid, t), "$print")


def _box(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


Pr = Prints

COLOURS = {
    "rounded": {"print": "#b0662e", "line": "#4a2a12"},
    "simple": {"print": "#c07a40", "line": "#74491f"},
    "professional": {"print": "#975f3c", "line": "#3d2618"},
}
PRINT = {
    "brown": {s: (c["print"], c["line"]) for s, c in COLOURS.items()},
    "grey": {"rounded": ("#8f969e", "#2f3338"), "simple": ("#9aa3ad", "#565d66"),
             "professional": ("#8c9096", "#37393c")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky soft soles with fat round toes, flat",
        "simple": "faceted cut-card soles and toes with a straight-chord shade wall",
        "professional": "real-ratio soles with a narrow arch, toe ovals by size, a shade wall and a lit floor"}


def _make(style):
    P = PROPS[style]
    T = Prints(P)
    r = Rig("Footprints", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    for pid in SKELETON:
        part(r, pid)
        DRAW[style](r, P, T, "side", pid)
    return r


def _size():
    """size_cm from the middle style (simple): the sole's real length SOLE_CM sets the scale; h / w = the drawn box,
    d = the real spread across the track (the squashed depth)."""
    x0, y0, x1, y1 = bounds(_make("simple").shapes())
    k = SOLE_CM / (100 * PROPS["simple"]["sy"])
    return {"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": round((y1 - y0) / SIDE_K * k, 1)}


def build(style: str) -> Rig:
    r = _make(style)
    r.asset(style=style, size_cm=_size(), shadow="none", **META)
    r.view("side", {})
    for name, cols in PRINT.items():
        fill, ink = cols[style]
        r.variant("colour", name, colours={"print": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} footprints: a left and a right bare-foot print pressed into "
                             f"mud, the right one a stride ahead and nearer ({LOOK[style]}), lying flat on the ground "
                             f"seen from the scene's raised side angle (walking right): a ground decal; place it "
                             f"on the ground line (a trail: several in a row), no shadow, no motion. Parts: "
                             f"body (left print), print_r (right print). Colours brown / grey.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "footprints"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"footprints-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
