#!/usr/bin/env python3
"""Snowman in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the big bottom snowball and the middle one with three coal buttons) + arm_r
  (viewer's left) / arm_l (stick arms behind the middle ball, pivots at its rim) + head (pivot at the neck: the top
  snowball) + nose (the carrot, its own material) + hat (the top hat on the head) + eye_r (both coal eyes; the face
  kit derives blink / expressions) + mouth (the coal smile) + scarf (round the neck, a tail hanging down) + prop
  (one row of snowflakes beside the head: a snow emitter whose copies fall to the ground);
- ``PROPS``: proportions per style (ball radii, overlaps, hat, arms);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states + face drawings (``_faces.add``).

    python scripts/dev/assets/items/snowman.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/snowman.py --style simple --save

Rest = snowing (emoji 2603 "snowman" has snow); state "no snow" (emoji 26C4 "snowman without snow") hides the
flakes. Default motion = the emitter's snow. A snowman stands on the ground, so it keeps the ground shadow (items
row). Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, bounds, crescent, even, ribbon, shade_split, soft  # noqa: E402

META = dict(id="snowman", name="snowman", emoji="2603 FE0F", group="travel_places", subgroup="sky & weather",
            tags=["snowman", "snow", "winter", "cold", "christmas", "weather", "frosty"], kind="prop",
            template="object_rigid", drawn="front", main="snow", tier=1,
            aliases=["snow man", "frosty", "snowman without snow"])
H_CM = 160.0

SKELETON = {"body": (None, 0, "body"), "arm_r": ("body", -2, None), "arm_l": ("body", -1, None),
            "head": ("body", 2, None), "nose": ("head", 7, None), "hat": ("head", 4, None),
            "eye_r": ("head", 5, None), "mouth": ("head", 6, None), "scarf": ("body", 3, None),
            "prop": ("body", 9, "prop")}

PROPS = {
    "rounded": {"b": (44, 40), "m": 31, "h": 27, "ov1": 12, "ov2": 9, "hat": (30, 7, 20, 24, -8),
                "arm": (40, 5.0, 28), "nose": (22, 6.5), "flake": 5.5, "facets": 0},
    "simple": {"b": (44, 40), "m": 31, "h": 25, "ov1": 12, "ov2": 8, "hat": (29, 6, 19, 24, -6),
               "arm": (42, 4.2, 28), "nose": (22, 6), "flake": 5.0, "facets": 12},
    "professional": {"b": (46, 42), "m": 33, "h": 23, "ov1": 11, "ov2": 7, "hat": (26, 4, 17, 25, -6),
                     "arm": (48, 2.6, 26), "nose": (21, 4.2), "flake": 3.6, "facets": 0},
}
FLAKES = [(-1.7, 0), (-1.3, 12), (-1.6, 30), (1.35, 4), (1.75, 20), (1.45, 36)]


def centres(P):
    """(bottom centre y, middle centre y, head centre y)."""
    by = -P["b"][1]
    my = by - P["b"][1] - P["m"] + P["ov1"]
    hy = my - P["m"] - P["h"] + P["ov2"]
    return by, my, hy


def joints(P):
    by, my, hy = centres(P)
    m, h = P["m"], P["h"]
    sx, sy = m * 0.82, my - m * 0.2
    return {"body": (0.0, by), "arm_r": (-sx, sy), "arm_l": (sx, sy), "head": (0.0, my - m + 4),
            "nose": (0.0, hy + h * 0.08), "hat": (0.0, hy - h * 0.72), "eye_r": (0.0, hy - h * 0.22),
            "mouth": (0.0, hy + h * 0.5), "scarf": (0.0, my - m + 4), "prop": (0.0, flake_row(P)[0][1])}


def flake_row(P):
    """Flake centres: one staggered row starting about the hat brim, either side of the head."""
    _by, _my, hy = centres(P)
    y0 = hy - P["h"] * 1.3
    bw = P["b"][0]
    return [(round(kx * bw, 1), round(y0 + dy, 1)) for kx, dy in FLAKES]


def emit(P):
    """Snow emitter: the row drifts down to the ground (distance = x the row's height)."""
    pts = flake_row(P)
    row_h = max(y for _x, y in pts) - min(y for _x, y in pts) + 2 * P["flake"]
    fall = -max(y for _x, y in pts)
    dist = min(4.0, fall / row_h)
    return {"preset": "snow", "copies": max(2, min(4, int(dist))), "distance": round(dist, 2)}


def part(r, J, pid, P=None):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=emit(P) if pid == "prop" else None)


def oval(cx, cy, rx, ry, n, a0=-90.0):
    """n corners on an ellipse, the first at a0 degrees (y down: -90 = top)."""
    return [(round(cx + rx * math.cos(math.radians(a0 + 360.0 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(a0 + 360.0 * i / n)), 2)) for i in range(n)]


def arm_line(J, P, s):
    """Stick arm on side s (-1 viewer's left = arm_r, 1 = arm_l): root inside the ball, tip up and out; the twig
    forks off about 0.62 along, pointing more up."""
    L, _w, up = P["arm"]
    x0, y0 = J["arm_r" if s < 0 else "arm_l"]
    a = math.radians(up)
    root = (x0 - s * 8 * math.cos(a), y0 + 8 * math.sin(a))
    tip = (x0 + s * L * math.cos(a), y0 - L * math.sin(a))
    fork = (x0 + s * L * 0.58 * math.cos(a), y0 - L * 0.58 * math.sin(a))
    b = math.radians(up + 42)
    twig = (fork[0] + s * L * 0.36 * math.cos(b), fork[1] - L * 0.36 * math.sin(b))
    return root, tip, fork, twig


def nose_pts(J, P, k=1.0):
    """Carrot: a cone from the face centre pointing to the viewer's right and a little down."""
    x, y = J["nose"]
    L, w = P["nose"]
    L *= k
    return [(x - 2, y - w), (x + L, y + w * 0.35), (x - 2, y + w)]


def mouth_line(J, P):
    x, y = J["mouth"]
    w = P["h"] * 0.42
    return [[x - w, y - w * 0.32], [x - w * 0.5, y + w * 0.05], [x, y + w * 0.16], [x + w * 0.5, y + w * 0.05],
            [x + w, y - w * 0.32]]


def scarf_band(J, P, k=1.0):
    """Band round the neck: (outline points) wrapping a little wider than the head."""
    x, y = J["scarf"]
    hw = P["h"] * 1.05 * k
    t = 7 * k
    return [(x - hw, y - t), (x, y - t + 3), (x + hw, y - t), (x + hw + 2, y + t * 0.6), (x, y + t + 2),
            (x - hw - 2, y + t * 0.6)]


def scarf_tail(J, P):
    """Hanging end on the viewer's left, over the middle ball."""
    x, y = J["scarf"]
    hw = P["h"] * 0.48
    return [(x - hw - 4, y + 2), (x - hw + 9, y + 2), (x - hw + 11, y + 32), (x - hw - 3, y + 34)]


def hat_pts(J, P):
    """(brim, crown, band) outlines of the top hat about its joint (sits on the head top), tilted a little."""
    hx, hy = J["hat"]
    bw, bh, cw, ch, tilt = P["hat"]
    t = math.radians(tilt)

    def rot(pts):
        return [(round(hx + (px - hx) * math.cos(t) - (py - hy) * math.sin(t), 2),
                 round(hy + (px - hx) * math.sin(t) + (py - hy) * math.cos(t), 2)) for px, py in pts]
    brim = [(hx - bw, hy - bh), (hx + bw, hy - bh), (hx + bw, hy + 1), (hx - bw, hy + 1)]
    crown = [(hx - cw, hy - bh - ch), (hx + cw, hy - bh - ch), (hx + cw * 0.96, hy - bh + 2),
             (hx - cw * 0.96, hy - bh + 2)]
    band = [(hx - cw * 0.97, hy - bh - 7), (hx + cw * 0.97, hy - bh - 7), (hx + cw * 0.96, hy - bh),
            (hx - cw * 0.96, hy - bh)]
    return rot(brim), rot(crown), rot(band)


def buttons(J, P):
    _by, my, _hy = centres(P)
    m = P["m"]
    return [(2.0, my - m * 0.12), (2.0, my + m * 0.3), (1.0, my + m * 0.75)]


def draw_rounded(r, J, P):
    by, my, hy = centres(P)
    (brx, bry), m, h = P["b"], P["m"], P["h"]
    L, aw, _up = P["arm"]
    for pid, s in (("arm_r", -1), ("arm_l", 1)):
        part(r, J, pid)
        root, tip, fork, twig = arm_line(J, P, s)
        r.capsule(list(root), list(tip), aw, aw * 0.8, fill="$stick")
        r.capsule(list(fork), list(twig), aw * 0.8, aw * 0.7, fill="$stick")
    part(r, J, "body")
    r.ellipse(0, by, brx, bry, "$snow")
    r.circle(0, my, m, "$snow")
    r.poly(crescent(0, by, brx - 4, bry - 4, -15, 105, 11), "$frost", smooth=True, stroke="none")
    r.poly(crescent(0, my, m - 4, m - 4, -15, 105, 8), "$frost", smooth=True, stroke="none")
    r.poly(crescent(0, by - bry * 0.1, brx * 0.62, bry * 0.92, 228, 312, 6), "$frost", smooth=True,
           stroke="none")
    for x, y in buttons(J, P):
        r.circle(x, y, 4.6, "$coal", stroke="none")
    part(r, J, "head")
    r.circle(0, hy, h, "$snow")
    r.poly(crescent(0, hy, h - 4, h - 4, -10, 100, 7), "$frost", smooth=True, stroke="none")
    part(r, J, "scarf")
    r.poly(soft(scarf_band(J, P), 4, 30), "$scarf", smooth=True)
    r.poly(soft(scarf_tail(J, P), 3.5, 22), "$scarf", smooth=True)
    part(r, J, "hat")
    brim, crown, band = hat_pts(J, P)
    r.poly(soft(crown, 4, 26), "$hat", smooth=True)
    r.poly(soft(brim, 3.5, 26), "$hat", smooth=True)
    r.poly(band, "$scarf", stroke="none")
    part(r, J, "eye_r")
    ex, ey = h * 0.36, J["eye_r"][1]
    for s in (-1, 1):
        r.ellipse(s * ex, ey, h * 0.13, h * 0.16, "$coal", stroke="none")
        r.circle(s * ex + h * 0.05, ey - h * 0.06, max(2.7, h * 0.055), "#ffffff", stroke="none")
    r.draw("closed")
    for s in (-1, 1):
        r.line([[s * ex - h * 0.15, ey - 0.5], [s * ex, ey + h * 0.09], [s * ex + h * 0.15, ey - 0.5]], "$coal", 3.2)
    r.draw()
    part(r, J, "nose")
    r.poly(soft(nose_pts(J, P), 3, 20), "$carrot", smooth=True)
    part(r, J, "mouth")
    r.line(mouth_line(J, P), "$coal", 3.2)
    draw_flakes(r, J, P, "round")


def draw_flakes(r, J, P, kind):
    part(r, J, "prop", P)
    f = P["flake"]
    for x, y in flake_row(P):
        if kind == "round":
            r.circle(x, y, f, "$flake", stroke="none")
        elif kind == "facet":
            r.poly(oval(x, y, f, f, 6), "$flake", stroke="none")
        else:
            pts = []
            for i in range(12):
                rr = f if i % 2 == 0 else f * 0.45
                a = math.radians(-90 + 30 * i)
                pts.append((round(x + rr * math.cos(a), 2), round(y + rr * math.sin(a), 2)))
            r.poly(pts, "$flake", stroke="none")
    r.draw("none")
    r.draw()


def chorded(r, pts, cx, cy, rx, ry, fill, least=5):
    r.poly(pts, fill)
    _lit, dark = shade_split(pts, (cx + rx, cy - ry * 0.35), (cx - rx * 0.35, cy + ry), least=least)
    if dark:
        r.poly(dark, "$frost", stroke="none")


def draw_simple(r, J, P):
    by, my, hy = centres(P)
    (brx, bry), m, h = P["b"], P["m"], P["h"]
    L, aw, _up = P["arm"]
    for pid, s in (("arm_r", -1), ("arm_l", 1)):
        part(r, J, pid)
        root, tip, fork, twig = arm_line(J, P, s)
        r.poly(ribbon([root, tip], aw * 2, aw * 1.3), "$stick")
        r.poly(ribbon([fork, twig], aw * 1.6, aw * 1.1), "$stick")
    part(r, J, "body")
    bot = oval(0, by, brx, bry, P["facets"], -90 + 15)
    mid = oval(0, my, m, m, P["facets"], -90 + 15)
    chorded(r, bot, 0, by, brx, bry, "$snow")
    chorded(r, mid, 0, my, m, m, "$snow")
    seat = [(-m * 0.85, by - bry + P["ov1"] - 3), (m * 0.85, by - bry + P["ov1"] - 3),
            (m * 0.6, by - bry + P["ov1"] + 5), (-m * 0.6, by - bry + P["ov1"] + 5)]
    r.poly(seat, "$frost", stroke="none")
    for x, y in buttons(J, P):
        r.poly(oval(x, y, 4.4, 4.4, 8), "$coal", stroke="none")
    part(r, J, "head")
    head = oval(0, hy, h, h, 10, -90 + 18)
    chorded(r, head, 0, hy, h, h, "$snow")
    part(r, J, "scarf")
    r.poly(scarf_band(J, P), "$scarf")
    r.poly(scarf_tail(J, P), "$scarf")
    part(r, J, "hat")
    brim, crown, band = hat_pts(J, P)
    r.poly(crown, "$hat")
    r.poly(brim, "$hat")
    r.poly(band, "$scarf", stroke="none")
    part(r, J, "eye_r")
    ex, ey = h * 0.36, J["eye_r"][1]
    for s in (-1, 1):
        r.ellipse(s * ex, ey, h * 0.12, h * 0.15, "$coal", stroke="none")
    r.draw("closed")
    for s in (-1, 1):
        r.line([[s * ex - h * 0.15, ey - 0.5], [s * ex, ey + h * 0.08], [s * ex + h * 0.15, ey - 0.5]], "$coal", 3.0,
               smooth=False)
    r.draw()
    part(r, J, "nose")
    r.poly(nose_pts(J, P), "$carrot")
    part(r, J, "mouth")
    r.line(mouth_line(J, P), "$coal", 3.0, smooth=False)
    draw_flakes(r, J, P, "facet")


def draw_professional(r, J, P):
    by, my, hy = centres(P)
    (brx, bry), m, h = P["b"], P["m"], P["h"]
    L, aw, _up = P["arm"]
    for pid, s in (("arm_r", -1), ("arm_l", 1)):
        part(r, J, pid)
        root, tip, fork, twig = arm_line(J, P, s)
        r.poly(ribbon([root, tip], aw * 2, aw * 1.1, tip=3), "$stick")
        r.poly(ribbon([fork, twig], aw * 1.5, aw * 0.9, tip=2), "$stick")
        f2 = (root[0] + (tip[0] - root[0]) * 0.82, root[1] + (tip[1] - root[1]) * 0.82)
        r.poly(ribbon([f2, (f2[0] + s * 9, f2[1] + 4)], aw * 1.2, aw * 0.7, tip=2), "$stick")
    part(r, J, "body")
    r.ellipse(0, by, brx, bry, "$snow")
    r.circle(0, my, m, "$snow")
    r.poly(crescent(0, by, brx - 2, bry - 2, -20, 110, 12), "$frost", smooth=True, stroke="none")
    r.poly(crescent(0, my, m - 2, m - 2, -20, 110, 9), "$frost", smooth=True, stroke="none")
    r.poly(crescent(0, by - bry * 0.1, brx * 0.6, bry * 0.9, 230, 310, 4), "$frost", smooth=True, stroke="none")
    for x, y in buttons(J, P):
        r.circle(x, y, 3.4, "$coal", stroke="none")
        r.ellipse(x - 1, y - 1.2, 1.7, 1.3, "#9aa0aa", stroke="none")
    part(r, J, "head")
    r.circle(0, hy, h, "$snow")
    r.poly(crescent(0, hy, h - 2, h - 2, -15, 105, 6), "$frost", smooth=True, stroke="none")
    part(r, J, "scarf")
    r.poly(soft(scarf_band(J, P, 0.9), 2.5, 30), "$scarf", smooth=True)
    r.poly(soft(scarf_tail(J, P), 2, 22), "$scarf", smooth=True)
    x, y = J["scarf"]
    r.poly([(x - h * 0.48 - 3, y + 26), (x - h * 0.48 + 11, y + 26), (x - h * 0.48 + 11, y + 29),
            (x - h * 0.48 - 3, y + 29)], "$scarf.shade", stroke="none")
    part(r, J, "hat")
    brim, crown, band = hat_pts(J, P)
    r.poly(soft(crown, 1.5, 26), "$hat")
    r.poly(soft(brim, 1.5, 26), "$hat")
    r.poly(band, "$scarf")
    cx = sum(p[0] for p in crown) / 4
    cy = sum(p[1] for p in crown) / 4
    r.ellipse(cx - P["hat"][2] * 0.5, cy - 4, 2.0, 7.5, "$hat.light", rotate=-6, stroke="none")
    part(r, J, "eye_r")
    ex, ey = h * 0.36, J["eye_r"][1]
    for s in (-1, 1):
        r.ellipse(s * ex, ey, h * 0.1, h * 0.13, "$coal", stroke="none")
        r.circle(s * ex + h * 0.035, ey - h * 0.05, 1.3, "#ffffff", stroke="none")
    r.draw("closed")
    for s in (-1, 1):
        r.line([[s * ex - h * 0.13, ey - 0.5], [s * ex, ey + h * 0.07], [s * ex + h * 0.13, ey - 0.5]], "$coal", 1.8)
    r.draw()
    part(r, J, "nose")
    r.poly(nose_pts(J, P), "$carrot")
    n = nose_pts(J, P)
    r.poly([n[0], n[1], ((n[0][0] + n[2][0]) / 2, (n[0][1] + n[2][1]) / 2 + 1)], "$carrot.light", stroke="none")
    part(r, J, "mouth")
    r.line(mouth_line(J, P), "$coal", 1.9)
    draw_flakes(r, J, P, "star")


COLOURS = {
    "rounded": {"snow": "#fbfdff", "frost": "#c9e2f8", "coal": "#3a3f4a", "carrot": "#ff7a2e", "stick": "#a0622e",
                "scarf": "#e8443a", "hat": "#59616f", "flake": "#8ec8ff", "line": "#2f3a48"},
    "simple": {"snow": "#f7fbff", "frost": "#cfe3f5", "coal": "#3a3f4a", "carrot": "#ff9a2e", "stick": "#a86a3a",
               "scarf": "#e8443a", "hat": "#4f5866", "flake": "#8ec8ff", "line": "#4f5b6b"},
    "professional": {"snow": "#f7f9fc", "frost": "#d3e0ec", "coal": "#30353e", "carrot": "#d9843a",
                     "stick": "#7e5236", "scarf": "#c94a3f", "hat": "#4d5562", "flake": "#8fbfe8",
                     "line": "#4a5563"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "three fat overlapping snowballs, a big round head, pill stick arms, soft crescent shades",
        "simple": "cut-card faceted snowballs, straight tapered sticks, a crisp block hat, straight-chord shades",
        "professional": "clean clipart at real ratios, slim forked twig arms, a glossy top hat, hard crescent shades"}


def _body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Snowman", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm={"h": H_CM, "w": 100.0}, **META)
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.data["asset"]["size_cm"] = {"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0))}
    r.state("snow", {"prop": {"swap": "plain"}})
    r.state("no snow", {"prop": {"swap": "none"}})
    return r


def build(style: str) -> Rig:
    """One style of the snowman: the shared skeleton and metadata, that style's drawing, view, states, face."""
    import _faces
    r = _faces.add(_body(style), style)
    r.view("front", {})  # after the face kit: _faces.add would give the drawn view's own mouth a "front" swap
    r.data["description"] = (
        f"{style.capitalize()} snowman face-on: three white snowballs with a pale blue shade (a big bottom ball, a "
        "middle one with three coal buttons, the head), coal eyes and a coal smile, an orange carrot nose pointing "
        "to the viewer's right, brown stick arms with a twig, a red scarf with a hanging end and a dark slate top "
        "hat with a red band; light blue snowflakes fall round it (snow emitter on the prop part, looping at rest). "
        "States snow (rest) and no snow (no flakes: the snowman without snow); arms arm_r / arm_l turn at the ball "
        f"rim. Its own face parts (eye_r, brow_r, mouth) blink, smile and talk. {LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "snowman"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"snowman-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
