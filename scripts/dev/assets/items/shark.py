#!/usr/bin/env python3
"""The shark in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r, J) + build(style), as
items/snake.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded overlapping egg / ball / pill blobs, simple faceted cut-card blocks,
professional a real fusiform contour).

    python scripts/dev/assets/items/shark.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/shark.py --style simple --save  # check, and save when the self-check is clear

Fish template (side view only, facing right): hips (root, the trunk) -> head (snout, gills, eye, mouth); hips ->
tail_1 (rear body, second dorsal + anal fin) -> tail_2 (the narrow tail stock) -> tail_3 (the tall crescent
caudal fin, upper lobe longer); fin_top (first dorsal, the signature), fin_r (near pectoral), fin_l (far
pectoral, shade). Every chain piece lies behind the one before, so a swim bend never shows a seam. Swims by the
built-in swim clip (gait swim); no ground shadow (water: items row). Mouth line under the snout (the face kit
opens it). Rig coords face right, y down, lowest point (the near pectoral tip) on y 0, x 0 under the trunk.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="shark", name="shark", emoji="1F988", group="animals_nature", subgroup="animal-marine",
            tags=["shark", "animal", "fish", "marine", "sea", "ocean", "fin", "predator", "swim"], kind="creature",
            template="fish", plan="finned", drawn="side", main="body", tier=1)

SKELETON = {
    "hips": (None, 0), "head": ("hips", 1), "tail_1": ("hips", -1), "tail_2": ("tail_1", -2),
    "tail_3": ("tail_2", -3), "fin_top": ("hips", -1), "fin_r": ("hips", -0.5), "fin_l": ("hips", -4),
    "eye_r": ("head", 8),
}
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z)


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


# ── rounded: a squeezy toy shark: egg trunk, a big ball head with a snout blob, pill tail stock, soft fins ───

def draw_rounded(r):
    import _rounded as RD
    sm = {"smooth": True}
    part(r, "fin_l", (14, -30)).poly(even([[6, -36], [24, -34], [16, -20], [2, -8], [-6, -12], [-2, -26]], 3),
                                     "$body.shade", **sm)
    part(r, "tail_3", (-112, -50)).poly(even([[-100, -58], [-118, -66], [-140, -96], [-152, -100], [-150, -88],
                                               [-140, -56], [-146, -22], [-140, -12], [-130, -20], [-114, -38],
                                               [-100, -44]], 3), "$body", **sm)
    part(r, "tail_2", (-84, -50)).capsule((-82, -50), (-114, -51), 13, 9, "$body")
    part(r, "tail_1", (-44, -50)).capsule((-40, -50), (-84, -50), 26, 13, "$body")
    r.poly(even([[-70, -34], [-66, -22], [-80, -26], [-84, -34]], 2), "$body", **sm)
    part(r, "fin_top", (-4, -74)).poly(even([[-30, -64], [-24, -86], [-14, -106], [-6, -108], [6, -92],
                                             [24, -66]], 3), "$body", **sm)
    part(r, "fin_r", (26, -30)).poly(even([[18, -40], [40, -38], [30, -18], [10, 0], [2, -2], [8, -24]], 3),
                                     "$body", **sm)
    part(r, "hips", (0, -50)).ellipse(2, -50, 62, 32, "$body")
    r.ellipse(14, -32, 40, 9, "$belly", **NONE)
    part(r, "head", (48, -50)).ellipse(66, -52, 32, 30, "$body")
    r.ellipse(96, -52, 22, 19, "$body")
    r.poly(even([[38, -36], [72, -32], [94, -38], [104, -44], [96, -36], [74, -29], [40, -27]], 2), "$belly",
           **sm, **NONE)
    r.capsule((46, -60), (42, -44), 3.6, 3.6, "$body.shade", **NONE)
    r.capsule((36, -60), (32, -44), 3.6, 3.6, "$body.shade", **NONE)
    r.line([[110, -42], [96, -38], [82, -40]], "$line", 3.6)
    eye(r, (82, -60), lambda r_, x, y: r_.ellipse(x, y, 5.2, 6.4, "$eye", **NONE).circle(x + 1.8, y - 2.4, 3.4,
                                                                                         "#ffffff", **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 5.2))
    return r


# ── simple: cut-card blocks: a faceted trunk with a flat back and belly line, a wedge snout, sharp fins ───

def draw_simple(r):
    import dog as D

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, f"{fill}.shade", **NONE)

    part(r, "fin_l", (12, -28)).poly([[4, -34], [22, -32], [-6, -8], [-10, -12]], "$body.shade")
    part(r, "tail_3", (-116, -48)).poly([[-104, -58], [-124, -62], [-158, -102], [-150, -64], [-150, -36],
                                         [-146, -12], [-120, -36], [-104, -42]], "$body")
    part(r, "tail_2", (-86, -48)).poly([[-80, -60], [-100, -56], [-120, -54], [-124, -48], [-120, -42],
                                        [-100, -40], [-80, -36]], "$body")
    part(r, "tail_1", (-40, -48))
    shaded([[-34, -78], [-60, -68], [-88, -60], [-94, -50], [-88, -38], [-60, -28], [-34, -24]],
           (-60, -24), (-30, -40))
    r.poly([[-62, -30], [-66, -16], [-78, -32]], "$body")
    part(r, "fin_top", (-4, -76)).poly([[-30, -70], [-20, -90], [-12, -110], [-6, -108], [24, -72]], "$body")
    part(r, "fin_r", (24, -28)).poly([[14, -36], [40, -34], [6, 0], [0, -2]], "$body")
    part(r, "hips", (0, -50))
    trunk = [[-40, -76], [-10, -80], [30, -78], [50, -74], [50, -24], [30, -20], [-10, -20], [-40, -22]]
    shaded(trunk, (-40, -16), (60, -46))
    r.poly([[-30, -32], [10, -36], [50, -38], [50, -26], [30, -24], [-10, -24], [-30, -26]], "$belly", **NONE)
    part(r, "head", (46, -50))
    head = [[40, -76], [72, -74], [100, -66], [116, -56], [122, -48], [116, -42], [96, -34], [70, -26], [40, -24]]
    shaded(head, (60, -14), (128, -50))
    r.poly([[38, -38], [72, -38], [98, -42], [108, -44], [94, -36], [70, -29], [38, -27]], "$belly", **NONE)
    for gx in (48, 60):
        r.poly([[gx, -62], [gx + 7, -62], [gx + 5, -44], [gx - 2, -44]], "$body.shade", **NONE)
    r.line([[114, -44], [100, -40], [84, -40]], "$line", 3.6)
    eye(r, (88, -60), lambda r_, x, y: D._eye_plain(r_, x, y, 54), lambda r_, x, y: D._blink(2.8)(r_, x, y, 54))
    return r


# ── professional: a real fusiform shark: conical snout, tall swept dorsal, sickle pectoral, crescent tail ───

def draw_professional(r):
    import dog as D
    sm = {"smooth": True}
    part(r, "fin_l", (20, -32)).poly([[14, -36], [30, -34], [18, -22], [0, -8], [-4, -10], [6, -26]],
                                     "$body.shade", **sm)
    part(r, "tail_3", (-130, -50)).poly([[-118, -55], [-136, -62], [-156, -84], [-172, -104], [-168, -90],
                                         [-156, -64], [-150, -50], [-158, -34], [-166, -18], [-152, -28],
                                         [-136, -42], [-118, -46]], "$body", **sm)
    r.poly([[-158, -86], [-170, -102], [-166, -90], [-156, -66]], "$body.shade", **sm, **NONE)
    part(r, "tail_2", (-100, -50)).poly([[-92, -60], [-112, -55], [-132, -53], [-138, -50], [-132, -47],
                                         [-112, -45], [-92, -41]], "$body", **sm)
    part(r, "tail_1", (-52, -50)).poly([[-36, -74], [-70, -68], [-90, -62], [-102, -56], [-104, -50],
                                        [-100, -45], [-84, -41], [-64, -35], [-36, -30]], "$body", **sm)
    r.poly([[-84, -60], [-88, -70], [-94, -60]], "$body", **sm)
    r.poly([[-80, -42], [-88, -32], [-92, -42]], "$body", **sm)
    r.poly([[-36, -42], [-64, -44], [-84, -47], [-98, -49], [-84, -43], [-64, -37.5], [-36, -32.5]], "$belly",
           **sm)
    part(r, "fin_top", (-8, -76)).poly([[-28, -72], [-24, -84], [-18, -100], [-14, -112], [-8, -110], [4, -96],
                                        [18, -80], [24, -72]], "$body", **sm)
    r.poly([[-14, -110], [-8, -110], [2, -98], [-6, -100]], "$body.shade", **sm, **NONE)
    part(r, "fin_r", (28, -32)).poly([[20, -38], [40, -36], [34, -26], [20, -12], [6, 0], [2, -2], [10, -20]],
                                     "$body", **sm)
    part(r, "hips", (0, -50)).poly([[-50, -74], [-20, -79], [20, -78], [48, -72], [56, -60], [56, -38],
                                    [40, -26], [10, -22], [-20, -24], [-50, -30]], "$body", **sm)
    r.poly([[-50, -42], [-20, -42], [10, -41], [40, -42], [56, -44], [56, -38], [40, -28], [10, -24],
            [-20, -26], [-50, -32]], "$belly", **sm)
    r.ellipse(-8, -72, 26, 2.6, "$body.light", rotate=-2, **NONE)
    part(r, "head", (50, -50)).poly([[44, -72], [70, -70], [96, -64], [114, -56], [124, -50], [122, -44],
                                     [110, -40], [88, -36], [66, -30], [44, -28]], "$body", **sm)
    r.poly([[40, -43.5], [66, -42], [88, -41], [104, -42], [88, -38], [66, -32], [40, -27.5]], "$belly", **sm)
    r.ellipse(84, -66, 16, 2, "$body.light", rotate=8, **NONE)
    for k, gx in enumerate((40, 47, 54, 61)):
        r.poly([[gx, -62 + k * 0.6], [gx + 3.8, -62 + k * 0.6], [gx + 3, -45], [gx - 0.6, -45]],
               "$body.shade", **NONE)
    r.line([[110, -41], [98, -38], [86, -38.5]], "$line", 1.6)
    eye(r, (96, -56), lambda r_, x, y: D._eye_oval(r_, x, y, 56), lambda r_, x, y: D._blink(1.8)(r_, x, y, 34))
    return r


COLOURS = {
    "rounded": {"body": "#6b9bd1", "belly": "#fff3dc", "eye": "#2b2118", "line": "#1d3550"},
    "simple": {"body": "#6b9bd1", "belly": "#fff3dc", "eye": "#2b2118", "line": "#3a5c84"},
    "professional": {"body": "#7f93a8", "belly": "#f4f1ea", "eye": "#262b33", "line": "#2f3a46"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 70, "w": 180, "d": 50}, "simple": {"h": 70, "w": 180, "d": 50},
        "professional": {"h": 70, "w": 200, "d": 50}}


def _build_body(style: str) -> Rig:
    r = Rig("Shark", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} blue-grey shark with a white belly, side view facing right: "
                             "tall dorsal fin, crescent tail; tail chain sweeps and fins paddle as it swims, "
                             "blinks, opens its mouth.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "shark"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"shark-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
