#!/usr/bin/env python3
"""The poodle in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS per style + joints(P) + draw_<style>(r, J, P)
+ build(style).

    python scripts/dev/assets/items/poodle.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/poodle.py --style simple --save  # check, and save when the self-check is clear

White standard poodle in a show clip: puffy topknot, long tufted ears, a big chest mane, clipped hindquarters,
slim legs with puff bracelets above the paws, a tail carried up with a pom-pom. Paw plan; the dog's bone structure
(same joints and parents) so dog clips retarget. Each style draws its own masses: rounded = overlapping circles
and pills, simple = faceted card shapes and tapered quads, professional = lobed realistic contours.
Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, bounds, chord_split, crescent  # noqa: E402

META = dict(id="poodle", name="poodle", emoji="1F429", group="animals_nature", subgroup="animal-mammal",
            tags=["poodle", "dog", "animal", "mammal", "pet", "show dog", "canine"], kind="creature",
            template="quadruped", plan="paw", drawn="side", main="fur", tier=2)
REAL_H = 80
REAL_D = 32

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1), "tail_2": ("tail_1", -5),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 1), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": -3, "arm_upper_r": -3, "arm_lower_l": -2, "arm_lower_r": -2, "hand_l": -1, "hand_r": -1,
           "ear_l": 7, "ear_r": 7, "tail_1": -10, "tail_2": -11, "leg_upper_l": -12, "leg_upper_r": -12,
           "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12, "foot_r": -12}
PROPS = {
    "rounded": {"bl": 62, "bh": 30, "leg": 38, "head": 50, "nk": 20, "lw": 12, "tl": 22, "far": 7, "cw": 60},
    "simple": {"bl": 66, "bh": 28, "leg": 46, "head": 40, "nk": 26, "lw": 9.5, "tl": 26, "far": 7, "cw": 54},
    "professional": {"bl": 74, "bh": 26, "leg": 56, "head": 28, "nk": 34, "lw": 7.5, "tl": 30, "far": 6, "cw": 48},
}
FRONT_DROP = 0.22


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    bl, bh, leg, hd, far = P["bl"], P["bh"], P["leg"], P["head"], P["far"]
    T = -(leg + bh)
    hx, hy = bl * 0.44, T - P["nk"]
    tl = P["tl"]
    t1 = (-bl * 0.44, T + bh * 0.08)
    t2 = (t1[0] - tl * 0.34, t1[1] - tl * 0.86)
    J = {"hips": (-bl * 0.22, T + bh * 0.5), "chest": (bl * 0.18, T + bh * 0.5), "neck": (bl * 0.3, T + bh * 0.1),
         "head": (hx - hd * 0.2, hy + hd * 0.4), "eye_r": (hx + hd * 0.2, hy - hd * 0.06),
         "ear_r": (hx - hd * 0.16, hy - hd * 0.18), "ear_l": (hx - hd * 0.26, hy - hd * 0.2),
         "tail_1": t1, "tail_2": t2, "_pom": (t2[0] - tl * 0.1, t2[1] - tl * 0.22), "_h": (hx, hy), "_T": (0, T)}
    for s, dx in (("l", -far), ("r", 0)):
        ax = bl * 0.3 + dx
        J[f"arm_upper_{s}"] = (ax, T + bh * 0.38)
        J[f"arm_lower_{s}"] = (ax - 1, -leg * 0.6)
        J[f"hand_{s}"] = (ax, -leg * 0.26)
    for s, dx in (("l", far * 1.2), ("r", 0)):
        gx = -bl * 0.3 + dx
        J[f"leg_upper_{s}"] = (gx, T + bh * 0.45)
        J[f"leg_lower_{s}"] = (gx + bl * 0.08, -leg * 0.62)
        J[f"foot_{s}"] = (gx - bl * 0.05, -leg * 0.26)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
    return r.view("front", pose)


def seg(a, b, w0, w1, ext=2.0, cap=0.0):
    """A tapered limb outline from joint a to b, reaching ext past a into the parent."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    a2 = (a[0] - ux * ext, a[1] - uy * ext)
    b2 = (b[0] + ux * ext * 0.5, b[1] + uy * ext * 0.5)
    pts = [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2]]
    if cap:
        pts.append([b2[0] + ux * w1 * cap, b2[1] + uy * w1 * cap])
    pts += [[b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]
    if cap:
        pts.append([a2[0] - ux * w0 * cap, a2[1] - uy * w0 * cap])
    return pts


def ring(cx, cy, rx, ry, n=14, rot=0.0, phase=0.0):
    """An ellipse as a polygon (n points; rot degrees)."""
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for i in range(n):
        a = 2 * math.pi * (i + phase) / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append([cx + x * c - y * s, cy + x * s + y * c])
    return out


class Rounded:
    """Squeezy toy: puffs = a core blob ringed by overlapping circles, limbs = pills, paws = ovals."""
    name = "rounded"
    bumps = {8: 6, 7: 5, 6: 4, 5: 0}

    def puff(self, r, cx, cy, rx, ry, fill, n=7, **kw):
        n = self.bumps.get(n, n)
        if not n:
            r.ellipse(cx, cy, rx, ry, fill, **kw)
            return
        k = min(rx, ry) * 0.42
        r.ellipse(cx, cy, rx - k * 0.5, ry - k * 0.5, fill, **kw)
        for i in range(n):
            a = 2 * math.pi * (i + 0.5) / n - math.pi / 2
            r.circle(cx + (rx - k) * math.cos(a), cy + (ry - k) * math.sin(a), k, fill, **kw)

    def blob(self, r, cx, cy, rx, ry, fill, rot=0, **kw):
        r.ellipse(cx, cy, rx, ry, fill, rotate=rot, **kw)

    def limb(self, r, a, b, w0, w1, fill, ext=2.0):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1.0
        r.capsule((a[0] - dx / n * ext * 0.5, a[1] - dy / n * ext * 0.5), b, w0 / 2, w1 / 2, fill)

    def paw(self, r, x, w, h, fill, front=True):
        r.ellipse(x + (w * 0.16 if front else 0), -h * 0.5, w * 0.6, h * 0.5, fill)

    def muzzle(self, r, hx, hy, hd, fill):
        r.ellipse(hx + hd * 0.56, hy + hd * 0.16, hd * 0.36, hd * 0.21, fill, rotate=8)

    def hind(self, r, P, fill):
        bl, bh, leg = P["bl"], P["bh"], P["leg"]
        T = -(leg + bh)
        r.ellipse(-bl * 0.14, T + bh * 0.5, bl * 0.36, bh * 0.48, fill)


class Simple:
    """Cut card: puffs = faceted zigzag cards, limbs = tapered quads, paws = flat blocks."""
    name = "simple"

    def puff(self, r, cx, cy, rx, ry, fill, n=7, **kw):
        pts = []
        for i in range(2 * n):
            a = math.pi * i / n - math.pi / 2
            k = 1.0 if i % 2 == 0 else 0.8
            pts.append([cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)])
        r.poly(pts, fill, **kw)

    def blob(self, r, cx, cy, rx, ry, fill, rot=0, **kw):
        r.poly(ring(cx, cy, rx, ry, 10, rot, 0.5), fill, **kw)

    def limb(self, r, a, b, w0, w1, fill, ext=2.0):
        r.poly(seg(a, b, w0, w1, ext=ext), fill)

    def paw(self, r, x, w, h, fill, front=True):
        if not front:
            pts = [[x - w / 2, 0], [x - w / 2, -h * 0.7], [x - w * 0.3, -h], [x + w * 0.3, -h], [x + w / 2, -h * 0.7],
                   [x + w / 2, 0]]
        else:
            pts = [[x - w * 0.42, 0], [x - w * 0.42, -h * 0.8], [x - w * 0.15, -h], [x + w * 0.45, -h * 0.85],
                   [x + w * 0.78, -h * 0.35], [x + w * 0.78, 0]]
        r.poly(pts, fill)

    def muzzle(self, r, hx, hy, hd, fill):
        r.poly([[hx + hd * 0.16, hy - hd * 0.12], [hx + hd * 0.62, hy - hd * 0.04], [hx + hd * 0.9, hy + hd * 0.06],
                [hx + hd * 0.92, hy + hd * 0.2], [hx + hd * 0.78, hy + hd * 0.32], [hx + hd * 0.2, hy + hd * 0.36]],
               fill)

    def hind(self, r, P, fill):
        bl, bh, leg = P["bl"], P["bh"], P["leg"]
        T = -(leg + bh)
        r.poly([[bl * 0.12, T + 2], [-bl * 0.1, T - 1], [-bl * 0.32, T - 1], [-bl * 0.46, T + bh * 0.18],
                [-bl * 0.5, T + bh * 0.48], [-bl * 0.44, T + bh * 0.82], [-bl * 0.28, -leg + 1],
                [-bl * 0.02, -leg - bh * 0.18], [bl * 0.14, -leg - bh * 0.12]], fill)


class Professional:
    """Stock clipart: puffs = smooth lobed contours, limbs = tapered contours with soft ends."""
    name = "professional"

    def puff(self, r, cx, cy, rx, ry, fill, n=7, **kw):
        m = n * 6
        pts = []
        for i in range(m):
            a = 2 * math.pi * i / m - math.pi / 2
            k = 1.0 + 0.06 * math.cos(n * a + math.pi / 2)
            pts.append([cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)])
        r.poly(pts, fill, smooth=True, **kw)

    def blob(self, r, cx, cy, rx, ry, fill, rot=0, **kw):
        r.poly(ring(cx, cy, rx, ry, 20, rot), fill, smooth=True, **kw)

    def limb(self, r, a, b, w0, w1, fill, ext=2.0):
        r.poly(seg(a, b, w0, w1, ext=ext, cap=0.3), fill, smooth=True)

    def paw(self, r, x, w, h, fill, front=True):
        if not front:
            r.ellipse(x, -h * 0.5, w * 0.5, h * 0.5, fill)
        else:
            r.ellipse(x + w * 0.2, -h * 0.5, w * 0.6, h * 0.5, fill)

    def muzzle(self, r, hx, hy, hd, fill):
        r.poly([[hx + hd * 0.1, hy - hd * 0.16], [hx + hd * 0.6, hy - hd * 0.06], [hx + hd * 0.98, hy + hd * 0.06],
                [hx + hd * 1.04, hy + hd * 0.18], [hx + hd * 0.9, hy + hd * 0.3], [hx + hd * 0.5, hy + hd * 0.36],
                [hx + hd * 0.1, hy + hd * 0.4]], fill, smooth=True)

    def hind(self, r, P, fill):
        bl, bh, leg = P["bl"], P["bh"], P["leg"]
        T = -(leg + bh)
        r.poly([[bl * 0.12, T + 2], [-bl * 0.1, T], [-bl * 0.34, T], [-bl * 0.47, T + bh * 0.22],
                [-bl * 0.5, T + bh * 0.5], [-bl * 0.44, T + bh * 0.84], [-bl * 0.28, -leg + 1],
                [-bl * 0.04, -leg - bh * 0.2], [bl * 0.14, -leg - bh * 0.14]], fill, smooth=True)


def _draw(r, J, P, K, look):
    bl, bh, leg, hd, lw = P["bl"], P["bh"], P["leg"], P["head"], P["lw"]
    T = -(leg + bh)
    hx, hy = J["_h"]
    fy = hy + hd * FRONT_DROP
    W = P["cw"]

    part(r, J, "hips")
    K.hind(r, P, "$fur")
    look["shade_hind"](r, P)
    r.draw("front").draw()

    mc = (bl * 0.24, T + bh * 0.3)
    mr = (bl * 0.31, bh * 0.86)
    part(r, J, "chest")
    K.puff(r, mc[0], mc[1], mr[0], mr[1], "$fur", n=7)
    look["shade_puff"](r, mc, mr)
    r.draw("front")
    fmc, fmr = (0, T + bh * 0.5), (W * 0.52, bh * 1.15)
    K.puff(r, fmc[0], fmc[1], fmr[0], fmr[1], "$fur", n=8)
    look["shade_puff"](r, fmc, fmr)
    r.draw()

    nc = (hx - hd * 0.32, (T + hy) / 2 + hd * 0.12)
    nr = (hd * 0.5, (T - hy) / 2 + hd * 0.12)
    part(r, J, "neck")
    K.puff(r, nc[0], nc[1], nr[0], nr[1], "$fur", n=5)
    r.draw("front")
    K.puff(r, 0, fy + hd * 0.5, W * 0.4, hd * 0.36, "$fur", n=6)
    r.draw()

    part(r, J, "head")
    K.puff(r, hx - hd * 0.1, hy - hd * 0.46, hd * 0.5, hd * 0.36, "$fur", n=6)
    K.blob(r, hx, hy, hd * 0.46, hd * 0.4, "$fur")
    K.muzzle(r, hx, hy, hd, "$fur")
    look["nose"](r, hx + hd * look["nose_x"], hy + hd * 0.08, hd)
    r.line(look["mouth_pts"](hx, hy, hd), "$line", look["mouth"])
    if look.get("gloss"):
        r.ellipse(hx - hd * 0.24, hy - hd * 0.62, hd * 0.18, hd * 0.06, "$fur.light", rotate=-10, stroke="none")
    r.draw("front")
    K.puff(r, 0, fy - hd * 0.5, hd * 0.56, hd * 0.38, "$fur", n=7)
    K.blob(r, 0, fy, hd * 0.44, hd * 0.42, "$fur")
    K.blob(r, 0, fy + hd * 0.3, hd * 0.24, hd * 0.2, "$fur")
    look["nose"](r, 0, fy + hd * 0.24, hd, front=True)
    r.line([[-hd * 0.1, fy + hd * 0.39], [0, fy + hd * 0.43], [hd * 0.1, fy + hd * 0.39]], "$line", look["mouth"])
    if look.get("gloss"):
        r.ellipse(-hd * 0.2, fy - hd * 0.66, hd * 0.16, hd * 0.05, "$fur.light", rotate=-8, stroke="none")
    r.draw()

    ex, ey = J["eye_r"]
    fey = fy - hd * 0.04
    part(r, J, "eye_r")
    look["eye"](r, ex, ey, hd)
    r.draw("front")
    for e in (-hd * 0.19, hd * 0.19):
        look["eye"](r, e, fey, hd)
    r.draw("closed")
    look["blink"](r, ex, ey, hd)
    r.draw("closed@front")
    for e in (-hd * 0.19, hd * 0.19):
        look["blink"](r, e, fey, hd)
    r.draw()

    # ears: long, hanging, tufted (the near one over the cheek, the far one peeking behind the skull)
    er = (hd * look.get("ear_w", 0.25), hd * look.get("ear_len", 0.56))
    part(r, J, "ear_l")
    K.puff(r, hx - hd * 0.42, hy + hd * 0.24, er[0] * 0.9, er[1] * 0.9, "$ear.shade", n=5)
    r.draw("front")
    K.puff(r, hd * 0.48, fy + hd * 0.34, er[0], er[1], "$ear", n=5)
    r.draw()
    part(r, J, "ear_r")
    K.puff(r, hx - hd * 0.2, hy + hd * 0.36, er[0], er[1], "$ear", n=5)
    r.draw("front")
    K.puff(r, -hd * 0.48, fy + hd * 0.34, er[0], er[1], "$ear", n=5)
    r.draw()

    t1, t2, pom = J["tail_1"], J["tail_2"], J["_pom"]
    part(r, J, "tail_1")
    K.limb(r, t1, t2, lw * 0.95, lw * 0.7, "$fur", ext=6)
    r.draw("front").draw()
    part(r, J, "tail_2")
    pr = P["tl"] * look.get("pom", 0.36)
    K.puff(r, pom[0], pom[1], pr, pr, "$fur", n=6)
    r.draw("front").draw()

    for s in ("l", "r"):
        far = s == "l"
        fill = "$fur.shade" if far else "$fur"
        sx = 1 if far else -1
        fx = sx * W * look.get("front_leg_x", 0.36)
        sh, el, wr = J[f"arm_upper_{s}"], J[f"arm_lower_{s}"], J[f"hand_{s}"]
        br = (lw * look.get("brx", 1.45), leg * 0.14)
        part(r, J, f"arm_upper_{s}")
        K.limb(r, sh, el, lw * 1.4, lw * 1.05, fill, ext=6)
        r.draw("front")
        K.limb(r, (fx, sh[1]), (fx, el[1]), lw * 1.2, lw * 1.05, "$fur", ext=2)
        r.draw()
        part(r, J, f"arm_lower_{s}")
        K.limb(r, el, wr, lw * 1.0, lw * 0.85, fill, ext=3)
        r.draw("front")
        K.limb(r, (fx, el[1]), (fx, wr[1]), lw * 1.05, lw * 0.9, "$fur", ext=3)
        r.draw()
        part(r, J, f"hand_{s}")
        K.paw(r, wr[0] + 1, lw * 1.5, lw * 0.75, fill)
        K.puff(r, wr[0], wr[1] + br[1] * 0.5, br[0], br[1], fill, n=5)
        r.draw("front")
        K.paw(r, fx, lw * 1.4, lw * 0.75, "$fur", front=False)
        K.puff(r, fx, wr[1] + br[1] * 0.5, br[0], br[1], "$fur", n=5)
        r.draw()

        hp, kn, hk = J[f"leg_upper_{s}"], J[f"leg_lower_{s}"], J[f"foot_{s}"]
        thigh = [[hp[0] - bl * 0.16, hp[1] - bh * 0.18], [hp[0] + bl * 0.08, hp[1] - bh * 0.3],
                 [kn[0] + lw * 0.75, kn[1] - 2], [kn[0] + lw * 0.3, kn[1] + lw * 0.6], [kn[0] - lw * 0.75, kn[1] + 1],
                 [hp[0] - bl * 0.16, -leg - bh * 0.04]]
        part(r, J, f"leg_upper_{s}")
        look["thigh"](r, thigh, fill)
        r.draw("front").draw()
        part(r, J, f"leg_lower_{s}")
        K.limb(r, kn, hk, lw * 1.15, lw * 0.85, fill, ext=4)
        r.draw("front").draw()
        part(r, J, f"foot_{s}")
        K.limb(r, hk, (hk[0] + 1, -lw * 0.5), lw * 0.85, lw * 0.8, fill, ext=3)
        K.paw(r, hk[0] + 2, lw * 1.5, lw * 0.75, fill)
        K.puff(r, hk[0] + 1, hk[1] + br[1] * 0.4, br[0], br[1], fill, n=5)
        r.draw("front")
        hf = fx + sx * lw * 0.9
        K.paw(r, hf, lw * 1.2, lw * 0.65, "$fur.shade", front=False)
        r.draw()


def _blink(width):
    def blink(r, x, y, hd):
        r.line([[x - hd * 0.08, y], [x, y + hd * 0.05], [x + hd * 0.08, y]], "$eye", width)
    return blink


def _eye_dot(r, x, y, hd):
    r.ellipse(x, y, hd * 0.085, hd * 0.11, "$eye", stroke="none")
    r.circle(x + hd * 0.03, y - hd * 0.045, max(2.5, hd * 0.038), "#ffffff", stroke="none")


def _eye_plain(r, x, y, hd):
    r.ellipse(x, y, hd * 0.08, hd * 0.095, "$eye", stroke="none")


def _eye_oval(r, x, y, hd):
    r.ellipse(x, y, hd * 0.065, hd * 0.08, "$eye", stroke="none")
    r.circle(x + hd * 0.02, y - hd * 0.03, hd * 0.032, "#ffffff", stroke="none")


def _nose_round(r, x, y, hd, front=False):
    r.ellipse(x, y, hd * (0.11 if front else 0.08), hd * 0.07, "$nose", stroke="none")


def _nose_block(r, x, y, hd, front=False):
    w, h = hd * (0.12 if front else 0.08), hd * 0.08
    r.poly([[x - w, y - h * 0.6], [x + w, y - h * 0.6], [x + w * 0.7, y + h * 0.4], [x, y + h * 0.7],
            [x - w * 0.7, y + h * 0.4]], "$nose", stroke="none")


def _none(*_a, **_k):
    return None


def _chord_puff(r, c, rad):
    """Simple: one straight chord cuts the lower right of a (convex, inset) copy of the puff."""
    inner = ring(c[0], c[1], rad[0] * 0.8, rad[1] * 0.8, 12, 0, 0.5)
    _lit, dark = chord_split(inner, (c[0] - rad[0], c[1] + rad[1] * 0.75), (c[0] + rad[0], c[1] - rad[1] * 0.1),
                             least=4)
    if dark:
        r.poly(dark, "$fur.shade", stroke="none")


def _chord_hind(r, P):
    bl, bh, leg = P["bl"], P["bh"], P["leg"]
    T = -(leg + bh)
    inner = [[-bl * 0.1, T + 3], [-bl * 0.3, T + 3], [-bl * 0.43, T + bh * 0.22], [-bl * 0.46, T + bh * 0.48],
             [-bl * 0.4, T + bh * 0.78], [-bl * 0.26, -leg - 2], [-bl * 0.04, -leg - bh * 0.22]]
    _lit, dark = chord_split(inner, (-bl * 0.5, -leg - 1), (-bl * 0.02, T + bh * 0.4), least=4)
    if dark:
        r.poly(dark, "$fur.shade", stroke="none")


def _crescent_puff(r, c, rad):
    """Professional: one hard underside shade hugging the lower right of the puff."""
    r.poly(crescent(c[0], c[1], rad[0] * 0.86, rad[1] * 0.86, 20, 150, rad[1] * 0.3), "$fur.shade", smooth=True,
           stroke="none")


def _under_hind(r, P):
    bl, bh, leg = P["bl"], P["bh"], P["leg"]
    T = -(leg + bh)
    r.poly([[-bl * 0.42, T + bh * 0.72], [-bl * 0.27, -leg - 1.5], [-bl * 0.04, -leg - bh * 0.22],
            [bl * 0.0, -leg - bh * 0.4], [-bl * 0.24, -leg - bh * 0.24], [-bl * 0.36, T + bh * 0.62]],
           "$fur.shade", smooth=True, stroke="none")


def draw_rounded(r, J, P):
    K = Rounded()

    def thigh(r, pts, fill):
        hp = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        r.ellipse(hp[0], hp[1], P["bl"] * 0.15, P["bh"] * 0.42, fill, rotate=-12)
    _draw(r, J, P, K, {"shade_hind": _none, "shade_puff": _none, "nose": _nose_round, "nose_x": 0.78,
                       "eye": _eye_dot, "blink": _blink(2.8), "mouth": 2.6, "thigh": thigh, "pom": 0.42, "ear_len": 0.42, "ear_w": 0.2,
                       "mouth_pts": lambda hx, hy, hd: [[hx + hd * 0.84, hy + hd * 0.26],
                                                        [hx + hd * 0.7, hy + hd * 0.3],
                                                        [hx + hd * 0.56, hy + hd * 0.27]],
                       "front_leg_x": 0.38})


def draw_simple(r, J, P):
    K = Simple()
    _draw(r, J, P, K, {"shade_hind": _chord_hind, "shade_puff": _chord_puff, "nose": _nose_block, "nose_x": 0.82,
                       "eye": _eye_plain, "blink": _blink(2.6), "mouth": 2.4, "pom": 0.4,
                       "thigh": lambda r, pts, fill: r.poly(pts, fill),
                       "mouth_pts": lambda hx, hy, hd: [[hx + hd * 0.86, hy + hd * 0.26],
                                                        [hx + hd * 0.66, hy + hd * 0.3],
                                                        [hx + hd * 0.48, hy + hd * 0.28]],
                       "front_leg_x": 0.4})


def draw_professional(r, J, P):
    K = Professional()
    _draw(r, J, P, K, {"shade_hind": _under_hind, "shade_puff": _crescent_puff, "nose": _nose_round,
                       "nose_x": 0.94, "eye": _eye_oval, "blink": _blink(2), "mouth": 1.5, "gloss": True, "pom": 0.34,
                       "thigh": lambda r, pts, fill: r.poly(pts, fill, smooth=True),
                       "mouth_pts": lambda hx, hy, hd: [[hx + hd * 0.94, hy + hd * 0.28],
                                                        [hx + hd * 0.74, hy + hd * 0.33],
                                                        [hx + hd * 0.52, hy + hd * 0.34]],
                       "front_leg_x": 0.38})


COLOURS = {
    "rounded": {"fur": "#fbf7f0", "ear": "#efe3d0", "nose": "#2b2118", "eye": "#2b2118", "line": "#3d3833"},
    "simple": {"fur": "#f7f2e8", "ear": "#eadfcc", "nose": "#2b2118", "eye": "#2b2118", "line": "#5c564c"},
    "professional": {"fur": "#f4efe6", "ear": "#e6dccb", "nose": "#262b33", "eye": "#262b33", "line": "#4e4a42"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
STYLES = ("rounded", "simple", "professional")


def build_body(style: str) -> Rig:
    """One style of the poodle: the shared skeleton and metadata, that style's drawing."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Poodle", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META, size_cm=REAL_H)
    DRAW[style](r, J, P)
    r.data["merge_outline"] = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
    r = front_view(r)
    r.ground(centre=False)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, **META, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0)), "d": REAL_D})
    r.data["description"] = (f"{style.capitalize()} white standard poodle in a show clip (topknot, ear tufts, chest "
                             "mane, ankle bracelets, pom-pom tail), side view facing right; front view; trots, "
                             "blinks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "poodle"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or STYLES:
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"poodle-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
