#!/usr/bin/env python3
"""The duck (1F986) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py and items/bat.py. Only the skeleton (part ids, parents, z), joint names and metadata
are shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional contours).

    python scripts/dev/assets/items/duck.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/duck.py --style simple --save  # check, and save when the self-check is clear

Bird template, plan waddling (shared bones with the other waddlers: hips -> neck -> head, jaw = bill, wings with
tips, legs upper -> lower -> foot, tail_1). A mallard drake, side view facing right: boat-shaped pale grey body,
chestnut breast, green head and neck on a white ring, long flat yellow bill, grey-brown folded wing with a blue
speculum, a short up-tilted tail with a dark curl, short orange legs on webbed feet. Wings "open" (upstroke) /
"down" (downstroke) for flap / fly. States standing / floating (legs tucked, body settled onto the water line).
Colour variant hen = mottled brown all over with an orange-brown bill.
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

from outis_anim import Rig, chord_split, crescent, even, in_px  # noqa: E402

META = dict(id="duck", name="duck", emoji="1F986", group="animals_nature", subgroup="animal-bird",
            tags=["duck", "bird", "animal", "mallard", "waterfowl", "pond"], kind="creature", template="bird",
            plan="waddling", drawn="side", main="body", tier=1, size_cm={"h": 30, "w": 40})

SKELETON = {
    "hips": (None, 0), "neck": ("hips", -2), "head": ("neck", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
LEGS = ["leg_upper_l", "leg_lower_l", "foot_l", "leg_upper_r", "leg_lower_r", "foot_r"]
PROPS = {
    "rounded": {"leg": 13, "bw": 46, "bh": 25, "hr": 23, "nk": 20, "bill": 21, "tail": 20, "far": 7, "hip": -0.2},
    "simple": {"leg": 14, "bw": 49, "bh": 23, "hr": 20, "nk": 24, "bill": 21, "tail": 20, "far": 7, "hip": -0.2},
    "professional": {"leg": 15, "bw": 57, "bh": 21, "hr": 15, "nk": 28, "bill": 21, "tail": 22, "far": 6,
                     "hip": -0.45},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr = P["leg"], P["bw"], P["bh"], P["hr"]
    cy = -(leg + bh)
    hc = (bw * 0.6, cy - bh - P["nk"])
    J = {"hips": (0, cy), "_c": (0, cy), "_hc": hc,
         "neck": (bw * 0.55, cy - bh * 0.45), "head": (hc[0] - hr * 0.1, hc[1] + hr * 0.75),
         "eye_r": (hc[0] + hr * 0.3, hc[1] - hr * 0.2), "jaw": (hc[0] + hr * 0.78, hc[1] + hr * 0.18),
         "tail_1": (-bw * 0.8, cy - bh * 0.2)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.12 + dx, cy - bh * 0.55)
        J[f"wing_tip_{s}"] = (-bw * 0.5 + dx, cy - bh * 0.15)
        lx = -bw * 0.02 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"_thigh_{s}"] = (lx, cy + bh * 0.6)
        J[f"leg_lower_{s}"] = (lx + 1, -leg + 3)
        J[f"foot_{s}"] = (lx + 2, -3)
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


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


def bill_pts(P, J, k=1.0):
    """The long flat bill from the face: straight-ish top, rounded spatula tip, lower edge back to the gape."""
    hx, hy = J["_hc"]
    hr, b = P["hr"], P["bill"]
    x0 = hx + hr * 0.62
    return [[x0, hy - hr * 0.12], [x0 + b * 0.5, hy + hr * 0.02], [x0 + b * 0.92, hy + hr * 0.14],
            [x0 + b * 1.0, hy + hr * 0.3], [x0 + b * 0.88, hy + hr * 0.44], [x0 + b * 0.4, hy + hr * 0.46 * k],
            [x0 - 1, hy + hr * 0.5]]


def tail_pts(P, J):
    """The short tail: a wedge out of the rump, tilted up to a point (the drake's raised tail)."""
    tx, ty = J["tail_1"]
    t, bh = P["tail"], P["bh"]
    return [[tx + 10, ty - bh * 0.5], [tx - t * 0.5, ty - bh * 0.72], [tx - t, ty - bh * 0.95],
            [tx - t * 0.82, ty - bh * 0.4], [tx - t * 0.35, ty + bh * 0.2], [tx + 10, ty + bh * 0.4]]


def curl_pts(P, J):
    """The dark curled tip feathers, kept inside the tail's point."""
    tx, ty = J["tail_1"]
    t, bh = P["tail"], P["bh"]
    return [[tx - t * 0.55, ty - bh * 0.68], [tx - t * 0.9, ty - bh * 0.86], [tx - t * 0.8, ty - bh * 0.5]]


def spread_wing(P, J, s, kind, notch="cut"):
    """A spread wing from the shoulder: kind "open" = raised above the back (upstroke), "down" = swept below the
    body (downstroke). A long pointed blade (ducks have narrow fast wings), notched primaries on the trailing edge."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians({"open": -122 if far else -136, "down": 104 if far else 112}[kind])
    if notch == "scallop" and kind == "open":
        ang = math.radians(-152 if far else -126)
    ln, wd = bw * (1.25 if notch == "scallop" else 1.4), bh * 0.95
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    lead = 1 if kind == "open" else -1
    if nx * lead < 0:
        lead = -lead
    rows = [(-0.08, 0.28), (0.25, 0.48), (0.62, 0.34), (0.92, 0.1), (1.0, -0.05)]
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
    """The open / down drawings of both wings, empty tips while spread (the spread blade holds them)."""
    for s, fill in (("l", "$wing.shade"), ("r", "$wing")):
        for kind in ("open", "down"):
            pts = spread_wing(P, J, s, kind, notch)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, 3) if smooth else pts, fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def far_wing(r, J, P, pts, smooth):
    """The far wing: a blade hidden inside the body outline at rest (it shows when flap / fly lift the wings)."""
    part(r, J, "wing_l").poly(pts, "$wing.shade", smooth=smooth)
    part(r, J, "wing_tip_l")


def tuck(r):
    """Empty "tucked" drawings on the legs (the floating state)."""
    for pid in LEGS:
        _sel(r, pid).draw("tucked").draw()


def states(r, P):
    """standing = as drawn; floating = legs tucked, the body settled down onto the water line (lowest point y 0)."""
    tuck(r)
    r.state("standing", {"hips": {"y": 0}, **{pid: {"swap": "plain"} for pid in LEGS}})
    r.state("floating", {"hips": {"y": in_px(P["leg"])}, **{pid: {"swap": "tucked"} for pid in LEGS}})


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$body")
    r.ellipse(cx + bw * 0.54, cy + bh * 0.0, bw * 0.4, bh * 0.78, "$breast", stroke="none")
    nx, ny = J["neck"]
    part(r, J, "neck").capsule([nx, ny + bh * 0.3], [hx - hr * 0.1, hy + hr * 0.2], hr * 0.55, hr * 0.5, "$head")
    r.capsule([nx - hr * 0.05, ny - bh * 0.15], [nx + hr * 0.1, ny - bh * 0.45], hr * 0.5, hr * 0.5, "$ring",
              stroke="none")
    part(r, J, "head").circle(hx, hy, hr, "$head")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.15, hr * 0.19, "$eye", stroke="none")
    r.circle(ex + hr * 0.06, ey - hr * 0.08, max(2.5, hr * 0.07), "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.12], [ex + hr * 0.18, ey]], "$eye", 2.8)
    r.draw()
    part(r, J, "jaw").poly(even(bill_pts(P, J), 2.5), "$bill", smooth=True)
    part(r, J, "tail_1").poly(even(tail_pts(P, J), 2.5), "$ring", smooth=True)
    r.poly(even(curl_pts(P, J), 2), "$line", smooth=True, stroke="none")
    far_wing(r, J, P, even([[bw * 0.4, cy - bh * 0.6], [-bw * 0.2, cy - bh * 0.78], [-bw * 0.85, cy - bh * 0.45],
                            [-bw * 0.3, cy - bh * 0.3], [bw * 0.3, cy - bh * 0.4]], 3), True)
    wing = [[bw * 0.48, cy - bh * 0.42], [bw * 0.1, cy - bh * 0.72], [-bw * 0.5, cy - bh * 0.62],
            [-bw * 0.98, cy - bh * 0.42], [-bw * 0.55, cy + bh * 0.05], [0, cy + bh * 0.22],
            [bw * 0.4, cy + bh * 0.02]]
    part(r, J, "wing_r").poly(even(wing, 3), "$wing", smooth=True, stroke="none")
    r.ellipse(-bw * 0.42, cy - bh * 0.1, bw * 0.2, bh * 0.15, "$spec", rotate=-8, stroke="none")
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y - 6], [x, -P["leg"] + 4], 7, 6,
                                            "$body.shade" if s == "l" else "$body")
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 2], [x + 1, -5], 4.2, 3.8, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 5, -4, 10, 4, lg)
    spread(r, J, P, "scallop", True)


SIMPLE_BODY = [(0.98, -0.3), (0.72, -0.82), (0.1, -0.92), (-0.62, -0.78), (-1.0, -0.5), (-0.9, 0.1),
               (-0.5, 0.78), (0.2, 0.98), (0.8, 0.6)]
SIMPLE_BREAST = [(0.98, -0.3), (0.72, -0.82), (0.36, -0.78), (0.2, -0.1), (0.3, 0.9), (0.8, 0.6)]
SIMPLE_HEAD = [(0.95, -0.2), (0.62, -0.82), (-0.05, -1.0), (-0.72, -0.7), (-0.98, 0.0), (-0.6, 0.78),
               (0.2, 0.95), (0.9, 0.5)]
SIMPLE_WING = [(0.46, -0.44), (0.12, -0.74), (-0.5, -0.66), (-1.04, -0.5), (-0.6, 0.06), (0.0, 0.24),
               (0.4, 0.04)]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$body")
    r.poly(_at(SIMPLE_BREAST, cx, cy, bw, bh), "$breast", stroke="none")
    _, dark = chord_split(body, [cx - bw * 0.7, cy + bh * 1.0], [cx + bw * 1.05, cy + bh * 0.25], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    nx, ny = J["neck"]
    w = hr * 1.0
    part(r, J, "neck").poly(quad(nx, ny + bh * 0.3, hx - hr * 0.1, hy + hr * 0.2, w * 1.1, w), "$head")
    r.poly(quad(nx - 1, ny - bh * 0.12, nx + 1, ny - bh * 0.5, w * 1.12, w * 1.12), "$ring", stroke="none")
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$head")
    _, dark = chord_split(head, [hx - hr * 0.7, hy + hr * 1.0], [hx + hr * 1.1, hy + hr * 0.15], least=4)
    if dark:
        r.poly(dark, "$head.shade", stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    hx0 = hx + hr * 0.62
    b = P["bill"]
    part(r, J, "jaw").poly([[hx0, hy - hr * 0.12], [hx0 + b * 0.9, hy + hr * 0.08], [hx0 + b, hy + hr * 0.26],
                            [hx0 + b * 0.86, hy + hr * 0.46], [hx0 - 1, hy + hr * 0.5]], "$bill")
    part(r, J, "tail_1").poly(tail_pts(P, J), "$ring")
    r.poly(curl_pts(P, J), "$line", stroke="none")
    far_wing(r, J, P, [[bw * 0.4, cy - bh * 0.6], [-bw * 0.2, cy - bh * 0.78], [-bw * 0.85, cy - bh * 0.45],
                       [-bw * 0.3, cy - bh * 0.3], [bw * 0.3, cy - bh * 0.4]], False)
    part(r, J, "wing_r").poly(_at(SIMPLE_WING, cx, cy, bw, bh), "$wing", stroke="none")
    r.poly(_at([(-0.3, -0.12), (-0.62, -0.18), (-0.6, 0.02), (-0.32, 0.1)], cx, cy, bw, bh), "$spec", stroke="none")
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y - 7, x, -P["leg"] + 4, 13, 10),
                                          "$body.shade" if s == "l" else "$body")
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x + 1, -3, 7, 6), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 5, 0], [x - 3, -6], [x + 4, -7], [x + 16, -2], [x + 17, 0]], lg)
    spread(r, J, P, "cut", False)


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    body = [[cx + bw * 0.98, cy - bh * 0.1], [cx + bw * 0.8, cy - bh * 0.72], [cx + bw * 0.3, cy - bh * 0.95],
            [cx - bw * 0.4, cy - bh * 0.88], [cx - bw * 0.92, cy - bh * 0.55], [cx - bw * 0.98, cy - bh * 0.05],
            [cx - bw * 0.6, cy + bh * 0.7], [cx + bw * 0.05, cy + bh * 0.98], [cx + bw * 0.72, cy + bh * 0.72]]
    part(r, J, "hips").poly(even(body, 3), "$body", smooth=True)
    breast = [[cx + bw * 0.98, cy - bh * 0.1], [cx + bw * 0.8, cy - bh * 0.72], [cx + bw * 0.5, cy - bh * 0.9],
              [cx + bw * 0.32, cy - bh * 0.2], [cx + bw * 0.38, cy + bh * 0.82], [cx + bw * 0.72, cy + bh * 0.72]]
    r.poly(even(breast, 3), "$breast", smooth=True)
    r.poly(crescent(cx, cy, bw * 0.95, bh * 0.92, 40, 140, bh * 0.3), "$body.shade", stroke="none")
    nx, ny = J["neck"]
    neck = [[nx - hr * 0.6, ny + bh * 0.3], [hx - hr * 0.75, hy + hr * 0.3], [hx + hr * 0.4, hy + hr * 0.4],
            [nx + hr * 0.75, ny - bh * 0.4], [nx + hr * 0.9, ny + bh * 0.3]]
    part(r, J, "neck").poly(even(neck, 2.5), "$head", smooth=True)
    r.poly(quad(nx - 1, ny - bh * 0.2, nx + 1, ny - bh * 0.42, hr * 1.5, hr * 1.4), "$ring", stroke="none")
    head = [[hx + hr * 0.95, hy - hr * 0.1], [hx + hr * 0.6, hy - hr * 0.82], [hx - hr * 0.15, hy - hr],
            [hx - hr * 0.85, hy - hr * 0.6], [hx - hr * 1.0, hy + hr * 0.1], [hx - hr * 0.6, hy + hr * 0.78],
            [hx + hr * 0.3, hy + hr * 0.85], [hx + hr * 0.9, hy + hr * 0.5]]
    part(r, J, "head").poly(even(head, 2.5), "$head", smooth=True)
    r.ellipse(hx - hr * 0.3, hy - hr * 0.55, hr * 0.38, hr * 0.13, "$head.light", rotate=-24, stroke="none")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.14, hr * 0.17, "$eye", stroke="none")
    r.circle(ex + hr * 0.04, ey - hr * 0.05, 1.0, "#ffffff", stroke="none")
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 1.8)
    r.draw()
    part(r, J, "jaw").poly(even(bill_pts(P, J, 0.95), 2), "$bill", smooth=True)
    part(r, J, "tail_1").poly(even(tail_pts(P, J), 2), "$ring", smooth=True)
    r.poly(even(curl_pts(P, J), 1.5), "$line", smooth=True, stroke="none")
    far_wing(r, J, P, even([[bw * 0.4, cy - bh * 0.6], [-bw * 0.2, cy - bh * 0.78], [-bw * 0.85, cy - bh * 0.45],
                            [-bw * 0.3, cy - bh * 0.3], [bw * 0.3, cy - bh * 0.4]], 3), True)
    wing = [[bw * 0.48, cy - bh * 0.5], [bw * 0.1, cy - bh * 0.82], [-bw * 0.5, cy - bh * 0.72],
            [-bw * 1.04, cy - bh * 0.5], [-bw * 0.7, cy - bh * 0.2], [-bw * 0.62, cy - bh * 0.05],
            [-bw * 0.3, cy + bh * 0.12], [bw * 0.1, cy + bh * 0.18], [bw * 0.42, cy - bh * 0.02]]
    part(r, J, "wing_r").poly(even(wing, 2.5), "$wing", smooth=True)
    r.poly(even([[-bw * 0.18, cy - bh * 0.18], [-bw * 0.58, cy - bh * 0.3], [-bw * 0.6, cy - bh * 0.1],
                 [-bw * 0.22, cy + bh * 0.04]], 2), "$spec", smooth=True)
    r.poly(quad(-bw * 0.16, cy + bh * 0.06, -bw * 0.6, cy - bh * 0.06, 2.2, 1.6), "#ffffff", stroke="none")
    part(r, J, "wing_tip_r")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"_thigh_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, y - 6, x + 1, -P["leg"] + 4, 10, 6), 2),
                                          "$body.shade" if s == "l" else "$body", smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x + 1, -2.5, 4, 3.2), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly(even([[x - 4, 0], [x - 2, -3.5], [x + 3, -4.5], [x + 14, -1.5], [x + 15, 0]],
                                          1.5), lg, smooth=True)
    spread(r, J, P, "cut", True)


COLOURS = {
    "rounded": {"body": "#c8cdd4", "breast": "#c9703a", "head": "#2fb05a", "ring": "#ffffff", "wing": "#9c8f82",
                "spec": "#3d8bff", "bill": "#ffd23f", "leg": "#ff9a2e",
                "eye": "#2b2118", "line": "#2a3038"},
    "simple": {"body": "#c8cdd4", "breast": "#b8683a", "head": "#3aa45a", "ring": "#ffffff", "wing": "#9c8f82",
               "spec": "#3d8bff", "bill": "#ffd23f", "leg": "#ff9a2e",
               "eye": "#2b2118", "line": "#4a4f5a"},
    "professional": {"body": "#c4cad1", "breast": "#975f3c", "head": "#2e7d4f", "ring": "#ffffff",
                     "wing": "#8f8579", "spec": "#3a5fc4", "bill": "#e2b843",
                     "leg": "#d9843a", "eye": "#262b33", "line": "#3a3f47"},
}
HEN = {
    "rounded": {"body": "#c9965e", "breast": "#b07a48", "head": "#a8743f", "ring": "#a8743f", "wing": "#8a5e3a",
                "bill": "#ff9a2e", "line": "#4a2a12"},
    "simple": {"body": "#c9965e", "breast": "#b07a48", "head": "#a8743f", "ring": "#a8743f", "wing": "#8a5e3a",
               "bill": "#ff9a2e", "line": "#6a3c1c"},
    "professional": {"body": "#b88a5c", "breast": "#9a6a42", "head": "#946a44", "ring": "#946a44",
                     "wing": "#7a5434", "bill": "#d9843a", "line": "#4a2e18"},
}
SIZE_W = {"rounded": {"w": 34}, "simple": {"w": 35}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Duck", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **dict(META, size_cm={**META["size_cm"], **SIZE_W.get(style, {})}))
    DRAW[style](r, J, P)
    states(r, P)
    r.variant("colour", "hen", colours=HEN[style])
    r.data["merge_outline"] = ["neck", "leg_upper_r", "leg_upper_l", "wing_l", "wing_r"]
    r.data["description"] = (f"{style.capitalize()} mallard drake, side view facing right: green head, white neck "
                             "ring, chestnut breast, grey body, yellow bill, orange webbed feet; waddles, flaps and "
                             "flies; states standing / floating; colour hen.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "duck"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"duck-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
