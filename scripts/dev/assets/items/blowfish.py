#!/usr/bin/env python3
"""The blowfish in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/tropical_fish.py. Only the skeleton (part ids, parents, z), joint names, metadata and the puff states
are shared; every style builds its own bodies (rounded soft blob ball with soft cone spines, simple faceted
cut-card ball with crisp spikes, professional real-ratio ball with fine needles, spots and a gloss).

    python scripts/dev/assets/items/blowfish.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/blowfish.py --style simple --save  # check, save when the self-check is clear

Fish template (side view only, facing right): hips (root, the puffed ball) -> head (the blunt face end, same fill);
tail_1 (peduncle) -> tail_2 -> tail_3 (the tail fan), bent by the built-in swim clip; fin_top (small back fin set
far back), fin_r (near side fin, pale, on the body); fin_l (far side fin) hidden behind the ball (empty pivot). Extra part
fin_low (no std): the belly fin under the back fin. States: puffed (as drawn) and deflated (the ball squashed to a
slim oval, back / belly fins following its edge, the root lowered so the lowest point stays on y 0).
No ground shadow (water: items row). Rig coords face right, y down, lowest point on y 0.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import (Rig, bounds, chord_split, clip, crescent, ellipse_points, even, fillet,  # noqa: E402
                        in_px, soft)

META = dict(id="blowfish", name="blowfish", emoji="1F421", group="animals_nature", subgroup="animal-marine",
            tags=["blowfish", "pufferfish", "puffer", "fish", "animal", "marine", "sea", "swim", "spiky"],
            kind="creature", template="fish", plan="finned", drawn="side", main="body", tier=2)

SKELETON = {
    "hips": (None, 0), "fin_l": ("hips", -4), "fin_top": ("hips", -1), "fin_low": ("hips", -1),
    "tail_1": ("hips", -2), "tail_2": ("tail_1", -3), "tail_3": ("tail_2", -4), "head": ("hips", 2),
    "jaw": ("head", 3), "fin_r": ("hips", 5), "eye_r": ("head", 8),
}
NONE = {"stroke": "none"}
CY = -66
DEFLATE = 0.7


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid == "fin_low" else pid, z=z)


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


def at(cx, cy, rx, ry, deg):
    """A point on an ellipse rim, angle in degrees counter-clockwise from the right (y up on screen)."""
    a = math.radians(deg)
    return (round(cx + rx * math.cos(a), 2), round(cy - ry * math.sin(a), 2))


def shrink(pts, k, c=None):
    if c is None:
        c = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    return [(round(c[0] + (p[0] - c[0]) * k, 2), round(c[1] + (p[1] - c[1]) * k, 2)) for p in pts]


def draw_rounded(r):
    import _rounded as RD
    rx, ry, spike, half = 50, 48, 12, 9
    spikes = (52, 74, 96, 118, 146, 214, 242, 264, 286, 308)
    pts = []
    for i in range(120):
        d = i * 3
        near = min(abs(((d - s) + 180) % 360 - 180) for s in spikes)
        lift = spike * max(0.0, 1 - near / half)
        pts.append(at(0, CY, rx + lift, ry + lift, d))
    part(r, "hips", (0, CY)).poly(even(fillet(pts, 2.5), 3), "$body", smooth=True)
    win = ellipse_points(0, CY, rx - 5, ry - 5, n=40)
    belly = clip([(-80, CY + 14), (80, CY + 14), (80, 0), (-80, 0)], win)
    if belly:
        r.poly(belly, "$belly", **NONE)
    for x, y, s in ((-24, -96, 6), (-4, -103, 5.5), (-8, -84, 5), (-36, -78, 5.5)):
        r.ellipse(x, y, s, s * 0.9, "$spot", **NONE)
    part(r, "fin_top", (-30, -102)).poly(soft([(-16, -104), (-30, -130), (-50, -130), (-50, -108), (-40, -98)], 7),
                                         "$fin", smooth=True)
    part(r, "fin_low", (-30, -30)).poly(soft([(-16, -28), (-30, -2), (-50, -2), (-50, -24), (-40, -34)], 7),
                                        "$fin", smooth=True)
    part(r, "tail_1", (-44, CY)).capsule((-36, CY), (-60, CY), 14, 10, "$body")
    part(r, "tail_2", (-58, CY)).capsule((-56, CY), (-68, CY), 10, 8, "$fin")
    part(r, "tail_3", (-66, CY)).poly(soft([(-62, CY - 6), (-80, CY - 28), (-98, CY - 30), (-104, CY - 14),
                                            (-96, CY), (-104, CY + 14), (-98, CY + 30), (-80, CY + 28),
                                            (-62, CY + 6)], 8), "$fin", smooth=True)
    part(r, "head", (30, CY)).ellipse(36, CY - 6, 22, 20, "$body")
    r.line([[69, CY + 7], [60, CY + 7.5]], "$line", 3.2)
    part(r, "jaw", (56, CY + 6)).ellipse(60, CY + 6, 9, 8, "$belly")
    part(r, "fin_r", (12, CY + 2)).poly(soft([(14, CY - 2), (-2, CY - 18), (-14, CY - 12), (-12, CY + 6),
                                              (12, CY + 6)], 5), "$fin", smooth=True, **NONE)
    eye(r, (40, CY - 14), lambda r_, x, y: r_.ellipse(x, y, 7, 8, "$eye", **NONE).circle(x + 2.4, y - 3, 2.8,
                                                                                         "#ffffff", **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 7))
    return r


def draw_simple(r):
    import dog as D
    rx, ry, n = 50, 48, 14
    step = 360 / n
    corners = [at(0, CY, rx, ry, step / 2 + k * step) for k in range(n)]
    spiky = set()
    for k in range(n):
        mid = (k * step + step) % 360
        if 40 < mid < 160 or 200 < mid < 320:
            spiky.add(k)
    pts = []
    for k in range(n):
        a, b = corners[k], corners[(k + 1) % n]
        pts.append(a)
        if k in spiky:
            mid = (step / 2 + k * step) + step / 2
            tip = at(0, CY, rx + 14, ry + 14, mid)
            pts += [(round(a[0] + (b[0] - a[0]) * 0.28, 2), round(a[1] + (b[1] - a[1]) * 0.28, 2)), tip,
                    (round(a[0] + (b[0] - a[0]) * 0.72, 2), round(a[1] + (b[1] - a[1]) * 0.72, 2))]
    chord = ((-60, -14), (60, -64))
    part(r, "hips", (0, CY)).poly(pts, "$body")
    _, dark = chord_split(corners, *chord, least=7)
    if dark:
        r.poly(dark, "$body.shade", **NONE)
    belly = clip([(-80, CY + 16), (80, CY + 16), (80, 0), (-80, 0)], shrink(corners, 0.9, (0, CY)))
    if belly:
        lit, dk = chord_split(belly, *chord, least=7)
        r.poly(lit or belly, "$belly", **NONE)
        if dk:
            r.poly(dk, "$belly.shade", **NONE)
    for x, y, s in ((-24, -96, 6), (-4, -102, 5.5), (-8, -84, 5), (-36, -78, 5.5)):
        r.poly([at(x, y, s, s, 30 + 60 * i) for i in range(6)], "$spot", **NONE)
    part(r, "fin_top", (-30, -100)).poly([(-14, -104), (-28, -132), (-52, -128), (-44, -98)], "$fin")
    part(r, "fin_low", (-30, -32)).poly([(-14, -28), (-28, 0), (-52, -4), (-44, -34)], "$fin")
    part(r, "tail_1", (-44, CY)).poly([(-36, CY - 14), (-60, CY - 10), (-60, CY + 10), (-36, CY + 14)], "$body")
    part(r, "tail_2", (-58, CY)).poly([(-56, CY - 10), (-68, CY - 8), (-68, CY + 8), (-56, CY + 10)], "$fin")
    part(r, "tail_3", (-66, CY)).poly([(-62, CY - 8), (-84, CY - 32), (-102, CY - 28), (-96, CY), (-102, CY + 28),
                                       (-84, CY + 32), (-62, CY + 8)], "$fin")
    head = [(18, -96), (34, -94), (48, -84), (58, -72), (62, -60), (60, CY + 16), (18, CY + 16)]
    part(r, "head", (30, CY)).poly(head, "$body")
    _, dk = chord_split(head, (30, -48), (70, -80), least=7)
    if dk:
        r.poly(dk, "$body.shade", **NONE)
    r.line([[69, -58.5], [59, -58]], "$line", 3.2)
    part(r, "jaw", (56, -58)).poly([(54, -66), (69, -64), (69, -52), (54, -50)], "$belly")
    part(r, "fin_r", (12, CY + 2)).poly([(14, CY - 2), (-6, CY - 20), (-14, CY - 4), (12, CY + 6)], "$fin",
                                        **NONE)
    eye(r, (42, CY - 14), lambda r_, x, y: D._eye_plain(r_, x, y, 80), lambda r_, x, y: D._blink(2.8)(r_, x, y, 80))
    return r


def draw_professional(r):
    import dog as D
    rx, ry = 46, 44
    needles = [40 + i * 14 for i in range(9)] + [204 + i * 14 for i in range(9)]
    pts = []
    for i in range(180):
        d = i * 2
        near = min(abs(((d - s) + 180) % 360 - 180) for s in needles)
        lift = 9 * max(0.0, 1 - near / 4.5)
        pts.append(at(0, CY, rx + lift, ry + lift, d))
    part(r, "hips", (0, CY)).poly(pts, "$body")
    win = ellipse_points(0, CY, rx - 2, ry - 2, n=48)
    belly = clip([(-80, CY + 12), (80, CY + 12), (80, 0), (-80, 0)], win)
    if belly:
        r.poly(belly, "$belly", **NONE)
    r.poly(crescent(0, CY, rx - 3, ry - 3, 40, 150, 7), "$belly.shade", smooth=True, **NONE)
    for x, y, s in ((-28, -88, 3.2), (-14, -100, 3.4), (2, -104, 3), (-20, -80, 3), (-36, -74, 3.2),
                    (-4, -90, 3), (12, -96, 2.8), (-30, -60, 2.8)):
        r.ellipse(x, y, s, s * 0.85, "$spot", **NONE)
    r.ellipse(-20, -96, 11, 3, "$body.light", rotate=-32, **NONE)
    part(r, "fin_top", (-32, -96)).poly([(-20, -102), (-26, -116), (-38, -122), (-48, -116), (-46, -98)], "$fin",
                                        smooth=True)
    part(r, "fin_low", (-32, -36)).poly([(-20, -30), (-26, -16), (-38, -10), (-48, -16), (-46, -34)], "$fin",
                                        smooth=True)
    part(r, "tail_1", (-40, CY)).poly([(-34, CY - 12), (-58, CY - 8), (-58, CY + 8), (-34, CY + 12)], "$body",
                                      smooth=True)
    part(r, "tail_2", (-56, CY)).poly([(-54, CY - 8), (-66, CY - 7), (-66, CY + 7), (-54, CY + 8)], "$fin",
                                      smooth=True)
    part(r, "tail_3", (-64, CY)).poly([(-60, CY - 7), (-76, CY - 22), (-92, CY - 26), (-98, CY - 12), (-94, CY),
                                       (-98, CY + 12), (-92, CY + 26), (-76, CY + 22), (-60, CY + 7)], "$fin",
                                      smooth=True)
    head = [(16, -100), (32, -96), (46, -86), (56, -74), (62, -64), (60, -56), (54, CY + 12), (16, CY + 12)]
    part(r, "head", (30, CY)).poly(head, "$body", smooth=True)
    r.line([[70, -59], [62, -59]], "$line", 1.6)
    part(r, "jaw", (58, -59)).poly([(64, -68), (70, -64), (70, -54), (64, -50), (56, -52), (56, -66)], "$belly",
                                   smooth=True)
    part(r, "fin_r", (12, CY + 2)).poly([(14, CY - 1), (2, CY - 10), (-12, CY - 16), (-16, CY - 8), (-12, CY + 2),
                                         (12, CY + 5)], "$fin", smooth=True, **NONE)
    for k in (-1, 0, 1):
        r.poly([(10, CY + 2 + k), (-12, CY - 7 + k * 6), (-12, CY - 5.5 + k * 6), (10, CY + 3 + k)], "$fin.shade",
               **NONE)
    eye(r, (40, CY - 16), lambda r_, x, y: D._eye_oval(r_, x, y, 96), lambda r_, x, y: D._blink(1.8)(r_, x, y, 70))
    return r


COLOURS = {
    "rounded": {"body": "#f0b040", "belly": "#fff3dc", "spot": "#a8642a", "fin": "#ffd23f", "eye": "#2b2118",
                "line": "#5a3a10"},
    "simple": {"body": "#f6bc3c", "belly": "#fff3dc", "spot": "#9a6230", "fin": "#ffd23f", "eye": "#2b2118",
               "line": "#8a6418"},
    "professional": {"body": "#d9ab4a", "belly": "#f8efdc", "spot": "#8a5a34", "fin": "#e2c46a",
                     "eye": "#262b33", "line": "#56421a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
H_CM = 20


def _puff_states(r):
    """puffed = as drawn; deflated = the ball squashed to DEFLATE of its height about its centre, the back / belly
    fins following its edge, the root lowered so the lowest point stays on y 0."""
    hips = next(p for p in r.data["parts"] if p["id"] == "hips")
    jy = hips["joint"][1]
    ball = bounds(hips["shapes"])
    fl = next(p for p in r.data["parts"] if p["id"] == "fin_low")
    low = bounds(fl["shapes"])
    half = (ball[3] - ball[1]) / 2
    move = half * (1 - DEFLATE)
    before = max(ball[3], low[3]) - jy
    after = max((ball[3] - jy) * DEFLATE, low[3] - jy - move)
    drop = round(before - after, 2)
    r.state("puffed", {"hips": {"scale_y": 1, "y": in_px(0)}, "fin_top": {"y": in_px(0)},
                       "fin_low": {"y": in_px(0)}})
    r.state("deflated", {"hips": {"scale_y": DEFLATE, "y": in_px(drop)}, "fin_top": {"y": in_px(round(move, 2))},
                         "fin_low": {"y": in_px(round(-move, 2))}})


def _build_body(style: str) -> Rig:
    r = Rig("Blowfish", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r = DRAW[style](r)
    part(r, "fin_l", (12, CY + 2))
    r.data["merge_outline"] = ["head", "jaw"]
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0), 1), "d": round(H_CM * 0.8)},
            **META)
    _puff_states(r)
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} blowfish (pufferfish) puffed into a spiky golden-yellow ball "
                             "with brown spots, a cream belly, small fins and a tail fan, side view facing right; "
                             "swims (tail chain bends), blinks, opens its mouth; states puffed (rest) and deflated "
                             "(a slim oval).")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "blowfish"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"blowfish-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
