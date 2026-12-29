#!/usr/bin/env python3
""""person with veil" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard variants come from
``_person_base.py``; this item adds a white wedding gown (own bell skirt over the legs), a long pale veil hanging
from the crown (part ``veil`` on the head, behind the body), a flower band, and a posy in the near hand. gender=man
wears a slate suit with a bow tie under the same veil. States: veil_up (rest) / veil_down (a sheer panel over the
face).

    python scripts/dev/assets/items/person_with_veil.py                         # check sheets (no save)
    python scripts/dev/assets/items/person_with_veil.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/person_with_veil.py --style simple --save   # save when the self-check is clear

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
from singer import _rename  # noqa: E402

META = dict(id="person_with_veil", name="person with veil", emoji="1F470", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=172, plan="upright", drawn="side",
            main="shirt", tier=2,
            tags=["bride", "groom", "wedding", "veil", "marriage", "gown", "bouquet", "people", "character"],
            aliases=["bride", "bride with veil", "groom with veil"])

COLOURS = {
    "rounded": {"shirt": "#ffffff", "trousers": "#ffffff", "shoe": "#ff8fa3", "scarf": "#ff8fa3", "veil": "#d3e2f6",
                "leaf": "#5cc46a", "line": "#2f3a56"},
    "simple": {"shirt": "#ffffff", "trousers": "#ffffff", "shoe": "#ff8fa3", "scarf": "#ff8fa3", "veil": "#d6e2f0",
               "leaf": "#5cc46a", "line": "#46536e"},
    "professional": {"shirt": "#f8f6f1", "trousers": "#f8f6f1", "shoe": "#d9a3a8", "scarf": "#d98c98",
                     "veil": "#dbe4ee", "leaf": "#4e9a58", "line": "#3a4458"},
}
SUIT = {"rounded": {"shirt": "#5f6b80", "trousers": "#5f6b80", "shoe": "#6a5a50"},
        "simple": {"shirt": "#5f6b80", "trousers": "#5f6b80", "shoe": "#6a5a50"},
        "professional": {"shirt": "#566072", "trousers": "#566072", "shoe": "#6a5a50"}}
# gown skirt half widths (waist, hem) per view, and the hem height
SKIRT = {"rounded": {"side": (16, 27), "front": (18, 31), "three_quarter": (17, 29), "hem": -7},
         "simple": {"side": (16, 27), "front": (23, 36), "three_quarter": (20, 32), "hem": -6},
         "professional": {"side": (21, 33), "front": (26, 40), "three_quarter": (24, 37), "hem": -6}}
VEIL_Z = {"side": -30, "front": -30, "three_quarter": -30}


def blossom(r, style, x, y, rad, fill="$scarf"):
    """One flower: rounded a ball, simple an octagon, professional five petals; a light centre."""
    if style == "rounded":
        r.circle(x, y, rad, fill)
        r.circle(x, y, rad * 0.4, "#ffffff", stroke="none")
    elif style == "simple":
        r.poly([[x + rad * math.cos(math.radians(a)), y + rad * math.sin(math.radians(a))]
                for a in range(22, 382, 45)], fill)
        r.poly([[x + rad * 0.57 * math.cos(math.radians(a)), y + rad * 0.57 * math.sin(math.radians(a))]
                for a in range(0, 360, 60)], "#ffffff", stroke="none")
    else:
        r.poly([[x + rad * (1.0 if i % 2 == 0 else 0.78) * math.cos(math.radians(36 * i - 90)),
                 y + rad * (1.0 if i % 2 == 0 else 0.78) * math.sin(math.radians(36 * i - 90))]
                for i in range(10)], fill, smooth=True)
        r.circle(x, y, rad * 0.36, "#ffffff", stroke="none")


def cloth(pen, pts, fill, **kw):
    """Hanging cloth: professional gets evenly spaced points (its smooth corners overshoot into knobs otherwise)."""
    if pen.style == "professional":
        return pen.r.poly(PB.even(PB.chamfer(pts, 3.0), 3.0), fill, smooth=True, **kw)
    return pen.shape(pts, fill, tight=True, **kw)


def bodice(c: PB.Ctx) -> None:
    """Gown: a pink waist sash. Suit (man): a white shirt V with a bow tie."""
    r, st, v = c.r, c.style, c.view
    x0, x1, top, waist, _hem = c.torso
    S = c.P["Sy"]
    if c.gender != "man":
        h = {"rounded": 6, "simple": 6.5, "professional": 5}[st]
        y = waist - h - {"rounded": 8, "simple": 5, "professional": 14}[st]
        k = {"rounded": 0.1, "simple": 0.08, "professional": 0.12}[st]
        if st == "professional" and c.gender == "woman":
            k = 0.16
        w = (x1 - x0) * k
        r.poly([[x0 + w, y], [x1 - w, y], [x1 - w, y + h], [x0 + w, y + h]], "$scarf", stroke="none")
        return
    cx = x1 - (x1 - x0) * 0.22 if v == "side" else c.head[0] + (2.0 if v == "three_quarter" else 0)
    vw = (x1 - x0) * (0.13 if v == "side" else 0.17)
    d = (waist - S) * 0.5
    y0 = S - 3
    r.poly([[cx - vw, y0], [cx + vw, y0], [cx, y0 + d]], "#ffffff", smooth=False, stroke="none")
    b = max(vw * 0.85, 3.4)
    y = y0 + (5 if st == "rounded" else 3.5)
    r.poly([[cx - b, y - b * 0.55], [cx, y - b * 0.2], [cx + b, y - b * 0.55], [cx + b, y + b * 0.55],
            [cx, y + b * 0.2], [cx - b, y + b * 0.55]], "$scarf", smooth=False, stroke="none")


def posy(c: PB.Ctx) -> None:
    """A small bouquet held upright in the near fist: ribboned stems below, leaves and blossoms above."""
    r, st, v = c.r, c.style, c.view
    hx, hy, hr = c.hand
    R = hr * {"rounded": 1.0, "simple": 1.35, "professional": 1.5}[st]
    x = hx + (R * 0.5 if v != "front" else -R * 0.2)
    y = hy - R * 1.15
    w = hr * 0.55
    core = R * 1.55
    if st == "simple":
        r.poly([[x + core * math.cos(math.radians(a)), y + core * math.sin(math.radians(a))]
                for a in range(22, 382, 45)], "$leaf")
    else:
        r.circle(x, y, core, "$leaf")
    c.pen.shape([[hx - w, y], [hx + w, y], [hx + w * 1.3, hy + hr * 2.0], [hx - w * 1.3, hy + hr * 2.0]], "$leaf",
                tight=True)
    for dx, dy, f in ((0.0, -0.8, "$scarf"), (-0.8, 0.0, "$scarf.light"), (0.8, 0.0, "$scarf.light"),
                      (0.0, 0.62, "$scarf")):
        blossom(r, st, x + dx * R, y + dy * R, R * 0.72, f)


def band(geo):
    """Headwear callable: the veil's gathered top over the crown, and a flower band; records each view's Ctx."""
    def draw(c: PB.Ctx) -> None:
        geo[c.view] = c
        cx, cy, rx, ry = c.head
        e = PB.ell
        if c.view == "front":
            pts = e(cx, cy, rx * 1.2, ry * 1.19, 175, 365, 15) + e(cx, cy + ry * 0.05, rx * 0.97, ry * 0.93, 0, -180, 13)
        else:
            tq = c.view == "three_quarter"
            f = -52 if tq else -60
            back = cy + ry * (1.35 if c.style != "professional" else 1.7)
            wide = tq and c.style == "rounded"  # over the long hair, which swells out behind the head
            pts = e(cx, cy, rx * 1.18, ry * 1.18, f, -135 if wide else -185, 12) + (
                [[cx - rx * 1.36, cy - ry * 0.45], [cx - rx * 1.5, cy + ry * 0.2]] if wide else []) + [
                [cx - rx * (1.55 if wide else 1.22), back], [cx - rx * (0.8 if tq else 0.62), back],
                [cx - rx * (0.86 if tq else 0.5), cy + ry * 0.2], [cx - rx * (0.6 if tq else 0.3), cy - ry * 0.55]]
        c.pen.shape(pts, "$veil")
        rad = ry * {"rounded": 0.2, "simple": 0.23, "professional": 0.24}[c.style]
        angs = {"front": (-140, -115, -90, -65, -40), "side": (-112, -84, -56), "three_quarter": (-125, -98, -71, -44)}
        for i, a in enumerate(angs[c.view]):
            a = math.radians(a)
            blossom(c.r, c.style, cx + rx * 1.02 * math.cos(a), cy + ry * 1.0 * math.sin(a), rad,
                    "$scarf" if i % 2 == 0 else "$scarf.light")
    return draw


def gown(r, style) -> None:
    """The bell skirt to the shoe tops in place of the base's knee skirt; none for the suit."""
    pen = PB.Pen(r, style)
    part = next(p for p in r.data["parts"] if p["id"] == "skirt")
    part["shapes"], part["swaps"] = [], {}
    top = part["joint"][1] - 7
    for g in PB.GENDERS:
        for v in PB.ALL_VIEWS:
            r.on("skirt", PB.dname("" if g == "person" else g, v))
            if g == "man":
                continue
            w, h = SKIRT[style][v]
            y1 = SKIRT[style]["hem"]
            w *= 1.08 if g == "woman" else 1.0
            o = 1.5 if v == "three_quarter" else 0

            def at(t):
                return top + (y1 - top) * t
            cloth(pen, [[o - w, top], [o + w, top], [o + w + (h - w) * 0.62, at(0.45)], [o + h, y1], [o - h, y1],
                        [o - w - (h - w) * 0.62, at(0.45)]], "$shirt")
            lace = {"rounded": 6.5, "simple": 6, "professional": 5}[style]
            ins = {"rounded": 2.6, "simple": 1.6, "professional": 0.8}[style]
            r.poly([[o - h + ins + 0.6, y1 - lace - ins], [o + h - ins - 0.6, y1 - lace - ins],
                    [o + h - ins, y1 - ins], [o - h + ins, y1 - ins]], "$veil", stroke="none")
            if style == "simple":
                r.poly([[o + w * 0.55, top + 8], [o + w - 1.5, top + 8], [o + h - 3, y1 - lace - ins],
                        [o + h * 0.5, y1 - lace - ins]], "$shirt.shade", stroke="none")
            elif style == "professional":
                for a, b, th in ((-0.35, -0.5, 2.6), (0.12, 0.16, 2.6), (0.55, 0.62, 5.5)):
                    r.poly([[o + w * a, top + 14], [o + h * b + th, y1 - lace - ins], [o + h * b - th * 0.4, y1 - lace - ins]],
                           "$shirt.shade", stroke="none")
    r.draw()


def veil(r, style, geo) -> None:
    """The long back veil (behind the body) and the sheer blusher (drawn only in veil_down)."""
    pen = PB.Pen(r, style)
    hy = next(p for p in r.data["parts"] if p["id"] == "hips")["joint"][1]
    side = geo["side"]
    r.part("veil", [side.head[0], side.head[1] - side.head[3]], parent="head", z=VEIL_Z["side"])
    low = hy * 0.42
    for v in PB.ALL_VIEWS:
        cx, cy, rx, ry = geo[v].head
        r.on("veil", PB.dname("", v))
        h = SKIRT[style][v][1]
        e = PB.ell
        if v == "front":
            k0, k1 = {"rounded": (0.9, 0.94), "simple": (0.66, 0.86), "professional": (0.5, 0.78)}[style]
            w = h + {"rounded": 15, "simple": 13, "professional": 11}[style]
            pts = e(cx, cy, rx * 1.2, ry * 1.18, -180, 0, 13) + [
                [cx + w * k0, cy + ry * 1.2], [cx + w * k1, (cy + low) / 2], [cx + w, low], [cx - w, low],
                [cx - w * k1, (cy + low) / 2], [cx - w * k0, cy + ry * 1.2]]
        else:
            tq = v == "three_quarter"
            back = -h - {"rounded": 15, "simple": 16, "professional": 15}[style]
            pts = e(cx, cy, rx * 1.18, ry * 1.18, -60, -180, 9) + [
                *([[cx - rx * 1.52, cy + ry * 0.6]] if tq and style == "rounded" else []),
                [min(cx - rx * (1.55 if tq and style == "rounded" else 1.2), back * 0.78), (cy + low) / 2], [back, low], [h * (0.6 if tq else 0.2), low],
                [h * 0.3, (cy + low) / 2], [cx, cy]]
        cloth(pen, pts, "$veil")
        if style != "rounded":
            t = 3.4 if style == "simple" else 2.2
            for s in ((-1, 1) if v == "front" else (-1,)):
                xt = cx + s * rx * 1.0 if v == "front" else cx - rx * 0.95
                xb = s * (h + 5) if v == "front" else -h - 6
                r.poly([[xt, cy + ry * 1.3], [xb + t, low - 3], [xb - t, low - 3]], "$veil.shade", stroke="none")
    r.draw()
    r.part("blusher", [side.head[0], side.head[1] - side.head[3]], parent="head", z=11)
    for v in PB.VIEWS:
        r.on("blusher", v)
    for v in PB.ALL_VIEWS:
        cx, cy, rx, ry = geo[v].head
        r.on("blusher", PB.dname("down", v))
        if v == "front":
            pts = PB.ell(cx, cy, rx * 1.02, ry * 0.98, -170, -10, 11) + [[cx + rx * 1.16, cy + ry * 1.3],
                                                                         [cx - rx * 1.16, cy + ry * 1.3]]
        else:
            b = -0.85 if v == "three_quarter" else -0.5
            pts = PB.ell(cx, cy, rx * 1.05, ry * 1.0, -100, -25, 6) + [
                [cx + rx * 1.2, cy + ry * 0.2], [cx + rx * 1.2, cy + ry * 1.3], [cx + rx * b, cy + ry * 1.3],
                [cx + rx * b, cy + ry * 0.2]]
        pen.shape(pts, "#ffffff", tight=True, stroke="none", opacity=0.45)
    r.draw()
    for v in PB.VIEWS:
        pose = r.data["views"][v]
        jx = round(geo[v].head[0], 2)
        pose["veil"] = {"swap": v, "z": VEIL_Z[v], "joint_x": jx}
        pose["blusher"] = {"swap": v, "joint_x": jx}
    r.state("veil_up", {"blusher": {"swap": "plain"}})
    r.state("veil_down", {"blusher": {"swap": "down"}})


def build(style: str):
    geo = {}
    outfit = PB.Outfit(top="shirt", sleeves="long", bottom="skirt", shoes="shoes", collar=False,
                       colours=dict(COLOURS[style], legs=COLOURS[style]["trousers"]), details=bodice,
                       headwear=band(geo), prop=posy, prop_behind=True)
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="long")
    gown(r, style)
    veil(r, style, geo)
    if style == "rounded":  # the gown hangs over both legs (rounded's near leg defaults over the top)
        for p in r.data["parts"]:
            if p["id"] in ("leg_upper_r", "leg_lower_r", "foot_r"):
                p["z"] = {"leg_upper_r": 1.0, "leg_lower_r": 1.1, "foot_r": 1.2}[p["id"]]
        for i, pid in enumerate(("leg_upper_l", "leg_lower_l", "foot_l")):
            r.data["views"]["front"][pid]["z"] = 1.0 + i / 10
    for p in r.data["parts"]:  # lace sleeves in their own slot, so the arms read against the gown
        if p["id"].startswith("arm_"):
            for d in [p, *(p.get("swaps") or {}).values()]:
                for sh in d.get("shapes") or []:
                    if str(sh.get("fill", "")).startswith("$shirt"):
                        sh["fill"] = sh["fill"].replace("$shirt", "$sleeve")
                    if str(sh.get("stroke", "")).startswith("$shirt"):
                        sh["stroke"] = sh["stroke"].replace("$shirt", "$sleeve")
    r.data["merge_outline"] = ["arm_upper_r", "arm_upper_l"]
    r.data["colours"]["sleeve"] = COLOURS[style]["veil"]
    # part "posy" (std prop), not "prop": as in singer.py, the held-prop keep-level is not in a state drawn alone
    for key in ("parts", "views", "variants"):
        _rename(r.data.get(key), "prop", "posy")
    va = r.data["variants"]
    va["gender"]["man"]["colours"] = dict(SUIT[style], legs=SUIT[style]["trousers"], sleeve=SUIT[style]["shirt"])
    va["gender"]["woman"].setdefault("swaps", {})["hair"] = "long"
    va["headwear"]["none"]["swaps"].update(veil="none", blusher="none")
    for pid in ("veil", "blusher"):
        for v in PB.ALL_VIEWS:
            r.on(pid, PB.dname("none", v))
    r.draw()
    r.data["description"] += (" White wedding gown with a pink sash, a long pale veil with a flower band and a posy in "
                              "the near hand; gender=man wears a slate suit and bow tie. States veil_up (rest) / "
                              "veil_down (sheer panel over the face).")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots", "night",
                                                                "I2", "person_with_veil"))


if __name__ == "__main__":
    sys.exit(main())
