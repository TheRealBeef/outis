#!/usr/bin/env python3
"""Motorway in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets). A
ground strip for scenery: a section of three-lane carriageway seen from a raised side angle (lanes stacked
near to far), a grass verge along the near edge, a steel crash barrier along the far edge. Tiles end to end
along the ground; vehicles drive on its lane spots. No motion, no ground shadow (it is the ground).

- ``SKELETON``: body (root, on y 0: verge, asphalt, markings) + barrier (rail and posts on the far edge) + the
  drawing-less lane spots deck (near lane), lane_2, lane_3 (attach {"to": id, "part": "deck"}: wheels on the lane);
- ``PROPS``: proportions per style (verge, lane lines, rail, posts);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/motorway.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/motorway.py --style simple --save

Styles differ by shape language: rounded = one soft slab hull, chunky dashes, a pill rail on round-topped posts;
simple = a cut-card slab with small corners, block dashes, one straight-chord shade, a squared rail;
professional = a real-ratio slab with a concrete kerb face, thin lane and edge lines, a corrugated rail with a
gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, shade_split  # noqa: E402

META = dict(id="motorway", name="motorway", emoji="1F6E3 FE0F", group="travel_places",
            subgroup="transport-ground", kind="place", template="object_rigid",
            size_cm={"h": 450, "w": 1600}, drawn="side", main="road", tier=1,
            tags=["motorway", "highway", "freeway", "road", "carriageway", "lanes", "expressway", "ground strip",
                  "scenery", "ground"],
            aliases=["highway", "freeway", "expressway", "road", "interstate", "autobahn"])

SKELETON = {"body": (None, 0), "barrier": ("body", 1), "deck": ("body", 2), "lane_2": ("body", 2),
            "lane_3": ("body", 2)}

PROPS = {
    "rounded": {"hw": 130, "top": -58, "verge": 11, "lines": (-19, -32, -45, None), "lt": 6.5, "dash": (30, 22),
                "rail": (-74, 12), "post": (10, 44)},
    "simple": {"hw": 130, "top": -58, "verge": 10, "lines": (-17, -29, -41, -53), "lt": 6.8, "dash": (28, 22),
               "rail": (-81, 9), "post": (7, 44)},
    "professional": {"hw": 130, "top": -58, "verge": 8, "lines": (-15, -27, -39, -54), "lt": 3.4, "dash": (22, 20),
                     "rail": (-82, 10), "post": (5, 32)},
}


def joints(P):
    l0, l1, l2 = P["lines"][0], P["lines"][1], P["lines"][2]
    far = P["lines"][3] if P["lines"][3] is not None else P["top"] + 2
    return {"body": (0, 0), "barrier": (0, P["top"]), "deck": (0, round((l0 + l1) / 2, 1)),
            "lane_2": (0, round((l1 + l2) / 2, 1)), "lane_3": (0, round((l2 + far) / 2, 1))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def dashes(hw, y, t, dash, gap, inset=4, phase=0.0):
    """Lane dashes along y: (x0, x1) runs inside -hw + inset .. hw - inset (a run starts at the left end so the
    strip tiles: the pattern repeats every dash + gap)."""
    out, x = [], -hw + inset + phase
    while x < hw - inset:
        x1 = min(x + dash, hw - inset)
        if x1 - x > dash * 0.5:
            out.append((x, x1))
        x += dash + gap
    return out


def posts(hw, w, step):
    n = int((2 * hw - 16) // step)
    x0 = -step * n / 2
    return [x0 + k * step for k in range(n + 1)]


def draw_rounded(r, J, P):
    hw, top, verge = P["hw"], P["top"], P["verge"]
    part(r, J, "body")
    hull = even(fillet([(-hw, top), (hw, top), (hw, 0), (-hw, 0)], 10), 3)
    r.poly(hull, "$road", smooth=True)
    edge = clip([(-hw - 2, -verge), (hw + 2, -verge), (hw + 2, 2), (-hw - 2, 2)], hull)
    if edge:
        r.poly(edge, "$grass", stroke="none")
    lt = P["lt"]
    near, l1, l2, _far = P["lines"]
    r.rrect(-hw + 8, near - lt / 2, 2 * hw - 16, lt, lt / 2, "$paint", stroke="none")
    for y, ph in ((l1, 0.0), (l2, 26.0)):
        for x0, x1 in dashes(hw, y, lt, *P["dash"], inset=10, phase=ph):
            r.rrect(x0, y - lt / 2, x1 - x0, lt, lt / 2, "$paint", stroke="none")
    part(r, J, "barrier")
    ry, rh = P["rail"]
    pw, step = P["post"]
    for x in posts(hw, pw, step):
        r.rrect(x - pw / 2, ry + rh / 2, pw, top + 4 - (ry + rh / 2), pw / 2, "$metal.shade")
    r.rrect(-hw + 4, ry, 2 * hw - 8, rh, rh / 2, "$metal")
    for pid in ("deck", "lane_2", "lane_3"):
        part(r, J, pid)


def draw_simple(r, J, P):
    hw, top, verge = P["hw"], P["top"], P["verge"]
    part(r, J, "body")
    slab = fillet([(-hw, top), (hw, top), (hw, 0), (-hw, 0)], 3, n=2)
    r.poly(slab, "$road")
    _, dark = shade_split(slab, (50, 0.5), (hw + 0.5, -36), least=6)
    if dark:
        r.poly(dark, "$road.shade", stroke="none")
    gv = clip([(-hw - 2, -verge), (hw + 2, -verge), (hw + 2, 2), (-hw - 2, 2)], slab)
    r.poly(gv, "$grass", stroke="none")
    _, dk = shade_split(gv, (70, 1), (110, -verge - 1), least=6)
    if dk:
        r.poly(dk, "$grass.shade", stroke="none")
    lt = P["lt"]
    near, l1, l2, far = P["lines"]
    for y in (near, far):
        r.rect(-hw + 6, y - lt / 2, 2 * hw - 12, lt, "$paint", stroke="none")
    for y, ph in ((l1, 0.0), (l2, 25.0)):
        for x0, x1 in dashes(hw, y, lt, *P["dash"], inset=8, phase=ph):
            r.rect(x0, y - lt / 2, x1 - x0, lt, "$paint", stroke="none")
    part(r, J, "barrier")
    ry, rh = P["rail"]
    pw, step = P["post"]
    for x in posts(hw, pw, step):
        r.rect(x - pw / 2, ry + rh - 1, pw, top + 3 - (ry + rh - 1), "$metal.shade")
    rail = [(-hw + 4, ry), (hw - 4, ry), (hw - 4, ry + rh), (-hw + 4, ry + rh)]
    r.poly(fillet(rail, 1.5, n=2), "$metal")
    for pid in ("deck", "lane_2", "lane_3"):
        part(r, J, pid)


def draw_professional(r, J, P):
    hw, top, verge = P["hw"], P["top"], P["verge"]
    part(r, J, "body")
    r.poly([(-hw, top), (hw, top), (hw, -verge - 3.5), (-hw, -verge - 3.5)], "$road")
    r.poly([(-hw, -verge - 3.5), (hw, -verge - 3.5), (hw, -verge), (-hw, -verge)], "$kerb")
    r.poly([(-hw, -verge), (hw, -verge), (hw, 0), (-hw, 0)], "$grass")
    r.poly([(-hw + 0.8, -verge * 0.5), (hw - 0.8, -verge * 0.5), (hw - 0.8, -0.8), (-hw + 0.8, -0.8)],
           "$grass.shade", stroke="none")
    r.poly([(-hw + 0.8, top + 0.8), (hw - 0.8, top + 0.8), (hw - 0.8, top + 4), (-hw + 0.8, top + 4)],
           "$road.shade", stroke="none")
    lt = P["lt"]
    near, l1, l2, far = P["lines"]
    for y in (near, far):
        r.rect(-hw + 3, y - lt / 2, 2 * hw - 6, lt, "$paint", stroke="none")
    for y, ph in ((l1, 0.0), (l2, 21.0)):
        for x0, x1 in dashes(hw, y, lt, *P["dash"], inset=5, phase=ph):
            r.rect(x0, y - lt / 2, x1 - x0, lt, "$paint", stroke="none")
    part(r, J, "barrier")
    ry, rh = P["rail"]
    pw, step = P["post"]
    for x in posts(hw, pw, step):
        r.rect(x - pw / 2, ry + 1, pw, top + 2 - (ry + 1), "$post")
    rail = [(-hw + 3, ry), (hw - 3, ry), (hw - 3, ry + rh), (-hw + 3, ry + rh)]
    r.poly(fillet(rail, 1, n=2), "$metal")
    r.poly([(-hw + 3.6, ry + 4.4), (hw - 3.6, ry + 4.4), (hw - 3.6, ry + 7.8), (-hw + 3.6, ry + 7.8)],
           "$metal.shade", stroke="none")
    r.poly([(-hw + 10, ry + 0.8), (-hw + 100, ry + 0.8), (-hw + 96, ry + 4.1), (-hw + 12, ry + 4.1)],
           "$metal.light", stroke="none")
    for pid in ("deck", "lane_2", "lane_3"):
        part(r, J, pid)


COLOURS = {
    "rounded": {"road": "#5f6672", "paint": "#ffffff", "grass": "#5cc46a", "metal": "#b8c4d2", "line": "#22262c"},
    "simple": {"road": "#626a76", "paint": "#f6f8fb", "grass": "#5cc46a", "metal": "#b8c4d2", "line": "#3a3f47"},
    "professional": {"road": "#646a73", "paint": "#f4f6f8", "kerb": "#a9adb3", "grass": "#4e9a58",
                     "metal": "#c4cad1", "post": "#8f959d", "line": "#2a2d32"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft slate strip with chunky white dashes, a grass verge and a silver pill rail",
        "simple": "a cut-card strip with block dashes, solid edge lines, a grass verge, a straight-chord shade and a squared rail on posts",
        "professional": "a real-ratio asphalt strip with a concrete kerb and grass verge, thin lane and edge lines, a corrugated "
                        "steel rail with a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Motorway", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.view("side", {})
    r.data["description"] = (f"{style.capitalize()} motorway: {LOOK[style]}. A 16 m section of three-lane "
                             "carriageway seen from a raised side angle (lanes stacked near to far), a "
                             "grass verge on the near edge, a crash barrier on the far edge (part barrier). A ground "
                             "strip "
                             "for scenery: tile it end to end along the ground line; vehicles drive on the "
                             "drawing-less lane spots deck (near lane), lane_2, lane_3 (attach {\"to\": <id>, "
                             "\"part\": \"deck\"}). No motion, no ground shadow.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "motorway"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"motorway-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
