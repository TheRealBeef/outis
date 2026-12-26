#!/usr/bin/env python3
"""The baby chick (1F424; the front-facing chick 1F425 = its front view) in every style (rounded, simple,
professional) from ONE shared structure (asset prompt, Manual/Agent/Guides/Making assets): SKELETON + PROPS
+ each style's own draw_<style>(r, J, P) + build(style), as items/bird.py. Only the skeleton (part ids,
parents, z), joint names and metadata are shared; every style builds its own bodies (rounded blobs and
pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/baby_chick.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/baby_chick.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan waddling (the chicken's plan: chicks share its bones and gaits): a fluffy yellow ball body, a
big round head with a little fluff tuft on the crown, a small orange beak, stubby wings, a tail nub, short orange
legs. Side view facing right (drawn) + front view (the front-facing chick). Wings "open" (upstroke) / "down"
(downstroke) per view = the stubby wing spread from the shoulder. Rig coords face right, y down, ground at y 0,
x 0 under the body; _r = near side (z > 0; front view: the viewer's left), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent, even  # noqa: E402

META = dict(id="baby_chick", name="baby chick", emoji="1F424", group="animals_nature", subgroup="animal-bird",
            tags=["chick", "baby chick", "bird", "animal", "spring", "easter", "farm", "hatchling"], kind="creature",
            template="bird", plan="waddling", drawn="side", main="body", tier=1,
            size_cm={"h": 8, "w": 7, "d": 6}, aliases=["chick", "front-facing baby chick", "hatchling"])

SKELETON = {
    "hips": (None, 0), "head": ("hips", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
FRONT_Z = {"tail_1": -20, "wing_l": 12, "wing_tip_l": 11, "wing_r": 12, "wing_tip_r": 11,
           "leg_upper_l": -14, "leg_upper_r": -14, "leg_lower_l": -13, "leg_lower_r": -13, "foot_l": -12,
           "foot_r": -12}
PROPS = {
    "rounded": {"leg": 11, "bw": 33, "bh": 29, "hr": 25, "beak": 9, "far": 6, "hip": 0.3, "fw": 0.86},
    "simple": {"leg": 12, "bw": 33, "bh": 27, "hr": 23, "beak": 10, "far": 6, "hip": 0.3, "fw": 0.84},
    "professional": {"leg": 14, "bw": 31, "bh": 25, "hr": 16.5, "beak": 8, "far": 5, "hip": 0.25, "fw": 0.8},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style. "_f..." = front-view pivots."""
    leg, bw, bh, hr = P["leg"], P["bw"], P["bh"], P["hr"]
    cy = -(leg + bh)
    hc = (bw * 0.42, cy - bh * 0.55 - hr * 0.6)
    J = {"hips": (0, cy), "_c": (0, cy), "_hc": hc, "head": (bw * 0.35, cy - bh * 0.55),
         "eye_r": (hc[0] + hr * 0.4, hc[1] - hr * 0.1), "jaw": (hc[0] + hr * 0.86, hc[1] + hr * 0.08),
         "tail_1": (-bw * 0.85, cy - bh * 0.15)}
    fw = bw * P["fw"]
    F = {"hips": (0, cy), "head": (0, cy - bh * 0.55), "eye_r": (0, hc[1] - hr * 0.1),
         "jaw": (0, hc[1] + hr * 0.12), "tail_1": (0, cy - bh * 0.2)}
    for s, dx, sx in (("l", -P["far"], 1), ("r", 0, -1)):
        J[f"wing_{s}"] = (bw * 0.22 + dx, cy - bh * 0.4)
        J[f"wing_tip_{s}"] = (-bw * 0.45 + dx, cy + bh * 0.2)
        lx = bw * 0.12 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"leg_lower_{s}"] = (lx, -leg + 2)
        J[f"foot_{s}"] = (lx + 1, -2)
        fx = sx * fw * 0.36
        F[f"wing_{s}"] = (sx * fw * 0.82, cy - bh * 0.3)
        F[f"wing_tip_{s}"] = (sx * fw * 0.95, cy + bh * 0.1)
        F[f"leg_upper_{s}"] = (fx, cy + bh * P["hip"])
        F[f"leg_lower_{s}"] = (fx, -leg + 2)
        F[f"foot_{s}"] = (fx, -2)
    J["_F"] = F
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    j = J[pid]
    return r.part(pid, [round(j[0], 2), round(j[1], 2)], parent=parent, std=pid, z=z)


def _sel(r, pid):
    """Select an existing part again (later shapes / draw() go to it)."""
    r._cur = next(p for p in r.data["parts"] if p["id"] == pid)
    r._into = None
    return r


def quad(x0, y0, x1, y1, w0, w1):
    """A tapered limb quad from to."""
    dx, dy = x1 - x0, y1 - y0
    n = math.hypot(dx, dy) or 1
    nx, ny = -dy / n, dx / n
    return [[x0 + nx * w0 / 2, y0 + ny * w0 / 2], [x1 + nx * w1 / 2, y1 + ny * w1 / 2],
            [x1 - nx * w1 / 2, y1 - ny * w1 / 2], [x0 - nx * w0 / 2, y0 - ny * w0 / 2]]


def spline(pts, per=6):
    """A closed Catmull-Rom curve through the corner points, sampled densely (a smooth contour from a few
    control points; drawn with smooth=False so nothing overshoots)."""
    out, n = [], len(pts)
    for i in range(n):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
        for k in range(per):
            t = k / per
            t2, t3 = t * t, t * t * t
            out.append([round(0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                     + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3), 2) for j in (0, 1)])
    return out


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


def mirror(pts):
    return [[-x, y] for x, y in pts]


def sym(half):
    """A symmetric outline from its right half (top to bottom, x >= 0)."""
    return [[x, y] for x, y in half] + [[-x, y] for x, y in reversed(half) if abs(x) > 1e-6]


def tuft(hx, top, hr, kind):
    """The crown fluff: three little spikes (kind soft = round lobes, sharp = card points, wisp = one curl pair)."""
    if kind == "wisp":
        return [[hx - hr * 0.3, top + hr * 0.18], [hx - hr * 0.36, top - hr * 0.2], [hx - hr * 0.12, top - hr * 0.02],
                [hx - hr * 0.02, top - hr * 0.34], [hx + hr * 0.12, top - hr * 0.02], [hx + hr * 0.32, top - hr * 0.16],
                [hx + hr * 0.24, top + hr * 0.18]]
    return [[hx - hr * 0.34, top + hr * 0.2], [hx - hr * 0.46, top - hr * 0.22], [hx - hr * 0.18, top - hr * 0.02],
            [hx - hr * 0.04, top - hr * 0.36], [hx + hr * 0.1, top - hr * 0.02], [hx + hr * 0.36, top - hr * 0.2],
            [hx + hr * 0.28, top + hr * 0.2]]


def spread_pts(P, J, s, kind, lobes="soft", front=False):
    """A stubby chick wing spread from the shoulder: a short blade, round leading edge, 3 feather lobes on the
    trailing edge (soft = round scallops, cut = straight notches)."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = (J["_F"] if front else J)[f"wing_{s}"]
    far = s == "l"
    if front:
        side = 1 if far else -1
        deg = {"open": -40, "down": 35}[kind]
        ang = math.radians(deg) if side > 0 else math.pi - math.radians(deg)
    else:
        ang = math.radians({"open": -108 if far else -120, "down": 102 if far else 112}[kind])
    ln, wd = bw * 0.95, bh * 0.62
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if front:
        if (ny < 0) == (kind == "open"):
            nx, ny = -nx, -ny
    elif nx > 0:
        nx, ny = -nx, -ny
    lead = [(-0.1, -0.25), (0.3, -0.38), (0.7, -0.3), (0.96, -0.1), (1.02, 0.08)]
    trail = []
    if lobes == "soft":
        for a0, a1, depth in ((1.0, 0.68, 0.36), (0.68, 0.38, 0.3), (0.38, 0.06, 0.24)):
            for i in range(1, 7):
                t = i / 6
                a = a0 + (a1 - a0) * t
                trail.append((a, 0.22 + 0.18 * (1 - a) + depth * math.sin(math.pi * t)))
    else:
        trail = [(0.9, 0.5), (0.78, 0.3), (0.62, 0.62), (0.5, 0.4), (0.32, 0.66), (0.18, 0.44), (0.02, 0.5)]
    return [[sx + ux * a * ln + nx * b * wd, sy + uy * a * ln + ny * b * wd] for a, b in lead + trail]


def spread(r, J, P, lobes, smooth, fills=("$body.shade", "$body"), front_fills=None):
    """open / down drawings of both wings in both views (empty tips while spread)."""
    ff = front_fills or (fills[1], fills[1])
    for s, fill, ffill in (("l", fills[0], ff[0]), ("r", fills[1], ff[1])):
        for kind in ("open", "down"):
            for front in (False, True):
                pts = spread_pts(P, J, s, kind, lobes, front)
                name = f"{kind}@front" if front else kind
                _sel(r, f"wing_{s}").draw(name).poly(even(pts, 2.5) if smooth else pts, ffill if front else fill,
                                                      smooth=smooth)
                _sel(r, f"wing_tip_{s}").draw(name)
    r.draw()


def front_beak(r, P, J, smooth, fill="$beak", ink="$line"):
    """The front-view beak (a small diamond: upper half points down over the lower) and its mouth drawings:
    open / o / e (lower half drops, the gape shows) and smile (a little open, corners up)."""
    hr = P["hr"]
    bx, by = J["_F"]["jaw"]
    w, h = hr * 0.26, hr * 0.2

    def up(dy=0.0):
        return [[bx - w, by + dy], [bx, by - h * 0.55], [bx + w, by + dy], [bx, by + h + dy * 0.3]]

    def lo(dy):
        return [[bx - w * 0.78, by + h * 0.25 + dy], [bx + w * 0.78, by + h * 0.25 + dy], [bx, by + h * 1.2 + dy]]
    kw = {"smooth": smooth}
    pts = up()
    r.draw("front").poly(even(pts, 1.5) if smooth else pts, fill, **kw)
    for name, drop, gape in (("open", h * 0.95, True), ("o", h * 0.7, True), ("e", h * 0.4, True),
                             ("smile", h * 0.45, True)):
        r.draw(f"{name}@front")
        if gape:
            g = [[bx - w * 0.7, by + h * 0.2], [bx + w * 0.7, by + h * 0.2], [bx, by + h * 0.9 + drop]]
            r.poly(g, ink, stroke="none")
        low = lo(drop)
        if name == "smile":
            low = [[bx - w * 1.05, by + h * 0.05 + drop * 0.4], [bx + w * 1.05, by + h * 0.05 + drop * 0.4],
                   [bx, by + h * 1.15 + drop]]
        r.poly(even(low, 1.5) if smooth else low, fill, **kw)
        u = up(-h * 0.12 if name == "smile" else 0.0)
        r.poly(even(u, 1.5) if smooth else u, fill, **kw)
    r.draw()


def front_view(r, J):
    F = J["_F"]
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}) or p["id"] in F:
            pid = p["id"]
            if pid not in F:
                continue
            pose[pid] = {"swap": "front", **({"z": FRONT_Z[pid]} if pid in FRONT_Z else {}),
                         "joint_x": round(F[pid][0], 2), "joint_y": round(F[pid][1], 2)}
    return r.view("front", pose)


def draw_rounded(r, J, P):
    bw, bh, hr, b = P["bw"], P["bh"], P["hr"], P["beak"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    F = J["_F"]
    fw = bw * P["fw"]
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$body")
    r.ellipse(cx + bw * 0.32, cy + bh * 0.3, bw * 0.46, bh * 0.5, "$belly", **NONE)
    r.draw("front").ellipse(0, cy, fw, bh, "$body")
    r.ellipse(0, cy + bh * 0.32, fw * 0.55, bh * 0.5, "$belly", **NONE)
    r.draw()
    part(r, J, "head").circle(hx, hy, hr, "$body")
    r.poly(even(tuft(hx - hr * 0.1, hy - hr * 0.92, hr, "soft"), 2), "$body", smooth=True)
    r.draw("front").circle(0, hy, hr, "$body")
    r.poly(even(tuft(0, hy - hr * 0.92, hr, "soft"), 2), "$body", smooth=True)
    r.draw()
    ex, ey = J["eye_r"]
    erx, ery = hr * 0.14, hr * 0.18
    part(r, J, "eye_r").ellipse(ex, ey, erx, ery, "$eye", **NONE)
    r.circle(ex + erx * 0.35, ey - ery * 0.4, max(1.6, erx * 0.42), "#ffffff", **NONE)
    r.draw("closed").line([[ex - erx * 1.3, ey], [ex, ey + ery * 0.55], [ex + erx * 1.3, ey]], "$eye", 2.6)
    fy = F["eye_r"][1]
    r.draw("front")
    for sx in (-1, 1):
        r.ellipse(sx * hr * 0.4, fy, erx, ery, "$eye", **NONE)
        r.circle(sx * hr * 0.4 + erx * 0.35, fy - ery * 0.4, max(1.6, erx * 0.42), "#ffffff", **NONE)
    r.draw("closed@front")
    for sx in (-1, 1):
        x0 = sx * hr * 0.4
        r.line([[x0 - erx * 1.3, fy], [x0, fy + ery * 0.55], [x0 + erx * 1.3, fy]], "$eye", 2.6)
    r.draw()
    jx, jy = J["jaw"]
    part(r, J, "jaw").poly(even([[jx - 2, jy - hr * 0.2], [jx + b * 0.55, jy - hr * 0.12], [jx + b, jy + hr * 0.02],
                                 [jx + b * 0.5, jy + hr * 0.16], [jx - 2, jy + hr * 0.22]], 1.5), "$beak", smooth=True)
    front_beak(r, P, J, True)
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly(even([[tx + 8, ty - 6], [tx - 4, ty - 13], [tx - 10, ty - 11], [tx - 7, ty - 3],
                                    [tx + 2, ty + 6], [tx + 9, ty + 4]], 2), "$body.shade", smooth=True)
    r.draw("front").draw()
    for s, fill in (("l", "$body.shade"), ("r", "$body")):
        wx, wy = J[f"wing_{s}"]
        leaf = [[wx + 4, wy - 1], [wx - bw * 0.3, wy - bh * 0.06], [wx - bw * 0.66, wy + bh * 0.3],
                [wx - bw * 0.5, wy + bh * 0.56], [wx - bw * 0.1, wy + bh * 0.46], [wx + 5, wy + bh * 0.2]]
        part(r, J, f"wing_{s}").poly(spline(leaf, 6), fill)
        fx, fy2 = F[f"wing_{s}"]
        sx = 1 if s == "l" else -1
        stub = [[fx - sx * 4, fy2 - 3], [fx + sx * fw * 0.22, fy2 + bh * 0.05], [fx + sx * fw * 0.3, fy2 + bh * 0.4],
                [fx + sx * fw * 0.14, fy2 + bh * 0.62], [fx - sx * fw * 0.06, fy2 + bh * 0.5],
                [fx - sx * 6, fy2 + bh * 0.2]]
        r.draw("front").poly(spline(stub, 6), "$body").draw()
        part(r, J, f"wing_tip_{s}")
        r.draw("front").draw()
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, -P["leg"] - 1], [x, -P["leg"] + 2], 5.5, 5, bd)
        fx, fy2 = F[f"leg_upper_{s}"]
        r.draw("front").capsule([fx, -P["leg"] - 1], [fx, -P["leg"] + 2], 5.5, 5, "$body").draw()
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 2], [x, -3], 2.8, 2.6, lg)
        fx, fy2 = F[f"leg_lower_{s}"]
        r.draw("front").capsule([fx, fy2 - 2], [fx, -3], 2.8, 2.6, "$leg").draw()
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 3, -3, 7, 3, lg)
        fx, _ = F[f"foot_{s}"]
        r.draw("front").ellipse(fx, -3, 6, 3, "$leg").draw()
    spread(r, J, P, "soft", True, fills=("$body.shade", "$body"))


S_BODY = [(1.0, -0.12), (0.82, -0.62), (0.4, -0.94), (-0.2, -0.96), (-0.7, -0.7), (-0.98, -0.22), (-0.9, 0.36),
          (-0.52, 0.84), (0.02, 0.99), (0.56, 0.84), (0.92, 0.4)]
S_BELLY = [(0.95, -0.3), (0.97, 0.06), (0.66, 0.3), (0.26, 0.5), (0.1, 0.2), (0.5, -0.16)]
S_HEAD = [(1.0, 0.04), (0.76, -0.62), (0.2, -0.97), (-0.46, -0.88), (-0.92, -0.4), (-0.96, 0.26), (-0.56, 0.82),
          (0.14, 0.98), (0.78, 0.62)]
S_BODY_F = [(0.0, -0.98), (0.5, -0.88), (0.88, -0.48), (1.0, 0.04), (0.86, 0.52), (0.46, 0.9), (0.0, 0.99)]
S_BELLY_F = [(0.0, -0.28), (0.42, -0.14), (0.55, 0.22), (0.36, 0.56), (0.0, 0.66)]
S_HEAD_F = [(0.0, -0.99), (0.56, -0.84), (0.94, -0.36), (0.96, 0.24), (0.62, 0.8), (0.0, 0.98)]


def _chord(r, pts, a, b, fill):
    _, dark = chord_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, fill, **NONE)


def draw_simple(r, J, P):
    bw, bh, hr, b = P["bw"], P["bh"], P["hr"], P["beak"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    F = J["_F"]
    fw = bw * P["fw"]
    body = _at(S_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$body")
    _chord(r, body, [cx - bw * 0.4, cy + bh * 1.05], [cx + bw * 1.05, cy + bh * 0.05], "$body.shade")
    belly = _at(S_BELLY, cx, cy, bw, bh)
    r.poly(belly, "$belly", **NONE)
    _chord(r, belly, [cx - bw * 0.4, cy + bh * 1.05], [cx + bw * 1.05, cy + bh * 0.05], "$belly.shade")
    fbody = _at(sym(S_BODY_F), 0, cy, fw, bh)
    r.draw("front").poly(fbody, "$body")
    _chord(r, fbody, [-fw * 0.5, cy + bh * 1.05], [fw * 1.05, cy + bh * 0.1], "$body.shade")
    fbelly = _at(sym(S_BELLY_F), 0, cy, fw, bh)
    r.poly(fbelly, "$belly", **NONE)
    _chord(r, fbelly, [-fw * 0.5, cy + bh * 1.05], [fw * 1.05, cy + bh * 0.1], "$belly.shade")
    r.draw()
    head = _at(S_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$body")
    r.poly(tuft(hx - hr * 0.1, hy - hr * 0.9, hr, "sharp"), "$body")
    _chord(r, head, [hx - hr * 0.5, hy + hr * 1.05], [hx + hr * 1.1, hy + hr * 0.1], "$body.shade")
    fhead = _at(sym(S_HEAD_F), 0, hy, hr, hr)
    r.draw("front").poly(fhead, "$body")
    r.poly(tuft(0, hy - hr * 0.9, hr, "sharp"), "$body")
    _chord(r, fhead, [-hr * 0.5, hy + hr * 1.05], [hr * 1.1, hy + hr * 0.1], "$body.shade")
    r.draw()
    ex, ey = J["eye_r"]
    erx, ery = hr * 0.13, hr * 0.17
    part(r, J, "eye_r").ellipse(ex, ey, erx, ery, "$eye", **NONE)
    r.draw("closed").line([[ex - erx * 1.3, ey], [ex, ey + ery * 0.5], [ex + erx * 1.3, ey]], "$eye", 2.4,
                          smooth=False)
    fy = F["eye_r"][1]
    r.draw("front")
    for sx in (-1, 1):
        r.ellipse(sx * hr * 0.4, fy, erx, ery, "$eye", **NONE)
    r.draw("closed@front")
    for sx in (-1, 1):
        x0 = sx * hr * 0.4
        r.line([[x0 - erx * 1.3, fy], [x0, fy + ery * 0.5], [x0 + erx * 1.3, fy]], "$eye", 2.4, smooth=False)
    r.draw()
    jx, jy = J["jaw"]
    part(r, J, "jaw").poly([[jx - 2, jy - hr * 0.2], [jx + b, jy + hr * 0.02], [jx - 2, jy + hr * 0.22]], "$beak")
    front_beak(r, P, J, False)
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly([[tx + 8, ty - 6], [tx - 9, ty - 13], [tx - 5, ty + 2], [tx + 8, ty + 5]], "$body")
    r.draw("front").draw()
    for s in ("l", "r"):
        wx, wy = J[f"wing_{s}"]
        shard = [[wx + 3, wy - 2], [wx - bw * 0.3, wy - bh * 0.12], [wx - bw * 0.8, wy + bh * 0.2],
                 [wx - bw * 0.56, wy + bh * 0.32], [wx - bw * 0.62, wy + bh * 0.46], [wx - bw * 0.25, wy + bh * 0.5],
                 [wx + 2, wy + bh * 0.3]]
        fill = "$wing.shade" if s == "l" else "$wing"
        part(r, J, f"wing_{s}").poly(shard, fill, **NONE)
        fx, fy2 = F[f"wing_{s}"]
        sx = 1 if s == "l" else -1
        stub = [[fx - sx * 5, fy2 - 3], [fx + sx * fw * 0.24, fy2 + bh * 0.06], [fx + sx * fw * 0.3, fy2 + bh * 0.46],
                [fx + sx * fw * 0.08, fy2 + bh * 0.6], [fx - sx * 6, fy2 + bh * 0.3]]
        r.draw("front").poly(stub, "$wing").draw()
        part(r, J, f"wing_tip_{s}")
        r.draw("front").draw()
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, -P["leg"] - 2, x, -P["leg"] + 2, 11, 9), bd)
        fx, fy2 = F[f"leg_upper_{s}"]
        r.draw("front").poly(quad(fx, -P["leg"] - 2, fx, -P["leg"] + 2, 11, 9), "$body").draw()
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x, -3, 5, 4.2), lg)
        fx, fy2 = F[f"leg_lower_{s}"]
        r.draw("front").poly(quad(fx, fy2 - 3, fx, -3, 5, 4.2), "$leg").draw()
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 5, 0], [x - 4, -5], [x + 7, -5], [x + 12, 0]], lg)
        fx, _ = F[f"foot_{s}"]
        r.draw("front").poly([[fx - 7, 0], [fx - 5, -5], [fx + 5, -5], [fx + 7, 0]], "$leg").draw()
    spread(r, J, P, "cut", False, fills=("$wing.shade", "$wing"), front_fills=("$wing", "$wing"))


def draw_professional(r, J, P):
    bw, bh, hr, b = P["bw"], P["bh"], P["hr"], P["beak"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    F = J["_F"]
    fw = bw * P["fw"]
    body = [[cx + bw * 0.9, cy - bh * 0.5], [cx + bw * 1.0, cy + bh * 0.05], [cx + bw * 0.8, cy + bh * 0.66],
            [cx + bw * 0.25, cy + bh * 1.0], [cx - bw * 0.45, cy + bh * 0.88], [cx - bw * 0.88, cy + bh * 0.38],
            [cx - bw * 1.0, cy - bh * 0.22], [cx - bw * 0.68, cy - bh * 0.78], [cx - bw * 0.05, cy - bh * 0.98],
            [cx + bw * 0.55, cy - bh * 0.88]]
    part(r, J, "hips").poly(spline(body), "$body")
    breast = [[cx + bw * 0.92, cy - bh * 0.35], [cx + bw * 0.98, cy + bh * 0.1], [cx + bw * 0.78, cy + bh * 0.64],
              [cx + bw * 0.25, cy + bh * 0.94], [cx - bw * 0.25, cy + bh * 0.82], [cx + bw * 0.15, cy + bh * 0.35],
              [cx + bw * 0.55, cy - bh * 0.1]]
    r.poly(spline(breast), "$belly")
    r.poly(crescent(cx, cy, bw * 0.95, bh * 0.94, 30, 150, bh * 0.22), "$body.shade", **NONE)
    fbody = _at(sym([(0.0, -0.98), (0.6, -0.84), (0.94, -0.36), (0.96, 0.22), (0.7, 0.74), (0.3, 0.97),
                     (0.0, 1.0)]), 0, cy, fw, bh)
    r.draw("front").poly(spline(fbody), "$body")
    r.poly(spline(_at(sym([(0.0, -0.3), (0.45, -0.18), (0.62, 0.3), (0.42, 0.78), (0.0, 0.9)]), 0, cy, fw, bh)),
           "$belly")
    r.poly(crescent(0, cy, fw * 0.94, bh * 0.94, 20, 120, bh * 0.2), "$body.shade", **NONE)
    r.draw()
    head = [[hx + hr * 0.98, hy + hr * 0.05], [hx + hr * 0.78, hy - hr * 0.62], [hx + hr * 0.15, hy - hr * 0.98],
            [hx - hr * 0.6, hy - hr * 0.8], [hx - hr * 0.98, hy - hr * 0.12], [hx - hr * 0.75, hy + hr * 0.62],
            [hx - hr * 0.05, hy + hr * 0.95], [hx + hr * 0.7, hy + hr * 0.7]]
    part(r, J, "head").poly(spline(head), "$body")
    r.poly(spline(tuft(hx - hr * 0.15, hy - hr * 0.92, hr, "wisp")), "$body")
    r.ellipse(hx - hr * 0.3, hy - hr * 0.5, hr * 0.36, hr * 0.13, "$body.light", rotate=-28, **NONE)
    fhead = _at(sym([(0.0, -0.98), (0.6, -0.8), (0.97, -0.2), (0.88, 0.42), (0.5, 0.86), (0.0, 0.98)]), 0, hy, hr, hr)
    r.draw("front").poly(spline(fhead), "$body")
    r.poly(spline(tuft(0, hy - hr * 0.92, hr, "wisp")), "$body")
    r.ellipse(-hr * 0.42, hy - hr * 0.5, hr * 0.3, hr * 0.12, "$body.light", rotate=-28, **NONE)
    r.draw()
    ex, ey = J["eye_r"]
    erx, ery = hr * 0.12, hr * 0.15
    part(r, J, "eye_r").ellipse(ex, ey, erx, ery, "$eye", **NONE)
    r.circle(ex + erx * 0.3, ey - ery * 0.38, max(1.0, erx * 0.38), "#ffffff", **NONE)
    r.draw("closed").line([[ex - erx * 1.3, ey], [ex, ey + ery * 0.5], [ex + erx * 1.3, ey]], "$eye", 1.6)
    fy = F["eye_r"][1]
    r.draw("front")
    for sx in (-1, 1):
        r.ellipse(sx * hr * 0.4, fy, erx, ery, "$eye", **NONE)
        r.circle(sx * hr * 0.4 + erx * 0.3, fy - ery * 0.38, max(1.0, erx * 0.38), "#ffffff", **NONE)
    r.draw("closed@front")
    for sx in (-1, 1):
        x0 = sx * hr * 0.4
        r.line([[x0 - erx * 1.3, fy], [x0, fy + ery * 0.5], [x0 + erx * 1.3, fy]], "$eye", 1.6)
    r.draw()
    jx, jy = J["jaw"]
    part(r, J, "jaw").poly([[jx - 2, jy - hr * 0.18], [jx + b * 0.6, jy - hr * 0.11], [jx + b, jy + hr * 0.02],
                            [jx + b * 0.5, jy + hr * 0.12], [jx - 2, jy + hr * 0.2]], "$beak")
    front_beak(r, P, J, True)
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly(spline([[tx + 8, ty - 5], [tx - 2, ty - 10], [tx - 7, ty - 9], [tx - 4, ty - 2],
                                      [tx + 2, ty + 4], [tx + 8, ty + 4]], 4), "$body")
    r.draw("front").draw()
    for s in ("l", "r"):
        wx, wy = J[f"wing_{s}"]
        wing = [[wx + 3, wy - 3], [wx - bw * 0.3, wy - bh * 0.12], [wx - bw * 0.62, wy + bh * 0.16],
                [wx - bw * 0.74, wy + bh * 0.42], [wx - bw * 0.55, wy + bh * 0.4], [wx - bw * 0.48, wy + bh * 0.54],
                [wx - bw * 0.3, wy + bh * 0.48], [wx - bw * 0.18, wy + bh * 0.58], [wx + 0, wy + bh * 0.38],
                [wx + 4, wy + bh * 0.12]]
        fill = "$wing.shade" if s == "l" else "$wing"
        part(r, J, f"wing_{s}").poly(spline(wing, 4), fill)
        fx, fy2 = F[f"wing_{s}"]
        sx = 1 if s == "l" else -1
        stub = [[fx - sx * 4, fy2 - 3], [fx + sx * fw * 0.2, fy2 + bh * 0.04], [fx + sx * fw * 0.28, fy2 + bh * 0.4],
                [fx + sx * fw * 0.18, fy2 + bh * 0.52], [fx + sx * fw * 0.1, fy2 + bh * 0.46],
                [fx - sx * fw * 0.02, fy2 + bh * 0.56], [fx - sx * 5, fy2 + bh * 0.24]]
        r.draw("front").poly(spline(stub), "$wing").draw()
        part(r, J, f"wing_tip_{s}")
        r.draw("front").draw()
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(spline(quad(x, -P["leg"] - 1, x, -P["leg"] + 3, 8, 6.5), 4), bd)
        fx, fy2 = F[f"leg_upper_{s}"]
        r.draw("front").poly(spline(quad(fx, -P["leg"] - 1, fx, -P["leg"] + 3, 8, 6.5), 4), "$body").draw()
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x, -2, 3.4, 2.8), lg)
        fx, fy2 = F[f"leg_lower_{s}"]
        r.draw("front").poly(quad(fx, fy2 - 3, fx, -2, 3.4, 2.8), "$leg").draw()
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2, ey2 in ((x + 9, -0.4), (x + 6.5, 0), (x + 4, 0), (x - 5, 0)):
            r.poly(quad(x, -2, ex2, ey2 - 0.6, 2.2, 1.3), lg)
        fx, _ = F[f"foot_{s}"]
        r.draw("front")
        for ex2 in (fx - 5, fx, fx + 5):
            r.poly(quad(fx, -2.4, ex2, -0.6, 2.2, 1.6), "$leg")
        r.draw()
    spread(r, J, P, "soft", True, fills=("$wing.shade", "$wing"), front_fills=("$wing", "$wing"))


COLOURS = {
    "rounded": {"body": "#ffd23f", "belly": "#fff3dc", "beak": "#ff7a2e", "leg": "#ff9a2e", "eye": "#2b2118",
                "line": "#5a3e08"},
    "simple": {"body": "#ffd23f", "belly": "#fff3dc", "wing": "#f0b040", "beak": "#ff9a2e", "leg": "#ff9a2e",
               "eye": "#2b2118", "line": "#93700c"},
    "professional": {"body": "#ecc747", "belly": "#f6e3a0", "wing": "#d9ad35", "beak": "#d9843a", "leg": "#d9843a",
                     "eye": "#262b33", "line": "#5c4a14"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
MERGE = {"rounded": ["leg_upper_r", "leg_upper_l"],
         "simple": ["leg_upper_r", "leg_upper_l", "wing_l", "wing_r"],
         "professional": ["leg_upper_r", "leg_upper_l", "wing_l"]}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Baby chick", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    front_view(r, J)
    r.data["gait"] = "walk"
    r.data["merge_outline"] = list(MERGE[style])
    r.data["description"] = (f"{style.capitalize()} fluffy yellow baby chick, side view facing right (front view "
                             "too): round body, big head with a crown tuft, small orange beak, stubby wings that "
                             "flap, short orange legs; waddles like a chicken.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "baby_chick"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"baby_chick-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
