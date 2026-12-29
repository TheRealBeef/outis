#!/usr/bin/env python3
""""motorized_wheelchair" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: battery and motor shroud, seat post and pan, caster fork, footrest hanger) + wheel_1
  (drive wheel) + wheel_2 (front caster) + back (backrest and headrest, hinged at the seat's rear) + seat (the
  cushion: a rider attaches here) + armrest (post, pad, control box) + stick (the joystick, pivot at its base) +
  footplate (hinged on the hanger), the same in every style;
- ``PROPS``: each style's proportions; ``draw_<style>(r, J, P)``: that style's own shapes, side and front view;
- ``build(style)``: skeleton + drawing + metadata + views + states (off, on = lamp lit, forward = lamp lit and the
  joystick pushed, reclined, footplate_up) + colour variants.

    python scripts/dev/assets/items/motorized_wheelchair.py --out <folder>          # check sheets
    python scripts/dev/assets/items/motorized_wheelchair.py --out <folder> --save

Drawn side facing right. Real size: 118 cm to the top of the headrest, 112 cm long, 66 cm wide.
Rig coords: y down, ground at y 0; light from the top left.
"""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, chord_split, clip, fillet, soft, spline  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

META = dict(id="motorized_wheelchair", name="motorized wheelchair", emoji="1F9BC", group="travel_places",
            subgroup="transport-ground", tags=["motorized wheelchair", "power wheelchair", "electric wheelchair",
                                               "wheelchair", "powerchair", "accessibility", "disability", "mobility",
                                               "joystick", "vehicle"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 118, "w": 112, "d": 66}, drawn="side",
            main="body", tier=2, aliases=["power wheelchair", "electric wheelchair", "powerchair",
                                          "motorised wheelchair"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", 3, "wheel_1"), "wheel_2": ("body", 2, "wheel_2"),
            "back": ("body", 1, None), "seat": ("body", 4, None), "armrest": ("body", 6, None),
            "stick": ("armrest", 5, None), "footplate": ("body", 1, None)}

# R1 / a1 drive wheel, R2 / a2 caster, st seat top, sh cushion depth, s0 / s1 cushion ends, bl back length,
# bw back thickness, ah armrest top, pw / ph headrest, fx footplate hinge x, W front width
PROPS = {
    "rounded": {"R1": 27, "a1": -24, "R2": 17, "a2": 42, "st": 88, "sh": 19, "s0": -36, "s1": 40, "bl": 52,
                "bw": 20, "ah": 119, "pw": 18, "ph": 24, "fx": 62, "W": 100},
    "simple": {"R1": 25, "a1": -24, "R2": 15, "a2": 43, "st": 86, "sh": 17, "s0": -36, "s1": 40, "bl": 53,
               "bw": 17, "ah": 115, "pw": 15, "ph": 22, "fx": 63, "W": 94},
    "professional": {"R1": 23, "a1": -24, "R2": 13, "a2": 43, "st": 83, "sh": 13, "s0": -36, "s1": 38, "bl": 57,
                     "bw": 13, "ah": 111, "pw": 11, "ph": 19, "fx": 62, "W": 88},
}
LEAN = -13.0
RECLINE = -28.0
PUSH = 22.0
PLATE_UP = -78.0


def joints(P):
    return {"body": (0, -50), "wheel_1": (P["a1"], -P["R1"]), "wheel_2": (P["a2"], -P["R2"]),
            "back": (P["s0"] + 3, -P["st"] + 8), "seat": ((P["s0"] + P["s1"]) / 2, -P["st"] + P["sh"] / 2),
            "armrest": (10, -P["st"] + P["sh"]), "stick": (28, -P["ah"] - 3), "footplate": (P["fx"], -16)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def leaned(J, pts):
    """Backrest points given upright (x from the hinge, y up from it) -> leaned back about the hinge."""
    c, s = math.cos(math.radians(LEAN)), math.sin(math.radians(LEAN))
    hx, hy = J["back"]
    return [[hx + x * c + y * s, hy + x * s - y * c] for x, y in pts]


def block(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def shroud(P):
    """The side shroud over battery and motors, clockwise from the lower rear."""
    return [[-57, -24], [-60, -42], [-48, -61], [14, -61], [46, -52], [53, -40], [48, -30], [20, -22]]


def draw_rounded(r, J, P):
    st, sh, s0, s1, ah, bl, bw = (P[k] for k in ("st", "sh", "s0", "s1", "ah", "bl", "bw"))
    W2 = P["W"] / 2
    part(r, J, "body")
    r.poly(soft(shroud(P), [10, 14, 14, 8, 12, 9, 8, 8], 48), "$body", smooth=True)
    r.capsule([34, -st + sh - 2], [P["fx"], -17], 5.5, 5.5, "$metal")
    r.rrect(-16, -st + sh - 6, 34, 20, 6, "$metal")
    r.poly(soft([[-40, -52], [12, -52], [30, -47], [12, -43], [-40, -43]], 4, 30), "$body.shade", smooth=True,
           stroke="none")
    r.ellipse(45, -42, 4.5, 5.5, "$lamp", stroke="none")
    r.draw("front")
    r.rrect(-30, -st + 12, 60, 24, 7, "$metal")
    r.rrect(-35, -62, 70, 42, 14, "$body")
    r.rrect(-27, -34, 54, 9, 4.5, "$body.shade", stroke="none")
    r.ellipse(0, -47, 9, 5, "$lamp", stroke="none")
    r.draw()

    x, y = J["wheel_1"]
    R = P["R1"]
    part(r, J, "wheel_1").circle(x, y, R, "$tyre").circle(x, y, R * 0.58, "$hub", stroke="none")
    for a in range(-90, 270, 72):
        c, s = math.cos(math.radians(a)) * R * 0.38, math.sin(math.radians(a)) * R * 0.38
        r.capsule([x, y], [x + c, y + s], 2.4, 2.4, "$hub.shade", stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.rrect(s * (W2 - 9) - 8, -2 * R, 16, 2 * R, 8, "$tyre")
    r.draw()
    x, y = J["wheel_2"]
    R = P["R2"]
    part(r, J, "wheel_2").circle(x, y, R, "$tyre").circle(x, y, R * 0.5, "$hub", stroke="none")
    r.capsule([x - 4.5, y], [x + 4.5, y], 2.2, 2.2, "$hub.shade", stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.rrect(s * 25 - 6.5, -2 * R, 13, 2 * R, 6.5, "$tyre")
    r.draw()

    part(r, J, "back")
    a, b = leaned(J, [(-3, 6), (-3, bl - 6)])
    c, d = leaned(J, [(-1, bl), (-1, bl + 14)])
    r.capsule(c, d, 5, 5, "$metal")
    r.poly(soft(leaned(J, [(-bw * 0.95, -4), (-bw * 0.95, bl - 4), (2, bl - 4), (2, -4)]), 9, 32), "$body",
           smooth=True)
    r.capsule(a, b, bw / 2, bw / 2, "$cloth")
    h = leaned(J, [(-P["pw"] / 2, bl + 5), (-P["pw"] / 2, bl + 5 + P["ph"]), (P["pw"] / 2, bl + 5 + P["ph"]),
                   (P["pw"] / 2, bl + 5)])
    r.poly(soft(h, 8.5, 32), "$cloth", smooth=True)
    top = min(q[1] for q in h)
    r.draw("front")
    r.rrect(-7, top + 14, 14, 24, 5, "$metal")
    r.rrect(-36, -st - bl + 6, 72, bl + 6, 17, "$body")
    r.rrect(-29, -st - bl + 13, 58, bl + 2, 13, "$cloth", stroke="none")
    r.rrect(-19, top + 1, 38, P["ph"] - 2, 11, "$cloth")
    r.draw()

    part(r, J, "seat").rrect(s0, -st, s1 - s0, sh, sh / 2, "$cloth")
    r.draw("front").rrect(-36, -st, 72, sh, sh / 2, "$cloth")
    r.rrect(-28, -st + sh - 7, 56, 3.5, 1.7, "$cloth.shade", stroke="none").draw()

    part(r, J, "armrest").capsule([12, -ah + 6], [10, -st + sh - 5], 5.5, 5.5, "$metal")
    r.capsule([-28, -ah + 5], [18, -ah + 5], 6, 6, "$cloth")
    r.rrect(16, -ah - 4, 25, 16, 7, "$metal")
    r.draw("front")
    for s in (-1, 1):
        r.rrect(s * (W2 - 8) - 5, -ah + 4, 10, ah - st + sh - 9, 5, "$metal")
        r.rrect(s * (W2 - 8) - 9, -ah - 1, 18, 13, 6.5, "$cloth")
    r.rrect(-W2 - 3, -ah - 5, 22, 17, 7, "$metal")
    r.draw()
    x, y = J["stick"]
    part(r, J, "stick").capsule([x, y + 4], [x, y - 12], 3.4, 3.4, "$tyre").circle(x, y - 15, 7, "$knob")
    x = -W2 + 8
    r.draw("front").capsule([x, y + 4], [x, y - 12], 3.4, 3.4, "$tyre").circle(x, y - 15, 7, "$knob").draw()

    x, y = J["footplate"]
    part(r, J, "footplate").capsule([x, y], [x + 22, y], 5.5, 5.5, "$metal")
    r.draw("front").rrect(-17, y - 6, 34, 12, 5, "$metal")
    r.draw("up@front").rrect(-17, y - 22, 34, 28, 8, "$metal").draw()


def cut(r, pts, a, b, fill):
    """Simple's one straight chord: the lower right piece in the shade tone."""
    lit, dark = chord_split(pts, a, b, least=6)
    if dark:
        r.poly(max((lit, dark), key=lambda q: sum(p[0] + p[1] for p in q) / max(1, len(q)) if q else -1e9), fill,
               stroke="none")


def draw_simple(r, J, P):
    st, sh, s0, s1, ah, bl, bw = (P[k] for k in ("st", "sh", "s0", "s1", "ah", "bl", "bw"))
    W2 = P["W"] / 2
    part(r, J, "body")
    hull = shroud(P)
    r.poly(fillet(hull, 3, 2), "$body")
    r.poly([[30, -st + sh - 3], [41, -st + sh - 3], [P["fx"] + 5, -14], [P["fx"] - 5, -14]], "$metal")
    r.rect(-16, -st + sh - 3, 34, 14, "$metal", r=1)
    cut(r, hull, [54, -54], [-6, -20], "$body.shade")
    r.rect(40, -46, 9, 9, "$lamp", r=1, stroke="none")
    r.draw("front")
    r.rect(-12, -st + 6, 24, 30, "$metal", r=1)
    face = [[-28, -61], [28, -61], [33, -50], [33, -22], [-33, -22], [-33, -50]]
    r.poly(fillet(face, 3, 2), "$body")
    cut(r, face, [36, -48], [2, -20], "$body.shade")
    r.rect(-9, -53, 18, 8, "$lamp", r=1, stroke="none")
    r.draw()

    x, y = J["wheel_1"]
    R = P["R1"]
    part(r, J, "wheel_1").circle(x, y, R, "$tyre").circle(x, y, R * 0.6, "$hub", stroke="none")
    r.rect(x - R * 0.44, y - 2.6, R * 0.88, 5.2, "$hub.shade", stroke="none")
    r.rect(x - 2.6, y - R * 0.44, 5.2, R * 0.88, "$hub.shade", stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.rect(s * (W2 - 8) - 7, -2 * R, 14, 2 * R, "$tyre", r=2)
    r.draw()
    x, y = J["wheel_2"]
    R = P["R2"]
    part(r, J, "wheel_2").circle(x, y, R, "$tyre").circle(x, y, R * 0.52, "$hub", stroke="none")
    r.rect(x - 4.5, y - 2.1, 9, 4.2, "$hub.shade", stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.rect(s * 24 - 5.5, -2 * R, 11, 2 * R, "$tyre", r=1.6)
    r.draw()

    part(r, J, "back")
    r.poly(leaned(J, [(-5, bl - 4), (-5, bl + 14), (3, bl + 14), (3, bl - 4)]), "$metal")
    r.poly(fillet(leaned(J, [(-bw, -4), (-bw * 0.85, bl - 3), (0, bl - 3), (0, -4)]), 2, 2), "$body")
    pad = leaned(J, [(-bw * 0.45, 0), (-bw * 0.45, bl), (bw * 0.42, bl - 3), (bw * 0.62, 2)])
    r.poly(fillet(pad, 2.4, 2), "$cloth")
    h = leaned(J, [(-P["pw"] / 2, bl + 5), (-P["pw"] / 2, bl + 5 + P["ph"]), (P["pw"] * 0.4, bl + 3 + P["ph"]),
                   (P["pw"] / 2, bl + 7)])
    r.poly(fillet(h, 2.2, 2), "$cloth")
    top = min(q[1] for q in h)
    r.draw("front")
    r.rect(-6, top + 14, 12, 24, "$metal")
    r.poly(fillet([[-28, -st - bl + 6], [28, -st - bl + 6], [34, -st - bl + 18], [34, -st + 12], [-34, -st + 12],
                   [-34, -st - bl + 18]], 3, 2), "$body")
    pad = [[-24, -st - bl + 12], [24, -st - bl + 12], [28, -st - bl + 21], [28, -st + 10], [-28, -st + 10],
           [-28, -st - bl + 21]]
    r.poly(pad, "$cloth", stroke="none")
    cut(r, pad, [30, -st - 20], [2, -st + 12], "$cloth.shade")
    r.poly(fillet([[-15, top + 1], [15, top + 1], [18, top + 8], [15, top + P["ph"]], [-15, top + P["ph"]],
                   [-18, top + 8]], 2, 2), "$cloth")
    r.draw()

    part(r, J, "seat").rect(s0, -st, s1 - s0, sh, "$cloth", r=2.4)
    cut(r, block(s0 + 2, -st, s1, -st + sh), [s1 + 2, -st + 5], [s1 - 34, -st + sh + 1], "$cloth.shade")
    r.draw("front").rect(-34, -st, 68, sh, "$cloth", r=2.4)
    cut(r, block(-34, -st, 34, -st + sh), [36, -st + 5], [4, -st + sh + 1], "$cloth.shade")
    r.draw()

    part(r, J, "armrest").poly([[7, -ah + 6], [17, -ah + 6], [15, -st + sh - 2], [6, -st + sh - 2]], "$metal")
    r.rect(-34, -ah, 54, 10, "$cloth", r=1.5)
    r.poly(fillet([[17, -ah - 3], [37, -ah - 3], [40, -ah + 3], [36, -ah + 11], [17, -ah + 11]], 1.6, 2), "$metal")
    r.draw("front")
    for s in (-1, 1):
        r.rect(s * (W2 - 7) - 4.5, -ah + 4, 9, ah - st + sh - 4, "$metal")
        r.rect(s * (W2 - 7) - 8, -ah, 16, 10, "$cloth", r=1.5)
    r.rect(-W2 - 2, -ah - 3, 19, 14, "$metal", r=1.8)
    r.draw()
    x, y = J["stick"]
    for k, x in ((None, x), ("front", -W2 + 7.5)):
        if k:
            r.draw(k)
        else:
            part(r, J, "stick")
        r.poly([[x - 3.4, y + 3], [x - 2.6, y - 12], [x + 2.6, y - 12], [x + 3.4, y + 3]], "$tyre")
        r.poly([[x - 6, y - 10], [x - 6, y - 17], [x - 3, y - 20], [x + 3, y - 20], [x + 6, y - 17], [x + 6, y - 10]],
               "$knob")
    r.draw()

    x, y = J["footplate"]
    part(r, J, "footplate").poly(fillet([[x - 5, y - 4.5], [x + 24, y - 4.5], [x + 24, y + 4.5], [x - 5, y + 4.5]], 1.2,
                                       2), "$metal")
    r.draw("front").rect(-17, y - 5, 34, 10, "$metal", r=1.5)
    r.draw("up@front").rect(-17, y - 23, 34, 28, "$metal", r=2).draw()


def draw_professional(r, J, P):
    st, sh, s0, s1, ah, bl, bw = (P[k] for k in ("st", "sh", "s0", "s1", "ah", "bl", "bw"))
    W2 = P["W"] / 2
    part(r, J, "body")
    r.poly(fillet([[30, -st + sh - 3], [38, -st + sh - 3], [P["fx"] + 3, -13], [P["fx"] - 4, -13]], 1.5, 3), "$metal")
    r.poly(fillet([[-12, -st + sh], [14, -st + sh], [18, -58], [-16, -58]], 1, 2), "$metal")
    r.rrect(s0 + 2, -st + sh - 2, s1 - s0 - 4, 5, 1.5, "$metal")
    r.poly(fillet([[36, -40], [46, -40], [47, -12], [39, -12]], 2, 3), "$metal")
    hull = fillet(shroud(P), [6, 9, 9, 5, 10, 7, 6, 8], 6)
    r.poly(hull, "$body")
    r.poly(clip(hull, block(-80, -33, 80, 0)), "$body.shade", stroke="none")
    r.poly(spline([[-50, -48], [-44, -56], [8, -56], [8, -54], [-42, -53], [-48, -46]], 4, closed=True), "$body.light",
           stroke="none")
    for k in range(3):
        r.rrect(6 + 8 * k, -47, 4, 9, 1.5, "$body.shade", stroke="none")
    r.ellipse(47, -43, 3.2, 4.2, "$lamp")
    r.draw("front")
    r.rrect(-10, -st + 6, 20, 26, 2, "$metal")
    face = fillet([[-26, -61], [26, -61], [31, -52], [31, -24], [27, -20], [-27, -20], [-31, -24], [-31, -52]], 4, 4)
    r.poly(face, "$body")
    r.poly(clip(face, block(-80, -30, 80, 0)), "$body.shade", stroke="none")
    r.poly([[-23, -58], [6, -58], [4, -55.5], [-24, -55.5]], "$body.light", stroke="none")
    r.rrect(-8, -50, 16, 6.5, 3, "$lamp")
    r.draw()

    for pid, spokes, w in (("wheel_1", 5, 11), ("wheel_2", 0, 7)):
        x, y = J[pid]
        R = -y
        part(r, J, pid).circle(x, y, R, "$tyre").circle(x, y, R * 0.62, "$hub")
        for i in range(spokes):
            a = math.radians(72 * i - 90)
            r.circle(x + R * 0.38 * math.cos(a), y + R * 0.38 * math.sin(a), R * 0.105, "$hub.shade", stroke="none")
        r.circle(x, y, R * 0.18, "$tyre", stroke="none")
        r.draw("front")
        for s in (-1, 1):
            r.rrect((s * (W2 - 6) if spokes else s * 24) - w / 2, -2 * R, w, 2 * R, 3, "$tyre")
        r.draw()

    part(r, J, "back")
    r.poly(leaned(J, [(-5, bl - 6), (-5, bl + 14), (-1, bl + 14), (-1, bl - 6)]), "$metal")
    r.poly(fillet(leaned(J, [(-bw * 0.9, -4), (-bw * 0.95, bl * 0.4), (-bw * 0.75, bl - 3), (0, bl - 2), (0, -4)]),
                  [2, 8, 3, 2, 2], 4), "$body")
    pad = [(-bw * 0.35, 0), (-bw * 0.35, bl - 1), (bw * 0.1, bl), (bw * 0.45, bl - 5), (bw * 0.3, bl * 0.6),
           (bw * 0.7, bl * 0.24), (bw * 0.6, 1)]
    r.poly(fillet(leaned(J, pad), [1, 2, 3, 4, 10, 8, 2], 4), "$cloth")
    r.poly(leaned(J, [(-bw * 0.12, bl * 0.55), (-bw * 0.12, bl - 5), (bw * 0.08, bl - 5), (bw * 0.05, bl * 0.55)]),
           "$cloth.light", stroke="none")
    h = leaned(J, [(-P["pw"] / 2, bl + 5), (-P["pw"] / 2, bl + 5 + P["ph"]), (P["pw"] / 2, bl + 5 + P["ph"]),
                   (P["pw"] / 2, bl + 5)])
    r.poly(fillet(h, 4.5, 5), "$cloth")
    top = min(q[1] for q in h)
    r.draw("front")
    r.rrect(-4, top + 12, 8, 24, 1, "$metal")
    r.poly(fillet([[-26, -st - bl + 6], [26, -st - bl + 6], [31, -st - bl + 14], [32, -st + 10], [-32, -st + 10],
                   [-31, -st - bl + 14]], [5, 5, 5, 1, 1, 5], 5), "$body")
    pad = fillet([[-23, -st - bl + 10], [23, -st - bl + 10], [27, -st - bl + 17], [27, -st + 10], [-27, -st + 10],
                  [-27, -st - bl + 17]], [4, 4, 4, 1, 1, 4], 5)
    r.poly(pad, "$cloth")
    r.poly(clip(pad, block(19, -st - bl, 60, -st + 20)), "$cloth.shade", stroke="none")
    r.poly([[-21, -st - bl + 16], [-17.5, -st - bl + 14], [-17.5, -st - 16], [-21, -st - 14]], "$cloth.light",
           stroke="none")
    r.poly(fillet([[-16, top + 1], [16, top + 1], [18, top + 9], [14, top + P["ph"]], [-14, top + P["ph"]],
                   [-18, top + 9]], 4, 5), "$cloth")
    r.rrect(-11, top + 4, 12, 2.6, 1.3, "$cloth.light", stroke="none")
    r.draw()

    for k, x0, x1 in ((None, s0, s1), ("front", -32, 32)):
        if k:
            r.draw(k)
        else:
            part(r, J, "seat")
        r.rrect(x0, -st, x1 - x0, sh, 4, "$cloth")
        r.rrect(x0 + 2, -st + sh - 4.5, x1 - x0 - 4, 3.5, 1.7, "$cloth.shade", stroke="none")
        r.rrect(x0 + 6, -st + 2, 24, 2.4, 1.2, "$cloth.light", stroke="none")
    r.draw()

    part(r, J, "armrest").poly(fillet([[7, -ah + 5], [13, -ah + 5], [13, -st + sh], [6, -st + sh]], 1, 2), "$metal")
    r.poly(fillet([[-32, -ah + 1], [-29, -ah], [20, -ah], [20, -ah + 7], [-32, -ah + 7]], [2, 2, 1, 1, 2], 3), "$cloth")
    r.poly(fillet([[17, -ah - 3], [32, -ah - 3], [38, -ah + 2], [35, -ah + 8], [17, -ah + 8]], 2, 3), "$metal")
    r.rrect(19.5, -ah + 1.5, 7, 3, 1, "$metal.shade", stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.rrect(s * (W2 - 6) - 3, -ah + 4, 6, ah - st + sh - 4, 1, "$metal")
        r.rrect(s * (W2 - 6) - 6, -ah, 12, 7, 2.5, "$cloth")
    r.rrect(-W2 - 1.5, -ah - 3, 15, 11, 2.5, "$metal")
    r.rrect(-W2 + 2.5, -ah + 2.5, 7, 3, 1, "$metal.shade", stroke="none")
    r.draw()
    x, y = J["stick"]
    for k, x in ((None, x), ("front", -W2 + 6)):
        if k:
            r.draw(k)
        else:
            part(r, J, "stick")
        r.poly(fillet([[x - 4, y + 2], [x - 1.8, y - 3], [x - 1.8, y - 10], [x + 1.8, y - 10], [x + 1.8, y - 3],
                       [x + 4, y + 2]], 1, 2), "$tyre")
        r.ellipse(x, y - 12, 4.4, 4.8, "$knob")
    r.draw()

    x, y = J["footplate"]
    part(r, J, "footplate").poly(fillet([[x - 4, y - 2.5], [x + 21, y - 2.5], [x + 24, y - 5], [x + 26, y - 4],
                                        [x + 23, y + 3], [x - 4, y + 3]], [2, 1, 1, 1, 2, 2], 3), "$metal")
    r.draw("front").rrect(-17, y - 4, 34, 7, 1.5, "$metal").rrect(-15, y - 1, 30, 2.4, 1, "$metal.shade",
                                                                 stroke="none")
    r.draw("up@front").rrect(-17, y - 22, 34, 25, 2, "$metal")
    r.rrect(-12, y - 17, 24, 2.4, 1, "$metal.shade", stroke="none").rrect(-12, y - 11, 24, 2.4, 1, "$metal.shade",
                                                                         stroke="none").draw()


COLOURS = {
    "rounded": {"body": "#3d8bff", "cloth": "#5d6675", "tyre": "#575d68", "hub": "#dfe5ec", "metal": "#b8c4d2",
                "knob": "#e8443a", "lamp": "#fff3dc", "line": "#143468"},
    "simple": {"body": "#3d8bff", "cloth": "#5d6675", "tyre": "#575d68", "hub": "#d3dbe4", "metal": "#b8c4d2",
               "knob": "#e8443a", "lamp": "#fff3dc", "line": "#1b4f9e"},
    "professional": {"body": "#3a7cc4", "cloth": "#596170", "tyre": "#555a63", "hub": "#d3d8de", "metal": "#c4cad1",
                     "knob": "#c94a3f", "lamp": "#f8efdc", "line": "#17324f"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "purple": {"rounded": ("#9b6bff", "#331a68"), "simple": ("#9b6bff", "#4d2a9c"),
               "professional": ("#7b5ea8", "#312543")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {"rounded": (8, "#ffd84a"), "simple": (7, "#ffcf3a"), "professional": (6, "#f2c94c")}
LOOK = {"rounded": "a squeezy toy with a bean shroud, pill cushions, fat wheels and a big ball joystick",
        "simple": "cut-card blocks with small corners and straight-chord shades",
        "professional": "real ratios, contoured backrest, vented shroud with a gloss streak, slim steel frame"}
LIT = ("on", "forward")


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Motorized wheelchair", "vehicle", line={"colour": "$line", "width": LINE_W[style]},
            colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.mark("seat", use="sit").mark("armrest", use="over")
    r.view("side", {})
    front_x = -P["W"] / 2 + {"rounded": 8, "simple": 7.5, "professional": 6}[style]
    z = {"body": 0, "wheel_1": -1, "wheel_2": 5, "back": -2, "seat": 4, "armrest": 3, "stick": 4, "footplate": 6}
    r.view("front", {pid: {"swap": "front", "z": z[pid]} for pid in SKELETON})
    r.data["views"]["front"]["stick"]["joint_x"] = front_x
    r.data["views"]["front"]["back"]["joint_x"] = 0
    moved = {"off": {}, "on": {}, "forward": {"stick": PUSH}, "reclined": {"back": RECLINE},
             "footplate_up": {"footplate": PLATE_UP}}
    for name, turn in moved.items():
        r.state(name, {pid: {"rotate": turn.get(pid, 0), "scale_y": 1} for pid in ("back", "stick", "footplate")})
        r.state(f"{name}@front", {
            "back": {"swap": "front", "rotate": 0, "scale_y": 0.8 if name == "reclined" else 1},
            "stick": {"swap": "front", "rotate": 0, "scale_y": 0.8 if name == "forward" else 1},
            "footplate": {"swap": "up@front" if name == "footplate_up" else "front", "rotate": 0, "scale_y": 1}})
    rad, tone = GLOW[style]
    r.glow((46, -42), rad, tone, states=LIT, rays=0, parent="body", z=5)
    r.glow((0, -47), rad, tone, states=LIT, rays=0, view="front")
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (
        f"{style.capitalize()} blue motorized wheelchair (power chair with a joystick, side view facing right): "
        f"{LOOK[style]}; front view (headrest, backrest, seat, joystick on the viewer's left); colour variants "
        f"{', '.join(VARIANTS)}. Drives with turning wheels. States off / on (lamp lit) / forward (lamp lit, joystick "
        "pushed) / reclined (backrest tilted back) / footplate_up (footplate folded up to get in or out). A rider "
        "sits on part seat; stick is the joystick a hand reaches for.")
    return r


if __name__ == "__main__":
    sys.exit(run(META["id"], build))
