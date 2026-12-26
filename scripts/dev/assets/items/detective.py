#!/usr/bin/env python3
""""detective" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds the outfit and prop: a knee-length tan trench coat (lapels over a grey jumper,
double row of buttons, a belt with a buckle), a brown fedora with a dark band (headwear; variant headwear none =
bare head) and a magnifying glass held in the near hand (prop on hand_r, the fist round the handle).
(No arm-pose state: the person checks flag arm turns in states; wave / jump already lift the glass.)

    python scripts/dev/assets/items/detective.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/detective.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/detective.py --style simple --save   # save when the self-check is clear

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

META = dict(id="detective", name="detective", emoji="1F575 FE0F", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["detective", "investigator", "sleuth", "inspector", "private eye", "spy", "magnifying glass",
                  "trench coat", "fedora", "people", "job", "role", "character"],
            aliases=["investigator", "sleuth", "private eye", "inspector"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#e6a752", "trousers": "#6b7280", "hat": "#9a5c30", "scarf": "#9a5c30",
                "glass": "#bfe3ff", "shoe": "#9a5c30", "line": "#5a3a10"},
    "simple": {"shirt": "#dfa258", "trousers": "#6b7280", "hat": "#8f5a34", "scarf": "#8f5a34",
               "glass": "#cfe8f7", "shoe": "#6b5a4e", "line": "#86581f"},
    "professional": {"shirt": "#cf9f6e", "trousers": "#70757d", "hat": "#86553a", "scarf": "#86553a",
                     "glass": "#d6e9f2", "shoe": "#786a5e", "line": "#5a4024"},
}


def _arc(cx, cy, rx, ry, a0, a1, n):
    return [[cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1)))] for i in range(n)]


# ── trench coat front: lapels over the jumper, buttons, belt + buckle (stroke none, inside the torso) ───

def coat_details(c: PB.Ctx) -> None:
    r, st, v = c.r, c.style, c.view
    x0, x1, top, waist, hem = c.torso
    S = c.P["Sy"]
    w = x1 - x0
    rnd, pro = st == "rounded", st == "professional"
    by1 = min(hem, waist + 4) - (1.5 if not pro else 1.2)
    ins = {"rounded": 3.0, "simple": 2.4, "professional": 1.6}[st]
    if rnd:
        by1 = waist - 6 * max(0.8, c.k)
        ins = w * 0.14
    bh = {"rounded": 6.0, "simple": 6.0, "professional": 3.6}[st] * max(0.8, c.k)
    r.poly([[x0 + ins, by1 - bh], [x1 - ins, by1 - bh], [x1 - ins, by1], [x0 + ins, by1]], "$hat",
           stroke="none", smooth=False)
    kx = {"side": x1 - w * 0.24, "front": (x0 + x1) / 2, "three_quarter": x0 + w * 0.58}[v]
    kw = bh * (0.55 if v == "side" else 0.75)
    kt = 1.0 if not pro else 0.6
    r.poly([[kx - kw, by1 - bh - 0.6], [kx + kw, by1 - bh - 0.6], [kx + kw, by1 + 0.6], [kx - kw, by1 + 0.6]],
           "$shirt.shade", stroke="none", smooth=False)
    r.poly([[kx - kw + kt, by1 - bh + kt - 0.6], [kx + kw - kt, by1 - bh + kt - 0.6], [kx + kw - kt, by1 - kt + 0.6],
            [kx - kw + kt, by1 - kt + 0.6]], "$hat", stroke="none", smooth=False)
    if v == "side":
        fx = x1 - (4.5 if rnd else 3.5 if st == "simple" else 4.0)
        depth = (waist - S) * 0.4
        y0 = S - 2 if not pro else S + 3
        lw = 3.6 if rnd else (3.8 if st == "simple" else 2.2)
        r.poly([[fx - lw, y0], [fx + 1.2, y0 - 0.5], [fx + 0.2, S + depth], [fx - lw * 0.4, S + depth * 0.7]],
               "$trousers", smooth=False, stroke="none")
        r.poly([[fx - lw * 2.2, y0], [fx - lw, y0], [fx - lw * 0.4, S + depth * 0.7], [fx - lw * 1.6, S + depth * 0.55]],
               "$shirt.shade", smooth=False, stroke="none")
        if not rnd:
            br = 2.4 if st == "simple" else 1.4
            r.ellipse(x1 - w * 0.2, by1 + (hem - by1) * 0.4, br, br, "$hat", stroke="none")
        return
    cx = c.head[0] + (2.0 if v == "three_quarter" else 0.0)
    half = w / 2
    vw = half * (0.4 if rnd else 0.34)
    depth = (waist - S) * (0.5 if rnd else 0.56)
    ytop = S - (5 if rnd else 4)
    r.poly([[cx - vw, ytop], [cx + vw, ytop], [cx, S + depth]], "$trousers", smooth=False, stroke="none")
    if c.gender == "woman":
        r.poly(PB.ell(cx, ytop, vw * 0.62, 5.5 if not pro else 4.0, 0, 180, 7), "$skin", smooth=not st == "simple",
               stroke="none")
    lw = 4.2 if rnd else (3.6 if st == "simple" else 2.8)
    for s in (-1, 1):
        r.poly([[cx + s * vw, ytop], [cx + s * (vw + lw * 1.3), ytop + 1.5], [cx + s * lw * 0.5, S + depth + lw * 0.6],
                [cx, S + depth]], "$shirt.shade", smooth=False, stroke="none")
    br = {"rounded": 2.4, "simple": 2.4, "professional": 1.4}[st]
    gap = half * (0.26 if rnd else 0.24)
    yb = S + depth + (by1 - bh - S - depth) * 0.5
    if yb + br < by1 - bh - 0.5:
        for s in (-1, 1):
            r.ellipse(cx + s * gap, yb, br, br, "$hat", stroke="none")
    if not rnd:
        fw_ = 2.3 if st == "simple" else 1.4
        r.poly([[cx - fw_, by1 + 0.5], [cx + fw_, by1 + 0.5], [cx + fw_, hem - 2], [cx - fw_, hem - 2]],
               "$shirt.shade", smooth=False, stroke="none")
        for s in (-1, 1):
            r.ellipse(cx + s * gap, by1 + (hem - by1) * 0.35, br, br, "$hat", stroke="none")


# ── fedora: a pinched crown with a dark band over a brim all round (headwear part) ───

def fedora(c: PB.Ctx) -> None:
    cx, cy, rx, ry = c.head
    st, v, r = c.style, c.view, c.r
    rnd, pro = st == "rounded", st == "professional"
    yb = cy - ry * {"rounded": 0.5, "simple": 0.46, "professional": 0.5}[st]
    th = {"rounded": 4.4, "simple": 4.0, "professional": 2.4}[st] * max(c.k, 0.8)
    ct = cy - ry * {"rounded": 1.32, "simple": 1.34, "professional": 1.3}[st]
    cw, ctw = rx * 0.96, rx * 0.8
    dent = ry * (0.14 if not pro else 0.1)
    if v == "side":
        hc = cx - rx * 0.02
        bb, bf = rx * 1.42, rx * 1.52
        pts = [[hc - bb, yb - th * 0.7], [hc - cw, yb - th * 0.15], [hc - ctw, ct + ry * 0.16],
               [hc - ctw * 0.62, ct + ry * 0.02], [hc - ctw * 0.05, ct + dent], [hc + ctw * 0.45, ct - ry * 0.02],
               [hc + ctw * 0.92, ct + ry * 0.12], [hc + cw, yb - th * 0.15], [hc + bf, yb + th * 0.15],
               [hc + bf * 0.97, yb + th * 1.0], [hc + rx * 0.3, yb + th * 0.95], [hc - bb * 0.6, yb + th * 0.7],
               [hc - bb * 0.98, yb + th * 0.2]]
        band_x = (hc - cw * 0.98, hc + cw * 0.98)
    elif v == "front":
        hc = cx
        bw = rx * 1.5
        pts = [[hc - bw, yb + th * 0.1], [hc - bw * 0.9, yb - th * 0.5], [hc - cw, yb - th * 0.4],
               [hc - ctw, ct + ry * 0.16], [hc - ctw * 0.55, ct], [hc, ct + dent * 1.3], [hc + ctw * 0.55, ct],
               [hc + ctw, ct + ry * 0.16], [hc + cw, yb - th * 0.4], [hc + bw * 0.9, yb - th * 0.5],
               [hc + bw, yb + th * 0.1], [hc + bw * 0.8, yb + th * 0.95], [hc, yb + th * 1.15],
               [hc - bw * 0.8, yb + th * 0.95]]
        band_x = (hc - cw * 0.98, hc + cw * 0.98)
    else:
        hc = cx + rx * 0.08
        bb, bf = rx * 1.3, rx * 1.55
        pts = [[hc - bb, yb - th * 0.3], [hc - cw * 0.95, yb - th * 0.4], [hc - ctw * 0.95, ct + ry * 0.16],
               [hc - ctw * 0.45, ct], [hc + ctw * 0.12, ct + dent * 1.1], [hc + ctw * 0.6, ct - ry * 0.01],
               [hc + ctw * 1.02, ct + ry * 0.14], [hc + cw * 1.04, yb - th * 0.4], [hc + bf, yb + th * 0.05],
               [hc + bf * 0.92, yb + th * 1.0], [hc + rx * 0.2, yb + th * 1.15], [hc - bb * 0.8, yb + th * 0.8]]
        band_x = (hc - cw * 0.93, hc + cw * 1.02)
    if rnd:
        r.poly(PB.even(PB.chamfer(pts, 2.5), 2.6), "$hat", smooth=True)
    else:
        c.pen.shape(pts, "$hat", tight=pro)
    bh = ry * (0.26 if not pro else 0.2)
    inset = 1.6 if rnd else (1.2 if st == "simple" else 0.8)
    y1 = yb - th * 0.4 - inset * 0.3
    y0 = y1 - bh
    kx = (cw - ctw) * bh / max(1.0, (yb - ct))
    band = [[band_x[0] + inset, y1], [band_x[0] + inset + kx, y0], [band_x[1] - inset - kx, y0],
            [band_x[1] - inset, y1]]
    r.poly(band, "$eye", stroke="none", smooth=False)
    if st == "simple":
        r.poly([[hc + ctw * 0.25, y0 - 0.5], [hc + ctw * 0.9, ct + ry * 0.22], [band_x[1] - inset - kx, y0 - 0.5]],
               "$hat.shade", stroke="none", smooth=False)
    elif pro:
        r.poly([[hc - ctw * 0.82, ct + ry * 0.24], [hc - ctw * 0.5, ct + ry * 0.1], [hc - ctw * 0.42, ct + ry * 0.2],
                [hc - ctw * 0.72, ct + ry * 0.36]], "$hat.light", stroke="none", smooth=False)


# ── magnifying glass: a brown handle in the fist, a ring frame round a pale lens above it (prop part) ───

def _unit(c: PB.Ctx) -> float:
    return {"rounded": 8.6, "simple": 8.0, "professional": 6.2}[c.style] * max(c.k, 0.75)


def magnifier(c: PB.Ctx) -> None:
    r, st, v = c.r, c.style, c.view
    hx, hy, hr = c.hand
    u = _unit(c)
    rnd, pro = st == "rounded", st == "professional"
    tilt = 0.0 if v == "front" else 0.32
    L = u * 1.5
    hw = u * (0.42 if not pro else 0.36)
    bx, by = hx, hy + hr * 0.7
    ty = hy - hr - L * 0.55
    tx = hx + (by - ty) * tilt * 0.6
    R = u * 1.35
    lx, ly = tx + R * tilt * 0.9, ty - R * 0.95
    fw = {"rounded": 2.6, "simple": 2.4, "professional": 1.5}[st] * max(c.k, 0.8)
    if st == "simple":
        n = 10
        ring = [[lx + R * math.cos(math.radians(18 + 36 * i)), ly + R * math.sin(math.radians(18 + 36 * i)) * 1.0]
                for i in range(n)]
        r.poly(ring, "$hat")
        inner = [[lx + (R - fw) * math.cos(math.radians(18 + 36 * i)),
                  ly + (R - fw) * math.sin(math.radians(18 + 36 * i))] for i in range(n)]
        r.poly(inner, "$glass", stroke="none", smooth=False)
    else:
        r.ellipse(lx, ly, R, R, "$hat")
        r.ellipse(lx, ly, R - fw, R - fw, "$glass", stroke="none")
    ang = math.atan2(by - ty, bx - tx)
    nx, ny = -math.sin(ang), math.cos(ang)
    sx, sy = lx + (R - fw * 0.6) * math.cos(ang), ly + (R - fw * 0.6) * math.sin(ang)
    w0, w1 = hw * 0.75, hw
    handle = [[sx + nx * w0, sy + ny * w0], [bx + nx * w1, by + ny * w1], [bx - nx * w1, by - ny * w1],
              [sx - nx * w0, sy - ny * w0]]
    if rnd:
        r.poly(PB.even(PB.chamfer(handle, 2.0), 2.4), "$hat", smooth=True)
    else:
        r.poly(PB.chamfer(handle, 1.0 if st == "simple" else 0.6), "$hat", smooth=False)
    if st == "simple":
        r.poly([[lx + (R - fw) * 0.05, ly + (R - fw) * 0.9], [lx + (R - fw) * 0.9, ly + (R - fw) * 0.05],
                [lx + (R - fw) * 0.72, ly + (R - fw) * 0.62]], "$glass.shade", stroke="none", smooth=False)
    elif pro:
        r.poly([[lx - R * 0.55, ly - R * 0.12], [lx - R * 0.2, ly - R * 0.55], [lx - R * 0.08, ly - R * 0.45],
                [lx - R * 0.42, ly - R * 0.02]], "#ffffff", stroke="none", smooth=False)


def build(style: str):
    outfit = PB.Outfit(top="coat", sleeves="long", bottom="trousers", shoes="shoes", collar=False,
                       colours=dict(COLOURS[style]), details=coat_details, headwear=fedora, prop=magnifier,
                       prop_behind=True)
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="cropped")
    if style == "rounded":
        rounded_coat_z(r)
    r.data["description"] = r.data["description"].replace(
        "variants gender", "trench coat, fedora (headwear none = bare head), magnifying glass in the near hand; "
        "variants gender")
    return r


def rounded_coat_z(r) -> None:
    """Rounded draws the near leg over the torso; the knee-length coat covers the thigh (as scientist)."""
    zs = {"leg_upper_r": 1.0, "leg_lower_r": 1.1, "foot_r": 1.2}
    for p in r.data["parts"]:
        if p["id"] in zs:
            p["z"] = zs[p["id"]]
    front = (r.data.get("views") or {}).get("front") or {}
    for pid, z in (("leg_upper_l", 1.0), ("leg_lower_l", 1.1), ("foot_l", 1.2)):
        if isinstance(front.get(pid), dict):
            front[pid]["z"] = z


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
