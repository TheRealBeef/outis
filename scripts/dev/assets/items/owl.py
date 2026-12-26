#!/usr/bin/env python3
"""The owl (1F989) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py / bat.py. Only the skeleton (part ids, parents, z), joint names and metadata are
shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio
contours).

    python scripts/dev/assets/items/owl.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/owl.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan perching: a tawny owl standing upright on short feathered legs, body side-on facing right, the
big round head turned to the viewer (the owl read): a pale facial disc round both eyes (both in the eye_r part, so
blinks and expressions close both), a small hooked beak between them (the jaw part: it opens), short ear tufts
(own parts tuft_l / tuft_r on the head), cream breast, the near wing folded down the side with its tip over the
short tail. Wings "open" (upstroke) / "down" (downstroke) = broad rounded wings with fingered tips from the
shoulder. Colour variant white = snowy owl. Rig coords face right, y down, ground at y 0, x 0 under the body;
_r = near side (z > 0), _l = far side.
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

META = dict(id="owl", name="owl", emoji="1F989", group="animals_nature", subgroup="animal-bird",
            tags=["owl", "bird", "animal", "night", "wise", "tawny owl"], kind="creature", template="bird",
            plan="perching", drawn="side", main="fur", tier=1, size_cm={"h": 38, "w": 22})

SKELETON = {
    "hips": (None, 0), "head": ("hips", 6), "eye_r": ("head", 9), "jaw": ("head", 10),
    "tuft_l": ("head", 4), "tuft_r": ("head", 5),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if not k.startswith("tuft_")}
PROPS = {
    "rounded": {"leg": 9, "bw": 28, "bh": 34, "hr": 30, "tuft": 13, "far": 7, "wl": 76, "ww": 44, "hip": 0.3},
    "simple": {"leg": 10, "bw": 28, "bh": 36, "hr": 28, "tuft": 14, "far": 7, "wl": 78, "ww": 44, "hip": 0.3},
    "professional": {"leg": 9, "bw": 28, "bh": 43, "hr": 24, "tuft": 10, "far": 6, "wl": 92, "ww": 46,
                     "hip": 0.3},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr = P["leg"], P["bw"], P["bh"], P["hr"]
    cy = -(leg + bh)
    hc = (bw * 0.18, cy - bh * 0.85 - hr * 0.5)
    fx = hc[0] + hr * 0.08
    J = {"hips": (0, cy), "_c": (0, cy), "_hc": hc, "_fx": fx, "head": (bw * 0.15, cy - bh * 0.7),
         "eye_r": (fx, hc[1] - hr * 0.04), "jaw": (fx + hr * 0.02, hc[1] + hr * 0.1),
         "tuft_l": (hc[0] - hr * 0.62, hc[1] - hr * 0.66), "tuft_r": (hc[0] + hr * 0.7, hc[1] - hr * 0.64),
         "tail_1": (-bw * 0.55, cy + bh * 0.72)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (-bw * 0.2 + dx, cy - bh * 0.5)
        J[f"wing_tip_{s}"] = (-bw * 0.6 + dx, cy + bh * 0.6)
        lx = bw * 0.22 + dx * 0.7
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"leg_lower_{s}"] = (lx, -leg + 1)
        J[f"foot_{s}"] = (lx + 1, -3)
    return J


def eyes_at(J, P, k=0.38):
    """The two eye centres on the facial disc (left, right)."""
    hr, fx, ey = P["hr"], J["_fx"], J["eye_r"][1]
    return (fx - hr * k, ey), (fx + hr * k, ey)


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


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


FOLD = [(0.42, -0.5), (0.25, -0.74), (-0.2, -0.78), (-0.7, -0.45), (-0.95, 0.15), (-0.98, 0.72), (-0.86, 1.08),
        (-0.55, 0.92), (-0.15, 0.6), (0.25, 0.2), (0.45, -0.15)]
FOLD_SIMPLE = [(0.42, -0.5), (0.18, -0.78), (-0.62, -0.55), (-0.98, 0.2), (-0.9, 1.08), (-0.5, 0.86),
               (0.3, 0.18)]


def fold(P, J, s, pts=FOLD):
    bw, bh = P["bw"], P["bh"]
    dx = -P["far"] if s == "l" else 0
    cy = J["_c"][1] - (2 if s == "l" else 0)
    return _at(pts, dx, cy, bw, bh)


WING_ANG = {"open": {False: -142, True: -158}, "down": {False: 120, True: 138}}


def spread_pts(P, J, s, kind, notch="arc"):
    """A broad owl wing from the shoulder: round leading edge, 4 fingered primaries at the tip, a gently scalloped
    trailing edge back to the body (a along the wing, b back towards the trailing side)."""
    L, W = P["wl"], P["ww"]
    sx, sy = J[f"wing_{s}"]
    ang = math.radians(WING_ANG[kind][s == "l"])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx > 0:
        nx, ny = -nx, -ny
    lead = [(-0.05, 0.2), (0.05, -0.12), (0.35, -0.2), (0.7, -0.16)]
    fingers = [(0.98, 0.0), (0.97, 0.3), (0.9, 0.56), (0.78, 0.8)]
    pts = list(lead)
    prev = None
    for f in fingers:
        if prev is not None:
            pts.append(((prev[0] + f[0]) / 2 - 0.1, (prev[1] + f[1]) / 2))
        pts.append(f)
        prev = f
    trail = [(0.62, 0.92), (0.5, 0.86), (0.38, 0.98), (0.24, 0.88), (0.1, 0.9), (-0.02, 0.62)]
    if notch == "cut":
        trail = [(0.6, 0.94), (0.46, 0.84), (0.3, 0.94), (0.12, 0.86), (-0.02, 0.62)]
    pts += trail
    return [[sx + ux * a * L + nx * b * W, sy + uy * a * L + ny * b * W] for a, b in pts]


def bars(P, J, s, kind, w):
    """Light wing bars across the spread wing (stroke-none strips): the owl's barred flight feathers."""
    L, W = P["wl"], P["ww"]
    sx, sy = J[f"wing_{s}"]
    ang = math.radians(WING_ANG[kind][s == "l"])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx > 0:
        nx, ny = -nx, -ny

    def at(a, b):
        return sx + ux * a * L + nx * b * W, sy + uy * a * L + ny * b * W
    out = []
    for a0, b0, a1, b1 in ((0.55, 0.15, 0.48, 0.72), (0.78, 0.08, 0.68, 0.66)):
        x0, y0 = at(a0, b0)
        x1, y1 = at(a1, b1)
        out.append(quad(x0, y0, x1, y1, w, w * 0.7))
    return out


def spread(r, J, P, notch, smooth, bar_w=None):
    """The open / down drawings of both wings (empty tips: the spread blade holds the primaries)."""
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        for kind in ("open", "down"):
            pts = spread_pts(P, J, s, kind, notch)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, 3) if smooth else pts, fill, smooth=smooth)
            if bar_w and s == "r":
                for q in bars(P, J, s, kind, bar_w):
                    r.poly(q, "$wing.light", stroke="none")
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def tuft_pts(P, J, s):
    """A short ear tuft leaning out from the crown."""
    hr, t = P["hr"], P["tuft"]
    ex, ey = J[f"tuft_{s}"]
    out = -1 if s == "l" else 1
    return [[ex - out * hr * 0.32, ey + hr * 0.3], [ex + out * hr * 0.05, ey - t * 0.7], [ex + out * hr * 0.24, ey - t],
            [ex + out * hr * 0.36, ey - t * 0.3], [ex + out * hr * 0.22, ey + hr * 0.36]]


def tail_pts(J, P):
    tx, ty = J["tail_1"]
    k = P["bw"] / 28
    return [[tx + 7 * k, ty - 6], [tx - 9 * k, ty + 1], [tx - 15 * k, ty + 9], [tx - 9 * k, ty + 13],
            [tx + 2 * k, ty + 10], [tx + 9 * k, ty + 5]]


def beak_pts(J, P):
    """A small hooked beak between the eyes, pointing down (a touch to the right: the face is turned that way)."""
    hr = P["hr"]
    bx, by = J["jaw"]
    return [[bx - hr * 0.12, by], [bx + hr * 0.12, by - hr * 0.02], [bx + hr * 0.1, by + hr * 0.2],
            [bx + hr * 0.03, by + hr * 0.38], [bx - hr * 0.06, by + hr * 0.2]]


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$fur")
    r.ellipse(cx + bw * 0.36, cy + bh * 0.16, bw * 0.5, bh * 0.7, "$belly", stroke="none")
    for s in ("l", "r"):
        fill = "$fur.shade" if s == "l" else "$fur"
        part(r, J, f"tuft_{s}").poly(even(tuft_pts(P, J, s), 2.5), fill, smooth=True)
    part(r, J, "head").circle(hx, hy, hr, "$fur")
    for x, y in eyes_at(J, P, 0.4):
        r.circle(x, y + hr * 0.04, hr * 0.42, "$disc", stroke="none")
    e = eyes_at(J, P, 0.4)
    part(r, J, "eye_r")
    for x, y in e:
        r.ellipse(x, y, hr * 0.15, hr * 0.18, "$eye", stroke="none")
        r.circle(x + hr * 0.06, y - hr * 0.07, max(2.5, hr * 0.065), "#ffffff", stroke="none")
    r.draw("closed")
    for x, y in e:
        r.line([[x - hr * 0.18, y], [x, y + hr * 0.1], [x + hr * 0.18, y]], "$eye", 2.8)
    r.draw()
    part(r, J, "jaw").poly(even(beak_pts(J, P), 2), "$beak", smooth=True, stroke="none")
    part(r, J, "tail_1").poly(even(tail_pts(J, P), 2.5), "$wing.shade", smooth=True)
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        part(r, J, f"wing_{s}").poly(even(fold(P, J, s), 3), fill, smooth=True,
                                     **(NONE if s == "r" else {}))
        part(r, J, f"wing_tip_{s}")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        fur = "$belly.shade" if s == "l" else "$belly"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y], [x, -P["leg"] + 1], 6.5, 6, fur)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 1], [x + 1, -4], 4.5, 4.5, fur)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 3, -3.5, 8.5, 3.5, lg)
    spread(r, J, P, "arc", True)


SIMPLE_BODY = [(0.42, -0.96), (0.86, -0.62), (1.0, -0.1), (0.94, 0.45), (0.62, 0.88), (0.12, 1.0), (-0.42, 0.94),
               (-0.82, 0.62), (-1.0, 0.08), (-0.9, -0.52), (-0.42, -0.92)]
SIMPLE_BREAST = [(0.6, -0.72), (0.96, -0.12), (0.92, 0.45), (0.6, 0.86), (0.12, 0.96), (-0.12, 0.6),
                 (0.0, -0.2), (0.25, -0.62)]
SIMPLE_HEAD = [(0.96, -0.4), (1.02, 0.18), (0.76, 0.7), (0.3, 0.96), (-0.3, 0.96), (-0.76, 0.7), (-1.02, 0.18),
               (-0.96, -0.4), (-0.55, -0.86), (0.0, -0.96), (0.55, -0.86)]


def facets(cx, cy, rad, n=8, rot=22.5):
    return [[cx + rad * math.cos(math.radians(rot + 360 * i / n)), cy + rad * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$fur")
    breast = _at(SIMPLE_BREAST, cx, cy, bw, bh)
    r.poly(breast, "$belly", stroke="none")
    _, dark = chord_split(breast, [cx - bw * 0.1, cy + bh * 0.98], [cx + bw * 1.05, cy + bh * 0.2], least=4)
    if dark:
        r.poly(dark, "$belly.shade", stroke="none")
    for s in ("l", "r"):
        fill = "$fur.shade" if s == "l" else "$fur"
        part(r, J, f"tuft_{s}").poly(tuft_pts(P, J, s), fill)
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$fur")
    _, dark = chord_split(head, [hx - hr * 0.4, hy + hr * 1.1], [hx + hr * 1.2, hy + hr * 0.1], least=4)
    if dark:
        r.poly(dark, "$fur.shade", stroke="none")
    e = eyes_at(J, P, 0.4)
    for x, y in e:
        r.poly(facets(x, y + hr * 0.04, hr * 0.44), "$disc", stroke="none")
    part(r, J, "eye_r")
    for x, y in e:
        r.ellipse(x, y, hr * 0.14, hr * 0.17, "$eye", stroke="none")
    r.draw("closed")
    for x, y in e:
        r.line([[x - hr * 0.17, y], [x, y + hr * 0.08], [x + hr * 0.17, y]], "$eye", 2.4, smooth=False)
    r.draw()
    part(r, J, "jaw").poly(beak_pts(J, P), "$beak", stroke="none")
    part(r, J, "tail_1").poly([[p[0], p[1]] for p in tail_pts(J, P)[::2]] + [tail_pts(J, P)[-1]], "$wing.shade")
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        part(r, J, f"wing_{s}").poly(fold(P, J, s, FOLD_SIMPLE), fill, **(NONE if s == "r" else {}))
        part(r, J, f"wing_tip_{s}")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        fur = "$belly.shade" if s == "l" else "$belly"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y, x, -P["leg"] + 2, 13, 11), fur)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 2, x + 1, -4, 10, 9), fur)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 5, 0], [x - 4, -6], [x + 7, -6], [x + 12, 0]], lg)
    spread(r, J, P, "cut", False)


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    fx = J["_fx"]
    body = [[cx + bw * 0.55, cy - bh * 0.92], [cx + bw * 0.92, cy - bh * 0.5], [cx + bw * 1.0, cy + bh * 0.1],
            [cx + bw * 0.86, cy + bh * 0.68], [cx + bw * 0.4, cy + bh * 0.98], [cx - bw * 0.35, cy + bh * 0.96],
            [cx - bw * 0.9, cy + bh * 0.55], [cx - bw * 1.0, cy - bh * 0.1], [cx - bw * 0.72, cy - bh * 0.7],
            [cx - bw * 0.1, cy - bh * 0.98]]
    part(r, J, "hips").poly(even(body, 3), "$fur", smooth=True)
    breast = [[cx + bw * 0.62, cy - bh * 0.8], [cx + bw * 0.94, cy - bh * 0.35], [cx + bw * 0.98, cy + bh * 0.15],
              [cx + bw * 0.84, cy + bh * 0.66], [cx + bw * 0.4, cy + bh * 0.95], [cx - bw * 0.1, cy + bh * 0.9],
              [cx - bw * 0.05, cy + bh * 0.2], [cx + bw * 0.25, cy - bh * 0.55]]
    r.poly(even(breast, 3), "$belly", smooth=True)
    r.poly(crescent(cx + bw * 0.1, cy + bh * 0.05, bw * 0.86, bh * 0.88, 30, 110, bw * 0.2), "$belly.shade",
           stroke="none")
    for i, (sx, sy) in enumerate(((0.55, -0.35), (0.3, -0.05), (0.7, 0.05), (0.45, 0.35), (0.7, 0.45),
                                  (0.2, 0.6))):
        x, y = cx + bw * sx, cy + bh * sy
        r.poly(quad(x, y - 3.5, x - 0.6, y + 3.5, 2.2, 1.2), "$streak", stroke="none")
    for s in ("l", "r"):
        fill = "$fur.shade" if s == "l" else "$fur"
        part(r, J, f"tuft_{s}").poly(even(tuft_pts(P, J, s), 2), fill, smooth=True)
    head = [[hx + hr * 0.95, hy - hr * 0.45], [hx + hr * 1.04, hy + hr * 0.15], [hx + hr * 0.8, hy + hr * 0.7],
            [hx + hr * 0.25, hy + hr * 0.98], [hx - hr * 0.35, hy + hr * 0.94], [hx - hr * 0.85, hy + hr * 0.6],
            [hx - hr * 1.0, hy + hr * 0.05], [hx - hr * 0.85, hy - hr * 0.55], [hx - hr * 0.3, hy - hr * 0.9],
            [hx + hr * 0.4, hy - hr * 0.9]]
    part(r, J, "head").poly(even(head, 2.5), "$fur", smooth=True)
    ey = J["eye_r"][1]
    disc = [[fx, ey - hr * 0.3], [fx + hr * 0.3, ey - hr * 0.52], [fx + hr * 0.68, ey - hr * 0.42],
            [fx + hr * 0.86, ey - hr * 0.02], [fx + hr * 0.7, ey + hr * 0.45], [fx + hr * 0.3, ey + hr * 0.68],
            [fx, ey + hr * 0.62], [fx - hr * 0.3, ey + hr * 0.68], [fx - hr * 0.7, ey + hr * 0.45],
            [fx - hr * 0.86, ey - hr * 0.02], [fx - hr * 0.68, ey - hr * 0.42], [fx - hr * 0.3, ey - hr * 0.52]]
    r.poly(even(disc, 2), "$disc", smooth=True)
    r.poly(even([[fx - hr * 0.08, ey - hr * 0.34], [fx + hr * 0.08, ey - hr * 0.34], [fx + hr * 0.05, ey + hr * 0.1],
                 [fx - hr * 0.05, ey + hr * 0.1]], 1.5), "$fur.light", smooth=True, stroke="none")
    r.ellipse(hx - hr * 0.42, hy - hr * 0.62, hr * 0.3, hr * 0.1, "$fur.light", rotate=-28, stroke="none")
    e = eyes_at(J, P, 0.4)
    part(r, J, "eye_r")
    for x, y in e:
        r.circle(x, y, hr * 0.2, "$iris")
        r.ellipse(x, y, hr * 0.11, hr * 0.12, "$eye", stroke="none")
        r.circle(x + hr * 0.05, y - hr * 0.06, hr * 0.045, "#ffffff", stroke="none")
    r.draw("closed")
    for x, y in e:
        r.line([[x - hr * 0.2, y], [x, y + hr * 0.08], [x + hr * 0.2, y]], "$eye", 1.6)
    r.draw()
    part(r, J, "jaw").poly(even(beak_pts(J, P), 1.5), "$beak", smooth=True)
    part(r, J, "tail_1").poly(even(tail_pts(J, P), 2), "$wing.shade", smooth=True)
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        part(r, J, f"wing_{s}").poly(even(fold(P, J, s), 3), fill, smooth=True)
        if s == "r":
            for a0, a1 in (((-0.1, -0.35), (-0.75, 0.05)), ((-0.05, 0.12), (-0.7, 0.6))):
                x0, y0 = a0[0] * bw, cy + a0[1] * bh
                x1, y1 = a1[0] * bw, cy + a1[1] * bh
                r.poly(quad(x0, y0, x1, y1, 3, 2), "$wing.light", stroke="none")
        part(r, J, f"wing_tip_{s}")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        fur = "$belly.shade" if s == "l" else "$belly"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, -P["leg"] - 10, x, -P["leg"] + 2, 10, 8), 2), fur,
                                          smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(even(quad(x, y - 2, x + 1, -2.5, 7, 6), 1.5), fur, smooth=True)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2 in (x + 8, x + 5, x + 2):
            r.poly(quad(x, -2.5, ex2, -0.6, 2.6, 1.6), lg)
        r.poly(quad(x - 1, -2.5, x - 5, -0.6, 2.4, 1.4), lg)
    spread(r, J, P, "arc", True, bar_w=2.6)


COLOURS = {
    "rounded": {"fur": "#c8823f", "belly": "#fff3dc", "disc": "#fff3dc", "wing": "#9a5a28", "beak": "#f0b040",
                "leg": "#9aa3ad", "eye": "#2b2118", "line": "#5a2e10"},
    "simple": {"fur": "#c8823f", "belly": "#fff3dc", "disc": "#fff3dc", "wing": "#9a5a28", "beak": "#f0b040",
               "leg": "#9aa3ad", "eye": "#2b2118", "line": "#704420"},
    "professional": {"fur": "#975f3c", "belly": "#ecdcbf", "disc": "#f8efdc", "wing": "#7a4a2c",
                     "streak": "#a8724a", "beak": "#c9a46a", "iris": "#e2b843", "leg": "#9b9ea3",
                     "eye": "#262b33", "line": "#4a2a16"},
}
WHITE = {
    "rounded": {"fur": "#f4f4f2", "belly": "#ffffff", "disc": "#ffffff", "wing": "#dde2e8", "line": "#4a4f5a"},
    "simple": {"fur": "#f4f4f2", "belly": "#ffffff", "disc": "#ffffff", "wing": "#dde2e8", "line": "#5d6470"},
    "professional": {"fur": "#f2f2ef", "belly": "#ffffff", "disc": "#ffffff", "wing": "#d6dbe1",
                     "streak": "#b8c0c8", "line": "#4a4f5a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Owl", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "white", colours=WHITE[style])
    r.data["gait"] = "hop"
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "wing_l", "tuft_l", "tuft_r"] + (
        ["wing_r"] if style != "professional" else [])
    r.data["description"] = (f"{style.capitalize()} tawny owl standing upright, body side-on facing right, round "
                             "head turned to the viewer with a pale facial disc, big eyes and ear tufts; flaps and "
                             "flies on broad fingered wings; colour white = snowy owl.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "owl"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"owl-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
