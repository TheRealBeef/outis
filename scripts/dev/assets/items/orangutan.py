#!/usr/bin/env python3
"""Orangutan in every style (rounded, simple, professional) from one shared structure, built from the asset
prompt (resources/manual/Agent/Guides/Making assets.md).

    python scripts/dev/assets/items/orangutan.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/orangutan.py --style simple --save  # check, save when the self-check is clear

Biped, plan upright (walks upright like the person): the person's joint names and parents, so every biped clip
(walk, wave, talk, jump) plays on it. Standing orangutan: rusty orange shaggy hair, a domed head with a sparse
tuft (hair part), a bare face with a light protruding muzzle, a pot belly, very long arms (hands by the ankles)
with hair hanging from their back edge (simple / professional), short bowed legs, dark palms and soles.
Views side (drawn), three_quarter, front.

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

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="orangutan", name="orangutan", emoji="1F9A7", group="animals_nature", subgroup="animal-mammal",
            tags=["orangutan", "ape", "primate", "animal", "mammal", "jungle", "rainforest"], kind="creature",
            template="biped", plan="upright", drawn="side", main="fur", tier=2, size_cm=130)

VIEWS = ("front", "three_quarter")
ALL = ("side",) + VIEWS

SKELETON = {
    "hips": (None, 0, 0, 0), "spine": ("hips", 5, 5, 5), "neck": ("spine", 4, 4, 4), "head": ("neck", 6, 6, 6),
    "hair": ("head", 5, 5, 5), "jaw": ("head", 7, 7, 7),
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
    "rounded": dict(top=140, hd=52, Sy=-84, Hy=-44, Ky=-24, Ay=-9, Ey=-58, Wy=-28, tw=54, fw=72,
                    arm=(17, 15), leg=(19, 18), foot=(15, 8), hand=(17, 15), fwd=10, arm_out=5, fringe=0),
    "simple": dict(top=150, hd=46, Sy=-98, Hy=-54, Ky=-30, Ay=-9, Ey=-68, Wy=-32, tw=56, fw=72,
                   arm=(17, 13), leg=(20, 16), foot=(22, 10), hand=(16, 15), fwd=12, fringe=6),
    # professional: the real silhouette: domed head, pot belly, arms to the ankles with long hanging hair
    "professional": dict(top=146, hd=26, Sy=-114, Hy=-64, Ky=-34, Ay=-8, Ey=-73, Wy=-28, tw=50, fw=64,
                         arm=(15, 10), leg=(18, 13), foot=(24, 8), hand=(12, 16), fwd=13, arm_out=4, fringe=5),
}

COLOURS = {
    "rounded": {"fur": "#e8742e", "skin": "#b88c70", "muzzle": "#dcb497", "hand": "#8f6c58", "eye": "#24170f",
                "nose": "#4a3328", "line": "#5a2410"},
    "simple": {"fur": "#e27a36", "skin": "#ab8468", "muzzle": "#d6b092", "hand": "#8a6854", "eye": "#24170f",
               "nose": "#4a3328", "line": "#82441c"},
    "professional": {"fur": "#c2672f", "skin": "#8c6e5c", "muzzle": "#c49f82", "hand": "#73584a", "eye": "#1f140e",
                     "nose": "#3a2820", "line": "#4e2913"},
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
        """+1 near side / -1 far side; the front view draws the near limbs on the viewer's left."""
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
            return 4.0 * self.sg(v, s)
        return 3.0 if s == "r" else -2.0

    def out(self, v, s):
        """Which way a limb's hanging hair falls, as a sign on the limb normal (side / three-quarter: back;
        front: away from the body)."""
        if v == "front":
            return 1 if s == "r" else -1
        return 1


def joints(P, G):
    v = "side"
    J = {"hips": (0, P["Hy"]), "spine": (0, P["Hy"] - 5), "neck": (G.hcx(v) - 4, G.chin + 2),
         "head": (G.hcx(v) - 4, G.chin), "eye_r": (G.hcx(v) + G.rx * 0.45, G.cy),
         "hair": (G.hcx(v) - G.rx * 0.1, G.cy - G.ry * 0.8), "jaw": (G.hcx(v) + G.rx * 0.3, G.cy + G.ry * 0.3),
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
    out["hair"] = G.hcx(v) - G.rx * 0.1 * G.face(v)
    out["jaw"] = G.hcx(v) + G.rx * 0.3 * G.face(v)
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


def fringe(a, b, w0, w1, depth, sign, teeth=3, soft=False):
    """Hair hanging from a limb's edge: a strip along the edge (normal side ``sign``) with ``teeth`` locks
    pointing down the limb and out; the inner edge sits inside the limb so it joins the silhouette."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy) or 1
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy * sign, ux * sign

    def at(t, off):
        w = w0 + (w1 - w0) * t
        return [a[0] + dx * t + nx * (w / 2 + off), a[1] + dy * t + ny * (w / 2 + off)]
    t0, t1 = 0.18, 0.92
    pts = [at(t0, -3)]
    step = (t1 - t0) / teeth
    for i in range(teeth):
        ta = t0 + step * i
        pts.append(at(ta + step * 0.1, -0.5))
        tip = at(ta + step * 0.95, depth)
        pts.append([tip[0] + ux * depth * 0.5, tip[1] + uy * depth * 0.5])
        if soft:
            pts.insert(-1, at(ta + step * 0.6, depth * 0.75))
    pts.append(at(t1, -3))
    return pts


# ── the body: one pass over parts x views; each style's own construction in its kit ───

class Kit:
    """A style's way of building each mass (subclassed per style)."""
    style = ""

    def __init__(self, r, G):
        self.r, self.G, self.P = r, G, G.P
        self.v, self.s = "side", "r"

    def fill(self, slot, far, v):
        return f"${slot}.shade" if (far and v != "front") else f"${slot}"

    def locks(self, a, b, w0, w1, fill, seg):
        """Hanging hair on the arms (simple / professional)."""
        d = self.P.get("fringe", 0)
        if not d or not seg.startswith("arm"):
            return
        sign = self.G.out(self.v, self.s)
        self.r.poly(self.lock_pts(a, b, w0, w1, d, sign, seg), fill, **self.lock_kw())

    def lock_kw(self):
        return {}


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
    part(r, J, "hair")
    for v in ALL:
        into(r, v)
        kit.hair(v)
    r.draw()
    part(r, J, "jaw")
    for v in ALL:
        into(r, v)
        kit.jaw(v)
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
        kit.s = s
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
                kit.v = v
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
        cy, ry = (S + H) / 2 - 2, (H - S) / 2 + 11
        if v == "side":
            r.ellipse(0, cy, w * 0.46, ry, "$fur", rotate=-6)
            r.ellipse(w * 0.16, cy + ry * 0.36, w * 0.4, ry * 0.62, "$fur")
        else:
            r.ellipse(o, cy + 2, w * 0.42, ry, "$fur")
            r.ellipse(o, S + 3, w * 0.5, 15, "$fur")
            r.ellipse(o + (0 if v == "front" else 3), cy + ry * 0.4, w * 0.4, ry * 0.6, "$fur")

    def head(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        r.ellipse(cx, cy - ry * 0.02, rx * 0.96, ry * 0.98, "$fur")
        r.ellipse(cx + rx * 0.3 * f, cy + ry * 0.06, rx * (0.66 - 0.26 * f), ry * 0.6, "$skin",
                  stroke="none")
        mx = cx + rx * 0.52 * f
        my = cy + ry * 0.6
        r.line([[mx - rx * 0.26, my], [mx + rx * 0.02, my + ry * 0.05], [mx + rx * 0.3, my]], "$line", 2.6)

    def jaw(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        mx = cx + rx * 0.52 * f
        r.ellipse(mx, cy + ry * 0.5, rx * (0.5 - 0.1 * f), ry * 0.36, "$muzzle")
        for d in ((-1, 1) if f < 1 else (1,)):
            nx = mx + rx * (0.1 * d * (1 - f) + 0.26 * f)
            r.ellipse(nx, cy + ry * 0.3, rx * 0.1, ry * 0.08, "$nose", stroke="none")

    def hair(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        x = cx - rx * 0.1 * f
        for dx, rot in ((-0.22, -28), (0.0, 0), (0.22, 28)):
            r.ellipse(x + rx * dx, cy - ry * 0.95, rx * 0.12, ry * 0.2, "$fur", rotate=rot + 10 * f)

    def ear(self, v, s):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        if v == "side":
            if s == "r":
                r.ellipse(cx - rx * 0.22, cy + ry * 0.06, rx * 0.15, ry * 0.18, "$skin", stroke="none")
            return
        d = 1 if s == "r" else -1
        x = cx + d * rx * (0.96 if v == "front" else (0.88 if s == "r" else 0.84)) + rx * 0.1 * f
        r.ellipse(x, cy + ry * 0.05, rx * 0.17, ry * 0.2, "$skin")

    def eyes(self, v, closed):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        xs = [cx + rx * 0.5] if v == "side" else [cx + rx * (0.32 * f + d) for d in (-0.22, 0.22)]
        er = ry * 0.16
        for i, x in enumerate(xs):
            k = 1.0 if (v != "three_quarter" or i == 1) else 0.85
            if closed:
                r.line([[x - er * 0.8 * k, cy - ry * 0.1], [x, cy - ry * 0.02], [x + er * 0.8 * k, cy - ry * 0.1]],
                       "$eye", 3)
            else:
                r.ellipse(x, cy - ry * 0.08, er * 0.62 * k, er * k, "$eye", stroke="none")
                r.circle(x + er * 0.2, cy - ry * 0.08 - er * 0.4, max(1.9, er * 0.3), "#ffffff", stroke="none")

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
        self.locks(a, b, w0, w1, fill, seg)

    def lock_pts(self, a, b, w0, w1, d, sign, seg):
        return fringe(a, b, w0, w1, d, sign, teeth=2 if seg == "arm_upper" else 3)

    def chord(self, pts, a, b, slot="$fur.shade"):
        _lit, dark = chord_split(pts, a, b, least=5)
        if dark:
            self.r.poly(dark, slot, stroke="none")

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
            pts = [[-h * 0.9, S + 12], [-h * 0.6, S - 8], [-h * 0.05, S - 13], [h * 0.5, S - 6],
                   [h * 0.82, S + 12], [h * 1.12, S + (H - S) * 0.62], [h * 0.95, H + 2], [h * 0.3, H + 7],
                   [-h * 0.55, H + 4], [-h * 0.98, S + (H - S) * 0.58]]
            body = chamfer(pts, 2.4)
            r.poly(body, "$fur")
            self.chord(body, (-h * 0.2, H + 12), (h * 1.4, S + (H - S) * 0.3))
        else:
            nr, fr = (h, h) if v == "front" else (h * 1.08, h * 0.88)
            pts = [[o - fr, S + 6], [o - fr * 0.7, S - 9], [o, S - 13], [o + nr * 0.7, S - 9], [o + nr, S + 6],
                   [o + nr * 0.98, S + (H - S) * 0.62], [o + nr * 0.62, H + 6], [o - fr * 0.62, H + 6],
                   [o - fr * 0.98, S + (H - S) * 0.62]]
            body = chamfer(pts, 2.4)
            r.poly(body, "$fur")
            self.chord(body, (o - fr * 0.2, H + 10), (o + nr * 1.3, S + (H - S) * 0.4))

    def head(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        pts = [[cx - rx * 0.1 * f, cy - ry * 1.02], [cx + rx * 0.55, cy - ry * 0.85], [cx + rx * 0.92, cy - ry * 0.35],
               [cx + rx * (0.96 + 0.06 * f), cy + ry * 0.25], [cx + rx * (0.68 + 0.12 * f), cy + ry * 0.82],
               [cx + rx * 0.1 * f, cy + ry * 0.98], [cx - rx * (0.68 - 0.2 * f), cy + ry * 0.82],
               [cx - rx * 0.96, cy + ry * 0.25], [cx - rx * 0.92, cy - ry * 0.35], [cx - rx * 0.55, cy - ry * 0.85]]
        skull = chamfer(pts, 2.2)
        r.poly(skull, "$fur")
        self.chord(skull, (cx - rx * 0.4, cy + ry * 1.4), (cx + rx * 1.4, cy - ry * 0.2))
        fx = cx + rx * 0.34 * f
        fw = rx * (0.62 - 0.26 * f)
        r.poly([[fx - fw * 0.7, cy - ry * 0.5], [fx + fw * 0.7, cy - ry * 0.5], [fx + fw, cy - ry * 0.2],
                [fx + fw, cy + ry * 0.3], [fx - fw, cy + ry * 0.3], [fx - fw, cy - ry * 0.2]],
               "$skin", stroke="none")
        mx = cx + rx * 0.5 * f
        my = cy + ry * 0.62
        r.line([[mx - rx * 0.28, my], [mx + rx * 0.3, my]], "$line", 2.4, smooth=False)

    def jaw(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        mx = cx + rx * 0.5 * f
        mw = rx * (0.5 - 0.1 * f)
        mz = [[mx - mw, cy + ry * 0.18], [mx + mw * 0.8, cy + ry * 0.14], [mx + mw * 1.05, cy + ry * 0.45],
              [mx + mw * 0.8, cy + ry * 0.84], [mx - mw * 0.8, cy + ry * 0.86], [mx - mw * 1.05, cy + ry * 0.5]]
        r.poly(chamfer(mz, 2), "$muzzle")
        for d in ((-1, 1) if f < 1 else (1,)):
            nx = mx + rx * (0.2 * d * (1 - f) + 0.3 * f)
            r.poly([[nx - 2, cy + ry * 0.24], [nx + 2, cy + ry * 0.24], [nx + 2, cy + ry * 0.42],
                    [nx - 2, cy + ry * 0.42]], "$nose", stroke="none")

    def hair(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        x, y = cx - rx * 0.1 * f, cy - ry * 0.82
        r.poly([[x - rx * 0.36, y + 2], [x - rx * 0.3, y - ry * 0.34], [x - rx * 0.12, y - ry * 0.12],
                [x + rx * 0.02, y - ry * 0.42], [x + rx * 0.14, y - ry * 0.12], [x + rx * 0.34, y - ry * 0.32],
                [x + rx * 0.36, y + 2]], "$fur")

    def ear(self, v, s):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        if v == "side":
            if s == "r":
                x = cx - rx * 0.25
                r.poly([[x - 3, cy - 4], [x + 3, cy - 3], [x + 3.5, cy + 5], [x - 2, cy + 6]], "$skin",
                       stroke="none")
            return
        d = 1 if s == "r" else -1
        x = cx + d * rx * (0.96 if v == "front" else 0.86) + rx * 0.1 * f
        r.poly(chamfer([[x - 4.5, cy - 5], [x + 4.5, cy - 5], [x + 4.5, cy + 6], [x - 4.5, cy + 6]], 2), "$skin")

    def eyes(self, v, closed):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        xs = [cx + rx * 0.52] if v == "side" else [cx + rx * (0.34 * f + d) for d in (-0.24, 0.24)]
        er = ry * 0.14
        for i, x in enumerate(xs):
            k = 1.0 if (v != "three_quarter" or i == 1) else 0.85
            if closed:
                r.line([[x - er * 0.9 * k, cy - ry * 0.14], [x + er * 0.9 * k, cy - ry * 0.14]], "$eye", 2.6,
                       smooth=False)
            else:
                r.ellipse(x, cy - ry * 0.14, er * 0.7 * k, er * k, "$eye", stroke="none")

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


# ── professional: real contours: a domed head with a protruding muzzle, pot belly, arms to the ankles with
# long hair hanging from them, thumbed hands ──

class Professional(Kit):
    style = "professional"

    def limb(self, a, b, w0, w1, fill, seg):
        self.r.capsule(a, b, w0 / 2, w1 / 2, fill)
        self.locks(a, b, w0, w1, fill, seg)
        if seg.startswith("arm") and fill == "$fur":
            k = -1 if (self.v == "front" and a[0] > 0) else 1
            x0 = a[0] + k * w0 / 2 - (3 if k > 0 else -0.8)
            x1 = b[0] + k * w1 / 2 - (2.8 if k > 0 else -0.6)
            y0 = a[1] + (6 if seg == "arm_upper" else 0)
            self.r.poly([[x0, y0], [x0 + 2.2, y0], [x1 + 2.2, b[1]], [x1, b[1]]], "$fur.shade", stroke="none")

    def lock_pts(self, a, b, w0, w1, d, sign, seg):
        return fringe(a, b, w0, w1, d, sign, teeth=2 if seg == "arm_upper" else 3, soft=True)

    def lock_kw(self):
        return {"smooth": True}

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
            pts = [[-h * 0.95, S + 20], [-h * 0.75, S - 2], [-h * 0.3, S - 12], [h * 0.25, S - 11],
                   [h * 0.6, S - 2], [h * 0.82, S + 14], [h * 1.12, S + (H - S) * 0.62], [h * 1.0, H - 2],
                   [h * 0.6, H + 6], [-h * 0.3, H + 6], [-h * 0.92, H - 4], [-h * 1.12, S + (H - S) * 0.62],
                   [-h * 1.02, S + (H - S) * 0.42]]
            r.poly(pts, "$fur", smooth=True)
            r.poly([[-h * 0.85, S + (H - S) * 0.55], [-h * 0.55, H - 2], [h * 0.2, H + 5], [-h * 0.45, H + 4],
                    [-h * 0.9, S + (H - S) * 0.75]], "$fur.shade", smooth=True, stroke="none")
            r.ellipse(-h * 0.45, S - 4, h * 0.3, 2.2, "$fur.light", rotate=-14, stroke="none")
        else:
            nr, fr = (h, h) if v == "front" else (h * 1.08, h * 0.88)
            pts = [[o - fr, S + 10], [o - fr * 0.8, S - 6], [o - fr * 0.35, S - 12], [o + nr * 0.35, S - 12],
                   [o + nr * 0.8, S - 6], [o + nr, S + 10], [o + nr * 0.97, S + (H - S) * 0.65],
                   [o + nr * 0.7, H + 6], [o - fr * 0.7, H + 6], [o - fr * 0.97, S + (H - S) * 0.65]]
            r.poly(pts, "$fur", smooth=True)
            r.poly([[o + nr * 0.95, S + (H - S) * 0.45], [o + nr * 0.95, S + (H - S) * 0.78], [o + nr * 0.6, H + 5],
                    [o + nr * 0.65, S + (H - S) * 0.78]], "$fur.shade", smooth=True, stroke="none")
            r.ellipse(o - fr * 0.5, S - 5, fr * 0.18, 2.2, "$fur.light", rotate=-12, stroke="none")

    def head(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        if v == "side":
            pts = [[cx - rx * 0.88, cy + ry * 0.3], [cx - rx * 0.95, cy - ry * 0.35], [cx - rx * 0.5, cy - ry * 0.98],
                   [cx + rx * 0.2, cy - ry * 1.02], [cx + rx * 0.72, cy - ry * 0.6], [cx + rx * 0.9, cy - ry * 0.1],
                   [cx + rx * 1.12, cy + ry * 0.4], [cx + rx * 0.95, cy + ry * 0.9], [cx + rx * 0.2, cy + ry * 0.98],
                   [cx - rx * 0.5, cy + ry * 0.75]]
        else:
            k = 1 if v == "front" else 0.92
            pts = [[cx - rx * 0.95 * k, cy + ry * 0.3], [cx - rx * 0.92 * k, cy - ry * 0.4], [cx - rx * 0.45, cy - ry * 0.92],
                   [cx + rx * 0.1 * f, cy - ry * 1.02], [cx + rx * 0.5, cy - ry * 0.92], [cx + rx * 0.95, cy - ry * 0.4],
                   [cx + rx * 0.97, cy + ry * 0.32], [cx + rx * 0.55, cy + ry * 0.95], [cx - rx * 0.5, cy + ry * 0.95]]
        r.poly(pts, "$fur", smooth=True)
        r.ellipse(cx - rx * 0.35 - rx * 0.05 * f, cy - ry * 0.78, rx * 0.34, ry * 0.09, "$fur.light",
                  rotate=-18, stroke="none")
        fx = cx + rx * 0.4 * f
        fw = rx * (0.62 - 0.28 * f)
        r.poly([[fx - fw * 0.8, cy - ry * 0.52], [fx + fw * 0.8 + rx * 0.12 * f, cy - ry * 0.52],
                [fx + fw + rx * 0.16 * f, cy - ry * 0.1], [fx + fw * 1.02 + rx * 0.2 * f, cy + ry * 0.3],
                [fx - fw * 1.02, cy + ry * 0.3], [fx - fw, cy - ry * 0.12]], "$skin", smooth=True)
        mx = cx + rx * 0.55 * f
        my = cy + ry * 0.66
        if f >= 1:
            r.line([[mx - rx * 0.3, my], [mx + rx * 0.1, my + 0.6], [mx + rx * 0.42, my - 0.4]], "$line", 1.6)
        else:
            r.line([[mx - rx * 0.32, my], [mx + rx * 0.05, my + 0.8], [mx + rx * 0.42, my - 0.3]], "$line", 1.6)

    def jaw(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        mx = cx + rx * 0.55 * f
        mw = rx * (0.52 - 0.12 * f)
        r.poly([[mx - mw, cy + ry * 0.2], [mx + mw * 0.6 + rx * 0.08 * f, cy + ry * 0.14],
                [mx + mw * 1.1 + rx * 0.1 * f, cy + ry * 0.48], [mx + mw * 0.8 + rx * 0.06 * f, cy + ry * 0.88],
                [mx - mw * 0.7, cy + ry * 0.9], [mx - mw * 1.05, cy + ry * 0.55]], "$muzzle", smooth=True)
        for d in ((-1, 1) if f < 1 else (1,)):
            nx = mx + rx * (0.1 * d * (1 - f) + 0.42 * f)
            r.ellipse(nx, cy + ry * 0.28, rx * 0.09, ry * 0.08, "$nose", stroke="none")

    def hair(self, v):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        x, y = cx - rx * 0.1 * f, cy - ry * 0.85
        r.poly([[x - rx * 0.5, y + 2], [x - rx * 0.42, y - ry * 0.22], [x - rx * 0.2, y - ry * 0.08],
                [x + rx * (0.02 + 0.1 * f), y - ry * 0.34], [x + rx * 0.2, y - ry * 0.06],
                [x + rx * (0.42 + 0.12 * f), y - ry * 0.24], [x + rx * 0.5, y + 2]], "$fur", smooth=True)

    def ear(self, v, s):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        if v == "side":
            if s == "r":
                r.ellipse(cx - rx * 0.28, cy + ry * 0.05, rx * 0.13, ry * 0.16, "$skin", stroke="none")
            return
        d = 1 if s == "r" else -1
        x = cx + d * rx * (0.94 if v == "front" else 0.86) + rx * 0.1 * f
        r.ellipse(x, cy + ry * 0.05, rx * 0.15, ry * 0.18, "$skin")

    def eyes(self, v, closed):
        G, r = self.G, self.r
        cx, cy, rx, ry, f = G.hcx(v), G.cy, G.rx, G.ry, G.face(v)
        xs = [cx + rx * 0.58] if v == "side" else [cx + rx * (0.38 * f + d) for d in (-0.24, 0.24)]
        er = ry * 0.15
        for i, x in enumerate(xs):
            k = 1.0 if (v != "three_quarter" or i == 1) else 0.9
            if closed:
                r.line([[x - er * 1.1 * k, cy - ry * 0.2], [x, cy - ry * 0.15], [x + er * 1.1 * k, cy - ry * 0.2]],
                       "$eye", 1.6)
            else:
                r.ellipse(x, cy - ry * 0.2, er * 0.8 * k, er * k, "$eye", stroke="none")
                r.circle(x + er * 0.25, cy - ry * 0.2 - er * 0.4, 1.0, "#ffffff", stroke="none")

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
    r = Rig("Orangutan", "biped", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    build_body(r, KITS[style](r, G), G, J)
    r.data["merge_outline"] = ["arm_upper_r", "arm_upper_l", "leg_upper_r", "leg_upper_l", "jaw"]
    set_views(r, G, style)
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} orangutan standing upright, side view facing right; three-quarter and front "
                             "views; walks upright, rusty orange shaggy hair, very long arms, bare face with a light "
                             "muzzle, pot belly.")
    return _faces.add(r, style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "orangutan"))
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
        sheet.save(os.path.join(a.out, f"orangutan-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
