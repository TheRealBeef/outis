#!/usr/bin/env python3
"""aerial_tramway (a cable car cabin hanging by its arm from a roller carriage on a rope) in every style (rounded,
simple, professional) from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the carriage frame, its joint at the pin the cabin hangs from) + cable (the length of rope
  it rides on) + wheel_1 / wheel_2 (rollers on top of the rope, joints at their axles) + prop (drawing-less: the
  pin everything below swings about; the clips that stretch a prop then leave the cabin its shape) with the hanger, cabin,
  windows, door (one sliding door over a dark doorway) and deck (drawing-less: the cabin floor
  in the doorway, a spot to stand on);
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the side view + states + colour variants.

    python scripts/dev/assets/items/aerial_tramway.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/aerial_tramway.py --style simple --save

States: ``off`` (the rest drawing), ``on`` (windows lit, lamp glowing), ``open`` (door slid back), ``car`` (the cabin on
its carriage, no rope) and ``rope`` (the rope alone). The rope belongs to the rig, so it travels with a driving cabin:
for a cabin gliding along a still rope, lay ``rope`` copies end to end and drive one ``car`` copy in front of them.

Rig coords: y down, cabin floor at y 0, x 0 under the pin; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, in_px, shade_split, spline, split_pieces  # noqa: E402

META = dict(id="aerial_tramway", name="aerial tramway", emoji="1F6A1", group="travel_places", subgroup="transport-air",
            tags=["aerial tramway", "cable car", "cableway", "gondola", "ropeway", "ski lift", "mountain", "cabin",
                  "transport"],
            kind="vehicle", template="object_rigid", size_cm={"h": 680, "w": 780}, drawn="side", main="body", tier=2,
            aliases=["cable car", "gondola lift", "ropeway"],
            ground=[0, 0])  # it hangs: a state without the cabin keeps its height above the ground

SKELETON = {"body": (None, 3, "body"), "cable": ("body", -2, None),
            "wheel_1": ("body", 4, "wheel_1"), "wheel_2": ("body", 4, "wheel_2"),
            "prop": ("body", 1, "prop"), "cabin": ("prop", 1, None), "hanger": ("prop", 0, None), "windows": ("prop", 2, None),
            "door": ("prop", 3, "door"), "deck": ("prop", 2, None)}
CAR = ("body", "wheel_1", "wheel_2", "cabin", "hanger", "windows", "door")

# rig px: hw = half cabin width (widest), T = roof top, rf = lower edge of the roof cap, win = window top / bottom,
# band = stripe top / bottom, dw = door width, px = pin y, cy / ch = rope centre y / half thickness, cl = half rope
# length, R = roller radius, wx = roller |x|
PROPS = {
    "rounded": {"hw": 86, "T": -96, "rf": -82, "win": (-73, -41), "band": (-33, -23), "dw": 34, "py": -156,
                "cy": -178, "ch": 4, "cl": 120, "R": 16, "wx": 31},
    "simple": {"hw": 86, "T": -94, "rf": -82, "win": (-74, -40), "band": (-32, -22), "dw": 32, "py": -158,
               "cy": -180, "ch": 3.5, "cl": 120, "R": 15, "wx": 30},
    "professional": {"hw": 84, "T": -90, "rf": -81, "win": (-74, -37), "band": (-31, -25), "dw": 30, "py": -162,
                     "cy": -182, "ch": 2.2, "cl": 120, "R": 12.5, "wx": 28},
}


def joints(P):
    y = P["cy"] - P["ch"] - P["R"]
    return {"body": (0.0, float(P["py"])), "cable": (0.0, float(P["cy"])), "wheel_1": (-P["wx"], y),
            "wheel_2": (P["wx"], y), "prop": (0.0, float(P["py"])), "cabin": (0.0, 0.0), "hanger": (0.0, float(P["py"])),
            "windows": (0.0, float(P["win"][1])), "door": (0.0, float(P["win"][0])), "deck": (0.0, -8.0)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def lay(r, hull, window, fill, **kw):
    """A flat face of the cabin inside a convex window."""
    for pc in split_pieces(clip(hull, window)):
        r.poly(pc, fill, **{"stroke": "none", **kw})


def looks(r):
    """The glass by day (main drawing) and lit (drawing ``on``)."""
    for name, fill in ((None, "$window"), ("on", "$lamp")):
        r.draw(name)
        yield name, fill
    r.draw()


# ── rounded ───────────────────────────────────────────────────────────────
def draw_rounded(r, J, P):
    hw, T, w0, w1, dw = P["hw"], P["T"], *P["win"], P["dw"]
    part(r, J, "cable").rrect(-P["cl"], P["cy"] - P["ch"], 2 * P["cl"], 2 * P["ch"], P["ch"], "$rope")
    part(r, J, "body")
    y = J["wheel_1"][1]
    r.poly(even(fillet([(-P["wx"] - 13, y - 9), (P["wx"] + 13, y - 9), (P["wx"] + 13, y + 12), (15, P["py"] + 13),
                        (-15, P["py"] + 13), (-P["wx"] - 13, y + 12)], [10, 10, 12, 13, 13, 12]), 3), "$metal", smooth=True)
    r.circle(0, P["py"], 6.5, "$dark", stroke="none")
    for k in (1, 2):
        x, y = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(x, y, P["R"], "$tyre")
        tri = [(x + 9.5 * math.cos(a), y + 9.5 * math.sin(a)) for a in (-math.pi / 2, math.pi / 6, math.pi * 5 / 6)]
        r.poly(even(fillet(tri, 4), 2), "$hub", smooth=True, stroke="none")
    part(r, J, "prop")
    part(r, J, "hanger")
    r.poly(even(fillet([(-9, P["py"] - 6), (9, P["py"] - 6), (10, T - 18), (34, T + 8), (-34, T + 8), (-10, T - 18)],
                       [8, 8, 14, 5, 5, 14]), 3), "$metal", smooth=True)
    hull = even(fillet([(-hw + 8, T), (hw - 8, T), (hw, -46), (hw - 14, 0), (-hw + 14, 0), (-hw, -46)],
                       [24, 24, 30, 26, 26, 30]), 3)
    part(r, J, "cabin").poly(hull, "$body", smooth=True)
    lay(r, hull, box(-hw - 4, T - 4, hw + 4, P["rf"]), "$metal")
    lay(r, hull, box(-hw - 4, P["band"][0], hw + 4, P["band"][1]), "$band")
    lay(r, hull, box(-hw - 4, -10, hw + 4, 4), "$body.shade")
    r.rrect(-dw / 2, w0 - 3, dw, -9 - w0, 6, "$dark", stroke="none")
    r.ellipse(hw - 23, -17, 6, 5.5, "$lamp", stroke="none")
    part(r, J, "windows")
    for _name, fill in looks(r):
        for s in (-1, 1):
            a, b = dw / 2 + 8, hw - 12
            r.rrect(min(s * a, s * b), w0, b - a, w1 - w0, 11, fill, stroke="none")
    part(r, J, "door")
    for _name, fill in looks(r):
        r.rrect(-dw / 2, w0 - 3, dw, -9 - w0, 6, "$door", stroke="none")
        r.rrect(-dw / 2 + 7, w0 + 4, dw - 14, w1 - w0 - 2, 6, fill, stroke="none")


# ── simple ────────────────────────────────────────────────────────────────
def draw_simple(r, J, P):
    hw, T, w0, w1, dw = P["hw"], P["T"], *P["win"], P["dw"]
    part(r, J, "cable").rect(-P["cl"], P["cy"] - P["ch"], 2 * P["cl"], 2 * P["ch"], "$rope")
    part(r, J, "body")
    y = J["wheel_1"][1]
    frame = [(-P["wx"] - 10, y - 7), (P["wx"] + 10, y - 7), (P["wx"] + 10, y + 7), (12, P["py"] + 11),
             (-12, P["py"] + 11), (-P["wx"] - 10, y + 7)]
    r.poly(fillet(frame, 2, n=2), "$metal")
    r.rect(-5, P["py"] - 5, 10, 10, "$dark", stroke="none")
    for k in (1, 2):
        x, y = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(x, y, P["R"], "$tyre")
        r.poly(box(x - 7, y - 7, x + 7, y + 7), "$hub", stroke="none")
    part(r, J, "prop")
    part(r, J, "hanger")
    r.poly([(-7, P["py"] - 5), (7, P["py"] - 5), (9, T - 14), (36, T + 6), (-36, T + 6), (-9, T - 14)], "$metal")
    r.poly([(1, P["py"] + 8), (6, P["py"] + 8), (8, T - 14), (34, T + 5), (1, T + 5)], "$metal.shade", stroke="none")
    hull = fillet([(-hw + 14, T), (hw - 14, T), (hw - 4, P["rf"] - 1), (hw, -36), (hw - 14, 0), (-hw + 14, 0),
                   (-hw, -36), (-hw + 4, P["rf"] - 1)], 3, n=2)
    part(r, J, "cabin").poly(hull, "$body")
    for pc in split_pieces(shade_split(hull, (-hw * 0.3, 0), (hw, -52), least=6)[1]):
        r.poly(pc, "$body.shade", stroke="none")
    lay(r, hull, box(-hw - 4, T - 4, hw + 4, P["rf"]), "$metal")
    lay(r, hull, box(-hw - 4, P["band"][0], hw + 4, P["band"][1]), "$band")
    r.rect(-dw / 2, w0 - 3, dw, -5 - w0, "$dark", r=1, stroke="none")
    r.rect(hw - 23, -17, 11, 9, "$lamp", stroke="none")
    part(r, J, "windows")
    for _name, fill in looks(r):
        for s in (-1, 1):
            q = [(dw / 2 + 7, w0), (hw - 13, w0), (hw - 10, w1), (dw / 2 + 7, w1)]
            r.poly([(s * a, b) for a, b in q], fill, stroke="none")
    part(r, J, "door")
    for _name, fill in looks(r):
        r.rect(-dw / 2, w0 - 3, dw, -5 - w0, "$door", r=1, stroke="none")
        r.rect(-dw / 2 + 6, w0 + 3, dw - 12, w1 - w0 - 2, fill, stroke="none")


# ── professional ──────────────────────────────────────────────────────────
def draw_professional(r, J, P):
    hw, T, w0, w1, dw = P["hw"], P["T"], *P["win"], P["dw"]
    part(r, J, "cable").rect(-P["cl"], P["cy"] - P["ch"], 2 * P["cl"], 2 * P["ch"], "$metal.shade")
    part(r, J, "body")
    y = J["wheel_1"][1]
    wx, py = P["wx"], P["py"]
    r.poly(fillet([(-wx - 8, y - 5), (wx + 8, y - 5), (wx + 8, y + 5), (9, py + 8), (-9, py + 8), (-wx - 8, y + 5)],
                  [4, 4, 4, 6, 6, 4]), "$metal")
    r.poly([(wx + 5, y + 5), (7, py + 6), (-7, py + 6), (-10, py + 2), (4, py + 2), (wx - 7, y + 5)], "$metal.shade",
           stroke="none")
    r.circle(0, py, 4.5, "$dark", stroke="none")
    for k in (1, 2):
        x, y = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(x, y, P["R"], "$tyre")
        r.circle(x, y, P["R"] * 0.66, "$hub", stroke="none")
        for a in (45, 135):
            c, s = math.cos(math.radians(a)) * P["R"] * 0.5, math.sin(math.radians(a)) * P["R"] * 0.5
            r.capsule((x - c, y - s), (x + c, y + s), 1.7, fill="$tyre", stroke="none")
    part(r, J, "prop")
    part(r, J, "hanger")
    # An A-frame: two legs from the pin to a foot on the roof
    r.poly([(-6, py - 4), (6, py - 4), (34, T + 4), (-34, T + 4)], "$metal",
           holes=[[(0, py + 18), (16.5, T - 9), (-16.5, T - 9)]])
    r.poly([(3, py + 8), (6.5, py + 8), (33, T + 3), (28, T + 3)], "$metal.shade", stroke="none")
    right = spline([(0, T), (hw - 20, T), (hw - 8, T + 5), (hw - 3, P["rf"] + 6), (hw, -40), (hw - 4, -14),
                    (hw - 16, 0), (0, 0)], per=6, closed=False)
    right = [(x, min(0.0, max(T, y))) for x, y in right]
    hull = [*right, *[(-x, y) for x, y in reversed(right)][1:-1]]
    part(r, J, "cabin").poly(hull, "$body")
    lay(r, hull, box(-hw - 4, -10, hw + 4, 4), "$body.shade")
    lay(r, hull, box(-hw - 4, T - 4, hw + 4, P["rf"]), "$metal", stroke=None)
    lay(r, hull, box(-hw - 4, P["band"][0], hw + 4, P["band"][1]), "$band", stroke=None)
    r.rrect(-hw + 14, P["rf"] + 2.2, 44, 3, 1.5, "$body.light", stroke="none")
    r.rect(-dw / 2, w0 - 3, dw, -4 - w0, "$dark", r=2, stroke="none")
    r.rrect(hw - 22, -20, 12, 6.5, 3, "$lamp")
    part(r, J, "windows")
    for _name, fill in looks(r):
        for s in (-1, 1):
            a, m, b = dw / 2 + 5, 45, hw - 9
            for q in ([(a, w0), (m - 2, w0), (m - 2, w1), (a, w1)], [(m + 2, w0), (b - 2, w0), (b + 2, w1), (m + 2, w1)]):
                q = [(s * x, yy) for x, yy in q]
                r.poly(fillet(q, 3, n=3), fill)
                x = min(p[0] for p in q) + 5
                r.poly([(x + 5, w0 + 4), (x + 11, w0 + 4), (x + 5, w1 - 7), (x, w1 - 7)], "#ffffff", stroke="none",
                       opacity=0.6)
    part(r, J, "door")
    for _name, fill in looks(r):
        r.rect(-dw / 2, w0 - 3, dw, -4 - w0, "$door", r=2)
        for s in (-1, 1):
            r.rrect(s * 7.6 - 4.6, w0 + 3, 9.2, w1 - w0 - 2, 2.5, fill)
        r.rect(-1.6, w0 - 1, 3.2, -8 - w0, "$door.shade", stroke="none")


COLOURS = {
    "rounded": {"body": "#e8443a", "band": "#fff3dc", "window": "#bfe3ff", "door": "#fff3dc", "metal": "#b8c4d2",
                "rope": "#9aa3ad", "dark": "#4a4f5a", "tyre": "#6b7380", "hub": "#d5dce4", "lamp": "#ffd23f",
                "line": "#5a1410"},
    "simple": {"body": "#e8443a", "band": "#fff3dc", "window": "#bfe3ff", "door": "#fff3dc", "metal": "#b8c4d2",
               "rope": "#9aa3ad", "dark": "#4a4f5a", "tyre": "#6b7380", "hub": "#d5dce4", "lamp": "#ffd23f",
               "line": "#8f231c"},
    "professional": {"body": "#c94a3f", "band": "#f8efdc", "window": "#b9d6ee", "door": "#d9635a", "metal": "#c4cad1",
                     "dark": "#3f444d", "tyre": "#6b7380", "hub": "#d5dce4", "lamp": "#f2cf6a",
                     "line": "#541c17"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"), "professional": ("#3a7cc4", "#173250")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f7a3a"),
              "professional": ("#4e9a58", "#1f3e23")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = {"rounded": ("#ffd84a", 13), "simple": ("#ffcf3a", 12), "professional": ("#f2c94c", 11)}
LOOK = {"rounded": "a soft red toy cabin with pill windows on a chunky arm",
        "simple": "a crisp red cut-card cabin with square windows, a straight shade cut and a tapered arm",
        "professional": "a red cabin at real ratios with a double door, framed panes, an A-frame hanger and gloss"}


def states(r, P):
    """off / on / open / car / rope; every state sets every drawn part."""
    shown = {pid: {"swap": "plain"} for pid in (*CAR, "cable")}
    shown["door"]["x"] = 0
    poses = {name: {pid: dict(v) for pid, v in shown.items()} for name in ("off", "on", "open", "car", "rope")}
    for pid in ("windows", "door"):
        poses["on"][pid]["swap"] = "on"
    poses["open"]["door"]["x"] = in_px(-(P["dw"] + 3))
    poses["car"]["cable"]["swap"] = "none"
    for pid in CAR:
        poses["rope"][pid]["swap"] = "none"
    for name, pose in poses.items():
        r.state(name, pose)


def build(style: str) -> Rig:
    """One style of the aerial tramway: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Aerial tramway", KIND, line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.mark("cable", still="place")
    part(r, J, "deck")
    for p in r.data["parts"]:
        if p["id"] not in ("deck", "prop"):
            p.setdefault("swaps", {})["none"] = {"shapes": []}
    r.view("side", {})
    states(r, P)
    col, rad = GLOW[style]
    r.glow((P["hw"] - (23 if style == "rounded" else 17), -16.7), rad, col, states=("on",), rays=0, parent="prop", z=4)
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink, **({"door": DOOR[name]} if style == "professional"
                                                                          else {})})
    r.data["description"] = (
        f"{style.capitalize()} aerial tramway (cable car): {LOOK[style]}; side view facing right, hanging from a roller "
        "carriage on a length of level rope. States off / on (windows lit, lamp glowing) / open (door slid back) / car "
        "(cabin and carriage, no rope) / rope (the rope alone); colour variants " + ", ".join(VARIANTS) + ". sway swings "
        "the cabin about its pin, drive turns the rollers; part deck = the cabin floor in the doorway. The rope travels "
        "with a driving cabin, so for a cabin gliding along a still rope use copies at one size and ground line: state "
        "rope copies end to end across the frame (still), and in front of them one in state car that drives.")
    return r


KIND = "vehicle"
DOOR = {"blue": "#5f97d3", "yellow": "#efce72", "green": "#6db377"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "aerial_tramway"),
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
        sheet.save(os.path.join(a.out, f"aerial_tramway-{name}-sheet{'-' + a.tag if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
