#!/usr/bin/env python3
"""The crab in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS (each style's joints) + each style's own
draw_<style>(r, P) + build(style), as items/spider.py. Only the skeleton (part ids, parents, z), joint names
and metadata are shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks
and tapered quads, professional real-ratio contours).

    python scripts/dev/assets/items/crab.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/crab.py --style simple --save  # check, and save when the self-check is clear

Shore crab on the quadruped template (body plan crawling: the middle legs step out of phase; wave = a claw), drawn so the built-in gaits walk it SIDEWAYS: the "side"
view shows the broad shell face-on with the crab travelling right (a crab walks sideways), the leading legs on
the right, the trailing legs on the left. hips = the shell (carapace), chest = the pale underside peeking below
it, head = the two eye stalks (eye_r = both eyes, mouth under them on the shell front), neck / ears / tail_1 =
empty standard joints. The claws are the arm chains (arm_upper / arm_lower / hand = the pincer; _r the leading
claw on the right of the side view, _l the trailing one; front view _r on the viewer's left), raised: reach / give /
wave use them, a walk neither swings nor plants them; the hand has an "open" drawing (state open = pincers apart).
Eight walking legs: on the leading side leg_front_r / leg_mid_r (near, lit) and the far pair in leg_front_l (shade
tone; parts budget); on the trailing side leg_upper / leg_lower / foot with leg_mid2_r (the far extra leg drawn in
leg_upper_l). leg_mid_l / leg_mid2_l: empty pivots.
Front view: the same crab facing the viewer, symmetric, still (near side `_r` chains on the viewer's left).
Colour variants recolour the shell (red = as drawn, brown shore crab, blue crab).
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

META = dict(id="crab", name="crab", emoji="1F980", group="animals_nature", subgroup="animal-marine",
            tags=["crab", "animal", "marine", "sea", "beach", "claws", "pincers", "crustacean", "cancer"],
            kind="creature", template="quadruped", plan="crawling", drawn="side", main="shell", tier=1)

SKELETON = {
    "hips": (None, 0, "hips"), "tail_1": ("hips", -30, "tail_1"), "chest": ("hips", -4, "chest"),
    "neck": ("chest", 1, "neck"), "head": ("neck", 2, "head"), "ear_l": ("head", 1, "ear_l"),
    "ear_r": ("head", 1, "ear_r"), "eye_r": ("head", 4, "eye_r"),
    "arm_upper_r": ("chest", 8, "arm_upper_r"), "arm_lower_r": ("arm_upper_r", 8.2, "arm_lower_r"),
    "hand_r": ("arm_lower_r", 8.4, "hand_r"), "leg_front_r": ("chest", -2, None), "leg_mid_r": ("chest", -3, None),
    "arm_upper_l": ("chest", 7.4, "arm_upper_l"), "arm_lower_l": ("arm_upper_l", 7.6, "arm_lower_l"),
    "hand_l": ("arm_lower_l", 7.8, "hand_l"), "leg_front_l": ("chest", -12, None),
    "leg_upper_r": ("hips", -2, "leg_upper_r"), "leg_lower_r": ("leg_upper_r", -1.8, "leg_lower_r"),
    "foot_r": ("leg_lower_r", -1.6, "foot_r"), "leg_mid2_r": ("hips", -3, None),
    "leg_upper_l": ("hips", -12, "leg_upper_l"), "leg_lower_l": ("leg_upper_l", -11.8, "leg_lower_l"),
    "foot_l": ("leg_lower_l", -11.6, "foot_l"),
}
NONE = {"stroke": "none"}
STD = {"arm": ("arm_upper", "arm_lower", "hand"), "leg": ("leg_upper", "leg_lower", "foot")}
EXTRA = {"arm": "leg_mid", "leg": "leg_mid2"}

PROPS = {
    "rounded": {
        "shell": (0, -58, 48, 30), "under": (0, -34, 32, 12), "stalk": (11, -74, 14, -96, 4.8), "eye": (7.5, 8.4),
        "bulb": 9.5, "mouth": -60, "plate": (0, -64, 24, 12),
        "legs": {1: [(30, -56), (62, -80), (80, -34), (84, 0)], 2: [(34, -50), (76, -70), (100, -28), (106, 0)],
                 3: [(34, -44), (84, -54), (114, -20), (124, 0)], 4: [(30, -38), (84, -38), (118, -12), (130, 0)]},
        "w": (11, 10, 9), "claw": ((24, -64), (50, -88), (44, -118), 17, 18), "spread": (1.05, 0.93),
    },
    "simple": {
        "shell": (0, -56, 48, 28), "under": (0, -32, 32, 11), "stalk": (11, -72, 13, -94, 4.6), "eye": (4.6, 5.6),
        "bulb": 8, "mouth": -58, "plate": (0, -62, 24, 11),
        "legs": {1: [(30, -54), (62, -78), (80, -32), (84, 0)], 2: [(34, -48), (76, -68), (100, -26), (106, 0)],
                 3: [(34, -42), (84, -52), (114, -18), (124, 0)], 4: [(30, -36), (84, -36), (118, -10), (130, 0)]},
        "w": (11, 9, 6), "claw": ((24, -62), (50, -86), (44, -116), 16, 18), "spread": (1.05, 0.93),
    },
    "professional": {
        "shell": (0, -54, 54, 24), "under": (0, -34, 34, 10), "stalk": (9, -70, 11, -84, 3.6), "eye": (3.6, 4.6),
        "bulb": 5.6, "mouth": -60, "plate": (0, -64, 20, 8),
        "legs": {1: [(32, -52), (64, -76), (84, -32), (90, 0)], 2: [(36, -46), (78, -66), (104, -26), (112, 0)],
                 3: [(36, -42), (86, -52), (118, -18), (130, 0)], 4: [(32, -38), (86, -38), (124, -12), (138, 0)]},
        "w": (8, 6.5, 3), "claw": ((26, -58), (50, -78), (48, -100), 20, 16), "spread": (1.04, 0.94),
    },
}


def part(r, pid, joint, z=None):
    parent, z0, std = SKELETON[pid]
    kw = {"std": std} if std else {}
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, z=z0 if z is None else z, **kw)


def scale_x(path, k):
    """A leg path spread (k > 1) or tucked in sideways; the root stays in the shell."""
    return [(path[0][0], path[0][1])] + [(x * k, y) for x, y in path[1:]]


def mirror(pts):
    return [(-x, y) for x, y in pts]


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


def xform(pts, cx, cy, ang, flip=False):
    """Pincer-local points (pointing up, y down) turned ang degrees (clockwise) about the origin and set at cx, cy;
    flip mirrors first (the left claw)."""
    a = math.radians(ang)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for x, y in pts:
        x = -x if flip else x
        out.append([round(cx + x * ca - y * sa, 2), round(cy + x * sa + y * ca, 2)])
    return out


# ── structure shared by every style: leg sets per view, claws, eyes, empty standard joints, views, states ───

def front_paths(P):
    """Front view legs: viewer's left = _r chains (arm: legs 1 + 2 lit, leg: legs 3 + 4 shade), right = mirror."""
    L = P["legs"]
    out = {}
    for s in ("r", "l"):
        mx = mirror if s == "r" else (lambda p: p)
        out[("arm", s, "std")] = (mx(L[1]), False)
        out[("arm", s, "x")] = (mx(L[2]), False)
        out[("leg", s, "std")] = (mx(L[3]), True)
        out[("leg", s, "x")] = (mx(L[4]), True)
    return out


def side_paths(P):
    """Side view (travelling right): arm chains = the leading legs on the right (_r legs 1 + 2 lit, _l legs 3 + 4
    in the shade tone), leg chains = the trailing legs on the left, tucked a little."""
    L = P["legs"]
    lead, trail = P["spread"]
    out = {}
    for chain, k, mx in (("arm", lead, lambda p: p), ("leg", trail, mirror)):
        out[(chain, "r", "std")] = (mx(scale_x(L[1], k)), False)
        out[(chain, "r", "x")] = (mx(scale_x(L[2], k)), False)
        out[(chain, "l", "std")] = (mx(scale_x(L[3], k)), True)
        out[(chain, "l", "x")] = (mx(scale_x(L[4], k)), True)
    return out


def legs(r, P, limb, fill):
    """All eight legs from the style's limb(r, a, b, i, fill) primitive (i = 0 upper, 1 lower, 2 tip, 3 knee to
    tip in one piece): each std chain as three parts; the near extra leg (leg_mid_r / leg_mid2_r) its own part (two pieces)
    pivoting at the chain's root; the far extra leg drawn first in the far chain's upper part (arm_upper_l /
    leg_upper_l: it steps with it; parts budget). Side + front drawings. fill(far) -> fill slot."""
    side, front = side_paths(P), front_paths(P)

    def extra(path, f):
        limb(r, path[0], path[1], 0, f)
        limb(r, path[1], path[3], 3, f)
    for chain in ("arm", "leg"):
        for s in ("l", "r"):
            path, far = side[(chain, s, "std")]
            fpath, ffar = front[(chain, s, "std")]
            xpath, xfar = side[(chain, s, "x")]
            fxpath, fxfar = front[(chain, s, "x")]
            if chain == "arm":
                part(r, f"leg_front_{s}", path[0])
                for p_, f_, xp, xf in ((path, far, xpath, xfar), (fpath, ffar, fxpath, fxfar)):
                    if s == "l":
                        extra(xp, fill(xf))
                    for i in range(3):
                        limb(r, p_[i], p_[i + 1], i, fill(f_))
                    r.draw("front" if p_ is path else None)
            for i, base in enumerate(STD[chain] if chain == "leg" else ()):
                part(r, f"{base}_{s}", path[i])
                if i == 0 and s == "l":
                    extra(xpath, fill(xfar))
                limb(r, path[i], path[i + 1], i, fill(far))
                r.draw("front")
                if i == 0 and s == "l":
                    extra(fxpath, fill(fxfar))
                limb(r, fpath[i], fpath[i + 1], i, fill(ffar))
                r.draw()
            if s == "r":
                part(r, f"{EXTRA[chain]}_{s}", path[0])
                extra(xpath, fill(xfar))
                r.draw("front")
                extra(fxpath, fill(fxfar))
                r.draw()


def claws(r, P, arm, pincer):
    """claw_r (viewer's left) and claw_l (right): arm(r, shoulder, elbow, wrist) + pincer(r, cx, cy, size, ang,
    flip, open_) drawn into the main / "open" drawings, the same in the front view (the claws face the viewer
    either way); the leading claw (claw_l) a little higher in the side view."""
    sh, el, pc, size, ang = P["claw"]
    for s, side_sx, front_sx in (("r", 1, -1), ("l", -1, 1)):
        lift = -4 if s == "r" else 0
        side = [(side_sx * sh[0], sh[1]), (side_sx * el[0], el[1] + lift), (side_sx * pc[0], pc[1] + lift)]
        front = [(front_sx * x, y) for x, y in ((sh[0], sh[1]), (el[0], el[1]), (pc[0], pc[1]))]
        for i, pid in enumerate(("arm_upper", "arm_lower")):
            part(r, f"{pid}_{s}", side[i])
            a, b = side[i], side[i + 1]
            arm(r, a, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), b)
            r.draw("front")
            a, b = front[i], front[i + 1]
            arm(r, a, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), b)
            r.draw()
        part(r, f"hand_{s}", side[2])
        for name, pts, sx, op in (("", side, side_sx, False), ("open", side, side_sx, True),
                                  ("front", front, front_sx, False), ("open@front", front, front_sx, True)):
            r.draw(name or None)
            pincer(r, pts[2][0], pts[2][1], size, ang * sx, sx < 0, op)
        r.draw()


def eyes(r, P, eye, blink):
    """eye_r: both eyes on the stalk tops (open + closed), side and front."""
    bx, by, tx, ty, _w = P["stalk"]
    part(r, "eye_r", (0, ty))
    for name, fn in (("", eye), ("front", eye), ("closed", blink), ("closed@front", blink)):
        r.draw(name or None)
        for x in (-tx, tx):
            fn(r, x, ty)
    r.draw()


def empties(r, P):
    """Standard joints the crab hardly shows: neck (at the head's joint), ears (on the head), tail_1 (under the
    shell's back): empty drawings."""
    bx, by, tx, ty, _w = P["stalk"]
    cx, cy, rx, ry = P["shell"]
    part(r, "neck", (0, by))
    r.draw("front").draw()
    for s in ("l", "r"):
        part(r, f"ear_{s}", (0, ty))
        r.draw("front").draw()
    part(r, "tail_1", (-rx * 0.6, cy + ry * 0.5))
    r.draw("front").draw()


def front_view(r, P):
    """Front: every chain / extra leg pivots where the front drawing puts it (joint_x / joint_y); shade legs
    behind the underside, lit legs over it but under the shell."""
    front = front_paths(P)
    pose = {}
    for chain in ("arm", "leg"):
        for s in ("r", "l"):
            path, far = front[(chain, s, "std")]
            z0 = -12 if far else -2
            if chain == "arm":
                pose[f"leg_front_{s}"] = {"swap": "front", "z": z0, "joint_x": path[0][0], "joint_y": path[0][1]}
            for i, base in enumerate(STD[chain] if chain == "leg" else ()):
                pid = f"{base}_{s}"
                pose[pid] = {"swap": "front", "z": z0 + i * 0.2}
                if i == 0:
                    pose[pid].update(joint_x=path[0][0], joint_y=path[0][1])
            if s == "r":
                pose[f"{EXTRA[chain]}_{s}"] = {"swap": "front", "z": z0 - 1, "joint_x": path[0][0],
                                           "joint_y": path[0][1]}
    sh, el, pc, _size, _ang = P["claw"]
    for s, sx in (("r", -1), ("l", 1)):
        for i, (pid, J) in enumerate(zip(("arm_upper", "arm_lower", "hand"), (sh, el, pc))):
            pose[f"{pid}_{s}"] = {"swap": "front", "z": (8 if s == "r" else 7.4) + i * 0.2,
                                  "joint_x": sx * J[0], "joint_y": J[1]}
    for p in r.data["parts"]:
        if p["id"] not in pose and "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front"}
    return r.view("front", pose)


def states(r):
    """closed = as drawn; open = both pincers apart (the claws' "open" drawings), in both views."""
    r.state("closed", {"hand_r": {"swap": "plain"}, "hand_l": {"swap": "plain"}})
    r.state("open", {"hand_r": {"swap": "open"}, "hand_l": {"swap": "open"}})
    r.state("closed@front", {"hand_r": {"swap": "front"}, "hand_l": {"swap": "front"}})
    r.state("open@front", {"hand_r": {"swap": "open@front"}, "hand_l": {"swap": "open@front"}})
    return r


def head(r, P, plate, stalk, mouth_w, mouth_lw, curve):
    """head = the shell-coloured plate on the shell front (hidden in the shell, carries the face) + both eye
    stalks; the mouth line under them (in the head drawing: the face kit moves it into the mouth part)."""
    bx, by, tx, ty, w = P["stalk"]
    part(r, "head", (0, by))
    for name in ("", "front"):
        r.draw(name or None)
        plate(r)
        for x0, x1 in ((-bx, -tx), (bx, tx)):
            stalk(r, (x0, by + 6), (x1, ty), w)
        m = P["mouth"]
        r.line([[-mouth_w, m - curve], [0, m + curve * 0.6], [mouth_w, m - curve]], "$line", mouth_lw)
    r.draw()


# ── rounded: overlapping blobs and pills (pilot-1 family) ─────────────────

def draw_rounded(r, P):
    import _rounded as RD
    cx, cy, rx, ry = P["shell"]
    part(r, "hips", (0, cy + 8))
    for name in ("", "front"):
        r.draw(name or None).ellipse(cx, cy, rx, ry, "$shell")
    r.draw()
    ux, uy, urx, ury = P["under"]
    part(r, "chest", (0, uy - 4))
    for name in ("", "front"):
        r.draw(name or None).ellipse(ux, uy, urx, ury, "$belly")
    r.draw()
    empties(r, P)
    px, py, prx, pry = P["plate"]
    head(r, P, lambda r_: r_.ellipse(px, py, prx, pry, "$shell"),
         lambda r_, a, b, w: r_.capsule(a, b, w, w, "$shell").circle(b[0], b[1], P["bulb"], "$shell"),
         7.5, 3.6, 3.5)
    ex, ey = P["eye"]
    eyes(r, P, lambda r_, x, y: RD.eye(r_, x, y, ex, ey), lambda r_, x, y: RD.closed_eye(r_, x, y, ex))
    w = P["w"]
    wd = {0: (w[0], w[1]), 1: (w[1], w[2]), 2: (w[2], w[2] * 0.8), 3: (w[1], w[2] * 0.8)}
    legs(r, P, lambda r_, a, b, i, f: r_.capsule(a, b, wd[i][0] / 2, wd[i][1] / 2, f),
         lambda far: "$shell.shade" if far else "$shell")

    def arm(r_, S, E, C):
        r_.capsule(S, E, 6.5, 6.5, "$shell").capsule(E, C, 6.5, 7.5, "$shell")

    def pincer(r_, x, y, size, ang, flip, open_):
        k = size / 16.0
        r_.ellipse(x, y, 17 * k, 16 * k, "$shell", rotate=ang)
        fixed = xform([(-7 * k, -4 * k), (-3 * k, -27 * k)], x, y, ang, flip)
        mv_ang = ang + (36 if not flip else -36) * (1 if open_ else 0)
        hinge = xform([(7 * k, -4 * k)], x, y, ang, flip)[0]
        mv = xform([(0, 0), (-2 * k, -17 * k)], hinge[0], hinge[1], mv_ang, flip)
        r_.capsule(fixed[0], fixed[1], 8.5 * k, 5.2 * k, "$shell")
        r_.capsule(mv[0], mv[1], 7 * k, 4.6 * k, "$shell")

    claws(r, P, arm, pincer)
    front_view(r, P)
    return states(r)


# ── simple: straight-sided faceted blocks, tapered quads, one chord shade ───

def draw_simple(r, P):
    import dog as D
    cx, cy, rx, ry = P["shell"]
    shell = [[cx - rx, cy + 2], [cx - rx * 0.86, cy - ry * 0.62], [cx - rx * 0.5, cy - ry * 0.96],
             [cx, cy - ry], [cx + rx * 0.5, cy - ry * 0.96], [cx + rx * 0.86, cy - ry * 0.62],
             [cx + rx, cy + 2], [cx + rx * 0.84, cy + ry * 0.66], [cx + rx * 0.4, cy + ry * 0.92],
             [cx - rx * 0.4, cy + ry * 0.92], [cx - rx * 0.84, cy + ry * 0.66]]
    part(r, "hips", (0, cy + 8))
    for name in ("", "front"):
        r.draw(name or None).poly(shell, "$shell")
        _, dark = chord_split(shell, (cx - rx * 0.4, cy + ry * 1.2), (cx + rx * 1.2, cy - ry * 0.1), least=5)
        if dark:
            r.poly(dark, "$shell.shade", **NONE)
    r.draw()
    ux, uy, urx, ury = P["under"]
    under = [[ux - urx, uy - ury], [ux + urx, uy - ury], [ux + urx * 0.8, uy + ury * 0.6],
             [ux + urx * 0.4, uy + ury], [ux - urx * 0.4, uy + ury], [ux - urx * 0.8, uy + ury * 0.6]]
    part(r, "chest", (0, uy - 4))
    for name in ("", "front"):
        r.draw(name or None).poly(under, "$belly")
    r.draw()
    empties(r, P)
    px, py, prx, pry = P["plate"]
    head(r, P, lambda r_: r_.poly(facets(px, py, prx, pry, 8, 22.5), "$shell"),
         lambda r_, a, b, w: r_.poly(seg(a, b, w * 2, w * 1.7, ext=0), "$shell").poly(
             facets(b[0], b[1], P["bulb"], P["bulb"], 8, 22.5), "$shell"),
         7.5, 3.6, 3.2)
    eyes(r, P, lambda r_, x, y: r_.ellipse(x, y, P["eye"][0], P["eye"][1], "$eye", **NONE),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, P["eye"][0] * 12))
    w = P["w"]
    wd = {0: (w[0], w[1]), 1: (w[1], w[2]), 2: (w[2], 3.5), 3: (w[1], 3.5)}
    legs(r, P, lambda r_, a, b, i, f: r_.poly(seg(a, b, wd[i][0], wd[i][1], ext=3 if i else 4), f),
         lambda far: "$shell.shade" if far else "$shell")

    def arm(r_, S, E, C):
        r_.poly(seg(S, E, 13, 12, ext=3), "$shell").poly(seg(E, C, 12, 13, ext=4), "$shell")

    def pincer(r_, x, y, size, ang, flip, open_):
        k = size / 16.0
        palm = xform([[-13 * k, -6 * k], [-9 * k, 12 * k], [0, 17 * k], [9 * k, 12 * k], [13 * k, -6 * k],
                      [8 * k, -12 * k], [-8 * k, -12 * k]], x, y, ang, flip)
        r_.poly(palm, "$shell")
        _, dark = chord_split(palm, xform([(-14 * k, 14 * k)], x, y, ang, flip)[0],
                              xform([(14 * k, -2 * k)], x, y, ang, flip)[0], least=4)
        if dark:
            r_.poly(dark, "$shell.shade", **NONE)
        fixed = xform([[-13 * k, -6 * k], [-11 * k, -18 * k], [-4 * k, -29 * k], [1 * k, -10 * k]], x, y, ang,
                      flip)
        hinge = xform([(8 * k, -10 * k)], x, y, ang, flip)[0]
        mv_ang = ang + (36 if not flip else -36) * (1 if open_ else 0)
        mv = xform([[-4 * k, 0], [-4 * k, -15 * k], [5 * k, 2 * k]], hinge[0], hinge[1], mv_ang, flip)
        r_.poly(fixed, "$shell").poly(mv, "$shell")

    claws(r, P, arm, pincer)
    front_view(r, P)
    return states(r)


# ── professional: real crab contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r, P):
    import dog as D
    cx, cy, rx, ry = P["shell"]
    half = [(0, cy - ry), (rx * 0.42, cy - ry * 0.95), (rx * 0.7, cy - ry * 0.72), (rx * 0.78, cy - ry * 0.58),
            (rx * 0.86, cy - ry * 0.5), (rx * 0.9, cy - ry * 0.3), (rx * 0.97, cy - ry * 0.22), (rx, cy),
            (rx * 0.86, cy + ry * 0.45), (rx * 0.56, cy + ry * 0.86), (0, cy + ry)]
    shell = [list(p) for p in half] + [[-x, y] for x, y in reversed(half[1:-1])]
    part(r, "hips", (0, cy + 8))
    for name in ("", "front"):
        r.draw(name or None).poly(shell, "$shell", smooth=True)
        r.poly([[-rx * 0.88, cy + ry * 0.2], [-rx * 0.5, cy + ry * 0.58], [0, cy + ry * 0.68],
                [rx * 0.5, cy + ry * 0.58], [rx * 0.88, cy + ry * 0.2], [rx * 0.6, cy + ry * 0.86],
                [0, cy + ry * 0.98], [-rx * 0.6, cy + ry * 0.86]], "$shell.shade", smooth=True, **NONE)
        r.ellipse(cx - rx * 0.42, cy - ry * 0.58, rx * 0.2, ry * 0.14, "$shell.light", rotate=-10, **NONE)
    r.draw()
    ux, uy, urx, ury = P["under"]
    part(r, "chest", (0, uy - 4))
    for name in ("", "front"):
        r.draw(name or None).ellipse(ux, uy, urx, ury, "$belly")
    r.draw()
    empties(r, P)
    px, py, prx, pry = P["plate"]
    head(r, P, lambda r_: r_.ellipse(px, py, prx, pry, "$shell"),
         lambda r_, a, b, w: r_.poly(seg(a, b, w * 2, w * 1.6, ext=0), "$shell", smooth=True).circle(
             b[0], b[1], P["bulb"], "$shell"),
         6, 1.6, 2.4)
    eyes(r, P, lambda r_, x, y: D._eye_oval(r_, x, y, P["eye"][1] / 0.09),
         lambda r_, x, y: D._blink(1.8)(r_, x, y, P["eye"][1] / 0.09))
    w = P["w"]
    wd = {0: (w[0], w[1]), 1: (w[1], w[2]), 2: (w[2], 1.2), 3: (w[1], 1.2)}
    legs(r, P, lambda r_, a, b, i, f: r_.poly(seg(a, b, wd[i][0], wd[i][1], ext=3 if i else 4), f,
                                              smooth=i in (0, 1)),
         lambda far: "$shell.shade" if far else "$shell")

    def arm(r_, S, E, C):
        r_.poly(seg(S, E, 10, 9, ext=3), "$shell", smooth=True).poly(seg(E, C, 9, 12, ext=4), "$shell", smooth=True)

    def pincer(r_, x, y, size, ang, flip, open_):
        k = size / 16.0
        palm = xform([[-11 * k, -8 * k], [-13 * k, 4 * k], [-6 * k, 15 * k], [4 * k, 16 * k], [11 * k, 8 * k],
                      [12 * k, -4 * k], [8 * k, -12 * k], [-4 * k, -14 * k]], x, y, ang, flip)
        r_.poly(palm, "$shell", smooth=True)
        r_.poly(xform([[-12 * k, 2 * k], [-6 * k, 12 * k], [4 * k, 14 * k], [10 * k, 8 * k], [2 * k, 9 * k],
                       [-6 * k, 6 * k]], x, y, ang, flip), "$shell.shade", smooth=True, **NONE)
        r_.ellipse(*xform([(-5 * k, -6 * k)], x, y, ang, flip)[0], 4.5 * k, 1.8 * k, "$shell.light",
                   rotate=ang + (60 if not flip else -60), **NONE)
        fixed = xform([[-11 * k, -8 * k], [-12 * k, -18 * k], [-6 * k, -29 * k], [-3 * k, -20 * k],
                       [-1 * k, -12 * k]], x, y, ang, flip)
        hinge = xform([(7 * k, -11 * k)], x, y, ang, flip)[0]
        mv_ang = ang + (32 if not flip else -32) * (1 if open_ else 0)
        mv = xform([[-3 * k, -1 * k], [-6 * k, -9 * k], [-5 * k, -17 * k], [0, -9 * k], [5 * k, 2 * k]],
                   hinge[0], hinge[1], mv_ang, flip)
        r_.poly(fixed, "$shell", smooth=True).poly(mv, "$shell", smooth=True)
        r_.poly(xform([[-11 * k, -20 * k], [-6 * k, -29 * k], [-3.4 * k, -21 * k]], x, y, ang, flip), "$tip",
                smooth=True, **NONE)
        r_.poly(xform([[-6.6 * k, -11 * k], [-5 * k, -17 * k], [-1 * k, -10 * k]], hinge[0], hinge[1], mv_ang,
                      flip), "$tip", smooth=True, **NONE)

    claws(r, P, arm, pincer)
    front_view(r, P)
    return states(r)


COLOURS = {
    "rounded": {"shell": "#f0553a", "belly": "#fff3dc", "tip": "#6a2014", "eye": "#2b2118", "line": "#5c1a0e"},
    "simple": {"shell": "#e8503a", "belly": "#fff3dc", "tip": "#7a2418", "eye": "#2b2118", "line": "#8c2a1c"},
    "professional": {"shell": "#c9503a", "belly": "#f4dcbc", "tip": "#3e2620", "eye": "#262b33",
                     "line": "#52201a"},
}
VARIANTS = {
    "rounded": {"brown": {"shell": "#b0703c", "line": "#3e2410", "tip": "#4a2c18"},
                "blue": {"shell": "#3d8bff", "line": "#143468", "tip": "#e8443a"}},
    "simple": {"brown": {"shell": "#b0743e", "line": "#6a4420", "tip": "#5a3418"},
               "blue": {"shell": "#3d8bff", "line": "#1f5299", "tip": "#e8443a"}},
    "professional": {"brown": {"shell": "#8a5a36", "line": "#3a2616", "tip": "#2e2018"},
                     "blue": {"shell": "#3a7cc4", "line": "#17324f", "tip": "#c94a3f"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 8, "w": 13, "d": 13}, "simple": {"h": 8, "w": 13.5, "d": 13.5},
        "professional": {"h": 7.5, "w": 14, "d": 14}}


def _build_body(style: str) -> Rig:
    r = Rig("Crab", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r, PROPS[style])
    by = {p["id"]: p for p in r.data["parts"]}
    for pid, chain, parent in (("leg_mid_l", "leg_front_l", "chest"), ("leg_mid2_l", "leg_upper_l", "hips")):
        if pid not in by:
            r.data["parts"].append({"id": pid, "parent": parent, "joint": list(by[chain]["joint"]),
                                    "z": by[chain].get("z", -12) - 1, "shapes": [], "swaps": {}})
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} red shore crab with two big pincer claws, eyes on stalks and "
                             "eight walking legs, broad shell face-on, walking sideways (side view travels right); "
                             "front view; pincers open / closed; blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "crab"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"crab-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
