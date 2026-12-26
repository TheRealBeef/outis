#!/usr/bin/env python3
""""pilot" in every style (rounded, simple, professional) on the shared person body.

The body, head, hair, face, proportions and the gender / hair_style / skin_tone / beard variants come from
``_person_base.py``; this role adds the airline uniform: a navy jacket (main, shirt slot) with gold cuff stripes,
gold buttons and a gold wings badge, a white shirt V with a dark tie in the facing views, navy trousers, dark
shoes, and a peaked pilot cap (headwear: white crown, navy band, dark visor, gold wings badge; variant headwear
none). Any gender: the uniform is the same cut on every presentation. Hair defaults to cropped so it sits under
the cap. No held prop (hands stay free for every motion: wave, salute, point).

    python scripts/dev/assets/items/pilot.py                         # check sheets (no save)
    python scripts/dev/assets/items/pilot.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/pilot.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
from outis_anim import clip, split_pieces  # noqa: E402

META = dict(id="pilot", name="pilot", emoji="1F9D1 200D 2708 FE0F", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["pilot", "aviator", "airline", "captain", "flight", "plane", "job", "people", "character"],
            aliases=["aviator", "airline pilot", "captain", "airline captain"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#2f5bb8", "trousers": "#2f5bb8", "scarf": "#2f5bb8", "shoe": "#6a6e78",
                "cap": "#f6f8fb", "gold": "#ffd23f", "line": "#122a5c"},
    "simple": {"shirt": "#34589e", "trousers": "#2f4f8c", "scarf": "#2f4f8c", "shoe": "#6a6e78",
               "cap": "#f2f4f7", "gold": "#ffd23f", "line": "#1f3866"},
    "professional": {"shirt": "#2f4f80", "trousers": "#2a466f", "scarf": "#2a466f", "shoe": "#686c75",
                     "cap": "#eef1f5", "gold": "#e2b843", "line": "#1d3150",
                     "collar": "#eef1f5"},
}


def _wings(c: PB.Ctx, x, y, w, fill):
    """A gold wings badge: one swept poly (two blades meeting at a round centre boss), stroke none."""
    h = w * 0.4  # flat swept blades, tips a touch up, a round boss below the centre (never a crown's peaks)
    pts = [[x - w / 2, y - h * 0.35], [x - w * 0.12, y - h * 0.5], [x + w * 0.12, y - h * 0.5],
           [x + w / 2, y - h * 0.35], [x + w * 0.34, y + h * 0.02], [x + w * 0.13, y + h * 0.08],
           [x + w * 0.1, y + h * 0.5], [x - w * 0.1, y + h * 0.5], [x - w * 0.13, y + h * 0.08],
           [x - w * 0.34, y + h * 0.02]]
    c.r.poly(pts, fill, stroke="none", smooth=False)


def cap(c: PB.Ctx):
    """Peaked pilot cap: a white crown wider at the top, a navy band, a dark visor forward, a gold wings badge."""
    cx, cy, rx, ry = c.head
    s, v = c.style, c.view
    side, front = v == "side", v == "front"
    b0 = cy - ry * {"rounded": 0.6, "simple": 0.5, "professional": 0.48}[s]
    b1 = b0 - ry * {"rounded": 0.24, "simple": 0.3, "professional": 0.24}[s]
    ct = cy - ry * {"rounded": 1.32, "simple": 1.3, "professional": 1.2}[s]
    if side:
        bx0, bx1 = cx - rx * 1.0, cx + rx * 0.98
        tx0, tx1 = cx - rx * 1.14, cx + rx * 1.24
    elif front:
        bx0, bx1 = cx - rx * 1.02, cx + rx * 1.02
        tx0, tx1 = cx - rx * 1.26, cx + rx * 1.26
    else:
        bx0, bx1 = cx - rx * 0.98, cx + rx * 1.02
        tx0, tx1 = cx - rx * 1.12, cx + rx * 1.3
    if side:
        vx0 = cx + rx * 0.45
        visor = [[vx0, b0 - ry * 0.12], [cx + rx * 1.0, b0 - ry * 0.12], [cx + rx * 1.52, b0 + ry * 0.06],
                 [cx + rx * 1.44, b0 + ry * 0.16], [vx0, b0 + ry * 0.06]]
    elif front:
        pts = PB.ell(cx, b0 - ry * 0.06, rx * 0.95, ry * 0.26, 0, 180, 9)
        visor = [[cx + rx * 0.95, b0 - ry * 0.08]] + pts[1:-1] + [[cx - rx * 0.95, b0 - ry * 0.08]]
    else:
        pts = PB.ell(cx + rx * 0.35, b0 - ry * 0.06, rx * 0.95, ry * 0.24, 0, 180, 9)
        visor = [[cx + rx * 1.3, b0 - ry * 0.12]] + pts[1:-1] + [[cx - rx * 0.6, b0 - ry * 0.08]]
    if s == "rounded":
        c.pen.shape([[bx0, b0], [tx0, ct + ry * 0.12], [tx0 + rx * 0.22, ct], [tx1 - rx * 0.22, ct],
                     [tx1, ct + ry * 0.12], [bx1, b0]], "$cap")
    elif s == "simple":
        c.pen.shape([[bx0, b0], [tx0, ct + ry * 0.1], [tx0 + rx * 0.12, ct], [tx1 - rx * 0.12, ct],
                     [tx1, ct + ry * 0.1], [bx1, b0]], "$cap")
        c.r.poly([[bx1 - rx * 0.55, b1], [tx1 - rx * 0.06, ct + ry * 0.2], [bx1 - rx * 0.02, b1]],
                 "$cap.shade", stroke="none")
    else:
        c.pen.shape([[bx0, b0], [bx0 - rx * 0.03, b1], [tx0, ct + ry * 0.12], [tx0 + rx * 0.15, ct],
                     [tx1 - rx * 0.15, ct], [tx1, ct + ry * 0.12], [bx1 + rx * 0.03, b1], [bx1, b0]],
                    "$cap", tight=True)
        c.r.poly([[tx1 - rx * 0.05, ct + ry * 0.2], [tx1, ct + ry * 0.14], [bx1 + rx * 0.02, b1 - 0.6],
                  [bx1 - rx * 0.35, b1 - 0.6]], "$cap.shade", stroke="none")
    c.pen.shape(visor, "$cap", tight=True)
    c.pen.shape(visor, "$eye", tight=True, stroke="none")
    inset = 1.2 if s == "professional" else 1.8
    c.r.poly([[bx0 + inset, b0 - inset * 0.6], [bx0 + inset * 0.6, b1], [bx1 - inset * 0.6, b1],
              [bx1 - inset, b0 - inset * 0.6]], "$trousers", stroke="none", smooth=False)
    ww = rx * {"rounded": 0.95, "simple": 0.9, "professional": 0.8}[s]
    if side:
        wx, ww = cx + rx * 0.72, ww * 0.6
    elif front:
        wx = cx
    else:
        wx = cx + rx * 0.5
    _wings(c, wx, b1 - ry * 0.16, ww, "$gold")


def uniform(c: PB.Ctx):
    """White shirt V + dark tie (facing views), gold buttons, gold wings on the chest, gold epaulette tips."""
    x0, x1, top, waist, hem = c.torso
    w = x1 - x0
    s, v = c.style, c.view
    pro = s == "professional"
    k = max(0.8, c.k)
    cxm = {"side": x1 - w * 0.22, "front": (x0 + x1) / 2, "three_quarter": x0 + w * 0.58}[v]
    if v != "side":
        vw = w * (0.2 if v == "front" else 0.17)
        vy = top + (waist - top) * (0.42 if s != "rounded" else 0.36)
        y0 = top + (2.0 if pro else 2.6)
        c.r.poly([[cxm - vw, y0], [cxm + vw, y0], [cxm, vy]], "$cap", stroke="none", smooth=False)
        tw = {"rounded": 3.4, "simple": 3.0, "professional": 1.9}[s] * k
        c.r.poly([[cxm - tw * 0.6, y0 + 0.4], [cxm + tw * 0.6, y0 + 0.4], [cxm + tw, vy - tw * 1.3],
                  [cxm, vy - tw * 0.1], [cxm - tw, vy - tw * 1.3]], "$eye", stroke="none", smooth=False)
        br = {"rounded": 2.4, "simple": 2.4, "professional": 1.4}[s] * k
        for f in (0.62, 0.82):
            by = top + (waist - top) * f
            if s == "rounded":
                by = top + (waist - top) * (f - 0.08)
            c.r.poly(PB.ell(cxm + (0 if v == "front" else w * 0.03), by, br, br, 0, 360, 10)[:-1], "$gold",
                     stroke="none", smooth=s != "simple")
    else:
        br = {"rounded": 2.4, "simple": 2.4, "professional": 1.4}[s] * k
        for f in (0.55, 0.78):
            by = top + (waist - top) * (f - (0.08 if s == "rounded" else 0))
            c.r.poly(PB.ell(x1 - w * 0.12, by, br, br, 0, 360, 10)[:-1], "$gold", stroke="none",
                     smooth=s != "simple")
    bx = {"side": x1 - w * 0.2, "front": x0 + w * 0.73, "three_quarter": x0 + w * 0.76}[v]
    if s == "rounded":
        bx = {"side": x1 - w * 0.22, "front": x0 + w * 0.72, "three_quarter": x0 + w * 0.74}[v]
    by = top + (waist - top) * (0.24 if s != "rounded" else 0.3)
    ww = w * ({"front": 0.22, "three_quarter": 0.19, "side": 0.3}[v]) * (1.0 if pro else 1.1)
    _wings(c, bx, by, ww, "$gold")


OUTFIT = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", details=uniform,
                   headwear=cap, collar=False)

CUFF = {"rounded": (5.0, 4.4), "simple": (5.0, 4.6), "professional": (4.0, 2.6)}


def cuffs(r, style: str) -> None:
    """Gold cuff stripes on both sleeves, every view: a band clipped from each lower sleeve's own outline (so it
    stays inside the sleeve and turns with the forearm). Stroke none, the far one in the gold shade."""
    up, hgt = CUFF[style]
    for p in r.data["parts"]:
        if p["id"] not in ("arm_lower_r", "arm_lower_l"):
            continue
        far = p["id"].endswith("_l")
        drawings = [("", p.get("shapes") or [])] + [(n, d.get("shapes") or [])
                                                    for n, d in (p.get("swaps") or {}).items()]
        for name, shapes in drawings:
            body = next((sh for sh in shapes if sh.get("stroke") != "none"
                         and (sh.get("shape") == "capsule" or (sh.get("points") and sh.get("shape") in (None, "poly")))),
                        None)
            if body is None:
                continue
            fill = "$gold.shade" if (far and name not in ("front",) and not name.endswith("@front")) else "$gold"
            if body.get("shape") == "capsule":
                (ax, ay), (bx, by) = body["a"], body["b"]
                L = math.hypot(bx - ax, by - ay) or 1.0
                ux, uy = (bx - ax) / L, (by - ay) / L
                nx, ny = -uy, ux
                band = []
                for d, side in ((L - up - hgt, 1), (L - up, 1), (L - up, -1), (L - up - hgt, -1)):
                    rr = (body["r"] + (body["r2"] - body["r"]) * d / L) - 0.6
                    band.append([round(ax + ux * d + nx * rr * side, 3), round(ay + uy * d + ny * rr * side, 3)])
                band = [band[0], band[1], band[2], band[3]]
                shapes.append({"shape": "poly", "points": band, "fill": fill, "stroke": "none", "smooth": False})
                continue
            pts = body["points"]
            ymax = max(q[1] for q in pts)
            xs = [q[0] for q in pts]
            y1 = ymax - up
            win = [[min(xs) - 5, y1 - hgt], [max(xs) + 5, y1 - hgt], [max(xs) + 5, y1], [min(xs) - 5, y1]]
            for pc in split_pieces(clip(pts, win)):
                sh = {"shape": "poly", "points": [[round(a, 3), round(b, 3)] for a, b in pc], "fill": fill,
                      "stroke": "none", "smooth": False}
                shapes.append(sh)


def build(style: str):
    r = PB.build(style, META, preset="adult", outfit=OUTFIT, hair="cropped", colours=COLOURS[style])
    cuffs(r, style)
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(
        PB.ROOT, "_scratch", "assets", "U23g", "batch8", "pilot"))


if __name__ == "__main__":
    sys.exit(main())
