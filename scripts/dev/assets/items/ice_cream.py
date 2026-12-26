#!/usr/bin/env python3
""""ice cream" (three scoops in a footed dish with a cherry on top) in every style (rounded, simple,
professional) from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the dish = foot, stem and bowl, on y 0) + scoop_top / scoop_back / scoop_front (sitting
  on the rim, their frilled bases hang over it) + prop (the cherry, sways) + cherry_stem; the same in every style;
- ``PROPS``: per style the dish sizes, the scoop centres / radii and the cherry;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the chocolate colour variant.

    python scripts/dev/assets/items/ice_cream.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/ice_cream.py --style simple --save

Rounded = chunky soft dish hull, round scoops with a soft lower-right crescent, flat; simple = cut-card trapezoid
dish, faceted scoops with a zigzag base, one straight-chord shade each; professional = a real coupe (slim stem,
curved bowl), scoops with a scalloped base, a hard shade crescent and a gloss streak, a silver dish with a gloss.

Rig coords: y down, ground at y 0, x 0 under the dish centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="ice_cream", name="ice cream", emoji="1F368", group="food_drink", subgroup="food-sweet",
            tags=["ice cream", "dessert", "sundae", "scoops", "sweet", "cold", "treat", "gelato"], kind="food",
            template="object_rigid", drawn="side", main="pink", tier=1,
            aliases=["sundae", "gelato", "ice cream bowl", "dessert"])

# part id: (parent, z). The dish is the root; scoops sit in front of it (their frills hang over the rim), the
# top scoop behind the lower two; the cherry on the top scoop sways (stem behind the ball)
SKELETON = {"body": (None, 0), "scoop_top": ("body", 1), "scoop_back": ("body", 2), "scoop_front": ("body", 3),
            "cherry_stem": ("prop", 4), "prop": ("scoop_top", 5)}
SCOOPS = {"scoop_front": "pink", "scoop_back": "choc", "scoop_top": "vanilla"}
HEIGHT_CM = 16

PROPS = {
    "rounded": {"foot": (42, 13), "stem": (13, 15), "bowl": (-30, 34), "rim": (-70, 68), "lip": 10, "rad": 12,
                "scoops": {"scoop_front": (-26, -90, 35), "scoop_back": (29, -92, 33), "scoop_top": (2, -122, 33)},
                "base": 0.6, "bumps": 3, "wave": 7, "cherry": (6, -160, 12), "cstem": 18},
    "simple": {"foot": (40, 11), "stem": (11, 13), "bowl": (-28, 30), "rim": (-70, 66), "lip": 9, "rad": 3,
               "scoops": {"scoop_front": (-25, -90, 34), "scoop_back": (28, -92, 32), "scoop_top": (2, -123, 32)},
               "base": 0.55, "bumps": 4, "wave": 6, "cherry": (6, -160, 11), "cstem": 18},
    "professional": {"foot": (36, 7), "stem": (6, 9), "bowl": (-36, 26), "rim": (-74, 64), "lip": 7, "rad": 3,
                     "scoops": {"scoop_front": (-24, -93, 31), "scoop_back": (27, -95, 30),
                                "scoop_top": (1, -122, 30)},
                     "base": 0.55, "bumps": 5, "wave": 4, "cherry": (5, -157, 9), "cstem": 18},
}

COLOURS = {
    "rounded": {"pink": "#ff7f98", "vanilla": "#fff3dc", "choc": "#a8683e", "dish": "#b8c4d2", "cherry": "#e8443a",
                "stem": "#5cc46a", "line": "#5c1a2b"},
    "simple": {"pink": "#ff7f98", "vanilla": "#fff3dc", "choc": "#a8683e", "dish": "#b8c4d2", "cherry": "#e8443a",
               "stem": "#5cc46a", "line": "#8c2a3d"},
    "professional": {"pink": "#d98595", "vanilla": "#f8efdc", "choc": "#8a5636", "dish": "#c4cad1",
                     "cherry": "#c94a3f", "stem": "#4e9a58", "line": "#57303a"},
}
CHOC = {
    "rounded": {"pink": "#c98a4b", "line": "#4a2a12"},
    "simple": {"pink": "#c98a4b", "line": "#7a4a20"},
    "professional": {"pink": "#b07a4c", "line": "#46301d"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    J = {"body": (0, 0)}
    for pid, (cx, cy, rr) in P["scoops"].items():
        J[pid] = (cx, cy + rr * P["base"])
    cx, cy, cr = P["cherry"]
    J["prop"] = (cx, cy + cr * 0.8)
    J["cherry_stem"] = (cx, cy - cr * 0.6)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = pid if pid in ("body", "prop") else None
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def rpoly(r, pts, fill, rad, **kw):
    """Polygon with rounded corners (quadratic curve at each corner, rad px back); rad may be a list."""
    n, out = len(pts), []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        ri = rad[i] if isinstance(rad, (list, tuple)) else rad

        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(ri, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        out.append(f"{'M' if not i else 'L'} {a[0]:.1f} {a[1]:.1f} Q {p1[0]:.1f} {p1[1]:.1f} {b[0]:.1f} {b[1]:.1f}")
    return r.path(" ".join(out) + " Z", fill, **kw)


def dish_pts(P):
    """The dish outline (foot, stem, bowl, rim) clockwise from the rim's top left; straight sides."""
    fw, fh = P["foot"]
    st, sb = P["stem"]
    by, bw = P["bowl"]
    ry, rw = P["rim"]
    lip = P["lip"]
    return [(-rw, ry), (rw, ry), (rw, ry + lip), (bw, by), (st, by), (sb, -fh), (fw, -fh + 2), (fw, 0),
            (-fw, 0), (-fw, -fh + 2), (-sb, -fh), (-st, by), (-bw, by), (-rw, ry + lip)]


def scoop_pts(P, pid, n_top=16, frill=True):
    """One scoop: the dome (upper ~3/4 of a circle) down to its base line at cy + r * base, closed by a frilled
    edge of P['bumps'] bumps hanging P['wave'] px below the base line (right to left)."""
    cx, cy, rr = P["scoops"][pid]
    yb = cy + rr * P["base"]
    a_end = math.asin(P["base"])
    a0, a1 = math.pi - a_end, 2 * math.pi + a_end
    pts = [(cx + rr * math.cos(a0 + (a1 - a0) * i / n_top), cy + rr * math.sin(a0 + (a1 - a0) * i / n_top))
           for i in range(n_top + 1)]
    xr, xl = pts[-1][0], pts[0][0]
    nb = P["bumps"]
    if frill == "zigzag":
        for k in range(nb * 2 - 1, 0, -1):
            x = xl + (xr - xl) * k / (nb * 2)
            pts.append((x, yb + (P["wave"] if k % 2 else -P["wave"] * 0.15)))
    elif frill:
        steps = nb * 6
        for k in range(steps - 1, 0, -1):
            t = k / steps
            pts.append((xl + (xr - xl) * t, yb + P["wave"] * abs(math.sin(math.pi * nb * t))))
    return pts


def cherry_stem_pts(J, P, w0, w1):
    """A curved tapered stem from the cherry top, up and leaning right (stroke-none slim poly)."""
    sx, sy = J["cherry_stem"]
    L = P["cstem"]
    c = [(sx + 0.0, sy + 3), (sx + L * 0.12, sy - L * 0.5), (sx + L * 0.42, sy - L)]
    left, right = [], []
    for i, (x, y) in enumerate(c):
        w = w0 + (w1 - w0) * i / (len(c) - 1)
        left.append((x - w / 2, y))
        right.append((x + w / 2, y))
    return left + list(reversed(right))


def draw_rounded(r, J, P):
    part(r, J, "body")
    rad = P["rad"]
    rpoly(r, dish_pts(P), "$dish", [rad, rad, 8, 12, 6, 6, 5, 5, 5, 5, 6, 6, 12, 8])
    ry, rw = P["rim"]
    by, bw = P["bowl"]
    top, bot = ry + P["lip"] + 3, by - 4
    r.poly([(rw - 26, top), (rw - 9, top), (bw - 4, bot), (bw - 16, bot)], "$dish.shade", stroke="none")
    for pid in ("scoop_top", "scoop_back", "scoop_front"):
        cx, cy, rr = P["scoops"][pid]
        slot = SCOOPS[pid]
        part(r, J, pid).poly(scoop_pts(P, pid, n_top=14), f"${slot}", smooth=True)
        r.poly(crescent(cx, cy, rr - 5, rr - 5, -55, 28, rr * 0.26), f"${slot}.shade", smooth=True, stroke="none")
    cx, cy, cr = P["cherry"]
    part(r, J, "prop").circle(cx, cy, cr, "$cherry")
    part(r, J, "cherry_stem").capsule(J["cherry_stem"], (cx + P["cstem"] * 0.4, cy - cr * 0.6 - P["cstem"]), 3.4,
                                      fill="$stem")


def draw_simple(r, J, P):
    part(r, J, "body")
    rpoly(r, dish_pts(P), "$dish", P["rad"])
    ry, rw = P["rim"]
    by, bw = P["bowl"]
    wall = [(-rw + 3, ry + P["lip"] + 1), (rw - 3, ry + P["lip"] + 1), (bw - 1.5, by - 1.5), (-bw + 1.5, by - 1.5)]
    _, dark = chord_split(wall, (bw * 0.2, by), (rw * 0.62, ry + P["lip"]), least=6)
    r.poly(dark, "$dish.shade", stroke="none")
    for pid in ("scoop_top", "scoop_back", "scoop_front"):
        cx, cy, rr = P["scoops"][pid]
        slot = SCOOPS[pid]
        dome = scoop_pts(P, pid, n_top=7, frill="zigzag")
        part(r, J, pid).poly(dome, f"${slot}")
        inner = scoop_pts({**P, "scoops": {pid: (cx, cy, rr - 3)}, "wave": P["wave"] - 3}, pid, n_top=7, frill="zigzag")
        _, dark = chord_split(inner, (cx - rr * 0.1, cy + rr), (cx + rr, cy - rr * 0.15), least=6)
        r.poly(dark, f"${slot}.shade", stroke="none")
    cx, cy, cr = P["cherry"]
    k = [(cx + cr * math.cos(math.radians(a)), cy + cr * math.sin(math.radians(a))) for a in range(-90, 270, 45)]
    part(r, J, "prop").poly(k, "$cherry")
    sx, sy = J["cherry_stem"]
    L = P["cstem"]
    part(r, J, "cherry_stem").poly([(sx - 2.2, sy + 3), (sx + 2.2, sy + 3), (sx + L * 0.42 + 1.6, sy - L),
                                    (sx + L * 0.42 - 1.6, sy - L)], "$stem")


def dish_curve(P):
    fw, fh = P["foot"]
    st, sb = P["stem"]
    by, bw = P["bowl"]
    ry, rw = P["rim"]
    lip = P["lip"]
    right = [(rw, ry), (rw, ry + lip)]
    for i in range(1, 6):
        a = math.radians(90 * i / 6)
        right.append((bw + (rw - bw) * math.cos(a) * 0.98, ry + lip + (by - ry - lip) * math.sin(a)))
    right += [(st + 4, by + 2), (st, by + 6), (sb, -fh - 2), (fw * 0.6, -fh + 1), (fw, -2.5), (fw, 0)]
    left = [(-x, y) for x, y in reversed(right)]
    return right + left


def draw_professional(r, J, P):
    part(r, J, "body")
    rpoly(r, dish_curve(P), "$dish", 1.5)
    ry, rw = P["rim"]
    by, bw = P["bowl"]
    lip = P["lip"]
    r.poly([(-rw + 2, ry + 1.5), (rw - 2, ry + 1.5), (rw - 2, ry + lip - 1.5), (-rw + 2, ry + lip - 1.5)],
           "$dish.light", stroke="none")
    r.poly([(rw * 0.42, ry + lip + 1.5), (rw - 3, ry + lip + 1.5), (rw * 0.86, ry + lip + 14), (bw + 14, by - 6),
            (bw * 0.35, by - 3)], "$dish.shade", stroke="none", smooth=False)
    r.poly([(-rw * 0.78, ry + lip + 4), (-rw * 0.62, ry + lip + 4), (-bw - 10, by - 8), (-bw - 14, by - 10)],
           "#ffffff", stroke="none")
    fw, fh = P["foot"]
    r.poly([(-fw + 6, -3.4), (fw - 6, -3.4), (fw - 6, -1.0), (-fw + 6, -1.0)], "$dish.shade", stroke="none")
    for pid in ("scoop_top", "scoop_back", "scoop_front"):
        cx, cy, rr = P["scoops"][pid]
        slot = SCOOPS[pid]
        part(r, J, pid).poly(scoop_pts(P, pid, n_top=20), f"${slot}", smooth=True)
        r.poly(crescent(cx, cy, rr - 2, rr - 2, -60, 30, rr * 0.28), f"${slot}.shade", smooth=True, stroke="none")
        r.ellipse(cx - rr * 0.45, cy - rr * 0.45, rr * 0.09, rr * 0.25, f"${slot}.light", rotate=42, stroke="none")
    cx, cy, cr = P["cherry"]
    part(r, J, "prop").circle(cx, cy, cr, "$cherry")
    r.poly(crescent(cx, cy, cr - 1, cr - 1, 10, 110, cr * 0.35), "$cherry.shade", smooth=True, stroke="none")
    r.ellipse(cx - cr * 0.4, cy - cr * 0.4, cr * 0.14, cr * 0.32, "#ffffff", rotate=40, stroke="none")
    part(r, J, "cherry_stem").poly(cherry_stem_pts(J, P, 3.2, 2.0), "$stem", smooth=True)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Ice cream", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.variant("colour", "chocolate", colours=CHOC[style])
    cx, cy, cr = P["cherry"]
    top = cy - cr * 0.6 - P["cstem"] - 2
    xs = [abs(x) for x, _ in dish_pts(P)] + [abs(c[0]) + c[2] for c in P["scoops"].values()]
    meta = dict(META)
    meta["size_cm"] = {"h": HEIGHT_CM, "w": round(HEIGHT_CM * 2 * max(xs) / -top, 1)}
    r.asset(style=style, **meta)
    look = {"rounded": "chunky soft", "simple": "crisp cut-card faceted", "professional": "clean realistic"}[style]
    r.data["description"] = (f"{style.capitalize()} ice cream, side view: {look} strawberry, chocolate and vanilla "
                             "scoops in a silver footed dish with a cherry on top (sways); colour variant "
                             "chocolate.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "ice_cream"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ice_cream-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
