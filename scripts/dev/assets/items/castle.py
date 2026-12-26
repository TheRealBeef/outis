#!/usr/bin/env python3
"""Castle in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: curtain wall, two side towers with cone roofs, the keep with its cone and flag
  pole) + gate (the portcullis in the gate arch, its joint at the arch top: states closed / open) + prop (the
  pennant on the keep's pole, its joint at the hoist: sways), the same in every style;
- ``PROPS``: proportions per style (tower / wall / keep sizes, cone heights, merlons, gate, flag);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + gate states.

    python scripts/dev/assets/items/castle.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/castle.py --style simple --save

Large scenery (place-building): no root motion; the portcullis
raises (state open: folded up into the arch top); the pennant is the prop part (no own flutter clip yet).

Styles differ by shape language: rounded = soft rounded blobs (towers, wall, keep) with chunky merlons and soft
cones; simple = straight-sided cut-card blocks, square merlons, flat-sided cones, one hard straight-chord shade on
each block; professional = real ratios (slimmer towers, plinth course, arrow slits), shade on the far / right side,
lit streaks on the cones, an iron portcullis grid.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig  # noqa: E402

META = dict(id="castle", name="castle", emoji="1F3F0", group="travel_places", subgroup="place-building",
            tags=["castle", "fort", "fortress", "palace", "keep", "tower", "medieval", "building", "place"],
            kind="place", template="object_rigid", size_cm={"h": 2600, "w": 3000}, drawn="side", main="stone",
            tier=1, aliases=["fortress", "fort"])

SKELETON = {"body": (None, 0), "gate": ("body", 1), "prop": ("body", 2)}

PROPS = {
    "rounded": {"tx": 72, "tw": 18, "th": 94, "tc": 134, "wx": 56, "wh": 60, "md": 13, "mer": (29, 43), "kw": 19,
                "kh": 102, "kc": 140, "ov": 5, "gw": 16, "gh": 42, "pole": 162, "fl": (26, 16)},
    "simple": {"tx": 72, "tw": 17, "th": 96, "tc": 134, "wx": 56, "wh": 62, "md": 12, "mer": (29, 42), "kw": 19,
               "kh": 104, "kc": 140, "ov": 4, "gw": 15, "gh": 42, "pole": 160, "fl": (26, 15)},
    "professional": {"tx": 68, "tw": 15, "th": 104, "tc": 146, "wx": 56, "wh": 64, "md": 9, "mn": 6, "kw": 24,
                     "kh": 108, "kc": 150, "ov": 3, "gw": 14, "gh": 40, "pole": 168, "fl": (24, 13)},
}


def joints(P):
    return {"body": (0, 0), "gate": (0, -P["gh"]), "prop": (1.5, -P["pole"] + P["fl"][1] / 2 + 1)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="prop" if pid == "prop" else None, z=z)


def rpoly(r, pts, fill, rad=4.0, **kw):
    import _rounded
    return _rounded.rpoly(r, pts, fill, rad=rad, **kw)


def merlons(x0, x1, y, n, depth, share=0.55):
    """Top edge of a crenellated wall from x0 to x1 (left to right): n merlons rising depth above the crenel floor
    y (y up negative), the merlons ``share`` of the width; ends on merlons."""
    mw = (x1 - x0) * share / n
    cw = (x1 - x0 - n * mw) / (n - 1)
    pts, x = [], x0
    for i in range(n):
        pts += [[round(x, 2), y - depth], [round(x + mw, 2), y - depth]]
        x += mw
        if i < n - 1:
            pts += [[round(x, 2), y], [round(x + cw, 2), y]]
            x += cw
    return pts


def wall_top(x0, x1, y, depth, span):
    """Top edge of the curtain wall (rounded / simple): crenel floor y with one merlon (span, mirrored) each side."""
    a, b = span
    return [[x0, y], [-b, y], [-b, y - depth], [-a, y - depth], [-a, y], [a, y], [a, y - depth], [b, y - depth],
            [b, y], [x1, y]]


def arch(x0, x1, y_top, y_bot=0.0):
    """Round-headed arch path (gate, window) from y_bot up to its apex y_top."""
    rad = (x1 - x0) / 2
    sp = y_top + rad
    return f"M {x0} {y_bot} L {x0} {sp} A {rad} {rad} 0 0 1 {x1} {sp} L {x1} {y_bot} Z"


def cone(xc, half, base_y, apex_y):
    return [[xc - half, base_y], [xc, apex_y], [xc + half, base_y]]


def draw_rounded(r, J, P):
    tx, tw, th, tc, wx, wh, md = P["tx"], P["tw"], P["th"], P["tc"], P["wx"], P["wh"], P["md"]
    kw, kh, kc, ov, gw, gh = P["kw"], P["kh"], P["kc"], P["ov"], P["gw"], P["gh"]
    part(r, J, "body")
    r.rrect(-2.5, -P["pole"], 5, P["pole"] - kc + 8, 2.5, "$pole")
    rpoly(r, [[-kw, -wh + 10], [-kw, -kh], [kw, -kh], [kw, -wh + 10]], "$stone", rad=8)
    rpoly(r, cone(0, kw + ov, -kh + 4, -kc), "$roof", rad=6)
    rpoly(r, [[0, -kc + 6], [0, -kh + 2], [kw + ov - 4, -kh + 2]], "$roof.shade", rad=4, stroke="none")
    rpoly(r, [[-wx, 0], *wall_top(-wx, wx, -wh, md, P["mer"]), [wx, 0]], "$stone", rad=5)
    for s in (-1, 1):
        x = s * tx
        rpoly(r, [[x - tw, 0], [x - tw, -th], [x + tw, -th], [x + tw, 0]], "$stone", rad=9)
        rpoly(r, cone(x, tw + ov, -th + 6, -tc), "$roof", rad=6)
        rpoly(r, [[x, -tc + 6], [x, -th + 4], [x + tw + ov - 4, -th + 4]], "$roof.shade", rad=4, stroke="none")
        r.path(arch(x - 3.5, x + 3.5, -th + 22, -th + 40), "$dark", stroke="none")
    r.circle(0, -kh + 20, 7, "$dark", stroke="none")
    r.path(arch(-gw - 5, gw + 5, -gh - 5), "$stone.shade", stroke="none")
    r.path(arch(-gw, gw, -gh), "$dark", stroke="none")
    part(r, J, "gate")
    r.path(arch(-gw, gw, -gh), "$gate", stroke="none")
    for x in (-gw / 2, gw / 2):
        r.rrect(x - 1.75, -gh + 3, 3.5, gh - 3, 1.5, "$gate.shade", stroke="none")
    part(r, J, "prop")
    fl, fh = P["fl"]
    x0, y0 = 2, -P["pole"] + 1
    rpoly(r, [[x0, y0], [x0 + fl, y0 + fh * 0.5], [x0, y0 + fh]], "$flag", rad=4)


def draw_simple(r, J, P):
    tx, tw, th, tc, wx, wh, md = P["tx"], P["tw"], P["th"], P["tc"], P["wx"], P["wh"], P["md"]
    kw, kh, kc, ov, gw, gh = P["kw"], P["kh"], P["kc"], P["ov"], P["gw"], P["gh"]
    part(r, J, "body")
    r.rrect(-2.25, -P["pole"], 4.5, P["pole"] - kc + 6, 0.5, "$pole")
    rpoly(r, [[-kw, -wh + 10], [-kw, -kh], [kw, -kh], [kw, -wh + 10]], "$stone", rad=2)
    r.poly([[0, -wh + 2], [kw, -kh + 16], [kw, -wh + 2]], "$stone.shade", stroke="none")
    rpoly(r, cone(0, kw + ov, -kh + 3, -kc), "$roof", rad=1.5)
    r.poly([[0, -kc + 4], [0, -kh + 3], [kw + ov - 2, -kh + 3]], "$roof.shade", stroke="none")
    rpoly(r, [[-wx, 0], *wall_top(-wx, wx, -wh, md, P["mer"]), [wx, 0]], "$stone", rad=1.5)
    r.poly([[gw + 7, 0], [tx - tw, -wh * 0.6], [tx - tw, 0]], "$stone.shade", stroke="none")
    for s in (-1, 1):
        x = s * tx
        rpoly(r, [[x - tw, 0], [x - tw, -th], [x + tw, -th], [x + tw, 0]], "$stone", rad=2)
        r.poly([[x - tw * 0.4, 0], [x + tw, -th * 0.42], [x + tw, 0]], "$stone.shade", stroke="none")
        rpoly(r, cone(x, tw + ov, -th + 3, -tc), "$roof", rad=1.5)
        r.poly([[x, -tc + 4], [x, -th + 3], [x + tw + ov - 2, -th + 3]], "$roof.shade", stroke="none")
        r.rrect(x - 3, -th + 16, 6, 16, 1, "$dark", stroke="none")
    r.poly([[0, -kh + 12], [6, -kh + 16], [6, -kh + 28], [-6, -kh + 28], [-6, -kh + 16]], "$dark",
           stroke="none")
    r.poly([[-gw - 5, 0], [-gw - 5, -gh + 6], [0, -gh - 5], [gw + 5, -gh + 6], [gw + 5, 0]], "$stone.shade",
           stroke="none")
    gate = [[-gw, 0], [-gw, -gh + 9], [-gw * 0.55, -gh + 2], [0, -gh], [gw * 0.55, -gh + 2], [gw, -gh + 9], [gw, 0]]
    r.poly(gate, "$dark", stroke="none")
    part(r, J, "gate")
    r.poly(gate, "$gate", stroke="none")
    r.poly([[-gw * 0.1, 0], [gw, -gh * 0.55], [gw, 0]], "$gate.shade", stroke="none")
    for x in (-gw / 2, gw / 2):
        r.rrect(x - 2.5, -gh + 5, 5, gh - 5, 0, "$gate", stroke="none")
    part(r, J, "prop")
    fl, fh = P["fl"]
    x0, y0 = 2, -P["pole"] + 1
    rpoly(r, [[x0, y0], [x0 + fl, y0 + fh * 0.5], [x0, y0 + fh]], "$flag", rad=1.5)
    r.poly([[x0 + 1, y0 + fh * 0.62], [x0 + fl - 4, y0 + fh * 0.5 + 0.8], [x0 + 1, y0 + fh - 1.5]], "$flag.shade",
           stroke="none")


def draw_professional(r, J, P):
    tx, tw, th, tc, wx, wh, md = P["tx"], P["tw"], P["th"], P["tc"], P["wx"], P["wh"], P["md"]
    kw, kh, kc, ov, gw, gh = P["kw"], P["kh"], P["kc"], P["ov"], P["gw"], P["gh"]
    part(r, J, "body")
    r.rrect(-1.6, -P["pole"], 3.2, P["pole"] - kc + 6, 0.8, "$pole")
    r.poly([[-kw, -wh + 10], [-kw, -kh], [kw, -kh], [kw, -wh + 10]], "$stone")
    r.poly([[kw - 7, -kh], [kw, -kh], [kw, -wh + 10], [kw - 7, -wh + 10]], "$stone.shade", stroke="none")
    r.poly(cone(0, kw + ov, -kh + 2, -kc), "$roof")
    r.poly([[2, -kc + 6], [kw + ov - 2, -kh + 2], [6, -kh + 2]], "$roof.shade", stroke="none")
    r.poly([[-3, -kc + 10], [-kw + 3, -kh + 1], [-kw + 8, -kh + 1], [-2, -kc + 16]], "$roof.light", stroke="none")
    r.poly([[-wx, 0], *merlons(-wx, wx, -wh, P["mn"], md, 0.55), [wx, 0]], "$stone")
    r.poly([[-wx, -wh], [wx, -wh], [wx, -wh + 4], [-wx, -wh + 4]], "$stone.shade", stroke="none")
    for x in (-36, -20, 20, 36):
        r.rrect(x - 1.5, -wh + 14, 3, 12, 1, "$dark", stroke="none")
    for s in (-1, 1):
        x = s * tx
        r.rrect(x - tw, -th, 2 * tw, th, 0, "$stone")
        r.poly([[x + tw - 7, -th], [x + tw, -th], [x + tw, -6], [x + tw - 7, -6]], "$stone.shade", stroke="none")
        r.poly(cone(x, tw + ov, -th + 2, -tc), "$roof")
        r.poly([[x + 2, -tc + 6], [x + tw + ov - 2, -th + 2], [x + 6, -th + 2]], "$roof.shade", stroke="none")
        r.poly([[x - 3, -tc + 10], [x - tw + 2, -th + 1], [x - tw + 6, -th + 1], [x - 2, -tc + 16]], "$roof.light",
               stroke="none")
        r.path(arch(x - 2.5, x + 2.5, -th + 18, -th + 36), "$dark", stroke="none")
        r.path(arch(x - 2.5, x + 2.5, -th + 52, -th + 68), "$dark", stroke="none")
    r.rrect(-wx - 2, -7, 2 * wx + 4, 7, 0.5, "$plinth")
    for s in (-1, 1):
        r.rrect(s * tx - tw - 2, -7, 2 * tw + 4, 7, 0.5, "$plinth")
    r.path(arch(-5, 5, -kh + 16, -kh + 34), "$dark", stroke="none")
    r.path(arch(-gw - 4, gw + 4, -gh - 4, -7), "$plinth")
    r.path(arch(-gw, gw, -gh, -7), "$dark", stroke="none")
    part(r, J, "gate")
    r.path(arch(-gw, gw, -gh, -7), "$gate")
    r.poly([[gw - 6, -gh + gw * 0.4], [gw, -gh + gw], [gw, -7], [gw - 6, -7]], "$gate.shade", stroke="none")
    for x in (-gw * 0.5, 0, gw * 0.5):
        r.rrect(x - 1.2, -gh + 1.5, 2.4, gh - 8.5, 0, "$iron", stroke="none")
    for y in (-gh + 12, -gh + 22, -gh + 32):
        r.rrect(-gw + 1, y - 1.2, 2 * gw - 2, 2.4, 0, "$iron", stroke="none")
    part(r, J, "prop")
    fl, fh = P["fl"]
    x0, y0 = 1.6, -P["pole"] + 1
    r.poly([[x0, y0], [x0 + fl, y0 + fh * 0.5], [x0, y0 + fh]], "$flag")
    r.poly([[x0, y0 + fh * 0.62], [x0 + fl - 4, y0 + fh * 0.5 + 0.6], [x0, y0 + fh]], "$flag.shade",
           stroke="none")


COLOURS = {
    "rounded": {"stone": "#c3cad3", "roof": "#3d8bff", "flag": "#e8443a", "gate": "#c98a4b", "pole": "#7a5a3a",
                "dark": "#4a4f5a", "line": "#2f3640"},
    "simple": {"stone": "#b8c0ca", "roof": "#3d8bff", "flag": "#e8443a", "gate": "#c98a4b", "pole": "#7a5a3a",
               "dark": "#4a4f5a", "line": "#4d5560"},
    "professional": {"stone": "#bfbab0", "roof": "#3a7cc4", "flag": "#c94a3f", "gate": "#975f3c",
                     "plinth": "#9b9ea3", "pole": "#6b5a48", "iron": "#4d5058", "dark": "#3b3a3e",
                     "line": "#4d4a44"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Castle", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("closed", {"gate": {"scale_y": 1}})
    r.state("open", {"gate": {"scale_y": 0.14}})
    look = {"rounded": "soft rounded blobs, chunky merlons, soft cones",
            "simple": "straight-sided blocks, square merlons, flat cones, one hard shade facet per block",
            "professional": "clean clipart at real ratios, plinth course, arrow slits, iron portcullis grid"}[style]
    r.data["description"] = (f"{style.capitalize()} castle, front: grey stone curtain wall with merlons between two "
                             f"round towers with blue cone roofs, a taller keep with a cone and a red pennant on its "
                             f"pole (the pennant is the prop part), a gate arch with a portcullis (states closed / open); large "
                             f"scenery, no root motion; {look}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "castle"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"castle-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
