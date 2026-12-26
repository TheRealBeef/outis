#!/usr/bin/env python3
"""Baby bottle in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: bottle, screw collar and teat, standing on y 0), milk (the milk inside; its drawings
  are the fill states), glass (shade and volume ticks over the milk), the same in every style;
- ``PROPS``: proportions per style (bottle, collar, teat, milk levels);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the milk states (full / half / empty) + collar colour
  variants. Food default motion (pulse).

    python scripts/dev/assets/items/baby_bottle.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/baby_bottle.py --style simple --save

Styles differ by shape language: rounded = one soft chunky bottle hull, a fat soft collar and a round teat, a
soft shade band lower right, no gloss; simple = straight-sided bottle with small corners, a faceted teat, one
straight-chord shade; professional = a real-ratio slim bottle with a grip waist, a ribbed collar, fine ticks,
hard shade + white gloss.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, fillet, soft, spline  # noqa: E402

META = dict(id="baby_bottle", name="baby bottle", emoji="1F37C", group="food_drink", subgroup="drink",
            tags=["baby bottle", "bottle", "milk", "baby", "feeding", "formula", "drink"], kind="food",
            template="object_rigid", drawn="side", main="bottle", tier=1,
            size_cm={"h": 18, "w": 7.5}, aliases=["feeding bottle", "milk bottle"])

SKELETON = {"body": (None, 0, "body"), "milk": ("body", 1, None), "glass": ("body", 2, None)}

PROPS = {
    "rounded": {"hw": 33, "bh": 96, "cw": 36, "ch": 19, "tw": 24, "th": 38, "nw": 10, "full": 0.72, "half": 0.42,
                "inset": 5},
    "simple": {"hw": 32, "bh": 100, "cw": 35, "ch": 17, "tw": 23, "th": 38, "nw": 9, "full": 0.72, "half": 0.42,
               "inset": 4.5},
    "professional": {"hw": 28, "bh": 108, "cw": 30, "ch": 16, "tw": 19, "th": 36, "nw": 6.5, "full": 0.72,
                     "half": 0.42, "inset": 3},
}


def joints(P):
    c = (0, -P["bh"] * 0.5)
    return {"body": c, "milk": c, "glass": c}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def teat_pts(P, y0):
    """Teat profile from its base: a dome shoulder, a neck, a round nipple."""
    tw, th, nw = P["tw"], P["th"], P["nw"]
    right = [(tw, y0), (tw * 0.92, y0 - th * 0.3), (nw * 1.15, y0 - th * 0.55), (nw, y0 - th * 0.72),
             (nw * 0.95, y0 - th * 0.92), (nw * 0.45, y0 - th)]
    return [(-x, y) for x, y in right[::-1]] + right


def milk_window(P, level):
    return [(-200, -P["bh"] * level), (200, -P["bh"] * level), (200, 20), (-200, 20)]


def add_milk(r, P, inner, smooth):
    """The milk part's drawings: plain = full, half, empty (nothing left)."""
    for name, level in (("plain", P["full"]), ("half", P["half"])):
        r.draw(None if name == "plain" else name)
        r.poly(clip(inner, milk_window(P, level)), "$milk", smooth=smooth, stroke="none")
    r.draw("empty")
    r.draw()


def ticks(r, P, x0, w, hgt, rad):
    """Volume marks up the left wall (the bottle's tell): a long tick every other one."""
    bh = P["bh"]
    for k, s in enumerate((0.3, 0.45, 0.6, 0.75)):
        ww = w if k % 2 else w * 0.6
        r.rect(x0, -bh * s - hgt / 2, ww, hgt, "$collar", r=rad, stroke="none")


def draw_rounded(r, J, P):
    hw, bh, cw, ch, i = P["hw"], P["bh"], P["cw"], P["ch"], P["inset"]
    part(r, J, "body")
    r.poly(soft(teat_pts(P, -bh - ch + 6), 6, 30), "$teat", smooth=True)
    hull = soft([(-hw, 0), (hw, 0), (hw, -bh), (-hw, -bh)], [16, 16, 12, 12], 30)
    r.poly(hull, "$bottle", smooth=True)
    r.rrect(-cw, -bh - ch, 2 * cw, ch + 5, 9, "$collar")
    inner = soft([(-hw + i, -i), (hw - i, -i), (hw - i, -bh + 2), (-hw + i, -bh + 2)], [12, 12, 4, 4], 30)
    part(r, J, "milk")
    add_milk(r, P, inner, True)
    part(r, J, "glass")
    band = clip(inner, [(hw * 0.42, -bh * 0.88), (200, -bh * 0.88), (200, 20), (hw * 0.15, 20)])
    r.poly(band, "$bottle.shade", smooth=True, stroke="none")
    ticks(r, P, -hw + i + 4, 13, 5, 2.5)


def draw_simple(r, J, P):
    hw, bh, cw, ch, i = P["hw"], P["bh"], P["cw"], P["ch"], P["inset"]
    a, b = (-hw * 2.0, -bh * 0.05 + hw * 1.6), (hw * 2.0, -bh * 0.9 - hw * 0.4)
    part(r, J, "body")
    teat = teat_pts(P, -bh - ch + 5)
    r.poly(teat, "$teat")
    _lit, dark = chord_split(teat, (-P["tw"], -bh - ch + 30), (P["tw"], -bh - ch - P["th"] + 4), least=5)
    if dark:
        r.poly(dark, "$teat.shade", stroke="none")
    hull = fillet([(-hw, 0), (hw, 0), (hw, -bh), (-hw, -bh)], [4, 4, 3, 3], 3)
    r.poly(hull, "$bottle")
    collar = fillet([(-cw, -bh + 5), (-cw, -bh - ch), (cw, -bh - ch), (cw, -bh + 5)], 3, 3)
    r.poly(collar, "$collar")
    _lit, dark = chord_split(collar, (cw * 0.2, -bh + 10), (cw * 1.4, -bh - ch - 6), least=5)
    if dark:
        r.poly(dark, "$collar.shade", stroke="none")
    inner = fillet([(-hw + i, -i), (hw - i, -i), (hw - i, -bh + 2), (-hw + i, -bh + 2)], [3, 3, 0, 0], 3)
    part(r, J, "milk")
    add_milk(r, P, inner, False)
    part(r, J, "glass")
    _lit, dark = chord_split(inner, a, b, least=6)
    if dark:
        r.poly(dark, "$bottle.shade", stroke="none")
    ticks(r, P, -hw + i + 3, 13, 4.5, 0.6)


def pro_side(P, inset=0.0):
    """Right wall profile, bottom to top: rounded foot, grip waist, straight shoulder."""
    hw, bh = P["hw"] - inset, P["bh"]
    return [(hw - 6, -inset), (hw, -8 - inset * 0.5), (hw, -bh * 0.36), (hw - 3.2, -bh * 0.5), (hw, -bh * 0.64),
            (hw, -bh + 2 + inset * 0.3)]


def pro_hull(P, inset=0.0):
    right = spline(pro_side(P, inset), per=5, closed=False)
    return [(-x, y) for x, y in right[::-1]] + list(right)


def draw_professional(r, J, P):
    hw, bh, cw, ch = P["hw"], P["bh"], P["cw"], P["ch"]
    part(r, J, "body")
    yt = -bh - ch + 4
    teat = soft(teat_pts(P, yt), 3, 40)
    r.poly(teat, "$teat", smooth=True)
    r.poly(clip(teat, [(P["tw"] * 0.25, yt - P["th"]), (200, yt - P["th"]), (200, yt + 5), (P["tw"] * 0.4, yt + 5)]),
           "$teat.shade", smooth=True, stroke="none")
    r.ellipse(-P["tw"] * 0.42, yt - P["th"] * 0.26, 2.2, 6, "$teat.light", rotate=35, stroke="none")
    hull = pro_hull(P)
    r.poly(hull, "$bottle")
    collar = fillet([(-cw, -bh + 4), (-cw, -bh - ch), (cw, -bh - ch), (cw, -bh + 4)], [2, 3, 3, 2], 3)
    r.poly(collar, "$collar")
    for k in range(-3, 4):
        x = k * cw * 0.26
        r.rect(x - 1.2, -bh - ch + 3.5, 2.4, ch - 4.5, "$collar.shade", r=1, stroke="none")
    inner = pro_hull(P, P["inset"])
    part(r, J, "milk")
    add_milk(r, P, inner, False)
    part(r, J, "glass")
    r.poly(clip(inner, [(hw * 0.6, -bh * 1.2), (200, -bh * 1.2), (200, 20), (hw * 0.6, 20)]), "$bottle.shade",
           stroke="none")
    r.poly(spline([(-hw * 0.46, -bh * 0.94), (-hw * 0.3, -bh * 0.94), (-hw * 0.32, -bh * 0.55),
                   (-hw * 0.42, -bh * 0.55)], per=4), "#ffffff", stroke="none")
    ticks(r, P, -hw + 5, 8, 2.4, 0.5)


COLOURS = {
    "rounded": {"bottle": "#c6e6ff", "milk": "#fffdf6", "collar": "#3d8bff", "teat": "#f7b955", "line": "#1e3f66"},
    "simple": {"bottle": "#c6e6ff", "milk": "#fffdf6", "collar": "#3d8bff", "teat": "#f5b553", "line": "#3a6590"},
    "professional": {"bottle": "#d2e5f5", "milk": "#fbf8ef", "collar": "#3a7cc4", "teat": "#d9a35a",
                     "line": "#3a5670"},
}
COLLAR = {
    "pink": {"rounded": "#ff8fa3", "simple": "#ff8fa3", "professional": "#d9809f"},
    "yellow": {"rounded": "#ffd23f", "simple": "#ffd23f", "professional": "#e2b843"},
    "green": {"rounded": "#5cc46a", "simple": "#5cc46a", "professional": "#4e9a58"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft chunky bottle with a fat collar and a round teat",
        "simple": "a straight-sided bottle with a faceted teat and a chord shade",
        "professional": "a slim bottle with a grip waist, a ribbed collar, fine ticks and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Baby bottle", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for name, swap in (("full", "plain"), ("half", "half"), ("empty", "empty")):
        r.state(name, {"milk": {"swap": swap}})
    for name, cols in COLLAR.items():
        r.variant("colour", name, colours={"collar": cols[style]})
    r.data["description"] = (f"{style.capitalize()} baby bottle of milk, side view: {LOOK[style]}; milk states "
                             f"full / half / empty, collar colours blue / pink / yellow / green.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "baby_bottle"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"baby_bottle-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
