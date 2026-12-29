#!/usr/bin/env python3
""""chopsticks" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = the left stick, pivot at its thick end) and stick (the right stick, its own part so it
  opens and closes, pivot at its thick end), plus a drawing-less grip where a hand holds the pair;
- ``PROPS``: per style the length, half widths, lean, spacing, cap and band;
- ``draw_stick_<style>(r, F, P)``: that style's own stick;
- ``build(style)``: skeleton + drawing + metadata + states (open = at rest, closed = tips pinched together).

    python scripts/dev/assets/items/chopsticks.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/chopsticks.py --style simple --save

A pair of tapered lacquered chopsticks leaning side by side, thick ends on the ground at the lower left, thin
eating ends up and right. Rounded = two fat toy pills with a wide gold band and a soft lower shade band; simple =
straight tapered bars cut square, one straight chord shade; professional = slim sticks with a rounded tip, two thin
gold rings, fine grip grooves near the tip, a hard shade edge and a white gloss streak.

Rig coords: y down, ground at y 0; light from the top left. Stick frame: u along the axis from the thick end (u 0)
to the tip (u L), v across it (v > 0 = the upper left side).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, even, fillet, in_px  # noqa: E402

META = dict(id="chopsticks", name="chopsticks", emoji="1F962", group="food_drink", subgroup="dishware",
            tags=["chopsticks", "cutlery", "eat", "meal", "food", "noodles", "sushi", "rice", "dinner", "restaurant"],
            kind="object", template="object_rigid", drawn="side", main="lacquer", tier=2,
            aliases=["pair of chopsticks", "eating sticks", "hashi", "kuaizi"])
STICK_CM = 23.0

SKELETON = {"body": (None, 0), "stick": ("body", 1)}

# L length, hb / ht half width at the thick end / tip, tilt of the left stick (deg from the ground), turn = how much
# steeper the right stick stands, gap = distance between the axes at the thick ends, cap / band along u
PROPS = {
    "rounded": {"L": 166, "hb": 11, "ht": 5.5, "tilt": 52, "turn": 2.0, "gap": 38, "cap": 24, "band": (24, 37)},
    "simple": {"L": 180, "hb": 8.5, "ht": 4.5, "tilt": 52, "turn": 2.0, "gap": 31, "cap": 24, "band": (24, 34)},
    "professional": {"L": 190, "hb": 5.6, "ht": 2.7, "tilt": 52, "turn": 2.5, "gap": 24, "cap": 26,
                     "band": (26, 31)},
}
COLOURS = {
    "rounded": {"lacquer": "#e8443a", "gold": "#ffd23f", "cap": "#5d4037", "line": "#5a1410"},
    "simple": {"lacquer": "#e8443a", "gold": "#ffd23f", "cap": "#5d4037", "line": "#891710"},
    "professional": {"lacquer": "#c94a3f", "gold": "#e2b843", "cap": "#4a332c", "line": "#501d19",
                     "gloss": "#ffffff"},
}
WOOD = {
    "rounded": {"lacquer": "#e0a660", "gold": "#a5622f", "cap": "#c98a4b", "line": "#54330f"},
    "simple": {"lacquer": "#e0a660", "gold": "#a5622f", "cap": "#c98a4b", "line": "#7a4d1c"},
    "professional": {"lacquer": "#cf9f6e", "gold": "#975f3c", "cap": "#b98755", "line": "#533d27"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Stick:
    """One stick's frame: thick end at ``o`` (rig px), axis at ``deg`` from the ground, up and right."""

    def __init__(self, o, deg, P):
        self.o, self.deg, self.P = o, deg, P
        a = math.radians(deg)
        self.c, self.s = math.cos(a), math.sin(a)

    def h(self, u):
        """Half width at u."""
        return self.P["hb"] + (self.P["ht"] - self.P["hb"]) * u / self.P["L"]

    def __call__(self, u, v):
        return (round(self.o[0] + u * self.c - v * self.s, 2), round(self.o[1] - u * self.s - v * self.c, 2))

    def pts(self, uv):
        return [self(u, v) for u, v in uv]


def pill(F, a, b, grow=0.0, n=9):
    """The stick with round ends from u a to u b (u, v)."""
    ra, rb = F.h(a) + grow, F.h(b) + grow
    out = [(b - rb + rb * math.cos(t), rb * math.sin(t))
           for t in (math.radians(-90 + 180 * i / (n - 1)) for i in range(n))]
    out += [(a + ra - ra * math.cos(t), ra * math.sin(t))
            for t in (math.radians(90 - 180 * i / (n - 1)) for i in range(n))]
    return out


def ring(F, u0, u1, lo=-1.0, hi=1.0):
    """A band across the stick between u0 and u1, from ``lo`` to ``hi`` of its half width."""
    return [(u0, lo * F.h(u0)), (u1, lo * F.h(u1)), (u1, hi * F.h(u1)), (u0, hi * F.h(u0))]


def draw_stick_rounded(r, F, P):
    L = P["L"]
    r.poly(F.pts(even(pill(F, 0, L), 3.0)), "$lacquer", smooth=True)
    # the dark cap: the round thick end up to the band
    k, h = P["cap"], F.h(0) - 0.2
    cap = [(k, F.h(k) - 0.2), (k, -F.h(k) + 0.2)]
    cap += [(h - h * math.sin(t) + 0.2, -h * math.cos(t)) for t in (math.radians(18 * i) for i in range(11))]
    r.poly(F.pts(cap), "$cap", stroke="none")
    r.poly(F.pts(ring(F, *P["band"], lo=-0.98, hi=0.98)), "$gold", stroke="none")
    a, b = P["band"][1] + 5, L - F.h(L) - 2
    us = [a + (b - a) * i / 24 for i in range(25)]
    soft = [(u, -0.88 * F.h(u)) for u in us]
    soft += [(u, F.h(u) * (-0.88 + 0.55 * min(1.0, i / 3, (24 - i) / 3) ** 0.5)) for i, u in enumerate(us)][-2:0:-1]
    r.poly(F.pts(soft), "$lacquer.shade", stroke="none", smooth=True)


def draw_stick_simple(r, F, P):
    L = P["L"]
    r.poly(F.pts(fillet(ring(F, 0, L), 1.5, 3)), "$lacquer")
    r.poly(F.pts(ring(F, 0.2, P["cap"], lo=-0.98, hi=0.98)), "$cap", stroke="none")
    r.poly(F.pts(ring(F, P["band"][1], L - 1, lo=-0.92, hi=-0.1)), "$lacquer.shade", stroke="none")
    r.poly(F.pts(ring(F, *P["band"], lo=-0.98, hi=0.98)), "$gold", stroke="none")


def draw_stick_professional(r, F, P):
    L = P["L"]
    body = [(0, -F.h(0)), (L - 3, -F.h(L)), (L - 0.8, -F.h(L) * 0.6), (L, 0), (L - 0.8, F.h(L) * 0.6),
            (L - 3, F.h(L)), (0, F.h(0))]
    r.poly(F.pts(fillet(body, 1.2, 3)), "$lacquer")
    r.poly(F.pts(ring(F, 0.2, P["cap"], lo=-0.97, hi=0.97)), "$cap", stroke="none")
    r.poly(F.pts(ring(F, P["cap"], L - 4, lo=-0.86, hi=-0.25)), "$lacquer.shade", stroke="none")
    u0, u1 = P["band"]
    for a in (u0, u1 + 4):
        r.poly(F.pts(ring(F, a, a + u1 - u0, lo=-0.92, hi=0.92)), "$gold", stroke="none")
    for i in range(4):
        a = L - 34 + 6 * i
        r.poly(F.pts(ring(F, a, a + 2.2, lo=-0.8, hi=0.8)), "$lacquer.shade", stroke="none")
    r.poly(F.pts(ring(F, u1 + 16, L * 0.62, lo=0.25, hi=0.62)), "$gloss", stroke="none")


DRAW = {"rounded": draw_stick_rounded, "simple": draw_stick_simple, "professional": draw_stick_professional}
LOOK = {"rounded": "chunky round-ended toy sticks with a wide gold band",
        "simple": "straight tapered bars cut square, with a gold band",
        "professional": "slim glossy sticks with two thin gold rings and fine grooves near the tip"}


def sticks(P):
    """The two sticks at rest: both thick ends on the ground, the right one ``gap`` (axis to axis) away."""
    across = P["gap"] / math.sin(math.radians(P["tilt"]))
    return Stick((0.0, 0.0), P["tilt"], P), Stick((across, 0.0), P["tilt"] + P["turn"], P)


def closed_pose(P, A, B):
    """The right stick's turn and slide that bring its tip level with the left stick's and against it, thick
    ends still ``gap`` apart (y: rig px, down)."""
    touch = 2 * P["ht"]
    deg = P["tilt"] + math.degrees(math.asin((P["gap"] - touch) / P["L"]))
    tip = A(P["L"], -touch)
    o = Stick((0, 0), deg, P)(P["L"], 0)
    N = Stick((tip[0] - o[0], tip[1] - o[1]), deg, P)
    return N, {"rotate": round(B.deg - deg, 2)}, N.o[0] - B.o[0], N.o[1] - B.o[1]


def low(F):
    """The lowest drawn y of a stick."""
    ends = pill(F, 0, F.P["L"]) if F.P is PROPS["rounded"] else ring(F, 0, F.P["L"])
    return max(y for _, y in F.pts(ends))


def build(style: str) -> Rig:
    P = PROPS[style]
    A, B = sticks(P)
    r = Rig("Chopsticks", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.part("body", list(A.o), parent=None, std="body", z=0)
    DRAW[style](r, A, P)
    r.part("stick", list(B.o), parent="body", z=1)
    DRAW[style](r, B, P)
    N, pose, dx, dy = closed_pose(P, A, B)
    lift = low(B) - max(low(A), low(N))
    r.ground()
    r.state("open", {"body": {"y": 0}, "stick": {"rotate": 0, "x": 0, "y": 0}})
    r.state("closed", {"body": {"y": in_px(round(lift, 2))},
                       "stick": {**pose, "x": in_px(round(dx, 2)), "y": in_px(round(dy, 2))}})
    pts = [q for p in r.data["parts"] for sh in p["shapes"] for q in sh.get("points") or []]
    w = max(q[0] for q in pts) - min(q[0] for q in pts)
    h = max(q[1] for q in pts) - min(q[1] for q in pts)
    k = STICK_CM / P["L"]
    r.asset(style=style, size_cm={"h": round(h * k, 1), "w": round(w * k, 1), "d": 1.0}, **META)
    r.variant("colour", "wood", colours=WOOD[style])
    ja, jb = r.data["parts"][0]["joint"], r.data["parts"][1]["joint"]
    a, u = math.radians(P["tilt"]), P["L"] * 0.36
    r.wear("hand_r", "centre", fit="held",
           spot=((ja[0] + jb[0]) / 2 + u * math.cos(a), (ja[1] + jb[1]) / 2 - u * math.sin(a)))
    r.data["description"] = (f"{style.capitalize()} pair of red lacquered chopsticks, side view, leaning side by side "
                             f"with the thin eating ends up right: {LOOK[style]}, dark thick ends; states open (at "
                             "rest) and closed (the tips pinch together); colour variant wood; " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I4",
                                                  "chopsticks"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"chopsticks-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
