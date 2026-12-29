#!/usr/bin/env python3
"""genie in every style (rounded, simple, professional), on the shared person body.

Head, face, arms, torso, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds blue skin, a purple waistcoat, a gold belt, cuffs and earring, a topknot in a gold
ring, and a tail of smoke instead of legs (hips -> tail_1 -> tail_2 -> tail_3; the leg and foot joints stay, empty, so
every biped clip finds the same skeleton). It hovers just over the ground.

States: plain (rest) | arms_folded | from_lamp (the smoke runs down into the spout of a gold lamp, part "lamp").

    python scripts/dev/assets/items/genie.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/genie.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/genie.py --style simple --save   # save when the self-check is clear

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

META = dict(id="genie", name="genie", emoji="1F9DE", group="people_body", subgroup="person-fantasy",
            kind="character", template="biped", size_cm=190, plan="upright", drawn="side", main="skin", tier=3,
            tags=["genie", "djinn", "jinn", "lamp", "magic", "wish", "smoke", "spirit", "fantasy", "fairy tale",
                  "people", "character"],
            aliases=["djinni", "genie of the lamp"])

COLOURS = {
    "rounded": {"skin": "#45a8ff", "smoke": "#a5dcff", "shirt": "#8f4df0", "gold": "#ffd23f", "hair": "#5f4a80",
                "eye": "#1d2140", "mouth": "#1d3d80", "cheek": "#a08bff", "scarf": "#8f4df0", "line": "#123468"},
    "simple": {"skin": "#4da3f7", "smoke": "#a3d5f7", "shirt": "#8a55e0", "gold": "#ffd23f", "hair": "#5f4a80",
               "eye": "#1f2440", "scarf": "#8a55e0", "line": "#275a94"},
    "professional": {"skin": "#5b9bd0", "smoke": "#a9cde6", "shirt": "#7055a4", "gold": "#e2b843", "hair": "#574a6e",
                     "eye": "#1f2838", "scarf": "#7055a4", "line": "#234561"},
}
LEGS = [f"{seg}_{s}" for seg in ("leg_upper", "leg_lower", "foot") for s in ("l", "r")]

# smoke centre lines, side view (x, y, half width), waist to tip; "lamp" runs down into the lamp's spout
SMOKE = {
    "rounded": {"rest": [(0, -47, 17), (5, -34, 16), (-1, -22, 13), (-18, -14, 10), (-35, -17, 7), (-43, -29, 4.5)],
                "lamp": [(0, -47, 17), (-3, -38, 11), (0, -31, 7.5), (7, -26, 5.5), (13, -22, 4.5), (18, -18, 3.5)]},
    "simple": {"rest": [(0, -61, 17), (7, -44, 16), (0, -27, 13), (-18, -14, 9), (-38, -15, 6), (-50, -30, 1.5)],
               "lamp": [(0, -61, 17), (3, -51, 13), (3, -43, 10), (9, -35, 7), (16, -30, 5), (21, -24, 3)]},
    "professional": {"rest": [(0, -84, 19), (6, -64, 17.5), (3, -44, 14), (-9, -25, 10.5), (-29, -13, 7), (-52, -24, 1)],
                     "lamp": [(0, -84, 19), (5, -68, 14.5), (1, -53, 10.5), (3, -40, 7.5), (12, -30, 5), (18, -21, 2.5)]},
}
TAILS = ("hips", "tail_1", "tail_2", "tail_3")
CUTS = {"hips": (0, 1), "tail_1": (1, 2), "tail_2": (2, 4), "tail_3": (4, 5)}      # centre-line samples per piece
WAIST = {"rounded": 1.12, "simple": 1.38, "professional": 1.3}                     # front half width / side half width


def smoke_line(style, view, kind):
    pts = SMOKE[style][kind]
    out = []
    for i, (x, y, w) in enumerate(pts):
        wide = 1 + (WAIST[style] - 1) * (0 if view == "side" else 1 if view == "front" else 0.5) * max(0, 1 - i * 0.4)
        kx = 1.0 if view == "side" or kind == "lamp" else 0.5 if view == "front" and style == "rounded" else 0.85
        low = (0.45 if style == "rounded" else 0.68) if view == "front" and kind == "rest" and i >= 4 else 1.0      # the tip stays clear of the hand
        out.append((-x * kx if view == "front" and kind == "rest" else x * kx, y * low, w * wide))
    return out


def smoke(r, style, view, kind, pid):
    pts = smoke_line(style, view, kind)
    # into the lamp the smoke is one still piece on the hips: a swaying tail would leave the spout
    lo, hi = CUTS[pid] if kind == "rest" else (0, len(pts) - 1)
    if style == "rounded":
        for i in range(lo, hi):
            (x0, y0, w0), (x1, y1, w1) = pts[i], pts[i + 1]
            r.capsule([x0, y0], [x1, y1], w0, w1, "$smoke")
        return
    from ghost import curve, tail_piece
    x, y, w = pts[lo]
    if style == "simple":
        r.poly(tail_piece(pts, lo, hi), "$smoke")
        if lo:      # a faceted knuckle at the joint, so a bend never opens a notch
            r.poly([[x + w * 0.98 * math.cos(math.radians(a)), y + w * 0.98 * math.sin(math.radians(a))]
                    for a in range(0, 360, 36)], "$smoke")
        return
    per = 6
    fine = curve(pts, per)
    n = (len(fine) - 1) / (len(pts) - 1)
    r.poly(tail_piece(fine, int(round(lo * n)), int(round(hi * n))), "$smoke", smooth=False)
    if lo:
        r.circle(x, y, w, "$smoke")


def lamp(r, style):
    """A gold oil lamp under the smoke: spout at the right (its mouth where the smoke ends), ring handle at the left."""
    if style == "rounded":
        r.ring(-27, -11, 7.5, 3.4, "$gold")
        r.capsule([4, -8], [18, -15], 5, 4, "$gold")
        r.ellipse(-6, -10.5, 18, 7.5, "$gold")
        r.ellipse(-6, -3.5, 10, 3.5, "$gold")
        r.ellipse(-6, -18.5, 4.5, 3.6, "$gold")
        r.ellipse(-3, -6.8, 11, 2.6, "$gold.shade", stroke="none")
    elif style == "simple":
        r.poly([[-22, -19], [-36, -21], [-38, -9], [-20, -8]], "$gold", holes=[[[-24, -16], [-32, -17], [-33, -12], [-24, -11]]])
        r.poly([[2, -18], [17, -25], [25, -25], [24, -20], [8, -7], [0, -7]], "$gold")
        r.poly([[-22, -20], [10, -20], [14, -14], [6, -5], [-18, -5], [-26, -14]], "$gold")
        r.poly([[-14, -7], [2, -7], [6, 0], [-18, 0]], "$gold")
        r.poly([[-12, -20], [0, -20], [-3, -26], [-9, -26]], "$gold")
        r.poly([[10, -18], [13, -14], [6, -5.6], [-10, -5.6]], "$gold.shade", stroke="none")
    else:
        r.ring(-29, -12, 6.5, 3.8, "$gold")
        r.poly(PB.even([[-26, -15], [-14, -19], [2, -18], [10, -19], [16, -22], [21.5, -22], [20, -18], [12, -10],
                        [0, -5], [-14, -5], [-24, -10]], 3), "$gold", smooth=True)
        r.poly([[-10, -7], [-2, -7], [0, -2], [5, 0], [-17, 0], [-12, -2]], "$gold", smooth=False)
        r.poly([[-13, -18.5], [1, -18], [-3, -22.5], [-6, -26], [-9, -22.5]], "$gold", smooth=False)
        r.poly([[8, -9.5], [0, -6], [-13, -6], [-20, -9.5], [-6, -8]], "$gold.shade", stroke="none", smooth=False)
        r.ellipse(-15, -15, 5, 1.2, "$gold.light", rotate=-8, stroke="none")


# ── waistcoat and belt (on the torso) ─────────────────────────────────────

def dress(c) -> None:
    r, st, v = c.r, c.style, c.view
    x0, x1, _top, waist, _hem = c.torso
    S, w = c.P["Sy"], x1 - x0
    cx = {"side": x1 - w * {"rounded": 0.2, "simple": 0.24, "professional": 0.33}[st], "front": 0.0, "three_quarter": (x0 + x1) / 2 + w * 0.1}[v]
    y1 = waist + {"rounded": 1.0, "simple": 2.5, "professional": 3.0}[st]
    bh = {"rounded": 7.0, "simple": 7.5, "professional": 6.0}[st]
    top = S - {"rounded": 9, "simple": 2.5, "professional": 2}[st]
    e = {"rounded": 3.4, "simple": 3.0, "professional": 2.0}[st]
    ybelt = y1 - bh
    a = {"rounded": 0.2, "simple": 0.15, "professional": 0.12}[st] * w          # half opening at the neck
    if v == "side":
        a *= 0.75
    if c.gender == "man":       # open over the chest
        b = a * 1.25
        r.poly([[cx - a - e, top], [cx + a + (e if v != "side" else 0), top],
                [cx + b + (e if v != "side" else 0), ybelt], [cx - b - e, ybelt]], "$gold", stroke="none", smooth=False)
        r.poly([[cx - a, top], [cx + a, top], [cx + b, ybelt], [cx - b, ybelt]], "$skin", stroke="none", smooth=False)
    else:                       # closed: a V neck (woman lower and rounder) with a gold edge running to the belt
        d = (ybelt - S) * (0.62 if c.gender == "woman" else 0.42)
        k = 1.25 if c.gender == "woman" else 1.0
        r.poly([[cx - a * k - e, top], [cx + a * k + e, top], [cx + e * 0.5, S + d + e], [cx + e * 0.5, ybelt],
                [cx - e * 0.5, ybelt], [cx - e * 0.5, S + d + e]], "$gold", stroke="none", smooth=False)
        r.poly([[cx - a * k, top], [cx + a * k, top], [cx + 0.6, S + d], [cx - 0.6, S + d]], "$skin", stroke="none",
               smooth=False)
    ins = {"rounded": w * 0.05, "simple": 2.6, "professional": 1.8}[st]
    r.poly([[x0 + ins, ybelt], [x1 - ins, ybelt], [x1 - ins, y1], [x0 + ins, y1]], "$gold", stroke="none", smooth=False)
    if v != "side":
        g = bh * 0.36
        r.ellipse(cx if v == "front" else cx + 1, (ybelt + y1) / 2, g * 1.3, g, "$shirt", stroke="none")


# ── hair, beard ───────────────────────────────────────────────────────────

def topknot(c, long=False) -> None:
    """A shaved head with one lock: up through a gold ring on the crown, over and down behind."""
    from outis_anim import soft
    r, st, v = c.r, c.style, c.view
    cx, cy, rx, ry = c.head
    top = cy - ry
    s = {"side": -1, "front": 1, "three_quarter": -1}[v]
    bx = cx + {"side": -0.18, "front": 0.0, "three_quarter": -0.1}[v] * rx
    drop = 1.5 if long else 0.35
    pts = [[bx - s * 0.3 * rx, top + 0.04 * ry], [bx - s * 0.36 * rx, top - 0.42 * ry], [bx + s * 0.02 * rx, top - 0.72 * ry],
           [bx + s * 0.62 * rx, top - 0.62 * ry], [bx + s * 1.12 * rx, top - 0.1 * ry],
           [bx + s * 1.34 * rx, top + (0.35 + drop) * ry], [bx + s * 1.16 * rx, top + (0.72 + drop) * ry],
           [bx + s * 1.0 * rx, top + (0.35 + drop) * ry], [bx + s * 0.74 * rx, top + 0.12 * ry],
           [bx + s * 0.46 * rx, top - 0.1 * ry], [bx + s * 0.32 * rx, top + 0.04 * ry]]
    if v == "front":            # swings clear of the ear
        pts = [[x + (0.12 * rx if i in (4, 5, 6, 7) else 0), y] for i, (x, y) in enumerate(pts)]
    if st == "simple":
        r.poly(PB.chamfer(pts, 1.5), "$hair")
    else:
        r.poly(soft(pts, 0.22 * rx, count=48), "$hair", smooth=True)
    gw, gh = (0.25 if st == "rounded" else 0.3) * rx, 0.13 * ry
    y = top - 0.12 * ry
    if st == "simple":
        r.poly(PB.chamfer([[bx - gw, y - gh], [bx + gw, y - gh], [bx + gw, y + gh * 1.6], [bx - gw, y + gh * 1.6]], 1.2), "$gold")
    else:
        r.rect(bx - gw, y - gh, gw * 2, gh * 2.6, "$gold", r=gh)


def goatee(c) -> None:
    """A short pointed beard on the chin."""
    r, st, v = c.r, c.style, c.view
    cx, cy, rx, ry = c.head
    x = cx + {"side": 0.52, "front": 0.0, "three_quarter": 0.3}[v] * rx
    tip = 0.12 if v == "side" else 0.06 if v == "three_quarter" else 0
    pts = [[x - 0.26 * rx, cy + 0.76 * ry], [x + 0.26 * rx, cy + 0.74 * ry], [x + 0.2 * rx, cy + 1.08 * ry],
           [x + tip * rx, cy + 1.4 * ry], [x - 0.18 * rx, cy + 1.1 * ry]]
    if st == "simple":
        r.poly(PB.chamfer(pts, 1.0), "$hair")
    else:
        from outis_anim import soft
        r.poly(soft(pts, 0.12 * rx, count=26), "$hair", smooth=True)


# ── arms: cuffs, folded ───────────────────────────────────────────────────

def _band(r, style, a, b, w, t0, t1, fill="$gold"):
    """A band round a limb from a to b, between fractions t0 and t1 of it."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1
    nx, ny = -dy / n * w / 2, dx / n * w / 2
    p, q = ([a[0] + dx * t, a[1] + dy * t] for t in (t0, t1))
    pts = [[p[0] + nx, p[1] + ny], [q[0] + nx, q[1] + ny], [q[0] - nx, q[1] - ny], [p[0] - nx, p[1] - ny]]
    if style == "simple":
        r.poly(PB.chamfer(pts, 1.0), fill)
    else:
        from outis_anim import fillet
        r.poly(PB.even(fillet(pts, 1.6 if style == "rounded" else 0.8), 1.5), fill, smooth=True)


def folded(c, s, joints, widths) -> None:
    """One whole arm folded over the chest (upper arm down, forearm across, hand on the other arm)."""
    r, st, v = c.r, c.style, c.view
    far = s == "l" and v != "front"
    sh = ".shade" if far else ""
    a, e = joints
    w0, w1 = widths
    slim = st == "rounded"
    if v == "front":
        k = 1 if s == "r" else -1
        h = [-a[0] * 0.55, e[1] - (6 if s == "r" else 1)]
        e = [a[0] - k * w0 * 0.1, e[1]]
    elif v == "side":
        h = [a[0] + c.P["tw"] * ((0.42 if s == "r" else 0.5) if slim else (0.52 if s == "r" else 0.6)), e[1] - (3 if s == "r" else 9)]
        e = [a[0] - 2, e[1]]
    else:
        k = 1 if s == "r" else -1
        if slim:        # the rounded three-quarter keeps the side view's shoulders: set them out to the torso's edges
            a = [1 + k * 14, a[1]]
            e = [a[0], e[1]]
        h = [a[0] - k * c.P["tw"] * (0.55 if slim else 0.8), e[1] - (3 if s == "r" else 9)]
        e = [a[0] + k, e[1]]
    c.pen.limb(a, e, w0, (w0 + w1) / 2, "$skin" + sh)
    c.pen.limb(e, h, (w0 + w1) / 2, w1, "$skin" + sh)
    _band(r, st, e, h, w1 + 2, 0.6, 0.86, "$gold" + sh)
    dx = 1 if h[0] > e[0] else -1
    hx, hy = h[0] + dx * w1 * 0.3, h[1]
    if st == "simple":
        q = w1 * 0.52
        r.poly(PB.chamfer([[hx - q, hy - q], [hx + q, hy - q], [hx + q, hy + q], [hx - q, hy + q]], 1.6), "$skin" + sh)
    else:
        r.ellipse(hx, hy, w1 * 0.62, w1 * 0.54, "$skin" + sh)


# ── build ─────────────────────────────────────────────────────────────────

def _drop_swaps(part, names):
    for n in names:
        for key in [k for k in part.get("swaps") or {} if k == n or k.startswith(n + "@")]:
            part["swaps"].pop(key)


def _clear(part):
    part["shapes"] = []
    part["swaps"] = {v: {"shapes": []} for v in PB.VIEWS if v in (part.get("swaps") or {})}


def build(style: str):
    ctxs = {}
    outfit = PB.Outfit(top="shirt", sleeves="none", bottom="trousers", collar=False, colours=dict(COLOURS[style]),
                       details=dress, headwear=lambda c: ctxs.__setitem__(c.view, c))
    r = PB.build(style, META, preset="adult", outfit=outfit)
    # headwear only lent its drawing contexts: no hat on this role
    r.data["parts"] = [p for p in r.data["parts"] if p["id"] != "headwear"]
    views = r.data["views"]
    for pose in views.values():
        pose.pop("headwear", None)
    r.data["variants"]["headwear"].pop("none", None)
    parts = {p["id"]: p for p in r.data["parts"]}
    for slot in ("trousers", "shoe", "collar"):
        r.data["colours"].pop(slot, None)

    # smoke instead of legs
    for pid in LEGS + ["hips"]:
        _clear(parts[pid])
    for v in PB.ALL_VIEWS:
        r.on("hips", PB.dname("", v))
        smoke(r, style, v, "rest", "hips")
        r.on("hips", PB.dname("lamp", v))
        smoke(r, style, v, "lamp", "hips")
    for i, pid in enumerate(TAILS[1:]):
        lo = CUTS[pid][0]
        r.part(pid, list(smoke_line(style, "side", "rest")[lo][:2]), parent=TAILS[i], std=pid, z=-1 - i)
        for v in PB.ALL_VIEWS:
            for kind, name in (("rest", ""), ("lamp", "lamp")):
                PB.into(r, name, v)
                if kind == "rest":
                    smoke(r, style, v, kind, pid)
        r.draw()
        for v in PB.VIEWS:
            x, y, _w = smoke_line(style, v, "rest")[lo]
            views[v][pid] = {"swap": v, "joint_x": round(x, 2), "joint_y": round(y, 2)}
    for v in PB.VIEWS:
        views[v].setdefault("hips", {})["swap"] = v
    r.part("lamp", [0, 0], parent="hips", z=1.5)
    r.draw("lit")
    lamp(r, style)
    r.draw()

    # head: topknot, goatee, earring
    hair, jaw = parts["hair"], parts["jaw"]
    hair["shapes"] = []
    for v in PB.VIEWS:
        hair["swaps"][v] = {"shapes": []}
    for v in PB.ALL_VIEWS:
        c = ctxs[v]
        r.on("hair", PB.dname("", v))
        topknot(c)
        r.on("hair", PB.dname("long_lock", v))
        topknot(c, long=True)
        r.on("jaw", PB.dname("goatee", v))
        goatee(c)
        cx, cy, rx, ry = c.head
        r.on("head", PB.dname("", v))
        xs = {"side": (-0.36,) if style == "rounded" else (-0.08,), "front": (-1.0, 1.0),
              "three_quarter": (-0.84,) if style == "rounded" else (-0.62,)}[v]
        if v != "front" and (style == "simple" or (v == "three_quarter" and style != "rounded")):
            r.ellipse(cx + xs[0] * rx, cy + 0.06 * ry, 0.13 * rx, 0.18 * ry, "$skin.shade", stroke="none")
        for x in xs:
            r.circle(cx + x * rx, cy + 0.24 * ry, max(0.09 * rx, {"simple": 2.4}.get(style, 1.5)), "$gold", stroke="none")
    genders = r.data["variants"]["gender"]
    genders["man"]["swaps"].pop("hair", None)
    genders["man"]["swaps"]["jaw"] = "goatee"
    genders["woman"]["swaps"]["hair"] = "long_lock"
    for g in ("man", "woman"):
        genders[g]["swaps"].pop("hips", None)

    # arms: cuffs, and the folded pair (each drawn whole on its upper arm)
    P = ctxs["side"].P
    w0, w1 = P["arm"]
    for s in ("l", "r"):
        up, low, hand = (parts[f"{seg}_{s}"] for seg in ("arm_upper", "arm_lower", "hand"))

        def at(p, v):
            pose = views.get(v, {}).get(p["id"], {})
            return [pose.get("joint_x", p["joint"][0]), pose.get("joint_y", p["joint"][1])]
        for v in PB.ALL_VIEWS:
            sh = ".shade" if s == "l" and v != "front" else ""
            if v == "side" or v in (low.get("swaps") or {}):
                r.on(low["id"], PB.dname("", v))
                _band(r, style, at(low, v), at(hand, v), w1 + (2 if style != "professional" else 1.6), 0.52, 0.86, "$gold" + sh)
            r.on(up["id"], PB.dname("folded", v))
            folded(ctxs[v], s, (at(up, v), at(low, v)), (w0, w1))
            for p in (low, hand):
                r.on(p["id"], PB.dname("folded", v))
    r.draw()

    r.data["merge_outline"] = sorted(set(r.data.get("merge_outline") or []) | set(TAILS))
    arms = [f"{seg}_{s}" for seg in ("arm_upper", "arm_lower", "hand") for s in ("l", "r")]

    def state(name, arm="plain", tail="plain", lit="plain"):
        r.state(name, {**{a: {"swap": arm} for a in arms}, **{t: {"swap": tail} for t in TAILS}, "lamp": {"swap": lit}})
    state("plain")
    state("arms_folded", arm="folded")
    state("from_lamp", tail="lamp", lit="lit")
    r.data["asset"]["ground"] = [0, 0]
    r.data["description"] = r.data["description"].replace(
        "variants gender", "blue skin, purple waistcoat, gold belt, cuffs and earring, a topknot in a gold ring, a tail "
        "of smoke instead of legs (hovers over the ground); states plain, arms_folded, from_lamp (rising out of a gold "
        "oil lamp); hands free; variants gender")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                               "night", "I2", "genie"))


if __name__ == "__main__":
    sys.exit(main())
