#!/usr/bin/env python3
""""telephone" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the desk set on y 0, rotary dial on its front) + handset (std prop, resting on the
  cradle), the same in every style;
- ``PROPS``: proportions per style (base widths / height, handset span, cup and handle sizes, dial radius);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded soft toy hulls, simple cut-card polys with
  chord shades and a faceted dial, professional real-ratio contours with shade, gloss and a finger stop);
- ``build(style)``: skeleton + drawing + metadata + the side view + states (on_hook, off_hook: the handset lifted).

    python scripts/dev/assets/items/telephone.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/telephone.py --style simple --save

Drawn side (template): the classic desk set seen along its long side: a wedge base with the dial facing the
viewer, the handset lying across the cradle, earpiece left. Rig coords: y down, ground at y 0, x 0 under the
centre; light from the top left. The sway motion (items row) rattles the handset on its cradle: ringing.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, in_px  # noqa: E402

META = dict(id="telephone", name="telephone", emoji="260E FE0F", group="objects", subgroup="phone",
            tags=["telephone", "phone", "landline", "rotary phone", "call", "ring", "desk phone"], kind="object",
            template="object_rigid", size_cm={"h": 13, "w": 21}, drawn="side", main="body", tier=1,
            aliases=["phone", "landline", "rotary phone", "desk phone"])

SKELETON = {"body": (None, 0), "handset": ("body", 2)}

PROPS = {
    "rounded": {"bw": 94, "tw": 58, "bh": 68, "hx": 84, "ci": 36, "gap": 24, "th": 20, "dr": 24, "rad": 16},
    "simple": {"bw": 92, "tw": 56, "bh": 64, "hx": 84, "ci": 38, "gap": 20, "th": 17, "dr": 23, "rad": 5},
    "professional": {"bw": 86, "tw": 54, "bh": 70, "hx": 84, "ci": 40, "gap": 20, "th": 16, "dr": 22, "rad": 6},
}


def joints(P):
    return {"body": (0.0, -P["bh"] / 2), "handset": (0.0, -P["bh"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="prop" if pid == "handset" else pid, z=z)


def round_corners(pts, rad, n=6):
    """Closed polygon with every corner filleted (quadratic) at ``rad`` (a number or one per corner)."""
    out, k = [], len(pts)
    for i, (x, y) in enumerate(pts):
        rr = rad[i] if isinstance(rad, (list, tuple)) else rad
        (ax, ay), (bx, by) = pts[i - 1], pts[(i + 1) % k]
        ua, ub = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
        cut = min(rr, ua * 0.45, ub * 0.45)
        if cut <= 0.01:
            out.append([x, y])
            continue
        p0 = (x + (ax - x) / ua * cut, y + (ay - y) / ua * cut)
        p1 = (x + (bx - x) / ub * cut, y + (by - y) / ub * cut)
        for j in range(n + 1):
            t = j / n
            out.append([round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * x + t * t * p1[0], 2),
                        round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * y + t * t * p1[1], 2)])
    return out


def base_pts(P, bottom=0.0):
    """The wedge base: bottom (y = bottom) to the cradle top (y = -bh); sides straight."""
    bw, tw, bh = P["bw"], P["tw"], P["bh"]
    xb = bw - (bw - tw) * (-bottom / bh)
    return [[-xb, bottom], [xb, bottom], [tw, -bh], [-tw, -bh]]


def handset_pts(P, flare=4.0):
    """The handset as one outline: the handle across the top, a cup down at each end onto the cradle (earpiece
    left, mouthpiece right), the opening under the handle between the cups."""
    bh, hx, ci, gap, th = P["bh"], P["hx"], P["ci"], P["gap"], P["th"]
    yc = -bh + 2
    yh = yc - gap
    yt = yh - th
    return [[-hx + 10, yt], [hx - 10, yt], [hx, yt + th * 0.7], [hx - 4 + flare, yc], [ci, yc],
            [ci + 9, yh], [0, yh - 3], [-ci - 9, yh], [-ci, yc], [-hx + 4 - flare, yc], [-hx, yt + th * 0.7]]


def ring(cx, cy, rr, n, a0=0.0):
    return [[round(cx + rr * math.cos(math.radians(a0 + 360 * i / n)), 2),
             round(cy + rr * math.sin(math.radians(a0 + 360 * i / n)), 2)] for i in range(n)]


def holes(P, n=8, span=270.0, start=-30.0):
    """Finger-hole centres round the dial (gap at the lower right for the finger stop)."""
    cx, cy, dr = 0.0, -P["bh"] * 0.47, P["dr"]
    rr = dr * 0.64
    return [(cx + rr * math.cos(math.radians(start - span * i / (n - 1))),
             cy + rr * math.sin(math.radians(start - span * i / (n - 1)))) for i in range(n)]


def dial_c(P):
    return 0.0, -P["bh"] * 0.47


def draw_rounded(r, J, P):
    part(r, J, "body")
    r.poly(round_corners(base_pts(P), P["rad"], n=4), "$body", smooth=True)
    lower = round_corners(base_pts(P), P["rad"], n=8)
    r.poly([p for p in lower if p[1] > -12] + [[base_pts(P, -10)[1][0], -10], [base_pts(P, -10)[0][0], -10]],
           "$body.shade", stroke="none")
    cx, cy = dial_c(P)
    dr = P["dr"]
    r.circle(cx, cy, dr, "$dial", stroke="none")
    r.poly(crescent(cx, cy, dr - 1, dr - 1, -20, 110, 4.5), "$dial.shade", smooth=True, stroke="none")
    for hx_, hy in holes(P, n=7, span=260):
        r.circle(hx_, hy, 3.8, "$hole", stroke="none")
    r.circle(cx, cy, 6.5, "$body", stroke="none")
    part(r, J, "handset")
    r.poly(round_corners(handset_pts(P, flare=5), [10, 10, 10, 8, 6, 8, 12, 8, 6, 8, 10], n=4), "$body",
           smooth=True)


def draw_simple(r, J, P):
    part(r, J, "body")
    base = round_corners(base_pts(P), P["rad"], n=3)
    r.poly(base, "$body")
    lit, dark = chord_split(base, (-P["bw"] * 0.2, 0), (P["tw"] + 6, -P["bh"] * 0.62), least=6)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    cx, cy = dial_c(P)
    dr = P["dr"]
    dial = ring(cx, cy, dr, 12, a0=15)
    r.poly(dial, "$dial", stroke="none")
    lit, dark = chord_split(dial, (cx - dr, cy + dr * 0.55), (cx + dr, cy - dr * 0.2), least=4)
    if dark:
        r.poly(dark, "$dial.shade", stroke="none")
    for hx_, hy in holes(P, n=7, span=260):
        r.poly(ring(hx_, hy, 3.9, 6, a0=30), "$hole", stroke="none")
    r.poly(ring(cx, cy, 6.5, 6, a0=0), "$body", stroke="none")
    part(r, J, "handset")
    hs = round_corners(handset_pts(P, flare=3), P["rad"], n=3)
    r.poly(hs, "$body")
    yc = -P["bh"] + 2
    lit, dark = chord_split(hs, (P["ci"] + 14, yc + 1), (P["hx"] + 8, yc - P["gap"] - P["th"] + 6), least=5)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")


def draw_professional(r, J, P):
    bw, tw, bh = P["bw"], P["tw"], P["bh"]
    part(r, J, "body")
    base = round_corners(base_pts(P), [3, 3, P["rad"], P["rad"]], n=6)
    r.poly(base, "$body")
    r.poly([p for p in base if p[1] > -7] + [[base_pts(P, -6)[1][0] - 0.5, -6], [base_pts(P, -6)[0][0] + 0.5, -6]],
           "$body.shade", stroke="none")
    def side_x(y):
        return tw + (bw - tw) * (1 + y / bh)
    r.poly([[side_x(-bh + 9) - 3.5, -bh + 9], [side_x(-bh + 9) - 2.5, -bh + 9], [side_x(-7) - 3, -7],
            [side_x(-7) - 9, -7]], "$body.shade", stroke="none")
    r.poly([[-tw + 8, -bh + 5], [-tw + 30, -bh + 5], [-tw + 26, -bh + 8.5], [-tw + 6, -bh + 8.5]], "$body.light",
           stroke="none")
    cx, cy = dial_c(P)
    dr = P["dr"]
    r.circle(cx, cy, dr, "$dial")
    r.poly(crescent(cx, cy, dr - 1, dr - 1, -10, 120, 4), "$dial.shade", smooth=True, stroke="none")
    for hx_, hy in holes(P, n=10, span=290, start=-25):
        r.circle(hx_, hy, 2.9, "$hole", stroke="none")
    a = math.radians(40)
    r.poly([[cx + (dr - 9) * math.cos(a) - 1.2, cy + (dr - 9) * math.sin(a) + 1.2],
            [cx + (dr + 1) * math.cos(a) - 1.2, cy + (dr + 1) * math.sin(a) + 1.2],
            [cx + (dr + 1) * math.cos(a) + 1.2, cy + (dr + 1) * math.sin(a) - 1.2],
            [cx + (dr - 9) * math.cos(a) + 1.2, cy + (dr - 9) * math.sin(a) - 1.2]], "$metal", stroke="none")
    r.circle(cx, cy, 6.5, "$label")
    part(r, J, "handset")
    hs = round_corners(handset_pts(P, flare=4), [6, 6, 7, 5, 3, 6, 10, 6, 3, 5, 7], n=6)
    r.poly(hs, "$body")
    yt = -bh + 2 - P["gap"] - P["th"]
    for s in (-1, 1):
        r.poly([[s * (P["ci"] + 2.5), -bh + 0.5], [s * (P["hx"] - 3), -bh + 0.5], [s * (P["hx"] - 3.4), -bh - 3.5],
                [s * (P["ci"] + 3.2), -bh - 3.5]], "$body.shade", stroke="none")
    r.poly([[-P["hx"] + 14, yt + 3], [-P["hx"] + 46, yt + 3], [-P["hx"] + 42, yt + 6.5],
            [-P["hx"] + 12, yt + 6.5]], "$body.light", stroke="none")


COLOURS = {
    "rounded": {"body": "#e8443a", "dial": "#fff3dc", "hole": "#4a4f5a", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "dial": "#fff3dc", "hole": "#4a4f5a", "line": "#94261f"},
    "professional": {"body": "#c94a3f", "dial": "#f8efdc", "hole": "#3a3f47", "metal": "#c4cad1",
                     "label": "#f8efdc", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the telephone: the shared skeleton and metadata, that style's drawing, the view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Telephone", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("on_hook", {"handset": {"swap": "plain", "x": 0, "y": 0, "rotate": 0}})
    r.state("off_hook", {"handset": {"swap": "plain", "x": in_px(-14), "y": in_px(-34), "rotate": -16}})
    r.data["description"] = (f"{style.capitalize()} red rotary desk telephone, seen from the side: wedge base with "
                             "a cream dial, the handset across the cradle; states on_hook and off_hook (handset "
                             "lifted); sway rattles the handset (ringing).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "telephone"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"telephone-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
