#!/usr/bin/env python3
"""Rocket in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the hull's middle: the white hull with its red nose cone and a
  porthole window) + fin_l / fin_r (the side fins, behind the hull, sweeping out and down past its base) + fin_mid
  (the front fin seen edge-on, in front) + nozzle (grey bell under the hull) + prop (std prop: the exhaust flame,
  pivot at the nozzle exit: flicker stretches it down; empty "off" drawing) + glow (the flame's halo, at rest and
  in "on");
- ``PROPS``: proportions per style (hull, nose, fins, nozzle, flame, window);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states on / off, grounded on the flame tip (it flies: items
  row shadow none, motion flicker).

    python scripts/dev/assets/items/rocket.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/rocket.py --style simple --save

Styles differ by shape language: rounded = a chunky bulging soft hull with a blunt round nose, plump rounded fins,
a soft shade band down the right, a plump teardrop flame; simple = straight-sided cut card: a faceted cone nose,
straight hull sides, trapezoid fins, an octagon porthole, one straight-chord shade, a faceted flame; professional =
a slim real-ratio hull with an ogive nose, swept thin fins, a hard shade strip on the right and a white gloss
streak on the left, thin colour edges between hull, nose and fins.

Rig coords: y down, x 0 on the rocket's axis; built with the hull base at y 0, then grounded on the flame tip.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, crescent, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="rocket", name="rocket", emoji="1F680", group="travel_places", subgroup="transport-air",
            tags=["rocket", "spaceship", "spacecraft", "space", "launch", "lift off", "flying", "vehicle"],
            kind="vehicle", template="object_rigid", drawn="side", main="hull", tier=1,
            aliases=["spaceship", "space rocket"])

SKELETON = {"body": (None, 0, "body"), "fin_l": ("body", -1, None), "fin_r": ("body", -1, None),
            "nozzle": ("body", -2, None), "prop": ("nozzle", -3, "prop"), "fin_mid": ("body", 1, None)}

PROPS = {
    "rounded": {"w": 27, "H": 116, "tn": 0.64, "fs": 19, "ft": 0.40, "fd": 14, "nz": 19, "nt": 0.5, "nb": 0.62,
                "fw": 15, "fh": 40, "wy": 0.47, "wr": 0.5, "mw": 5.5},
    "simple": {"w": 25, "H": 120, "tn": 0.62, "fs": 18, "ft": 0.38, "fd": 13, "nz": 17, "nt": 0.48, "nb": 0.62,
               "fw": 14, "fh": 40, "wy": 0.46, "wr": 0.48, "mw": 4.5},
    "professional": {"w": 19, "H": 134, "tn": 0.66, "fs": 15, "ft": 0.34, "fd": 12, "nz": 14, "nt": 0.5,
                     "nb": 0.66, "fw": 10, "fh": 38, "wy": 0.5, "wr": 0.5, "mw": 2.6},
}
REAL_CM = 3000.0


def joints(P):
    H, nz = P["H"], P["nz"]
    return {"body": (0, -H * 0.5), "fin_l": (-P["w"] * 0.8, -H * P["ft"] * 0.6),
            "fin_r": (P["w"] * 0.8, -H * P["ft"] * 0.6), "nozzle": (0, -2), "prop": (0, nz - 1),
            "fin_mid": (0, -H * 0.2), "glow": (0, nz + P["fh"] * 0.42)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def y_at(P, t):
    return -P["H"] * t


def hull_x(P, t, style):
    """Half width of the hull at height share t (0 base, 1 tip)."""
    w, tn = P["w"], P["tn"]
    if style == "rounded":
        if t <= tn:
            return w * (0.86 + 0.14 * math.sin(math.pi * min(1.0, t / (tn * 1.25))))
        s = (t - tn) / (1 - tn)
        x0 = w * (0.86 + 0.14 * math.sin(math.pi * tn / (tn * 1.25)))
        return x0 * max(0.0, 1 - s ** 2.2) ** 0.62
    if t <= tn:
        return w * (0.93 + 0.07 * math.sin(math.pi * min(1.0, t / (tn * 1.3))))
    s = (t - tn) / (1 - tn)
    x0 = w * (0.93 + 0.07 * math.sin(math.pi * tn / (tn * 1.3)))
    return x0 * max(0.0, 1 - s ** 1.7) ** 0.85


def hull_curve(P, style, n=40):
    """Closed hull outline (rounded / professional): up the right side to the tip and down the left."""
    right = [(round(hull_x(P, i / n, style), 2), round(y_at(P, i / n), 2)) for i in range(n)]
    tip = [(0.0, round(y_at(P, 1.0), 2))]
    left = [(-x, y) for x, y in reversed(right)]
    return right + tip + left


def simple_hull(P):
    """Simple: straight sides, a faceted cone nose (corner points)."""
    w, tn = P["w"], P["tn"]
    pts = [(w * 0.86, 0), (w, y_at(P, 0.3)), (w, y_at(P, tn)), (w * 0.74, y_at(P, tn + 0.15)),
           (w * 0.36, y_at(P, 0.93)), (0, y_at(P, 1.0))]
    left = [(-x, y) for x, y in reversed(pts[:-1])]
    return [(round(x, 2), round(y, 2)) for x, y in pts + left]


def window_above(P, t):
    """A convex window covering the hull above height share t."""
    y = y_at(P, t)
    return [(-200, y - 400), (200, y - 400), (200, y), (-200, y)]


def window_between(P, t0, t1):
    return [(-200, y_at(P, t1)), (200, y_at(P, t1)), (200, y_at(P, t0)), (-200, y_at(P, t0))]


def fin_pts(P, side):
    """Side fin corner points (side 1 = right): root top inside the hull, outer edge out and down, foot below the
    base, inner foot tucked over the nozzle."""
    w, H, fs, fd = P["w"], P["H"], P["fs"], P["fd"]
    pts = [(w * 0.6, -H * P["ft"]), (w + fs * 0.92, -H * 0.06), (w + fs, fd), (w * 0.34, fd * 0.55),
           (w * 0.4, -H * 0.05)]
    return [(round(x * side, 2), round(y, 2)) for x, y in pts]


def nozzle_pts(P):
    w, nz = P["w"], P["nz"]
    return [(-w * P["nt"], -6), (w * P["nt"], -6), (w * P["nb"], nz), (-w * P["nb"], nz)]


def flame_poly(cx, by, fw, fh, per=8):
    """flame_path sampled as points (so ground() can move it)."""
    tip = by + fh
    segs = [((cx, tip), (cx + fw * 0.45, tip - fh * 0.3), (cx + fw * 1.15, by + fh * 0.45), (cx + fw, by + fh * 0.12)),
            ((cx + fw, by + fh * 0.12), (cx + fw * 0.85, by - 2), (cx - fw * 0.85, by - 2), (cx - fw, by + fh * 0.12)),
            ((cx - fw, by + fh * 0.12), (cx - fw * 1.15, by + fh * 0.45), (cx - fw * 0.45, tip - fh * 0.3), (cx, tip))]
    out = []
    for a, b, c, d in segs:
        for i in range(per):
            t = i / per
            u = 1 - t
            out.append((round(u ** 3 * a[0] + 3 * u * u * t * b[0] + 3 * u * t * t * c[0] + t ** 3 * d[0], 2),
                        round(u ** 3 * a[1] + 3 * u * u * t * b[1] + 3 * u * t * t * c[1] + t ** 3 * d[1], 2)))
    return out


def facet_flame(cx, by, fw, fh):
    tip = by + fh
    return [(cx - fw * 0.85, by - 1), (cx + fw * 0.85, by - 1), (cx + fw, by + fh * 0.3),
            (cx + fw * 0.6, by + fh * 0.62), (cx, tip), (cx - fw * 0.6, by + fh * 0.62), (cx - fw, by + fh * 0.3)]


def right_band(P, style, t0, t1, inset, depth, n=16):
    """A shade strip hugging the hull's right edge from t0 to t1, ``depth`` px deep at its middle, tapering."""
    outer, inner = [], []
    for i in range(n + 1):
        t = t0 + (t1 - t0) * i / n
        x = hull_x(P, t, style) - inset
        k = depth * math.sin(math.pi * i / n) ** 0.6
        outer.append((round(x, 2), round(y_at(P, t), 2)))
        inner.append((round(x - k, 2), round(y_at(P, t), 2)))
    return outer + list(reversed(inner[1:-1]))


def draw_rounded(r, J, P):
    w = P["w"]
    part(r, J, "body")
    hull = soft(hull_curve(P, "rounded", 36), 6, count=56)
    r.poly(hull, "$hull", smooth=True)
    nose = clip(hull, window_above(P, P["tn"]))
    r.poly(nose, "$trim", stroke="none")
    r.poly(right_band(P, "rounded", 0.2, P["tn"] - 0.01, 4.5, 8), "$hull.shade", smooth=True, stroke="none")
    r.poly(right_band(P, "rounded", P["tn"] + 0.02, 0.9, 4.5, 6), "$trim.shade", smooth=True, stroke="none")
    cy, rw = y_at(P, P["wy"]), w * P["wr"]
    r.circle(-1, cy, rw, "$rim", stroke="none")
    r.circle(-1, cy, rw * 0.66, "$glass", stroke="none")
    r.poly(crescent(-1, cy, rw * 0.62, rw * 0.62, -10, 110, rw * 0.3), "$glass.shade", smooth=True, stroke="none")
    for side, pid in ((-1, "fin_l"), (1, "fin_r")):
        part(r, J, pid)
        r.poly(soft(fin_pts(P, side), [3, 6, 6, 5, 3], count=30), "$trim", smooth=True)
    part(r, J, "nozzle")
    r.poly(soft(nozzle_pts(P), [2, 2, 4, 4], count=22), "$nozzle", smooth=True)
    part(r, J, "prop")
    by = J["prop"][1]
    r.poly(even(flame_poly(0, by, P["fw"], P["fh"]), 3), "$flame", smooth=True)
    r.poly(even(flame_poly(0, by + 1, P["fw"] * 0.52, P["fh"] * 0.6), 3), "$flame_core", smooth=True, stroke="none")
    r.draw("off")
    r.draw()
    part(r, J, "fin_mid")
    m, H = P["mw"], P["H"]
    r.poly(soft([(-m * 0.7, -H * 0.3), (m * 0.7, -H * 0.3), (m, P["fd"] + 2), (-m, P["fd"] + 2)],
                [3, 3, 3, 3], count=24), "$trim", smooth=True)


def octagon(cx, cy, rad):
    return [(round(cx + rad * math.cos(math.pi / 8 + k * math.pi / 4), 2),
             round(cy + rad * math.sin(math.pi / 8 + k * math.pi / 4), 2)) for k in range(8)]


def draw_simple(r, J, P):
    w, H = P["w"], P["H"]
    part(r, J, "body")
    hull = fillet(simple_hull(P), [3, 2, 2, 2, 2, 1, 2, 2, 2, 2, 3], 4)
    r.poly(hull, "$hull")
    a, b = (w * 0.05, 4), (w * 0.62, -H * 1.02)
    body = clip(hull, window_between(P, -0.2, P["tn"]))
    lit, dark = shade_split(body, a, b, least=5)
    if dark:
        r.poly(dark, "$hull.shade", stroke="none")
    nose = clip(hull, window_above(P, P["tn"]))
    lit, dark = shade_split(nose, a, b, least=4)
    if lit:
        r.poly(lit, "$trim", stroke="none")
    if dark:
        r.poly(dark, "$trim.shade", stroke="none")
    cy, rw = y_at(P, P["wy"]), w * P["wr"]
    r.poly(octagon(-1, cy, rw), "$rim", stroke="none")
    g = octagon(-1, cy, rw * 0.66)
    lit, dark = shade_split(g, (-1 - rw, cy + rw), (-1 + rw, cy - rw), least=3)
    r.poly(lit or g, "$glass", stroke="none")
    if dark:
        r.poly(dark, "$glass.shade", stroke="none")
    for side, pid in ((-1, "fin_l"), (1, "fin_r")):
        part(r, J, pid)
        fin = fillet(fin_pts(P, side), [1, 2, 2, 2, 1], 4)
        r.poly(fin, "$trim")
        if side == 1:
            ox = w + P["fs"]
            _, dark = shade_split(fin, (w * 0.9, P["fd"] + 2), (ox + 2, -H * 0.2), least=4)
            if dark:
                r.poly(dark, "$trim.shade", stroke="none")
    part(r, J, "nozzle")
    noz = fillet(nozzle_pts(P), [1, 1, 2, 2], 4)
    r.poly(noz, "$nozzle")
    _, dark = shade_split(noz, (w * 0.12, P["nz"] + 2), (w * 0.4, -8), least=3)
    if dark:
        r.poly(dark, "$nozzle.shade", stroke="none")
    part(r, J, "prop")
    by = J["prop"][1]
    r.poly(facet_flame(0, by, P["fw"], P["fh"]), "$flame")
    r.poly(facet_flame(0, by + 1, P["fw"] * 0.5, P["fh"] * 0.58), "$flame_core", stroke="none")
    r.draw("off")
    r.draw()
    part(r, J, "fin_mid")
    m = P["mw"]
    r.poly(fillet([(-m * 0.7, -H * 0.3), (m * 0.7, -H * 0.3), (m, P["fd"] + 1), (-m, P["fd"] + 1)],
                  [1, 1, 1.5, 1.5], 4), "$trim")


def draw_professional(r, J, P):
    w, H = P["w"], P["H"]
    part(r, J, "body")
    hull = fillet(hull_curve(P, "professional", 44), 3, 4)
    r.poly(hull, "$hull")
    r.poly(right_band(P, "professional", 0.0, P["tn"], 2.2, 6.5, 20), "$hull.shade", stroke="none")
    nose = clip(hull, window_above(P, P["tn"]))
    r.poly(nose, "$trim")
    r.poly(right_band(P, "professional", P["tn"] + 0.01, 0.95, 1.6, 4.5, 14), "$trim.shade", stroke="none")
    cy, rw = y_at(P, P["wy"]), w * P["wr"]
    r.circle(-1, cy, rw, "$rim")
    r.circle(-1, cy, rw * 0.68, "$glass")
    r.poly(crescent(-1, cy, rw * 0.64, rw * 0.64, -20, 120, rw * 0.28), "$glass.shade", smooth=True, stroke="none")
    r.ellipse(-1 - rw * 0.25, cy - rw * 0.28, rw * 0.3, rw * 0.13, "#ffffff", rotate=-40, stroke="none")
    r.capsule([-w * 0.58, y_at(P, 0.22)], [-w * 0.6, y_at(P, 0.38)], 1.7, 1.4, "#ffffff", stroke="none")
    r.capsule([-w * 0.46, y_at(P, P["tn"] + 0.05)], [-w * 0.24, y_at(P, P["tn"] + 0.19)], 1.6, 1.3, "$trim.light",
              stroke="none")
    for side, pid in ((-1, "fin_l"), (1, "fin_r")):
        part(r, J, pid)
        fin = fillet(fin_pts(P, side), [1, 2, 1.5, 1.5, 1], 4)
        r.poly(fin, "$trim")
        if side == 1:
            _, dark = shade_split(fin, (w * 0.8, P["fd"] + 2), (w + P["fs"] * 0.6, -H * 0.3), least=3)
            if dark:
                r.poly(dark, "$trim.shade", stroke="none")
    part(r, J, "nozzle")
    noz = fillet(nozzle_pts(P), [1, 1, 1.5, 1.5], 4)
    r.poly(noz, "$nozzle")
    _, dark = shade_split(noz, (w * 0.2, P["nz"] + 2), (w * 0.32, -8), least=2)
    if dark:
        r.poly(dark, "$nozzle.shade", stroke="none")
    part(r, J, "prop")
    by = J["prop"][1]
    r.poly(flame_poly(0, by, P["fw"], P["fh"]), "$flame")
    r.poly(flame_poly(0, by + 1, P["fw"] * 0.5, P["fh"] * 0.58), "$flame_core", stroke="none")
    r.draw("off")
    r.draw()
    part(r, J, "fin_mid")
    m = P["mw"]
    r.poly(fillet([(-m * 0.6, -H * 0.28), (m * 0.6, -H * 0.28), (m, P["fd"] + 1), (-m, P["fd"] + 1)],
                  [0.8, 0.8, 1, 1], 4), "$trim")


COLOURS = {
    "rounded": {"hull": "#f3f5f9", "trim": "#e8443a", "rim": "#b8c4d2", "glass": "#5aa8ff", "nozzle": "#7a8290",
                "flame": "#ff7a2e", "flame_core": "#ffd23f", "line": "#28303c"},
    "simple": {"hull": "#eef1f5", "trim": "#e8443a", "rim": "#b8c4d2", "glass": "#62a9ff", "nozzle": "#7a8290",
               "flame": "#ff9a2e", "flame_core": "#ffd23f", "line": "#4a5566"},
    "professional": {"hull": "#eceff3", "trim": "#c94a3f", "rim": "#c4cad1", "glass": "#5b93cc",
                     "nozzle": "#6f7680", "flame": "#d9843a", "flame_core": "#f2c94c", "line": "#3a4250"},
}
GLOW = {"rounded": "#ffb347", "simple": "#ffb13a", "professional": "#f2b24c"}
GLOW_RAYS = {"rounded": 0, "simple": 0, "professional": 0}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky bulging soft hull with a blunt round nose and plump fins",
        "simple": "straight-sided hull with a faceted cone nose, trapezoid fins and an octagon porthole",
        "professional": "slim hull with an ogive nose, swept fins, a hard shade strip and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Rocket", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("on", {"prop": {"swap": "plain"}})
    r.state("off", {"prop": {"swap": "off"}})
    dx, dy = r.ground()
    gx, gy = J["glow"]
    r.glow((gx + dx, gy + dy), P["fw"] * 1.25, GLOW[style], states=("on",), rays=GLOW_RAYS[style],
           parent="nozzle", z=-5, rest=True)
    r.asset(ground=[0, 0])  # it flies: with the engines off ("off") it hangs where it was
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_CM / (P["H"] + P["nz"])
    r.asset(size_cm={"h": round((y1 - y0) * k), "w": round((x1 - x0) * k)})
    r.data["description"] = (
        f"{style.capitalize()} rocket flying upright, side view: a {LOOK[style]}; white hull, red nose cone "
        "and fins, a blue porthole, a grey nozzle and an orange exhaust flame (prop, pivot at the nozzle: "
        "flicker stretches it, the glow wavers). States on (flame, glow; also the rest look) / off (engines off, "
        "no flame). No ground shadow (it flies); grounded on the flame tip.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "rocket"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"rocket-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
