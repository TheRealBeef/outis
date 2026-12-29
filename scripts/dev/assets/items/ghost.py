#!/usr/bin/env python3
"""Ghost in every style (rounded, simple, professional) from one shared structure, built from the asset prompt
(resources/manual/Agent/Guides/Making assets.md).

    python scripts/dev/assets/items/ghost.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/ghost.py --style simple --save  # check, save when the self-check is clear

Biped, plan upright, with the person's joints, so every biped clip plays on it. A friendly white ghost hovering
just over the ground: a domed head running into a sheet body with short arms, which narrows into a curled wisp
(tail_1 -> tail_2; professional: a torn hem with the wisp trailing behind). Leg joints carry no drawing; in
professional they are sheet-coloured and stay under the sheet at rest: a step or a sit shows as a billow;
the feet are empty joints. States: plain, spooky (arms up, wide eyes, open mouth).
Views side (drawn), three_quarter, front.

Rig coords face right, y down, ground at y 0 (the hem hovers over it), x 0 under the body; _r = near side (z > 0),
_l = far side.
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

from outis_anim import Rig, even, soft  # noqa: E402

META = dict(id="ghost", name="ghost", emoji="1F47B", group="smileys_emotion", subgroup="face-costume",
            tags=["ghost", "spirit", "spooky", "halloween", "haunted", "boo", "phantom"], kind="character",
            template="biped", plan="upright", drawn="side", main="sheet", tier=3, size_cm=150)

VIEWS = ("front", "three_quarter")
ALL = ("side",) + VIEWS

# part: (parent, z side, z front, z three-quarter)
SKELETON = {
    "hips": (None, 0, 0, 0), "hem": ("hips", -8, -8, -8),
    "tail_1": ("hips", -10, -10, -10), "tail_2": ("tail_1", -11, -11, -11),
    "leg_upper_l": ("hips", -7, -7, -7), "leg_lower_l": ("leg_upper_l", -7, -7, -7),
    "foot_l": ("leg_lower_l", -7, -7, -7),
    "leg_upper_r": ("hips", -5, -5, -5), "leg_lower_r": ("leg_upper_r", -5, -5, -5),
    "foot_r": ("leg_lower_r", -5, -5, -5),
    "spine": ("hips", 1, 1, 1), "neck": ("spine", 2, 2, 2), "head": ("neck", 4, 4, 4), "eye_r": ("head", 9, 9, 9),
    "raise_l": ("spine", -20, 20, -20), "raise_r": ("spine", 20, 20, 20),
    "arm_upper_l": ("raise_l", -20, 20, -20), "arm_lower_l": ("arm_upper_l", -19, 21, -19),
    "hand_l": ("arm_lower_l", -18, 22, -18),
    "arm_upper_r": ("raise_r", 20, 20, 20), "arm_lower_r": ("arm_upper_r", 21, 21, 21),
    "hand_r": ("arm_lower_r", 22, 22, 22),
}
EXTRA = ("hem", "raise_l", "raise_r")  # raise_*: drawing-less shoulder pivots the spooky state turns

PROPS = {
    "rounded": dict(hy=-117, hr=(34, 33), neck=-90, waist=-58, hip=-44, sh=-82, arm=(18, 17), sx=(15, 30, 27),
                    lx=10, eye=(4.6, 6.2)),
    "simple": dict(hy=-125, hr=(25, 25), neck=-102, waist=-66, hip=-48, sh=-94, arm=(22, 19), sx=(13, 25, 22),
                   lx=9, eye=(3.4, 4.4)),
    "professional": dict(hy=-139, hr=(12.5, 14.5), neck=-124, waist=-84, hip=-62, sh=-112, arm=(24, 21),
                         sx=(-1, 20, 17), lx=5, eye=(2.1, 3.0)),
}
COLOURS = {
    "rounded": {"sheet": "#f6f9ff", "sheet_shade": "#bcd6fb", "eye": "#27324a", "line": "#2b3a5c"},
    "simple": {"sheet": "#f1f5fb", "sheet_shade": "#c3d5ea", "eye": "#27324a", "line": "#4c5f7e"},
    "professional": {"sheet": "#e6edf4", "sheet_shade": "#b9c9d9", "sheet_light": "#ffffff", "eye": "#262f3b",
                     "line": "#465566"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


# ── shared structure ──────────────────────────────────────────────────────

class Geo:
    """Where each view puts the head and the limb pivots (the same for every construction)."""

    def __init__(self, P):
        self.P = P

    def sg(self, v, s):
        k = 1 if s == "r" else -1
        return -k if v == "front" else k

    def hcx(self, v):
        return {"side": 5.0, "front": 0.0, "three_quarter": 3.0}[v]

    def face(self, v):
        return {"side": 1.0, "front": 0.0, "three_quarter": 0.5}[v]

    def arm(self, v, s):
        """(shoulder, elbow, wrist): hanging, a little out / forward of the sheet."""
        P = self.P
        side, front, tq = P["sx"]
        if v == "side":
            x, d = (side, 0.3 if side < 10 else 0.8) if s == "r" else (side + 5, 0.75 if side < 10 else 1.05)
        elif v == "front":
            x, d = front * self.sg(v, s), 0.5 * self.sg(v, s)
        else:
            x, d = (tq, 0.42) if s == "r" else (-tq * 0.9, -0.42)
        a, b = P["arm"]
        p0 = (x, P["sh"])
        p1 = (x + math.sin(d) * a, P["sh"] + math.cos(d) * a)
        return p0, p1, (p1[0] + math.sin(d) * b, p1[1] + math.cos(d) * b)

    def leg_x(self, v, s):
        if v == "side":
            return 4.0 if s == "r" else 0.0
        return self.P["lx"] * self.sg(v, s)


def joints(P, G, v="side"):
    tail = TAIL[P["style"]][v]
    J = {"hips": (0, P["hip"]), "hem": (0, P["hip"]), "spine": (0, P["waist"]), "neck": (G.hcx(v) * 0.6, P["neck"]),
         "head": (G.hcx(v) * 0.6, P["neck"]), "eye_r": (G.hcx(v) + P["hr"][0] * 0.4 * G.face(v), P["hy"]),
         "tail_1": tail[0][:2], "tail_2": tail[2][:2]}
    for s in ("l", "r"):
        J[f"arm_upper_{s}"], J[f"arm_lower_{s}"], J[f"hand_{s}"] = G.arm(v, s)
        J[f"raise_{s}"] = J[f"arm_upper_{s}"]
        lx = G.leg_x(v, s)
        J[f"leg_upper_{s}"] = (lx, P["hip"])
        J[f"leg_lower_{s}"] = (lx, P["hip"] * 0.58)
        J[f"foot_{s}"] = (lx, P["hip"] * 0.22)
    return J


# wisp centre lines per view: (x, y, half width); tail_1 = points 0-2, tail_2 = 2-end
TAIL = {
    "rounded": {"side": [(3, -46, 15), (0, -31, 10), (-9, -20, 7), (-21, -16, 5), (-31, -22, 3)],
                "three_quarter": [(2, -46, 16), (-1, -31, 10.5), (-10, -20, 7), (-22, -16, 5), (-32, -22, 3)],
                "front": [(0, -46, 17), (2, -31, 11), (10, -20, 7), (22, -16, 5), (32, -22, 3)]},
    "simple": {"side": [(3, -50, 15), (0, -30, 9.5), (-11, -16, 5.5), (-29, -21, 1)],
               "three_quarter": [(2, -50, 16), (-1, -30, 10), (-12, -16, 5.5), (-30, -21, 1)],
               "front": [(0, -50, 17), (3, -30, 10), (14, -16, 5.5), (32, -21, 1)]},
    "professional": {"side": [(-6, -46, 14), (-14, -30, 11), (-28, -19, 7.5), (-44, -17, 4.5), (-57, -25, 1)],
                     "three_quarter": [(-5, -46, 14), (-12, -30, 11), (-24, -19, 7.5), (-38, -17, 4.5), (-49, -25, 1)],
                     "front": [(3, -46, 14), (9, -30, 11), (20, -19, 7.5), (33, -17, 4.5), (43, -25, 1)]},
}


def tail_piece(pts, lo, hi):
    """The outline of a wisp from sample lo to hi along its centre line."""
    left, right = [], []
    for i in range(lo, min(hi, len(pts) - 1) + 1):
        x, y, w = pts[i]
        a, b = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        left.append([x - dy / n * w, y + dx / n * w])
        right.append([x + dy / n * w, y - dx / n * w])
    return left + right[::-1]


def curve(pts, per=6):
    from outis_anim import spline
    xy = spline([p[:2] for p in pts], per=per, closed=False)
    n = len(xy) - 1
    out = []
    for i, (x, y) in enumerate(xy):
        u = i / n * (len(pts) - 1)
        k = min(int(u), len(pts) - 2)
        out.append((x, y, pts[k][2] + (pts[k + 1][2] - pts[k][2]) * (u - k)))
    return out


def part(r, J, pid):
    parent, z = SKELETON[pid][0], SKELETON[pid][1]
    kw = {} if pid in EXTRA else {"std": pid}
    return r.part(pid, [round(J[pid][0], 3), round(J[pid][1], 3)], parent=parent, z=z, **kw)


def into(r, v, name=""):
    if v == "side":
        return r.draw(name or None)
    return r.draw(f"{name}@{v}" if name else v)


def build_body(r, K, G, P):
    J = joints(P, G)
    for pid in SKELETON:
        part(r, J, pid)
        for v in () if pid.startswith("raise_") else ALL:
            into(r, v)
            tone = "$sheet"
            if pid[-2:] == "_l" and v != "front":
                tone = "$sheet.shade"
            if pid.startswith("arm_"):
                p0, p1, p2 = G.arm(v, pid[-1])
                (K.arm_upper if pid.startswith("arm_upper") else K.arm_lower)(p0, p1, p2, tone)
            elif pid.startswith("hand_"):
                K.hand(v, pid[-1], *G.arm(v, pid[-1]), tone)
            elif pid.startswith("leg_"):
                x, h = G.leg_x(v, pid[-1]), P["hip"]
                y0, y1 = (h, h * 0.58) if "upper" in pid else (h * 0.58, h * 0.4)
                K.leg(x, y0, y1, tone)
            elif pid in ("tail_1", "tail_2"):
                K.tail(v, 0 if pid == "tail_1" else 1)
            elif pid == "eye_r":
                K.eyes(v, False)
                into(r, v, "closed")
                K.eyes(v, True)
            elif pid in ("neck", "foot_l", "foot_r"):
                pass
            else:
                getattr(K, pid)(v)
        r.draw()


def set_views(r, G, P):
    for v in VIEWS:
        col = 2 if v == "front" else 3
        jx = joints(P, G, v)
        pose = {}
        for p in r.data["parts"]:
            pid = p["id"]
            pose[pid] = {"joint_x": round(jx[pid][0], 2), "joint_y": round(jx[pid][1], 2)}
            if v in (p.get("swaps") or {}):
                pose[pid]["swap"] = v
            if SKELETON[pid][col] != SKELETON[pid][1]:
                pose[pid]["z"] = SKELETON[pid][col]
        r.view(v, pose)


# ── the three constructions ───────────────────────────────────────────────

class Kit:
    def __init__(self, r, G):
        self.r, self.G, self.P = r, G, G.P

    def eye_xs(self, v):
        rx = self.P["hr"][0]
        c = self.G.hcx(v)
        return {"side": [c + rx * 0.5], "front": [c - rx * 0.36, c + rx * 0.36],
                "three_quarter": [c + rx * 0.02, c + rx * 0.64]}[v]

    def mouth_x(self, v):
        c, rx = self.G.hcx(v), self.P["hr"][0]
        return {"side": c + rx * 0.56, "front": c, "three_quarter": c + rx * 0.34}[v]


class Rounded(Kit):
    """Blobs: a circle head on a sheet that narrows into a curled wisp, pill arms with mitten ends."""

    def span(self, v):
        return {"side": (-23, 29), "front": (-31, 31), "three_quarter": (-26, 30)}[v]

    def hem(self, v):
        pass

    def hips(self, v):
        x0, x1 = self.span(v)
        c, h = (x0 + x1) / 2 - 1, (x1 - x0) / 2
        tip = TAIL["rounded"][v][1][0]
        self.r.poly(soft([[c - h * 0.95, -74], [c + h * 0.95, -74], [c + h * 0.94, -56], [c + h * 0.62, -40],
                          [tip + 9.5, -28], [tip - 9.5, -29], [c - h * 0.62, -42], [c - h * 0.94, -56]], 9), "$sheet",
                    smooth=True)
        d = -1 if v == "front" else 1  # the shade lies inside the curl's outer edge
        self.r.poly(soft([[c + d * h * 0.74, -56], [c + d * h * 0.56, -41], [tip + d * 8, -30], [tip + d * 1, -26],
                          [tip + d * 5, -38], [c + d * h * 0.46, -48]], 3), "$sheet.shade", smooth=True, stroke="none")

    def spine(self, v):
        x0, x1 = self.span(v)
        self.r.poly(soft([[x0 + 5, -108], [x1 - 3, -108], [x1, -80], [x1 - 1, -54], [x0 + 1, -54], [x0, -80]], 12),
                    "$sheet", smooth=True)

    def head(self, v):
        rx, ry = self.P["hr"]
        cx, cy = self.G.hcx(v), self.P["hy"]
        self.r.ellipse(cx, cy, rx, ry, "$sheet")
        m = self.mouth_x(v)
        self.r.line([[m - 6, cy + 11], [m, cy + 14.5], [m + 6, cy + 11]], "$line", 2.8)

    def eyes(self, v, closed):
        r, (ex, ey), cy = self.r, self.P["eye"], self.P["hy"] - 2
        for x in self.eye_xs(v):
            if closed:
                r.line([[x - ex, cy], [x, cy + 3], [x + ex, cy]], "$eye", 2.8)
            else:
                r.ellipse(x, cy, ex, ey, "$eye", stroke="none")
                r.circle(x + 1.6, cy - 2.4, 1.9, "#ffffff", stroke="none")

    def tail(self, v, i):
        pts = TAIL["rounded"][v]
        for a, b in (((0, 1), (1, 2)), ((2, 3), (3, 4)))[i]:
            (x0, y0, w0), (x1, y1, w1) = pts[a], pts[b]
            self.r.capsule([x0, y0], [x1, y1], w0, w1, "$sheet")

    def arm_upper(self, a, b, _c, tone):
        self.r.capsule(a, b, 10, 9.5, tone)

    def arm_lower(self, _a, b, c, tone):
        self.r.capsule(b, c, 9.5, 9, tone)

    def hand(self, v, s, _a, _b, c, tone):
        self.r.circle(c[0], c[1], 10.5, tone)

    def leg(self, x, y0, y1, tone):
        pass


class Simple(Kit):
    """Cut card: a faceted dome on a straight-sided sheet cut to a folded wisp, tapered-quad arms."""

    def span(self, v):
        return {"side": (-22, 27), "front": (-31, 31), "three_quarter": (-26, 29)}[v]

    def hem(self, v):
        pass

    def hips(self, v):
        x0, x1 = self.span(v)
        tip = TAIL["simple"][v][1][0]
        self.r.poly([[x0, -74], [x1, -74], [x1, -57], [x1 - 10, -40], [tip + 9.5, -27], [tip - 9.5, -28],
                     [x0 + 9, -42], [x0, -57]], "$sheet")
        if v == "front":  # the fold lies away from the curl
            self.r.poly([[x0 + 3.5, -57], [x0 + 10, -42], [tip - 8.5, -29], [tip - 1, -26], [x0 + 17, -46]],
                        "$sheet.shade", stroke="none")
        else:
            self.r.poly([[x1 - 3.5, -57], [x1 - 11, -41], [tip + 8.5, -28], [tip + 1, -25], [x1 - 18, -46]],
                        "$sheet.shade", stroke="none")

    def spine(self, v):
        x0, x1 = self.span(v)
        self.r.poly([[x0 + 5, -114], [x1 - 5, -114], [x1 - 2, -96], [x1, -56], [x0, -56], [x0 + 2, -96]], "$sheet")

    def head(self, v):
        rx, ry = self.P["hr"]
        cx, cy, r = self.G.hcx(v), self.P["hy"], self.r
        k = 0.0 if v == "front" else 0.05
        pts = [[-0.98, 0.35], [-0.96, -0.3], [-0.66, -0.78], [-0.24 + k, -1], [0.24 + k, -1], [0.66 + k, -0.78],
               [0.96 + k, -0.3], [0.98 + k, 0.35], [0.7, 0.92], [-0.7, 0.92]]
        r.poly([[cx + x * rx, cy + y * ry] for x, y in pts], "$sheet")
        m = self.mouth_x(v)
        r.line([[m - 5, cy + 8.5], [m, cy + 11], [m + 5, cy + 8.5]], "$line", 2.2)

    def eyes(self, v, closed):
        r, (ex, ey), cy = self.r, self.P["eye"], self.P["hy"] - 2
        for x in self.eye_xs(v):
            if closed:
                r.line([[x - ex, cy], [x, cy + 2], [x + ex, cy]], "$eye", 2.2, smooth=False)
            else:
                r.ellipse(x, cy, ex, ey, "$eye", stroke="none")

    def tail(self, v, i):
        pts = TAIL["simple"][v]
        self.r.poly(tail_piece(pts, *((0, 2), (2, 3))[i]), "$sheet")

    @staticmethod
    def quad(a, b, w0, w1, ext0=0.0, ext1=0.0):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        ux, uy = dx / n, dy / n
        a = (a[0] - ux * ext0, a[1] - uy * ext0)
        b = (b[0] + ux * ext1, b[1] + uy * ext1)
        return [[a[0] - uy * w0 / 2, a[1] + ux * w0 / 2], [b[0] - uy * w1 / 2, b[1] + ux * w1 / 2],
                [b[0] + uy * w1 / 2, b[1] - ux * w1 / 2], [a[0] + uy * w0 / 2, a[1] - ux * w0 / 2]]

    def arm_upper(self, a, b, _c, tone):
        self.r.poly(self.quad(a, b, 17, 15.5, 5, 4), tone)

    def arm_lower(self, _a, b, c, tone):
        self.r.poly(self.quad(b, c, 15.5, 14, 4, 3), tone)

    def hand(self, v, s, _a, b, c, tone):
        q = self.quad(b, c, 14, 15, -22, 11)
        lo, hi = q[1], q[2]
        dx, dy = (hi[0] - lo[0]) * 0.24, (hi[1] - lo[1]) * 0.24
        ux, uy = (lo[0] - q[0][0]) * 0.2, (lo[1] - q[0][1]) * 0.2
        self.r.poly([q[0], [lo[0] - ux, lo[1] - uy], [lo[0] + dx, lo[1] + dy], [hi[0] - dx, hi[1] - dy],
                     [hi[0] - ux, hi[1] - uy], q[3]], tone)

    def leg(self, x, y0, y1, tone):
        pass


class Professional(Kit):
    """A slim spirit at real ratios: small head, shoulders, a falling sheet with a torn hem, bell sleeves."""

    def hem(self, v):
        w = {"side": 20, "front": 23, "three_quarter": 21.5}[v]
        self.r.poly(soft([[-w, -50], [w, -50], [w * 0.9, -26], [-w * 0.9, -26]], 4), "$sheet.shade", smooth=True)

    def hips(self, v):
        # a sheet falling from the chest, its torn hem in uneven soft points
        w = {"side": 20, "front": 24, "three_quarter": 22}[v]
        r = self.r
        r.poly(soft([[-w * 0.84, -92], [w * 0.84, -92], [w * 0.94, -64], [w * 1.12, -36], [w * 1.2, -14],
                     [w * 0.72, -27], [w * 0.3, -9], [-w * 0.12, -28], [-w * 0.6, -13], [-w * 0.92, -30],
                     [-w * 1.02, -60]], 4, count=90), "$sheet", smooth=True)
        r.poly(soft([[w * 0.74, -76], [w * 0.98, -36], [w * 1.04, -21], [w * 0.74, -31], [w * 0.6, -44]], 2.5),
               "$sheet.shade", smooth=True, stroke="none")
        r.poly(soft([[w * 0.02, -66], [w * 0.2, -36], [w * 0.02, -32], [-w * 0.1, -42]], 2), "$sheet.shade",
               smooth=True, stroke="none")

    def spine(self, v):
        r = self.r
        if v == "side":
            pts = [[-7, -129], [9, -129], [12, -119], [16, -106], [17, -88], [17, -72], [-17, -72], [-17, -92],
                   [-16, -110], [-10, -120]]
        else:
            w = 22 if v == "front" else 20
            pts = [[-8, -129], [8, -129], [10, -121], [w * 0.8, -116], [w, -106], [w * 0.92, -88], [w * 0.9, -72],
                   [-w * 0.9, -72], [-w * 0.92, -88], [-w, -106], [-w * 0.8, -116], [-10, -121]]
        r.poly(soft(pts, 5, count=60), "$sheet", smooth=True)
        x = 12 if v == "side" else 15
        r.poly(soft([[x - 1, -104], [x + 2, -90], [x, -74], [x - 4, -84]], 2), "$sheet.shade", smooth=True,
               stroke="none")
        r.ellipse(-x + 1, -107, 1.8, 6, "$sheet.light", rotate=14, stroke="none")

    def head(self, v):
        rx, ry = self.P["hr"]
        cx, cy, r, f = self.G.hcx(v), self.P["hy"], self.r, self.G.face(v)
        pts = [[-0.98, 0.05], [-0.86, -0.55], [-0.4, -0.96], [0.2, -1.0], [0.76, -0.68], [1.0, -0.05],
               [0.9 + 0.08 * f, 0.45], [0.5 + 0.15 * f, 0.94], [-0.45, 0.96], [-0.88, 0.6]]
        r.poly(even(soft([[cx + x * rx, cy + y * ry] for x, y in pts], 5), 2), "$sheet", smooth=True)
        r.ellipse(cx - rx * 0.5, cy - ry * 0.55, rx * 0.12, ry * 0.26, "$sheet.light", rotate=36, stroke="none")
        m = self.mouth_x(v)
        r.line([[m - 3.2, cy + 5.6], [m, cy + 7], [m + 3.2, cy + 5.6]], "$line", 1.4)

    def eyes(self, v, closed):
        r, (ex, ey), cy = self.r, self.P["eye"], self.P["hy"] - 1
        for x in self.eye_xs(v):
            if closed:
                r.line([[x - ex, cy], [x, cy + 1.1], [x + ex, cy]], "$eye", 1.4)
            else:
                r.ellipse(x, cy, ex, ey, "$eye", stroke="none")
                r.circle(x + 0.6, cy - 1.0, 1.0, "#ffffff", stroke="none")

    def tail(self, v, i):
        pts = curve(TAIL["professional"][v])
        self.r.poly(tail_piece(pts, *((0, 13), (11, len(pts) - 1))[i]), "$sheet", smooth=True)

    def arm_upper(self, a, b, _c, tone):
        self.r.poly(even(soft(Simple.quad(a, b, 12, 12, 4, 3), 3), 2), tone, smooth=True)

    def arm_lower(self, _a, b, c, tone):
        self.r.poly(even(soft(Simple.quad(b, c, 11.5, 18, 4, 2), 2.5), 2), tone, smooth=True)

    def hand(self, v, s, _a, b, c, tone):
        # a mitt with a thumb, thumb forward (front view: towards the body)
        n = math.hypot(c[0] - b[0], c[1] - b[1]) or 1
        ux, uy = (c[0] - b[0]) / n, (c[1] - b[1]) / n
        t = 1 if v != "front" else (1 if s == "r" else -1)
        nx, ny = uy * t, -ux * t

        def at(a, o):
            return [c[0] + ux * a + nx * o, c[1] + uy * a + ny * o]
        self.r.poly(soft([at(-2, -3.6), at(-2, 3.6), at(6, 4.6), at(13, 2.6), at(14, -1.5), at(6, -4.4)], 2),
                    tone, smooth=True)
        self.r.poly(soft([at(0, 2), at(3, 6.4), at(8, 7), at(8, 4.6), at(5, 2)], 1.2), tone, smooth=True)

    def leg(self, x, y0, y1, tone):
        self.r.poly(soft([[x - 9, y0 - 3], [x + 9, y0 - 3], [x + 7, y1 + 4], [x - 7, y1 + 4]], 3), tone, smooth=True)


KITS = {"rounded": Rounded, "simple": Simple, "professional": Professional}


def build(style: str) -> Rig:
    import _faces
    P = dict(PROPS[style], style=style)
    G = Geo(P)
    r = Rig("Ghost", "biped", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, ground=[0, 0], **META)
    build_body(r, KITS[style](r, G), G, P)
    r.data["merge_outline"] = ["hem", "spine", "head", "tail_1", "tail_2", "leg_upper_l", "leg_lower_l",
                               "leg_upper_r", "leg_lower_r"]
    if style != "professional":  # the arm grows out of the sheet: no ring round the shoulder
        r.data["merge_outline"] += ["arm_upper_r", "arm_upper_l"]
    set_views(r, G, P)
    _faces.add(r, style)
    r.state("plain", {})
    forward = (-58, -34) if style == "professional" else (-30, -12)
    for v, (near, far) in {"side": forward, "front": (102, -102), "three_quarter": (-102, 102)}.items():
        r.state("spooky" if v == "side" else f"spooky@{v}", {
            "raise_r": {"rotate": near}, "raise_l": {"rotate": far}, "eye_r": {"swap": "wide"},
            "mouth": {"swap": "open"}})
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} friendly white ghost, side view facing right; three-quarter and front views; "
                             "hovers over the ground, a sheet body "
                             + ("with a torn hem and a trailing wisp" if style == "professional" else
                                "narrowing into a curled wisp") + ", short arms; "
                             "states plain, spooky (arms up, mouth open).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I2", "ghost"))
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
        sheet.save(os.path.join(a.out, f"ghost-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
