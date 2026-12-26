#!/usr/bin/env python3
""""glasses" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole frame: two rims, the bridge, the hinge stubs and the lenses; one rigid
  piece), glint (a state-only sparkle on the left lens: empty main drawing, drawing "on" for the ``glint`` state)
  and wear (drawing-less, the bridge's centre: the point that sits on a wearer's nose), the same in every style;
- ``PROPS``: per style the lens size, frame band, bridge and temple widths;
- ``draw_<style>(r, J, P)``: that style's own construction, front (drawn) and side (profile) drawings;
- ``build(style)``: skeleton + drawing + metadata + views (front, side) + states (clear, glint).

    python scripts/dev/assets/items/glasses.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/glasses.py --style simple --save

Drawn front (the face glasses are known by): two lenses in a dark frame joined by a bridge over the nose gap,
short temple stubs at the hinges; the side view is the profile (the frame front edge-on at the right, the temple
arm running back to an ear hook). Rounded = chunky soft squarish rims, a fat arched bridge, sky lenses with a soft
lower-right crescent, no gloss; simple = cut-card wayfarer rims (flat top, faceted lower corners), a straight bar
bridge, a straight-chord shade across each lens; professional = slim real-ratio rims, a thin keyhole bridge, a
hard lower-right lens shade and a white gloss streak top left on each lens.

Worn (attach): the anchor is the middle of the rims' bottom edge (x 0, y 0, the ground point), so
``attach {"to": <person>, "part": "eye_r", "point": "joint", "at": [0, about half the glasses' height]}`` sits
the lenses over the eyes (it turns with the head; front view on a front-facing person, side view on a side-facing
one, the temple running back to the ear); scale it to the head (about 0.9 of the head width in front: cartoon
heads are wider than real ones). ``wear`` marks the bridge for scenes that pin it at the nose instead.

Rig coords: y down, the rims' bottom on y 0, x 0 under the bridge; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, even, fillet, shade_split, soft, thick  # noqa: E402

META = dict(id="glasses", name="glasses", emoji="1F453", group="objects", subgroup="clothing",
            tags=["glasses", "eyeglasses", "spectacles", "specs", "lenses", "eyewear", "clothing", "accessory",
                  "wearable", "face"],
            kind="object", template="object_rigid", drawn="front", main="frame", tier=1)

SKELETON = {"body": (None, 0, "body"), "glint": ("body", 3, None), "wear": ("body", 4, None)}

PROPS = {
    "rounded": {"a": 58, "b": 48, "t": 15, "gap": 34, "bw": 15, "tw": 12, "ts": 16, "n": 2.6,
                "sw": 18, "hook": 0.55, "star": 16, "size": {"h": 5, "w": 15.5, "d": 15}},
    "simple": {"a": 58, "b": 46, "t": 12, "gap": 32, "bw": 12, "tw": 10, "ts": 14, "n": 0,
               "sw": 15, "hook": 0.55, "star": 15, "size": {"h": 5, "w": 15.5, "d": 15}},
    "professional": {"a": 56, "b": 42, "t": 7, "gap": 26, "bw": 6, "tw": 6, "ts": 12, "n": 2.3,
                     "sw": 10, "hook": 0.6, "star": 13, "size": {"h": 4.5, "w": 14.5, "d": 14.5}},
}


def lens_centres(P):
    cx = P["gap"] / 2 + P["a"]
    cy = -P["b"]
    return (-cx, cy), (cx, cy)


def half_width(P):
    return P["gap"] / 2 + 2 * P["a"] + P["ts"]


def joints(P):
    (lx, ly), _ = lens_centres(P)
    return {"body": (0.0, -P["b"]), "glint": (lx - P["a"] * 0.3, ly - P["b"] * 0.3), "wear": (0.0, -P["b"] * 1.5)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def superellipse(cx, cy, a, b, n, count=48):
    pts = []
    for i in range(count):
        th = 2 * math.pi * i / count
        c, s = math.cos(th), math.sin(th)
        pts.append((cx + a * math.copysign(abs(c) ** (2 / n), c), cy + b * math.copysign(abs(s) ** (2 / n), s)))
    return pts


def star(cx, cy, R, k=0.28):
    """A 4-point sparkle: long arms up / down / left / right, short ones between."""
    pts = []
    for i in range(8):
        th = math.pi / 4 * i - math.pi / 2
        rr = R if i % 2 == 0 else R * k
        pts.append((cx + rr * math.cos(th), cy + rr * math.sin(th)))
    return pts


def side_temple(P, H, W):
    """The temple's centre line in the side view: from the hinge at the frame's top back to the ear hook."""
    x_front = W - P["sw"] * 0.5
    y = -H + P["tw"] * 0.5 + 4
    back = -W + P["tw"] * 0.5 + 2
    bend = back + W * 0.22
    drop = H * P["hook"]
    pts = [(x_front, y), (bend + W * 0.12, y + 2)]
    for k in range(1, 7):
        th = math.pi / 2 * k / 6
        pts.append((bend - (bend - back) * math.sin(th), y + 4 + (drop - 4) * (1 - math.cos(th))))
    return pts


def glint_part(r, J, P, side_at, shape):
    part(r, J, "glint")
    r.draw("on")
    shape(*J["glint"], P["star"])
    r.draw("on@side")
    shape(*side_at, P["star"] * 0.6)
    r.draw()


def draw_rounded(r, J, P):
    a, b, t, n = P["a"], P["b"], P["t"], P["n"]
    L, R = lens_centres(P)
    part(r, J, "body")
    for (cx, cy), sgn in ((L, -1), (R, 1)):
        hx = cx + sgn * (a - 6)
        r.capsule((hx, cy - b * 0.55), (hx + sgn * (P["ts"] + 6), cy - b * 0.72), P["tw"] / 2, fill="$frame.shade")
    for cx, cy in (L, R):
        r.poly(even(superellipse(cx, cy, a, b, n), 4), "$frame", smooth=True)
    br = [(L[0] + a - 8, L[1] - b * 0.35), (-P["gap"] * 0.3, L[1] - b * 0.62), (P["gap"] * 0.3, L[1] - b * 0.62),
          (R[0] - a + 8, R[1] - b * 0.35)]
    r.poly(even(thick(br, P["bw"]), 3), "$frame", smooth=True)
    for cx, cy in (L, R):
        r.poly(even(superellipse(cx, cy, a - t, b - t, n), 3), "$lens", smooth=True, stroke="none")
        r.poly(crescent(cx, cy, a - t - 4, b - t - 4, -10, 95, 9), "$lens.shade", smooth=True, stroke="none")
    H, W = 2 * b, half_width(P) * 0.94
    r.draw("side")
    r.poly(even(thick(side_temple(P, H, W), P["tw"]), 3), "$frame", smooth=True)
    r.rrect(W - P["sw"], -H, P["sw"], H, P["sw"] / 2, "$frame")
    r.draw()
    glint_part(r, J, P, (W - P["sw"] / 2, -H * 0.62),
               lambda x, y, s: r.poly(soft(star(x, y, s, 0.3), 2.5), "#ffffff", smooth=True, stroke="none"))
    part(r, J, "wear")


def wayfarer(cx, cy, a, b):
    return [(cx - a, cy - b), (cx + a, cy - b), (cx + a * 0.98, cy + b * 0.2), (cx + a * 0.78, cy + b * 0.82),
            (cx + a * 0.45, cy + b), (cx - a * 0.45, cy + b), (cx - a * 0.78, cy + b * 0.82),
            (cx - a * 0.98, cy + b * 0.2)]


def draw_simple(r, J, P):
    a, b, t = P["a"], P["b"], P["t"]
    L, R = lens_centres(P)
    part(r, J, "body")
    for (cx, cy), sgn in ((L, -1), (R, 1)):
        x0 = cx + sgn * (a - 6)
        x1 = x0 + sgn * (P["ts"] + 6)
        r.poly([(x0, cy - b + 3), (x1, cy - b + 1), (x1, cy - b + P["tw"] - 2), (x0, cy - b + P["tw"] + 4)],
               "$frame.shade")
    for cx, cy in (L, R):
        r.poly(fillet(wayfarer(cx, cy, a, b), 4), "$frame")
    r.rect(L[0] + a - 6, L[1] - b + 2, R[0] - L[0] - 2 * a + 12, P["bw"], "$frame", r=2)
    for cx, cy in (L, R):
        inner = fillet(wayfarer(cx, cy - t * 0.15, a - t, b - t * 1.1), 3)
        r.poly(inner, "$lens", stroke="none")
        _, dark = shade_split(inner, (cx - a * 0.6, cy + b * 1.2), (cx + a * 1.2, cy - b * 0.5), least=6)
        if dark:
            r.poly(dark, "$lens.shade", stroke="none")
    H, W = 2 * b, half_width(P) * 0.94
    r.draw("side")
    r.poly(thick(side_temple(P, H, W), P["tw"], join="mitre", cap="butt"), "$frame")
    sw = P["sw"]
    r.poly(fillet([(W - sw, -H), (W, -H), (W - 1, 0), (W - sw + 2, 0)], 2), "$frame")
    r.draw()
    glint_part(r, J, P, (W - sw / 2, -H * 0.62),
               lambda x, y, s: r.poly(star(x, y, s, 0.3), "#ffffff", stroke="none"))
    part(r, J, "wear")


def draw_professional(r, J, P):
    a, b, t, n = P["a"], P["b"], P["t"], P["n"]
    L, R = lens_centres(P)
    part(r, J, "body")
    for (cx, cy), sgn in ((L, -1), (R, 1)):
        x0 = cx + sgn * (a - 4)
        x1 = x0 + sgn * (P["ts"] + 4)
        r.poly([(x0, cy - b * 0.72 - 3), (x1, cy - b * 0.8 - 2), (x1, cy - b * 0.8 + 3), (x0, cy - b * 0.72 + 5)],
               "$frame")
    for cx, cy in (L, R):
        r.poly(superellipse(cx, cy, a, b, n, 64), "$frame")
    br = [(L[0] + a - 4, L[1] - b * 0.45), (-P["gap"] * 0.28, L[1] - b * 0.7), (P["gap"] * 0.28, L[1] - b * 0.7),
          (R[0] - a + 4, R[1] - b * 0.45)]
    r.poly(thick(br, P["bw"]), "$frame")
    for cx, cy in (L, R):
        r.poly(superellipse(cx, cy, a - t, b - t, n, 64), "$lens", stroke="none")
        r.poly(crescent(cx, cy, a - t - 2, b - t - 2, -15, 100, 10), "$lens.shade", stroke="none")
        r.poly(crescent(cx, cy, a - t - 7, b - t - 7, 200, 250, 5), "#ffffff", smooth=True, stroke="none")
    H, W = 2 * b, half_width(P) * 0.94
    r.draw("side")
    r.poly(thick(side_temple(P, H, W), P["tw"]), "$frame")
    sw = P["sw"]
    r.poly(fillet([(W - sw, -H), (W - 1, -H), (W, -H * 0.5), (W - 1, 0), (W - sw + 1, 0), (W - sw - 1, -H * 0.5)],
                  2), "$frame")
    r.draw()
    glint_part(r, J, P, (W - sw / 2, -H * 0.62),
               lambda x, y, s: r.poly(star(x, y, s, 0.22), "#ffffff", stroke="none"))
    part(r, J, "wear")


COLOURS = {
    "rounded": {"frame": "#6b7380", "lens": "#bfe3ff", "line": "#202328"},
    "simple": {"frame": "#6b7380", "lens": "#c4e4fb", "line": "#2c3037"},
    "professional": {"frame": "#656c77", "lens": "#cfe2f0", "line": "#262b33"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky soft squarish rims, a fat arched bridge, sky lenses with a soft lower-right shade",
        "simple": "cut-card wayfarer rims with a flat top, a straight bar bridge, a straight-chord shade on each "
                  "lens",
        "professional": "slim real-ratio rims, a thin keyhole bridge, a hard lens shade and a white gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Glasses", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.view("front", {})
    r.view("side", {"body": {"swap": "side"}})
    r.state("clear", {"glint": {"swap": "plain"}})
    r.state("glint", {"glint": {"swap": "on"}})
    r.state("clear@side", {"glint": {"swap": "plain"}})
    r.state("glint@side", {"glint": {"swap": "on@side"}})
    r.wear("eye_r", "centre", fit={"rounded": 0.72}.get(style, 0.9), fit_to="head")
    r.data["description"] = (
        f"{style.capitalize()} glasses seen from the front: {LOOK[style]}; side view = the profile (frame edge-on, "
        "temple back to the ear hook). One rigid piece (no default motion); states clear / glint (a white sparkle "
        "on the left lens: a clever moment). " + r.wear_text() + " It also lies on a table on its own.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "glasses"),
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
        sheet.save(os.path.join(a.out, f"glasses-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
