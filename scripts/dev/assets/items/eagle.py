#!/usr/bin/env python3
"""The eagle (1F985) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py / bat.py. Only the skeleton (part ids, parents, z), joint names and metadata are
shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio
contours).

    python scripts/dev/assets/items/eagle.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/eagle.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan perching: a bald eagle perched upright, side view facing right. Dark brown body tilted up at the
chest, white head (and white neck running onto the chest), big hooked yellow beak, the near wing folded down the side
with its tips over the white fan tail, feathered brown "trousers", short yellow shanks, yellow toes with dark talons.
Wings "open" (upstroke) / "down" (downstroke) = a broad spread wing from the shoulder with fingered primaries.
Colour variant golden = a golden eagle (brown head and tail, golden nape tone).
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

META = dict(id="eagle", name="eagle", emoji="1F985", group="animals_nature", subgroup="animal-bird",
            tags=["eagle", "bald eagle", "bird", "animal", "raptor", "bird of prey"], kind="creature",
            template="bird", plan="perching", drawn="side", main="body", tier=1, size_cm={"h": 78, "w": 80})

SKELETON = {
    "hips": (None, 0), "head": ("hips", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
PROPS = {
    "rounded": {"leg": 20, "bl": 37, "bt": 30, "tilt": 45, "hr": 25, "beak": 20, "tail": 19, "far": 7,
                "wl": 74, "ww": 34},
    "simple": {"leg": 22, "bl": 39, "bt": 27, "tilt": 44, "hr": 22, "beak": 20, "tail": 28, "far": 7,
               "wl": 78, "ww": 34},
    "professional": {"leg": 22, "bl": 43, "bt": 24, "tilt": 40, "hr": 15, "beak": 17, "tail": 30, "far": 6,
                     "wl": 90, "ww": 34},
}
NONE = {"stroke": "none"}


def frame(P):
    """Body frame: centre C and the local -> global map g(x, y) (x along the axis to the chest, y to the belly)."""
    th = math.radians(P["tilt"])
    ux, uy = math.cos(th), -math.sin(th)
    nx, ny = math.sin(th), math.cos(th)
    ext = math.hypot(P["bl"] * math.sin(th), P["bt"] * math.cos(th))
    C = (0.0, -(P["leg"] + ext))

    def g(x, y):
        return (round(C[0] + ux * x + nx * y, 2), round(C[1] + uy * x + ny * y, 2))
    return C, g


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    bl, bt, hr = P["bl"], P["bt"], P["hr"]
    C, g = frame(P)
    nb = g(bl * 0.8, -bt * 0.35)
    hc = (nb[0] + hr * 0.45, nb[1] - hr * 0.95)
    J = {"hips": C, "_c": C, "_hc": hc, "head": nb,
         "eye_r": (hc[0] + hr * 0.3, hc[1] - hr * 0.18), "jaw": (hc[0] + hr * 0.7, hc[1] - hr * 0.05),
         "tail_1": g(-bl * 0.82, -bt * 0.05)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        sx, sy = g(bl * 0.6, -bt * 0.5)
        J[f"wing_{s}"] = (sx + dx, sy)
        tx, ty = g(-bl * 0.7, -bt * 0.2)
        J[f"wing_tip_{s}"] = (tx + dx, ty)
        lx = bl * 0.12 + dx * 0.6
        J[f"leg_upper_{s}"] = (lx, C[1] - bt * 0.2)
        J[f"leg_lower_{s}"] = (lx + 1, -P["leg"] * 0.5)
        J[f"foot_{s}"] = (lx + 2, -2.5)
    return J


def part(r, J, pid, joint=None):
    parent, z = SKELETON[pid]
    j = joint or J[pid]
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


def local(P, pts):
    _, g = frame(P)
    return [list(g(x * P["bl"], y * P["bt"])) for x, y in pts]


def at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


WING_ANG = {"open": {False: -118, True: -138}, "down": {False: 104, True: 122}}


def spread_pts(P, J, s, kind, fingers=5, cut=False):
    """A broad eagle wing spread from the shoulder: rounded leading edge, ``fingers`` separated primaries at the
    tip, a straight-ish trailing edge back to the body. (a along the wing, b back towards the trailing side)."""
    L, W = P["wl"], P["ww"]
    sx, sy = J[f"wing_{s}"]
    ang = math.radians(WING_ANG[kind][s == "l"])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx > 0:
        nx, ny = -nx, -ny
    pts = [(-0.04, -0.1), (0.25, -0.2), (0.55, -0.2), (0.78, -0.14)]
    tips = [(1.0, -0.06), (0.99, 0.2), (0.95, 0.44), (0.89, 0.66), (0.81, 0.86), (0.72, 1.02)][:fingers]
    for i, t in enumerate(tips):
        pts.append(t)
        if i + 1 < len(tips):
            nxt = tips[i + 1]
            pts.append(((t[0] + nxt[0]) / 2 - (0.13 if not cut else 0.12), (t[1] + nxt[1]) / 2 - 0.02))
    pts += [(0.55, 1.0), (0.35, 0.92), (0.15, 0.8), (-0.02, 0.5), (-0.08, 0.15)]
    return [[round(sx + ux * a * L + nx * b * W, 2), round(sy + uy * a * L + ny * b * W, 2)] for a, b in pts]


def spread(r, J, P, smooth, fingers=5, near_fill="$wing"):
    """The open / down drawings of both wings (empty tips: the spread blade holds the primaries)."""
    for s, fill in (("l", "$wing.shade"), ("r", near_fill)):
        for kind in ("open", "down"):
            pts = spread_pts(P, J, s, kind, fingers, cut=not smooth)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, 2.5) if smooth else pts, fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def wing_leaf(P, dx=0.0):
    """The folded wing in body-frame shares: from the shoulder down the side, primaries past the rump over the tail."""
    return [(0.62, -0.72), (0.3, -0.98), (-0.3, -0.98), (-0.85, -0.74), (-1.3, -0.42), (-1.46, -0.22),
            (-1.26, 0.0), (-0.8, 0.1), (-0.2, 0.2), (0.3, 0.12), (0.62, -0.22)]


def wing_pts(P, J, s):
    pts = local(P, wing_leaf(P))
    if s == "l":
        pts = [[x - P["far"], y - 3] for x, y in pts]
    return pts


def tail_pts(P, J, kind="fan"):
    """The white fan tail out of the rump, pointing down and back (body frame shares; tip at bl + tail)."""
    bl, bt = P["bl"], P["bt"]
    t = 1 + P["tail"] / bl
    pts = [(-0.7, -0.5), (-t * 0.92, -0.72), (-t, -0.5), (-t * 1.03, -0.08), (-t, 0.36), (-t * 0.9, 0.56),
           (-0.7, 0.42)]
    pts = [(x, y - 0.45 * max(0.0, -x - 0.9) / (t - 0.9)) for x, y in pts]
    return local(P, pts)


def beak_pts(P, J, hooked=1.0):
    """Big hooked beak: deep at the base, curving over to a hook below the gape."""
    hx, hy = J["_hc"]
    hr, b = P["hr"], P["beak"]
    x0 = hx + hr * 0.6
    return [[x0, hy - hr * 0.42], [x0 + b * 0.45, hy - hr * 0.5], [x0 + b * 0.82, hy - hr * 0.36],
            [x0 + b, hy - hr * 0.08], [x0 + b * 0.97, hy + hr * 0.28 * hooked],
            [x0 + b * 0.84, hy + hr * 0.42 * hooked], [x0 + b * 0.8, hy + hr * 0.14], [x0 + b * 0.5, hy + hr * 0.2],
            [x0 + b * 0.12, hy + hr * 0.3], [x0 - hr * 0.1, hy + hr * 0.26]]


def draw_rounded(r, J, P):
    bl, bt, hr = P["bl"], P["bt"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bl, bt, "$body", rotate=-P["tilt"])
    part(r, J, "tail_1").poly(even(tail_pts(P, J), 3), "$white", smooth=True)
    part(r, J, "head").circle(hx, hy, hr, "$white")
    nb = J["head"]
    r.ellipse((hx + nb[0]) / 2 + 2, (hy + nb[1]) / 2 + hr * 0.15, hr * 0.78, hr * 0.85, "$white")
    part(r, J, "jaw").poly(even(beak_pts(P, J), 2.5), "$beak", smooth=True)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.17, "$eye", stroke="none")
    r.circle(ex + hr * 0.05, ey - hr * 0.07, max(2.4, hr * 0.065), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.1], [ex + hr * 0.16, ey]], "$eye", 2.8)
    r.draw()
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        part(r, J, f"wing_{s}").poly(even(wing_pts(P, J, s), 3), fill, smooth=True,
                                     **(NONE if s == "r" else {}))
        part(r, J, f"wing_tip_{s}")
    for s in ("l", "r"):
        lg, th = ("$leg.shade", "$body.shade") if s == "l" else ("$leg", "$body")
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, cy + bt * 0.3], [x + 1, -P["leg"] * 0.5], 9, 8, th)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y], [x + 1, -5], 4.5, 4, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 4, -4.5, 10, 4.5, lg)
    spread(r, J, P, True, fingers=4)


SIMPLE_BODY = [(1.0, 0.05), (0.82, -0.62), (0.3, -0.98), (-0.45, -0.92), (-0.95, -0.45), (-1.0, 0.2),
               (-0.6, 0.8), (0.1, 1.0), (0.7, 0.72)]
SIMPLE_HEAD = [(1.0, -0.15), (0.72, -0.78), (0.0, -1.0), (-0.72, -0.72), (-1.0, 0.0), (-0.82, 0.62),
               (-0.3, 1.0), (0.45, 0.9), (0.98, 0.42)]


def draw_simple(r, J, P):
    bl, bt, hr = P["bl"], P["bt"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = local(P, SIMPLE_BODY)
    part(r, J, "hips").poly(body, "$body")
    _, dark = chord_split(body, [cx - bl * 0.6, cy + bt * 1.3], [cx + bl * 1.2, cy - bt * 0.1], least=5)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    tail = tail_pts(P, J)
    part(r, J, "tail_1").poly([tail[0], tail[1], tail[3], tail[5], tail[6]], "$white")
    head = at(SIMPLE_HEAD, hx, hy, hr, hr)
    nb = J["head"]
    neck = [[hx - hr * 0.9, hy + hr * 0.2], [hx + hr * 0.6, hy + hr * 0.6], [nb[0] + hr * 0.55, nb[1] + hr * 0.5],
            [nb[0] - hr * 0.3, nb[1] + hr * 0.55], [nb[0] - hr * 0.75, nb[1] - hr * 0.1]]
    part(r, J, "head").poly(neck, "$white")
    r.poly(head, "$white")
    _, dark = chord_split(head, [hx - hr * 0.6, hy + hr * 1.1], [hx + hr * 1.2, hy + hr * 0.2], least=4)
    if dark:
        r.poly(dark, "$white.shade", stroke="none")
    r.poly([[hx - hr * 0.1, hy - hr * 0.48], [hx + hr * 0.62, hy - hr * 0.5], [hx + hr * 0.6, hy - hr * 0.33],
            [hx + hr * 0.0, hy - hr * 0.33]], "$white.shade", stroke="none")
    bk = beak_pts(P, J)
    part(r, J, "jaw").poly([bk[0], bk[1], bk[3], bk[5], bk[6], bk[9]], "$beak")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        pts = wing_pts(P, J, s)
        part(r, J, f"wing_{s}").poly(pts, fill, **(NONE if s == "r" else {}))
        part(r, J, f"wing_tip_{s}")
    for s in ("l", "r"):
        lg, th = ("$leg.shade", "$body.shade") if s == "l" else ("$leg", "$body")
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, cy + bt * 0.2, x + 1, -P["leg"] * 0.45, 16, 12), th)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y, x + 1, -3, 7, 6), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 7, 0], [x - 5, -6], [x + 8, -7], [x + 15, -3], [x + 15, 0]], lg)
        if s == "r":
            r.poly([[x + 10.5, -4.6], [x + 14.2, -3.6], [x + 14.2, -0.6], [x + 10.5, -0.6]], "$talon", stroke="none")
    spread(r, J, P, False, fingers=5)


PRO_BODY = [(1.0, 0.0), (0.88, -0.6), (0.45, -0.95), (-0.3, -0.98), (-0.85, -0.6), (-1.02, 0.0), (-0.75, 0.62),
            (-0.1, 0.98), (0.55, 0.82), (0.92, 0.45)]


def draw_professional(r, J, P):
    bl, bt, hr = P["bl"], P["bt"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").poly(even(local(P, PRO_BODY), 3), "$body", smooth=True)
    r.poly(crescent(cx, cy, bl * 0.92, bt * 0.88, 20, 150, bt * 0.35, rotate=-P["tilt"]), "$body.shade",
           smooth=True, stroke="none")
    tail = tail_pts(P, J)
    part(r, J, "tail_1").poly(even(tail, 2.5), "$white", smooth=True)
    mid = lambda a, b, k=0.5: [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]  # noqa: E731
    _, dark = chord_split(tail, mid(tail[0], tail[6], 0.82), mid(tail[3], tail[4], 0.82), least=3)
    if dark:
        r.poly(dark, "$white.shade", stroke="none")
    nb = J["head"]
    hood = [[hx + hr * 0.7, hy - hr * 0.7], [hx + hr * 0.95, hy - hr * 0.1], [hx + hr * 0.75, hy + hr * 0.6],
            [nb[0] + hr * 1.15, nb[1] + hr * 0.9], [nb[0] + hr * 0.5, nb[1] + hr * 1.5],
            [nb[0] - hr * 0.3, nb[1] + hr * 0.6], [nb[0] - hr * 0.9, nb[1] - hr * 0.2],
            [hx - hr * 1.0, hy + hr * 0.1], [hx - hr * 0.85, hy - hr * 0.55], [hx - hr * 0.2, hy - hr * 1.0],
            [hx + hr * 0.35, hy - hr * 0.98]]
    part(r, J, "head").poly(even(hood, 2.5), "$white", smooth=True)
    r.poly(even([[hx - hr * 0.1, hy - hr * 0.5], [hx + hr * 0.55, hy - hr * 0.52], [hx + hr * 0.75, hy - hr * 0.3],
                 [hx + hr * 0.1, hy - hr * 0.32]], 1.5), "$white.shade", smooth=True, stroke="none")
    r.poly(even([[nb[0] - hr * 0.7, nb[1] - hr * 0.1], [nb[0] + hr * 0.1, nb[1] + hr * 0.3],
                 [nb[0] + hr * 0.5, nb[1] + hr * 1.3], [nb[0] - hr * 0.2, nb[1] + hr * 0.55]], 2),
           "$white.shade", smooth=True, stroke="none")
    bk = beak_pts(P, J)
    part(r, J, "jaw").poly(even(bk, 1.5), "$beak", smooth=True)
    x0 = hx + hr * 0.6
    r.ellipse(x0 + P["beak"] * 0.45, hy - hr * 0.3, P["beak"] * 0.22, hr * 0.06, "$beak.light", rotate=8,
              stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.15, "$eye", stroke="none")
    r.circle(ex + hr * 0.04, ey - hr * 0.05, max(1.0, hr * 0.06), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.15, ey], [ex, ey + hr * 0.07], [ex + hr * 0.15, ey]], "$eye", 1.6)
    r.draw()
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        pts = wing_pts(P, J, s)
        part(r, J, f"wing_{s}").poly(even(pts, 2.5), fill, smooth=True)
        if s == "r":
            r.poly(even(local(P, [(-0.8, -0.66), (-1.35, -0.4), (-1.58, -0.2), (-1.38, 0.02), (-0.9, 0.12),
                                  (-0.75, -0.2)]), 2), "$wing.shade", smooth=True, stroke="none")
        part(r, J, f"wing_tip_{s}")
    for s in ("l", "r"):
        lg, th = ("$leg.shade", "$body.shade") if s == "l" else ("$leg", "$body")
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, cy + bt * 0.3, x + 1, -P["leg"] * 0.45, 13, 10), 2), th,
                                          smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y, x + 1, -2.5, 4.5, 4), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2 in (x + 11, x + 7.5, x + 4, x - 6):
            r.poly(quad(x + 1, -2.2, ex2, -1.0, 2.8, 2.0), lg)
        if s == "r":
            for ex2 in (x + 11, x + 7.5):
                r.poly([[ex2 - 0.5, -2.4], [ex2 + 2.2, -1.4], [ex2 + 1.2, 0], [ex2 - 0.6, -0.2]], "$talon",
                       stroke="none")
    spread(r, J, P, True, fingers=5)


COLOURS = {
    "rounded": {"body": "#a8662e", "wing": "#7d4a20", "white": "#fffaf0", "beak": "#ffd23f", "leg": "#ffc23a",
                "talon": "#4a4f5a", "eye": "#2b2118", "line": "#4a2810"},
    "simple": {"body": "#b0702f", "wing": "#7d4a20", "white": "#fff3dc", "beak": "#ffd23f", "leg": "#ffc23a",
               "talon": "#4a4f5a", "eye": "#2b2118", "line": "#6a3c1c"},
    "professional": {"body": "#80502c", "wing": "#5e3a20", "white": "#f8f6f0", "beak": "#e2b843", "leg": "#e2b843",
                     "talon": "#3a3d44", "eye": "#262b33", "line": "#4a2c16"},
}
GOLDEN = {
    "rounded": {"white": "#d9a24a"},
    "simple": {"white": "#d9a24a"},
    "professional": {"white": "#c08a48"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Eagle", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "golden", colours=GOLDEN[style])
    r.data["gait"] = "hop"
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "wing_l"] + (["wing_r"] if style != "professional"
                                                                          else [])
    r.data["description"] = (f"{style.capitalize()} bald eagle perched upright, side view facing right: white head "
                             "and tail, big hooked yellow beak, dark brown folded wings; flaps and flies on broad "
                             "fingered wings; colour golden = golden eagle.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "eagle"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"eagle-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
