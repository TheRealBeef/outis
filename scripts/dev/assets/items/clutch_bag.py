#!/usr/bin/env python3
"""Clutch bag in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the soft pouch, wide and low, its face to the viewer, with the gold frame along the top and
  the front ball of the kiss-lock) + back (the frame's far half with the dark lining, on the hinge along the top edge:
  out of sight behind the bag while shut) + clasp (the far ball of the kiss-lock) + strap (the wrist loop, std prop,
  hanging from a ring at the right end of the frame) + grip (drawing-less, on the top edge: where a hand holds it);
- ``PROPS``: proportions per style (frame / belly half widths, height, how far it opens, ball and strap sizes);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (closed, open).

    python scripts/dev/assets/items/clutch_bag.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/clutch_bag.py --style simple --save

States: ``closed`` = the balls crossed on the frame (the rest drawing); ``open`` = the far half of the frame up behind
the near one, its ball with it, the dark lining between them. Rig coords: y down, ground at y 0, x 0 under the centre;
light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, in_px, shade_split, spline  # noqa: E402

META = dict(id="clutch_bag", name="clutch bag", emoji="1F45D", group="objects", subgroup="clothing",
            tags=["clutch bag", "clutch", "pouch", "purse", "bag", "evening bag", "fashion", "accessory", "wearable"],
            kind="object", template="object_rigid", size_cm={"h": 15.5, "w": 24}, drawn="side", main="bag", tier=2,
            aliases=["clutch", "pouch", "evening bag", "wristlet"])

SKELETON = {"body": (None, 0, "body"), "back": ("body", -2, None), "clasp": ("body", -1, None),
            "strap": ("body", 2, "prop"), "grip": ("body", 1, None)}

# T / B half widths of the frame and the belly, H height of the frame's top edge, fr frame band, D opening depth,
# ck ball radius, sx strap ring x, sl strap length, sw strap half width, st strap band,
# rise the scale_y that opens the far frame half: -1 = drawn folded down and flipped up, 10 = drawn squashed flat
PROPS = {
    "rounded": {"T": 66, "B": 88, "H": 100, "fr": 13, "D": 32, "ck": 10.5, "sx": 50, "sl": 62, "sw": 14, "st": 9,
                "rise": -1},
    "simple": {"T": 68, "B": 88, "H": 101, "fr": 11, "D": 30, "ck": 9.5, "sx": 52, "sl": 62, "sw": 13, "st": 8,
               "rise": -1},
    "professional": {"T": 69, "B": 88, "H": 104, "fr": 8, "D": 28, "ck": 7, "sx": 56, "sl": 64, "sw": 9, "st": 5,
                     "rise": 10},
}


def joints(P):
    H, fr = P["H"], P["fr"]
    return {"body": (0.0, -H * 0.5), "back": (0.0, -H + fr * 0.5), "clasp": (P["ck"] * 0.75, -H - P["ck"] * 0.55),
            "strap": (P["sx"], -H + fr * 0.8), "grip": (0.0, -H)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def back_pts(P, inset=0.0, n=14):
    """The far half of the frame, an arch up from its hinge, drawn shut (its height / rise, hidden behind the bag):
    scale_y ``rise`` raises it."""
    y0 = -P["H"] + P["fr"] * 0.5
    w, d = P["T"] - 3 - inset, P["D"] - inset
    return [[-w, y0]] + [[round(-w * math.cos(math.pi * j / n), 2),
                          round(y0 - d * math.sin(math.pi * j / n) ** 0.7 / P["rise"], 3)] for j in range(1, n)] + [[w, y0]]


def loop_pts(P, grow=0.0):
    """The wrist loop, ``grow`` px outside its centre line: narrow at the ring, near-parallel sides, a round end."""
    x, y, L, w = P["sx"], -P["H"] + P["fr"] * 0.8, P["sl"], P["sw"] + grow
    right = [[w * 0.62, L * 0.2 - grow * 0.5], [w * 0.95, L * 0.5], [w, L * 0.76], [w * 0.68, L * 0.94 + grow * 0.8]]
    return ([[x, y + 4 - grow]] + [[x + a, y + b] for a, b in right] + [[x, y + L + grow]]
            + [[x - a, y + b] for a, b in reversed(right)])


def draw_rounded(r, J, P):
    T, B, H, fr, ck = P["T"], P["B"], P["H"], P["fr"], P["ck"]
    part(r, J, "body")
    pouch = spline([[-T + 6, -H + 4], [0, -H + 2], [T - 6, -H + 4], [T + 10, -H + 26], [B, -H * 0.42], [B - 8, -13],
                    [B - 36, -1], [0, 0], [-B + 36, -1], [-B + 8, -13], [-B, -H * 0.42], [-T - 10, -H + 26]], 8)
    r.poly(even(pouch, 4), "$bag", smooth=True)
    lo = [[B - 6, -H * 0.46], [B - 12, -17], [B - 38, -7], [B * 0.05, -6], [B * 0.42, -13], [B - 26, -25]]
    r.poly(even(spline(lo, 6), 3), "$bag.shade", smooth=True, stroke="none")
    r.poly(even(fillet([[-T, -H], [T, -H], [T, -H + fr], [-T, -H + fr]], fr * 0.48), 3), "$gold", smooth=True)
    r.circle(-ck * 0.75, -H - ck * 0.35, ck, "$gold")
    part(r, J, "back")
    r.poly(even(back_pts(P), 4), "$gold", smooth=True)
    r.poly(even(back_pts(P, 8), 4), "$lining", smooth=True, stroke="none")
    part(r, J, "clasp")
    r.circle(*J["clasp"], ck, "$gold.shade")
    part(r, J, "strap")
    r.poly(even(spline(loop_pts(P, P["st"] / 2), 6), 3), "$strap", smooth=True, stroke="none",
           holes=[even(spline(loop_pts(P, -P["st"] / 2), 6), 3)])
    r.circle(*J["strap"], 8, "$gold", stroke="none")
    part(r, J, "grip")


def ngon(cx, cy, rad, n=8):
    return [[round(cx + rad * math.cos(math.pi * (2 * k + 1) / n), 2),
             round(cy + rad * math.sin(math.pi * (2 * k + 1) / n), 2)] for k in range(n)]


def draw_simple(r, J, P):
    T, B, H, fr, ck = P["T"], P["B"], P["H"], P["fr"], P["ck"]
    part(r, J, "body")
    pouch = fillet([[-T + 2, -H + 3], [T - 2, -H + 3], [B, -H * 0.36], [B - 14, 0], [-B + 14, 0], [-B, -H * 0.36]],
                   [2, 2, 7, 6, 6, 7])
    r.poly(pouch, "$bag")
    _, dark = shade_split(pouch, (B * 0.12, 0), (B, -H * 0.56), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$bag.shade", stroke="none")
    r.poly(fillet([[-T, -H], [T, -H], [T + 2, -H + fr], [-T - 2, -H + fr]], 2), "$gold")
    r.poly(ngon(-ck * 0.75, -H - ck * 0.35, ck), "$gold")
    part(r, J, "back")
    y0, w, d = -H + fr * 0.5, T - 3, P["D"]
    r.poly([[-w, y0], [w, y0], [w * 0.72, y0 - d / P["rise"]], [-w * 0.72, y0 - d / P["rise"]]], "$gold")
    r.poly([[-w + 9, y0], [w - 9, y0], [w * 0.72 - 5, y0 - (d - 7) / P["rise"]],
            [-w * 0.72 + 5, y0 - (d - 7) / P["rise"]]], "$lining",
           stroke="none")
    part(r, J, "clasp")
    r.poly(ngon(*J["clasp"], ck), "$gold.shade")
    part(r, J, "strap")
    x, y, L, hw, t = P["sx"], J["strap"][1], P["sl"], P["sw"], P["st"]
    r.poly([[x - 7, y], [x + 7, y], [x + hw + t / 2, y + L * 0.3], [x + hw + t / 2, y + L * 0.8],
            [x + hw * 0.5 + t / 2, y + L + t / 2], [x - hw * 0.5 - t / 2, y + L + t / 2],
            [x - hw - t / 2, y + L * 0.8], [x - hw - t / 2, y + L * 0.3]], "$strap", stroke="none",
           holes=[[[x, y + 9], [x + hw - t / 2, y + L * 0.36], [x + hw - t / 2, y + L * 0.76],
                   [x + hw * 0.5 - t / 4, y + L - t / 2], [x - hw * 0.5 + t / 4, y + L - t / 2],
                   [x - hw + t / 2, y + L * 0.76], [x - hw + t / 2, y + L * 0.36]]])
    r.poly([[x - 7, y - 7], [x + 7, y - 7], [x + 7, y + 7], [x - 7, y + 7]], "$gold", stroke="none")
    part(r, J, "grip")


def draw_professional(r, J, P):
    T, B, H, fr, ck = P["T"], P["B"], P["H"], P["fr"], P["ck"]
    part(r, J, "body")
    pouch = even(spline([[-T + 2, -H + 4], [0, -H + 3], [T - 2, -H + 4], [T + 9, -H * 0.7], [B, -H * 0.36], [B - 4, -14],
                         [B - 20, -2], [0, 0], [-B + 20, -2], [-B + 4, -14], [-B, -H * 0.36], [-T - 9, -H * 0.7]], 8), 3)
    r.poly(pouch, "$bag", smooth=True)
    lo = [[B - 4, -H * 0.5], [B - 1.5, -H * 0.34], [B - 5, -14], [B - 21, -3], [0, -1.5], [-B * 0.45, -2.5], [B * 0.2, -10],
          [B - 30, -15], [B - 14, -28]]
    r.poly(spline(lo, 6), "$bag.shade", stroke="none")
    for x, dx, ln in ((-46, -7, 34), (-24, -3, 42), (3, 0, 46), (29, 3, 38)):
        r.poly([[x - 2.4, -H + fr - 1], [x + 2.4, -H + fr - 1], [x + dx + 0.6, -H + fr + ln]], "$bag.shade",
               stroke="none")
    r.poly(spline([[-B + 12, -H * 0.4], [-T - 1, -H * 0.66], [-T + 5, -H * 0.72], [-T + 2, -H * 0.58],
                   [-B + 19, -H * 0.36]], 6), "$bag.light", stroke="none")
    r.poly(fillet([[-T, -H], [T, -H], [T + 2, -H + 16], [T - 4, -H + 17], [T - 8, -H + fr], [-T + 8, -H + fr],
                   [-T + 4, -H + 17], [-T - 2, -H + 16]], [5, 5, 2, 2, 4, 4, 2, 2]), "$gold")
    r.rrect(-T + 9, -H + 1.6, T * 0.8, 2.6, 1, "$gold.light", stroke="none")
    r.rect(-T + 8, -H + fr - 2.8, 2 * T - 16, 2.6, "$gold.shade", stroke="none")
    r.circle(-ck * 0.75, -H - ck * 0.35, ck, "$gold")
    r.ellipse(-ck * 1.1, -H - ck * 0.75, 2.8, 2, "$gold.light", stroke="none")
    part(r, J, "back")
    r.poly(back_pts(P), "$gold")
    r.poly(back_pts(P, 5), "$lining", stroke="none")
    part(r, J, "clasp")
    r.circle(*J["clasp"], ck, "$gold")
    part(r, J, "strap")
    r.poly(even(spline(loop_pts(P, P["st"] / 2), 8), 2.5), "$strap", smooth=True,
           holes=[even(spline(loop_pts(P, -P["st"] / 2), 8), 2.5)])
    x, y = J["strap"]
    r.rrect(x - 4.5, y - 3, 9, 13, 2, "$gold")
    part(r, J, "grip")


COLOURS = {
    "rounded": {"bag": "#9b6bff", "strap": "#6a35d9", "gold": "#ffd23f", "lining": "#40207f", "line": "#2f1766"},
    "simple": {"bag": "#9b6bff", "strap": "#6f42cf", "gold": "#ffd23f", "lining": "#43267f", "line": "#442a80"},
    "professional": {"bag": "#7b5ea8", "strap": "#5d4386", "gold": "#e2b843", "lining": "#3d2c58",
                     "line": "#352650"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the clutch bag: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Clutch bag", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("closed", {"back": {"scale_y": 1}, "clasp": {"y": in_px(0)}})
    r.state("open", {"back": {"scale_y": P["rise"]}, "clasp": {"y": in_px(round(P["fr"] * 0.5 + P["ck"] * 0.2 - P["D"], 2))}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} purple clutch bag, face on: a wide low soft pouch under a gold frame with a kiss-lock "
        "of two gold balls, a deeper purple wrist loop hanging from the right end of the frame; states closed and "
        "open (the far half of the frame up behind, dark lining showing). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                  "clutch_bag"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    bad = 0
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"clutch_bag-{name}-sheet{a.tag}.png"))
        bad += bool(found)
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
