#!/usr/bin/env python3
"""Rabbit in every style (rounded, simple, professional) from one shared structure, built by following the
asset prompt (Manual/Agent/Guides/Making assets) as an item agent would. The asset prompt's worked example
(ASSET_WORKED_EXAMPLE): its packs are the only ones kept across rebuilds.

    python scripts/dev/assets/items/rabbit.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/rabbit.py --style simple --save  # check, save when the self-check is clear

Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
Sitting rabbit: high round rump, big haunch over a long flat hind foot, short straight front legs, head up,
long ears leaning back, puff tail.
"""
from __future__ import annotations

import argparse
import os
import math
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

META = dict(id="rabbit", name="rabbit", emoji="1F407", group="animals_nature", subgroup="animal-mammal",
            tags=["rabbit", "bunny", "animal", "mammal", "pet"], kind="creature", template="quadruped", size_cm=30,
            plan="hopping", drawn="side", main="fur", tier=1, aliases=["bunny"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "head": ("chest", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", -4),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -21), "foot_l": ("leg_lower_l", -19),
    "arm_upper_r": ("chest", 1), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 18), "leg_lower_r": ("leg_upper_r", 17), "foot_r": ("leg_lower_r", 0.5),
}
FRONT_Z = {"leg_upper_l": 1, "leg_upper_r": 1, "leg_lower_l": 1, "leg_lower_r": 1, "foot_l": 4, "foot_r": 4,
           "arm_upper_l": 20, "arm_upper_r": 20, "arm_lower_l": 21, "arm_lower_r": 21, "hand_l": 22, "hand_r": 22,
           "ear_l": 3, "ear_r": 3, "tail_1": -10}
PROPS = {
    "rounded": {"bl": 76, "bh": 52, "leg": 15, "head": 46, "ear": 38, "far": 6, "smooth": True},
    "simple": {"bl": 78, "bh": 50, "leg": 16, "head": 35, "ear": 40, "far": 6, "smooth": False},
    "professional": {"bl": 96, "bh": 52, "leg": 17, "head": 33, "ear": 40, "far": 7, "smooth": True},
}


def joints(P):
    bl, bh, leg, hd = P["bl"], P["bh"], P["leg"], P["head"]
    hx, hy = bl * 0.36, -(bh * 0.86 + hd * 0.3)
    J = {"hips": (-bl * 0.12, -bh * 0.5), "chest": (bl * 0.16, -bh * 0.6), "head": (bl * 0.27, -bh * 0.84),
         "eye_r": (hx + hd * 0.18, hy - hd * 0.1), "ear_l": (hx - hd * 0.36, hy - hd * 0.36),
         "ear_r": (hx - hd * 0.22, hy - hd * 0.38), "tail_1": (-bl * 0.47, -bh * 0.62), "_hx": (hx, hy)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        ax = bl * 0.27 + dx
        J[f"arm_upper_{s}"] = (ax, -(leg + 4))
        J[f"arm_lower_{s}"] = (ax, -leg * 0.5)
        J[f"hand_{s}"] = (ax, -4)
        J[f"leg_upper_{s}"] = (-bl * 0.16 + dx, -bh * 0.45)
        J[f"leg_lower_{s}"] = (-bl * 0.18 + dx, -bh * 0.16)
        J[f"foot_{s}"] = (-bl * 0.3 + dx, -5)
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


def chamfer(pts, c):
    """Each corner cut by c along both edges (simple's crisp facets, small corners)."""
    out = []
    for i, p in enumerate(pts):
        for q in (pts[i - 1], pts[(i + 1) % len(pts)]):
            d = math.hypot(q[0] - p[0], q[1] - p[1]) or 1
            k = min(c, d * 0.3) / d
            out.append([p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k])
    return out


def quad(cx, cy, w0, w1, h, dx=0.0):
    return [[cx - w0 / 2, cy], [cx + w0 / 2, cy], [cx + dx + w1 / 2, cy + h], [cx + dx - w1 / 2, cy + h]]


def body(r, J, P, S):
    """The shared silhouette (body, haunches, feet, front legs, ears, tail) in every view; S = style switches."""
    bl, bh, leg, hd, sm = P["bl"], P["bh"], P["leg"], P["head"], P["smooth"]
    hx, hy = J["_hx"]
    sh = "$fur.shade"
    if S.get("block"):
        back = [[-bl * 0.4, -bh * 0.06], [-bl * 0.5, -bh * 0.3], [-bl * 0.49, -bh * 0.6], [-bl * 0.4, -bh * 0.85],
                [-bl * 0.26, -bh * 1.0], [-bl * 0.1, -bh * 0.97], [bl * 0.05, -bh * 0.86], [bl * 0.16, -bh * 0.7],
                [bl * 0.18, -bh * 0.5], [bl * 0.14, -bh * 0.22], [bl * 0.04, -bh * 0.13], [-bl * 0.16, -bh * 0.16],
                [-bl * 0.3, -bh * 0.07]]
        part(r, J, "hips").poly(chamfer(back, 2.0), "$fur", smooth=False)
    else:
        part(r, J, "hips").poly([[-bl * 0.5, -bh * 0.34], [-bl * 0.46, -bh * 0.74], [-bl * 0.3, -bh * 0.97],
                                  [-bl * 0.06, -bh], [bl * 0.1, -bh * 0.9], [bl * 0.16, -bh * 0.5],
                                  [bl * 0.12, -bh * 0.1], [-bl * 0.3, -bh * 0.06], [-bl * 0.47, -bh * 0.16]],
                                 "$fur", smooth=sm)
    if S.get("under"):
        r.poly([[-bl * 0.3, -bh * 0.07], [bl * 0.12, -bh * 0.1], [bl * 0.14, -bh * 0.26], [-bl * 0.2, -bh * 0.2]],
               sh, smooth=sm, stroke="none")
    half = ([(0.32, 0.04), (0.4, 0.18), (0.33, 0.4), (0.17, 0.64), (0.13, 0.9)] if S.get("pill")
            else [(0.26, 0.08), (0.29, 0.46), (0.2, 0.86)])
    r.draw("front").poly([[-bl * x, -bh * y] for x, y in half] + [[0, -bh * 0.98]]
                         + [[bl * x, -bh * y] for x, y in reversed(half)], "$fur", smooth=True).draw()
    ct = 0.8 if S.get("block") else 0.88
    part(r, J, "chest").poly([[bl * 0.0, -bh * ct], [bl * 0.22, -bh * (ct - 0.02)], [bl * 0.36, -bh * 0.62],
                               [bl * 0.355, -leg - 7], [bl * 0.2, -leg - 3], [bl * 0.02, -bh * 0.3]], "$fur",
                              smooth=sm or S.get("block", False))
    r.poly([[bl * 0.27, -bh * 0.8], [bl * 0.355, -bh * 0.64], [bl * 0.35, -bh * 0.42], [bl * 0.31, -bh * 0.46],
            [bl * 0.28, -bh * 0.62]], "$fur.light" if S.get("blaze") else "$belly", smooth=True, stroke="none")
    r.draw("front").poly([[-bl * 0.16, -bh * 0.84], [bl * 0.16, -bh * 0.84], [bl * 0.19, -leg - 4],
                          [-bl * 0.19, -leg - 4]], "$fur", smooth=sm)
    if S.get("block"):
        r.poly([[-bl * 0.06, -bh * 0.76], [bl * 0.06, -bh * 0.76], [bl * 0.12, -bh * 0.6], [bl * 0.11, -leg - 6],
                [0, -leg - 1], [-bl * 0.11, -leg - 6], [-bl * 0.12, -bh * 0.6]], "$belly", smooth=False).draw()
    else:
        r.poly([[-bl * 0.1, -bh * 0.74], [bl * 0.1, -bh * 0.74], [bl * 0.12, -leg - 2], [-bl * 0.12, -leg - 2]],
               "$belly", smooth=sm).draw()
    for s, lean in (("l", 0.42), ("r", 0.28)):
        x0, y0 = J[f"ear_{s}"]
        el, w = P["ear"], hd * 0.3
        tx = x0 - el * lean
        pts = [[x0 - w / 2, y0 + 6], [tx - w * 0.45, y0 - el * 0.7], [tx, y0 - el], [tx + w * 0.42, y0 - el * 0.72],
               [x0 + w / 2, y0 + 6]]
        part(r, J, f"ear_{s}").poly(pts, sh if s == "l" else "$fur", smooth=True)
        if s == "r":
            r.poly([[x0 - w * 0.14, y0], [tx - w * 0.18, y0 - el * 0.66], [tx + w * 0.02, y0 - el * 0.86],
                    [tx + w * 0.2, y0 - el * 0.66], [x0 + w * 0.16, y0]], "$inner", smooth=True, stroke="none")
        fx = hd * (0.24 if s == "r" else -0.24)
        flean = -4 if s == "l" else 4
        fy = hy - hd * 0.32
        r.draw("front").poly([[fx - w / 2, fy + 4], [fx - w * 0.5 + flean * 0.5, fy - el * 0.72],
                              [fx + flean, fy - el], [fx + w * 0.5 + flean * 0.5, fy - el * 0.72],
                              [fx + w / 2, fy + 4]], "$fur", smooth=True)
        r.poly([[fx - w * 0.16, fy], [fx - w * 0.18 + flean * 0.4, fy - el * 0.68], [fx + flean * 0.8, fy - el * 0.88],
                [fx + w * 0.18 + flean * 0.4, fy - el * 0.68], [fx + w * 0.16, fy]], "$inner", smooth=True,
               stroke="none").draw()
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly([[tx + 5, ty - 8], [tx - 6, ty - 9], [tx - 11, ty], [tx - 6, ty + 9], [tx + 5, ty + 8]],
                              "$belly", smooth=True)
    r.draw("front").draw()
    for s in ("l", "r"):
        fill = sh if s == "l" else "$fur"
        far = s == "l"
        ax, ay = J[f"arm_upper_{s}"]
        fxf = bl * (0.08 if s == "l" else -0.08)
        aw = S.get("arm", (13, 11, 10))
        if S.get("pill"):
            part(r, J, f"arm_upper_{s}").capsule([ax, ay - 6], [ax, ay * 0.5 + 2], 7, 6.5, fill)
        else:
            part(r, J, f"arm_upper_{s}").poly(quad(ax, ay - 10, aw[0], aw[1], -ay * 0.5 + 12), fill, smooth=sm)
        paws = S.get("paws")
        if paws:
            sg = -1 if s == "r" else 1
            pw, top = bl * 0.15, -leg + 1
            pocket = [[0, -2], [sg * pw, -2], [sg * pw * 0.96, top * 0.6], [sg * pw * 0.7, top], [0, top]]
            r.draw("front").poly(pocket, sh, smooth=sm, stroke="none")
            px0 = sg * pw * 0.46
            if S.get("pill"):
                r.ellipse(px0, -paws * 0.42, pw * 0.4, paws * 0.38, "$fur", stroke="none").draw()
            else:
                w = pw * 0.38
                r.poly([[px0 - w, -2], [px0 - w, -paws * 0.6], [px0 - w * 0.55, -paws * 0.8],
                        [px0 + w * 0.55, -paws * 0.8], [px0 + w, -paws * 0.6], [px0 + w, -2]], "$fur",
                       stroke="none").draw()
        else:
            r.draw("front").poly(quad(fxf, ay - 8, 12, 10, -ay * 0.5 + 10), "$fur", smooth=sm).draw()
        lx, ly = J[f"arm_lower_{s}"]
        if S.get("pill"):
            part(r, J, f"arm_lower_{s}").capsule([lx, ly - 2], [lx, -5], 6.5, 6, fill)
        else:
            part(r, J, f"arm_lower_{s}").poly(quad(lx, ly - 2, aw[1], aw[2], -ly - 2), fill, smooth=sm)
        r.draw("front")
        if not paws:
            r.poly(quad(fxf, ly - 2, 10, 10, -ly - 2), "$fur", smooth=sm)
        r.draw()
        px, py = J[f"hand_{s}"]
        if S.get("pill"):
            part(r, J, f"hand_{s}").ellipse(px + 1.5, py + 1.5, 8, 3.6, fill)
        else:
            part(r, J, f"hand_{s}").rrect(px - aw[2] * 0.6, py - 1, aw[2] + 5, 5, S["r"], fill)
        r.draw("front")
        if not paws:
            r.rrect(fxf - 6, py - 1, 12, 5, S["r"], "$fur")
        r.draw()
        gx, gy = J[f"leg_upper_{s}"]
        dx = gx + bl * 0.16
        part(r, J, f"leg_upper_{s}").poly([[dx - bl * 0.42, -bh * 0.26], [dx - bl * 0.36, -bh * 0.66],
                                           [dx - bl * 0.16, -bh * 0.78], [dx + bl * 0.05, -bh * 0.6],
                                           [dx + bl * 0.08, -bh * 0.24], [dx - bl * 0.04, -bh * 0.1],
                                           [dx - bl * 0.3, -bh * 0.1]], fill, smooth=not S.get("block"))
        hxs = bl * (0.25 if S.get("pill") else 0.2) * (1 if s == "r" else -1)
        r.draw("front").poly([[hxs - bl * 0.1, -bh * 0.08], [hxs - bl * 0.11, -bh * 0.4], [hxs, -bh * 0.56],
                              [hxs + bl * 0.11, -bh * 0.4], [hxs + bl * 0.1, -bh * 0.08]], "$fur",
                             smooth=True).draw()
        kx, ky = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly([[kx + 6, ky - 6], [kx + 6, ky + 3], [kx - bl * 0.12 - 4, -2],
                                           [kx - bl * 0.12 - 5, -10], [kx - 4, ky - 8]], fill, smooth=sm)
        r.draw("front").draw()
        fx, fy = J[f"foot_{s}"]
        flen = bl * 0.5
        th = 10
        part(r, J, f"foot_{s}").poly([[fx - 5, fy - 3], [fx + flen * 0.5, -7], [fx + flen - 6, -th],
                                      [fx + flen, -th * 0.5], [fx + flen - 1, 0], [fx - 5, 0]], fill, smooth=sm)
        if S.get("pill"):
            r.draw("front").ellipse(hxs + (-3 if s == "r" else 3), -4.5, 9, 4.5, "$fur").draw()
        else:
            r.draw("front").rrect(hxs - 8 + (-3 if s == "r" else 3), -8, 16, 8, S["r"] + 1, "$fur").draw()


def face(r, J, P, eye):
    """Head, muzzle, nose and the eye drawings (side, front, closed, closed@front); eye(r, x, y, hd) draws one."""
    hd, sm = P["head"], P["smooth"]
    hx, hy = J["_hx"]
    part(r, J, "head").poly([[hx - hd * 0.56, hy + hd * 0.2], [hx - hd * 0.46, hy - hd * 0.3], [hx - hd * 0.02, hy - hd * 0.5],
                             [hx + hd * 0.4, hy - hd * 0.36], [hx + hd * 0.66, hy + hd * 0.04],
                             [hx + hd * 0.56, hy + hd * 0.34], [hx + hd * 0.14, hy + hd * 0.5],
                             [hx - hd * 0.36, hy + hd * 0.46]], "$fur", smooth=sm)
    return hx, hy, hd, sm


def eyes(r, J, P, one, closed_w):
    hd = P["head"]
    hx, hy = J["_hx"]
    ex, ey = J["eye_r"]
    part(r, J, "eye_r")
    one(r, ex, ey, hd)
    r.draw("front")
    for e in (-hd * 0.22, hd * 0.22):
        one(r, e, ey, hd)
    w = hd * 0.11
    r.draw("closed").line([[ex - w, ey], [ex, ey + w * 0.6], [ex + w, ey]], "$eye", closed_w)
    r.draw("closed@front")
    for e in (-hd * 0.22, hd * 0.22):
        r.line([[e - w, ey], [e, ey + w * 0.6], [e + w, ey]], "$eye", closed_w)
    r.draw()


def front_head(r, hy, hd, sm, muzzle, nose):
    r.draw("front").poly([[-hd * 0.52, hy + hd * 0.16], [-hd * 0.46, hy - hd * 0.3], [-hd * 0.16, hy - hd * 0.5],
                          [hd * 0.16, hy - hd * 0.5], [hd * 0.46, hy - hd * 0.3], [hd * 0.52, hy + hd * 0.16],
                          [hd * 0.26, hy + hd * 0.48], [-hd * 0.26, hy + hd * 0.48]], "$fur", smooth=sm)
    muzzle(0, hy + hd * 0.28)
    nose(0, hy + hd * 0.14)
    return r


def draw_simple(r, J, P):
    body(r, J, P, {"r": 0.7, "paws": 14, "block": True})
    hx, hy, hd, sm = face(r, J, P, None)
    r.poly([[hx + hd * 0.4, hy + hd * 0.12], [hx + hd * 0.58, hy + hd * 0.1], [hx + hd * 0.6, hy + hd * 0.24],
            [hx + hd * 0.48, hy + hd * 0.34], [hx + hd * 0.34, hy + hd * 0.3]], "$belly", smooth=True,
           stroke="none")
    r.poly([[hx + hd * 0.56, hy - hd * 0.02], [hx + hd * 0.68, hy + hd * 0.03], [hx + hd * 0.57, hy + hd * 0.13]],
           "$nose", stroke="none")

    def lobes(x, y):
        for d in (-1, 1):
            r.ellipse(x + d * hd * 0.1, y + hd * 0.01, hd * 0.12, hd * 0.09, "$belly", stroke="none")
    front_head(r, hy, hd, sm, lobes,
               lambda x, y: r.poly([[x - 4, y - 2], [x + 4, y - 2], [x, y + 4]], "$nose", stroke="none")).draw()

    def one(r, x, y, hd):
        r.ellipse(x, y, hd * 0.075, hd * 0.09, "$eye", stroke="none")
    eyes(r, J, P, one, 2.4)


RJ = {
    "hips": (-10, -30), "chest": (12, -34), "head": (22, -52), "eye_r": (44, -77), "ear_l": (24, -94),
    "ear_r": (34, -95), "tail_1": (-42, -38),
    "arm_upper_l": (23, -24), "arm_lower_l": (25, -11), "hand_l": (26, -5),
    "arm_upper_r": (16, -24), "arm_lower_r": (18, -11), "hand_r": (19, -5),
    "leg_upper_l": (-11.8, -30), "leg_lower_l": (-21.8, -10), "foot_l": (-21.8, -5),
    "leg_upper_r": (-16, -30), "leg_lower_r": (-26, -10), "foot_r": (-26, -5),
}

RZ = {"arm_upper_r": 20, "arm_lower_r": 21, "hand_r": 22}


def draw_rounded(r, J, P):
    def rp(pid):
        return r.part(pid, list(RJ[pid]), parent=SKELETON[pid][0], std=pid, z=RZ.get(pid, SKELETON[pid][1]))
    sh = "$fur.shade"
    rp("hips").ellipse(-12, -30, 34, 28, "$fur")
    r.draw("front").ellipse(8, -32, 26, 27, "$fur").draw()
    rp("chest").ellipse(14, -32, 21, 24, "$fur").ellipse(22, -26, 11, 15, "$belly", rotate=-10, stroke="none")
    r.draw("front").ellipse(8, -34, 23, 23, "$fur").ellipse(8, -28, 15, 17, "$belly", stroke="none").draw()
    rp("head").ellipse(32, -72, 30, 26, "$fur").ellipse(52, -63, 13, 10, "$fur")
    r.ellipse(52, -63, 13, 10, "$belly", stroke="none").ellipse(60, -68, 5, 4, "$nose", stroke="none")
    r.line([[53, -60], [57, -57], [61, -59]], "$line", 2.6)
    r.draw("front").ellipse(8, -74, 31, 26, "$fur").ellipse(8, -63, 16, 11, "$belly", stroke="none")
    r.ellipse(8, -68, 5.5, 4, "$nose", stroke="none").line([[3, -60], [8, -57.5], [13, -60]], "$line", 2.6).draw()
    rp("eye_r")
    for d in ((44, -77),):
        r.ellipse(d[0], d[1], 5, 6.5, "$eye", stroke="none").circle(d[0] + 2, d[1] - 3, 2.3, "#ffffff", stroke="none")
    r.draw("front")
    for x in (-5, 21):
        r.ellipse(x, -79, 5, 6.5, "$eye", stroke="none").circle(x + 2, -82, 2.3, "#ffffff", stroke="none")
    r.draw("closed").line([[39, -77], [44, -73.5], [49, -77]], "$eye", 3)
    r.draw("closed@front").line([[-10, -79], [-5, -75.5], [0, -79]], "$eye", 3)
    r.line([[16, -79], [21, -75.5], [26, -79]], "$eye", 3).draw()
    rp("ear_l").ellipse(16, -124, 11, 30, sh, rotate=-22)
    r.draw("front").ellipse(23, -124, 11, 30, "$fur", rotate=10)
    r.ellipse(23, -122, 5.5, 21, "$inner", rotate=10, stroke="none").draw()
    rp("ear_r").ellipse(33, -127, 12, 31, "$fur", rotate=-6)
    r.ellipse(33, -125, 6, 22, "$inner", rotate=-6, stroke="none")
    r.draw("front").ellipse(-7, -124, 11, 30, "$fur", rotate=-10)
    r.ellipse(-7, -122, 5.5, 21, "$inner", rotate=-10, stroke="none").draw()
    rp("tail_1").circle(-46, -38, 11, "$belly")
    r.draw("front").draw()
    for s, far in (("l", True), ("r", False)):
        f = sh if far else "$fur"
        ax, fx = (23, 20) if far else (16, -4)
        rp(f"arm_upper_{s}").capsule([ax, -24], [ax + 2, -11], 7.5, 7, f)
        r.draw("front").capsule([fx, -24], [fx, -11], 7, 6.5, "$fur").draw()
        rp(f"arm_lower_{s}").capsule([ax + 2, -11], [ax + 3, -5], 7, 6.5, f)
        r.draw("front").capsule([fx, -11], [fx, -5], 6.5, 6, "$fur").draw()
        rp(f"hand_{s}").ellipse(ax + 7, -5, 9, 5, f)
        r.draw("front").ellipse(fx, -5, 7.5, 5, "$fur").draw()
        hx, hfx = (-11.8, 31) if far else (-16, -15)
        rp(f"leg_upper_{s}").ellipse(hx - 2, -22, 22, 19, f, rotate=-15)
        r.draw("front").ellipse(hfx, -20, 12, 17, "$fur").draw()
        rp(f"leg_lower_{s}").capsule([hx - 10, -10], [hx - 10, -5], 7, 6.5, f)
        r.draw("front").draw()
        rp(f"foot_{s}").ellipse(hx + 2, -5, 19, 5, f)
        r.draw("front").ellipse(hfx + (2 if far else -2), -5, 9, 5, "$fur").draw()


def draw_professional(r, J, P):
    body(r, J, P, {"r": 2.5, "blaze": True, "arm": (10, 8.5, 8)})
    hx, hy, hd, sm = face(r, J, P, None)
    r.ellipse(hx + hd * 0.02, hy - hd * 0.34, hd * 0.2, hd * 0.045, "$fur.light", rotate=-14, stroke="none")
    r.ellipse(hx + hd * 0.4, hy + hd * 0.25, hd * 0.2, hd * 0.15, "$belly")
    r.ellipse(hx + hd * 0.6, hy + hd * 0.07, hd * 0.07, hd * 0.055, "$nose", stroke="none")
    front_head(r, hy, hd, sm, lambda x, y: r.ellipse(x, y, hd * 0.24, hd * 0.16, "$belly"),
               lambda x, y: r.ellipse(x, y, hd * 0.08, hd * 0.06, "$nose", stroke="none"))
    r.ellipse(-hd * 0.18, hy - hd * 0.32, hd * 0.14, hd * 0.06, "$fur.light", rotate=-10, stroke="none").draw()

    def one(r, x, y, hd):
        r.ellipse(x, y, hd * 0.075, hd * 0.11, "$eye", stroke="none").circle(x + 1.2, y - 2, hd * 0.032, "#ffffff",
                                                                            stroke="none")
    eyes(r, J, P, one, 2)


COLOURS = {
    "rounded": {"fur": "#c98a4b", "belly": "#fff3dc", "inner": "#ff8fa3", "nose": "#ff6f8a", "eye": "#2b2118",
                "line": "#4a2a12"},
    "simple": {"fur": "#c98a4b", "belly": "#fff3dc", "inner": "#ff8fa3", "nose": "#ff6f8a", "eye": "#2b2118",
               "line": "#7a4a22"},
    "professional": {"fur": "#b98552", "belly": "#f8efdc", "inner": "#e8a3a3", "nose": "#c96a6a", "eye": "#262b33",
                     "line": "#4a2e18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Rabbit", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["gait"] = "hop"
    r.data["merge_outline"] = ["leg_upper_r", "leg_lower_r", "foot_r", "leg_upper_l", "leg_lower_l", "foot_l"]
    r.data["description"] = f"{style.capitalize()} rabbit, side view facing right; front view; hops."
    return front_view(r)


_build_body = build


def build(style: str) -> Rig:
    sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c", "rabbit"))
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"rabbit-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
