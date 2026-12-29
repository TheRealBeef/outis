#!/usr/bin/env python3
"""ninja in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / skin_tone / beard variants come from
``_person_base.py``; this role adds an indigo suit with crossed lapels and a red sash, wrapped forearms and shins,
a hood (headwear part) with a red headband (its knot tails = part "tails"), a face cloth over nose and mouth (part
"mask") and a sword in its scabbard across the back (part "scabbard").

States: masked (rest) | unmasked (the cloth pulled down under the chin, the mouth shows) | armed (the sword in the
near hand, the empty scabbard on the back).

    python scripts/dev/assets/items/ninja.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/ninja.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/ninja.py --style simple --save   # save when the self-check is clear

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

META = dict(id="ninja", name="ninja", emoji="1F977", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=3,
            tags=["ninja", "shinobi", "stealth", "martial arts", "fighter", "hidden", "sword", "mask", "hood",
                  "people", "role", "character"],
            aliases=["shinobi", "stealth fighter"])

COLOURS = {
    "rounded": {"shirt": "#4560c4", "legs": "#a9b6e6", "shoe": "#5a648c",
                "sash": "#e8443a", "scarf": "#e8443a", "line": "#1a2658"},
    "simple": {"shirt": "#4460b8", "legs": "#a3b0dc", "shoe": "#5a6488",
               "sash": "#e8443a", "scarf": "#e8443a", "line": "#2a3c74"},
    "professional": {"shirt": "#3f5688", "legs": "#93a0bb", "shoe": "#666f84",
                     "sash": "#c94a3f", "scarf": "#c94a3f", "line": "#1f2c4a"},
}


def _at(c, pts):
    """Points in head units (0, 0 = skull centre, 1 = its half width / half height) -> rig px."""
    cx, cy, rx, ry = c.head
    return [[cx + x * rx, cy + y * ry] for x, y in pts]


def _arc(a0, a1, n, k=1.0, ky=None):
    return PB.ell(0, 0, k, ky or k, a0, a1, n)


def _cloth(c, pts, fill, holes=None, **kw):
    """A cloth shape in the style's own edge: soft, cut card or smooth contour."""
    if c.style == "simple":
        return c.r.poly(pts, fill, smooth=False, holes=holes, **kw)
    step = 3.0 if c.style == "rounded" else 1.6
    return c.r.poly(PB.even(pts, step), fill, smooth=True,
                    holes=[PB.even(h, step) for h in holes] if holes else None, **kw)


# ── hood, headband, face cloth ────────────────────────────────────────────

OPEN = {"front": [[-0.74, -0.3], [-0.5, -0.4], [0.5, -0.4], [0.74, -0.3], [0.8, 0.1], [0.66, 0.6], [0.35, 0.86],
                  [-0.35, 0.86], [-0.66, 0.6], [-0.8, 0.1]],
        "three_quarter": [[-0.3, -0.32], [-0.08, -0.4], [0.68, -0.4], [0.86, -0.3], [0.92, 0.1], [0.84, 0.55],
                          [0.6, 0.86], [0.05, 0.86], [-0.24, 0.55], [-0.36, 0.1]]}


def hood(c) -> None:
    v = c.view
    n = 11 if c.style == "simple" else 21
    if v == "side":
        pts = _arc(-24, -212, n, 1.11) + [[-0.72, 1.12], [-0.1, 1.24], [0.5, 1.14], [0.62, 0.9], [0.3, 0.7],
                                         [0.08, 0.35], [0.06, -0.15], [0.22, -0.4]]
        _cloth(c, _at(c, pts), "$shirt")
        lo, hi = -0.96, 0.98
    else:
        o = 0.05 if v == "three_quarter" else 0.0
        kx = {"rounded": 1.21, "simple": 1.17, "professional": 1.16}[c.style] if v == "front" else 1.12  # over the ears
        pts = [[x + o, y] for x, y in _arc(50, -230, n + 2, kx, 1.12)] + [[-0.4 + o, 1.2], [0.4 + o, 1.2]]
        _cloth(c, _at(c, pts), "$shirt", holes=[_at(c, OPEN[v])])
        lo, hi = -0.94 + o, 0.94 + o
    # headband: a red strip just over the brow, inside the hood's edge
    top, bot = -0.68, -0.44
    k = 0.8 if v == "side" else 0.86
    c.r.poly(_at(c, [[lo * k, top], [hi * k, top], [hi * 0.99, bot], [lo * 0.99, bot]]), "$sash", stroke="none",
             smooth=False)
    if c.style == "simple":
        c.r.poly(_at(c, [[0.12, top], [0.74, top], [0.56, -0.86], [0.42, -0.94]]), "$shirt.shade", stroke="none",
                 smooth=False)
    elif c.style == "professional":
        c.r.poly(_at(c, [[-0.66, -0.72], [-0.38, -0.95], [-0.24, -0.96], [-0.5, -0.72]]), "$shirt.light",
                 stroke="none", smooth=True)


def mask_up(c) -> None:
    v = c.view
    if v == "side":
        pts = [[-0.06, 0.24], [0.5, 0.26], [0.98, 0.04], [1.24, 0.08], [1.32, 0.28], [1.18, 0.52], [1.02, 0.72],
               [0.78, 0.96], [0.42, 1.12], [0.1, 1.08], [-0.06, 0.7]]
    elif v == "front":
        pts = [[-0.9, 0.18], [-0.45, 0.26], [0, 0.12], [0.45, 0.26], [0.9, 0.18], [0.86, 0.56], [0.6, 0.92],
               [0.3, 1.06], [-0.3, 1.06], [-0.6, 0.92], [-0.86, 0.56]]
    else:
        pts = [[-0.46, 0.2], [0.02, 0.26], [0.46, 0.1], [0.78, 0.24], [1.08, 0.12], [1.12, 0.35], [1.0, 0.62],
               [0.76, 0.94], [0.45, 1.06], [0, 1.02], [-0.34, 0.72]]
    _cloth(c, _at(c, pts), "$shirt")


def mask_down(c) -> None:
    v = c.view
    x0, x1 = {"side": (0.02, 0.98), "front": (-0.68, 0.68), "three_quarter": (-0.32, 0.88)}[v]
    m = (x0 + x1) / 2
    w = x1 - x0
    _cloth(c, _at(c, [[x0, 0.84], [x0 + w * 0.25, 0.96], [m, 1.0], [x1 - w * 0.25, 0.96], [x1, 0.84],
                      [x1 - w * 0.04, 1.12], [m + w * 0.2, 1.3], [m - w * 0.2, 1.3], [x0 + w * 0.04, 1.12]]),
           "$shirt.shade")


def tails(c) -> None:
    """The headband's knot tails, off the back of the head."""
    v = c.view
    if v == "front":
        pts = [[0.9, -0.62], [1.36, -0.48], [1.52, -0.1], [1.26, -0.14], [0.9, -0.36]]
    else:
        pts = [[-0.86, -0.62], [-1.42, -0.66], [-1.86, -0.34], [-1.56, -0.22], [-1.3, -0.24], [-1.62, 0.24],
               [-1.26, 0.2], [-0.88, -0.3]]
    c.pen.shape(_at(c, pts), "$sash", tight=True)


# ── suit: crossed lapels, sash with a knot ────────────────────────────────

def suit(c) -> None:
    r, st, v = c.r, c.style, c.view
    x0, x1, _top, waist, _hem = c.torso
    S, w = c.P["Sy"], c.torso[1] - c.torso[0]
    rnd, pro = st == "rounded", st == "professional"
    ins = {"rounded": w * 0.13, "simple": 2.6, "professional": 1.8}[st]
    if c.gender == "woman" and not rnd:
        ins += w * 0.05
    bh = {"rounded": 7.5, "simple": 8.0, "professional": 6.0}[st]
    y1 = waist - {"rounded": 5.0, "simple": 3.0, "professional": 4.0}[st]
    y0 = y1 - bh
    lw = {"rounded": 4.6, "simple": 4.4, "professional": 3.4}[st]
    ytop = S - (4 if rnd else 2.5)
    cx = c.head[0]
    if rnd and v != "front":
        kx = cx + w * 0.1      # the big head and the arm hide the lapels: only specks would show
    elif v == "side":
        fx = x1 - (6 if rnd else 5)
        r.poly([[fx - lw, ytop + 1], [fx, ytop + 1.5], [x1 - w * 0.42 + lw * 0.5, y0], [x1 - w * 0.42 - lw * 0.7, y0]],
               "$legs", stroke="none", smooth=False)
        kx = x1 - w * 0.3
    else:
        if v == "three_quarter":
            cx += 2
        h = w * (0.24 if rnd else 0.2)
        r.poly([[cx + h - lw, ytop], [cx + h, ytop], [cx + lw * 0.3, S + (y0 - S) * 0.62], [cx - lw * 0.6, S + (y0 - S) * 0.5]],
               "$legs.shade", stroke="none", smooth=False)
        r.poly([[cx - h, ytop], [cx - h + lw, ytop], [cx + h * 0.8, y0], [cx + h * 0.8 - lw * 1.2, y0]],
               "$legs", stroke="none", smooth=False)
        kx = cx - w * 0.16
    r.poly([[x0 + ins, y0], [x1 - ins, y0], [x1 - ins, y1], [x0 + ins, y1]], "$sash", stroke="none", smooth=False)
    kw = bh * 0.5
    r.poly(PB.chamfer([[kx - kw, y0 - 0.8], [kx + kw, y0 - 0.8], [kx + kw, y1 + 0.8], [kx - kw, y1 + 0.8]], 1.2),
           "$sash.shade", stroke="none", smooth=False)


# ── sword: scabbard across the back, the blade in the hand ────────────────

def _bar(c, a, b, w0, w1, fill, point=0.0, **kw):
    """A straight bar from a to b (a pointed end past b when ``point``)."""
    ln = math.hypot(b[0] - a[0], b[1] - a[1])
    ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
    nx, ny = -uy, ux
    pts = [[a[0] + nx * w0, a[1] + ny * w0], [b[0] + nx * w1, b[1] + ny * w1]]
    if point:
        pts.append([b[0] + ux * point - nx * w1 * 0.6, b[1] + uy * point - ny * w1 * 0.6])
    pts += [[b[0] - nx * w1, b[1] - ny * w1], [a[0] - nx * w0, a[1] - ny * w0]]
    if c.style == "rounded" and not kw:
        return c.r.poly(PB.even(PB.chamfer(pts, 2.4), 2.4), fill, smooth=True)
    return c.r.poly(PB.chamfer(pts, 1.0), fill, smooth=False, **kw)


def _lerp(a, b, t):
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]


HALF = {"rounded": 4.6, "simple": 4.2, "professional": 2.8}


def scabbard(c, full=True) -> None:
    """Hip to over the far shoulder; ``full``: with the sword's guard and grip."""
    G = c.P
    S, Hy, st = G["Sy"], G["Hy"], c.style
    hw = HALF[st]
    tw, fw = G["tw"], G["fw"]
    lift = {"rounded": 34, "simple": 34, "professional": 30}[st]
    a, b = {"side": ([-tw * 0.2, Hy + 2], [-tw * 0.5 - lift * 0.62, S - lift * 0.8]),
            "front": ([-fw * 0.3, Hy], [fw * 0.5 + lift * 0.52, S - lift * 0.8]),
            "three_quarter": ([fw * 0.2, Hy], [-fw * 0.5 - lift * 0.5, S - lift * 0.8])}[c.view]
    if not full:
        _bar(c, a, _lerp(a, b, 0.74), hw * 0.85, hw, "$shoe")
        return
    ln = math.hypot(b[0] - a[0], b[1] - a[1])
    nx, ny = -(b[1] - a[1]) / ln, (b[0] - a[0]) / ln

    def side(k):
        return [[q[0] + nx * w * k, q[1] + ny * w * k] for q, w in
                ((a, hw * 0.85), (_lerp(a, b, 0.7), hw), (_lerp(a, b, 0.7), hw * 1.9), (_lerp(a, b, 0.78), hw * 1.9),
                 (_lerp(a, b, 0.78), hw * 0.95), (b, hw * 0.95))]
    hull = PB.chamfer(side(1) + side(-1)[::-1], 1.0)
    c.r.poly(PB.even(hull, 2.4) if st == "rounded" else hull, "$legs", smooth=st == "rounded")
    _bar(c, a, _lerp(a, b, 0.7), hw * 0.85, hw, "$shoe", stroke="none")
    _bar(c, _lerp(a, b, 0.78), b, hw * 0.95, hw * 0.95, "$sash", stroke="none")


def blade(c) -> None:
    hx, hy, hr = c.hand
    st = c.style
    hw = HALF[st]
    L = {"rounded": 50, "simple": 58, "professional": 62}[st]
    ang = math.radians({"side": -38, "front": -118, "three_quarter": -42}[c.view])
    ux, uy = math.cos(ang), math.sin(ang)

    def p(d):
        return [hx + ux * d, hy + uy * d]
    g = hr + 1.5
    _bar(c, p(g), p(g + L), hw * 0.85, hw * 0.75, "$legs", point=hw * 1.8)
    _bar(c, p(-hr - 5), p(g + 1), hw * 0.8, hw * 0.8, "$sash")
    _bar(c, p(g), p(g + hw * 1.1), hw * 1.9, hw * 1.9, "$shoe")
    if st == "professional":
        _bar(c, p(g + hw * 2), p(g + L * 0.95), hw * 0.22, hw * 0.18, "#ffffff", stroke="none")


# ── build ─────────────────────────────────────────────────────────────────

def _recolour(p, old, new):
    for d in [p] + list((p.get("swaps") or {}).values()):
        for sh in d.get("shapes") or []:
            for key in ("fill", "stroke"):
                if isinstance(sh.get(key), str) and sh[key].startswith(old):
                    sh[key] = sh[key].replace(old, new)


def build(style: str):
    ctxs = {}

    def hood_and_keep(c):
        ctxs[c.view] = c
        hood(c)

    outfit = PB.Outfit(top="shirt", sleeves="short", bottom="shorts", shoes="shoes", collar=False,
                       colours=dict(COLOURS[style]), details=suit, headwear=hood_and_keep, prop=lambda c: None,
                       prop_behind=True)
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="cropped")
    # the held sword is part "sword" (std prop), not "prop": the engine keeps a part named prop level in the hand, so a
    # state blend would not end where the state drawn alone does (as singer's mic)
    for p in r.data["parts"]:
        if p["id"] == "prop":
            p["id"] = "sword"
    for pose in r.data["views"].values():
        if "prop" in pose:
            pose["sword"] = pose.pop("prop")
    parts = {p["id"]: p for p in r.data["parts"]}
    for pid in ("arm_lower_l", "arm_lower_r"):      # wrapped forearms
        _recolour(parts[pid], "$skin", "$legs")
    _recolour(parts["neck"], "$skin", "$shirt")
    for p in r.data["parts"]:
        _recolour(p, "$trousers", "$shirt")
    r.data["colours"].pop("trousers", None)
    r.data["colours"].pop("collar", None)

    def extra(pid, parent, joint, z, drawings, front_z=None):
        r.part(pid, list(joint), parent=parent, z=z)
        for v in PB.ALL_VIEWS:
            for name, fn in drawings.items():
                PB.into(r, name, v)
                if fn:
                    fn(ctxs[v])
        r.draw()
        for v in PB.VIEWS:
            r.data["views"][v][pid] = {"swap": v}

    extra("mask", "head", parts["head"]["joint"], 11, {"": mask_up, "down": mask_down, "none": None})
    extra("tails", "head", parts["headwear"]["joint"], 5.5, {"": tails, "none": None})
    extra("scabbard", "spine", parts["spine"]["joint"], -1,
          {"": scabbard, "empty": lambda c: scabbard(c, full=False)})
    for v in PB.ALL_VIEWS:
        r.on("sword", PB.dname("drawn", v))
        blade(ctxs[v])
    r.draw()
    r.state("masked", {"mask": {"swap": "plain"}, "scabbard": {"swap": "plain"}, "sword": {"swap": "plain"}})
    r.state("unmasked", {"mask": {"swap": "down"}, "scabbard": {"swap": "plain"}, "sword": {"swap": "plain"}})
    r.state("armed", {"mask": {"swap": "plain"}, "scabbard": {"swap": "empty"}, "sword": {"swap": "drawn"}})
    # the hair stays tucked in the hood (drawn only on a bare head); bare head / headscarf take hood, band and cloth off together
    r.data["variants"]["gender"]["woman"].get("swaps", {}).pop("hair", None)
    r.data["variants"]["gender"].get("man", {}).get("swaps", {}).pop("hair", None)
    r.data["variants"].pop("hair_style", None)      # a bun or curls would poke through the hood
    hair = parts["hair"]
    hair["shapes"] = []
    for v in PB.VIEWS:
        hair["swaps"][v] = {"shapes": []}
    for name in [n for n in hair["swaps"] if n.split("@")[0] not in ("cropped", "headscarf", *PB.VIEWS)]:
        del hair["swaps"][name]
    bare = {"headwear": "none", "mask": "none", "tails": "none"}
    r.variant("headwear", "none", swaps={**bare, "hair": "cropped"})
    r.variant("headwear", "headscarf", swaps={**bare, "hair": "headscarf"})
    r.data["description"] = r.data["description"].replace(
        "variants gender", "hood, face cloth, red headband and sash, sword on the back; states masked (rest: the "
        "mouth is covered, lip sync does not show) / unmasked (cloth under the chin) / armed (sword in the near "
        "hand); variants gender")
    r.data["description"] = r.data["description"].replace("hair_style, ", "")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                               "night", "I2", "ninja"))


if __name__ == "__main__":
    sys.exit(main())
