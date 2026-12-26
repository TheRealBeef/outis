#!/usr/bin/env python3
"""The whale in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/snake.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded overlapping blobs and pills, simple faceted blocks, professional a real-ratio
contour).

    python scripts/dev/assets/items/whale.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/whale.py --style simple --save  # check, and save when the self-check is clear

Fish template (side view only, facing right): hips (root, the rear body) -> head (the big front of the body);
tail_1 -> tail_2 -> tail_3 (the tail stock curving up to the flukes; the swim clip bends the chain); fin_top (the
small dorsal fin), fin_r (near flipper, over the body), fin_l (far flipper, behind, shade tone); eye_r; extra part
spout (no std): empty at rest, a water spout over the blowhole in state blow (state calm = as drawn).
No ground shadow (items row: shadow none; it lives in water). Rig coords face right, y down, ground at y 0.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent, even, fillet, ribbon  # noqa: E402

META = dict(id="whale", name="whale", emoji="1F40B", group="animals_nature", subgroup="animal-marine",
            tags=["whale", "animal", "marine", "sea", "ocean", "mammal", "swim", "spout"], kind="creature",
            template="fish", plan="finned", drawn="side", main="body", tier=1)

SKELETON = {
    "hips": (None, 0), "fin_l": ("hips", -6), "tail_1": ("hips", -2), "tail_2": ("tail_1", -3),
    "tail_3": ("tail_2", -4), "fin_top": ("hips", -1), "head": ("hips", 2), "spout": ("head", 1),
    "fin_r": ("hips", 6), "eye_r": ("head", 8),
}
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid == "spout" else pid, z=z)


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


def spout(r, at, draw_blow):
    """The water spout: empty at rest, drawn in its "blow" swap (state blow)."""
    part(r, "spout", at)
    r.draw("blow")
    draw_blow(r, *at)
    r.draw()


def states(r):
    r.state("calm", {"spout": {"swap": "plain"}})
    r.state("blow", {"spout": {"swap": "blow"}})


def smooth(r, pts, fill, step=3, **kw):
    return r.poly(even(pts, step), fill, smooth=True, **kw)


def draw_rounded(r):
    import _rounded as RD
    part(r, "fin_l", (44, -24)).ellipse(48, -13, 17, 9, "$body.shade", rotate=28)
    part(r, "hips", (-8, -46)).ellipse(-14, -46, 80, 40, "$body")
    r.ellipse(-12, -18, 46, 9, "$belly", **NONE)
    part(r, "tail_1", (-78, -48)).capsule((-70, -47), (-120, -60), 20, 13, "$body")
    part(r, "tail_2", (-116, -60)).capsule((-114, -59), (-142, -82), 13, 9.5, "$body")
    flukes = [(-139, -73), (-150, -80), (-168, -86), (-186, -94), (-190, -103), (-178, -106), (-160, -102),
              (-150, -98), (-146, -110), (-138, -124), (-128, -128), (-122, -120), (-126, -104), (-132, -88)]
    part(r, "tail_3", (-140, -82))
    smooth(r, fillet(flukes, 7), "$body", 3)
    part(r, "fin_top", (-48, -82))
    smooth(r, fillet([(-64, -78), (-66, -90), (-58, -98), (-50, -96), (-34, -82)], 5), "$body", 2.5)
    part(r, "head", (36, -48)).ellipse(50, -50, 54, 47, "$body")
    r.ellipse(56, -21, 36, 12, "$belly", **NONE)
    r.line([[101, -36], [78, -30], [52, -31]], "$line", 3.9)
    eye(r, (64, -49), lambda r_, x, y: r_.ellipse(x, y, 6.6, 8, "$eye", **NONE).circle(x + 2.2, y - 3, 3.8, "#ffffff",
                                                                                      **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 6.6))
    # near flipper: a soft oval paddle hanging down and back from the chest
    part(r, "fin_r", (30, -28)).ellipse(18, -15, 23, 11, "$body", rotate=32)
    spout(r, (40, -96), lambda r_, x, y: (
        r_.capsule((x, y + 2), (x, y - 24), 5, 6, "$spout"),
        r_.circle(x - 13, y - 30, 8, "$spout"), r_.circle(x + 13, y - 30, 8, "$spout"),
        r_.circle(x, y - 34, 9, "$spout")))
    return r


# ── simple: a faceted block body with a flat belly line, a blunt block head, tapered quads to sharp flukes ───

def draw_simple(r):
    import dog as D

    def shaded(pts, a, b):
        r.poly(pts, "$body")
        _, dark = chord_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, "$body.shade", **NONE)
    part(r, "fin_l", (44, -22)).poly([(36, -26), (54, -22), (64, -6), (58, -3), (40, -12)], "$body.shade")
    body = [(-92, -54), (-82, -72), (-56, -84), (-16, -88), (24, -88), (30, -8), (-20, -6), (-60, -12),
            (-84, -26), (-94, -40)]
    part(r, "hips", (-8, -46))
    shaded(body, (-110, -6), (40, -30))
    r.poly([(-60, -18), (20, -16), (20, -9), (-20, -8), (-56, -13)], "$belly", **NONE)
    part(r, "tail_1", (-82, -48)).poly([(-74, -64), (-124, -68), (-124, -50), (-74, -30)], "$body")
    part(r, "tail_2", (-120, -60)).poly([(-118, -70), (-140, -88), (-150, -80), (-124, -50)], "$body")
    part(r, "tail_3", (-144, -84)).poly(
        [(-140, -76), (-160, -84), (-192, -94), (-176, -104), (-154, -98), (-150, -114), (-130, -130), (-128, -112),
         (-134, -92)], "$body")
    part(r, "fin_top", (-48, -84)).poly([(-66, -80), (-62, -96), (-52, -100), (-32, -82)], "$body")
    head = [(10, -88), (52, -94), (84, -88), (102, -70), (106, -44), (100, -22), (84, -8), (44, -3), (10, -6)]
    part(r, "head", (36, -48))
    shaded(head, (30, 2), (110, -60))
    r.poly([(22, -20), (98, -26), (90, -12), (60, -6), (24, -9)], "$belly", **NONE)
    r.line([[103, -36], [78, -30], [52, -31]], "$line", 3.9)
    eye(r, (66, -48), lambda r_, x, y: D._eye_plain(r_, x, y, 92), lambda r_, x, y: D._blink(2.9)(r_, x, y, 92))
    part(r, "fin_r", (30, -28)).poly([(38, -32), (24, -36), (-6, -6), (2, -1), (14, -6)], "$body")
    spout(r, (42, -98), lambda r_, x, y: (
        r_.poly([(x - 5, y + 2), (x - 5, y - 22), (x - 18, y - 30), (x - 14, y - 40), (x, y - 32), (x + 14, y - 40),
                 (x + 18, y - 30), (x + 5, y - 22), (x + 5, y + 2)], "$spout")))
    return r


# ── professional: a long real whale (blue / humpback-like): slim tapering body, long head with the throat ───

def draw_professional(r):
    import dog as D
    part(r, "fin_l", (58, -18))
    smooth(r, [(52, -22), (66, -18), (78, -6), (84, 0), (76, -1), (58, -10)], "$body.shade", 2.5)
    hips = [(-130, -38), (-100, -50), (-60, -62), (-10, -70), (40, -72), (60, -70), (62, -8), (30, -5),
            (-20, -8), (-70, -18), (-110, -28), (-132, -32)]
    part(r, "hips", (-20, -38))
    smooth(r, hips, "$body", 3)
    r.poly(even([(-120, -30), (-70, -20), (-20, -10), (40, -7), (40, -14), (-20, -16), (-70, -24),
                 (-118, -33)], 3), "$body.shade", smooth=True, **NONE)
    r.poly(even([(-90, -51), (-50, -62), (-10, -66), (-12, -63), (-50, -58), (-88, -48)], 2.5), "$body.light",
           smooth=True, **NONE)
    part(r, "tail_1", (-124, -36))
    smooth(r, ribbon(even([(-116, -36), (-150, -42), (-178, -52)], 3, False), 24, 13), "$body", 2.5)
    part(r, "tail_2", (-172, -50))
    smooth(r, ribbon(even([(-170, -50), (-190, -62), (-204, -80)], 3, False), 14, 8), "$body", 2)
    part(r, "tail_3", (-202, -78))
    smooth(r, [(-198, -74), (-212, -76), (-232, -82), (-252, -88), (-264, -94), (-248, -97), (-228, -93),
               (-240, -101), (-254, -111), (-236, -107), (-218, -97), (-206, -87), (-200, -80)], "$body", 2)
    r.poly(even([(-224, -97), (-238, -104), (-247, -107), (-236, -101)], 1.5), "$body.shade", smooth=True, **NONE)
    part(r, "fin_top", (-84, -54))
    smooth(r, [(-94, -50), (-90, -56), (-84, -62), (-79, -63), (-78, -58), (-72, -52)], "$body", 1.5)
    head = [(-6, -62), (12, -70), (30, -73), (70, -72), (104, -64), (132, -52), (146, -42), (148, -34), (140, -26), (114, -14),
            (80, -6), (40, -3), (10, -5), (-6, -14)]
    part(r, "head", (40, -40))
    smooth(r, head, "$body", 3)
    throat = [(30, -16), (70, -18), (110, -24), (140, -30), (132, -23), (110, -14), (80, -7), (42, -5), (30, -8)]
    smooth(r, throat, "$belly", 2.5)
    for k, (y0, y1) in enumerate(((-11, -18), (-8, -14), (-6, -10))):
        r.poly(even([(44, y0), (126 - k * 14, y1 - 6 + k * 2), (124 - k * 14, y1 - 4.6 + k * 2),
                     (44, y0 + 1.4)], 2), "$body.shade", smooth=True, **NONE)
    r.poly(even([(60, -66), (96, -62), (110, -56), (96, -58), (62, -63)], 2), "$body.light", smooth=True, **NONE)
    r.line([[147, -35], [120, -31], [92, -33]], "$line", 1.6)
    eye(r, (98, -40), lambda r_, x, y: D._eye_oval(r_, x, y, 74), lambda r_, x, y: D._blink(1.8)(r_, x, y, 52))
    part(r, "fin_r", (44, -22))
    smooth(r, [(50, -26), (40, -26), (24, -16), (6, -4), (0, 0), (8, 0), (26, -6), (48, -14)], "$body", 2)
    r.poly(even([(46, -20), (28, -12), (10, -3), (14, -3), (30, -9), (46, -16)], 1.5), "$body.shade",
           smooth=True, **NONE)
    spout(r, (62, -72), lambda r_, x, y: (
        r_.poly(even([(x - 3, y + 1), (x - 4, y - 16), (x - 14, y - 26), (x - 12, y - 32), (x - 2, y - 24),
                      (x + 8, y - 34), (x + 14, y - 30), (x + 4, y - 18), (x + 3, y + 1)], 2), "$spout",
                smooth=True)))
    return r


COLOURS = {
    "rounded": {"body": "#4a74d0", "belly": "#fff3dc", "spout": "#bfe3ff", "eye": "#2b2118", "line": "#162b5c"},
    "simple": {"body": "#5079cc", "belly": "#fff3dc", "spout": "#bfe3ff", "eye": "#2b2118", "line": "#2a4680"},
    "professional": {"body": "#4f74a0", "belly": "#ece6da", "spout": "#d6ebf8", "eye": "#262b33",
                     "line": "#1f2e40"},
}
VARIANTS = {
    "rounded": {"grey": {"body": "#9aa3ad", "line": "#33383e"}},
    "simple": {"grey": {"body": "#9aa3ad", "line": "#565d66"}},
    "professional": {"grey": {"body": "#7d8591", "line": "#30343a"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 450, "w": 1050, "d": 350}, "simple": {"h": 450, "w": 1000, "d": 350},
        "professional": {"h": 450, "w": 1650, "d": 300}}


BULK = {"rounded": 1.3, "simple": 1.3, "professional": 1.45}


def _stretch_y(data, k):
    """Every drawing, joint and view pivot of the rig scaled by k in y (about the ground line y 0)."""
    def sh(d):
        for x in d.get("shapes") or []:
            if x.get("points"):
                x["points"] = [[q[0], round(q[1] * k, 2)] for q in x["points"]]
            for key in ("a", "b"):
                if x.get(key):
                    x[key] = [x[key][0], round(x[key][1] * k, 2)]
            if "cy" in x:
                x["cy"] = round(x["cy"] * k, 2)
            if x.get("shape") == "ellipse" and not x.get("rotate"):
                x["ry"] = round(x["ry"] * k, 2)
    for p in data["parts"]:
        p["joint"] = [p["joint"][0], round(p["joint"][1] * k, 2)]
        sh(p)
        for sw in (p.get("swaps") or {}).values():
            sh(sw)


def _build_body(style: str) -> Rig:
    r = Rig("Whale", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm={**SIZE[style], "h": round(SIZE[style]["h"] * BULK[style])}, **META)
    r = DRAW[style](r)
    _stretch_y(r.data, BULK[style])
    r.ground(centre=False)
    states(r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} blue whale, side view facing right, flukes raised; swims by "
                             "bending the tail chain, flippers paddle, spouts (states calm / blow), blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "whale"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"whale-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
