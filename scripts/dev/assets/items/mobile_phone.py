#!/usr/bin/env python3
""""mobile phone" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) + screen (std screen, the glass laid on the face), the same in every style;
- ``PROPS``: proportions per style (height, width, corner radius, bezel, side-edge depth);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded one soft hull, simple straight-sided card with a
  chord shade, professional real-ratio slab with a gloss streak);
- ``build(style)``: skeleton + drawing + metadata + the front view + states (on = lit screen, off = dark glass).

    python scripts/dev/assets/items/mobile_phone.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/mobile_phone.py --style simple --save

Drawn front (items table): the phone stands upright, its screen to the viewer, the right edge showing a little
(the far side, in the shade tone). Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="mobile_phone", name="mobile phone", emoji="1F4F1", group="objects", subgroup="phone",
            tags=["phone", "smartphone", "mobile", "cell phone", "call", "message", "screen"], kind="object",
            template="object_rigid", size_cm={"h": 15, "w": 7.6, "d": 0.8}, drawn="front", main="case", tier=1,
            aliases=["smartphone", "cell phone", "phone", "mobile"])

SKELETON = {"body": (None, 0), "screen": ("body", 2)}

PROPS = {
    "rounded": {"H": 150, "W": 82, "e": 7, "rr": 22, "b": 10, "top": 20, "bot": 30},
    "simple": {"H": 154, "W": 80, "e": 6, "rr": 9, "b": 7, "top": 15, "bot": 15},
    "professional": {"H": 158, "W": 76, "e": 5, "rr": 11, "b": 3.5, "top": 6, "bot": 6},
}


def joints(P):
    return {"body": (0.0, -P["H"] / 2), "screen": (0.0, -P["H"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def round_corners(pts, rad, n=6):
    """Closed polygon with every corner filleted (quadratic) at ``rad``: straight sides, round corners."""
    out, k = [], len(pts)
    for i, (x, y) in enumerate(pts):
        (ax, ay), (bx, by) = pts[i - 1], pts[(i + 1) % k]
        ua, ub = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
        cut = min(rad, ua * 0.45, ub * 0.45)
        p0 = (x + (ax - x) / ua * cut, y + (ay - y) / ua * cut)
        p1 = (x + (bx - x) / ub * cut, y + (by - y) / ub * cut)
        for j in range(n + 1):
            t = j / n
            out.append([round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * x + t * t * p1[0], 2),
                        round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * y + t * t * p1[1], 2)])
    return out


def face_box(P):
    W, H, e = P["W"], P["H"], P["e"]
    x0 = -(W + e) / 2
    return x0, -H, x0 + W, 0.0


def glass_box(P):
    x0, y0, x1, y1 = face_box(P)
    return x0 + P["b"], y0 + P["top"], x1 - P["b"], y1 - P["bot"]


def tiles(P, cols, rows, gap, top_pad, size=None):
    """App tile squares on the glass: (x, y, s) top-left corner and side."""
    gx0, gy0, gx1, gy1 = glass_box(P)
    s = size or (gx1 - gx0 - gap * (cols + 1)) / cols
    out = []
    for j in range(rows):
        for i in range(cols):
            out.append((gx0 + gap + i * (s + gap), gy0 + top_pad + j * (s + gap), s))
    return out


APP_HUES = ("$app1", "$app2", "$app3")


def rpath(r, x0, y0, x1, y1, rad, fill, **kw):
    """Rounded: a soft rounded rect as a path (quadratic corners), never a sharp poly."""
    rad = min(rad, (x1 - x0) / 2, (y1 - y0) / 2)
    d = (f"M {x0 + rad:.2f} {y0:.2f} L {x1 - rad:.2f} {y0:.2f} Q {x1:.2f} {y0:.2f} {x1:.2f} {y0 + rad:.2f} "
         f"L {x1:.2f} {y1 - rad:.2f} Q {x1:.2f} {y1:.2f} {x1 - rad:.2f} {y1:.2f} L {x0 + rad:.2f} {y1:.2f} "
         f"Q {x0:.2f} {y1:.2f} {x0:.2f} {y1 - rad:.2f} L {x0:.2f} {y0 + rad:.2f} Q {x0:.2f} {y0:.2f} "
         f"{x0 + rad:.2f} {y0:.2f} Z")
    return r.path(d, fill, **kw)


def draw_rounded(r, J, P):
    x0, y0, x1, y1 = face_box(P)
    rr, e = P["rr"], P["e"]
    part(r, J, "body")
    rpath(r, x0, y0, x1 + e, y1, rr, "$case.shade")
    rpath(r, x0, y0, x1, y1, rr, "$case", stroke="none")
    cy = y1 - P["bot"] / 2
    r.circle((x0 + x1) / 2, cy, 8.5, "$case.shade", stroke="none")
    r.ellipse((x0 + x1) / 2, y0 + P["top"] / 2, 12, 3.2, "$case.shade", stroke="none")
    part(r, J, "screen")
    gx0, gy0, gx1, gy1 = glass_box(P)
    rpath(r, gx0, gy0, gx1, gy1, 9, "$display", stroke="none")
    for k, (x, y, s) in enumerate(tiles(P, 2, 2, 9, 10)):
        rpath(r, x, y, x + s, y + s, 8, APP_HUES[k % 3] if k < 3 else "$app1", stroke="none")
    rpath(r, gx0 + 9, gy1 - 18, gx1 - 9, gy1 - 8, 5, "$app2", stroke="none")
    r.draw("off")
    rpath(r, gx0, gy0, gx1, gy1, 9, "$glass", stroke="none")
    r.draw()


def draw_simple(r, J, P):
    x0, y0, x1, y1 = face_box(P)
    rr, e = P["rr"], P["e"]
    part(r, J, "body")
    r.poly(round_corners(box(x0, y0, x1 + e, y1), rr, n=3), "$case.shade")
    r.poly(round_corners(box(x0, y0, x1, y1), rr, n=3), "$case", stroke="none")
    r.poly([[x1 - 1, y0 + P["H"] * 0.52], [x1 - 1, y1 - rr * 0.6], [x1 - rr * 0.6, y1 - 1],
            [x0 + P["W"] * 0.38, y1 - 1]], "$case.shade", stroke="none")
    r.poly(box((x0 + x1) / 2 - 10, y0 + 5.5, (x0 + x1) / 2 + 10, y0 + 9.5), "$bezel", stroke="none")
    r.poly(box((x0 + x1) / 2 - 9, y1 - 9.5, (x0 + x1) / 2 + 9, y1 - 5.5), "$bezel", stroke="none")
    part(r, J, "screen")
    gx0, gy0, gx1, gy1 = glass_box(P)
    glass = round_corners(box(gx0, gy0, gx1, gy1), 3, n=2)
    r.poly(glass, "$display", stroke="none")
    r.poly([[gx1, gy0 + (gy1 - gy0) * 0.55], [gx1, gy1], [gx0 + (gx1 - gx0) * 0.3, gy1]], "$display.shade",
           stroke="none")
    for k, (x, y, s) in enumerate(tiles(P, 3, 3, 6, 8)):
        r.poly(round_corners(box(x, y, x + s, y + s), 2, n=2), APP_HUES[k % 3], stroke="none")
    r.draw("off")
    r.poly(glass, "$glass", stroke="none")
    r.poly([[gx1, gy0 + (gy1 - gy0) * 0.55], [gx1, gy1], [gx0 + (gx1 - gx0) * 0.3, gy1]], "$glass.shade",
           stroke="none")
    r.draw()


def GLOSS(gx0, gy0):
    """One slim diagonal gloss streak across the glass's top-left corner (above the icons)."""
    return [[gx0 + 2.5, gy0 + 17], [gx0 + 16, gy0 + 3.5], [gx0 + 22, gy0 + 3.5], [gx0 + 2.5, gy0 + 23]]


def draw_professional(r, J, P):
    x0, y0, x1, y1 = face_box(P)
    rr, e, H = P["rr"], P["e"], P["H"]
    part(r, J, "body")
    r.poly(box(x0 - 2, y0 + H * 0.2, x0 + 2, y0 + H * 0.27), "$case")
    r.poly(box(x0 - 2, y0 + H * 0.3, x0 + 2, y0 + H * 0.37), "$case")
    r.poly(round_corners(box(x0, y0, x1 + e, y1), rr), "$case.shade")
    r.poly(round_corners(box(x0, y0, x1, y1), rr), "$case")
    r.poly(round_corners(box(x0 + 2, y0 + 2, x1 - 2, y1 - 2), rr - 2), "$bezel", stroke="none")
    part(r, J, "screen")
    gx0, gy0, gx1, gy1 = glass_box(P)
    gx0, gx1 = x0 + P["b"], x1 - P["b"]
    glass = round_corners(box(gx0, gy0, gx1, gy1), rr - 3.5)
    r.poly(glass, "$display")
    r.poly([[gx1, gy0 + (gy1 - gy0) * 0.5], [gx1, gy1 - 6], [gx1 - 6, gy1], [gx0 + (gx1 - gx0) * 0.35, gy1]],
           "$display.shade", stroke="none")
    for k, (x, y, s) in enumerate(tiles(P, 4, 3, 4.6, 24)):
        r.poly(round_corners(box(x, y, x + s, y + s), 3, n=3), APP_HUES[k % 3], stroke="none")
    dock = round_corners(box(gx0 + 4, gy1 - 20, gx1 - 4, gy1 - 6), 5, n=3)
    r.poly(dock, "$display.light", stroke="none")
    for i, (x, y, s) in enumerate(tiles(P, 4, 1, 4.6, 0)):
        yy = gy1 - 18.5
        r.poly(round_corners(box(x + 1.5, yy, x + s - 1.5, yy + s - 3), 3, n=3), APP_HUES[(i + 1) % 3],
               stroke="none")
    r.poly(GLOSS(gx0, gy0), "#ffffff", stroke="none")
    r.draw("off")
    r.poly(glass, "$glass")
    r.poly([[gx1, gy0 + (gy1 - gy0) * 0.5], [gx1, gy1 - 6], [gx1 - 6, gy1], [gx0 + (gx1 - gx0) * 0.35, gy1]],
           "$glass.shade", stroke="none")
    r.poly(GLOSS(gx0, gy0), "$glass.light", stroke="none")
    r.draw()
    cx = (x0 + x1) / 2
    pill = round_corners(box(cx - 9, gy0 + 3, cx + 9, gy0 + 8), 2.5, n=3)
    for name in ("plain", "off"):
        p = next(q for q in r.data["parts"] if q["id"] == "screen")
        tgt = p["shapes"] if name == "plain" else p["swaps"]["off"]["shapes"]
        tgt.append({"type": "poly", "points": pill, "fill": "$cam", "stroke": "none"})


COLOURS = {
    "rounded": {"case": "#3d8bff", "display": "#bfe3ff", "glass": "#26364f", "app1": "#ffd23f", "app2": "#5cc46a",
                "app3": "#e8443a", "line": "#143468"},
    "simple": {"case": "#3d8bff", "bezel": "#1f4d8f", "display": "#bfe3ff", "glass": "#3a4a66",
               "app1": "#ffd23f", "app2": "#5cc46a", "app3": "#e8443a", "line": "#1f4d8f"},
    "professional": {"case": "#3a7cc4", "bezel": "#262b33", "display": "#9cc6ee", "glass": "#4a5868",
                     "app1": "#e2b843", "app2": "#4e9a58", "app3": "#c94a3f", "cam": "#15181d", "line": "#1d3e62"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the phone: the shared skeleton and metadata, that style's drawing, the view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Mobile phone", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("front", {})
    r.state("on", {"screen": {"swap": "plain"}})
    r.state("off", {"screen": {"swap": "off"}})
    r.data["description"] = (f"{style.capitalize()} blue mobile phone (smartphone), seen from the front, upright; "
                             "states on (lit screen with app tiles) and off (dark glass).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "mobile_phone"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mobile_phone-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
