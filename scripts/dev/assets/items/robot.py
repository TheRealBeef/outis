#!/usr/bin/env python3
"""Robot in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: the standard biped joints (hips, spine, neck, head, arms, legs, ears) + antenna (std hair: sways on
  the head) with a bulb and a glow at its tip; plan upright.
- ``PROPS``: proportions per style; joints are placed near the style's person so the built-in motions fit.
- ``draw_<style>``: that style's own shells (rounded soft toy hulls and tubes, simple chamfered card blocks,
  professional tapered armour at real ratios), each with side, front and three-quarter drawings.
- States: on (antenna light glows), off (eyes closed, light grey, head drooped).

    python scripts/dev/assets/items/robot.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/robot.py --style simple --save

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, ellipse_points, even, fillet, in_px, shade_split  # noqa: E402

META = dict(id="robot", name="robot", emoji="1F916", group="smileys_emotion", subgroup="face-costume",
            kind="character", template="biped", plan="upright", drawn="side", main="metal", tier=3, size_cm=150,
            tags=["robot", "android", "machine", "metal", "ai", "bot", "character", "antenna"],
            aliases=["android", "bot", "droid"])

VIEWS = ("front", "three_quarter")
ALL_VIEWS = ("side",) + VIEWS

# id: (parent, std, z side, z front, z three_quarter)
SKELETON = {
    "hips": (None, "hips", 0, 0, 0), "spine": ("hips", "spine", 5, 5, 5), "neck": ("spine", "neck", 1, 1, 1),
    "head": ("neck", "head", 6, 6, 6), "ear_l": ("head", "ear_l", 4, 5, 4), "ear_r": ("head", "ear_r", 8, 5, 8),
    "antenna": ("head", "hair", 5.5, 5.5, 5.5), "bulb": ("antenna", None, 5.8, 5.8, 5.8),
    "eye_r": ("head", "eye_r", 9, 9, 9), "mouth": ("head", "mouth", 10, 10, 10),
    "arm_upper_l": ("spine", "arm_upper_l", -20, 20, -20), "arm_lower_l": ("arm_upper_l", "arm_lower_l", -19, 21, -19),
    "hand_l": ("arm_lower_l", "hand_l", -18, 22, -18),
    "arm_upper_r": ("spine", "arm_upper_r", 20, 20, 20), "arm_lower_r": ("arm_upper_r", "arm_lower_r", 21, 21, 21),
    "hand_r": ("arm_lower_r", "hand_r", 22, 22, 22),
    "leg_upper_l": ("hips", "leg_upper_l", -15, -3, -15), "leg_lower_l": ("leg_upper_l", "leg_lower_l", -14, 3, -14),
    "foot_l": ("leg_lower_l", "foot_l", -13, 4, -13),
    "leg_upper_r": ("hips", "leg_upper_r", -2, -2, -2), "leg_lower_r": ("leg_upper_r", "leg_lower_r", 3, 3, 3),
    "foot_r": ("leg_lower_r", "foot_r", 4, 4, 4),
}

# top / hd: head top and height; hw: head half widths per view; S H K A E W: shoulder, hip, knee, ankle, elbow,
# wrist y; tw: torso half widths per view; ax / lx: arm and leg x (side: r, l; facing: half spread)
PROPS = {
    "rounded": dict(top=152, hd=58, hw=(28, 32, 30), S=-81, H=-46, K=-27, A=-10, E=-61, W=-44, tw=(18, 23, 21),
                    ax=(1, -3, 28), lx=(2, -2, 17), tube=5.5, cuff=(7.5, 8.5), boot=(6.5, 7), hand=8,
                    foot=(25, 13), ant=15, bulb=6, glow=14, tq_legs=(0.5, 0.35), neck=6),
    "simple": dict(top=164, hd=46, hw=(21, 25, 23), S=-108, H=-64, K=-36, A=-10, E=-83, W=-58, tw=(18, 26, 22),
                   ax=(1, -2, 32), lx=(2, -2, 15), tube=5, cuff=(6.5, 8.5), boot=(7, 8.5), hand=9,
                   foot=(27, 11), ant=14, bulb=5, glow=11, tq_legs=(0.92, 0.7), neck=6),
    "professional": dict(top=178, hd=32, hw=(14, 14.5, 14.5), S=-136, H=-90, K=-47, A=-8, E=-107, W=-79,
                         tw=(15, 27, 23), ax=(2, -2, 29), lx=(2, -2, 14), tube=4.6, cuff=(5.6, 5), boot=(8, 6),
                         hand=5.4, foot=(26, 9), ant=9, bulb=2.8, glow=7, tq_legs=(0.92, 0.7), neck=5),
}
COLOURS = {
    "rounded": {"metal": "#3d9bff", "plate": "#f2f7ff", "joint": "#a9b4c2", "accent": "#ff7a2e", "eye": "#2b2f3a",
                "dim": "#8a94a2", "line": "#143468"},
    "simple": {"metal": "#3d8bff", "plate": "#eef4fb", "joint": "#a3adba", "accent": "#ff9a2e", "eye": "#2b2f3a",
               "dim": "#8a94a2", "line": "#25508f"},
    "professional": {"metal": "#4a86c4", "plate": "#e9eef4", "joint": "#a4acb6", "accent": "#d9843a",
                     "eye": "#262b33", "dim": "#868d97", "line": "#23405f"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
IDLE = {"front": {"arm_upper_r": 4, "arm_lower_r": 12, "arm_upper_l": -5, "arm_lower_l": 8},
        "three_quarter": {"arm_upper_r": 4, "arm_lower_r": 8}}


def vi(view):
    return ALL_VIEWS.index(view)


def side_x(P, key, view, s):
    """Limb x of side s in a view: front = _r on the viewer's left; three-quarter _r towards +x."""
    r, l, spread = P[key]
    if view == "side":
        return r if s == "r" else l
    if view == "front":
        return -spread if s == "r" else spread
    near, far = P["tq_legs"] if key == "lx" else (0.92, 0.7)
    return spread * near if s == "r" else -spread * far


def joints(P):
    chin = -P["top"] + P["hd"]
    J = {"hips": (0, P["H"]), "spine": (0, P["H"] - 5), "neck": (0, P["S"] + 3), "head": (0, chin),
         "ear_l": (0, chin - P["hd"] * 0.5), "ear_r": (-P["hw"][0] * 0.3, chin - P["hd"] * 0.5),
         "antenna": (0, -P["top"] + 2), "bulb": (0, -P["top"] - P["ant"]),
         "eye_r": (P["hw"][0] * 0.5, chin - P["hd"] * 0.55), "mouth": (P["hw"][0] * 0.5, chin - P["hd"] * 0.25)}
    for s in "lr":
        a, g = side_x(P, "ax", "side", s), side_x(P, "lx", "side", s)
        J.update({f"arm_upper_{s}": (a, P["S"]), f"arm_lower_{s}": (a, P["E"]), f"hand_{s}": (a, P["W"]),
                  f"leg_upper_{s}": (g, P["H"]), f"leg_lower_{s}": (g, P["K"]), f"foot_{s}": (g, P["A"])})
    return J


def quad(cx, y0, y1, w0, w1):
    return [[cx - w0, y0], [cx + w0, y0], [cx + w1, y1], [cx - w1, y1]]


def squircle(q, n=3.4, count=40):
    """rounded: a soft toy hull (superellipse) filling a symmetric quad."""
    (xa, y0), (xb, _y), (xc, y1), _d = q
    cx, w0, w1 = (xa + xb) / 2, (xb - xa) / 2, xc - (xa + xb) / 2
    out = []
    for i in range(count * 6):
        a = 2 * math.pi * i / (count * 6)
        c, s = math.cos(a), math.sin(a)
        u = math.copysign(abs(s) ** (2 / n), s)
        w = w0 + (w1 - w0) * (u + 1) / 2
        out.append([cx + w * math.copysign(abs(c) ** (2 / n), c), (y0 + y1) / 2 + u * (y1 - y0) / 2])
    return even(out, 3)


class Pen:
    """One style's shells, tubes and discs."""

    def __init__(self, r, style):
        self.r, self.style = r, style

    def hull(self, pts, fill, soft=0.42, **kw):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        m = min(max(xs) - min(xs), max(ys) - min(ys))
        if self.style == "rounded":
            pts = squircle(pts)
        elif self.style == "simple":
            pts = fillet(pts, min(4.5, m * 0.2), 1)
        else:
            pts = fillet(pts, m * soft * 0.6, 6)
        self.r.poly(pts, fill, smooth=self.style == "rounded", **kw)
        return pts

    def tube(self, a, b, w, fill, **kw):
        if self.style == "simple":
            return self.r.poly(quad(a[0], a[1] - 2, b[1] + 3, w, w), fill, **kw)
        return self.r.capsule(list(a), list(b), w, w, fill, **kw)

    def disc(self, x, y, rad, fill, **kw):
        if self.style == "simple":
            return self.r.poly(ellipse_points(x, y, rad, rad, 8, 22.5), fill, **kw)
        return self.r.circle(x, y, rad, fill, **kw)


def part(r, J, pid):
    parent, std, z, _f, _q = SKELETON[pid]
    return r.part(pid, [round(c, 3) for c in J[pid]], parent=parent, std=std, z=z)


def views(r):
    """Select each view's drawing of the current part in turn (side = the main drawing)."""
    for v in ALL_VIEWS:
        r.draw(None if v == "side" else v)
        yield v
    r.draw()


def tone(pen, pts, a, b, slot):
    """The hard straight-chord shade on the lower right (rounded fronts stay flat)."""
    if pen.style != "rounded":
        _lit, dark = shade_split(pts, a, b, least=5)
        if dark:
            pen.r.poly(dark, f"${slot}.shade", stroke="none")


def eyes_at(P, view):
    hw = P["hw"][vi(view)]
    return {"side": [(hw * 0.5, 1.0)], "front": [(-hw * 0.38, 1.0), (hw * 0.38, 1.0)],
            "three_quarter": [(-hw * 0.08, 1.0), (hw * 0.56, 0.85)]}[view]


def face_box(P, view):
    hw = P["hw"][vi(view)]
    return {"side": (hw * (-0.12 if hw < 20 else 0.02), hw * 0.88), "front": (-hw * 0.76, hw * 0.76),
            "three_quarter": (-hw * 0.5, hw * 0.88)}[view]


def draw_head(r, pen, J, P):
    st, hd, top = pen.style, P["hd"], -P["top"]
    chin, pro = top + hd, st == "professional"
    ey = J["eye_r"][1]
    part(r, J, "neck")
    for v in views(r):
        pen.tube((0, chin - 4), (0, P["S"] + 4), P["neck"], "$joint")
    part(r, J, "head")
    for v in views(r):
        hw = P["hw"][vi(v)]
        k = 0.86 if pro else 0.94
        pts = quad(0, top, chin, hw * (1 if pro else 0.95), hw * k)
        if pro:  # skull dome wider than the jaw
            pts = [[-hw * 0.8, top], [hw * 0.8, top], [hw, top + hd * 0.4], [hw * 0.72, chin], [-hw * 0.72, chin],
                   [-hw, top + hd * 0.4]]
        pts = pen.hull(pts, "$metal")
        a, b = ((hw * 1.05, top + hd * 0.45), (-hw * 0.2, chin + 1)) if not pro else \
            ((hw * 0.8, top - 1), (hw * 0.45, chin + 1))
        tone(pen, pts, a, b, "metal")
        x0, x1 = face_box(P, v)
        y0, y1 = top + hd * 0.2, chin - hd * (0.1 if pro else 0.13)
        pen.hull([[x0, y0], [x1, y0], [x1 - (2 if pro else 0), y1], [x0 + (2 if pro else 0), y1]], "$plate",
                 **({} if pro else {"stroke": "none"}))
        if pro:
            r.ellipse(-hw * 0.45, top + hd * 0.1, hw * 0.28, 1.35, "$metal.light", rotate=-12, stroke="none")
    ew = {"rounded": 0.07, "simple": 0.066, "professional": 0.055}[st] * hd
    eh = {"rounded": 0.09, "simple": 0.085, "professional": 0.08}[st] * hd
    lw = {"rounded": 2.8, "simple": 2.6, "professional": 1.4}[st]
    part(r, J, "eye_r")
    for name in ("", "closed", "awake"):  # awake = the open eye by name, for the facing views' on state
        for v in ALL_VIEWS:
            r.draw((name if v == "side" else f"{name}@{v}" if name else v) or None)
            for x, k in eyes_at(P, v):
                if name == "closed":
                    r.line([[x - ew * 1.2 * k, ey], [x, ey + ew * 0.6], [x + ew * 1.2 * k, ey]], "$eye", lw)
                    continue
                r.ellipse(x, ey, ew * k, eh, "$eye", stroke="none")
                if st != "simple":
                    r.circle(x + ew * 0.22 * k, ey - eh * 0.35, 2.3 if st == "rounded" else 1.25, "#ffffff", stroke="none")
    r.draw()
    part(r, J, "mouth")
    my = J["mouth"][1]
    for v in views(r):
        x0, x1 = face_box(P, v)
        mx = (x0 + x1) / 2 + (0 if pro or v == "front" else 2)
        w = hd * (0.13 if v == "front" else 0.11)
        r.line([[mx - w, my - w * 0.2], [mx, my + w * 0.35], [mx + w, my - w * 0.2]], "$eye", lw)
    er = hd * (0.13 if not pro else 0.12)
    yc = J["ear_r"][1]
    for s in "lr":
        part(r, J, f"ear_{s}")
        for v in views(r):
            hw = P["hw"][vi(v)]
            if v == "front":
                sg = -1 if s == "r" else 1
                pen.hull(quad(sg * hw, yc - er * 1.15, yc + er * 1.15, er * 0.62, er * 0.62), "$accent")
            elif s == "r":
                x = -hw * (0.36 if v == "side" else 0.76)
                disc = ellipse_points(x, yc, er * (1 if v == "side" else 0.55), er, 8 if st == "simple" else 32, 22.5
                                      if st == "simple" and v == "side" else 0)
                r.poly(disc, "$accent", smooth=st != "simple", **({} if pro else {"stroke": "none"}))
    part(r, J, "antenna")
    w = {"rounded": 2.6, "simple": 2.4, "professional": 1.2}[st]
    pen.tube((0, top + 3), (0, top - P["ant"]), w, "$joint")
    pen.hull(quad(0, top - 3.2 * w / 2.4, top + 4, w * 2.2, w * 3.2), "$joint")
    part(r, J, "bulb")
    x, y = J["bulb"]
    for name in (None, "off"):
        r.draw(name)
        pen.disc(x, y, P["bulb"], "$accent" if name is None else "$dim")
    r.draw()


def torso_pts(style, P, view):
    w, S, H = P["tw"][vi(view)], P["S"], P["H"]
    if style == "rounded":  # a fat barrel
        return [[-w * 0.92, S - 10], [w * 0.92, S - 10], [w * 1.04, H - 3], [-w * 1.04, H - 3]]
    if style == "simple":  # a card block, wider at the shoulders
        return [[-w, S - 7], [w, S - 7], [w * 0.84, H - 3], [-w * 0.84, H - 3]]
    if view == "side":  # chest plate and a narrow waist
        return [[-w * 0.7, S - 7], [w * 0.6, S - 7], [w * 1.08, S + 11], [w * 0.62, H - 14], [w * 0.62, H - 3],
                [-w * 0.66, H - 3], [-w * 0.7, H - 14], [-w * 0.95, S + 8]]
    return [[-w * 0.62, S - 7], [w * 0.62, S - 7], [w, S + 1], [w * 0.92, S + 16], [w * 0.62, H - 13],
            [w * 0.64, H - 3], [-w * 0.64, H - 3], [-w * 0.62, H - 13], [-w * 0.92, S + 16], [-w, S + 1]]


def draw_body(r, pen, J, P):
    st = pen.style
    pro = st == "professional"
    S, H = P["S"], P["H"]
    part(r, J, "hips")
    for v in views(r):
        w = P["tw"][vi(v)] * {"rounded": 0.86, "simple": 0.78, "professional": 0.68}[st]
        pen.hull(quad(0, H - 8, H + (9 if not pro else 10), w, w * 0.8), "$joint")
    part(r, J, "spine")
    for v in views(r):
        w = P["tw"][vi(v)]
        pts = torso_pts(st, P, v)
        pts = pen.hull(pts, "$metal", soft=0.3 if pro else 0.42)
        a, b = ((w * 1.05, S + (H - S) * 0.3), (-w * 0.3, H + 1)) if not pro else ((w * 0.92, S - 8), (w * 0.3, H))
        tone(pen, pts, a, b, "metal")
        if v == "side":  # the chest panel faces forward: not seen edge-on
            if pro:
                r.ellipse(-w * 0.62, S + 6, 1.5, 5, "$metal.light", rotate=12, stroke="none")
            continue
        c = {"front": 0, "three_quarter": w * 0.08}[v]
        pw = w * {"front": 0.56, "three_quarter": 0.5}[v]
        y0, y1 = S + (H - S) * 0.02, S + (H - S) * (0.6 if not pro else 0.42)
        pen.hull(quad(c, y0, y1, pw, pw * 0.92), "$plate", **({} if pro else {"stroke": "none"}))
        b = {"rounded": 4.4, "simple": 4.4, "professional": 2.6}[st]
        ym = y0 + (y1 - y0) * 0.5
        pen.disc(c - pw * 0.45, ym, b, "$accent", stroke="none")
        for dy in (-0.2, 0.2):
            h = {"rounded": 2.2, "simple": 2.4, "professional": 1.3}[st]
            yy = ym + (y1 - y0) * dy
            r.rect(c - pw * 0.02, yy - h, pw * 0.62, 2 * h, "$dim", stroke="none")
        if pro:
            r.ellipse(-w * 0.5, S - 1, w * 0.16, 1.6, "$metal.light", rotate=-20, stroke="none")


def claw(pen, x, y, h, fill, sg):
    """Gripper: a palm and two fingers with an open notch at the bottom."""
    if pen.style == "rounded":
        pen.r.circle(x, y + h * 0.35, h * 0.86, fill)
        for k in (-1, 1):
            pen.r.capsule([x + k * h * 0.5, y + h * 0.5], [x + k * h * 0.78, y + h * 1.45], h * 0.42, h * 0.36, fill)
        return
    if pen.style == "simple":
        pts = [[-0.62, -0.25], [0.62, -0.25], [1.0, 0.35], [0.9, 1.5], [0.42, 1.5], [0.36, 0.72], [-0.36, 0.72],
               [-0.42, 1.5], [-0.9, 1.5], [-1.0, 0.35]]
        pen.r.poly(fillet([[x + a * h, y + b * h] for a, b in pts], 1.4, 1), fill)
        return
    pts = [[-0.7, -0.3], [0.7, -0.3], [0.95, 0.7], [0.75, 2.1], [0.2, 2.25], [0.2, 1.2], [-0.05, 1.0], [-0.55, 1.75],
           [-0.95, 1.5], [-0.8, 0.6]]
    pen.r.poly(fillet([[x - sg * a * h, y + b * h] for a, b in pts], 1.2, 4), fill)


def draw_limbs(r, pen, J, P):
    st = pen.style
    pro = st == "professional"
    for s in "lr":
        def sh(slot, v, far=(s == "l")):
            return f"${slot}.shade" if far and v != "front" else f"${slot}"
        S, E, W, H, K, A = (P[k] for k in "SEWHKA")
        t = P["tube"]
        part(r, J, f"arm_upper_{s}")
        for v in views(r):
            x = side_x(P, "ax", v, s)
            cap = t * (1.5 if not pro else 1.55)
            for slot in ("joint", "metal"):  # the shoulder shell sits on its socket
                if pro:
                    pen.hull(quad(x, S - 7, S + 13, cap, cap * 0.8), sh(slot, v))
                else:
                    pen.disc(x, S + 1, cap, sh(slot, v))
                if slot == "joint":
                    pen.tube((x, S), (x, E), t, sh(slot, v))
        c0, c1 = P["cuff"]
        part(r, J, f"arm_lower_{s}")
        for v in views(r):
            x = side_x(P, "ax", v, s)
            pen.hull(quad(x, E - 1, W + 2, c0, c1), sh("metal", v), soft=0.35)
        part(r, J, f"hand_{s}")
        for v in views(r):
            x = side_x(P, "ax", v, s)
            sg = -1 if v == "side" or (v == "front" and s == "r") or v == "three_quarter" else 1
            claw(pen, x, W, P["hand"], sh("joint", v), sg)
        part(r, J, f"leg_upper_{s}")
        for v in views(r):
            x = side_x(P, "lx", v, s)
            if pro:
                pen.hull(quad(x, H - 4, K - 9, 9.2, 7.2), sh("joint", v))
                pen.tube((x, H), (x, K), t * 1.25, sh("joint", v))
                pen.hull(quad(x, H - 4, K - 9, 9.2, 7.2), sh("metal", v))
            else:
                pen.tube((x, H), (x, K), t * 1.15, sh("joint", v))
        b0, b1 = P["boot"]
        part(r, J, f"leg_lower_{s}")
        for v in views(r):
            x = side_x(P, "lx", v, s)
            pen.hull(quad(x, K - 1, A + 3, b0, b1), sh("metal", v), soft=0.35)
        L, fh = P["foot"]
        part(r, J, f"foot_{s}")
        for v in views(r):
            x = side_x(P, "lx", v, s)
            if v == "front":
                pts = quad(x, -fh, 0, b1, b1 + 1)
            else:
                ln = L * (1 if v == "side" else 0.86)
                x0 = x - b1 - 1.5
                pts = [[x0 + 1, -fh], [x + b1 * 0.7, -fh], [x0 + ln, -fh * 0.55], [x0 + ln, 0], [x0, 0]]
            if st == "rounded":
                xs = [p[0] for p in pts]
                cx, rx = (min(xs) + max(xs)) / 2, (max(xs) - min(xs)) / 2
                r.ellipse(cx, -fh / 2, rx, fh / 2, sh("metal", v))
            else:
                pen.hull(pts, sh("metal", v), soft=0.3)
                xs = [p[0] for p in pts]
                hs = 4.8 if not pro else 2.5
                r.rect(min(xs) + 1, -hs, max(xs) - min(xs) - 2, hs, "$metal.shade", stroke="none")


def set_views(r, P):
    for v in VIEWS:
        pose = {}
        for p in r.data["parts"]:
            pid = p["id"]
            if v not in (p.get("swaps") or {}) or pid not in SKELETON:
                continue
            z = SKELETON[pid][2 + vi(v)]
            pose[pid] = {"swap": v, **({"z": z} if z != SKELETON[pid][2] else {})}
            if IDLE[v].get(pid):
                pose[pid]["rotate"] = IDLE[v][pid]
            for key, stem in (("ax", ("arm", "hand")), ("lx", ("leg", "foot"))):
                if pid.startswith(stem):
                    pose[pid]["joint_x"] = round(side_x(P, key, v, pid[-1]), 2)
            if pid.startswith("ear_"):
                hw = P["hw"][vi(v)]
                pose[pid]["joint_x"] = round({"front": hw * (-1 if pid == "ear_r" else 1),
                                              "three_quarter": -hw * 0.76}[v], 2)
        r.view(v, pose)


def build(style: str) -> Rig:
    import _faces
    P = PROPS[style]
    J = joints(P)
    r = Rig("Robot", "biped", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    pen = Pen(r, style)
    draw_body(r, pen, J, P)
    draw_head(r, pen, J, P)
    draw_limbs(r, pen, J, P)
    r.data["merge_outline"] = ["arm_upper_r"] if style == "professional" else []
    set_views(r, P)
    _faces.add(r, style)
    for v in ALL_VIEWS:  # the facing views name their own eye drawings, so every change ends right
        at = "" if v == "side" else f"@{v}"
        nod = {"rotate": 9} if v == "side" else {"y": in_px(3)}
        r.state("on" + at, {"bulb": {"swap": "plain"}, "eye_r": {"swap": "plain" if v == "side" else "awake" + at},
                            "head": {"rotate": 0, "y": 0}})
        r.state("off" + at, {"bulb": {"swap": "off"}, "eye_r": {"swap": "closed" + at},
                             "head": {"rotate": 0, "y": 0, **nod}})
    r.glow(J["bulb"], P["glow"], "#ffc24a", states=("on", "on@front", "on@three_quarter"),
           parent="antenna")
    r.data["description"] = (
        f"{style.capitalize()} friendly robot, side view facing right; three-quarter and front views. Blue metal shell "
        "(box head, chest, forearms, boots), light face plate with its own eyes, brows and mouth (blinks, smiles, "
        "talks), grey tube joints and claw hands (hold things at hand_r / hand_l), white chest panel with an orange "
        "button, orange ear discs and an antenna light that sways. States on (antenna light glows) and off (powered "
        "down: eyes closed, light grey, head drooped).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "robot"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    bad = 0
    for style in a.style or list(PROPS):
        raw = build(style).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"robot-{style}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(style, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
