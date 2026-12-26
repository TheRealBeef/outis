#!/usr/bin/env python3
"""The lizard in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/mouse.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/lizard.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/lizard.py --style simple --save  # check, and save when the self-check is clear

Green lizard on all fours, head raised (quadruped template, body plan paw like the crocodile: the same bones, so
paw gaits retarget): a long low body, sprawled short legs (elbows / knees out), a wedge head with the ear opening
(ear_r) behind the eye, a row of darker spots down the back and a long tail as a spine chain of four pieces
(tail_1..tail_3, the budget's 24 parts) tapering to a point and curling up at the tip. Front view: the head over a wide chest, the
forelegs sprawled out to the sides, hind feet peeking out wider, the tail sweeping out to one side behind.
State tongue_out flicks a forked tongue (a head drawing). Colour variants recolour the whole skin
(green = as drawn, brown). Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side.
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

META = dict(id="lizard", name="lizard", emoji="1F98E", group="animals_nature", subgroup="animal-reptile",
            tags=["lizard", "reptile", "animal", "gecko", "iguana"], kind="creature", template="quadruped",
            plan="paw", drawn="side", main="skin", tier=1)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6),
    "eye_r": ("head", 9), "ear_l": ("head", 3), "ear_r": ("head", 8),
    "tail_1": ("hips", -4), "tail_2": ("tail_1", -5), "tail_3": ("tail_2", -6),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
TAIL = ("tail_1", "tail_2", "tail_3")
FRONT_Z = {"arm_upper_l": 12, "arm_upper_r": 12, "arm_lower_l": 13, "arm_lower_r": 13, "hand_l": 14, "hand_r": 14,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -11, "leg_lower_r": -11, "foot_l": -10,
           "foot_r": -10, "tail_1": -14, "tail_2": -15, "tail_3": -16}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}

PROPS = {
    "rounded": dict(hips=(-22, -44), chest=(16, -46), neck=(38, -56), head=(44, -60),
                    tail=[(-50, -46), (-94, -24), (-136, -21), (-160, -40)],
                    ftail=[(12, -34), (44, -20), (72, -18), (88, -40)]),
    "simple": dict(hips=(-24, -44), chest=(16, -46), neck=(38, -58), head=(44, -62),
                   tail=[(-54, -46), (-100, -25), (-140, -27), (-156, -60)],
                   ftail=[(12, -34), (46, -20), (76, -18), (92, -42)]),
    "professional": dict(hips=(-30, -38), chest=(14, -40), neck=(38, -50), head=(46, -58),
                         tail=[(-64, -38), (-114, -19), (-166, -16), (-196, -46)],
                         ftail=[(10, -30), (42, -18), (72, -16), (90, -38)]),
}


def part(r, pid, joint, z=None):
    parent, z0 = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z0 if z is None else z)


def front_view(r, fpts):
    """The front tail pivots where the front view draws it (joint_x / joint_y), not at the side joints."""
    fj = {pid: {"joint_x": fpts[i][0], "joint_y": fpts[i][1]} for i, pid in enumerate(TAIL)}
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pid = p["id"]
            pose[pid] = {"swap": "front", **({"z": FRONT_Z[pid]} if pid in FRONT_Z else {}), **fj.get(pid, {})}
    return r.view("front", pose)


def sym(half, cx=0.0):
    """A symmetric outline from its right half (top to bottom, x >= cx)."""
    return [[x, y] for x, y in half] + [[2 * cx - x, y] for x, y in reversed(half)]


def mx(pts):
    return [[-x, y] for x, y in pts]


def seg(a, b, w0, w1, ext=2.0):
    """A tapered quad from joint a to b, reaching ext past a into the parent."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    a2 = (a[0] - ux * ext, a[1] - uy * ext)
    b2 = (b[0] + ux * ext * 0.3, b[1] + uy * ext * 0.3)
    return [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2],
            [b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    """A round thing as n flat facets (simple)."""
    return [[cx + rx * math.cos(math.radians(rot + 360 * i / n)), cy + ry * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def _cr(p0, p1, p2, p3, t):
    return tuple(0.5 * (2 * p1[k] + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t
                        + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t ** 3) for k in (0, 1))


def tail_curve(ctrl, n=10):
    """The tail's centre line (one smooth curve through the joints), as one point list per piece (joint i to
    joint i + 1)."""
    ext = [ctrl[0]] + list(ctrl) + [ctrl[-1]]
    return [[_cr(ext[i], ext[i + 1], ext[i + 2], ext[i + 3], j / n) for j in range(n + 1)]
            for i in range(len(ctrl) - 1)]


def smooth_tail(ctrl, w0, w_tip, back=8.0, point=True):
    """A tail as one tapering tube along the curve through the joints, cut into one closed outline per piece;
    each piece runs `back` px past both of its joints (the first straight back into the hips) and narrows to
    0.75 inside the neighbour, so the joins add no knobs. Ends in a point (point=False: a soft round tip)."""
    pieces = tail_curve(ctrl)
    dense = [pieces[0][0]] + [q for p in pieces for q in p[1:]]
    arc = [0.0]
    for k in range(1, len(dense)):
        arc.append(arc[-1] + math.dist(dense[k - 1], dense[k]))
    total = arc[-1]
    joints, acc = [0.0], 0.0
    for p in pieces:
        acc += sum(math.dist(p[k], p[k + 1]) for k in range(len(p) - 1))
        joints.append(acc)
    a, b = dense[0], dense[1]
    d = math.dist(a, b) or 1.0
    ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d

    def at(sv):
        if sv <= 0:
            return (a[0] + ux * sv, a[1] + uy * sv)
        for k in range(1, len(dense)):
            if arc[k] >= sv:
                t = (sv - arc[k - 1]) / ((arc[k] - arc[k - 1]) or 1.0)
                return (dense[k - 1][0] + (dense[k][0] - dense[k - 1][0]) * t,
                        dense[k - 1][1] + (dense[k][1] - dense[k - 1][1]) * t)
        return dense[-1]

    out = []
    for i in range(len(pieces)):
        last = i == len(pieces) - 1
        s_a, s_b = joints[i] - back, joints[i + 1] + (0 if last else back)
        n = max(4, int((s_b - s_a) / 3))
        cen, lft, rgt = [], [], []
        for k in range(n + 1):
            sv = s_a + (s_b - s_a) * k / n
            cen.append(at(sv))
        for k, sv in enumerate(s_a + (s_b - s_a) * k / n for k in range(n + 1)):
            w = w0 + (w_tip - w0) * max(0.0, sv) / total
            if last and point:
                w = w0 + (1.2 - w0) * max(0.0, sv) / total
            f = 1.0
            if sv < joints[i]:
                f = 0.75 + 0.25 * (sv - s_a) / back
            elif not last and sv > joints[i + 1]:
                f = 1.0 - 0.25 * (sv - joints[i + 1]) / back
            p0, p1 = cen[max(0, k - 1)], cen[min(n, k + 1)]
            dd = math.dist(p0, p1) or 1.0
            nx, ny = -(p1[1] - p0[1]) / dd, (p1[0] - p0[0]) / dd
            h = w * f / 2
            lft.append((round(cen[k][0] + nx * h, 2), round(cen[k][1] + ny * h, 2)))
            rgt.append((round(cen[k][0] - nx * h, 2), round(cen[k][1] - ny * h, 2)))
        tip = []
        if last and point:
            p0, p1 = cen[-2], cen[-1]
            dd = math.dist(p0, p1) or 1.0
            tip = [(round(p1[0] + (p1[0] - p0[0]) / dd * 6, 2), round(p1[1] + (p1[1] - p0[1]) / dd * 6, 2))]
        out.append(lft + tip + list(reversed(rgt)))
    return out


def eyes(r, ex, ey, fxs, fy, eye, blink):
    """eye_r: the near eye (side) / both eyes (front), open + closed."""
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


def ears(r, at, side_shapes, front_shapes=None):
    """ear_l: empty (a lizard's far ear opening is hidden); ear_r: the near ear opening behind the eye. Both
    pivot on the opening itself, so ear clips (cower, flinch) turn it in place."""
    part(r, "ear_l", at)
    r.draw("front").draw()
    part(r, "ear_r", at)
    side_shapes(r)
    r.draw("front")
    if front_shapes:
        front_shapes(r)
    r.draw()


def head(r, J, side, front, mouth, mouth_front, t_side, t_front):
    """head: the side / front drawing with the mouth line (moved into the mouth part by _faces), plus "tongue" /
    "tongue@front" = the same head with a forked tongue flicked out from under the snout (state tongue_out; a
    head drawing, not a part: the parts budget)."""
    part(r, "head", J["head"])
    side(r)
    mouth(r)
    r.draw("front")
    front(r)
    mouth_front(r)
    r.draw("tongue")
    t_side(r)
    side(r)
    r.draw("tongue@front")
    t_front(r)
    front(r)
    r.draw()


def fork(tip_x, y, length, w, up=1.0):
    """A forked tongue pointing right from (tip_x - length, y): a slim strip splitting into two tips."""
    x0 = tip_x - length
    xs = tip_x - length * 0.3
    return [[x0, y - w / 2], [xs, y - w / 2], [tip_x, y - w * 1.6 * up], [xs + w * 0.6, y],
            [tip_x, y + w * 1.6 * up], [xs, y + w / 2], [x0, y + w / 2]]


def fork_front(cx, y0, length, w):
    """The forked tongue seen from the front: hanging down from the mouth, the tips spread."""
    y1 = y0 + length
    ys = y0 + length * 0.7
    return [[cx - w / 2, y0], [cx + w / 2, y0], [cx + w / 2, ys], [cx + w * 1.6, y1], [cx, ys + w * 0.6],
            [cx - w * 1.6, y1], [cx - w / 2, ys]]


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    J = PROPS["rounded"]
    part(r, "hips", J["hips"]).ellipse(-24, -44, 34, 17, "$skin")
    r.circle(-38, -51, 5, "$spot", **NONE).circle(-18, -54, 5, "$spot", **NONE)
    r.draw("front").ellipse(0, -40, 24, 15, "$skin").draw()
    part(r, "chest", J["chest"]).ellipse(16, -47, 28, 18, "$skin", rotate=-8)
    r.circle(4, -56, 4.6, "$spot", **NONE)
    r.draw("front").ellipse(0, -44, 27, 17, "$skin").ellipse(0, -40, 14, 8, "$belly", **NONE).draw()
    part(r, "neck", J["neck"])
    r.draw("front").draw()
    head(r, J,
         lambda r_: r_.circle(58, -74, 19, "$skin").ellipse(42, -60, 13, 11, "$skin", rotate=-35)
         .ellipse(77, -69, 17, 11, "$skin", rotate=8),
         lambda r_: r_.circle(0, -76, 19, "$skin").ellipse(0, -65, 13, 9, "$skin"),
         lambda r_: r_.line([[90, -65], [82, -62.5], [72, -63]], "$line", 3.4),
         lambda r_: r_.line([[-7, -61], [0, -59.5], [7, -61]], "$line", 3.4),
         lambda r_: r_.poly(fork(108, -64, 26, 4.2), "$tongue", **NONE),
         lambda r_: r_.poly(fork_front(0, -60, 17, 4.2), "$tongue", **NONE))
    eyes(r, 62, -79, (-11, 11), -80,
         lambda r_, x, y: r_.ellipse(x, y, 5, 6.2, "$eye", **NONE).circle(x + 1.6, y - 2.2, 3.3, "#ffffff", **NONE),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 5.0))
    ears(r, (47, -72), lambda r_: r_.ellipse(47, -72, 3.6, 4.4, "$skin.shade", **NONE))
    pts, fpts = J["tail"], J["ftail"]
    side, front = smooth_tail(pts, 24, 8, point=False), smooth_tail(fpts, 19, 7, back=6, point=False)
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(side[i], "$skin", smooth=True)
        r.draw("front").poly(front[i], "$skin", smooth=True).draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$skin.shade" if far else "$skin"
        sg = 1 if far else -1
        fx, hx = 24 + dx, -30 + dx
        part(r, f"arm_upper_{s}", (fx, -42)).capsule((fx, -43), (fx + 6, -26), 7.5, 6.5, fill)
        r.draw("front").capsule((sg * 18, -44), (sg * 34, -30), 7.5, 6.5, "$skin").draw()
        part(r, f"arm_lower_{s}", (fx + 6, -26)).capsule((fx + 6, -26), (fx + 3, -7), 6.5, 6, fill)
        r.draw("front").capsule((sg * 34, -30), (sg * 36, -7), 6.5, 6, "$skin").draw()
        part(r, f"hand_{s}", (fx + 3, -7)).ellipse(fx + 9, -5, 9.5, 5, fill)
        r.draw("front").ellipse(sg * 37, -5, 9, 5, "$skin").draw()
        part(r, f"leg_upper_{s}", (hx, -42)).ellipse(hx + 2, -36, 14, 11, fill, rotate=30)
        r.draw("front").capsule((sg * 20, -36), (sg * 42, -24), 7, 6.5, "$skin.shade").draw()
        part(r, f"leg_lower_{s}", (hx + 8, -26)).capsule((hx + 8, -26), (hx, -7), 6.5, 6, fill)
        r.draw("front").capsule((sg * 42, -24), (sg * 46, -7), 6.5, 6, "$skin.shade").draw()
        part(r, f"foot_{s}", (hx, -7)).ellipse(hx + 6, -5, 10, 5, fill)
        r.draw("front").ellipse(sg * 49, -5, 8.5, 5, "$skin.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat feet, one chord shade ───

def draw_simple(r):
    import dog as D
    J = PROPS["simple"]

    def shaded(pts, a, b, fill="$skin"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=4)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)

    hips = [[-62, -40], [-58, -52], [-44, -60], [-22, -62], [0, -60], [6, -30], [-20, -27], [-44, -29],
            [-57, -34]]
    part(r, "hips", J["hips"])
    shaded(hips, (-66, -30), (8, -40))
    r.poly(facets(-40, -51, 5, 5, 6, 30), "$spot", **NONE).poly(facets(-20, -53, 5, 5, 6, 30), "$spot", **NONE)
    r.draw("front")
    shaded([[-16, -54], [16, -54], [24, -46], [22, -30], [-22, -30], [-24, -46]], (-10, -26), (30, -44))
    r.draw()
    chest = [[-8, -60], [14, -62], [32, -58], [42, -50], [40, -38], [30, -30], [-8, -28]]
    part(r, "chest", J["chest"])
    shaded(chest, (4, -24), (46, -42))
    r.poly(facets(4, -54, 4.6, 4.6, 6, 30), "$spot", **NONE)
    r.draw("front")
    barrel = [[-18, -60], [18, -60], [27, -52], [28, -38], [20, -28], [-20, -28], [-28, -38], [-27, -52]]
    shaded(barrel, (-12, -22), (32, -46))
    r.poly(sym([[0, -48], [10, -46], [11, -38], [6, -33], [0, -32]]), "$belly", **NONE)
    r.draw()
    part(r, "neck", J["neck"])
    r.draw("front").draw()
    hd = [[34, -58], [42, -76], [54, -88], [70, -90], [82, -84], [96, -76], [99, -70], [94, -64], [76, -60],
          [56, -54], [42, -48]]
    fh = sym([[0, -94], [12, -92], [20, -82], [21, -72], [15, -62], [8, -57], [0, -56]])
    head(r, J, lambda r_: shaded(hd, (40, -46), (102, -72)), lambda r_: shaded(fh, (-6, -52), (26, -72)),
         lambda r_: r_.line([[94, -66.5], [85, -63.5], [75, -63.5]], "$line", 3.4),
         lambda r_: r_.line([[-7, -61], [0, -59.6], [7, -61]], "$line", 3.4),
         lambda r_: r_.poly(fork(120, -66, 28, 4.2), "$tongue", **NONE),
         lambda r_: r_.poly(fork_front(0, -60, 17, 4.2), "$tongue", **NONE))
    eyes(r, 68, -79, (-12, 12), -80, lambda r_, x, y: D._eye_plain(r_, x, y, 40),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 40))
    ears(r, (50, -72), lambda r_: r_.poly(facets(50, -72, 4, 4.6, 6, 0), "$skin.shade", **NONE))
    pts, fpts = J["tail"], J["ftail"]
    w = [28, 20, 12, 4]
    fw = [19, 14, 9, 4]
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(seg(pts[i], pts[i + 1], w[i], w[i + 1], ext=5), "$skin")
        r.draw("front").poly(seg(fpts[i], fpts[i + 1], fw[i], fw[i + 1], ext=4), "$skin").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$skin.shade" if far else "$skin"
        sg = 1 if far else -1
        fx, hx = 24 + dx, -30 + dx
        part(r, f"arm_upper_{s}", (fx, -42)).poly(seg((fx, -46), (fx + 6, -26), 14, 11, ext=3), fill)
        r.draw("front").poly(seg((sg * 18, -46), (sg * 35, -30), 13, 11, ext=3), "$skin").draw()
        part(r, f"arm_lower_{s}", (fx + 6, -26)).poly(seg((fx + 6, -26), (fx + 3, -8), 11, 9.5, ext=3), fill)
        r.draw("front").poly(seg((sg * 35, -30), (sg * 37, -8), 11, 9.5, ext=3), "$skin").draw()
        part(r, f"hand_{s}", (fx + 3, -8)).poly([[fx - 4, 0], [fx - 3, -9], [fx + 10, -9], [fx + 17, -3],
                                                 [fx + 17, 0]], fill)
        r.draw("front").poly([[sg * 37 - 8, 0], [sg * 37 - 7, -9], [sg * 37 + 7, -9], [sg * 37 + 8, 0]],
                             "$skin").draw()
        thigh = [[hx + 12, -52], [hx + 14, -38], [hx + 10, -26], [hx - 2, -24], [hx - 12, -34], [hx - 10, -48]]
        part(r, f"leg_upper_{s}", (hx, -42)).poly(thigh, fill)
        r.draw("front").poly(seg((sg * 20, -38), (sg * 43, -25), 12, 11, ext=3), "$skin.shade").draw()
        part(r, f"leg_lower_{s}", (hx + 6, -26)).poly(seg((hx + 6, -27), (hx, -8), 11, 9.5, ext=3), fill)
        r.draw("front").poly(seg((sg * 43, -25), (sg * 47, -8), 11, 9.5, ext=3), "$skin.shade").draw()
        part(r, f"foot_{s}", (hx, -8)).poly([[hx - 6, 0], [hx - 5, -9], [hx + 8, -9], [hx + 15, -3],
                                             [hx + 15, 0]], fill)
        r.draw("front").poly([[sg * 50 - 7, 0], [sg * 50 - 6, -9], [sg * 50 + 6, -9], [sg * 50 + 7, 0]],
                             "$skin.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts)


# ── professional: real lizard contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    J = PROPS["professional"]
    hips = [[-74, -34], [-64, -45], [-40, -51], [-10, -52], [12, -48], [14, -22], [-20, -18], [-54, -22]]
    part(r, "hips", J["hips"]).poly(hips, "$skin", smooth=True)
    r.poly([[-66, -27], [-52, -22], [-20, -18], [12, -21], [12, -27], [-22, -25], [-52, -28], [-68, -33]],
           "$skin.shade", smooth=True, **NONE)
    for x, y in ((-58, -42), (-40, -45.5), (-22, -46.5), (-4, -46)):
        r.ellipse(x, y, 5.2, 2.8, "$spot", **NONE)
    r.ellipse(-34, -49.5, 14, 2.2, "$skin.light", **NONE)
    r.draw("front")
    r.poly([[-16, -52], [16, -52], [23, -44], [22, -30], [-22, -30], [-23, -44]], "$skin", smooth=True).draw()
    chest = [[-4, -50], [18, -53], [34, -56], [44, -48], [44, -36], [34, -24], [10, -20], [-4, -21]]
    part(r, "chest", J["chest"]).poly(chest, "$skin", smooth=True)
    r.poly([[10, -22], [32, -26], [40, -34], [40, -30], [32, -24], [12, -20]], "$skin.shade", smooth=True, **NONE)
    r.ellipse(14, -47, 5, 2.8, "$spot", **NONE)
    r.draw("front")
    barrel = [[-18, -56], [18, -56], [25, -48], [25, -36], [18, -26], [-18, -26], [-25, -36], [-25, -48]]
    r.poly(barrel, "$skin", smooth=True)
    r.poly(sym([[0, -46], [9, -45], [11, -36], [6, -29], [0, -28]]), "$belly", smooth=True)
    r.draw()
    part(r, "neck", J["neck"]).poly([[26, -44], [34, -58], [48, -70], [62, -66], [56, -52], [44, -36]], "$skin",
                                    smooth=True)
    r.draw("front").draw()
    hd = [[44, -62], [52, -78], [66, -86], [80, -85], [96, -78], [110, -71], [113, -66], [108, -62], [92, -59],
          [74, -58], [58, -56]]
    fh = sym([[0, -90], [10, -88], [17, -80], [18, -70], [13, -62], [7, -58], [0, -57]])

    def side(r_):
        r_.poly(hd, "$skin", smooth=True)
        r_.poly([[62, -59], [76, -61.5], [94, -62], [104, -63.5], [94, -60.5], [76, -60]], "$belly", smooth=True)
        r_.ellipse(70, -82, 9, 2.4, "$skin.light", rotate=-8, **NONE)
        r_.ellipse(104, -71.5, 2.4, 2.2, "$line", **NONE)

    def front(r_):
        r_.poly(fh, "$skin", smooth=True)
        r_.ellipse(-4, -84, 5, 2.2, "$skin.light", rotate=-10, **NONE)
        r_.ellipse(-3.5, -68, 2.2, 2.2, "$line", **NONE).ellipse(3.5, -68, 2.2, 2.2, "$line", **NONE)

    head(r, J, side, front, lambda r_: r_.line([[110, -64.5], [96, -63.6], [80, -64.2]], "$line", 2.1),
         lambda r_: r_.line([[-6, -62], [0, -61.2], [6, -62]], "$line", 2.1),
         lambda r_: r_.poly(fork(130, -64.5, 24, 3.2), "$tongue", **NONE),
         lambda r_: r_.poly(fork_front(0, -61.5, 14, 3.2), "$tongue", **NONE))
    eyes(r, 80, -75, (-11, 11), -78,
         lambda r_, x, y: r_.ellipse(x, y, 3.4, 4.6, "$eye", **NONE).circle(x + 1, y - 1.7, 2.1, "#ffffff", **NONE),
         lambda r_, x, y: D._blink(2.1)(r_, x, y, 40))
    ears(r, (58, -70), lambda r_: r_.ellipse(58, -70, 3.2, 4.2, "$skin.shade", **NONE))
    pts, fpts = J["tail"], J["ftail"]
    side = smooth_tail(pts, 22, 2.5)
    front = smooth_tail(fpts, 15, 2.5, back=6)
    for i, pid in enumerate(TAIL):
        part(r, pid, pts[i]).poly(side[i], "$skin", smooth=True)
        r.draw("front").poly(front[i], "$skin", smooth=True).draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$skin.shade" if far else "$skin"
        sg = 1 if far else -1
        fx, hx = 26 + dx, -42 + dx
        part(r, f"arm_upper_{s}", (fx, -38)).poly([[fx - 7, -42], [fx + 7, -42], [fx + 11, -26], [fx + 3, -22]],
                                                  fill, smooth=True)
        r.draw("front").poly(seg((sg * 17, -42), (sg * 33, -28), 9, 7.5, ext=3), "$skin", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx + 7, -24)).poly(seg((fx + 7, -25), (fx + 2, -6), 7.5, 6, ext=3), fill,
                                                      smooth=True)
        r.draw("front").poly(seg((sg * 33, -28), (sg * 35, -6), 7.5, 6, ext=3), "$skin", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 2, -6)).poly([[fx - 4, 0], [fx - 3, -6], [fx + 4, -7], [fx + 12, -3.5],
                                                 [fx + 15, 0]], fill, smooth=True)
        r.draw("front").poly([[sg * 35 - 7, 0], [sg * 35 - 4, -6], [sg * 35 + 4, -6], [sg * 35 + 7, 0]],
                             "$skin", smooth=True).draw()
        thigh = [[hx + 14, -48], [hx + 16, -34], [hx + 12, -24], [hx + 2, -22], [hx - 10, -30], [hx - 12, -44]]
        part(r, f"leg_upper_{s}", (hx, -38)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((sg * 18, -38), (sg * 41, -24), 9, 8, ext=3), "$skin.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx + 8, -24)).poly(seg((hx + 8, -25), (hx, -6), 8, 6.5, ext=3), fill,
                                                      smooth=True)
        r.draw("front").poly(seg((sg * 41, -24), (sg * 45, -6), 8, 6.5, ext=3), "$skin.shade", smooth=True).draw()
        part(r, f"foot_{s}", (hx, -6)).poly([[hx - 8, 0], [hx - 6, -6.5], [hx + 4, -7], [hx + 14, -3.5],
                                             [hx + 18, 0]], fill, smooth=True)
        r.draw("front").poly([[sg * 47 - 7, 0], [sg * 47 - 4, -6], [sg * 47 + 4, -6], [sg * 47 + 7, 0]],
                             "$skin.shade", smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r, fpts)


COLOURS = {
    "rounded": {"skin": "#5cc46a", "belly": "#fff3dc", "spot": "#2f8f45", "tongue": "#ff8fa3", "eye": "#2b2118",
                "line": "#1f4a24"},
    "simple": {"skin": "#5cc46a", "belly": "#fff3dc", "spot": "#3a9a4c", "tongue": "#ff8fa3", "eye": "#2b2118",
               "line": "#36763f"},
    "professional": {"skin": "#4e9a58", "belly": "#ece3b0", "spot": "#2f6b38", "tongue": "#d9707e",
                     "eye": "#262b33", "line": "#1f3e23"},
}
VARIANTS = {
    "rounded": {"brown": {"skin": "#b07a4a", "spot": "#7a4e28", "line": "#4a2a12"}},
    "simple": {"brown": {"skin": "#b98552", "spot": "#8a5a30", "line": "#6b4422"}},
    "professional": {"brown": {"skin": "#975f3c", "spot": "#6a4026", "line": "#3c2618"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 9, "w": 27, "d": 14}, "simple": {"h": 9, "w": 28, "d": 14.5},
        "professional": {"h": 9, "w": 32, "d": 14.5}}


def _build_body(style: str) -> Rig:
    """One style of the lizard: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Lizard", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.state("tongue_in", {"head": {"swap": "plain"}})
    r.state("tongue_out", {"head": {"swap": "tongue"}})
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} green lizard on all fours with its head raised, a row of dark "
                             "spots down the back and a long tapering tail, side view facing right; front view; "
                             "walks, blinks, talks, flicks its forked tongue (state tongue_out).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "lizard"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"lizard-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
