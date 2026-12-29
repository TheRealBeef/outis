#!/usr/bin/env python3
"""Hairy creature (the forest ape-man of folk tales) in every style from one shared structure, built from the asset
prompt (resources/manual/Agent/Guides/Making assets.md).

    python scripts/dev/assets/items/hairy_creature.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/hairy_creature.py --style simple --save  # save when the self-check is clear

Biped, plan upright, the person's joint names and parents. Tall and broad, shaggy brown fur from the pointed crown to
the ankles: a beard over the chest, ragged fur cuffs over the wrists and the feet; bare face, hands and big bare feet;
arms to the knee. Views side (drawn), three_quarter, front; state roar (both arms up, mouth open); colour variants.

Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
for _p in (ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from outis_anim import Rig, fillet  # noqa: E402

META = dict(id="hairy_creature", name="hairy creature", emoji="1FAC8", group="people_body", subgroup="person-fantasy",
            tags=["hairy creature", "bigfoot", "sasquatch", "yeti", "ape man", "cryptid", "monster", "folklore",
                  "forest", "fantasy", "character"],
            aliases=["bigfoot", "sasquatch", "yeti"], kind="character", template="biped", plan="upright",
            drawn="side", main="fur", tier=3, size_cm=240)

VIEWS = ("front", "three_quarter")
ALL = ("side",) + VIEWS

# raise_*: drawing-less shoulder pivots the roar state turns
# part: (parent, z side, z front, z three_quarter); hands and feet sit under the fur cuffs
SKELETON = {
    "hips": (None, 0, 0, 0), "spine": ("hips", 5, 5, 5), "neck": ("spine", 5.5, 5.5, 5.5),
    "head": ("neck", 6, 6, 6), "hair": ("head", 5.8, 5.8, 5.8), "jaw": ("head", 7, 7, 7),
    "eye_r": ("head", 9, 9, 9), "mouth": ("head", 10, 10, 10),
    "raise_l": ("spine", -20, 20, -20), "raise_r": ("spine", 20, 20, 20),
    "arm_upper_l": ("raise_l", -20, 20, -20), "arm_lower_l": ("arm_upper_l", -18, 22, -18),
    "hand_l": ("arm_lower_l", -19, 21, -19),
    "arm_upper_r": ("raise_r", 20, 20, 20), "arm_lower_r": ("arm_upper_r", 22, 22, 22),
    "hand_r": ("arm_lower_r", 21, 21, 21),
    "leg_upper_l": ("hips", -15, 2, -15), "leg_lower_l": ("leg_upper_l", -13, 4, -13),
    "foot_l": ("leg_lower_l", -14, 3, -14),
    "leg_upper_r": ("hips", 2, 2, 2), "leg_lower_r": ("leg_upper_r", 4, 4, 4), "foot_r": ("leg_lower_r", 3, 3, 3),
}

PROPS = {
    "rounded": dict(top=134, hd=52, rx=0.52, Sy=-78, Hy=-44, Ky=-28, Ay=-12, Ey=-56, Wy=-36, tw=50, fw=64,
                    arm=(18, 18), leg=(22, 21), foot=(18, 8), hand=(9, 9), fwd=5, leg_f=0.31),
    "simple": dict(top=148, hd=42, rx=0.5, Sy=-100, Hy=-58, Ky=-34, Ay=-12, Ey=-76, Wy=-49, tw=46, fw=64,
                   arm=(17, 17), leg=(20, 18), foot=(30, 10), hand=(13, 15), fwd=6, leg_f=0.28),
    "professional": dict(top=170, hd=29, rx=0.46, Sy=-134, Hy=-82, Ky=-45, Ay=-11, Ey=-98, Wy=-64, tw=43, fw=62,
                         arm=(17, 13), leg=(24, 17), foot=(31, 10), hand=(11, 17), fwd=9, leg_f=0.25),
}

COLOURS = {
    "rounded": {"fur": "#b86c34", "skin": "#f0c090", "nose": "#6b3d22", "eye": "#2b1a10", "line": "#4a2410"},
    "simple": {"fur": "#b9713c", "skin": "#eec294", "nose": "#6b4026", "eye": "#2b1a10", "line": "#6e3d1a"},
    "professional": {"fur": "#8a5a38", "skin": "#cfa27c", "nose": "#4f3222", "eye": "#22160f", "line": "#38220f"},
}
COATS = {
    "rounded": {"white": ("#eef2f6", "#4a5a6c"), "black": ("#5c5663", "#28242e"), "red": ("#d9602c", "#5a2410")},
    "simple": {"white": ("#e9eef3", "#64748a"), "black": ("#5c5663", "#38343e"), "red": ("#d8683a", "#84381a")},
    "professional": {"white": ("#dfe4e9", "#56616e"), "black": ("#55515b", "#26242a"), "red": ("#ab5a34", "#46210f")},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
# the idle's arm spread cancelled in facing views (arms hang straight)
VIEW_ROT = {"front": {"arm_upper_r": 4, "arm_lower_r": 12, "arm_upper_l": -5, "arm_lower_l": 8},
            "three_quarter": {"arm_upper_r": 4, "arm_lower_r": 8}}


# ── shared structure ──────────────────────────────────────────────────────

class Geo:
    """Where each view puts the masses and the limb pivots."""

    def __init__(self, P):
        self.P = P
        self.ry, self.rx = P["hd"] / 2, P["hd"] * P["rx"]
        self.cy = -P["top"] + self.ry
        self.chin = self.cy + self.ry

    def w(self, v):
        P = self.P
        return {"side": P["tw"], "front": P["fw"], "three_quarter": P["tw"] * 0.4 + P["fw"] * 0.6}[v]

    def o(self, v):
        return 1.5 if v == "three_quarter" else 0.0

    def hcx(self, v):
        return {"side": self.P["fwd"], "front": 0.0, "three_quarter": self.P["fwd"] * 0.5 + 1}[v]

    def sg(self, v, s):
        """+1 to the viewer's right: the front view draws the near limbs on the viewer's left."""
        return (-1 if s == "r" else 1) if v == "front" else (1 if s == "r" else -1)

    def out(self, v, s):
        """The side of a limb its long hair hangs from: the back, or away from the body face-on."""
        return self.sg(v, s) if v == "front" or (v == "three_quarter" and s == "r") else -1

    def arm_x(self, v, s):
        w, aw = self.w(v), self.P["arm"][0]
        if v == "side":
            return 0 if s == "r" else 3
        if v == "front":
            return (w / 2 - aw * 0.12) * self.sg(v, s)
        return self.o(v) + (w / 2 - aw * 0.1 if s == "r" else -w / 2 + aw * 0.3)

    def hand_dx(self, v, s):
        return {"side": 3.0, "front": 2.0 * self.sg(v, s), "three_quarter": 2.0 if s == "r" else 0.0}[v]

    def leg_x(self, v, s):
        w = self.w(v)
        if v == "side":
            return 2 if s == "r" else -5
        if v == "front":
            return w * self.P["leg_f"] * self.sg(v, s)
        return self.o(v) + w * (self.P["leg_f"] - 0.03) * self.sg(v, s)

    def u(self, v, pts):
        """Head units (x by rx, y by ry, 0 = the skull centre) -> px."""
        return [[self.hcx(v) + x * self.rx, self.cy + y * self.ry] for x, y in pts]


def joints(P, G, v="side"):
    hx = G.hcx(v) - (3 if v == "side" else 0)
    J = {"hips": (0, P["Hy"]), "spine": (0, P["Hy"] - 5), "neck": (hx, G.chin + 2), "head": (hx, G.chin),
         "eye_r": (G.hcx(v) + G.rx * 0.5, G.cy), "hair": (G.hcx(v), G.cy - G.ry * 0.8),
         "jaw": (G.hcx(v) + G.rx * 0.5, G.cy + G.ry * 0.3), "mouth": (G.hcx(v) + G.rx * 0.7, G.cy + G.ry * 0.6)}
    for s in ("l", "r"):
        ax, lx, dx = G.arm_x(v, s), G.leg_x(v, s), G.hand_dx(v, s)
        J[f"arm_upper_{s}"] = J[f"raise_{s}"] = (ax, P["Sy"] + 4)
        J[f"arm_lower_{s}"] = (ax + dx * 0.4, P["Ey"])
        J[f"hand_{s}"] = (ax + dx, P["Wy"])
        J[f"leg_upper_{s}"] = (lx, P["Hy"])
        J[f"leg_lower_{s}"] = (lx + (2 if v == "side" else 0), P["Ky"])
        J[f"foot_{s}"] = (lx, P["Ay"])
    return J


def rag(a, b, n, out, hang=0.0):
    """Ragged fur edge from a to b: n locks, tips pushed by ``out`` (dx, dy) and hanging ``hang`` px down."""
    pts = [list(a)]
    for i in range(n):
        p, q = [[a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n] for k in (i, i + 1)]
        t = 0.5 + 0.3 * max(-1.0, min(1.0, (q[1] - p[1]) / (math.hypot(q[0] - p[0], q[1] - p[1]) or 1)))
        pts += [[p[0] + (q[0] - p[0]) * t + out[0], p[1] + (q[1] - p[1]) * t + out[1] + hang], q]
    return pts


def chamfer(pts, c):
    out = []
    for i, p in enumerate(pts):
        for q in (pts[i - 1], pts[(i + 1) % len(pts)]):
            d = math.hypot(q[0] - p[0], q[1] - p[1]) or 1
            k = min(c, d * 0.3) / d
            out.append([p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k])
    return out


class Kit:
    """One style's own construction of each mass."""

    def __init__(self, r, G):
        self.r, self.G, self.P = r, G, G.P


# ── rounded: blobs, pills, fur ends in soft lobes ─────────────────────────

class Rounded(Kit):
    def e(self, x, y, rx, ry, fill, **kw):
        self.r.ellipse(x, y, rx, ry, fill, **kw)

    def lobes(self, x, y, w, rx, ry, fill, n=3):
        for i in range(n):
            t = (i / (n - 1) - 0.5) if n > 1 else 0
            self.e(x + w * t, y - abs(t) * 3, rx, ry, fill, rotate=-t * 24)

    def hips(self, v):
        G, P = self.G, self.P
        self.e(G.o(v), P["Hy"] - 1, G.w(v) * 0.44, 14, "$fur")

    def torso(self, v):
        G, P = self.G, self.P
        S, H, w, o = P["Sy"], P["Hy"], G.w(v), G.o(v)
        self.e(o, (S + H) / 2 + 1, w * 0.5, (H - S) / 2 + 11, "$fur")
        if v == "side":
            self.e(-w * 0.06, S + 5, w * 0.44, 15, "$fur")
        else:
            self.e(o, S + 6, w * 0.52, 14, "$fur")

    def beard_shade(self, v):
        G = self.G
        x = G.hcx(v) - (7 if v == "side" else 0)
        for t in (-0.5, 0, 0.5):
            self.e(x + t * G.rx * 0.95, G.chin + 7 - abs(t) * 6, 8, 7, "$fur.shade", stroke="none")

    def head(self, v):
        G = self.G
        cx, cy, rx, ry = G.hcx(v), G.cy, G.rx, G.ry
        self.e(cx, cy, rx, ry, "$fur")
        if v == "side":
            for x, y, a in ((-0.82, 0.55, 40), (-0.42, 0.88, 20), (0.05, 1.0, 0), (0.5, 0.92, -14)):
                self.e(cx + rx * x, cy + ry * y, rx * 0.26, ry * 0.3, "$fur", rotate=a)
            self.e(cx + rx * 0.52, cy + ry * 0.06, rx * 0.42, ry * 0.56, "$skin", stroke="none")
            return
        f = 0.0 if v == "front" else 0.26
        for x, y, a in ((-0.86, 0.5, 40), (-0.45, 0.9, 20), (0, 1.03, 0), (0.45, 0.9, -20), (0.86, 0.5, -40)):
            self.e(cx + rx * x, cy + ry * y, rx * 0.26, ry * 0.3, "$fur", rotate=a)
        for d in (-1, 1):  # two eye lobes over the muzzle
            self.e(cx + rx * (f + d * 0.28), cy - ry * 0.06, rx * 0.36, ry * 0.4, "$skin", stroke="none")

    def jaw(self, v):
        G = self.G
        cx, cy, rx, ry = G.hcx(v), G.cy, G.rx, G.ry
        f = {"side": 0.76, "front": 0.0, "three_quarter": 0.36}[v]
        self.e(cx + rx * f, cy + ry * 0.42, rx * (0.4 if v == "side" else 0.52), ry * 0.36, "$skin",
               **({} if v == "side" else {"stroke": "none"}))
        self.e(cx + rx * (f + {"side": 0.24, "front": 0, "three_quarter": 0.08}[v]), cy + ry * 0.2, rx * 0.17,
               ry * 0.11, "$nose", stroke="none")

    def mouth(self, v):
        G = self.G
        x, w = {"side": (0.88, 0.2), "front": (0, 0.24), "three_quarter": (0.42, 0.24)}[v]
        self.r.line(G.u(v, [[x - w, 0.48], [x, 0.55], [x + w, 0.48]]), "$eye", 2.8)

    def hair(self, v):
        G = self.G
        cx, cy, rx, ry = G.hcx(v), G.cy, G.rx, G.ry
        b = -0.16 if v == "side" else (-0.06 if v == "three_quarter" else 0)
        for x, y, a in ((-0.3, -0.92, -30), (0.3, -0.92, 30), (0.0, -1.02, 0)):
            self.e(cx + rx * (x + b), cy + ry * y, rx * 0.22, ry * 0.3, "$fur", rotate=a + b * 90)

    def eyes(self, v, closed):
        G, r = self.G, self.r
        er = G.ry * 0.165
        xs = {"side": ((0.6, 1),), "front": ((-0.27, 1), (0.27, 1)), "three_quarter": ((0.03, 0.88), (0.54, 1))}[v]
        for x, k in xs:
            x, y = G.hcx(v) + G.rx * x, G.cy - G.ry * 0.1
            if closed:
                r.line([[x - er * 0.8 * k, y - 0.5], [x, y + 1.5], [x + er * 0.8 * k, y - 0.5]], "$eye", 3)
            else:
                r.ellipse(x, y, er * 0.68 * k, er * k, "$eye", stroke="none")
                r.circle(x + er * 0.2, y - er * 0.38, max(1.8, er * 0.3), "#ffffff", stroke="none")

    def limb(self, seg, v, s, a, b, w0, w1, fill):
        self.r.capsule(a, b, (w0 + w1) / 4, (w0 + w1) / 4, fill)
        if seg.endswith("lower"):
            self.lobes(b[0], b[1], w1 * 0.62, w1 * 0.29, 7.0, fill)

    def hand(self, v, s, x, y, fill):
        w, h = self.P["hand"]
        self.e(x, y + 9, w, h, fill)

    def foot(self, v, s, x, fill):
        fl, fh = self.P["foot"]
        if v == "front":
            self.e(x + 2 * self.G.sg(v, s), -fh, fl * 0.68, fh, fill)
        else:
            self.e(x + (8 if v == "side" else 6), -fh, fl * (1.06 if v == "side" else 0.9), fh, fill)


# ── simple: cut-card blocks, fur ends in a few big straight teeth ─────────

class Simple(Kit):
    HEAD = {
        "side": [[-0.15, -1.0], [0.42, -0.9], [0.82, -0.55], [0.96, -0.2], [0.94, 0.45], [0.86, 0.78], [0.74, 1.2],
                 [0.46, 0.94], [0.22, 1.34], [-0.06, 0.98], [-0.36, 1.26], [-0.56, 0.86], [-1.0, 1.02],
                 [-0.9, 0.5], [-1.22, 0.36], [-0.98, -0.1], [-0.92, -0.55], [-0.6, -0.9]],
        "front": [[0, -1.02], [0.48, -0.9], [0.86, -0.5], [0.96, 0.0], [1.22, 0.42], [0.92, 0.48], [1.02, 0.98],
                  [0.62, 0.86], [0.5, 1.24], [0.24, 1.0], [0, 1.36], [-0.24, 1.0], [-0.5, 1.24], [-0.62, 0.86],
                  [-1.02, 0.98], [-0.92, 0.48], [-1.22, 0.42], [-0.96, 0.0], [-0.86, -0.5], [-0.48, -0.9]],
        "three_quarter": [[0.0, -1.02], [0.5, -0.9], [0.86, -0.5], [0.97, 0.0], [1.1, 0.42], [0.9, 0.5],
                          [0.94, 0.98], [0.66, 0.88], [0.54, 1.26], [0.3, 1.0], [0.06, 1.36], [-0.2, 0.98],
                          [-0.48, 1.24], [-0.62, 0.84], [-1.02, 0.98], [-0.92, 0.46], [-1.22, 0.38],
                          [-0.98, -0.05], [-0.88, -0.52], [-0.5, -0.9]],
    }
    FACE = {
        "side": [[0.3, -0.42], [0.9, -0.42], [0.94, 0.5], [0.5, 0.66], [0.26, 0.3]],
        "front": [[-0.5, -0.46], [-0.1, -0.34], [0.1, -0.34], [0.5, -0.46], [0.68, -0.1], [0.5, 0.4], [0.4, 0.74],
                  [-0.4, 0.74], [-0.5, 0.4], [-0.68, -0.1]],
        "three_quarter": [[-0.22, -0.46], [0.24, -0.34], [0.42, -0.34], [0.76, -0.46], [0.86, -0.1], [0.82, 0.4],
                          [0.72, 0.74], [0.0, 0.74], [-0.14, 0.4], [-0.36, -0.1]],
    }
    CREST = {
        "side": [[-0.85, -0.5], [-1.0, -1.0], [-0.68, -0.98], [-0.56, -1.42], [-0.26, -1.16], [0.0, -1.48],
                 [0.14, -1.1], [0.46, -1.2], [0.5, -0.7]],
        "front": [[-0.64, -0.6], [-0.62, -1.14], [-0.32, -1.04], [-0.2, -1.42], [0.0, -1.16], [0.22, -1.48],
                  [0.34, -1.04], [0.62, -1.14], [0.64, -0.6]],
        "three_quarter": [[-0.7, -0.6], [-0.74, -1.12], [-0.42, -1.04], [-0.28, -1.44], [-0.04, -1.14],
                          [0.2, -1.46], [0.32, -1.04], [0.6, -1.12], [0.6, -0.6]],
    }
    TEETH, HANG = 3, 4.5

    def mass(self, pts, fill, **kw):
        self.r.poly(chamfer(pts, 1.6), fill, **kw)

    def patch(self, pts, fill):
        self.r.poly(chamfer(pts, 1.6), fill, stroke="none")

    def hips(self, v):
        G, P = self.G, self.P
        w, o, H = G.w(v) * 0.86, G.o(v), P["Hy"]
        self.mass([[o - w / 2, H - 12], [o + w / 2, H - 12], [o + w / 2 - 1, H + 5]] +
                  rag((o + w * 0.4, H + 7), (o - w * 0.4, H + 7), 3, (0, 5)) + [[o - w / 2 + 1, H + 5]], "$fur")

    def torso(self, v):
        G, P = self.G, self.P
        S, H, w, o = P["Sy"], P["Hy"], G.w(v), G.o(v)
        h, L = w / 2, H - S
        if v == "side":
            pts = [[-h * 0.5, S - 10], [h * 0.4, S - 8], [h * 0.84, S + 5], [h * 1.0, S + L * 0.45],
                   [h * 1.04, S + L * 0.78], [h * 0.92, H + 5], [-h * 0.86, H + 5]] + \
                rag((-h * 0.96, H - 2), (-h * 1.04, S + 10), 3, (-5, 0), 2) + [[-h * 0.88, S - 1]]
            dark = [[h * 1.02, S + L * 0.55], [h * 1.04, S + L * 0.78], [h * 0.92, H + 4], [-h * 0.3, H + 4]]
        else:
            pts = [[o - h * 0.62, S - 9], [o + h * 0.62, S - 9], [o + h * 0.98, S + 3], [o + h, S + L * 0.45],
                   [o + h * 0.9, H + 5], [o - h * 0.9, H + 5], [o - h, S + L * 0.45], [o - h * 0.98, S + 3]]
            dark = [[o + h * 0.97, S + L * 0.55], [o + h * 0.9, H + 4], [o - h * 0.2, H + 4]]
        self.mass(pts, "$fur")
        self.r.poly(dark, "$fur.shade", stroke="none")

    def beard_shade(self, v):
        self.r.poly(self.G.u(v, {
            "side": [[-0.7, 0.8], [0.6, 0.8], [0.6, 1.3], [0.5, 1.16], [0.26, 1.58], [-0.04, 1.2], [-0.36, 1.48]],
            "front": [[-0.8, 0.8], [0.8, 0.8], [0.56, 1.46], [0.26, 1.24], [0, 1.6], [-0.26, 1.24], [-0.56, 1.46]],
            "three_quarter": [[-0.8, 0.8], [0.8, 0.8], [0.6, 1.48], [0.32, 1.24], [0.06, 1.6], [-0.22, 1.24],
                              [-0.54, 1.46]]}[v]), "$fur.shade", stroke="none")

    def head(self, v):
        G = self.G
        self.mass(G.u(v, self.HEAD[v]), "$fur")
        if v != "side":
            self.r.poly(G.u(v, [[0.95, 0.12], [0.88, 0.5], [0.9, 0.84], [0.62, 0.84], [0.52, 1.1], [0.4, 0.98]]),
                        "$fur.shade", stroke="none")
        self.patch(G.u(v, self.FACE[v]), "$skin")

    def jaw(self, v):
        G = self.G
        if v == "side":
            self.mass(G.u(v, [[0.56, 0.06], [1.02, 0.02], [1.24, 0.3], [1.2, 0.7], [0.94, 0.84], [0.56, 0.78]]),
                      "$skin")
        x = {"side": 1.06, "front": 0, "three_quarter": 0.42}[v]
        self.r.poly(G.u(v, [[x - 0.14, 0.1], [x + 0.14, 0.1], [x + 0.18, 0.32], [x - 0.18, 0.32]]), "$nose",
                    stroke="none")

    def mouth(self, v):
        x, w = {"side": (0.94, 0.2), "front": (0, 0.26), "three_quarter": (0.4, 0.25)}[v]
        self.r.line(self.G.u(v, [[x - w, 0.52], [x + w, 0.52]]), "$eye", 2.6, smooth=False)

    def hair(self, v):
        self.r.poly(self.G.u(v, self.CREST[v]), "$fur")

    def eyes(self, v, closed):
        G, r = self.G, self.r
        er = G.ry * 0.165
        xs = {"side": ((0.68, 1),), "front": ((-0.3, 1), (0.3, 1)), "three_quarter": ((0.06, 0.88), (0.6, 1))}[v]
        for x, k in xs:
            x, y = G.hcx(v) + G.rx * x, G.cy - G.ry * 0.12
            if closed:
                r.line([[x - er * 0.8 * k, y], [x + er * 0.8 * k, y]], "$eye", 2.6, smooth=False)
            else:
                r.ellipse(x, y, er * 0.68 * k, er * k, "$eye", stroke="none")

    def limb(self, seg, v, s, a, b, w0, w1, fill):
        """A block: straight front edge, teeth on the hair side; the lower piece flares into a ragged cuff."""
        d = self.G.out(v, s)
        arm = seg.startswith("arm")
        t, h0, h1 = self.HANG, w0 / 2, w1 / 2
        if seg.endswith("upper"):
            e = w1 * 0.3
            back = rag((a[0] + d * h0, a[1]), (b[0] + d * h1, b[1] + 2), 2, (d * t * 0.8, 0), 1.5) if arm else \
                [[a[0] + d * h0, a[1]], [b[0] + d * h1, b[1] + 2]]
            pts = [[a[0] - d * h0, a[1]], [a[0] - d * h0 * 0.6, a[1] - w0 * 0.42],
                   [a[0] + d * h0 * 0.6, a[1] - w0 * 0.42]] + back + \
                [[b[0] + d * h1 * 0.7, b[1] + e], [b[0] - d * h1 * 0.7, b[1] + e], [b[0] - d * h1, b[1]]]
        else:
            k = 1.12 if arm else 1.2
            pts = [[a[0] - d * h0, a[1]], [a[0] - d * h0 * 0.6, a[1] - w0 * 0.3],
                   [a[0] + d * h0 * 0.6, a[1] - w0 * 0.3]] + \
                rag((a[0] + d * h0, a[1]), (b[0] + d * h1 * k, b[1]), 2, (d * t * 0.8, 0), 1.5) + \
                rag((b[0] + d * h1 * k, b[1]), (b[0] - d * h1 * k, b[1]), self.TEETH, (0, t + 2))[1:]
        self.mass(pts, fill)
        self.shade(seg, v, a, b, h0, h1, d, fill)

    def shade(self, seg, v, a, b, h0, h1, d, fill):
        if seg == "arm_lower" and fill == "$fur" and v == "side":
            self.r.poly([[b[0] + h1 * 0.95, a[1] + 6], [b[0] + h1 * 1.02, b[1] - 0.5], [b[0] - h1 * 0.4, b[1] - 0.5]],
                        "$fur.shade", stroke="none")

    def hand(self, v, s, x, y, fill):
        w, h = self.P["hand"]
        self.mass([[x - w * 0.42, y - 3], [x + w * 0.42, y - 3], [x + w * 0.56, y + h * 0.7], [x + w * 0.3, y + h],
                   [x - w * 0.42, y + h], [x - w * 0.54, y + h * 0.6]], fill)

    def foot(self, v, s, x, fill):
        fl, fh = self.P["foot"]
        lw = self.P["leg"][1]
        if v == "front":
            w = lw * 0.62
            pts = [[x - w * 0.8, -fh - 6], [x + w * 0.8, -fh - 6], [x + w, -fh * 0.5], [x + w, 0], [x - w, 0],
                   [x - w, -fh * 0.5]]
        else:
            e = fl * (0.74 if v == "side" else 0.6)
            pts = [[x - lw * 0.42, -fh - 6], [x + lw * 0.42, -fh - 6], [x + e * 0.66, -fh * 0.95],
                   [x + e, -fh * 0.6], [x + e, 0], [x - lw * 0.52, 0], [x - lw * 0.52, -fh * 0.5]]
        self.mass(pts, fill)


# ── professional: the ape-man's real contour, long hair in many fine locks ──

class Professional(Simple):
    HEAD = {
        "side": [[-0.3, -1.04], [0.2, -0.98], [0.62, -0.72], [0.86, -0.36], [1.02, -0.14], [1.14, 0.1], [1.28, 0.27], [1.22, 0.44],
                 [1.28, 0.6], [1.14, 0.86], [0.92, 0.94], [0.86, 1.16], [0.66, 0.96], [0.52, 1.4], [0.3, 1.1], [0.1, 1.5], [-0.14, 1.12], [-0.4, 1.44],
                 [-0.62, 1.0], [-1.0, 1.22], [-1.02, 0.72], [-1.34, 0.72], [-1.12, 0.3], [-1.12, -0.2],
                 [-0.94, -0.64], [-0.66, -0.94]],
        "front": [[0, -1.06], [0.4, -0.96], [0.76, -0.64], [0.95, -0.2], [1.04, 0.2], [1.3, 0.62], [1.04, 0.62],
                  [1.12, 1.06], [0.8, 0.94], [0.76, 1.32], [0.48, 1.06], [0.36, 1.46], [0.16, 1.16], [0, 1.6],
                  [-0.16, 1.16], [-0.36, 1.46], [-0.48, 1.06], [-0.76, 1.32], [-0.8, 0.94], [-1.12, 1.06],
                  [-1.04, 0.62], [-1.3, 0.62], [-1.04, 0.2], [-0.95, -0.2], [-0.76, -0.64], [-0.4, -0.96]],
        "three_quarter": [[-0.05, -1.06], [0.4, -0.96], [0.78, -0.62], [0.96, -0.2], [0.98, 0.24], [1.12, 0.62],
                          [0.94, 0.66], [0.98, 1.06], [0.76, 0.96], [0.7, 1.34], [0.48, 1.08], [0.36, 1.48],
                          [0.14, 1.16], [-0.02, 1.58], [-0.2, 1.14], [-0.42, 1.44], [-0.56, 1.04], [-0.84, 1.28],
                          [-0.9, 0.86], [-1.24, 0.9], [-1.08, 0.5], [-1.3, 0.34], [-1.06, 0.0], [-1.0, -0.36],
                          [-0.8, -0.72], [-0.45, -0.98]],
    }
    FACE = {
        "side": [[0.2, -0.34], [0.5, -0.46], [0.88, -0.32], [1.02, -0.1], [1.12, 0.1], [1.26, 0.28], [1.2, 0.44],
                 [1.26, 0.6], [1.12, 0.84], [0.8, 0.9], [0.48, 0.72], [0.24, 0.42], [0.12, 0.04]],
        "front": [[-0.56, -0.34], [-0.3, -0.44], [0, -0.32], [0.3, -0.44], [0.56, -0.34], [0.66, 0.0], [0.5, 0.36],
                  [0.46, 0.7], [0.22, 0.86], [-0.22, 0.86], [-0.46, 0.7], [-0.5, 0.36], [-0.66, 0.0]],
        "three_quarter": [[-0.26, -0.34], [0.0, -0.44], [0.34, -0.32], [0.6, -0.44], [0.8, -0.34], [0.88, 0.0],
                          [0.84, 0.4], [0.8, 0.7], [0.58, 0.86], [0.12, 0.86], [-0.1, 0.66], [-0.18, 0.34],
                          [-0.36, 0.0]],
    }
    CREST = {
        "side": [[-0.95, -0.4], [-1.2, -0.76], [-0.88, -0.84], [-0.96, -1.2], [-0.6, -1.12], [-0.5, -1.46],
                 [-0.24, -1.2], [0.02, -1.36], [0.12, -1.06], [0.4, -0.9], [0.3, -0.6]],
        "front": [[-0.66, -0.6], [-0.6, -1.06], [-0.36, -1.04], [-0.26, -1.32], [-0.08, -1.18], [0.06, -1.46],
                  [0.18, -1.16], [0.4, -1.26], [0.42, -1.02], [0.64, -1.0], [0.66, -0.6]],
        "three_quarter": [[-0.74, -0.6], [-0.78, -1.06], [-0.48, -1.04], [-0.4, -1.36], [-0.16, -1.18],
                          [0.0, -1.44], [0.14, -1.14], [0.36, -1.2], [0.42, -0.96], [0.6, -0.6]],
    }
    TEETH, HANG = 4, 4.0

    def mass(self, pts, fill, **kw):
        self.r.poly(fillet(pts, 1.8), fill, smooth=False, **kw)

    def patch(self, pts, fill):
        self.r.poly(pts, fill, smooth=True, stroke="none")

    def hips(self, v):
        G, P = self.G, self.P
        w, o, H = G.w(v) * 0.84, G.o(v), P["Hy"]
        self.r.poly(fillet([[o - w / 2, H - 14], [o + w / 2, H - 14], [o + w / 2, H + 5], [o + w * 0.3, H + 10],
                            [o - w * 0.3, H + 10], [o - w / 2, H + 5]], 4), "$fur", smooth=False)

    def torso(self, v):
        G, P, r = self.G, self.P, self.r
        S, H, w, o = P["Sy"], P["Hy"], G.w(v), G.o(v)
        h, L = w / 2, H - S
        if v == "side":  # hunched shoulders, deep chest, a slight belly
            curve = [[-h * 0.7, S - 7], [-h * 0.2, S - 12], [h * 0.4, S - 9], [h * 0.82, S + 1], [h * 1.02, S + L * 0.26],
                     [h * 0.98, S + L * 0.55], [h * 1.0, S + L * 0.82], [h * 0.9, H + 5], [-h * 0.84, H + 5]]
            back = rag((-h * 0.98, H - 4), (-h * 1.08, S + 8), 5, (-3.4, 0), 1.5)
            r.poly(fillet(curve + back, 2.2), "$fur", smooth=False)
            r.poly([[-h * 0.9, S + L * 0.6], [-h * 0.5, S + L * 0.86], [h * 0.3, H + 1], [-h * 0.2, H + 3.5],
                    [-h * 0.8, H + 3], [-h * 0.92, H - 6]], "$fur.shade", stroke="none", smooth=False)
            r.ellipse(-h * 0.5, S - 4, h * 0.3, 1.8, "$fur.light", rotate=-24, stroke="none")
            return
        nr, fr = (h, h) if v == "front" else (h * 1.04, h * 0.92)
        r.poly(fillet([[o - fr * 0.96, S + 6], [o - fr * 0.8, S - 5], [o - fr * 0.36, S - 11], [o + nr * 0.36, S - 11],
                       [o + nr * 0.8, S - 5], [o + nr * 0.96, S + 6], [o + nr * 0.95, S + L * 0.35],
                       [o + nr * 0.82, S + L * 0.7], [o + nr * 0.84, H + 5], [o - fr * 0.84, H + 5],
                       [o - fr * 0.82, S + L * 0.7], [o - fr * 0.95, S + L * 0.35]], 5), "$fur", smooth=False)
        # a few hanging locks on the chest and belly
        for x, y in ((-0.34, 0.42), (0.3, 0.5), (-0.1, 0.72), (0.42, 0.86), (-0.46, 0.9)):
            x, y = o + x * h, S + L * y
            r.poly([[x - 4.6, y - 3], [x, y + 1.6], [x + 4.6, y - 3], [x + 0.6, y + 6]], "$fur.shade", stroke="none",
                   smooth=False)
        r.ellipse(o - fr * 0.66, S - 2.4, fr * 0.18, 1.7, "$fur.light", rotate=-20, stroke="none")

    def beard_shade(self, v):
        lo = [[x * 0.96, y + 0.24] for x, y in self.HEAD[v] if y > 0.9]
        x1, x0 = lo[0][0], lo[-1][0]
        self.r.poly(self.G.u(v, [[x0, 0.85], [x1, 0.85]] + lo), "$fur.shade", stroke="none", smooth=False)

    def head(self, v):
        G, r = self.G, self.r
        r.poly(fillet(G.u(v, self.HEAD[v]), 1.4), "$fur", smooth=False)
        x, y = {"side": (-0.35, -0.66), "front": (-0.42, -0.66), "three_quarter": (-0.4, -0.66)}[v]
        r.ellipse(G.hcx(v) + G.rx * x, G.cy + G.ry * y, G.rx * 0.3, G.ry * 0.1, "$fur.light", rotate=-32,
                  stroke="none")
        r.poly(G.u(v, self.FACE[v]), "$skin", smooth=True)

    def jaw(self, v):
        G, r = self.G, self.r
        if v == "side":
            r.poly(G.u(v, [[1.0, 0.14], [1.18, 0.16], [1.23, 0.28], [1.12, 0.36], [0.98, 0.32]]), "$nose",
                   smooth=True, stroke="none")
            return
        x = 0.0 if v == "front" else 0.4
        r.poly(G.u(v, [[x - 0.12, 0.12], [x + 0.12, 0.12], [x + 0.21, 0.28], [x + 0.1, 0.37], [x - 0.1, 0.37],
                       [x - 0.21, 0.28]]), "$nose", smooth=True, stroke="none")

    def mouth(self, v):
        x, w = {"side": (0.96, 0.22), "front": (0, 0.27), "three_quarter": (0.4, 0.26)}[v]
        self.r.line(self.G.u(v, [[x - w, 0.62], [x, 0.59], [x + w, 0.61]]), "$eye", 1.5)

    def eyes(self, v, closed):
        G, r = self.G, self.r
        er = G.ry * 0.15
        xs = {"side": ((0.62, 1),), "front": ((-0.29, 1), (0.29, 1)), "three_quarter": ((0.08, 0.9), (0.6, 1))}[v]
        for x, k in xs:
            x, y = G.hcx(v) + G.rx * x, G.cy - G.ry * 0.1
            if closed:
                r.line([[x - er * k, y - 0.3], [x, y + 0.5], [x + er * k, y - 0.3]], "$eye", 1.5)
            else:
                r.ellipse(x, y, er * 0.8 * k, er * k, "$eye", stroke="none")
                r.circle(x + er * 0.25, y - er * 0.35, 1.12, "#ffffff", stroke="none")

    def shade(self, seg, v, a, b, h0, h1, d, fill):
        """A thin crease down the arm's inner / front edge and the calf, so the merged limb still reads."""
        if fill != "$fur" or seg == "leg_upper":
            return
        i = -d
        x0, x1 = a[0] + i * h0, b[0] + i * h1
        y0, y1 = a[1] + (4 if seg == "arm_upper" else 1), b[1] - 1
        self.r.poly([[x0 - i * 0.8, y0], [x1 - i * 0.8, y1], [x1 - i * 3.4, y1 + 3], [x0 - i * 3.0, y0 + 4]],
                    "$fur.shade", stroke="none", smooth=False)

    def hand(self, v, s, x, y, fill):
        w, h = self.P["hand"]
        t = self.G.sg(v, s) * -1 if v == "front" else 1  # the thumb: towards the body / forward
        self.r.poly([[x - w * 0.42, y - 2], [x + w * 0.42, y - 2], [x + w * 0.52, y + h * 0.5],
                     [x + w * 0.36, y + h * 0.94], [x, y + h], [x - w * 0.38, y + h * 0.92],
                     [x - w * 0.52, y + h * 0.5]], fill, smooth=True)
        self.r.poly([[x + t * w * 0.2, y + 2], [x + t * w * 0.72, y + h * 0.34], [x + t * w * 0.78, y + h * 0.62],
                     [x + t * w * 0.54, y + h * 0.62], [x + t * w * 0.2, y + h * 0.5]], fill, smooth=True)

    def foot(self, v, s, x, fill):
        fl, fh = self.P["foot"]
        lw = self.P["leg"][1]
        r = self.r
        if v == "front":
            w = lw * 0.57
            pts = [[x - w * 0.7, -fh - 5], [x + w * 0.7, -fh - 5], [x + w, -fh * 0.5], [x + w * 1.04, 0],
                   [x - w * 1.04, 0], [x - w, -fh * 0.5]]
            toes = [x + w * k for k in (-0.5, 0.0, 0.5)]
        else:
            e = fl * (0.76 if v == "side" else 0.62)
            pts = [[x - lw * 0.44, -fh - 5], [x + lw * 0.44, -fh - 5], [x + e * 0.62, -fh * 0.78],
                   [x + e, -fh * 0.56], [x + e + 1, 0], [x - lw * 0.5, 0], [x - lw * 0.56, -fh * 0.5]]
            toes = [x + e * 0.62, x + e * 0.84] if v == "side" else [x + e * 0.36, x + e * 0.62, x + e * 0.86]
        r.poly(fillet(pts, 2.4), fill, smooth=False)
        if not fill.endswith("shade"):  # toe gaps
            for tx in toes:
                r.poly([[tx - 1.1, -0.8], [tx - 0.9, -fh * 0.42], [tx + 0.9, -fh * 0.42], [tx + 1.1, -0.8]],
                       "$skin.shade", stroke="none", smooth=False)


KITS = {"rounded": Rounded, "simple": Simple, "professional": Professional}


# ── one pass over parts x views ───────────────────────────────────────────

def build_body(r, kit, G, J):
    P = G.P

    def part(pid):
        return r.part(pid, [round(c, 3) for c in J[pid]], parent=SKELETON[pid][0], std=pid, z=SKELETON[pid][1])

    def each(pid, draw, base=""):
        for v in ALL:
            r.draw((base if v == "side" else f"{base}@{v}" if base else v) or None)
            draw(v)
        r.draw()

    def torso(v):
        kit.torso(v)
        kit.beard_shade(v)
    for pid, draw in (("hips", kit.hips), ("spine", torso), ("neck", lambda v: None), ("head", kit.head),
                      ("hair", kit.hair), ("jaw", kit.jaw), ("mouth", kit.mouth)):
        part(pid)
        each(pid, draw)
    part("eye_r")
    each("eye_r", lambda v: kit.eyes(v, False))
    each("eye_r", lambda v: kit.eyes(v, True), "closed")
    JV = {v: joints(P, G, v) for v in ALL}
    for s in ("l", "r"):
        def tone(slot, v):
            return f"${slot}.shade" if s == "l" and v != "front" else f"${slot}"
        r.part(f"raise_{s}", [round(c, 3) for c in J[f"raise_{s}"]], parent="spine", z=SKELETON[f"raise_{s}"][1])
        for limb, end, key in (("arm", "hand", "arm"), ("leg", "foot", "leg")):
            w0, w1 = P[key]
            wm = (w0 + w1) / 2
            for seg, nxt, wa, wb in (("upper", f"{limb}_lower", w0, wm), ("lower", end, wm, w1)):
                pid = f"{limb}_{seg}_{s}"
                part(pid)
                each(pid, lambda v: kit.limb(f"{limb}_{seg}", v, s, JV[v][pid], JV[v][f"{nxt}_{s}"], wa, wb,
                                             tone("fur", v)))
            part(f"{end}_{s}")
            if end == "hand":
                each(f"hand_{s}", lambda v: kit.hand(v, s, *JV[v][f"hand_{s}"], tone("skin", v)))
            else:
                each(f"foot_{s}", lambda v: kit.foot(v, s, JV[v][f"foot_{s}"][0], tone("skin", v)))
    r.draw()
    for v in VIEWS:
        pose = {}
        for pid, spec in SKELETON.items():
            z = spec[2 if v == "front" else 3]
            pose[pid] = {**({} if pid.startswith("raise") else {"swap": v}), **({"z": z} if z != spec[1] else {})}
            if VIEW_ROT[v].get(pid):
                pose[pid]["rotate"] = VIEW_ROT[v][pid]
            if pid not in ("hips", "spine", "eye_r", "mouth"):
                pose[pid]["joint_x"] = round(JV[v][pid][0], 2)
        r.view(v, pose)


def roar(r):
    """Both arms thrown up (side view: out in front, the face stays clear), mouth open; plain = at rest."""
    for v, (near, far) in {"side": (-84, -108), "front": (134, -134), "three_quarter": (-134, 134)}.items():
        at = "" if v == "side" else f"@{v}"
        r.state("plain" + at, {"raise_r": 0, "raise_l": 0, "mouth": {"swap": "plain"}})
        r.state("roar" + at, {"raise_r": near, "raise_l": far, "mouth": {"swap": "open"}})


def build(style: str) -> Rig:
    import _faces
    G = Geo(dict(PROPS[style]))
    r = Rig("Hairy creature", "biped", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    build_body(r, KITS[style](r, G), G, joints(G.P, G))
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "jaw"] + \
        ([] if style == "rounded" else ["arm_upper_r", "arm_upper_l"])
    c = COLOURS[style]
    r.variant("colour", "brown", colours={"fur": c["fur"], "line": c["line"]})
    for name, (fur, line) in COATS[style].items():
        r.variant("colour", name, colours={"fur": fur, "line": line})
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} hairy creature (bigfoot): a tall ape-man in shaggy brown fur with a bare face, "
                             "hands and big bare feet; side view facing right, three-quarter and front views; walks "
                             "upright; state roar (both arms up, mouth open; plain = at rest); variant colour (brown / "
                             "white = a yeti / black / red).")
    r = _faces.add(r, style)
    roar(r)
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I2", "hairy_creature"))
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    bad = 0
    for name in a.style or list(KITS):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"hairy_creature-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
