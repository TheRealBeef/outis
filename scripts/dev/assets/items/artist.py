#!/usr/bin/env python3
""""artist" in every style (rounded, simple, professional) on the shared person body.

Body, head, hair, face, proportions and the gender / hair_style / skin_tone / beard variants come from
``_person_base.py``; this role adds the outfit: a blue painter's smock (to the hip) with paint dabs, grey trousers,
brown shoes, a red beret (headwear; variant headwear none = bare head), a paintbrush in the near hand (prop on
hand_r, red-tipped) and a wooden palette with a thumb hole and paint dabs in the far hand (own part "palette" on
hand_l: behind the body in the side / three-quarter views, beside the leg in the front view). No role is tied to
one presentation: gender person / man / woman all wear the same outfit.

    python scripts/dev/assets/items/artist.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/artist.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/artist.py --style simple --save   # save when the self-check is clear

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
from outis_anim import thick  # noqa: E402

META = dict(id="artist", name="artist", emoji="1F9D1 200D 1F3A8", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["artist", "painter", "paint", "palette", "brush", "art", "beret", "job", "people", "character"],
            aliases=["painter"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#3d8bff", "line": "#143468", "trousers": "#8a93a0", "scarf": "#e8443a",
                "shoe": "#a0643a", "hair": "#a0643a", "paint": "#ffd23f"},
    "simple": {"shirt": "#3d8bff", "line": "#24508f", "scarf": "#e8443a", "shoe": "#a0643a", "hair": "#7a4a26",
               "paint": "#ffd23f"},
    "professional": {"shirt": "#3a7cc4", "line": "#23496f", "scarf": "#c94a3f", "shoe": "#8f5a32",
                     "paint": "#e2b843"},
}
MIN = {"rounded": 4.6, "simple": 4.8, "professional": 2.6}
CTX = {}


def _blob(c: PB.Ctx, x, y, rad, fill):
    """One paint dab, stroke none: rounded / professional a soft oval, simple a chamfered block."""
    if c.style == "simple":
        c.r.poly(PB.chamfer([[x - rad, y - rad * 0.8], [x + rad, y - rad * 0.8], [x + rad, y + rad * 0.8],
                             [x - rad, y + rad * 0.8]], rad * 0.35), fill, stroke="none")
    else:
        c.r.ellipse(x, y, rad, rad * 0.8, fill, stroke="none")


def smock(c: PB.Ctx) -> None:
    """Paint dabs on the smock front (red + yellow), stroke none, well inside the torso."""
    x0, x1, top, waist, hem = c.torso
    w = x1 - x0
    m = MIN[c.style]
    rad = max(m * 0.7, w * 0.075)
    if c.view == "side":
        spots = ((0.68, 0.45, "$scarf"), (0.5, 0.72, "$paint"))
    elif c.view == "three_quarter":
        spots = ((0.62, 0.42, "$scarf"), (0.38, 0.7, "$paint"))
    else:
        spots = ((0.66, 0.42, "$scarf"), (0.34, 0.7, "$paint"))
    for fx, fy, col in spots:
        _blob(c, x0 + w * fx, top + (waist - top) * fy, rad, col)


def beret(c: PB.Ctx) -> None:
    """A soft flat cap over the head top, puffed out to the back (side) / to one side (facing views), with a
    small stalk on top; kept low (the head-share check counts headwear)."""
    cx, cy, rx, ry = c.head
    s, v = c.style, c.view
    side = v == "side"
    lean = -0.22 if side else (0.18 if v == "front" else 0.1)
    bcx = cx + rx * (lean if side else lean * 0.6)
    brx = rx * (1.12 if side else 1.08 if v == "front" else 1.1)
    bry = ry * 0.36
    base = cy - ry * 0.72
    tilt = math.radians(-9 if side else 7 if v == "front" else 5)
    ct, st = math.cos(tilt), math.sin(tilt)

    def rot(pts):
        return [[bcx + (x - bcx) * ct - (y - base) * st, base + (x - bcx) * st + (y - base) * ct] for x, y in pts]
    n = 9 if s == "simple" else 24
    upper = PB.ell(bcx, base, brx, bry * 2.1, 180, 360, n)
    lower = PB.ell(bcx, base, brx * 0.96, bry * 0.45, 0, 180, 5 if s == "simple" else 9)[1:-1]
    hull = rot(upper + lower)
    if s == "simple":
        c.r.poly(PB.chamfer(hull, 1.6), "$scarf")
    else:
        c.pen.shape(hull, "$scarf")
    tx, ty = rot([[bcx + brx * 0.05, base - bry * 2.1]])[0]
    sw = {"rounded": 3.2, "simple": 3.0, "professional": 1.8}[s]
    if s == "simple":
        c.r.poly([[tx - sw, ty + 2], [tx - sw * 0.8, ty - sw * 1.6], [tx + sw * 0.8, ty - sw * 1.6], [tx + sw, ty + 2]],
                 "$scarf", stroke="none")
    else:
        c.r.ellipse(tx, ty - sw * 0.5, sw, sw * 1.1, "$scarf", stroke="none")
    if s == "simple":
        c.r.poly(rot([[bcx + brx * 0.25, base + bry * 0.3], [bcx + brx * 0.9, base - bry * 0.9],
                      [bcx + brx * 0.92, base + bry * 0.1]]), "$scarf.shade", stroke="none")
    elif s == "professional":
        band = rot([[bcx - brx * 0.92, base - bry * 0.1]] + PB.ell(bcx, base, brx * 0.92, bry * 0.4, 180, 0, 9)
                   + [[bcx + brx * 0.92, base - bry * 0.1]])
        c.r.poly(rot(PB.ell(bcx, base, brx * 0.9, bry * 0.42, 0, 180, 9)), "$scarf.shade", stroke="none")
        del band
        c.r.poly(rot([[bcx - brx * 0.6, base - bry * 1.3], [bcx - brx * 0.15, base - bry * 1.95],
                      [bcx - brx * 0.05, base - bry * 1.7], [bcx - brx * 0.5, base - bry * 1.05]]), "$scarf.light",
                 stroke="none")


def brush(c: PB.Ctx) -> None:
    """A paintbrush in the fist: ONE hull (handle + flared, red-tipped bristles) so nothing pokes out of the
    silhouette; handle back-down, tip forward-up (side / 3/4); front: up and out past the near hand."""
    x, y, hr = c.hand
    s, v = c.style, c.view
    CTX[(s, v)] = c
    out = -1 if x < c.head[0] else 1
    ang = {"side": -55, "three_quarter": -60, "front": -90 - 25 * (1 if out < 0 else -1)}[v]
    ux, uy = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    nx, ny = -uy, ux
    hw = {"rounded": 6.0, "simple": 5.6, "professional": 3.4}[s] / 2
    tw = hw * {"rounded": 1.35, "simple": 1.35, "professional": 1.5}[s]
    back = hr * 1.1
    fwd = hr * {"rounded": 2.4, "simple": 3.5, "professional": 4.6}[s]
    tl = hr * {"rounded": 1.7, "simple": 2.1, "professional": 2.5}[s]
    a = (x - ux * back, y - uy * back)

    def at(t, w):
        return [x + ux * t + nx * w, y + uy * t + ny * w]
    tuft = [at(fwd, tw), at(fwd + tl * 0.55, tw * 0.95), at(fwd + tl, 0.0), at(fwd + tl * 0.55, -tw * 0.95),
            at(fwd, -tw)]
    endcap = [[a[0] + nx * hw * math.cos(math.radians(t)) - ux * hw * math.sin(math.radians(t)),
               a[1] + ny * hw * math.cos(math.radians(t)) - uy * hw * math.sin(math.radians(t))]
              for t in range(-90, 91, 30)][::-1]
    hull = [at(-back, hw), at(fwd - 0.5, hw)] + tuft + [at(fwd - 0.5, -hw), at(-back, -hw)] + endcap[1:-1]
    if s == "simple":
        c.r.poly(PB.chamfer([at(-back - hw * 0.4, hw), at(fwd - 0.5, hw)] + tuft
                            + [at(fwd - 0.5, -hw), at(-back - hw * 0.4, -hw)], 1.0), "$shoe")
    elif s == "rounded":
        c.r.poly(PB.even(hull, 2.0), "$shoe", smooth=True)
    else:
        c.r.poly(hull, "$shoe", smooth=True)
    cxm = sum(p[0] for p in tuft) / len(tuft)
    cym = sum(p[1] for p in tuft) / len(tuft)
    inner = [[cxm + (px - cxm) * 0.86, cym + (py - cym) * 0.86] for px, py in tuft]
    c.r.poly(inner, "$scarf", smooth=s != "simple", stroke="none")


def palette(r, style: str) -> None:
    """The wooden palette on the far hand (own part, child of hand_l): kidney shape with a thumb hole and three
    paint dabs. Side / three-quarter: behind the body, reaching back past the back line; front: beside the far
    leg (the viewer's right), face on."""
    J = {p["id"]: p["joint"] for p in r.data["parts"]}
    hx, hy = J["hand_l"]
    c0 = CTX[(style, "side")]
    hr = c0.hand[2]
    r.part("palette", [hx, hy], parent="hand_l", z=-17.5)
    for v in ("side",) + VIEWS:
        c = CTX[(style, v)]
        if v == "side":
            x = hx
        else:
            x = r.data["views"][v].get("hand_l", {}).get("joint_x", hx)
        PB.into(r, "", v)
        k = {"rounded": 3.0, "simple": 3.3, "professional": 4.1}[style]
        pw, ph = hr * k, hr * k * 0.68
        face = v == "front"
        dirx = (1 if x >= 0 else -1) if face else -1
        pcx = x + dirx * pw * (0.55 if face else 0.62)
        pcy = hy + hr * 0.3
        if v == "three_quarter":
            pw *= 0.85
        n = 10 if style == "simple" else 28
        pts = PB.ell(pcx, pcy, pw, ph, 0, 360, n + 1)[:-1]
        nx_ = pcx - dirx * pw
        out = []
        for px, py in pts:
            d = math.hypot((px - nx_) / pw, (py - (pcy + ph * 0.25)) / ph)
            if d < 0.55:
                px += dirx * pw * (0.55 - d) * 0.5
            out.append([px, py])
        hole_c = (pcx - dirx * pw * 0.48, pcy - ph * 0.2)
        hr2 = max(hr * 0.55, MIN[style] * 0.9)
        hole = PB.ell(hole_c[0], hole_c[1], hr2, hr2 * 0.85, 0, 360, 9 if style == "simple" else 16)[:-1]
        if style == "simple":
            r.poly(PB.chamfer(out, 1.8), "$shoe", holes=[hole])
        elif style == "rounded":
            r.poly(PB.even(out, 3.0), "$shoe", smooth=True, holes=[hole])
        else:
            r.poly(out, "$shoe", smooth=True, holes=[hole])
        if style == "simple":
            r.poly([[pcx + dirx * pw * 0.1, pcy + ph * 0.9], [pcx + dirx * pw * 0.95, pcy - ph * 0.05],
                    [pcx + dirx * pw * 0.8, pcy + ph * 0.6]] if dirx > 0 else
                   [[pcx - pw * 0.2, pcy + ph * 0.92], [pcx + pw * 0.9, pcy + ph * 0.1], [pcx + pw * 0.55, pcy + ph * 0.8]],
                   "$shoe.shade", stroke="none")
        rad = max(MIN[style] * 0.75, pw * 0.17)
        cc = CTX[(style, v)]
        for fx, fy, col in ((0.05, -0.45, "$scarf"), (0.48, -0.15, "$paint"), (0.25, 0.42, "$shirt")):
            _blob(cc, pcx + dirx * pw * fx, pcy + ph * fy, rad, col)
        if style == "professional":
            r.poly([[pcx - pw * 0.3, pcy - ph * 0.8], [pcx + pw * 0.2, pcy - ph * 0.95], [pcx + pw * 0.25, pcy - ph * 0.8],
                    [pcx - pw * 0.25, pcy - ph * 0.65]], "$shoe.light", stroke="none")
        if v != "side":
            r.data["views"][v]["palette"] = {"swap": v, "joint_x": round(x, 2),
                                             **({"z": 22.5} if face else {})}
    r.draw()


OUTFIT = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", details=smock, headwear=beret,
                   prop=brush, prop_behind=True)


def build(style: str):
    r = PB.build(style, META, preset="adult", outfit=OUTFIT, colours=COLOURS[style])
    palette(r, style)
    if style == "professional":
        for p in r.data["parts"]:
            if p["id"] == "mouth":
                for d in [p.get("shapes") or []] + [(w or {}).get("shapes") or [] for w in (p.get("swaps") or {}).values()]:
                    for sh in d:
                        if sh.get("shape") == "line" and sh.get("width", 9) < 1.3:
                            sh["width"] = 1.3
    r.data["description"] = r.data["description"].replace(
        "hair colour param.", "hair colour param. Red beret (headwear; none = bare head), paintbrush in the near "
        "hand (prop), wooden palette in the far hand (part palette).")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
