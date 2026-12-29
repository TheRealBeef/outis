#!/usr/bin/env python3
""""person wearing turban" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds a full wrapped turban (headwear: pleats crossing in a V over the forehead, a small
under-wrap triangle in the tunic colour, swept back to the nape in the side view; variant headwear none = bare head)
and a knee-length kurta with a band collar and a buttoned placket over light trousers. Hair defaults to cropped so it
sits under the turban. The turban has its own colour slot (turban). No held prop: hands stay free for every motion.

    python scripts/dev/assets/items/person_wearing_turban.py                         # check sheets (no save)
    python scripts/dev/assets/items/person_wearing_turban.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/person_wearing_turban.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
from detective import rounded_coat_z  # noqa: E402
from outis_anim import spline  # noqa: E402

META = dict(id="person_wearing_turban", name="person wearing turban", emoji="1F473", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=182, plan="upright", drawn="side",
            main="shirt", tier=2,
            tags=["turban", "person wearing turban", "man wearing turban", "woman wearing turban", "dastar", "pagri",
                  "headwear", "kurta", "people", "character"],
            aliases=["man wearing turban", "woman wearing turban", "turban"])

COLOURS = {
    "rounded": {"shirt": "#3d8bff", "turban": "#ff7a2e", "trousers": "#fff3dc", "shoe": "#9a5c30",
                "scarf": "#ff7a2e", "line": "#143468"},
    "simple": {"shirt": "#3d8bff", "turban": "#ff9a2e", "trousers": "#fff3dc", "shoe": "#8f5a34",
               "scarf": "#ff9a2e", "line": "#26559c"},
    "professional": {"shirt": "#3a7cc4", "turban": "#d9843a", "trousers": "#f8efdc", "shoe": "#86553a",
                     "scarf": "#d9843a", "line": "#2e4867"},
}

# Turban outlines and pleats in head units: (u, v) = offsets from the skull centre over (rx, ry); v -1 = skull top.
# hull = outline, folds = pleat centre lines (wide end first), under = the under-wrap triangle at the forehead.
ROUNDED = {
    "front": dict(
        hull=[(-1.1, 0.02), (-0.62, -0.32), (0, -0.44), (0.62, -0.32), (1.1, 0.02), (1.32, -0.3), (1.36, -0.72),
              (1.16, -1.18), (0.68, -1.52), (0, -1.64), (-0.68, -1.52), (-1.16, -1.18), (-1.36, -0.72), (-1.32, -0.3)],
        folds=[[(1.16, -0.42), (0.72, -0.72), (0.12, -0.92)], [(-1.16, -0.42), (-0.76, -0.68), (-0.34, -0.84)],
               [(1.08, -0.9), (0.6, -1.14), (0.0, -1.28)], [(-1.08, -0.9), (-0.72, -1.08), (-0.4, -1.17)]],
        under=[(-0.36, -0.52), (0, -0.84), (0.36, -0.52)]),
    "three_quarter": dict(
        hull=[(-1.12, 0.2), (-0.6, -0.12), (-0.1, -0.4), (0.4, -0.46), (0.8, -0.34), (1.08, -0.12), (1.27, -0.4),
              (1.27, -0.82), (1.04, -1.24), (0.56, -1.54), (-0.1, -1.62), (-0.76, -1.44), (-1.24, -1.04),
              (-1.4, -0.54), (-1.34, -0.1)],
        folds=[[(-1.18, -0.22), (-0.56, -0.62), (0.12, -0.82)], [(-1.1, -0.78), (-0.5, -1.08), (0.2, -1.22)],
               [(1.08, -0.52), (0.84, -0.76), (0.56, -0.9)]],
        under=[(0.1, -0.54), (0.4, -0.86), (0.7, -0.5)]),
    "side": dict(
        hull=[(1.0, -0.44), (0.5, -0.42), (0.1, -0.24), (-0.4, 0.06), (-0.98, 0.32), (-1.28, 0.08), (-1.42, -0.42),
              (-1.3, -0.94), (-0.86, -1.36), (-0.2, -1.6), (0.46, -1.56), (0.98, -1.24), (1.2, -0.82), (1.16, -0.54)],
        folds=[[(-1.14, -0.02), (-0.34, -0.48), (0.56, -0.74)], [(-1.18, -0.56), (-0.4, -0.98), (0.6, -1.08)],
               [(-0.78, -1.1), (-0.1, -1.32), (0.46, -1.34)]],
        under=None),
}
SIMPLE = {
    "front": dict(
        hull=[(-1.12, 0.04), (-0.5, -0.38), (0.5, -0.38), (1.12, 0.04), (1.34, -0.36), (1.28, -0.98), (0.8, -1.48),
              (0.3, -1.64), (-0.3, -1.64), (-0.8, -1.48), (-1.28, -0.98), (-1.34, -0.36)],
        folds=[[(1.2, -0.4), (0.1, -0.98)], [(-1.2, -0.4), (-0.4, -0.84)],
               [(1.06, -0.96), (0.0, -1.42)], [(-1.06, -0.96), (-0.44, -1.24)]],
        under=[(-0.42, -0.48), (0, -0.86), (0.42, -0.48)]),
    "three_quarter": dict(
        hull=[(-1.12, 0.22), (-0.16, -0.38), (0.74, -0.4), (0.86, -0.02), (1.12, 0.04), (1.26, -0.44), (1.16, -1.02), (0.74, -1.46),
              (0.2, -1.62), (-0.5, -1.58), (-1.14, -1.16), (-1.38, -0.56), (-1.32, -0.06)],
        folds=[[(-1.2, -0.2), (0.1, -0.88)], [(-1.06, -0.8), (0.24, -1.34)], [(1.12, -0.52), (0.62, -0.92)]],
        under=[(0.06, -0.5), (0.38, -0.88), (0.68, -0.5)]),
    "side": dict(
        hull=[(1.02, -0.42), (0.36, -0.4), (-0.94, 0.34), (-1.26, 0.12), (-1.5, -0.5), (-1.46, -1.14), (-0.92, -1.5),
              (0.06, -1.62), (0.6, -1.52), (1.06, -1.1), (1.2, -0.66)],
        folds=[[(-1.18, -0.02), (0.72, -0.8)], [(-1.2, -0.58), (0.7, -1.14)], [(-0.72, -1.14), (0.36, -1.42)]],
        under=None),
}
PRO = {
    "front": dict(
        hull=[(-1.06, 0.06), (-0.86, -0.18), (-0.46, -0.42), (0, -0.52), (0.46, -0.42), (0.86, -0.18), (1.06, 0.06),
              (1.26, -0.16), (1.36, -0.5), (1.3, -0.9), (1.04, -1.28), (0.62, -1.52), (0.12, -1.62), (-0.36, -1.58),
              (-0.86, -1.4), (-1.22, -1.02), (-1.36, -0.56), (-1.28, -0.18)],
        folds=[[(1.24, -0.32), (0.72, -0.62), (0.08, -0.88)], [(-1.24, -0.32), (-0.76, -0.6), (-0.3, -0.76)],
               [(1.26, -0.64), (0.72, -0.94), (0.02, -1.14)], [(-1.26, -0.64), (-0.8, -0.88), (-0.34, -1.03)],
               [(1.1, -1.0), (0.6, -1.26), (-0.04, -1.38)], [(-1.1, -1.0), (-0.74, -1.18), (-0.38, -1.29)]],
        under=[(-0.3, -0.54), (0, -0.82), (0.3, -0.54)],
        dark=[(1.05, 0.0), (1.25, -0.18), (1.33, -0.5), (1.28, -0.88), (1.03, -1.24), (1.1, -0.8), (1.08, -0.4)],
        gloss=[(-0.92, -1.2), (-0.66, -1.38), (-0.42, -1.46), (-0.5, -1.38), (-0.72, -1.26)]),
    "three_quarter": dict(
        hull=[(-1.08, 0.24), (-0.76, 0.0), (-0.36, -0.3), (0.02, -0.46), (0.4, -0.52), (0.78, -0.36), (1.06, -0.06),
              (1.22, -0.3), (1.28, -0.66), (1.14, -1.08), (0.82, -1.38), (0.34, -1.58), (-0.2, -1.6), (-0.74, -1.44),
              (-1.18, -1.08), (-1.38, -0.6), (-1.36, -0.16), (-1.24, 0.12)],
        folds=[[(-1.26, -0.08), (-0.56, -0.54), (0.2, -0.8)], [(-1.26, -0.46), (-0.56, -0.86), (0.24, -1.08)],
               [(-1.06, -0.9), (-0.44, -1.2), (0.26, -1.34)], [(1.14, -0.36), (0.88, -0.62), (0.56, -0.8)],
               [(1.14, -0.7), (0.88, -0.92), (0.58, -1.06)]],
        under=[(0.12, -0.55), (0.4, -0.82), (0.66, -0.5)],
        dark=[(1.05, -0.12), (1.19, -0.32), (1.25, -0.66), (1.11, -1.05), (0.98, -1.18), (1.08, -0.78), (1.06, -0.44)],
        gloss=[(-0.92, -1.2), (-0.62, -1.42), (-0.34, -1.5), (-0.44, -1.42), (-0.7, -1.28)]),
    "side": dict(
        hull=[(1.0, -0.5), (0.58, -0.48), (0.2, -0.32), (-0.2, -0.04), (-0.6, 0.2), (-0.98, 0.36), (-1.22, 0.2),
              (-1.42, -0.14), (-1.52, -0.6), (-1.46, -1.06), (-1.08, -1.4), (-0.5, -1.58), (0.12, -1.62),
              (0.62, -1.5), (0.98, -1.24), (1.18, -0.9), (1.18, -0.62)],
        folds=[[(-1.22, 0.06), (-0.36, -0.42), (0.68, -0.72)], [(-1.28, -0.3), (-0.4, -0.76), (0.72, -0.94)],
               [(-1.18, -0.74), (-0.36, -1.08), (0.66, -1.16)], [(-0.8, -1.12), (-0.2, -1.34), (0.5, -1.36)]],
        under=None,
        dark=[(-0.98, 0.33), (-1.2, 0.18), (-1.38, -0.14), (-1.47, -0.6), (-1.42, -1.02), (-1.28, -0.5), (-1.1, -0.1)],
        gloss=[(0.1, -1.52), (0.42, -1.5), (0.74, -1.34), (0.62, -1.36), (0.36, -1.44)]),
}
SHAPES = {"rounded": ROUNDED, "simple": SIMPLE, "professional": PRO}
FOLD_W = {"rounded": (6.4, 4.4), "simple": (5.6, 4.6), "professional": (2.7, 2.3)}


def _strip(pts, w0, w1):
    """A band round a centre line, w0 wide at its start and w1 at its end."""
    n, up, low = len(pts), [], []
    for i, (x, y) in enumerate(pts):
        a, b = pts[max(0, i - 1)], pts[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = (dx * dx + dy * dy) ** 0.5 or 1.0
        w = (w0 + (w1 - w0) * i / (n - 1)) / 2
        up.append([x - dy / d * w, y + dx / d * w])
        low.append([x + dy / d * w, y - dx / d * w])
    return up + low[::-1]


def turban(c: PB.Ctx) -> None:
    cx, cy, rx, ry = c.head
    st, r = c.style, c.r
    sh = SHAPES[st][c.view]

    def at(pts):
        return [[cx + u * rx, cy + v * ry] for u, v in pts]
    w0, w1 = FOLD_W[st]
    if st == "rounded":
        r.poly(PB.even(spline(at(sh["hull"]), per=6), 3.0), "$turban", smooth=True)
    elif st == "simple":
        r.poly(PB.chamfer(at(sh["hull"]), 1.6), "$turban", smooth=False)
    else:
        r.poly(at(sh["hull"]), "$turban", smooth=True)
        r.poly(at(sh["dark"]), "$turban.shade", smooth=True, stroke="none")
        r.poly(at(sh["gloss"]), "$turban.light", smooth=True, stroke="none")
    for line in sh["folds"]:
        pts = at(line)
        if st == "simple":
            r.poly(_strip(pts, w0, w1), "$turban.shade", smooth=False, stroke="none")
        else:
            band = _strip(spline(pts, per=5, closed=False) if len(pts) > 2 else pts, w0, w1)
            if st == "rounded":
                band = PB.even(PB.chamfer(band, 1.6), 2.2)
            r.poly(band, "$turban.shade", smooth=st == "rounded", stroke="none")
    if sh["under"]:
        r.poly(at(sh["under"]), "$shirt", smooth=False, stroke="none")


def kurta(c: PB.Ctx) -> None:
    """A band collar and a cream placket with buttons down the chest (side: along the front edge)."""
    r, st, v = c.r, c.style, c.view
    x0, x1, _top, waist, _hem = c.torso
    S, w = c.P["Sy"], x1 - x0
    pw = {"rounded": 5.0 if v == "side" else 7.0, "simple": 6.4, "professional": 4.6}[st]
    y0 = S - {"rounded": 5.0, "simple": 2.4, "professional": 3.4}[st]
    y1 = S + (waist - S) * (0.72 if st == "rounded" else 0.6)
    mid = {"side": x1 - w * {"rounded": 0.18, "simple": 0.17, "professional": 0.24}[st], "front": (x0 + x1) / 2,
           "three_quarter": x0 + w * 0.6}[v]
    pts = [[mid - pw / 2, y0], [mid + pw / 2, y0], [mid + pw / 2, y1 - pw * 0.4], [mid, y1], [mid - pw / 2, y1 - pw * 0.4]]
    r.poly(pts, "$trousers", smooth=False, stroke="none")
    br = {"rounded": 2.2, "simple": 2.2, "professional": 1.2}[st]
    n = 2 if st == "rounded" else 3
    a, b = y0 + br * 2.4, y1 - pw * 0.4 - br * 1.2
    for i in range(n):
        r.ellipse(mid, a + (b - a) * i / (n - 1), br, br, "$turban", stroke="none")


def _tuck_hair(r) -> None:
    """The plain hair swings a little in crouches and hops: its side sideburn sits further back, so it stays under the
    turban's edge (the hair_style drawings keep theirs)."""
    parts = {p["id"]: p for p in r.data["parts"]}
    jx, jy = parts["hair"]["joint"]  # the skull top
    half = parts["neck"]["joint"][1] - 3 - jy
    for sh in parts["hair"].get("shapes") or []:
        sh["points"] = [[min(x, jx - half * 0.42), y] if y > jy + half * 0.36 and x < jx else [x, y]
                        for x, y in sh.get("points") or []]


def _mouth_lines(r, least: float) -> None:
    """The turban makes the asset taller, so the min feature passes the face kit's thinnest mouth line: thicken this
    rig's own mouth lines to the floor (as guard)."""
    for p in r.data["parts"]:
        if p["id"] != "mouth":
            continue
        for d in [p] + list((p.get("swaps") or {}).values()):
            for sh in d.get("shapes") or []:
                if sh.get("shape") == "line" and sh.get("width", 9) < least:
                    sh["width"] = least


def build(style: str):
    outfit = PB.Outfit(top="coat", sleeves="long", bottom="trousers", shoes="shoes", collar=False,
                       colours=dict(COLOURS[style]), details=kurta, headwear=turban)
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="cropped", name="Person wearing turban")
    if style == "rounded":
        rounded_coat_z(r)
    else:
        _tuck_hair(r)
    if style == "professional":
        _mouth_lines(r, 1.25)
    r.data["description"] = r.data["description"].replace(
        "variants gender", "wrapped turban (colour slot turban; headwear none = bare head), knee-length kurta; "
        "variants gender")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
