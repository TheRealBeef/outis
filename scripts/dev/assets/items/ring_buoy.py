#!/usr/bin/env python3
"""Ring buoy (lifebuoy) in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, pivot at the ring's centre), rope (the grab line outside the ring), wave (std leaf, drawn
  only afloat), grip (drawing-less: where a hand holds it);
- ``PROPS``: proportions per style (ring radii, rope, the flat ring's height and side);
- ``draw_<style>(r, J, P)``: that style's own shapes, upright and afloat;
- ``build(style)``: skeleton + drawing + metadata + states upright / afloat + colour variants.

    python scripts/dev/assets/items/ring_buoy.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/ring_buoy.py --style simple --save

Upright: seen face-on, four light bands at the top, right, bottom and left, the grab line tied at each band and
standing off the ring between them. Afloat: lying flat on the water, seen a little from above; its drawing is stored
stretched to the upright height and the state squashes it back, so the ring tips over instead of popping.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, in_px, thick  # noqa: E402

META = dict(id="ring_buoy", name="ring buoy", emoji="1F6DF", group="travel_places", subgroup="transport-water",
            tags=["ring buoy", "lifebuoy", "life ring", "life preserver", "lifebelt", "rescue", "safety", "float",
                  "swimming", "water", "sea", "help"],
            kind="prop", template="object_rigid", drawn="side", main="ring", tier=2,
            aliases=["lifebuoy", "life ring", "life preserver", "lifebelt"])

# part: (parent, std, z)
SKELETON = {"body": (None, "body", 0), "rope": ("body", None, -1), "wave": ("body", "leaf", 4)}

# R / ri: ring radii; band: half a light band's angle; rope / off: line width and how far it stands off the ring;
# ry: the flat ring's half height; side: its visible side; wall: the far inner wall; wv: wave line width
PROPS = {
    "rounded": {"R": 74, "ri": 29, "band": 15, "rope": 6.5, "off": 27, "ry": 35, "side": 24, "wall": 6, "wv": 11},
    "simple": {"R": 80, "ri": 38, "band": 15, "rope": 7, "off": 16, "ry": 30, "side": 23, "wall": 10, "wv": 9},
    "professional": {"R": 80, "ri": 45, "band": 11, "rope": 4.6, "off": 13, "ry": 28, "side": 18, "wall": 9,
                     "wv": 7},
}
for _p in PROPS.values():
    _p["H"] = 2 * _p["ry"] + _p["side"]
    _p["k"] = _p["H"] / (2.0 * _p["R"])
SIZE = {"h": 75, "w": 75, "d": 12}
BANDS = (-90, 0, 90, 180)
NONE = {"stroke": "none"}


def part(r, J, pid):
    parent, std, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def at(cy, rad, deg, ky=1.0):
    a = math.radians(deg)
    return (rad * math.cos(a), cy + ky * rad * math.sin(a))


def span(a0, a1, step):
    n = max(1, int(round(abs(a1 - a0) / step)))
    return [a0 + (a1 - a0) * i / n for i in range(n + 1)]


def sector(cy, r0, r1, a0, a1, step=3):
    """A piece of the ring from angle a0 to a1; r0 / r1 = inner / outer radius, a number or a function of the angle."""
    f0, f1 = (f if callable(f) else (lambda a, v=f: v) for f in (r0, r1))
    angs = span(a0, a1, step)
    return [at(cy, f1(a), a) for a in angs] + [at(cy, f0(a), a) for a in reversed(angs)]


def slack(P, b, step=3):
    """Centre line of the rounded grab line between the bands at b and b + 90: out of one band's edge, clear of the
    ring, back in at the other's."""
    a0, a1 = b + P["band"] - 9, b + 90 - P["band"] + 9
    return [at(0, P["R"] - 6 + (P["off"] + 6) * math.sin(math.pi * (a - a0) / (a1 - a0)) ** 0.42, a)
            for a in span(a0, a1, step)]


def line_points(P, style):
    """The rope's outline about the ring's centre, one point list per loop."""
    if style == "rounded":
        return [even(thick(slack(P, b), P["rope"], cap="round"), 3) for b in BANDS]
    if style == "simple":
        return [thick([at(0, P["R"] - 3, b), at(0, P["R"] + P["off"], b + 30), at(0, P["R"] + P["off"], b + 60),
                       at(0, P["R"] - 3, b + 90)], P["rope"], join="mitre", cap="butt") for b in BANDS]
    return [thick(loop(0, P, b, 3), P["rope"]) for b in BANDS]


def rope(r, J, P, style):
    part(r, J, "rope")
    cy = J["rope"][1]
    for pts in line_points(P, style):
        r.poly([(x, cy + y) for x, y in pts], "$rope", smooth=style == "rounded")
    r.on("body")


def is_band(a, P):
    return any(abs((a - b + 180) % 360 - 180) < P["band"] for b in BANDS)


def runs(P, a0, a1):
    """a0 .. a1 cut at the band edges: [(from, to, slot), ...]."""
    cuts = sorted({a0, a1} | {b + s * P["band"] + t for b in BANDS for s in (-1, 1) for t in (-360, 0, 360)
                              if a0 < b + s * P["band"] + t < a1})
    return [(p, q, "band" if is_band((p + q) / 2, P) else "ring") for p, q in zip(cuts, cuts[1:]) if q - p > 1.5]


def tone(r, cy, P, a0, a1, r0, r1, shade="shade"):
    """A tone strip round the ring, each colour in its own tone."""
    for p, q, slot in runs(P, a0, a1):
        r.poly(sector(cy, r0, r1, p, q, 3), f"${slot}.{shade}", **NONE)


def bulge(a0, a1, depth):
    """0 at both ends, depth in the middle."""
    return lambda a: depth * math.sin(math.pi * max(0.0, min(1.0, (a - a0) / (a1 - a0)))) ** 0.8


def loop(cy, P, b, step=4):
    """The grab line between the ties at b and b + 90."""
    return [at(cy, P["R"] - P["rope"] * 0.4 + P["off"] * math.sin(math.radians(2 * (a - b))) ** 0.75, a)
            for a in span(b, b + 90, step)]


# the ring lying flat (y relative to the joint; stored stretched by 1 / k, squashed back by the state)

def flat(P, cy):
    """Helpers for the flat ring: point on it, and the stretch every drawn point goes through."""
    y0 = -P["H"] / 2 + P["ry"]
    ky = P["ry"] / P["R"]

    def pt(rad, a, dy=0.0):
        x, y = at(y0, rad, a, ky)
        return (x, y + dy)

    def up(pts):
        return [(round(x, 2), round(cy + y / P["k"], 2)) for x, y in pts]
    return y0, ky, pt, up


def flat_hull(P, pt, angs):
    """Top face's far half over the near half dropped by the side."""
    far = [pt(P["R"], a) for a in angs if math.sin(math.radians(a)) <= 1e-6]
    near = [pt(P["R"], a, P["side"]) for a in angs if math.sin(math.radians(a)) >= -1e-6]
    return sorted(far, key=lambda q: q[0]) + sorted(near, key=lambda q: -q[0])


def flat_hole(P, y0, pt, angs):
    """(see-through lens, far inner wall)."""
    hole = [pt(P["ri"], a) for a in angs]
    low = [(x, y + P["wall"]) for x, y in hole]
    lens = clip(low, hole)
    yi = y0 + P["wall"] / 2
    window = [(-999, -999), (999, -999), (999, yi), (-999, yi)]

    def cap(poly):
        pts = [q for q in clip(poly, window)]
        return sorted(pts, key=lambda q: math.atan2(q[1] - yi - 1e-6, q[0]) if q[1] < yi - 1e-6
                      else (0.0 if q[0] > 0 else -math.pi))
    return lens, cap(hole) + cap(low)[::-1]


def flat_band(P, pt, b, step):
    """A light band lying on the flat ring: over the top face and down the near side."""
    angs = span(b - P["band"], b + P["band"], step)
    out = []
    for a in angs:
        s = math.sin(math.radians(a))
        if abs(s) < 1e-6:
            pair = [pt(P["R"], a), pt(P["R"], a, P["side"])]
            out += pair if math.cos(math.radians(a)) > 0 else pair[::-1]
        else:
            out.append(pt(P["R"], a, P["side"] if s > 0 else 0))
    return out + [pt(P["ri"], a) for a in reversed(angs)]


def swag(P, pt, b, step, drop=0.18, sag=0.5):
    """The grab line hanging on the flat ring's near side between the ties at b and b + 90."""
    return [pt(P["R"] - 1.5, a, P["side"] * (drop + sag * math.sin(math.radians(2 * (a - b)))))
            for a in span(b + 3, b + 87, step)]


def draw_flat(r, J, P, facet=None, stroked=False, smooth=True):
    """The parts every flat ring has; returns the helpers for the style's own shading."""
    cy = J["body"][1]
    y0, _ky, pt, up = flat(P, cy)
    angs = [15 + 30 * i for i in range(12)] if facet else [4 * i for i in range(90)]
    r.on("body", "afloat")
    lens, wall = flat_hole(P, y0, pt, angs)
    hull = flat_hull(P, pt, angs)
    r.poly(up(hull), "$ring", holes=[[list(q) for q in up(lens)]])
    r.poly(up(wall), "$ring.shade", **NONE)
    edge = {} if stroked else NONE
    for b in BANDS:
        r.poly(up(flat_band(P, pt, b, 30 if facet else 3)), "$band", **edge)
    r.on("rope", "afloat")
    r.on("body", "afloat")
    return cy, y0, pt, up


def side_tone(r, P, pt, up, a0, a1, top, step=5):
    """Shade along the foot of the flat ring's near side, a0 .. a1, each colour in its own tone; top(a) = where it
    starts as a share of the side."""
    for p, q, slot in runs(P, a0, a1):
        angs = span(p, q, step)
        r.poly(up([pt(P["R"], a, P["side"] * top(a)) for a in angs]
                  + [pt(P["R"], a, P["side"]) for a in reversed(angs)]), f"${slot}.shade", **NONE)


def wave(r, J, P, step, join="round", cap="round", smooth=True):
    part(r, J, "wave")
    r.draw("afloat")
    L, amp = P["R"] * 1.28, 3.0
    n = int(round(2 * L / step))
    pts = [(-L + 2 * L * i / n, -P["wv"] / 2
            - amp * (1 + math.sin(2 * math.pi * 1.5 * (-L + 2 * L * i / n) / L + 0.5)) / 2) for i in range(n + 1)]
    line = thick(pts, P["wv"], join=join, cap=cap)
    r.poly(even(line, 3) if smooth else line, "$water", smooth=smooth)
    r.draw()


def draw_rounded(r, J, P):
    cy, R, ri = J["body"][1], P["R"], P["ri"]
    part(r, J, "body")
    r.ring(0, cy, R, ri, "$ring", n=72)
    for b in BANDS:
        r.poly(sector(cy, ri, R, b - P["band"], b + P["band"]), "$band", **NONE)
    d = bulge(-32, 122, 13)
    tone(r, cy, P, -32, 122, lambda a: R - d(a), R)
    rope(r, J, P, "rounded")
    for b in BANDS:                              # a fat pill of rope over each band
        r.capsule(at(cy, R - 6, b), at(cy, ri + 21, b), 5, 5, "$rope", **NONE)
    _cy, _y0, pt, up = draw_flat(r, J, P)
    side_tone(r, P, pt, up, 5, 120, lambda a: 1 - 0.5 * math.sin(math.pi * (a - 5) / 115))
    for b in (0, 90):
        r.poly(up(thick(swag(P, pt, b, 6), 7)), "$rope", **NONE)
    r.poly(up(thick([pt(R - 24, 90), pt(R, 90, 2), pt(R, 90, P["side"] * 0.4)], 8)), "$rope", **NONE)
    wave(r, J, P, 4)


def draw_simple(r, J, P):
    cy, R, ri = J["body"][1], P["R"], P["ri"]
    k = 1 / math.cos(math.radians(15))           # flats, not corners, at the four bands
    out, inn = R * k, ri * k
    corners = [15 + 30 * i for i in range(12)]
    hull = [at(cy, out, a) for a in corners]
    part(r, J, "body")
    r.poly(hull, "$ring", holes=[[list(at(cy, inn, a)) for a in corners]])
    for b in BANDS:
        r.poly(sector(cy, inn, out, b - 15, b + 15, 30), "$band", **NONE)
    # one straight chord, clear of the hole, cuts the lower right; each colour in its own tone
    q = ri + 11
    n = (math.cos(math.radians(48)), math.sin(math.radians(48)))
    m = (n[0] * q, cy + n[1] * q)
    window = [(m[0] - n[1] * 200, m[1] + n[0] * 200), (m[0] + n[1] * 200, m[1] - n[0] * 200),
              (m[0] + n[1] * 200 + n[0] * 200, m[1] - n[0] * 200 + n[1] * 200),
              (m[0] - n[1] * 200 + n[0] * 200, m[1] + n[0] * 200 + n[1] * 200)]
    dark = clip(hull, window)
    for a0, a1, slot in ((-15, 15, "band"), (15, 75, "ring"), (75, 105, "band"), (105, 165, "ring")):
        pc = clip(dark, [(0, cy), at(cy, 300, a0), at(cy, 300, a1)])
        if pc and max(x for x, _ in pc) - min(x for x, _ in pc) > 3:
            r.poly(pc, f"${slot}.shade", **NONE)
    rope(r, J, P, "simple")
    for b in BANDS:                              # a straight-cut strap of rope across each band
        r.poly(thick([at(cy, R - 1, b), at(cy, ri + 1, b)], 8, cap="butt"), "$rope", **NONE)
    big = dict(P, R=out, ri=inn)
    _cy, _y0, pt, up = draw_flat(r, J, big, facet=True)
    for a0, a1, slot, t0, t1 in ((15, 45, "ring", 0.0, 0.3), (45, 75, "ring", 0.3, 0.6), (75, 105, "band", 0.6, 0.9)):
        r.poly(up([pt(out, a0, P["side"] * t0), pt(out, a1, P["side"] * t1), pt(out, a1, P["side"]),
                   pt(out, a0, P["side"])]), f"${slot}.shade", **NONE)
    for b in (0, 90):
        r.poly(up(thick([pt(out - 2, b + a, P["side"] * s) for a, s in ((3, 0.2), (30, 0.55), (60, 0.55), (87, 0.2))],
                        5.5, join="mitre", cap="butt")), "$rope", **NONE)
    r.poly(up(thick([pt(inn + 2, 90), pt(out, 90), pt(out, 90, P["side"] * 0.4)], 8, cap="butt")), "$rope", **NONE)
    wave(r, J, P, P["R"] * 1.28 / 6, join="mitre", cap="butt", smooth=False)


def draw_professional(r, J, P):
    cy, R, ri = J["body"][1], P["R"], P["ri"]
    part(r, J, "body")
    r.ring(0, cy, R, ri, "$ring", n=96)
    for b in BANDS:
        r.poly(sector(cy, ri, R, b - P["band"], b + P["band"]), "$band")
    e = 1.0
    d = bulge(-40, 130, 9)
    tone(r, cy, P, -40, 130, lambda a: R - e - d(a), R - e)
    h = bulge(150, 300, 6)                        # the hole's upper left edge turns away from the light
    tone(r, cy, P, 150, 300, ri + e, lambda a: ri + e + h(a))
    g = bulge(194, 256, 4.2)
    r.poly(sector(cy, lambda a: R - 10 - g(a), R - 10, 194, 256), "#ffffff", **NONE)
    rope(r, J, P, "professional")
    for b in BANDS:                              # two turns of line whipped round each band
        for s in (-3.2, 3.2):
            r.poly(thick([at(cy, R - 0.5, b + s), at(cy, ri + 0.5, b + s * R / ri * 0.8)], 3.6, cap="butt"), "$rope")
    _cy, _y0, pt, up = draw_flat(r, J, P, stroked=True)
    side_tone(r, P, pt, up, 4, 176, lambda a: 1 - 0.42 * math.sin(math.pi * (a - 4) / 172) ** 0.7)
    g2 = bulge(200, 250, 1.0)
    angs = span(200, 250, 5)
    r.poly(up([pt(R - 11, a, -1.3 * g2(a)) for a in angs] + [pt(R - 11, a, 1.3 * g2(a)) for a in reversed(angs)]),
           "#ffffff", **NONE)
    for b in (0, 90):
        r.poly(up(thick(swag(P, pt, b, 4), 3.8)), "$rope")
    for s in (-3.2, 3.2):
        r.poly(up(thick([pt(ri + 1, 90 + s * R / ri * 0.8), pt(R, 90 + s), pt(R, 90 + s, P["side"] * 0.55)], 3.2,
                        cap="butt")), "$rope")
    wave(r, J, P, 3)


COLOURS = {
    "rounded": {"ring": "#f0483c", "band": "#fff3dc", "band_shade": "#ecd6b0", "rope": "#ffc84a", "water": "#3d8bff", "line": "#5a1410"},
    "simple": {"ring": "#e8443a", "band": "#fff3dc", "band_shade": "#ecd6b0", "rope": "#f0b040", "water": "#3d8bff", "line": "#8e2a22"},
    "professional": {"ring": "#c94a3f", "band": "#f8efdc", "band_shade": "#dccba9", "rope": "#cf9f6e", "water": "#3a7cc4",
                     "line": "#521e19"},
}
VARIANTS = {
    "orange": {"rounded": ("#ff7a2e", "#5a2a10"), "simple": ("#ff9a2e", "#9a4a14"),
               "professional": ("#d9843a", "#56341a")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#23539c"),
             "professional": ("#3a7cc4", "#17324e")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat toy ring with a small hole, a grab line looped clear of the ring and one soft shade",
        "simple": "a cut-card twelve-sided ring, a straight-cut grab line and one straight shade cut",
        "professional": "a real-ratio ring with narrow bands, a slim grab line whipped twice round each band and a "
                        "gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    cy = -round(max(y for pts in line_points(P, style) for _, y in pts), 2)   # it stands on its lowest point
    sink = -cy - P["H"] / 2 - 4                  # afloat, the flat ring's foot sits 4 px up, behind the wave line
    J = {"body": (0, cy), "rope": (0, cy), "wave": (0, -P["wv"] / 2)}
    r = Rig("Ring buoy", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("upright", {"body": {"swap": "plain", "y": 0, "scale_y": 1}, "rope": {"swap": "plain", "scale_y": 1},
                        "wave": {"swap": "plain", "y": 0}})
    r.state("afloat", {"body": {"swap": "afloat", "y": in_px(sink), "scale_y": round(P["k"], 4)},
                       "rope": {"swap": "afloat", "scale_y": round(P["k"], 4)},
                       "wave": {"swap": "afloat", "y": in_px(-sink)}})
    r.variant("colour", "red", colours={k: COLOURS[style][k] for k in ("ring", "line", "rope")})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        line = VARIANTS["blue"][style][0] if name == "yellow" else COLOURS[style]["rope"]   # golden on yellow melts
        r.variant("colour", name, colours={"ring": fill, "line": ink, "rope": line})
    r.wear("hand_r", "centre", fit="held", spot=(0, cy - (P["R"] + P["ri"]) / 2))
    r.data["description"] = (f"{style.capitalize()} red ring buoy (lifebuoy) with four cream bands and a grab line: "
                             f"{LOOK[style]}. States upright (face-on, as it hangs or is held) and afloat (lying flat "
                             "on the water with a wave line; sail bobs it). Colour red, orange, yellow or blue. "
                             + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I4", "ring_buoy"),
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
        sheet.save(os.path.join(a.out, f"ring_buoy-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
