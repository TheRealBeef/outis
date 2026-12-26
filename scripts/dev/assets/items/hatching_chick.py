#!/usr/bin/env python3
"""The hatching chick (1F423) in every style (rounded, simple, professional) from ONE shared structure (asset
prompt, Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P) +
build(style), as items/baby_chick.py. Only the skeleton (part ids, parents, z), joint names and metadata are
shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional
real-ratio contours).

    python scripts/dev/assets/items/hatching_chick.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/hatching_chick.py --style simple --save  # check, and save when clear

Bird template, plan waddling (a chick: the chicken's bones and gaits): a yellow chick sitting in the lower half of
its cracked eggshell, head and wing stubs over the jagged rim, little orange feet under the shell (so it waddles
in it). The shell is its own part ("shell", on the hips, in front of the body and head). States: "out" (rest:
head up over the rim) and "hiding" (the head ducks into the shell to peek over the rim, wings tucked away).
Side view only (the template's view), facing right; y down, ground at y 0, x 0 under the body; _r = near side
(z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent, even, fillet, in_px, spline  # noqa: E402

META = dict(id="hatching_chick", name="hatching chick", emoji="1F423", group="animals_nature",
            subgroup="animal-bird", tags=["chick", "hatching chick", "hatchling", "egg", "eggshell", "bird",
                                          "animal", "spring", "easter", "farm", "birth", "new"],
            kind="creature", template="bird", plan="waddling", drawn="side", main="body", tier=2,
            size_cm={"h": 8, "w": 6})

SKELETON = {
    "hips": (None, 0, "hips"), "neck": ("hips", 5, "neck"), "head": ("neck", 6, "head"),
    "eye_r": ("head", 9, "eye_r"), "jaw": ("head", 8, "jaw"),
    "tail_1": ("hips", -6, "tail_1"),
    "wing_l": ("hips", -8, "wing_l"), "wing_tip_l": ("wing_l", -9, "wing_tip_l"),
    "shell": ("hips", 10, None),
    "wing_r": ("hips", 12, "wing_r"), "wing_tip_r": ("wing_r", 11, "wing_tip_r"),
    "leg_upper_l": ("hips", -14, "leg_upper_l"), "leg_lower_l": ("leg_upper_l", -13, "leg_lower_l"),
    "foot_l": ("leg_lower_l", -12, "foot_l"),
    "leg_upper_r": ("hips", 2, "leg_upper_r"), "leg_lower_r": ("leg_upper_r", 3, "leg_lower_r"),
    "foot_r": ("leg_lower_r", 4, "foot_r"),
}
PROPS = {
    "rounded": {"leg": 13, "sw": 44, "sd": 42, "tooth": 9, "n": 4, "hr": 26, "br": 34, "beak": 10, "far": 6,
                "duck": 0.55},
    "simple": {"leg": 13, "sw": 43, "sd": 42, "tooth": 9, "n": 5, "hr": 24, "br": 33, "beak": 11, "far": 6,
               "duck": 0.55},
    "professional": {"leg": 15, "sw": 40, "sd": 46, "tooth": 7, "n": 7, "hr": 18.5, "br": 30, "beak": 9, "far": 5,
                     "duck": 0.45},
}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, sw, sd, hr = P["leg"], P["sw"], P["sd"], P["hr"]
    rim = -(leg + sd)
    cy = rim + P["br"] * 0.15
    hc = (sw * 0.18, rim - hr * 0.72)
    J = {"hips": (0, cy), "_c": (0, cy), "_rim": rim, "_hc": hc, "neck": (sw * 0.12, rim - hr * 0.05),
         "head": (sw * 0.12, rim - hr * 0.05),
         "eye_r": (hc[0] + hr * 0.42, hc[1] - hr * 0.1), "jaw": (hc[0] + hr * 0.86, hc[1] + hr * 0.1),
         "tail_1": (-sw * 0.62, rim - 2), "shell": (0, rim + sd * 0.4)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (-sw * 0.05 + dx, rim - hr * 0.08)
        J[f"wing_tip_{s}"] = (-sw * 0.5 + dx, rim + 4)
        lx = sw * 0.1 + dx
        J[f"leg_upper_{s}"] = (lx, cy + P["br"] * 0.5)
        J[f"leg_lower_{s}"] = (lx, -leg - 2)
        J[f"foot_{s}"] = (lx + 1, -2)
    return J


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    j = J[pid]
    return r.part(pid, [round(j[0], 2), round(j[1], 2)], parent=parent, std=std, z=z)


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


def shell_pts(P, J, teeth=True, steps=24, wobble=(1.0, 0.6)):
    """The lower eggshell: a bowl (the egg's wide end) from the left rim round the bottom to the right rim, then
    the cracked rim back across as n teeth (heights alternate by wobble). Returns the closed outline."""
    sw, sd, rim = P["sw"], P["sd"], J["_rim"]
    out = []
    for i in range(steps + 1):
        a = math.radians(186 - 192 * i / steps)
        out.append([round(sw * math.cos(a) * (1 + 0.05 * math.sin(a)), 2), round(rim + sd * math.sin(a), 2)])
    if teeth:
        x0, x1 = out[-1][0], out[0][0]
        y0, y1 = out[-1][1], out[0][1]
        n = P["n"]
        for k in range(1, 2 * n):
            t = k / (2 * n)
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t
            if k % 2:
                y -= P["tooth"] * wobble[(k // 2) % 2]
            out.append([round(x, 2), round(y, 2)])
    return out


def spread_pts(P, J, s, kind, lobes="soft"):
    """A stubby chick wing spread from the shoulder: a short blade, round leading edge, 3 feather lobes on the
    trailing edge (soft = round scallops, cut = straight notches)."""
    sw, hr = P["sw"], P["hr"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians({"open": -108 if far else -120, "down": 150 if far else 158}[kind])
    ln, wd = sw * 0.72, hr * 0.55
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx > 0:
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


def spread(r, J, P, lobes, smooth, fills=("$body.shade", "$body")):
    """open / down drawings of both wings (empty tips while spread) and the empty "tucked" drawing (hiding)."""
    for s, fill in (("l", fills[0]), ("r", fills[1])):
        for kind in ("open", "down"):
            pts = spread_pts(P, J, s, kind, lobes)
            _sel(r, f"wing_{s}").draw(kind).poly(even(pts, 2.5) if smooth else pts, fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
        _sel(r, f"wing_{s}").draw("tucked")
    r.draw()


def states(r, P):
    """out (rest: head over the rim, wings on it) / hiding (head ducked in to peek over the rim, wings tucked)."""
    dy = in_px(P["hr"] * P["duck"])
    r.state("out", {"neck": {"y": in_px(0)}, "wing_r": {"swap": "plain"}, "wing_l": {"swap": "plain"}})
    r.state("hiding", {"neck": {"y": dy}, "wing_r": {"swap": "tucked"}, "wing_l": {"swap": "tucked"}})


def draw_rounded(r, J, P):
    sw, sd, hr, b, br = P["sw"], P["sd"], P["hr"], P["beak"], P["br"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    rim = J["_rim"]
    part(r, J, "hips").ellipse(cx, cy, br * 1.05, br, "$body")
    part(r, J, "neck")
    part(r, J, "head").circle(hx, hy, hr, "$body")
    r.poly(even(_tuft(hx - hr * 0.1, hy - hr * 0.92, hr, "soft"), 2), "$body", smooth=True)
    ex, ey = J["eye_r"]
    erx, ery = hr * 0.14, hr * 0.18
    part(r, J, "eye_r").ellipse(ex, ey, erx, ery, "$eye", **NONE)
    r.circle(ex + erx * 0.35, ey - ery * 0.4, max(1.6, erx * 0.42), "#ffffff", **NONE)
    r.draw("closed").line([[ex - erx * 1.3, ey], [ex, ey + ery * 0.55], [ex + erx * 1.3, ey]], "$eye", 2.6)
    r.draw()
    jx, jy = J["jaw"]
    part(r, J, "jaw").poly(even([[jx - 2, jy - hr * 0.2], [jx + b * 0.55, jy - hr * 0.12], [jx + b, jy + hr * 0.02],
                                 [jx + b * 0.5, jy + hr * 0.16], [jx - 2, jy + hr * 0.22]], 1.5), "$beak", smooth=True)
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly(even([[tx + 8, ty + 6], [tx - 2, ty - 7], [tx - 9, ty - 9], [tx - 7, ty - 1],
                                    [tx - 2, ty + 8]], 2), "$body.shade", smooth=True)
    shell = even(fillet(shell_pts(P, J), 3.5), 2.5)
    part(r, J, "shell").poly(shell, "$shell", smooth=True)
    r.poly(crescent(0, rim, sw - 4, sd - 4, 5, 95, sd * 0.3), "$shell.shade", **NONE)
    for s, fill in (("l", "$body.shade"), ("r", "$body")):
        wx, wy = J[f"wing_{s}"]
        leaf = [[wx + 7, wy + hr * 0.04], [wx + 1, wy - hr * 0.16], [wx - sw * 0.28, wy - hr * 0.1],
                [wx - sw * 0.62, wy + hr * 0.22], [wx - sw * 0.3, wy + hr * 0.4], [wx + 2, wy + hr * 0.32]]
        part(r, J, f"wing_{s}").poly(even(spline(leaf, 6), 2), fill, smooth=True)
        part(r, J, f"wing_tip_{s}")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y], [x, -P["leg"] - 4], 5, 4.5, lg)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 2], [x, -3], 3.2, 3, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 3, -3.2, 7.5, 3.2, lg)
    spread(r, J, P, "soft", True, fills=("$body.shade", "$body"))


def _tuft(hx, top, hr, kind):
    """The crown fluff: little spikes (soft = round lobes, sharp = card points, wisp = one curl pair)."""
    if kind == "wisp":
        return [[hx - hr * 0.3, top + hr * 0.18], [hx - hr * 0.36, top - hr * 0.2], [hx - hr * 0.12, top - hr * 0.02],
                [hx - hr * 0.02, top - hr * 0.34], [hx + hr * 0.12, top - hr * 0.02], [hx + hr * 0.32, top - hr * 0.16],
                [hx + hr * 0.24, top + hr * 0.18]]
    return [[hx - hr * 0.34, top + hr * 0.2], [hx - hr * 0.46, top - hr * 0.22], [hx - hr * 0.18, top - hr * 0.02],
            [hx - hr * 0.04, top - hr * 0.36], [hx + hr * 0.1, top - hr * 0.02], [hx + hr * 0.36, top - hr * 0.2],
            [hx + hr * 0.28, top + hr * 0.2]]


S_HEAD = [(1.0, 0.04), (0.76, -0.62), (0.2, -0.97), (-0.46, -0.88), (-0.92, -0.4), (-0.96, 0.26), (-0.56, 0.82),
          (0.14, 0.98), (0.78, 0.62)]
S_BODY = [(1.0, -0.1), (0.7, -0.75), (0.0, -1.0), (-0.7, -0.75), (-1.0, -0.1), (-0.7, 0.7), (0.0, 1.0),
          (0.7, 0.7)]


def _chord(r, pts, a, b, fill):
    _, dark = chord_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, fill, **NONE)


def draw_simple(r, J, P):
    sw, sd, hr, b, br = P["sw"], P["sd"], P["hr"], P["beak"], P["br"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    rim = J["_rim"]
    part(r, J, "hips").poly(_at(S_BODY, cx, cy, br * 1.05, br), "$body")
    part(r, J, "neck")
    head = _at(S_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$body")
    r.poly(_tuft(hx - hr * 0.1, hy - hr * 0.9, hr, "sharp"), "$body")
    _chord(r, head, [hx - hr * 0.5, hy + hr * 1.05], [hx + hr * 1.1, hy + hr * 0.1], "$body.shade")
    ex, ey = J["eye_r"]
    erx, ery = hr * 0.13, hr * 0.17
    part(r, J, "eye_r").ellipse(ex, ey, erx, ery, "$eye", **NONE)
    r.draw("closed").line([[ex - erx * 1.3, ey], [ex, ey + ery * 0.5], [ex + erx * 1.3, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    jx, jy = J["jaw"]
    part(r, J, "jaw").poly([[jx - 2, jy - hr * 0.2], [jx + b, jy + hr * 0.02], [jx - 2, jy + hr * 0.22]], "$beak")
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly([[tx + 8, ty + 6], [tx - 9, ty - 10], [tx - 5, ty + 4]], "$body.shade")
    shell = shell_pts(P, J, steps=8, wobble=(1.0, 0.7))
    part(r, J, "shell").poly(shell, "$shell")
    _chord(r, shell, [sw * 0.05, rim + sd * 1.08], [sw * 1.08, rim - 2], "$shell.shade")
    for s in ("l", "r"):
        wx, wy = J[f"wing_{s}"]
        shard = [[wx + 5, wy - 3], [wx - sw * 0.24, wy - hr * 0.16], [wx - sw * 0.56, wy + hr * 0.14],
                 [wx - sw * 0.4, wy + hr * 0.26], [wx - sw * 0.46, wy + hr * 0.42], [wx - sw * 0.16, wy + hr * 0.46],
                 [wx + 5, wy + hr * 0.24]]
        fill = "$wing.shade" if s == "l" else "$wing"
        part(r, J, f"wing_{s}").poly(shard, fill)
        part(r, J, f"wing_tip_{s}")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y, x, -P["leg"] - 4, 9, 7), lg)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x, -3, 6, 5), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 5, 0], [x - 4, -5.5], [x + 7, -5.5], [x + 12, 0]], lg)
    spread(r, J, P, "cut", False, fills=("$wing.shade", "$wing"))


def draw_professional(r, J, P):
    sw, sd, hr, b, br = P["sw"], P["sd"], P["hr"], P["beak"], P["br"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    rim = J["_rim"]
    body = [[cx + br, cy - br * 0.3], [cx + br * 0.7, cy + br * 0.7], [cx, cy + br], [cx - br * 0.75, cy + br * 0.7],
            [cx - br, cy - br * 0.2], [cx - br * 0.6, cy - br * 0.8], [cx + br * 0.2, cy - br * 0.95],
            [cx + br * 0.75, cy - br * 0.75]]
    part(r, J, "hips").poly(spline(body), "$body")
    part(r, J, "neck")
    head = [[hx + hr * 0.98, hy + hr * 0.05], [hx + hr * 0.78, hy - hr * 0.62], [hx + hr * 0.15, hy - hr * 0.98],
            [hx - hr * 0.6, hy - hr * 0.8], [hx - hr * 0.98, hy - hr * 0.12], [hx - hr * 0.8, hy + hr * 0.62],
            [hx - hr * 0.05, hy + hr * 1.0], [hx + hr * 0.7, hy + hr * 0.72]]
    part(r, J, "head").poly(spline(head), "$body")
    r.poly(spline(_tuft(hx - hr * 0.15, hy - hr * 0.92, hr, "wisp")), "$body")
    r.poly(crescent(hx, hy, hr * 0.94, hr * 0.94, 30, 130, hr * 0.2), "$body.shade", **NONE)
    r.ellipse(hx - hr * 0.3, hy - hr * 0.5, hr * 0.36, hr * 0.13, "$body.light", rotate=-28, **NONE)
    ex, ey = J["eye_r"]
    erx, ery = hr * 0.12, hr * 0.15
    part(r, J, "eye_r").ellipse(ex, ey, erx, ery, "$eye", **NONE)
    r.circle(ex + erx * 0.3, ey - ery * 0.38, max(1.0, erx * 0.38), "#ffffff", **NONE)
    r.draw("closed").line([[ex - erx * 1.3, ey], [ex, ey + ery * 0.5], [ex + erx * 1.3, ey]], "$eye", 1.6)
    r.draw()
    jx, jy = J["jaw"]
    part(r, J, "jaw").poly([[jx - 2, jy - hr * 0.18], [jx + b * 0.6, jy - hr * 0.11], [jx + b, jy + hr * 0.02],
                            [jx + b * 0.5, jy + hr * 0.12], [jx - 2, jy + hr * 0.2]], "$beak")
    tx, ty = J["tail_1"]
    part(r, J, "tail_1").poly(spline([[tx + 8, ty + 5], [tx - 1, ty - 6], [tx - 7, ty - 8], [tx - 5, ty - 1],
                                      [tx - 1, ty + 6]], 4), "$body.shade")
    shell = shell_pts(P, J, steps=28, wobble=(1.0, 0.5))
    part(r, J, "shell").poly(shell, "$shell")
    r.poly(crescent(0, rim, sw - 2, sd - 2, 15, 85, sd * 0.2), "$shell.shade", **NONE)
    r.ellipse(-sw * 0.6, rim + sd * 0.35, sw * 0.08, sd * 0.24, "#ffffff", rotate=18, **NONE)
    for s in ("l", "r"):
        wx, wy = J[f"wing_{s}"]
        wing = [[wx + 4, wy - 3], [wx - sw * 0.24, wy - hr * 0.16], [wx - sw * 0.5, wy + hr * 0.14],
                [wx - sw * 0.58, wy + hr * 0.44], [wx - sw * 0.44, wy + hr * 0.4], [wx - sw * 0.38, wy + hr * 0.56],
                [wx - sw * 0.24, wy + hr * 0.5], [wx - sw * 0.14, wy + hr * 0.6], [wx + 1, wy + hr * 0.4],
                [wx + 5, wy + hr * 0.14]]
        fill = "$wing.shade" if s == "l" else "$wing"
        part(r, J, f"wing_{s}").poly(spline(wing, 4), fill)
        part(r, J, f"wing_tip_{s}")
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y, x, -P["leg"] - 4, 6, 4.5), lg)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x, -2, 3.8, 3.0), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        for ex2, ey2 in ((x + 10, -0.4), (x + 7, 0), (x + 4, 0), (x - 5, 0)):
            r.poly(quad(x, -2, ex2, ey2 - 0.6, 2.4, 1.4), lg)
    spread(r, J, P, "soft", True, fills=("$wing.shade", "$wing"))


COLOURS = {
    "rounded": {"body": "#ffd23f", "shell": "#fff3dc", "beak": "#ff7a2e", "leg": "#ff9a2e", "eye": "#2b2118",
                "line": "#5a3e08"},
    "simple": {"body": "#ffd23f", "shell": "#fff3dc", "wing": "#f0b040", "beak": "#ff9a2e", "leg": "#ff9a2e",
               "eye": "#2b2118", "line": "#93700c"},
    "professional": {"body": "#ecc747", "shell": "#f8efdc", "wing": "#d9ad35", "beak": "#d9843a", "leg": "#d9843a",
                     "eye": "#262b33", "line": "#5c4a14"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
MERGE = {"rounded": ["leg_upper_r", "leg_upper_l", "wing_l"],
         "simple": ["leg_upper_r", "leg_upper_l", "wing_l"],
         "professional": ["leg_upper_r", "leg_upper_l", "wing_l"]}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Hatching chick", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    states(r, P)
    r.data["gait"] = "walk"
    r.data["merge_outline"] = list(MERGE[style])
    r.data["description"] = (f"{style.capitalize()} hatching chick, side view facing right: a fluffy yellow chick "
                             "sitting in the lower half of its cracked white eggshell, big head with a crown tuft "
                             "and small orange beak over the jagged rim, stubby wings that flap, little orange feet "
                             "under the shell (it waddles in it). States: out (rest), hiding (ducks into the shell "
                             "and peeks over the rim).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "hatching_chick"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"hatching_chick-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
