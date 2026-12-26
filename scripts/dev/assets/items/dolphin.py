#!/usr/bin/env python3
"""The dolphin in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/snake.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded overlapping egg / circle / pills, simple faceted straight-sided blocks,
professional the real streamlined contour).

    python scripts/dev/assets/items/dolphin.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/dolphin.py --style simple --save  # check, and save when the self-check is clear

Fish template (side view only, facing right): hips (root, the trunk) -> head (melon + beak); tail_1 (tail stock)
-> tail_2 (narrow peduncle) -> tail_3 (the flukes): the built-in swim clip bends that chain, which for a dolphin
is the real up-and-down fluke beat; fin_top (dorsal fin), fin_r (near flipper, in front), fin_l (far flipper, shade,
behind). Lives in water: no ground shadow (items row shadow none); the near flipper tip is the lowest point (y 0).
Colour variants recolour the whole skin. Rig coords face right, y down, ground at y 0, x 0 under the body.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="dolphin", name="dolphin", emoji="1F42C", group="animals_nature", subgroup="animal-marine",
            tags=["dolphin", "animal", "marine", "sea", "ocean", "mammal", "flipper", "swim"], kind="creature",
            template="fish", plan="finned", drawn="side", main="body", tier=1)

SKELETON = {
    "hips": (None, 0), "tail_1": ("hips", -1), "tail_2": ("tail_1", -2), "tail_3": ("tail_2", -3),
    "fin_top": ("hips", -2), "fin_l": ("hips", -5), "head": ("hips", 2), "fin_r": ("hips", 4), "eye_r": ("head", 8),
}
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z)


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


# ── shared geometry helper: a streamlined body as a top and a bottom profile (y at x), cut into pieces ───

def _at(ctrl, x, linear=False):
    """y of the profile at x (control points sorted by x; Catmull-Rom, or straight between them)."""
    if x <= ctrl[0][0]:
        return ctrl[0][1]
    if x >= ctrl[-1][0]:
        return ctrl[-1][1]
    i = max(k for k in range(len(ctrl) - 1) if ctrl[k][0] <= x)
    (x1, y1), (x2, y2) = ctrl[i], ctrl[i + 1]
    t = (x - x1) / ((x2 - x1) or 1)
    if linear:
        return y1 + (y2 - y1) * t
    y0 = ctrl[i - 1][1] if i > 0 else y1
    y3 = ctrl[i + 2][1] if i + 2 < len(ctrl) else y2
    return 0.5 * (2 * y1 + (-y0 + y2) * t + (2 * y0 - 5 * y1 + 4 * y2 - y3) * t * t
                  + (-y0 + 3 * y1 - 3 * y2 + y3) * t ** 3)


def piece(top, bot, x0, x1, xs=None, k0=1.0, k1=1.0, cap=(1.0, 1.0), linear=False, n_cap=6):
    if xs is None:
        n = max(2, int(abs(x1 - x0) / 3))
        xs = [x0 + (x1 - x0) * i / n for i in range(n + 1)]
    else:
        xs = sorted({x0, x1, *[x for x in xs if x0 < x < x1]})

    def k(x):
        f = 1.0
        if k0 != 1.0:
            f = min(f, k0 + (1 - k0) * min(1.0, (x - x0) / 14))
        if k1 != 1.0:
            f = min(f, k1 + (1 - k1) * min(1.0, (x1 - x) / 14))
        return f

    T, B = [], []
    for x in xs:
        yt, yb = _at(top, x, linear), _at(bot, x, linear)
        c, h = (yt + yb) / 2, (yb - yt) / 2 * k(x)
        T.append((x, c - h))
        B.append((x, c + h))

    def arc(a, b, bulge, side):
        cx, cy, ry = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, abs(b[1] - a[1]) / 2
        rx = ry * bulge
        out = []
        for i in range(1, n_cap):
            t = math.pi * i / n_cap
            ang = -math.pi / 2 + t if side > 0 else math.pi / 2 + t
            out.append((cx + rx * math.cos(ang) * (1 if side > 0 else 1), cy + ry * math.sin(ang)))
        return out if (side > 0) == (a[1] < b[1]) else out[::-1]
    pts = T + arc(T[-1], B[-1], cap[1], 1) + B[::-1] + arc(B[0], T[0], cap[0], -1)
    return [[round(x, 2), round(y, 2)] for x, y in pts]


def strip(top, bot, x0, x1, frac, inset=0.6, linear=False, xs=None):
    """A band along the underside between x0 and x1: from the bottom profile (inset px inside) up frac(x) of the
    body's thickness (belly patch, underside shade)."""
    if xs is None:
        n = max(2, int(abs(x1 - x0) / 3))
        xs = [x0 + (x1 - x0) * i / n for i in range(n + 1)]
    lo, hi = [], []
    for x in xs:
        yt, yb = _at(top, x, linear), _at(bot, x, linear)
        lo.append((x, yb - inset))
        hi.append((x, yb - inset - max(0.0, frac(x)) * (yb - yt)))
    return [[round(x, 2), round(y, 2)] for x, y in hi + lo[::-1]]


def _ramp(x, a, b):
    return max(0.0, min(1.0, (x - a) / ((b - a) or 1)))


# ── rounded: an egg trunk, a big round melon with a snout blob, tapering pills, soft fins; bright toy blue ───

def draw_rounded(r):
    import _rounded as RD

    def soft(pts, fill, **kw):
        r.poly(even(pts, 3), fill, smooth=True, **kw)
    part(r, "fin_l", (36, -30))
    soft([[26, -36], [42, -36], [40, -22], [30, -9], [20, -3], [14, -6], [18, -20]], "$body.shade")
    part(r, "tail_3", (-110, -70))
    soft([[-102, -76], [-116, -82], [-130, -92], [-144, -103], [-152, -100], [-149, -88], [-138, -73],
          [-149, -60], [-155, -48], [-148, -43], [-132, -52], [-116, -62], [-102, -66]], "$body")
    part(r, "tail_2", (-84, -62)).capsule((-82, -62), (-110, -70), 15, 9, "$body")
    part(r, "tail_1", (-50, -55)).capsule((-46, -55), (-86, -62), 24, 15, "$body")
    part(r, "fin_top", (-10, -86))
    soft([[-30, -83], [-33, -98], [-38, -114], [-32, -120], [-20, -112], [-6, -100], [8, -89], [6, -82]], "$body")
    part(r, "hips", (0, -52)).ellipse(0, -52, 66, 38, "$body", rotate=-3)
    r.ellipse(12, -32, 42, 12, "$underside", rotate=-4, **NONE)
    part(r, "head", (40, -52)).circle(58, -60, 33, "$body")
    r.ellipse(96, -50, 21, 12.5, "$body", rotate=4)
    r.ellipse(78, -42, 22, 6.5, "$underside", rotate=-6, **NONE)
    r.line([[115, -48.5], [101, -47.5], [87, -49.5]], "$line", 3.6)
    eye(r, (74, -64), lambda r_, x, y: r_.ellipse(x, y, 6, 7.4, "$eye", **NONE).circle(x + 2.1, y - 3, 3.45, "#ffffff", **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 6))
    part(r, "fin_r", (48, -30))
    soft([[38, -36], [56, -36], [54, -22], [44, -8], [32, 0], [26, -3], [30, -18]], "$body")
    return r


# ── simple: straight-sided faceted blocks (cut card), crisp fork flukes, one straight-chord shade ───

S_TOP = [(-122, -60), (-100, -63), (-70, -72), (-35, -84), (5, -88), (40, -86), (62, -82), (76, -74), (86, -64),
         (92, -57), (104, -55), (112, -53)]
S_BOT = [(-122, -54), (-100, -50), (-70, -38), (-35, -24), (5, -18), (40, -20), (66, -28), (84, -37), (100, -42),
         (112, -44)]
S_BELLY = [(-52, -42), (-10, -38), (54, -39), (84, -44), (100, -47.5), (112, -48)]
S_XS = [x for x, _ in S_TOP] + [x for x, _ in S_BOT]


def draw_simple(r):
    import dog as D
    T, Bt = S_TOP, S_BOT

    def body(x0, x1, **kw):
        return piece(T, Bt, x0, x1, xs=S_XS, linear=True, n_cap=2, **kw)

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=6)
        if dark:
            r.poly(dark, f"{fill}.shade", **NONE)

    part(r, "fin_l", (44, -28)).poly([[34, -34], [52, -33], [48, -20], [32, -4], [24, -3], [26, -16]], "$body.shade")
    part(r, "tail_3", (-116, -57)).poly(
        [[-108, -61.5], [-124, -61.2], [-140, -76], [-156, -96], [-150, -78], [-142, -60], [-152, -42], [-158, -26],
         [-140, -40], [-124, -52.5], [-108, -53]], "$body")
    part(r, "tail_2", (-90, -56)).poly(body(-120, -76, k1=0.8), "$body")
    part(r, "tail_1", (-50, -55)).poly(body(-96, -40, k1=0.8), "$body")
    part(r, "fin_top", (-18, -84)).poly([[-40, -80], [-46, -100], [-52, -120], [-40, -114], [-22, -100],
                                         [-4, -88], [10, -84]], "$body")
    hips = body(-58, 56)
    part(r, "hips", (0, -52))
    shaded(hips, (-70, -26), (70, -36))
    def level(x):
        yt, yb = _at(T, x, True), _at(Bt, x, True)
        return max(0.0, (yb - _at(S_BELLY, x, True)) / ((yb - yt) or 1))
    belly = strip(T, Bt, -52, 54, level, linear=True, xs=[-52, -35, -10, 5, 30, 54])
    shaded(belly, (-70, -26), (70, -36), "$underside")
    head = body(30, 112, cap=(0.05, 1.0))
    part(r, "head", (42, -52))
    shaded(head, (40, -32), (118, -50))
    throat = strip(T, Bt, 30, 110, level, linear=True, xs=[30, 40, 66, 84, 100, 110])
    shaded(throat, (40, -32), (118, -50), "$underside")
    r.line([[110, -50], [98, -49.5], [86, -51]], "$line", 3.6)
    eye(r, (78, -62), lambda r_, x, y: D._eye_plain(r_, x, y, 50), lambda r_, x, y: D._blink(2.6)(r_, x, y, 50))
    part(r, "fin_r", (56, -28)).poly([[46, -34], [64, -33], [60, -18], [44, -3], [36, 0], [38, -14]], "$body")
    return r


# ── an underside shade and a gloss streak ─────────────────────────────────

P_TOP = [(-142, -61), (-120, -62), (-100, -64), (-75, -69), (-45, -77), (-10, -81), (25, -80), (55, -75), (76, -69),
         (90, -63), (98, -57), (110, -55), (124, -53)]
P_BOT = [(-142, -56), (-120, -54), (-100, -50), (-75, -43), (-45, -31), (-10, -23), (25, -22), (55, -27),
         (76, -35), (92, -41), (104, -44.5), (124, -46)]


def draw_professional(r):
    import dog as D
    T, Bt = P_TOP, P_BOT

    def smooth(pts, fill, **kw):
        r.poly(even(pts, 2.5), fill, smooth=True, **kw)

    part(r, "fin_l", (48, -30))
    smooth([[40, -34], [54, -33], [52, -24], [44, -12], [30, -3], [26, -5], [30, -18]], "$body.shade")
    part(r, "tail_3", (-132, -59))
    smooth([[-122, -62.2], [-138, -62.4], [-152, -76], [-166, -88], [-178, -97], [-174, -86], [-166, -72],
            [-160, -61], [-167, -50], [-178, -38], [-164, -40], [-150, -48], [-138, -54.5], [-122, -55.6]], "$body")
    smooth([[-160, -60], [-166, -51], [-174, -41], [-164, -43], [-152, -50]], "$body.shade", **NONE)
    part(r, "tail_2", (-100, -57))
    smooth(piece(T, Bt, -140, -86, k1=0.8), "$body")
    part(r, "tail_1", (-54, -55))
    smooth(piece(T, Bt, -108, -42, k1=0.8), "$body")
    smooth(strip(T, Bt, -104, -50, lambda x: 0.22 * _ramp(x, -104, -80)), "$body.shade", **NONE)
    part(r, "fin_top", (-12, -78))
    smooth([[-34, -76], [-38, -90], [-42, -104], [-47, -115], [-36, -111], [-22, -101], [-8, -91], [6, -83],
            [14, -78]], "$body")
    smooth([[-44, -110], [-36, -108], [-26, -100], [-34, -98], [-40, -103]], "$body.shade", **NONE)
    hips = piece(T, Bt, -62, 62)
    part(r, "hips", (0, -52))
    smooth(hips, "$body")
    smooth(strip(T, Bt, -58, 60, lambda x: 0.42 * _ramp(x, -58, -14)), "$underside", **NONE)
    smooth(strip(T, Bt, -40, 60, lambda x: 0.1 * _ramp(x, -40, -20)), "$underside.shade", **NONE)
    r.ellipse(8, -74.5, 26, 2.6, "$body.light", rotate=-1.5, **NONE)
    head = piece(T, Bt, 36, 124, cap=(0.05, 0.9))
    part(r, "head", (48, -51))
    smooth(head, "$body")
    smooth(strip(T, Bt, 36, 121, lambda x: 0.42 if x < 98 else 0.42 + 0.1 * _ramp(x, 98, 110)), "$underside", **NONE)
    smooth(strip(T, Bt, 40, 100, lambda x: 0.1), "$underside.shade", **NONE)
    r.ellipse(72, -67, 9, 2.2, "$body.light", rotate=18, **NONE)
    r.line([[125, -49.8], [110, -49.2], [96, -50.6]], "$line", 1.6)
    eye(r, (86, -58.5), lambda r_, x, y: D._eye_oval(r_, x, y, 56), lambda r_, x, y: D._blink(1.8)(r_, x, y, 36))
    part(r, "fin_r", (58, -30))
    smooth([[48, -36], [66, -34], [66, -26], [58, -14], [46, -3], [38, 0], [37, -6], [40, -20]], "$body")
    return r


COLOURS = {
    "rounded": {"body": "#4a9df0", "underside": "#eaf5ff", "eye": "#1d2633", "line": "#143468"},
    "simple": {"body": "#4f9ae6", "underside": "#eaf5ff", "eye": "#1d2633", "line": "#1c4f85"},
    "professional": {"body": "#7f97ac", "underside": "#e4e9ed", "eye": "#262b33", "line": "#333c45"},
}
VARIANTS = {
    "rounded": {"grey": {"body": "#9aa3ad", "line": "#2e3338"}, "pink": {"body": "#ff8fa3", "line": "#6a1f2e"}},
    "simple": {"grey": {"body": "#9aa3ad", "line": "#4d555e"}, "pink": {"body": "#ff8fa3", "line": "#a33a50"}},
    "professional": {"blue": {"body": "#3a7cc4", "line": "#173251"}, "pink": {"body": "#d98a9a", "line": "#57373e"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 95, "w": 216, "d": 55}, "simple": {"h": 95, "w": 228, "d": 55},
        "professional": {"h": 95, "w": 257, "d": 55}}


def _build_body(style: str) -> Rig:
    r = Rig("Dolphin", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["merge_outline"] = ["fin_top", "fin_l", "fin_r", "tail_1", "tail_2", "tail_3"]
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} dolphin swimming, side view facing right: streamlined body, "
                             "melon and short beak with a smile line, curved dorsal fin, flippers, flukes; the "
                             "swim clip beats the flukes up and down, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "dolphin"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"dolphin-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
