#!/usr/bin/env python3
"""Thought balloon in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, the puffy cloud balloon), trail (the two small bubbles running down-left to the
  thinker, std prop: float bobs them a little behind the balloon), text (a drawing-less spot at the balloon's
  centre: the text slot), the same in every style; the built-in ``float`` (its default motion: a thought
  drifting) bobs it whole, ``pulse`` grows it about the drawing centre;
- ``PROPS``: proportions per style (balloon core, lobes, trail bubbles);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/thought_balloon.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/thought_balloon.py --style simple --save

Styles differ by construction: rounded = a fat puffy cloud of big round lobes and two round bubbles, thick deep
slate ink, one soft shade crescent low right; simple = cut-card cloud, each lobe a few straight facets, faceted
bubbles, one straight-chord shade; professional = a tidy scalloped cloud of small and large lobes, thin ink, a hard
underside shade with a scalloped edge and a white gloss streak top left.

No face. An effect next to a character: attach it to the head ({"attach": {"to": <id>, "part": "head",
"point": "top", "at": [dx, dy]}}): the smallest trail bubble is the lowest point (y 0), so it sits by the
head with the balloon up and to the right (mirror the balloon for a thinker on the right). Nominal size h 20
cm: scale it in the scene. No ground shadow (items row).

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, soft  # noqa: E402

META = dict(id="thought_balloon", name="thought balloon", emoji="1F4AD", group="smileys_emotion",
            subgroup="emotion", tags=["thought", "thinking", "think", "bubble", "balloon", "comic", "effect",
                                      "emotion", "symbol", "idea", "dream"],
            kind="prop", template="object_rigid", size_cm={"h": 20, "w": 25}, drawn="side", main="balloon", tier=1,
            aliases=["thought bubble", "thinking bubble"])

SKELETON = {"body": (None, 0, "body"), "trail": ("body", -1, "prop"), "text": ("body", 1, None)}

PROPS = {
    "rounded": {"core": (14, -112, 86, 50), "n": 12,
                "lobes": [(-160, 22), (-122, 24), (-82, 26), (-42, 24), (-4, 22), (38, 20), (90, 18), (142, 20)],
                "bubbles": [(-62, -42, 15), (-90, -11, 10)]},
    "simple": {"core": (14, -108, 80, 44), "n": 4,
               "lobes": [(-160, 27), (-122, 29), (-82, 31), (-42, 29), (-4, 26), (38, 24), (90, 22), (142, 24)],
               "bubbles": [(-62, -40, 13), (-88, -10, 9)], "facets": [8, 7]},
    "professional": {"core": (14, -110, 88, 50), "n": 14,
                     "lobes": [(-168, 12), (-140, 16), (-108, 20), (-74, 22), (-42, 17), (-14, 19), (16, 14),
                               (48, 13), (82, 11), (116, 12), (146, 13)],
                     "bubbles": [(-62, -38, 12), (-84, -17, 7.5), (-98, -5, 4.5)]},
}


def joints(P):
    cx, cy, rx, ry = P["core"]
    bx, by, _ = P["bubbles"][0]
    return {"body": (cx, cy), "trail": (cx - rx * 0.62, cy + ry * 0.72), "text": (cx, cy - 2)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def rim(P, a):
    cx, cy, rx, ry = P["core"]
    t = math.radians(a)
    return cx + rx * math.cos(t), cy + ry * math.sin(t)


def arc(a, b, s, n, C):
    """n + 1 points from a to b on a circle arc bulging away from C by sagitta s."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    c = math.hypot(dx, dy)
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    nx, ny = -dy / c, dx / c
    if (mx - C[0]) * nx + (my - C[1]) * ny < 0:
        nx, ny = -nx, -ny
    R = (c * c / 4 + s * s) / (2 * s)
    ox, oy = mx - nx * (R - s), my - ny * (R - s)
    a0 = math.atan2(a[1] - oy, a[0] - ox)
    a1 = math.atan2(b[1] - oy, b[0] - ox)
    am = math.atan2(ny, nx)
    d0 = math.remainder(a0 - am, math.tau)
    d1 = math.remainder(a1 - am, math.tau)
    return [(ox + R * math.cos(am + d0 + (d1 - d0) * i / n), oy + R * math.sin(am + d0 + (d1 - d0) * i / n))
            for i in range(n + 1)]


def balloon(P, n=None, shrink=0.0):
    """The scalloped outline: valleys half-way between lobe angles on the core rim, one outward arc per lobe."""
    cx, cy, rx, ry = P["core"]
    lobes = P["lobes"]
    n = n or P["n"]
    angs = [a for a, _ in lobes]
    valleys = []
    for i, a in enumerate(angs):
        b = angs[(i + 1) % len(angs)] + (360 if i == len(angs) - 1 else 0)
        valleys.append((a + b) / 2)
    pts = []
    for i in range(len(lobes)):
        va, vb = valleys[i - 1] - (360 if i == 0 else 0), valleys[i]
        pa, pb = rim(P, va), rim(P, vb)
        seg = arc(pa, pb, lobes[i][1], n, (cx, cy))
        pts += seg[:-1]
    if shrink:
        pts = [(x + (cx - x) * shrink, y + (cy - y) * shrink) for x, y in pts]
    return [(round(x, 2), round(y, 2)) for x, y in pts]


def facet_circle(cx, cy, rr, k, rot=-90 / 8):
    return [(round(cx + rr * math.cos(math.radians(rot + 360 * i / k)), 2),
             round(cy + rr * math.sin(math.radians(rot + 360 * i / k)), 2)) for i in range(k)]


def band(P, pts, a0, a1, depth, inset=0.0):
    """A shade band hugging the outline between angles a0..a1 (deg about the core centre, 0 = right, y down),
    ``depth`` px deep in the middle, tapering to nothing at both ends; ``inset`` keeps it off the outline."""
    cx, cy = P["core"][:2]
    seg = []
    for x, y in pts:
        a = math.degrees(math.atan2(y - cy, x - cx))
        if a0 <= a <= a1:
            seg.append((a, x, y))
    seg.sort()
    out, inn = [], []
    for a, x, y in seg:
        t = (a - a0) / (a1 - a0)
        d = math.hypot(x - cx, y - cy) or 1.0
        ux, uy = (cx - x) / d, (cy - y) / d
        w = depth * math.sin(math.pi * t) ** 0.7
        out.append((x + ux * inset, y + uy * inset))
        inn.append((x + ux * (inset + w), y + uy * (inset + w)))
    return [(round(x, 2), round(y, 2)) for x, y in out + inn[::-1]]


def text_box(P):
    cx, cy, rx, ry = P["core"]
    return [round(cx - rx * 0.78, 1), round(cy - ry * 0.7, 1), round(cx + rx * 0.78, 1), round(cy + ry * 0.7, 1)]


def draw_rounded(r, J, P):
    cx, cy, rx, ry = P["core"]
    hull = soft(balloon(P), 7, count=120)
    part(r, J, "body").poly(hull, "$balloon", smooth=True)
    r.poly(band(P, hull, -6, 118, 17), "$balloon.shade", smooth=True, stroke="none")
    part(r, J, "trail")
    for bx, by, br in P["bubbles"]:
        r.circle(bx, by, br, "$balloon")
    part(r, J, "text")


def draw_simple(r, J, P):
    cx, cy, rx, ry = P["core"]
    pts = balloon(P)
    part(r, J, "body").poly(pts, "$balloon")
    a, b = (cx - 40, cy + ry + 40), (cx + rx + 40, cy - 10)
    lit, dark = chord_split(pts, a, b, least=6)
    if dark:
        r.poly(dark, "$balloon.shade", stroke="none")
    part(r, J, "trail")
    for (bx, by, br), k in zip(P["bubbles"], P["facets"]):
        r.poly(facet_circle(bx, by, br, k), "$balloon")
    part(r, J, "text")


def draw_professional(r, J, P):
    cx, cy, rx, ry = P["core"]
    pts = balloon(P)
    part(r, J, "body").poly(pts, "$balloon", smooth=False)
    r.poly(band(P, balloon(P, n=30), -10, 160, 15), "$balloon.shade", smooth=False, stroke="none")
    g_out = [rim(P, a) for a in range(-150, -104, 4)]
    g_out = [(x + (cx - x) * 0.1, y + (cy - y) * 0.1) for x, y in g_out]
    g_in = [(x + (cx - x) * 0.2, y + (cy - y) * 0.2) for x, y in g_out[1:-1]]
    r.poly(g_out + g_in[::-1], "$balloon.light", smooth=True, stroke="none")
    part(r, J, "trail")
    for i, (bx, by, br) in enumerate(P["bubbles"]):
        r.circle(bx, by, br, "$balloon")
    for bx, by, br in P["bubbles"][:2]:
        r.poly(crescent(bx, by, br - 1.5, br - 1.5, 20, 110, br * 0.35), "$balloon.shade", smooth=True,
               stroke="none")
    part(r, J, "text")


COLOURS = {
    "rounded": {"balloon": "#ffffff", "line": "#2c3a50"},
    "simple": {"balloon": "#ffffff", "line": "#45546a"},
    "professional": {"balloon": "#eef2f7", "line": "#4a5566"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat puffy cloud of big round lobes with two round bubbles",
        "simple": "a cut-card cloud of straight facets with two faceted bubbles and a straight-chord shade",
        "professional": "a tidy scalloped cloud with three trailing bubbles, an underside shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Thought balloon", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    dx, dy = r.ground()
    x0, y0, x1, y1 = text_box(P)
    box = f"[{x0 + dx:.0f}, {y0 + dy:.0f}, {x1 + dx:.0f}, {y1 + dy:.0f}]"
    r.data["description"] = (f"{style.capitalize()} thought balloon: {LOOK[style]} running down-left. Float bobs "
                             "it (the trail lags a little); pulse grows it. No face. An effect beside a character: "
                             "attach it to the head, point top, offset up and to the side; the drawing-less part "
                             f"'text' marks the text slot, writable box {box} (rig px). Nominal size: scale it in "
                             "the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "thought_balloon"),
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
        sheet.save(os.path.join(a.out, f"thought_balloon-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
