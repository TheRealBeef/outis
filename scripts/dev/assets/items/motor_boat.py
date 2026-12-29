#!/usr/bin/env python3
"""Motor boat (a cabin cruiser) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root at the waterline: the hull; the sail clip bobs and rocks it) + cabin + windows + bridge
  (the open upper steering deck with its windscreen) + radar (the arch behind it) + prop (stern flag, pivot at the
  pole foot: sways) + leaf (the wave line: stays level and rolls by) + wash (foam behind the stern, drawn only
  under way) + deck / helm (drawing-less mount points: the open stern deck, the upper steering deck), the same in
  every style;
- ``PROPS``: joints per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (idle, under_way) + hull colours + lights on.

    python scripts/dev/assets/items/motor_boat.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/motor_boat.py --style simple --save

Told from the speedboat (open, low, outboard motor) by its cabin, upper deck and radar arch. Water craft: no ground
shadow, default motion sail (items row). Drawn side, bow right; the wave line's lowest point stands on y 0.
Rig coords: y down, x 0 under the hull's middle; light from the top left (shade lower right / underside).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, in_px, ribbon, shade_split, thick  # noqa: E402

META = dict(id="motor_boat", name="motor boat", emoji="1F6E5 FE0F", group="travel_places",
            subgroup="transport-water", kind="vehicle", template="object_rigid", drawn="side", main="hull", tier=2,
            tags=["motor boat", "boat", "cabin cruiser", "yacht", "water", "sea", "transport"],
            aliases=["motorboat", "cabin cruiser", "motor yacht", "motor cruiser"])

SKELETON = {"body": (None, 4, "body"), "cabin": ("body", 2, None), "windows": ("cabin", 3, None),
            "bridge": ("cabin", 1, None), "radar": ("cabin", 0, None), "prop": ("body", 0, "prop"),
            "leaf": ("body", 6, "leaf"), "wash": ("leaf", 5, None), "deck": ("body", 5, None),
            "helm": ("bridge", 2, None)}

# wy / wa / ww / wn / we: wave line height, swing, thickness, crests, half length; flag = the pole's foot
PROPS = {
    "rounded": {"wy": -9, "wa": 4, "ww": 12, "wn": 3, "we": 146, "flag": (-100, -52), "deck": (-86, -54),
                "helm": (-20, -122), "lift": -2.5, "rise": 5},
    "simple": {"wy": -8, "wa": 4, "ww": 9, "wn": 3, "we": 152, "flag": (-112, -48), "deck": (-94, -50),
               "helm": (-26, -112), "lift": -2.5, "rise": 5},
    "professional": {"wy": -7, "wa": 3, "ww": 6.5, "wn": 3, "we": 156, "flag": (-122, -44), "deck": (-102, -44),
                     "helm": (-32, -98), "lift": -2.5, "rise": 5},
}
REAL_LENGTH = 1100  # cm, a mid-size cabin cruiser: hull bow to stern


def joints(P):
    root = (0.0, float(P["wy"]))
    return {"body": root, "leaf": root, "wash": (-P["we"] * 0.78, float(P["wy"])), "cabin": (P["helm"][0], -60.0),
            "windows": (P["helm"][0], -80.0), "bridge": P["helm"], "radar": (P["helm"][0] - 30, P["helm"][1]),
            "prop": P["flag"], "deck": P["deck"], "helm": P["helm"]}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mounts(r, J):
    part(r, J, "deck")
    part(r, J, "helm")


def wave(P, n=48):
    e = P["we"]
    return [(-e + 2 * e * i / n, P["wy"] + P["wa"] * math.sin(2 * math.pi * P["wn"] * i / n + 0.6))
            for i in range(n + 1)]


def soften(pts, rad, step=3):
    return even(fillet(pts, rad, 6), step)


def draw_rounded(r, J, P):
    part(r, J, "body")
    hull = [(-116, -58), (-40, -60), (40, -66), (122, -88), (112, -62), (92, -30), (70, -6), (-104, -6)]
    r.poly(soften(hull, [12, 40, 60, 9, 30, 30, 16, 20]), "$hull", smooth=True)
    band = [(-108, -51), (-40, -52), (40, -58), (106, -76), (101, -62), (42, -45), (-40, -39), (-108, -39)]
    r.poly(soften(band, [6, 30, 40, 5, 5, 40, 30, 6]), "$trim", smooth=True, stroke="none")
    for x in (24, 52):
        r.circle(x, -31 - (x - 24) * 0.12, 7.5, "$glass", stroke="none")
    part(r, J, "cabin")
    r.poly(soften([(-66, -50), (-66, -118), (24, -118), (66, -52)], [6, 16, 24, 6]), "$cabin", smooth=True)
    part(r, J, "windows")
    r.poly(soften([(-52, -101), (-14, -101), (-14, -72), (-52, -72)], 10), "$glass", smooth=True, stroke="none")
    r.poly(soften([(-2, -101), (18, -101), (39, -72), (-2, -72)], [10, 10, 8, 10]), "$glass", smooth=True,
           stroke="none")
    part(r, J, "bridge")
    r.poly(soften([(-52, -110), (-56, -134), (2, -134), (14, -110)], [4, 10, 10, 4]), "$cabin", smooth=True)
    r.poly(soften([(-10, -128), (-16, -156), (-2, -156), (13, -128)], [4, 7, 7, 4]), "$glass", smooth=True)
    part(r, J, "radar")
    r.poly(soften([(-56, -124), (-34, -124), (-58, -152), (-74, -152)], [3, 3, 5, 5]), "$metal", smooth=True)
    r.capsule((-86, -152), (-60, -152), 5.5, 5.5, "$metal")
    part(r, J, "prop")
    fx, fy = P["flag"]
    r.capsule((fx, fy + 6), (fx - 8, fy - 46), 4.6, 4.6, "$metal")
    r.poly(soften([(fx - 4, fy - 50), (fx - 34, fy - 46), (fx - 32, fy - 26), (fx - 2, fy - 28)], 6), "$flag",
           smooth=True)
    part(r, J, "leaf")
    r.poly(soften([(56, -8), (74, -20), (92, -34), (108, -24), (122, -8)], [4, 8, 9, 9, 4]), "$foam", smooth=True)
    r.poly(even(thick(wave(P), P["ww"]), 3), "$water", smooth=True)
    part(r, J, "wash")
    r.draw("on")
    for x, y, rad in ((-150, -14, 13), (-132, -20, 17), (-112, -14, 14)):
        r.circle(x, y, rad, "$foam")
    r.draw()
    mounts(r, J)


def draw_simple(r, J, P):
    part(r, J, "body")
    hull = [(-128, -54), (30, -58), (134, -78), (84, -5), (-120, -5)]
    r.poly(fillet(hull, [3, 0, 3, 3, 3], 3), "$hull")
    band = [(-126, -47), (30, -51), (122, -68.5), (115, -58.5), (30, -41), (-124.5, -37)]
    r.poly(band, "$trim", stroke="none")
    _, dark = shade_split(hull, (-130, -6), (128, -36), least=6)
    if dark:
        r.poly(dark, "$hull.shade", stroke="none")
    for x in (22, 48):
        r.circle(x, -29, 6.5, "$glass", stroke="none")
    part(r, J, "cabin")
    cab = [(-74, -48), (-74, -108), (22, -108), (64, -50)]
    r.poly(fillet(cab, [0, 3, 3, 0], 3), "$cabin")
    _, dark = shade_split(cab, (20, -48), (56, -110), least=6)
    if dark:
        r.poly(dark, "$cabin.shade", stroke="none")
    part(r, J, "windows")
    for pts in ([(-64, -96), (-42, -96), (-42, -70), (-64, -70)], [(-34, -96), (-12, -96), (-12, -70), (-34, -70)],
                [(-4, -96), (17, -96), (36, -70), (-4, -70)]):
        r.poly(fillet(pts, 2, 3), "$glass", stroke="none")
    part(r, J, "bridge")
    r.poly(fillet([(-62, -102), (-66, -122), (0, -122), (12, -102)], [0, 2, 2, 0], 3), "$cabin")
    r.poly(fillet([(-10, -118), (-20, -142), (-9, -142), (8, -118)], [0, 2, 2, 0], 3), "$glass")
    part(r, J, "radar")
    r.poly([(-64, -114), (-36, -114), (-58, -142), (-73, -142)], "$metal")
    r.poly(fillet([(-86, -146), (-54, -146), (-54, -137), (-86, -137)], 2, 3), "$metal")
    part(r, J, "prop")
    fx, fy = P["flag"]
    r.poly([(fx - 4, fy + 4), (fx + 4, fy + 4), (fx - 4, fy - 46), (fx - 12, fy - 46)], "$metal")
    r.poly([(fx - 8, fy - 46), (fx - 36, fy - 42), (fx - 32, fy - 24), (fx - 4, fy - 27)], "$flag")
    part(r, J, "leaf")
    r.poly(fillet([(66, -7), (92, -25), (104, -22), (120, -7)], 2, 3), "$foam")
    e, n = P["we"], 12
    zig = [(-e + 2 * e * i / n, P["wy"] + (P["wa"] if i % 2 else -P["wa"])) for i in range(n + 1)]
    r.poly(thick(zig, P["ww"], join="mitre", cap="butt"), "$water")
    part(r, J, "wash")
    r.draw("on")
    r.poly(fillet([(-104, -6), (-108, -26), (-122, -36), (-134, -24), (-148, -26), (-160, -6)], 2, 3), "$foam")
    r.draw()
    mounts(r, J)


def draw_professional(r, J, P):
    part(r, J, "body")
    # deck line with a gentle sheer, a flared raked bow, a small swimming platform at the stern
    top = [(-132, -46), (-80, -46), (-20, -49), (40, -55), (90, -62), (142, -71)]
    bow = [(132, -58), (118, -40), (102, -22), (89, -6)]
    hull = top + bow + [(-124, -6), (-126, -16), (-142, -16), (-142, -22), (-128, -22)]
    r.poly(fillet(hull, [3, 0, 0, 0, 0, 2, 9, 12, 12, 3, 3, 0, 1, 1, 0], 4), "$hull")
    boot = clip(hull, [(-122, -13), (150, -17), (150, 0), (-122, 0)])
    if boot:
        r.poly(boot, "$hull.shade", stroke="none")
    r.poly([(x, y + 5) for x, y in top[:-1]] + [(131, -63.5), (128, -59)] + [(x, y + 10) for x, y in top[-2::-1]],
           "$trim", stroke="none")
    r.poly(ribbon([(-112, -30), (-60, -30), (0, -33)], 3.4, 1.8, tip=6), "$hull.light", stroke="none")
    for x, y in ((30, -35), (52, -37.5), (74, -40)):
        r.ellipse(x, y, 6.5, 4, "$glass", stroke="none")
    part(r, J, "cabin")
    cab = [(-84, -42), (-78, -92), (12, -92), (28, -78), (72, -58), (74, -48)]
    r.poly(fillet(cab, [0, 3, 6, 6, 3, 0], 3), "$cabin")
    r.poly([(-83, -52), (72, -56), (74, -48), (-84, -42)], "$cabin.shade", stroke="none")
    part(r, J, "windows")
    for pts in ([(-71, -85), (-44, -85), (-44, -64), (-73, -64)], [(-39, -85), (-12, -85), (-12, -64), (-39, -64)],
                [(-7, -85), (9, -85), (24, -72), (40, -64), (-7, -64)]):
        r.poly(fillet(pts, 2.5, 3), "$glass")
        x, y = pts[0]
        r.poly([(x + 6, y + 3.5), (x + 11, y + 3.5), (x + 6, y + 16), (x + 1.5, y + 16)], "$glass.light", stroke="none")
    part(r, J, "bridge")
    r.poly(fillet([(-104, -89), (-106, -94), (-72, -96), (-70, -110), (-4, -110), (14, -90), (12, -87)],
                  [1, 2, 0, 3, 4, 2, 1], 3), "$cabin")
    r.poly([(-71, -99), (4, -99), (12, -90), (-72, -90)], "$cabin.shade", stroke="none")
    r.poly(fillet([(-14, -108), (-25, -127), (-17, -127), (2, -108)], [0, 2, 2, 0], 3), "$glass")
    r.poly(fillet([(-52, -108), (-54, -122), (-47, -122), (-42, -108)], [0, 2, 2, 0], 3), "$trim")
    part(r, J, "radar")
    r.poly(fillet([(-70, -100), (-52, -100), (-74, -128), (-84, -128)], 1, 2), "$metal")
    r.poly(fillet([(-98, -132), (-70, -132), (-68, -126), (-98, -126)], 2, 3), "$metal")
    r.poly(fillet([(-91, -130), (-91, -138), (-77, -138), (-77, -130)], [0, 5, 5, 0], 4), "$trim")
    part(r, J, "prop")
    fx, fy = P["flag"]
    r.poly([(fx - 2.2, fy + 4), (fx + 2.2, fy + 4), (fx - 8, fy - 46), (fx - 12, fy - 46)], "$metal")
    r.poly(even(fillet([(fx - 10, fy - 46), (fx - 22, fy - 47), (fx - 40, fy - 41), (fx - 37, fy - 24),
                        (fx - 20, fy - 29), (fx - 6, fy - 28)], [0, 8, 1, 1, 8, 0], 4), 3), "$flag")
    part(r, J, "leaf")
    r.poly(fillet([(76, -6), (96, -17), (106, -22), (114, -15), (126, -6)], [0, 6, 4, 6, 0], 4), "$foam")
    wc = wave(P)
    r.poly(even(thick(wc, P["ww"]), 3), "$water", smooth=True)
    part(r, J, "wash")
    r.draw("on")
    r.poly(even(fillet([(-122, -6), (-130, -20), (-142, -28), (-152, -20), (-162, -21), (-170, -13), (-184, -6)],
                       [0, 6, 6, 5, 5, 6, 0], 5), 2.5), "$foam")
    r.draw()
    mounts(r, J)


BASE = {
    "rounded": {"hull": "#3d8bff", "trim": "#ffffff", "cabin": "#fff3dc", "glass": "#8fd0ff", "metal": "#b8c4d2",
                "flag": "#ff7a2e", "water": "#bfe3ff", "foam": "#ffffff", "line": "#143468"},
    "simple": {"hull": "#3d8bff", "trim": "#ffffff", "cabin": "#fff3dc", "glass": "#7fc0f5", "metal": "#b8c4d2",
               "flag": "#ff9a2e", "water": "#bfe3ff", "foam": "#ffffff", "line": "#25549a"},
    "professional": {"hull": "#3a7cc4", "trim": "#f8efdc", "cabin": "#f4f6f8", "glass": "#7fa9cc",
                     "metal": "#c4cad1", "flag": "#d9843a", "water": "#a9cfe8", "foam": "#ffffff",
                     "line": "#173250"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#8e2a22"),
            "professional": ("#c94a3f", "#521e19")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f7a3c"),
              "professional": ("#4e9a58", "#1f3e24")},
    "white": {"rounded": ("#f4f6f8", "#24344e"), "simple": ("#f4f6f8", "#4a5d7c"),
              "professional": ("#eef0f2", "#2f3a48")},
}
WHITE_TRIM = {"rounded": "#3d8bff", "simple": "#3d8bff", "professional": "#3a7cc4"}
LIT = {"rounded": "#ffd23f", "simple": "#ffd23f", "professional": "#f0c95c"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chubby toy hull under a round cream cabin with two big soft windows and a fat wave band",
        "simple": "a straight-sided cut-card hull and block cabin, each with a chord shade, and a zigzag wave band",
        "professional": "a long hull with a raked bow and swimming platform, a low white cabin with tinted windows "
                        "running down to the foredeck, a gloss streak and a thin wave line"}


def _rig(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Motor boat", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=BASE[style])
    r.asset(style=style, **META)
    DRAW[style](r, joints(P), P)
    r.view("side", {})
    r.ground()
    return r


def _size():
    """size_cm from the simple drawing (the middle style): its hull is REAL_LENGTH long."""
    from src.gallery.visuals import rigs as R
    x0, y0, x1, y1 = R.bounds(R.validate_rig(_rig("simple").data)[0])
    k = REAL_LENGTH / 262
    return {"h": round((y1 - y0) * k), "w": round((x1 - x0) * k)}


def build(style: str) -> Rig:
    r = _rig(style)
    r.asset(size_cm=_size())
    lift = PROPS[style]["lift"]
    rise = PROPS[style]["rise"]  # keeps the lowered stern above the wave line
    r.state("idle", {"body": {"rotate": 0, "y": 0}, "leaf": {"rotate": 0, "y": 0}, "wash": {"swap": "plain"}})
    r.state("under_way", {"body": {"rotate": lift, "y": in_px(-rise)}, "leaf": {"rotate": -lift, "y": in_px(rise)},
                          "wash": {"swap": "on"}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        extra = {"trim": WHITE_TRIM[style]} if name == "white" else {}
        r.variant("colour", name, colours={"hull": fill, "line": ink, **extra})
    r.variant("lights", "on", colours={"glass": LIT[style]})
    r.data["description"] = (f"{style.capitalize()} motor boat (cabin cruiser) afloat, side view facing right: "
                             f"{LOOK[style]}; blue hull, colour variants {', '.join(VARIANTS)}; variant lights on = "
                             "windows lit warm yellow. States idle / under_way (bow up, foam behind the stern). Part "
                             "deck = the open stern deck, helm = the upper steering deck: a person attaches to "
                             "either. sail = bobbing on the swell (flag sways, wave line rolls by).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "motor_boat"),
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
        sheet.save(os.path.join(a.out, f"motor_boat-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
