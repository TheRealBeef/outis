#!/usr/bin/env python3
"""The peacock (1F99A) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/rooster.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared;
every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional contours).

    python scripts/dev/assets/items/peacock.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/peacock.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan waddling (a ground fowl like the rooster: walks, no hops). An Indian peacock, side view facing
right: royal-blue head, neck and breast, a small fan crest (own part on the head), white face patch round the eye,
buff-brown folded wing, and the signature: a long green train behind, raised a little and spread into a narrow fan with rows of eye-spots.
Wings "open" (upstroke) / "down" (downstroke) spread from the shoulder for flap / fly. State display = the train
raised as the big eye-spotted fan behind the body (tail_1 swap fan); state call = neck up, beak open. Colour
variant white = a white peafowl.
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

META = dict(id="peacock", name="peacock", emoji="1F99A", group="animals_nature", subgroup="animal-bird",
            tags=["peacock", "peafowl", "bird", "animal", "train", "display", "zoo", "garden"], kind="creature",
            template="bird", plan="waddling", drawn="side", main="body", tier=2, size_cm={"h": 100, "w": 175},
            aliases=["peafowl", "peacock bird"])

SKELETON = {
    "hips": (None, 0), "neck": ("hips", 4), "head": ("neck", 6), "crest": ("head", 5),
    "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
STD = {k for k in SKELETON if k != "crest"}
PROPS = {
    "rounded": {"leg": 24, "bw": 34, "bh": 24, "hr": 22, "nk": 20, "tl": 150, "lift": 7, "fan": 92, "beak": 10,
                "far": 7, "hip": -0.4},
    "simple": {"leg": 27, "bw": 34, "bh": 23, "hr": 20, "nk": 24, "tl": 156, "lift": 6, "fan": 96, "beak": 11,
               "far": 7, "hip": -0.4},
    "professional": {"leg": 36, "bw": 38, "bh": 21, "hr": 17, "nk": 34, "tl": 176, "lift": 5, "fan": 108,
                     "beak": 10, "far": 6, "hip": -0.5},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr, nk = P["leg"], P["bw"], P["bh"], P["hr"], P["nk"]
    cy = -(leg + bh)
    hc = (bw * 0.72, cy - bh * 0.8 - nk)
    J = {"hips": (0, cy), "_c": (0, cy), "_hc": hc,
         "neck": (bw * 0.55, cy - bh * 0.5),
         "head": (hc[0] - hr * 0.1, hc[1] + hr * 0.75),
         "eye_r": (hc[0] + hr * 0.28, hc[1] - hr * 0.1),
         "jaw": (hc[0] + hr * 0.8, hc[1] + hr * 0.08),
         "crest": (hc[0] - hr * 0.05, hc[1] - hr * 0.85),
         "tail_1": (-bw * 0.72, cy - bh * 0.35)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.2 + dx, cy - bh * 0.42)
        J[f"wing_tip_{s}"] = (-bw * 0.4 + dx, cy + bh * 0.1)
        lx = bw * 0.04 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"_thigh_{s}"] = (lx, cy + bh * 0.3)
        J[f"leg_lower_{s}"] = (lx + 1, -leg + 3)
        J[f"foot_{s}"] = (lx + 2, -3)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    j = J[pid]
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


def train_at(P, J, unit):
    """Train outline from unit points (x share of tl back from the root, y share of the drop to the tip height:
    0 = the root, 1 = the tip just above the ground)."""
    tx, ty = J["tail_1"]
    drop = -ty - P["lift"]
    return [[tx - x * P["tl"], ty + y * drop] for x, y in unit]


REST_HI = 174
REST_LO = 214
REST_SIDE = 0.6
REST_PEAK = 0.4


def rest_lo(P, J):
    return REST_LO


def rest_pt(P, J, ang, k=1.0):
    tx, ty = J["tail_1"]
    a = math.radians(ang)
    return [tx + math.cos(a) * P["tl"] * k, ty - math.sin(a) * P["tl"] * k]


def _ground_k(P, J, ang):
    """The longest a feather at ``ang`` can be and stay above the ground (share of tl)."""
    drop = -J["tail_1"][1] - P["lift"]
    down = math.sin(math.radians(ang - 180))
    return 9.0 if down <= 0 else drop / (P["tl"] * down)


def rest_len(t, P=None, J=None):
    """Feather length across the spray (t 0 = upper edge, 1 = lower edge), share of tl: longest at REST_PEAK, the
    lower ones resting just above the ground."""
    u = t / REST_PEAK if t <= REST_PEAK else (1 - t) / (1 - REST_PEAK)
    k = REST_SIDE + (1 - REST_SIDE) * (1 - math.cos(math.pi * u)) / 2
    if P is not None:
        k = min(k, 0.97 * _ground_k(P, J, REST_HI + (REST_LO - REST_HI) * t))
    return k


def rest_train(P, J, edge, lobes):
    """Rest train outline: root, upper edge, scalloped (round / zigzag / fine) end, lower edge back."""
    lo = rest_lo(P, J)
    side = min(REST_SIDE, rest_len(0.0, P, J), rest_len(1.0, P, J)) * 0.97
    pts = [rest_pt(P, J, REST_HI + 6, 0.05)] + [rest_pt(P, J, REST_HI + 2 * (1 - k / side), k)
                                                 for k in (side * 0.4, side * 0.75)]
    for i in range(lobes):
        t0, t1 = i / lobes, (i + 1) / lobes
        if edge == "zigzag":
            tm = (t0 + t1) / 2
            pts += [rest_pt(P, J, REST_HI + (lo - REST_HI) * t0, rest_len(t0, P, J) * 0.95),
                    rest_pt(P, J, REST_HI + (lo - REST_HI) * tm, rest_len(tm, P, J))]
        else:
            for j in range(5):
                t = t0 + (t1 - t0) * j / 4
                pts.append(rest_pt(P, J, REST_HI + (lo - REST_HI) * t,
                                   rest_len(t, P, J) * (0.96 + 0.04 * math.sin(math.pi * j / 4))))
    pts.append(rest_pt(P, J, lo, rest_len(1.0, P, J) * 0.95))
    pts += [rest_pt(P, J, lo - 3 * (1 - k / side), k) for k in (side * 0.75, side * 0.4)]
    pts.append(rest_pt(P, J, lo - 8, 0.05))
    return pts


def rest_spots(P, J, rows):
    """[(x, y, size, angle)] eye-spots on the rest train: rows = [(k, count)], each row across the feathers long
    enough to carry it."""
    lo = rest_lo(P, J)
    out = []
    for k, n in rows:
        ts = [i / 200 for i in range(201) if rest_len(i / 200, P, J) >= k + 0.1]
        if not ts:
            continue
        a0, a1 = REST_HI + (lo - REST_HI) * ts[0], REST_HI + (lo - REST_HI) * ts[-1]
        for i in range(n):
            ang = a0 + (a1 - a0) * (i + 0.5) / n
            x, y = rest_pt(P, J, ang, k)
            out.append((x, y, P["tl"] * k * math.radians(a1 - a0 + 6) / n * 0.32, ang))
    return out


TRAIN_SPOTS = [(0.3, 0.27, 0.15), (0.52, 0.42, 0.14), (0.72, 0.62, 0.12), (0.9, 0.84, 0.1)]


def fan_pt(P, J, ang, k=1.0):
    """A point of the display fan: angle in degrees (180 = straight back, 90 = straight up), k = share of radius.
    The fan is a little narrower than tall (seen turned a little from the side)."""
    tx, ty = J["tail_1"]
    a = math.radians(ang)
    return [tx - 4 + math.cos(a) * P["fan"] * 0.92 * k, ty + 2 - math.sin(a) * P["fan"] * k]


FAN_FROM, FAN_TO = 58, 196


def fan_spots(rows):
    """Eye-spot positions on the fan: rows = [(k, count)] -> [(angle, k)]."""
    out = []
    for k, n in rows:
        for i in range(n):
            out.append((FAN_FROM + 10 + (FAN_TO - FAN_FROM - 20) * (i + 0.5) / n, k))
    return out


def far_wing_pts(P, J):
    """The far wing as a blade inside the body outline: hidden at rest, it rises above the back in fly / flap."""
    bw, bh = P["bw"], P["bh"]
    cy, dx = J["_c"][1], -P["far"]
    pts = [[0.42, -0.55], [0.12, -0.68], [-0.3, -0.6], [-0.6, -0.3], [-0.5, -0.2], [-0.3, -0.24], [-0.1, -0.16],
           [0.1, -0.2], [0.3, -0.34]]
    return [[x * bw + dx, cy + y * bh] for x, y in pts]


def spread_wing(P, J, s, kind, notch):
    """A spread wing from the shoulder: open = raised above the back (upstroke), down = swept below (downstroke).
    notch: "scallop" (round lobes, rounded), "cut" (straight V notches, simple), "fine" (feather notches, pro)."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians({"open": -122 if far else -134, "down": 100 if far else 110}[kind])
    if notch == "scallop" and kind == "open":
        ang = math.radians(-150 if far else -126)
    ln, wd = bw * (1.35 if kind == "open" else 1.3), bh * 1.05
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    lead = 1 if kind == "open" else -1
    if nx * lead < 0:
        lead = -lead
    rows = [(-0.08, 0.28), (0.25, 0.5), (0.62, 0.38), (0.92, 0.12), (1.0, -0.05)]
    if notch == "scallop":
        trail = []
        for a0, a1, depth in ((0.96, 0.64, 0.4), (0.64, 0.36, 0.34), (0.36, 0.08, 0.28)):
            for i in range(1, 9):
                t = i / 8
                a = a0 + (a1 - a0) * t
                base = -0.14 - 0.16 * (0.96 - a) / 0.88
                trail.append((a, base - depth * math.sin(math.pi * t)))
    else:
        trail = [(0.86, -0.3), (0.76, -0.14), (0.64, -0.4), (0.52, -0.2), (0.38, -0.44), (0.24, -0.24),
                 (0.06, -0.36)]
    return [[sx + ux * a * ln + nx * b * wd * lead, sy + uy * a * ln + ny * b * wd * lead] for a, b in rows + trail]


def spread(r, J, P, notch, smooth):
    """The open / down drawings of both wings, empty tips while spread (the blade holds the primaries)."""
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        for kind in ("open", "down"):
            pts = spread_wing(P, J, s, kind, notch)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, 3) if smooth else pts, fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def neck_pts(P, J):
    """The slender blue neck from the breast up under the head (back edge, then front edge)."""
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cy = J["_c"][1]
    hx, hy = J["_hc"]
    return [[bw * 0.12, cy - bh * 0.55], [hx - hr * 0.62, hy + hr * 0.55], [hx - hr * 0.2, hy + hr * 0.2],
            [hx + hr * 0.42, hy + hr * 0.62], [bw * 0.92, cy - bh * 0.32], [bw * 0.98, cy + bh * 0.1],
            [bw * 0.5, cy + bh * 0.1]]


def beak_pts(P, J, k=0.22):
    hx, hy = J["_hc"]
    hr, b = P["hr"], P["beak"]
    x0 = hx + hr * 0.8
    return [[x0 - 1, hy - hr * k], [x0 + b * 0.6, hy - hr * 0.08], [x0 + b, hy + hr * 0.08],
            [x0 + b * 0.4, hy + hr * 0.18], [x0 - 1, hy + hr * k]]


ROUNDED_TRAIN = [(-0.04, -0.3), (0.2, -0.24), (0.45, -0.08), (0.68, 0.16), (0.86, 0.46), (0.98, 0.8), (1.02, 0.96),
                 (0.96, 1.0), (0.8, 0.96), (0.6, 0.84), (0.4, 0.68), (0.2, 0.54), (0.04, 0.44), (-0.04, 0.3)]


def _rounded_fan(r, P, J):
    pts = []
    n = 7
    for i in range(n):
        a0 = FAN_FROM + (FAN_TO - FAN_FROM) * i / n
        a1 = FAN_FROM + (FAN_TO - FAN_FROM) * (i + 1) / n
        for j in range(7):
            t = j / 6
            pts.append(fan_pt(P, J, a0 + (a1 - a0) * t, 0.92 + 0.08 * math.sin(math.pi * t)))
    pts.append(fan_pt(P, J, FAN_TO, 0.18))
    pts.append(fan_pt(P, J, FAN_FROM, 0.18))
    r.poly(even(pts, 3), "$tail", smooth=True)
    for ang, k in fan_spots([(0.78, 6), (0.5, 4)]):
        x, y = fan_pt(P, J, ang, k)
        s = P["fan"] * (0.085 if k > 0.6 else 0.07)
        r.ellipse(x, y, s, s * 1.2, "$ring", rotate=90 - ang, stroke="none")
        r.ellipse(x, y + s * 0.15, s * 0.55, s * 0.62, "$spot", rotate=90 - ang, stroke="none")


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$body", rotate=-10)
    r.ellipse(cx + bw * 0.52, cy - bh * 0.25, bw * 0.46, bh * 0.66, "$body", rotate=-24)
    part(r, J, "neck").poly(even(neck_pts(P, J), 3), "$body", smooth=True)
    part(r, J, "head").circle(hx, hy, hr, "$body")
    ex, ey = J["eye_r"]
    r.ellipse(ex - hr * 0.3, ey + hr * 0.3, hr * 0.32, hr * 0.14, "$face", rotate=18, stroke="none")
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.15, hr * 0.19, "$eye", stroke="none")
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(3.0, hr * 0.07), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.12], [ex + hr * 0.18, ey]], "$eye", 3.0)
    r.draw()
    crest = [[hx - hr * 0.34, hy - hr * 0.7]]
    for dx, dy, k in ((-0.42, -1.28, 0.22), (0.02, -1.42, 0.24), (0.44, -1.24, 0.22)):
        crest += [[hx + hr * (dx + k * math.cos(math.radians(a))), hy + hr * (dy - k * math.sin(math.radians(a)))]
                  for a in range(200, -21, -20)]
    crest.append([hx + hr * 0.3, hy - hr * 0.7])
    part(r, J, "crest").poly(even(crest, 2.5), "$tail", smooth=True)
    r.poly(even([[hx - hr * 0.26, hy - hr * 0.72], [hx - hr * 0.3, hy - hr * 1.08], [hx + hr * 0.02, hy - hr * 1.16],
                 [hx + hr * 0.3, hy - hr * 1.06], [hx + hr * 0.22, hy - hr * 0.72]], 2.5), "$body", smooth=True,
           stroke="none")
    part(r, J, "jaw").poly(even(beak_pts(P, J), 2.5), "$horn", smooth=True)
    part(r, J, "tail_1").poly(even(rest_train(P, J, "round", 5), 3), "$tail", smooth=True)
    for x, y, sz, ang in rest_spots(P, J, [(0.78, 2), (0.52, 3)]):
        r.ellipse(x, y, sz * 1.25, sz, "$ring", rotate=180 - ang, stroke="none")
        r.ellipse(x - sz * 0.15, y, sz * 0.7, sz * 0.55, "$spot", rotate=180 - ang, stroke="none")
    r.draw("fan")
    _rounded_fan(r, P, J)
    r.draw()
    part(r, J, "wing_l").poly(even(far_wing_pts(P, J), 3), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(even(_at([(0.42, -0.4), (0.2, -0.56), (-0.2, -0.5), (-0.6, -0.26), (-0.82, 0.08),
                                        (-0.46, 0.34), (0.04, 0.38), (0.36, 0.14)], cx, cy, bw, bh), 3),
                              "$wing", smooth=True, stroke="none")
    r.poly(even(_at([(-0.3, 0.06), (-0.82, 0.08), (-0.46, 0.34), (-0.1, 0.36)], cx, cy, bw, bh), 2.5),
           "$wing.shade", smooth=True, stroke="none")
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$horn.shade" if s == "l" else "$horn"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y], [x + 1, -P["leg"] + 6], 9, 7, bd)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 4], [x + 1, -4], 4.4, 4, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 4, -4, 10, 4, lg)
    spread(r, J, P, "scallop", True)


SIMPLE_BODY = [(1.0, -0.5), (0.9, 0.2), (0.5, 0.76), (0.0, 0.98), (-0.5, 0.82), (-0.88, 0.36), (-0.98, -0.1),
               (-0.78, -0.56), (-0.3, -0.8), (0.3, -0.86), (0.72, -0.84)]
SIMPLE_HEAD = [(0.98, -0.1), (0.62, -0.78), (-0.1, -0.98), (-0.78, -0.62), (-0.98, 0.12), (-0.5, 0.88),
               (0.52, 0.86), (0.98, 0.3)]
SIMPLE_TRAIN = [(-0.04, -0.3), (0.3, -0.2), (0.62, 0.1), (0.86, 0.48), (1.02, 0.96), (0.9, 0.92), (0.86, 1.0),
                (0.72, 0.9), (0.66, 0.96), (0.5, 0.8), (0.2, 0.56), (-0.04, 0.32)]


def _simple_fan(r, P, J):
    pts = [fan_pt(P, J, FAN_FROM, 0.2)]
    n = 7
    for i in range(n + 1):
        a = FAN_FROM + (FAN_TO - FAN_FROM) * i / n
        pts.append(fan_pt(P, J, a, 0.92 if 0 < i < n else 0.86))
        if i < n:
            pts.append(fan_pt(P, J, a + (FAN_TO - FAN_FROM) / n / 2, 1.0))
    pts.append(fan_pt(P, J, FAN_TO, 0.2))
    r.poly(pts, "$tail")
    tx, ty = J["tail_1"]
    _, dark = chord_split(pts, [tx - P["fan"] * 1.2, ty - P["fan"] * 0.2], [tx + P["fan"] * 0.6, ty + 4], least=4)
    if dark:
        r.poly(dark, "$tail.shade", stroke="none")
    for ang, k in fan_spots([(0.78, 6), (0.5, 4)]):
        x, y = fan_pt(P, J, ang, k)
        s = P["fan"] * (0.085 if k > 0.6 else 0.07)
        r.poly(_diamond(x, y, s, ang), "$ring", stroke="none")
        r.poly(_diamond(x, y + s * 0.1, s * 0.55, ang), "$spot", stroke="none")


def _diamond(x, y, s, ang):
    """A faceted eye-spot: a six-cornered drop pointing out along the fan ray (simple's facets)."""
    a = math.radians(ang)
    ux, uy = math.cos(a), -math.sin(a)
    nx, ny = -uy, ux
    pts = [(1.3, 0), (0.5, 0.85), (-0.6, 0.8), (-1.0, 0), (-0.6, -0.8), (0.5, -0.85)]
    return [[x + (ux * p + nx * q) * s, y + (uy * p + ny * q) * s] for p, q in pts]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$body")
    _, dark = chord_split(body, [cx - bw * 0.7, cy + bh * 1.0], [cx + bw * 1.0, cy + bh * 0.1], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    part(r, J, "neck").poly(neck_pts(P, J), "$body")
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$body")
    _, dark = chord_split(head, [hx - hr * 0.8, hy + hr * 1.0], [hx + hr * 1.1, hy + hr * 0.2], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    ex, ey = J["eye_r"]
    r.poly([[ex - hr * 0.7, ey + hr * 0.04], [ex - hr * 0.16, ey + hr * 0.2], [ex - hr * 0.06, ey + hr * 0.48],
            [ex - hr * 0.6, ey + hr * 0.36]], "$face", stroke="none")
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.16, hr * 0.19, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 3.0,
                          smooth=False)
    r.draw()
    crest = [(-0.34, -0.72), (-0.62, -1.18)]
    for dx, dy in ((-0.46, -1.32), (0.0, -1.46), (0.46, -1.28)):
        crest += [(dx + x, dy + y) for x, y in ((-0.2, 0.0), (-0.12, -0.18), (0.12, -0.18), (0.2, 0.0))]
    crest += [(0.62, -1.14), (0.3, -0.72)]
    part(r, J, "crest").poly(_at(crest, hx, hy, hr, hr), "$tail")
    r.poly(_at([(-0.26, -0.74), (-0.36, -1.12), (0.0, -1.26), (0.36, -1.1), (0.24, -0.74)], hx, hy, hr, hr), "$body",
           stroke="none")
    part(r, J, "jaw").poly(beak_pts(P, J), "$horn")
    train = rest_train(P, J, "zigzag", 6)
    part(r, J, "tail_1").poly(train, "$tail")
    lo = rest_lo(P, J)
    _, dark = chord_split(train, rest_pt(P, J, (REST_HI + lo) / 2 + 4, 1.1), rest_pt(P, J, lo - 2, 0.02),
                          least=4)
    if dark:
        r.poly(dark, "$tail.shade", stroke="none")
    for x, y, sz, ang in rest_spots(P, J, [(0.78, 2), (0.52, 3)]):
        r.poly(_diamond(x, y, sz * 1.2, 360 - ang), "$ring", stroke="none")
        r.poly(_diamond(x, y, sz * 0.65, 360 - ang), "$spot", stroke="none")
    r.draw("fan")
    _simple_fan(r, P, J)
    r.draw()
    part(r, J, "wing_l").poly(far_wing_pts(P, J), "$wing.shade")
    part(r, J, "wing_tip_l")
    part(r, J, "wing_r").poly(_at([(0.42, -0.42), (0.2, -0.58), (-0.24, -0.5), (-0.84, -0.06), (-0.56, 0.1),
                                   (-0.66, 0.24), (-0.2, 0.34), (0.2, 0.36), (0.42, 0.1)], cx, cy, bw, bh),
                              "$wing", stroke="none")
    r.poly(_at([(-0.84, -0.06), (-0.56, 0.1), (-0.66, 0.24), (-0.2, 0.34), (-0.3, 0.06)], cx, cy, bw, bh),
           "$wing.shade", stroke="none")
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$horn.shade" if s == "l" else "$horn"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y, x + 1, -P["leg"] + 5, 16, 10), bd)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 4, x + 1, -3, 7, 6), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 7, 0], [x - 5, -5], [x + 6, -6], [x + 15, 0]], lg)
    spread(r, J, P, "cut", False)


PRO_TRAIN = [(-0.04, -0.3), (0.2, -0.24), (0.44, -0.08), (0.66, 0.16), (0.84, 0.46), (0.95, 0.74), (1.02, 0.94),
             (0.98, 0.9), (0.97, 1.0), (0.9, 0.93), (0.86, 1.0), (0.8, 0.92), (0.72, 0.94), (0.58, 0.84),
             (0.4, 0.7), (0.2, 0.56), (0.04, 0.44), (-0.04, 0.3)]


def _pro_fan(r, P, J):
    pts = [fan_pt(P, J, FAN_FROM, 0.2)]
    n = 11
    for i in range(n):
        a0 = FAN_FROM + (FAN_TO - FAN_FROM) * i / n
        a1 = FAN_FROM + (FAN_TO - FAN_FROM) * (i + 1) / n
        for j in range(5):
            t = j / 4
            pts.append(fan_pt(P, J, a0 + (a1 - a0) * t, 0.95 + 0.05 * math.sin(math.pi * t)))
    pts.append(fan_pt(P, J, FAN_TO, 0.2))
    r.poly(even(pts, 2.5), "$tail", smooth=True)
    tx, ty = J["tail_1"]
    r.poly(even([fan_pt(P, J, a, 0.92) for a in range(150, FAN_TO + 1, 6)]
                + [fan_pt(P, J, a, 0.3) for a in range(FAN_TO, 149, -6)], 2.5), "$tail.shade", smooth=True,
           stroke="none")
    for ang, k in fan_spots([(0.84, 9), (0.62, 7), (0.4, 4)]):
        x, y = fan_pt(P, J, ang, k)
        s = P["fan"] * (0.062 if k > 0.7 else 0.055 if k > 0.5 else 0.045)
        r.ellipse(x, y, s * 1.15, s * 1.3, "$ring", rotate=90 - ang, stroke="none")
        r.ellipse(x, y, s * 0.6, s * 0.7, "$spot", rotate=90 - ang, stroke="none")


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = [[cx + bw * 0.98, cy - bh * 0.6], [cx + bw * 0.92, cy + bh * 0.15], [cx + bw * 0.6, cy + bh * 0.72],
            [cx + bw * 0.1, cy + bh * 1.0], [cx - bw * 0.45, cy + bh * 0.86], [cx - bw * 0.84, cy + bh * 0.4],
            [cx - bw * 0.98, cy - bh * 0.12], [cx - bw * 0.78, cy - bh * 0.6], [cx - bw * 0.2, cy - bh * 0.84],
            [cx + bw * 0.45, cy - bh * 0.9]]
    part(r, J, "hips").poly(even(body, 3), "$body", smooth=True)
    r.poly(crescent(cx + bw * 0.02, cy + bh * 0.0, bw * 0.88, bh * 0.86, 25, 150, bh * 0.32), "$body.shade",
           smooth=True, stroke="none")
    part(r, J, "neck").poly(even(neck_pts(P, J), 2), "$body", smooth=True)
    r.ellipse(bw * 0.72, cy - bh * 0.62 - P["nk"] * 0.3, bw * 0.06, P["nk"] * 0.22, "$body.light", rotate=18,
              stroke="none")
    head = [[hx + hr * 0.96, hy - hr * 0.2], [hx + hr * 0.6, hy - hr * 0.82], [hx - hr * 0.2, hy - hr * 0.96],
            [hx - hr * 0.86, hy - hr * 0.5], [hx - hr * 0.92, hy + hr * 0.3], [hx - hr * 0.4, hy + hr * 0.86],
            [hx + hr * 0.5, hy + hr * 0.82], [hx + hr * 0.95, hy + hr * 0.35]]
    part(r, J, "head").poly(even(head, 2.5), "$body", smooth=True)
    r.poly(even(_at([(-0.5, -0.24), (0.0, -0.42), (0.5, -0.44), (0.1, -0.28), (-0.4, -0.08)], hx, hy, hr, hr), 1.6),
           "$face", smooth=True, stroke="none")
    r.poly(even(_at([(-0.42, 0.12), (-0.02, 0.12), (0.3, 0.06), (0.04, 0.32), (-0.36, 0.3)], hx, hy, hr, hr), 1.6),
           "$face", smooth=True, stroke="none")
    r.ellipse(hx - hr * 0.4, hy - hr * 0.55, hr * 0.32, hr * 0.12, "$body.light", rotate=-30, stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.14, hr * 0.17, "$eye", stroke="none")
    r.circle(ex + hr * 0.04, ey - hr * 0.05, max(1.7, hr * 0.06), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.15, ey], [ex, ey + hr * 0.07], [ex + hr * 0.15, ey]], "$eye", 1.6)
    r.draw()
    part(r, J, "crest")
    for dx, tip in ((-0.4, (-1.0, -1.66)), (-0.1, (-0.32, -1.92)), (0.2, (0.42, -1.78))):
        bx, by = hx + hr * dx, hy - hr * 0.8
        tx2, ty2 = hx + hr * tip[0], hy + hr * tip[1]
        r.poly(quad(bx, by, tx2, ty2 + hr * 0.12, 3.4, 3.2), "$body")
        r.ellipse(tx2, ty2, hr * 0.16, hr * 0.21, "$tail", rotate=math.degrees(math.atan2(tx2 - bx, by - ty2)))
    part(r, J, "jaw").poly(even(beak_pts(P, J, 0.2), 1.6), "$horn", smooth=True)
    train = rest_train(P, J, "round", 9)
    part(r, J, "tail_1").poly(even(train, 2.5), "$tail", smooth=True)
    lo = rest_lo(P, J)
    mid = (REST_HI + lo) / 2
    shade = [rest_pt(P, J, REST_HI + (lo - REST_HI) * t, rest_len(t, P, J) * 0.86) for t in (0.55, 0.7, 0.85, 0.97)]
    r.poly(even([rest_pt(P, J, mid + 3, 0.12)] + shade + [rest_pt(P, J, lo - 7, 0.12)], 2), "$tail.shade",
           smooth=True, stroke="none")
    r.poly(even([rest_pt(P, J, REST_HI + 3, k) for k in (0.1, 0.35, 0.6)] + [rest_pt(P, J, REST_HI + 5, 0.35)], 2),
           "$tail.light", smooth=True, stroke="none")
    for x, y, sz, ang in rest_spots(P, J, [(0.84, 3), (0.64, 4), (0.44, 3)]):
        r.ellipse(x, y, sz * 1.25, sz, "$ring", rotate=180 - ang, stroke="none")
        r.ellipse(x - sz * 0.12, y, sz * 0.66, sz * 0.52, "$spot", rotate=180 - ang, stroke="none")
    r.draw("fan")
    _pro_fan(r, P, J)
    r.draw()
    part(r, J, "wing_l").poly(even(far_wing_pts(P, J), 2.5), "$wing.shade", smooth=True)
    part(r, J, "wing_tip_l")
    wing = [[0.46, -0.4], [0.32, -0.6], [0.0, -0.62], [-0.4, -0.46], [-0.76, -0.18], [-0.96, 0.08], [-0.7, 0.08],
            [-0.68, 0.18], [-0.46, 0.16], [-0.38, 0.28], [-0.14, 0.26], [-0.04, 0.34], [0.22, 0.3], [0.42, 0.1]]
    part(r, J, "wing_r").poly(even(_at(wing, cx, cy, bw, bh), 2.5), "$wing", smooth=True)
    r.poly(even(_at([(-0.4, 0.0), (-0.96, 0.08), (-0.7, 0.08), (-0.68, 0.18), (-0.46, 0.16), (-0.38, 0.28),
                     (-0.14, 0.26), (-0.2, 0.06)], cx, cy, bw, bh), 1.6), "$wing.shade", smooth=True,
           stroke="none")
    r.ellipse(cx + bw * 0.06, cy - bh * 0.46, bw * 0.2, bh * 0.1, "$wing.light", rotate=-8, stroke="none")
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$horn.shade" if s == "l" else "$horn"
        bd = "$body.shade" if s == "l" else "$body"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, y, x + 1, -P["leg"] + 5, 14, 8), 2), bd, smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 4, x + 1, -2.5, 4.5, 3.5), lg)
        r.poly([[x - 1.5, -12], [x - 6, -13], [x - 1.5, -9]], lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2, ey2 in ((x + 15, -0.3), (x + 11, 0), (x + 6, 0), (x - 8, -0.3)):
            r.poly(quad(x + 1, -2, ex2, ey2 - 0.6, 2.6, 1.4), lg)
    spread(r, J, P, "fine", True)


COLOURS = {
    "rounded": {"body": "#3d8bff", "face": "#ffffff", "wing": "#c98a4b", "tail": "#3fb56a", "ring": "#f0b040",
                "spot": "#2a4fc8", "horn": "#9aa3ad", "eye": "#2b2118", "line": "#143468"},
    "simple": {"body": "#3d8bff", "face": "#ffffff", "wing": "#c98a4b", "tail": "#3fb56a", "ring": "#ffd23f",
               "spot": "#2a4fc8", "horn": "#9aa3ad", "eye": "#2b2118", "line": "#1f4f99"},
    "professional": {"body": "#2f62b0", "face": "#ffffff", "wing": "#cf9f6e", "tail": "#3e8f5e", "ring": "#e2b843",
                     "spot": "#2c4c7c", "horn": "#9b9ea3", "eye": "#262b33", "line": "#142a4c"},
}
WHITE = {
    "rounded": {"body": "#fbf8f2", "wing": "#ece6da", "tail": "#f2eee6", "ring": "#e6dfd2", "spot": "#d8d0c2",
                "line": "#6a5a48"},
    "simple": {"body": "#fbf8f2", "wing": "#ece6da", "tail": "#f2eee6", "ring": "#e6dfd2", "spot": "#d8d0c2",
               "line": "#7a6a56"},
    "professional": {"body": "#f6f3ee", "wing": "#e6e1d8", "tail": "#ece8e0", "ring": "#e2dbcf", "spot": "#d4ccbe",
                     "line": "#6a5e50"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Peacock", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "white", colours=WHITE[style])
    r.data["gait"] = "walk"
    merge = ["leg_upper_r", "leg_upper_l", "wing_l", "neck"]
    if style != "professional":
        merge.append("wing_r")
    r.data["merge_outline"] = merge
    r.data["description"] = (f"{style.capitalize()} peacock, side view facing right: royal-blue head, neck and "
                             "breast, small fan crest, white face patch, buff-brown wing, long green train with "
                             "eye-spots, raised a little and spread behind; walks, flaps, fans the train (state display), calls "
                             "(state call); colour white = a white peafowl.")
    return r


def build(style: str) -> Rig:
    import _faces
    r = _faces.add(_build_body(style), style)
    r.state("rest", {"tail_1": {"swap": "plain"}, "neck": {"rotate": 0}, "head": {"rotate": 0},
                     "jaw": {"swap": "plain"}})
    r.state("display", {"tail_1": {"swap": "fan"}, "neck": {"rotate": -4}, "head": {"rotate": -6},
                        "jaw": {"swap": "plain"}})
    r.state("call", {"tail_1": {"swap": "plain"}, "neck": {"rotate": -12}, "head": {"rotate": -24},
                     "jaw": {"swap": "open"}})
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "peacock"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"peacock-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
