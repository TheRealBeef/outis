#!/usr/bin/env python3
""""guard" (a ceremonial guardsman) in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds the guardsman's uniform: a scarlet tunic with a column of gold buttons and a
white belt with a gold buckle, dark navy trousers, dark shoes and a tall bearskin hat (headwear: a dark slate fur
column well above the head, down to the brow, with a gold chin strap ending at the ear; variant headwear none).
The headscarf variant takes the bearskin slate. Hair defaults to cropped so it sits under the hat. No held prop:
hands stay free for every motion. No role tied to one gender: every presentation wears the same uniform.

    python scripts/dev/assets/items/guard.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/guard.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/guard.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="guard", name="guard", emoji="1F482", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=210, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["guard", "guardsman", "royal guard", "sentry", "soldier", "bearskin", "uniform", "job", "people",
                  "character"],
            aliases=["guardsman", "sentry", "royal guard"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#e8443a", "line": "#5a1410", "trousers": "#3a4a8c", "scarf": "#525a68",
                "shoe": "#3a4a8c", "badge": "#ffd23f"},
    "simple": {"shirt": "#e8443a", "line": "#8a2820", "trousers": "#3f5080", "scarf": "#525a68",
               "shoe": "#6a6e78", "badge": "#ffd23f"},
    "professional": {"shirt": "#c94a3f", "line": "#55201b", "trousers": "#34466e", "scarf": "#525a68",
                     "shoe": "#6a6e78", "badge": "#e2b843"},
}
BELT = {"rounded": "#ffffff", "simple": "#ffffff", "professional": "$collar"}
MIN = {"rounded": 4.6, "simple": 4.8, "professional": 2.6}
TALL = {"rounded": 1.0, "simple": 0.9, "professional": 1.3}


def bearskin(c: PB.Ctx) -> None:
    """Tall fur hat: a column a little wider than the skull, bulging, rounded on top, down to the brow; a gold
    chin strap from the hat's edge round the jaw (side: down in front of the ear)."""
    cx, cy, rx, ry = c.head
    s, v = c.style, c.view
    pro, rnd = s == "professional", s == "rounded"
    yb = cy - ry * {"rounded": 0.36, "simple": 0.34, "professional": 0.4}[s]
    yt = cy - ry - ry * TALL[s]
    h = yb - yt
    o = {"side": -rx * 0.04, "front": 0.0, "three_quarter": rx * 0.06}[v]
    hx = cx + o
    wb = rx * {"rounded": 1.08, "simple": 1.08, "professional": 1.1}[s]
    wm = rx * {"rounded": 1.2, "simple": 1.18, "professional": 1.2}[s]
    if v == "side":
        lean = rx * 0.12
    elif v == "three_quarter":
        lean = rx * 0.06
    else:
        lean = 0.0
    if rnd:
        pts = PB.ell(hx + lean * 0.5, yt + h * 0.5, wm, h * 0.5, 180, 360, 15)
        pts = [[hx - wb, yb]] + pts + [[hx + wb, yb]]
        pts = [[p[0] + lean * (1 - (p[1] - yt) / h) * 0.5, p[1]] for p in pts]
        hull = PB.even(pts, 2.6)
        c.r.poly(hull, "$scarf", smooth=True)
    elif s == "simple":
        pts = [[hx - wb, yb], [hx - wm, yt + h * 0.42], [hx - wm * 0.86 + lean, yt + h * 0.12],
               [hx - wm * 0.42 + lean, yt], [hx + wm * 0.42 + lean, yt], [hx + wm * 0.9 + lean, yt + h * 0.12],
               [hx + wm, yt + h * 0.42], [hx + wb, yb]]
        c.r.poly(PB.chamfer(pts, 2.0), "$scarf", smooth=False)
        c.r.poly([[hx + wm * 0.18, yb - 2.0], [hx + wm - 2.0, yt + h * 0.3], [hx + wm - 2.2, yt + h * 0.42],
                  [hx + wb - 2.0, yb - 2.0]], "$scarf.shade", stroke="none", smooth=False)
    else:
        pts = PB.ell(hx + lean * 0.5, yt + h * 0.46, wm, h * 0.46, 180, 360, 17)
        pts = [[hx - wb, yb], [hx - wm * 1.0, yt + h * 0.62]] + pts + [[hx + wm, yt + h * 0.62], [hx + wb, yb]]
        pts = [[p[0] + lean * (1 - (p[1] - yt) / h) * 0.5, p[1]] for p in pts]
        c.r.poly(PB.even(pts, 2.4), "$scarf", smooth=True)
        c.r.poly([[hx + wm * 0.45, yb - 1.2], [hx + wm * 0.62 + lean * 0.3, yt + h * 0.5],
                  [hx + wm * 0.55 + lean * 0.5, yt + h * 0.14], [hx + wm * 0.86 + lean * 0.5, yt + h * 0.3],
                  [hx + wm - 1.4, yt + h * 0.6], [hx + wb - 1.2, yb - 1.2]],
                 "$scarf.shade", stroke="none", smooth=False)
        c.r.poly([[hx - wm * 0.55 + lean * 0.4, yt + h * 0.12], [hx - wm * 0.25 + lean * 0.45, yt + h * 0.06],
                  [hx - wm * 0.66 + lean * 0.3, yt + h * 0.45], [hx - wm * 0.8 + lean * 0.3, yt + h * 0.4]],
                 "$scarf.light", stroke="none", smooth=False)
    if rnd:
        rim = [q for q in hull if q[0] > hx + lean * 0.3 and q[1] > yt + h * 0.3]
        rim.sort(key=lambda q: q[1])
        ins = 3.2
        outer = [[q[0] - ins, q[1]] for q in rim if q[1] < yb - ins]
        if len(outer) >= 2:
            top_y = outer[0][1]
            inner = [[q[0] - wm * 0.3 * min(1.0, (q[1] - top_y) / max(1.0, (yb - top_y) * 0.4)), q[1]]
                     for q in reversed(outer)]
            c.r.poly(PB.even(outer + [[outer[-1][0], yb - ins]] + [[inner[0][0], yb - ins]] + inner, 2.2),
                     "$scarf.shade", stroke="none", smooth=True)
    m = MIN[s]
    bh = max(m * 1.15, ry * 0.08)
    ins = {"rounded": 3.4, "simple": 2.4, "professional": 1.3}[s]
    if v == "side":
        x0, x1 = hx - wb * 0.2, hx + wb - ins
    elif v == "front":
        x0, x1 = hx - wb + ins, hx + wb - ins
    else:
        x0, x1 = hx - wb * 0.6, hx + wb - ins
    c.r.poly([[x0, yb - ins * 0.7 - bh], [x1 - 0.5, yb - ins * 0.7 - bh], [x1, yb - ins * 0.7],
              [x0, yb - ins * 0.7]], "$badge", stroke="none", smooth=False)


def uniform(c: PB.Ctx) -> None:
    """White belt + gold buckle, a column of gold buttons up the front (side: along the front edge)."""
    x0, x1, top, waist, hem = c.torso
    w = x1 - x0
    s, v = c.style, c.view
    pro, rnd = s == "professional", s == "rounded"
    k = max(0.8, c.k)
    by1 = min(hem, waist + 4) - (1.5 if not pro else 1.2)
    if rnd:
        by1 = waist - 6 * k
    bh = {"rounded": 6.0, "simple": 6.5, "professional": 4.0}[s] * k
    ins = {"rounded": w * 0.14, "simple": 2.4, "professional": 1.6}[s]
    c.r.poly([[x0 + ins, by1 - bh], [x1 - ins, by1 - bh], [x1 - ins, by1], [x0 + ins, by1]], BELT[s],
             stroke="none", smooth=False)
    kx = {"side": x1 - w * 0.2, "front": (x0 + x1) / 2, "three_quarter": x0 + w * 0.58}[v]
    kw = bh * (0.55 if v == "side" else 0.8)
    e = 0.3 if pro else 0.8
    c.r.poly([[kx - kw, by1 - bh + e], [kx + kw, by1 - bh + e], [kx + kw, by1 - e], [kx - kw, by1 - e]],
             "$badge", stroke="none", smooth=False)
    bx = {"side": x1 - w * (0.28 if pro else 0.2 if not rnd else 0.26), "front": (x0 + x1) / 2,
          "three_quarter": x0 + w * 0.58}[v]
    n = 3 if rnd else 4
    rr = max({"rounded": 2.6, "simple": 2.5, "professional": 1.3}[s] * k, MIN[s] * 0.6)
    ya = top + (by1 - bh - top) * (0.3 if rnd else 0.2)
    yz = by1 - bh - rr * 2.0
    for i in range(n):
        y = ya + (yz - ya) * i / max(1, n - 1)
        if s == "simple":
            c.r.poly([[bx - rr, y - rr], [bx + rr, y - rr], [bx + rr, y + rr], [bx - rr, y + rr]], "$badge",
                     stroke="none", smooth=False)
        else:
            c.r.ellipse(bx, y, rr, rr, "$badge", stroke="none")


OUTFIT = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", details=uniform,
                   headwear=bearskin)


def _mouth_lines(r, least: float) -> None:
    """The tall hat makes the asset taller, so the min feature grows past the face kit's thinnest mouth line:
    thicken this rig's own mouth lines to the floor (all drawings, every view)."""
    for p in r.data["parts"]:
        if p["id"] != "mouth":
            continue
        for d in [p] + list((p.get("swaps") or {}).values()):
            for sh in d.get("shapes") or []:
                if sh.get("shape") == "line" and sh.get("width", 9) < least:
                    sh["width"] = least


def build(style: str):
    r = PB.build(style, META, preset="adult", outfit=OUTFIT, hair="cropped", colours=COLOURS[style])
    if style == "professional":
        _mouth_lines(r, 1.25)
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets",
                                                                "U23g", "batch8", "guard"))


if __name__ == "__main__":
    sys.exit(main())
