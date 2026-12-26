#!/usr/bin/env python3
"""The spider in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS (each style's joints) + each style's own
draw_<style>(r, P) + build(style), as items/mouse.py. Only the skeleton (part ids, parents, z), joint names
and metadata are shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks
and tapered quads, professional real-ratio contours).

    python scripts/dev/assets/items/spider.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/spider.py --style simple --save  # check, and save when the self-check is clear

Garden / house spider on the quadruped template (body plan crawling: the ant / crab bones): hips =
the round abdomen, chest = the cephalothorax, head = its front cap with the eyes. Eight legs: leg 1 (front) =
arm_upper / arm_lower / hand, leg 4 (hind) = leg_upper / leg_lower / foot; legs 2 and 3 are extra one-piece parts
(leg_mid2_*, leg_mid_*, no std) on the chest / hips (plan crawling: the four pairs step in turn). Standard joints the spider hardly shows keep empty drawings (neck, ear_l / ear_r); tail_1 = the spinnerets.
Front view: the head over the cephalothorax, the abdomen peeking over it, four legs fanning out to each side
(the near side `_r` on the viewer's left). Colour variants recolour the whole body (charcoal = as drawn, brown).
Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="spider", name="spider", emoji="1F577 FE0F", group="animals_nature", subgroup="animal-bug",
            tags=["spider", "animal", "bug", "arachnid", "eight legs", "web", "halloween"], kind="creature",
            template="quadruped", plan="crawling", drawn="side", main="body", tier=1)

LEGID = {2: "leg_mid2", 3: "leg_mid"}
SKELETON = {
    "hips": (None, 0, "hips"), "tail_1": ("hips", -2, "tail_1"), "chest": ("hips", 12, "chest"),
    "neck": ("chest", 13, "neck"), "head": ("neck", 14, "head"), "ear_l": ("head", 11, "ear_l"),
    "ear_r": ("head", 15, "ear_r"), "eye_r": ("head", 16, "eye_r"),
    "leg_upper_r": ("hips", 3, "leg_upper_r"), "leg_lower_r": ("leg_upper_r", 4, "leg_lower_r"),
    "foot_r": ("leg_lower_r", 5, "foot_r"), "leg_mid_r": ("hips", 6, None),
    "leg_mid2_r": ("chest", 7, None), "arm_upper_r": ("chest", 8, "arm_upper_r"),
    "arm_lower_r": ("arm_upper_r", 9, "arm_lower_r"), "hand_r": ("arm_lower_r", 10, "hand_r"),
    "arm_upper_l": ("chest", -10, "arm_upper_l"), "arm_lower_l": ("arm_upper_l", -9, "arm_lower_l"),
    "hand_l": ("arm_lower_l", -8, "hand_l"), "leg_mid2_l": ("chest", -11, None),
    "leg_mid_l": ("hips", -12, None), "leg_upper_l": ("hips", -15, "leg_upper_l"),
    "leg_lower_l": ("leg_upper_l", -14, "leg_lower_l"), "foot_l": ("leg_lower_l", -13, "foot_l"),
}
ORDER = ["hips", "tail_1", "chest", "neck", "head", "ear_l", "ear_r", "eye_r",
         "arm_upper_l", "arm_lower_l", "hand_l", "leg_mid2_l", "leg_upper_l", "leg_lower_l", "foot_l", "leg_mid_l",
         "arm_upper_r", "arm_lower_r", "hand_r", "leg_mid2_r", "leg_upper_r", "leg_lower_r", "foot_r", "leg_mid_r"]
NONE = {"stroke": "none"}
STD_LEG = {1: ("arm_upper", "arm_lower", "hand"), 4: ("leg_upper", "leg_lower", "foot")}

PROPS = {
    "rounded": {
        "abd": (-34, -44, 30, 25), "ceph": (8, -36, 20, 14), "head": (30, -42, 15.5), "eye": (36, -48),
        "legs": {1: [(18, -32), (46, -68), (70, -14), (77, -3)], 2: [(13, -32), (24, -78), (38, -14), (42, -3)],
                 3: [(7, -32), (-10, -78), (-28, -14), (-33, -3)], 4: [(2, -32), (-44, -78), (-82, -14), (-90, -3)]},
        "w": (3.8, 3.3, 3.0), "far": (-12, -4),
        "front": {1: [(-6, -34), (-26, -66), (-30, -14), (-31, -3)], 2: [(-6, -36), (-52, -78), (-66, -14),
                                                                         (-69, -3)],
                  3: [(-6, -38), (-80, -80), (-106, -14), (-111, -3)], 4: [(-6, -40), (-122, -48), (-144, -14),
                                                                            (-149, -3)]},
    },
    "simple": {
        "abd": (-34, -44, 30, 24), "ceph": (8, -36, 20, 13), "head": (30, -42, 15), "eye": (36, -47),
        "legs": {1: [(18, -32), (44, -68), (66, -12), (72, 0)], 2: [(13, -32), (24, -76), (38, -12), (42, 0)],
                 3: [(7, -32), (-8, -76), (-24, -12), (-28, 0)], 4: [(2, -32), (-40, -78), (-78, -12), (-84, 0)]},
        "w": (5.2, 4.2, 3.4), "far": (-10, -3),
        "front": {1: [(-6, -34), (-28, -66), (-36, -12), (-38, 0)], 2: [(-6, -36), (-50, -78), (-62, -12),
                                                                        (-65, 0)],
                  3: [(-6, -38), (-80, -80), (-106, -12), (-110, 0)], 4: [(-6, -40), (-122, -48), (-144, -12),
                                                                          (-148, 0)]},
    },
    "professional": {
        "abd": (-38, -42, 32, 24), "ceph": (6, -34, 21, 13), "head": (26, -38, 11), "eye": (32, -43),
        "legs": {1: [(16, -30), (46, -66), (72, -12), (80, 0)], 2: [(11, -30), (24, -74), (40, -12), (45, 0)],
                 3: [(5, -30), (-10, -74), (-28, -12), (-33, 0)], 4: [(0, -30), (-44, -78), (-86, -12), (-95, 0)]},
        "w": (6.0, 4.6, 3.0), "far": (-9, -3),
        "front": {1: [(-6, -32), (-30, -66), (-40, -12), (-42, 0)], 2: [(-6, -34), (-48, -74), (-66, -12),
                                                                        (-70, 0)],
                  3: [(-6, -36), (-62, -72), (-90, -12), (-95, 0)], 4: [(-6, -38), (-72, -62), (-112, -12),
                                                                        (-118, 0)]},
    },
}


def part(r, pid, joint, z=None):
    parent, z0, std = SKELETON[pid]
    kw = {"std": std} if std else {}
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, z=z0 if z is None else z, **kw)


def mirror(pts):
    return [(-x, y) for x, y in pts]


def far(path, off):
    dx, dy = off
    (R, K, A, T) = path
    return [(R[0] + dx, R[1] + dy), (K[0] + dx, K[1] + dy), (A[0] + dx, A[1]), (T[0] + dx, T[1])]


def seg(a, b, w0, w1, ext=2.0):
    """A tapered quad from a to b, reaching ext past a."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    a2 = (a[0] - ux * ext, a[1] - uy * ext)
    b2 = (b[0] + ux * ext * 0.3, b[1] + uy * ext * 0.3)
    return [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2],
            [b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    return [[cx + rx * math.cos(math.radians(rot + 360 * i / n)), cy + ry * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def sym(half):
    return [[x, y] for x, y in half] + [[-x, y] for x, y in reversed(half)]


def eyes(r, ex, ey, fxs, fy, eye, blink):
    """eye_r: the near eye (side) / both big eyes (front), open + closed."""
    part(r, "eye_r", (ex, ey))
    eye(r, ex, ey)
    r.draw("front")
    for x in fxs:
        eye(r, x, fy)
    r.draw("closed")
    blink(r, ex, ey)
    r.draw("closed@front")
    for x in fxs:
        blink(r, x, fy)
    r.draw()


def legs(r, P, limb, fills):
    """All eight legs from the style's limb(r, a, b, i, fill) primitive (i = 0 upper, 1 lower, 2 tip): std legs 1 / 4
    as three parts each, legs 2 / 3 as one part (three pieces); side + front drawings. fills(side, n) -> fill."""
    for s in ("l", "r"):
        for n in (1, 4, 2, 3):
            path = P["legs"][n] if s == "r" else far(P["legs"][n], P["far"])
            fpath = P["front"][n] if s == "r" else mirror(P["front"][n])
            fill, ffill = fills(s, n, False), fills(s, n, True)
            if n in STD_LEG:
                for i, base in enumerate(STD_LEG[n]):
                    pid = f"{base}_{s}"
                    part(r, pid, path[i])
                    limb(r, path[i], path[i + 1], i, fill)
                    r.draw("front")
                    limb(r, fpath[i], fpath[i + 1], i, ffill)
                    r.draw()
            else:
                pivot = (P["legs"][1 if n == 2 else 4][0] if s == "r"
                         else far(P["legs"][1 if n == 2 else 4], P["far"])[0])
                part(r, f"{LEGID[n]}_{s}", pivot)
                for i in range(3):
                    limb(r, path[i], path[i + 1], i, fill)
                r.draw("front")
                for i in range(3):
                    limb(r, fpath[i], fpath[i + 1], i, ffill)
                r.draw()


def front_view(r, P):
    """Front: every leg pivots where the front drawing puts it (joint_x / joint_y); legs behind the cephalothorax
    and head, the abdomen behind the legs."""
    z = {"hips": -30, "tail_1": -31, "ear_l": 11, "ear_r": 11}
    jx = {}
    for s in ("l", "r"):
        for n in (1, 2, 3, 4):
            fpath = P["front"][n] if s == "r" else mirror(P["front"][n])
            if n in STD_LEG:
                for i, base in enumerate(STD_LEG[n]):
                    if i == 0:
                        jx[f"{base}_{s}"] = {"joint_x": fpath[i][0], "joint_y": fpath[i][1]}
                    z[f"{base}_{s}"] = -12 - n * 2 + i
            else:
                p0 = (P["front"][1 if n == 2 else 4][0] if s == "r" else mirror(P["front"][1 if n == 2 else 4])[0])
                jx[f"{LEGID[n]}_{s}"] = {"joint_x": p0[0], "joint_y": p0[1]}
                z[f"{LEGID[n]}_{s}"] = -12 - n * 2
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": z[p["id"]]} if p["id"] in z else {}), **jx.get(p["id"], {})}
    return r.view("front", pose)


def neck(r, P):
    """Standard joint the spider hardly shows: neck (between head and cephalothorax), empty."""
    hx, hy, _ = P["head"]
    part(r, "neck", (hx - 8, hy + 4))
    r.draw("front").draw()


def ears(r, P):
    """Standard joints the spider has no drawing for: the ears (empty, on the head)."""
    hx, hy, _ = P["head"]
    for s in ("l", "r"):
        part(r, f"ear_{s}", (hx, hy - 8))
        r.draw("front").draw()


# ── rounded: overlapping blobs and pills (pilot-1 family) ─────────────────

def draw_rounded(r, P):
    import _rounded as RD
    ax, ay, arx, ary = P["abd"]
    part(r, "hips", (ax + 20, ay + 6)).ellipse(ax, ay, arx, ary, "$body", rotate=-12)
    r.ellipse(ax - 2, ay - 6, 11, 8, "$mark", rotate=-12, **NONE)
    r.draw("front").ellipse(0, -58, 27, 21, "$body").ellipse(0, -66, 9, 6, "$mark", **NONE).draw()
    part(r, "tail_1", (ax - arx + 4, ay + 6)).capsule((ax - arx + 6, ay + 6), (ax - arx - 2, ay + 10), 4.5, 3.6,
                                                     "$body.shade")
    r.draw("front").draw()
    cx, cy, crx, cry = P["ceph"]
    part(r, "chest", (cx - 10, cy)).ellipse(cx, cy, crx, cry, "$body")
    r.draw("front").ellipse(0, -34, 22, 12, "$body").draw()
    neck(r, P)
    hx, hy, hr = P["head"]
    part(r, "head", (hx - 8, hy + 4)).circle(hx, hy, hr, "$body")
    r.capsule((hx + 8, hy + 9), (hx + 10, hy + 16), 3.6, 3.0, "$body")
    r.line([[hx + 6, hy + 7], [hx + 10, hy + 6], [hx + 13, hy + 3]], "$line", 2.6)
    r.draw("front").circle(0, -44, 17, "$body")
    r.capsule((-6, -32), (-6, -25), 3.6, 3.0, "$body").capsule((6, -32), (6, -25), 3.6, 3.0, "$body")
    r.line([[-5, -35], [0, -33], [5, -35]], "$line", 2.6)
    r.draw()
    ears(r, P)
    eyes(r, P["eye"][0], P["eye"][1], (-7, 7), -48, lambda r_, x, y: RD.eye(r_, x, y, 4.6, 5.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 4.6))
    w = P["w"]
    legs(r, P, lambda r_, a, b, i, f: r_.capsule(a, b, w[i], w[min(i + 1, 2)] if i < 2 else w[2] - 0.6, f),
         lambda s, n, front: "$body.shade" if (s == "l" and not front) or (front and n >= 3) else "$body")
    return front_view(r, P)


# ── simple: straight-sided faceted blocks, tapered quads, one chord shade ───

def draw_simple(r, P):
    import dog as D
    ax, ay, arx, ary = P["abd"]
    abd = facets(ax, ay, arx, ary, 12, 15)
    part(r, "hips", (ax + 20, ay + 6)).poly(abd, "$body")
    _, dark = chord_split(abd, (ax - 30, ay + 18), (ax + 34, ay - 4), least=4)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    r.poly(facets(ax - 3, ay - 7, 10, 7, 6), "$mark", **NONE)
    r.draw("front")
    fabd = facets(0, -58, 27, 20, 12, 15)
    r.poly(fabd, "$body").poly(facets(0, -66, 9, 6, 6), "$mark", **NONE).draw()
    part(r, "tail_1", (ax - arx + 4, ay + 6)).poly(seg((ax - arx + 6, ay + 6), (ax - arx - 3, ay + 10), 8, 6),
                                                  "$body.shade")
    r.draw("front").draw()
    cx, cy, crx, cry = P["ceph"]
    ceph = facets(cx, cy, crx, cry, 10)
    part(r, "chest", (cx - 10, cy)).poly(ceph, "$body")
    _, cd = chord_split(ceph, (cx - 14, cy + 16), (cx + 24, cy + 2), least=4)
    if cd:
        r.poly(cd, "$body.shade", **NONE)
    r.draw("front").poly(facets(0, -34, 22, 12, 10), "$body").draw()
    neck(r, P)
    hx, hy, hr = P["head"]
    head = facets(hx, hy, hr, hr, 9, 10)
    part(r, "head", (hx - 8, hy + 4)).poly(head, "$body")
    _, hd = chord_split(head, (hx - 6, hy + 18), (hx + 20, hy + 2), least=4)
    if hd:
        r.poly(hd, "$body.shade", **NONE)
    r.poly(seg((hx + 8, hy + 8), (hx + 10, hy + 17), 7, 5), "$body")
    r.line([[hx + 6, hy + 7], [hx + 10, hy + 6], [hx + 13, hy + 3]], "$line", 2.4)
    r.draw("front")
    fh = facets(0, -44, 17, 17, 10, 18)
    r.poly(fh, "$body")
    _, fd = chord_split(fh, (-6, -24), (22, -46), least=4)
    if fd:
        r.poly(fd, "$body.shade", **NONE)
    r.poly(seg((-6, -32), (-6, -24), 7, 5), "$body").poly(seg((6, -32), (6, -24), 7, 5), "$body")
    r.line([[-5, -35], [0, -33.5], [5, -35]], "$line", 2.4)
    r.draw()
    ears(r, P)
    eyes(r, P["eye"][0], P["eye"][1], (-7, 7), -48, lambda r_, x, y: D._eye_plain(r_, x, y, 44),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 44))
    w = P["w"]
    legs(r, P, lambda r_, a, b, i, f: r_.poly(seg(a, b, w[i], w[min(i + 1, 2)] if i < 2 else w[2] - 1.5,
                                                  ext=3 if i else 4), f),
         lambda s, n, front: "$body.shade" if (s == "l" and not front) or (front and n >= 3) else "$body")
    return front_view(r, P)


# ── professional: real spider contour, thin ink, colour edges, one shade + gloss, leg bands ───

def draw_professional(r, P):
    import dog as D
    ax, ay, arx, ary = P["abd"]
    part(r, "hips", (ax + 22, ay + 6)).ellipse(ax, ay, arx, ary, "$body", rotate=-14)
    r.poly([[ax - 28, ay + 8], [ax - 12, ay + 20], [ax + 12, ay + 20], [ax + 26, ay + 6], [ax + 10, ay + 14],
            [ax - 12, ay + 14]], "$body.shade", smooth=True, **NONE)
    r.poly([[ax + 18, ay - 18], [ax + 6, ay - 14], [ax - 6, ay - 12], [ax - 18, ay - 6], [ax - 24, ay + 2],
            [ax - 14, ay - 2], [ax - 2, ay - 6], [ax + 10, ay - 10]], "$mark", smooth=True, **NONE)
    r.ellipse(ax + 8, ay - 19, 9, 2.4, "$body.light", rotate=-24, **NONE)
    r.draw("front")
    r.ellipse(0, -58, 28, 20, "$body")
    r.poly(sym([[0, -76], [5, -72], [7, -64], [4, -56], [0, -54]]), "$mark", smooth=True, **NONE)
    r.ellipse(-14, -70, 7, 2.2, "$body.light", rotate=-20, **NONE)
    r.draw()
    part(r, "tail_1", (ax - arx + 4, ay + 6)).poly(seg((ax - arx + 6, ay + 4), (ax - arx - 2, ay + 8), 5, 3.2),
                                                  "$body.shade", smooth=True)
    r.draw("front").draw()
    cx, cy, crx, cry = P["ceph"]
    part(r, "chest", (cx - 10, cy)).ellipse(cx, cy, crx, cry, "$body", rotate=-6)
    r.ellipse(cx + 2, cy + 7, crx - 5, 4, "$body.shade", **NONE)
    r.draw("front").ellipse(0, -32, 22, 11, "$body").draw()
    neck(r, P)
    hx, hy, hr = P["head"]
    part(r, "head", (hx - 8, hy + 4)).ellipse(hx, hy, hr + 2, hr, "$body")
    r.poly([[hx + 4, hy + 6], [hx + 10, hy + 6], [hx + 12, hy + 14], [hx + 8, hy + 18], [hx + 6, hy + 12]],
           "$fang", smooth=True, **NONE)
    r.ellipse(hx - 2, hy - 8, 5, 1.6, "$body.light", rotate=-18, **NONE)
    r.circle(hx + 4, hy - 9, 1.8, "$eye", **NONE)
    r.line([[hx + 7, hy + 4], [hx + 10, hy + 3.5], [hx + 12.5, hy + 1.5]], "$line", 1.6)
    r.draw("front")
    r.ellipse(0, -42, 14, 13, "$body")
    r.poly([[-8, -32], [-3, -32], [-4, -24], [-6, -22]], "$fang", smooth=True, **NONE)
    r.poly([[8, -32], [3, -32], [4, -24], [6, -22]], "$fang", smooth=True, **NONE)
    for x in (-9, -3, 3, 9):
        r.circle(x, -52, 1.6, "$eye", **NONE)
    r.ellipse(-6, -51, 5, 1.4, "$body.light", rotate=-14, **NONE)
    r.line([[-3.5, -34], [0, -33], [3.5, -34]], "$line", 1.6)
    r.draw()
    ears(r, P)
    eyes(r, P["eye"][0], P["eye"][1], (-5, 5), -45, lambda r_, x, y: D._eye_oval(r_, x, y, 44),
         lambda r_, x, y: D._blink(2)(r_, x, y, 40))
    w = P["w"]

    def limb(r_, a, b, i, f):
        r_.poly(seg(a, b, w[i], w[min(i + 1, 2)] if i < 2 else 1.8, ext=3), f, smooth=True)
        if i == 1:
            t = 0.12
            m = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            m2 = (a[0] + (b[0] - a[0]) * (t + 0.12), a[1] + (b[1] - a[1]) * (t + 0.12))
            r_.poly(seg(m, m2, w[1] * 0.7, w[1] * 0.65, ext=0), "$band" if "shade" not in f else "$band.shade",
                    **NONE)

    legs(r, P, limb, lambda s, n, front: "$body.shade" if (s == "l" and not front) or (front and n >= 3)
         else "$body")
    return front_view(r, P)


COLOURS = {
    "rounded": {"body": "#33353d", "mark": "#ead9b8", "eye": "#0e0f12", "line": "#17181c"},
    "simple": {"body": "#383b43", "mark": "#ead9b8", "eye": "#0e0f12", "line": "#1d1f24"},
    "professional": {"body": "#303238", "mark": "#c9b89c", "band": "#8b8378", "fang": "#1c1d21", "eye": "#0d0e10",
                     "line": "#17181b"},
}
VARIANTS = {
    "rounded": {"brown": {"body": "#a0643a", "line": "#3a2010"}},
    "simple": {"brown": {"body": "#a86c40", "line": "#66401f"}},
    "professional": {"brown": {"body": "#7a5236", "line": "#3a2616", "band": "#b08a62"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 2, "w": 4.5, "d": 7}, "simple": {"h": 2, "w": 4.5, "d": 7},
        "professional": {"h": 2, "w": 4, "d": 5.5}}


def _build_body(style: str) -> Rig:
    r = Rig("Spider", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r, PROPS[style])
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} charcoal garden spider with eight jointed legs, a round abdomen "
                             "with a pale marking and big dark eyes, side view facing right; front view; walks, "
                             "blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "spider"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"spider-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
