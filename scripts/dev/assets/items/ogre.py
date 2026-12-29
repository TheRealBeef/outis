#!/usr/bin/env python3
""""ogre" in every style (rounded, simple, professional) on the shared person skeleton.

A hulking folk-tale ogre: red skin, a heavy jaw with two fangs, a bulb nose under a brow ridge, pointed ears, a
shaggy dark mane, two pale horns, bare chest and feet, a ragged striped hide round the waist, a studded wooden club in
the near fist. Limbs, hands and joints come from ``_person_base.py`` with ogre proportions; head, horns, mane, feet,
hide and club are drawn here.

    python scripts/dev/assets/items/ogre.py                       # check sheets for every style (no save)
    python scripts/dev/assets/items/ogre.py --style simple --save # save when the self-check is clear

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
from outis_anim import clip, fillet, soft, spline, thick  # noqa: E402

META = dict(id="ogre", name="ogre", emoji="1F479", group="smileys_emotion", subgroup="face-costume",
            kind="character", template="biped", size_cm=230, age="adult", plan="upright", drawn="side", main="skin",
            tier=3, tags=["ogre", "monster", "oni", "giant", "troll", "horns", "fangs", "club", "folklore",
                          "fairy tale", "fantasy", "villain", "character"],
            aliases=["oni", "horned monster", "red ogre"])

COLOURS = {
    "rounded": {"skin": "#ea4a3c", "hair": "#5c5663", "cloth": "#f0b040", "spot": "#70503f", "horn": "#fff3dc",
                "wood": "#b57a45", "eye": "#2b1210", "mouth": "#5a1410", "line": "#5a1410"},
    "simple": {"skin": "#e8503f", "hair": "#5c5663", "cloth": "#ffb53a", "spot": "#7a4a26", "horn": "#fff3dc",
               "wood": "#b87b48", "eye": "#2b1614", "line": "#8a2a20"},
    "professional": {"skin": "#c2493d", "hair": "#5c5762", "cloth": "#cf9f6e", "spot": "#70492f", "horn": "#f3e6cb",
                     "wood": "#94643e", "eye": "#2a1614", "line": "#5c1f1a"},
}

# ogre proportions on the shared joints: short thick legs, long heavy arms, a barrel body
PB.PRESETS["ogre"] = {
    "size_cm": 230,
    "rounded": dict(leg=0.95, torso=1.08, arm=1.12, head=0.98, neck=0.5, limbw=1.2, bodyw=1.32),
    "simple": dict(leg=0.86, torso=1.04, arm=1.12, head=1.02, neck=0.8, limbw=1.3, bodyw=1.3),
    "professional": dict(leg=0.8, torso=1.04, arm=1.06, head=1.06, neck=0.8, limbw=1.4, bodyw=1.3),
}


class Draw:
    """One style's pen + the head frame of each view (unit coords: x by rx, y by ry, 0 = the skull centre)."""

    def __init__(self, r, style, P):
        self.r, self.s, self.P = r, style, P
        if style == "rounded":
            k = P["hd"] / PB.ADULT["rounded"]["hd"]
            self.k, self.rx, self.ry = k, 27 * k, 27 * k
            self.cy = -P["top"] + P["hd"] / 2
            self.cx = {"side": 4 * k, "front": 0.0, "three_quarter": 3 * k}
        else:
            g = PB.Geo(P)
            self.k, self.rx, self.ry, self.cy, self.cx = P["hd"] / PB.ADULT[style]["hd"], g.rx, g.ry, g.cy, g.hcx
        self.g = PB.Geo({**P, "rx": P.get("rx", 0.5)})

    def u(self, v, pts):
        return [[self.cx[v] + x * self.rx, self.cy + y * self.ry] for x, y in pts]

    def poly(self, pts, fill, rad=3.0, **kw):
        """rounded: soft hull; simple: facets with a small cut corner; professional: a smooth contour."""
        if self.s == "rounded":
            return self.r.poly(soft(pts, rad), fill, smooth=True, **kw)
        if self.s == "simple":
            return self.r.poly(PB.chamfer(pts, 1.2), fill, **kw)
        return self.r.poly(spline(pts, per=5), fill, smooth=False, **kw)

    def sharp(self, pts, fill, rad=1.0, **kw):
        """Tips stay pointed (fangs, claws, hide rags); rounded softens them."""
        if self.s == "simple":
            return self.r.poly(pts, fill, **kw)
        return self.r.poly(fillet(pts, rad * (2.2 if self.s == "rounded" else 1.0)), fill, smooth=False, **kw)

    def clear(self, pid, view, base=""):
        """An empty drawing of the part in this view, ready to draw on."""
        name = PB.dname(base, view)
        self.r.on(pid, name)
        p = next(q for q in self.r.data["parts"] if q["id"] == pid)
        if name:
            p["swaps"][name] = {"shapes": []}
        else:
            p["shapes"] = []
        return self.r


def mirror(half):
    """Right half (top to chin) -> the closed outline."""
    return half + [[-x, y] for x, y in reversed(half) if x]


# ── head ──────────────────────────────────────────────────────────────────

HEAD_FRONT = mirror([[0, -1], [0.5, -0.95], [0.84, -0.62], [0.9, -0.15], [1.08, 0.3], [1.04, 0.68], [0.62, 0.98],
                     [0, 1.0]])
HEAD_TQ = [[-0.1, -1], [0.45, -0.96], [0.82, -0.66], [0.98, -0.28], [0.92, -0.04], [1.04, 0.3], [1.12, 0.62],
           [0.86, 0.96], [0.25, 1.0], [-0.55, 0.86], [-0.96, 0.4], [-0.92, -0.2], [-0.82, -0.7], [-0.5, -0.95]]
HEAD_SIDE = [[-0.05, -1], [0.45, -0.95], [0.8, -0.68], [1.0, -0.32], [0.9, -0.08], [1.0, 0.3], [1.16, 0.55],
             [1.1, 0.88], [0.6, 1.0], [-0.05, 0.92], [-0.62, 0.66], [-0.95, 0.15], [-0.98, -0.35], [-0.65, -0.82]]


def head(d: Draw):
    r, s = d.r, d.s
    pro = s == "professional"
    for v in PB.ALL_VIEWS:
        d.clear("head", v)
        cx, rx, ry, cy = d.cx[v], d.rx, d.ry, d.cy
        if v == "front":
            for q in (-1, 1):
                d.poly(d.u(v, [[q * 0.8, -0.12], [q * 1.2, -0.3], [q * 1.56, -0.42], [q * 1.4, 0.02],
                               [q * 1.12, 0.32], [q * 0.8, 0.34]]), "$skin", 2.5)
                d.poly(d.u(v, [[q * 1.02, -0.02], [q * 1.36, -0.24], [q * 1.24, 0.02], [q * 1.02, 0.16]]),
                       "$skin.shade", 1.2, stroke="none")
        elif v == "three_quarter":
            d.poly(d.u(v, [[-0.7, -0.12], [-1.1, -0.32], [-1.42, -0.46], [-1.32, 0.0], [-1.05, 0.32], [-0.7, 0.34]]),
                   "$skin", 2.5)
            d.poly(d.u(v, [[-0.92, -0.02], [-1.24, -0.26], [-1.16, 0.0], [-0.92, 0.18]]), "$skin.shade", 1.2,
                   stroke="none")
        if s == "rounded":  # a ball skull over a wide jaw blob
            r.ellipse(cx, cy, rx, ry, "$skin")
            jx = {"front": 0, "three_quarter": 0.08, "side": 0.16}[v]
            r.ellipse(cx + jx * rx, cy + ry * 0.46, rx * (1.1 if v == "front" else 1.03), ry * 0.6, "$skin")
        else:
            d.poly(d.u(v, {"front": HEAD_FRONT, "three_quarter": HEAD_TQ, "side": HEAD_SIDE}[v]), "$skin", 3)
        # bulb nose: juts out of the profile, a shaded bulb face-on
        if v == "side":
            if s == "simple":
                d.poly(d.u(v, [[0.8, 0.02], [1.12, 0.02], [1.42, 0.2], [1.36, 0.42], [1.05, 0.46], [0.8, 0.4]]),
                       "$skin")
            else:
                r.ellipse(cx + rx * 1.08, cy + ry * 0.24, rx * 0.3, ry * 0.21, "$skin")
        else:
            nx = 0.0 if v == "front" else 0.5
            if s == "simple":
                d.poly(d.u(v, [[nx - 0.12, 0.02], [nx + 0.12, 0.02], [nx + 0.27, 0.22], [nx + 0.16, 0.36],
                               [nx - 0.16, 0.36], [nx - 0.27, 0.22]]), "$skin.shade", stroke="none")
            else:
                r.ellipse(cx + nx * rx, cy + ry * 0.2, rx * 0.26, ry * 0.17, "$skin.shade", stroke="none")
        if s == "simple":  # one straight chord under the jaw
            m = {"front": [[0.3, 0.97], [1.0, 0.42], [1.0, 0.66], [0.6, 0.94]],
                 "three_quarter": [[0.4, 0.95], [1.03, 0.5], [1.07, 0.64], [0.84, 0.91]],
                 "side": [[0.4, 0.94], [1.08, 0.72], [1.05, 0.84], [0.6, 0.95]]}[v]
            r.poly(d.u(v, m), "$skin.shade", stroke="none")
        # brow ridge: a heavy fold over the eyes
        t = 0.13
        for a, b in {"front": (((-0.1, -0.2), (-0.7, -0.38)), ((0.1, -0.2), (0.7, -0.38))),
                     "three_quarter": (((-0.32, -0.36), (0.3, -0.2)), ((0.44, -0.2), (0.86, -0.34))),
                     "side": (((0.12, -0.38), (0.86, -0.22)),)}[v]:
            r.poly(thick(d.u(v, [a, b]), t * ry, cap="butt" if s == "simple" else "round"), "$skin.shade",
                   stroke="none")
        if v == "side":  # the near ear, laid back on the head
            d.poly(d.u(v, [[-0.02, -0.02], [-0.3, -0.26], [-0.78, -0.5], [-0.62, 0.0], [-0.34, 0.34], [-0.06, 0.32]]),
                   "$skin.shade", 2, stroke="none")
        if pro:
            r.ellipse(cx + rx * {"side": 1.02, "front": -0.08, "three_quarter": 0.42}[v], cy + ry * 0.12, rx * 0.15,
                      ry * 0.078, "$skin.light", rotate=-15, stroke="none")


def mouth(d: Draw):
    """A wide grim line; the face kit derives the other mouths from it. Fangs stand over its corners."""
    r, s = d.r, d.s
    ey = d.cy
    if not any(p["id"] == "mouth" for p in r.data["parts"]):
        r.part("mouth", [d.cx["side"] + d.rx * 0.6, ey + d.ry * 0.6], parent="head", std="mouth", z=10)
    lw = {"rounded": 2.8, "simple": 2.4, "professional": 1.5}[s]
    ink = "$mouth" if s == "rounded" else "$eye"
    lines = {"front": [[-0.42, 0.62], [0, 0.55], [0.42, 0.62]],
             "three_quarter": [[0.04, 0.62], [0.44, 0.56], [0.84, 0.62]],
             "side": [[0.4, 0.64], [0.72, 0.57], [1.02, 0.6]]}
    for v in PB.ALL_VIEWS:
        d.clear("mouth", v)
        r.line(d.u(v, lines[v]), ink, lw)
    r.part("fangs", [d.cx["side"] + d.rx * 0.6, ey + d.ry * 0.7], parent="head", z=10.5)
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        for x in {"front": (-0.36, 0.36), "three_quarter": (0.1, 0.78), "side": (0.78,)}[v]:
            w = 0.12 if s != "professional" else 0.09
            top = 0.34 if s != "professional" else 0.36
            d.sharp(d.u(v, [[x - w, 0.68], [x, top], [x + w, 0.68]]), "$horn", 0.9, stroke="none")


def horn(d: Draw, v, base, tip, bend, w, fill):
    """A curved cone from the brow: base on the head, bowed by ``bend``, narrowing to its tip."""
    (bx, by), (tx, ty) = d.u(v, [base, tip])
    mx, my = (bx + tx) / 2 + bend * d.rx, (by + ty) / 2 + 0.06 * d.ry
    w = w * d.rx
    n = 2 if d.s == "simple" else 6
    left, right = [], []
    for i in range(n + 1):
        t = i / n
        x = (1 - t) ** 2 * bx + 2 * t * (1 - t) * mx + t * t * tx
        y = (1 - t) ** 2 * by + 2 * t * (1 - t) * my + t * t * ty
        dx, dy = (1 - t) * (mx - bx) + t * (tx - mx), (1 - t) * (my - by) + t * (ty - my)
        ln = math.hypot(dx, dy) or 1
        h = w * (1 - t * (0.62 if d.s == "rounded" else 0.86))
        left.append([x - dy / ln * h, y + dx / ln * h])
        right.append([x + dy / ln * h, y - dx / ln * h])
    pts = left + right[::-1]
    if d.s == "rounded":
        d.r.poly(soft(pts, 3), fill, smooth=True)
    else:
        d.r.poly(pts, fill, smooth=False)
    # a shaded ring near the root
    a, b = (1, 2) if d.s != "simple" else (0, 1)
    if d.s == "simple":
        def mid(p, q, t):
            return [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t]
        ring = [mid(left[0], left[1], 0.35), mid(left[0], left[1], 0.7), mid(right[0], right[1], 0.7),
                mid(right[0], right[1], 0.35)]
    else:
        ring = [left[a], left[b], right[b], right[a]]
    cx, cy = sum(p[0] for p in ring) / 4, sum(p[1] for p in ring) / 4
    k = {"rounded": 0.72, "simple": 0.84, "professional": 0.92}[d.s]
    d.r.poly([[cx + (x - cx) * k, cy + (y - cy) * k] for x, y in ring],
             ("$horn.shade" if d.s != "professional" else "$cloth"), stroke="none")


def horns(d: Draw):
    r = d.r
    j = [d.cx["side"], d.cy - d.ry * 0.7]
    r.part("horn_l", j, parent="head", z=5)
    w = {"rounded": 0.25, "simple": 0.24, "professional": 0.2}[d.s]
    top = {"rounded": -1.72, "simple": -1.75, "professional": -1.85}[d.s]
    spec = {"side": ((0.62, -0.72), (1.02, top + 0.1), 0.14), "front": ((0.5, -0.72), (0.92, top), 0.26),
            "three_quarter": ((0.68, -0.74), (1.06, top + 0.06), 0.22)}
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        b, t, bend = spec[v]
        horn(d, v, b, t, bend, w * (1 if v == "front" else 0.9), "$horn" if v == "front" else "$horn.shade")
    r.part("horn_r", j, parent="head", z=8.6)
    spec = {"side": ((0.2, -0.7), (0.56, top), 0.2), "front": ((-0.5, -0.72), (-0.92, top), -0.26),
            "three_quarter": ((-0.28, -0.72), (-0.6, top), -0.26)}
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        b, t, bend = spec[v]
        horn(d, v, b, t, bend, w, "$horn")
    r.draw()


MANE = {
    "front": [[-0.96, 0.02], [-1.12, -0.3], [-1.34, -0.62], [-1.08, -0.72], [-1.12, -1.1], [-0.78, -1.02],
              [-0.6, -1.36], [-0.28, -1.12], [0.04, -1.42], [0.3, -1.12], [0.62, -1.36], [0.78, -1.02],
              [1.12, -1.1], [1.08, -0.72], [1.34, -0.62], [1.12, -0.3], [0.96, 0.02], [0.8, -0.4], [0.5, -0.66],
              [0.26, -0.46], [0.0, -0.7], [-0.26, -0.46], [-0.5, -0.66], [-0.8, -0.4]],
    "three_quarter": [[-0.7, 0.0], [-1.0, -0.1], [-1.34, -0.2], [-1.2, -0.5], [-1.42, -0.8], [-1.06, -0.86],
                      [-1.04, -1.24], [-0.68, -1.1], [-0.42, -1.42], [-0.12, -1.14], [0.22, -1.38], [0.4, -1.08],
                      [0.76, -1.22], [0.84, -0.88], [1.08, -0.72], [0.94, -0.36], [0.76, -0.62], [0.5, -0.46],
                      [0.24, -0.7], [-0.04, -0.46], [-0.3, -0.66], [-0.52, -0.3]],
    "side": [[-0.36, 0.42], [-0.62, 0.9], [-0.9, 0.62], [-1.28, 0.74], [-1.14, 0.3], [-1.5, 0.12], [-1.2, -0.16],
             [-1.48, -0.52], [-1.1, -0.62], [-1.14, -1.06], [-0.74, -1.02], [-0.52, -1.4], [-0.16, -1.14],
             [0.2, -1.36], [0.4, -1.06], [0.78, -1.08], [0.82, -0.62], [0.5, -0.5], [0.26, -0.66], [0.02, -0.4],
             [-0.24, -0.5], [-0.8, -0.56], [-0.64, 0.0]],
}


def mane(d: Draw):
    """The shaggy mane = the plain hair drawing (and the hair_style "shaggy")."""
    for base in ("", "shaggy"):
        for v in PB.ALL_VIEWS:
            d.clear("hair", v, base)
            pts = d.u(v, MANE[v])
            if d.s == "rounded":
                d.r.poly(soft(pts, 2.6, count=90), "$hair", smooth=True)
            else:
                d.r.poly(pts if d.s == "simple" else fillet(pts, 0.8), "$hair", smooth=False)
    d.r.draw()


# ── body: bare chest marks, a hide wrap, bare feet ────────────────────────

def chest(c: PB.Ctx):
    """Chest and belly folds in the skin's shade tone (stroke none)."""
    # rounded: the near arm lies over the chest in the three-quarter view too
    if c.gender == "woman" or c.view == "side" or (c.style == "rounded" and c.view == "three_quarter"):
        return
    x0, x1, top, waist, _hem = c.torso
    w, h, s = x1 - x0, waist - top, c.style
    t = {"rounded": 3.8, "simple": 3.4, "professional": 1.9}[s]
    cap = "butt" if s == "simple" else "round"
    y = top + h * 0.36
    m = (x0 + x1) / 2 + (w * 0.08 if c.view == "three_quarter" else 0)
    q = w * 0.27
    for f in ([[m - q, y], [m - q * 0.6, y + 4], [m - q * 0.18, y + 2.5]],
              [[m + q * 0.18, y + 2.5], [m + q * 0.6, y + 4], [m + q, y]]):
        c.r.poly(thick(f, t, cap=cap), "$skin.shade", stroke="none")
    n, ny = t * 0.62, top + h * 0.72
    if s == "simple":
        c.r.poly([[m - n, ny - n], [m + n, ny - n], [m + n, ny + n], [m - n, ny + n]], "$skin.shade", stroke="none")
    else:
        c.r.ellipse(m, ny, n, n * 1.2, "$skin.shade", stroke="none")


def hide(d: Draw):
    """A ragged striped hide round the hips with a belt."""
    r, P, s = d.r, d.P, d.s
    H, K = P["Hy"], P["Ky"]
    for v in PB.ALL_VIEWS:
        for g in PB.GENDERS:
            d.clear("skirt", v, "" if g == "person" else g)
            if s == "rounded":
                hw = {"side": 18, "front": 21, "three_quarter": 20}[v] * P["bw"] + 0.5
            else:
                hw = d.g.width(v) / 2 * {"side": 1.0, "front": 0.95, "three_quarter": 0.98}[v] + 0.5
                hw *= PB.CUT[g][3] if v == "front" else 1.0
            o = 1.0 if v == "three_quarter" else 0.0
            top = H - (P["bw"] * {"rounded": 9, "simple": 8, "professional": 9}[s])
            low = H + (K - H) * {"rounded": 0.92, "simple": 0.72, "professional": 0.62}[s]
            fl = hw * 1.1
            n = 5
            hem = []
            for i in range(n):
                xa, xb = fl - 2 * fl * i / n, fl - 2 * fl * (i + 1) / n
                deep = low + (2.5 if i % 2 else -1.5)
                if i:
                    hem.append([o + xa, low - (low - H) * 0.36])
                hem.append([o + xa * 0.42 + xb * 0.58, deep])
            pts = [[o - hw, top], [o + hw, top], [o + fl, H + (low - H) * 0.4]] + hem + \
                [[o - fl, H + (low - H) * 0.4]]
            if s == "rounded":
                r.poly(soft(pts, 4), "$cloth", smooth=True)
            else:
                r.poly(pts if s == "simple" else fillet(pts, 1.0), "$cloth", smooth=False)
            bh = {"rounded": 7.0, "simple": 6.5, "professional": 5.0}[s]
            q = {"rounded": 2.4, "simple": 1.2, "professional": 0.7}[s]
            r.poly([[o - hw + q, top + q * 0.7], [o + hw - q, top + q * 0.7], [o + hw - q * 0.8, top + bh],
                    [o - hw + q * 0.8, top + bh]], "$spot", stroke="none")
            sw = {"rounded": 4.6, "simple": 4.4, "professional": 2.8}[s]
            ya, yb = top + bh + 4, H + (low - H) * 0.55
            for f in ((-0.62, 0.0, 0.6) if v != "side" else (-0.42, 0.4)):
                x = o + f * fl
                r.poly([[x - sw, ya], [x + sw, ya], [x + sw * 0.25 - f * 2, yb]], "$spot", stroke="none")
    next(p for p in r.data["parts"] if p["id"] == "skirt")["z"] = 18 if s == "rounded" else 5.6
    for v in PB.VIEWS:
        r.data["views"][v]["skirt"] = {"swap": v}


def halter(d: Draw):
    """The woman variant's hide top: a band cut from her own torso outline."""
    p = next(q for q in d.r.data["parts"] if q["id"] == "spine")
    S, H = d.P["Sy"], d.P["Hy"]
    for v in PB.ALL_VIEWS:
        sh = p["swaps"][PB.dname("woman", v)]["shapes"]
        body = [list(q) for q in sh[0]["points"]]
        if d.s == "professional":
            body = spline(body, per=4)
        cx = sum(q[0] for q in body) / len(body)
        k = {"rounded": 0.93, "simple": 0.96, "professional": 0.985}[d.s]
        body = [[cx + (x - cx) * k, y] for x, y in body]
        a, b = S + (H - S) * 0.14, S + (H - S) * 0.56
        band = clip(body, [[-90, a], [90, a + (0 if v != "side" else -2)], [90, b], [-90, b]])
        if len(band) > 2:
            d.r.on("spine", PB.dname("woman", v)).poly(band, "$cloth", smooth=False, stroke="none")
    d.r.draw()


def feet(d: Draw):
    """Big bare feet: a heel, a broad toe end, two or three pale claws."""
    r, P, s = d.r, d.P, d.s
    for q in ("l", "r"):
        far = q == "l"
        for v in PB.ALL_VIEWS:
            d.clear(f"foot_{q}", v)
            fill = "$skin.shade" if far and v != "front" else "$skin"
            claw = "$horn.shade" if far and v != "front" else "$horn"
            if s == "rounded":
                if v == "front":
                    x = (-9 if q == "r" else 9) * P["bw"] + (-2 if q == "r" else 2)
                    r.ellipse(x, -7, 11.5, 7, fill)
                    claws = [(x + i * 6.2, -4.2) for i in (-1, 0, 1)]
                else:
                    x = (-4 if far else 3) * 0.5 + 6
                    r.ellipse(x, -7, 15.5, 7, fill)
                    claws = [(x + 6, -4.2), (x + 11.6, -5.4)]
                for cx, cy in claws:
                    r.ellipse(cx, cy, 2.5, 2.7, claw, stroke="none")
                continue
            lw, (fl, fh) = P["leg"][1], P["foot"]
            x, A = d.g.leg_x(v, q), P["Ay"]
            fl, fh = fl * 0.92, fh * 1.12
            if v == "front":
                w = lw * 0.6 + (1.2 if s == "simple" else 2.5)
                pts = [[x - lw * 0.46, A - 2], [x + lw * 0.46, A - 2], [x + w, -fh * 0.42], [x + w, 0], [x - w, 0],
                       [x - w, -fh * 0.42]]
                claws = [x - w * 0.64, x, x + w * 0.64]
            else:
                e = fl * (0.98 if v == "side" else 0.72)
                pts = [[x - lw * 0.46, A - 2], [x + lw * 0.46, A - 2], [x + e * 0.6, -fh * 0.72],
                       [x + e, -fh * 0.42], [x + e + 0.5, 0], [x - lw * 0.55, 0], [x - lw * 0.6, -fh * 0.4]]
                claws = [x + e * 0.62, x + e * 0.92] if v == "side" else [x + e * 0.3, x + e * 0.63, x + e * 0.93]
            if s == "simple":
                r.poly(PB.chamfer(pts, 1.8), fill)
            else:
                r.poly(fillet(pts, 2.2), fill, smooth=False)
            cw, ch = (2.5, 5.6) if s == "simple" else (1.6, 3.0)
            for cx in claws:
                cx = min(cx, max(p[0] for p in pts) - cw - 0.4)
                d.sharp([[cx - cw, -0.8], [cx - cw * 0.7, -ch], [cx + cw * 0.7, -ch], [cx + cw, -0.8]], claw, 0.8,
                        stroke="none")
    r.draw()


# ── the club (prop, under the fist) ───────────────────────────────────────

LEAN = {"rounded": {"side": 40, "three_quarter": 40, "front": -16},
        "simple": {"side": 38, "three_quarter": 30, "front": -12},
        "professional": {"side": 38, "three_quarter": 26, "front": -14}}


def club(c: PB.Ctx):
    hx, hy, hr = c.hand
    s, r = c.style, c.r
    a = math.radians(LEAN[s][c.view])
    ux, uy = math.sin(a), -math.cos(a)

    def at(t, x):
        return [hx + ux * t - uy * x, hy + uy * t + ux * x]
    L, w0, w1 = {"rounded": (50, 4.2, 11.5), "simple": (56, 3.8, 10.5), "professional": (60, 2.9, 9.0)}[s]
    lo = -hr - {"rounded": 5, "simple": 6, "professional": 6}[s]
    prof = [(lo, w0 * 1.5), (lo + 4, w0 * 1.4), (lo + 6, w0), (hr, w0), (L * 0.55, w1 * 0.8), (L * 0.88, w1),
            (L, w1 * 0.62)]
    pts = [at(t, x) for t, x in prof] + [at(t, -x) for t, x in reversed(prof)]
    if s == "rounded":
        r.poly(soft(pts, 5), "$wood", smooth=True)
    elif s == "simple":
        r.poly(pts, "$wood")
        r.poly([at(hr + 5, w0 * 0.8), at(L * 0.55, w1 * 0.72), at(L * 0.88, w1 * 0.88), at(L * 0.96, w1 * 0.55),
                at(L * 0.5, w1 * 0.3)], "$wood.shade", stroke="none")
    else:
        r.poly(soft(pts, 2.5), "$wood", smooth=True)
        r.poly([at(hr + 5, w0 * 0.8), at(L * 0.55, w1 * 0.74), at(L * 0.88, w1 * 0.9), at(L * 0.96, w1 * 0.6),
                at(L * 0.5, w1 * 0.4)], "$wood.shade", stroke="none")
    b = {"rounded": 2.6, "simple": 2.4, "professional": 1.7}[s]
    for t, x in ((0.5, 0.0), (0.68, 0.42), (0.7, -0.42), (0.88, 0.0)):
        px, py = at(L * t, w1 * x)
        if s == "simple":
            r.poly([[px, py - b * 1.2], [px + b * 1.2, py], [px, py + b * 1.2], [px - b * 1.2, py]], "$horn",
                   stroke="none")
        else:
            r.circle(px, py, b, "$horn", stroke="none")


OUTFIT = PB.Outfit(top="shirt", sleeves="none", bottom="skirt", collar=False, details=chest, prop=club,
                   prop_behind=True)


def to_skin(r):
    """The bare body: the base's shirt / shoe fills are this rig's skin."""
    swap = {f"${a}{t}": f"${b}{t}" for a, b in (("shirt", "skin"), ("shoe", "skin"), ("trousers", "skin"))
            for t in ("", ".shade", ".light")}
    for p in r.data["parts"]:
        for shapes in [p.get("shapes") or []] + [(x or {}).get("shapes") or [] for x in (p.get("swaps") or {}).values()]:
            for sh in shapes:
                for key in ("fill", "stroke"):
                    if sh.get(key) in swap:
                        sh[key] = swap[sh[key]]


def build(style: str):
    import _faces
    P = PB.scaled(style, "ogre")
    k = {"rounded": 0.86, "simple": 0.9, "professional": 1.0}[style]
    P["leg"] = tuple(w * k for w in P["leg"])
    P["tw"] *= 0.9 if style == "professional" else 1.0
    r = PB.build_rounded(P, OUTFIT, "short") if style == "rounded" else PB.build_crisp(style, P, OUTFIT, "short")
    d = Draw(r, style, P)
    to_skin(r)
    r.data["name"] = "Ogre"
    r.data["colours"] = dict(COLOURS[style])
    head(d)
    mouth(d)
    mane(d)
    horns(d)
    hide(d)
    halter(d)
    feet(d)
    r.asset(style=style, **META)
    PB.add_variants(r, style, OUTFIT, "short")
    var = r.data["variants"]
    for gone in ("skin_tone", "headwear", "beard"):
        var.pop(gone, None)
    var["gender"]["man"].get("swaps", {}).pop("hair", None)
    r.variant("hair_style", "shaggy", swaps={"hair": "shaggy"})
    for p in r.data["parts"]:
        for name in list(p.get("swaps") or {}):
            if name.split("@")[0] in ("headscarf", "beard"):
                del p["swaps"][name]
    for v in PB.VIEWS:
        views = r.data["views"][v]
        views["mouth"] = {"swap": v, **{k: x for k, x in (views.get("mouth") or {}).items() if k != "swap"}}
        views["fangs"] = {"swap": v}
        views["horn_r"] = {"swap": v}
        views["horn_l"] = {"swap": v, **({"z": 8.6} if v == "front" else {})}
    r.data["merge_outline"] = ["arm_upper_r"] + (["arm_upper_l"] if style != "rounded" else [])
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} ogre: red skin, two horns, fangs, a shaggy mane, a striped hide wrap and a "
                             "studded club in the near hand; side view facing right, three-quarter and front views; "
                             "variants gender (person / man / woman) and hair_style (shaggy by default); hair "
                             "colour param.")
    return _faces.add(r, style)


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets", "night", "I2", "ogre"))


if __name__ == "__main__":
    sys.exit(main())
