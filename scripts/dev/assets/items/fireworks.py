#!/usr/bin/env python3
"""Fireworks in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the big golden burst, its centre the pivot) + burst_2 (a smaller red burst lower right,
  behind it) + prop (falling embers under the big burst: one row of sparks, a snow-preset emitter whose copies
  drift down and fade);
- ``PROPS``: proportions per style (reach, arm count, inner ratio, sparks);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (burst, launch).

    python scripts/dev/assets/items/fireworks.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/fireworks.py --style simple --save

States: ``burst`` = the rest drawing (both bursts open, embers falling); ``launch`` = both shells still rising: a
tapered trail (trail_1 / trail_2, drawn only in launch) from the ground up to a glowing head where each burst will
open, the bursts shut to a spark there (scale 0.08: launch -> burst grows them out); the embers' row is empty.
Drawn front (a burst is face-on, like the sun). Floating: no ground shadow (items row). Stage scale, not real size.
Rig coords: y down, lowest point on y 0, x 0 under the middle; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, fillet, ribbon, shade_split, soft  # noqa: E402

META = dict(id="fireworks", name="fireworks", emoji="1F386", group="activities", subgroup="event",
            tags=["fireworks", "firework", "celebration", "new year", "festival", "party", "night", "burst"],
            kind="prop", template="object_rigid", drawn="front", main="spark", tier=1,
            aliases=["firework", "firework burst"])

SKELETON = {"body": (None, 0, "body"), "burst_2": ("body", -1, None), "prop": ("body", 1, "prop")}

PROPS = {
    "rounded": {"c1": (-18, -100), "R1": 62, "n1": 9, "c2": (46, -44), "R2": 36, "n2": 8, "k": 0.45, "tip": 5,
                "core": 0.24, "dots": 5.0, "dot_out": 1.12, "er": 4.0, "ey": -22,
                "ex": [(-42, 0.0), (-18, 6.0), (6, 0.0)], "trail": (4, 10), "head": 8},
    "simple": {"c1": (-18, -100), "R1": 62, "n1": 16, "c2": (46, -44), "R2": 36, "n2": 12, "k": 0.38, "short": 0.68,
               "tip": 1.5, "core": 0.2, "dots": 5.0, "dot_out": 0.68, "dot_gap": 17, "er": 4.5, "ey": -20,
               "ex": [(-38, 0.0), (-18, 5.0), (2, 0.0)], "trail": (3, 8), "head": 7},
    "professional": {"c1": (-18, -100), "R1": 62, "n1": 12, "c2": (46, -44), "R2": 36, "n2": 10, "k": 0.2,
                     "tip": 0.8, "core": 0.14, "dots": 2.6, "dot_out": 1.12, "er": 2.4, "ey": -20,
                     "ex": [(-40, 0.0), (-26, 5.0), (-12, 0.0), (2, 5.0)], "trail": (1.6, 5), "head": 4.5},
}


def emit(P):
    """Embers: one row of sparks under the big burst drifting down a little (snow preset: slow, swaying, fading)."""
    return {"preset": "snow", "copies": 2, "distance": 4.0}


def joints(P):
    row = P["ey"] + max(dy for _x, dy in P["ex"]) / 2
    xs = [x for x, _dy in P["ex"]]
    return {"body": P["c1"], "burst_2": P["c2"], "prop": ((min(xs) + max(xs)) / 2, row)}


def part(r, J, pid, P):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=emit(P) if pid == "prop" else None)


def at(c, ang_deg, d):
    a = math.radians(ang_deg)
    return (c[0] + d * math.cos(a), c[1] + d * math.sin(a))


def star_pts(c, R, n, k, short=None, rot=-90.0):
    """n arm tips (every other one ``short`` x R when given) with notches at k x R between them."""
    out = []
    for i in range(2 * n):
        a = rot + 180.0 * i / n
        if i % 2:
            out.append(at(c, a, R * k))
        else:
            out.append(at(c, a, R * (short if short and (i // 2) % 2 else 1.0)))
    return out


def trail(r, base, top, w, head, fill, head_fill, smooth):
    """A rising shell: a tapered trail from the ground (thin) up to the shell head (wide), the head a round spark."""
    (x0, y0), (x1, y1) = base, top
    cen = [(x0 + (x1 - x0) * t - 6 * math.sin(math.pi * t), y0 + (y1 - y0) * t) for t in [i / 8 for i in range(9)]]
    r.poly(ribbon(cen, w[0], w[1]), fill, smooth=smooth)
    r.circle(x1, y1, head, head_fill)


def burst_rounded(r, c, R, n, P, fill, dots):
    r.poly(soft(star_pts(c, R, n, P["k"]), [P["tip"], 3] * n, count=10 * n), fill, smooth=True)
    r.circle(c[0], c[1], R * P["core"], "$core", stroke="none")
    if dots:
        for i in range(n):
            q = at(c, -90 + 360.0 * (i + 0.5) / n, R * P["dot_out"])
            r.circle(q[0], q[1], P["dots"], "$dot")


def draw_rounded(r, J, P):
    part(r, J, "body", P)
    burst_rounded(r, J["body"], P["R1"], P["n1"], P, "$spark", True)
    part(r, J, "burst_2", P)
    burst_rounded(r, J["burst_2"], P["R2"], P["n2"], P, "$burst", False)
    part(r, J, "prop", P)
    for x, dy in P["ex"]:
        r.circle(J["body"][0] + x + 18, P["ey"] + dy, P["er"], "$spark")


def diamond(c, s):
    return [(c[0], c[1] - s), (c[0] + s * 0.7, c[1]), (c[0], c[1] + s), (c[0] - s * 0.7, c[1])]


def burst_simple(r, c, R, n, P, fill, dots):
    pts = star_pts(c, R, n, P["k"], short=P["short"])
    outline = fillet(pts, [P["tip"], 0] * n, 3)
    r.poly(outline, fill)
    _lit, dark = shade_split(outline, (c[0] - R * 0.25, c[1] + R), (c[0] + R, c[1] - R * 0.25), least=6)
    for d in dark if dark and isinstance(dark[0], list) else [dark]:
        if d:
            r.poly(d, f"{fill}.shade", stroke="none")
    core = [at(c, 22.5 + 45 * i, R * P["core"]) for i in range(8)]
    r.poly(core, "$core", stroke="none")
    if dots:
        for i in range(n):
            if i % 2:
                q = at(c, -90 + 360.0 * i / n, R * P["dot_out"] + P["dot_gap"])
                r.poly(diamond(q, P["dots"]), "$dot")


def draw_simple(r, J, P):
    part(r, J, "body", P)
    burst_simple(r, J["body"], P["R1"], P["n1"], P, "$spark", True)
    part(r, J, "burst_2", P)
    burst_simple(r, J["burst_2"], P["R2"], P["n2"], P, "$burst", False)
    part(r, J, "prop", P)
    for x, dy in P["ex"]:
        r.poly(diamond((J["body"][0] + x + 18, P["ey"] + dy), P["er"]), "$spark")


def burst_pro(r, c, R, n, P, fill, dots, gloss):
    pts = star_pts(c, R, n, P["k"])
    r.poly(fillet(pts, [P["tip"], 0] * n, 3), fill)
    light = (-math.cos(math.radians(45)), -math.sin(math.radians(45)))
    m = len(pts)
    for i in range(m):
        a, b = pts[i], pts[(i + 1) % m]
        nx, ny = (b[1] - a[1]), -(b[0] - a[0])
        nl = math.hypot(nx, ny)
        if (nx * light[0] + ny * light[1]) / nl < -0.05:
            ins = [(c[0] + (x - c[0]) * 0.96, c[1] + (y - c[1]) * 0.96) for x, y in (a, b)]
            r.poly([c, *ins], f"{fill}.shade", stroke="none")
    r.circle(c[0], c[1], R * P["core"], "$core", stroke="none")
    if gloss:
        ang = -90 - 360.0 / n * round(n / 8)
        a0, a1 = at(c, ang, R * 0.3), at(c, ang, R * 0.6)
        ux, uy = a1[0] - a0[0], a1[1] - a0[1]
        ul = math.hypot(ux, uy)
        px, py = uy / ul, -ux / ul
        g = [(a0[0] + px * 0.4, a0[1] + py * 0.4), (a0[0] + ux * 0.5 + px * 1.3, a0[1] + uy * 0.5 + py * 1.3),
             a1, (a0[0] + ux * 0.5 - px * 0.4, a0[1] + uy * 0.5 - py * 0.4)]
        r.poly(g, "#ffffff", smooth=True, stroke="none")
    if dots:
        for i in range(n):
            q = at(c, -90 + 360.0 * (i + 0.5) / n, R * P["dot_out"])
            r.circle(q[0], q[1], P["dots"], "$dot")


def draw_professional(r, J, P):
    part(r, J, "body", P)
    burst_pro(r, J["body"], P["R1"], P["n1"], P, "$spark", True, True)
    part(r, J, "burst_2", P)
    burst_pro(r, J["burst_2"], P["R2"], P["n2"], P, "$burst", False, False)
    part(r, J, "prop", P)
    for x, dy in P["ex"]:
        r.circle(J["body"][0] + x + 18, P["ey"] + dy, P["er"], "$spark")


COLOURS = {
    "rounded": {"spark": "#ffd23f", "burst": "#e8443a", "dot": "#ff7a2e", "core": "#fff3dc", "trail": "#ff7a2e",
                "line": "#5a3a10"},
    "simple": {"spark": "#ffd23f", "burst": "#e8443a", "dot": "#ff9a2e", "core": "#fff3dc", "trail": "#ff9a2e",
               "line": "#94620f"},
    "professional": {"spark": "#e2b843", "burst": "#c94a3f", "dot": "#d9843a", "core": "#f8efdc",
                     "trail": "#d9843a", "line": "#5f4614"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
H_CM = 150
SHUT = 0.08


def _select(r, pid):
    for p in r.data["parts"]:
        if p["id"] == pid:
            r._cur = p
            return p
    raise KeyError(pid)


def build(style: str) -> Rig:
    """One style of fireworks: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Fireworks", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, _y1 = bounds(r.shapes())
    smooth = style == "rounded"
    for k, pid in enumerate(("body", "burst_2"), 1):
        jx, jy = _select(r, pid)["joint"]
        r.part(f"trail_{k}", [jx, jy], parent="body", z=-3)
        r.draw("launch")
        trail(r, (jx - 10, 0.0), (jx, jy), P["trail"], P["head"], "$trail", "$spark", smooth)
        r.draw()
    _select(r, "prop")["swaps"] = {"off": {"shapes": []}}
    r.asset(style=style, size_cm={"h": H_CM, "w": round(H_CM * (x1 - x0) / -y0)}, **META)
    r.view("front", {})
    shut = {"scale_x": SHUT, "scale_y": SHUT}
    r.state("burst", {"body": {"scale_x": 1, "scale_y": 1}, "burst_2": {"scale_x": 1, "scale_y": 1},
                      "trail_1": {"swap": "plain"}, "trail_2": {"swap": "plain"}, "prop": {"swap": "plain"}})
    r.state("launch", {"body": shut, "burst_2": shut, "trail_1": {"swap": "launch"}, "trail_2": {"swap": "launch"},
                       "prop": {"swap": "off"}})
    look = {"rounded": "puffy toy bursts with fat soft-tipped arms and round spark dots",
            "simple": "crisp cut-card bursts of long and short arms, a straight-chord shade, diamond sparks",
            "professional": "slim bevelled spark bursts with a pale hot core, spark dots and a gloss streak"}[style]
    r.data["description"] = (f"{style.capitalize()} fireworks, drawn front: a big golden burst (body, pivot at its "
                             f"centre) with a smaller red burst behind it lower right (burst_2) and a row of golden "
                             f"embers under it drifting down (snow-preset emitter, prop); states burst (rest) and "
                             f"launch (both shells still rising on tapered trails from the ground, the bursts shut to sparks at their "
                             f"heads, no embers; launch -> burst grows them out); "
                             f"floats (no ground shadow); stage scale, not real size: scale it in the scene; {look}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "fireworks"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"fireworks-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
