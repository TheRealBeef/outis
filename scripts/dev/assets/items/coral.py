#!/usr/bin/env python3
"""coral (a branching reef coral, emoji 1FAB8) in rounded / simple / professional from one shared structure
(Manual/Agent/Guides/Making assets prompt): SKELETON, PROPS per style, one shared branch layout (LIMBS),
draw_<style>(r, J, P), build(style). A short thick trunk on a sea-floor rock fans out into five blunt,
round-tipped branches (the far one in the shade tone); colour variants pink / orange / purple / bleached.

    python scripts/dev/assets/items/coral.py                        # every style: check sheets
    python scripts/dev/assets/items/coral.py --style simple --save  # check, save when all clear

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

META = dict(id="coral", name="coral", emoji="1FAB8", tier=2, group="animals_nature", subgroup="animal-marine",
            tags=["coral", "reef", "sea", "ocean", "underwater", "marine", "nature", "branching coral"],
            kind="plant", template="plant", size_cm={"h": 30, "w": 32}, drawn="side", main="coral",
            aliases=["coral reef", "reef coral", "branching coral"])

SKELETON = {
    "rock": (None, 2, None), "stem_1": ("rock", 0, None), "stem_2": ("stem_1", 1, 0.12),
    "stem_3": ("stem_1", 1, 0.12), "stem_4": ("stem_1", 1, 0.1), "stem_5": ("stem_2", -1, 0.22),
    "stem_6": ("stem_3", 1, 0.22),
}
STD = {k: k for k in SKELETON if k != "rock"}

LIMBS = {
    "stem_1": ([(0, -14), (0.6, -20), (0, -28)], 22, 16),
    "stem_2": ([(-2, -25), (-20, -33), (-38, -40), (-50, -52), (-54, -68)], 14, 10),
    "stem_3": ([(2, -25), (22, -32), (40, -38), (54, -48), (58, -61)], 14, 10),
    "stem_4": ([(0, -26), (-1, -50), (1.5, -74), (0, -96)], 14, 10.5),
    "stem_5": ([(-16, -36), (-24, -56), (-27, -78)], 11, 8.5),
    "stem_6": ([(18, -34), (27, -52), (31, -74)], 11, 8.5),
}
ORDER = ("stem_5", "stem_1", "stem_2", "stem_3", "stem_6", "stem_4")


def scaled(P, pts):
    k = P["H"] / 100
    return [(round(x * k * P.get("sx", 1.0), 2), round(y * k, 2)) for x, y in pts]


def joints(P):
    J = {"rock": (0, 0)}
    for pid, (pts, _, _) in LIMBS.items():
        J[pid] = scaled(P, pts)[0]
    return J


def part(r, J, pid, **kw):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag, **kw)


def limb(P, pid):
    pts, w0, w1 = LIMBS[pid]
    k = P["H"] / 100 * P["wk"]
    return scaled(P, pts), w0 * k, w1 * k


def fill_of(pid):
    return "$coral.shade" if pid == "stem_5" else "$coral"


def lower_sign(c):
    """+1 when side_line's + side of the centre line c faces the lower right (the shade side), else -1."""
    (ax, ay), (bx, by) = c[0], c[-1]
    d = math.hypot(bx - ax, by - ay) or 1.0
    nx, ny = -(by - ay) / d, (bx - ax) / d
    return 1 if nx + ny >= 0 else -1


def round_tip(c, w0, w1, n=7):
    """A tapering branch outline along c closed by a half-round blunt tip."""
    m = len(c) - 1
    left, right = [], []
    for i, p in enumerate(c):
        w = (w0 + (w1 - w0) * i / m) / 2
        left.append(side_line(c, -w)[i])
        right.append(side_line(c, w)[i])
    (ax, ay), (tx, ty) = c[-2], c[-1]
    a = math.atan2(ty - ay, tx - ax)
    arc = [(round(tx + math.cos(a - math.pi / 2 + math.pi * j / n) * w1 / 2, 2),
            round(ty + math.sin(a - math.pi / 2 + math.pi * j / n) * w1 / 2, 2)) for j in range(1, n)]
    return left + arc + right[::-1]


def side_line(c, off):
    """The centre line c moved sideways by off (units: px, + = right of the travel direction)."""
    out = []
    for i, p in enumerate(c):
        a, b = c[max(0, i - 1)], c[min(len(c) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        out.append((round(p[0] - dy / d * off, 2), round(p[1] + dx / d * off, 2)))
    return out


def caps(r, c, w0, w1, fill, **kw):
    n = len(c) - 1
    for i in range(n):
        ra = (w0 + (w1 - w0) * i / n) / 2
        rb = (w0 + (w1 - w0) * (i + 1) / n) / 2
        r.capsule(list(c[i]), list(c[i + 1]), ra, rb, fill, **kw)


def draw_rounded(r, J, P):
    for pid in ORDER:
        c, w0, w1 = limb(P, pid)
        part(r, J, pid)
        caps(r, c, w0, w1, fill_of(pid))
        if pid != "stem_1":
            tx, ty = c[-1]
            r.circle(tx, ty, w1 * 0.62, fill_of(pid))
    part(r, J, "rock")
    rk = [(-40, 0), (-35, -12), (-20, -21), (0, -24), (18, -21), (34, -12), (42, 0)]
    r.poly(even(fillet(rk, [4, 10, 10, 10, 10, 10, 4]), 2.5), "$rock", smooth=True)


def draw_simple(r, J, P):
    for pid in ORDER:
        c, w0, w1 = limb(P, pid)
        part(r, J, pid)
        if pid == "stem_1":
            trunk = [(-w0 / 2, c[0][1] + 2), (-w1 / 2, c[-1][1] - 4), (w1 / 2, c[-1][1] - 4), (w0 / 2, c[0][1] + 2)]
            r.poly(trunk, "$coral")
            _, dark = chord_split(trunk, (w0 * 0.1, c[0][1] + 2), (w1 * 0.3, c[-1][1] - 4), least=3)
            if dark:
                r.poly(dark, "$coral.shade", stroke="none")
            continue
        body = ribbon(c, w0, w1, tip=0)
        tx, ty = c[-1]
        (ax, ay) = c[-2]
        d = math.hypot(tx - ax, ty - ay) or 1.0
        ux, uy = (tx - ax) / d, (ty - ay) / d
        h = w1 / 2
        cap = [(tx - uy * h, ty + ux * h), (tx + ux * h * 0.8 - uy * h * 0.6, ty + uy * h * 0.8 + ux * h * 0.6),
               (tx + ux * h * 0.8 + uy * h * 0.6, ty + uy * h * 0.8 - ux * h * 0.6), (tx + uy * h, ty - ux * h)]
        r.poly(body, fill_of(pid))
        r.poly(cap, fill_of(pid))
    part(r, J, "rock")
    rk = [(-40, 0), (-33, -13), (-16, -22), (4, -24), (22, -20), (35, -11), (42, 0)]
    r.poly(rk, "$rock")
    _, dark = chord_split(rk, (6, 1), (40, -20), least=4)
    if dark:
        r.poly(dark, "$rock.shade", stroke="none")


def draw_professional(r, J, P):
    for pid in ORDER:
        c, w0, w1 = limb(P, pid)
        fill = fill_of(pid)
        part(r, J, pid)
        line = even(c, 3, False)
        if pid == "stem_1":
            r.poly(ribbon(line, w0, w1), "$coral", smooth=True)
            r.poly(ribbon(even([(w0 * 0.22, c[0][1]), (w1 * 0.22, c[-1][1] - 2)], 3, False), w0 * 0.4, w1 * 0.36),
                   "$coral.shade", smooth=True, stroke="none")
            r.poly(ribbon(even([(-w0 * 0.24, c[0][1] - 3), (-w1 * 0.24, c[-1][1] + 2)], 3, False), w0 * 0.12,
                          w1 * 0.1), "$coral.light", smooth=True, stroke="none")
            continue
        r.poly(round_tip(line, w0, w1), fill)
        if pid != "stem_5":
            sg = lower_sign(c)
            sh = side_line(line, sg * w0 * 0.22)
            r.poly(ribbon(sh[2:-1], w0 * 0.36, w1 * 0.3), "$coral.shade", smooth=True, stroke="none")
            for t in (0.45, 0.8):
                i = int((len(line) - 1) * t)
                px, py = side_line(line, -sg * w0 * 0.15)[i]
                r.circle(px, py, max(1.6, w1 * 0.13), "$coral.light", stroke="none")
    part(r, J, "rock")
    r.path("M-40,0 C-38,-10 -28,-19 -12,-22 C4,-25 24,-21 33,-13 C38,-9 41,-4 42,0 Z", "$rock")
    r.path("M6,-1 C18,-4 28,-8 34,-12 C38,-9 41,-4 42,0 L8,0 Z", "$rock.shade", stroke="none")
    r.poly(even([(-30, -12), (-18, -18.5), (-6, -20), (-18, -15.5)], 2), "$rock.light", smooth=True, stroke="none")


PROPS = {
    "rounded": {"H": 140, "wk": 1.25, "sx": 1.05},
    "simple": {"H": 146, "wk": 1.1, "sx": 1.0},
    "professional": {"H": 156, "wk": 0.82, "sx": 1.0},
}
COLOURS = {
    "rounded": {"coral": "#ff6a5c", "rock": "#9aa3ad", "line": "#5a1c16"},
    "simple": {"coral": "#f4645a", "rock": "#9aa3ad", "line": "#9a3a32"},
    "professional": {"coral": "#d0605a", "rock": "#9b9ea3", "line": "#55271f"},
}
VARIANTS = {
    "rounded": {"pink": {"coral": "#ff8fa3", "line": "#5a1a28"}, "orange": {"coral": "#ff7a2e", "line": "#5a2410"},
                "purple": {"coral": "#9b6bff", "line": "#2e1a5a"},
                "bleached": {"coral": "#f6f1ea", "line": "#4a4f5a"}},
    "simple": {"pink": {"coral": "#ff8fa3", "line": "#8a3346"}, "orange": {"coral": "#ff9a2e", "line": "#94561a"},
               "purple": {"coral": "#9b6bff", "line": "#55389a"},
               "bleached": {"coral": "#f6f1ea", "line": "#6a6e76"}},
    "professional": {"pink": {"coral": "#e08a9c", "line": "#5a2733"},
                     "orange": {"coral": "#d9843a", "line": "#573517"},
                     "purple": {"coral": "#7b5ea8", "line": "#312543"},
                     "bleached": {"coral": "#f2eee7", "line": "#5a5e66"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky pill branches with fat round tips on a soft round rock",
        "simple": "straight-sided tapered branches with faceted cut tips on a faceted rock, chord shade",
        "professional": "smooth tapering branches with rounded tips, shade strips, pale polyp dots, a shaded rock"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Coral", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.view("side", {})
    r.data["merge_outline"] = [pid for pid in SKELETON if pid != "rock"]
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} coral (branching reef coral), side view: {LOOK[style]}; the "
                             "rock stays planted on the sea floor, the trunk (stem_1) fans into a centre branch "
                             "(stem_4), two side limbs (stem_2 left, stem_3 right) and two upright side branches "
                             "(stem_5 far, stem_6); all trail the trunk as it sways in the current; colour variants "
                             "pink / orange / purple / bleached (coral red default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "coral"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"coral-{name}-sheet{'-' + a.tag if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
