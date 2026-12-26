#!/usr/bin/env python3
""""toothbrush" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the plastic handle, neck and head, pivot at the butt on the ground) + bristles (another
  material sticking out of the handle's silhouette, its own part, behind the head) + paste (state-only toothpaste
  ribbon on the bristles, empty main drawing) + grip (drawing-less, mid-handle: where a hand holds it), the same in
  every style;
- ``PROPS``: per style the length, grip / neck / head widths, bristle block length and height, paste height;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states.

    python scripts/dev/assets/items/toothbrush.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/toothbrush.py --style simple --save

Side view leaning at 40 degrees like the emoji (lean rule for long thin things): the butt at the lower left on the
ground, the head up and right with its bristles standing up off the upper side. Rounded = one soft hull (fat grip,
slim neck, round-ended head) with a sky rubber inlay and scalloped bristle tufts; simple = cut-card handle with
straight tapers and a flat-topped bristle block, one straight-chord shade; professional = slim real-ratio brush,
rubber inlay, trimmed bristle profile in white / light blue tufts, underside shade and a white gloss streak.

Local coords: u along the brush from the butt (0) to the head's end (L), v across it (+ = the underside, lower
right; the bristles stand on the - side); turned to 40 degrees, then r.ground() stands the lowest point on y 0 and
centres x. States dry / paste (a light blue gel ribbon on the bristles). Own motion shake (the brushing scrub; the
items row: household objects otherwise stand still). Holdable: the drawing-less ``grip`` part is the hand point.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, fillet, shade_split, soft, spline  # noqa: E402

META = dict(id="toothbrush", name="toothbrush", emoji="1FAA5", group="objects", subgroup="household",
            tags=["toothbrush", "tooth brush", "brush", "teeth", "dental", "hygiene", "bathroom", "clean",
                  "toothpaste", "morning", "bedtime"],
            kind="object", template="object_rigid", drawn="side", main="plastic", tier=1)

SKELETON = {"body": (None, 0, "body"), "bristles": ("body", -1, None), "paste": ("bristles", 1, None),
            "grip": ("body", 2, None)}

ANGLE = 40.0
REAL_L = 19.0

PROPS = {
    "rounded": {"L": 206, "Hw": 13, "Nw": 7.5, "Hh": 10, "b0": 58, "b1": 5, "Bh": 22, "Ph": 13},
    "simple": {"L": 212, "Hw": 11, "Nw": 6, "Hh": 8.5, "b0": 52, "b1": 4, "Bh": 22, "Ph": 11},
    "professional": {"L": 218, "Hw": 8, "Nw": 4, "Hh": 6, "b0": 44, "b1": 3, "Bh": 17, "Ph": 8},
}

COLOURS = {
    "rounded": {"plastic": "#3d8bff", "rubber": "#bfe3ff", "bristle": "#ffffff", "tuft": "#9fd2ff",
                "gel": "#6cbcff", "line": "#143468"},
    "simple": {"plastic": "#3d8bff", "rubber": "#bfe3ff", "bristle": "#ffffff", "tuft": "#a6d4ff",
               "gel": "#6cbcff", "line": "#23508f"},
    "professional": {"plastic": "#3a7cc4", "rubber": "#a9cdea", "bristle": "#f6f8fa", "tuft": "#b4d6ef",
                     "gel": "#7fbbe6", "line": "#1c3d60"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE (before r.ground() moves the whole drawing)."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)] for u, v in pts]

    def pt(self, u, v):
        return self([(u, v)])[0]


def stations(P):
    """Shared half-width profile (u, half width): butt, grip, neck, head."""
    L, Hw, Nw, Hh = (P[k] for k in ("L", "Hw", "Nw", "Hh"))
    return [(0, Hw * 0.85), (L * 0.1, Hw), (L * 0.48, Hw), (L * 0.62, Nw), (L * 0.7, Nw), (L * 0.77, Hh),
            (L, Hh)]


def outline(P, st=None):
    """Closed handle outline (local) from the stations: top edge butt -> head, underside back."""
    st = st or stations(P)
    return [(u, -w) for u, w in st] + [(u, w) for u, w in reversed(st)]


def bristle_box(P):
    L, Hh = P["L"], P["Hh"]
    return L - P["b0"], L - P["b1"], -Hh, -Hh - P["Bh"]


def part(r, F, pid, u, v):
    parent, z, std = SKELETON[pid]
    return r.part(pid, F.pt(u, v), parent=parent, std=std, z=z)


def grip(r, F, P):
    part(r, F, "grip", P["L"] * 0.3, 0)


def draw_rounded(r, P, F):
    L, Hw, Hh = P["L"], P["Hw"], P["Hh"]
    part(r, F, "body", 0, 0)
    pts = outline(P)
    rads = [10, 10, 30, 14, 14, 10, 8, 8, 10, 14, 14, 30, 10, 10]
    r.poly(F(soft(pts, rads, 64)), "$plastic", smooth=True)
    band = [(6, Hw * 0.35), (L * 0.48, Hw * 0.35), (L * 0.58, Hw * 0.25), (L * 0.58, Hw - 2.5),
            (L * 0.48, Hw - 1), (8, Hw - 2)]
    r.poly(F(soft(band, 3, 24)), "$plastic.shade", smooth=True, stroke="none")
    r.capsule(F.pt(L * 0.14, -Hw * 0.15), F.pt(L * 0.42, -Hw * 0.15), Hw * 0.42, fill="$rubber", stroke="none")
    u0, u1, vb, vt = bristle_box(P)
    part(r, F, "bristles", (u0 + u1) / 2, vb)
    n = 4
    w = (u1 - u0) / n
    top = []
    for k in range(n):
        top += [(u0 + w * k + 1, vt + 5), (u0 + w * (k + 0.5), vt), ]
    top += [(u1 - 1, vt + 5)]
    pts = [(u0, vb + 6)] + top + [(u1, vb + 6)]
    r.poly(F(soft(pts, [4] + [4] * len(top) + [4], 40)), "$bristle", smooth=True)
    for k in (1, 2):
        cu = u0 + w * (k + 0.5)
        r.poly(F(soft([(cu - w * 0.22, vb), (cu - w * 0.22, vt + 5), (cu, vt + 3), (cu + w * 0.22, vt + 5),
                       (cu + w * 0.22, vb)], 3, 16)), "$tuft", smooth=True, stroke="none")
    part(r, F, "paste", (u0 + u1) / 2, vt)
    r.draw("paste")
    Ph = P["Ph"]
    blob = [(u0 + 2, vt + 2), (u0 + 4, vt - Ph * 0.8), (u0 + w * 1.2, vt - Ph), (u0 + w * 2.2, vt - Ph * 0.75),
            (u0 + w * 3.2, vt - Ph * 1.05), (u1 + 2, vt - Ph * 0.9), (u1 + 6, vt - Ph * 0.2), (u1 + 1, vt + 2)]
    r.poly(F(soft(blob, [4, 6, 6, 6, 6, 6, 4, 3], 40)), "$gel", smooth=True)
    stripe = [(u0 + 8, vt - Ph * 0.45), (u0 + w * 1.3, vt - Ph * 0.62), (u0 + w * 2.3, vt - Ph * 0.4),
              (u0 + w * 3.2, vt - Ph * 0.6), (u1 - 1, vt - Ph * 0.5)]
    r.line(F(stripe), "#ffffff", 3.2, smooth=True)
    r.draw()
    grip(r, F, P)


def draw_simple(r, P, F):
    L, Hw, Hh = P["L"], P["Hw"], P["Hh"]
    part(r, F, "body", 0, 0)
    pts = outline(P)
    r.poly(F(fillet(pts, [4, 2, 2, 2, 2, 2, 3, 3, 2, 2, 2, 2, 2, 4], 3)), "$plastic")
    inner = outline(P, [(u, w - 1.5) for u, w in stations(P)])
    inner = [(max(1.5, min(L - 1.5, u)), v) for u, v in inner]
    lit, dark = shade_split(inner, (0, Hw * 0.3), (L, Hh * 0.3), least=3)
    if dark:
        r.poly(F(dark), "$plastic.shade", stroke="none")
    ins = [(L * 0.13, -Hw * 0.55), (L * 0.42, -Hw * 0.55), (L * 0.44, -Hw * 0.1), (L * 0.42, Hw * 0.25),
           (L * 0.13, Hw * 0.25), (L * 0.11, -Hw * 0.1)]
    r.poly(F(ins), "$rubber", stroke="none")
    u0, u1, vb, vt = bristle_box(P)
    part(r, F, "bristles", (u0 + u1) / 2, vb)
    blk = [(u0, vb + 5), (u0, vt), (u1, vt), (u1, vb + 5)]
    r.poly(F(fillet(blk, [0, 2, 2, 0], 3)), "$bristle")
    n = 4
    w = (u1 - u0) / n
    for k in (1, 3):
        r.poly(F([(u0 + w * k + 1, vb), (u0 + w * k + 1, vt + 2.5), (u0 + w * (k + 1) - 1, vt + 2.5),
                  (u0 + w * (k + 1) - 1, vb)]), "$tuft", stroke="none")
    part(r, F, "paste", (u0 + u1) / 2, vt)
    r.draw("paste")
    Ph = P["Ph"]
    gel = [(u0 + 1, vt + 1.5), (u0 + 3, vt - Ph * 0.85), (u0 + w * 1.5, vt - Ph), (u0 + w * 2.5, vt - Ph * 0.8),
           (u1 + 1, vt - Ph), (u1 + 5, vt - Ph * 0.3), (u1 + 1, vt + 1.5)]
    r.poly(F(fillet(gel, 2, 3)), "$gel")
    r.poly(F([(u0 + 6, vt - Ph * 0.4), (u0 + w * 1.5, vt - Ph * 0.62), (u0 + w * 2.5, vt - Ph * 0.42),
              (u1 - 1, vt - Ph * 0.62), (u1 - 1, vt - Ph * 0.36), (u0 + w * 2.5, vt - Ph * 0.16),
              (u0 + w * 1.5, vt - Ph * 0.36), (u0 + 6, vt - Ph * 0.14)]), "#ffffff", stroke="none")
    r.draw()
    grip(r, F, P)


def draw_professional(r, P, F):
    L, Hw, Nw, Hh = P["L"], P["Hw"], P["Nw"], P["Hh"]
    part(r, F, "body", 0, 0)
    pts = outline(P)
    r.poly(F(spline(pts, per=5)), "$plastic")
    r.poly(F(fillet([(10, Hw * 0.4), (L * 0.47, Hw * 0.42), (L * 0.6, Nw * 0.35), (L * 0.72, Nw * 0.35),
                     (L * 0.78, Hh * 0.4), (L - 6, Hh * 0.4), (L - 6, Hh - 1.5), (L * 0.77, Hh - 1.5),
                     (L * 0.7, Nw - 1.2), (L * 0.62, Nw - 1.2), (L * 0.48, Hw - 1.5), (10, Hw - 2.5)], 1.5, 3)),
           "$plastic.shade", stroke="none")
    r.poly(F(spline([(L * 0.12, -Hw * 0.5), (L * 0.27, -Hw * 0.62), (L * 0.42, -Hw * 0.5), (L * 0.44, Hw * 0.05),
                     (L * 0.27, Hw * 0.2), (L * 0.1, Hw * 0.05)], per=4)), "$rubber")
    r.poly(F([(L * 0.5, -Hw + 2.2), (L * 0.6, -Nw - 1.0), (L * 0.6, -Nw + 0.6), (L * 0.5, -Hw + 3.8)]), "#ffffff",
           stroke="none")
    r.poly(F([(L * 0.79, -Hh + 1.5), (L - 6, -Hh + 1.5), (L - 6, -Hh + 3), (L * 0.79, -Hh + 3)]), "#ffffff",
           stroke="none")
    u0, u1, vb, vt = bristle_box(P)
    part(r, F, "bristles", (u0 + u1) / 2, vb)
    Bh = P["Bh"]
    blk = [(u0, vb + 4), (u0, vt + Bh * 0.2), (u0 + (u1 - u0) * 0.45, vt + Bh * 0.08), (u1, vt), (u1, vb + 4)]
    r.poly(F(fillet(blk, [0, 1.5, 1, 1.5, 0], 3)), "$bristle")
    n = 5
    w = (u1 - u0) / n

    def top_at(u):
        if u <= u0 + (u1 - u0) * 0.45:
            t = (u - u0) / ((u1 - u0) * 0.45)
            return vt + Bh * (0.2 - 0.12 * t)
        t = (u - u0 - (u1 - u0) * 0.45) / ((u1 - u0) * 0.55)
        return vt + Bh * 0.08 * (1 - t)

    for k in (1, 3):
        a, b = u0 + w * k + 0.8, u0 + w * (k + 1) - 0.8
        r.poly(F([(a, vb), (a, top_at(a) + 1.5), (b, top_at(b) + 1.5), (b, vb)]), "$tuft", stroke="none")
    a = u1 - w * 0.55
    r.poly(F([(a, vb), (a, top_at(a) + 1.5), (u1 - 1, vt + 1.5), (u1 - 1, vb)]), "$bristle.shade", stroke="none")
    part(r, F, "paste", (u0 + u1) / 2, vt)
    r.draw("paste")
    Ph = P["Ph"]
    gel = spline([(u0 + 1, vt + Bh * 0.2 + 1), (u0 + 2, vt - Ph * 0.6), (u0 + w * 1.6, vt - Ph * 0.95),
                  (u0 + w * 3.0, vt - Ph * 0.75), (u1 - 2, vt - Ph * 1.05), (u1 + 5, vt - Ph * 0.55),
                  (u1 + 3, vt + 0.5), (u0 + (u1 - u0) * 0.5, vt + Bh * 0.08 + 0.5)], per=4)
    r.poly(F(gel), "$gel")
    r.poly(F(spline([(u0 + 5, vt - Ph * 0.3), (u0 + w * 1.6, vt - Ph * 0.62), (u0 + w * 3.0, vt - Ph * 0.42),
                     (u1 - 2, vt - Ph * 0.7), (u1 - 1, vt - Ph * 0.5), (u0 + w * 3.0, vt - Ph * 0.22),
                     (u0 + w * 1.6, vt - Ph * 0.4), (u0 + 5, vt - Ph * 0.12)], per=3)), "#ffffff", stroke="none")
    r.draw()
    grip(r, F, P)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "one soft blue hull with a fat grip and slim neck, a sky rubber inlay, scalloped white bristle "
                   "tufts",
        "simple": "cut-card blue handle with straight tapers, a faceted rubber inlay, a flat-topped bristle block, "
                  "one chord shade",
        "professional": "slim real-ratio blue brush with a rubber inlay, trimmed white and light blue bristle tufts, "
                        "underside shade and a gloss streak"}


def _make(style):
    r = Rig("Toothbrush", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, PROPS[style], Frame())
    r.ground()
    return r


def _size():
    """size_cm from the middle style (simple): real length REAL_L, drawn box at the lean."""
    r = _make("simple")
    from src.gallery.visuals import rigs as RG
    r.asset(style="simple", size_cm={"h": 1}, **META)
    x0, y0, x1, y1 = RG.bounds(RG.validate_rig(r.data)[0])
    k = REAL_L / PROPS["simple"]["L"]
    return {"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 2.0}


def build(style: str) -> Rig:
    r = _make(style)
    r.asset(style=style, size_cm=_size(), **META)
    r.view("side", {})
    r.state("dry", {"paste": {"swap": "plain"}})
    r.state("paste", {"paste": {"swap": "paste"}})
    r.data["description"] = (
        f"{style.capitalize()} toothbrush leaning at 40 degrees, butt on the ground, head up and right with the "
        f"bristles standing up: {LOOK[style]}. States dry / paste (a light blue gel ribbon with a white stripe on "
        "the bristles). Own motion shake (the brushing scrub). Holdable: the drawing-less 'grip' part mid-handle is "
        "the hand point; put it in a person's hand with attach {\"to\": <person>, \"part\": \"hand_r\", "
        "\"point\": \"centre\"} (or pin the hand to 'grip').")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "toothbrush"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"toothbrush-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
