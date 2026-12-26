#!/usr/bin/env python3
"""Kite in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the spars' crossing: the diamond sail in four panels, red / yellow, with the
  wooden cross spars) + prop (the ribbon tail with three bows, pivot at the bottom tip: the built-in ``float``
  bobs the kite and sways the tail) + string (behind the sail, from the crossing down left to the ground line) +
  grip (drawing-less, the string's end: where a hand holds it);
- ``PROPS``: proportions per style (sail length / width, tilt, tail, bows, string);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + colour variants, grounded on the string's end.

    python scripts/dev/assets/items/kite.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/kite.py --style simple --save

Styles differ by shape language: rounded = one soft pillowy diamond hull with flat panels, thick deep ink, a soft
shade strip along the lower right edge, round bows on a wavy inked tail; simple = a crisp cut-card diamond with
small corners, one straight-chord shade across the lower right, triangle bows on a zigzag tail; professional =
a real-ratio diamond with thin colour edges between the panels, thin wooden spars, a hard shade on the lower right
panel and a white gloss streak top left, slim bowtie bows on a gently curving tail and a thin string.
Items row: shadow none (it flies), motion float. Light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, even, ribbon, shade_split, soft, spline  # noqa: E402

META = dict(id="kite", name="kite", emoji="1FA81", group="activities", subgroup="game",
            tags=["kite", "fly", "flying", "wind", "windy", "toy", "play", "outdoor", "summer", "holdable"],
            kind="object", template="object_rigid", drawn="side", main="sail", tier=1, aliases=["flying kite"])

# part id: (parent, z, std); the string runs behind the sail, the tail hangs from the bottom tip
SKELETON = {"body": (None, 0, "body"), "prop": ("body", -1, "prop"), "string": ("body", -2, None)}

PROPS = {
    "rounded": {"L": 104, "a": 0.38, "w": 42, "tilt": 16, "C": (22, -128), "E": (-70, 0), "tail": 74,
                "amp": 7, "turns": 1.4, "bow": 9, "sw": 3.6, "tw": 4.2, "sag": 8},
    "simple": {"L": 102, "a": 0.36, "w": 40, "tilt": 16, "C": (22, -128), "E": (-70, 0), "tail": 74,
               "amp": 6, "turns": 2.0, "bow": 9, "sw": 3.0, "tw": 3.4, "sag": 6},
    "professional": {"L": 106, "a": 0.33, "w": 38, "tilt": 16, "C": (22, -130), "E": (-70, 0), "tail": 78,
                     "amp": 5, "turns": 1.2, "bow": 8, "sw": 2.6, "tw": 2.8, "sag": 10},
}
REAL_CM = 80.0


def K(P, u, v):
    """Kite frame (u across, v along the spine, y down, crossing at 0, 0) -> rig coords (tilted, at C)."""
    t = math.radians(P["tilt"])
    c, s = math.cos(t), math.sin(t)
    return (round(P["C"][0] + u * c - v * s, 2), round(P["C"][1] + u * s + v * c, 2))


def corners(P):
    """Top, right, bottom, left tips of the sail in rig coords."""
    top, bot = -P["a"] * P["L"], (1 - P["a"]) * P["L"]
    return K(P, 0, top), K(P, P["w"], 0), K(P, 0, bot), K(P, -P["w"], 0)


def joints(P):
    T, R, B, Lf = corners(P)
    return {"body": P["C"], "prop": B, "string": P["C"]}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def quarters(P):
    """The four panels (crossing + two neighbouring tips): top-left, top-right, bottom-right, bottom-left."""
    T, R, B, Lf = corners(P)
    C = P["C"]
    return [(C, Lf, T), (C, T, R), (C, R, B), (C, B, Lf)]


def tail_line(P, n=24):
    """The tail's centre line from the bottom tip, trailing down and to the right in a wave."""
    B = corners(P)[2]
    dx, dy = 0.5, 0.866
    px, py = -dy, dx
    out = []
    for i in range(n + 1):
        t = i / n
        d = P["tail"] * t
        w = P["amp"] * math.sin(2 * math.pi * P["turns"] * t) * min(1.0, t * 3)
        out.append((round(B[0] + dx * d + px * w, 2), round(B[1] + dy * d + py * w, 2)))
    return out


def bow_spots(P, line):
    """Bow centres and the tail's direction there (three bows)."""
    out = []
    for k in (0.4, 0.7, 1.0):
        i = min(len(line) - 1, int(round(k * (len(line) - 1))))
        a, b = line[max(0, i - 1)], line[min(len(line) - 1, i + 1)]
        d = math.dist(a, b) or 1.0
        out.append((line[i], ((b[0] - a[0]) / d, (b[1] - a[1]) / d)))
    return out


def string_line(P, n=20):
    """The string from the crossing to its end, sagging a little below the straight line."""
    C, E = P["C"], P["E"]
    out = []
    for i in range(n + 1):
        t = i / n
        x, y = C[0] + (E[0] - C[0]) * t, C[1] + (E[1] - C[1]) * t
        out.append((round(x, 2), round(y + P["sag"] * math.sin(math.pi * t), 2)))
    return out


def edge_strip(P, a, b, inset, depth, n=14):
    """A shade strip hugging the sail edge a -> b inside it, tapering at both ends (rounded / pro)."""
    C = P["C"]
    outer, inner = [], []
    for i in range(n + 1):
        t = i / n
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        dx, dy = C[0] - x, C[1] - y
        d = math.hypot(dx, dy) or 1.0
        k = inset + depth * math.sin(math.pi * t) ** 0.7
        outer.append((round(x + dx / d * inset, 2), round(y + dy / d * inset, 2)))
        inner.append((round(x + dx / d * k, 2), round(y + dy / d * k, 2)))
    return outer[1:-1] + list(reversed(inner[1:-1]))


def spar_lines(P, k=0.86):
    """The spine and the cross spar (centre lines, a little inside the tips)."""
    T, R, B, Lf = corners(P)
    C = P["C"]

    def lerp(p, q, t):
        return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
    return [lerp(C, T, k), lerp(C, B, k)], [lerp(C, Lf, k), lerp(C, R, k)]


def slim(p, q, w):
    """A stroke-none slim bar from p to q, w wide, rounded ends (as a poly)."""
    d = math.dist(p, q) or 1.0
    ux, uy = (q[0] - p[0]) / d, (q[1] - p[1]) / d
    nx, ny = -uy * w / 2, ux * w / 2
    return [(round(p[0] + nx, 2), round(p[1] + ny, 2)), (round(q[0] + nx, 2), round(q[1] + ny, 2)),
            (round(q[0] + ux * w / 2, 2), round(q[1] + uy * w / 2, 2)),
            (round(q[0] - nx, 2), round(q[1] - ny, 2)), (round(p[0] - nx, 2), round(p[1] - ny, 2)),
            (round(p[0] - ux * w / 2, 2), round(p[1] - uy * w / 2, 2))]


def draw_rounded(r, J, P):
    T, R, B, Lf = corners(P)
    part(r, J, "body")
    hull = soft([T, R, B, Lf], [10, 12, 9, 12], count=40)
    r.poly(hull, "$sail", smooth=True)
    for i in (1, 3):
        pc = clip(hull, list(quarters(P)[i]))
        if pc:
            r.poly(pc, "$panel", stroke="none")
    spine, cross = spar_lines(P, 0.78)
    r.poly(slim(*spine, 4.6), "$spar", stroke="none")
    r.poly(slim(*cross, 4.6), "$spar", stroke="none")
    r.poly(edge_strip(P, R, B, 4.5, 9), "$sail.shade", smooth=True, stroke="none")
    part(r, J, "prop")
    line = tail_line(P)
    r.poly(ribbon(even(line, 4, False), P["tw"], P["tw"] * 0.9), "$string", smooth=True)
    for k, ((x, y), (dx, dy)) in enumerate(bow_spots(P, line)):
        fill = "$panel" if k % 2 == 0 else "$sail"
        ang = math.degrees(math.atan2(dy, dx)) + 90
        s = P["bow"]
        for side in (-1, 1):
            r.ellipse(x - dy * side * s * 0.62, y + dx * side * s * 0.62, s * 0.75, s * 0.55, fill,
                      rotate=ang)
    part(r, J, "string")
    r.poly(ribbon(even(string_line(P), 4, False), P["sw"], P["sw"]), "$string", smooth=True)


def draw_simple(r, J, P):
    T, R, B, Lf = corners(P)
    part(r, J, "body")
    hull = soft([T, R, B, Lf], 3.5, count=48)
    r.poly(hull, "$sail")
    a, b = K(P, -P["w"], P["L"] * 0.62), K(P, P["w"] * 1.2, -P["L"] * 0.12)
    for i, q in enumerate(quarters(P)):
        pc = clip(hull, list(q))
        if not pc:
            continue
        slot = "$panel" if i in (1, 3) else "$sail"
        lit, dark = shade_split(pc, a, b, least=6)
        if i in (1, 3) and lit:
            r.poly(lit, slot, stroke="none")
        if dark:
            r.poly(dark, slot + ".shade", stroke="none")
    spine, cross = spar_lines(P, 0.8)
    r.poly(slim(*spine, 4.0), "$spar", stroke="none")
    r.poly(slim(*cross, 4.0), "$spar", stroke="none")
    part(r, J, "prop")
    B0 = corners(P)[2]
    zig = [B0]
    n = 6
    for i in range(1, n + 1):
        t = i / n
        d = P["tail"] * t
        off = (P["amp"] if i % 2 else -P["amp"]) if i < n else 0
        zig.append((round(B0[0] + 0.5 * d - 0.866 * off, 2), round(B0[1] + 0.866 * d + 0.5 * off, 2)))
    r.poly(ribbon(zig, P["tw"], P["tw"]), "$string")
    for k, ((x, y), (dx, dy)) in enumerate(bow_spots(P, zig)):
        fill = "$panel" if k % 2 == 0 else "$sail"
        s = P["bow"]
        px, py = -dy, dx
        for side in (-1, 1):
            r.poly([(round(x, 2), round(y, 2)),
                    (round(x + px * side * s * 1.2 + dx * s * 0.75, 2), round(y + py * side * s * 1.2 + dy * s * 0.75, 2)),
                    (round(x + px * side * s * 1.2 - dx * s * 0.75, 2), round(y + py * side * s * 1.2 - dy * s * 0.75, 2))],
                   fill)
    part(r, J, "string")
    r.poly(ribbon(string_line(P, 4), P["sw"], P["sw"]), "$string")


def draw_professional(r, J, P):
    T, R, B, Lf = corners(P)
    part(r, J, "body")
    hull = soft([T, R, B, Lf], 2.0, count=60)
    r.poly(hull, "$sail")
    qs = quarters(P)
    for i in (1, 3):
        pc = clip(hull, list(qs[i]))
        if pc:
            r.poly(pc, "$panel")
    a, b = K(P, 0, P["L"] * 0.18), K(P, P["w"] * 0.62, 0)
    lr = clip(hull, list(qs[2]))
    _, dark = shade_split(lr, a, (2 * b[0] - a[0], 2 * b[1] - a[1]), least=4)
    if dark:
        r.poly(dark, "$sail.shade", stroke="none")
    tr = clip(hull, list(qs[1]))
    a2, b2 = K(P, P["w"] * 0.5, -P["L"] * 0.02), K(P, P["w"] * 0.1, -P["L"] * 0.3)
    _, dark2 = shade_split(tr, a2, (2 * b2[0] - a2[0], 2 * b2[1] - a2[1]), least=4)
    if dark2:
        r.poly(dark2, "$panel.shade", stroke="none")
    spine, cross = spar_lines(P, 0.9)
    r.poly(slim(*spine, 3.0), "$spar", stroke="none")
    r.poly(slim(*cross, 3.0), "$spar", stroke="none")
    g0, g1 = K(P, -P["w"] * 0.62, -P["L"] * 0.06), K(P, -P["w"] * 0.18, -P["L"] * 0.25)
    r.poly(slim(g0, g1, 3.4), "#ffffff", stroke="none")
    r.ellipse(*K(P, 0, 0), 3.2, 3.2, "$spar.shade", stroke="none")
    part(r, J, "prop")
    line = tail_line(P)
    r.poly(ribbon(even(line, 4, False), P["tw"], P["tw"] * 0.85), "$string", smooth=True)
    for k, ((x, y), (dx, dy)) in enumerate(bow_spots(P, line)):
        fill = "$panel" if k % 2 == 0 else "$sail"
        s = P["bow"]
        px, py = -dy, dx
        for side in (-1, 1):
            tip = (x + px * side * s * 1.35, y + py * side * s * 1.35)
            r.poly([(round(x + dx * 1.2, 2), round(y + dy * 1.2, 2)),
                    (round(tip[0] + dx * s * 0.6, 2), round(tip[1] + dy * s * 0.6, 2)),
                    (round(tip[0] - dx * s * 0.6, 2), round(tip[1] - dy * s * 0.6, 2)),
                    (round(x - dx * 1.2, 2), round(y - dy * 1.2, 2))], fill)
    part(r, J, "string")
    r.poly(ribbon(even(string_line(P), 4, False), P["sw"], P["sw"]), "$string", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"sail": "#e8443a", "panel": "#ffd23f", "spar": "#c98a4b", "string": "#e4e6ea", "line": "#5a1410"},
    "simple": {"sail": "#e8443a", "panel": "#ffd23f", "spar": "#c98a4b", "string": "#e4e6ea", "line": "#8e2a22"},
    "professional": {"sail": "#c94a3f", "panel": "#e2b843", "spar": "#975f3c", "string": "#7d848e",
                     "line": "#521e19"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f6e38"),
              "professional": ("#4e9a58", "#1f3e23")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft pillowy diamond with flat panels, round bows on a wavy tail",
        "simple": "crisp cut-card diamond with a straight-chord shade, triangle bows on a zigzag tail",
        "professional": "real-ratio diamond with thin wooden spars, a gloss streak and slim bowties on its tail"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Kite", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"sail": fill, "line": ink})
    dx, dy = r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_CM / P["L"]
    r.asset(size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1)})
    E = P["E"]
    r.wear("hand_r", "centre", fit="held", spot=(E[0] + dx + 1.5, E[1] + dy - P["sw"]))
    r.data["description"] = (
        f"{style.capitalize()} diamond kite flying on its string (string end on the ground line, where a hand "
        f"holds it): {LOOK[style]}; red sail with yellow panels, colour variants {', '.join(VARIANTS)}; float "
        "bobs it and sways the tail (prop). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "kite"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"kite-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
