#!/usr/bin/env python3
"""Flashlight in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: barrel + flared head, one hull) + tail (end cap, another material) + switch (rubber
  push button on top) + bezel (metal head ring) + screen (the lens: off / on drawings) + prop (the light beam:
  drawn only in state on) + grip (drawing-less hand point on the barrel), the same in every style;
- ``PROPS``: proportions per style (barrel, head, lengths);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states off / on (+ glow) + the black colour variant.

    python scripts/dev/assets/items/flashlight.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/flashlight.py --style simple --save

Side view of a hand torch leaning 40 degrees like a long thin tool, the lens (working end) up on the right, the
tail cap on the ground at the lower left. Rounded = one soft chunky hull, a fat round bezel, flat with one soft
shade band underneath; simple = straight-sided barrel and flare with small corner cuts, a faceted bezel and lens,
one straight-chord shade; professional = real-ratio slim barrel, grip bands, thin colour edges, hard shade and a
white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the drawing's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, shade_split, soft  # noqa: E402

META = dict(id="flashlight", name="flashlight", emoji="1F526", group="objects", subgroup="light & video",
            tags=["flashlight", "torch", "light", "beam", "lamp", "search", "dark", "night", "holdable"],
            kind="object", template="object_rigid", drawn="side", main="case", tier=1,
            aliases=["torch", "electric torch", "hand torch"])
REAL_LENGTH_CM = 20.0
LEAN = 40.0

SKELETON = {"body": (None, 0, "body"), "prop": ("body", -6, "prop"), "tail": ("body", -1, None),
            "switch": ("body", -2, None), "grip": ("body", 0, None), "bezel": ("body", 1, None),
            "screen": ("bezel", 2, "screen")}

PROPS = {
    "rounded": {"tail": (0, 18, 21), "barrel": (8, 104, 18), "flare": 134, "head": (160, 31), "bezel": (12, 33),
                "lens": (8, 26), "switch": (66, 11, 8), "beam": (96, 66), "rad": 9},
    "simple": {"tail": (0, 16, 18), "barrel": (8, 108, 16), "flare": 136, "head": (164, 28), "bezel": (10, 30),
               "lens": (6, 23), "switch": (68, 10, 7), "beam": (96, 62), "cut": 3},
    "professional": {"tail": (0, 14, 13), "barrel": (6, 118, 12), "flare": 146, "head": (170, 21), "bezel": (8, 23),
                     "lens": (5.5, 18.5), "switch": (74, 8, 5), "beam": (100, 52), "cut": 2},
}
A = math.radians(LEAN)
D = (math.cos(A), -math.sin(A))
N = (math.sin(A), math.cos(A))


def at(u, v=0.0):
    """Axis frame -> rig px (before r.ground()): u along the torch from the tail end, v across (+ lower right)."""
    return (round(u * D[0] + v * N[0], 2), round(u * D[1] + v * N[1], 2))


def joints(P):
    b0, b1, _bw = P["barrel"]
    hu, _hw = P["head"]
    return {"body": at((b0 + b1) / 2), "tail": at(P["tail"][1]), "switch": at(P["switch"][0], -P["barrel"][2]),
            "grip": at(b0 + (b1 - b0) * 0.45), "bezel": at(hu), "screen": at(hu), "prop": at(hu),
            "lens": at(hu)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def profile(P):
    """Hull corner stations (u, half width) along one side, tail end -> head front."""
    b0, b1, bw = P["barrel"]
    hu, hw = P["head"]
    return [(b0, bw), (b1, bw), (P["flare"], hw), (hu + 2, hw)]


def hull_pts(P):
    side = profile(P)
    return [at(u, -w) for u, w in side] + [at(u, w) for u, w in reversed(side)]


def beam(r, P, inner_k, k_alpha):
    """The light cone in front of the lens (state on): two stroke-none layers, outer pale and wide, inner brighter."""
    hu, _hw = P["head"]
    _lr, lw = P["lens"]
    L, W = P["beam"]
    for kw, alpha in ((1.0, 0.28 * k_alpha), (inner_k, 0.42 * k_alpha)):
        pts = [at(hu + 2, -lw * 0.9), at(hu + L, -W * kw), at(hu + L * 1.04, 0), at(hu + L, W * kw),
               at(hu + 2, lw * 0.9)]
        r.poly(pts, "$beam", stroke="none", opacity=round(alpha, 2))


def draw_rounded(r, J, P):
    hu, hw = P["head"]
    b0, b1, bw = P["barrel"]
    part(r, J, "body")
    r.poly(soft(hull_pts(P), P["rad"], 30), "$case", smooth=True)
    band = [at(b0 + 6, bw - 11), at(b1, bw - 11), at(P["flare"], hw - 13), at(hu - 4, hw - 13), at(hu - 4, hw - 4),
            at(P["flare"], hw - 4), at(b1, bw - 4), at(b0 + 6, bw - 4)]
    r.poly(soft(band, 4, 26), "$case.shade", smooth=True, stroke="none")
    part(r, J, "prop")
    r.draw("on")
    beam(r, P, 0.6, 1.0)
    r.draw()
    t0, t1, tw = P["tail"]
    part(r, J, "tail")
    r.capsule(at(t0 + tw * 0.7), at(t1, 0), tw, fill="$metal")
    su, sl, sh = P["switch"]
    part(r, J, "switch")
    r.capsule(at(su - sl, -bw + 2), at(su + sl, -bw + 2), sh, fill="$rubber")
    part(r, J, "grip")
    br, bww = P["bezel"]
    part(r, J, "bezel")
    r.ellipse(*at(hu), br, bww, "$metal", rotate=-LEAN)
    lr, lw = P["lens"]
    part(r, J, "screen")
    for name, fill in ((None, "$lens_off"), ("on", "$lens_on")):
        r.draw(name)
        r.ellipse(*at(hu + 3), lr, lw, fill, rotate=-LEAN, stroke="none")
    r.draw()


def ell_facets(cu, ru, rv, n=10, a0=18.0):
    return [at(cu + ru * math.cos(math.radians(a0 + 360 * i / n)), rv * math.sin(math.radians(a0 + 360 * i / n)))
            for i in range(n)]


def cut_quad(u0, u1, v0, v1, c):
    """A straight-sided piece across the axis, corners cut by ``c``."""
    return [at(u0 + c, v0), at(u1 - c, v0), at(u1, v0 + c), at(u1, v1 - c), at(u1 - c, v1), at(u0 + c, v1),
            at(u0, v1 - c), at(u0, v0 + c)]


def draw_simple(r, J, P):
    hu, hw = P["head"]
    b0, b1, bw = P["barrel"]
    c = P["cut"]
    part(r, J, "body")
    side = profile(P)
    pts = [at(side[0][0] + c, -side[0][1])] + [at(u, -w) for u, w in side[1:]] + \
        [at(u, w) for u, w in reversed(side[1:])] + [at(side[0][0] + c, side[0][1]), at(side[0][0], side[0][1] - c),
                                                     at(side[0][0], -side[0][1] + c)]
    r.poly(pts, "$case")
    _, dark = shade_split(pts, at(b0 - 10, bw * 0.3), at(hu + 10, hw * 0.45), least=5)
    if dark:
        r.poly(dark, "$case.shade", stroke="none")
    part(r, J, "prop")
    r.draw("on")
    beam(r, P, 0.6, 1.0)
    r.draw()
    t0, t1, tw = P["tail"]
    part(r, J, "tail")
    tail = cut_quad(t0, t1, -tw, tw, c)
    r.poly(tail, "$metal")
    _, dark = shade_split(tail, at(t0 - 5, tw * 0.35), at(t1 + 5, tw * 0.35), least=4)
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")
    su, sl, sh = P["switch"]
    part(r, J, "switch")
    r.poly(cut_quad(su - sl, su + sl, -bw - sh, -bw + 3, 2), "$rubber")
    part(r, J, "grip")
    br, bww = P["bezel"]
    part(r, J, "bezel")
    bez = ell_facets(hu, br, bww)
    r.poly(bez, "$metal")
    _, dark = shade_split(bez, at(hu - br - 4, bww * 0.4), at(hu + br + 4, bww * 0.2), least=4)
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")
    lr, lw = P["lens"]
    part(r, J, "screen")
    lens = ell_facets(hu + 2, lr, lw)
    for name, fill in ((None, "$lens_off"), ("on", "$lens_on")):
        r.draw(name)
        r.poly(lens, fill, stroke="none")
        _, dark = shade_split(lens, at(hu - lr - 4, lw * 0.35), at(hu + lr + 4, lw * 0.15), least=4)
        if dark:
            r.poly(dark, f"{fill}.shade", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    hu, hw = P["head"]
    b0, b1, bw = P["barrel"]
    part(r, J, "body")
    side = profile(P)
    pts = [at(u, -w) for u, w in side] + [at(u, w) for u, w in reversed(side)]
    r.poly(soft(pts, 3, 60), "$case", smooth=True)
    shade = [at(b0 + 2, bw * 0.35), at(b1, bw * 0.35), at(P["flare"], hw * 0.4), at(hu, hw * 0.4),
             at(hu, hw - 1.2), at(P["flare"], hw - 1.2), at(b1, bw - 1.2), at(b0 + 2, bw - 1.2)]
    r.poly(shade, "$case.shade", stroke="none")
    for k in range(4):
        u = b0 + 28 + k * 14
        r.poly([at(u, -bw + 1), at(u + 4, -bw + 1), at(u + 4, bw - 1), at(u, bw - 1)], "$case.shade", stroke="none")
    r.capsule(at(P["flare"] - 6, -hw * 0.62), at(hu - 6, -hw * 0.72), 1.8, 1.6, fill="#ffffff",
              stroke="none")
    r.capsule(at(b0 + 8, -bw * 0.55), at(b0 + 24, -bw * 0.55), 1.4, fill="#ffffff", stroke="none")
    part(r, J, "prop")
    r.draw("on")
    beam(r, P, 0.55, 1.0)
    r.draw()
    t0, t1, tw = P["tail"]
    part(r, J, "tail")
    r.poly(soft([at(t0, -tw), at(t1, -tw), at(t1, tw), at(t0, tw)], 3, 24), "$metal", smooth=True)
    r.poly([at(t0 + 2, tw * 0.3), at(t1, tw * 0.3), at(t1, tw - 1), at(t0 + 2, tw - 1)], "$metal.shade",
           stroke="none")
    su, sl, sh = P["switch"]
    part(r, J, "switch")
    r.poly(soft([at(su - sl, -bw + 2), at(su - sl + 2, -bw - sh), at(su + sl - 2, -bw - sh), at(su + sl, -bw + 2)],
                2, 20), "$rubber", smooth=True)
    part(r, J, "grip")
    br, bww = P["bezel"]
    part(r, J, "bezel")
    r.ellipse(*at(hu), br, bww, "$metal", rotate=-LEAN)
    lr, lw = P["lens"]
    part(r, J, "screen")
    for name, fill in ((None, "$lens_off"), ("on", "$lens_on")):
        r.draw(name)
        r.ellipse(*at(hu + 2), lr, lw, fill, rotate=-LEAN, stroke="none")
        r.ellipse(*at(hu + 1, -lw * 0.45), 1.6, lw * 0.28, "#ffffff", rotate=-LEAN, stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"case": "#e8443a", "metal": "#b8c4d2", "rubber": "#555a63", "lens_off": "#dceaf6",
                "lens_on": "#fff3a6", "beam": "#ffd23f", "line": "#5a1410"},
    "simple": {"case": "#e8443a", "metal": "#b8c4d2", "rubber": "#555a63", "lens_off": "#dceaf6",
               "lens_on": "#fff3a6", "beam": "#ffd23f", "line": "#94261f"},
    "professional": {"case": "#c94a3f", "metal": "#c4cad1", "rubber": "#5a5f68", "lens_off": "#e3ecf3",
                     "lens_on": "#fbefb0", "beam": "#e2b843", "line": "#501d19"},
}
VARIANTS = {
    "black": {"rounded": {"case": "#5d6370", "line": "#22252b"},
              "simple": {"case": "#5d6370", "line": "#33363d"},
              "professional": {"case": "#585d66", "line": "#22252b"}},
}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_RAYS = {"rounded": 0, "simple": 0, "professional": 0}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft chunky hull, fat round bezel, flat with a soft shade band underneath",
        "simple": "straight-sided barrel and flare with cut corners, faceted bezel and lens, one chord shade",
        "professional": "slim real-ratio barrel with grip bands, metal bezel and tail cap, hard shade and a "
                        "gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Flashlight", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    dx, dy = r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    hu = P["head"][0]
    ppc = (hu + P["bezel"][0] - P["tail"][0]) / REAL_LENGTH_CM
    r.asset(size_cm={"h": round((y1 - y0) / ppc, 1), "w": round((x1 - x0) / ppc, 1)})
    r.state("off", {"screen": {"swap": "plain"}, "prop": {"swap": "plain"}})
    r.state("on", {"screen": {"swap": "on"}, "prop": {"swap": "on"}})
    lx, ly = J["lens"]
    lens_at = (round(lx + dx, 2), round(ly + dy, 2))
    r.glow(lens_at, P["lens"][1], GLOW[style], states=("on",), rays=GLOW_RAYS[style], parent="body", z=-5)
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    r.data["description"] = (
        f"{style.capitalize()} red hand flashlight (torch) leaning 40 degrees, lens up on the right, tail cap on "
        f"the ground: {LOOK[style]}; states off (pale lens, rest) and on (warm yellow lens, a pale yellow beam "
        "cone from the lens = the prop part, and a glow; flicker wavers it); colour variant black. Holdable: the "
        "drawing-less part 'grip' on the barrel is the hand point; attach it to a person with {\"to\": <person>, "
        "\"part\": \"hand_r\", \"point\": \"centre\"} (or a scene attaches the hand to the torch's 'grip').")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "flashlight"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"flashlight-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
