#!/usr/bin/env python3
"""The snake in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r, J) + build(style), as
items/mouse.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded overlapping pills, simple faceted blocks, professional real-ratio tapered
contours).

    python scripts/dev/assets/items/snake.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/snake.py --style simple --save  # check, and save when the self-check is clear

Snake template (side view only, facing right): hips (root, the body's middle, lying on the ground) -> tail_1 ..
tail_4 back along the ground, tapering to a tip that curls up; neck rises from the front of the body in an S to a
raised head (template neck; the built-in idle / flinch / tail_wag clips follow tail_1..tail_4, so the tail has four
pieces). Extra part tongue (no std): a forked tongue flicks out in state tongue_out (state tongue_in = as drawn).
Colour variants recolour the whole skin (green = as drawn, brown, yellow).
Rig coords face right, y down, ground at y 0, x 0 under the body.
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

META = dict(id="snake", name="snake", emoji="1F40D", group="animals_nature", subgroup="animal-reptile",
            tags=["snake", "animal", "reptile", "serpent", "viper", "python", "slither"], kind="creature",
            template="snake", plan="slithering", drawn="side", main="body", tier=1)

SKELETON = {
    "hips": (None, 0), "tail_1": ("hips", -2), "tail_2": ("tail_1", -3), "tail_3": ("tail_2", -4),
    "tail_4": ("tail_3", -5), "neck": ("hips", 2), "head": ("neck", 4), "tongue": ("head", 3), "eye_r": ("head", 8),
}
TAIL = ("tail_1", "tail_2", "tail_3", "tail_4")
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid == "tongue" else pid, z=z)


def _unit(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


def tongue(r, at, draw_out):
    """The forked tongue: empty at rest, drawn in its "out" swap (state tongue_out)."""
    part(r, "tongue", at)
    r.draw("out")
    draw_out(r, *at)
    r.draw()


def states(r):
    r.state("tongue_in", {"tongue": {"swap": "plain"}})
    r.state("tongue_out", {"tongue": {"swap": "out"}})


# ── shared structure: the spine (centre line tip -> head joint, with widths) cut into the skeleton's parts ───

KNOT = {"tail_4": 1, "tail_3": 3, "tail_2": 5, "tail_1": 7, "neck": 9, "head": 13}
RANGE = {"tail_4": (0, 1), "tail_3": (1, 3), "tail_2": (3, 5), "tail_1": (5, 7), "hips": (7, 9), "neck": (9, 13)}


def dense(ctrl, n):
    """Catmull-Rom through the control points (x, y, w); n samples per span; returns [(x, y, w)] and the index
    of each control point in it."""
    if n <= 1:
        return [tuple(c) for c in ctrl], list(range(len(ctrl)))
    out, at = [], []
    P = [ctrl[0]] + list(ctrl) + [ctrl[-1]]
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        at.append(len(out))
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            xy = [0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                         + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)]
            out.append((xy[0], xy[1], p1[2] + (p2[2] - p1[2]) * t))
    at.append(len(out))
    out.append(tuple(ctrl[-1]))
    return out, at


def band(pts, cap="round", k0=None, k1=None, side=0):
    """Outline of a tube along pts [(x, y, w)]: both sides plus end caps (round: half circles, facet: half
    hexagons)."""
    norms = []
    for i in range(len(pts)):
        a, b = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
        ux, uy = _unit(a, b)
        norms.append((-uy, ux))
    if side:
        L, R = [], []
        for (x, y, w), (nx, ny) in zip(pts, norms):
            sgn = 1 if (ny > 0.3 or (ny > -0.3 and nx > 0)) else -1
            sgn *= side
            L.append([round(x + nx * sgn * w / 2 * k1, 2), round(y + ny * sgn * w / 2 * k1, 2)])
            R.append([round(x + nx * sgn * w / 2 * k0, 2), round(y + ny * sgn * w / 2 * k0, 2)])
        return L + R[::-1]
    left = [[x + nx * w / 2, y + ny * w / 2] for (x, y, w), (nx, ny) in zip(pts, norms)]
    right = [[x - nx * w / 2, y - ny * w / 2] for (x, y, w), (nx, ny) in zip(pts, norms)]

    def end(p, q, n):
        ux, uy = _unit(q, p)
        h = p[2] / 2
        ang = math.atan2(uy, ux)
        if cap == "facet":
            return [[p[0] + h * math.cos(ang + t), p[1] + h * math.sin(ang + t)] for t in (-1.05, -0.35, 0.35, 1.05)]
        return [[p[0] + h * math.cos(ang - math.pi / 2 + math.pi * k / n), p[1] + h * math.sin(ang - math.pi / 2
                                                                                                + math.pi * k / n)]
                for k in range(1, n)]
    out = left + end(pts[-1], pts[-2], 8) + right[::-1] + end(pts[0], pts[1], 8)
    return [[round(x, 2), round(y, 2)] for x, y in out]


def body(r, ctrl, hips_at, n, cap, fill_part):
    """The skeleton's body parts along the spine; fill_part(pid, pts) draws one part's shapes."""
    pts, at = dense(ctrl, n)
    reach = max(1, n // 3)  # samples a piece reaches into its parent (so a bend never opens a notch)
    for pid in ("hips", "tail_1", "tail_2", "tail_3", "tail_4", "neck"):
        i0, i1 = RANGE[pid]
        a, b = at[i0], at[i1]
        if pid == "neck":
            a = max(0, a - reach)
        elif pid != "hips":
            b = min(len(pts) - 1, b + reach)
        seg = [list(q) for q in pts[a:b + 1]]
        if pid in ("hips", "tail_1", "tail_2", "tail_3"):
            seg[0][2] *= 0.86
        if pid == "hips":
            seg[-1][2] *= 0.86
        joint = hips_at if pid == "hips" else pts[at[KNOT[pid]]][:2]
        part(r, pid, joint)
        fill_part(pid, seg)
    return pts[at[KNOT["head"]]][:2]


# ── a stack of loops (drawing "loop" of hips, tail_1, tail_2; the coiling-up clip lays them on each other) ──

LOOP_AT = {"hips": 0.0, "tail_1": 2.6, "tail_2": 4.4}  # units the clip moves each one's joint forward
LOOP_STEP = 1.35  # units from one loop down to the next
LOOP_WIDE = {"hips": 3.0, "tail_1": 3.7, "tail_2": 4.3}  # half widths, units


def loops(r, draw, wide=1.0):
    """draw(r, outline(n), cx, cy, rx, ry): one loop seen from the side; n points, even angles."""
    at = {p["id"]: p["joint"] for p in r.data["parts"]}
    u = -at["hips"][1]
    for k, (pid, ahead) in enumerate(LOOP_AT.items()):
        cx, cy = -ahead * u, -u + k * LOOP_STEP * u
        rx, ry = LOOP_WIDE[pid] * u * wide, u * 1.02

        def outline(n, cx=cx, cy=cy, rx=rx, ry=ry):
            out = []
            for i in range(n):
                a = math.tau * (i + 0.5) / n
                c, s_ = math.cos(a), math.sin(a)
                out.append([round(cx + math.copysign(abs(c) ** 0.6, c) * rx, 2),
                            round(cy + math.copysign(abs(s_) ** 0.85, s_) * ry, 2)])
            return out
        r.on(pid, "loop")
        draw(r, outline, cx, cy, rx, ry)
        r.on(pid)


# ── rounded: one soft bent pill per piece, a big round head, flat bright green, thick deep ink ───

R_SPINE = [(-136, -22, 8), (-122, -11, 13), (-104, -10, 17), (-88, -11, 19), (-80, -29, 21), (-62, -42, 22),
           (-44, -30, 24), (-34, -14, 26), (-4, -14, 28), (26, -14, 28), (44, -22, 27), (53, -42, 26),
           (54, -62, 25), (50, -86, 24)]


def draw_rounded(r):
    import _rounded as RD
    from outis_anim import even

    def fill(pid, seg):
        r.poly(even(band(seg), 3), "$body", smooth=True)
        if pid == "neck":
            r.poly(even(band(seg[5:-6], k0=0.15, k1=0.65, side=1), 2.5), "$belly", smooth=True, **NONE)
    n3 = body(r, R_SPINE, (0, -14), 6, "round", fill)
    part(r, "head", n3).ellipse(58, -94, 24, 18, "$body", rotate=-6)
    r.ellipse(80, -90, 13, 11, "$body", rotate=-6)
    r.line([[91, -86], [80, -83.5], [66, -85]], "$line", 3.1)
    eye(r, (62, -100), lambda r_, x, y: r_.ellipse(x, y, 5.2, 6.4, "$eye", **NONE).circle(x + 1.8, y - 2.4, 3.1,
                                                                                         "#ffffff", **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 5.2))
    tongue(r, (90, -88), lambda r_, x, y: (
        r_.capsule((x - 2, y), (x + 14, y + 1), 3.2, 3, "$fork", **NONE),
        r_.capsule((x + 13, y + 1), (x + 21, y - 5), 3, 3, "$fork", **NONE),
        r_.capsule((x + 13, y + 1), (x + 21, y + 7), 3, 3, "$fork", **NONE)))
    loops(r, lambda r_, outline, cx, cy, rx, ry: r_.poly(even(outline(40), 3), "$body", smooth=True))
    return r


# ── simple: straight-sided faceted pieces (cut card), crisp corners, one straight-chord shade lower right ───

S_SPINE = [(-146, -22, 7), (-128, -10, 14), (-108, -10, 17), (-92, -11, 19), (-84, -30, 21), (-64, -44, 22),
           (-46, -32, 23), (-36, -13, 25), (-4, -13, 26), (28, -13, 26), (46, -22, 25), (55, -42, 24),
           (56, -62, 23), (52, -88, 22)]


def draw_simple(r):
    import dog as D

    def shaded(pts, a, b):
        r.poly(pts, "$body")
        _, dark = chord_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, "$body.shade", **NONE)

    def fill(pid, seg):
        outline = band(seg, cap="facet")
        if pid == "hips":
            shaded(outline, (-60, -8.5), (60, -7.5))
        elif pid == "neck":
            shaded(outline, (40, 4), (80, -40))
            r.poly(band(seg[3:-2], k0=0.1, k1=0.7, side=1), "$belly", **NONE)
        else:
            r.poly(outline, "$body")
    n3 = body(r, S_SPINE, (0, -13), 2, "facet", fill)
    head = [[36, -92], [44, -106], [60, -112], [78, -108], [92, -98], [96, -90], [92, -83], [76, -79], [56, -78],
            [42, -82]]
    part(r, "head", n3)
    shaded(head, (40, -70), (100, -96))
    r.line([[93, -86], [80, -83], [64, -84.5]], "$line", 3.3)
    eye(r, (66, -100), lambda r_, x, y: D._eye_plain(r_, x, y, 54), lambda r_, x, y: D._blink(2.8)(r_, x, y, 54))
    tongue(r, (94, -88), lambda r_, x, y: r_.poly(
        [[x - 3, y - 2], [x + 12, y - 2], [x + 20, y - 7], [x + 22, y - 4], [x + 15, y + 1], [x + 22, y + 6],
         [x + 20, y + 9], [x + 12, y + 3], [x - 3, y + 3]], "$fork", **NONE))
    loops(r, lambda r_, outline, cx, cy, rx, ry: shaded(outline(12), (cx - rx, cy + ry * 0.45), (cx + rx, cy + ry * 0.2)))
    return r


# ── professional: a slim real snake, small head, thin ink, pale throat edge, shade + gloss ───

P_SPINE = [(-184, -13, 4), (-158, -6, 11), (-134, -7, 13), (-112, -8, 15), (-100, -24, 16), (-80, -36, 17),
           (-60, -26, 18), (-46, -10, 19), (-8, -10, 20), (30, -10, 20), (48, -18, 19), (57, -36, 18),
           (58, -56, 16.5), (56, -82, 14)]


def draw_professional(r):
    import dog as D

    def fill(pid, seg):
        r.poly(band(seg), "$body")
        if pid == "hips":
            r.ellipse(-10, -16.5, 14, 2, "$body.light", **NONE)
        elif pid == "neck":
            r.poly(band(seg[6:-5], k0=0.3, k1=0.85, side=1), "$belly")
            r.poly(band(seg[8:-6], k0=0.4, k1=0.85, side=-1), "$body.shade", **NONE)
    n3 = body(r, P_SPINE, (0, -10), 6, "round", fill)
    head = [[40, -80], [44, -90], [54, -96], [68, -97], [82, -94], [92, -88], [94, -83], [90, -79], [78, -76],
            [62, -74], [48, -74]]
    part(r, "head", n3).poly(head, "$body", smooth=True)
    r.poly([[48, -74], [62, -74], [78, -76], [90, -79], [84, -76], [68, -75.5]], "$body.shade", smooth=True, **NONE)
    r.ellipse(62, -93, 8, 1.8, "$body.light", rotate=-4, **NONE)
    r.line([[93, -81.5], [82, -80], [70, -80.5]], "$line", 1.6)
    eye(r, (74, -88), lambda r_, x, y: D._eye_oval(r_, x, y, 50), lambda r_, x, y: D._blink(1.8)(r_, x, y, 34))
    tongue(r, (93, -82), lambda r_, x, y: r_.poly(
        [[x - 3, y - 1.2], [x + 12, y - 1.2], [x + 18, y - 5.5], [x + 19.5, y - 4], [x + 14, y], [x + 19.5, y + 4],
         [x + 18, y + 5.5], [x + 12, y + 1.2], [x - 3, y + 1.2]], "$fork", **NONE))
    loops(r, lambda r_, outline, cx, cy, rx, ry: r_.poly(outline(40), "$body", smooth=True)
          .ellipse(cx - rx * 0.35, cy + ry * 0.05, rx * 0.3, 1.8, "$body.light", **NONE), wide=1.65)
    return r


COLOURS = {
    "rounded": {"body": "#5cc46a", "belly": "#fff3dc", "fork": "#e8443a", "eye": "#2b2118", "line": "#1f4a24"},
    "simple": {"body": "#5cc46a", "belly": "#fff3dc", "fork": "#e8443a", "eye": "#2b2118", "line": "#357a40"},
    "professional": {"body": "#4e9a58", "belly": "#ecd98f", "fork": "#c94a3f", "eye": "#262b33",
                     "line": "#1f3e23"},
}
VARIANTS = {
    "rounded": {"brown": {"body": "#c98a4b", "line": "#4a2a12"}, "yellow": {"body": "#ffd23f", "line": "#5a4410"}},
    "simple": {"brown": {"body": "#c98a4b", "line": "#7a4e24"}, "yellow": {"body": "#ffd23f", "line": "#8a6a18"}},
    "professional": {"brown": {"body": "#975f3c", "line": "#3c2618"}, "yellow": {"body": "#e2b843", "line": "#5a4818"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 40, "w": 85, "d": 12}, "simple": {"h": 40, "w": 88, "d": 12},
        "professional": {"h": 40, "w": 115, "d": 10}}


def _build_body(style: str) -> Rig:
    r = Rig("Snake", "snake", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    states(r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["gait"] = "slither"
    r.data["description"] = (f"{style.capitalize()} green snake lying on the ground with its head raised in an S, "
                             "side view facing right; tail chain sways, tongue flicks (states tongue_in / "
                             "tongue_out), blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "snake"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"snake-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
