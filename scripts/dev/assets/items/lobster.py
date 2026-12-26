#!/usr/bin/env python3
"""The lobster in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS (each style's joints) + each style's own
draw_<style>(r, P) + build(style), as items/crab.py / items/ant.py. Only the skeleton (part ids, parents,
z), joint names and metadata are shared; every style builds its own bodies (rounded blobs and pills, simple
faceted blocks and tapered quads, professional real-ratio contours).

    python scripts/dev/assets/items/lobster.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/lobster.py --style simple --save  # check, and save when the self-check is clear

Lobster on the quadruped template, body plan crawling (the middle leg pairs step out of phase; wave = a claw),
side view facing right, the two big claws raised in front. hips = the back of the carapace (root), chest = its
front, head = the rostrum with the eye stalk (eye_r) and the mouth, neck = empty, ear_r = both long antennae
sweeping up and back (ear_r near, ear_l far in the shade tone), tail_1 /
tail_2 = the abdomen segments and the tail fan (tail clips flick it). The claws are the arm chains (arm_upper /
arm_lower / hand = the pincer; _r near, _l far in the shade tone), raised: reach / give / wave use them, a walk
neither swings nor plants them; the hand has "open" / "closed" drawings (states). Eight walking legs: leg_front_r
(first pair, chest), leg_mid_r (second pair, chest), leg_mid2_r (third pair, hips), leg_upper / leg_lower / foot
(hind pair, hips); the far first / second legs are drawn in leg_front_l, the far third in leg_upper_l (leg_mid_l /
leg_mid2_l empty pivots). Front view: the lobster facing the viewer, claws up and
out to both sides (near side `_r` on the viewer's left), antennae in a V, legs splayed, the tail hidden behind.
Colour variants recolour the shell (red = as drawn, brown = a live lobster, blue).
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

from outis_anim import Rig, chord_split, crescent, even, ribbon, spline, thick  # noqa: E402

META = dict(id="lobster", name="lobster", emoji="1F99E", group="animals_nature", subgroup="animal-marine",
            tags=["lobster", "animal", "marine", "sea", "seafood", "claws", "pincers", "crustacean"],
            kind="creature", template="quadruped", plan="crawling", drawn="side", main="shell", tier=2)

SKELETON = {
    "hips": (None, 0, "hips"), "chest": ("hips", 1, "chest"), "neck": ("chest", 2, "neck"),
    "head": ("neck", 3, "head"), "eye_r": ("head", 5, "eye_r"), "ear_r": ("head", -1, "ear_r"),
    "ear_l": ("head", -2, "ear_l"),
    "tail_1": ("hips", -1, "tail_1"), "tail_2": ("tail_1", -1.5, "tail_2"),
    "arm_upper_r": ("chest", 2.2, "arm_upper_r"), "arm_lower_r": ("arm_upper_r", 2.4, "arm_lower_r"),
    "hand_r": ("arm_lower_r", 2.6, "hand_r"), "leg_front_r": ("chest", -3, None), "leg_mid_r": ("chest", -3.5, None),
    "leg_mid2_r": ("hips", -3.5, None),
    "leg_upper_r": ("hips", -3, "leg_upper_r"), "leg_lower_r": ("leg_upper_r", -2.8, "leg_lower_r"),
    "foot_r": ("leg_lower_r", -2.6, "foot_r"),
    "arm_upper_l": ("chest", -14, "arm_upper_l"), "arm_lower_l": ("arm_upper_l", -13.8, "arm_lower_l"),
    "hand_l": ("arm_lower_l", -13.6, "hand_l"), "leg_front_l": ("chest", -12, None),
    "leg_upper_l": ("hips", -12, "leg_upper_l"), "leg_lower_l": ("leg_upper_l", -11.8, "leg_lower_l"),
    "foot_l": ("leg_lower_l", -11.6, "foot_l"),
}
NONE = {"stroke": "none"}
STD = {"arm": ("arm_upper", "arm_lower", "hand"), "leg": ("leg_upper", "leg_lower", "foot")}
EXTRA = {"arm": "leg_mid", "leg": "leg_mid2"}
MERGE = ["leg_front_r", "leg_front_l", "leg_upper_r", "leg_upper_l", "leg_mid_r", "leg_mid2_r"]

_LEGS = {1: [(24, -50), (50, -38), (60, -18), (64, 0)], 2: [(10, -48), (28, -36), (32, -18), (32, 0)],
         3: [(-6, -48), (-4, -36), (-2, -18), (0, 0)], 4: [(-20, -50), (-40, -38), (-44, -18), (-44, 0)]}
_ANT = [(54, -80), (68, -104), (48, -126), (8, -132), (-40, -124), (-70, -108)]
PROPS = {
    "rounded": {
        "hips": (-20, -62, 24, 19), "chest": (10, -64, 27, 21), "head": (40, -68, 19), "eye": (50, -92, 7, 8),
        "stalk": (44, -80), "mouth": [[59, -60], [53, -57.5], [47, -58.5]], "mouth_w": 3.6,
        "ant": _ANT, "ant_w": (7.6, 6.6), "ant_far": (-10, 7),
        "tail": [(-52, -60, 18, 15), (-76, -56, 15, 12.5)], "fan": ((-88, -54), 26, 24),
        "legs": _LEGS, "w": (9, 8, 7.4), "far": -5,
        "claw": ((34, -52), (62, -42), (86, -56), 27, 17, 52), "far_claw": (-8, -16), "claw_front": (22, 14),
    },
    "simple": {
        "hips": (-20, -62, 24, 18), "chest": (10, -64, 27, 20), "head": (40, -68, 17), "eye": (50, -90, 4.6, 5.6),
        "stalk": (44, -79), "mouth": [[59, -60], [53, -57.6], [47, -58.4]], "mouth_w": 3.4,
        "ant": _ANT, "ant_w": (7.4, 6.4), "ant_far": (-10, 7),
        "tail": [(-52, -60, 18, 14.5), (-76, -56, 15, 12)], "fan": ((-88, -54), 26, 24),
        "legs": _LEGS, "w": (8.6, 7.6, 7), "far": -5,
        "claw": ((34, -50), (62, -42), (86, -56), 27, 16, 52), "far_claw": (-8, -16), "claw_front": (22, 13),
    },
    "professional": {
        "hips": (-20, -60, 25, 15), "chest": (12, -62, 30, 17), "head": (44, -66, 13), "eye": (50, -84, 3.4, 4.4),
        "stalk": (46, -76), "mouth": [[57, -58.5], [52, -57.4], [47, -58]], "mouth_w": 1.8,
        "ant": [(54, -74), (70, -98), (52, -122), (10, -130), (-40, -122), (-72, -106)], "ant_w": (3.6, 3.2), "ant_far": (-9, 6),
        "tail": [(-54, -58, 18, 12.5), (-78, -54, 14, 10.5)], "fan": ((-88, -52), 26, 22),
        "legs": _LEGS, "w": (5, 4.4, 3.6), "far": -5,
        "claw": ((36, -52), (62, -44), (86, -58), 30, 14, 54), "far_claw": (-8, -16), "claw_front": (26, 11),
    },
}


def part(r, pid, joint, z=None):
    parent, z0, std = SKELETON[pid]
    kw = {"std": std} if std else {}
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, z=z0 if z is None else z, **kw)


def mirror(pts):
    return [(-x, y) for x, y in pts]


def shift(pts, dx, dy=0.0):
    return [(x + dx, y + dy) for x, y in pts]


def seg(a, b, w0, w1, ext=2.0):
    """A tapered quad from a to b, reaching ext past a."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    a2 = (a[0] - ux * ext, a[1] - uy * ext)
    b2 = (b[0] + ux * ext * 0.3, b[1] + uy * ext * 0.3)
    return [[round(a2[0] + nx * w0 / 2, 2), round(a2[1] + ny * w0 / 2, 2)],
            [round(b2[0] + nx * w1 / 2, 2), round(b2[1] + ny * w1 / 2, 2)],
            [round(b2[0] - nx * w1 / 2, 2), round(b2[1] - ny * w1 / 2, 2)],
            [round(a2[0] - nx * w0 / 2, 2), round(a2[1] - ny * w0 / 2, 2)]]


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    return [[round(cx + rx * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360 * i / n)), 2)] for i in range(n)]


def xform(pts, cx, cy, ang, flip=False):
    """Claw-local points (pointing up, y down) turned ang degrees clockwise about the origin and set at cx, cy;
    flip mirrors first (the claw on the viewer's left in the front view)."""
    a = math.radians(ang)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for x, y in pts:
        x = -x if flip else x
        out.append([round(cx + x * ca - y * sa, 2), round(cy + x * sa + y * ca, 2)])
    return out


# ── structure shared by every style: leg sets per view, claws, antennae, eyes, empties, views, states ───

def side_paths(P):
    """Side view: arm = leg 1 (+ leg 2 as the extra), leg = leg 4 (+ leg 3); far side shifted back."""
    L, f = P["legs"], P["far"]
    out = {}
    for s, dx, far in (("r", 0, False), ("l", f, True)):
        out[("arm", s, "std")] = (shift(L[1], dx), far)
        out[("arm", s, "x")] = (shift(L[2], dx), far)
        out[("leg", s, "std")] = (shift(L[4], dx), far)
        out[("leg", s, "x")] = (shift(L[3], dx), far)
    return out


_FRONT = {1: [(-14, -50), (-34, -40), (-42, -18), (-44, 0)], 2: [(-14, -46), (-50, -34), (-62, -16), (-66, 0)],
          3: [(-12, -48), (-30, -40), (-34, -18), (-34, 0)], 4: [(-12, -46), (-44, -36), (-54, -18), (-56, 0)]}


def front_paths(P):
    out = {}
    for s in ("r", "l"):
        mx = (lambda p: p) if s == "r" else mirror
        out[("arm", s, "std")] = (mx(_FRONT[1]), False)
        out[("arm", s, "x")] = (mx(_FRONT[2]), False)
        out[("leg", s, "std")] = (mx(_FRONT[3]), True)
        out[("leg", s, "x")] = (mx(_FRONT[4]), True)
    return out


def legs(r, P, limb, fill, one=None):
    """All eight legs from the style's limb(r, a, b, i, fill) primitive (i = 0 upper, 1 lower, 2 tip, 3 knee to
    tip in one piece): each std chain as three parts; the near extra leg its own part (two pieces) pivoting at its
    root; the far extra leg drawn first in the far chain's upper part. Side + front drawings."""
    side, front = side_paths(P), front_paths(P)

    def extra(path, f):
        if one:
            one(r, path, f)
            return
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
                part(r, f"{EXTRA[chain]}_{s}", xpath[0])
                extra(xpath, fill(xfar))
                r.draw("front")
                extra(fxpath, fill(fxfar))
                r.draw()


def claw_geom(P, front_side=None):
    """Shoulder, elbow, wrist, angle, flip for the near claw (side), the far claw (side, offset back and up), or a
    front claw (front_side "r" = viewer's left, "l" = right)."""
    sh, el, wr, ln, wd, ang = P["claw"]
    if front_side is None:
        return sh, el, wr, ang, False
    sx = -1 if front_side == "r" else 1
    S, E, W = (sx * 16, -52), (sx * 44, -50), (sx * 59, -72)
    return S, E, W, sx * 14, front_side == "r"


def mid(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def claws(r, P, arm, pincer):
    """claw_r (near / viewer's left) and claw_l (far, shade / right): arm(r, S, E, W, fill) + pincer(r, W, length,
    width, ang, flip, open_, fill) (open_ = how far the movable finger turns: 0 shut, 0.5 ajar = rest, 1.3 wide)
    into the main / "open" / "closed" drawings and their front forms."""
    _sh, _el, _wr, ln, wd, _ang = P["claw"]
    fdx, fdy = P["far_claw"]
    for s in ("l", "r"):
        far = s == "l"
        fill = "$shell.shade" if far else "$shell"
        S, E, W, ang, flip = claw_geom(P)
        if far:
            S, E, W = (S[0] + fdx * 0.3, S[1]), (E[0] + fdx, E[1] + fdy), (W[0] + fdx, W[1] + fdy)
        FS, FE, FW, fang, fflip = claw_geom(P, s)
        for pid, a, b, fa, fb in ((f"arm_upper_{s}", S, E, FS, FE), (f"arm_lower_{s}", E, W, FE, FW)):
            part(r, pid, a)
            arm(r, a, mid(a, b), b, fill)
            r.draw("front")
            arm(r, fa, mid(fa, fb), fb, "$shell")
            r.draw()
        part(r, f"hand_{s}", W)
        for name, op in (("", 0.5), ("open", 1.3), ("closed", 0.0)):
            r.draw(name or None)
            pincer(r, W, ln, wd, ang, flip, op, fill)
        for name, op in (("front", 0.5), ("open@front", 1.3), ("closed@front", 0.0)):
            r.draw(name)
            pincer(r, FW, P["claw_front"][0] * 0.9, P["claw_front"][1], fang, fflip, op, "$shell")
        r.draw()


def antennae(r, P, whip):
    """ear_r: the near antenna, ear_l: the far one (shade tone, behind the head, set back and lower), sweeping up
    and back over the body; front: a V. whip(r, centre_line, fill)."""
    pts = P["ant"]
    fx, fy = P["ant_far"]
    n = len(pts) - 1
    far = [(x + fx * i / n, y + fy * i / n) for i, (x, y) in enumerate(pts)]
    hx, hy, hr = P["head"]
    fr = [(6, hy - hr * 0.7), (16, -100), (30, -120), (52, -128), (70, -124)]
    part(r, "ear_l", far[0])
    whip(r, far, "$shell.shade")
    r.draw("front")
    whip(r, mirror(fr), "$shell")
    r.draw()
    part(r, "ear_r", pts[0])
    whip(r, pts, "$shell")
    r.draw("front")
    whip(r, fr, "$shell")
    r.draw()


def empties(r, P):
    """neck at the head's joint, the far extra legs' pivots (drawn in the far chains)."""
    hx, hy, hr = P["head"]
    part(r, "neck", (hx - hr * 0.6, hy + 4))
    r.draw("front").draw()


def eyes(r, P, eye, blink):
    """eye_r: the near eye on its stalk (side), both eyes (front), open + closed."""
    ex, ey, _rx, _ry = P["eye"]
    part(r, "eye_r", (ex, ey))
    fe = (11, ey + 4)
    for name, fn in (("", eye), ("closed", blink)):
        r.draw(name or None)
        fn(r, ex, ey)
        r.draw("front" if not name else "closed@front")
        fn(r, -fe[0], fe[1])
        fn(r, fe[0], fe[1])
    r.draw()


def front_view(r, P):
    front = front_paths(P)
    pose = {}
    for chain in ("arm", "leg"):
        for s in ("r", "l"):
            path, far = front[(chain, s, "std")]
            z0 = -12 if far else -3
            if chain == "arm":
                pose[f"leg_front_{s}"] = {"swap": "front", "z": z0, "joint_x": path[0][0], "joint_y": path[0][1]}
            for i, base in enumerate(STD[chain] if chain == "leg" else ()):
                pid = f"{base}_{s}"
                pose[pid] = {"swap": "front", "z": z0 + i * 0.2}
                if i == 0:
                    pose[pid].update(joint_x=path[0][0], joint_y=path[0][1])
            if s == "r":
                xp = front[(chain, s, "x")][0]
                pose[f"{EXTRA[chain]}_{s}"] = {"swap": "front", "z": z0 - 0.5, "joint_x": xp[0][0],
                                               "joint_y": xp[0][1]}
    for s in ("r", "l"):
        for i, (pid, J) in enumerate(zip(("arm_upper", "arm_lower", "hand"), claw_geom(P, s)[:3])):
            pose[f"{pid}_{s}"] = {"swap": "front", "z": 8 + i * 0.2, "joint_x": J[0], "joint_y": J[1]}
    pose["tail_1"] = {"swap": "front", "z": -20}
    pose["tail_2"] = {"swap": "front", "z": -21}
    pose["ear_r"] = {"swap": "front", "z": -1}
    pose["ear_l"] = {"swap": "front", "z": -1}
    for p in r.data["parts"]:
        if p["id"] not in pose and "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front"}
    return r.view("front", pose)


def states(r):
    """Rest = the pincers ajar (as drawn); closed = shut, open = wide apart (the claws' drawings), both views."""
    r.state("closed", {"hand_r": {"swap": "closed"}, "hand_l": {"swap": "closed"}})
    r.state("open", {"hand_r": {"swap": "open"}, "hand_l": {"swap": "open"}})
    r.state("closed@front", {"hand_r": {"swap": "closed@front"}, "hand_l": {"swap": "closed@front"}})
    r.state("open@front", {"hand_r": {"swap": "open@front"}, "hand_l": {"swap": "open@front"}})
    return r


def tail_parts(r, P, segment, fan, front_peek):
    """tail_1: the abdomen segments (segment(r, cx, cy, rx, ry, i); the back one first, tucked under the front
    one); tail_2: the fan (fan(r, joint, length, spread)); front drawings: front_peek(r, i) (hidden behind: empty).
    Two tail parts (parts budget: the walking legs keep their tips, which the engine reads as standing ends)."""
    (c1, c2), (fj, fl, fs) = P["tail"], P["fan"]
    part(r, "tail_1", (c1[0] + c1[2] * 0.75, c1[1]))
    segment(r, *c2, 1)
    segment(r, *c1, 0)
    r.draw("front")
    front_peek(r, 0)
    r.draw()
    part(r, "tail_2", fj)
    fan(r, fj, fl, fs)
    r.draw("front")
    front_peek(r, 1)
    r.draw()


def mouth_line(r, P, front=False):
    pts = P["mouth"]
    if front:
        hx, hy, hr = P["head"]
        y = hy + hr * 0.45
        w = hr * 0.38
        pts = [[-w, y - 1.5], [0, y + 1.2], [w, y - 1.5]]
    r.line(pts, "$line", P["mouth_w"])


# ── rounded: overlapping blobs and pills (pilot-1 family) ─────────────────

def draw_rounded(r, P):
    import _rounded as RD
    hx_, hy_, hrx, hry = P["hips"]
    cx_, cy_, crx, cry = P["chest"]
    hdx, hdy, hdr = P["head"]
    part(r, "hips", (hx_ + 2, hy_ + 4)).ellipse(hx_, hy_, hrx, hry, "$shell")
    r.draw("front").draw()
    part(r, "chest", (cx_ - 14, cy_ + 4)).ellipse(cx_, cy_, crx, cry, "$shell", rotate=-6)
    r.draw("front").ellipse(0, -66, 30, 20, "$shell").draw()
    empties(r, P)
    sx, sy = P["stalk"]
    ex, ey, erx, ery = P["eye"]

    def head_side(r_):
        r_.circle(hdx, hdy, hdr, "$shell")
        r_.capsule((hdx + hdr * 0.5, hdy - 2), (hdx + hdr + 6, hdy - 6), 7, 4.5, "$shell")
        r_.capsule((sx, sy), (ex, ey + 2), 5.5, 6.5, "$shell")

    def head_front(r_):
        r_.circle(0, hdy + 2, hdr, "$shell")
        for x in (-11, 11):
            r_.capsule((x * 0.5, hdy - hdr * 0.6), (x, ey + 6), 5.5, 6.5, "$shell")
    part(r, "head", (hdx - hdr * 0.6, hdy + 4))
    head_side(r)
    mouth_line(r, P)
    r.draw("front")
    head_front(r)
    mouth_line(r, P, True)
    r.draw()
    eyes(r, P, lambda r_, x, y: RD.eye(r_, x, y, erx, ery), lambda r_, x, y: RD.closed_eye(r_, x, y, erx))
    aw0, aw1 = P["ant_w"]
    antennae(r, P, lambda r_, c, f: r_.poly(even(ribbon(spline(c, 5, closed=False), aw0, aw1, tip=0), 3), f,
                                            smooth=True))

    def segment(r_, cx, cy, rx, ry, i):
        r_.ellipse(cx, cy, rx, ry, "$shell")

    def fan(r_, j, ln, sp):
        x, y = j
        c = spline([(x + 6, y - 1), (x - ln * 0.45, y + 2), (x - ln * 0.95, y + sp * 0.5)], 5, closed=False)
        r_.poly(even(ribbon(c, sp * 0.7, sp * 0.45, tip=sp * 0.2), 3), "$shell", smooth=True)
    tail_parts(r, P, segment, fan, lambda r_, i: None)
    w = P["w"]
    wd = {0: (w[0], w[1]), 1: (w[1], w[2]), 2: (w[2], w[2] * 0.9), 3: (w[1], w[2] * 0.9)}
    legs(r, P, lambda r_, a, b, i, f: r_.capsule(a, b, wd[i][0] / 2, wd[i][1] / 2, f),
         lambda far: "$shell.shade" if far else "$shell")

    def arm(r_, S, E, W, f):
        r_.capsule(S, E, 6.5, 6, f).capsule(E, W, 6, 7.5, f)

    def pincer(r_, W, ln, wd_, ang, flip, open_, f):
        palm_c = xform([(0, -ln * 0.5)], W[0], W[1], ang, flip)[0]
        r_.ellipse(palm_c[0], palm_c[1], wd_, ln * 0.62, f, rotate=ang if not flip else ang)
        fx0, fx1 = xform([(-wd_ * 0.45, -ln * 0.95), (-wd_ * 0.2, -ln * 1.75)], W[0], W[1], ang, flip)
        hinge = xform([(wd_ * 0.45, -ln * 0.95)], W[0], W[1], ang, flip)[0]
        mv_ang = ang + (34 if not flip else -34) * open_
        mv = xform([(0, 0), (-wd_ * 0.2, -ln * 0.68)], hinge[0], hinge[1], mv_ang, flip)
        r_.capsule(fx0, fx1, wd_ * 0.55, wd_ * 0.34, f)
        r_.capsule(mv[0], mv[1], wd_ * 0.48, wd_ * 0.3, f)

    claws(r, P, arm, pincer)
    r.data["merge_outline"] = list(MERGE)
    front_view(r, P)
    return states(r)


# ── simple: straight-sided faceted blocks, tapered quads, one chord shade ───

def draw_simple(r, P):
    import dog as D

    def shaded(pts, a, b, fill="$shell"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=5)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)

    hx_, hy_, hrx, hry = P["hips"]
    cx_, cy_, crx, cry = P["chest"]
    hdx, hdy, hdr = P["head"]
    hips = [[hx_ - hrx, hy_ + 2], [hx_ - hrx * 0.8, hy_ - hry * 0.75], [hx_ - hrx * 0.2, hy_ - hry],
            [hx_ + hrx, hy_ - hry * 0.95], [hx_ + hrx, hy_ + hry * 0.8], [hx_ - hrx * 0.3, hy_ + hry],
            [hx_ - hrx * 0.85, hy_ + hry * 0.65]]
    chest = [[cx_ - crx, cy_ - cry * 0.9], [cx_ - crx * 0.2, cy_ - cry], [cx_ + crx * 0.55, cy_ - cry * 0.92],
             [cx_ + crx, cy_ - cry * 0.45], [cx_ + crx, cy_ + cry * 0.45], [cx_ + crx * 0.55, cy_ + cry * 0.9],
             [cx_ - crx * 0.2, cy_ + cry], [cx_ - crx, cy_ + cry * 0.9]]
    part(r, "hips", (hx_ + 2, hy_ + 4))
    shaded(hips, (hx_ - hrx * 1.2, hy_ + hry * 0.4), (hx_ + hrx * 1.2, hy_ + hry * 0.2))
    r.draw("front").draw()
    part(r, "chest", (cx_ - 14, cy_ + 4))
    shaded(chest, (cx_ - crx * 1.2, cy_ + cry * 0.5), (cx_ + crx * 1.2, cy_ + cry * 0.1))
    r.draw("front")
    shaded(facets(0, -66, 30, 20, 10, 18), (-34, -54), (34, -60))
    r.draw()
    empties(r, P)
    sx, sy = P["stalk"]
    ex, ey, erx, ery = P["eye"]
    hd = facets(hdx, hdy, hdr, hdr, 9, 10)

    def head_side(r_):
        shaded(hd, (hdx - hdr, hdy + hdr * 0.5), (hdx + hdr * 1.2, hdy + hdr * 0.1))
        r_.poly([[hdx + hdr * 0.6, hdy - 8], [hdx + hdr + 8, hdy - 8], [hdx + hdr * 0.8, hdy + 1]], "$shell")
        r_.poly(seg((sx, sy), (ex, ey + 2), 9, 8, ext=2), "$shell")

    def head_front(r_):
        shaded(facets(0, hdy + 2, hdr, hdr, 9, -90), (-hdr, hdy + hdr * 0.6), (hdr * 1.2, hdy))
        for x in (-11, 11):
            r_.poly(seg((x * 0.5, hdy - hdr * 0.6), (x, ey + 6), 9, 8, ext=2), "$shell")
    part(r, "head", (hdx - hdr * 0.6, hdy + 4))
    head_side(r)
    mouth_line(r, P)
    r.draw("front")
    head_front(r)
    mouth_line(r, P, True)
    r.draw()
    eyes(r, P, lambda r_, x, y: D._eye_plain(r_, x, y, erx / 0.085),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, erx / 0.085))
    aw0, aw1 = P["ant_w"]

    def whip(r_, c, f):
        r_.poly(thick(c, (aw0 + aw1) / 2, join="mitre", cap="butt"), f)
    antennae(r, P, whip)

    def segment(r_, cx, cy, rx, ry, i):
        pts = [[cx - rx, cy - ry * 0.85], [cx + rx * 0.4, cy - ry], [cx + rx, cy - ry * 0.7],
               [cx + rx, cy + ry * 0.7], [cx + rx * 0.4, cy + ry], [cx - rx, cy + ry * 0.75]]
        shaded(pts, (cx - rx * 1.2, cy + ry * 0.3), (cx + rx * 1.2, cy + ry * 0.4))

    def fan(r_, j, ln, sp):
        x, y = j
        pts = [[x + 5, y - sp * 0.36], [x - ln * 0.6, y - sp * 0.1], [x - ln * 1.02, y + sp * 0.3],
               [x - ln * 0.88, y + sp * 0.45], [x - ln * 0.98, y + sp * 0.7], [x - ln * 0.5, y + sp * 0.55],
               [x + 5, y + sp * 0.36]]
        shaded(pts, (x - ln * 1.1, y + sp * 0.2), (x + 6, y + sp * 0.3))
    tail_parts(r, P, segment, fan, lambda r_, i: None)
    w = P["w"]
    wd = {0: (w[0], w[1]), 1: (w[1], w[2]), 2: (w[2], w[2] * 0.75), 3: (w[1], w[2] * 0.75)}
    legs(r, P, lambda r_, a, b, i, f: r_.poly(seg(a, b, wd[i][0], wd[i][1], ext=3 if i else 4), f),
         lambda far: "$shell.shade" if far else "$shell",
         one=lambda r_, path, f: r_.poly(thick([path[0], path[1], path[3]], w[1], join="mitre", cap="butt"), f),
         )

    def arm(r_, S, E, W, f):
        r_.poly(thick([S, E, W], 12, join="mitre", cap="butt"), f)

    def pincer(r_, W, ln, wd_, ang, flip, open_, f):
        palm = xform([[-wd_ * 0.8, 2], [-wd_, -ln * 0.5], [-wd_ * 0.7, -ln * 1.05], [wd_ * 0.7, -ln * 1.05],
                      [wd_, -ln * 0.5], [wd_ * 0.8, 2]], W[0], W[1], ang, flip)
        r_.poly(palm, f)
        if f == "$shell":
            _, dark = chord_split(palm, xform([(-wd_ * 1.4, -ln * 0.05)], W[0], W[1], ang, flip)[0],
                                  xform([(wd_ * 1.4, -ln * 0.7)], W[0], W[1], ang, flip)[0], least=4)
            if dark:
                r_.poly(dark, "$shell.shade", **NONE)
        fixed = xform([[-wd_ * 0.7, -ln * 0.95], [-wd_ * 0.55, -ln * 1.6], [-wd_ * 0.15, -ln * 1.85],
                       [-wd_ * 0.05, -ln * 1.0]], W[0], W[1], ang, flip)
        hinge = xform([(wd_ * 0.5, -ln * 1.0)], W[0], W[1], ang, flip)[0]
        mv_ang = ang + (34 if not flip else -34) * open_
        mv = xform([[wd_ * 0.25, 2], [-wd_ * 0.45, 0], [-wd_ * 0.5, -ln * 0.55], [-wd_ * 0.25, -ln * 0.75]],
                   hinge[0], hinge[1], mv_ang, flip)
        r_.poly(fixed, f).poly(mv, f)

    claws(r, P, arm, pincer)
    r.data["merge_outline"] = list(MERGE)
    front_view(r, P)
    return states(r)


# ── professional: real lobster contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r, P):
    import dog as D
    hx_, hy_, hrx, hry = P["hips"]
    cx_, cy_, crx, cry = P["chest"]
    hdx, hdy, hdr = P["head"]
    hips = [[hx_ - hrx, hy_ - hry * 0.6], [hx_ - hrx * 0.5, hy_ - hry], [hx_ + hrx, hy_ - hry * 1.02],
            [hx_ + hrx, hy_ + hry * 0.95], [hx_ - hrx * 0.5, hy_ + hry * 0.95], [hx_ - hrx * 1.02, hy_ + hry * 0.5]]
    part(r, "hips", (hx_ + 2, hy_ + 4)).poly(hips, "$shell", smooth=True)
    r.poly([[hx_ - hrx * 0.95, hy_ + hry * 0.35], [hx_ + hrx, hy_ + hry * 0.45], [hx_ + hrx, hy_ + hry * 0.9],
            [hx_ - hrx * 0.5, hy_ + hry * 0.9]], "$shell.shade", smooth=True, **NONE)
    r.draw("front").draw()
    chest = [[cx_ - crx, cy_ - cry], [cx_ + crx * 0.3, cy_ - cry * 1.02], [cx_ + crx, cy_ - cry * 0.55],
             [cx_ + crx * 1.05, cy_ + cry * 0.2], [cx_ + crx * 0.7, cy_ + cry * 0.85], [cx_ - crx, cy_ + cry]]
    part(r, "chest", (cx_ - 14, cy_ + 4)).poly(chest, "$shell", smooth=True)
    r.poly([[cx_ - crx * 0.98, cy_ + cry * 0.42], [cx_ + crx * 0.6, cy_ + cry * 0.42],
            [cx_ + crx * 0.85, cy_ + cry * 0.6], [cx_ + crx * 0.6, cy_ + cry * 0.82], [cx_ - crx * 0.95, cy_ + cry * 0.95]],
           "$shell.shade", smooth=True, **NONE)
    r.poly([[cx_ - crx * 0.55, cy_ - cry * 0.9], [cx_ - crx * 0.4, cy_ - cry * 0.2], [cx_ - crx * 0.33, cy_ + cry * 0.4],
            [cx_ - crx * 0.45, cy_ - cry * 0.2]], "$shell.shade", **NONE)
    r.ellipse(cx_ + crx * 0.1, cy_ - cry * 0.62, crx * 0.42, 2.6, "$shell.light", rotate=-4, **NONE)
    r.draw("front").ellipse(0, -64, 28, 17, "$shell")
    r.poly(crescent(0, -64, 26, 15, 20, 160, 6), "$shell.shade", smooth=True, **NONE)
    r.ellipse(-10, -74, 9, 2.4, "$shell.light", rotate=-10, **NONE)
    r.draw()
    empties(r, P)
    sx, sy = P["stalk"]
    ex, ey, erx, ery = P["eye"]

    def head_side(r_):
        r_.poly([[hdx - hdr * 1.1, hdy - hdr * 0.9], [hdx + hdr * 0.2, hdy - hdr], [hdx + hdr * 1.0, hdy - hdr * 0.6],
                 [hdx + hdr * 2.0, hdy - hdr * 0.75], [hdx + hdr * 1.1, hdy - hdr * 0.1], [hdx + hdr * 0.9, hdy + hdr * 0.7],
                 [hdx - hdr * 0.2, hdy + hdr], [hdx - hdr * 1.1, hdy + hdr * 0.8]], "$shell", smooth=True)
        r_.poly(seg((sx, sy), (ex, ey + 2), 5, 4.4, ext=2), "$shell", smooth=True)
        r_.poly([[hdx - hdr * 0.9, hdy + hdr * 0.4], [hdx + hdr * 0.7, hdy + hdr * 0.35], [hdx + hdr * 0.6, hdy + hdr * 0.75],
                 [hdx - hdr * 0.2, hdy + hdr * 0.95]], "$shell.shade", smooth=True, **NONE)

    def head_front(r_):
        r_.ellipse(0, hdy + 2, hdr * 1.05, hdr, "$shell")
        r_.poly([[-3, hdy - hdr * 0.85], [0, hdy - hdr * 1.5], [3, hdy - hdr * 0.85]], "$shell", smooth=True)
        for x in (-11, 11):
            r_.poly(seg((x * 0.4, hdy - hdr * 0.5), (x, ey + 6), 5, 4.4, ext=2), "$shell", smooth=True)
        r_.ellipse(-hdr * 0.4, hdy - hdr * 0.45, 4, 1.6, "$shell.light", rotate=-15, **NONE)
    part(r, "head", (hdx - hdr * 0.6, hdy + 4))
    head_side(r)
    mouth_line(r, P)
    r.draw("front")
    head_front(r)
    mouth_line(r, P, True)
    r.draw()
    eyes(r, P, lambda r_, x, y: D._eye_oval(r_, x, y, ery / 0.09),
         lambda r_, x, y: D._blink(1.8)(r_, x, y, ery / 0.09))
    aw0, aw1 = P["ant_w"]
    antennae(r, P, lambda r_, c, f: r_.poly(even(ribbon(spline(c, 6, closed=False), aw0, aw1, tip=0), 2.5), f,
                                            smooth=True))

    def segment(r_, cx, cy, rx, ry, i):
        pts = [[cx - rx, cy - ry * 0.8], [cx - rx * 0.2, cy - ry], [cx + rx * 1.05, cy - ry * 0.95],
               [cx + rx * 1.05, cy + ry * 0.85], [cx - rx * 0.2, cy + ry], [cx - rx, cy + ry * 0.7]]
        r_.poly(pts, "$shell", smooth=True)
        r_.poly([[cx - rx * 0.95, cy + ry * 0.3], [cx + rx, cy + ry * 0.35], [cx + rx, cy + ry * 0.8],
                 [cx - rx * 0.2, cy + ry * 0.95], [cx - rx * 0.9, cy + ry * 0.65]], "$shell.shade", smooth=True,
                **NONE)
        r_.ellipse(cx, cy - ry * 0.55, rx * 0.5, 1.8, "$shell.light", **NONE)

    def fan(r_, j, ln, sp):
        x, y = j
        pts = [[x + 4, y - sp * 0.34], [x - ln * 0.55, y - sp * 0.12], [x - ln * 1.0, y + sp * 0.28],
               [x - ln * 0.9, y + sp * 0.42], [x - ln * 0.98, y + sp * 0.62], [x - ln * 0.45, y + sp * 0.5],
               [x + 4, y + sp * 0.34]]
        r_.poly(pts, "$shell", smooth=True)
        r_.poly([[x + 2, y + sp * 0.12], [x - ln * 0.5, y + sp * 0.22], [x - ln * 0.9, y + sp * 0.5],
                 [x - ln * 0.45, y + sp * 0.44], [x + 2, y + sp * 0.3]], "$shell.shade", smooth=True, **NONE)
    tail_parts(r, P, segment, fan, lambda r_, i: None)
    w = P["w"]
    wd = {0: (w[0], w[1]), 1: (w[1], w[2]), 2: (w[2], 1.6), 3: (w[1], 1.6)}
    legs(r, P, lambda r_, a, b, i, f: r_.poly(seg(a, b, wd[i][0], wd[i][1], ext=3 if i else 4), f,
                                              smooth=i in (0, 1)),
         lambda far: "$shell.shade" if far else "$shell")

    def arm(r_, S, E, W, f):
        r_.poly(seg(S, E, 8, 7.5, ext=3), f, smooth=True).poly(seg(E, W, 7.5, 9, ext=4), f, smooth=True)

    def pincer(r_, W, ln, wd_, ang, flip, open_, f):
        palm = xform([[-wd_ * 0.6, 2], [-wd_ * 0.95, -ln * 0.35], [-wd_ * 0.85, -ln * 0.85],
                      [-wd_ * 0.4, -ln * 1.1], [wd_ * 0.55, -ln * 1.08], [wd_ * 0.95, -ln * 0.7],
                      [wd_ * 0.85, -ln * 0.2], [wd_ * 0.5, 2]], W[0], W[1], ang, flip)
        r_.poly(palm, f, smooth=True)
        if f == "$shell":
            r_.poly(xform([[wd_ * 0.35, -ln * 0.05], [wd_ * 0.8, -ln * 0.3], [wd_ * 0.88, -ln * 0.75],
                           [wd_ * 0.45, -ln * 1.0], [wd_ * 0.45, -ln * 0.5]], W[0], W[1], ang, flip),
                    "$shell.shade", smooth=True, **NONE)
            r_.ellipse(*xform([(-wd_ * 0.4, -ln * 0.6)], W[0], W[1], ang, flip)[0], 1.8, ln * 0.22,
                       "$shell.light", rotate=ang, **NONE)
        fixed = xform([[-wd_ * 0.75, -ln * 0.95], [-wd_ * 0.6, -ln * 1.55], [-wd_ * 0.2, -ln * 1.9],
                       [-wd_ * 0.05, -ln * 1.45], [-wd_ * 0.1, -ln * 1.0]], W[0], W[1], ang, flip)
        hinge = xform([(wd_ * 0.5, -ln * 1.0)], W[0], W[1], ang, flip)[0]
        mv_ang = ang + (30 if not flip else -30) * open_
        mv = xform([[wd_ * 0.2, 2], [-wd_ * 0.5, -1], [-wd_ * 0.55, -ln * 0.5], [-wd_ * 0.35, -ln * 0.8],
                    [-wd_ * 0.05, -ln * 0.45]], hinge[0], hinge[1], mv_ang, flip)
        r_.poly(fixed, f, smooth=True).poly(mv, f, smooth=True)
        r_.poly(xform([[-wd_ * 0.55, -ln * 1.6], [-wd_ * 0.2, -ln * 1.9], [-wd_ * 0.1, -ln * 1.6]], W[0], W[1], ang,
                      flip), "$tip", smooth=True, **NONE)
        r_.poly(xform([[-wd_ * 0.5, -ln * 0.55], [-wd_ * 0.35, -ln * 0.8], [-wd_ * 0.2, -ln * 0.55]], hinge[0],
                      hinge[1], mv_ang, flip), "$tip", smooth=True, **NONE)

    claws(r, P, arm, pincer)
    r.data["merge_outline"] = list(MERGE)
    front_view(r, P)
    return states(r)


COLOURS = {
    "rounded": {"shell": "#e8443a", "tip": "#6a2014", "eye": "#2b2118", "line": "#5a1410"},
    "simple": {"shell": "#e8503a", "tip": "#7a2418", "eye": "#2b2118", "line": "#8c2a1c"},
    "professional": {"shell": "#c94a3f", "tip": "#3e2620", "eye": "#262b33", "line": "#52201a"},
}
VARIANTS = {
    "rounded": {"brown": {"shell": "#8a6a3c", "line": "#3a2810", "tip": "#3e2a14"},
                "blue": {"shell": "#3d8bff", "line": "#143468", "tip": "#e8443a"}},
    "simple": {"brown": {"shell": "#8e6e40", "line": "#5a4220", "tip": "#4a3418"},
               "blue": {"shell": "#3d8bff", "line": "#1f5299", "tip": "#e8443a"}},
    "professional": {"brown": {"shell": "#6e5a34", "line": "#2e2414", "tip": "#2a2014"},
                     "blue": {"shell": "#3a7cc4", "line": "#17324f", "tip": "#c94a3f"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 22, "w": 40, "d": 26}, "simple": {"h": 22, "w": 40, "d": 26},
        "professional": {"h": 22, "w": 40, "d": 26}}


def _build_body(style: str) -> Rig:
    r = Rig("Lobster", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r, PROPS[style])
    by = {p["id"]: p for p in r.data["parts"]}
    for pid, chain, parent in (("leg_mid_l", "leg_front_l", "chest"), ("leg_mid2_l", "leg_upper_l", "hips")):
        if pid not in by:
            r.data["parts"].append({"id": pid, "parent": parent, "joint": list(by[chain]["joint"]),
                                    "z": by[chain].get("z", -12) - 1, "shapes": [], "swaps": {}})
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} red lobster with two big raised pincer claws, an eye on a "
                             "stalk, long antennae sweeping back, eight walking legs and a segmented tail with a "
                             "fan, side view facing right; front view; pincers ajar at rest, open / closed states; blinks, talks, "
                             "walks (crawls), flicks its tail.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "lobster"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"lobster-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
