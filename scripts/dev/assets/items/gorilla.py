#!/usr/bin/env python3
"""Gorilla in every style (rounded, simple, professional) from one shared structure, built from the asset
prompt (resources/manual/Agent/Guides/Making assets.md).

    python scripts/dev/assets/items/gorilla.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/gorilla.py --style simple --save  # check, save when the self-check is clear

Biped, plan upright (walks upright like the person): the person's joint names and parents, so every biped clip
(walk, wave, talk, jump) plays on it. Standing gorilla: a huge barrel chest and high hunched shoulders, the head
low and forward with a crest, long arms (knuckles by the knees), short bowed legs, a bare grey face, chest
patch, hands and feet. Views side (drawn), three_quarter, front.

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

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="gorilla", name="gorilla", emoji="1F98D", group="animals_nature", subgroup="animal-mammal",
            tags=["gorilla", "ape", "primate", "animal", "mammal", "jungle"], kind="creature", template="biped",
            plan="upright", drawn="side", main="fur", tier=1, size_cm=165)

VIEWS = ("front", "three_quarter")
ALL = ("side",) + VIEWS

SKELETON = {
    "hips": (None, 0, 0, 0), "spine": ("hips", 5, 5, 5), "neck": ("spine", 4, 4, 4), "head": ("neck", 6, 6, 6),
    "ear_l": ("head", 5, 5, 5), "ear_r": ("head", 7, 5, 5),
    "eye_r": ("head", 9, 9, 9),
    "arm_upper_l": ("spine", -20, 20, -20), "arm_lower_l": ("arm_upper_l", -19, 21, -19),
    "hand_l": ("arm_lower_l", -18, 22, -18),
    "arm_upper_r": ("spine", 20, 20, 20), "arm_lower_r": ("arm_upper_r", 21, 21, 21),
    "hand_r": ("arm_lower_r", 22, 22, 22),
    "leg_upper_l": ("hips", -15, 2, -15), "leg_lower_l": ("leg_upper_l", -14, 3, -14),
    "foot_l": ("leg_lower_l", -13, 4, -13),
    "leg_upper_r": ("hips", 2, 2, 2), "leg_lower_r": ("leg_upper_r", 3, 3, 3), "foot_r": ("leg_lower_r", 4, 4, 4),
}

PROPS = {
    "rounded": dict(top=140, hd=52, Sy=-84, Hy=-44, Ky=-24, Ay=-9, Ey=-57, Wy=-31, tw=56, fw=76,
                    arm=(19, 17), leg=(20, 19), foot=(15, 8), hand=(19, 16), fwd=14, arm_out=5, mirror=True),
    "simple": dict(top=150, hd=44, Sy=-100, Hy=-54, Ky=-30, Ay=-9, Ey=-73, Wy=-46, tw=58, fw=76,
                   arm=(19, 15), leg=(21, 17), foot=(24, 10), hand=(17, 15), fwd=14),
    "professional": dict(top=165, hd=31, Sy=-128, Hy=-72, Ky=-38, Ay=-8, Ey=-97, Wy=-62, tw=62, fw=80,
                         arm=(19, 12), leg=(22, 15), foot=(28, 9), hand=(14, 14), fwd=17),
}

COLOURS = {
    "rounded": {"fur": "#575c68", "skin": "#c2b2a2", "hand": "#9f8f80", "eye": "#221c18", "nose": "#3a3432", "line": "#1d2027"},
    "simple": {"fur": "#53585f", "skin": "#b5a698", "hand": "#93857a", "eye": "#221c18", "nose": "#3a3432", "line": "#1b1e24"},
    "professional": {"fur": "#2f3238", "skin": "#857a72", "hand": "#6c625b", "eye": "#1d1714", "nose": "#2b2624", "line": "#15171b"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
# the idle's arm spread cancelled in facing views (arms hang straight)
VIEW_ROT = {"front": {"arm_upper_r": 4, "arm_lower_r": 12, "arm_upper_l": -5, "arm_lower_l": 8},
            "three_quarter": {"arm_upper_r": 4, "arm_lower_r": 8}}


# ── shared structure ──────────────────────────────────────────────────────

class Geo:
    """Where each view draws the masses and the limb pivots (same numbers for every construction)."""

    def __init__(self, P):
        self.P = P
        hd = P["hd"]
        self.ry = hd / 2
        self.rx = hd * 0.5
        self.cy = -P["top"] + self.ry
        self.chin = self.cy + self.ry

    def sg(self, v, s):
        """+1 near side / -1 far side; the front view draws the near limbs on the viewer's left (every style's
        pose_gain wave rows are set for that, as on rounded/person)."""
        k = 1 if s == "r" else -1
        return -k if v == "front" else k

    def w(self, v):
        P = self.P
        return {"side": P["tw"], "front": P["fw"], "three_quarter": (P["tw"] + P["fw"]) / 2}[v]

    def o(self, v):
        return {"side": 0.0, "front": 0.0, "three_quarter": 2.0}[v]

    def hcx(self, v):
        return {"side": self.P["fwd"], "front": 0.0, "three_quarter": self.P["fwd"] * 0.3}[v]

    def face(self, v):
        return {"side": 1.0, "front": 0.0, "three_quarter": 0.45}[v]

    def arm_x(self, v, s):
        P, w = self.P, self.w(v)
        if v == "side":
            return P["tw"] * 0.14 + (0 if s == "r" else -3)
        if v == "front":
            return (w / 2 - P["arm"][0] * 0.25 + P.get("arm_out", 0)) * self.sg(v, s)
        return self.o(v) + (w / 2 * 0.96 if s == "r" else -w / 2 * 0.7)

    def hand_dx(self, v, s):  # hands hang a little out / forward of the shoulder
        if v == "side":
            return 4.0
        if v == "front":
            return 3.0 * self.sg(v, s)
        return 3.0 if s == "r" else 1.0

    def leg_x(self, v, s):
        P, w = self.P, self.w(v)
        if v == "side":
            return -2 if s == "r" else -6
        if v == "front":
            return w * 0.2 * self.sg(v, s)
        return self.o(v) + (w * 0.19 if s == "r" else -w * 0.13)

    def knee_dx(self, v, s):
        if v == "side":
            return 3.0
        if v == "front":
            return 3.5 * self.sg(v, s)
        return 3.0 if s == "r" else -2.0


def joints(P, G):
    v = "side"
    J = {"hips": (0, P["Hy"]), "spine": (0, P["Hy"] - 5), "neck": (G.hcx(v) - 4, G.chin + 2),
         "head": (G.hcx(v) - 4, G.chin), "eye_r": (G.hcx(v) + G.rx * 0.45, G.cy),
         "ear_r": (G.hcx(v) - G.rx * 0.2, G.cy), "ear_l": (G.hcx(v) - G.rx * 0.25, G.cy)}
    for s in ("l", "r"):
        ax, lx = G.arm_x(v, s), G.leg_x(v, s)
        dx = G.hand_dx(v, s)
        J[f"arm_upper_{s}"] = (ax, P["Sy"] + 5)
        J[f"arm_lower_{s}"] = (ax + dx * 0.5, P["Ey"])
        J[f"hand_{s}"] = (ax + dx, P["Wy"])
        J[f"leg_upper_{s}"] = (lx, P["Hy"])
        J[f"leg_lower_{s}"] = (lx + G.knee_dx(v, s), P["Ky"])
        J[f"foot_{s}"] = (lx, P["Ay"])
    return J


def view_joints(G, v):
    out = {}
    P = G.P
    for s in ("l", "r"):
        ax, dx = G.arm_x(v, s), G.hand_dx(v, s)
        out[f"arm_upper_{s}"] = ax
        out[f"arm_lower_{s}"] = ax + dx * 0.5
        out[f"hand_{s}"] = ax + dx
        lx = G.leg_x(v, s)
        out[f"leg_upper_{s}"] = lx
        out[f"leg_lower_{s}"] = lx + G.knee_dx(v, s)
        out[f"foot_{s}"] = lx
    out["neck"] = out["head"] = G.hcx(v)
    return out


def part(r, J, pid):
    parent, z = SKELETON[pid][0], SKELETON[pid][1]
    return r.part(pid, [round(J[pid][0], 3), round(J[pid][1], 3)], parent=parent, std=pid, z=z)


def into(r, v, name=""):
    """Select the drawing for view v (side = the main drawing / name, else name@view or the view's own)."""
    if v == "side":
        return r.draw(name or None)
    return r.draw(f"{name}@{v}" if name else v)


def set_views(r, G, style):
    for v in VIEWS:
        col = 2 if v == "front" else 3
        jx = view_joints(G, v)
        pose = {}
        for p in r.data["parts"]:
            if v in (p.get("swaps") or {}):
                z = SKELETON[p["id"]][col]
                pose[p["id"]] = {"swap": v, **({"z": z} if z != SKELETON[p["id"]][1] else {})}
                rot = VIEW_ROT[v].get(p["id"], 0)
                if rot:
                    pose[p["id"]]["rotate"] = rot
                if p["id"] in jx:
                    pose[p["id"]]["joint_x"] = round(jx[p["id"]], 2)
        r.view(v, pose)


def ell(cx, cy, rx, ry, n=12, a0=0.0, rot=0.0):
    out = []
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    for i in range(n):
        a = math.radians(a0 + 360 * i / n)
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append([cx + x * c - y * s, cy + x * s + y * c])
    return out


def chamfer(pts, c):
    out = []
    for i, p in enumerate(pts):
        for q in (pts[i - 1], pts[(i + 1) % len(pts)]):
            d = math.hypot(q[0] - p[0], q[1] - p[1]) or 1
            k = min(c, d * 0.3) / d
            out.append([p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k])
    return out


def taper(a, b, w0, w1, ext0=0.35, ext1=0.3):
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy) or 1
    ux, uy, nx, ny = dx / ln, dy / ln, -dy / ln, dx / ln
    a2 = (a[0] - ux * w0 * ext0, a[1] - uy * w0 * ext0)
    b2 = (b[0] + ux * w1 * ext1, b[1] + uy * w1 * ext1)
    return [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2],
            [b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]


# ── the body: one pass over parts x views; each style's own construction in its kit ───

class Kit:
    """A style's way of building each mass (subclassed per style)."""
    style = ""

    def __init__(self, r, G):
        self.r, self.G, self.P = r, G, G.P

    def fill(self, slot, far, v):
        return f"${slot}.shade" if (far and v != "front") else f"${slot}"


def build_body(r, kit, G, J):
    P = G.P
    part(r, J, "hips")
    for v in ALL:
        into(r, v)
        kit.hips(v)
    part(r, J, "spine")
    for v in ALL:
        into(r, v)
        kit.torso(v)
    part(r, J, "neck")
    for v in ALL:
        into(r, v)
    r.draw()
    part(r, J, "head")
    for v in ALL:
        into(r, v)
        kit.head(v)
    r.draw()
    for s in ("l", "r"):
        part(r, J, f"ear_{s}")
        for v in ALL:
            into(r, v)
            kit.ear(v, s)
        r.draw()
    part(r, J, "eye_r")
    for v in ALL:
        into(r, v)
        kit.eyes(v, False)
        into(r, v, "closed")
        kit.eyes(v, True)
    r.draw()
    for s in ("l", "r"):
        far = s == "l"
        aw = P["arm"]
        for seg, a, b, w in (("arm_upper", P["Sy"] + 5, P["Ey"], (aw[0], (aw[0] + aw[1]) / 2)),
                             ("arm_lower", P["Ey"], P["Wy"], ((aw[0] + aw[1]) / 2, aw[1]))):
            part(r, J, f"{seg}_{s}")
            for v in ALL:
                into(r, v)
                ax, dx = G.arm_x(v, s), G.hand_dx(v, s)
                x0 = ax + (dx * 0.5 if seg == "arm_lower" else 0)
                x1 = ax + (dx * 0.5 if seg == "arm_upper" else dx)
                kit.v = v
                kit.limb((x0, a), (x1, b), w[0], w[1], kit.fill("fur", far, v), seg)
        part(r, J, f"hand_{s}")
        for v in ALL:
            into(r, v)
            kit.hand(v, s, G.arm_x(v, s) + G.hand_dx(v, s), P["Wy"], kit.fill("hand", far, v))
        lw = P["leg"]
        for seg, w in (("leg_upper", (lw[0], (lw[0] + lw[1]) / 2)), ("leg_lower", ((lw[0] + lw[1]) / 2, lw[1]))):
            part(r, J, f"{seg}_{s}")
            for v in ALL:
                into(r, v)
                lx, kx = G.leg_x(v, s), G.leg_x(v, s) + G.knee_dx(v, s)
                a, b = ((lx, P["Hy"]), (kx, P["Ky"])) if seg == "leg_upper" else ((kx, P["Ky"]), (lx, P["Ay"]))
                kit.limb(a, b, w[0], w[1], kit.fill("fur", far, v), seg)
        part(r, J, f"foot_{s}")
        for v in ALL:
            into(r, v)
            kit.foot(v, s, G.leg_x(v, s), kit.fill("hand", far, v))
    r.draw()


class Rounded(Kit):
    style = "rounded"

    def limb(self, a, b, w0, w1, fill, seg):
        rr = (w0 + w1) / 4
        self.r.capsule(a, b, rr, rr, fill)

    def hips(self, v):
        G, P = self.G, self.P
        w = G.w(v)
        self.r.ellipse(G.o(v) + (2 if v == "side" else 0), P["Hy"] - 4, w * 0.4, 16, "$fur")

    def torso(self, v):
        G, P, r = self.G, self.P, self.r
        S, H, w, o = P["Sy"], P["Hy"], G.w(v), G.o(v)
        cy, ry = (S + H) / 2 - 3, (H - S) / 2 + 12
        if v == "side":
            r.ellipse(2, cy, w * 0.5, ry, "$fur", rotate=-8)
            r.ellipse(-4, S - 2, w * 0.38, 16, "$fur")
            r.ellipse(w * 0.3, cy + 4, 8, ry * 0.5, "$skin", rotate=-8, stroke="none")
        else:
            r.ellipse(o, cy + 2, w * 0.43, ry, "$fur")
            r.ellipse(o, S + 2, w * 0.52, 17, "$fur")
            r.ellipse(o + (0 if v == "front" else 4), S + 22, w * (0.25 if v == "front" else 0.22), 13, "$skin",
                      stroke="none")

    def head(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        r.ellipse(cx, cy + 1, rx * 0.96, ry * 0.94, "$fur")
        r.ellipse(cx - rx * 0.25 * f, cy - ry * 0.7, rx * 0.48, ry * 0.42, "$fur",
                  rotate=-20 * f)
        mx = cx + rx * 0.5 * f
        r.ellipse(mx, cy + ry * 0.42, rx * (0.58 - 0.16 * f), ry * 0.36, "$skin")
        r.ellipse(cx + rx * 0.34 * f, cy + ry * 0.04, rx * (0.62 - 0.26 * f), ry * 0.42, "$skin",
                  stroke="none")
        r.ellipse(cx + rx * 0.36 * f, cy - ry * 0.3, rx * (0.7 - 0.3 * f), ry * 0.14, "$fur",
                  stroke="none")
        for d in ((-1, 1) if f < 1 else (1,)):
            nx = mx + rx * (0.12 * d * (1 - f) + 0.28 * f)
            r.ellipse(nx, cy + ry * 0.3, rx * 0.09, ry * 0.07, "$nose", stroke="none")
        my = cy + ry * 0.58
        r.line([[mx - rx * 0.26, my], [mx + rx * 0.02, my + ry * 0.05], [mx + rx * 0.3, my]], "$line", 2.6)

    def ear(self, v, s):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        if v == "side":
            if s == "r":
                r.ellipse(cx - rx * 0.22, cy + ry * 0.06, rx * 0.17, ry * 0.2, "$skin", stroke="none")
            return
        d = 1 if s == "r" else -1
        x = cx + d * rx * (0.98 if v == "front" else (0.9 if s == "r" else 0.86)) + rx * 0.1 * f
        r.ellipse(x, cy + ry * 0.05, rx * 0.2, ry * 0.22, "$skin")

    def eyes(self, v, closed):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        xs = [cx + rx * 0.5] if v == "side" else [cx + rx * (0.32 * f + d) for d in (-0.26, 0.26)]
        er = ry * 0.17
        for i, x in enumerate(xs):
            k = 1.0 if (v != "three_quarter" or i == 1) else 0.85
            if closed:
                r.line([[x - er * 0.8 * k, cy - ry * 0.12], [x, cy - ry * 0.04], [x + er * 0.8 * k, cy - ry * 0.12]],
                       "$eye", 3)
            else:
                r.ellipse(x, cy - ry * 0.1, er * 0.62 * k, er * k, "$eye", stroke="none")
                r.circle(x + er * 0.2, cy - ry * 0.1 - er * 0.4, max(1.9, er * 0.3), "#ffffff", stroke="none")

    def hand(self, v, s, x, y, fill):
        P, r = self.P, self.r
        hw, hh = P["hand"]
        dx = 2 if v != "front" else self.G.sg(v, s)
        r.ellipse(x + dx, y + hh * 0.42, hw * 0.55, hh * 0.55, fill)

    def foot(self, v, s, x, fill):
        P, r = self.P, self.r
        fl, fh = P["foot"]
        if v == "side":
            r.ellipse(x + fl * 0.45, -fh * 0.55, fl, fh * 0.6, fill)
        elif v == "front":
            r.ellipse(x + 3 * self.G.sg(v, s), -fh * 0.55, fl * 0.72, fh * 0.6, fill)
        else:
            r.ellipse(x + fl * 0.25, -fh * 0.55, fl * 0.82, fh * 0.6, fill)


class Simple(Kit):
    style = "simple"

    def limb(self, a, b, w0, w1, fill, seg):
        self.r.poly(chamfer(taper(a, b, w0, w1), 2.6), fill)

    def chord(self, pts, a, b):
        _lit, dark = chord_split(pts, a, b, least=5)
        if dark:
            self.r.poly(dark, "$fur.shade", stroke="none")

    def hips(self, v):
        G, P = self.G, self.P
        w, o = G.w(v) * 0.82, G.o(v)
        H = P["Hy"]
        pts = [[o - w / 2, H - 14], [o + w / 2, H - 14], [o + w / 2 - 2, H + 6], [o + w * 0.3, H + 10],
               [o - w * 0.3, H + 10], [o - w / 2 + 2, H + 6]]
        self.r.poly(chamfer(pts, 2.2), "$fur")

    def torso(self, v):
        G, P, r = self.G, self.P, self.r
        S, H, w, o = P["Sy"], P["Hy"], G.w(v), G.o(v)
        h = w / 2
        if v == "side":
            pts = [[-h * 0.95, S + 14], [-h * 0.62, S - 10], [-h * 0.05, S - 16], [h * 0.55, S - 8],
                   [h * 0.98, S + 12], [h * 1.02, S + (H - S) * 0.62], [h * 0.78, H + 2], [-h * 0.5, H + 4],
                   [-h * 0.98, S + (H - S) * 0.6]]
            body = chamfer(pts, 2.4)
            r.poly(body, "$fur")
            self.chord(body, (-h * 0.2, H + 10), (h * 1.3, S + (H - S) * 0.35))
            r.poly([[h * 0.62, S + 10], [h * 0.9, S + 14], [h * 0.92, S + 34], [h * 0.66, S + 30]], "$skin",
                   stroke="none")
        else:
            nr, fr = (h, h) if v == "front" else (h * 1.08, h * 0.88)
            pts = [[o - fr, S + 6], [o - fr * 0.7, S - 10], [o, S - 14], [o + nr * 0.7, S - 10], [o + nr, S + 6],
                   [o + nr * 0.92, S + (H - S) * 0.6], [o + nr * 0.6, H + 4], [o - fr * 0.6, H + 4],
                   [o - fr * 0.92, S + (H - S) * 0.6]]
            body = chamfer(pts, 2.4)
            r.poly(body, "$fur")
            self.chord(body, (o - fr * 0.2, H + 10), (o + nr * 1.3, S + (H - S) * 0.4))
            sk = o + (0 if v == "front" else 4)
            cw = w * (0.26 if v == "front" else 0.23)
            r.poly([[sk - cw, S + 9], [sk + cw, S + 9], [sk + cw * 0.95, S + 22], [sk + cw * 0.4, S + 31],
                    [sk - cw * 0.4, S + 31], [sk - cw * 0.95, S + 22]], "$skin", stroke="none")

    def head(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        pk = cx - rx * 0.3 * f
        pts = [[pk, cy - ry * 1.05], [cx + rx * 0.45, cy - ry * 0.8], [cx + rx * 0.95, cy - ry * 0.25],
               [cx + rx * (0.98 + 0.12 * f), cy + ry * 0.4], [cx + rx * (0.62 + 0.2 * f), cy + ry * 0.92],
               [cx - rx * (0.62 - 0.3 * f), cy + ry * 0.92], [cx - rx * 0.98, cy + ry * 0.35],
               [cx - rx * 0.92, cy - ry * 0.3], [cx - rx * 0.5, cy - ry * 0.82]]
        skull = chamfer(pts, 2.2)
        r.poly(skull, "$fur")
        self.chord(skull, (cx - rx * 0.4, cy + ry * 1.4), (cx + rx * 1.4, cy - ry * 0.2))
        fx = cx + rx * 0.46 * f
        fw = rx * (0.6 - 0.24 * f)
        r.poly([[fx - fw * 0.8, cy - ry * 0.22], [fx + fw * 0.8, cy - ry * 0.22], [fx + fw * 0.95, cy + ry * 0.12],
                [fx + fw * 1.1, cy + ry * 0.5], [fx + fw * 0.75, cy + ry * 0.84], [fx - fw * 0.75, cy + ry * 0.84],
                [fx - fw * 1.1, cy + ry * 0.5], [fx - fw * 0.95, cy + ry * 0.12]],
               "$skin", stroke="none")
        r.poly([[fx - fw * 1.05, cy - ry * 0.42], [fx + fw * 1.05, cy - ry * 0.42], [fx + fw * 0.85, cy - ry * 0.2],
                [fx - fw * 0.85, cy - ry * 0.2]], "$fur.shade", stroke="none")
        mx = cx + rx * 0.5 * f
        nx = mx + rx * 0.34 * f
        nw = rx * (0.26 - 0.12 * f)
        r.poly([[nx - nw * 0.4, cy + ry * 0.14], [nx + nw * 0.4, cy + ry * 0.14], [nx + nw, cy + ry * 0.34],
                [nx + nw * 0.7, cy + ry * 0.42], [nx - nw * 0.7, cy + ry * 0.42], [nx - nw, cy + ry * 0.34]],
               "$nose", stroke="none")
        my = cy + ry * 0.6
        r.line([[mx - rx * 0.28, my], [mx + rx * 0.3, my]], "$line", 2.4, smooth=False)

    def ear(self, v, s):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        if v == "side":
            if s == "r":
                x = cx - rx * 0.25
                r.poly([[x - 3, cy - 5], [x + 3, cy - 4], [x + 3.5, cy + 5], [x - 2, cy + 6]], "$fur.shade",
                       stroke="none")
            return
        d = 1 if s == "r" else -1
        x = cx + d * rx * (0.98 if v == "front" else 0.88) + rx * 0.1 * f
        r.poly(chamfer([[x - 5, cy - 5], [x + 5, cy - 5], [x + 5, cy + 7], [x - 5, cy + 7]], 2), "$skin")

    def eyes(self, v, closed):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        xs = [cx + rx * 0.52] if v == "side" else [cx + rx * (0.34 * f + d) for d in (-0.27, 0.27)]
        er = ry * 0.14
        for i, x in enumerate(xs):
            k = 1.0 if (v != "three_quarter" or i == 1) else 0.85
            if closed:
                r.line([[x - er * 0.9 * k, cy - ry * 0.06], [x + er * 0.9 * k, cy - ry * 0.06]], "$eye", 2.6,
                       smooth=False)
            else:
                r.ellipse(x, cy - ry * 0.06, er * 0.7 * k, er * k, "$eye", stroke="none")

    def hand(self, v, s, x, y, fill):
        P, r = self.P, self.r
        hw, hh = P["hand"]
        dx = 1.5 if v != "front" else 0
        r.poly(chamfer([[x - hw / 2 + dx, y - 2], [x + hw / 2 + dx, y - 2], [x + hw / 2 + dx + 1, y + hh - 3],
                        [x + hw * 0.3 + dx, y + hh], [x - hw / 2 + dx, y + hh]], 2.2), fill)

    def foot(self, v, s, x, fill):
        P, r = self.P, self.r
        fl, fh = P["foot"]
        lw = P["leg"][1]
        if v == "side":
            pts = [[x - lw / 2, -fh - 2], [x + lw / 2, -fh - 2], [x + fl - lw / 2 + 2, -fh * 0.5],
                   [x + fl - lw / 2 + 2, 0], [x - lw / 2 - 1, 0]]
        elif v == "front":
            fw = lw + 6
            sx = 2 if s == "r" else -2
            pts = [[x - fw / 2 + sx, -fh - 1], [x + fw / 2 + sx, -fh - 1], [x + fw / 2 + sx + 1, 0],
                   [x - fw / 2 + sx - 1, 0]]
        else:
            fw = lw + 3
            pts = [[x - fw / 2, -fh - 1], [x + fw / 2, -fh - 1], [x + fw / 2 + fl * 0.3, -fh * 0.4],
                   [x + fw / 2 + fl * 0.3, 0], [x - fw / 2 - 1, 0]]
        r.poly(chamfer(pts, 2.2), fill)


class Professional(Kit):
    style = "professional"

    def limb(self, a, b, w0, w1, fill, seg):
        self.r.capsule(a, b, w0 / 2, w1 / 2, fill)
        if seg.startswith("arm") and fill == "$fur" and getattr(self, "v", "side") != "front":
            x0, x1 = a[0] - w0 / 2 + 0.6, b[0] - w1 / 2 + 0.6
            y0 = a[1] + (5 if seg == "arm_upper" else 0)
            self.r.poly([[x0, y0], [x0 + 2.4, y0], [x1 + 2.2, b[1]], [x1, b[1]]], "$fur.shade", stroke="none")

    def hips(self, v):
        G, P = self.G, self.P
        w, o = G.w(v) * 0.8, G.o(v)
        H = P["Hy"]
        self.r.poly([[o - w / 2, H - 14], [o + w / 2, H - 14], [o + w / 2 - 1, H + 4], [o + w * 0.25, H + 9],
                     [o - w * 0.25, H + 9], [o - w / 2 + 1, H + 4]], "$fur", smooth=True)

    def torso(self, v):
        G, P, r = self.G, self.P, self.r
        S, H, w, o = P["Sy"], P["Hy"], G.w(v), G.o(v)
        h = w / 2
        if v == "side":
            pts = [[-h * 0.92, S + 18], [-h * 0.72, S - 4], [-h * 0.3, S - 14], [h * 0.25, S - 13],
                   [h * 0.62, S - 4], [h * 0.9, S + 14], [h * 0.98, S + (H - S) * 0.6], [h * 0.8, H + 2],
                   [h * 0.3, H + 6], [-h * 0.45, H + 4], [-h * 0.85, S + (H - S) * 0.7]]
            r.poly(pts, "$fur", smooth=True)
            r.poly([[-h * 0.85, S + (H - S) * 0.55], [-h * 0.55, H - 2], [h * 0.2, H + 4], [-h * 0.4, H + 3],
                    [-h * 0.82, S + (H - S) * 0.72]], "$fur.shade", smooth=True, stroke="none")
        else:
            nr, fr = (h, h) if v == "front" else (h * 1.08, h * 0.88)
            pts = [[o - fr, S + 10], [o - fr * 0.8, S - 6], [o - fr * 0.35, S - 13], [o + nr * 0.35, S - 13],
                   [o + nr * 0.8, S - 6], [o + nr, S + 10], [o + nr * 0.92, S + (H - S) * 0.6],
                   [o + nr * 0.62, H + 5], [o - fr * 0.62, H + 5], [o - fr * 0.92, S + (H - S) * 0.6]]
            r.poly(pts, "$fur", smooth=True)
            r.poly([[o + nr * 0.9, S + (H - S) * 0.45], [o + nr * 0.88, S + (H - S) * 0.75], [o + nr * 0.55, H + 4],
                    [o + nr * 0.6, S + (H - S) * 0.75]], "$fur.shade", smooth=True, stroke="none")
            sk = o + (0 if v == "front" else 4)
            r.poly([[sk - w * 0.22, S + 9], [sk + w * 0.22, S + 9], [sk + w * 0.2, S + 23], [sk + w * 0.05, S + 27],
                    [sk, S + 24], [sk - w * 0.05, S + 27], [sk - w * 0.2, S + 23]], "$skin", smooth=True)
            r.ellipse(o - fr * 0.5, S - 6, fr * 0.18, 2.2, "$fur.light", rotate=-12, stroke="none")

    def head(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        if v == "side":
            pts = [[cx - rx * 0.85, cy + ry * 0.2], [cx - rx * 0.9, cy - ry * 0.4], [cx - rx * 0.4, cy - ry * 1.08],
                   [cx + rx * 0.3, cy - ry * 0.75], [cx + rx * 0.82, cy - ry * 0.38], [cx + rx * 1.0, cy + ry * 0.05],
                   [cx + rx * 1.05, cy + ry * 0.5], [cx + rx * 0.7, cy + ry * 0.95], [cx - rx * 0.1, cy + ry * 0.92],
                   [cx - rx * 0.6, cy + ry * 0.7]]
        else:
            k = 1 if v == "front" else 0.92
            pts = [[cx - rx * 0.9 * k, cy + ry * 0.3], [cx - rx * 0.92 * k, cy - ry * 0.3], [cx - rx * 0.4, cy - ry * 0.82],
                   [cx + rx * 0.1 * f, cy - ry * 1.08], [cx + rx * 0.45, cy - ry * 0.82], [cx + rx * 0.95, cy - ry * 0.3],
                   [cx + rx * 0.92, cy + ry * 0.35], [cx + rx * 0.5, cy + ry * 0.92], [cx - rx * 0.45, cy + ry * 0.92]]
        r.poly(pts, "$fur", smooth=True)
        r.ellipse(cx - rx * 0.3 * (1 if f else 0) - rx * 0.1, cy - ry * 0.75, rx * 0.36, ry * 0.1, "$fur.light",
                  rotate=-20, stroke="none")
        fx = cx + rx * 0.42 * f
        fw = rx * (0.64 - 0.3 * f)
        r.poly([[fx - fw, cy - ry * 0.2], [fx + fw * 0.2, cy - ry * 0.28], [fx + fw + rx * 0.1 * f, cy - ry * 0.18],
                [fx + fw * 1.05 + rx * 0.12 * f, cy + ry * 0.45], [fx + fw * 0.6, cy + ry * 0.85],
                [fx - fw * 0.6, cy + ry * 0.85], [fx - fw * 1.0, cy + ry * 0.4]], "$skin", smooth=True)
        r.poly([[fx - fw * 1.05, cy - ry * 0.34], [fx + fw * 1.05 + rx * 0.1 * f, cy - ry * 0.34],
                [fx + fw + rx * 0.1 * f, cy - ry * 0.16], [fx - fw, cy - ry * 0.16]], "$skin.shade", smooth=True,
               stroke="none")
        mx = cx + rx * 0.55 * f
        for d in ((-1, 1) if f < 1 else (1,)):
            nx = mx + rx * (0.12 * d * (1 - f) + 0.38 * f)
            r.ellipse(nx, cy + ry * 0.3, rx * 0.1, ry * 0.09, "$nose", stroke="none")
        my = cy + ry * 0.62
        if f >= 1:
            r.line([[mx - rx * 0.3, my], [mx + rx * 0.05, my + 0.6], [mx + rx * 0.3, my - 0.4]], "$line", 1.6)
        else:
            r.line([[mx - rx * 0.3, my], [mx + rx * 0.05, my + 0.8], [mx + rx * 0.4, my - 0.3]], "$line", 1.6)

    def ear(self, v, s):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        if v == "side":
            if s == "r":
                r.ellipse(cx - rx * 0.28, cy + ry * 0.05, rx * 0.15, ry * 0.18, "$skin.shade", stroke="none")
            return
        d = 1 if s == "r" else -1
        x = cx + d * rx * (0.92 if v == "front" else 0.86) + rx * 0.1 * f
        r.ellipse(x, cy + ry * 0.05, rx * 0.17, ry * 0.2, "$skin")

    def eyes(self, v, closed):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        xs = [cx + rx * 0.55] if v == "side" else [cx + rx * (0.38 * f + d) for d in (-0.27, 0.27)]
        er = ry * 0.16
        for i, x in enumerate(xs):
            k = 1.0 if (v != "three_quarter" or i == 1) else 0.9
            if closed:
                r.line([[x - er * 1.1 * k, cy - ry * 0.06], [x, cy - ry * 0.01], [x + er * 1.1 * k, cy - ry * 0.06]],
                       "$eye", 1.6)
            else:
                r.ellipse(x, cy - ry * 0.06, er * 0.8 * k, er * k, "$eye", stroke="none")
                r.circle(x + er * 0.25, cy - ry * 0.06 - er * 0.4, 1.05, "#ffffff", stroke="none")

    def hand(self, v, s, x, y, fill):
        P, r = self.P, self.r
        hw, hh = P["hand"]
        y0, y1 = y - 2, y + hh
        r.poly([[x - hw / 2, y0], [x + hw / 2, y0], [x + hw / 2 + 1, y1 - 3], [x, y1 + 0.5], [x - hw / 2 - 1, y1 - 3]],
               fill, smooth=True)
        t = 1 if v != "front" else (-1 if s == "r" else 1)
        r.poly([[x + t * hw * 0.25, y0 + 3], [x + t * (hw / 2 + 2.5), y0 + 5], [x + t * (hw / 2 + 2), y0 + 9],
                [x + t * hw * 0.25, y0 + 9]], fill, smooth=True)

    def foot(self, v, s, x, fill):
        P, r = self.P, self.r
        fl, fh = P["foot"]
        lw = P["leg"][1]
        if v == "side":
            pts = [[x - lw / 2 - 1, -fh - 2], [x + lw / 2, -fh - 2], [x + fl * 0.6, -fh * 0.7],
                   [x + fl - lw / 2, -fh * 0.4], [x + fl - lw / 2 + 0.5, 0], [x - lw / 2 - 2, 0]]
        elif v == "front":
            fw = lw + 6
            sx = 2 if s == "r" else -2
            pts = [[x - fw / 2 + sx, -fh - 1], [x + fw / 2 + sx, -fh - 1], [x + fw / 2 + sx + 1.5, -1],
                   [x + sx, 0], [x - fw / 2 + sx - 1.5, -1]]
        else:
            fw = lw + 3
            pts = [[x - fw / 2, -fh - 1], [x + fw / 2, -fh - 1], [x + fw / 2 + fl * 0.35, -fh * 0.4],
                   [x + fw / 2 + fl * 0.35, 0], [x - fw / 2 - 1, 0]]
        r.poly(pts, fill, smooth=True)


KITS = {"rounded": Rounded, "simple": Simple, "professional": Professional}


def build(style: str) -> Rig:
    import _faces
    P = dict(PROPS[style])
    G = Geo(P)
    J = joints(P, G)
    r = Rig("Gorilla", "biped", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    build_body(r, KITS[style](r, G), G, J)
    r.data["merge_outline"] = ["arm_upper_r", "arm_upper_l", "leg_upper_r", "leg_upper_l"]
    set_views(r, G, style)
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} gorilla standing upright, side view facing right; three-quarter and front "
                             "views; walks upright, long arms, bare grey face, chest, hands and feet.")
    return _faces.add(r, style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "gorilla"))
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
        sheet.save(os.path.join(a.out, f"gorilla-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
