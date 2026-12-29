#!/usr/bin/env python3
"""elf in every style (rounded, simple, professional): a woodland elf on the shared person body.

Body, head, face, hair, proportions and the gender / hair_style / skin_tone / beard variants come from
``_person_base.py``; this item adds long pointed ears (own parts ear_l / ear_r, so they turn with the head), a green
tunic with a leaf-cut hem, a leaf collar with a gold clasp, a brown belt, tall boots and a gold circlet with a green
stone (variant headwear none = no circlet; headscarf covers the ears). Both hands stay free.

    python scripts/dev/assets/items/elf.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/elf.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/elf.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
import _rounded as RD  # noqa: E402

META = dict(id="elf", name="elf", emoji="1F9DD", group="people_body", subgroup="person-fantasy", kind="character",
            template="biped", size_cm=175, plan="upright", drawn="side", main="shirt", tier=3,
            tags=["elf", "elven", "fantasy", "fairy tale", "folklore", "forest", "magic", "pointed ears", "people",
                  "character"],
            aliases=["wood elf", "elven person"])

COLOURS = {
    "rounded": {"shirt": "#5cc46a", "leaf": "#2f9150", "scarf": "#2f9150", "legs": "#7a5238", "shoe": "#7a5238",
                "mouth": "#7a5238", "hair": "#ffd86b", "gold": "#f0a820", "line": "#1f4a24"},
    "simple": {"shirt": "#5cc46a", "leaf": "#3a9a58", "legs": "#c98a4b", "shoe": "#7a4a26", "hair": "#ffd86b",
               "gold": "#f0a820", "line": "#2f6b39"},
    "professional": {"shirt": "#4e9a58", "leaf": "#33713f", "legs": "#a98a63", "shoe": "#6f4a30", "hair": "#e6cd8e",
                     "gold": "#d39a2c", "line": "#244a2a"},
}
NONE = {"stroke": "none"}

# ears in head units (x / rx, y / ry from the skull's centre): base top, upper edge, tip, lower edge, base bottom
EAR = {
    "rounded": {"side": {"r": [(-.06, -.28), (-.62, -.62), (-1.5, -1.0), (-1.0, -.12), (-.2, .4)]},
                "front": {"r": [(-.8, -.34), (-1.2, -.56), (-1.95, -.86), (-1.5, -.04), (-.84, .36)]},
                "three_quarter": {"r": [(-.5, -.3), (-.95, -.58), (-1.78, -.92), (-1.3, -.06), (-.6, .38)],
                                  "l": [(.7, -.4), (1.1, -.6), (1.6, -.84), (1.3, -.2), (.8, .16)]}},
    "simple": {"side": {"r": [(-.02, -.24), (-.6, -.56), (-1.62, -.98), (-.98, -.06), (-.16, .36)]},
               "front": {"r": [(-.84, -.3), (-1.24, -.52), (-2.05, -.88), (-1.5, .02), (-.86, .34)]},
               "three_quarter": {"r": [(-.46, -.26), (-.95, -.54), (-1.85, -.92), (-1.3, 0), (-.56, .36)],
                                 "l": [(.7, -.36), (1.15, -.56), (1.7, -.82), (1.36, -.12), (.8, .16)]}},
    "professional": {"side": {"r": [(.02, -.2), (-.42, -.48), (-1.42, -.92), (-.78, -.06), (-.16, .32)]},
                     "front": {"r": [(-.86, -.26), (-1.16, -.42), (-1.86, -.84), (-1.42, -.02), (-.88, .3)]},
                     "three_quarter": {"r": [(-.46, -.22), (-.86, -.46), (-1.66, -.88), (-1.14, -.02), (-.56, .32)],
                                       "l": [(.7, -.3), (1.1, -.46), (1.56, -.76), (1.3, -.12), (.8, .14)]}},
}
for _e in EAR.values():
    _e["front"]["l"] = [(-u, v) for u, v in _e["front"]["r"]]
EAR_JOINT = {"side": {"r": -.1}, "front": {"r": -.84, "l": .84}, "three_quarter": {"r": -.5, "l": .74}}
EAR_Z = {"r": 8.7, "l": 3}  # the near ear lies over the hair and the circlet, the far one behind the head


def part_of(r, pid):
    return next(p for p in r.data["parts"] if p["id"] == pid)


def drawings(part):
    return [part] + list((part.get("swaps") or {}).values())


# ── details on the torso: leaf collar + clasp ─────────────────────────────

def collar(c) -> None:
    r, st, v = c.r, c.style, c.view
    x0, x1, _top, waist, _hem = c.torso
    S, w = c.P["Sy"], x1 - x0
    top = S - {"rounded": 11, "simple": 2.2, "professional": 3.0}[st]
    drop = (waist - S) * {"rounded": .44, "simple": .3, "professional": .24}[st]
    g = {"rounded": 3.6, "simple": 3.2, "professional": 2.0}[st]
    cx = c.head[0] + (1.5 if v == "three_quarter" else 0)
    if v == "side":
        a, b = -w * .3, w * .3
        tips = [(-w * .2, .95), (w * .12, 1.25)]
        kx = w * .3
    else:
        k = .32 if st == "professional" else .34
        a, b = cx - w * k, cx + w * k
        tips = [(cx - w * .24, 1.0), (cx, 1.35), (cx + w * .24, 1.0)]
        kx = cx
    inn = (b - a) * .14
    pts, n = [[a + inn, top], [b - inn, top]], len(tips)
    edge = [b] + [(tips[i][0] + tips[i - 1][0]) / 2 for i in range(n - 1, 0, -1)] + [a]
    for i, (tx, td) in enumerate(reversed(tips)):
        pts.append([edge[i], S + drop * (.45 if i else .3)])
        pts.append([tx, S + drop * td])
    pts.append([a, S + drop * .3])
    if st == "rounded":
        RD.rpoly(r, pts, "$leaf", rad=2, **NONE)
    else:
        r.poly(PB.chamfer(pts, 1.0), "$leaf", **NONE)
    ky = S + drop * .32
    if st == "rounded" and v == "side":  # in front of the near arm's shoulder, not half under it
        kx, ky, g = 11.5, S - 5, 3.2
    if st == "simple":
        r.poly([[kx, ky - g * 1.2], [kx + g, ky], [kx, ky + g * 1.2], [kx - g, ky]], "$gold", **NONE)
    else:
        r.ellipse(kx, ky, g, g, "$gold", **NONE)


# ── circlet ───────────────────────────────────────────────────────────────

def circlet(c) -> None:
    """A thin gold band across the brow, dipping to a point with a green stone where the face looks."""
    r, st, v = c.r, c.style, c.view
    cx, cy, rx, ry = c.head
    t = {"rounded": .17, "simple": .17, "professional": .15}[st]
    y = {"rounded": -.5, "simple": -.5, "professional": -.5}[st]
    e = {"rounded": .8, "simple": .95, "professional": .88}[st]
    u = {"side": .66, "front": 0.0, "three_quarter": .34}[v]
    a, b = -e, e * (.96 if v == "side" else 1.0)
    dip = .1
    low = [(a, y + t * .4), (u - .3, y + t * .5 + dip * .5), (u, y + t * .5 + dip * 1.5),
           (min(u + .3, b - .04), y + t * .5 + dip * .5), (b, y + t * .4)]
    up = [(b, y - t * .6), (u, y - t * .5 + dip * .5), (a, y - t * .6)]
    r.poly([[cx + p * rx, cy + q * ry] for p, q in low + up], "$gold", **NONE)
    g = {"rounded": 3.4, "simple": 3.0, "professional": 1.9}[st]
    gx, gy = cx + u * rx, cy + (y + dip * .8) * ry
    k = .8 if v == "side" else 1.0
    if st == "simple":
        r.poly([[gx, gy - g * 1.15], [gx + g * k, gy], [gx, gy + g * 1.15], [gx - g * k, gy]], "$leaf", **NONE)
    else:
        r.ellipse(gx, gy, g * k, g * 1.1, "$leaf", **NONE)


# ── tunic skirt ───────────────────────────────────────────────────────────

def tunic(r, style, P) -> None:
    """The skirt of the tunic for every presentation: leaf points round the hem, a brown belt, a gold buckle."""
    p = part_of(r, "skirt")
    p["z"] = 5.5
    if style == "rounded":  # rounded's legs default over the top: the tunic hangs over them
        for k, pid in enumerate(("leg_upper", "leg_lower", "foot")):
            part_of(r, f"{pid}_r")["z"] = 1 + k / 10
            r.data["views"]["front"][f"{pid}_l"]["z"] = 1 + k / 10
    Hy, Ky = P["Hy"], P["Ky"]
    y0 = Hy - {"rounded": 9, "simple": 7, "professional": 8}[style]
    y1 = Hy + (Ky - Hy) * {"rounded": .72, "simple": .5, "professional": .55}[style]
    leaf = {"rounded": 7, "simple": 8, "professional": 9}[style]
    bh = {"rounded": 6.5, "simple": 6.5, "professional": 5}[style]
    G = None if style == "rounded" else PB.Geo(P)
    for g in PB.GENDERS:
        for v in PB.ALL_VIEWS:
            d = p if (g, v) == ("person", "side") else p["swaps"][PB.dname("" if g == "person" else g, v)]
            d["shapes"] = []
            PB.into(r.on("skirt"), "" if g == "person" else g, v)
            o = 0 if v != "three_quarter" else 1.0 if style == "rounded" else 1.5
            if style == "rounded":
                half = {"side": 19, "front": 22, "three_quarter": 21}[v] * {"person": 1, "man": .98, "woman": 1.03}[g]
            else:
                t = G.torso(v, g, "shirt")
                xs = [q[0] for q in t if q[1] > Hy - 2]
                half, o = (max(xs) - min(xs)) / 2 + .4, (max(xs) + min(xs)) / 2
            low = half + {"rounded": 3.5, "simple": 4.5, "professional": 4}[style] * (1.35 if g == "woman" else 1)
            n = 3 if v == "side" else 4
            hem = []
            for i in range(n):  # leaf tips point down, the notches between them reach up
                a = low - 2 * low * i / n
                m = a - low / n
                hem += [[a, y1 - leaf * .5], [m, y1 + leaf * .5]]
            hem.append([-low, y1 - leaf * .5])
            pts = [[o - half, y0], [o + half, y0]] + [[o + x, y] for x, y in hem]
            if style == "rounded":
                RD.rpoly(r, pts, "$shirt", rad=3)
            else:
                r.poly(PB.chamfer(pts, 1.6 if style == "simple" else 1.0), "$shirt")
                r.poly([[o + half * .55, y0 + bh], [o + half - 1.6, y0 + bh], [o + low - 2.6, y1 - leaf * .55],
                        [o + low * (1 - 1 / n), y1 + leaf * .2]], "$shirt.shade", **NONE)
            e = {"rounded": 3.0, "simple": 1.8, "professional": 1.0}[style]
            b0 = y0 + e
            r.poly([[o - half + e * .7, b0], [o + half - e * .7, b0], [o + half - e * .5, b0 + bh],
                    [o - half + e * .5, b0 + bh]], "$shoe", **NONE)
            bx = o + {"side": half * .58, "front": 0, "three_quarter": half * .3}[v]
            bw = bh * (.45 if v == "side" else .62)
            r.poly(PB.chamfer([[bx - bw, b0 + .3], [bx + bw, b0 + .3], [bx + bw, b0 + bh - .3], [bx - bw, b0 + bh - .3]],
                              1.0), "$gold", **NONE)
    r.draw()


# ── ears ──────────────────────────────────────────────────────────────────

def ears(r, style, heads) -> None:
    k = heads["side"][3]
    for d in drawings(part_of(r, "head")):  # the person's round ears make way for the pointed ones
        d["shapes"] = [s for s in d.get("shapes") or []
                       if not (s.get("shape") == "ellipse" and s.get("rx", 99) < .3 * k and s.get("ry", 0) > s["rx"]
                               and abs(s["cy"] - heads["side"][1]) < .15 * k)]

    def at(v, uv):
        cx, cy, rx, ry = heads[v]
        return [[cx + u * rx, cy + w * ry] for u, w in uv]
    for s in ("l", "r"):
        jx = EAR_JOINT["side"].get(s, -.1)
        r.part(f"ear_{s}", at("side", [(jx, .06)])[0], parent="head", std=f"ear_{s}", z=EAR_Z[s])
        for v in PB.ALL_VIEWS:
            PB.into(r, "", v)
            uv = EAR[style][v].get(s)
            if not uv:
                continue
            far = s == "l" and v != "front"
            pts, fill = at(v, uv), "$skin.shade" if far else "$skin"
            mx, my = sum(q[0] for q in pts) / 5, sum(q[1] for q in pts) / 5
            inner = [[mx + (x - mx) * .52, my + (y - my) * .52] for x, y in pts]
            for q, f, kw in ((pts, fill, {}), (inner, "$skin.shade", NONE)):
                if far and q is inner:
                    continue
                if style == "simple":
                    r.poly(PB.chamfer(q, 1.4), f, **kw)
                elif style == "rounded":
                    RD.rpoly(r, q, f, rad=5 if q is pts else 2, **kw)
                else:
                    RD.rpoly(r, q, f, rad=2.4 if q is pts else 1.2, **kw)
        for v in PB.ALL_VIEWS:
            PB.into(r, "covered", v)
        r.draw()
        for v in PB.VIEWS:
            r.data["views"][v][f"ear_{s}"] = {"swap": v, "joint_x": round(at(v, [(EAR_JOINT[v][s], 0)])[0][0], 2)}


def build(style: str):
    heads = {}

    def band(c):
        heads[c.view] = c.head
        circlet(c)

    outfit = PB.Outfit(top="dress", sleeves="long", shoes="boots", collar=False, colours=dict(COLOURS[style]),
                       details=collar, headwear=band)
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="long")
    tunic(r, style, PB.scaled(style, "adult"))
    ears(r, style, heads)
    r.data["variants"]["headwear"]["headscarf"]["swaps"].update(headwear="none", ear_l="covered", ear_r="covered")
    for slot in ("trousers", "collar"):
        r.data["colours"].pop(slot, None)
    r.data["description"] = r.data["description"].replace(
        "variants gender", "long pointed ears, a green leaf-hemmed tunic with a brown belt, tall boots and a gold "
        "circlet; hands free; variants gender").replace(
        "headwear in every view", "headwear (none = no circlet, headscarf covers the ears) in every view")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                               "night", "I2", "elf"))


if __name__ == "__main__":
    sys.exit(main())
