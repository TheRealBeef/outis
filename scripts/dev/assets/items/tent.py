#!/usr/bin/env python3
"""Tent in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the ridge tent seen from the front-left: the front gable with the doorway, the
  near roof panel running back and up to the right) + pole (the two pole tips over the ridge ends, behind the
  canvas) + flap_l / flap_r (the two door flaps hanging from the door apex: states closed / open);
- ``PROPS``: proportions per style (ridge height, front half width, ridge length and rise, door share);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (closed, open).

    python scripts/dev/assets/items/tent.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/tent.py --style simple --save

States: ``closed`` = both flaps down over the doorway (the rest drawing); ``open`` = each flap squeezed narrow and
swung out about the door apex so it lies along the door edge (tied back), the dark doorway showing.

Styles: rounded = one soft bulging hull with the faces laid on, round pole knobs; simple = straight-sided cut-card
panels with small corners; professional = taut canvas at real ratios (edges sag a little between the poles), a
zip, a gloss streak, a guy rope and peg. Rig coords: y down, ground at y 0, x 0 under the centre; light from the
top left (the roof panel on the right in shade).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, even, fillet, soft, spline  # noqa: E402

META = dict(id="tent", name="tent", emoji="26FA", group="travel_places", subgroup="place-other",
            tags=["tent", "camping", "campsite", "shelter", "outdoors", "place"], kind="place",
            template="object_rigid", drawn="side", main="canvas", tier=1,
            aliases=["camping tent", "ridge tent", "camp"])
H_CM = 130

SKELETON = {"body": (None, 0, "body"), "pole": ("body", -1, None), "rope": ("body", -2, None),
            "flap_l": ("body", 1, None), "flap_r": ("body", 2, None)}

PROPS = {
    "rounded": {"H": 112, "fw": 66, "L": 74, "rise": 10, "dh": 0.66, "dw": 0.52, "tip": 13, "pr": 5.5},
    "simple": {"H": 116, "fw": 62, "L": 82, "rise": 10, "dh": 0.68, "dw": 0.48, "tip": 12, "pr": 4},
    "professional": {"H": 118, "fw": 60, "L": 92, "rise": 12, "dh": 0.7, "dw": 0.45, "tip": 12, "pr": 2.2},
}
OPEN_SQUEEZE = 0.3


def geo(P):
    """Key points: front left / right base, front apex, back apex, back bottom; door apex, door half width."""
    H, fw, L, rise = P["H"], P["fw"], P["L"], P["rise"]
    ax = -(L / 2)
    fl, fr, fa = (ax - fw, 0.0), (ax + fw, 0.0), (ax, -H)
    ba, bb = (ax + L, -H - rise), (ax + fw + L, -rise)
    dh, dw = H * P["dh"], fw * P["dw"]
    return {"ax": ax, "fl": fl, "fr": fr, "fa": fa, "ba": ba, "bb": bb, "door": (ax, -dh), "dh": dh, "dw": dw}


def joints(P):
    G = geo(P)
    return {"body": (0.0, -P["H"] / 2), "pole": G["fa"], "rope": G["fa"], "flap_l": G["door"],
            "flap_r": G["door"]}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def panel_window(G, pad=40):
    """A convex window right of the seam (front apex -> front right base): the roof panel's area."""
    (x0, y0), (x1, y1) = G["fa"], G["fr"]
    ux, uy = (x1 - x0), (y1 - y0)
    n = math.hypot(ux, uy)
    ux, uy = ux / n, uy / n
    a = (x0 - ux * pad, y0 - uy * pad)
    b = (x1 + ux * pad, y1 + uy * pad)
    return [a, (G["ba"][0] + pad, G["ba"][1] - pad), (G["bb"][0] + pad, pad), b]


def flap_pts(G, side, grow=1.5):
    """One door flap: the half triangle from the door apex down to the base, a little bigger than the doorway."""
    x, y = G["door"]
    s = 1 if side == "r" else -1
    return [[x, y - grow], [x + s * (G["dw"] + grow), 0.0], [x, 0.0]]


def open_turn(G):
    """Degrees that lay a flap's inner (vertical) edge along the door edge (flap_r: negative = swings right)."""
    return math.degrees(math.atan2(G["dw"], G["dh"]))


def draw_rounded(r, J, P):
    G = geo(P)
    ax = G["ax"]
    part(r, J, "body")
    hull = soft([G["fl"], G["fa"], G["ba"], G["bb"], G["fr"]], [9, 14, 12, 9, 6], count=44)
    r.poly(hull, "$canvas", smooth=True)
    side = clip(hull, panel_window(G))
    if side:
        r.poly(side, "$canvas.shade", stroke="none")
    x, y = G["door"]
    dw = G["dw"]
    r.poly(soft([[x, y], [x + dw, -2], [x - dw, -2]], [6, 3, 3], count=24), "$inside", smooth=True, stroke="none")
    part(r, J, "pole")
    pr, tip = P["pr"], P["tip"]
    for (px, py) in (G["fa"], G["ba"]):
        r.capsule([px, py + 10], [px, py - tip], pr, fill="$pole")
        r.circle(px, py - tip - 1, pr + 2.5, "$pole")
    part(r, J, "rope")  # no guy rope in the toy look (the thick ink would fill its wedge): empty pivot
    for s in ("l", "r"):
        part(r, J, f"flap_{s}")
        r.poly(soft(flap_pts(G, s), [5, 2, 0], count=22), "$flap", smooth=True, stroke="none")


def draw_simple(r, J, P):
    G = geo(P)
    part(r, J, "body")
    front = [G["fl"], G["fa"], G["fr"]]
    roof = [G["fa"], G["ba"], G["bb"], G["fr"]]
    r.poly(fillet(roof, [0, 4, 3, 0]), "$canvas.shade")
    r.poly(fillet(front, [3, 4, 0]), "$canvas")
    x, y = G["door"]
    dw = G["dw"]
    r.poly(fillet([[x, y], [x + dw, -1.5], [x - dw, -1.5]], [3, 0, 0]), "$inside", stroke="none")
    part(r, J, "pole")
    pr, tip = P["pr"], P["tip"]
    for (px, py) in (G["fa"], G["ba"]):
        r.poly([[px - pr, py + 10], [px - pr, py - tip], [px - pr * 0.6, py - tip - pr * 0.7],
                [px + pr * 0.6, py - tip - pr * 0.7], [px + pr, py - tip], [px + pr, py + 10]], "$pole")
    part(r, J, "rope")
    for s in ("l", "r"):
        part(r, J, f"flap_{s}")
        r.poly(flap_pts(G, s), "$flap", stroke="none")


def sag(a, b, depth, n=8):
    """Points from a to b bowing ``depth`` px to the left of a -> b (inwards for a clockwise outline)."""
    out = []
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy)
    nx, ny = dy / ln, -dx / ln
    for j in range(n + 1):
        t = j / n
        k = math.sin(math.pi * t) * depth
        out.append([round(a[0] + dx * t + nx * k, 2), round(a[1] + dy * t + ny * k, 2)])
    return out


def draw_professional(r, J, P):
    G = geo(P)
    ax = G["ax"]
    part(r, J, "body")
    roof = [list(G["fa"]), list(G["ba"])] + sag(G["ba"], G["bb"], -2.5, 6)[1:] + sag(G["bb"], G["fr"], 1.5, 8)[1:]
    r.poly(roof, "$canvas.shade")
    front = sag(G["fl"], G["fa"], -2.5, 10) + sag(G["fa"], G["fr"], -2.5, 10)[1:]
    r.poly(front, "$canvas")
    fl, fa = G["fl"], G["fa"]
    a = (fl[0] + (fa[0] - fl[0]) * 0.3 + 9, fl[1] + (fa[1] - fl[1]) * 0.3)
    b = (fl[0] + (fa[0] - fl[0]) * 0.78 + 5, fl[1] + (fa[1] - fl[1]) * 0.78 + 3)
    r.poly(soft([[a[0], a[1]], [b[0], b[1]], [b[0] + 4, b[1] + 3], [a[0] + 5, a[1] + 1]], 2, count=16),
           "$canvas.light", smooth=True, stroke="none")
    ba = G["ba"]
    r.poly([[fa[0] + 6, fa[1] + 5], [ba[0] - 3, ba[1] + 4], [ba[0] - 4, ba[1] + 8], [fa[0] + 7, fa[1] + 9]],
           "$canvas", stroke="none")
    x, y = G["door"]
    dw = G["dw"]
    door = [[x, y], [x + dw, -1], [x - dw, -1]]
    r.poly(door, "$inside")
    r.poly([[x, y + 2], [x + dw * 0.3, -y * 0 + y * 0.55], [x - dw * 0.3, y * 0.55]], "$inside.shade", stroke="none")
    tip = P["tip"]
    part(r, J, "pole")
    pr = P["pr"]
    for (px, py) in (G["fa"], G["ba"]):
        r.rect(px - pr, py - tip, pr * 2, tip + 10, "$pole", r=pr * 0.8)
        r.circle(px, py - tip, pr + 1.2, "$pole")
    part(r, J, "rope")
    gx = G["fl"][0] - 26
    rope_a = (fa[0] - 1, fa[1] - tip + 3)
    rope_b = (gx + 2, -4)
    rx, ry = rope_b[0] - rope_a[0], rope_b[1] - rope_a[1]
    ln = math.hypot(rx, ry)
    nx, ny = -ry / ln * 0.9, rx / ln * 0.9
    r.poly([[rope_a[0] - nx, rope_a[1] - ny], [rope_a[0] + nx, rope_a[1] + ny], [rope_b[0] + nx, rope_b[1] + ny],
            [rope_b[0] - nx, rope_b[1] - ny]], "$rope", stroke="none")
    r.poly([[gx - 1, -8], [gx + 6, -8], [gx + 3, 0]], "$pole")
    for s in ("l", "r"):
        part(r, J, f"flap_{s}")
        r.poly(flap_pts(G, s), "$flap")
        if s == "r":
            r.poly([[x + 0.5, y + 3], [x + 4, y + 3], [x + 4, -1], [x + 0.5, -1]], "$flap.shade", stroke="none")
        else:
            r.poly([[x - 1, -9], [x - dw * 0.8, -1.5], [x - 1, -1.5]], "$flap.shade", stroke="none")


COLOURS = {
    "rounded": {"canvas": "#ff7a2e", "flap": "#ffd23f", "inside": "#5a3020", "pole": "#b8c4d2", "line": "#5a2410"},
    "simple": {"canvas": "#ff9a2e", "flap": "#ffd23f", "inside": "#5d3a22", "pole": "#b8c4d2", "line": "#99531a"},
    "professional": {"canvas": "#d9843a", "flap": "#e2b843", "inside": "#4e3424", "pole": "#9b9ea3",
                     "rope": "#bfae8c", "line": "#57341a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft bulging hull, round pole knobs", "simple": "straight-sided cut-card panels, one hard "
        "shade on the roof panel", "professional": "taut canvas at real ratios, a zip, a gloss streak, a guy rope "
        "and peg"}


def build(style: str) -> Rig:
    """One style of the tent: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    G = geo(P)
    r = Rig("Tent", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0) / 5) * 5}, **META)
    r.view("side", {})
    turn = open_turn(G)
    r.state("closed", {"flap_l": {"scale_x": 1, "rotate": 0}, "flap_r": {"scale_x": 1, "rotate": 0}})
    r.state("open", {"flap_l": {"scale_x": OPEN_SQUEEZE, "rotate": turn},
                     "flap_r": {"scale_x": OPEN_SQUEEZE, "rotate": -turn}})
    r.data["description"] = (f"{style.capitalize()} orange ridge tent seen from the front left: the front gable with "
                             "yellow door flaps over a dark doorway, the roof panel running back in shade, grey pole "
                             f"tips over the ridge; states closed and open (flaps tied back); {LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "tent"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"tent-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
