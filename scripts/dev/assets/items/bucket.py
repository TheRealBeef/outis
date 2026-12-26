#!/usr/bin/env python3
"""Bucket in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the pail, seen a touch from above so the rim and the inside show) + handle
  (the wire bail, pivoting on the line between the two side ears) + ears (the lugs the bail hooks into, over the
  bail ends);
- ``PROPS``: proportions per style (height, rim / foot half widths, rim depth, bail reach and thickness);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (up, down).

    python scripts/dev/assets/items/bucket.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/bucket.py --style simple --save

States: ``up`` = the bail standing over the opening (the rest drawing); ``down`` = the bail folded forward onto
the front wall (scale_y about the ear line: it passes edge-on, a straight wire, on the way). Rig coords: y down,
ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="bucket", name="bucket", emoji="1FAA3", group="objects", subgroup="household",
            tags=["bucket", "pail", "water", "cleaning", "garden", "carry"], kind="object",
            template="object_rigid", size_cm={"h": 41, "w": 31}, drawn="side", main="pail", tier=1,
            aliases=["pail", "water bucket"])

SKELETON = {"body": (None, 0, "body"), "handle": ("body", 1, None), "ears": ("body", 2, None)}

PROPS = {
    "rounded": {"h": 98, "top": 64, "foot": 50, "ry": 14, "fy": 9, "bh": 82, "bt": 9, "ear": 8, "gw": 15},
    "simple": {"h": 104, "top": 60, "foot": 46, "ry": 12, "fy": 8, "bh": 72, "bt": 7, "ear": 7, "gw": 14},
    "professional": {"h": 108, "top": 59, "foot": 45, "ry": 11, "fy": 7, "bh": 78, "bt": 4.5, "ear": 5.5,
                     "gw": 13},
}
DOWN = 0.8


def ear_y(P):
    return -P["h"] + P["ry"] + 7


def joints(P):
    return {"body": (0.0, -P["h"] * 0.5), "handle": (0.0, ear_y(P)), "ears": (0.0, ear_y(P))}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def wall_x(P, y):
    """The wall's right side x at height y (straight taper from the base to the rim)."""
    t = (-y - P["fy"]) / (P["h"] - P["fy"])
    return P["foot"] + (P["top"] - P["foot"]) * t


def arc(cx, cy, rx, ry, a0, a1, n):
    return [[round(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * j / n)), 2),
             round(cy + ry * math.sin(math.radians(a0 + (a1 - a0) * j / n)), 2)] for j in range(n + 1)]


def hull_pts(P, n_top=16, n_bot=12):
    """The pail's silhouette: the rim's far (upper) half arc, the right wall, the base's near half arc, the left
    wall."""
    h, t, f, ry, fy = P["h"], P["top"], P["foot"], P["ry"], P["fy"]
    top = arc(0, -h, t, ry, 180, 360, n_top)
    bot = arc(0, -fy, f, fy, 0, 180, n_bot)
    return top + bot


def bail_pts(P, cx, cy, rx, ry, t, n):
    """A band arching over (cx, cy): outer half ellipse left -> right, the inner one back; the ends sink 3 px
    below the ear line into the ears."""
    out = [[cx - rx, cy + 3]] + arc(cx, cy, rx, ry, 180, 360, n) + [[cx + rx, cy + 3]]
    inn = [[cx + rx - t, cy + 3]] + arc(cx, cy, rx - t, ry - t, 360, 180, n) + [[cx - rx + t, cy + 3]]
    return out + inn


def even(pts, step):
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        k = max(1, int(math.dist(p, q) // step))
        out += [[round(p[0] + (q[0] - p[0]) * j / k, 2), round(p[1] + (q[1] - p[1]) * j / k, 2)] for j in range(k)]
    return out


def draw_rounded(r, J, P):
    h, t, ry = P["h"], P["top"], P["ry"]
    part(r, J, "body")
    r.poly(even(hull_pts(P), 6), "$pail", smooth=True)
    band = [[wall_x(P, -h + ry + 4) - 16, -h + ry + 4]]
    for j in range(9):
        y = -h + ry + 4 + (h - ry - 4 - P["fy"]) * j / 8
        band.append([round(wall_x(P, y) - 3, 2), round(y, 2)])
    band += [[P["foot"] * 0.62, -P["fy"] * 0.2 - 1], [wall_x(P, -h * 0.5) - 22, -h * 0.5]]
    r.poly(band, "$pail.shade", smooth=True, stroke="none")
    r.ellipse(0, -h + 1, t - 9, ry - 5, "$inside", stroke="none")
    part(r, J, "handle")
    ey = ear_y(P)
    r.poly(even(bail_pts(P, 0, ey, t + 3, P["bh"], P["bt"], 16), 6), "$metal", smooth=True)
    gy = ey - P["bh"] + P["bt"] / 2
    r.capsule([-P["gw"], gy], [P["gw"], gy], P["bt"] / 2 + 3, fill="$grip")
    part(r, J, "ears")
    for s in (-1, 1):
        r.circle(s * (t + 3 - P["bt"] / 2), ey, P["ear"], "$metal")


def draw_simple(r, J, P):
    h, t, f, ry, fy = P["h"], P["top"], P["foot"], P["ry"], P["fy"]
    part(r, J, "body")
    rim = [[-t, -h], [-t * 0.7, -h - ry], [t * 0.7, -h - ry], [t, -h]]
    base = [[f, -fy], [f * 0.55, 0], [-f * 0.55, 0], [-f, -fy]]
    wall = rim + base
    lit, dark = chord_split(wall, (f * 0.1, 0), (t, -h * 0.72), least=6)
    r.poly(wall, "$pail")
    if dark:
        r.poly([list(p) for p in dark], "$pail.shade", stroke="none")
    ins = [[-t + 7, -h + 1], [-t * 0.66, -h - ry + 4], [t * 0.66, -h - ry + 4], [t - 7, -h + 1],
           [t * 0.66, -h + ry - 3], [-t * 0.66, -h + ry - 3]]
    r.poly(ins, "$inside", stroke="none")
    part(r, J, "handle")
    ey, rx, bh, bt = ear_y(P), t + 3, P["bh"], P["bt"]
    oc = 0.42
    out = [[-rx, ey + 3], [-rx, ey - bh * (1 - oc)], [-rx * (1 - oc), ey - bh], [rx * (1 - oc), ey - bh],
           [rx, ey - bh * (1 - oc)], [rx, ey + 3]]
    ri, hi = rx - bt, bh - bt
    inn = [[ri, ey + 3], [ri, ey - hi * (1 - oc) + bt * 0.2], [ri * (1 - oc) + bt * 0.2, ey - hi],
           [-ri * (1 - oc) - bt * 0.2, ey - hi], [-ri, ey - hi * (1 - oc) + bt * 0.2], [-ri, ey + 3]]
    r.poly(out + inn, "$metal")
    gy, gw, gt = ey - bh + bt / 2, P["gw"], bt / 2 + 3
    r.poly([[-gw, gy - gt], [gw, gy - gt], [gw, gy + gt], [-gw, gy + gt]], "$grip")
    part(r, J, "ears")
    for s in (-1, 1):
        x, e = s * (rx - bt / 2), P["ear"]
        r.poly([[x - e, ey - e * 0.7], [x - e * 0.7, ey - e], [x + e * 0.7, ey - e], [x + e, ey - e * 0.7],
                [x + e, ey + e * 0.7], [x + e * 0.7, ey + e], [x - e * 0.7, ey + e], [x - e, ey + e * 0.7]], "$metal")


def draw_professional(r, J, P):
    h, t, f, ry, fy = P["h"], P["top"], P["foot"], P["ry"], P["fy"]
    part(r, J, "body")
    r.poly(even(hull_pts(P), 5), "$pail", smooth=True)
    sh = []
    for j in range(7):
        y = -h + 2 + (h - 2 - fy) * j / 6
        sh.append([round(wall_x(P, y), 2), round(y, 2)])
    sh += arc(0, -fy, f, fy, 0, 60, 4)[1:]
    xs = f * 0.5
    sh += [[xs, -fy * 0.2], [t * 0.52, -h + 2]]
    r.poly(sh, "$pail.shade", stroke="none")
    for k in (0.3, 0.62):
        y = -fy - (h - fy) * k
        w = wall_x(P, y) - 1.5
        dep = fy + (ry - fy) * k
        rib = arc(0, y, w, dep, 0, 180, 12) + arc(0, y + 3, w, dep, 180, 0, 12)
        r.poly(rib, "$pail.shade", smooth=True, stroke="none")
    gx = -wall_x(P, -h * 0.55) + 12
    r.poly([[gx - 2, -h + ry + 8], [gx + 5, -h + ry + 8], [gx + 4, -h * 0.42], [gx + 0.5, -h * 0.42]], "$pail.light",
           smooth=True, stroke="none")
    r.ellipse(0, -h, t, ry, "$pail")
    r.ellipse(0, -h + 1, t - 4, ry - 3, "$inside")
    r.poly(arc(0, -h + 1, t - 4, ry - 3, 180, 360, 12) + arc(0, -h + 6, t - 10, ry - 5, 360, 180, 12),
           "$inside.shade", smooth=True, stroke="none")
    part(r, J, "handle")
    ey, rx, bh, bt = ear_y(P), t + 2, P["bh"], P["bt"]
    r.poly(bail_pts(P, 0, ey, rx, bh, bt, 18), "$metal", smooth=True)
    gy, gw = ey - bh + bt / 2, P["gw"]
    r.capsule([-gw, gy], [gw, gy], bt / 2 + 2.6, fill="$grip")
    r.capsule([-gw + 3, gy - 2], [gw - 6, gy - 2], 1.5, fill="$grip.light", stroke="none")
    part(r, J, "ears")
    for s in (-1, 1):
        r.ellipse(s * (rx - bt / 2), ey, P["ear"], P["ear"] * 1.2, "$metal")


COLOURS = {
    "rounded": {"pail": "#3d8bff", "inside": "#1f5fc4", "metal": "#b8c4d2", "grip": "#5d636e", "line": "#143468"},
    "simple": {"pail": "#3d8bff", "inside": "#2563c8", "metal": "#b8c4d2", "grip": "#5d636e", "line": "#255399"},
    "professional": {"pail": "#3a7cc4", "inside": "#2c5f99", "metal": "#c4cad1", "grip": "#555a63",
                     "line": "#1b3a5e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the bucket: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bucket", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("up", {"handle": {"scale_y": 1}})
    r.state("down", {"handle": {"scale_y": -DOWN}})
    r.data["description"] = (f"{style.capitalize()} blue pail with a silver wire bail and a dark grip, side view "
                             "from a little above; states up (bail over the opening) and down (bail folded onto "
                             "the front wall).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "bucket"),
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
        sheet.save(os.path.join(a.out, f"bucket-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
