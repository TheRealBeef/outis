#!/usr/bin/env python3
""""paintbrush" (a painter's round brush) in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the lacquered handle) + ferrule + bristles (the working part, pivot at the ferrule) +
  tip (drawing-less: the bristles' point) + grip (drawing-less: where fingers hold it);
- ``PROPS``: per style the lengths and half widths along the brush;
- state loaded: paint on the front half of the bristles; variant paint = its colour.

Butt at the lower left, bristles up and to the right: the way it is held against a canvas ahead.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, spline  # noqa: E402

from _tool_kit import Frame, LINE_W, cli, dark, face, hull, spindle  # noqa: E402

META = dict(id="paintbrush", name="paintbrush", emoji="1F58C", group="objects", subgroup="writing",
            tags=["paintbrush", "brush", "paint", "painting", "painter", "artist", "art", "craft"], kind="object",
            template="object_rigid", drawn="side", main="handle", tier=1,
            aliases=["paint brush", "artist's brush", "painter's brush"])

SKELETON = {"body": (None, 0, "body"), "ferrule": ("body", 2, None), "bristles": ("body", 1, None),
            "tip": ("bristles", 3, None), "grip": ("body", 3, None)}
ANGLE = 35.0
REAL_LEN = 30.0

PROPS = {  # handle profile, ferrule (from, to, half widths), bristles profile
    "rounded": {"handle": [(0, 5), (30, 8), (78, 14), (112, 12)], "fer": (108, 136, 13, 14),
                "hair": [(130, 13), (150, 20), (172, 15), (196, 3)], "grip": 84},
    "simple": {"handle": [(0, 4), (80, 11), (112, 9)], "fer": (110, 136, 11, 12),
               "hair": [(132, 11), (154, 17), (196, 0.5)], "grip": 86},
    "professional": {"handle": [(0, 2.2), (40, 4), (100, 7.5), (128, 6.2), (138, 5)], "fer": (136, 166, 5.6, 7),
                     "hair": [(163, 6.6), (176, 9.5), (192, 7), (208, 0.8)], "grip": 112},
}
COLOURS = {
    "rounded": {"handle": "#e8443a", "metal": "#c9d3df", "hair": "#c98a4b", "paint": "#3d8bff", "line": "#5a1410"},
    "simple": {"handle": "#e8443a", "metal": "#b8c4d2", "hair": "#c98a4b", "paint": "#3d8bff", "line": "#8c2a22"},
    "professional": {"handle": "#c94a3f", "metal": "#bfc5cc", "hair": "#8f5f3c", "paint": "#3a7cc4",
                     "line": "#511e19"},
}
PAINTS = {"blue": None, "red": ("#e8443a", "#c94a3f"), "yellow": ("#ffd23f", "#e2b843"),
          "green": ("#5cc46a", "#4e9a58")}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, J[pid], parent=parent, std=std, z=z)


def outline(style, prof):
    if style == "simple":
        return spindle(prof)
    top = spline([(u, -w) for u, w in prof], per=5, closed=False)
    return top + [(u, -v) for u, v in reversed(top)]


def bristles(r, style, P, F, paint):
    prof = P["hair"]
    out = outline(style, prof)
    hull(r, style, F(out), "$hair", 3)
    u0, u1 = prof[0][0], prof[-1][0]
    wide = max(w for _u, w in prof)
    if style == "simple":
        dark(r, F(spindle([(u, max(0.2, w - 1.2)) for u, w in prof])), F.pt(u0, 2), F.pt(u1, 1), "$hair.shade")
    elif style == "professional":
        low = clip(out, [(u0 + 3, wide * 0.25), (u1 - 8, wide * 0.1), (u1 - 8, wide * 2), (u0 + 3, wide * 2)])
        if low:
            r.poly(F(low), "$hair.shade", stroke="none")
    if not paint:
        return
    um = u0 + (u1 - u0) * 0.36
    w2 = wide * 2
    inside = [(u, v * (0.84 if style == "rounded" else 0.92)) for u, v in out]
    front = clip(inside, [(um, -w2), (u1 - 2, -w2), (u1 - 2, w2), (um + 5, w2)])
    if front:
        r.poly(F(front), "$paint", stroke="none")
    if style != "rounded":
        low = clip(inside, [(um + 10, wide * 0.2), (u1 - 8, 0.6), (u1 - 8, w2), (um + 10, w2)])
        if low:
            r.poly(F(low), "$paint.shade", stroke="none")


def draw(r, style, P, F, J):
    part(r, J, "body")
    prof = P["handle"]
    out = outline(style, prof)
    hull(r, style, F(out), "$handle", 5)
    u0, u1 = prof[0][0], prof[-1][0]
    if style == "simple":
        dark(r, F(spindle([(u + 1, w - 1) for u, w in prof])), F.pt(u0, 0), F.pt(u1, 2), "$handle.shade", least=2)
    elif style == "professional":
        low = clip([(u, v * 0.88) for u, v in out], [(u0 + 6, 0.6), (u1, 1.6), (u1, 20), (u0 + 6, 20)])
        r.poly(F(low), "$handle.shade", stroke="none")
        face(r, style, F([(62, -3.2), (112, -4.6), (112, -2.8), (62, -1.7)]), "#ffffff", 0)
        end = clip(out, [(-2, -20), (14, -20), (14, 20), (-2, 20)])
        r.poly(F(end), "$hair")
    part(r, J, "bristles")
    bristles(r, style, P, F, False)
    r.draw("loaded")
    bristles(r, style, P, F, True)
    r.draw()
    part(r, J, "ferrule")
    a, b, w0, w1 = P["fer"]
    hull(r, style, F(spindle([(a, w0), (b, w1)])), "$metal", 4)
    if style == "rounded":
        face(r, style, F([(a + 9, -w0 + 2.5), (a + 15, -w0 + 2.5), (a + 15, w0 - 2.5), (a + 9, w0 - 2.5)]),
             "$metal.shade", 2)
    elif style == "simple":
        dark(r, F(spindle([(a + 1, w0 - 1), (b - 1, w1 - 1)])), F.pt(a, 2), F.pt(b, 1), "$metal.shade", least=2)
    else:
        face(r, style, F([(a + 0.6, 1.6), (b - 0.6, 2), (b - 0.6, w1 - 0.6), (a + 0.6, w0 - 0.6)]), "$metal.shade", 0)
        face(r, style, F([(a + 2, -w0 * 0.7), (b - 2, -w1 * 0.7), (b - 2, -w1 * 0.3), (a + 2, -w0 * 0.3)]), "#ffffff", 0)
        face(r, style, F([(a + 6, -w0), (a + 8.4, -w0), (a + 8.4, w0), (a + 6, w0)]), "$metal.shade", 0)
    part(r, J, "tip")
    part(r, J, "grip")


LOOK = {"rounded": "a chubby toy brush", "simple": "a crisp cut-card brush with one chord shade",
        "professional": "a slim real-ratio round brush with a dipped end and gloss"}


def build(style: str) -> Rig:
    P, F = PROPS[style], Frame(ANGLE)
    r = Rig("Paintbrush", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    J = {"body": F.pt(P["handle"][-1][0] / 2), "ferrule": F.pt(P["fer"][0]), "bristles": F.pt(P["hair"][0][0] + 4),
         "tip": F.pt(P["hair"][-1][0]), "grip": F.pt(P["grip"])}
    draw(r, style, P, F, J)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_LEN / P["hair"][-1][0]
    r.asset(style=style, size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 1.5}, **META)
    r.state("clean", {"bristles": {"swap": "plain"}})
    r.state("loaded", {"bristles": {"swap": "loaded"}})
    for name, tone in PAINTS.items():
        r.variant("paint", name, colours={"paint": tone[style == "professional"] if tone
                                          else COLOURS[style]["paint"]})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} painter's round brush, butt at the lower left, bristles up to the "
                             f"right: {LOOK[style]}; red handle, silver ferrule, brown bristles. Parts: bristles = the "
                             "working end (tip = its very point), grip = where a hand holds it. States clean, loaded "
                             "(paint on the bristles; variant paint: blue, red, yellow, green). " + r.wear_text())
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
