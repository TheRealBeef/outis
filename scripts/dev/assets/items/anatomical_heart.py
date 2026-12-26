#!/usr/bin/env python3
"""Anatomical heart in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, the ventricles: a broad top over a blunt apex low on the right, the apex on y 0),
  plus the great vessels as parts of their own (another material sticking out of the silhouette): ``vena_cava``
  (blue, viewer's left, behind), ``aorta`` (red arch with its branch stubs, behind) and ``pulmonary`` (the blue
  trunk crossing in front of the aorta's root); the same in every style. The built-in ``pulse`` (its default
  motion: a heartbeat) grows the whole drawing about its centre;
- ``PROPS``: proportions per style (vessel widths, stub count);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/anatomical_heart.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/anatomical_heart.py --style simple --save

Styles differ by shape language: rounded = one plump soft muscle hull with chunky round-capped vessels, bright
red and blue, thick deep ink, one soft shade crescent on the lower right; simple = a faceted cut-card heart with
straight-sided vessel tubes and one straight chord shading the lower right; professional = the real contour at
real ratios, coronary vessels on the surface, cut vessel ends, a hard shade band down the right and a gloss streak.
No face. Real size about 15 cm tall incl. the vessels.

Rig coords: y down, the lowest point (the apex) on y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import colorsys
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import (Rig, bounds, even, fillet, ribbon, shade_split, soft, spline,  # noqa: E402
                        thick)

META = dict(id="anatomical_heart", name="anatomical heart", emoji="1FAC0", group="people_body",
            subgroup="body-parts", tags=["heart", "anatomy", "organ", "body", "medical", "cardiology", "pulse",
                                         "health", "biology"],
            kind="prop", template="object_rigid", drawn="side", main="muscle", tier=1)
H_CM = 15

SKELETON = {
    "body": (None, 0, "body"),
    "vena_cava": ("body", -2, None),
    "aorta": ("body", -1, None),
    "pulmonary": ("body", 1, None),
}

PROPS = {
    "rounded": {"aorta_w": 26, "vein_w": 22, "pulm_w": 20, "stub_w": 12, "stubs": (-4, 24), "stub_h": 16},
    "simple": {"aorta_w": 24, "vein_w": 20, "pulm_w": 18, "stub_w": 10, "stubs": (-4, 22), "stub_h": 15},
    "professional": {"aorta_w": 21, "vein_w": 17, "pulm_w": 16, "stub_w": 7, "stubs": (-5, 8, 21), "stub_h": 14},
}

MUSCLE = [(-42, -104), (-10, -112), (22, -110), (44, -98), (54, -72), (50, -42), (36, -16), (22, -2), (10, -4),
          (-12, -22), (-34, -46), (-52, -72), (-56, -92)]
AORTA = [(-6, -100), (-8, -126), (-2, -146), (14, -154), (30, -150), (38, -134), (38, -108)]
VEIN = [(-36, -94), (-36, -150)]
PULM = [(2, -96), (8, -112), (22, -122), (40, -124), (56, -120)]


def joints(P):
    """The heart's pulse pivot: the middle of the muscle; vessels pivot at their roots."""
    return {"body": (0.0, -64.0), "vena_cava": (-36.0, -96.0), "aorta": (-6.0, -100.0),
            "pulmonary": (2.0, -96.0)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arch_top(xq):
    """y of the aorta's centre line at x ``xq`` on the upper arch (for the branch stubs)."""
    pts = spline(AORTA, per=12, closed=False)
    best = min((p for p in pts if p[1] < -138), key=lambda p: abs(p[0] - xq))
    return best[1]


def rim_band(outline, i0, i1, depth, C):
    """A shade band hugging outline[i0..i1] (inside it), ``depth`` px deep at its middle, tapering to nothing at
    both ends, pulled in towards ``C``."""
    arc = outline[i0:i1 + 1]
    inner = []
    for i, (x, y) in enumerate(arc):
        u = i / (len(arc) - 1)
        d = depth * math.sin(math.pi * u) ** 0.8
        dx, dy = C[0] - x, C[1] - y
        dl = math.hypot(dx, dy) or 1.0
        inner.append((round(x + dx / dl * d, 2), round(y + dy / dl * d, 2)))
    return arc + inner[::-1][1:-1]


def shrink(pts, k, C):
    return [(round(C[0] + (x - C[0]) * k, 2), round(C[1] + (y - C[1]) * k, 2)) for x, y in pts]


def draw_rounded(r, J, P):
    part(r, J, "vena_cava")
    r.poly(thick(VEIN, P["vein_w"]), "$vein")
    part(r, J, "aorta")
    r.ellipse(16, -122, 14, 22, "$artery.shade")
    arch = even(spline(AORTA, per=8, closed=False), 3, closed=False)
    r.poly(even(thick(arch, P["aorta_w"]), 3), "$artery", smooth=True)
    for sx in P["stubs"]:
        y = arch_top(sx)
        r.capsule((sx, y), (sx, y - P["aorta_w"] / 2 - P["stub_h"]), P["stub_w"] / 2, fill="$artery")
    body = part(r, J, "body")
    hull = soft(MUSCLE, 14, count=64)
    body.poly(hull, "$muscle", smooth=True)
    C = (-14, -70)
    pts = soft(MUSCLE, 14, count=64)
    inner = shrink(pts, 0.94, C)
    n = len(inner)
    i0 = min(range(n), key=lambda i: math.dist(inner[i], (50, -86)))
    i1 = min(range(n), key=lambda i: math.dist(inner[i], (14, -6)))
    if i1 < i0:
        inner = inner[i0:] + inner[:i0]
        i1 = i1 - i0 + n
        i0 = 0
    r.poly(even(rim_band(inner, i0, i1, 16, C), 3), "$muscle.shade", smooth=True, stroke="none")
    part(r, J, "pulmonary")
    pul = even(spline(PULM, per=8, closed=False), 3, closed=False)
    r.poly(even(thick(pul, P["pulm_w"]), 3), "$vein", smooth=True)


def draw_simple(r, J, P):
    part(r, J, "vena_cava")
    r.poly(fillet(thick(VEIN, P["vein_w"], join="mitre", cap="butt"), 3), "$vein")
    part(r, J, "aorta")
    r.poly([(2, -100), (2, -132), (10, -142), (24, -144), (30, -136), (30, -100)], "$artery.shade")
    arch = [(-6, -100), (-7, -132), (4, -150), (24, -154), (36, -142), (38, -108)]
    r.poly(fillet(thick(arch, P["aorta_w"], join="mitre", cap="butt"), 2), "$artery")
    for sx in P["stubs"]:
        y = arch_top(sx)
        w = P["stub_w"] / 2
        top = y - P["aorta_w"] / 2 - P["stub_h"]
        r.poly(fillet([(sx - w, y), (sx - w, top), (sx + w, top), (sx + w, y)], [0, 2, 2, 0]), "$artery")
    body = part(r, J, "body")
    facet = [(-44, -104), (-10, -113), (24, -110), (46, -96), (55, -68), (48, -38), (32, -14), (18, 0),
             (4, -6), (-22, -32), (-46, -62), (-56, -90)]
    hull = fillet(facet, 3)
    body.poly(hull, "$muscle")
    lit, dark = shade_split(hull, (-30, 4), (70, -96), least=6)
    if dark:
        r.poly(dark, "$muscle.shade", stroke="none")
    r.poly([(-2, -106), (4, -106), (16, -22), (10, -20)], "$muscle.shade", stroke="none")
    part(r, J, "pulmonary")
    pul = [(2, -96), (12, -118), (30, -126), (56, -124)]
    r.poly(fillet(thick(pul, P["pulm_w"], join="mitre", cap="butt"), 2), "$vein")


def draw_professional(r, J, P):
    part(r, J, "vena_cava")
    r.poly(thick(VEIN, P["vein_w"], cap="butt"), "$vein")
    r.poly([(-34, -150), (-29, -150), (-29, -100), (-34, -100)], "$vein.shade", stroke="none")
    r.ellipse(-36, -147.6, P["vein_w"] / 2 - 2.5, 2.4, "$vein.shade", stroke="none")
    part(r, J, "aorta")
    arch = even(spline(AORTA, per=10, closed=False), 3, closed=False)
    r.poly(thick(arch, P["aorta_w"], cap="butt"), "$artery", smooth=True)
    for sx in P["stubs"]:
        y = arch_top(sx)
        top = y - P["aorta_w"] / 2 - P["stub_h"]
        r.poly(thick([(sx, y), (sx, top)], P["stub_w"], cap="butt"), "$artery")
        r.ellipse(sx, top + 2.2, P["stub_w"] / 2 - 1.6, 1.4, "$artery.shade", stroke="none")
    r.poly(ribbon([(-6, -138), (-1, -147), (8, -152)], 3.4, 1.6), "$artery.light", stroke="none")
    body = part(r, J, "body")
    hull = spline(MUSCLE, per=8)
    body.poly(hull, "$muscle", smooth=False)
    C = (-14, -66)
    inner = shrink(hull, 0.985, C)
    n = len(inner)
    i0 = min(range(n), key=lambda i: math.dist(inner[i], (46, -98)))
    i1 = min(range(n), key=lambda i: math.dist(inner[i], (10, -4)))
    r.poly(rim_band(inner, i0, i1, 15, C), "$muscle.shade", stroke="none")
    r.poly(ribbon(spline([(-2, -106), (2, -78), (8, -48), (14, -20)], per=6, closed=False), 3.6, 2.0),
           "$coronary", stroke="none")
    r.poly(ribbon(spline([(2, -80), (-14, -66), (-28, -52)], per=6, closed=False), 2.8, 1.6),
           "$coronary", stroke="none")
    r.poly(ribbon(spline([(-40, -98), (-44, -76), (-34, -52)], per=6, closed=False), 2.8, 1.6),
           "$coronary", stroke="none")
    r.poly(ribbon(spline([(-44, -84), (-34, -98), (-18, -104)], per=5, closed=False), 6, 2.4, tip=3),
           "$muscle.light", stroke="none")
    part(r, J, "pulmonary")
    pul = even(spline(PULM, per=8, closed=False), 3, closed=False)
    r.poly(thick(pul, P["pulm_w"], cap="butt"), "$vein", smooth=True)
    r.ellipse(53.6, -120.2, 1.8, P["pulm_w"] / 2 - 2.6, "$vein.shade", rotate=-10, stroke="none")
    r.poly(ribbon([(4, -106), (12, -118), (24, -124)], 3.2, 1.6), "$vein.light", stroke="none")


COLOURS = {
    "rounded": {"muscle": "#e8443a", "artery": "#ff6f5e", "vein": "#3d8bff"},
    "simple": {"muscle": "#e8443a", "artery": "#ff6f5e", "vein": "#3d8bff"},
    "professional": {"muscle": "#c94a3f", "artery": "#d8665a", "vein": "#3a7cc4", "coronary": "#8e2e27"},
}


def ink(fill: str, style: str) -> str:
    """The style's outline ink for the main fill: rounded deep (lightness about 0.2), simple mid-dark (about 0.30),
    professional the hue darkened (about x0.4)."""
    rr, gg, bb = (int(fill[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(rr, gg, bb)
    l2 = {"rounded": min(0.2, l * 0.5), "simple": min(0.32, l * 0.62)}.get(style, min(0.24, l * 0.42))
    r2, g2, b2 = colorsys.hls_to_rgb(h, l2, min(s, 0.75))
    return "#%02x%02x%02x" % tuple(round(c * 255) for c in (r2, g2, b2))


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one plump soft muscle with chunky round vessels and a soft shade crescent",
        "simple": "a faceted cut-card heart with straight vessel tubes and a straight-chord shade",
        "professional": "the real contour with coronary vessels, cut vessel ends, a shade band and gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    colours = dict(COLOURS[style], line=ink(COLOURS[style]["muscle"], style))
    r = Rig("Anatomical heart", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=colours)
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    w_cm = round(H_CM * (x1 - x0) / (y1 - y0), 1)
    r.asset(style=style, size_cm={"h": H_CM, "w": w_cm}, **META)
    r.view("side", {})
    r.data["description"] = (f"{style.capitalize()} anatomical heart: {LOOK[style]}. Front view of the organ: red "
                             "ventricles, the red aortic arch, blue vena cava and pulmonary trunk. One rigid "
                             "piece (pulse beats it: its default; float / shake move it). No face. Real size "
                             f"about {H_CM} cm tall: scale it in the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "anatomical_heart"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"anatomical_heart-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
