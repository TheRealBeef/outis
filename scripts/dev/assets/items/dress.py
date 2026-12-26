#!/usr/bin/env python3
"""Dress in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the bodice with its straps, scoop neckline and the waist sash with a bow) + prop (std
  prop: the flared skirt, its joint at the waist centre, behind the sash) + wear (drawing-less: the shoulder line,
  where the dress hangs on a wearer's chest), the same in every style;
- ``PROPS``: proportions per style (neck, straps, bust, waist, sash, hem flare);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + colour variants.

    python scripts/dev/assets/items/dress.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/dress.py --style simple --save

Drawn face-on (template view "side" = the face it is known by): a sleeveless A-line dress laid out flat. Default
motion sway (items row): the skirt swishes about the waist (turns a little and flares) while the dress rocks.
Styles differ by shape language: rounded = one soft chunky bodice blob and a bell skirt, a soft shade band down
the right; simple = a straight-sided bodice and a trapezoid skirt cut by one hard chord shade; professional = a
fitted bodice, a long A-line skirt with a soft wavy hem, fold creases, a shade side and a gloss streak.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="dress", name="dress", emoji="1F457", group="objects", subgroup="clothing",
            tags=["dress", "clothing", "clothes", "frock", "gown", "fashion", "wear", "wearable"], kind="object",
            template="object_rigid", drawn="side", main="dress", tier=1)
REAL_H = 100

# part id: (parent, z, std); the skirt hangs behind the bodice (its top under the sash)
SKELETON = {"body": (None, 0, "body"), "prop": ("body", -1, "prop"), "wear": ("body", 1, None)}

PROPS = {
    "rounded": {"H": 146, "ni": 16, "no": 31, "nd": 24, "bw": 37, "ay": 112, "ww": 31, "wy": 84, "sh": 14,
                "hw": 62, "hc": 9, "bow": 13},
    "simple": {"H": 148, "ni": 15, "no": 28, "nd": 22, "bw": 33, "ay": 114, "ww": 26, "wy": 88, "sh": 11,
               "hw": 58, "hc": 0, "bow": 11},
    "professional": {"H": 152, "ni": 14, "no": 24, "nd": 22, "bw": 29, "ay": 118, "ww": 21, "wy": 92, "sh": 8,
                     "hw": 54, "hc": 5, "bow": 10},
}


def joints(P):
    return {"body": (0.0, 0.0), "prop": (0.0, -P["wy"] + P["sh"] / 2), "wear": (0.0, -P["H"] + 4)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(right):
    """A symmetric outline from its right half (top centre -> bottom centre): the left half mirrored back up."""
    left = [[-x, y] for x, y in reversed(right) if abs(x) > 0.01]
    return [list(p) for p in right] + left


def bodice_half(P, curve=True):
    """Right half of the bodice, from the neckline's bottom (centre) round to the waist centre (below the sash)."""
    H, ni, no, nd, bw, ay, ww, wy = (P[k] for k in ("H", "ni", "no", "nd", "bw", "ay", "ww", "wy"))
    pts = [[0, -H + nd]]
    if curve:
        for j in range(1, 5):
            t = j / 5
            pts.append([round(ni * math.sin(t * math.pi / 2), 2), round(-H + nd * (1 - t ** 1.6), 2)])
    pts += [[ni, -H], [no, -H]]
    if curve:
        for j in range(1, 4):
            t = j / 4
            pts.append([round(no + (bw - no) * t ** 2, 2), round(-H + (H - ay) * math.sin(t * math.pi / 2), 2)])
    pts += [[bw, -ay], [ww, -wy + 2], [ww, -wy + P["sh"] + 2], [0, -wy + P["sh"] + 2]]
    return pts


def skirt_pts(P, wave=0.0, n=3, step=12):
    """The skirt: top under the sash (waist), flaring to the hem; the hem's centre on y 0, corners up hc, ``wave``
    px folds (n per half)."""
    ww, wy, hw, hc = P["ww"], P["wy"], P["hw"], P["hc"]
    top = -wy + P["sh"] * 0.2
    hem = []
    m = 24
    for j in range(m + 1):
        x = hw - 2 * hw * j / m
        u = abs(x) / hw
        y = -hc * u ** 2 - wave * (0.5 - 0.5 * math.cos(2 * math.pi * n * u))
        hem.append([round(x, 2), round(y, 2)])
    return [[-ww + 1, top], [ww - 1, top]] + hem


def draw_rounded(r, J, P):
    part(r, J, "body")
    bod = soft(mirror(bodice_half(P, curve=False)), [12, 4, 6, 14, 6, 3, 3, 3, 6, 14, 6, 4], count=56)
    r.poly(bod, "$dress", smooth=True)
    ww, wy, sh = P["ww"], P["wy"], P["sh"]
    sash = soft([[-ww - 2, -wy], [ww + 2, -wy], [ww + 2, -wy + sh], [-ww - 2, -wy + sh]], 6, count=32)
    r.poly(sash, "$sash", smooth=True)
    b, cy = P["bow"], -wy + sh / 2
    r.ellipse(-b * 0.55, cy, b * 0.62, sh * 0.42, "$sash.shade", rotate=-14, stroke="none")
    r.ellipse(b * 0.55, cy, b * 0.62, sh * 0.42, "$sash.shade", rotate=14, stroke="none")
    r.ellipse(0, cy, b * 0.26, sh * 0.34, "$dress", stroke="none")
    part(r, J, "prop")
    sk = soft(skirt_pts(P), [4, 4, 16] + [0] * 23 + [16], count=60)
    r.poly(sk, "$dress", smooth=True)
    hw, hc = P["hw"], P["hc"]
    band = [[ww, -wy + sh + 3], [hw - 9, -hc - 7], [hw * 0.6, -hc - 4], [ww * 0.78, -wy + sh + 6]]
    r.poly(soft(band, 6, count=24), "$dress.shade", smooth=True, stroke="none")
    part(r, J, "wear")


def draw_simple(r, J, P):
    part(r, J, "body")
    half = bodice_half(P, curve=False)
    half[0:1] = [[0, -P["H"] + P["nd"]], [P["ni"] * 0.6, -P["H"] + P["nd"] * 0.55]]
    bod = [list(p) for p in fillet(mirror(half), 2.5, 3)]
    r.poly(bod, "$dress")
    a, b = (-P["bw"], -P["wy"] + P["sh"] + 6), (P["bw"] + 6, -P["H"] + 6)
    dark = shade_split(bod, a, b, least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$dress.shade", stroke="none")
    ww, wy, sh = P["ww"], P["wy"], P["sh"]
    r.rect(-ww - 2, -wy, 2 * ww + 4, sh, "$sash", r=1.5)
    bw = P["bow"]
    cy = -wy + sh / 2
    r.poly([[0, cy], [-bw, cy - sh * 0.42], [-bw, cy + sh * 0.42]], "$sash.shade", stroke="none")
    r.poly([[0, cy], [bw, cy - sh * 0.42], [bw, cy + sh * 0.42]], "$sash.shade", stroke="none")
    part(r, J, "prop")
    hw = P["hw"]
    top = -wy + sh * 0.2
    sk = [list(p) for p in fillet([[-ww + 1, top], [ww - 1, top], [hw, 0], [-hw, 0]], [0, 0, 3, 3], 3)]
    r.poly(sk, "$dress")
    dark = shade_split(sk, (hw * 0.05, 2), (ww + 10, top - 2), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$dress.shade", stroke="none")
    part(r, J, "wear")


def draw_professional(r, J, P):
    part(r, J, "body")
    bod = [list(p) for p in even(fillet(mirror(bodice_half(P)), 2, 3), 2.5)]
    r.poly(bod, "$dress", smooth=True)
    H, bw, ay, ww, wy, sh, no = (P[k] for k in ("H", "bw", "ay", "ww", "wy", "sh", "no"))
    r.poly([[no - 3, -H + 2], [no - 0.5, -H + 2], [bw - 1.2, -ay], [ww - 1, -wy + 2], [ww - 6, -wy + 2],
            [bw - 7, -ay + 2], [no - 4, -H + 10]], "$dress.shade", stroke="none")
    r.poly(soft([[-bw + 9, -ay - 6], [-bw + 13, -ay - 2], [-ww + 8, -wy + 8], [-ww + 5, -wy + 10]], 2, count=16),
           "$dress.light", smooth=True, stroke="none")
    r.rect(-ww - 1, -wy, 2 * ww + 2, sh, "$sash", r=1.5)
    b, cy = P["bow"], -wy + sh / 2
    r.poly(soft([[-1, cy], [-b, cy - sh * 0.62], [-b - 1, cy + sh * 0.5]], 1.5, count=12), "$sash", smooth=True)
    r.poly(soft([[1, cy], [b, cy - sh * 0.62], [b + 1, cy + sh * 0.5]], 1.5, count=12), "$sash", smooth=True)
    r.poly([[-1.5, cy], [-4, cy + 14], [-1, cy + 13], [0, cy + 3]], "$sash", stroke="none")
    r.ellipse(0, cy, 2.6, sh * 0.42, "$sash.shade", stroke="none")
    part(r, J, "prop")
    hw = P["hw"]
    sk = [list(p) for p in even(fillet(skirt_pts(P, wave=3.0, n=3), [0, 0] + [2] * 25, 3), 2.5)]
    r.poly(sk, "$dress", smooth=True)
    top = -wy + sh * 0.2
    r.poly([[ww - 2, top + 2], [ww - 0.8, top + 2], [hw - 2, -P["hc"] - 1.5], [hw * 0.74, -P["hc"] * 0.5 - 3],
            [ww - 8, top + 8]], "$dress.shade", stroke="none")
    for xt, xb in ((-ww * 0.45, -hw * 0.5), (ww * 0.2, hw * 0.18)):
        r.poly([[xt - 0.6, top + 10], [xt + 0.6, top + 10], [xb + 2.2, -4], [xb - 2.2, -4]], "$dress.shade",
               stroke="none")
    r.poly(soft([[-ww + 4, top + 8], [-ww + 1, top + 12], [-hw * 0.72, -16], [-hw * 0.66, -18]], 2, count=16),
           "$dress.light", smooth=True, stroke="none")
    part(r, J, "wear")


COLOURS = {
    "rounded": {"dress": "#3d8bff", "sash": "#fff3dc", "line": "#143468"},
    "simple": {"dress": "#3d8bff", "sash": "#fff3dc", "line": "#1f4f99"},
    "professional": {"dress": "#3a7cc4", "sash": "#f8efdc", "line": "#17324f"},
}
VARIANTS = {
    "red": {"rounded": {"dress": "#e8443a", "line": "#5a1410"}, "simple": {"dress": "#e8443a", "line": "#8b2822"},
            "professional": {"dress": "#c94a3f", "line": "#50201b"}},
    "pink": {"rounded": {"dress": "#ff8fa3", "line": "#6b1f30"}, "simple": {"dress": "#ff8fa3", "line": "#a3405a"},
             "professional": {"dress": "#d97a92", "line": "#5a2533"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the dress: the shared skeleton and metadata, that style's drawing, colour variants."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Dress", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0))}, **META)
    r.view("side", {})
    for name, by_style in VARIANTS.items():
        r.variant("colour", name, colours=by_style[style])
    sh_y = round(P["H"] - 4)
    r.wear("spine", "top", fit=1.5 if style == "rounded" else 1.25)
    r.data["description"] = (
        f"{style.capitalize()} sleeveless A-line dress laid out face-on: straps, a scoop neckline, a fitted bodice, "
        "a light waist sash with a bow and a flared knee-length skirt; blue, with red and pink colour variants. "
        "Default motion sway: the skirt (prop part, pivot at the waist) swishes and flares. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "dress"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"dress-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
