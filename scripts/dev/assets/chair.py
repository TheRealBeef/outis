#!/usr/bin/env python3
"""The chair in every style from one shared structure (asset prompt, Manual/Agent/Guides/ Making assets):
SKELETON (one rigid body), PROPS per style, ``geometry`` (the shared corner points of the three-quarter and
side drawings), ``draw_<style>(r, G, P)`` and ``build(style)``.

    python scripts/dev/assets/chair.py                        # every style: check sheets (no save)
    python scripts/dev/assets/chair.py --style simple --save  # check, and save when the self-check is clear

Drawn three-quarter from the front left and a little above (front face lower right, left side face lower left,
back rest at the back edge); side view facing right (seat front on the right). Wooden: mid brown frame, lighter
brown seat (items table).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="chair", name="chair", emoji="1FA91", group="objects", subgroup="household", kind="object",
            template="object_rigid", size_cm=90, drawn="three_quarter", main="wood", tier=1,
            tags=["chair", "seat", "furniture", "household", "wood"], aliases=["seat", "dining chair", "wooden chair"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"H": 176, "SH": 80, "t": 22, "L": 14, "u": (84, -8), "v": (-44, -18), "rail": 38, "D": 80,
                "ins": 0.05},
    "simple": {"H": 180, "SH": 78, "t": 11, "L": 10, "u": (62, -8), "v": (-40, -16), "rail": 30, "D": 76},
    "professional": {"H": 180, "SH": 79, "t": 9, "L": 8, "u": (61, -8), "v": (-40, -16), "rail": 18, "D": 77},
}


def _add(a, b, k=1.0):
    return (a[0] + b[0] * k, a[1] + b[1] * k)


def geometry(P):
    """Shared corner points (both views), computed from the proportions; the lowest point stands on y 0."""
    u, v, SH, t, L = P["u"], P["v"], P["SH"], P["t"], P["L"]
    x0 = -(u[0] + v[0]) / 2
    F0 = (x0, -SH)
    F1, B0 = _add(F0, u), _add(F0, v)
    B1 = _add(F1, v)
    G = {"F0": F0, "F1": F1, "B0": B0, "B1": B1, "top": [F0, F1, B1, B0]}
    ins = P.get("ins", 0.1)
    legs = {}
    for k, c, du, dv in (("F0", F0, ins, ins), ("F1", F1, -ins, ins), ("B0", B0, ins, -ins), ("B1", B1, -ins, -ins)):
        cx, cy = _add(_add(c, u, du), v, dv)
        legs[k] = (cx - L / 2, cy + t * 0.5, L, SH - t * 0.5 + (cy - c[1]))
    G["legs"] = legs
    G["front_band"] = [F0, F1, _add(F1, (0, t)), _add(F0, (0, t))]
    G["side_band"] = [B0, F0, _add(F0, (0, t)), _add(B0, (0, t))]
    yb0 = legs["B0"][1] - t * 0.5
    yb1 = legs["B1"][1] - t * 0.5
    back_h = P["H"] + yb1
    G["post_top"] = {"B0": yb0 - back_h, "B1": yb1 - back_h}
    G["post_seat"] = {"B0": yb0, "B1": yb1}
    G["back_h"] = back_h
    G["H"] = P["H"]
    D = P["D"]
    G["side"] = {"x0": -D / 2, "x1": D / 2, "seat_y": -SH, "t": t, "L": L, "top": -P["H"], "lean": 7}
    return G


def _rail(G, y_from_top, h, inset=0.0):
    """A board across the back between the two posts: y_from_top below the post tops, h tall (parallelogram)."""
    a = G["legs"]["B0"]
    b = G["legs"]["B1"]
    xa, xb = a[0] + a[2] - inset, b[0] + inset
    ya, yb = G["post_top"]["B0"] + y_from_top, G["post_top"]["B1"] + y_from_top
    return [[xa, ya], [xb, yb], [xb, yb + h], [xa, ya + h]]


def _rail_top(G, depth=4.0):
    """The rail's top face (the back's thickness, seen from a little above): a thin strip behind its top edge."""
    a, b = G["legs"]["B0"], G["legs"]["B1"]
    xa, xb = a[0], b[0] + b[2]
    ya, yb = G["post_top"]["B0"], G["post_top"]["B1"]
    return [[xa, ya], [xb, yb], [xb - depth * 1.4, yb - depth], [xa - depth * 1.4, ya - depth]]


def _post(G, k):
    x, _y, w, _h = G["legs"][k]
    top = G["post_top"][k]
    return x, top, w, G["post_seat"][k] - top + 2


def _round_path(pts, rad):
    """A closed outline with every corner rounded (quadratic curve ``rad`` px back from each corner)."""
    import math
    out = []
    n = len(pts)
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]

        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(rad, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        out.append(f"{'M' if not i else 'L'} {a[0]:.1f} {a[1]:.1f} Q {p1[0]:.1f} {p1[1]:.1f} {b[0]:.1f} {b[1]:.1f}")
    return " ".join(out) + " Z"


def _leg_capsule(r, rect, fill, foot=1.5):
    """A pill leg / post filling the rect (x, y, w, h), a slightly rounder foot at the bottom."""
    x, y, w, h = rect
    rad = w / 2
    r.capsule([x + rad, y + rad], [x + rad, y + h - rad - foot], rad, rad + foot, fill)


def draw_rounded(r, G, P):
    S = G["side"]
    t = P["t"]
    r.part("body", [0, -P["SH"]], std="body", z=0)
    _leg_capsule(r, G["legs"]["B1"], "$wood.shade")
    x, y, w, h = _post(G, "B1")
    _leg_capsule(r, (x, y - 5, w, h + 5), "$wood.shade", foot=0)
    ra = _rail(G, 2, P["rail"], inset=-3)
    d = 5.0
    board = [[ra[0][0] - d * 1.4, ra[0][1] - d], [ra[1][0] - d * 1.4, ra[1][1] - d], ra[1], ra[2], ra[3], ra[0]]
    r.path(_round_path(board, 8), "$wood")
    r.path(_round_path([board[0], board[1], [ra[1][0] - 2, ra[1][1] + 1], [ra[0][0] + 1, ra[0][1] + 1]], 3),
           "$edge", stroke="none")
    r.path(_round_path([[ra[0][0] + 3, ra[3][1] - 9], [ra[2][0] - 3, ra[2][1] - 9], [ra[2][0] - 3, ra[2][1] - 3],
                        [ra[0][0] + 3, ra[3][1] - 3]], 3), "$wood.shade", stroke="none")
    x, y, w, h = _post(G, "B0")
    _leg_capsule(r, (x, y - 5, w, h + 5), "$wood", foot=0)
    _leg_capsule(r, G["legs"]["B0"], "$wood.shade")
    for k in ("F1", "F0"):
        _leg_capsule(r, G["legs"][k], "$wood" if k == "F0" else "$wood.shade")
    F0, F1, B1, B0 = G["top"]
    dn = lambda p: (p[0], p[1] + t)  # noqa: E731
    r.path(_round_path([B0, B1, F1, dn(F1), dn(F0), dn(B0)], 7), "$wood")
    r.path(_round_path([F0, F1, B1, B0], 6), "$seat", stroke="none")
    r.path(_round_path([(F0[0] + 3, F0[1] + 3), (F1[0] - 2, F1[1] + 3), (F1[0] - 2, F1[1] + t - 3),
                        (F0[0] + 3, F0[1] + t - 3)], 5), "$wood.shade", stroke="none")
    r.draw("side")
    x0, x1, sy, L, top, lean = S["x0"], S["x1"], S["seat_y"], S["L"], S["top"], S["lean"]
    rad = L / 2
    r.capsule([x1 - rad - 4, sy + rad], [x1 - rad - 4, -rad - 1.5], rad, rad + 1.5, "$wood.shade")
    r.capsule([x0 + rad + 4, sy + rad], [x0 + rad + 4, -rad - 1.5], rad, rad + 1.5, "$wood.shade")
    r.capsule([x0 + rad + 3, sy], [x0 + rad + 3 - lean, top + rad + 2], rad, rad, "$wood.shade")
    r.capsule([x0 + rad, sy + t], [x0 + rad - lean, top + rad], rad, rad, "$wood")
    r.capsule([x0 + rad - lean * 0.98, top + rad + 1], [x0 + rad - lean * 0.8, top + P["rail"] - 2],
              rad + 3.5, rad + 3.5, "$wood")
    r.capsule([x0 + rad, sy], [x0 + rad, -rad - 1.5], rad, rad + 1.5, "$wood")
    r.capsule([x1 - rad, sy + rad], [x1 - rad, -rad - 1.5], rad, rad + 1.5, "$wood")
    r.rrect(x0 - 3, sy - 2, x1 - x0 + 6, t + 2, (t + 2) / 2, "$wood")
    r.rrect(x0 + 2, sy - 1, x1 - x0 - 4, 5, 2.5, "$seat", stroke="none")
    r.rrect(x0 + 4, sy + t - 6, x1 - x0 - 8, 4, 2, "$wood.shade", stroke="none")
    r.draw()


def draw_simple(r, G, P):
    rad = 1.2
    S = G["side"]
    r.part("body", [0, -P["SH"]], std="body", z=0)
    x, y, w, h = G["legs"]["B1"]
    r.rrect(x, y, w, h, rad, "$wood.shade")
    r.rrect(*_post(G, "B1"), rad, "$wood.shade")
    r.poly(_rail(G, 0, P["rail"]), "$wood")
    r.poly(_rail_top(G, 4), "$seat")
    r.poly(_rail(G, P["rail"] + 24, 10), "$wood")
    r.rrect(*_post(G, "B0"), rad, "$wood")
    x, y, w, h = G["legs"]["B0"]
    r.rrect(x, y, w, h, rad, "$wood.shade")
    for k in ("F1", "F0"):
        x, y, w, h = G["legs"][k]
        r.rrect(x, y, w, h, rad, "$wood" if k == "F0" else "$wood.shade")
    r.poly(G["top"], "$seat")
    r.poly(G["side_band"], "$wood")
    r.poly(G["front_band"], "$wood.shade")
    r.draw("side")
    x0, x1, sy, t, L, top, lean = S["x0"], S["x1"], S["seat_y"], S["t"], S["L"], S["top"], S["lean"]
    r.rrect(x1 - L - 3, sy - 2, L, -sy + 2 - 2, rad, "$wood.shade")
    r.poly([[x0 + 3, sy], [x0 + 3 + L, sy], [x0 + 3 + L - lean, top + 2], [x0 + 3 - lean, top + 2]], "$wood.shade")
    r.rrect(x0 + 3, sy, L, -sy - 2, rad, "$wood.shade")
    r.poly([[x0, sy + t], [x0 + L, sy + t], [x0 + L - lean, top], [x0 - lean, top]], "$wood")
    r.poly([[x0 - lean + 1, top], [x0 - lean + L + 5, top], [x0 + L + 3 - lean * 0.75, top + P["rail"]],
            [x0 - lean * 0.75, top + P["rail"]]], "$wood")
    r.rrect(x0, sy, L, -sy, rad, "$wood")
    r.rrect(x1 - L, sy, L, -sy, rad, "$wood")
    r.rrect(x0 - 1, sy - 5, x1 - x0 + 2, 6, rad, "$seat")
    r.rrect(x0, sy, x1 - x0, t, rad, "$wood")
    r.poly([[x0 + L, sy + t], [x1, sy + t], [x1, sy + t + 3], [x0 + L, sy + t + 3]], "$wood.shade")
    r.draw()


def draw_professional(r, G, P):
    S = G["side"]
    rad = 2.0
    r.part("body", [0, -P["SH"]], std="body", z=0)
    x, y, w, h = G["legs"]["B1"]
    r.rrect(x, y, w, h, rad, "$wood.shade")
    r.rrect(*_post(G, "B1"), rad, "$wood.shade")
    ra = _rail(G, 0, P["rail"])
    r.poly(ra, "$wood")
    r.poly(_rail_top(G, 3.5), "$wood.light")
    pan = _rail(G, P["rail"] + 3, G["back_h"] - P["rail"] - 20, inset=1)
    r.poly(pan, "$seat")
    r.poly([pan[0], pan[1], [pan[1][0], pan[1][1] + 3], [pan[0][0], pan[0][1] + 3]], "$seat.shade")
    r.rrect(*_post(G, "B0"), rad, "$wood")
    x, y, w, h = G["legs"]["B0"]
    r.rrect(x, y, w, h, rad, "$wood.shade")
    for k in ("F1", "F0"):
        x, y, w, h = G["legs"][k]
        r.rrect(x, y, w, h, rad, "$wood" if k == "F0" else "$wood.shade")
    r.poly(G["top"], "$seat")
    F0, F1, B1, B0 = G["top"]
    def at(a, b):
        return _add(_add(B0, (B1[0] - B0[0], B1[1] - B0[1]), a), (F0[0] - B0[0], F0[1] - B0[1]), b)
    r.poly([at(0.1, 0.22), at(0.5, 0.22), at(0.44, 0.36), at(0.06, 0.36)], "$seat.light", stroke="none")
    r.poly(G["side_band"], "$wood")
    r.poly(G["front_band"], "$wood.shade")
    r.draw("side")
    x0, x1, sy, t, L, top, lean = S["x0"], S["x1"], S["seat_y"], S["t"], S["L"], S["top"], S["lean"]
    r.rrect(x1 - L - 3, sy, L, -sy - 2, rad, "$wood.shade")
    r.rrect(x0 + 3, sy, L, -sy - 2, rad, "$wood.shade")
    r.poly([[x0 + 3, sy], [x0 + 3 + L, sy], [x0 + 3 + L - lean, top + 2], [x0 + 3 - lean, top + 2]], "$wood.shade")
    r.poly([[x0, sy + t], [x0 + L, sy + t], [x0 + L - lean, top], [x0 - lean, top]], "$wood")
    r.poly([[x0 - lean, top], [x0 - lean + L + 3, top], [x0 + L + 2.6 - lean * 0.82, top + P["rail"]],
            [x0 - lean * 0.82, top + P["rail"]]], "$wood")
    r.rrect(x0, sy, L, -sy, rad, "$wood")
    r.rrect(x1 - L, sy, L, -sy, rad, "$wood")
    r.rrect(x0 - 1, sy - 4, x1 - x0 + 2, 5, rad, "$seat")
    r.rrect(x0 - 1, sy, x1 - x0 + 2, t, rad, "$wood")
    r.draw()


COLOURS = {
    "rounded": {"wood": "#d4863b", "seat": "#e8443a", "edge": "#eba35c", "line": "#4a2410"},
    "simple": {"wood": "#c98a4b", "seat": "#e3ad72", "line": "#764c23"},
    "professional": {"wood": "#a0643c", "seat": "#d9a066", "line": "#4a2e18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the chair: the shared geometry and metadata, that style's drawing, the side view."""
    P = PROPS[style]
    G = geometry(P)
    r = Rig("Chair", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, G, P)
    r.view("side", {"body": {"swap": "side"}})
    r.data["description"] = (f"{style.replace('_', '-').capitalize()} wooden chair, three-quarter view from the front "
                             "left; side view facing right.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c", "chair"),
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
        sheet.save(os.path.join(a.out, f"chair-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
