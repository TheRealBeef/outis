#!/usr/bin/env python3
"""Leafless tree (a bare winter tree, emoji 1FABE) in rounded / simple / professional from one shared structure
(Manual/Agent/Guides/Making assets prompt): SKELETON, PROPS per style, one shared limb layout (LIMBS),
draw_<style>(r, J, P), build(style). A flared trunk forks into a leader and two main limbs, each limb with a
side branch; twigs at the top. States bare / snowy (snow caps along the limbs, a drift at the roots).

    python scripts/dev/assets/items/leafless_tree.py                        # every style: check sheets
    python scripts/dev/assets/items/leafless_tree.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the trunk. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet, ribbon  # noqa: E402

META = dict(id="leafless_tree", name="leafless tree", emoji="1FABE", tier=1, group="animals_nature",
            subgroup="plant-other", tags=["tree", "leafless", "bare", "winter", "autumn", "dead tree", "plant",
                                          "nature", "branches"],
            kind="plant", template="plant", size_cm={"h": 600, "w": 580}, drawn="side", main="bark",
            aliases=["bare tree", "winter tree", "dead tree", "leafless"])

SKELETON = {
    "roots": (None, 1, None), "stem_1": ("roots", 0, None), "stem_2": ("stem_1", 1, 0.12),
    "stem_3": ("stem_1", 1, 0.12), "stem_4": ("stem_1", 2, 0.1), "stem_5": ("stem_2", -1, 0.22),
    "stem_6": ("stem_3", 1, 0.22), "leaf": ("stem_4", 3, 0.25),
}
STD = {k: k for k in SKELETON if k != "roots"}
SNOW_PARTS = ("roots", "stem_2", "stem_3", "stem_5")

LIMBS = {
    "stem_1": ([(0, 0), (1.2, -18), (0, -40)], 15, 10),
    "stem_2": ([(-1, -38), (-12, -50), (-25, -61), (-34, -78)], 8.5, 3.2),
    "stem_3": ([(1, -38), (13, -48), (27, -57), (39, -70)], 8.5, 3.2),
    "stem_4": ([(0, -38), (-1.5, -58), (1.5, -78), (0, -92)], 7.5, 3.2),
    "stem_5": ([(-17, -54), (-31, -55), (-44, -60)], 4.8, 2.4),
    "stem_6": ([(19, -52), (22, -66), (25, -84)], 4.8, 2.4),
}
TWIGS = [(-8, -100), (0, -103), (8, -99)]


def scaled(P, pts):
    k = P["H"] / 100
    return [(round(x * k * P.get("sx", 1.0), 2), round(y * k, 2)) for x, y in pts]


def joints(P):
    J = {"roots": (0, 0)}
    for pid, (pts, _, _) in LIMBS.items():
        J[pid] = scaled(P, pts)[0]
    J["stem_1"] = (0, -P["H"] * 0.04)
    J["leaf"] = scaled(P, [(0, -88)])[0]
    return J


def part(r, J, pid, **kw):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag, **kw)


def limb(P, pid):
    pts, w0, w1 = LIMBS[pid]
    k = P["H"] / 100 * P["wk"]
    return scaled(P, pts), w0 * k, w1 * k


def up_normal(a, b):
    """The unit normal of a -> b that points up (y negative)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / d, dx / d
    return (nx, ny) if ny <= 0 else (-nx, -ny)


def snow_line(c, w0, w1, frac=(0.2, 0.92)):
    """Centre line of a snow cap lying on top of a limb: the limb's centre line resampled and lifted by its half
    width (the cap's centre sits on the limb's top edge), between the fractions frac of its length."""
    pts = even(c, 2.0, closed=False)
    n = len(pts) - 1
    i0, i1 = int(n * frac[0]), max(int(n * frac[0]) + 2, int(n * frac[1]))
    out = []
    for i in range(i0, i1 + 1):
        a, b = pts[max(0, i - 1)], pts[min(n, i + 1)]
        nx, ny = up_normal(a, b)
        w = (w0 + (w1 - w0) * i / n) / 2
        if abs(b[1] - a[1]) > abs(b[0] - a[0]) * 1.5:
            if len(out) > 2:
                break
            out = []
            continue
        out.append((pts[i][0] + nx * w * 1.05, pts[i][1] + ny * w * 1.05))
    return out


def caps(r, c, w0, w1, fill, **kw):
    n = len(c) - 1
    for i in range(n):
        ra = (w0 + (w1 - w0) * i / n) / 2
        rb = (w0 + (w1 - w0) * (i + 1) / n) / 2
        r.capsule(list(c[i]), list(c[i + 1]), ra, rb, fill, **kw)


def draw_rounded(r, J, P):
    H = P["H"]
    for name in (None, "snow"):
        part(r, J, "roots") if name is None else r.draw(name)
        flare = [(-30, 0), (-16, -7), (-12, -24), (12, -24), (16, -7), (30, 0)]
        r.poly(even(fillet(flare, [3, 8, 6, 6, 8, 3]), 2.5), "$bark", smooth=True)
        if name:
            r.poly(even(fillet([(-44, 0), (-36, -11), (-12, -15), (12, -15), (36, -11), (44, 0)], 8), 2.5), "$snow",
                   smooth=True)
    for pid in ("stem_1", "stem_4", "stem_2", "stem_3", "stem_5", "stem_6"):
        c, w0, w1 = limb(P, pid)
        fill = "$bark.shade" if pid == "stem_5" else "$bark"
        for name in ((None, "snow") if pid in SNOW_PARTS else (None,)):
            part(r, J, pid) if name is None else r.draw(name)
            if pid == "stem_1":
                caps(r, [(0, -w0 / 2)] + c[1:], w0, w1, fill)
            else:
                caps(r, c, w0, w1, fill)
            if name:
                s = snow_line(c, w0, w1)
                caps(r, [s[0], s[len(s) // 2], s[-1]], w0 * 0.5, w1 * 0.6, "$snow")
        r.draw()
    part(r, J, "leaf")
    tx, ty = J["leaf"]
    k = H / 100
    for x, y in TWIGS[::2]:
        r.capsule([tx, ty], [x * k, y * k], 3.0, 2.4, "$bark")


def quad_limb(c, w0, w1, cut=True):
    """Straight-sided tapered limb along the centre line (no smoothing): a flat end at the base, a short point at
    the tip."""
    return ribbon(c, w0, w1, tip=w1 * 0.9 if cut else 0)


def draw_simple(r, J, P):
    H = P["H"]
    for name in (None, "snow"):
        part(r, J, "roots") if name is None else r.draw(name)
        r.poly([(-22, 0), (-8, -16), (8, -16), (22, 0)], "$bark")
        r.poly([(4, -16), (8, -16), (22, 0), (10, 0)], "$bark.shade", stroke="none")
        if name:
            r.poly([(-36, 0), (-28, -9), (-10, -12), (12, -12), (30, -9), (38, 0)], "$snow")
    c, w0, w1 = limb(P, "stem_1")
    part(r, J, "stem_1")
    trunk = [(-w0 / 2, 0), (-w1 / 2, c[-1][1] - 4), (w1 / 2, c[-1][1] - 4), (w0 / 2, 0)]
    r.poly(trunk, "$bark")
    _, dark = chord_split(trunk, (w0 * 0.05, 0), (w1 * 0.25, c[-1][1] - 4), least=3)
    if dark:
        r.poly(dark, "$bark.shade", stroke="none")
    for pid in ("stem_4", "stem_2", "stem_3", "stem_5", "stem_6"):
        c, w0, w1 = limb(P, pid)
        fill = "$bark.shade" if pid == "stem_5" else "$bark"
        for name in ((None, "snow") if pid in SNOW_PARTS else (None,)):
            part(r, J, pid) if name is None else r.draw(name)
            r.poly(quad_limb(c, w0, w1), fill)
            if name:
                s = snow_line(c, w0, w1)
                s = [s[0], s[len(s) // 3], s[2 * len(s) // 3], s[-1]]
                r.poly(ribbon(s, w0 * 0.55, w1 * 0.7, tip=w1 * 0.6), "$snow")
        r.draw()
    part(r, J, "leaf")
    tx, ty = J["leaf"]
    k = H / 100
    for x, y in TWIGS[::2]:
        r.poly(ribbon([(tx, ty + 3), (x * k, y * k)], 5.0, 3.0, tip=2.5), "$bark")


def twig_fork(c, w1, k, spread=28, length=0.16):
    """Two short twigs forking off a limb's tip: centre lines from the tip, turned +- spread degrees."""
    (ax, ay), (bx, by) = c[-2], c[-1]
    a = math.atan2(by - ay, bx - ax)
    out = []
    for s in (-1, 1):
        aa = a + math.radians(spread * s)
        L = length * k * (1.0 if s < 0 else 0.75)
        out.append([(bx - math.cos(a) * 2, by - math.sin(a) * 2), (bx + math.cos(aa) * L, by + math.sin(aa) * L)])
    return out


def draw_professional(r, J, P):
    H = P["H"]
    k = H
    for name in (None, "snow"):
        part(r, J, "roots") if name is None else r.draw(name)
        r.path("M-24,0 C-15,-1 -9,-5 -8,-18 L8,-18 C9,-5 15,-1 24,0 Z", "$bark")
        r.path("M3,-18 L8,-18 C9,-5 15,-1 24,0 L10,0 C9,-6 5,-12 3,-18 Z", "$bark.shade", stroke="none")
        if name:
            r.poly(even([(-38, 0), (-32, -7), (-18, -11), (-8, -10), (0, -12), (10, -10), (22, -11), (34, -7), (40, 0)],
                        3), "$snow", smooth=True)
    c, w0, w1 = limb(P, "stem_1")
    part(r, J, "stem_1")
    trunk = ribbon(even([(0, -4)] + c[1:] + [(c[-1][0], c[-1][1] - 6)], 3, False), w0, w1)
    r.poly(trunk, "$bark", smooth=True)
    r.poly(ribbon(even([(w0 * 0.22, -4), (w0 * 0.2 + 1, c[1][1]), (w1 * 0.2, c[-1][1] - 2)], 3, False),
                  w0 * 0.42, w1 * 0.38), "$bark.shade", smooth=True, stroke="none")
    r.poly(ribbon(even([(-w0 * 0.24, -6), (-w0 * 0.22 + 1, c[1][1]), (-w1 * 0.22, c[-1][1] - 2)], 3, False),
                  w0 * 0.14, w1 * 0.1), "$bark.light", smooth=True, stroke="none")
    for pid in ("stem_4", "stem_2", "stem_3", "stem_5", "stem_6"):
        c, w0, w1 = limb(P, pid)
        fill = "$bark.shade" if pid == "stem_5" else "$bark"
        forks = [] if pid == "stem_4" else twig_fork(c, w1, k)
        for name in ((None, "snow") if pid in SNOW_PARTS else (None,)):
            part(r, J, pid) if name is None else r.draw(name)
            r.poly(ribbon(even(c, 3, False), w0, w1, tip=w1 * 0.5), fill, smooth=True)
            for f in forks:
                r.poly(ribbon(f, w1 * 0.8, w1 * 0.45, tip=1.5), fill)
            if name:
                s = snow_line(c, w0, w1, frac=(0.15, 0.85))
                r.poly(ribbon(even(s, 3, False), w0 * 0.55, w1 * 0.65, tip=w1 * 0.4), "$snow", smooth=True)
        r.draw()
    part(r, J, "leaf")
    tx, ty = J["leaf"]
    kk = H / 100
    for x, y in TWIGS:
        r.poly(ribbon([(tx, ty + 3), ((tx + x * kk) / 2, (ty + y * kk) / 2 - 1), (x * kk, y * kk)], 3.2, 1.8,
                      tip=1.5), "$bark")


PROPS = {
    "rounded": {"H": 154, "wk": 1.55, "sx": 1.08},
    "simple": {"H": 162, "wk": 1.3, "sx": 1.0},
    "professional": {"H": 176, "wk": 0.85, "sx": 1.0},
}
COLOURS = {
    "rounded": {"bark": "#b0703f", "snow": "#ffffff", "line": "#4a2a14"},
    "simple": {"bark": "#b8783f", "snow": "#f6f9ff", "line": "#6a4a2e"},
    "professional": {"bark": "#8f6448", "snow": "#f4f7fb", "line": "#3a281d"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky pill limbs with round ends on a soft flared trunk",
        "simple": "straight-sided tapered limbs on a cut-card trunk with a chord shade",
        "professional": "smooth tapering limbs with forked twigs, a shaded and lit trunk"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Leafless tree", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.data["merge_outline"] = [pid for pid in SKELETON]
    r.state("bare", {pid: {"swap": "plain"} for pid in SNOW_PARTS})
    r.state("snowy", {pid: {"swap": "snow"} for pid in SNOW_PARTS})
    r.data["description"] = (f"{style.capitalize()} leafless tree (bare winter tree), side view: {LOOK[style]}; "
                             "still roots, trunk (stem_1) forks into a leader (stem_4) and two limbs (stem_2 left, "
                             "stem_3 right) with side branches (stem_5 far, stem_6), twigs at the top (leaf); all "
                             "trail the trunk as it sways; states bare / snowy (snow caps on the limbs, a drift at "
                             "the roots).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "leafless_tree"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"leafless_tree-{name}-sheet{'-' + a.tag if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
