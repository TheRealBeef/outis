#!/usr/bin/env python3
""""mage" in every style (rounded, simple, professional), on the shared person body.

Body, head, hair, face, proportions and the gender / hair_style / skin_tone / beard variants come from
``_person_base.py``; this role adds a long robe to the boot tops with bell sleeves, a tall pointed hat with a wide
brim and a crooked tip (headwear: variant headwear none), gold trim (hat band and star, belt, cuffs, hem) and a wooden
staff with a crystal in the near hand (prop on hand_r, under the fist: it stays upright while the arm swings).
Variant crystal: plain or lit (it glows).

    python scripts/dev/assets/items/mage.py                         # check sheets (no save)
    python scripts/dev/assets/items/mage.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/mage.py --style simple --save   # save when the self-check is clear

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
from outis_anim import _glow_shapes, even, fillet, thick  # noqa: E402

META = dict(id="mage", name="mage", emoji="1F9D9", group="people_body", subgroup="person-fantasy", kind="character",
            template="biped", size_cm=205, plan="upright", drawn="side", main="shirt", tier=3, age="adult",
            tags=["mage", "wizard", "witch", "sorcerer", "magic", "spell", "staff", "pointed hat", "robe", "fantasy",
                  "fairy tale", "people", "character"],
            aliases=["wizard", "witch", "sorcerer", "sorceress", "magician"])

COLOURS = {
    "rounded": {"shirt": "#4a78ff", "trousers": "#4a78ff", "scarf": "#4a78ff", "shoe": "#80492a", "hair": "#80492a", "gold": "#ffd23f",
                "sleeve": "#7699ff", "crystal": "#8fe6ff", "line": "#15276b"},
    "simple": {"shirt": "#4a76ee", "trousers": "#4a76ee", "scarf": "#4a76ee", "shoe": "#8a5a32", "gold": "#ffd23f",
               "sleeve": "#7095f6", "crystal": "#a5e8fb", "line": "#28438f"},
    "professional": {"shirt": "#466cb4", "trousers": "#466cb4", "scarf": "#466cb4", "shoe": "#7a4a2a",
                     "gold": "#e2b843", "sleeve": "#5b82c8", "crystal": "#a9dcea", "line": "#22365f"},
}
# a bigger head on a shorter body in the big-head styles: the hat adds about a head of height
PRESET = {"rounded": dict(head=1.14, leg=0.86, torso=0.92), "simple": dict(head=1.2, leg=0.86, torso=0.92),
          "professional": dict(head=1.02)}
# robe half widths (waist, hem) per view and the hem height
ROBE = {"rounded": {"side": (16, 27), "front": (18, 31), "three_quarter": (17, 29), "hem": -8},
        "simple": {"side": (16, 26), "front": (23, 35), "three_quarter": (20, 31), "hem": -8},
        "professional": {"side": (20, 30), "front": (25, 37), "three_quarter": (23, 34), "hem": -8}}
# hat in head radii: brim line above the head centre, brim half width, brim thickness, cone base, cone height, band
HAT = {"rounded": dict(sit=0.62, brim=1.5, th=0.24, base=1.04, high=1.85, band=0.3, star=0.36),
       "simple": dict(sit=0.54, brim=1.62, th=0.22, base=1.1, high=2.1, band=0.3, star=0.36),
       "professional": dict(sit=0.5, brim=1.85, th=0.18, base=1.14, high=2.4, band=0.27, star=0.32)}
# staff: lean on the page (degrees, forward / outward), width, crystal radius, its height over the chin (below: clear of the mouth in a stride)
STAFF = {"rounded": dict(lean={"side": 36, "three_quarter": 34, "front": 15}, w=6.0, gem=8.5, over=-15),
         "simple": dict(lean={"side": 24, "three_quarter": 20, "front": 5}, w=5.2, gem=7.5, over=-13),
         "professional": dict(lean={"side": 19, "three_quarter": 15, "front": 4}, w=4.4, gem=6.4, over=-11)}


KEEP = ("opacity", "stroke")


def mass(r, style, pts, fill, rad, **kw):
    """One main shape in the style's way: soft corners, cut corners, small corners."""
    if style == "simple":
        return r.poly(PB.chamfer(pts, 1.8), fill, **kw)
    if style == "rounded":
        return r.poly(even(fillet(pts, rad), 2.6), fill, smooth=True, **kw)
    return r.poly(even(fillet(pts, rad), 1.6), fill, smooth=True, **kw)


def star(r, style, x, y, rad, fill):
    pts = [[x + rad * k * math.sin(math.pi * i / 5), y - rad * k * math.cos(math.pi * i / 5)]
           for i, k in ((i, 1.0 if i % 2 == 0 else 0.52) for i in range(10))]
    if style == "rounded":
        r.poly(even(fillet(pts, 1.6), 1.2), fill, smooth=True, stroke="none")
    else:
        r.poly(pts, fill, stroke="none")


def hat(c: PB.Ctx) -> None:
    r, st, v = c.r, c.style, c.view
    q = HAT[st]
    cx, cy, rx, ry = c.head
    yb = cy - ry * q["sit"]
    b, w, h, th = rx * q["base"], rx * q["brim"], ry * q["high"], ry * q["th"]
    back = {"side": 1.0, "three_quarter": 0.8, "front": 0.55}[v]

    def P(x, y):
        return [cx + x, yb - y]
    crook = back * rx
    cone = [P(-b, 0), P(-b * 0.62 - crook * 0.12, h * 0.42), P(-b * 0.4 - crook * 0.32, h * 0.72),
            P(-crook * 1.0, h * 0.94), P(-crook * 0.82, h * 1.02), P(-crook * 0.1, h * 0.96), P(b * 0.3, h * 0.6),
            P(b, 0)]
    mass(r, st, cone, "$shirt", [1, 7, 6, 3, 4, 9, 9, 1] if st != "professional" else [1, 6, 5, 1.2, 1.2, 5, 6, 1])
    if st == "simple":
        r.poly([P(b * 0.34, h * 0.36), P(b * 0.56, h * 0.36), P(b * 0.26, h * 0.6), P(-crook * 0.05, h * 0.9)],
               "$shirt.shade", stroke="none")
    elif st == "professional":
        r.poly(even([P(b * 0.4, h * 0.2), P(b * 0.72, h * 0.2), P(b * 0.22, h * 0.6), P(-crook * 0.1, h * 0.88),
                     P(-crook * 0.1, h * 0.7)], 1.6), "$shirt.shade", stroke="none", smooth=True)
        r.poly([P(-b * 0.68, h * 0.2), P(-b * 0.5, h * 0.2), P(-b * 0.36, h * 0.52), P(-b * 0.45, h * 0.52)],
               "$shirt.light", stroke="none")
    # the brim: a wide flat ellipse seen a little from below, over the cone's foot
    n = 12 if st == "simple" else 36
    tilt = math.radians({"side": 3, "three_quarter": 2, "front": 0}[v])
    pts = []
    for i in range(n):
        u = 2 * math.pi * (i + 0.5) / n
        x, y = w * math.cos(u), th * math.sin(u)
        pts.append([cx + x * math.cos(tilt) - y * math.sin(tilt), yb + th * 0.25 + x * math.sin(tilt) + y])
    r.poly(pts, "$shirt", smooth=st == "rounded")
    y0 = th * 0.35
    y1 = y0 + ry * q["band"]
    ins = {"rounded": 2.4, "simple": 1.6, "professional": 0.9}[st]

    def edge(y):
        return b * (1 - 0.38 * y / (h * 0.42)) - ins
    r.poly([P(-edge(y0), y0), P(edge(y0) * 0.98, y0), P(edge(y1) * 0.98, y1), P(-edge(y1), y1)], "$gold",
           stroke="none")
    star(r, st, cx - (crook * 0.1 if v != "front" else crook * 0.06), yb - (y1 + h * 0.21), ry * q["star"], "$gold")


def belt(c: PB.Ctx) -> None:
    """A gold belt with a hanging end and a pale throat edge, inside the torso."""
    r, st, v = c.r, c.style, c.view
    x0, x1, top, waist, _hem = c.torso
    h = {"rounded": 6.0, "simple": 5.6, "professional": 4.0}[st]
    y = waist - {"rounded": 9, "simple": 8, "professional": 8}[st]
    if st == "rounded":
        lo, hi = x0 + 3.4, x1 - 3.4
    else:
        spine = next(p for p in r.data["parts"] if p["id"] == "spine")
        name = PB.dname("" if c.gender == "person" else c.gender, v)
        hull = (spine["swaps"][name] if name else spine)["shapes"][0]["points"]
        xs = [p[0] + (q[0] - p[0]) * (y - p[1]) / (q[1] - p[1]) for p, q in zip(hull, hull[1:] + hull[:1])
              if min(p[1], q[1]) <= y <= max(p[1], q[1]) and p[1] != q[1]]
        ins = 1.8 if st == "simple" else 1.0
        lo, hi = min(xs) + ins, max(xs) - ins
    r.poly([[lo, y - h / 2], [hi, y - h / 2], [hi, y + h / 2], [lo, y + h / 2]], "$gold", stroke="none")
    bx = {"side": hi - (hi - lo) * 0.2, "front": (lo + hi) / 2, "three_quarter": lo + (hi - lo) * 0.6}[v]
    r.poly([[bx - h * 0.62, y - h * 0.8], [bx + h * 0.62, y - h * 0.8], [bx + h * 0.62, y + h * 0.8],
            [bx - h * 0.62, y + h * 0.8]], "$gold.shade", stroke="none")


def robe(r, style) -> None:
    """The long robe from the waist to the boot tops, in place of the base's knee skirt, with a gold hem."""
    part = next(p for p in r.data["parts"] if p["id"] == "skirt")
    part["shapes"], part["swaps"] = [], {}
    top, y1 = part["joint"][1] - 7, ROBE[style]["hem"]
    for g in PB.GENDERS:
        for v in PB.ALL_VIEWS:
            r.on("skirt", PB.dname("" if g == "person" else g, v))
            w, h = ROBE[style][v]
            w *= {"person": 1.0, "man": 0.98, "woman": 1.08}[g]
            o = 1.5 if v == "three_quarter" else 0
            mid = w + (h - w) * 0.55
            ym = top + (y1 - top) * 0.45
            mass(r, style, [[o - w, top], [o + w, top], [o + mid, ym], [o + h, y1], [o - h, y1], [o - mid, ym]],
                 "$shirt", [3, 3, 12, 5, 5, 12] if style == "rounded" else [2, 2, 12, 2, 2, 12])
            lace = {"rounded": 6, "simple": 5.4, "professional": 4}[style]
            ins = {"rounded": 2.8, "simple": 1.8, "professional": 1.0}[style]
            slope = (h - mid) / (y1 - ym) * lace
            if style == "simple":
                r.poly([[o + w * 0.5, top + 10], [o + w - 1.5, top + 10], [o + h - 3.2 - slope, y1 - lace - ins],
                        [o + h * 0.5, y1 - lace - ins]], "$shirt.shade", stroke="none")
            elif style == "professional":
                for a, b, t in ((-0.35, -0.5, 2.6), (0.12, 0.16, 2.6), (0.55, 0.6, 5.5)):
                    r.poly([[o + w * a, top + 14], [o + h * b + t, y1 - lace - ins],
                            [o + h * b - t * 0.4, y1 - lace - ins]], "$shirt.shade", stroke="none")
            r.poly([[o - h + ins + slope, y1 - lace - ins], [o + h - ins - slope, y1 - lace - ins],
                    [o + h - ins * 1.3, y1 - ins], [o - h + ins * 1.3, y1 - ins]], "$gold", stroke="none")
    r.draw()


def limb_axis(sh):
    """(a, b, half width at b) of a drawn limb piece: a capsule, or the crisp pen's chamfered quad."""
    if sh.get("shape") == "capsule":
        return sh["a"], sh["b"], sh.get("r2", sh["r"])
    p = sh["points"]
    k = [[(p[2 * i][j] + p[2 * i + 1][j]) / 2 for j in (0, 1)] for i in range(4)]
    a = [(k[0][j] + k[3][j]) / 2 for j in (0, 1)]
    b = [(k[1][j] + k[2][j]) / 2 for j in (0, 1)]
    return a, b, math.dist(k[1], k[2]) / 2


def bell_sleeves(r, style) -> None:
    """Each forearm widens to a bell cuff with a gold edge above the hand."""
    wide = {"rounded": 1.45, "simple": 1.5, "professional": 1.75}[style]
    for p in r.data["parts"]:
        if not p["id"].startswith("arm_lower_"):
            continue
        for name in [None] + list(p.get("swaps") or {}):
            d = p["swaps"][name] if name else p
            if not d.get("shapes"):
                continue
            sh = d["shapes"][0]
            a, b, w = limb_axis(sh)
            ln = math.dist(a, b)
            ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
            end = ln * {"rounded": 1.05, "simple": 0.94, "professional": 0.98}[style]

            def at(t, s):
                return [a[0] + ux * t - uy * s, a[1] + uy * t + ux * s]
            r.on(p["id"], name)
            W = w * wide
            mass(r, style, [at(ln * 0.1, -w), at(ln * 0.1, w), at(end, W), at(end, -W)], sh["fill"],
                 [1, 1, 3, 3] if style == "rounded" else 1.2)
            ins = {"rounded": 2.2, "simple": 1.4, "professional": 0.8}[style]
            band = {"rounded": 4.2, "simple": 5.0, "professional": 2.8}[style]
            far = str(sh["fill"]).endswith(".shade")
            k = (W - w) / (end - ln * 0.1) * band
            r.poly([at(end - ins - band, -W + ins + k), at(end - ins - band, W - ins - k), at(end - ins, W - ins),
                    at(end - ins, -W + ins)], "$gold.shade" if far else "$gold", stroke="none")
    r.draw()


def held_turn(r, view: str) -> float:
    """How far the idle (and the view's pose) turns what the near hand holds."""
    from src.gallery.visuals import motions as MO
    from src.gallery.visuals import rigs as RG
    up = {p["id"]: p.get("parent") for p in r.data["parts"]}
    clip = MO.builtin("idle")
    pose = MO.sample(MO.retarget(clip, RG.validate_rig(r.data)[0]), 0.0, 0.0, MO.param_env(clip, {}))[0]
    vp = (r.data.get("views") or {}).get(view) or {}
    turn, q = 0.0, "hand_r"
    while q:
        turn += (pose.get(q) or {}).get("rotate", 0.0) + (vp.get(q) or {}).get("rotate", 0.0)
        q = up.get(q)
    return turn


def staff(r, style, geo) -> None:
    """The wooden staff (part prop, under the fist), its crystal in a two-prong fork, and the crystal's glow."""
    q = STAFF[style]
    gems = {}
    joint = next(p["joint"] for p in r.data["parts"] if p["id"] == "prop")
    r.part("crystal", joint, parent="prop", z=21.6)

    def wood(pts):
        r.poly(even(pts, 2.2) if style == "rounded" else pts, "$shoe", smooth=style == "rounded")
    for v in PB.ALL_VIEWS:
        c = geo[v]
        hx, hy, _hr = c.hand
        lean = q["lean"][v] * (-1 if v == "front" else 1)
        a = math.radians(lean - held_turn(r, v))
        ux, uy, nx, ny = math.sin(a), -math.cos(a), math.cos(a), math.sin(a)
        chin = c.head[1] + c.head[3]
        cosl = math.cos(math.radians(lean))
        up, down = (hy - (chin - q["over"])) / cosl, (hy + 5) / cosl

        def at(t, x=0.0, hx=hx, hy=hy, ux=ux, uy=uy, nx=nx, ny=ny):
            return [hx + ux * t + nx * x, hy + uy * t + ny * x]
        r.on("prop", PB.dname("", v))
        w, g = q["w"], q["gem"]
        neck = up - g * 1.25
        wood(thick([at(down), at(neck)], w, join="round", cap="butt" if style == "simple" else "round"))
        fork = [at(neck + g * 0.95, -g * 1.02), at(neck + g * 0.2, -g * 0.8), at(neck - g * 0.15, 0),
                at(neck + g * 0.2, g * 0.8), at(neck + g * 0.95, g * 1.02)]
        wood(thick(fork, w * 0.8, join="round" if style != "simple" else "mitre"))
        if style == "professional":
            r.poly(thick([at(down + 6, -w * 0.1), at(neck - 5, -w * 0.1)], 1.8), "$shoe.light", stroke="none")
        x, y = at(up)
        gems[v] = (x, y)
        r.on("crystal", PB.dname("", v))
        if style == "simple":
            r.poly([at(up + g * 1.3), at(up + g * 0.35, g * 0.95), at(up - g * 0.6, g * 0.6), at(up - g * 0.95),
                    at(up - g * 0.6, -g * 0.6), at(up + g * 0.35, -g * 0.95)], "$crystal")
            r.poly([at(up + g * 0.95), at(up + g * 0.3, g * 0.68), at(up - g * 0.45, g * 0.4), at(up - g * 0.62)],
                   "$crystal.shade", stroke="none")
        else:
            r.circle(x, y, g, "$crystal")
        if style == "professional":
            r.poly([at(up + g * 0.72, -g * 0.1), at(up + g * 0.46, -g * 0.56), at(up - g * 0.12, -g * 0.72),
                    at(up + g * 0.16, -g * 0.14)], "#ffffff", stroke="none")
    r.draw()
    # a variant, not a state: a state drawn alone has no idle, so a held prop kept level would turn between the two
    r.part("glow", gems["side"], parent="prop", z=21.2)
    for v in PB.ALL_VIEWS:
        r.on("glow", PB.dname("", v))
        r.on("glow", PB.dname("lit", v))
        for sh in _glow_shapes(*gems[v], q["gem"] * 1.1, "#7fdcff"):
            if sh["shape"] == "circle":
                r.circle(sh.pop("cx"), sh.pop("cy"), sh.pop("r"), sh.pop("fill"), **{k: sh[k] for k in KEEP})
            else:
                r.capsule(sh["a"], sh["b"], sh["r"], sh["r2"], sh["fill"], **{k: sh[k] for k in KEEP})
    r.draw()
    for v in PB.VIEWS:
        pose = r.data["views"].setdefault(v, {})
        pose["crystal"] = {"swap": v}
        pose["glow"] = {"swap": v, "joint_x": round(gems[v][0], 2), "joint_y": round(gems[v][1], 2)}
    r.variant("crystal", "plain", swaps={})
    r.variant("crystal", "lit", swaps={"glow": "lit"})


def sleeve_slot(r) -> None:
    """The sleeves in their own lighter slot, so the arms read against the robe."""
    for p in r.data["parts"]:
        if p["id"].startswith("arm_"):
            for d in [p, *(p.get("swaps") or {}).values()]:
                for sh in d.get("shapes") or []:
                    for key, val in sh.items():
                        if str(val).startswith("$shirt"):
                            sh[key] = val.replace("$shirt", "$sleeve")


def small_lines(r, style) -> None:
    """The hat raises the smallest visible size past the body's thinnest lines (mouth, sleeve crease, boot sole)."""
    least = {"rounded": 2.6, "simple": 2.6, "professional": 1.3}[style]
    for p in r.data["parts"]:
        for d in [p, *(p.get("swaps") or {}).values()]:
            for sh in d.get("shapes") or []:
                if sh.get("shape") == "line" and sh.get("width", 9) < least and (
                        p["id"] == "mouth" or style == "professional"):
                    sh["width"] = least
                elif p["id"].startswith("foot_") and sh.get("shape") == "poly" and sh.get("stroke") == "none":
                    low = max(y for _x, y in sh["points"])
                    sh["points"] = [[x, low + (y - low) * 1.15] for x, y in sh["points"]]


def build(style: str):
    PB.PRESETS["mage"] = {"size_cm": META["size_cm"], style: PRESET[style]}
    geo = {}
    outfit = PB.Outfit(top="dress", sleeves="long", shoes="boots", collar=False, colours=dict(COLOURS[style]),
                       details=belt, headwear=hat, prop=lambda c: geo.__setitem__(c.view, c), prop_behind=True)
    r = PB.build(style, META, preset="mage", outfit=outfit)
    sleeve_slot(r)
    small_lines(r, style)
    robe(r, style)
    bell_sleeves(r, style)
    if style == "rounded":  # the robe hangs over both legs (rounded's near leg defaults over the top)
        for p in r.data["parts"]:
            if p["id"] in ("leg_upper_r", "leg_lower_r", "foot_r"):
                p["z"] = {"leg_upper_r": 1.0, "leg_lower_r": 1.1, "foot_r": 1.2}[p["id"]]
        for i, pid in enumerate(("leg_upper_l", "leg_lower_l", "foot_l")):
            r.data["views"]["front"][pid]["z"] = 1.0 + i / 10
    staff(r, style, geo)
    r.data["colours"].pop("trousers")
    r.data["description"] = r.data["description"].replace("(mage)", "(adult)")
    r.data["description"] += (" A mage: a long blue robe with bell sleeves and gold trim, a tall pointed hat with a "
                              "gold star (headwear none = bare head) and a wooden staff with a crystal in the near "
                              "hand; crystal=lit makes it glow. beard=beard with hair=white gives the "
                              "old wizard.")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets", "night", "I2", "mage"))


if __name__ == "__main__":
    sys.exit(main())
