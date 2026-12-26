#!/usr/bin/env python3
"""Red heart in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole heart: two round lobes over a pointed tip, the tip on y 0), the same in
  every style; the built-in ``pulse`` (its default motion: a heartbeat) grows it about the drawing centre;
- ``PROPS``: proportions per style (width, height, lobe fullness, facets);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the colour variants (catalogue param colour).

    python scripts/dev/assets/items/red_heart.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/red_heart.py --style simple --save

Styles differ by shape language: rounded = one plump soft hull (round tip, soft notch), bright red, thick deep
ink, one soft shade crescent on the lower right; simple = a faceted cut-card heart (straight sides, sharp tip)
with one straight chord shading the lower right; professional = the real heart contour (slim pointed tip), a
hard shade band down the right edge and a white gloss streak on the left lobe.
No face. An effect next to a character: attach it beside the head ({"attach": {"to": <id>, "part": "head",
"point": "top", "at": [dx, dy]}}); it casts no ground shadow (items row). Nominal size h 20 cm: scale it in the
scene.

Rig coords: y down, the lowest point (the tip) on y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import colorsys
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet, soft  # noqa: E402

META = dict(id="red_heart", name="red heart", emoji="2764 FE0F", group="smileys_emotion", subgroup="heart",
            tags=["heart", "love", "like", "red", "valentine", "emotion", "effect", "symbol"], kind="prop",
            template="object_rigid", size_cm={"h": 20, "w": 22}, drawn="side", main="mark", tier=1)

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"W": 152, "H": 132, "p": 1.9, "notch": 0.17, "dw": 0.12, "n": 64, "tip": 16},
    "simple": {"W": 146, "H": 132, "lobe": (-158, -118, -78, -38, 2, 42)},
    "professional": {"W": 140, "H": 130, "p": 3.0, "notch": 0.17, "dw": 0.08, "n": 72, "tip": 0},
}


def joints(P):
    """The heart's centre (pulse pivot): middle of the drawn box, tip on y 0."""
    return {"body": (0.0, -P["H"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def heart(P, n=None, t0=0.0, t1=2 * math.pi, scale=1.0, centre=None):
    """Heart outline (y down, tip at y 0, x 0 centre), clockwise from the top notch.

    The classic parametric heart (x = sin^3 t, y from cosines) with a fullness exponent ``p`` and the top dip
    depth ``notch``; ``t0`` / ``t1`` cut an arc of it, ``scale`` shrinks it about ``centre``."""
    n = n or P["n"]

    def at(t):
        s = math.sin(t)
        x = math.copysign(abs(s) ** P["p"], s)
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        yn = (y + 17) / 29.0
        dip = math.exp(-(t if t < math.pi else 2 * math.pi - t) ** 2 / P["dw"])
        yn += dip * ((1 - P["notch"]) - 22 / 29.0)
        return x * P["W"] / 2, yn

    k = P["H"] / max(at(2 * math.pi * i / 400)[1] for i in range(400))
    step = n if t1 - t0 >= 2 * math.pi - 1e-9 else n - 1
    pts = [(x, -yn * k) for x, yn in (at(t0 + (t1 - t0) * i / step) for i in range(n))]
    if scale != 1.0:
        cx, cy = centre
        pts = [(cx + (x - cx) * scale, cy + (y - cy) * scale) for x, y in pts]
    return [(round(x, 2), round(y, 2)) for x, y in pts]


def facets(P):
    """Simple's cut-card heart: each lobe a few straight facets round a circle, straight sides to a sharp tip;
    clockwise from the notch."""
    W, H = P["W"], P["H"]
    R = W / 4
    cy = -H + R
    right = [(W / 4 + R * math.cos(math.radians(a)), cy + R * math.sin(math.radians(a))) for a in P["lobe"]]
    notch = (0.0, cy + R * math.sin(math.radians(P["lobe"][0])))
    left = [(-x, y) for x, y in reversed(right)]
    return [(round(x, 2), round(y, 2)) for x, y in [notch] + right + [(0.0, 0.0)] + left]


def band(P, t0, t1, depth, C, n=24, inset=0.97):
    """A shade band hugging the outline arc t0..t1 (shrunk by ``inset`` about the centre so it stays inside the
    line), ``depth`` px deep at its middle, tapering to nothing at both ends (pulled in towards ``C``)."""
    arc = heart(P, n=n, t0=t0, t1=t1, scale=inset, centre=(0.0, -P["H"] / 2))
    inner = []
    for i, (x, y) in enumerate(arc):
        u = i / (len(arc) - 1)
        d = depth * math.sin(math.pi * u) ** 0.8
        dx, dy = C[0] - x, C[1] - y
        dl = math.hypot(dx, dy) or 1.0
        inner.append((round(x + dx / dl * d, 2), round(y + dy / dl * d, 2)))
    return arc + inner[::-1][1:-1]


def draw_rounded(r, J, P):
    body = part(r, J, "body")
    body.poly(soft(heart(P), P["tip"], count=72), "$mark", smooth=True)
    cx, cy = J["body"]
    sh = band(P, 1.3, 2.9, 17, (cx - 24, cy - 14), n=26, inset=0.97)
    r.poly(even(sh, 3), "$mark.shade", smooth=True, stroke="none")


def draw_simple(r, J, P):
    body = part(r, J, "body")
    pts = facets(P)
    rad = [0 if i in (0, len(pts) // 2) else 3 for i in range(len(pts))]
    hull = fillet(pts, rad)
    body.poly(hull, "$mark")
    cx, cy = J["body"]
    a, b = (cx - 80, cy + 92), (cx + 100, cy - 58)

    def dark(p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0

    if any(dark(p) for p in pts):
        half = len(pts) // 2
        for piece in (pts[:half + 1], pts[half:] + pts[:1]):
            if all(dark(p) for p in piece):
                r.poly(piece, "$mark.shade", stroke="none")
            elif any(dark(p) for p in piece):
                lit, dk = chord_split(piece, a, b, least=6)
                if dk:
                    r.poly(dk, "$mark.shade", stroke="none")


def draw_professional(r, J, P):
    body = part(r, J, "body")
    body.poly(heart(P), "$mark", smooth=True)
    cx, cy = J["body"]
    r.poly(band(P, 0.55, 3.0, 15, (cx - 30, cy - 20), n=30, inset=0.99), "$mark.shade", smooth=True, stroke="none")
    r.ellipse(cx - P["W"] * 0.27, cy - P["H"] * 0.27, 6, 17, "#ffffff", rotate=-48, stroke="none")
    r.ellipse(cx - P["W"] * 0.36, cy - P["H"] * 0.05, 2.6, 6, "$mark.light", rotate=-25, stroke="none")


MAIN = {"rounded": "#e8443a", "simple": "#e8443a", "professional": "#c94a3f"}
VARIANTS = {
    "pink": {"rounded": "#ff8fa3", "simple": "#ff8fa3", "professional": "#d97a8c"},
    "orange": {"rounded": "#ff7a2e", "simple": "#ff9a2e", "professional": "#d9843a"},
    "yellow": {"rounded": "#ffd23f", "simple": "#ffd23f", "professional": "#e2b843"},
    "green": {"rounded": "#5cc46a", "simple": "#5cc46a", "professional": "#4e9a58"},
    "blue": {"rounded": "#3d8bff", "simple": "#3d8bff", "professional": "#3a7cc4"},
    "light_blue": {"rounded": "#7cc4ff", "simple": "#7cc4ff", "professional": "#6fa8d8"},
    "purple": {"rounded": "#9b6bff", "simple": "#9b6bff", "professional": "#7b5ea8"},
    "brown": {"rounded": "#c98a4b", "simple": "#c98a4b", "professional": "#975f3c"},
    "black": {"rounded": "#4a4f5a", "simple": "#4a4f5a", "professional": "#3b3e44"},
    "grey": {"rounded": "#9aa3ad", "simple": "#9aa3ad", "professional": "#9b9ea3"},
    "white": {"rounded": "#f6f4f0", "simple": "#f6f4f0", "professional": "#eef0f2"},
}


def ink(fill: str, style: str) -> str:
    """The style's outline ink for a fill: rounded deep (lightness about 0.2), simple mid-dark (about 0.30),
    professional the hue darkened (about x0.4)."""
    rr, gg, bb = (int(fill[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(rr, gg, bb)
    if style == "rounded":
        l2 = min(0.2, l * 0.5)
    elif style == "simple":
        l2 = min(0.32, l * 0.62)
    else:
        l2 = min(0.24, l * 0.42)
    if s < 0.25:
        l2 = min(l2, 0.3)
    r2, g2, b2 = colorsys.hls_to_rgb(h, l2, min(s, 0.75))
    return "#%02x%02x%02x" % tuple(round(c * 255) for c in (r2, g2, b2))


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one plump soft heart with a soft shade crescent",
        "simple": "a faceted cut-card heart with a straight-chord shade",
        "professional": "the real heart contour with a shade band and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    colours = {"mark": MAIN[style], "line": ink(MAIN[style], style)}
    r = Rig("Red heart", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=colours)
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.view("side", {})
    for name, per in VARIANTS.items():
        r.variant("colour", name, colours={"mark": per[style], "line": ink(per[style], style)})
    r.data["description"] = (f"{style.capitalize()} red heart: {LOOK[style]}. One piece (pulse beats it; float / "
                             "spin move it). No face. An effect beside a character: attach it to the head, point "
                             "top, offset up and to the side. Colour variants " + ", ".join(VARIANTS) +
                             ". Nominal size: scale it in the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "red_heart"),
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
        sheet.save(os.path.join(a.out, f"red_heart-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
