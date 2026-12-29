#!/usr/bin/env python3
"""superhero in every style (rounded, simple, professional), on the shared person body.

Body, head, face, hair, proportions and the gender / hair_style / skin_tone / beard variants come from
``_person_base.py``; this role adds a blue suit with a golden star and belt, golden long gloves and boots, a red eye
mask (headwear part: variant headwear none = bare face) and a red cape (part "cape" on the back, its collar round the
neck = part "cape_collar").

States: standing (rest) | windy (the cape streams out) | flying (side: stretched out in the air, one fist ahead;
front and three-quarter: upright, one fist raised, cape spread).

    python scripts/dev/assets/items/superhero.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/superhero.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/superhero.py --style simple --save   # save when the self-check is clear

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
from outis_anim import clip, fillet, spline  # noqa: E402

META = dict(id="superhero", name="superhero", emoji="1F9B8", group="people_body", subgroup="person-fantasy",
            kind="character", template="biped", size_cm=182, plan="upright", drawn="side", main="shirt", tier=3,
            tags=["superhero", "hero", "heroine", "cape", "mask", "comic", "rescue", "brave", "strong", "power",
                  "flying", "fantasy", "people", "character"],
            aliases=["hero", "super hero", "caped hero"])

COLOURS = {
    "rounded": {"shirt": "#3d8bff", "shoe": "#ffd23f", "cape": "#e8443a", "hair": "#6b3a1e", "line": "#143468"},
    "simple": {"shirt": "#3d8bff", "shoe": "#ffd23f", "cape": "#e8443a", "hair": "#7a4a26", "line": "#23508f"},
    "professional": {"shirt": "#3a7cc4", "shoe": "#e2b843", "cape": "#c94a3f", "hair": "#6d4428",
                     "line": "#1f3f66"},
}


def star(cx, cy, ro, sx=1.0, ri=0.46):
    return [[cx + sx * (ro if i % 2 == 0 else ro * ri) * math.cos(math.radians(-90 + 36 * i)),
             cy + (ro if i % 2 == 0 else ro * ri) * math.sin(math.radians(-90 + 36 * i))] for i in range(10)]


# ── suit: star and belt ───────────────────────────────────────────────────

def suit(c) -> None:
    r, st, v = c.r, c.style, c.view
    x0, x1, _top, waist, _hem = c.torso
    S, w = c.P["Sy"], x1 - x0
    rnd = st == "rounded"
    ins = {"rounded": w * 0.12, "simple": 2.6, "professional": 1.8}[st]
    if c.gender != "person" and not rnd:
        ins += w * (0.05 if c.gender == "woman" else 0.03)
    bh = {"rounded": 6.4, "simple": 6.6, "professional": 5.0}[st]
    y1 = waist - {"rounded": 3.5, "simple": 2.0, "professional": 2.0}[st]
    y0 = y1 - bh
    r.poly([[x0 + ins, y0], [x1 - ins, y0], [x1 - ins, y1], [x0 + ins, y1]], "$shoe", stroke="none", smooth=False)
    mid = (x0 + x1) / 2 + (w * 0.06 if v == "three_quarter" else 0)
    bx = x1 - ins - bh * 0.7 if v == "side" else mid
    bw = bh * (0.55 if v == "side" else 0.95)
    r.poly(PB.chamfer([[bx - bw, y0 - 1], [bx + bw, y0 - 1], [bx + bw, y1 + 1], [bx - bw, y1 + 1]], 1.4), "$cape",
           stroke="none", smooth=False)
    if rnd and v != "front":   # small, under the near arm: it shows whole when the arm lifts, never as slivers
        r.poly(star(3.5, S + 9, 7.6, 0.8), "$shoe", stroke="none", smooth=False)
        return
    R = {"rounded": 11.0, "simple": 12.0, "professional": 10.0}[st]
    cy = (S + y0) / 2 + {"rounded": 1.0, "simple": 1.0, "professional": -5.0}[st]
    if v == "side":
        inn = 3.0
        if st == "simple":   # above the glove, so gold never meets gold
            cy, R = S + 10, 10.5
        pts = clip(star(x1 - inn - R * 0.38, cy, R, 0.62), [[x0, cy - 40], [x1 - inn, cy - 40], [x1 - inn, cy + 40],
                                                           [x0, cy + 40]])
        r.poly(pts, "$shoe", stroke="none", smooth=False)
    else:
        r.poly(star(mid, cy, R, 0.88 if v == "three_quarter" else 1.0), "$shoe", stroke="none", smooth=False)


# ── eye mask ──────────────────────────────────────────────────────────────

def mask(c) -> None:
    """A red band over the eyes with an opening round each eye (the skin shows, so eyes, blinks and brows read)."""
    cx, cy, rx, ry = c.head
    v, st = c.view, c.style

    def at(pts):
        return [[cx + x * rx, cy + y * ry] for x, y in pts]
    ey = {"rounded": -0.074, "simple": 0.02, "professional": 0.02}[st]
    if st == "rounded":
        eyes = {"side": [(0.52, .23, .29)], "front": [(-0.357, .22, .29), (0.357, .22, .29)],
                "three_quarter": [(0.11, .22, .29), (0.72, .18, .27)]}[v]
    else:
        hw, hh = (0.25, 0.27) if st == "simple" else (0.27, 0.27)
        eyes = {"side": [(0.45, hw, hh)], "front": [(-0.38, hw, hh), (0.38, hw, hh)],
                "three_quarter": [(0.05, hw * 0.95, hh), (0.62, hw * 0.75, hh)]}[v]
    if v == "side":
        pts = [[-0.62, -0.2], [0.1, -0.44], [0.7, -0.44], [0.93, -0.3], [0.99, 0.06], [0.88, 0.34], [0.62, 0.42],
               [0.3, 0.4], [-0.1, 0.22], [-0.62, 0.06]]
    elif v == "front":
        pts = [[-0.94, -0.3], [-0.5, -0.45], [0, -0.34], [0.5, -0.45], [0.94, -0.3], [0.9, 0.22], [0.58, 0.42],
               [0.24, 0.38], [0, 0.16], [-0.24, 0.38], [-0.58, 0.42], [-0.9, 0.22]]
    else:
        pts = [[-0.6, -0.24], [-0.15, -0.44], [0.4, -0.34], [0.72, -0.44], [0.94, -0.3], [0.95, 0.2], [0.76, 0.42],
               [0.52, 0.38], [0.37, 0.18], [0.24, 0.38], [-0.12, 0.4], [-0.56, 0.12]]
    pts = [[x, y + ey] for x, y in pts]
    n = 8 if st == "simple" else 20
    holes = [at([[ex + a * math.cos(2 * math.pi * (i + .5) / n), ey + b * math.sin(2 * math.pi * (i + .5) / n)]
                 for i in range(n)]) for ex, a, b in eyes]
    hull = at(pts)
    if st != "simple":
        hull = fillet(hull, {"rounded": 3.0, "professional": 1.4}[st])
    c.r.poly(hull, "$cape", smooth=False, stroke="none", holes=holes)


# ── cape ──────────────────────────────────────────────────────────────────

def _cape_points(P, v, kind, st):
    """Control points of the cape in each style's own cut: (outline, fold creases)."""
    S, Hy, Ky, Ay = P["Sy"], P["Hy"], P["Ky"], P["Ay"]
    tw, fw = P["tw"], P["fw"]
    top = S - {"rounded": 8, "simple": 3, "professional": 1}[st]
    hem = Ky + (Ay - Ky) * {"rounded": 0.35, "simple": 0.55, "professional": 0.5}[st]
    h = hem - top
    if v == "side" or (v == "three_quarter" and kind == "wind"):
        k = 1.0 if v == "side" else 1.1
        nx = 2 if v == "side" else fw * 0.2
        b = tw * 0.5 * k
        if kind == "wind":   # streams back and up from the shoulders
            L = h * {"rounded": 0.86, "simple": 0.9, "professional": 0.88}[st]
            out = [[nx, top], [-b * 0.9, top - 1], [-b - L * 0.35, top + h * 0.08], [-b - L * 0.66, top + h * 0.05],
                   [-b - L * 0.95, top + h * 0.17], [-b - L * 0.82, top + h * 0.4], [-b - L * 0.86, top + h * 0.62],
                   [-b - L * 0.55, top + h * 0.6], [-b - L * 0.25, top + h * 0.62], [-b * 0.3, top + h * 0.5],
                   [nx, top + h * 0.3]]
            folds = [([-b - L * 0.12, top + h * 0.24], [-b - L * 0.76, top + h * 0.27]),
                     ([-b - L * 0.08, top + h * 0.42], [-b - L * 0.6, top + h * 0.5])]
        else:
            f = {"rounded": 21, "simple": 20, "professional": 17}[st]
            out = [[nx, top], [-b * 0.8, top], [-b - 4, top + h * 0.22], [-b - f * 0.5, top + h * 0.6],
                   [-b - f, hem - 2], [-b - f * 0.45, hem + 2], [-b * 0.7, hem - 2], [-b * 0.1, hem + 1],
                   [nx + 1, hem - 3], [nx, top + h * 0.5]]
            folds = [([-b - 1, top + h * 0.34], [-b - f * 0.5, hem - 5]),
                     ([-b * 0.72, top + h * 0.5], [-b * 0.75, hem - 7])]
        return out, folds
    o = 0 if v == "front" else 1.5
    w0 = fw * {"rounded": 0.46, "simple": 0.42, "professional": 0.4}[st]
    w1 = fw * {"rounded": 1.12, "simple": 0.78, "professional": 0.7}[st]
    if kind == "wind":
        w1 *= 1.3 if st == "rounded" else 1.45
        hem -= h * 0.12
        out = [[-w0, top], [w0, top], [w0 + (w1 - w0) * 0.6, top + h * 0.38], [w1 * 1.02, hem - h * 0.16],
               [w1 * 0.72, hem - 4], [w1 * 0.36, hem - h * 0.03], [0, hem + 2], [-w1 * 0.36, hem - h * 0.03],
               [-w1 * 0.72, hem - 4], [-w1 * 1.02, hem - h * 0.16], [-w0 - (w1 - w0) * 0.6, top + h * 0.38]]
    else:
        out = [[-w0, top], [w0, top], [w0 + (w1 - w0) * 0.45, top + h * 0.4], [w1, hem - 4], [w1 * 0.66, hem + 2],
               [w1 * 0.33, hem - 2], [0, hem + 2], [-w1 * 0.33, hem - 2], [-w1 * 0.66, hem + 2], [-w1, hem - 4],
               [-w0 - (w1 - w0) * 0.45, top + h * 0.4]]
    folds = [([s * (w0 + (w1 - w0) * 0.3), top + h * 0.5], [s * w1 * 0.76, hem - (h * 0.14 if kind == "wind" else 7)])
             for s in (-1, 1)]
    if v == "three_quarter":  # turned: the far edge comes closer
        k3 = 0.86
        out = [[o + (x * k3 if x > 0 else x), y] for x, y in out]
        folds = [([o + a[0] * (k3 if a[0] > 0 else 1), a[1]], [o + b_[0] * (k3 if b_[0] > 0 else 1), b_[1]])
                 for a, b_ in folds]
    return out, folds


def cape(r, P, v, kind, st) -> None:
    out, folds = _cape_points(P, v, kind, st)
    if st == "simple":
        r.poly(PB.chamfer(out, 2.2), "$cape")
    elif st == "rounded":
        r.poly(PB.even(fillet(out, 7), 3), "$cape", smooth=True)
    else:
        r.poly(spline(out, per=6), "$cape", smooth=False)
    if st == "rounded":
        return
    for a, b in folds:   # a fold widening to the hem: one straight cut (simple), a soft crease (professional)
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy)
        nx, ny = -dy / ln, dx / ln
        w = 4.4 if st == "simple" else 2.6
        if st == "simple":
            pts = [a, [b[0] + nx * w, b[1] + ny * w], [b[0] - nx * w, b[1] - ny * w]]
        else:
            m = [(a[0] + b[0]) / 2 + nx * 1.5, (a[1] + b[1]) / 2 + ny * 1.5]
            pts = [a, [m[0] + nx * w * 0.6, m[1] + ny * w * 0.6], [b[0] + nx * w, b[1] + ny * w],
                   [b[0] - nx * w * 0.6, b[1] - ny * w * 0.6], [m[0] - nx * w * 0.5, m[1] - ny * w * 0.5]]
        r.poly(pts, "$cape.shade", stroke="none", smooth=st != "simple")


def collar(c) -> None:
    """The cape's edge round the neck and over the shoulders."""
    P, st, v = c.P, c.style, c.view
    S = P["Sy"]
    cx = c.head[0]
    if v == "side":
        h = P["tw"] / 2
        if st == "rounded":
            pts = [[-h * 0.95, S - 7], [-h * 0.5, S - 15], [h * 0.55, S - 14], [h * 0.86, S - 7], [h * 0.5, S - 1],
                   [-h * 0.4, S + 3], [-h * 0.98, S + 5]]
        else:
            u = S - (3.5 if st == "simple" else 5.5)
            low = 4.5 if st == "simple" else 7.0   # ends where the near arm starts
            pts = [[-h * 0.9, S + 1], [-h * 0.42, u - 1.5], [h * 0.42, u - 1.5], [h * 0.72, u + 3], [h * 0.42, u + low],
                   [-h * 0.3, u + low], [-h * 0.92, u + low + 5]]
    else:
        w = P["fw"] / 2 * (1.0 if v == "front" else 0.94)
        nw = c.head[2] * (0.62 if st == "rounded" else 0.6)
        u, d = {"rounded": (S - 14, 13), "simple": (S - 5, 10), "professional": (S - 6.5, 10)}[st]
        kw = {"rounded": 0.86, "simple": 0.66, "professional": 0.74}[st]
        pts = [[cx - w * kw, u + d * 0.55], [cx - nw, u], [cx + nw, u], [cx + w * kw, u + d * 0.55],
               [cx + w * kw * 0.92, u + d * 1.1], [cx + nw * 0.6, u + d * 1.1], [cx, u + d * 1.35],
               [cx - nw * 0.6, u + d * 1.1], [cx - w * kw * 0.92, u + d * 1.1]]
    c.pen.shape(pts, "$cape", tight=True)


# ── build ─────────────────────────────────────────────────────────────────

def _recolour(p, old, new):
    for d in [p] + list((p.get("swaps") or {}).values()):
        for sh in d.get("shapes") or []:
            for key in ("fill", "stroke"):
                if isinstance(sh.get(key), str) and sh[key].startswith(old):
                    sh[key] = sh[key].replace(old, new)


# the raised arm of the facing views: its lean from straight up (degrees, outward)
LIFT = {"rounded": {"front": 34, "three_quarter": 80}, "simple": {"front": 14, "three_quarter": 20},
        "professional": {"front": 10, "three_quarter": 16}}


# flying, side view: the near arm's turn, ahead and clear of the face (a bigger head needs a lower fist)
FIST = {"rounded": -116, "simple": -127, "professional": -156}


def raised_arm(c, x) -> None:
    """The near arm punched up, one drawing from the shoulder (a facing view never turns the hanging arm's own)."""
    P, st, v = c.P, c.style, c.view
    a = math.radians(LIFT[st]["three_quarter" if v == "side" else v])
    sx = -1 if v == "front" else 1
    y = P["Sy"] + (0 if st == "rounded" else 6)
    w0, w1 = P["arm"]
    wm = (w0 + w1) / 2
    ln = (P["Wy"] - P["Sy"]) * (1.0 if st == "rounded" else 0.94)

    def at(d, n=0.0):
        return [x + sx * (math.sin(a) * d + math.cos(a) * n), y - math.cos(a) * d + math.sin(a) * n]
    c.pen.limb(at(0), at(ln * 0.52), w0, wm, "$shirt")
    c.pen.limb(at(ln * 0.52), at(ln), wm, w1, "$shoe")
    if st == "rounded":
        c.r.circle(*at(ln + 4), 7, "$shoe")
        return
    h, d = w1 * 0.62, P["hl"] * 0.95
    fist = [at(ln - 2, -h), at(ln - 2, h), at(ln + d, h), at(ln + d, -h)]
    if st == "simple":
        c.r.poly(PB.chamfer(fist, 2.2), "$shoe")
    else:
        c.r.poly(PB.even(fillet(fist, 3), 1.6), "$shoe", smooth=True)


def build(style: str):
    ctxs = {}

    def mask_and_keep(c):
        ctxs[c.view] = c
        mask(c)

    outfit = PB.Outfit(top="shirt", sleeves="short", bottom="trousers", shoes="boots", collar=False,
                       colours=dict(COLOURS[style]), details=suit, headwear=mask_and_keep)
    r = PB.build(style, META, preset="adult", outfit=outfit)
    parts = {p["id"]: p for p in r.data["parts"]}
    for pid in ("arm_lower_l", "arm_lower_r", "hand_l", "hand_r"):      # long gloves
        _recolour(parts[pid], "$skin", "$shoe")
    for p in r.data["parts"]:
        _recolour(p, "$trousers", "$shirt")
    for slot in ("trousers", "collar"):
        r.data["colours"].pop(slot, None)
    P = PB.scaled(style, "adult")
    S = P["Sy"]
    r.part("cape", [0 if style == "rounded" else -2, S], parent="spine", z=-30)
    for v in PB.ALL_VIEWS:
        for kind in ("", "wind"):
            PB.into(r, kind, v)
            cape(r, P, v, kind, style)
    r.draw()
    r.part("cape_collar", [0, S], parent="spine", z=5)
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        collar(ctxs[v])
    r.draw()
    for v in PB.VIEWS:
        r.data["views"][v]["cape"] = {"swap": v}
        r.data["views"][v]["cape_collar"] = {"swap": v}

    for v in PB.ALL_VIEWS:
        r.on("arm_upper_r", PB.dname("raised", v))
        at = {} if v == "side" else r.data["views"][v].get("arm_upper_r", {})
        raised_arm(ctxs[v], at.get("joint_x", parts["arm_upper_r"]["joint"][0]))
        for pid in ("arm_lower_r", "hand_r"):
            r.on(pid, PB.dname("raised", v))
    r.draw()
    turned = ("hips", "head", "cape", "arm_upper_r", "arm_lower_r", "arm_upper_l", "arm_lower_l", "leg_upper_r",
              "leg_lower_r", "leg_upper_l", "leg_lower_l", "foot_r", "foot_l")
    arm = ("arm_upper_r", "arm_lower_r", "hand_r")
    fly = {"hips": 68, "head": -46, "cape": -36, "arm_upper_r": FIST[style], "arm_lower_r": -4, "arm_upper_l": 24,
           "arm_lower_l": -14, "leg_upper_r": 8, "leg_lower_r": 6, "leg_upper_l": -10, "leg_lower_l": 26,
           "foot_r": 40, "foot_l": 40}
    for name, wind, turns, up in (("standing", "plain", {}, False), ("windy", "wind", {}, False),
                                  ("flying", "wind", fly, True)):
        pose = {p: {"rotate": turns.get(p, 0)} for p in turned}
        pose["cape"]["swap"] = wind
        r.state(name, pose)
        for v in PB.VIEWS:
            r.state(f"{name}@{v}", {"cape": {"swap": wind}, **{p: {"swap": "raised" if up else "plain"} for p in arm}})
    r.data["description"] = r.data["description"].replace(
        "variants gender", "blue suit with a golden star, belt, gloves and boots, red eye mask and cape; states "
        "standing / windy (the cape streams out) / flying (side view: stretched out in the air, one fist ahead; "
        "front and three-quarter: upright, one fist raised, cape spread); variants gender").replace(
        "headwear in every view", "headwear (none = no mask) in every view")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                               "night", "I2", "superhero"))


if __name__ == "__main__":
    sys.exit(main())
