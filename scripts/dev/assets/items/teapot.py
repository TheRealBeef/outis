#!/usr/bin/env python3
"""Teapot in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: belly, foot, spout on the right, handle on the left) + lid (hinged at its
  back edge, over the belly) + prop (steam puffs over the spout tip: an emitter, rising copies loop);
- ``PROPS``: proportions per style (belly, foot, lid, knob, spout, handle);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (closed, open, pour).

    python scripts/dev/assets/items/teapot.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/teapot.py --style simple --save

States: ``closed`` = the rest drawing; ``open`` = the lid tipped up about its back edge; ``pour`` = the whole pot
tilted spout-down (the root turns, its y keeps the lowest point on y 0). Rig coords: y down, ground at y 0, x 0
under the belly centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import (Rig, chord_split, crescent, ellipse_points, even, ribbon, soft,  # noqa: E402
                        spline, _shape_pts, in_px)

META = dict(id="teapot", name="teapot", emoji="1FAD6", group="food_drink", subgroup="drink",
            tags=["teapot", "tea", "pot", "kettle", "brew", "hot", "drink", "kitchen"], kind="food",
            template="object_rigid", drawn="side", main="pot", tier=1, aliases=["tea pot", "pot of tea"])

SKELETON = {"body": (None, 0, "body"), "lid": ("body", 2, None), "prop": ("body", 4, "prop")}

PROPS = {
    "rounded": {"by": -52, "bw": 60, "bh": 44, "fw": 36, "fh": 12, "lw": 34, "ld": 17, "knob": 10,
                "spout": [(30, -38), (62, -46), (80, -66), (92, -90)], "sw": (30, 15),
                "hx": -74, "hy": -54, "hrx": 33, "hry": 34, "hg": 12, "gap": 12},
    "simple": {"by": -52, "bw": 58, "bh": 44, "fw": 36, "fh": 10, "lw": 29, "ld": 14, "knob": 8,
               "spout": [(30, -36), (70, -50), (90, -88)], "sw": (26, 13),
               "hx": -64, "hy": -54, "hrx": 27, "hry": 29, "hg": 11, "gap": 11},
    "professional": {"by": -50, "bw": 56, "bh": 42, "fw": 33, "fh": 8, "lw": 27, "ld": 12, "knob": 6.5,
                     "spout": [(32, -34), (60, -40), (74, -58), (90, -84)], "sw": (22, 9),
                     "hx": -62, "hy": -54, "hrx": 25, "hry": 28, "hg": 8, "gap": 6},
}
POUR = 32
OPEN = -38
STEAM_EMIT = {"preset": "steam", "copies": 3, "distance": 1.4}


def lid_y(P):
    """The lid's seat: where the lid rests on the belly's shoulder."""
    return P["by"] - P["bh"] * 0.86


def joints(P):
    tip = P["spout"][-1]
    return {"body": (0.0, P["by"]), "lid": (-P["lw"], lid_y(P)), "prop": (tip[0], tip[1] - P["gap"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=STEAM_EMIT if pid == "prop" else None)


def spout_line(P, per=6):
    return even(spline(P["spout"], per=per, closed=False), 4, closed=False)


def handle_ring(P, n=40):
    """The handle loop: outer and inner ellipse (a see-through hole); the belly covers its right half."""
    return (ellipse_points(P["hx"], P["hy"], P["hrx"], P["hry"], n),
            ellipse_points(P["hx"] + 2, P["hy"], P["hrx"] - P["hg"], P["hry"] - P["hg"], n))


def draw_rounded(r, J, P):
    by, bw, bh = P["by"], P["bw"], P["bh"]
    part(r, J, "body")
    out, hole = handle_ring(P)
    r.poly(out, "$pot", smooth=True, holes=[hole])
    r.poly(ribbon(spout_line(P), *P["sw"]), "$pot", smooth=True)
    r.poly(soft([[-P["fw"], -P["fh"]], [P["fw"], -P["fh"]], [P["fw"] + 3, 0], [-P["fw"] - 3, 0]], 5, 20),
           "$pot", smooth=True)
    r.ellipse(0, by, bw, bh, "$pot")
    r.poly(crescent(0, by, bw - 6, bh - 6, -20, 120, 13), "$pot.shade", smooth=True, stroke="none")
    r.poly(clip_band(ellipse_points(0, by, bw - 4, bh - 4, 72), by - 5, by + 7), "$band", stroke="none")
    opening(r, P, ellipse_points(0, lid_y(P) - 1, P["lw"] - 6, 3, 24))
    part(r, J, "lid")
    ly, lw = lid_y(P), P["lw"]
    dome = [(x, y) for x, y in ellipse_points(0, ly + 3, lw, P["ld"] + 3, 48) if y <= ly + 3.5]
    r.poly(even(soft(dome, 4, 24), 3), "$pot", smooth=True)
    r.circle(0, ly - P["ld"] - P["knob"] + 4, P["knob"], "$band")
    part(r, J, "prop")
    tx, ty = J["prop"]
    r.ellipse(tx - 3, ty - 5, 7, 5.6, "$steam", stroke="none")
    r.ellipse(tx + 5, ty - 13, 5.2, 4.2, "$steam", stroke="none")


def facets(cx, cy, rx, ry, n, rot=0.0):
    return [(round(cx + rx * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360 * i / n)), 2)) for i in range(n)]


def draw_simple(r, J, P):
    by, bw, bh = P["by"], P["bw"], P["bh"]
    part(r, J, "body")
    hx, hy, rx, ry, g = P["hx"], P["hy"], P["hrx"], P["hry"], P["hg"]
    outer = [(hx + 10, hy - ry), (hx - rx + 8, hy - ry), (hx - rx, hy - ry + 8), (hx - rx, hy + ry - 8),
             (hx - rx + 8, hy + ry), (hx + 10, hy + ry), (hx + rx, hy + ry), (hx + rx, hy - ry)]
    inner = [(hx + 12, hy - ry + g), (hx - rx + g + 4, hy - ry + g), (hx - rx + g, hy - ry + g + 4),
             (hx - rx + g, hy + ry - g - 4), (hx - rx + g + 4, hy + ry - g), (hx + 12, hy + ry - g)]
    r.poly(outer, "$pot", holes=[inner])
    r.poly(ribbon(P["spout"], *P["sw"]), "$pot")
    r.poly([[-P["fw"], -P["fh"] - 4], [P["fw"], -P["fh"] - 4], [P["fw"] + 3, 0], [-P["fw"] - 3, 0]], "$pot")
    belly = facets(0, by, bw, bh, 12, 15)
    r.poly(belly, "$pot")
    lit, dark = chord_split(belly, (-bw * 0.1, by + bh), (bw, by - bh * 0.35), least=6)
    if dark:
        r.poly(dark, "$pot.shade", stroke="none")
    band = clip_band(belly, by - 4, by + 8)
    blit, bdark = chord_split(band, (-bw * 0.1, by + bh), (bw, by - bh * 0.35), least=4)
    r.poly(blit or band, "$band", stroke="none")
    if bdark:
        r.poly(bdark, "$band.shade", stroke="none")
    opening(r, P, facets(0, lid_y(P) + 0.5, P["lw"] - 6, 3, 6))
    part(r, J, "lid")
    ly, lw, ld = lid_y(P), P["lw"], P["ld"]
    r.poly([[-lw, ly + 4], [-lw * 0.72, ly - ld * 0.7], [-lw * 0.3, ly - ld], [lw * 0.3, ly - ld],
            [lw * 0.72, ly - ld * 0.7], [lw, ly + 4]], "$pot")
    k = P["knob"]
    r.poly(facets(0, ly - ld - k + 3, k, k, 8, 22.5), "$band")
    part(r, J, "prop")
    tx, ty = J["prop"]
    r.poly(facets(tx - 3, ty - 5, 7, 5.6, 7), "$steam", stroke="none")
    r.poly(facets(tx + 5, ty - 13, 5.2, 4.4, 6), "$steam", stroke="none")


def clip_band(poly, y0, y1):
    from outis_anim import clip
    xs = [p[0] for p in poly]
    return clip(poly, [(min(xs) - 1, y0), (max(xs) + 1, y0), (max(xs) + 1, y1), (min(xs) - 1, y1)])


def draw_professional(r, J, P):
    by, bw, bh = P["by"], P["bw"], P["bh"]
    part(r, J, "body")
    out, hole = handle_ring(P)
    r.poly(out, "$pot", smooth=True, holes=[hole])
    r.poly(even(ribbon(spout_line(P), *P["sw"], tip=0), 3), "$pot", smooth=True)
    r.poly([[-P["fw"], -P["fh"] - 4], [P["fw"], -P["fh"] - 4], [P["fw"] + 2, -1.5], [P["fw"], 0],
            [-P["fw"], 0], [-P["fw"] - 2, -1.5]], "$pot")
    top = by - bh
    prof = [(top, bw * 0.42), (top + 8, bw * 0.7), (by - bh * 0.5, bw * 0.93), (by, bw), (by + bh * 0.5, bw * 0.92),
            (by + bh * 0.85, bw * 0.68), (by + bh, bw * 0.5)]
    belly = spline([(w, y) for y, w in prof] + [(-w, y) for y, w in reversed(prof)], per=5)
    r.poly(belly, "$pot")
    r.poly(crescent(0, by + 2, bw - 3, bh - 4, -15, 115, 12), "$pot.shade", stroke="none", smooth=True)
    band = clip_band(belly, by - 3, by + 6)
    r.poly(band, "$band", stroke="none")
    arc_o = [(x, y) for x, y in ellipse_points(0, by, bw - 9, bh - 9, 72) if x < -4 and y < by - 10]
    arc_o = sorted(arc_o, key=lambda q: q[1])
    r.poly(even(ribbon(arc_o[len(arc_o) // 3:], 6, 2, tip=2), 2), "$pot.light", smooth=True, stroke="none")
    opening(r, P, ellipse_points(0, lid_y(P) - 0.5, P["lw"] - 7, 3, 24))
    part(r, J, "lid")
    ly, lw, ld = lid_y(P), P["lw"], P["ld"]
    r.poly([[-lw - 2, ly + 3], [-lw - 2, ly - 1], [lw + 2, ly - 1], [lw + 2, ly + 3]], "$pot")
    dome = [(x, y) for x, y in ellipse_points(0, ly, lw - 3, ld, 48) if y <= ly + 0.1]
    r.poly(dome, "$pot")
    r.poly(crescent(0, ly, lw - 5, ld - 2, -80, -5, 4), "$pot.shade", stroke="none", smooth=True)
    k = P["knob"]
    r.poly([[-k * 0.5, ly - ld + 2], [-k * 0.55, ly - ld - 3], [k * 0.55, ly - ld - 3], [k * 0.5, ly - ld + 2]],
           "$band")
    r.ellipse(0, ly - ld - 3 - k * 0.7, k, k * 0.8, "$band")
    part(r, J, "prop")
    tx, ty = J["prop"]
    r.ellipse(tx - 3, ty - 4, 6, 4.8, "$steam", stroke="none")
    r.ellipse(tx + 4, ty - 11, 4.6, 3.8, "$steam", stroke="none")


def opening(r, P, pts):
    """The dark mouth under the lid (hidden by the closed lid, shows when it tips open)."""
    r.poly(pts, "$inside", stroke="none")


COLOURS = {
    "rounded": {"pot": "#3d8bff", "band": "#fff3dc", "steam": "#adb7c4", "inside": "#3a2a24", "line": "#143468"},
    "simple": {"pot": "#3d8bff", "band": "#fff3dc", "steam": "#adb7c4", "inside": "#3a2a24", "line": "#255399"},
    "professional": {"pot": "#3a7cc4", "band": "#f8efdc", "steam": "#b5beca", "inside": "#3a2a24", "line": "#1b3a5e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _rot(p, c, deg):
    a = math.radians(deg)
    x, y = p[0] - c[0], p[1] - c[1]
    return (c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a))


def pour_lift(r, J):
    """The root's y in the pour state: the tilted pot's lowest point back on y 0 (steam not counted)."""
    pts = [q for p in r.data["parts"] if p["id"] != "prop" for q in _shape_pts(p.get("shapes") or [])]
    return -max(_rot(q, J["body"], POUR)[1] for q in pts)


def build(style: str) -> Rig:
    """One style of the teapot: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Teapot", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    pts = [q for p in r.data["parts"] for q in _shape_pts(p.get("shapes") or [])]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    px = 7.5
    r.asset(style=style, size_cm={"h": round(-min(ys) / px, 1), "w": round((max(xs) - min(xs)) / px, 1)}, **META)
    r.view("side", {})
    lift = round(pour_lift(r, J), 2)
    r.state("closed", {"body": {"rotate": 0, "y": 0}, "lid": {"rotate": 0}})
    r.state("open", {"body": {"rotate": 0, "y": 0}, "lid": {"rotate": OPEN}})
    r.state("pour", {"body": {"rotate": POUR, "y": in_px(lift)}, "lid": {"rotate": 0}})
    r.wear("hand_r", "centre", spot=(P["hx"] - P["hrx"] + P["hg"] / 2 + 1, P["hy"]))
    look = {"rounded": "a chunky toy pot with a fat spout", "simple": "crisp cut-card facets",
            "professional": "clean clipart at real ratios, a slim S spout"}[style]
    r.data["description"] = (f"{style.capitalize()} blue teapot with a cream band and knob, side view, spout right, "
                             f"steam puffing from the spout; states closed, open (lid tipped up) and pour (tilted "
                             f"spout down); {look}. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "teapot"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"teapot-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
