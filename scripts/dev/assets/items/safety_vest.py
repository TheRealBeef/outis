#!/usr/bin/env python3
"""Safety vest in every style (rounded, simple, professional) from one shared structure.

- ``SKELETON``: body (root, hem on y 0) + wear (drawing-less: the collar's centre);
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes, with the ``open`` body;
- ``build(style)``: skeleton + drawing + metadata + states (zipped / open).

    python scripts/dev/assets/items/safety_vest.py [--style simple] [--out DIR] [--save]

A sleeveless hi-vis vest: V neck, deep armholes, reflective tape over both shoulders and twice round the waist.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, fillet, shade_split, soft, spline  # noqa: E402

META = dict(id="safety_vest", name="safety vest", emoji="1F9BA", group="objects", subgroup="clothing",
            tags=["safety vest", "hi-vis", "high visibility", "reflective", "construction", "road work", "emergency",
                  "clothing", "wearable"],
            kind="object", template="object_rigid", drawn="front", main="vest", tier=2,
            aliases=["hi-vis vest", "high-visibility vest", "reflective vest"])
REAL_H = 68

SKELETON = {"body": (None, 0), "wear": ("body", 1)}

# H height; nk / sh / ah / uh / hw half widths of neck, shoulders, armhole, underarm, hem; sy shoulder drop;
# ay / uy armhole's deepest point and underarm below the top; vd V depth; b1 / b2 band tops; bw band height;
# sx shoulder tape (centre at the top, at the band); tw its half width; core silver share; wy wear spot
PROPS = {
    "rounded": {"H": 136, "nk": 20, "sh": 45, "sy": 10, "ah": 37, "uh": 54, "hw": 56, "ay": 34, "uy": 60, "vd": 48,
                "b1": -66, "b2": -34, "bw": 18, "sx": (31, 29), "tw": 8.5, "core": 0.42, "wy": -12},
    "simple": {"H": 140, "nk": 19, "sh": 46, "sy": 10, "ah": 38, "uh": 53, "hw": 56, "ay": 36, "uy": 60, "vd": 50,
               "b1": -68, "b2": -35, "bw": 18, "sx": (32, 30), "tw": 8.5, "core": 0.42, "wy": 4},
    "professional": {"H": 150, "nk": 17, "sh": 44, "sy": 10, "ah": 36, "uh": 51, "hw": 53, "ay": 38, "uy": 62,
                     "vd": 56, "b1": -72, "b2": -38, "bw": 17, "sx": (30, 28), "tw": 7.5, "core": 0.46, "wy": 3},
}


def joints(P):
    return {"body": (0.0, 0.0), "wear": (0.0, -P["H"] + P["wy"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, z=z)


def side_x(P, y):
    """The side seam's half width at height y (underarm to hem)."""
    top = -P["H"] + P["uy"]
    return P["uh"] + (P["hw"] - P["uh"]) * (y - top) / -top


def gap_x(P, y, opened):
    """Half width of the open front at height y (0 when zipped)."""
    top = -P["H"] + P["vd"]
    return 5 + 12 * max(0.0, (y - top) / -top) if opened else 0.0


def mirrored(right):
    return right + [(-x, y) for x, y in reversed(right)]


def opening(P, opened, e, hem):
    """Where the inside shows: the neck V, or one widening gap down to the hem when unzipped."""
    T, nk, vd = -P["H"], P["nk"], P["vd"]
    if not opened:
        return [(-nk + e, T + e), (nk - e, T + e), (0, T + vd)]
    return mirrored([(nk - e, T + e), (gap_x(P, T + vd, True), T + vd), (gap_x(P, -hem, True), -hem)])


def band(P, s, y, h, e, opened, front=0.0):
    """One side's piece of a waist band: from the front edge to e inside the side seam."""
    a, b = max(front, gap_x(P, y, opened)), max(front, gap_x(P, y + h, opened))
    return [(s * a, y), (s * (side_x(P, y) - e), y), (s * (side_x(P, y + h) - e), y + h), (s * b, y + h)]


def tape(P, s, w, e):
    """The tape over one shoulder, from e under the shoulder seam to the upper band; w = half width."""
    T, (x0, x1) = -P["H"], P["sx"]

    def seam(x):
        return T + P["sy"] * (x - P["nk"]) / (P["sh"] - P["nk"]) + e
    return [(s * (x0 - w), seam(x0 - w)), (s * (x0 + w), seam(x0 + w)), (s * (x1 + w), P["b1"]),
            (s * (x1 - w), P["b1"])]


def tapes(r, P, opened, e, front=0.0, **kw):
    """Lime tape first, then its silver core, on both sides."""
    for s in (-1, 1):
        r.poly(tape(P, s, P["tw"], e), "$tape", **kw)
        for y in (P["b1"], P["b2"]):
            r.poly(band(P, s, y, P["bw"], e, opened, front), "$tape", **kw)
    h = P["bw"] * P["core"]
    for s in (-1, 1):
        r.poly(tape(P, s, P["tw"] * P["core"], e), "$silver", **kw)
        for y in (P["b1"], P["b2"]):
            r.poly(band(P, s, y + (P["bw"] - h) / 2, h, e, opened, front), "$silver", **kw)


def draw_rounded(r, J, P):
    T, nk, sh, ah, uh, hw = -P["H"], P["nk"], P["sh"], P["ah"], P["uh"], P["hw"]
    part(r, J, "body")
    hull = soft(mirrored([(nk, T), (sh, T + P["sy"]), (ah, T + P["ay"]), (uh, T + P["uy"]), (hw, 0)]),
                [8, 9, 16, 9, 15, 15, 9, 16, 9, 8], count=96)
    for name in (None, "open"):
        r.draw(name)
        r.poly(hull, "$vest", smooth=True)
        tapes(r, P, name, 3.5, stroke="none")
        r.poly(soft(opening(P, name, 4, 4), 3, count=56 if name else 24), "$inside", smooth=True, stroke="none")
        if not name:
            r.capsule((0, T + P["vd"] + 3), (0, -7), 2.6, fill="$zip", stroke="none")
            r.capsule((0, T + P["vd"] + 5), (0, T + P["vd"] + 13), 4.5, fill="$zip", stroke="none")
    r.draw()
    part(r, J, "wear")


def draw_simple(r, J, P):
    T, H, nk, sh, ah, uh, hw = -P["H"], P["H"], P["nk"], P["sh"], P["ah"], P["uh"], P["hw"]
    part(r, J, "body")
    raw = mirrored([(nk, T), (sh, T + P["sy"]), (ah, T + P["ay"] - 8), (ah + 2, T + P["ay"] + 10), (uh, T + P["uy"]),
                    (hw, 0)])
    hull = fillet(raw, [3, 4, 4, 4, 3, 4, 4, 3, 4, 4, 4, 3], 3)
    for name in (None, "open"):
        r.draw(name)
        r.poly(hull, "$vest")
        lower = [(-hw, 0), (-uh, T + P["uy"]), (uh, T + P["uy"]), (hw, 0)]
        _lit, dark = shade_split(lower, (hw * 0.2, 2), (hw + 4, -H * 0.5), least=6)
        if dark:
            r.poly(dark, "$vest.shade", stroke="none")
        tapes(r, P, name, 2, stroke="none")
        r.poly(opening(P, name, 3, 2), "$inside", stroke="none")
        if not name:
            y = T + P["vd"]
            r.poly([(-2.4, y - 1), (2.4, y - 1), (2.4, -3), (-2.4, -3)], "$zip", stroke="none")
            r.poly([(-4.5, y + 2), (4.5, y + 2), (3.4, y + 13), (-3.4, y + 13)], "$zip", stroke="none")
    r.draw()
    part(r, J, "wear")


def draw_professional(r, J, P):
    T, nk, sh, ah, uh, hw = -P["H"], P["nk"], P["sh"], P["ah"], P["uh"], P["hw"]
    part(r, J, "body")
    hole = spline([(sh, T + P["sy"]), (ah + 2, T + P["ay"] - 12), (ah, T + P["ay"]), (ah + 5, T + P["uy"] - 10),
                   (uh, T + P["uy"])], per=6, closed=False)
    hull = mirrored([(nk, T)] + hole + fillet([(uh, T + P["uy"]), (hw - 1, -40), (hw, 0), (0, 0)], [0, 8, 3, 0], 3)[1:-1])
    for name in (None, "open"):
        r.draw(name)
        r.poly(hull, "$vest")
        r.poly([(uh - 9, T + P["uy"] + 4), (uh - 1.2, T + P["uy"] + 2), (hw - 1.3, -1.3), (hw - 13, -1.3)],
               "$vest.shade", stroke="none")
        r.poly([(-uh + 5, P["b1"] + P["bw"] + 2), (-uh + 7.5, P["b1"] + P["bw"] + 2), (-uh + 7, P["b2"] - 2),
                (-uh + 4.5, P["b2"] - 2)], "$vest.light", stroke="none")
        tapes(r, P, name, 0.8)
        r.poly(opening(P, name, 1.5, 0.8), "$inside")
        if name:
            for s in (-1, 1):
                a, b = gap_x(P, T + P["vd"], True), gap_x(P, 0, True)
                r.poly([(s * a, T + P["vd"]), (s * (a + 2.4), T + P["vd"]), (s * (b + 2.4), -1), (s * b, -1)], "$zip",
                       stroke="none")
        else:
            y = T + P["vd"]
            r.poly([(-1.5, y - 1), (1.5, y - 1), (1.5, -1), (-1.5, -1)], "$zip", stroke="none")
            r.poly(fillet([(-2.6, y + 1), (2.6, y + 1), (2.6, y + 10), (-2.6, y + 10)], 1, 2), "$zip", stroke="none")
    r.draw()
    part(r, J, "wear")


COLOURS = {
    "rounded": {"vest": "#ff7a2e", "tape": "#ffe14a", "silver": "#eef3f8", "inside": "#b8481a", "zip": "#8a3512",
                "line": "#5a2410"},
    "simple": {"vest": "#ff8a2e", "tape": "#ffe04a", "silver": "#dfe6ee", "inside": "#b4531c", "zip": "#8f4015",
               "line": "#90450f"},
    "professional": {"vest": "#de7431", "tape": "#dfd44e", "silver": "#d3d9df", "inside": "#97481d", "zip": "#5c3a28",
                     "line": "#5e2f14"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 1.25, "simple": 1.1, "professional": 1.0}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Safety vest", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0))}, **META)
    r.view("front", {})
    r.state("zipped", {"body": {"swap": "plain"}})
    r.state("open", {"body": {"swap": "open"}})
    r.wear("spine", "top", fit=FIT[style])
    r.data["description"] = (
        f"{style.capitalize()} hi-vis orange safety vest, front view, standing on its hem: sleeveless, V neck, lime "
        "tape with a silver reflective stripe over each shoulder and twice round the waist, a zip down the front. "
        "States zipped (rest) and open (unzipped: the inside shows down the front). " + r.wear_text()
        + f" The vest is {REAL_H} cm long, shoulder to hip of a 172 cm person.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "safety_vest"),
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
        sheet.save(os.path.join(a.out, f"safety_vest-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
