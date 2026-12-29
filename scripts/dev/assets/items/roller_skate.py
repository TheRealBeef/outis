#!/usr/bin/env python3
""""roller skate" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root) = the boot with its sole and heel; plate = the metal plate, the two axle trucks and the
  toe stop; wheel_1 / wheel_2 = the near rear / front wheels, wheel_3 / wheel_4 = the far ones, each joint on its axle;
- ``PROPS``: per style the wheel radius, axle positions, sole line and boot height;
- ``draw_<style>(r, P)`` / ``front_<style>(r, P)``: that style's own side and toe-on construction;
- ``build(style)``: skeleton + drawings + view / variants + metadata.

    python scripts/dev/assets/items/roller_skate.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/roller_skate.py --style simple --save

One quad skate (two wheels in front, two behind), side view with the toe to the right, front view toe-on. Worn it
comes as a pair: one copy on each foot, the boot's sole on the wearer's sole, the wheels below it.

Rig coords: y down, ground at y 0, x 0 under the skate's centre; light from the top left.
"""
import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, fillet, shade_split, soft, spline  # noqa: E402

META = dict(id="roller_skate", name="roller skate", emoji="1F6FC", group="travel_places",
            subgroup="transport-ground", template="vehicle_wheeled", kind="vehicle", drawn="side", main="boot", tier=2,
            tags=["roller skate", "skate", "quad skate", "roller disco", "rink", "skating", "boot", "wheels", "footwear",
                  "sport", "wearable", "pair"],
            aliases=["quad skate", "roller boot", "rollerskate"])
REAL_L = 30.0

# part: (parent, z)
SKELETON = {"body": (None, 0), "plate": ("body", -1), "wheel_1": ("body", 2), "wheel_2": ("body", 2),
            "wheel_3": ("body", -3), "wheel_4": ("body", -3)}

# R wheel radius, ax axle x (rear, front), far = the far wheels' step back, sole = sole underside y,
# H boot top, fw = front half width over the wheels, wt = wheel tread width in the front view
PROPS = {
    "rounded": {"R": 23, "ax": (-42, 44), "far": -9, "sole": -56, "H": -160, "fw": 40, "wt": 25},
    "simple": {"R": 21, "ax": (-44, 46), "far": -8, "sole": -54, "H": -162, "fw": 38, "wt": 22},
    "professional": {"R": 17, "ax": (-44, 46), "far": -6, "sole": -47, "H": -160, "fw": 32, "wt": 18},
}

COLOURS = {
    "rounded": {"boot": "#e8443a", "sole": "#fff3dc", "lace": "#fff3dc", "stripe": "#ffd23f", "wheel": "#ffd23f", "metal": "#b8c4d2",
                "stop": "#3d8bff", "line": "#5a1410"},
    "simple": {"boot": "#e8443a", "sole": "#fff3dc", "lace": "#fff3dc", "stripe": "#ffd23f", "wheel": "#ffd23f", "metal": "#b8c4d2",
               "stop": "#3d8bff", "line": "#8c2620"},
    "professional": {"boot": "#c94a3f", "sole": "#f8efdc", "lace": "#f8efdc", "stripe": "#e2b843", "wheel": "#e2b843",
                     "metal": "#c4cad1", "stop": "#3a7cc4", "line": "#55201b", "gloss": "#ffffff"},
}
VARIANTS = {
    "red": {s: {k: c[k] for k in ("boot", "line")} for s, c in COLOURS.items()},
    "white": {"rounded": {"boot": "#eef1f6", "line": "#3a4250", "lace": "#ff8fb8"}, "simple": {"boot": "#eef1f6", "line": "#4a5260", "lace": "#ff8fb8"},
              "professional": {"boot": "#eceef1", "line": "#3d444e", "lace": "#d9809c"}},
    "blue": {"rounded": {"boot": "#5cb8ff", "line": "#143d68"}, "simple": {"boot": "#5cb8ff", "line": "#245f8c"},
             "professional": {"boot": "#5b9bc9", "line": "#1d3d55"}},
    "pink": {"rounded": {"boot": "#ff8fb8", "line": "#6b1a3c"}, "simple": {"boot": "#ff8fb8", "line": "#96355c"},
             "professional": {"boot": "#d9809c", "line": "#5c2438"}},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
WEAR_FIT = {"rounded": 1.5, "simple": 1.5, "professional": 1.6}
LOOK = {"rounded": "a chubby soft toy boot with a big toe, fat laces and big wheels",
        "simple": "a straight-cut card boot with bar laces and one chord shade",
        "professional": "a real-ratio leather boot with a stacked heel, two side stripes, laces and a gloss streak"}


def joints(P):
    a, b = P["ax"]
    y = -P["R"]
    return {"body": (0, 0), "plate": (0, P["sole"]), "wheel_1": (a, y), "wheel_2": (b, y),
            "wheel_3": (a + P["far"], y), "wheel_4": (b + P["far"], y)}


def part(r, P, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(joints(P)[pid]), parent=parent, z=z, std=pid if pid != "plate" else None)


def bars(r, pts, half, thick, turn, fill="$lace", squared=False):
    """Lace bars centred on ``pts`` = [(x, y)], each turned ``turn`` degrees."""
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    for x, y in pts:
        if squared:
            r.poly([(x + u * c - v * s, y + u * s + v * c) for u, v in
                    ((-half, -thick), (half, -thick), (half, thick), (-half, thick))], fill, stroke="none")
        else:
            r.capsule((x - half * c, y - half * s), (x + half * c, y + half * s), thick, fill=fill, stroke="none")


# ---- rounded: soft toy hulls ------------------------------------------------------------------------------------
def draw_rounded(r, P):
    s, H, R = P["sole"], P["H"], P["R"]
    part(r, P, "plate")
    r.poly(soft([(-66, s - 6), (70, s - 6), (66, s + 13), (-62, s + 13)], [6, 6, 8, 8], 36), "$metal", smooth=True)
    for x in P["ax"]:
        r.poly(soft([(x - 15, s + 4), (x + 15, s + 4), (x + 8, -R + 4), (x - 8, -R + 4)], 4, 24), "$metal", smooth=True)
    r.ellipse(82, s + 17, 13, 16, "$stop", rotate=-28)
    part(r, P, "body")
    boot = soft([(-68, H + 6), (-58, H - 2), (-10, H - 2), (0, H + 8), (6, -112), (40, -106), (82, -92), (88, s - 8),
                 (-72, s - 8), (-66, -100)], [12, 10, 12, 12, 26, 26, 30, 14, 14, 26], 64)
    r.poly(boot, "$boot", smooth=True)
    r.poly(soft([(-78, s - 15), (94, s - 15), (92, s + 2), (-76, s + 2)], 8, 44), "$sole", smooth=True)
    r.capsule((-50, s - 27), (-26, s - 51), 7, fill="$stripe", stroke="none")
    r.rrect(-58, H + 5, 48, 11, 5.5, "$lace", stroke="none")
    bars(r, [(-16, -129), (-8, -111), (15, -97)], 9, 4.6, 24)
    for pid in ("wheel_1", "wheel_2", "wheel_3", "wheel_4"):
        part(r, P, pid)
        x, y = joints(P)[pid]
        far = pid in ("wheel_3", "wheel_4")
        r.circle(x, y, R, "$wheel.shade" if far else "$wheel")
        if not far:
            r.circle(x, y, 0.56 * R, "$metal", stroke="none")
            q = 0.27 * R
            r.capsule((x - q, y), (x + q, y), 2.8, fill="$line", stroke="none")
            r.capsule((x, y - q), (x, y + q), 2.8, fill="$line", stroke="none")


def front_rounded(r, P):
    s, H, R, fw, wt = P["sole"], P["H"], P["R"], P["fw"], P["wt"]
    r.on("plate", "front")
    r.rrect(-26, -R - 6, 52, 12, 6, "$metal")
    r.poly(soft([(-22, s - 4), (22, s - 4), (13, -R + 4), (-13, -R + 4)], 5, 28), "$metal", smooth=True)
    r.ellipse(0, s + 15, 14, 13, "$stop")
    r.on("body", "front")
    r.poly(soft([(-27, H), (27, H), (28, -112), (40, -88), (38, s - 6), (-38, s - 6), (-40, -88), (-28, -112)],
                [12, 12, 20, 22, 10, 10, 22, 20], 60), "$boot", smooth=True)
    r.poly(soft([(-43, s - 15), (43, s - 15), (41, s + 2), (-41, s + 2)], 8, 36), "$sole", smooth=True)
    r.rrect(-20, H + 6, 40, 11, 5.5, "$lace", stroke="none")
    bars(r, [(0, -130), (0, -115), (0, -100)], 11, 4.6, 0)
    r.on("plate", "front")
    for sx in (-1, 1):
        r.rrect(sx * (fw - wt / 2) - wt / 2, -2 * R, wt, 2 * R, 10, "$wheel")
    r._into = None


# ---- simple: straight card cuts ---------------------------------------------------------------------------------
def draw_simple(r, P):
    s, H, R = P["sole"], P["H"], P["R"]
    part(r, P, "plate")
    r.poly(fillet([(-68, s - 4), (74, s - 4), (70, s + 11), (-64, s + 11)], 2, 3), "$metal")
    for x in P["ax"]:
        r.poly([(x - 16, s + 6), (x + 16, s + 6), (x + 7, -R + 4), (x - 7, -R + 4)], "$metal")
    r.poly(fillet([(70, s + 4), (88, s - 4), (100, s + 18), (78, s + 28)], 3, 3), "$stop")
    part(r, P, "body")
    boot = fillet([(-70, H + 2), (-8, H + 2), (2, -114), (42, -102), (80, -86), (88, s - 10), (-72, s - 10),
                   (-64, -98)], [4, 4, 8, 6, 8, 0, 0, 6], 3)
    r.poly(boot, "$boot")
    _l, dark = shade_split(boot, (-30, s - 8), (90, -100), least=6)
    if dark:
        r.poly(dark, "$boot.shade", stroke="none")
    r.poly([(-62, s - 18), (-32, s - 18), (-6, -94), (-26, -100)], "$stripe", stroke="none")
    r.poly(clip(boot, [(-200, H + 7), (200, H + 7), (200, H + 18), (-200, H + 18)]), "$lace", stroke="none")
    sole = fillet([(-76, s - 14), (94, s - 14), (90, s + 1), (-74, s + 1)], 2, 3)
    r.poly(sole, "$sole")
    r.poly(clip(sole, [(30, 0), (72, -200), (300, -200), (300, 0)]), "$sole.shade", stroke="none")
    bars(r, [(-19, -132), (-13, -116), (12, -101)], 10, 3.8, 24, squared=True)
    for pid in ("wheel_1", "wheel_2", "wheel_3", "wheel_4"):
        part(r, P, pid)
        x, y = joints(P)[pid]
        far = pid in ("wheel_3", "wheel_4")
        r.circle(x, y, R, "$wheel.shade" if far else "$wheel")
        if not far:
            h = 0.6 * R
            r.poly([(x + h * math.cos(math.pi * k / 3), y + h * math.sin(math.pi * k / 3)) for k in range(6)],
                   "$metal", stroke="none")
            q = 0.26 * R
            r.rect(x - q, y - q, 2 * q, 2 * q, "$line", stroke="none")


def front_simple(r, P):
    s, H, R, fw, wt = P["sole"], P["H"], P["R"], P["fw"], P["wt"]
    r.on("plate", "front")
    r.rect(-26, -R - 5, 52, 10, "$metal")
    r.poly([(-20, s - 4), (20, s - 4), (12, -R + 4), (-12, -R + 4)], "$metal")
    r.poly(fillet([(-13, s + 3), (13, s + 3), (13, s + 20), (7, s + 26), (-7, s + 26), (-13, s + 20)], 2, 3), "$stop")
    r.on("body", "front")
    boot = fillet([(-27, H + 2), (27, H + 2), (26, -112), (38, -88), (38, s - 10), (-38, s - 10), (-38, -88),
                   (-26, -112)], [4, 4, 5, 6, 0, 0, 6, 5], 3)
    r.poly(boot, "$boot")
    _l, dark = shade_split(boot, (8, s - 8), (34, H - 10), least=6)
    if dark:
        r.poly(dark, "$boot.shade", stroke="none")
    r.poly(clip(boot, [(-200, H + 7), (200, H + 7), (200, H + 18), (-200, H + 18)]), "$lace", stroke="none")
    sole = fillet([(-42, s - 14), (42, s - 14), (40, s + 1), (-40, s + 1)], 2, 3)
    r.poly(sole, "$sole")
    r.poly(clip(sole, [(10, 0), (30, -200), (300, -200), (300, 0)]), "$sole.shade", stroke="none")
    bars(r, [(0, -131), (0, -116), (0, -101)], 14, 3.8, 0, squared=True)
    r.on("plate", "front")
    for sx in (-1, 1):
        r.rect(sx * (fw - wt / 2) - wt / 2, -2 * R, wt, 2 * R, "$wheel", r=3)
    r._into = None


# ---- professional: the real boot's contour ----------------------------------------------------------------------
def pro_boot(s, H):
    return spline([(-66, H + 3), (-50, H - 2), (-26, H + 2), (-12, H + 6), (-8, -132), (0, -114), (18, -100),
                   (42, -93), (64, -89), (79, -78), (84, s - 18), (60, s - 7), (0, s - 8), (-40, s - 10),
                   (-68, s - 12), (-70, s - 26), (-62, -96), (-62, -124)], 5, closed=True)


def draw_professional(r, P):
    s, H, R = P["sole"], P["H"], P["R"]
    part(r, P, "plate")
    r.poly(fillet([(-68, s - 2), (76, s - 2), (82, s + 3), (76, s + 7), (-68, s + 7)], [1, 2, 2, 2, 2], 3), "$metal")
    for x in P["ax"]:
        r.poly(fillet([(x - 15, s + 5), (x + 15, s + 5), (x + 5, -R + 3), (x - 5, -R + 3)], 2, 3), "$metal")
    r.poly(fillet([(74, s + 2), (84, s - 2), (89, s + 7), (79, s + 12)], 1, 3), "$metal")
    r.poly(fillet([(76, s + 9), (93, s + 1), (100, s + 13), (81, s + 22)], [2, 3, 5, 5], 4), "$stop")
    part(r, P, "body")
    boot = pro_boot(s, H)
    r.poly(boot, "$boot")
    r.poly(clip(boot, [(-300, s - 21), (300, s - 21), (300, 0), (-300, 0)]), "$boot.shade", stroke="none")
    r.poly(clip(boot, [(-300, -300), (-56, -300), (-48, -100), (-40, 0), (-300, 0)]), "$boot.shade", stroke="none")
    for dx in (0, 16):
        r.poly(spline([(-34 + dx, s - 22), (-26 + dx, -90), (-14 + dx, -109 + 0.45 * dx), (-7 + dx, -105 + 0.45 * dx),
                       (-18 + dx, -86), (-25 + dx, s - 22)], 4, closed=True), "$stripe", stroke="none")
    r.poly(clip(boot, [(-300, H - 20), (300, H - 20), (300, H + 9), (-300, H + 9)]), "$lace", stroke="none")
    r.poly(fillet([(-74, s - 14), (-30, s - 13), (0, s - 9), (87, s - 9), (87, s - 1), (-24, s - 1), (-72, s - 1)],
                  [2, 6, 6, 3, 3, 2, 2], 4), "$sole")
    bars(r, [(-19, -140), (-15, -127), (-7, -113), (9, -100)], 6, 2.2, 30)
    r.poly(spline([(40, -87), (58, -84), (70, -75), (57, -79), (41, -83)], 4, closed=True), "$gloss", stroke="none")
    for pid in ("wheel_1", "wheel_2", "wheel_3", "wheel_4"):
        part(r, P, pid)
        x, y = joints(P)[pid]
        far = pid in ("wheel_3", "wheel_4")
        r.circle(x, y, R, "$wheel.shade" if far else "$wheel")
        if not far:
            r.circle(x, y, 0.58 * R, "$metal")
            for k in range(5):
                a = math.radians(-90 + 72 * k)
                r.circle(x + 0.36 * R * math.cos(a), y + 0.36 * R * math.sin(a), 1.7, "$line", stroke="none")


def front_professional(r, P):
    s, H, R, fw, wt = P["sole"], P["H"], P["R"], P["fw"], P["wt"]
    r.on("plate", "front")
    r.rect(-24, -R - 3, 48, 6, "$metal")
    r.poly(fillet([(-17, s - 2), (17, s - 2), (17, s + 6), (8, -R + 4), (-8, -R + 4), (-17, s + 6)], 2, 3), "$metal")
    r.ellipse(0, s + 14, 10, 9, "$stop")
    r.on("body", "front")
    boot = spline([(-22, H + 2), (0, H - 2), (22, H + 2), (21, -128), (24, -104), (31, -84), (32, s - 16),
                   (28, s - 6), (-28, s - 6), (-32, s - 16), (-31, -84), (-24, -104), (-21, -128)], 5, closed=True)
    r.poly(boot, "$boot")
    r.poly(clip(boot, [(13, -300), (300, -300), (300, 0), (20, 0), (17, -90)]), "$boot.shade", stroke="none")
    r.poly(clip(boot, [(-300, H - 20), (300, H - 20), (300, H + 9), (-300, H + 9)]), "$lace", stroke="none")
    r.poly(fillet([(-34, s - 9), (34, s - 9), (33, s - 1), (-33, s - 1)], 3, 3), "$sole")
    bars(r, [(0, -140), (0, -128), (0, -116), (0, -104)], 9, 2.2, 0)
    r.poly(spline([(-23, -74), (-20, -86), (-15, -92), (-17, -82), (-20, -73)], 4, closed=True), "$gloss",
           stroke="none")
    r.on("plate", "front")
    for sx in (-1, 1):
        r.rrect(sx * (fw - wt / 2) - wt / 2, -2 * R, wt, 2 * R, 3, "$wheel")
    r._into = None


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
FRONT = {"rounded": front_rounded, "simple": front_simple, "professional": front_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Roller skate", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    r.data["parts"].sort(key=lambda p: list(SKELETON).index(p["id"]))
    r.ground()  # before the toe-on drawings, so those stay centred on x 0
    FRONT[style](r, P)
    for pid in ("wheel_1", "wheel_2", "wheel_3", "wheel_4"):  # toe-on wheels sit on the plate: drive turns wheel parts
        next(p for p in r.data["parts"] if p["id"] == pid).setdefault("swaps", {})["front"] = {"shapes": []}
    x0, y0, x1, y1 = bounds(r.shapes())
    cm = REAL_L / (x1 - x0)
    r.view("side", {})
    r.view("front", {"body": {"swap": "front", "z": 0}, "plate": {"swap": "front", "z": 1},
                     **{f"wheel_{i}": {"swap": "front"} for i in (1, 2, 3, 4)}})
    r.asset(style=style, size_cm={"h": round(cm * (y1 - y0), 1), "w": REAL_L, "d": round(cm * 2 * P["fw"] + 0.5, 1)},
            **META)
    for name, per in VARIANTS.items():
        r.variant("colour", name, colours=per[style])
    # worn: naming the drawings makes fit measure the toe-on box in the front view, not the longer side drawing
    seen = ("body", "plate")
    r.state("worn", {pid: "plain" for pid in seen})
    r.state("worn@front", {pid: "front" for pid in seen})
    r.wear("foot_r", "bottom", fit=WEAR_FIT[style], spot=(0, P["sole"]), pair=("foot_r", "foot_l"), pair_state="worn")
    r.data["description"] = (
        f"{style.capitalize()} red quad roller skate: {LOOK[style]}; side view with the toe to the right (the two near "
        "wheels, the far two just behind) and front view toe-on (two wheels, the toe stop between them); colour "
        f"variants {', '.join(VARIANTS)}. Rolls with spinning wheels (drive). " + r.wear_text() + " The wearer stands "
        "on the boot's sole and the wheels reach below that.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "roller_skate"),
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
        sheet.save(os.path.join(a.out, f"roller_skate-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
