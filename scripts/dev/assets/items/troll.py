#!/usr/bin/env python3
""""troll" in every style (rounded, simple, professional) on the shared person skeleton.

A hulking Nordic folk-tale troll: stone-blue skin, a hunched back with the head hung low in front of it, a fat
drooping nose, two tusks up from an underbite, long floppy ears, wild mossy hair down the neck, arms to the knees, a
cow's tail with a tuft, a ragged one-shoulder hide and a knotty branch for a club. Limbs, hands and joints come from
``_person_base.py`` with troll proportions; the pen and the bare feet are shared with ``ogre.py``.

    python scripts/dev/assets/items/troll.py                       # check sheets for every style (no save)
    python scripts/dev/assets/items/troll.py --style simple --save # save when the self-check is clear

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
import _rounded as RD  # noqa: E402
import ogre as OG  # noqa: E402
from outis_anim import clip, fillet, soft, spline, thick  # noqa: E402

META = dict(id="troll", name="troll", emoji="1F9CC", group="people_body", subgroup="person-fantasy",
            kind="character", template="biped", size_cm=260, age="adult", plan="upright", drawn="side", main="skin",
            tier=3, tags=["troll", "monster", "giant", "creature", "jaw", "tail", "club", "bridge", "mountain",
                          "forest", "folklore", "fairy tale", "fantasy", "character"],
            aliases=["bridge troll", "mountain troll", "forest troll"])

COLOURS = {
    "rounded": {"skin": "#55a0d0", "hair": "#7db83c", "cloth": "#a8683c", "belt": "#5f4030", "horn": "#fff3dc",
                "wood": "#c9935a", "eye": "#152530", "mouth": "#143a52", "line": "#143a52"},
    "simple": {"skin": "#5c9fc8", "hair": "#7db648", "cloth": "#b5713e", "belt": "#6a4430", "horn": "#fff3dc",
               "wood": "#c9935a", "eye": "#1b2a33", "line": "#2b5a78"},
    "professional": {"skin": "#5f8fab", "hair": "#76934a", "cloth": "#8f6442", "belt": "#553a2a", "horn": "#f3e6cb",
                     "wood": "#b08a5c", "eye": "#18242c", "line": "#24414f"},
}
# "stone": caught by the sun, everything turned to grey rock
COATS = {
    "rounded": {"green": {"skin": "#6cbf5a", "hair": "#8a5a3c", "line": "#1f4a24", "mouth": "#1f4a24"},
                "stone": {"skin": "#9aa3ad", "hair": "#7f8893", "cloth": "#87909a", "belt": "#6b7380",
                          "horn": "#c9ced6", "wood": "#a9b1ba", "line": "#333a44", "mouth": "#333a44"}},
    "simple": {"green": {"skin": "#6fb85c", "hair": "#8a5c40", "line": "#33632f"},
               "stone": {"skin": "#9aa3ad", "hair": "#808994", "cloth": "#88919b", "belt": "#6b7380",
                         "horn": "#c9ced6", "wood": "#a9b1ba", "line": "#4a525d"}},
    "professional": {"green": {"skin": "#6a9a5c", "hair": "#7a5a42", "line": "#2b4a28"},
                     "stone": {"skin": "#9b9ea3", "hair": "#81858c", "cloth": "#898d93", "belt": "#6b7078",
                               "horn": "#c4cad1", "wood": "#a8acb2", "line": "#3c4047"}},
}

# short thick legs, a barrel body, arms to the knees; neck < 0 hangs the chin below the shoulder line
PB.PRESETS["troll"] = {
    "size_cm": 260,
    "rounded": dict(leg=0.86, torso=1.28, arm=1.45, head=0.9, neck=-0.3, limbw=1.24, bodyw=1.34),
    "simple": dict(leg=0.74, torso=1.16, arm=1.26, head=0.98, neck=-0.7, limbw=1.34, bodyw=1.4),
    "professional": dict(leg=0.66, torso=1.06, arm=1.2, head=0.95, neck=0.5, limbw=1.5, bodyw=1.36),
}
STOOP = {"rounded": 11.0, "simple": 15.0, "professional": 20.0}  # px the shoulders / arms lean forward
HEAD_X = {"rounded": 1.0, "simple": 5.0, "professional": 7.0}  # the head hangs this much further (side view)
NONE = {"stroke": "none"}


class Troll(OG.Draw):
    """The style's pen, the head frame of each view and the sheared torso frame."""

    def __init__(self, r, style, P):
        super().__init__(r, style, P)
        self.px = STOOP[style]
        self.lean = {"side": 1.0, "front": 0.0, "three_quarter": 1.0 if style == "rounded" else 0.5}
        for v, k in self.lean.items():
            self.cx[v] += self.shift(self.cy, v) + HEAD_X[style] * k
        self.cx["three_quarter"] -= {"rounded": 0.0, "simple": 9.0, "professional": 7.0}[style]  # clear of the near arm

    def shift(self, y, v):
        H, top = self.P["Hy"], -self.P["top"]
        return self.px * self.lean[v] * max(0.0, min(1.0, (H - y) / (H - top)))

    def half(self, v):
        if self.s == "rounded":
            return {"side": 18, "front": 22, "three_quarter": 20}[v] * self.P["bw"]
        return self.g.width(v) / 2

    def t(self, v, pts):
        """Torso coords: x in half widths, y 0 = hips, 1 = shoulder joint line."""
        H, S, h = self.P["Hy"], self.P["Sy"], self.half(v)
        out = []
        for x, y in pts:
            yy = H + (S - H) * y
            out.append([x * h + self.shift(yy, v), yy])
        return out

    def part(self, pid):
        return next(p for p in self.r.data["parts"] if p["id"] == pid)


# ── torso, hide ───────────────────────────────────────────────────────────

TORSO = {
    "side": [[0.88, -0.1], [1.12, 0.12], [1.2, 0.36], [1.02, 0.68], [0.72, 1.0], [0.2, 1.2], [-0.5, 1.26],
             [-1.08, 1.06], [-1.3, 0.72], [-1.16, 0.34], [-0.92, 0.06], [-0.88, -0.1]],
    "front": [[0.86, -0.1], [0.98, 0.14], [1.0, 0.4], [1.04, 0.74], [1.0, 1.0], [0.74, 1.16], [0.3, 1.24],
              [-0.3, 1.24], [-0.74, 1.16], [-1.0, 1.0], [-1.04, 0.74], [-1.0, 0.4], [-0.98, 0.14], [-0.86, -0.1]],
    "three_quarter": [[0.92, -0.1], [1.06, 0.14], [1.1, 0.38], [1.04, 0.74], [0.9, 1.02], [0.5, 1.18], [-0.2, 1.25],
                      [-0.8, 1.14], [-1.1, 0.84], [-1.08, 0.4], [-0.92, 0.1], [-0.86, -0.1]],
}


def torso_outline(d: Troll, v):
    pts = d.t(v, TORSO[v])
    if d.s == "rounded":
        return soft(pts, 8, count=60)
    return PB.chamfer(pts, 1.6) if d.s == "simple" else spline(pts, per=5)


def torso(d: Troll):
    """A barrel with a hump behind the neck, and the hide's strap over one shoulder."""
    r = d.r
    for v in PB.ALL_VIEWS:
        d.clear("spine", v)
        d.clear("hips", v)
        r.on("hips", PB.dname("", v))
        d.poly(d.t(v, [[0.84, 0.2], [0.84, -0.16], [-0.84, -0.16], [-0.84, 0.2]]), "$skin", 5)
        r.on("spine", PB.dname("", v))
        out = torso_outline(d, v)
        r.poly(out, "$skin", smooth=d.s == "rounded")
        if d.s == "simple":  # one straight chord down the back / lower right
            dark = {"side": [[1.6, -0.2], [0.8, -0.2], [0.94, 0.75], [1.6, 0.75]],
                    "front": [[1.6, -0.2], [0.55, -0.2], [0.86, 0.85], [1.6, 0.85]],
                    "three_quarter": [[1.6, -0.2], [0.66, -0.2], [0.88, 0.8], [1.6, 0.8]]}[v]
            q = clip(out, d.t(v, dark))
            if len(q) > 2:
                r.poly(q, "$skin.shade", **NONE)
        # the strap: a band cut from the torso, shoulder to the far hip
        band = {"side": [[0.1, 1.5], [0.66, 1.5], [1.4, 0.5], [1.4, -0.3], [0.5, -0.3]],
                "front": [[-1.0, 1.5], [-0.42, 1.5], [1.3, 0.2], [1.3, -0.3], [0.1, -0.3]],
                "three_quarter": [[0.3, 1.5], [0.86, 1.5], [0.35, -0.3], [-1.3, -0.3], [-1.3, 0.1]]}[v]
        inset = {"rounded": 0.93, "simple": 0.95, "professional": 1.0}[d.s]
        mx = sum(p[0] for p in out) / len(out)
        q = clip([[mx + (x - mx) * inset, y] for x, y in out], d.t(v, band))
        if len(q) > 2:
            r.poly(q, "$cloth", smooth=False, **NONE)
        if d.s == "professional" and v != "front":
            r.poly(spline(d.t(v, [[-0.98, 0.86], [-0.72, 1.1], [-0.58, 1.12], [-0.86, 0.82]]), per=4),
                   "$skin.light", smooth=False, **NONE)
    r.draw()


def hide(d: Troll):
    """The ragged skirt of the hide: uneven torn hem, a rope belt, one sewn-on patch."""
    r, P, s = d.r, d.P, d.s
    H, K = P["Hy"], P["Ky"]
    for v in PB.ALL_VIEWS:
        d.clear("skirt", v)
        hw = d.half(v) * 0.95
        o = 1.0 if v == "three_quarter" else 0.0
        top = H - P["bw"] * {"rounded": 8, "simple": 8, "professional": 8}[s]
        low = H + (K - H) * {"rounded": 1.0, "simple": 1.0, "professional": 0.86}[s]
        fl, n = hw * 1.12, 4
        hem = []
        for i in range(n):
            xa, xb = fl - 2 * fl * i / n, fl - 2 * fl * (i + 1) / n
            deep = low + (3.5, -2.0, 2.0, -0.5)[i]
            if i:
                hem.append([o + xa, low - (low - H) * 0.32])
            hem.append([o + xa * 0.6 + xb * 0.4, deep])
        pts = [[o - hw, top], [o + hw, top], [o + fl, H + (low - H) * 0.5]] + hem + [[o - fl, H + (low - H) * 0.5]]
        if s == "rounded":
            r.poly(soft(pts, 4), "$cloth", smooth=True)
        else:
            r.poly(pts if s == "simple" else fillet(pts, 1.2), "$cloth", smooth=False)
        if s != "rounded":
            r.poly([[o + hw * 0.62, top + 6], [o + hw - 1.6, top + 6], [o + fl - 2.6, H + (low - H) * 0.48],
                    [o + fl * 0.78, H + (low - H) * 0.62]], "$cloth.shade", **NONE)
        bh = {"rounded": 6.0, "simple": 6.0, "professional": 4.6}[s]
        q = {"rounded": 2.4, "simple": 1.4, "professional": 0.7}[s]
        r.poly([[o - hw + q, top + q], [o + hw - q, top + q], [o + hw - q, top + bh + q], [o - hw + q, top + bh + q]],
               "$belt", **NONE)
        c = o + hw * {"side": 0.1, "front": -0.3, "three_quarter": 0.2}[v]
        a = {"rounded": 5.0, "simple": 5.0, "professional": 4.2}[s]
        y = H + (low - H) * 0.34
        r.poly([[c - a, y - a * 0.8], [c + a * 0.9, y - a], [c + a, y + a * 0.8], [c - a * 0.8, y + a]],
               "$wood", **NONE)
    d.part("skirt")["z"] = 18 if s == "rounded" else 5.6
    for v in PB.VIEWS:
        r.data["views"][v]["skirt"] = {"swap": v}


# ── head ──────────────────────────────────────────────────────────────────

HEAD = {
    "front": OG.mirror([[0, -0.96], [0.5, -0.92], [0.8, -0.62], [0.86, -0.16], [1.02, 0.24], [1.1, 0.62],
                        [0.72, 0.96], [0, 1.0]]),
    "three_quarter": [[-0.1, -0.96], [0.42, -0.92], [0.8, -0.62], [0.94, -0.24], [0.92, 0.08], [1.06, 0.36],
                      [1.18, 0.62], [0.9, 0.96], [0.25, 1.0], [-0.6, 0.88], [-1.0, 0.42], [-0.94, -0.2],
                      [-0.8, -0.7], [-0.5, -0.9]],
    "side": [[-0.05, -0.96], [0.42, -0.9], [0.78, -0.64], [0.98, -0.3], [0.9, 0.0], [0.94, 0.3], [1.2, 0.56],
             [1.14, 0.88], [0.6, 1.0], [-0.1, 0.94], [-0.66, 0.68], [-0.96, 0.15], [-0.98, -0.35], [-0.62, -0.8]],
}
NOSE = {  # a fat drooping bulb
    "side": [[0.72, -0.2], [1.0, -0.22], [1.36, 0.02], [1.66, 0.3], [1.62, 0.54], [1.36, 0.6], [1.12, 0.44],
             [0.76, 0.32]],
    "front": [[-0.14, -0.2], [0.14, -0.2], [0.26, 0.14], [0.36, 0.38], [0.2, 0.56], [-0.2, 0.56], [-0.36, 0.38],
              [-0.26, 0.14]],
    "three_quarter": [[0.32, -0.2], [0.62, -0.22], [0.86, 0.08], [1.06, 0.36], [0.92, 0.57], [0.6, 0.56],
                      [0.42, 0.36], [0.4, 0.1]],
}
EAR = {  # long ears, out to the sides with a floppy tip; [near, far]
    "side": ([[-0.02, -0.1], [-0.34, -0.36], [-0.86, -0.46], [-1.3, -0.12], [-1.22, 0.12], [-0.8, 0.12], [-0.3, 0.3],
              [-0.04, 0.26]], None),
    "front": ([[-0.7, -0.24], [-1.1, -0.5], [-1.62, -0.56], [-2.06, -0.16], [-1.94, 0.04], [-1.5, 0.0],
               [-1.08, 0.18], [-0.7, 0.2]],
              [[0.7, -0.24], [1.1, -0.5], [1.62, -0.56], [2.06, -0.16], [1.94, 0.04], [1.5, 0.0], [1.08, 0.18],
               [0.7, 0.2]]),
    "three_quarter": ([[-0.4, -0.16], [-0.76, -0.44], [-1.26, -0.52], [-1.68, -0.14], [-1.58, 0.06], [-1.18, 0.04],
                       [-0.7, 0.24], [-0.42, 0.22]], None),
}
EAR_ROOT = {"side": (-0.1, 0.08), "front": (-0.8, 0.0), "three_quarter": (-0.5, 0.04)}
EYES = {"side": ((0.52, 1.0),), "front": ((-0.42, 1.0), (0.42, 1.0)), "three_quarter": ((0.1, 1.0), (0.8, 0.8))}
MOUTH = {"side": [[0.36, 0.7], [0.72, 0.76], [1.06, 0.7]], "front": [[-0.5, 0.7], [0, 0.77], [0.5, 0.7]],
         "three_quarter": [[0.06, 0.7], [0.48, 0.77], [0.94, 0.7]]}
TUSKS = {"side": (0.52,), "front": (-0.52, 0.52), "three_quarter": (0.14, 0.82)}
HAIR = {
    "front": [[-0.86, -0.1], [-1.04, -0.06], [-1.06, -0.4], [-1.34, -0.66], [-1.08, -0.78], [-1.22, -1.14], [-0.8, -1.04],
              [-0.66, -1.48], [-0.3, -1.16], [-0.02, -1.62], [0.24, -1.16], [0.62, -1.44], [0.76, -1.04],
              [1.18, -1.08], [1.06, -0.78], [1.34, -0.66], [1.06, -0.4], [1.04, -0.06], [0.86, -0.1], [0.78, -0.46],
              [0.42, -0.5], [0.16, -0.72], [-0.12, -0.44], [-0.44, -0.7], [-0.72, -0.44]],
    "three_quarter": [[-0.6, -0.1], [-0.86, 0.1], [-1.1, -0.1], [-1.42, 0.04], [-1.24, -0.36], [-1.5, -0.7],
                      [-1.1, -0.82], [-1.1, -1.24], [-0.7, -1.1], [-0.48, -1.52], [-0.14, -1.16], [0.2, -1.56],
                      [0.4, -1.1], [0.78, -1.28], [0.82, -0.88], [1.1, -0.72], [0.94, -0.4], [0.7, -0.62],
                      [0.46, -0.46], [0.2, -0.72], [-0.06, -0.46], [-0.34, -0.6]],
    "side": [[-0.4, 0.4], [-0.66, 0.98], [-0.94, 0.74], [-1.3, 1.04], [-1.3, 0.58], [-1.72, 0.52], [-1.42, 0.1],
             [-1.74, -0.24], [-1.3, -0.4], [-1.42, -0.92], [-0.98, -0.88], [-0.84, -1.36], [-0.44, -1.1],
             [-0.14, -1.56], [0.16, -1.12], [0.58, -1.34], [0.62, -0.94], [0.92, -0.76], [0.6, -0.54], [0.32, -0.7],
             [0.06, -0.42], [-0.2, -0.56], [-0.42, -0.2]],
}


def head(d: Troll):
    r, s = d.r, d.s
    for v in PB.ALL_VIEWS:
        d.clear("neck", v)
        d.clear("jaw", v)
        d.clear("head", v)
        r.on("head", PB.dname("", v))
        cx, cy, rx, ry = d.cx[v], d.cy, d.rx, d.ry

        if EAR[v][1]:
            ear(d, v, EAR[v][1])
        if s == "rounded":  # a ball skull over a wide jaw blob
            r.ellipse(cx, cy, rx, ry * 0.97, "$skin")
            r.ellipse(cx + rx * {"front": 0, "three_quarter": 0.1, "side": 0.18}[v], cy + ry * 0.5,
                      rx * (1.12 if v == "front" else 1.03), ry * 0.54, "$skin")
        else:
            d.poly(d.u(v, HEAD[v]), "$skin", 3)
        if s == "simple":
            m = {"front": [[0.3, 0.97], [1.02, 0.44], [1.07, 0.62], [0.7, 0.94]],
                 "three_quarter": [[0.4, 0.96], [1.08, 0.5], [1.14, 0.62], [0.88, 0.93]],
                 "side": [[0.4, 0.96], [1.15, 0.68], [1.1, 0.86], [0.6, 0.97]]}[v]
            r.poly(d.u(v, m), "$skin.shade", **NONE)
        # the nose juts out of the profile; face-on it is a shaded bulb
        if v == "side":
            d.poly(d.u(v, NOSE[v]), "$skin", 5)
        else:
            d.poly(d.u(v, NOSE[v]), "$skin.shade", 4, **NONE)
        for a, b in {"front": (((-0.1, -0.26), (-0.72, -0.4)), ((0.1, -0.26), (0.72, -0.4))),
                     "three_quarter": (((-0.22, -0.4), (0.36, -0.26)), ((0.6, -0.26), (0.92, -0.36))),
                     "side": (((0.18, -0.42), (0.84, -0.28)),)}[v]:
            r.poly(thick(d.u(v, [a, b]), 0.13 * ry, cap="butt" if s == "simple" else "round"), "$skin.shade", **NONE)
        wart = {"side": (1.24, 0.1), "front": (0.66, 0.36), "three_quarter": (-0.1, 0.38)}[v]
        if s != "professional" and v != "side":
            r.ellipse(cx + wart[0] * rx, cy + wart[1] * ry, rx * 0.1, ry * 0.1, "$skin.shade", **NONE)
        if s == "professional":
            x, y = {"side": (1.22, 0.14), "front": (-0.09, 0.26), "three_quarter": (0.62, 0.26)}[v]
            r.ellipse(cx + rx * x, cy + ry * y, rx * 0.17, ry * 0.07, "$skin.light", rotate=38 if v == "side" else 62,
                      **NONE)
    r.draw()


def ear(d: Troll, v, pts):
    d.poly(d.u(v, pts), "$skin", 2.5)
    mx, my = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    d.poly(d.u(v, [[mx + (a - mx) * 0.6, my + (b - my) * 0.5] for a, b in pts]), "$skin.shade", 1.2, **NONE)


def near_ear(d: Troll):
    """The near ear lies over the hair (side, three-quarter); face-on it stands out behind the head, as the far ear
    in the head's own drawing."""
    r = d.r
    r.part("ear_r", d.u("side", [EAR_ROOT["side"]])[0], parent="head", std="ear_r", z=8.6)
    for v in PB.ALL_VIEWS:
        r.on("ear_r", PB.dname("", v))
        ear(d, v, EAR[v][0])
        if v != "side":
            r.data["views"][v]["ear_r"] = {"swap": v, "joint_x": round(d.u(v, [EAR_ROOT[v]])[0][0], 2),
                                           **({"z": 5.7} if v == "front" else {})}
    r.draw()


def face(d: Troll):
    r, s = d.r, d.s
    hd, lw = d.ry * 2, {"rounded": 2.8, "simple": 2.4, "professional": 1.5}[s]
    d.part("eye_r")["swaps"] = {}
    if not any(p["id"] == "mouth" for p in r.data["parts"]):
        r.part("mouth", [0, 0], parent="head", std="mouth", z=10)
    d.part("jaw")["z"] = 10.5  # the tusks stand on the lower jaw, over the mouth line
    for v in PB.ALL_VIEWS:
        d.clear("eye_r", v)
        for base in ("", "closed"):
            r.on("eye_r", PB.dname(base, v))
            for x, k in EYES[v]:
                (ex, ey), = d.u(v, [[x, -0.06]])
                if s == "rounded":
                    (RD.eye(r, ex, ey, 3.9 * k, 5.0) if not base else RD.closed_eye(r, ex, ey, 3.9 * k))
                elif base:
                    w = hd * 0.07 * k
                    r.line([[ex - w, ey], [ex, ey + w * 0.5], [ex + w, ey]], "$eye", lw)
                else:
                    r.ellipse(ex, ey, hd * 0.06 * k, hd * 0.078, "$eye", **NONE)
                    if s == "professional":
                        r.circle(ex + hd * 0.018, ey - hd * 0.03, max(hd * 0.033, 1.3), "#ffffff", **NONE)
        d.clear("mouth", v)
        r.on("mouth", PB.dname("", v)).line(d.u(v, MOUTH[v]), "$mouth" if s == "rounded" else "$eye", lw)
        r.on("jaw", PB.dname("", v))
        w, top = (0.12, 0.4) if s != "professional" else (0.1, 0.4)
        for x in TUSKS[v]:
            lean = 0.06 * (1 if v == "side" or x > 0.4 else -1)
            d.sharp(d.u(v, [[x - w, 0.8], [x + lean, top], [x + w, 0.8]]), "$horn", 0.9, **NONE)
    r.draw()


def hair(d: Troll):
    for v in PB.ALL_VIEWS:
        d.clear("hair", v)
        d.r.on("hair", PB.dname("", v))
        pts = d.u(v, HAIR[v])
        if d.s == "rounded":
            d.r.poly(soft(pts, 2.6, count=100), "$hair", smooth=True)
        else:
            d.r.poly(pts if d.s == "simple" else fillet(pts, 0.8), "$hair", smooth=False)
    d.r.draw()


# ── tail ──────────────────────────────────────────────────────────────────

def tail(d: Troll):
    """A cow's tail: down and out from the rump, up at the end into a mossy tuft."""
    r, H, s = d.r, d.P["Hy"], d.s
    k = {"rounded": 1.0, "simple": 1.0, "professional": 1.0}[s]
    w = {"rounded": (13.0, 6.2), "simple": (11.0, 5.0), "professional": (8.5, 3.4)}[s]
    for i, (pid, par) in enumerate((("tail_1", "hips"), ("tail_2", "tail_1"), ("tuft", "tail_2"))):
        r.part(pid, [0, 0], parent=par, std=pid if i < 2 else None, z=-4 + i)
    for v in PB.ALL_VIEWS:
        q = 1 if v == "front" else -1  # face-on it curls out on the far side
        h = d.half(v) * (0.55 if v == "front" else 0.7)
        y = H + 1
        path = [[q * h, y], [q * (h + 12 * k), y + 5], [q * (h + 22 * k), y + 4], [q * (h + 30 * k), y - 6],
                [q * (h + 34 * k), y - 18]]
        if v == "front":
            path = [[x + q * d.half(v) * 0.5, yy + 2] for x, yy in path]
            path[0] = [q * h, y]
        line = spline(path, per=4, closed=False) if s != "simple" else path
        cut = next(i for i, p in enumerate(line) if abs(p[0]) >= abs(path[2][0]) - 0.01)
        j1, j2 = path[0], line[cut]
        r.on("tail_1", PB.dname("", v))
        wm = (w[0] + w[1]) / 2
        smooth = s == "rounded"

        def piece(q):
            return soft(q, 2, count=32) if smooth else q
        r.poly(piece(taper(line[:cut + 1], w[0], wm)), "$skin", smooth=smooth)
        r.on("tail_2", PB.dname("", v))
        tx, ty = path[-1]
        a = {"rounded": 8.5, "simple": 8.5, "professional": 7.0}[s]
        tuft = [[tx - a * 0.45, ty + 4], [tx - a * 1.1, ty - a * 0.7], [tx - a * 0.75, ty - a * 1.3],
                [tx - a * 0.5, ty - a * 2.1], [tx, ty - a * 1.6], [tx + a * 0.55, ty - a * 2.3],
                [tx + a * 0.7, ty - a * 1.3], [tx + a * 1.1, ty - a * 0.7], [tx + a * 0.45, ty + 4]]
        r.poly(piece(taper(line[max(0, cut - 1):], wm, w[1])), "$skin", smooth=smooth)
        r.on("tuft", PB.dname("", v))
        if s == "rounded":
            r.poly(soft(tuft, 3), "$hair", smooth=True)
        else:
            r.poly(tuft if s == "simple" else fillet(tuft, 1.0), "$hair", smooth=False)
        for pid, j in (("tail_1", j1), ("tail_2", j2), ("tuft", path[-1])):
            if v == "side":
                d.part(pid)["joint"] = [round(j[0], 2), round(j[1], 2)]
            else:
                r.data["views"][v][pid] = {"swap": v, "joint_x": round(j[0], 2), "joint_y": round(j[1], 2)}
    r.draw()


def taper(line, w0, w1):
    """A ribbon along a centre line, w0 wide at its start and w1 at its end, both ends round."""
    n = len(line)
    left, right = [], []
    for i, (x, y) in enumerate(line):
        a, b = line[max(0, i - 1)], line[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy) or 1
        h = (w0 + (w1 - w0) * i / (n - 1)) / 2
        left.append([x - dy / ln * h, y + dx / ln * h])
        right.append([x + dy / ln * h, y - dx / ln * h])
    return left + right[::-1]


# ── the club (prop, under the fist) ───────────────────────────────────────

LEAN = {"side": 48, "three_quarter": 44, "front": -20}


def club(c: PB.Ctx):
    """A torn-off branch: a crooked, thickening trunk, two knots, a snapped twig with a leaf."""
    hx, hy, hr = c.hand
    s, r = c.style, c.r
    a = math.radians(LEAN[c.view])
    ux, uy = math.sin(a), -math.cos(a)
    m = -1 if c.view == "front" else 1

    def at(t, x):
        return [hx + ux * t - uy * x * m, hy + uy * t + ux * x * m]
    L, w0, w1 = {"rounded": (52, 4.6, 11), "simple": (58, 4.2, 10.5), "professional": (62, 3.2, 8.6)}[s]
    lo = -hr - 6
    m = -m
    right = [(lo, w0 * 1.2), (hr, w0), (L * 0.45, w1 * 0.7), (L * 0.62, w1 * 0.72), (L * 0.78, w1 * 1.1), (L, w1 * 0.7)]
    left = [(L * 0.96, -w1 * 0.6), (L * 0.84, -w1 * 1.05), (L * 0.6, -w1 * 0.95), (L * 0.42, -w1 * 0.55), (hr, -w0),
            (lo, -w0 * 1.1)]
    twig = [at(L * 0.44, -w1 * 0.2), at(L * 0.62, -w1 * 1.5), at(L * 0.72, -w1 * 1.4), at(L * 0.62, -w1 * 0.2)]
    leaf = [at(L * 0.64, -w1 * 1.3), at(L * 0.66, -w1 * 2.2), at(L * 0.84, -w1 * 2.7), at(L * 0.84, -w1 * 1.9)]
    pts = [at(t, x) for t, x in right + left]
    if s == "rounded":
        r.poly(soft(pts, 5), "$wood", smooth=True)
        r.poly(soft(leaf, 3), "$wood", smooth=True).poly(soft(leaf, 3), "$hair", smooth=True, **NONE)
    elif s == "simple":
        r.poly(pts, "$wood").poly(twig, "$wood").poly(leaf, "$wood").poly(leaf, "$hair", **NONE)
    else:
        r.poly(soft(pts, 2.5), "$wood", smooth=True).poly(fillet(twig, 1), "$wood", smooth=False)
        r.poly(fillet(leaf, 2), "$wood", smooth=False).poly(fillet(leaf, 2), "$hair", smooth=False, **NONE)
    if s != "rounded":
        r.poly([at(hr + 5, w0 * 0.8), at(L * 0.45, w1 * 0.6), at(L * 0.62, w1 * 0.62), at(L * 0.78, w1 * 0.95),
                at(L * 0.94, w1 * 0.6), at(L * 0.6, w1 * 0.2)], "$wood.shade", **NONE)
    k = {"rounded": 3.0, "simple": 3.0, "professional": 2.2}[s]
    for t, x in ((0.56, -0.2), (0.82, 0.1)):
        px, py = at(L * t, w1 * x)
        if s == "simple":
            r.poly([[px, py - k], [px + k, py], [px, py + k], [px - k, py]], "$belt", **NONE)
        else:
            r.ellipse(px, py, k * 0.8, k * 1.15, "$belt", rotate=LEAN[c.view], **NONE)


OUTFIT = PB.Outfit(top="shirt", sleeves="none", bottom="skirt", collar=False, prop=club, prop_behind=True)


def build(style: str):
    import _faces
    P = PB.scaled(style, "troll")
    k = {"rounded": 0.86, "simple": 0.9, "professional": 0.96}[style]
    P["leg"] = tuple(w * k for w in P["leg"])
    r = PB.build_rounded(P, OUTFIT, "short") if style == "rounded" else PB.build_crisp(style, P, OUTFIT, "short")
    PB.stoop(r, P, STOOP[style])
    for p in r.data["parts"]:  # no presentation / hair / beard drawings: this body is its own
        p["swaps"] = {n: x for n, x in (p.get("swaps") or {}).items() if n in PB.VIEWS}
    d = Troll(r, style, P)
    OG.to_skin(r)
    r.data["name"] = "Troll"
    r.data["colours"] = dict(COLOURS[style])
    torso(d)
    hide(d)
    head(d)
    face(d)
    hair(d)
    near_ear(d)
    OG.feet(d)
    tail(d)
    # joints: the head nods at the back of the jaw, where it meets the chest
    spots = {"neck": (-0.35, 0.72), "head": (-0.35, 0.72), "hair": (-0.2, -0.7),
             "eye_r": (EYES["side"][0][0], -0.06), "mouth": (0.7, 0.74), "jaw": (0.7, 0.78)}
    for pid, at in spots.items():
        d.part(pid)["joint"] = [round(q, 2) for q in d.u("side", [at])[0]]
    for v in PB.VIEWS:
        views = r.data["views"][v]
        for pid, (x, y) in spots.items():
            x = {"front": 0.0, "three_quarter": x * 0.6}[v]
            pose = {k2: q for k2, q in (views.get(pid) or {}).items() if k2 != "joint_y"}
            views[pid] = {**pose, "swap": v, "joint_x": round(d.u(v, [[x, y]])[0][0], 2)}
    if style == "rounded":  # turned, the low chin hangs in front of the near shoulder
        r.data["views"]["three_quarter"].setdefault("arm_upper_r", {})["z"] = 5.5
    r.data["merge_outline"] = ["arm_upper_r", "arm_upper_l"]
    r.asset(style=style, **META)
    r.variant("colour", "blue", colours={})
    for name, cols in COATS[style].items():
        r.variant("colour", name, colours=cols)
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} folk-tale troll: hunched, stone-blue skin, a fat drooping nose, two tusks, "
                             "floppy ears, wild mossy hair, a tufted tail, a ragged one-shoulder hide and a branch club "
                             "in the near hand; side view facing right, three-quarter and front views; variant colour "
                             "(blue / green / stone = turned to rock by the sun); hair colour param.")
    return _faces.add(r, style)


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                               "troll"))


if __name__ == "__main__":
    sys.exit(main())
