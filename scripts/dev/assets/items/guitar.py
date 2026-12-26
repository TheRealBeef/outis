#!/usr/bin/env python3
"""Guitar in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the acoustic body, two bouts and a waist, soundhole and bridge) + fretboard (the neck
  with its nut, behind the body so its heel hides) + headstock + pegs (tuning pegs sticking out of the head, another
  material) + strings (bridge to nut, over the soundhole: rest / strum drawings) + grip and pluck (drawing-less
  hand points: the fretting hand on the neck, the strumming hand over the soundhole), the same in every style;
- ``PROPS``: proportions per style (body length, bout half widths, neck and head);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states rest / strum + the red colour variant.

    python scripts/dev/assets/items/guitar.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/guitar.py --style simple --save

Part ids avoid creature joint names (neck, head): body clips (nod, crouch, flinch) would bend the guitar.

Side view (its long face) of an acoustic guitar leaning 40 degrees like a long thin thing, the head up on the
right, the body on the ground at the lower left. Rounded = one soft chunky figure-eight hull, fat neck, a round
head, flat with one soft shade band; simple = a faceted body with straight sides, a cut-corner head, one
straight-chord shade; professional = real-ratio body, slim neck with frets, six thin strings, hard shade and a
white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the drawing's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="guitar", name="guitar", emoji="1F3B8", group="objects", subgroup="musical-instrument",
            tags=["guitar", "acoustic guitar", "music", "instrument", "strings", "strum", "play", "holdable"],
            kind="object", template="object_rigid", drawn="side", main="wood", tier=1,
            aliases=["acoustic guitar", "six-string"])
REAL_LENGTH_CM = 100.0
LEAN = 40.0

SKELETON = {"body": (None, 0, "body"), "fretboard": ("body", -1, None), "headstock": ("fretboard", -2, None),
            "pegs": ("headstock", -3, None), "strings": ("body", 2, None), "grip": ("fretboard", 0, None),
            "pluck": ("body", 0, None)}

PROPS = {
    "rounded": {"BL": 104, "W1": 47, "W2": 37, "nu": 158, "nw": 10, "hl": 32, "hw": 15, "sr": 14, "sn": 3,
                "sw": 2.8, "pg": 6.0, "pegs": 2},
    "simple": {"BL": 100, "W1": 43, "W2": 33, "nu": 162, "nw": 8.5, "hl": 30, "hw": 12.5, "sr": 12, "sn": 4,
               "sw": 2.2, "pg": 4.0, "pegs": 2},
    "professional": {"BL": 100, "W1": 39, "W2": 29, "nu": 164, "nw": 5.6, "hl": 34, "hw": 8.5, "sr": 10.5, "sn": 6,
                     "sw": 1.1, "pg": 3.2, "pegs": 3},
}
A = math.radians(LEAN)
D = (math.cos(A), -math.sin(A))
N = (math.sin(A), math.cos(A))


def at(u, v=0.0):
    """Axis frame -> rig px (before r.ground())."""
    return (round(u * D[0] + v * N[0], 2), round(u * D[1] + v * N[1], 2))


def hw(P, u):
    """The body's half width at u: a smooth union of the lower and upper bout ellipses (the waist between)."""
    BL = P["BL"]
    out = 0.0
    for c, a, b in ((BL * 0.31, BL * 0.31, P["W1"]), (BL * 0.76, BL * 0.24, P["W2"])):
        t = (u - c) / a
        e = b * math.sqrt(max(0.0, 1 - t * t))
        out += e ** 4
    return out ** 0.25


def body_side(P, us):
    return [at(u, hw(P, u)) for u in us], [at(u, -hw(P, u)) for u in us]


def body_pts(P, n=40):
    BL = P["BL"]
    us = [BL * (0.5 - 0.5 * math.cos(math.pi * k / n)) for k in range(n + 1)]
    right, left = body_side(P, us)
    return right + left[::-1][1:-1]


def u_hole(P):
    return P["BL"] * 0.68


def u_bridge(P):
    return P["BL"] * 0.22


def joints(P):
    return {"body": at(P["BL"] * 0.45), "fretboard": at(P["BL"] - 4), "headstock": at(P["nu"]), "pegs": at(P["nu"] + P["hl"] / 2),
            "strings": at((u_bridge(P) + P["nu"]) / 2), "grip": at(P["nu"] - 16), "pluck": at(u_hole(P))}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def band_pts(P, u0, u1, inset, depth, n=24, power=0.7):
    outer, inner = [], []
    for k in range(n + 1):
        t = k / n
        u = u0 + (u1 - u0) * t
        h = hw(P, u) - inset
        d = depth * max(0.0, math.sin(math.pi * t)) ** power
        outer.append(at(u, h))
        inner.append(at(u, h - d))
    return outer + inner[::-1]


def string_vs(P, u):
    """The strings' v positions at u (spread wider at the bridge, closer at the nut)."""
    n = P["sn"]
    ub, un = u_bridge(P), P["nu"]
    t = (u - ub) / (un - ub)
    spread = P["nw"] * (0.78 + (0.62 - 0.78) * t) * (1 if n > 1 else 0)
    return [spread * (-1 + 2 * k / (n - 1)) if n > 1 else 0.0 for k in range(n)]


def strings(r, P, fill, vib=0.0, ghost=None):
    """Each string a stroke-none slim quad from the bridge to the nut; ``vib`` > 0 = the strummed blur: a lens
    bulging ``vib`` px each way in the middle (pale ghost) under the string itself."""
    ub, un = u_bridge(P) + 3, P["nu"]
    w = P["sw"] / 2
    m = 12
    for k in range(P["sn"]):
        if vib:
            a, b = [], []
            for j in range(m + 1):
                t = j / m
                u = ub + (un - ub) * t
                v = string_vs(P, u)[k]
                d = w + vib * math.sin(math.pi * t)
                a.append(at(u, v - d))
                b.append(at(u, v + d))
            r.poly(a + b[::-1], ghost or fill, stroke="none", opacity=0.55)
        v0, v1 = string_vs(P, ub)[k], string_vs(P, un)[k]
        r.poly([at(ub, v0 - w), at(un, v1 - w), at(un, v1 + w), at(ub, v0 + w)], fill, stroke="none")


def neck_pts(P, cut=0.0):
    u0, u1, w = P["BL"] - 8, P["nu"] + 2, P["nw"]
    return [at(u0, -w), at(u1, -w), at(u1, w), at(u0, w)]


def draw_rounded(r, J, P):
    BL, nu, hl, hwid = P["BL"], P["nu"], P["hl"], P["hw"]
    part(r, J, "body")
    r.poly(even(body_pts(P, 48), 3), "$wood", smooth=True)
    r.poly(even(band_pts(P, BL * 0.06, BL * 0.94, 5, 13), 3), "$wood.shade", smooth=True, stroke="none")
    r.circle(*at(u_hole(P)), P["sr"], "$hole", stroke="none")
    r.capsule(at(u_bridge(P), -P["W1"] * 0.42), at(u_bridge(P), P["W1"] * 0.42), 5.5, fill="$neck", stroke="none")
    part(r, J, "fretboard")
    r.poly(soft(neck_pts(P), 4, 24), "$neck", smooth=True)
    for u in (BL + 18, BL + 38):
        r.circle(*at(u), 3.2, "$string", stroke="none")
    r.capsule(at(nu - 1, -P["nw"] + 2), at(nu - 1, P["nw"] - 2), 3.0, fill="$string", stroke="none")
    part(r, J, "headstock")
    r.poly(soft([at(nu - 2, -hwid * 0.8), at(nu + hl, -hwid), at(nu + hl, hwid), at(nu - 2, hwid * 0.8)], 9, 26),
           "$neck", smooth=True)
    part(r, J, "pegs")
    for k in range(P["pegs"]):
        u = nu + hl * (0.32 + 0.4 * k)
        for s in (-1, 1):
            r.circle(*at(u, s * (hwid + 3)), P["pg"], "$peg")
    part(r, J, "strings")
    strings(r, P, "$string")
    r.draw("strum")
    strings(r, P, "$string", vib=2.3)
    r.draw()
    part(r, J, "grip")
    part(r, J, "pluck")


def draw_simple(r, J, P):
    BL, nu, hl, hwid = P["BL"], P["nu"], P["hl"], P["hw"]
    part(r, J, "body")
    us = [0.03, 0.1, 0.22, 0.38, 0.5, 0.6, 0.72, 0.86, 0.97]
    right = [at(BL * f, hw(P, BL * f)) for f in us]
    left = [at(BL * f, -hw(P, BL * f)) for f in us]
    body = fillet(right + left[::-1], 2.5)
    r.poly(body, "$wood")
    _, dark = shade_split(body, at(-10, P["W1"] * 0.5), at(BL + 10, P["W2"] * 0.42), least=5)
    if dark:
        r.poly(dark, "$wood.shade", stroke="none")
    hole = [at(u_hole(P) + P["sr"] * math.cos(math.radians(a)), P["sr"] * math.sin(math.radians(a)))
            for a in range(15, 375, 45)]
    r.poly(hole, "$hole", stroke="none")
    ub = u_bridge(P)
    r.poly([at(ub - 4, -P["W1"] * 0.42), at(ub + 4, -P["W1"] * 0.42), at(ub + 4, P["W1"] * 0.42),
            at(ub - 4, P["W1"] * 0.42)], "$neck", stroke="none")
    part(r, J, "fretboard")
    r.poly(neck_pts(P), "$neck")
    for u in (BL + 18, BL + 38):
        r.poly([at(u - 2.5, -2.5), at(u + 2.5, -2.5), at(u + 2.5, 2.5), at(u - 2.5, 2.5)], "$string", stroke="none")
    r.poly([at(nu - 3, -P["nw"] + 1), at(nu + 1, -P["nw"] + 1), at(nu + 1, P["nw"] - 1), at(nu - 3, P["nw"] - 1)],
           "$string", stroke="none")
    part(r, J, "headstock")
    c = 4
    head = [at(nu - 2, -hwid * 0.8), at(nu + hl - c, -hwid), at(nu + hl, -hwid + c), at(nu + hl, hwid - c),
            at(nu + hl - c, hwid), at(nu - 2, hwid * 0.8)]
    r.poly(head, "$neck")
    _, dark = shade_split(head, at(nu - 4, hwid * 0.35), at(nu + hl + 4, hwid * 0.25), least=4)
    if dark:
        r.poly(dark, "$neck.shade", stroke="none")
    part(r, J, "pegs")
    g = P["pg"]
    for k in range(P["pegs"]):
        u = nu + hl * (0.3 + 0.45 * k)
        for s in (-1, 1):
            v = s * (hwid + g * 0.6)
            r.poly([at(u - g, v - g), at(u + g, v - g), at(u + g, v + g), at(u - g, v + g)], "$peg")
    part(r, J, "strings")
    strings(r, P, "$string")
    r.draw("strum")
    strings(r, P, "$string", vib=2.0)
    r.draw()
    part(r, J, "grip")
    part(r, J, "pluck")


def draw_professional(r, J, P):
    BL, nu, hl, hwid = P["BL"], P["nu"], P["hl"], P["hw"]
    part(r, J, "body")
    r.poly(even(body_pts(P, 56), 2.5), "$wood", smooth=True)
    r.poly(band_pts(P, BL * 0.04, BL * 0.96, 1.2, 9, 28, 0.45), "$wood.shade", stroke="none")
    uh, sr = u_hole(P), P["sr"]
    r.ring(*at(uh), sr + 3.2, sr + 1.4, "$neck", stroke="none")
    r.poly([at(uh - sr - 3, sr * 0.9), at(uh - sr * 0.2, sr + 7), at(uh - sr * 1.4, sr + 9),
            at(uh - sr * 2.3, sr * 0.6)], "$guard", smooth=True)
    r.circle(*at(uh), sr, "$hole", stroke="none")
    ub = u_bridge(P)
    r.poly(soft([at(ub - 4, -P["W1"] * 0.36), at(ub + 4, -P["W1"] * 0.36), at(ub + 4, P["W1"] * 0.36),
                 at(ub - 4, P["W1"] * 0.36)], 2, 24), "$neck", smooth=True)
    r.poly([at(ub + 1.5, -P["W1"] * 0.2), at(ub + 2.7, -P["W1"] * 0.2), at(ub + 2.7, P["W1"] * 0.2),
            at(ub + 1.5, P["W1"] * 0.2)], "$string", stroke="none")
    r.capsule(at(BL * 0.16, -P["W1"] * 0.62), at(BL * 0.36, -P["W1"] * 0.7), 2.0, 1.6, fill="#ffffff",
              stroke="none")
    part(r, J, "fretboard")
    r.poly(neck_pts(P), "$neck")
    for k in range(9):
        u = nu - 6 - k * 6.4
        r.poly([at(u, -P["nw"] + 0.5), at(u + 0.9, -P["nw"] + 0.5), at(u + 0.9, P["nw"] - 0.5),
                at(u, P["nw"] - 0.5)], "$fret", stroke="none")
    r.poly([at(nu - 1.5, -P["nw"]), at(nu + 1, -P["nw"]), at(nu + 1, P["nw"]), at(nu - 1.5, P["nw"])], "$string",
           stroke="none")
    r.poly([at(BL - 6, P["nw"] * 0.35), at(nu, P["nw"] * 0.35), at(nu, P["nw"] - 0.5), at(BL - 6, P["nw"] - 0.5)],
           "$neck.shade", stroke="none")
    part(r, J, "headstock")
    head = [at(nu - 1, -P["nw"] - 0.5), at(nu + 6, -hwid), at(nu + hl - 3, -hwid - 0.8), at(nu + hl, -hwid + 2),
            at(nu + hl - 1.5, 0), at(nu + hl, hwid - 2), at(nu + hl - 3, hwid + 0.8), at(nu + 6, hwid),
            at(nu - 1, P["nw"] + 0.5)]
    r.poly(soft(head, 2, 40), "$neck", smooth=True)
    r.poly([at(nu + 4, hwid * 0.3), at(nu + hl - 3, hwid * 0.3), at(nu + hl - 3, hwid - 1), at(nu + 6, hwid - 1)],
           "$neck.shade", stroke="none")
    part(r, J, "pegs")
    g = P["pg"]
    for k in range(P["pegs"]):
        u = nu + 9 + k * 8.5
        for s in (-1, 1):
            r.capsule(at(u, s * (hwid - 1)), at(u, s * (hwid + 3.5)), 1.2, fill="$peg")
            r.ellipse(*at(u, s * (hwid + 5)), g * 0.75, g, "$peg", rotate=-LEAN)
    part(r, J, "strings")
    strings(r, P, "$string")
    r.draw("strum")
    strings(r, P, "$string", vib=0.8)
    r.draw()
    part(r, J, "grip")
    part(r, J, "pluck")


COLOURS = {
    "rounded": {"wood": "#ff8f2e", "neck": "#8a4a24", "hole": "#4a2a18", "string": "#fff3dc", "peg": "#b8c4d2",
                "line": "#5a2a08"},
    "simple": {"wood": "#ff9a2e", "neck": "#8f5229", "hole": "#4a2a18", "string": "#fff3dc", "peg": "#b8c4d2",
               "line": "#94480f"},
    "professional": {"wood": "#d9843a", "neck": "#6e4128", "hole": "#33211a", "string": "#efe6d2",
                     "peg": "#c4cad1", "guard": "#5d3a24", "fret": "#c4cad1", "line": "#57341a"},
}
VARIANTS = {
    "red": {"rounded": {"wood": "#e8443a", "line": "#5a1410"},
            "simple": {"wood": "#e8443a", "line": "#94261f"},
            "professional": {"wood": "#c94a3f", "line": "#501d19"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft chunky figure-eight body, a fat neck and round head with big peg knobs, three cream "
                   "strings, flat with a soft shade band down the lower rim",
        "simple": "a faceted straight-sided body, a straight neck, a cut-corner head with block pegs, four strings, "
                  "one straight-chord shade",
        "professional": "a real-ratio body with a rosette, pickguard and bridge, a slim fretted neck, six thin "
                        "strings, hard shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Guitar", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    ppc = (P["nu"] + P["hl"]) / REAL_LENGTH_CM
    r.asset(size_cm={"h": round((y1 - y0) / ppc, 1), "w": round((x1 - x0) / ppc, 1)})
    r.view("side", {})
    r.state("rest", {"strings": {"swap": "plain"}})
    r.state("strum", {"strings": {"swap": "strum"}})
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} acoustic guitar leaning 40 degrees, head up on the right, body on the ground: "
        f"{LOOK[style]}; states rest (still strings) and strum (the strings blur as they ring); colour variant "
        "red. " + r.wear_text() + " The drawing-less part 'pluck' over the soundhole is the strumming-hand point; the strum motion plays the strings.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "guitar"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"guitar-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
