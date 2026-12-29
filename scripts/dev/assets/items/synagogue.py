#!/usr/bin/env python3
"""Synagogue in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) + dome_l / dome_r (tower domes) + star (gable finial) + door_l / door_r (arched
  leaves hinged at the outer jambs: states closed / open) + frame (the stone arch, over the leaves so their tops
  stay behind it as they swing), the same in every style;
- ``PROPS``: proportions per style (facade, towers, domes, round window, door, steps);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states + the lights-on variant.

    python scripts/dev/assets/items/synagogue.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/synagogue.py --style simple --save

The look in every style: a golden stone front between two square towers with blue domes, a big gold Star of David on
the gable, a second one in the deep blue round window, tall arched windows and arched double doors up a few steps.
Styles differ by shape language: rounded = soft toy hulls with a round gable and ball domes; simple = a pointed gable,
faceted domes and one straight-chord shade; professional = slimmer towers on real ratios with a stepped gable, drums,
ribbed domes, striped stone courses and gloss.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, shade_split, soft  # noqa: E402

META = dict(id="synagogue", name="synagogue", emoji="1F54D", group="travel_places", subgroup="place-religious",
            tags=["synagogue", "building", "temple", "jewish", "judaism", "religion", "star of david", "worship"],
            kind="place", template="object_rigid", size_cm={"h": 2200, "w": 2100, "d": 2600}, drawn="side",
            main="wall", tier=3, aliases=["shul", "jewish temple", "house of prayer"])

SKELETON = {"dome_l": ("body", -1), "dome_r": ("body", -1), "star": ("body", -2), "body": (None, 0),
            "door_l": ("body", 1), "door_r": ("body", 1),
            "frame": ("body", 2)}

# C = facade half width, eave / gable = its height at the sides / the middle, T = tower outer edge, tower = its height,
# dome = height above the tower, star = centre height, radius, rose = round window height, radius,
# door = leaf width, height to the arch's top, step = height of the steps
PROPS = {
    "rounded": {"C": 53, "eave": 104, "gable": 142, "T": 88, "tower": 112, "dome": 40, "star": (177, 28),
                "rose": (101, 24), "door": (17, 46), "step": 10},
    "simple": {"C": 53, "eave": 100, "gable": 144, "T": 88, "tower": 112, "dome": 40, "star": (166, 21),
               "rose": (98, 23), "door": (16, 46), "step": 10},
    "professional": {"C": 54, "eave": 106, "gable": 140, "T": 87, "tower": 122, "dome": 41, "star": (163, 19),
                     "rose": (100, 19), "door": (13, 42), "step": 9},
}


def joints(P):
    dw, dh = P["door"]
    y, mid = -P["step"] - dh / 2, (P["C"] + P["T"]) / 2
    return {"body": (0, 0), "dome_l": (-mid, -P["tower"]), "dome_r": (mid, -P["tower"]), "star": (0, -P["gable"]),
            "door_l": (-dw, y), "door_r": (dw, y), "frame": (0, -P["step"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"std": pid} if pid == "body" else {}
    return r.part(pid, list(J[pid]), parent=parent, z=z, **std)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def arch(cx, hw, top, bottom, n=12):
    """An arched opening: straight jambs under a half round of n cuts (from the left foot clockwise)."""
    y = top + hw
    return [(cx - hw, bottom)] + [(cx - hw * math.cos(math.pi * i / n), y - hw * math.sin(math.pi * i / n))
                                for i in range(n + 1)] + [(cx + hw, bottom)]


def surround(hw, top, bottom, w, n=12):
    """The stone band round an arched doorway, open at the foot."""
    return arch(0, hw + w, top - w, bottom, n) + arch(0, hw, top, bottom, n)[::-1]


def ngon(cx, cy, R, n, turn=0.0):
    return [(cx + R * math.sin(2 * math.pi * (i + turn) / n), cy - R * math.cos(2 * math.pi * (i + turn) / n))
            for i in range(n)]


def polar_pt(cx, cy, R, i):
    """Corner i of a flat-sided hexagon."""
    a = math.pi / 3 * i + math.pi / 6
    return cx + R * math.cos(a), cy + R * math.sin(a)


def hexagram(cx, cy, R):
    """The outline of a Star of David: two equal triangles, one up, one down."""
    k = 1 / math.sqrt(3)
    return [(cx + (R if i % 2 == 0 else R * k) * math.sin(math.pi * i / 6),
             cy - (R if i % 2 == 0 else R * k) * math.cos(math.pi * i / 6)) for i in range(12)]


def triangles(r, cx, cy, R, width, fill):
    """The star as two open triangles laid over each other (bars `width` thick)."""
    for turn in (0, .5):
        r.poly(ngon(cx, cy, R, 3, turn), fill, holes=[ngon(cx, cy, R - 2 * width, 3, turn)], stroke="none")


def half_door(k, dw, st, dh, n=12, gap=0.7):
    """The leaf on side k (-1 left, 1 right) of the arched doorway, a hairline short of the middle."""
    y = -st - dh + dw
    curve = [(k * dw * math.cos(math.pi / 2 * i / n), y - dw * math.sin(math.pi / 2 * i / n)) for i in range(n)]
    return [(k * gap, -st), (k * dw, -st)] + curve + [(k * gap, -st - dh)]


def shaded(r, pts, a, b, slot):
    dark = shade_split(pts, a, b)[1]
    if len(dark) > 2:
        r.poly(dark, f"{slot}.shade", stroke="none")


def draw_rounded(r, J, P):
    C, T, tw, dm, st = P["C"], P["T"], P["tower"], P["dome"], P["step"]
    (sy, sr), (ry, rr), (dw, dh) = P["star"], P["rose"], P["door"]
    mid = (C + T) / 2
    for pid, x in (("dome_l", -mid), ("dome_r", mid)):
        part(r, J, pid)
        r.circle(x, -tw - dm + 1, 6.5, "$gold")
        r.ellipse(x, -tw - 11, 20, 22, "$blue")
    part(r, J, "star")
    r.rrect(-4, -sy + sr - 5, 8, sy - sr - P["gable"] + 24, 3, "$trim")
    r.poly(soft(hexagram(0, -sy, sr), 1.2, count=150), "$gold", smooth=True)
    r.poly(soft([polar_pt(0, -sy, sr * 0.36, i) for i in range(6)], 1.5, count=24), "$blue", smooth=True, stroke="none")
    part(r, J, "body")
    r.rrect(-T + 0.5, -30, T * 2 - 1, 30, 6, "$wall")
    for k in (-1, 1):
        x = k * mid
        r.rrect(x - 19, -tw, 38, tw, 6, "$wall")
        r.rrect(x - 22, -tw - 5, 44, 13, 6, "$trim")
    g, e = P["gable"], P["eave"]
    r.path(f"M {-C} 0 L {-C} {-e} Q {-C} {-g} 0 {-g} Q {C} {-g} {C} {-e} L {C} 0 Z", "$trim")
    c = C - 8
    r.path(f"M {-c} 0 L {-c} {-e + 1} Q {-c} {-g + 8} 0 {-g + 8} Q {c} {-g + 8} {c} {-e + 1} L {c} 0 Z", "$wall",
           stroke="none")
    r.circle(0, -ry, rr, "$trim", stroke="none")
    r.circle(0, -ry, rr - 5, "$blue", stroke="none")
    triangles(r, 0, -ry, rr - 7, 2.6, "$gold")
    for x in (-mid, mid):
        r.poly(soft(arch(x, 8, -tw + 17, -tw + 53), 3, count=48), "$glass", stroke="none", smooth=True)
        r.poly(soft(arch(x, 8, -46, -16), 3, count=48), "$glass", stroke="none", smooth=True)
    for x in (-34, 34):
        r.poly(soft(arch(x, 6.5, -58, -20), 3, count=48), "$glass", stroke="none", smooth=True)
    r.poly(arch(0, dw, -st - dh, -st), "$gold", stroke="none")
    r.rrect(-46, -st - 1, 92, st + 1, 4, "$trim", stroke="none")
    r.rrect(-46, -st / 2, 92, st / 2, 2.5, "$trim.shade", stroke="none")
    for pid, k in (("door_l", -1), ("door_r", 1)):
        part(r, J, pid)
        r.poly(half_door(k, dw, st, dh), "$door", stroke="none")
        r.circle(k * 4.6, -st - 18, 2.7, "$gold", stroke="none")
    part(r, J, "frame")
    r.poly(surround(dw, -st - dh, -st, 5), "$trim", stroke="none")


def draw_simple(r, J, P):
    C, T, tw, dm, st = P["C"], P["T"], P["tower"], P["dome"], P["step"]
    (sy, sr), (ry, rr), (dw, dh) = P["star"], P["rose"], P["door"]
    mid = (C + T) / 2
    for pid, x in (("dome_l", -mid), ("dome_r", mid)):
        part(r, J, pid)
        r.poly([(x - 3, -tw - 28), (x, -tw - dm - 5), (x + 3, -tw - 28)], "$gold")
        dome = [(x - 17, -tw + 2), (x - 19, -tw - 10), (x - 14, -tw - 22), (x, -tw - 32), (x + 14, -tw - 22),
                (x + 19, -tw - 10), (x + 17, -tw + 2)]
        r.poly(dome, "$blue")
        shaded(r, dome, (x + 8, -tw - 32), (x + 1, -tw + 2), "$blue")
    part(r, J, "star")
    r.poly(rect(-3, -sy, 3, -P["gable"] + 12), "$gold")
    r.poly(hexagram(0, -sy, sr), "$gold")
    part(r, J, "body")
    for k in (-1, 1):
        x = k * mid
        box = rect(x - 18, -tw, x + 18, 0)
        r.poly(box, "$wall")
        shaded(r, box, (x + 18, -tw * .8), (x - 2, 0), "$wall")
        r.poly(rect(x - 21, -tw - 4, x + 21, -tw + 7), "$trim")
    g, e = P["gable"], P["eave"]
    r.poly([(-C, 0), (-C, -e), (0, -g), (C, -e), (C, 0)], "$trim")
    c = C - 7
    front = [(-c, 0), (-c, -e + 4), (0, -g + 9), (c, -e + 4), (c, 0)]
    r.poly(front, "$wall", stroke="none")
    shaded(r, front, (c, -e * .72), (c * .1, 0), "$wall")
    r.poly(ngon(0, -ry, rr, 12, .5), "$trim", stroke="none")
    r.poly(ngon(0, -ry, rr - 4.5, 12, .5), "$blue", stroke="none")
    triangles(r, 0, -ry, rr - 6.5, 2.5, "$gold")
    for x in (-mid, mid):
        r.poly(arch(x, 7.5, -tw + 16, -tw + 52, 4), "$glass", stroke="none")
        r.poly(arch(x, 7.5, -46, -16, 4), "$glass", stroke="none")
    for x in (-32.5, 32.5):
        r.poly(arch(x, 6, -58, -20, 4), "$glass", stroke="none")
    r.poly(arch(0, dw, -st - dh, -st, 6), "$gold", stroke="none")
    r.poly(rect(-C + 7, -st, C - 7, 0), "$trim", stroke="none")
    r.poly(rect(-C + 7, -st / 2, C - 7, 0), "$trim.shade", stroke="none")
    for pid, k in (("door_l", -1), ("door_r", 1)):
        part(r, J, pid)
        r.poly(half_door(k, dw, st, dh, 3), "$door", stroke="none")
        r.poly(rect(k * 5 - 2.6, -st - 22, k * 5 + 2.6, -st - 16), "$gold", stroke="none")
    part(r, J, "frame")
    r.poly(surround(dw, -st - dh, -st, 5, 6), "$trim", stroke="none")


def curve_through(pts, per=6):
    """A Catmull-Rom curve through pts, ends included."""
    q = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for a, b, c, d in zip(q, q[1:], q[2:], q[3:]):
        for i in range(per):
            t = i / per
            out.append(tuple(.5 * (2 * b[k] + (c[k] - a[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t
                                   + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * t ** 3) for k in (0, 1)))
    return out + [pts[-1]]


def onion(x, y, hw, h):
    """A ribbed tower dome: full just above its foot, drawn in to a soft point."""
    side = [(.86, 0), (1, -.2), (.98, -.42), (.78, -.68), (.42, -.86), (.12, -.96)]
    pts = [(x + hw * u, y + h * v) for u, v in side]
    left = [(x - hw * u, y + h * v) for u, v in reversed(side)]
    return curve_through(pts) + [(x, y - h)] + curve_through(left)


def draw_professional(r, J, P):
    C, T, tw, dm, st = P["C"], P["T"], P["tower"], P["dome"], P["step"]
    (sy, sr), (ry, rr), (dw, dh) = P["star"], P["rose"], P["door"]
    mid, hw = (C + T) / 2, (T - C) / 2 - 1.5
    for pid, x in (("dome_l", -mid), ("dome_r", mid)):
        part(r, J, pid)
        r.poly(rect(x - 1.4, -tw - dm - 5, x + 1.4, -tw - dm + 6), "$gold")
        r.circle(x, -tw - dm - 5, 2.8, "$gold")
        r.poly(rect(x - 12, -tw - 9, x + 12, -tw + 1), "$wall")
        r.poly(onion(x, -tw - 8, 15.5, dm - 8), "$blue")
        right = curve_through([(x + 15.5 * u, -tw - 8 + (dm - 8) * v) for u, v in
                       ((.80, -.02), (.93, -.2), (.91, -.42), (.72, -.66), (.36, -.86))])
        inner = curve_through([(x + 15.5 * u, -tw - 8 + (dm - 8) * v) for u, v in
                       ((.36, -.86), (.44, -.6), (.42, -.3), (.3, -.02))])
        r.poly(right + inner[1:], "$blue.shade", stroke="none")
        r.poly([(x - 10.5, -tw - 17), (x - 10, -tw - 23), (x - 6, -tw - 29.5), (x - 4.6, -tw - 28.6),
                (x - 7.2, -tw - 22), (x - 7.8, -tw - 16.5)], "$blue.light", stroke="none")
    part(r, J, "star")
    r.poly(rect(-1.8, -sy + sr - 3, 1.8, -P["gable"] + 2), "$gold")
    k = 1 / math.sqrt(3)
    w = 3.0
    inner = ngon(0, -sy, sr * k - w * 1.1, 6, .5)
    r.poly(hexagram(0, -sy, sr), "$gold", holes=[inner])
    part(r, J, "body")
    for s in (-1, 1):
        x = s * mid
        r.poly(rect(x - hw, -tw, x + hw, 0), "$wall")
        for y in (-96, -80, -64, -30):
            r.poly(rect(x - hw + 1, y - 2.2, x + hw - 1, y + 2.2), "$course", stroke="none")
        r.poly(rect(x + hw - 6, -tw, x + hw, 0), "$wall.shade", stroke="none")
        r.poly(rect(x - hw - 2.5, -tw - 1, x + hw + 2.5, -tw + 5), "$trim")
        r.poly(rect(x - hw - 1.5, -54, x + hw + 1.5, -50), "$trim")
        r.poly(rect(x - hw - 1.5, -6, x + hw + 1.5, 0), "$trim")
    g, e = P["gable"], P["eave"]
    steps = [(-C, 0), (-C, -e), (-37, -e), (-37, -e - 12), (-22, -e - 12), (-22, -g + 10), (-9, -g + 10), (-9, -g),
             (9, -g), (9, -g + 10), (22, -g + 10), (22, -e - 12), (37, -e - 12), (37, -e), (C, -e), (C, 0)]
    r.poly(steps, "$trim")
    d = 4
    r.poly([(-C + d, 0), (-C + d, -e + d), (-37 + d, -e + d), (-37 + d, -e - 12 + d), (-22 + d, -e - 12 + d),
            (-22 + d, -g + 10 + d), (22 - d, -g + 10 + d), (22 - d, -e - 12 + d), (37 - d, -e - 12 + d),
            (37 - d, -e + d), (C - d, -e + d), (C - d, 0)], "$wall")
    for y in (-88, -30):
        for s in (-1, 1):
            a, b = (26, C - d - 1) if y == -88 else (dw + 6, C - d - 1)
            r.poly(rect(min(s * a, s * b), y - 2.2, max(s * a, s * b), y + 2.2), "$course", stroke="none")
    r.poly(rect(C - d - 5, -e + d, C - d, 0), "$wall.shade", stroke="none")
    r.poly(rect(-C + d, -73, C - d, -69), "$trim")
    r.circle(0, -ry, rr, "$trim")
    r.circle(0, -ry, rr - 3, "$blue")
    triangles(r, 0, -ry, rr - 4, 1.9, "$gold")
    for x in (-mid, mid):
        for y0, y1 in ((-tw + 14, -62), (-46, -13)):
            r.poly(arch(x, 6.2, y0, y1), "$glass")
            r.poly(rect(x - 1.2, y0 + 5, x + 1.2, y1), "$trim", stroke="none")
    for x in (-34, 34):
        r.poly(arch(x, 6.8, -61, -20), "$glass")
        r.poly(rect(x - 1.2, -56, x + 1.2, -20), "$trim", stroke="none")
    r.poly(arch(0, dw, -st - dh, -st), "$gold", stroke="none")
    r.poly([(-28, -st), (28, -st), (28, -st * 2 / 3), (33, -st * 2 / 3), (33, -st / 3), (38, -st / 3), (38, 0),
            (-38, 0), (-38, -st / 3), (-33, -st / 3), (-33, -st * 2 / 3), (-28, -st * 2 / 3)], "$trim")
    r.poly(rect(-33, -st * 2 / 3, 33, -st / 3), "$trim.shade", stroke="none")
    for pid, s in (("door_l", -1), ("door_r", 1)):
        part(r, J, pid)
        r.poly(half_door(s, dw, st, dh), "$door")
        for y0, y1 in ((-st - 27, -st - 17), (-st - 13, -st - 4)):
            r.poly(rect(min(s * 4, s * 10), y0, max(s * 4, s * 10), y1), "$door.shade", stroke="none")
        r.circle(s * 2.8, -st - 15, 1.4, "$gold", stroke="none")
    part(r, J, "frame")
    r.poly(surround(dw, -st - dh, -st, 4), "$trim")


COLOURS = {
    "rounded": {"wall": "#ffc258", "trim": "#fff3dc", "blue": "#3d8bff", "gold": "#ffd23f", "glass": "#bfe3ff",
                "door": "#a8642f", "line": "#5a3a10"},
    "simple": {"wall": "#f7bd5e", "trim": "#fff3dc", "blue": "#3d8bff", "gold": "#ffd23f", "glass": "#bfe3ff",
               "door": "#a8642f", "line": "#8a5a14"},
    "professional": {"wall": "#d8b071", "course": "#c4935a", "trim": "#f8efdc", "blue": "#3a7cc4",
                     "gold": "#e2b843", "glass": "#a9cbe8", "door": "#7d4a2b", "line": "#57401c"},
}
LIGHTS = {"rounded": {"glass": "#fff0a0"}, "simple": {"glass": "#fff0a0"}, "professional": {"glass": "#fbe594"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy building with a round gable and ball domes",
        "simple": "crisp cut-card blocks with a pointed gable, faceted domes and one straight shade cut on each block",
        "professional": "a real-ratio front with a stepped gable, striped stone courses, ribbed domes on drums and "
                        "panelled doors"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Synagogue", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("closed", {"door_l": {"scale_x": 1}, "door_r": {"scale_x": 1}})
    r.state("open", {"door_l": {"scale_x": 0.2}, "door_r": {"scale_x": 0.2}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} synagogue, front facade: {LOOK[style]}; golden stone walls framed "
                             "in cream, two square towers with blue domes, a big gold Star of David on the gable and "
                             "one in the blue round window, arched windows, steps up to arched wooden double doors "
                             "(states closed / open: both leaves swing back on a bright hall); variant lights on "
                             "(warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3",
                                                  "synagogue"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"synagogue-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
