#!/usr/bin/env python3
"""The spouting whale in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/whale.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded overlapping blobs and pills, simple faceted blocks, professional a real-ratio
contour).

    python scripts/dev/assets/items/spouting_whale.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/spouting_whale.py --style simple --save  # check, save when the self-check is clear

Unlike items/whale.py (a long slate whale, spout only in a state) this is the friendly whale blowing: a short
chubby body with a big round front, the tail curled up behind, a smile, and the water spout fanning out of the
blowhole at rest (state spouting = as drawn; state calm hides it).
Fish template (side view only, facing right): hips (root, the rear body) -> head (the big front); tail_1 -> tail_2
-> tail_3 (the tail stock curling up to the flukes; the swim clip bends the chain); fin_top (small back hump),
fin_r (near flipper, over the body), fin_l (far flipper, behind, shade tone); eye_r; extra part spout (no std) on
the head at the blowhole. No ground shadow (items row: shadow none; it lives in water). Rig coords face right,
y down, ground at y 0.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, even, fillet, ribbon  # noqa: E402

META = dict(id="spouting_whale", name="spouting whale", emoji="1F433", group="animals_nature",
            subgroup="animal-marine", tags=["whale", "spouting whale", "animal", "marine", "sea", "ocean", "mammal",
                                            "swim", "spout", "blow", "water"],
            kind="creature", template="fish", plan="finned", drawn="side", main="body", tier=2)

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
    """The water spout: drawn at rest (spouting), an empty "calm" drawing for state calm."""
    part(r, "spout", at)
    draw_blow(r, *at)
    r.draw("calm")
    r.draw()


def states(r):
    r.state("spouting", {"spout": {"swap": "plain"}})
    r.state("calm", {"spout": {"swap": "calm"}})


def smooth(r, pts, fill, step=3, **kw):
    return r.poly(even(pts, step), fill, smooth=True, **kw)


# ── of three overlapping water blobs; bright toy blue ─────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "fin_l", (40, -24)).ellipse(46, -12, 17, 9, "$body.shade", rotate=24)
    part(r, "hips", (-20, -46)).ellipse(-28, -44, 58, 40, "$body")
    r.ellipse(-20, -14, 34, 8, "$belly", **NONE)
    part(r, "tail_1", (-70, -50)).capsule((-64, -48), (-100, -70), 20, 14, "$body")
    part(r, "tail_2", (-98, -68)).capsule((-98, -68), (-112, -98), 14, 10, "$body")
    flukes = [(-112, -92), (-124, -100), (-140, -110), (-154, -124), (-156, -136), (-144, -136), (-130, -128),
              (-120, -122), (-118, -136), (-110, -152), (-100, -160), (-94, -152), (-98, -134), (-104, -108)]
    part(r, "tail_3", (-110, -96))
    smooth(r, fillet(flukes, 7), "$body", 3)
    part(r, "fin_top", (-36, -80))
    smooth(r, fillet([(-56, -76), (-54, -90), (-44, -96), (-36, -94), (-22, -80)], 5), "$body", 2.5)
    part(r, "head", (30, -54)).ellipse(38, -56, 60, 54, "$body")
    r.ellipse(52, -22, 36, 11, "$belly", **NONE)
    r.line([[96, -40], [82, -32], [64, -34]], "$line", 3.9)
    eye(r, (66, -62), lambda r_, x, y: r_.ellipse(x, y, 7, 8.6, "$eye", **NONE).circle(x + 2.3, y - 3.2, 3.9,
                                                                                     "#ffffff", **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 7))
    part(r, "fin_r", (24, -28)).ellipse(12, -16, 24, 11, "$body", rotate=30)
    spout(r, (34, -106), lambda r_, x, y: (
        r_.capsule((x, y + 4), (x, y - 26), 6, 7, "$spout"),
        r_.circle(x - 15, y - 32, 10, "$spout"), r_.circle(x + 15, y - 32, 10, "$spout"),
        r_.circle(x, y - 38, 11, "$spout")))
    return r


# ── fountain; one straight-chord shade ────────────────────────────────────

def draw_simple(r):
    import dog as D

    def shaded(pts, a, b):
        r.poly(pts, "$body")
        _, dark = chord_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, "$body.shade", **NONE)
    part(r, "fin_l", (40, -22)).poly([(32, -26), (52, -22), (62, -6), (56, -3), (36, -12)], "$body.shade")
    rear = [(-80, -56), (-64, -78), (-36, -90), (-6, -98), (10, -10), (-30, -6), (-62, -12), (-80, -30)]
    part(r, "hips", (-20, -46))
    shaded(rear, (-96, -8), (20, -30))
    r.poly([(-54, -16), (0, -14), (0, -9), (-30, -8), (-52, -12)], "$belly", **NONE)
    part(r, "tail_1", (-72, -50)).poly([(-64, -66), (-102, -78), (-96, -60), (-64, -32)], "$body")
    part(r, "tail_2", (-98, -70)).poly([(-104, -76), (-116, -104), (-104, -106), (-92, -62)], "$body")
    part(r, "tail_3", (-110, -100)).poly(
        [(-108, -96), (-126, -104), (-158, -134), (-138, -136), (-120, -124), (-112, -158), (-96, -162),
         (-98, -126), (-100, -102)], "$body")
    part(r, "fin_top", (-40, -86)).poly([(-58, -80), (-52, -98), (-42, -102), (-26, -88)], "$body")
    head = [(-10, -98), (22, -108), (54, -108), (80, -96), (96, -74), (100, -48), (94, -24), (76, -8), (44, -2),
            (10, -4), (-8, -20)]
    part(r, "head", (30, -54))
    shaded(head, (10, 6), (104, -66))
    r.poly([(16, -18), (92, -26), (80, -10), (48, -5), (18, -8)], "$belly", **NONE)
    r.line([[98, -42], [82, -32], [62, -34]], "$line", 3.9)
    eye(r, (64, -62), lambda r_, x, y: D._eye_plain(r_, x, y, 96), lambda r_, x, y: D._blink(2.9)(r_, x, y, 96))
    part(r, "fin_r", (10, -28)).poly([(20, -32), (6, -36), (-26, -8), (-18, -2), (-4, -6)], "$body")
    spout(r, (36, -106), lambda r_, x, y: (
        r_.poly([(x - 6, y + 4), (x - 6, y - 22), (x - 22, y - 30), (x - 26, y - 44), (x - 12, y - 40), (x, y - 50),
                 (x + 12, y - 40), (x + 26, y - 44), (x + 22, y - 30), (x + 6, y - 22), (x + 6, y + 4)],
                "$spout")))
    return r


# ── one gloss streak on the back ──────────────────────────────────────────

def draw_professional(r):
    import dog as D
    part(r, "fin_l", (48, -18))
    smooth(r, [(42, -22), (58, -18), (72, -6), (78, 0), (68, -1), (50, -10)], "$body.shade", 2.5)
    hips = [(-104, -40), (-84, -58), (-50, -74), (-10, -82), (20, -84), (22, -6), (-10, -6), (-50, -12),
            (-84, -24), (-106, -32)]
    part(r, "hips", (-30, -40))
    smooth(r, hips, "$body", 3)
    r.poly(even([(-96, -30), (-60, -18), (-20, -10), (16, -8), (16, -14), (-20, -16), (-60, -24),
                 (-94, -34)], 3), "$body.shade", smooth=True, **NONE)
    r.poly(even([(-74, -61), (-40, -73), (-6, -78), (-8, -75), (-40, -69), (-72, -58)], 2.5), "$body.light",
           smooth=True, **NONE)
    part(r, "tail_1", (-98, -38))
    smooth(r, ribbon(even([(-92, -40), (-116, -50), (-130, -66)], 3, False), 30, 18), "$body", 2.5)
    part(r, "tail_2", (-128, -62))
    smooth(r, ribbon(even([(-128, -62), (-136, -80), (-140, -98)], 3, False), 18, 11), "$body", 2)
    part(r, "tail_3", (-140, -94))
    smooth(r, [(-136, -90), (-148, -94), (-166, -102), (-184, -112), (-194, -120), (-178, -122), (-160, -116),
               (-166, -126), (-174, -140), (-156, -132), (-146, -120), (-140, -108), (-137, -98)], "$body", 2)
    r.poly(even([(-156, -120), (-166, -130), (-170, -135), (-160, -126)], 1.5), "$body.shade", smooth=True, **NONE)
    part(r, "fin_top", (-60, -70))
    smooth(r, [(-74, -66), (-68, -73), (-60, -80), (-54, -81), (-52, -75), (-42, -70)], "$body", 1.5)
    head = [(-14, -74), (6, -86), (30, -92), (62, -90), (92, -78), (116, -60), (126, -42), (126, -32), (116, -22),
            (92, -10), (60, -3), (24, -2), (0, -6), (-14, -16)]
    part(r, "head", (30, -42))
    smooth(r, head, "$body", 3)
    throat = [(20, -16), (60, -18), (96, -24), (122, -30), (114, -21), (92, -12), (60, -5), (26, -4), (18, -8)]
    smooth(r, throat, "$belly", 2.5)
    for k, (y0, y1) in enumerate(((-10, -17), (-7.5, -13), (-5.5, -9.5))):
        r.poly(even([(32, y0), (108 - k * 14, y1 - 6 + k * 2), (106 - k * 14, y1 - 4.6 + k * 2),
                     (32, y0 + 1.4)], 2), "$body.shade", smooth=True, **NONE)
    r.poly(even([(40, -86), (76, -82), (92, -73), (76, -77), (42, -83)], 2), "$body.light", smooth=True, **NONE)
    r.line([[125, -36], [104, -30], [80, -33]], "$line", 1.6)
    eye(r, (84, -44), lambda r_, x, y: D._eye_oval(r_, x, y, 74), lambda r_, x, y: D._blink(1.8)(r_, x, y, 52))
    part(r, "fin_r", (34, -24))
    smooth(r, [(40, -28), (30, -28), (12, -18), (-8, -6), (-14, 0), (-6, 0), (14, -8), (38, -16)], "$body", 2)
    r.poly(even([(36, -22), (16, -13), (-4, -3), (0, -3), (18, -10), (36, -18)], 1.5), "$body.shade",
           smooth=True, **NONE)
    spout(r, (40, -90), lambda r_, x, y: (
        r_.poly(even([(x - 3, y + 2), (x - 5, y - 18), (x - 16, y - 30), (x - 26, y - 38), (x - 24, y - 46),
                      (x - 12, y - 42), (x - 4, y - 34), (x, y - 50), (x + 6, y - 34), (x + 14, y - 44),
                      (x + 26, y - 46), (x + 26, y - 38), (x + 16, y - 28), (x + 5, y - 18), (x + 3, y + 2)], 2),
                "$spout", smooth=True)))
    return r


COLOURS = {
    "rounded": {"body": "#3d8bff", "belly": "#fff3dc", "spout": "#bfe3ff", "eye": "#2b2118", "line": "#123a73"},
    "simple": {"body": "#4a95f0", "belly": "#fff3dc", "spout": "#bfe3ff", "eye": "#2b2118", "line": "#24568f"},
    "professional": {"body": "#4f8cc8", "belly": "#efe9de", "spout": "#d6ebf8", "eye": "#262b33",
                     "line": "#1e3a57"},
}
VARIANTS = {
    "rounded": {"grey": {"body": "#9aa3ad", "line": "#33383e"}},
    "simple": {"grey": {"body": "#9aa3ad", "line": "#565d66"}},
    "professional": {"grey": {"body": "#7d8591", "line": "#30343a"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 650, "w": 900, "d": 400}, "simple": {"h": 650, "w": 900, "d": 400},
        "professional": {"h": 650, "w": 1350, "d": 350}}


def _build_body(style: str) -> Rig:
    r = Rig("Spouting whale", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    r.ground(centre=False)
    states(r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["merge_outline"] = ["fin_top", "fin_l", "fin_r", "tail_1", "tail_2", "tail_3"]
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} friendly whale blowing a water spout, side view facing right: "
                             "chubby body, big round front, smile, tail curled up to the flukes; swims by bending "
                             "the tail chain, flippers paddle, spout on or off (states spouting / calm), blinks, "
                             "talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "spouting_whale"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"spouting_whale-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
