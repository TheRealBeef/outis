#!/usr/bin/env python3
"""suspension railway (a car hanging under a steel rail on tall supports) in every style (rounded, simple,
professional) from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the overhead rail girder) + support_1 / support_2 (its supports) + bogie (moves
  along the rail; draws the two hanger plates) + wheel_1 .. wheel_4 (running on top of the rail, each joint at its
  axle) + car (the hanging car) + door (slides back over a dark
  doorway);
- ``PROPS``: proportions per style (rail, supports, wheels, car, windows, door);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states.

    python scripts/dev/assets/items/suspension_railway.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/suspension_railway.py --style simple --save

States: ``off`` (the rest drawing), ``on`` (windows lit, headlight glows), ``open`` (door slid back), ``start`` /
``end`` (the car at the back / front of its stretch of rail, wheels rolled to match), ``car`` (car, hangers and wheels
alone at their height) and ``track`` (rail and supports alone).

Rig coords: y down, ground at y 0, x 0 under the middle; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, in_px, shade_split, spline, split_pieces, thick  # noqa: E402

META = dict(id="suspension_railway", name="suspension railway", emoji="1F69F", group="travel_places",
            subgroup="transport-air", kind="vehicle", template="object_rigid", drawn="side", main="body", tier=2,
            ground=[0, 0],  # state car hangs at its height over the ground
            size_cm={"h": 800, "w": 1440, "d": 560},
            tags=["suspension railway", "suspended monorail", "hanging train", "elevated train", "rail", "vehicle",
                  "transport", "city"], aliases=["hanging railway", "suspended railway"])

SKELETON = {"body": (None, 0, "body"), "support_1": ("body", -6, None), "support_2": ("body", -6, None),
            "bogie": ("body", 1, None), "wheel_1": ("bogie", 2, "wheel_1"), "wheel_2": ("bogie", 2, "wheel_2"),
            "wheel_3": ("bogie", 2, "wheel_3"), "wheel_4": ("bogie", 2, "wheel_4"),
            "car": ("bogie", 3, None), "door": ("car", 4, "door")}
WHEELS = ("wheel_1", "wheel_2", "wheel_3", "wheel_4")
CAR = ("bogie", *WHEELS, "car", "door")
TRACK = ("body", "support_1", "support_2")

# rig px: rl = half rail length, gt / gb = girder top / bottom, sx = support |x|, st / sf = half spread of a support's
# legs at the top / foot, lw = leg width (rounded: one post, sf = half foot,
# lw = half post), R = wheel radius, hx = hanger |x|, wb = half wheelbase, hl = half car length,
# T / S = car roof / floor, win = window top / bottom, dw = door width, go = travel each way,
# lamp = its height above the floor
PROPS = {
    "rounded": {"rl": 188, "gt": -184, "gb": -166, "sx": 149, "sf": 25, "lw": 12, "R": 12, "hx": 46,
                "wb": 15, "hl": 84, "T": -141, "S": -52, "win": (-123, -93), "dw": 34, "go": 22, "lamp": 22},
    "simple": {"rl": 187, "gt": -184, "gb": -166, "sx": 148, "st": 8, "sf": 25, "lw": 12, "R": 11, "hx": 52,
               "wb": 14, "hl": 90, "T": -146, "S": -58, "win": (-130, -100), "dw": 34, "go": 22, "lamp": 22},
    "professional": {"rl": 187, "gt": -184, "gb": -167, "sx": 149, "st": 6, "sf": 22, "lw": 8, "R": 11, "hx": 54,
                     "wb": 14, "hl": 96, "T": -148, "S": -70, "win": (-134, -108), "dw": 32, "go": 22, "lamp": 26},
}


def joints(P):
    y = P["gt"] - P["R"]
    out = {"body": (0.0, 0.0), "support_1": (-P["sx"], 0.0), "support_2": (P["sx"], 0.0), "bogie": (0.0, P["gt"]),
           "car": (0.0, P["T"] + 6.0), "door": (0.0, P["win"][0] - 6.0)}
    for pid, x in zip(WHEELS, (-P["hx"] - P["wb"], -P["hx"] + P["wb"], P["hx"] - P["wb"], P["hx"] + P["wb"])):
        out[pid] = (float(x), float(y))
    return out


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def flip(pts):
    return [(-x, y) for x, y in reversed(pts)]


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def lay(r, hull, window, fill, **kw):
    """A flat face of a hull inside a convex window, one piece per closed area."""
    for pc in split_pieces(clip(hull, window)):
        r.poly(pc, fill, **{"stroke": "none", **kw})


def panes(P, gap, end):
    """The two side windows (x0, x1), the door between them; ``end`` = the cab glass's |x|."""
    a, b = P["dw"] / 2 + gap, end - gap
    return [(-b, -a), (a, b)]


def lamp_at(P):
    return P["hl"] - 11, P["S"] - P["lamp"]


# ── rounded ───────────────────────────────────────────────────────────────
def draw_rounded(r, J, P):
    gt, gb, R, hl, T, S = P["gt"], P["gb"], P["R"], P["hl"], P["T"], P["S"]
    for k, s in ((1, -1), (2, 1)):
        x = s * P["sx"]
        part(r, J, f"support_{k}")
        w, f = P["lw"], P["sf"]
        r.poly(even(fillet([(x - w, gb - 4), (x + w, gb - 4), (x + w + 3, -14), (x - w - 3, -14)], 3), 3), "$steel",
               smooth=True)
        r.rrect(x + 2, gb + 4, w - 2, -gb - 24, 5, "$steel.shade", stroke="none")
        r.rrect(x - f, -18, 2 * f, 18, 9, "$steel")
        r.rrect(x - w - 8, gb - 4, 2 * w + 16, 18, 9, "$steel")
    part(r, J, "body")
    r.rrect(-P["rl"], gt, 2 * P["rl"], gb - gt, 9, "$steel")
    r.rrect(-P["rl"] + 5, gb - 8, 2 * P["rl"] - 10, 6, 3, "$steel.shade", stroke="none")
    part(r, J, "bogie")
    for s in (-1, 1):
        x, w = s * P["hx"], P["wb"]
        pts = [(x - w - 5, gt - R - 2), (x + w + 5, gt - R - 2), (x + 10, gb + 4), (x + 10, T + 12), (x - 10, T + 12),
               (x - 10, gb + 4)]
        r.poly(even(fillet(pts, [8, 8, 9, 3, 3, 9]), 2), "$dark", smooth=True)
    for pid in WHEELS:
        x, y = J[pid]
        part(r, J, pid).circle(x, y, R, "$dark")
        r.capsule((x - 3.4, y + 3.4), (x + 3.4, y - 3.4), 4.9, fill="$hub", stroke="none")
    hull = even(fillet([(-hl, S), (-hl + 5, T), (hl - 5, T), (hl, S)], [26, 34, 34, 26]), 3)
    y0, y1 = P["win"]
    end = hl - 24
    door = (-P["dw"] / 2, y0 - 6, P["dw"], S - y0 - 6)

    def car(glass):
        r.poly(hull, "$body", smooth=True)
        lay(r, hull, box(-hl - 4, y0 - 7, hl + 4, y1 + 7), "$band")
        lay(r, hull, box(-hl - 4, S - 11, hl + 4, S + 3), "$body.shade")
        for a, b in panes(P, 7, end):
            r.rrect(a, y0, b - a, y1 - y0, 8, glass, stroke="none")
        ws = even(fillet([(end, y0), (hl - 9, y0), (hl - 5, y1), (end, y1)], 6), 2)
        r.poly(ws, glass, smooth=True, stroke="none")
        r.poly(flip(ws), glass, smooth=True, stroke="none")
        r.rrect(*door, 7, "$dark", stroke="none")
        lx, ly = lamp_at(P)
        r.circle(lx - 2, ly, 6.5, "$lamp", stroke="none")
        r.circle(-lx + 2, ly, 5.5, "$tail", stroke="none")

    def leaf(glass):
        r.rrect(*door, 7, "$door", stroke="none")
        r.rrect(door[0] + 7, y0 + 1, P["dw"] - 14, y1 - y0 + 4, 6, glass, stroke="none")
    both(r, J, car, leaf)


# ── simple ────────────────────────────────────────────────────────────────
def draw_simple(r, J, P):
    gt, gb, R, hl, T, S = P["gt"], P["gb"], P["R"], P["hl"], P["T"], P["S"]
    for k, s in ((1, -1), (2, 1)):
        x, w = s * P["sx"], P["lw"] / 2
        part(r, J, f"support_{k}")
        for side, tone in ((1, "$steel.shade"), (-1, "$steel")):
            a, b = x + side * P["st"], x + side * P["sf"]
            r.poly([(a - w, gb - 3), (a + w, gb - 3), (b + w + 1, 0), (b - w - 1, 0)], tone)
        r.rect(x - 16, -96, 32, 10, "$steel")
    part(r, J, "body")
    r.rect(-P["rl"], gt, 2 * P["rl"], gb - gt, "$steel", r=2)
    r.rect(-P["rl"] + 1, gb - 11, 2 * P["rl"] - 2, 10, "$steel.shade", stroke="none")
    part(r, J, "bogie")
    for s in (-1, 1):
        x, w = s * P["hx"], P["wb"]
        r.poly([(x - w - 6, gt - R - 2), (x + w + 6, gt - R - 2), (x + w + 6, gt - R + 7), (x + 9, gb), (x + 9, T + 12),
                (x - 9, T + 12), (x - 9, gb), (x - w - 6, gt - R + 7)], "$dark")
    for pid in WHEELS:
        x, y = J[pid]
        q = R * 0.52
        part(r, J, pid).circle(x, y, R, "$dark").rect(x - q, y - q, 2 * q, 2 * q, "$hub", stroke="none")
    hull = fillet([(-hl + 12, S), (-hl, S - 16), (-hl, -106), (-hl + 14, T + 6), (-hl + 24, T), (hl - 24, T),
                   (hl - 14, T + 6), (hl, -106), (hl, S - 16), (hl - 12, S)], [3, 4, 5, 4, 4, 4, 4, 5, 4, 3], n=2)
    y0, y1 = P["win"]
    end = hl - 27
    door = (-P["dw"] / 2, y0 - 5, P["dw"], S - y0 - 3)

    def car(glass):
        r.poly(hull, "$body")
        for pc in split_pieces(shade_split(hull, (-20, S), (hl + 2, -104), least=6)[1]):
            r.poly(pc, "$body.shade", stroke="none")
        lay(r, hull, box(-hl - 4, y1 + 6, hl + 4, y1 + 16), "$band")
        for a, b in panes(P, 6, end):
            r.rect(a, y0, b - a, y1 - y0, glass, r=2, stroke="none")
        ws = [(end, y0), (hl - 16, y0), (hl - 7, -107), (hl - 7, y1), (end, y1)]
        r.poly(ws, glass, stroke="none")
        r.poly(flip(ws), glass, stroke="none")
        r.rect(*door, "$dark", r=2, stroke="none")
        lx, ly = lamp_at(P)
        r.rect(lx - 6, ly - 6, 12, 11, "$lamp", r=1, stroke="none")
        r.rect(-lx - 5, ly - 6, 10, 11, "$tail", r=1, stroke="none")

    def leaf(glass):
        r.rect(*door, "$door", r=2, stroke="none")
        r.rect(door[0] + 7, y0 + 2, P["dw"] - 14, y1 - y0 + 4, glass, r=1.5, stroke="none")
    both(r, J, car, leaf)


# ── professional ──────────────────────────────────────────────────────────
def draw_professional(r, J, P):
    gt, gb, R, hl, T, S = P["gt"], P["gb"], P["R"], P["hl"], P["T"], P["S"]

    def leg_x(y):
        t = (y - gb) / -gb
        return P["st"] + (P["sf"] - P["st"]) * t
    for k, s in ((1, -1), (2, 1)):
        x, w = s * P["sx"], P["lw"] / 2
        part(r, J, f"support_{k}")
        for y in (-58, -118):
            r.rect(x - leg_x(y), y - 3, 2 * leg_x(y), 6, "$steel.shade")
        for side, tone in ((1, "$steel.shade"), (-1, "$steel")):
            a, b = x + side * P["st"], x + side * P["sf"]
            r.poly([(a - w, gb - 2), (a + w, gb - 2), (b + w, -4), (b - w, -4)], tone)
            r.rect(b - w - 3, -5, 2 * w + 6, 5, "$steel", r=1)
        r.rect(x - 14, gb - 2, 28, 8, "$steel", r=1)
    part(r, J, "body")
    r.rect(-P["rl"], gt, 2 * P["rl"], gb - gt, "$steel", r=1)
    r.rect(-P["rl"] + .8, gt + 4, 2 * P["rl"] - 1.6, gb - gt - 8, "$steel.shade", stroke="none")
    for i in range(-7, 8):
        r.rect(i * 24 - 2.4, gt + 4, 4.8, gb - gt - 8, "$steel", stroke="none")
    part(r, J, "bogie")
    for s in (-1, 1):
        x, w = s * P["hx"], P["wb"]
        half = [(x + w + 5, gt - R - 3), (x + w + 5, gt - R + 4), *spline([(x + 12, gt + 3), (x + 7, gb - 2),
                (x + 6.5, T + 10)], per=5, closed=False)]
        r.poly([*half, *[(2 * x - a, b) for a, b in reversed(half)]], "$dark")
        r.rect(x - 13, T - 4, 26, 12, "$steel", r=1.5)
    for pid in WHEELS:
        x, y = J[pid]
        part(r, J, pid).circle(x, y, R, "$dark").circle(x, y, R * .66, "$hub", stroke="none")
        r.poly(thick([(x - 3.4, y - 3.4), (x + 3.4, y + 3.4)], 4.6, cap="butt"), "$dark", stroke="none")
    nose = spline([(hl - 34, T), (hl - 19, T + 3), (hl - 7, -128), (hl - 1, -104), (hl, S - 16), (hl - 5, S - 4),
                   (hl - 16, S)], per=6, closed=False)
    hull = [*flip(nose), *nose]
    y0, y1 = P["win"]
    end = hl - 27
    door = (-P["dw"] / 2, y0 - 4, P["dw"], S - y0 + 1)

    def car(glass):
        r.poly(hull, "$body")
        lay(r, hull, box(-hl - 4, S - 9, hl + 4, S + 3), "$body.shade")
        lay(r, hull, box(-hl - 4, y1 + 6, hl + 4, y1 + 12), "$band", stroke=None)
        r.rrect(-hl + 34, T + 3.5, 2 * hl - 78, 4.8, 2.4, "$body.light", stroke="none")
        for a, b in panes(P, 5, end):
            w = (b - a - 4) / 2
            for q in (a, a + w + 4):
                r.rrect(q, y0, w, y1 - y0, 3, glass)
        ws = [(end, y0), *spline([(hl - 15, y0), (hl - 9, -122), (hl - 5.5, y1)], per=5, closed=False), (end, y1)]
        r.poly(ws, glass)
        r.poly(flip(ws), glass)
        for x in (end, -hl + 10):
            r.poly([(x + 5, y0 + 4), (x + 10, y0 + 4), (x + 7, y1 - 4), (x + 3, y1 - 4)], "#ffffff", stroke="none",
                   opacity=0.6)
        r.rect(*door, "$dark", r=2, stroke="none")
        lx, ly = lamp_at(P)
        r.rrect(lx - 5, ly - 4, 12, 8, 3, "$lamp")
        r.rrect(-lx - 7, ly - 4, 11, 8, 3, "$tail")

    def leaf(glass):
        r.rect(*door, "$door", r=2)
        r.rect(door[0] + 5, y0 + 1, P["dw"] - 10, y1 - y0 + 6, glass, r=2)
    both(r, J, car, leaf)


def both(r, J, car, leaf):
    """The car and its door, each with a "lit" drawing (warm windows)."""
    for pid, draw in (("car", car), ("door", leaf)):
        part(r, J, pid)
        draw("$window")
        r.draw("lit")
        draw("$lamp")
        r.draw()


COLOURS = {
    "rounded": {"body": "#3d8bff", "band": "#fff3dc", "window": "#bfe3ff", "door": "#ffd23f", "steel": "#b8c4d2",
                "dark": "#5b6675", "hub": "#d5dce4", "lamp": "#ffe27a", "tail": "#e8443a", "line": "#143468"},
    "simple": {"body": "#3d8bff", "band": "#fff3dc", "window": "#bfe3ff", "door": "#ffd23f", "steel": "#b8c4d2",
               "dark": "#5b6675", "hub": "#d5dce4", "lamp": "#ffe27a", "tail": "#e8443a", "line": "#1f4f99"},
    "professional": {"body": "#3a7cc4", "band": "#f8efdc", "window": "#c3dcf0", "door": "#e2b843",
                     "steel": "#c4cad1", "dark": "#5b6675", "hub": "#d5dce4", "lamp": "#f4dc8c", "tail": "#c94a3f",
                     "line": "#17324f"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
LOOK = {"rounded": "a chubby blue toy car with round ends, a cream window band and a fat pale rail on chunky posts",
        "simple": "a crisp blue card car with cut corners, a cream stripe, a straight shade cut and A-frame supports",
        "professional": "a slim blue car at real ratios with curved ends, a ribbed steel girder and braced "
                        "A-frame supports"}


def states(r, P):
    """off / on / open / start / end / car / track; every state sets every part."""
    rest = {pid: {"swap": "plain"} for pid in SKELETON}
    rest["bogie"]["x"] = rest["door"]["x"] = 0
    for w in WHEELS:
        rest[w]["rotate"] = 0

    def pose(**over):
        return {pid: {**p, **over.get(pid, {})} for pid, p in rest.items()}

    def without(pids):
        return pose(**{pid: {"swap": "none"} for pid in pids})

    def at(s):
        roll = round(math.degrees(s * P["go"] / P["R"]), 1)
        return pose(bogie={"x": in_px(s * P["go"])}, **{w: {"rotate": roll} for w in WHEELS})
    r.state("off", pose())
    r.state("on", pose(car={"swap": "lit"}, door={"swap": "lit"}))
    r.state("open", pose(door={"x": in_px(-P["dw"] - 3)}))
    r.state("start", at(-1))
    r.state("end", at(1))
    r.state("car", without(TRACK))
    r.state("track", without(CAR))


def build(style: str) -> Rig:
    """One style of the suspension railway: the shared skeleton and metadata, that style's drawing and states."""
    P = PROPS[style]
    r = Rig("Suspension railway", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, joints(P), P)
    for pid in TRACK:
        r.mark(pid, still="place")
    r.mark("bogie", still="car")
    for p in r.data["parts"]:
        p.setdefault("swaps", {})["none"] = {"shapes": []}
    states(r, P)
    r.glow(lamp_at(P), 13, GLOW[style], states=("on",), rays=0, parent="car", z=5)
    r.data["description"] = (
        f"{style.capitalize()} suspension railway (a car hanging under an overhead steel rail on two tall "
        f"supports): {LOOK[style]}; side view facing right, two hangers with wheels running on top of the rail, a "
        "yellow sliding door. States off / on (windows lit, headlight glowing) / open (door slid back) / start "
        "and end (the car at the back / front of its stretch of rail: do start, then end, and it glides "
        "along, wheels rolling) / car (car, hangers and wheels alone at their height) "
        "/ track (rail and supports alone). For a long "
        "ride use two or more copies at one size and ground line: "
        "state track copies end to end across the frame (still), and in front of them one in state car that drives.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "suspension_railway"),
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
        sheet.save(os.path.join(a.out, f"suspension_railway-{name}-sheet{'-' + a.tag if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
