#!/usr/bin/env python3
"""Balloon in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the balloon's centre) + prop (the string, pivot at the knot, hangs to y 0),
  the same in every style; the built-in ``float`` (its default motion, items row) bobs the whole balloon, the
  prop part sways the string;
- ``PROPS``: proportions per style (balloon width / height, knot size, string width);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the colour variants.

    python scripts/dev/assets/items/balloon.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/balloon.py --style simple --save

Styles differ by shape language: rounded = one fat egg blob with a soft knot, thick deep ink, one soft shade
crescent lower right, no gloss, a curly string; simple = a faceted cut-card egg (12 straight sides) with a
trapezoid knot, one straight-chord shade, a zigzag string; professional = a real-ratio teardrop tapering to its
neck, a small knot with a rolled lip, hard shade + white gloss streak, a thin gently curving string.
The string end sits on y 0: the point a hand holds (attach to hand_r) and the ground the balloon floats above
(items row: shadow none, motion float).

Rig coords: y down, string end at y 0, x 0 under the balloon; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="balloon", name="balloon", emoji="1F388", group="activities", subgroup="event",
            tags=["balloon", "party", "birthday", "celebration", "festival", "float"], kind="prop",
            template="object_rigid", drawn="side", main="balloon", tier=1, aliases=["party balloon"])

# part id: (parent, z); the string hangs behind the knot
SKELETON = {"body": (None, 0), "prop": ("body", -1)}

PROPS = {
    "rounded": {"W": 96, "H": 104, "top": -184, "knot": 13, "kw": 10, "sw": 3.6},
    "simple": {"W": 86, "H": 98, "top": -182, "knot": 12, "kw": 9, "sw": 3.0},
    "professional": {"W": 78, "H": 94, "top": -180, "knot": 10, "kw": 7, "sw": 3.2},
}
SIZE = {"h": 75, "w": 34}


def joints(P):
    cy = P["top"] + P["H"] / 2
    knot_y = P["top"] + P["H"] + P["knot"]
    return {"body": (0, cy), "prop": (0, knot_y - 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def egg(cx, cy, rx, ry, n=36, pinch=0.12):
    """Balloon outline: an ellipse fuller at the top, narrowing a little towards the bottom (neck)."""
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        s = math.sin(a)
        k = 1.0 - pinch * max(0.0, s) ** 2
        pts.append((round(cx + rx * k * math.cos(a), 2), round(cy + ry * s, 2)))
    return pts


def ribbon(centre, w):
    """A stroke-none slim poly of width w along a centre line (the string)."""
    left, right = [], []
    for i, (x, y) in enumerate(centre):
        a = centre[max(i - 1, 0)]
        b = centre[min(i + 1, len(centre) - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d * w / 2, dx / d * w / 2
        left.append((round(x + nx, 2), round(y + ny, 2)))
        right.append((round(x - nx, 2), round(y - ny, 2)))
    return left + list(reversed(right))


def wave_line(y0, y1, amp, turns, n=40, phase=0.0, x0=0.0):
    out = []
    for i in range(n + 1):
        t = i / n
        y = y0 + (y1 - y0) * t
        x = x0 + amp * math.sin(2 * math.pi * turns * t + phase) * min(1.0, t * 3)
        out.append((round(x, 2), round(y, 2)))
    return out


def draw_rounded(r, J, P):
    W, H, top = P["W"], P["H"], P["top"]
    cx, cy = 0.0, top + H / 2
    bot = top + H
    part(r, J, "body")
    k, kw = P["knot"], P["kw"]
    r.poly([(-kw, bot + k), (0, bot - 8), (kw, bot + k), (0, bot + k + 3)], "$balloon", smooth=True)
    r.poly(egg(cx, cy, W / 2, H / 2, pinch=0.1), "$balloon", smooth=True)
    r.poly(crescent(cx, cy, W / 2 - 4, H / 2 - 4, -20, 120, 15), "$balloon.shade", smooth=True, stroke="none")
    part(r, J, "prop")
    ky = J["prop"][1]
    r.poly(ribbon(wave_line(ky, 0, 7, 1.6), P["sw"]), "$string", smooth=True)


def draw_simple(r, J, P):
    W, H, top = P["W"], P["H"], P["top"]
    cx, cy = 0.0, top + H / 2
    bot = top + H
    part(r, J, "body")
    k, kw = P["knot"], P["kw"]
    r.poly([(-3, bot - 6), (3, bot - 6), (kw, bot + k), (-kw, bot + k)], "$balloon")
    face = egg(cx, cy, W / 2, H / 2, n=12, pinch=0.16)
    r.poly(face, "$balloon")
    _, dark = chord_split(face, (cx - W * 0.5, cy + H * 0.5), (cx + W * 0.5, cy - H * 0.02), least=6)
    if dark:
        r.poly(dark, "$balloon.shade", stroke="none")
    part(r, J, "prop")
    ky = J["prop"][1]
    zig = [(0, ky)]
    n = 5
    for i in range(1, n + 1):
        zig.append(((6 if i % 2 else -6) if i < n else 0, ky + (0 - ky) * i / n))
    r.poly(ribbon(zig, P["sw"]), "$string")


def draw_professional(r, J, P):
    W, H, top = P["W"], P["H"], P["top"]
    cx, cy = 0.0, top + H / 2
    bot = top + H
    part(r, J, "body")
    k, kw = P["knot"], P["kw"]
    body = [p for p in egg(cx, cy - 1, W / 2, H / 2 - 1, n=40, pinch=0.2) if not (abs(p[0]) < 3.5 and p[1] > cy)]
    i = max(range(len(body)), key=lambda j: body[j][1] if body[j][0] > 0 else -1e9)
    body[i + 1:i + 1] = [(3, bot + 1), (2.2, bot + k * 0.55), (-2.2, bot + k * 0.55), (-3, bot + 1)]
    r.poly(body, "$balloon", smooth=True)
    r.poly(crescent(cx, cy - 1, W / 2 - 3, H / 2 - 4, -35, 108, 12), "$balloon.shade", smooth=True, stroke="none")
    r.ellipse(cx - W * 0.2, cy - H * 0.24, 5, 15, "#ffffff", rotate=32, stroke="none")
    r.ellipse(cx - W * 0.31, cy - H * 0.02, 2.4, 5, "$balloon.light", rotate=15, stroke="none")
    r.part("knot", [0, bot + k * 0.7], parent="body", z=1)
    r.rrect(-kw, bot + k * 0.45, 2 * kw, k * 0.6, 2.5, "$balloon")
    part(r, J, "prop")
    ky = J["prop"][1]
    r.poly(ribbon(wave_line(ky, 0, 5, 0.9, phase=0.4), P["sw"]), "$string", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"balloon": "#e8443a", "string": "#e4e6ea", "line": "#5a1410"},
    "simple": {"balloon": "#e8443a", "string": "#e4e6ea", "line": "#8e2a22"},
    "professional": {"balloon": "#c94a3f", "string": "#a7adb5", "line": "#521e19"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"), "professional": ("#3a7cc4", "#173250")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"), "professional": ("#e2b843", "#5a4518")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f6e38"), "professional": ("#4e9a58", "#1f3e23")},
    "pink": {"rounded": ("#ff8fa3", "#6a1e30"), "simple": ("#ff8fa3", "#9a4658"), "professional": ("#d97a8c", "#5a2a34")},
    "purple": {"rounded": ("#9b6bff", "#2e1a5e"), "simple": ("#9b6bff", "#5a3c9a"), "professional": ("#7b5ea8", "#30254a")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat soft egg with a soft knot and a curly string", "simple": "faceted cut-card egg with a "
        "trapezoid knot and a zigzag string", "professional": "real-ratio teardrop with a rolled knot, a gloss "
        "streak and a thin curving string"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Balloon", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"balloon": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} party balloon floating on its string (string end on the "
                             f"ground line, where a hand holds it): {LOOK[style]}; red, colour variants "
                             f"{', '.join(VARIANTS)}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "balloon"),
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
        sheet.save(os.path.join(a.out, f"balloon-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
