#!/usr/bin/env python3
"""The sloth in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/bear.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded blobs and pills, simple faceted blocks, professional real-ratio contours).

    python scripts/dev/assets/items/sloth.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/sloth.py --style simple --save  # check, and save when the self-check is clear

Three-toed sloth on the ground (quadruped template, heavy plan: slow, straight-legged, no flight; the bear's bones
without the snout): a hunched shaggy grey-brown body, the back highest over the hips, a small round head carried
low and forward with the signature pale face and a dark stripe running back from each eye, a little dark nose and
the sloth's built-in smile, long front arms ending in long pale hooked claws, shorter hind legs, a stub tail, ears
hidden in the fur (empty ear parts). Front view: the head over the chest, both eye stripes, forelegs apart, hind
paws peeking out wider. No states (faces from _faces.add).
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

from outis_anim import Rig, bounds, chord_split  # noqa: E402

META = dict(id="sloth", name="sloth", emoji="1F9A5", group="animals_nature", subgroup="animal-mammal",
            tags=["sloth", "three-toed sloth", "animal", "mammal", "wild", "rainforest", "slow", "lazy"],
            kind="creature", template="quadruped", plan="heavy", drawn="side", main="fur", tier=2)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 10),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", 1),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 3, "hand_r": 3,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12, "leg_lower_r": -12, "foot_l": -12,
           "foot_r": -12, "tail_1": -14, "ear_l": 1, "ear_r": 1, "neck": 1}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}
REAL_H = 34


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, z=z, std=pid)


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
    return r.view("front", pose)


def sym(half, cx=0.0):
    """A symmetric outline from its right half (top to bottom, x >= cx)."""
    return [[x, y] for x, y in half] + [[2 * cx - x, y] for x, y in reversed(half)]


def mirror(pts, cx=0.0):
    return [[round(2 * cx - x, 2), y] for x, y in pts]


def sh(pts, dx=0.0, dy=0.0):
    return [[round(x + dx, 2), round(y + dy, 2)] for x, y in pts]


def seg(a, b, w0, w1, ext=2.0):
    """A tapered quad from joint a to b, reaching ext past a into the parent."""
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


def facets(cx, cy, rx, ry, n, a0=0.0):
    """A faceted round (simple's heads): n straight-sided corners on an ellipse."""
    return [[round(cx + rx * math.cos(a0 + 2 * math.pi * i / n), 2), round(cy + ry * math.sin(a0 + 2 * math.pi * i / n), 2)]
            for i in range(n)]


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


def claws(r, kind, geo, base, fill):
    """A claw sticking out past the paw (kind "path" or "poly"): a stroked copy in the paw's own colour (joins the
    silhouette), the claw colour laid on it stroke none."""
    draw = r.path if kind == "path" else r.poly
    draw(geo, base)
    draw(geo, fill, **NONE)


def hidden_ears(r, at_l, at_r):
    """Sloth ears sit flat inside the fur: the standard joints stay, with no drawing."""
    part(r, "ear_l", at_l)
    part(r, "ear_r", at_r)


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-22, -50)).ellipse(-22, -52, 34, 21, "$fur")
    r.draw("front").ellipse(0, -40, 28, 15, "$fur").draw()
    part(r, "chest", (14, -50)).ellipse(12, -50, 26, 18, "$fur")
    r.draw("front").ellipse(0, -44, 23, 19, "$fur").draw()
    part(r, "neck", (34, -58)).ellipse(36, -58, 11, 13, "$fur")
    r.draw("front").draw()
    part(r, "head", (42, -60)).circle(52, -62, 18.5, "$fur")
    r.ellipse(56, -60, 12, 13, "$face", **NONE)
    r.poly([[63, -67.5], [56, -69], [48, -67.5], [41, -64], [42, -60], [49, -61.5], [56, -61], [63, -62]],
           "$mask", smooth=True, **NONE)
    r.ellipse(65.5, -58, 3.4, 2.7, "$nose", **NONE)
    r.line([[56.5, -52.5], [61, -50.5], [65.5, -53]], "$line", 2.6)
    r.draw("front").circle(0, -62, 19, "$fur").ellipse(0, -60, 15, 13.5, "$face", **NONE)
    for s in (-1, 1):
        r.poly([[s * 3.5, -67.5], [s * 10, -69], [s * 15.5, -65], [s * 16.5, -58.5], [s * 13, -58],
                [s * 10, -61.5], [s * 3.5, -62.5]], "$mask", smooth=True, **NONE)
    r.ellipse(0, -58.5, 3.6, 2.8, "$nose", **NONE)
    r.line([[-5, -53], [0, -51], [5, -53]], "$line", 2.6)
    r.draw()
    eyes(r, 59, -65, (-8, 8), -65, lambda r_, x, y: RD.eye(r_, x, y, 3.2, 4),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 3.2))
    hidden_ears(r, (43, -74), (46, -76))
    part(r, "tail_1", (-54, -56)).ellipse(-57, -55, 7, 6, "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        claw = "$claw.shade" if far else "$claw"
        sx, ex, hx = 26 + dx, 46 + dx, 58 + dx
        ffx = 14 if far else -14
        part(r, f"arm_upper_{s}", (sx, -50)).capsule([sx, -52], [ex, -36], 7.5, 6.5, fill)
        r.draw("front").capsule([ffx, -48], [ffx, -28], 8.5, 8, "$fur").draw()
        part(r, f"arm_lower_{s}", (ex, -36)).capsule([ex, -36], [hx, -9], 6.5, 5.5, fill)
        r.draw("front").capsule([ffx, -28], [ffx, -10], 8, 7.5, "$fur").draw()
        part(r, f"hand_{s}", (hx, -8))
        r.ellipse(hx + 1, -6, 7, 5.5, fill)
        claws(r, "path", f"M {hx + 3} -10 Q {hx + 19} -13 {hx + 20} 0 L {hx + 14} 0 Q {hx + 13} -6 {hx + 3} -4 Z",
              fill, claw)
        r.draw("front").ellipse(ffx, -6.5, 8, 6.5, "$fur")
        claws(r, "path", f"M {ffx - 6} -5 Q {ffx} -10 {ffx + 6} -5 L {ffx + 4.5} 0 L {ffx - 4.5} 0 Z", "$fur", "$claw")
        r.draw()
        kx = -34 + dx
        hfx = 30 if far else -30
        part(r, f"leg_upper_{s}", (kx, -46)).capsule([kx, -48], [kx - 16, -30], 8.5, 7, fill)
        r.draw("front").capsule([hfx * 0.85, -38], [hfx, -24], 9, 8.5, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (kx - 16, -30)).capsule([kx - 16, -30], [kx - 10, -9], 7, 6, fill)
        r.draw("front").capsule([hfx, -24], [hfx, -10], 8.5, 8, "$fur.shade").draw()
        part(r, f"foot_{s}", (kx - 10, -8))
        r.ellipse(kx - 8, -6, 7.5, 5.5, fill)
        claws(r, "path", f"M {kx - 5} -9 Q {kx + 7} -10 {kx + 8} 0 L {kx + 2} 0 Q {kx + 1} -4.5 {kx - 5} -4 Z",
              fill, claw)
        r.draw("front").ellipse(hfx, -6, 8.5, 6, "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat block paws, one chord shade ───

def draw_simple(r):
    import dog as D

    def chorded(pts, a, b, fill="$fur"):
        lit, dark = chord_split(pts, a, b, least=6)
        r.poly(pts, fill)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)
    hips = [[16, -66], [-4, -72], [-24, -74], [-42, -70], [-55, -60], [-57, -48], [-50, -38], [-34, -33],
            [-16, -32], [14, -34]]
    part(r, "hips", (-22, -52))
    chorded(hips, (-70, -36), (24, -44))
    r.draw("front")
    chorded([[-22, -54], [22, -54], [30, -46], [30, -30], [-30, -30], [-30, -46]], (-50, -28), (50, -40))
    r.draw()
    chest = [[-8, -70], [12, -68], [30, -66], [42, -58], [44, -46], [36, -36], [20, -33], [-8, -32]]
    part(r, "chest", (14, -50))
    chorded(chest, (-10, -34), (60, -48))
    r.draw("front")
    chorded([[-14, -60], [14, -60], [22, -52], [24, -40], [20, -30], [-20, -30], [-24, -40], [-22, -52]],
             (-40, -30), (40, -46))
    r.draw()
    part(r, "neck", (34, -58)).poly([[28, -72], [42, -72], [48, -58], [42, -46], [28, -48]], "$fur")
    r.draw("front").draw()
    head = facets(52, -62, 18.5, 18, 10, 0.3)
    part(r, "head", (42, -60))
    chorded(head, (40, -40), (76, -62))
    r.poly([[50, -72], [62, -72], [68, -64], [68, -54], [62, -48], [50, -49], [45, -56], [45, -66]], "$face", **NONE)
    r.poly([[64, -68.5], [56, -70], [46, -67], [39, -63], [41, -59], [48, -61.5], [56, -61], [64, -62]], "$mask",
           **NONE)
    r.poly([[63, -60.5], [68, -60.5], [68, -56], [64, -55.5]], "$nose", **NONE)
    r.line([[57, -52.5], [61.5, -50.5], [66, -53]], "$line", 2.4)
    r.draw("front")
    chorded(facets(0, -62, 19, 18.5, 10, 0.3), (-24, -42), (24, -48))
    r.poly(sym([[0, -73], [8, -72.5], [14, -67], [15.5, -58], [11, -50], [0, -48]]), "$face", **NONE)
    for s in (-1, 1):
        r.poly([[s * 3.5, -68], [s * 10.5, -69.5], [s * 16, -65], [s * 16.5, -58.5], [s * 13, -58.5],
                [s * 10, -62], [s * 3.5, -63]], "$mask", **NONE)
    r.poly([[-3.5, -60.5], [3.5, -60.5], [3, -56.5], [-3, -56.5]], "$nose", **NONE)
    r.line([[-5, -53], [0, -51], [5, -53]], "$line", 2.4)
    r.draw()
    eyes(r, 59, -65.5, (-8.5, 8.5), -65.5, lambda r_, x, y: D._eye_plain(r_, x, y, 44),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 44))
    hidden_ears(r, (43, -74), (46, -76))
    part(r, "tail_1", (-55, -56)).poly([[-54, -62], [-63, -60], [-65, -51], [-56, -49]], "$fur")
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        claw = "$claw.shade" if far else "$claw"
        sx, ex, hx = 26 + dx, 46 + dx, 58 + dx
        ffx = 15 if far else -15
        part(r, f"arm_upper_{s}", (sx, -50)).poly(seg((sx, -52), (ex, -36), 13, 11, ext=5), fill)
        r.draw("front").poly(seg((ffx, -48), (ffx, -28), 16, 15, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (ex, -36)).poly(seg((ex, -36), (hx, -10), 11, 10, ext=3), fill)
        r.draw("front").poly(seg((ffx, -28), (ffx, -11), 15, 14, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (hx, -10)).poly([[hx - 6, 0], [hx - 6, -11], [hx + 4, -11], [hx + 6, -5], [hx + 6, 0]],
                                             fill)
        claws(r, "poly", [[hx + 1, -12], [hx + 12, -11], [hx + 19, -6], [hx + 20, 0], [hx + 14, 0], [hx + 12, -5],
                          [hx + 1, -5]], fill, claw)
        r.draw("front").poly([[ffx - 8, 0], [ffx - 8, -13], [ffx + 8, -13], [ffx + 8, 0]], "$fur")
        claws(r, "poly", [[ffx - 6, -6], [ffx + 6, -6], [ffx + 4, 0], [ffx - 4, 0]], "$fur", "$claw")
        r.draw()
        kx = -34 + dx
        hfx = 30 if far else -30
        part(r, f"leg_upper_{s}", (kx, -46)).poly(seg((kx, -48), (kx - 16, -30), 15, 12, ext=5), fill)
        r.draw("front").poly(seg((hfx * 0.9, -38), (hfx, -24), 16, 15, ext=2), "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (kx - 16, -30)).poly(seg((kx - 16, -30), (kx - 10, -10), 12, 10, ext=3), fill)
        r.draw("front").poly(seg((hfx, -24), (hfx, -11), 15, 14, ext=3), "$fur.shade").draw()
        part(r, f"foot_{s}", (kx - 10, -10)).poly([[kx - 16, 0], [kx - 16, -11], [kx - 6, -11], [kx - 4, -5],
                                                   [kx - 4, 0]], fill)
        claws(r, "poly", [[kx - 8, -11], [kx + 2, -9], [kx + 6, -4], [kx + 7, 0], [kx + 1, 0], [kx, -4],
                          [kx - 8, -5]], fill, claw)
        r.draw("front").poly([[hfx - 8, 0], [hfx - 8, -12], [hfx + 8, -12], [hfx + 8, 0]], "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: the real sloth contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    # body: a long shaggy hunched body, the back highest over the hips, ragged fur fringe hanging under the
    # belly
    hips = [[10, -76], [-14, -83], [-38, -84], [-58, -78], [-72, -66], [-78, -52], [-74, -40], [-64, -33],
            [-56, -29], [-48, -32], [-40, -27], [-30, -31], [-20, -27], [-10, -31], [4, -29], [12, -50]]
    part(r, "hips", (-34, -56)).poly(hips, "$fur", smooth=True)
    r.poly([[-64, -33], [-56, -29], [-48, -32], [-40, -27], [-30, -31], [-20, -27], [-10, -31], [4, -29], [4, -36],
            [-20, -35], [-40, -35], [-60, -38]], "$fur.shade", smooth=True, **NONE)
    r.poly([[-44, -80], [-26, -82], [-12, -80], [-28, -78]], "$fur.light", smooth=True, **NONE)
    r.draw("front")
    r.poly(sym([[0, -54], [22, -52], [30, -44], [30, -34], [24, -28], [0, -28]]), "$fur", smooth=True).draw()
    chest = [[-12, -80], [6, -78], [24, -72], [38, -64], [44, -52], [40, -40], [30, -32], [20, -29], [10, -32],
             [0, -28], [-12, -31], [-16, -54]]
    part(r, "chest", (16, -54)).poly(chest, "$fur", smooth=True)
    r.poly([[30, -32], [20, -29], [10, -32], [0, -28], [-12, -31], [-12, -37], [10, -38], [34, -40]], "$fur.shade",
           smooth=True, **NONE)
    r.draw("front")
    r.poly(sym([[0, -60], [14, -58], [20, -50], [21, -38], [16, -30], [0, -29]]), "$fur", smooth=True).draw()
    part(r, "neck", (40, -58)).poly([[32, -70], [46, -68], [54, -58], [50, -46], [36, -46]], "$fur", smooth=True)
    r.draw("front").draw()
    head = [[46, -68], [52, -74], [60, -76], [68, -73], [73, -66], [74, -58], [71, -51], [64, -47], [55, -47],
            [48, -51], [45, -60]]
    part(r, "head", (48, -58)).poly(head, "$fur", smooth=True)
    r.poly([[56, -70], [64, -71], [70, -66], [72, -58], [69, -52], [63, -49], [56, -50], [53, -57], [53, -65]],
           "$face", smooth=True, **NONE)
    r.poly([[70, -65.5], [64, -67.5], [57, -66.5], [50, -63], [51, -60.5], [57, -62.5], [64, -62], [70, -62]],
           "$mask", smooth=True, **NONE)
    r.poly([[52, -73], [60, -75], [64, -74], [56, -72]], "$fur.light", smooth=True, **NONE)
    r.ellipse(71, -57, 2.6, 2.1, "$nose", **NONE)
    r.line([[63.5, -52], [67, -50.5], [70.5, -52.5]], "$line", 1.6)
    r.draw("front")
    r.poly(sym([[0, -76], [10, -74], [16, -67], [17, -58], [14, -50], [7, -46], [0, -45]]), "$fur", smooth=True)
    r.poly(sym([[0, -70], [8, -69], [13, -63], [13, -56], [9, -50], [0, -48]]), "$face", smooth=True, **NONE)
    for s in (-1, 1):
        r.poly([[s * 2.5, -65], [s * 8, -66], [s * 12.5, -62.5], [s * 13, -57], [s * 10.5, -57.5], [s * 8, -61],
                [s * 2.5, -62]], "$mask", smooth=True, **NONE)
    r.poly([[-8, -73], [0, -75], [-3, -73], [-10, -71]], "$fur.light", smooth=True, **NONE)
    r.ellipse(0, -56, 2.8, 2.1, "$nose", **NONE)
    r.line([[-4, -51.5], [0, -50], [4, -51.5]], "$line", 1.6)
    r.draw()
    eyes(r, 64.5, -64.5, (-6.5, 6.5), -63.5, lambda r_, x, y: D._eye_oval(r_, x, y, 34),
         lambda r_, x, y: D._blink(2)(r_, x, y, 34))
    hidden_ears(r, (50, -70), (53, -71))
    part(r, "tail_1", (-74, -52)).poly([[-73, -58], [-81, -56], [-82, -49], [-75, -47]], "$fur", smooth=True)
    r.draw("front").draw()
    for s, dx, far in (("l", -8, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        claw = "$claw.shade" if far else "$claw"
        sx, ex, hx = 30 + dx, 38 + dx, 42 + dx
        ffx = 13 if far else -13
        part(r, f"arm_upper_{s}", (sx, -52))
        r.poly([[sx - 9, -62], [sx + 9, -64], [ex + 6, -32], [ex - 5, -28], [sx - 7, -48]], fill, smooth=True)
        r.draw("front").poly(seg((ffx, -50), (ffx, -26), 11, 10, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (ex, -30)).poly(seg((ex, -31), (hx, -9), 11, 9, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((ffx, -26), (ffx, -9), 10, 9, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (hx, -8))
        r.poly([[hx - 5, -12], [hx + 4, -12], [hx + 7, -7], [hx + 4, -3], [hx - 5, -3], [hx - 6, -8]], fill, smooth=True)
        for k, (cy, ln) in enumerate(((-10, 15), (-7.5, 14), (-5, 12))):
            claws(r, "path", f"M {hx + 3} {cy} Q {hx + 3 + ln * 0.8} {cy - 1} {hx + 3 + ln} {min(0, cy + 10)} "
                   f"Q {hx + 1 + ln * 0.75} {cy + 2.6} {hx + 3} {cy + 2.6} Z", fill, claw)
        r.draw("front").poly([[ffx - 5.5, -3], [ffx - 5.5, -12], [ffx + 5.5, -12], [ffx + 5.5, -3]], "$fur",
                             smooth=True)
        for nx in (ffx - 3.5, ffx, ffx + 3.5):
            claws(r, "poly", [[nx - 1.3, -5], [nx + 1.3, -5], [nx + 0.6, 0], [nx - 0.6, 0]], "$fur", "$claw")
        r.draw()
        kx = -46 + dx * 0.8
        hfx = 28 if far else -28
        thigh = [[kx + 16, -68], [kx + 10, -42], [kx + 4, -26], [kx - 8, -26], [kx - 14, -44], [kx - 16, -62]]
        part(r, f"leg_upper_{s}", (kx, -50)).poly(thigh, fill, smooth=True)
        r.draw("front").poly(seg((hfx, -40), (hfx, -24), 11, 10, ext=2), "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (kx - 2, -27)).poly(seg((kx - 2, -28), (kx + 1, -8), 12, 9, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((hfx, -24), (hfx, -9), 10, 9, ext=3), "$fur.shade", smooth=True).draw()
        part(r, f"foot_{s}", (kx + 1, -8))
        r.poly([[kx - 5, -11], [kx + 5, -11], [kx + 8, -6], [kx + 5, -2], [kx - 5, -2], [kx - 6, -7]], fill,
               smooth=True)
        for cy, ln in ((-8.5, 11), (-5.5, 10)):
            claws(r, "path", f"M {kx + 4} {cy} Q {kx + 4 + ln * 0.8} {cy - 1} {kx + 4 + ln} {min(0, cy + 8.5)} "
                   f"Q {kx + 2 + ln * 0.75} {cy + 2.4} {kx + 4} {cy + 2.4} Z", fill, claw)
        r.draw("front").poly([[hfx - 5, -2], [hfx - 5, -11], [hfx + 5, -11], [hfx + 5, -2]], "$fur.shade",
                             smooth=True)
        for nx in (hfx - 2.5, hfx + 2.5):
            claws(r, "poly", [[nx - 1.2, -4], [nx + 1.2, -4], [nx + 0.5, 0], [nx - 0.5, 0]], "$fur.shade",
                  "$claw.shade")
        r.draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#c49a5e", "face": "#fff3dc", "mask": "#6b4a2e", "nose": "#4a2f22", "claw": "#f3e3c3",
                "eye": "#2b2118", "line": "#523a1c"},
    "simple": {"fur": "#c4955a", "face": "#f6e4c4", "mask": "#80593a", "nose": "#4a2f22", "claw": "#f3e3c3",
               "eye": "#2b2118", "line": "#7a5a34"},
    "professional": {"fur": "#9c7c58", "face": "#eadbbf", "mask": "#5a4030", "nose": "#2e1f18", "claw": "#e4d6b8",
                     "eye": "#262b33", "line": "#4a3a26"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _size(r) -> dict:
    """Real size: REAL_H on all fours; w = the drawn length, d = the front view's width, at the drawing's ratio."""
    x0, y0, x1, y1 = bounds(r.shapes())
    fr = [s for p in r.data["parts"] for s in ((p.get("swaps") or {}).get("front") or {}).get("shapes") or []]
    fx0, _fy0, fx1, _fy1 = bounds(fr)
    k = REAL_H / max(1.0, y1 - y0)
    return {"h": REAL_H, "w": round((x1 - x0) * k), "d": round((fx1 - fx0) * k)}


def _build_body(style: str) -> Rig:
    """One style of the sloth: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Sloth", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r = DRAW[style](r)
    r.asset(size_cm=_size(r))
    r.data["description"] = (f"{style.capitalize()} three-toed sloth on all fours: a hunched shaggy grey-brown body, "
                             "a pale face with dark eye stripes and a smile, long arms with long hooked claws; side "
                             "view facing right; front view; crawls slowly, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "sloth"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"sloth-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
