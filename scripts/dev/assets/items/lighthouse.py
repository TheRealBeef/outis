#!/usr/bin/env python3
"""Lighthouse in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the rock), cottage (the keeper's house, behind), tower (red with white bands,
  door), windows (dark / lit), gallery (the balcony), lantern (glass: dark / lit), dome, rotor (the two beams, drawn
  in the lit states only, pivot on the lamp) and the glow, the same in every style;
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the lamp's states off / on / turned (beams seen end-on); the
  rotor clip, slowed down, sweeps the beams (tag rotor offers it).

    python scripts/dev/assets/items/lighthouse.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/lighthouse.py --style simple --save

Styles differ by shape language: rounded = a chunky toy tower with a ball-topped cap on pebble blobs; simple = a
cut-card tower with a faceted cone cap on angular rock and one straight-chord shade; professional = a slender tower at
real ratios with a railing, corbels, glazing bars, a shaded side and gloss.

Rig coords: y down, ground at y 0, x 0 under the tower; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]
sys.path.append(HERE)  # last: calendar.py here must not hide the standard library's

from outis_anim import Rig, bounds  # noqa: E402

META = dict(id="lighthouse", name="lighthouse", emoji="1F6D9", group="travel_places", subgroup="place-building",
            tags=["lighthouse", "light", "tower", "coast", "sea", "harbour", "beam", "building", "place", "rotor"],
            kind="place", template="object_rigid", drawn="side", main="paint", tier=2,
            aliases=["light tower", "harbour light"])
REAL_H = 2600

SKELETON = {"body": (None, 0), "cottage": ("body", -1), "tower": ("body", 1), "windows": ("tower", 2),
            "lantern": ("tower", 2), "gallery": ("tower", 3), "dome": ("tower", 4), "rotor": ("tower", -4)}

# tower = (y foot, half width, y top, half width); bands = white (y low, y high); wins = window centre y; lamp =
# (half width, y bottom, y top); deck = (half width, y bottom, y top); beam = (length, half height at the lamp, at the end)
PROPS = {
    "rounded": {"tower": (-14, 31, -134, 19), "bands": [(-52, -76), (-100, -122)], "wins": (-88,),
                "lamp": (14, -146, -174), "deck": (27, -131, -148), "beam": (96, 7, 21)},
    "simple": {"tower": (-14, 28, -134, 16), "bands": [(-50, -74), (-98, -120)], "wins": (-86,),
               "lamp": (12, -142, -170), "deck": (25, -132, -145), "beam": (96, 6, 20)},
    "professional": {"tower": (-14, 21, -140, 12.5), "bands": [(-42, -66), (-90, -114)], "wins": (-78, -126),
                     "lamp": (9.5, -147, -174), "deck": (19, -140, -147), "beam": (96, 4, 16)},
}


def joints(P):
    lx, ly = 0, (P["lamp"][1] + P["lamp"][2]) / 2
    return {"body": (0, 0), "cottage": (-44, -14), "tower": (0, P["tower"][0]), "windows": (0, P["wins"][0]),
            "lantern": (lx, ly), "gallery": (0, P["deck"][1]), "dome": (0, P["lamp"][2]), "rotor": (lx, ly)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"std": "body"} if pid == "body" else {}
    return r.part(pid, list(J[pid]), parent=parent, z=z, **std)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def half(P, y):
    """Half width of the tower at height y."""
    y0, w0, y1, w1 = P["tower"]
    return w0 + (w1 - w0) * (y - y0) / (y1 - y0)


def slab(P, lo, hi, sag=0.0, a=-1.0, b=1.0, n=12):
    """The tower between two heights, from share a to b of its half width; ``sag``: how far the ring bows down in
    the middle (a round tower)."""
    def row(y, us):
        return [(u * half(P, y), y + sag * (1 - u * u)) for u in us]
    us = [a + (b - a) * i / n for i in range(n + 1)] if sag else [a, b]
    return row(hi, us) + row(lo, us[::-1])


def rpoly(r, pts, fill, rad=4.0, **kw):
    import _rounded
    return _rounded.rpoly(r, [list(p) for p in pts], fill, rad=rad, **kw)


def beams(r, P, y):
    """The two beams either side of the lamp, a soft outer and a brighter inner one."""
    far, h0, h1 = P["beam"]
    for s in (-1, 1):
        for k, op in ((1.0, 0.42), (0.55, 0.5)):
            r.poly([(0, y - h0 * k), (s * far, y - h1 * k), (s * far, y + h1 * k), (0, y + h0 * k)], "$beam",
                   stroke="none", opacity=op)


def draw_rounded(r, J, P):
    y0, _w, y1, _t = P["tower"]
    part(r, J, "body")
    r.path("M -78 0 C -86 -12 -74 -24 -60 -21 C -48 -31 -22 -30 -8 -24 C 10 -32 34 -30 42 -20 "
           "C 58 -24 70 -10 62 0 Z", "$rock")
    r.path("M 26 -4 C 34 -8 34 -16 41 -15 C 53 -18 60 -10 57 -4 Z", "$rock.shade", stroke="none")
    part(r, J, "cottage")
    r.rrect(-67, -48, 52, 36, 4, "$white")
    rpoly(r, [(-76, -44), (-63, -68), (-14, -68), (-14, -44)], "$paint", rad=6)
    r.part("cottage_window", [-49, -33], parent="cottage", z=0)
    r.rrect(-57, -41, 15, 15, 4, "$glass", stroke="none")
    r.draw("lit")
    r.rrect(-57, -41, 15, 15, 4, "$lamp", stroke="none")
    r.draw()
    part(r, J, "tower")
    rpoly(r, slab(P, y0, y1), "$paint", rad=5)
    for lo, hi in P["bands"]:
        r.poly(slab(P, lo, hi, 5), "$white", stroke="none")
    # the round wall's soft shade band down the right
    for lo, hi, fill in ((-18, -52, "$paint"), (-52, -76, "$white"), (-76, -100, "$paint"), (-100, -122, "$white")):
        r.poly(slab(P, lo, hi, 5, 0.55, 0.9), f"{fill}.shade", stroke="none")
    r.path("M -11 -15 L -11 -34 A 11 11 0 0 1 11 -34 L 11 -15 Z", "$wood", stroke="none")
    r.circle(5, -27, 2.6, "$lamp", stroke="none")
    windows(r, J, P, lambda y, f: r.rrect(-6, y - 9, 12, 18, 6, f, stroke="none"))
    part(r, J, "lantern")
    w, lo, hi = P["lamp"]
    for name, fill in ((None, "$glass"), ("lit", "$lamp")):
        r.draw(name)
        r.rrect(-w, hi - 4, 2 * w, lo - hi + 8, 3, fill)
        for x in (-5, 5):
            r.rrect(x - 2.5, hi, 5, lo - hi, 1, "$iron" if not name else "$frame", stroke="none")
    r.draw()
    part(r, J, "gallery")
    w, lo, hi = P["deck"]
    r.rrect(-w, hi, 2 * w, lo - hi, 7, "$iron")
    part(r, J, "dome")
    r.circle(0, -198, 6, "$paint")
    r.path("M -21 -170 C -21 -184 -12 -195 0 -195 C 12 -195 21 -184 21 -170 Q 21 -167 18 -167 L -18 -167 "
           "Q -21 -167 -21 -170 Z", "$paint")


def windows(r, J, P, one):
    part(r, J, "windows")
    for name, fill in ((None, "$glass"), ("lit", "$lamp")):
        r.draw(name)
        for y in P["wins"]:
            one(y, fill)
    r.draw()


def draw_simple(r, J, P):
    y0, _w, y1, _t = P["tower"]
    part(r, J, "body")
    r.poly([(-78, 0), (-74, -14), (-60, -22), (-34, -20), (-20, -28), (24, -28), (42, -20), (54, -18), (64, 0)],
           "$rock")
    r.poly([(20, 0), (42, -20), (54, -18), (64, 0)], "$rock.shade", stroke="none")
    r.poly([(-52, 0), (-34, -20), (-20, -28), (-30, 0)], "$rock.shade", stroke="none")
    part(r, J, "cottage")
    r.poly(rect(-66, -46, -14, -14), "$white")
    r.poly([(-74, -44), (-62, -66), (-12, -66), (-12, -44)], "$paint")
    r.part("cottage_window", [-49, -33], parent="cottage", z=0)
    r.poly(rect(-56, -39, -42, -26), "$glass", stroke="none")
    r.draw("lit")
    r.poly(rect(-56, -39, -42, -26), "$lamp", stroke="none")
    r.draw()
    part(r, J, "tower")
    r.poly(slab(P, y0, y1), "$paint")
    for lo, hi in P["bands"]:
        r.poly(slab(P, lo, hi), "$white", stroke="none")

    def cut(y):  # the chord: from the foot's middle to the top right
        return 0.08 + 0.52 * (y - y0) / (y1 - y0)
    edges = [(y0, "$paint")] + [e for lo, hi in P["bands"] for e in ((lo, "$white"), (hi, "$paint"))]
    for (lo, fill), (hi, _f) in zip(edges, edges[1:] + [(y1, "")]):
        r.poly([(cut(hi) * half(P, hi), hi), (half(P, hi), hi), (half(P, lo), lo), (cut(lo) * half(P, lo), lo)],
               f"{fill}.shade", stroke="none")
    r.poly([(-10, -15), (-10, -36), (-5, -43), (5, -43), (10, -36), (10, -15)], "$wood", stroke="none")
    windows(r, J, P, lambda y, f: r.poly([(-6, y + 9), (-6, y - 5), (-3, y - 9), (3, y - 9), (6, y - 5), (6, y + 9)],
                                         f, stroke="none"))
    part(r, J, "lantern")
    w, lo, hi = P["lamp"]
    for name, fill in ((None, "$glass"), ("lit", "$lamp")):
        r.draw(name)
        r.poly(rect(-w, hi, w, lo), fill)
        r.poly(rect(-2.6, hi, 2.6, lo), "$iron" if not name else "$frame", stroke="none")
    r.draw()
    part(r, J, "gallery")
    w, lo, hi = P["deck"]
    r.poly([(-w, hi), (w, hi), (w, hi + 6), (w - 7, lo), (-w + 7, lo), (-w, hi + 6)], "$iron")
    r.poly([(w * 0.35, lo), (w * 0.6, hi), (w, hi), (w, hi + 6), (w - 7, lo)], "$iron.shade", stroke="none")
    part(r, J, "dome")
    r.poly([(-3, -186), (-3, -202), (3, -202), (3, -186)], "$iron")
    r.poly([(-19, -167), (-19, -172), (-6, -192), (6, -192), (19, -172), (19, -167)], "$paint")
    r.poly([(5, -167), (8, -189), (19, -172), (19, -167)], "$paint.shade", stroke="none")


def draw_professional(r, J, P):
    y0, _w, y1, _t = P["tower"]
    part(r, J, "body")
    r.poly([(-76, 0), (-73, -7), (-66, -10), (-61, -16), (-48, -17), (-36, -16), (-26, -21), (26, -21), (33, -15),
            (44, -14), (50, -8), (59, -6), (62, 0)], "$rock")
    r.poly([(16, 0), (24, -9), (22, -21), (26, -21), (33, -15), (44, -14), (50, -8), (59, -6), (62, 0)],
           "$rock.shade", stroke="none")
    r.poly([(-52, 0), (-46, -7), (-48, -17), (-36, -16), (-34, -8), (-40, 0)], "$rock.shade", stroke="none")
    r.poly([(-66, -9), (-61, -15), (-51, -15.5), (-53, -11)], "$rock.light", stroke="none")
    part(r, J, "cottage")
    r.poly(rect(-62, -37, -12, -14), "$white")
    r.poly(rect(-62, -37, -12, -33), "$white.shade", stroke="none")
    r.poly(rect(-51, -60, -44, -46), "$white")
    r.poly([(-67, -36), (-58, -53), (-12, -53), (-12, -36)], "$paint")
    r.poly([(-67, -36), (-65.4, -39), (-12, -39), (-12, -36)], "$paint.shade", stroke="none")
    r.part("cottage_window", [-41, -25], parent="cottage", z=0)
    for name, fill in ((None, "$glass"), ("lit", "$lamp")):
        r.draw(name)
        for x in (-53, -36):
            r.poly(rect(x - 1.8, -32.8, x + 9.8, -20.2), "$frame")
            r.poly(rect(x, -31, x + 8, -22), fill, stroke="none")
    r.draw()
    part(r, J, "tower")
    r.poly(slab(P, y0, y1), "$paint")
    for lo, hi in P["bands"]:
        r.poly(slab(P, lo, hi, 2.5), "$white")
    edges = [(y0, "$paint")] + [e for lo, hi in P["bands"] for e in ((lo, "$white"), (hi, "$paint"))]
    for (lo, fill), (hi, _f) in zip(edges, edges[1:] + [(y1, "")]):
        r.poly(slab(P, lo - 0.6, hi + 0.6, 2.5 if hi != y1 else 0, 0.5, 0.97), f"{fill}.shade", stroke="none")
    r.poly(slab(P, -69, -88, 0, -0.78, -0.56), "$paint.light", stroke="none")
    r.path("M -8.5 -15 L -8.5 -31 A 8.5 8.5 0 0 1 8.5 -31 L 8.5 -15 Z", "$frame")
    r.path("M -6 -17 L -6 -31 A 6 6 0 0 1 6 -31 L 6 -17 Z", "$wood")
    r.circle(3.2, -26, 1.4, "$lamp", stroke="none")
    r.poly(rect(-11, -18, 11, -14), "$rock.light")

    def pane(y, f):
        r.path(f"M -5 {y + 7} L -5 {y - 3} A 5 5 0 0 1 5 {y - 3} L 5 {y + 7} Z", "$frame")
        r.path(f"M -3 {y + 5} L -3 {y - 3} A 3 3 0 0 1 3 {y - 3} L 3 {y + 5} Z", f, stroke="none")
    windows(r, J, P, pane)
    part(r, J, "lantern")
    w, lo, hi = P["lamp"]
    for name, fill in ((None, "$glass"), ("lit", "$lamp")):
        r.draw(name)
        r.poly(rect(-w, hi, w, lo), fill)
        if name:
            r.ellipse(0, (lo + hi) / 2 - 1, 4, 6, "#ffffff", stroke="none")
        else:
            r.poly([(-w + 2.4, -164), (-3.9, -170), (-3.9, -164.5), (-w + 2.4, -158.5)], "#ffffff", stroke="none")
        for x in (-w + 1.3, -2.8, 2.8, w - 1.3):
            r.poly(rect(x - 1.3, hi, x + 1.3, lo), "$iron", stroke="none")
    r.draw()
    part(r, J, "gallery")
    w, lo, hi = P["deck"]
    r.poly([(-w, hi), (w, hi), (w, hi + 3.5), (12.5, lo + 5), (-12.5, lo + 5), (-w, hi + 3.5)], "$iron")
    r.poly([(5, lo + 5), (7, hi + 3.5), (w, hi + 3.5), (12.5, lo + 5)], "$iron.shade", stroke="none")
    # railing: a rail and posts
    r.poly(rect(-w, hi - 12, w, hi - 9.4), "$iron", stroke="none")
    for i in range(7):
        x = -w + 1.3 + i * (2 * w - 2.6) / 6
        r.poly(rect(x - 1.25, hi - 11, x + 1.25, hi + 1), "$iron", stroke="none")
    part(r, J, "dome")
    r.poly(rect(-1.5, -202, 1.5, -188), "$iron")
    r.path("M -11 -176 C -10 -185 -5 -190 0 -191 C 5 -190 10 -185 11 -176 Z", "$paint")
    r.path("M 4 -176 C 5 -182 3 -188 0 -191 C 5 -190 10 -185 11 -176 Z", "$paint.shade", stroke="none")
    r.poly([(-7.5, -179), (-5, -185), (-2.8, -186.5), (-4.8, -179)], "$paint.light", stroke="none")
    r.poly(rect(-13, -177, 13, -173), "$iron")


COLOURS = {
    "rounded": {"paint": "#e8443a", "white": "#ffffff", "rock": "#9aa3ad", "glass": "#6fa8dc", "lamp": "#ffd23f",
                "iron": "#4a5a78", "frame": "#ff9a2e", "wood": "#3d6fd0", "beam": "#ffd84a", "line": "#5a1410"},
    "simple": {"paint": "#e8443a", "white": "#ffffff", "rock": "#9aa3ad", "glass": "#7db4e6", "lamp": "#ffd23f",
               "iron": "#566684", "frame": "#ff9a2e", "wood": "#3d6fd0", "beam": "#ffd84a", "line": "#8f2720"},
    "professional": {"paint": "#c94a3f", "white": "#f7f7f4", "rock": "#9b9ea3", "glass": "#8fb4d2",
                     "lamp": "#f6cf55", "iron": "#5a6474", "frame": "#f8efdc", "wood": "#2c4c7c", "beam": "#f3cf5a",
                     "line": "#5a211c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky toy tower with a ball-topped cap on pebble rocks",
        "simple": "a crisp cut-card tower with a faceted cap and one straight shade cut",
        "professional": "a slender tower at real ratios with a railed gallery, glazing bars, a shaded side and gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Lighthouse", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1)})
    part(r, J, "rotor")
    r.draw("on")
    beams(r, P, J["rotor"][1])
    r.draw()
    lit = {"lantern": "lit", "windows": "lit", "cottage_window": "lit"}
    r.state("off", {**{k: "plain" for k in lit}, "rotor": {"swap": "plain", "scale_x": 1}})
    r.state("on", {**lit, "rotor": {"swap": "on", "scale_x": 1}})
    r.state("turned", {**lit, "rotor": {"swap": "on", "scale_x": 0.12}})
    r.glow(J["lantern"], P["lamp"][0] * 1.25, "#ffe27a", states=("on", "turned"), rays=0, parent="tower", z=-5)
    r.view("side", {})
    r.data["description"] = (
        f"{style.capitalize()} lighthouse, side view ({LOOK[style]}): red tower with white bands, a blue door, a dark "
        "iron gallery round the glass lantern room, a red cap, a keeper's cottage with a red roof, grey rock; large "
        "scenery. States: off (dark, as at rest), on (lamp and windows lit, two beams left and right), turned (the "
        "same with the beams seen end-on). Sweeping beams: \"state\": \"on\" on the character + do rotor at speed about "
        "0.12; or states on -> turned -> on for one sweep.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I4",
                                                  "lighthouse"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"lighthouse-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
