#!/usr/bin/env python3
""""pregnant_person" in every style on the shared person body (``_person_base.py``).

Role = the adult preset in a short-sleeved maternity top with a big round belly (own part "belly" on the
spine, so every motion carries it). States: rest / cradle (the near hand rests on the belly, side view).
Gender person / man / woman, hair_style, skin_tone, beard, headscarf and the hair colour come from the base.

    python scripts/dev/assets/items/pregnant_person.py --variants          # sheets + variant grids (no save)
    python scripts/dev/assets/items/pregnant_person.py --style simple --save
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="pregnant_person", name="pregnant person", emoji="1FAC4", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=170, plan="upright", drawn="side",
            main="shirt", tier=2,
            tags=["pregnant", "pregnancy", "expecting", "maternity", "baby bump", "belly", "parent", "people",
                  "character"],
            aliases=["pregnant", "expectant parent", "expecting parent"])

COLOURS = {
    "rounded": {"shirt": "#ff6f9c", "line": "#6b1636", "trousers": "#3d6fd8"},
    "simple": {"shirt": "#f2648f", "line": "#8f2f50", "trousers": "#5b7fb8"},
    "professional": {"shirt": "#c8607f", "line": "#592838", "trousers": "#5a6a86"},
}
BELLY_Z = {"rounded": 18, "simple": 5.5, "professional": 5.5}
# belly ellipse per view: centre x, centre y (share of shoulder -> hip), rx, ry
BUMP = {
    "rounded": {"side": (15, 0.82, 22, 21), "three_quarter": (15, 0.84, 23, 21), "front": (0, 0.8, 27, 23)},
    "simple": {"side": (14, 0.76, 23, 23), "three_quarter": (19, 0.78, 25, 23), "front": (0, 0.76, 33, 28)},
    "professional": {"side": (17, 0.74, 23, 22), "three_quarter": (17, 0.78, 26, 22), "front": (0, 0.76, 31, 26)},
}
# where the top falls from the chest onto the belly (side / three-quarter): x, share of shoulder -> hip
CHEST = {"simple": {"side": (12, 0.1), "three_quarter": (16, 0.12)},
         "professional": {"side": (17, 0.12), "three_quarter": (18, 0.14)}}
# facing: the belly comes nearest to the viewer, in front of the forearms, with its own rim
FRONT_Z = 21.5
RIM = {"rounded": 2.6, "simple": 2.4, "professional": 1.3}
# cradle, side view: where the wrist goes, as an angle on the belly ellipse and a share of its radius
TOUCH = {"rounded": (-10, 0.42), "simple": (0, 0.28), "professional": (0, 0.42)}
# the idle clip already swings the arm forward: taken off the cradle pose
IDLE = (10, 14)
ARM = ("arm_upper_r", "arm_lower_r", "hand_r")


def _bump(style, view):
    P = PB.ADULT[style]
    cx, f, rx, ry = BUMP[style][view]
    return cx, P["Sy"] + (P["Hy"] - P["Sy"]) * f, rx, ry


def _hull(pts):
    """Convex outline (clockwise on screen) round the points."""
    pts = sorted(map(tuple, pts))

    def half(seq):
        out = []
        for p in seq:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    return [list(p) for p in half(pts) + half(pts[::-1])]


def _drape(style, view, pts):
    P = PB.ADULT[style]
    x, f = CHEST[style][view]
    return _hull(pts + [[x, P["Sy"] + (P["Hy"] - P["Sy"]) * f]])


def _face_on(r, style):
    """The belly seen face-on: round, its rim and shade growing towards the underside, light on top."""
    cx, cy, rx, ry = _bump(style, "front")
    n = 14 if style == "simple" else 32
    r.poly(PB.ell(cx, cy, rx, ry, 0, 360, n)[:-1], "$shirt", smooth=False)

    def crescent(a0, a1, k, depth, fill):
        out = PB.ell(cx, cy, rx * k, ry * k, a0, a1, n)
        t = [depth * min(1, 2.4 * math.sin(math.pi * i / (len(out) - 1))) for i in range(len(out))]
        back = [[cx + (x - cx) * (1 - d), cy + (y - cy) * (1 - d)] for (x, y), d in zip(out, t)]
        r.poly(out + back[::-1][1:-1], fill, smooth=False, stroke="none")
    rim = RIM[style] / rx
    crescent(-10, 190, 1 - rim, 0.2, "$shirt.shade")
    crescent(-42, 222, 1, rim, "$line")
    if style == "simple":
        gloss = [[-0.52, -0.42], [-0.2, -0.66], [-0.06, -0.56], [-0.42, -0.28]]
        r.poly([[cx + x * rx, cy + y * ry] for x, y in gloss], "$shirt.light", stroke="none")
    else:
        r.ellipse(cx - rx * 0.34, cy - ry * 0.52, rx * 0.24, ry * 0.1, "$shirt.light", rotate=-24, stroke="none")


def _navel(r, style, view):
    if view == "side":
        return
    cx, cy, rx, ry = _bump(style, view)
    k = {"rounded": 2.6, "simple": 2.6, "professional": 1.6}[style]
    x = cx + (rx * 0.3 if view == "three_quarter" else 0)
    if style == "simple":
        r.poly([[x - k, cy + 1], [x, cy + 1 - k], [x + k, cy + 1], [x, cy + 1 + k]], "$shirt.shade", stroke="none")
    else:
        r.ellipse(x, cy + 1, k * 0.9, k * 1.1, "$shirt.shade", stroke="none")


# the maternity top's high seam over the belly (facing views): half width, y share, sag, thickness
SEAM = {"rounded": (15, 0.2, 4, 3.8), "simple": (22, 0.32, 0, 4.2), "professional": (22, 0.32, 4, 2.4)}


def _seam(r, style, view):
    """A shade band above the belly: the gathered top of a maternity shirt, so the bump reads face-on."""
    if view == "side" or (style, view) == ("rounded", "three_quarter"):  # there the arm cuts the band in two
        return
    P = PB.ADULT[style]
    w, f, sag, t = SEAM[style]
    if view == "front":
        f -= 0.05 if style == "rounded" else 0.16
    o = 1.5 if view == "three_quarter" else 0
    y = P["Sy"] + (P["Hy"] - P["Sy"]) * f
    xs = [-w + 2 * w * i / 8 for i in range(9)]
    top = [[x + o, y - sag * (1 - (x / w) ** 2)] for x in xs]
    r.poly(top + [[x, yy + t] for x, yy in reversed(top)], "$shirt.shade", smooth=False, stroke="none")


def _belly(r, style, view):
    """The belly in the top's colour, its underside in the shade tone."""
    if view == "front":
        _face_on(r, style)
        return
    cx, cy, rx, ry = _bump(style, view)
    if style == "rounded":
        r.ellipse(cx, cy, rx, ry, "$shirt")
        a0, a1, depth = (-5, 125, 0.24)
        outer = PB.ell(cx, cy, rx * 0.9, ry * 0.9, a0, a1, 13)
        inner = [[cx + (x - cx) * (1 - depth * math.sin(math.pi * i / 12)),
                  cy + (y - cy) * (1 - depth * math.sin(math.pi * i / 12))] for i, (x, y) in enumerate(outer)]
        r.poly(outer + inner[::-1][1:-1], "$shirt.shade", smooth=False, stroke="none")
        return
    if style == "simple":
        pts = PB.ell(cx, cy, rx, ry, -165, 165, 12)
        r.poly(_drape(style, view, pts), "$shirt")
        cut = PB.ell(cx, cy, rx, ry, -15, 105, 5)
        r.poly(cut, "$shirt.shade", stroke="none")
        return
    # professional: fuller below the middle, hard shade underneath, one gloss streak at the top left
    pts = [[x, y + (1.5 if y > cy else 0)] for x, y in PB.ell(cx, cy, rx, ry, -180, 165, 24)]
    pts = PB.even(_drape(style, view, pts), 4)
    r.poly(pts, "$shirt", smooth=True)
    a0, a1 = (0, 130)
    outer = PB.ell(cx, cy, rx * 0.985, ry * 0.985, a0, a1, 14)
    inner = [[cx + (x - cx) * (1 - 0.26 * math.sin(math.pi * i / 13)),
              cy + (y - cy) * (1 - 0.26 * math.sin(math.pi * i / 13))] for i, (x, y) in enumerate(outer)]
    r.poly(outer + inner[::-1][1:-1], "$shirt.shade", smooth=False, stroke="none")
    gx = cx + rx * (0.3 if view == "side" else -0.3)
    r.ellipse(gx, cy - ry * 0.58, rx * 0.22, ry * 0.07, "$shirt.light", rotate=25 if view == "side" else -20,
              stroke="none")


def _reach(r, target):
    """Two-link reach (elbow back) of the near arm to ``target``: rotate per ARM part, from the drawn joints."""
    j = {p["id"]: p["joint"] for p in r.data["parts"]}
    s, e, w = (j[p] for p in ARM)
    a, b = math.dist(s, e), math.dist(e, w)
    dx, dy = target[0] - s[0], target[1] - s[1]
    d = min(math.hypot(dx, dy), (a + b) * 0.995)
    base = math.atan2(dy, dx)
    k = math.acos(max(-1, min(1, (a * a + d * d - b * b) / (2 * a * d))))
    up = base + k
    ex, ey = s[0] + a * math.cos(up), s[1] + a * math.sin(up)
    low = math.atan2(target[1] - ey, target[0] - ex)
    r1 = math.degrees(up - math.atan2(e[1] - s[1], e[0] - s[0]))
    r2 = math.degrees(low - math.atan2(w[1] - e[1], w[0] - e[0])) - r1
    return round(r1, 1), round(r2, 1)


def build(style: str):
    outfit = PB.Outfit(top="shirt", sleeves="short", colours=COLOURS[style], collar=style != "professional",
                       legs_under=True)
    r = PB.build(style, META, preset="adult", outfit=outfit)
    spine = next(p for p in r.data["parts"] if p["id"] == "spine")
    r.part("belly", list(spine["joint"]), parent="spine", z=BELLY_Z[style])
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        _belly(r, style, v)
        _navel(r, style, v)
        _seam(r, style, v)
    r.draw()
    for v in PB.VIEWS:
        r.data["views"][v]["belly"] = {"swap": v}
    r.data["views"]["front"]["belly"]["z"] = FRONT_Z
    r.data["merge_outline"] = list(r.data.get("merge_outline") or []) + ["belly"]
    cx, cy, rx, ry = _bump(style, "side")
    ang, share = TOUCH[style]
    t = (cx + rx * share * math.cos(math.radians(ang)), cy + ry * share * math.sin(math.radians(ang)))
    up, low = _reach(r, t)
    up, low = up + IDLE[0], low + IDLE[1]
    r.state("rest", {p: {"rotate": 0} for p in ARM})
    r.state("cradle", {"arm_upper_r": {"rotate": up}, "arm_lower_r": {"rotate": low}, "hand_r": {"rotate": 10}})
    for v in PB.VIEWS:
        r.state(f"rest@{v}", {})
        r.state(f"cradle@{v}", {})
    r.data["description"] = r.data["description"].replace(
        "variants gender", "a big round belly; states rest (arms down) / cradle (side view: the near hand rests on "
        "the belly); variants gender")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(
        PB.ROOT, "referencematerial", "polish", "shots", "night", "I2", "pregnant_person"))


if __name__ == "__main__":
    sys.exit(main())
