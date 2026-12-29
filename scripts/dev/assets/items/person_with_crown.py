#!/usr/bin/env python3
""""person with crown" (a monarch) in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds the royal dress: a knee-length purple robe with long sleeves, a white fur
collar, a white fur edge down the front opening and a gold clasp, muted purple-grey trousers, brown shoes and a
gold crown (headwear: a band round the head with points, a red gem in the middle; variant headwear none). No held
prop: hands stay free for every motion. Every presentation wears the same robe and crown.

    python scripts/dev/assets/items/person_with_crown.py                         # check sheets (no save)
    python scripts/dev/assets/items/person_with_crown.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/person_with_crown.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
from outis_anim import even, fillet  # noqa: E402

META = dict(id="person_with_crown", name="person with crown", emoji="1FAC5", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=188, plan="upright", drawn="side",
            main="shirt", tier=2,
            tags=["crown", "royal", "monarch", "king", "queen", "ruler", "royalty", "robe", "noble", "people", "role",
                  "character"],
            aliases=["monarch", "king", "queen", "royal"])

COLOURS = {
    "rounded": {"shirt": "#9b6bff", "scarf": "#9b6bff", "trousers": "#6f62a8", "hair": "#70402a",
                "shoe": "#70402a", "fur": "#ffffff", "gold": "#ffd23f", "ruby": "#d8402f", "mouth": "#d8402f", "line": "#331a66"},
    "simple": {"shirt": "#9b6bff", "scarf": "#9b6bff", "trousers": "#73699c", "shoe": "#7a4a26", "fur": "#ffffff",
               "gold": "#ffd23f", "ruby": "#e8443a", "line": "#4b2f91"},
    "professional": {"shirt": "#7b5ea8", "scarf": "#7b5ea8", "trousers": "#665f7a", "shoe": "#7a4a2a",
                     "fur": "#f8f6f0", "collar": "#f8f6f0", "gold": "#e2b843", "ruby": "#c94a3f", "line": "#3a2a55"},
}
# crown: base half width / flare / band height / point height in head radii, points, tip ball radius (px), how far
# down the head the band sits
CROWN = {
    "rounded": dict(w=0.86, flare=0.12, band=0.36, rise=0.5, points=3, ball=4.6, sit=0.62, gem=4.4),
    "simple": dict(w=0.98, flare=0.12, band=0.36, rise=0.5, points=3, ball=3.2, sit=0.58, gem=4.0),
    "professional": dict(w=1.0, flare=0.12, band=0.36, rise=0.62, points=3, ball=2.4, sit=0.56, gem=2.5),
}


def crown(c: PB.Ctx) -> None:
    """A gold crown round the head: a band just above the brow, points with balls, a red gem where it faces."""
    r, st, v = c.r, c.style, c.view
    q = CROWN[st]
    cx, cy, rx, ry = c.head
    rnd, pro = st == "rounded", st == "professional"
    cx += {"side": -rx * 0.04, "front": 0.0, "three_quarter": 0.0}[v]
    yb = cy - ry * q["sit"]
    w, top = rx * q["w"], rx * (q["w"] + q["flare"])
    yband = yb - ry * q["band"]
    ytip = yband - ry * q["rise"]
    n = q["points"]
    tips = [(cx - top + 2 * top * i / (n - 1), ytip - (ry * 0.1 if i == n // 2 else 0)) for i in range(n)]
    hull = [(cx - w, yb), (cx, yb + ry * 0.07), (cx + w, yb)]
    for i in range(n - 1, -1, -1):
        hull.append(tips[i])
        if i:
            hull.append(((tips[i][0] + tips[i - 1][0]) / 2, yband))
    if rnd:
        rad = [4, 0, 4] + [3 if i % 2 == 0 else 4 for i in range(len(hull) - 3)]
        pts = even(fillet(hull, rad), 2.2)
        r.poly(pts, "$gold", smooth=True)
    else:
        pts = fillet(hull, 1.0 if pro else 1.4)
        r.poly(pts, "$gold")
    for x, y in tips:
        if st == "simple":
            b = q["ball"]
            r.poly(PB.chamfer([[x - b, y - b], [x + b, y - b], [x + b, y + b], [x - b, y + b]], b * 0.6), "$gold")
        else:
            r.ellipse(x, y, q["ball"], q["ball"], "$gold")
    if not rnd:  # the lower right in shade, cut by one straight line from the band's bottom to the last point
        ins = 1.0 if pro else 1.6
        a = cx + w * 0.42
        r.poly([[a, yb - ins], [cx + w - ins, yb - ins], [cx + top - ins * 1.3, ytip + ry * 0.28]], "$gold.shade",
               stroke="none")
    if pro:
        r.poly([[cx - w * 0.88, yband + 0.8], [cx - w * 0.4, yband + 0.8], [cx - w * 0.42, yband + 3.4],
                [cx - w * 0.86, yband + 3.4]], "$gold.light", stroke="none")
    gx = cx + {"side": w * 0.5, "front": 0.0, "three_quarter": w * 0.28}[v]
    gy = (yb + yband) / 2 + (0.6 if v == "front" else 0)
    g = q["gem"]
    if st == "simple":
        r.poly([[gx, gy - g * 1.1], [gx + g, gy], [gx, gy + g * 1.1], [gx - g, gy]], "$ruby", stroke="none")
    else:
        r.ellipse(gx, gy, g, g, "$ruby", stroke="none")


def edges(shape, y):
    """(left, right) x of a polygon at height y: the drawn robe's own edges."""
    pts = shape["points"]
    xs = [a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1])
          for a, b in zip(pts, pts[1:] + pts[:1]) if min(a[1], b[1]) <= y <= max(a[1], b[1]) and a[1] != b[1]]
    return min(xs), max(xs)


def robe(c: PB.Ctx) -> None:
    """The white fur collar over the shoulders, the fur edge down the front opening and a gold clasp."""
    r, st, v = c.r, c.style, c.view
    x0, x1, top, waist, hem = c.torso
    S = c.P["Sy"]
    rnd, pro = st == "rounded", st == "professional"
    half = (x1 - x0) / 2
    ins = {"rounded": 3.4, "simple": 1.8, "professional": 1.0}[st]
    ew = {"rounded": 7.0, "simple": 6.6, "professional": 4.6}[st]
    drop = (waist - S) * {"rounded": 0.34, "simple": 0.34, "professional": 0.26}[st]
    ct = S - {"rounded": 10, "simple": 2.4, "professional": 3.5}[st]
    if v == "side":
        if rnd:
            def at(y):
                return x0, x1
        else:
            spine = next(p for p in r.data["parts"] if p["id"] == "spine")
            hull = (spine if c.gender == "person" else spine["swaps"][c.gender])["shapes"][0]

            def at(y):
                return edges(hull, y)
        ys = [S + drop * 0.6 + (hem - ins - S - drop * 0.6) * i / 5 for i in range(6)]
        front = [[at(y)[1] - ins, y] for y in ys]
        r.poly(front + [[x - ew, y] for x, y in reversed(front)], "$fur", stroke="none")
        ct = S - 10 if rnd else S - 2.6 if st == "simple" else S - 4.2
        lt, rt = at(ct)
        lm, rm = at(S + drop * 0.45)
        lb, rb = at(S + drop)
        inn = ins + (2 if rnd else 0.8)
        pts = [[lt + inn, ct], [rt - inn, ct], [rm - ins, S + drop * 0.45], [rb - ins, S + drop],
               [(lb + rb) / 2, S + drop * 1.12], [lb + ins, S + drop], [lm + ins, S + drop * 0.45]]
        kx = rb - ins - ew * 0.4
    else:
        cx = c.head[0] + (2.0 if v == "three_quarter" else 0.0)
        r.poly([[cx - ew / 2, S + drop], [cx + ew / 2, S + drop], [cx + ew * 0.6, hem - ins], [cx - ew * 0.6, hem - ins]],
               "$fur", stroke="none")
        a, b = x0 + ins + half * 0.08, x1 - ins - half * 0.08
        pts = [[a + half * 0.2, ct], [b - half * 0.2, ct], [b, S + drop * 0.72], [cx + half * 0.4, S + drop * 1.15],
               [cx - half * 0.4, S + drop * 1.15], [a, S + drop * 0.72]]
        kx = cx
        if pro:  # follow the sloped shoulders
            pts[:2] = [[a + half * 0.12, S + 2.6], [a + half * 0.46, ct + 1], [b - half * 0.46, ct + 1],
                       [b - half * 0.12, S + 2.6]]
    if st == "simple":
        r.poly(PB.chamfer(pts, 2.0), "$fur", stroke="none")
    else:
        r.poly(even(fillet(pts, 5 if rnd else 3), 2.4 if rnd else 1.6), "$fur", smooth=True, stroke="none")
    g = {"rounded": 3.8, "simple": 3.4, "professional": 2.0}[st]
    gy = S + drop * (1.0 if v == "side" else 1.1)
    if v == "side":
        kx = min(kx, x1 - ins - g)
    if st == "simple":
        r.poly([[kx - g, gy - g], [kx + g, gy - g], [kx + g, gy + g], [kx - g, gy + g]], "$gold", stroke="none")
    else:
        r.ellipse(kx, gy, g, g, "$gold", stroke="none")


def _mouth_lines(r, least: float) -> None:
    for p in r.data["parts"]:
        if p["id"] != "mouth":
            continue
        for d in [p] + list((p.get("swaps") or {}).values()):
            for sh in d.get("shapes") or []:
                if sh.get("shape") == "line" and sh.get("width", 9) < least:
                    sh["width"] = least


def build(style: str):
    outfit = PB.Outfit(top="coat", sleeves="long", bottom="trousers", shoes="shoes", collar=False,
                       colours=dict(COLOURS[style]), details=robe, headwear=crown)
    r = PB.build(style, META, preset="adult", outfit=outfit)
    if style == "rounded":  # the robe hangs over the near leg (rounded's legs default over the top)
        for p in r.data["parts"]:
            if p["id"] in ("leg_upper_r", "leg_lower_r", "foot_r"):
                p["z"] = {"leg_upper_r": 1.0, "leg_lower_r": 1.1, "foot_r": 1.2}[p["id"]]
        for pid, z in (("leg_upper_l", 1.0), ("leg_lower_l", 1.1), ("foot_l", 1.2)):
            r.data["views"]["front"][pid]["z"] = z
    if style == "professional":  # the crown raises the min feature past the face kit's thinnest mouth line
        _mouth_lines(r, 1.25)
    r.data["description"] += (" A monarch: a purple knee-length robe with a white fur collar and front edge, a gold "
                              "crown with a red gem; hands free.")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets", "night", "I2",
                                                                "person_with_crown"))


if __name__ == "__main__":
    sys.exit(main())
