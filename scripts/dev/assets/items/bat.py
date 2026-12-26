#!/usr/bin/env python3
"""The bat (1F987) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared;
every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/bat.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/bat.py --style simple --save  # check, and save when the self-check is clear

Bird template (plan perching: a bat flies with the bird clips): a small brown bat standing upright on short legs,
side view facing right. Big pointed ears (own parts on the head, far one in shade), a short snout with a dark nose,
a tan chest, the near wing folded down the body like a cape (wrist + thumb claw jutting above the shoulder,
scalloped hem = the finger tips), the far wing's wrist peeking behind the head. Wings "open" (upstroke) / "down"
(downstroke) = the spread membrane from the shoulder: leading edge out to the wrist, three finger tips, scalloped
trailing edge back to the body. Colour variant black recolours the whole coat.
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

from outis_anim import Rig, chord_split, crescent, even  # noqa: E402

META = dict(id="bat", name="bat", emoji="1F987", group="animals_nature", subgroup="animal-mammal",
            tags=["bat", "animal", "mammal", "night", "halloween", "flying"], kind="creature", template="bird",
            plan="perching", drawn="side", main="fur", tier=1, size_cm={"h": 12})

SKELETON = {
    "hips": (None, 0), "head": ("hips", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "ear_l": ("head", 3), "ear_r": ("head", 5),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if not k.startswith("ear_")}
PROPS = {
    "rounded": {"leg": 14, "bw": 27, "bh": 31, "hr": 25, "ear": 26, "far": 8, "wl": 84, "ww": 58},
    "simple": {"leg": 16, "bw": 25, "bh": 31, "hr": 23, "ear": 25, "far": 8, "wl": 86, "ww": 58},
    "professional": {"leg": 13, "bw": 22, "bh": 37, "hr": 17, "ear": 20, "far": 6, "wl": 96, "ww": 64},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr = P["leg"], P["bw"], P["bh"], P["hr"]
    cy = -(leg + bh)
    hc = (bw * 0.32, cy - bh - hr * 0.5)
    J = {"hips": (0, cy), "_c": (0, cy), "_hc": hc, "head": (bw * 0.25, cy - bh * 0.8),
         "eye_r": (hc[0] + hr * 0.42, hc[1] - hr * 0.08), "jaw": (hc[0] + hr * 0.95, hc[1] + hr * 0.35),
         "ear_r": (hc[0] - hr * 0.32, hc[1] - hr * 0.62), "ear_l": (hc[0] + hr * 0.22, hc[1] - hr * 0.72),
         "tail_1": (-bw * 0.7, cy + bh * 0.62)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.2 + dx, cy - bh * 0.55 + (-3 if s == "l" else 0))
        J[f"wing_tip_{s}"] = (-bw * 0.5 + dx, cy + bh * 0.5)
        lx = bw * 0.12 + dx * 0.6
        J[f"leg_upper_{s}"] = (lx, cy + bh * 0.45)
        J[f"leg_lower_{s}"] = (lx, -leg * 0.75)
        J[f"foot_{s}"] = (lx + 1, -2.5)
    return J


def part(r, J, pid, joint=None):
    parent, z = SKELETON[pid]
    j = joint or J[pid]
    return r.part(pid, [round(j[0], 2), round(j[1], 2)], parent=parent, std=pid if pid in STD else None, z=z)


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


def hem(x0, x1, y_tip, depth, lobes=3, n=6, kind="arc"):
    """A scalloped hem from x0 to x1: finger tips (lowest, y_tip) at both ends and between lobes, each lobe
    curving up by ``depth`` (kind arc = round scallops, cut = straight V cuts). Returns the points x0 -> x1."""
    out = []
    for i in range(lobes):
        a, b = x0 + (x1 - x0) * i / lobes, x0 + (x1 - x0) * (i + 1) / lobes
        steps = 2 if kind == "cut" else n
        for k in range(steps):
            t = k / steps
            lift = (1 - abs(1 - 2 * t)) if kind == "cut" else math.sin(math.pi * t)
            out.append([a + (b - a) * t, y_tip - depth * lift])
    out.append([x1, y_tip])
    return out


def cape(P, J, s, kind="arc"):
    """The folded wing: a cape from the shoulder down the body side, wrist (with the thumb claw) jutting above the
    shoulder, the hem scalloped by the finger tips."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    cy = J["_c"][1] + (-3 if s == "l" else 0)
    wrist = [sx - bw * 0.42, sy - bh * 0.85]
    bottom = cy + bh * 1.04
    back = [sx - bw * 1.38, cy + bh * 0.3]
    front = [sx + bw * 0.12, cy + bh * 0.62]
    hem_pts = hem(back[0] + bw * 0.1, front[0], bottom, bh * 0.42, 3, 6, kind)
    return ([wrist, [sx - bw * 1.05, sy - bh * 0.2], back] + hem_pts
            + [front, [sx + bw * 0.32, sy + bh * 0.2], [sx + bw * 0.05, sy - bh * 0.22]])


def claw(J, P, s, size=1.0):
    """Thumb claw on the folded wing's wrist: a small hooked spike up and forward."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    wx, wy = sx - bw * 0.42, sy - bh * 0.85
    k = bw / 25 * size
    return [[wx - 4 * k, wy + 4], [wx + 0.5 * k, wy - 9 * k], [wx + 9 * k, wy - 13 * k], [wx + 5.5 * k, wy - 5 * k],
            [wx + 5 * k, wy + 3]]


WING_ANG = {"rest": {False: -142, True: -162}, "open": {False: -126, True: -150}, "down": {False: 122, True: 140}}
WING_SCALE = {"rest": 0.9}


def spread_pts(P, J, s, kind, notch="arc"):
    """The spread membrane from the shoulder: kind "open" = raised above the back (upstroke), "down" = swept
    below the body (downstroke). Leading edge to the wrist, three finger tips, scalloped trailing edge to the
    body. (a along the wing, b back towards the trailing side)."""
    L, W = P["wl"], P["ww"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians(WING_ANG[kind][far])
    L, W = L * WING_SCALE.get(kind, 1.0), W * WING_SCALE.get(kind, 1.0)
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx > 0:
        nx, ny = -nx, -ny
    lead = [(0.0, 0.08), (0.18, -0.12), (0.52, -0.16), (0.62, -0.1)]
    tips = [(1.0, 0.05), (0.88, 0.62), (0.55, 0.98), (0.12, 0.8)]
    wrist = (0.6, -0.08)
    pts = list(lead)
    prev = None
    for i, t in enumerate(tips):
        if prev is not None:
            steps = 2 if notch == "cut" else 5
            for k in range(1, steps):
                f = k / steps
                mx, my = prev[0] + (t[0] - prev[0]) * f, prev[1] + (t[1] - prev[1]) * f
                pull = (0.46 if i < 3 else 0.25) * (1 - abs(1 - 2 * f) if notch == "cut" else math.sin(math.pi * f))
                pts.append((mx + (wrist[0] - mx) * pull, my + (wrist[1] - my) * pull))
        pts.append(t)
        prev = t
    pts.append((0.0, 0.45))
    return [[sx + ux * a * L + nx * b * W, sy + uy * a * L + ny * b * W] for a, b in pts]


def fingers(P, J, s, kind, w=2.2):
    """Finger bones (wrist to each tip) as thin tapered strips: professional / simple membrane markings."""
    L, W = P["wl"], P["ww"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians(WING_ANG[kind][far])
    L, W = L * WING_SCALE.get(kind, 1.0), W * WING_SCALE.get(kind, 1.0)
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx > 0:
        nx, ny = -nx, -ny

    def at(a, b):
        return sx + ux * a * L + nx * b * W, sy + uy * a * L + ny * b * W
    wx, wy = at(0.6, -0.08)
    out = []
    for a, b in ((0.93, 0.08), (0.83, 0.55), (0.54, 0.86)):
        tx, ty = at(a, b)
        out.append(quad(wx, wy, tx, ty, w, w * 0.45))
    return out


def ear_pts(P, J, s, soft=True):
    """A broad pointed ear from the back of the crown, leaning back a little (short and wide: not a rabbit's)."""
    hr, e = P["hr"], P["ear"]
    ex, ey = J[f"ear_{s}"]
    pts = [[ex - hr * 0.44, ey + hr * 0.35], [ex - hr * 0.42, ey - e * 0.5], [ex - hr * 0.2, ey - e],
           [ex + hr * 0.2, ey - e * 0.6], [ex + hr * 0.46, ey + hr * 0.3]]
    return pts


def inner_ear(P, J, s):
    hr, e = P["hr"], P["ear"]
    ex, ey = J[f"ear_{s}"]
    return [[ex - hr * 0.24, ey + hr * 0.1], [ex - hr * 0.24, ey - e * 0.48], [ex - hr * 0.14, ey - e * 0.8],
            [ex + hr * 0.1, ey - e * 0.52], [ex + hr * 0.26, ey + hr * 0.1]]


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$fur")
    r.ellipse(cx + bw * 0.42, cy + bh * 0.05, bw * 0.48, bh * 0.66, "$belly", stroke="none")
    for s in ("l", "r"):
        fill = "$fur.shade" if s == "l" else "$fur"
        part(r, J, f"ear_{s}").poly(even(ear_pts(P, J, s), 3), fill, smooth=True)
        if s == "r":
            r.poly(even(inner_ear(P, J, s), 2.5), "$inner", smooth=True, stroke="none")
    part(r, J, "head").circle(hx, hy, hr, "$fur")
    r.ellipse(hx + hr * 0.82, hy + hr * 0.22, hr * 0.42, hr * 0.33, "$fur")
    r.ellipse(hx + hr * 1.14, hy + hr * 0.1, hr * 0.13, hr * 0.1, "$nose", stroke="none")
    r.poly([[hx + hr * 0.8, hy + hr * 0.48], [hx + hr * 1.0, hy + hr * 0.48], [hx + hr * 0.9, hy + hr * 0.76]],
           "#ffffff", stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.15, hr * 0.19, "$eye", stroke="none")
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(2.5, hr * 0.07), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.12], [ex + hr * 0.18, ey]], "$eye", 2.8)
    r.draw()
    part(r, J, "jaw")
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly(even([[tx + 6, ty - 4], [tx - 10, ty + 1], [tx - 15, ty + 5], [tx - 8, ty + 7],
                                    [tx + 6, ty + 6]], 2.5), "$wing.shade", smooth=True)
    rest_wings(r, J, P, "arc", True, bones=3.0)
    for s in ("l", "r"):
        lg = "$wing.shade" if s == "l" else "$wing"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y], [x, -P["leg"] + 2], 6, 5.5, lg)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 2], [x + 1, -5], 4.5, 4, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 3, -4, 7.5, 4, lg)
    spread(r, J, P, "arc", True, bones=3.0)


def rest_wings(r, J, P, notch, smooth, bones):
    """Both wings half-spread back over the hips at rest (membrane + lighter finger bones on the near one)."""
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        pts = spread_pts(P, J, s, "rest", notch)
        part(r, J, f"wing_{s}").poly(even(pts, 3) if smooth else pts, fill, smooth=smooth)
        if s == "r":
            for q in fingers(P, J, s, "rest", bones):
                r.poly(q, "$wing.light", stroke="none")
        part(r, J, f"wing_tip_{s}")


def spread(r, J, P, notch, smooth, bones=None):
    """The open / down drawings of both wings (empty tips: the spread blade holds the fingers)."""
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        for kind in ("open", "down"):
            pts = spread_pts(P, J, s, kind, notch)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, 3) if smooth else pts, fill, smooth=smooth)
            if bones and s == "r":
                for q in fingers(P, J, s, kind, bones):
                    r.poly(q, "$wing.light", stroke="none")
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


SIMPLE_BODY = [(0.62, -0.96), (0.98, -0.5), (1.0, 0.3), (0.62, 0.92), (-0.5, 0.96), (-0.96, 0.4), (-0.98, -0.3),
               (-0.55, -0.92)]
SIMPLE_CHEST = [(0.7, -0.75), (0.98, -0.4), (0.98, 0.3), (0.62, 0.88), (0.2, 0.86), (0.3, -0.4)]
SIMPLE_HEAD = [(0.98, -0.1), (1.18, 0.06), (1.2, 0.3), (1.0, 0.56), (0.6, 0.78), (-0.2, 0.92), (-0.82, 0.55),
               (-0.98, -0.12), (-0.62, -0.78), (0.1, -0.98), (0.7, -0.66)]


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$fur")
    r.poly(_at(SIMPLE_CHEST, cx, cy, bw, bh), "$belly", stroke="none")
    _, dark = chord_split(_at(SIMPLE_CHEST, cx, cy, bw, bh), [cx + bw * 0.1, cy + bh * 0.95],
                          [cx + bw * 1.05, cy + bh * 0.05], least=4)
    if dark:
        r.poly(dark, "$belly.shade", stroke="none")
    for s in ("l", "r"):
        fill = "$fur.shade" if s == "l" else "$fur"
        part(r, J, f"ear_{s}").poly(ear_pts(P, J, s), fill)
        if s == "r":
            r.poly(inner_ear(P, J, s), "$inner", stroke="none")
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$fur")
    _, dark = chord_split(head, [hx - hr * 0.6, hy + hr * 1.0], [hx + hr * 1.4, hy + hr * 0.05], least=4)
    if dark:
        r.poly(dark, "$fur.shade", stroke="none")
    r.poly([[hx + hr * 1.0, hy - hr * 0.02], [hx + hr * 1.2, hy + hr * 0.08], [hx + hr * 1.2, hy + hr * 0.28],
            [hx + hr * 1.04, hy + hr * 0.24]], "$nose", stroke="none")
    r.poly([[hx + hr * 0.74, hy + hr * 0.6], [hx + hr * 0.94, hy + hr * 0.58], [hx + hr * 0.84, hy + hr * 0.88]],
           "#fff3dc", stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    part(r, J, "jaw")
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly([[tx + 6, ty - 4], [tx - 15, ty + 3], [tx + 6, ty + 6]], "$wing.shade")
    rest_wings(r, J, P, "cut", False, bones=2.6)
    for s in ("l", "r"):
        lg = "$wing.shade" if s == "l" else "$wing"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y, x, -P["leg"] + 3, 11, 9), lg)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x + 1, -3, 8, 6.5), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 4, 0], [x - 3, -6], [x + 6, -6], [x + 11, 0]], lg)
    spread(r, J, P, "cut", False, bones=2.6)


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = [[cx + bw * 0.55, cy - bh * 0.95], [cx + bw * 0.95, cy - bh * 0.55], [cx + bw * 1.0, cy + bh * 0.1],
            [cx + bw * 0.78, cy + bh * 0.7], [cx + bw * 0.2, cy + bh * 0.98], [cx - bw * 0.6, cy + bh * 0.85],
            [cx - bw * 0.98, cy + bh * 0.3], [cx - bw * 0.92, cy - bh * 0.45], [cx - bw * 0.35, cy - bh * 0.95]]
    part(r, J, "hips").poly(even(body, 3), "$fur", smooth=True)
    chest = [[cx + bw * 0.6, cy - bh * 0.85], [cx + bw * 0.94, cy - bh * 0.5], [cx + bw * 0.98, cy + bh * 0.1],
             [cx + bw * 0.76, cy + bh * 0.68], [cx + bw * 0.3, cy + bh * 0.9], [cx + bw * 0.15, cy + bh * 0.2],
             [cx + bw * 0.3, cy - bh * 0.5]]
    r.poly(even(chest, 3), "$belly", smooth=True)
    r.poly(crescent(cx + bw * 0.1, cy + bh * 0.05, bw * 0.86, bh * 0.88, 20, 110, bw * 0.22), "$belly.shade",
           stroke="none")
    for s in ("l", "r"):
        fill = "$fur.shade" if s == "l" else "$fur"
        part(r, J, f"ear_{s}").poly(even(ear_pts(P, J, s), 2.5), fill, smooth=True)
        if s == "r":
            r.poly(even(inner_ear(P, J, s), 2), "$inner", smooth=True)
    head = [[hx + hr * 0.7, hy - hr * 0.62], [hx + hr * 1.08, hy - hr * 0.12], [hx + hr * 1.28, hy + hr * 0.06],
            [hx + hr * 1.32, hy + hr * 0.3], [hx + hr * 1.05, hy + hr * 0.56], [hx + hr * 0.5, hy + hr * 0.9],
            [hx - hr * 0.35, hy + hr * 0.92], [hx - hr * 0.95, hy + hr * 0.4], [hx - hr * 0.92, hy - hr * 0.45],
            [hx - hr * 0.2, hy - hr * 0.95]]
    part(r, J, "head").poly(even(head, 2.5), "$fur", smooth=True)
    r.ellipse(hx - hr * 0.3, hy - hr * 0.58, hr * 0.34, hr * 0.12, "$fur.light", rotate=-24, stroke="none")
    r.ellipse(hx + hr * 1.23, hy + hr * 0.13, hr * 0.13, hr * 0.1, "$nose", stroke="none")
    r.poly([[hx + hr * 0.88, hy + hr * 0.62], [hx + hr * 1.02, hy + hr * 0.6], [hx + hr * 0.95, hy + hr * 0.84]],
           "#ffffff", stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.12, hr * 0.15, "$eye", stroke="none")
    r.circle(ex + hr * 0.04, ey - hr * 0.05, hr * 0.05, "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.14, ey], [ex, ey + hr * 0.07], [ex + hr * 0.14, ey]], "$eye", 1.6)
    r.draw()
    part(r, J, "jaw")
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly(even([[tx + 6, ty - 3], [tx - 10, ty + 1], [tx - 16, ty + 4], [tx - 8, ty + 5],
                                    [tx + 6, ty + 5]], 2), "$wing.shade", smooth=True)
    rest_wings(r, J, P, "arc", True, bones=1.8)
    for s in ("l", "r"):
        lg = "$wing.shade" if s == "l" else "$wing"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, y, x, -P["leg"] + 2, 8, 6), 2), lg, smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 2, x + 1, -3, 4.5, 3.5), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2 in (x + 7, x + 4.5, x + 2):
            r.poly(quad(x, -2.5, ex2, -0.4, 2.2, 1.2), lg)
    spread(r, J, P, "arc", True, bones=1.8)


COLOURS = {
    "rounded": {"fur": "#b8743c", "belly": "#f2c890", "wing": "#7a4a2a", "inner": "#ff8fa3", "nose": "#3a2418",
                "eye": "#2b2118", "line": "#4a2810"},
    "simple": {"fur": "#b8743c", "belly": "#f2c890", "wing": "#7a4a2a", "inner": "#ff8fa3", "nose": "#3a2418",
               "eye": "#2b2118", "line": "#6a3c1c"},
    "professional": {"fur": "#975f3c", "belly": "#cf9f6e", "wing": "#6a4029", "inner": "#e8a3a0", "nose": "#2e1e16",
                     "eye": "#262b33", "line": "#4a2a16"},
}
BLACK = {
    "rounded": {"fur": "#5a5560", "belly": "#8a8590", "wing": "#46424c", "line": "#1c1a20"},
    "simple": {"fur": "#5a5560", "belly": "#8a8590", "wing": "#46424c", "line": "#2a2830"},
    "professional": {"fur": "#55525a", "belly": "#7d7a82", "wing": "#423f46", "line": "#1e1c22"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bat", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "black", colours=BLACK[style])
    r.data["gait"] = "hop"
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "ear_l"]
    r.data["description"] = (f"{style.capitalize()} brown bat, side view facing right, wings half-spread over the "
                             "back (dark membranes, light finger bones); flaps and flies on spread scalloped wings; "
                             "colour black.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "bat"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bat-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
