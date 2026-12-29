#!/usr/bin/env python3
""""bellhop bell" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the dome and its rim) + base (the wooden foot, behind the rim) + button (the plunger on
  top, its stem behind the dome so a press slides it in) + piece_1 / piece_2 (ring lines left / right, drawn only in
  the "ringing" state), the same in every style;
- ``PROPS``: proportions per style (dome, rim, base, button, ring lines);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded a half-egg dome on pills, simple a faceted dome
  on straight blocks with chord shades, professional a real-ratio contour with a flared rim, a turned foot, a hard
  shade band and a gloss streak);
- ``build(style)``: skeleton + drawing + metadata + the side view + states (rest, pressed, ringing).

    python scripts/dev/assets/items/bellhop_bell.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/bellhop_bell.py --style simple --save

Drawn side. Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left. Default motion shake.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, in_px, shade_split, soft, spline, thick  # noqa: E402

HEIGHT_CM = 6.5
META = dict(id="bellhop_bell", name="bellhop bell", emoji="1F6CE FE0F", group="travel_places", subgroup="hotel",
            tags=["bell", "bellhop", "hotel", "reception", "service", "desk", "counter", "ring", "ding"],
            kind="object", template="object_rigid", drawn="side", main="bell", tier=3,
            aliases=["service bell", "reception bell", "desk bell", "call bell", "counter bell"])

SKELETON = {"body": (None, 0, "body"), "base": ("body", -1, None), "button": ("body", -2, None),
            "piece_1": ("body", 4, None), "piece_2": ("body", 4, None)}

# DW / DT / DB dome half width, top, bottom; RW / RT / RB rim; BW / BT base half width, top; KW / KT / KB button half
# width, top, bottom; SW stem half width; PRESS travel; AR / AS / AW ring lines' radius, step, thickness
PROPS = {
    "rounded": {"DW": 66, "DT": -94, "DB": -28, "RW": 73, "RT": -38, "RB": -21, "BW": 82, "BT": -25,
                "KW": 19, "KT": -124, "KB": -106, "SW": 8, "PRESS": 9, "AR": 101, "AS": 25, "AW": 8},
    "simple": {"DW": 65, "DT": -92, "DB": -30, "RW": 72, "RT": -36, "RB": -22, "BW": 82, "BT": -22,
               "KW": 17, "KT": -120, "KB": -106, "SW": 7, "PRESS": 9, "AR": 98, "AS": 21, "AW": 7},
    "professional": {"DW": 62, "DT": -90, "DB": -32, "RW": 71, "RT": -30, "RB": -24, "BW": 76, "BT": -17,
                     "KW": 12, "KT": -113, "KB": -105, "SW": 4, "PRESS": 9, "AR": 94, "AS": 13, "AW": 4},
}
ARC_Y = -40


def joints(P):
    a = math.radians(38)
    ax, ay = P["AR"] * math.cos(a), ARC_Y - P["AR"] * math.sin(a)
    return {"body": (0.0, ARC_Y), "base": (0.0, P["BT"]), "button": (0.0, P["DT"]),
            "piece_1": (-ax, ay), "piece_2": (ax, ay)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def mirror(right):
    """A closed outline from the right half (top -> bottom), the left half mirrored back up."""
    return [list(p) for p in right] + [[-x, y] for x, y in reversed(right) if x > 0]


def side_shade(edge, depth):
    """The dome's right-hand shade: from a point at the top of ``edge`` to ``depth`` wide where it meets the rim."""
    n = len(edge) - 1
    inner = [(x - depth * math.sin(math.pi / 2 * i / n), y) for i, (x, y) in enumerate(edge)]
    return [list(p) for p in edge] + [list(p) for p in reversed(inner[1:])]


def ring_line(P, k, side, n=7):
    """Ring line k (0, 1) on side -1 (left) / 1 (right): a short arc up beside the dome."""
    rad, a0, a1 = P["AR"] + k * P["AS"], 20 + 3 * k, 56 - 3 * k
    pts = []
    for i in range(n):
        a = math.radians(a0 + (a1 - a0) * i / (n - 1))
        pts.append((side * rad * math.cos(a), ARC_Y - rad * math.sin(a)))
    return pts


def rings(r, J, P, one):
    for pid, side in (("piece_1", -1), ("piece_2", 1)):
        part(r, J, pid)
        r.draw("wave")
        for k in (0, 1):
            one(ring_line(P, k, side))
        r.draw()


def draw_rounded(r, J, P):
    part(r, J, "button")
    r.capsule([0, P["KB"] - 4], [0, P["DT"] + 14], P["SW"], fill="$button")
    r.ellipse(0, (P["KT"] + P["KB"]) / 2, P["KW"], (P["KB"] - P["KT"]) / 2, "$button")
    part(r, J, "base")
    r.rrect(-P["BW"], P["BT"], 2 * P["BW"], -P["BT"], 12, "$base")
    part(r, J, "body")
    w, h = P["DW"], P["DB"] - P["DT"]
    dome = [[w * math.cos(math.radians(a)), P["DB"] - h * math.sin(math.radians(a))] for a in range(0, 181, 9)]
    r.poly(soft(dome, 6, count=40), "$bell", smooth=True)
    edge = [((w - 6) * math.cos(math.radians(a)), P["DB"] - (h - 6) * math.sin(math.radians(a)))
            for a in range(72, -1, -6)]
    r.poly(side_shade(edge, 17), "$bell.shade", stroke="none")
    r.rrect(-P["RW"], P["RT"], 2 * P["RW"], P["RB"] - P["RT"], (P["RB"] - P["RT"]) / 2, "$rim")
    rings(r, J, P, lambda pts: r.poly(thick(pts, P["AW"]), "$sound"))


def chorded(r, pts, fill, a, b):
    r.poly(pts, fill)
    _, dark = shade_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, fill + ".shade", stroke="none")


def draw_simple(r, J, P):
    part(r, J, "button")
    r.poly(box(-P["SW"], P["KB"] - 4, P["SW"], P["DT"] + 14), "$button")
    k, t, b = P["KW"], P["KT"], P["KB"]
    r.poly([[-k + 6, t], [k - 6, t], [k, t + 6], [k, b], [-k, b], [-k, t + 6]], "$button")
    part(r, J, "base")
    w = P["BW"]
    chorded(r, [[-w + 7, P["BT"] - 4], [w - 7, P["BT"] - 4], [w, 0], [-w, 0]], "$base", (w - 34, 2), (w - 16, -30))
    part(r, J, "body")
    w, t, b = P["DW"], P["DT"], P["DB"]
    dome = mirror([(24, t), (47, t + 13), (61, t + 35), (w, b)])
    chorded(r, dome, "$bell", (16, b + 6), (56, t + 6))
    w = P["RW"]
    chorded(r, box(-w, P["RT"], w, P["RB"]), "$rim", (w - 36, P["RB"] + 2), (w - 20, P["RT"] - 2))
    rings(r, J, P, lambda pts: r.poly(thick(pts[::3], P["AW"], join="mitre", cap="butt"), "$sound"))


def draw_professional(r, J, P):
    part(r, J, "button")
    r.poly(box(-P["SW"], P["KB"] - 3, P["SW"], P["DT"] + 14), "$button")
    r.rrect(-P["KW"], P["KT"], 2 * P["KW"], P["KB"] - P["KT"], 3.5, "$button")
    r.poly(box(3, P["KT"] + 2, P["KW"] - 2, P["KB"] - 2), "$button.shade", stroke="none")
    part(r, J, "base")
    w, t = P["BW"], P["BT"]
    r.poly(box(-w + 24, P["RB"] - 6, w - 24, t + 6), "$base")
    r.poly(soft([[-w + 9, t], [w - 9, t], [w - 3, -9], [w, -7], [w, 0], [-w, 0], [-w, -7], [-w + 3, -9]], 2,
                count=60), "$base")
    r.poly(box(-w + 3, -4.5, w - 3, -1.5), "$base.shade", stroke="none")
    part(r, J, "body")
    w, t, b = P["DW"], P["DT"], P["DB"]
    right = spline([(0, t), (20, t + 3), (38, t + 12), (52, t + 27), (59, t + 43), (w, b), (66, P["RT"] + 2)],
                   per=6, closed=False)
    r.poly(mirror(right), "$bell")
    edge = [(x - 1.5, y) for x, y in right if t + 6 <= y <= b]
    r.poly(side_shade(edge, 13), "$bell.shade", stroke="none")
    gloss = crescent(0, b, w - 9, b - t - 9, 198, 243, 7)
    r.poly(gloss, "$bell.light", stroke="none")
    r.rrect(-P["RW"], P["RT"], 2 * P["RW"], P["RB"] - P["RT"], 3, "$rim")
    r.poly(soft([[-12, t + 4], [-10, t - 4], [10, t - 4], [12, t + 4]], 2, count=20), "$rim")
    rings(r, J, P, lambda pts: r.poly(thick(pts, P["AW"]), "$sound"))


COLOURS = {
    "rounded": {"bell": "#ffd23f", "rim": "#f0b040", "button": "#f0b040", "base": "#b5703a", "sound": "#fff3dc",
                "line": "#5a3a10"},
    "simple": {"bell": "#ffd23f", "rim": "#f0b040", "button": "#f0b040", "base": "#b5703a", "sound": "#fff3dc",
               "line": "#8a6418"},
    "professional": {"bell": "#e2b843", "rim": "#c9962f", "button": "#c9962f", "base": "#975f3c",
                     "sound": "#f8efdc", "line": "#5a4719"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the bellhop bell: the shared skeleton and metadata, that style's drawing, the view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bellhop bell", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    wide = round(2 * P["BW"] * HEIGHT_CM / -P["KT"], 1)
    r.asset(style=style, size_cm={"h": HEIGHT_CM, "w": wide, "d": wide}, **META)
    r.view("side", {})
    for name, press, wave in (("rest", 0, "plain"), ("pressed", P["PRESS"], "plain"),
                              ("ringing", P["PRESS"], "wave")):
        r.state(name, {"button": {"y": in_px(press)}, "piece_1": {"swap": wave}, "piece_2": {"swap": wave}})
    r.data["description"] = (
        f"{style.capitalize()} hotel reception bell seen from the side: a golden dome with a darker gold rim on a "
        "round brown wooden foot, a push button on top (part button: a hand or finger that rings it aims here). "
        "Stands on a counter or desk. States rest, pressed (the button pushed in) and ringing (button in, cream "
        "ring lines either side); the default shake motion rattles it.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3",
                                                  "bellhop_bell"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bellhop_bell-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
