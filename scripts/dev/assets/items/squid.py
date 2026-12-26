#!/usr/bin/env python3
"""The squid in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r, P) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded soft blobs and pill arms, simple faceted card pieces and straight-cut arms, professional a
real-ratio torpedo with spots, suckers and a gloss).

    python scripts/dev/assets/items/squid.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/squid.py --style simple --save  # check, and save when the self-check is clear

Fish template (items row template fish, shadow none: it lives in the water), side view facing right, hanging
upright with its arm tips at y 0: hips (root) = the long pointed mantle leaning back; fin_top = the arrowhead fin
pair at the mantle tip (behind it); head = the head band at the mantle's base with the big eye; the two long
tentacles with their clubs are the template's swimming chains: tail_1 -> tail_2 -> tail_3 = the back tentacle,
arm_front_1 -> 2 -> 3 (std tail_1 .. tail_3 too, a phase lag) = the front one; fin_r = the near short arms,
fin_l = the far short arms (shade tone). The built-in swim clip sweeps both tentacles and paddles the arms.
Colour variant red. Rig coords face right, y down, ground at y 0, x 0 under the body.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent, even, fillet, spline  # noqa: E402

META = dict(id="squid", name="squid", emoji="1F991", group="animals_nature", subgroup="animal-marine",
            tags=["squid", "animal", "marine", "sea", "ocean", "tentacles", "mollusc", "calamari"], kind="creature",
            template="fish", plan="finned", drawn="side", main="body", tier=2)

SKELETON = {
    "hips": (None, 0), "fin_top": ("hips", -2), "fin_l": ("hips", -4), "tail_1": ("hips", 4),
    "tail_2": ("tail_1", 3), "tail_3": ("tail_2", 2), "fin_r": ("hips", 5), "head": ("hips", 8),
    "eye_r": ("head", 9),
}
FRONT_ARM = {"arm_front_1": ("hips", 7.2), "arm_front_2": ("arm_front_1", 7.1), "arm_front_3": ("arm_front_2", 7.0)}
FRONT_IDS = tuple(FRONT_ARM)
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z)


def dense(ctrl, n):
    import snake as SN
    return SN.dense(ctrl, n)


def band(pts, **kw):
    import snake as SN
    return SN.band(pts, **kw)


def chain(r, ctrl, n, fill_part, ids=("tail_1", "tail_2", "tail_3")):
    """A tentacle along its centre line cut into three chained pieces (joints at control points 0 / 2 / 4), std
    tail_1 .. tail_3; each piece runs past the next joint under the piece after it, so a bend never opens a notch.
    fill_part(std name, centre points)."""
    pts, at = dense(ctrl, n)
    reach = max(1, n // 2)
    cuts = {"tail_1": (0, 2), "tail_2": (2, 4), "tail_3": (4, len(ctrl) - 1)}
    for pid, (std, (i0, i1)) in zip(ids, cuts.items()):
        a, b = at[i0], min(len(pts) - 1, at[i1] + (reach if std != "tail_3" else 0))
        if pid == std:
            part(r, pid, pts[at[i0]][:2])
        else:
            parent, z = FRONT_ARM[pid]
            r.part(pid, [round(pts[at[i0]][0], 2), round(pts[at[i0]][1], 2)], parent=parent, std=std, z=z,
                   lag=0.18)
        fill_part(std, pts[a:b + 1])


def suckers(pts, side, every, k=0.55):
    """Points along a tentacle's underside (side = +1 / -1 normal), one per ``every`` samples, with the width."""
    out = []
    for i in range(max(1, every // 2), len(pts) - 1, every):
        x0, y0 = pts[i - 1][:2]
        x1, y1, w = pts[i]
        x2, y2 = pts[i + 1][:2]
        dx, dy = x2 - x0, y2 - y0
        L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L * side, dx / L * side
        out.append((x1 + nx * w / 2 * k, y1 + ny * w / 2 * k, w))
    return out


def turn(pts, base, deg):
    """Local mantle coords (x across, y along the axis, tip at -length) turned by deg about the base point."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[round(base[0] + x * c - y * s, 2), round(base[1] + x * s + y * c, 2)] for x, y in pts]


# ── per-style proportions: joints, mantle (base, length, half width, lean), arm centre lines (x, y, width) ───
PROPS = {
    "rounded": {
        "hips": (2, -70), "head": (4, -62), "eye": (20, -64), "base": (4, -62), "len": 96, "hw": 30, "lean": -13,
        "fin": (14, 52, 34),
        "back": [(-12, -50, 13), (-28, -36, 11), (-46, -24, 10), (-60, -12, 9), (-74, -9, 14), (-88, -15, 14),
                 (-90, -28, 9)],
        "front": [(22, -50, 13), (40, -36, 11), (58, -24, 10), (72, -12, 9), (86, -9, 14), (100, -15, 14),
                  (102, -28, 9)],
        "near": [[(0, -50, 15), (-4, -30, 13), (-6, -14, 11), (0, -4, 9)],
                 [(10, -50, 15), (18, -30, 13), (28, -16, 11), (38, -12, 9)]],
        "far": [[(-6, -52, 14), (-18, -32, 12), (-28, -20, 10), (-32, -8, 8)]],
    },
    "simple": {
        "hips": (2, -70), "head": (4, -62), "eye": (20, -66), "base": (4, -62), "len": 100, "hw": 28, "lean": -13,
        "fin": (14, 50, 36),
        "back": [(-12, -50, 12), (-28, -36, 10), (-46, -24, 9), (-60, -12, 8), (-74, -8, 13), (-88, -14, 13),
                 (-90, -28, 7)],
        "front": [(22, -50, 12), (40, -36, 10), (58, -24, 9), (72, -12, 8), (86, -8, 13), (100, -14, 13),
                  (102, -28, 7)],
        "near": [[(0, -50, 14), (-4, -30, 12), (-6, -14, 10), (0, -4, 8)],
                 [(10, -50, 14), (18, -30, 12), (28, -16, 10), (38, -12, 8)]],
        "far": [[(-6, -52, 13), (-18, -32, 11), (-28, -20, 9), (-32, -8, 7)]],
    },
    "professional": {
        "hips": (2, -66), "head": (4, -58), "eye": (18, -60), "base": (4, -58), "len": 118, "hw": 21, "lean": -12,
        "fin": (10, 40, 40),
        "back": [(-8, -46, 9), (-24, -34, 8), (-42, -24, 7), (-58, -12, 6), (-72, -7, 10), (-86, -12, 10),
                 (-90, -24, 5)],
        "front": [(18, -46, 9), (36, -34, 8), (54, -24, 7), (70, -12, 6), (84, -7, 10), (98, -12, 10),
                  (102, -24, 5)],
        "near": [[(-2, -46, 10), (-6, -28, 9), (-8, -14, 7), (-4, -4, 5)],
                 [(6, -46, 10), (10, -28, 9), (16, -14, 7), (24, -6, 5)],
                 [(14, -46, 10), (24, -30, 9), (34, -20, 7), (44, -16, 5)]],
        "far": [[(-6, -48, 9), (-16, -30, 8), (-24, -18, 7), (-28, -8, 5)],
                [(10, -48, 9), (16, -30, 8), (22, -16, 7), (30, -10, 5)]],
    },
}


def fin_pts(P):
    """The arrowhead fin pair round the mantle tip (local coords): top past the tip, the two wing points, bottom."""
    ext, span, down = P["fin"]
    L = P["len"]
    return [(0, -L - ext), (-span, -L + down), (0, -L + down * 1.8), (span, -L + down)]


# ── rounded: an egg mantle, a soft arrowhead fin, a round head band, chunky pill arms and club tentacles ───

def draw_rounded(r, P):
    import _rounded as RD
    base, L, hw, lean = P["base"], P["len"], P["hw"], P["lean"]
    mid = turn([(0, -L / 2)], base, lean)[0]
    part(r, "hips", P["hips"]).ellipse(mid[0], mid[1], hw, L / 2 + 4, "$body", rotate=lean)
    part(r, "fin_top", turn([(0, -L + 20)], base, lean)[0])
    r.poly(even(fillet(turn(fin_pts(P), base, lean), [12, 10, 8, 10]), 3), "$body", smooth=True)
    part(r, "fin_l", P["far"][0][0])
    for ctrl in P["far"]:
        r.poly(even(band(dense(ctrl, 6)[0]), 3), "$body.shade", smooth=True)

    def fill(pid, seg):
        r.poly(even(band(seg), 3), "$body", smooth=True)
        if pid == "tail_3":
            for x, y, w in suckers(seg, 1, 5)[:2]:
                r.circle(x, y, max(3.0, w * 0.2), "$sucker", **NONE)
    chain(r, P["back"], 6, fill)
    part(r, "fin_r", P["near"][0][0])
    for ctrl in P["near"]:
        r.poly(even(band(dense(ctrl, 6)[0]), 3), "$body", smooth=True)
    chain(r, P["front"], 6, fill, FRONT_IDS)
    ex, ey = P["eye"]
    part(r, "head", P["head"]).ellipse(6, -58, 26, 15, "$body")
    r.circle(ex - 1, ey, 13, "$body")
    r.line([[22, -47], [33, -48]], "$line", 3.2)
    part(r, "eye_r", (ex, ey))
    RD.eye(r, ex, ey, 6.5, 8.5)
    r.draw("closed")
    RD.closed_eye(r, ex, ey, 6.5)
    r.draw()
    return r


# ── simple: a faceted torpedo with a chord shade, a sharp rhombus fin, a block head band, straight-cut arms ───

def _facets(cx, cy, rx, ry, n, a0=0.0):
    return [[round(cx + rx * math.cos(math.radians(a0 + 360 * k / n)), 2),
             round(cy + ry * math.sin(math.radians(a0 + 360 * k / n)), 2)] for k in range(n)]


def draw_simple(r, P):
    import dog as D
    base, L, hw, lean = P["base"], P["len"], P["hw"], P["lean"]

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)

    mantle = turn([(-hw * 0.8, 6), (-hw, -L * 0.25), (-hw * 0.92, -L * 0.6), (-hw * 0.5, -L * 0.88), (0, -L),
                   (hw * 0.5, -L * 0.88), (hw * 0.92, -L * 0.6), (hw, -L * 0.25), (hw * 0.8, 6)], base, lean)
    part(r, "hips", P["hips"])
    shaded(mantle, turn([(hw * 0.05, 10)], base, lean)[0], turn([(hw * 0.75, -L)], base, lean)[0])
    part(r, "fin_top", turn([(0, -L + 20)], base, lean)[0])
    r.poly(turn(fin_pts(P), base, lean), "$body")
    part(r, "fin_l", P["far"][0][0])
    for ctrl in P["far"]:
        r.poly(band(dense(ctrl, 2)[0], cap="facet"), "$body.shade")

    def fill(pid, seg):
        r.poly(band(seg, cap="facet"), "$body")
    chain(r, P["back"], 2, fill)
    part(r, "fin_r", P["near"][0][0])
    for ctrl in P["near"]:
        r.poly(band(dense(ctrl, 2)[0], cap="facet"), "$body")
    chain(r, P["front"], 2, fill, FRONT_IDS)
    ex, ey = P["eye"]
    part(r, "head", P["head"])
    head = [[-24, -68], [-14, -78], [16, -82], [34, -76], [38, -56], [32, -40], [-20, -38], [-28, -52]]
    shaded(head, (0, -32), (46, -64))
    r.poly(_facets(ex - 1, ey, 13, 13, 8, 22.5), "$body")
    r.line([[22, -47], [33, -48]], "$line", 3.0)
    part(r, "eye_r", (ex, ey))
    D._eye_plain(r, ex, ey, 70)
    r.draw("closed")
    D._blink(2.8)(r, ex, ey, 70)
    r.draw()
    return r


# ── professional: a real-ratio squid: a long torpedo mantle, a slim fin pair, eight thin arms and two long ───

def draw_professional(r, P):
    import dog as D
    base, L, hw, lean = P["base"], P["len"], P["hw"], P["lean"]
    prof = [(-hw * 0.82, 6), (-hw, -L * 0.2), (-hw * 0.96, -L * 0.5), (-hw * 0.7, -L * 0.78), (-hw * 0.28, -L * 0.95),
            (0, -L), (hw * 0.28, -L * 0.95), (hw * 0.7, -L * 0.78), (hw * 0.96, -L * 0.5), (hw, -L * 0.2),
            (hw * 0.82, 6)]
    part(r, "hips", P["hips"]).poly(even(spline(turn(prof, base, lean), per=6), 2.5), "$body", smooth=True)
    shade = [(hw * 0.35, 4), (hw * 0.62, -L * 0.2), (hw * 0.6, -L * 0.5), (hw * 0.42, -L * 0.76),
             (hw * 0.18, -L * 0.92), (hw * 0.6, -L * 0.78), (hw * 0.9, -L * 0.5), (hw * 0.94, -L * 0.2),
             (hw * 0.76, 4)]
    r.poly(even(spline(turn(shade, base, lean), per=5), 2.5), "$body.shade", smooth=True, **NONE)
    for x, y, rx, ry in ((-8, -0.3, 3.4, 2.6), (6, -0.42, 3, 2.2), (-10, -0.6, 3.2, 2.4), (4, -0.7, 2.8, 2.2),
                         (-4, -0.84, 2.6, 2), (-12, -0.2, 2.6, 2), (8, -0.18, 2.6, 2)):
        cx, cy = turn([(x, L * y)], base, lean)[0]
        r.ellipse(cx, cy, rx, ry, "$spot", rotate=lean, **NONE)
    gl = turn([(-hw * 0.7, -L * 0.42), (-hw * 0.55, -L * 0.72), (-hw * 0.4, -L * 0.72), (-hw * 0.5, -L * 0.42)],
              base, lean)
    r.poly(even(spline(gl, per=5), 2), "$body.light", smooth=True, **NONE)
    part(r, "fin_top", turn([(0, -L + 20)], base, lean)[0])
    r.poly(even(fillet(turn(fin_pts(P), base, lean), [6, 5, 4, 5]), 2.5), "$body", smooth=True)
    part(r, "fin_l", P["far"][0][0])
    for ctrl in P["far"]:
        r.poly(even(band(dense(ctrl, 6)[0]), 2.5), "$body.shade", smooth=True)

    def fill(pid, seg):
        r.poly(even(band(seg), 2.5), "$body", smooth=True)
        if pid == "tail_3":
            for x, y, w in suckers(seg, 1, 3, k=0.45)[:4]:
                if w >= 6:
                    r.ellipse(x, y, max(1.6, w * 0.17), max(1.4, w * 0.15), "$sucker", **NONE)
    chain(r, P["back"], 6, fill)
    part(r, "fin_r", P["near"][0][0])
    for ctrl in P["near"]:
        pts = dense(ctrl, 6)[0]
        r.poly(even(band(pts), 2.5), "$body", smooth=True)
    chain(r, P["front"], 6, fill, FRONT_IDS)
    ex, ey = P["eye"]
    head = [[-18, -60], [-12, -68], [6, -70], [20, -72], [30, -66], [32, -54], [24, -44], [-6, -42], [-16, -48]]
    part(r, "head", P["head"]).poly(even(spline(head + [head[0]], per=5), 2.5), "$body", smooth=True)
    r.poly([[-14, -48], [4, -45], [22, -45], [30, -52], [26, -46], [12, -43], [-6, -43]], "$body.shade",
           smooth=True, **NONE)
    r.line([[20, -47], [29, -48]], "$line", 1.6)
    part(r, "eye_r", (ex, ey))
    r.ellipse(ex, ey, 7.5, 7.2, "$iris", **NONE)
    D._eye_oval(r, ex, ey, 70)
    r.draw("closed")
    r.ellipse(ex, ey, 7.5, 7.2, "$iris", **NONE)
    D._blink(2)(r, ex, ey, 70)
    r.draw()
    return r


COLOURS = {
    "rounded": {"body": "#ff7f98", "sucker": "#fff3dc", "eye": "#2b2118", "line": "#5c1426"},
    "simple": {"body": "#f77d95", "sucker": "#fff3dc", "eye": "#2b2118", "line": "#8e2e44"},
    "professional": {"body": "#d47a8a", "sucker": "#f8e2e4", "spot": "#a84a58", "iris": "#e9d6c4",
                     "eye": "#262b33", "line": "#55262f"},
}
VARIANTS = {
    "rounded": {"red": {"body": "#e8443a", "line": "#5a1410"}},
    "simple": {"red": {"body": "#e8443a", "line": "#8a2a22"}},
    "professional": {"red": {"body": "#c94a3f", "spot": "#8e2e26", "line": "#501e19"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
# a common squid hanging upright: about 45 cm from the fin tip to the tentacle clubs; w = the drawn club
# spread
SIZE = {"rounded": {"h": 45, "w": 50}, "simple": {"h": 45, "w": 50}, "professional": {"h": 45, "w": 46}}


def _build_body(style: str) -> Rig:
    r = Rig("Squid", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r, PROPS[style])
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["merge_outline"] = ["fin_l", "fin_top", "tail_1", "fin_r", "arm_front_1"]
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} squid hanging upright, long pointed mantle with its fin pair "
                             "on top, big eye, short arms and two long club tentacles below, side view facing right; "
                             "swims (the tentacles sweep, the arms paddle), blinks, talks.")
    r.ground()
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "squid"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"squid-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
