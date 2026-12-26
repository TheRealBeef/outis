#!/usr/bin/env python3
"""The hedgehog in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/mouse.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded soft scalloped dome and pills, simple saw-toothed faceted dome and tapered
quads, professional real-ratio contour with fine spines).

    python scripts/dev/assets/items/hedgehog.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/hedgehog.py --style simple --save  # check, and save when the self-check is clear

Hedgehog on all fours: a low dome of brown spines over the back (the signature: spiky silhouette, split hips
(rear) / chest (front)), a cream pointed face in front of it with a dark nose, small round ears at the spine
line, short legs under the spine skirt and a tiny stub tail. Front view: the round face over the chest
framed by the spine dome, ears out at the sides, forelegs apart, hind paws peeking out wider. State
"curled": rolled into a spiky ball (every other part hidden). Colour variants recolour the spines (brown =
as drawn, pale = a blond / white hedgehog). Rig coords face right, y down, ground at y 0, x 0 under the
body; _r = near side (z > 0), _l = far side.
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

META = dict(id="hedgehog", name="hedgehog", emoji="1F994", group="animals_nature", subgroup="animal-mammal",
            tags=["hedgehog", "animal", "mammal", "spiny", "garden", "wild"], kind="creature", template="quadruped",
            plan="paw", drawn="side", main="spines", tier=1)

SKELETON = {
    "hips": (None, 30), "chest": ("hips", 32), "neck": ("chest", 34), "head": ("neck", 36), "eye_r": ("head", 39),
    "ear_l": ("head", 33), "ear_r": ("head", 38), "tail_1": ("hips", -4),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 33, "arm_upper_r": 33, "arm_lower_l": 33, "arm_lower_r": 33, "hand_l": 33, "hand_r": 33,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "ear_l": 35, "ear_r": 35}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
BELLY = -22


def part(r, pid, joint, z=None):
    parent, z0 = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z0 if z is None else z)


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
    return r.view("front", pose)


def sym(half, cx=0.0):
    """A symmetric outline from its right half (top to bottom, x >= cx)."""
    return [[x, y] for x, y in half] + [[2 * cx - x, y] for x, y in reversed(half)]


def seg(a, b, w0, w1, ext=2.0):
    """A tapered quad from joint a to b, reaching ext past a into the parent."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    a2 = (a[0] - ux * ext, a[1] - uy * ext)
    b2 = (b[0] + ux * ext * 0.3, b[1] + uy * ext * 0.3)
    return [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2],
            [b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    """A round thing as n flat facets (simple)."""
    return [[cx + rx * math.cos(math.radians(rot + 360 * i / n)), cy + ry * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def spines(cx, cy, rx, ry, t0, t1, n, spike, lean=0.0):
    """The spine edge: an elliptic arc (degrees, y down: 270 = top) from t0 to t1 with n spikes ``spike`` px
    out (tips at the odd points, valleys between); lean shifts each tip back along the arc (spines lie back)."""
    pts = []
    for i in range(2 * n + 1):
        t = math.radians(t0 + (t1 - t0) * (i - (lean if i % 2 else 0)) / (2 * n))
        d = spike if i % 2 else 0.0
        pts.append([cx + (rx + d) * math.cos(t), cy + (ry + d) * math.sin(t)])
    return pts


def at(cx, cy, rx, ry, t):
    t = math.radians(t)
    return [cx + rx * math.cos(t), cy + ry * math.sin(t)]


def eyes(r, ex, ey, fxs, fy, eye, blink):
    """eye_r: the near eye (side) / both eyes (front), open + closed."""
    part(r, "eye_r", (ex, ey))
    eye(r, ex, ey)
    r.draw("front")
    for x in fxs:
        eye(r, x, fy)
    r.draw("closed")
    blink(r, ex, ey)
    r.draw("closed@front")
    for x in fxs:
        blink(r, x, fy)
    r.draw()


# ── rounded: a soft scalloped bean dome, a round face with a snout blob, pill legs, oval paws ───

def draw_rounded(r):
    import _rounded as RD
    D = dict(cx=-6, cy=-26, rx=58, ry=54)
    back = spines(D["cx"], D["cy"], D["rx"], D["ry"], 194, 284, 5, 9)
    part(r, "hips", (-14, -40)).poly(back + [[4, BELLY], [-54, BELLY], [-62, -30]], "$spines", smooth=True)
    r.draw("front")
    fdome = spines(0, -32, 44, 50, 176, 364, 10, 8)
    r.poly(fdome + [[40, -22], [-40, -22]], "$spines", smooth=True).draw()
    front = spines(D["cx"], D["cy"], D["rx"], D["ry"], 266, 356, 5, 9)
    part(r, "chest", (22, -40)).poly([[-12, BELLY]] + front + [[50, -32], [40, BELLY]], "$spines", smooth=True)
    r.draw("front").draw()
    part(r, "neck", (36, -42))
    r.draw("front").draw()
    part(r, "head", (40, -44)).ellipse(46, -46, 19, 18, "$fur")
    r.ellipse(66, -37, 15, 9, "$fur", rotate=16)
    r.ellipse(77, -34.5, 4.2, 3.8, "$nose", **NONE)
    r.line([[64, -30], [68, -28.5], [72, -30]], "$line", 2.6)
    r.draw("front")
    r.poly(sym([[0, -64], [14, -62], [22, -54], [22, -44], [15, -34], [8, -27], [0, -25]]), "$fur", smooth=True)
    r.ellipse(0, -30, 5.5, 4.4, "$nose", **NONE)
    r.line([[-4, -24.5], [0, -23.5], [4, -24.5]], "$line", 2.6)
    r.draw()
    eyes(r, 54, -49, (-9, 9), -46, lambda r_, x, y: RD.eye(r_, x, y, 3.6, 4.6),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.6))
    part(r, "ear_l", (32, -58)).circle(31, -63, 7, "$fur.shade")
    r.draw("front").circle(21, -60, 7.5, "$fur").circle(21, -60, 4, "$inner", **NONE).draw()
    part(r, "ear_r", (38, -58)).circle(38, -62, 7.5, "$fur").circle(38.5, -61.5, 4, "$inner", **NONE)
    r.draw("front").circle(-21, -60, 7.5, "$fur").circle(-21, -60, 4, "$inner", **NONE).draw()
    part(r, "tail_1", (-58, -30)).capsule((-58, -30), (-67, -26), 4.6, 3.4, "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        for kind, x, fx in (("arm", 28 + dx, 15 if far else -15), ("leg", -32 + dx, 27 if far else -27)):
            up, lo, end = (f"arm_upper_{s}", f"arm_lower_{s}", f"hand_{s}") if kind == "arm" else \
                (f"leg_upper_{s}", f"leg_lower_{s}", f"foot_{s}")
            part(r, up, (x, -32)).capsule((x, -36), (x, -22), 7.5, 7, fill)
            r.draw("front").capsule((fx, -30), (fx, -22), 7, 6.6, "$fur" if kind == "arm" else "$fur.shade").draw()
            part(r, lo, (x, -22)).capsule((x, -22), (x + 1, -6), 7, 6.4, fill)
            r.draw("front").capsule((fx, -22), (fx, -6), 6.6, 6.2, "$fur" if kind == "arm" else "$fur.shade").draw()
            part(r, end, (x + 1, -5)).ellipse(x + 4, -5, 8.5, 5, paw)
            r.draw("front").ellipse(fx, -5, 7.5, 5, "$paw" if kind == "arm" else "$paw.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: a saw-toothed faceted dome, a faceted wedge face, tapered quad legs, flat paws, one chord shade ───

def draw_simple(r):
    import dog as D
    back = spines(-6, -26, 58, 52, 194, 284, 6, 10, lean=0.35)
    hips = back + [[4, BELLY], [-52, BELLY], [-60, -30]]
    part(r, "hips", (-14, -40)).poly(hips, "$spines")
    _, dark = chord_split(hips, (-70, -26), (10, -40), least=4)
    for d in ([dark] if dark and isinstance(dark[0][0], (int, float)) else (dark or [])):
        r.poly(d, "$spines.shade", **NONE)
    r.draw("front")
    fdome = spines(0, -32, 44, 50, 176, 364, 12, 9)
    fd = fdome + [[40, -22], [-40, -22]]
    r.poly(fd, "$spines")
    _, fdark = chord_split(fd, (-10, -18), (50, -46), least=4)
    for d in ([fdark] if fdark and isinstance(fdark[0][0], (int, float)) else (fdark or [])):
        r.poly(d, "$spines.shade", **NONE)
    r.draw()
    front = spines(-6, -26, 58, 52, 269, 359, 6, 10, lean=0.35)
    chest = [[-12, BELLY]] + front + [[50, -30], [40, BELLY]]
    part(r, "chest", (22, -40)).poly(chest, "$spines")
    _, cdark = chord_split(chest, (0, -18), (60, -36), least=4)
    for d in ([cdark] if cdark and isinstance(cdark[0][0], (int, float)) else (cdark or [])):
        r.poly(d, "$spines.shade", **NONE)
    r.draw("front").draw()
    part(r, "neck", (36, -42))
    r.draw("front").draw()
    head = [[28, -46], [32, -58], [42, -64], [54, -60], [64, -50], [80, -40], [82, -34], [76, -30], [58, -28],
            [40, -30], [30, -36]]
    part(r, "head", (40, -44)).poly(head, "$fur")
    _, hdark = chord_split(head, (40, -26), (84, -42), least=4)
    for d in ([hdark] if hdark and isinstance(hdark[0][0], (int, float)) else (hdark or [])):
        r.poly(d, "$fur.shade", **NONE)
    r.poly([[77, -41], [82, -38], [82, -33], [77, -35]], "$nose", **NONE)
    r.line([[64, -31.5], [68, -30], [72, -31.5]], "$line", 2.4)
    r.draw("front")
    r.poly(sym([[0, -64], [14, -62], [22, -54], [22, -44], [14, -33], [6, -25], [0, -24]]), "$fur")
    r.poly([[-4.5, -32], [4.5, -32], [4, -27], [-4, -27]], "$nose", **NONE)
    r.line([[-4, -23.5], [0, -22.5], [4, -23.5]], "$line", 2.4)
    r.draw()
    eyes(r, 54, -50, (-9, 9), -46, lambda r_, x, y: D._eye_plain(r_, x, y, 36),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 36))
    part(r, "ear_l", (32, -58)).poly(facets(31, -64, 7, 7, 8, 22.5), "$fur.shade")
    r.draw("front").poly(facets(21, -60, 7.5, 7.5, 8, 22.5), "$fur")
    r.poly(facets(21, -60, 4, 4, 8, 22.5), "$inner", **NONE).draw()
    part(r, "ear_r", (38, -58)).poly(facets(38, -63, 7.5, 7.5, 8, 22.5), "$fur")
    r.poly(facets(38.5, -62.5, 4, 4, 8, 22.5), "$inner", **NONE)
    r.draw("front").poly(facets(-21, -60, 7.5, 7.5, 8, 22.5), "$fur")
    r.poly(facets(-21, -60, 4, 4, 8, 22.5), "$inner", **NONE).draw()
    part(r, "tail_1", (-56, -30)).poly(seg((-56, -30), (-68, -26), 8, 4.5, ext=3), "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        for kind, x, fx in (("arm", 28 + dx, 14 if far else -14), ("leg", -32 + dx, 32 if far else -32)):
            up, lo, end = (f"arm_upper_{s}", f"arm_lower_{s}", f"hand_{s}") if kind == "arm" else \
                (f"leg_upper_{s}", f"leg_lower_{s}", f"foot_{s}")
            ff = "$fur" if kind == "arm" else "$fur.shade"
            part(r, up, (x, -32)).poly(seg((x, -36), (x, -22), 13, 12, ext=2), fill)
            r.draw("front").poly(seg((fx, -30), (fx, -22), 12, 11, ext=2), ff).draw()
            part(r, lo, (x, -22)).poly(seg((x, -22), (x + 1, -7), 12, 10, ext=3), fill)
            r.draw("front").poly(seg((fx, -22), (fx, -7), 11, 10, ext=3), ff).draw()
            part(r, end, (x + 1, -7)).poly([[x - 5, 0], [x - 4.5, -9], [x + 7, -9], [x + 11, -3], [x + 11, 0]], paw)
            r.draw("front").poly([[fx - 6.5, 0], [fx - 6, -8], [fx + 6, -8], [fx + 6.5, 0]],
                                 "$paw" if kind == "arm" else "$paw.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real low dome with fine spines, a slim pointed face, thin ink, colour edges, shade + gloss ───

def draw_professional(r):
    import dog as D
    back = spines(-10, -22, 66, 52, 192, 284, 11, 6, lean=0.45)
    hips = back + [[6, BELLY + 2], [-58, BELLY + 2], [-70, -28]]
    part(r, "hips", (-18, -38)).poly(hips, "$spines")
    r.poly([[-72, -27], [-58, -20], [-14, -20], [-14, -27], [-56, -28], [-68, -34]], "$spines.shade", smooth=True, **NONE)
    for x0, y0 in ((-56, -46), (-44, -60), (-28, -66), (-12, -64), (-40, -36), (-22, -44)):
        r.poly([[x0, y0], [x0 + 12, y0 - 7], [x0 + 3, y0 + 2]], "$spines.shade", **NONE)
    r.ellipse(-34, -64, 14, 3, "$spines.light", rotate=-24, **NONE)
    r.draw("front")
    fdome = spines(0, -30, 46, 48, 176, 364, 18, 6)
    r.poly(fdome + [[42, -22], [-42, -22]], "$spines")
    r.poly([[-44, -26], [44, -26], [42, -22], [-42, -22]], "$spines.shade", **NONE)
    r.ellipse(-22, -62, 10, 2.6, "$spines.light", rotate=-30, **NONE).draw()
    front = spines(-10, -22, 66, 52, 192 + 92 / 11 * 8, 192 + 92 / 11 * 19, 11, 6, lean=0.45)
    chest = [[-14, BELLY + 2]] + front + [[50, -26], [42, BELLY + 2]]
    part(r, "chest", (22, -38)).poly(chest, "$spines")
    r.poly([[-14, -20], [42, -20], [50, -26], [-14, -27]], "$spines.shade", **NONE)
    for x0, y0 in ((6, -64), (22, -58), (12, -48)):
        r.poly([[x0, y0], [x0 + 12, y0 - 5], [x0 + 3, y0 + 2]], "$spines.shade", **NONE)
    r.draw("front").draw()
    part(r, "neck", (38, -40))
    r.draw("front").draw()
    head = [[34, -36], [36, -48], [44, -56], [54, -56], [64, -50], [76, -42], [88, -36], [92, -32], [88, -29],
            [74, -27], [56, -25], [42, -27]]
    part(r, "head", (42, -40)).poly(head, "$fur", smooth=True)
    r.poly([[42, -27], [56, -25], [74, -27], [86, -29.5], [74, -30], [56, -29], [44, -31]], "$fur.shade",
           smooth=True, **NONE)
    r.ellipse(52, -53, 6, 1.6, "$fur.light", rotate=-10, **NONE)
    r.ellipse(91, -33, 3.2, 2.8, "$nose", **NONE)
    r.line([[88, -28.6], [83, -27.6], [78, -28.2]], "$line", 1.6)
    r.draw("front")
    r.poly(sym([[0, -58], [11, -56], [17, -48], [16, -40], [10, -31], [4, -25], [0, -24]]), "$fur", smooth=True)
    r.ellipse(-6, -53, 5, 1.4, "$fur.light", rotate=-10, **NONE)
    r.ellipse(0, -28, 3.6, 3, "$nose", **NONE)
    r.line([[-3.5, -23.4], [0, -22.6], [3.5, -23.4]], "$line", 1.6)
    r.draw()
    eyes(r, 62, -44, (-7, 7), -43, lambda r_, x, y: D._eye_oval(r_, x, y, 34),
         lambda r_, x, y: D._blink(2)(r_, x, y, 32))
    part(r, "ear_l", (44, -54)).ellipse(42, -58, 4.5, 5.5, "$fur.shade", rotate=-14)
    r.draw("front").ellipse(16, -55, 5, 5.5, "$fur", rotate=14)
    r.ellipse(16, -55, 2.8, 3.2, "$inner", rotate=14).draw()
    part(r, "ear_r", (49, -54)).ellipse(49, -58, 5, 6, "$fur", rotate=-14)
    r.ellipse(49.5, -57.5, 2.8, 3.6, "$inner", rotate=-14)
    r.draw("front").ellipse(-16, -55, 5, 5.5, "$fur", rotate=-14)
    r.ellipse(-16, -55, 2.8, 3.2, "$inner", rotate=-14).draw()
    part(r, "tail_1", (-64, -28)).poly(seg((-64, -28), (-78, -24), 6, 3, ext=3), "$fur", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -7, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        paw = "$paw.shade" if far else "$paw"
        for kind, x, fx in (("arm", 30 + dx, 11 if far else -11), ("leg", -36 + dx, 22 if far else -22)):
            up, lo, end = (f"arm_upper_{s}", f"arm_lower_{s}", f"hand_{s}") if kind == "arm" else \
                (f"leg_upper_{s}", f"leg_lower_{s}", f"foot_{s}")
            ff = "$fur" if kind == "arm" else "$fur.shade"
            wu = 11 if kind == "leg" else 9
            part(r, up, (x, -30)).poly(seg((x, -34), (x - (2 if kind == "leg" else 0), -21), wu, 8, ext=2), fill,
                                       smooth=True)
            r.draw("front").poly(seg((fx, -28), (fx, -20), 8.5, 7.5, ext=2), ff, smooth=True).draw()
            part(r, lo, (x - (2 if kind == "leg" else 0), -21))
            r.poly(seg((x - (2 if kind == "leg" else 0), -21), (x, -6), 7.5, 6, ext=3), fill, smooth=True)
            r.draw("front").poly(seg((fx, -20), (fx, -6), 7.5, 6.5, ext=3), ff, smooth=True).draw()
            part(r, end, (x, -6)).poly([[x - 3, 0], [x - 3, -6.5], [x + 4, -6.5], [x + 9, -2.5], [x + 9, 0]], paw,
                                       smooth=True)
            r.draw("front").poly([[fx - 4.5, 0], [fx - 4, -6.5], [fx + 4, -6.5], [fx + 4.5, 0]],
                                 "$paw" if kind == "arm" else "$paw.shade", smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"spines": "#b06a34", "fur": "#ffe3b8", "inner": "#ff9fb0", "nose": "#3a2a20", "paw": "#8a5a3a",
                "eye": "#2b2118", "line": "#52301a"},
    "simple": {"spines": "#b5743e", "fur": "#ffe3b8", "inner": "#ff9fb0", "nose": "#3a2a20", "paw": "#8a5a3a",
               "eye": "#2b2118", "line": "#6c4625"},
    "professional": {"spines": "#975f3c", "fur": "#e6c59b", "inner": "#d99a8e", "nose": "#2e2420", "paw": "#6b4a35",
                     "eye": "#262b33", "line": "#3c2618"},
}
VARIANTS = {
    "rounded": {"pale": {"spines": "#e0b070", "line": "#5a3a10"}},
    "simple": {"pale": {"spines": "#dcae72", "line": "#7a5428"}},
    "professional": {"pale": {"spines": "#cf9f6e", "line": "#4e3420"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 12, "w": 21, "d": 13}, "simple": {"h": 12, "w": 21, "d": 13},
        "professional": {"h": 12, "w": 24, "d": 13}}


def _build_body(style: str) -> Rig:
    """One style of the hedgehog: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Hedgehog", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} hedgehog with a dome of brown spines, a cream pointed face and "
                             "a dark nose, side view facing right; front view; walks, trots, blinks, talks; curls into a spiky ball (state curled).")
    return r


def _ball_rounded(r):
    r.poly(spines(0, -37, 29, 29, 0, 360, 12, 8)[:-1], "$spines", smooth=True)


def _ball_simple(r):
    pts = spines(0, -38, 28, 28, 0, 360, 14, 10)[:-1]
    r.poly(pts, "$spines")
    _, dark = chord_split(pts, (-30, -6), (34, -50), least=4)
    for d in ([dark] if dark and isinstance(dark[0][0], (int, float)) else (dark or [])):
        r.poly(d, "$spines.shade", **NONE)


def _ball_professional(r):
    r.poly(spines(0, -36, 30, 30, 0, 360, 22, 6)[:-1], "$spines")
    r.poly([[-24, -20], [0, -10], [24, -20], [28, -32], [16, -22], [0, -17], [-18, -21]], "$spines.shade",
           smooth=True, **NONE)
    for x0, y0 in ((-18, -46), (-4, -54), (10, -46), (-14, -32), (4, -36)):
        r.poly([[x0, y0], [x0 + 11, y0 - 6], [x0 + 3, y0 + 2]], "$spines.shade", **NONE)
    r.ellipse(-12, -54, 10, 2.6, "$spines.light", rotate=-38, **NONE)


BALL = {"rounded": _ball_rounded, "simple": _ball_simple, "professional": _ball_professional}


def curl(r: Rig, style: str) -> Rig:
    """State "curled": the hips swap to a spiky ball standing on y 0 (every view), every other part hides;
    "plain" = as drawn. After the face parts exist, so the eyes / mouth / brows hide too."""
    tmp = Rig("ball", "quadruped").part("ball", [0, 0])
    BALL[style](tmp)
    ball = tmp.data["parts"][0]["shapes"]
    views = list((r.data.get("views") or {}))
    plain, curled = {}, {}
    for p in r.data["parts"]:
        sw = p.setdefault("swaps", {})
        name = "ball" if p["id"] == "hips" else "tuck"
        sw[name] = {"shapes": [dict(sh) for sh in ball] if name == "ball" else []}
        for v in views:
            sw[f"{name}@{v}"] = {"shapes": [dict(sh) for sh in ball] if name == "ball" else []}
        plain[p["id"]] = {"swap": "plain"}
        curled[p["id"]] = {"swap": name}
    r.state("plain", plain)
    r.state("curled", curled)
    return r


def build(style: str) -> Rig:
    import _faces
    r = _faces.add(_build_body(style), style)
    return curl(r, style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "hedgehog"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"hedgehog-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
