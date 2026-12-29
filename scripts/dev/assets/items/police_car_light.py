#!/usr/bin/env python3
"""police car light (a rotating beacon) in every style (rounded, simple, professional) from one shared structure
(the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the grey housing on the ground) + collar (the silver ring) + screen (the clear dome) +
  rotor (reflector and lamp inside the dome, pivot on its upright axis) + glow / glow_2 (halo and rays on the left /
  right, behind the dome), the same in every style;
- ``PROPS``: proportions per style (housing, collar, dome, reflector, lamp, rays);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded an egg dome on fat pills, simple a faceted dome on
  cut blocks with chord shades, professional a real-ratio contour with lens ribs, a hard shade and a gloss streak);
- ``build(style)``: skeleton + drawing + metadata + the side view + states (on, off) + colour variants.

    python scripts/dev/assets/items/police_car_light.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/police_car_light.py --style simple --save

Drawn side, lit at rest. Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left. Default
motion beacon: the two glows flash in turn, so the light sweeps from side to side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, shade_split, soft, spline  # noqa: E402

HEIGHT_CM = 15.0      # the beacon itself, without its rays
META = dict(id="police_car_light", name="police car light", emoji="1F6A8", group="travel_places",
            subgroup="transport-ground", template="object_rigid", kind="object", drawn="side", main="dome", tier=2,
            tags=["beacon", "siren", "police", "emergency", "warning light", "alarm", "alert", "light", "rotor",
                  "revolving"],
            aliases=["siren light", "emergency light", "rotating beacon", "blue light", "flashing light"])

SKELETON = {"body": (None, 0, "body"), "screen": ("body", -1, "screen"), "collar": ("body", 1, None),
            "rotor": ("screen", 1, None)}

# BW / BT housing half width, top; CW / CT / CB collar half width, top, bottom; DW / DT / DB dome half width, top,
# bottom; RW / RT / RB reflector half width, top, bottom; LW / LT / LB lamp; GX / GY / GR glow centre, halo radius;
# RAY rays: inner radius, length, half thickness (base, tip)
PROPS = {
    "rounded": {"BW": 68, "BT": -30, "CW": 59, "CT": -42, "CB": -26, "DW": 50, "DT": -134, "DB": -32,
                "RW": 21, "RT": -104, "RB": -48, "LW": 9, "LT": -94, "LB": -60, "GX": 20, "GY": -80, "GR": 36,
                "RAY": (72, 24, 5.5, 5.5)},
    "simple": {"BW": 66, "BT": -28, "CW": 56, "CT": -40, "CB": -26, "DW": 47, "DT": -134, "DB": -32,
               "RW": 20, "RT": -106, "RB": -46, "LW": 8, "LT": -95, "LB": -57, "GX": 19, "GY": -80, "GR": 36,
               "RAY": (70, 25, 6.0, 3.6)},
    "professional": {"BW": 60, "BT": -24, "CW": 50, "CT": -33, "CB": -22, "DW": 43, "DT": -134, "DB": -28,
                     "RW": 18, "RT": -108, "RB": -40, "LW": 6, "LT": -92, "LB": -58, "GX": 17, "GY": -80, "GR": 34,
                     "RAY": (66, 25, 3.2, 1.8)},
}
RAY_ANGLES = (12, 42, 72)       # above the horizontal, each side


def joints(P):
    return {"body": (0.0, 0.0), "screen": (0.0, P["DB"]), "collar": (0.0, P["CB"]),
            "rotor": (0.0, (P["RT"] + P["RB"]) / 2)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1, cut=0.0):
    if not cut:
        return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    return [[x0 + cut, y0], [x1 - cut, y0], [x1, y0 + cut], [x1, y1 - cut], [x1 - cut, y1], [x0 + cut, y1],
            [x0, y1 - cut], [x0, y0 + cut]]


def mirror(right):
    """A closed outline from the right half (top -> bottom), the left half mirrored back up."""
    return [list(p) for p in right] + [[-x, y] for x, y in reversed(right) if x > 0]


def chorded(r, pts, fill, a, b):
    r.poly(pts, fill)
    _, dark = shade_split(pts, a, b, least=5)
    if dark:
        r.poly(dark, fill + ".shade", stroke="none")


def lit_and_off(r, one):
    """The part's lit drawing (rest) and its dull one (state off): ``one(suffix)`` draws with "$<slot><suffix>"."""
    one("")
    r.draw("off")
    one("_off")
    r.draw()


def draw_rounded(r, J, P):
    part(r, J, "screen")
    w, t, b = P["DW"], P["DT"], P["DB"]

    def dome(k):
        r.poly(soft([[-w + 1, b], [-w, t + 44], [-w + 13, t + 13], [-16, t], [16, t], [w - 13, t + 13], [w, t + 44],
                     [w - 1, b]], 24, count=48), f"$dome{k}", smooth=True)
        r.poly(crescent(-4, -76, w - 3, 50, -48, 52, 15), f"$dome{k}.shade", smooth=True, stroke="none")
    lit_and_off(r, dome)
    part(r, J, "rotor")

    def lamp(k):
        r.rrect(-P["RW"], P["RT"], 2 * P["RW"], P["RB"] - P["RT"], P["RW"] * 0.8, f"$mirror{k}", stroke="none")
        r.capsule([0, P["LT"] + P["LW"]], [0, P["LB"] - P["LW"]], P["LW"], fill=f"$lamp{k}", stroke="none")
    lit_and_off(r, lamp)
    part(r, J, "body")
    r.rrect(-P["BW"], P["BT"], 2 * P["BW"], -P["BT"], 13, "$housing")
    part(r, J, "collar")
    r.rrect(-P["CW"], P["CT"], 2 * P["CW"], P["CB"] - P["CT"], (P["CB"] - P["CT"]) / 2, "$metal")


def draw_simple(r, J, P):
    part(r, J, "screen")
    w, t, b = P["DW"], P["DT"], P["DB"]
    outline = mirror([(20, t), (39, t + 14), (w, t + 36), (w, b)])

    def dome(k):
        chorded(r, outline, f"$dome{k}", (12, b + 4), (w + 4, t + 32))
    lit_and_off(r, dome)
    part(r, J, "rotor")

    def lamp(k):
        r.poly(box(-P["RW"], P["RT"], P["RW"], P["RB"], 6), f"$mirror{k}", stroke="none")
        r.poly(box(-P["LW"], P["LT"], P["LW"], P["LB"], 3), f"$lamp{k}", stroke="none")
    lit_and_off(r, lamp)
    part(r, J, "body")
    w, t = P["BW"], P["BT"]
    chorded(r, [[-w + 8, t], [w - 8, t], [w, 0], [-w, 0]], "$housing", (w - 38, 2), (w - 14, t - 2))
    part(r, J, "collar")
    w = P["CW"]
    chorded(r, box(-w, P["CT"], w, P["CB"], 2), "$metal", (w - 34, P["CB"] + 2), (w - 20, P["CT"] - 2))


def draw_professional(r, J, P):
    part(r, J, "screen")
    w, t, b = P["DW"], P["DT"], P["DB"]
    right = spline([(0, t), (16, t + 2.5), (29, t + 11), (37.5, t + 25), (41, t + 42), (w, b)], per=6, closed=False)

    def dome(k):
        r.poly(mirror(right), f"$dome{k}")
        edge = [(x - 1.2, y) for x, y in right if y >= t + 9]
        n = len(edge) - 1
        inner = [(x - 13 * math.sin(math.pi / 2 * min(1.0, 1.6 * i / n)), y) for i, (x, y) in enumerate(edge)]
        r.poly([list(p) for p in edge] + [list(p) for p in reversed(inner[1:])], f"$dome{k}.shade", stroke="none")
        r.poly(box(-w + 2, b - 14, w - 2, b - 11), f"$dome{k}.shade", stroke="none")
        r.poly(soft([[-34, -52], [-34.5, -90], [-29, -110], [-22, -119], [-25, -108], [-28, -90], [-28.5, -52]], 1.5,
                    count=40), f"$dome{k}.light", stroke="none")
    lit_and_off(r, dome)
    part(r, J, "rotor")

    def lamp(k):
        r.poly(soft([[-P["RW"], P["RT"] + 10], [-P["RW"] + 9, P["RT"]], [P["RW"] - 9, P["RT"]],
                     [P["RW"], P["RT"] + 10], [P["RW"], P["RB"] - 16], [P["RW"] - 9, P["RB"] - 8],
                     [-P["RW"] + 9, P["RB"] - 8], [-P["RW"], P["RB"] - 16]], 3, count=48), f"$mirror{k}",
               stroke="none")
        r.poly(box(-7, P["LB"], 7, P["RB"] + 4), "$metal", stroke="none")
        r.capsule([0, P["LT"] + P["LW"]], [0, P["LB"]], P["LW"], fill=f"$lamp{k}", stroke="none")
    lit_and_off(r, lamp)
    part(r, J, "body")
    w, t = P["BW"], P["BT"]
    r.poly(soft([[-w + 7, t], [w - 7, t], [w - 1, -8], [w, -6], [w, 0], [-w, 0], [-w, -6], [-w + 1, -8]], 2,
                count=60), "$housing")
    r.poly([[w - 24, t + 1.5], [w - 8, t + 1.5], [w - 2.5, -8], [w - 24, -8]], "$housing.shade", stroke="none")
    r.poly(box(-w + 1.5, -6.5, w - 1.5, -1.5), "$housing.shade", stroke="none")
    part(r, J, "collar")
    w = P["CW"]
    r.rrect(-w, P["CT"], 2 * w, P["CB"] - P["CT"], 3, "$metal")
    r.poly(box(-w + 3, P["CB"] - 4, w - 3, P["CB"] - 1.4), "$metal.shade", stroke="none")


def drawn_size(P):
    """Real size of the drawn box at rest, rays included, so the beacon itself stands HEIGHT_CM tall."""
    r0, length, _a, tip = P["RAY"]
    cm, reach = HEIGHT_CM / -P["DT"], r0 + length
    return {"h": round((-P["GY"] + reach * math.sin(math.radians(RAY_ANGLES[-1])) + tip) * cm, 1),
            "w": round(2 * (reach * math.cos(math.radians(RAY_ANGLES[0])) + tip) * cm, 1),
            "d": round(2 * P["BW"] * cm, 1)}


def glows(r, P, style):
    """One glow per side: a halo and three rays fanned from the dome, hidden in state off. They shrink back behind the
    dome when the beacon clip dims them."""
    r0, length, a, b = P["RAY"]
    for pid, side in (("glow", -1), ("glow_2", 1)):
        r.glow((side * P["GX"], P["GY"]), P["GR"], "$light", states=("on",), rays=0, rest=True, parent="body", pid=pid)
        gp = next(p for p in r.data["parts"] if p["id"] == pid)
        rays = []
        for deg in RAY_ANGLES:
            c, s = side * math.cos(math.radians(deg)), -math.sin(math.radians(deg))
            p, q = (r0 * c, P["GY"] + r0 * s), (((r0 + length) * c), P["GY"] + (r0 + length) * s)
            if style == "simple":
                rays.append({"shape": "poly", "points": [[round(p[0] - s * a, 2), round(p[1] + c * a, 2)],
                                                         [round(q[0] - s * b, 2), round(q[1] + c * b, 2)],
                                                         [round(q[0] + s * b, 2), round(q[1] - c * b, 2)],
                                                         [round(p[0] + s * a, 2), round(p[1] - c * a, 2)]],
                             "fill": "$light", "stroke": "none"})
            else:
                rays.append({"shape": "capsule", "a": [round(v, 2) for v in p], "b": [round(v, 2) for v in q],
                             "r": a, "r2": b, "fill": "$light", "stroke": "none"})
        gp["shapes"] = gp["shapes"] + [dict(x) for x in rays]
        gp["swaps"]["on"]["shapes"] = gp["swaps"]["on"]["shapes"] + rays


COLOURS = {
    "rounded": {"dome": "#f0453a", "dome_off": "#c23a34", "mirror": "#ffa28c", "mirror_off": "#d9756c",
                "lamp": "#fff3b0", "lamp_off": "#e6d9d6", "housing": "#66707f", "metal": "#b8c4d2",
                "light": "#ff6a5a", "line": "#5a1410"},
    "simple": {"dome": "#e8443a", "dome_off": "#bd3a33", "mirror": "#ff9c86", "mirror_off": "#d4726a",
               "lamp": "#fff0a0", "lamp_off": "#e2d6d3", "housing": "#66707f", "metal": "#b8c4d2",
               "light": "#ff6a5a", "line": "#94261f"},
    "professional": {"dome": "#c94a3f", "dome_off": "#a03f37", "mirror": "#ec9a86", "mirror_off": "#bd7067",
                     "lamp": "#fbefb0", "lamp_off": "#dcd2cf", "housing": "#626a76", "metal": "#c4cad1",
                     "light": "#e2685a", "line": "#501d19"},
}
VARIANTS = {
    "blue": {"rounded": {"dome": "#3d8bff", "dome_off": "#3a6cc0", "mirror": "#9cc8ff", "mirror_off": "#7fa3dc",
                         "light": "#5aa0ff", "line": "#143468"},
             "simple": {"dome": "#3d8bff", "dome_off": "#3a6cc0", "mirror": "#9cc8ff", "mirror_off": "#7fa3dc",
                        "light": "#5aa0ff", "line": "#1f4f99"},
             "professional": {"dome": "#3a7cc4", "dome_off": "#35639a", "mirror": "#94bce6", "mirror_off": "#7597bf",
                              "light": "#5a97dc", "line": "#17324f"}},
    "amber": {"rounded": {"dome": "#ff9a2e", "dome_off": "#cf7d2c", "mirror": "#ffd08a", "mirror_off": "#e0aa70",
                          "light": "#ffa53a", "line": "#5e2f0a"},
              "simple": {"dome": "#ff9a2e", "dome_off": "#cf7d2c", "mirror": "#ffd08a", "mirror_off": "#e0aa70",
                         "light": "#ffa53a", "line": "#95500f"},
              "professional": {"dome": "#d9843a", "dome_off": "#b06c33", "mirror": "#f0be86", "mirror_off": "#cc9c6c",
                               "light": "#e6994f", "line": "#573517"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the police car light: the shared skeleton and metadata, that style's drawing, states, variants."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Police car light", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.asset(style=style, size_cm=drawn_size(P), **META)
    r.view("side", {})
    for name, swap in (("on", "plain"), ("off", "off")):
        r.state(name, {"screen": {"swap": swap}, "rotor": {"swap": swap}})
    glows(r, P, style)
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    r.data["description"] = (
        f"{style.capitalize()} police car light: a rotating emergency beacon, a clear red dome with a lamp and "
        "reflector inside on a grey housing with a silver collar. Lit at rest with rays and a halo; states on and off "
        "(dull dome, no light); colour variants blue and amber. The default beacon motion flashes the left and right "
        "glow in turn, the rotor motion turns the reflector (part rotor). Stands on its flat foot: on a car roof, a "
        "desk or a wall top.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I4",
                                                  "police_car_light"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"police_car_light-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
