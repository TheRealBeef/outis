#!/usr/bin/env python3
""""brain" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the cerebrum: frontal lobe to the right, pivot at its centre) and hind (the
  cerebellum and brain stem behind it at the lower back, its own part so they sit under the cerebrum's rim), the
  same in every style; the built-in ``pulse`` (its default motion: thinking) grows the whole drawing;
- ``PROPS``: per style the outline control points' scale, lobe bumps and fold widths;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + ground + metadata.

    python scripts/dev/assets/items/brain.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/brain.py --style simple --save

A human brain seen from the left... drawn facing right like every rig: the frontal lobe right, the occipital lobe
left, the temporal lobe hanging at the lower front, the cerebellum tucked under the back, the stem on the ground.
Rounded = one soft bumpy hull in bright pink with chunky rounded folds, the cerebellum in the shade tone; simple =
a faceted cut-card hull with straight zigzag folds and one straight-chord shade; professional = the real contour
with thin crease folds, a hard underside shade and a gloss streak.
No face: an emoji-style face goes on as a face element. Effect use (an idea, thinking): attach it beside a head.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import colorsys
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, even, fillet, ribbon, shade_split, spline, split_pieces, thick  # noqa: E402

META = dict(id="brain", name="brain", emoji="1F9E0", group="people_body", subgroup="body-parts",
            tags=["brain", "mind", "think", "thinking", "idea", "smart", "intelligence", "anatomy", "organ",
                  "body part", "neuroscience"],
            kind="prop", template="object_rigid", drawn="side", main="brain", tier=1,
            size_cm={"h": 14, "w": 17, "d": 14})

SKELETON = {"body": (None, 0, "body"), "hind": ("body", -1, None)}

# The cerebrum outline as control points (clockwise on screen from the frontal pole), cerebrum centre at (0,
# -84) before ground(); the temporal lobe hangs lower at the front, a notch at the back takes the cerebellum.
CEREBRUM = [(86, -86), (78, -112), (58, -132), (26, -144), (-12, -145), (-50, -134), (-77, -112), (-90, -84),
            (-84, -58), (-64, -44), (-36, -46), (-12, -40), (14, -30), (44, -27), (68, -38), (82, -60)]
FACETS = [(86, -88), (70, -124), (30, -145), (-16, -146), (-58, -130), (-86, -100), (-88, -64), (-66, -44),
          (-34, -46), (-8, -38), (20, -28), (52, -26), (74, -40), (86, -62)]
CENTRE = (0.0, -86.0)
CEREBELLUM = (-46.0, -34.0, 32.0, 19.0)
STEM = [(-14, -48), (-12, -30), (-8, -14), (-5, 0)]

FOLDS = [
    [(0.62, 0.66), (0.38, 0.40), (0.12, 0.30), (-0.14, 0.16), (-0.36, 0.14)],
    [(0.10, -0.92), (0.02, -0.66), (0.12, -0.42), (0.02, -0.18), (0.08, 0.04)],
    [(0.40, -0.80), (0.52, -0.56), (0.40, -0.34), (0.50, -0.10)],
    [(0.80, -0.34), (0.66, -0.10), (0.78, 0.16)],
    [(-0.30, -0.86), (-0.22, -0.60), (-0.40, -0.42), (-0.30, -0.18)],
    [(-0.76, -0.36), (-0.56, -0.16), (-0.70, 0.12)],
    [(0.30, 0.66), (0.04, 0.58), (-0.20, 0.52)],
]
RX, RY = 84.0, 54.0

PROPS = {
    "rounded": {"fold": 6.0, "bump": 4.0, "k": 0.92},
    "simple": {"fold": 5.0, "k": 0.92},
    "professional": {"fold": 2.6, "k": 0.95},
}


def joints():
    return {"body": CENTRE, "hind": (-30.0, -40.0)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def fold_line(f, k):
    cx, cy = CENTRE
    return [(cx + u * RX * k, cy + v * RY * k) for u, v in f]


def bumpy(pts, amp, waves):
    """Gentle lobe bumps along an outline (outward along the normal), upper half only (the gyri crowns)."""
    out = []
    n = len(pts)
    for i, (x, y) in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = dy / d, -dx / d
        up = max(0.0, min(1.0, (CENTRE[1] + 30 - y) / 40.0))
        s = amp * up * math.sin(math.pi * waves * i / n) ** 2
        out.append((round(x + nx * s, 2), round(y + ny * s, 2)))
    return out


def rim_band(outline, a0, a1, depth, inset):
    """A shade band along the outline's rim between angles a0..a1 (deg from the cerebrum centre, 0 = right,
    90 = down), ``inset`` px inside the line, ``depth`` px deep at its middle, tapering to nothing at both ends."""
    cx, cy = CENTRE
    arc = [p for p in outline if a0 <= math.degrees(math.atan2(p[1] - cy, p[0] - cx)) <= a1]
    arc.sort(key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
    outer, inner = [], []
    for i, (x, y) in enumerate(arc):
        dx, dy = cx - x, cy - y
        d = math.hypot(dx, dy) or 1.0
        t = math.sin(math.pi * i / max(1, len(arc) - 1))
        outer.append((round(x + dx / d * inset, 2), round(y + dy / d * inset, 2)))
        inner.append((round(x + dx / d * (inset + depth * t), 2), round(y + dy / d * (inset + depth * t), 2)))
    return outer + inner[::-1][1:-1]


def draw_rounded(r, J, P):
    body = part(r, J, "body")
    hull = even(spline(CEREBRUM, per=8), 3)
    outline = even(bumpy(hull, P["bump"], 9), 3)
    body.poly(outline, "$brain", smooth=True)
    r.poly(rim_band(outline, -12, 70, 12, 5), "$brain.shade", smooth=True, stroke="none")
    for f in FOLDS:
        r.poly(thick(spline(fold_line(f, P["k"]), per=6, closed=False), P["fold"]), "$fold", stroke="none")
    hind = part(r, J, "hind")
    hind.poly(ribbon(even(spline(STEM, per=6, closed=False), 4, False), 26, 22), "$brain.shade", smooth=True)
    ccx, ccy, crx, cry = CEREBELLUM
    r.ellipse(ccx, ccy, crx, cry, "$brain.shade")
    r.poly(thick([(ccx - 20, ccy - 2), (ccx + 4, ccy + 6), (ccx + 18, ccy + 4)], P["fold"] - 1), "$fold",
           stroke="none")


def draw_simple(r, J, P):
    body = part(r, J, "body")
    body.poly(fillet(FACETS, 3), "$brain")
    lit, dark = shade_split(FACETS, (-10, -18), (96, -92), least=6)
    for pc in split_pieces(dark):
        r.poly(pc, "$brain.shade", stroke="none")
    for f in FOLDS:
        r.poly(thick(fold_line(f, P["k"]), P["fold"], join="mitre", cap="butt"), "$fold", stroke="none")
    hind = part(r, J, "hind")
    hind.poly([(-26, -50), (-1, -50), (6, 0), (-16, 0)], "$brain.shade")
    ccx, ccy, crx, cry = CEREBELLUM
    hind.poly(fillet([(ccx - crx, ccy - 6), (ccx - crx * 0.55, ccy - cry), (ccx + crx * 0.6, ccy - cry),
                      (ccx + crx, ccy - 2), (ccx + crx * 0.6, ccy + cry), (ccx - crx * 0.6, ccy + cry)], 3),
              "$brain.shade")
    r.poly(thick([(ccx - 20, ccy - 1), (ccx + 2, ccy + 6), (ccx + 20, ccy + 3)], P["fold"] - 1, join="mitre",
                 cap="butt"), "$fold", stroke="none")


def draw_professional(r, J, P):
    body = part(r, J, "body")
    hull = even(spline(CEREBRUM, per=8), 3)
    body.poly(hull, "$brain", smooth=True)
    cx, cy = CENTRE
    r.poly(crescent(cx + 1, cy + 1, RX - 3, RY - 3, 0, 120, 12), "$brain.shade", smooth=True, stroke="none")
    for f in FOLDS:
        r.poly(thick(spline(fold_line(f, P["k"]), per=6, closed=False), P["fold"]), "$fold", stroke="none")
    for f in ([(0.20, -0.72), (0.28, -0.56)], [(-0.10, -0.40), (-0.18, -0.24)], [(-0.52, -0.62), (-0.60, -0.46)],
              [(0.62, -0.62), (0.70, -0.48)], [(0.30, 0.10), (0.22, 0.20)], [(-0.50, 0.30), (-0.62, 0.36)]):
        r.poly(thick(fold_line(f, P["k"]), P["fold"] * 0.8), "$fold", stroke="none")
    r.ellipse(cx - 40, cy - 34, 15, 4.5, "#ffffff", rotate=-24, stroke="none")
    hind = part(r, J, "hind")
    hind.poly(ribbon(even(spline(STEM, per=6, closed=False), 4, False), 22, 17), "$stem", smooth=True)
    ccx, ccy, crx, cry = CEREBELLUM
    r.ellipse(ccx, ccy, crx, cry, "$stem")
    for dy in (-6, 2, 10):
        r.poly(thick([(ccx - crx * 0.7, ccy + dy - 2), (ccx, ccy + dy + 2), (ccx + crx * 0.6, ccy + dy - 1)],
                     P["fold"] * 0.8), "$fold", stroke="none")


MAIN = {"rounded": "#ff8fa3", "simple": "#ff8fa3", "professional": "#dc8c98"}
FOLD = {"rounded": "#d9506e", "simple": "#d65a76", "professional": "#a85465"}
STEM_C = {"professional": "#c97585"}


def ink(fill: str, style: str) -> str:
    """The style's outline ink: rounded deep (lightness about 0.2), simple mid-dark (about 0.30), professional the
    hue darkened (about x0.4)."""
    rr, gg, bb = (int(fill[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(rr, gg, bb)
    l2 = {"rounded": min(0.2, l * 0.5), "simple": min(0.32, l * 0.62)}.get(style, min(0.26, l * 0.4))
    r2, g2, b2 = colorsys.hls_to_rgb(h, l2, min(s, 0.75))
    return "#%02x%02x%02x" % tuple(round(c * 255) for c in (r2, g2, b2))


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft bumpy bright pink hull with chunky rounded folds, the cerebellum in the shade tone",
        "simple": "a faceted cut-card hull with straight zigzag folds and a straight-chord shade",
        "professional": "the real contour with thin crease folds, a hard underside shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints()
    colours = {"brain": MAIN[style], "fold": FOLD[style], "line": ink(MAIN[style], style)}
    if style in STEM_C:
        colours["stem"] = STEM_C[style]
    r = Rig("Brain", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=colours)
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.view("side", {})
    r.data["description"] = (f"{style.capitalize()} brain (side view, frontal lobe to the right): {LOOK[style]}. "
                             "Parts body (cerebrum, root) and hind (cerebellum + stem); one rigid piece: pulse "
                             "(default, thinking) / float move it. No face (add a face element). As an effect "
                             "(an idea), attach it beside a character's head.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "brain"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"brain-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
