#!/usr/bin/env python3
""""mechanic" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headscarf variants come from
``_person_base.py``; this role adds the work gear: one-piece blue coveralls (shirt + trousers one colour) with a
front zip, a chest pocket with a light name patch and a waist belt, a red billed cap (variant headwear none = bare
head) and a silver open-end spanner held in the near hand (prop part, the fist wraps it).

    python scripts/dev/assets/items/mechanic.py                         # check sheets for every style
    python scripts/dev/assets/items/mechanic.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/mechanic.py --style simple --save   # save when the self-check is clear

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
from outis_anim import chord_split  # noqa: E402

META = dict(id="mechanic", name="mechanic", emoji="1F9D1 200D 1F527", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["mechanic", "repair", "garage", "coveralls", "spanner", "wrench", "people", "job", "role"],
            aliases=["car mechanic", "technician", "repairer"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#3d8bff", "trousers": "#3d8bff", "cap": "#e8443a", "scarf": "#e8443a",
                "metal": "#b8c4d2", "line": "#143468"},
    "simple": {"shirt": "#3d8bff", "trousers": "#3d8bff", "cap": "#e8443a", "scarf": "#e8443a",
               "metal": "#b8c4d2", "line": "#24508f"},
    "professional": {"shirt": "#3a7cc4", "trousers": "#3a7cc4", "cap": "#c94a3f", "scarf": "#c94a3f",
                     "metal": "#c4cad1", "line": "#1f3c5e"},
}
SPANNER = {"rounded": (0.95, 4.2), "simple": (0.72, 4.0), "professional": (0.5, 2.6)}


def _arc(cx, cy, rx, ry, a0, a1, n):
    return [[cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1)))] for i in range(n)]


# ── cap: a billed cap (crown dome + bill forward), red ────────────────────

def cap(c: PB.Ctx) -> None:
    cx, cy, rx, ry = c.head
    s, v, r, pen = c.style, c.view, c.r, c.pen
    b0 = cy - ry * {"rounded": 0.42, "simple": 0.4, "professional": 0.4}[s]
    dh = ry * {"rounded": 0.7, "simple": 0.72, "professional": 0.7}[s]
    n = {"simple": 7, "rounded": 13, "professional": 15}[s]
    th = {"rounded": 5.0, "simple": 4.6, "professional": 2.6}[s] * max(c.k, 0.8)
    o = 0.0 if v != "three_quarter" else rx * 0.08
    hc = cx + o
    dr = rx * 1.06
    dome = _arc(hc, b0, dr, dh, 180, 360, n)
    crown = [[hc - dr, b0 + th * 0.35]] + dome + [[hc + dr, b0 + th * 0.35]]
    pen.shape(crown, "$cap")
    if v == "side":
        bill = [[hc + dr * 0.55, b0 - th * 0.4], [hc + rx * 1.62, b0 - th * 0.05], [hc + rx * 1.66, b0 + th * 0.6],
                [hc + dr * 0.55, b0 + th * 0.7]]
    elif v == "front":
        bill = [[hc + dr * 1.0, b0 - th * 0.2]] + _arc(hc, b0, dr * 1.0, ry * 0.3, 0, 180, n)[1:-1] + \
            [[hc - dr * 1.0, b0 - th * 0.2]]
    else:
        bill = [[hc + rx * 1.32, b0 - th * 0.3]] + _arc(hc + rx * 0.35, b0, dr * 1.0, ry * 0.26, 0, 180, n)[1:-1] + \
            [[hc - rx * 0.62, b0 - th * 0.2]]
    pen.shape(bill, "$cap", tight=True)
    if v != "side":
        under = [[p[0], p[1]] for p in bill]
        pen.shape(under, "$cap.shade", tight=True, stroke="none")
    if s == "simple":
        lit, dark = chord_split(crown, (hc + dr * 0.05, b0 + th), (hc + dr * 1.1, b0 - dh * 0.75), least=4)
        if dark:
            r.poly(dark, "$cap.shade", stroke="none")
    elif s == "professional":
        r.ellipse(hc - dr * 0.42, b0 - dh * 0.66, dr * 0.24, dh * 0.1, "$cap.light", rotate=-28, stroke="none")


# ── coveralls: front zip, chest pocket + name patch, waist belt (stroke none, inside the torso) ───

def coveralls(c: PB.Ctx) -> None:
    x0, x1, top, waist, hem = c.torso
    w = x1 - x0
    s, v, r = c.style, c.view, c.r
    k = max(0.8, c.k)
    pro = s == "professional"
    bh = {"rounded": 5.0, "simple": 5.0, "professional": 3.0}[s] * k
    by1 = (waist - 6 * k) if s == "rounded" else min(hem, waist + 3) - 1.5
    ins = w * 0.14 if s == "rounded" else {"simple": 2.4, "professional": 1.4}[s]
    r.poly([[x0 + ins, by1 - bh], [x1 - ins, by1 - bh], [x1 - ins, by1], [x0 + ins, by1]], "$shirt.shade",
           stroke="none", smooth=False)
    if v != "side" and pro:
        zx = {"front": (x0 + x1) / 2, "three_quarter": x0 + w * 0.58}[v]
        zw = {"rounded": 1.4, "simple": 1.3, "professional": 0.8}[s] * k
        r.poly([[zx - zw, top + 5], [zx + zw, top + 5], [zx + zw, by1 - bh], [zx - zw, by1 - bh]], "$shirt.shade",
               stroke="none", smooth=False)
    if pro and v == "side":
        return
    px = {"side": x1 - w * (0.36 if s == "rounded" else 0.3), "front": x0 + w * 0.7,
          "three_quarter": x0 + w * 0.8}[v]
    py = top + (waist - top) * (0.34 if s != "rounded" else 0.38)
    pw = {"rounded": 6.0, "simple": 6.0, "professional": 4.0}[s] * k * (0.7 if v == "side" else 1.0)
    ph = {"rounded": 5.5, "simple": 5.5, "professional": 4.2}[s] * k
    pocket = [[px - pw, py], [px + pw, py], [px + pw, py + ph], [px - pw, py + ph]]
    if s == "simple":
        r.poly(PB.chamfer(pocket, 1.2), "$shirt.shade", stroke="none")
    else:
        r.poly(PB.chamfer(pocket, 1.4 if pro else 2.0), "$shirt.shade", stroke="none", smooth=not pro)
    nh = {"rounded": 4.4, "simple": 4.4, "professional": 2.4}[s] * k
    patch = [[px - pw * 0.85, py - nh - 1.2], [px + pw * 0.85, py - nh - 1.2], [px + pw * 0.85, py - 1.2],
             [px - pw * 0.85, py - 1.2]]
    if s == "rounded":
        r.capsule([px - pw * 0.6, py - nh / 2 - 1.2], [px + pw * 0.6, py - nh / 2 - 1.2], nh / 2, nh / 2, "$metal",
                  stroke="none")
    else:
        r.poly(PB.chamfer(patch, 0.8), "$metal", stroke="none", smooth=False)


# ── spanner: an open-end spanner hanging from the fist, jaw down; ring end over the fist ───

def _jaw_head(cx, cy, R, ax, ay, notch, depth, n):
    """An open jaw: a disc of radius R round (cx, cy) with a slot of half-width notch cut along the axis (ax, ay)."""
    base = math.degrees(math.atan2(ay, ax))
    half = math.degrees(math.asin(min(0.95, notch / R)))
    ring = _arc(cx, cy, R, R, base + half, base + 360 - half, n)
    nx, ny = -ay, ax
    bx, by = cx + ax * (R - depth), cy + ay * (R - depth)
    return ring + [[bx - nx * notch, by - ny * notch], [bx + nx * notch, by + ny * notch]]


def spanner(c: PB.Ctx) -> None:
    r, s, v = c.r, c.style, c.view
    hx, hy, hr = c.hand
    P = c.P
    leg = P["Ay"] - P["Hy"]
    L, hw = SPANNER[s][0] * leg, SPANNER[s][1] * max(c.k, 0.8)
    tilt = math.radians({"side": 14, "three_quarter": 10, "front": 0}[v])
    if v == "front" and hx < 0:
        tilt = -tilt
    ax, ay = math.sin(tilt), math.cos(tilt)
    t0, t1 = -L * 0.22, L * 0.78
    p0 = (hx + ax * t0, hy + ay * t0)
    p1 = (hx + ax * t1, hy + ay * t1)
    nx, ny = -ay, ax
    R = hw * {"rounded": 2.3, "simple": 2.3, "professional": 2.5}[s]
    notch = R * {"rounded": 0.5, "simple": 0.46, "professional": 0.42}[s]
    rr = hw * 1.35
    shaft = [[p0[0] + nx * hw, p0[1] + ny * hw], [p1[0] + nx * hw * 0.9, p1[1] + ny * hw * 0.9],
             [p1[0] - nx * hw * 0.9, p1[1] - ny * hw * 0.9], [p0[0] - nx * hw, p0[1] - ny * hw]]
    jc = (p1[0] + ax * R * 0.55, p1[1] + ay * R * 0.55)
    jaw = _jaw_head(jc[0], jc[1], R, ax, ay, notch, R * 1.05, {"simple": 10, "rounded": 22, "professional": 24}[s])
    if s == "rounded":
        r.capsule(list(p0), list(p1), hw, hw * 0.9, "$metal")
        r.poly(PB.even(PB.chamfer(jaw, 1.6), 2.0), "$metal", smooth=True)
        r.circle(p0[0], p0[1], rr, "$metal")
        r.circle(p0[0], p0[1], rr * 0.42, "$metal.shade", stroke="none")
        return
    if s == "simple":
        r.poly(PB.chamfer(shaft, 1.0), "$metal")
        r.poly(jaw, "$metal")
        r.poly(_arc(p0[0], p0[1], rr, rr, 0, 360, 8)[:-1], "$metal")
        r.poly(_arc(p0[0], p0[1], rr * 0.45, rr * 0.45, 0, 360, 7)[:-1], "$metal.shade", stroke="none")
        sh = [[p0[0] + nx * hw * 0.05 + ax * rr, p0[1] + ny * hw * 0.05 + ay * rr],
              [p1[0] + nx * hw * 0.05, p1[1] + ny * hw * 0.05],
              [p1[0] - nx * hw * 0.8, p1[1] - ny * hw * 0.8],
              [p0[0] - nx * hw * 0.85 + ax * rr, p0[1] - ny * hw * 0.85 + ay * rr]]
        if nx > 0:
            sh = [[p0[0] + nx * hw * 0.85 + ax * rr, p0[1] + ny * hw * 0.85 + ay * rr],
                  [p1[0] + nx * hw * 0.8, p1[1] + ny * hw * 0.8],
                  [p1[0] - nx * hw * 0.05, p1[1] - ny * hw * 0.05],
                  [p0[0] - nx * hw * 0.05 + ax * rr, p0[1] - ny * hw * 0.05 + ay * rr]]
        r.poly(sh, "$metal.shade", stroke="none")
        return
    r.poly(shaft, "$metal", smooth=False)
    r.poly(jaw, "$metal", smooth=True)
    r.circle(p0[0], p0[1], rr, "$metal")
    r.circle(p0[0], p0[1], rr * 0.45, "$metal.shade", stroke="none")
    side = 1 if nx > 0 else -1
    r.poly([[p0[0] + side * nx * hw * 0.2 + ax * rr, p0[1] + side * ny * hw * 0.2 + ay * rr],
            [p1[0] + side * nx * hw * 0.2, p1[1] + side * ny * hw * 0.2],
            [p1[0] + side * nx * hw * 0.75, p1[1] + side * ny * hw * 0.75],
            [p0[0] + side * nx * hw * 0.75 + ax * rr, p0[1] + side * ny * hw * 0.75 + ay * rr]],
           "$metal.shade", stroke="none", smooth=False)
    r.poly([[p0[0] - side * nx * hw * 0.55 + ax * rr * 1.4, p0[1] - side * ny * hw * 0.55 + ay * rr * 1.4],
            [p0[0] - side * nx * hw * 0.2 + ax * L * 0.45, p0[1] - side * ny * hw * 0.2 + ay * L * 0.45],
            [p0[0] - side * nx * hw * 0.6 + ax * L * 0.45, p0[1] - side * ny * hw * 0.6 + ay * L * 0.45]],
           "$metal.light", stroke="none", smooth=False)


def build(style: str):
    outfit = PB.Outfit(top="shirt", sleeves="long", bottom="trousers", shoes="shoes", colours=dict(COLOURS[style]),
                       details=coveralls, headwear=cap, prop=spanner, prop_behind=True, collar=True)
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="cropped")
    r.data["description"] += (" Mechanic: blue one-piece coveralls (zip, chest pocket with a name patch, belt), a red "
                              "billed cap (headwear none = bare head) and a silver open-end spanner held in the near "
                              "hand (prop part).")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv,
                   default_out=os.path.join(PB.ROOT, "_scratch", "assets", "U23g", "batch8",
                                            "mechanic"))


if __name__ == "__main__":
    sys.exit(main())
