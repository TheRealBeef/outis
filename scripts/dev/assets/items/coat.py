#!/usr/bin/env python3
"""Coat in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the coat's hem on y 0: the cloth front with collar, lapels, buttons, pockets) +
  sleeve_r / sleeve_l (hanging from the shoulders, behind the body; front view: ``_r`` on the viewer's left) +
  wear (drawing-less: the collar's centre, where a wearer's neck goes), the same in every style;
- ``PROPS``: proportions per style (height, collar / shoulder / hem half widths, sleeve, V depth);
- ``draw_<style>(r, J, P)``: that style's own shapes, plus the ``open`` drawing of the body (unbuttoned: the
  lining shows down the front);
- ``build(style)``: skeleton + drawing + metadata + states (buttoned / open).

    python scripts/dev/assets/items/coat.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/coat.py --style simple --save

Drawn front (a flat garment shows its face, like the emoji): a knee-length overcoat standing on its hem, sleeves
hanging beside the body. No default motion (clothing lies still); the sleeves pivot at the shoulders. Wearable:
the drawing is sized to a person (h 100 cm = shoulder to knee of a 172 cm person, front view), worn by attaching
it in front of a front-facing person with the coat's hem on the person's knee line (see the description).
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, fillet, shade_split, soft  # noqa: E402

META = dict(id="coat", name="coat", emoji="1F9E5", group="objects", subgroup="clothing",
            tags=["coat", "overcoat", "jacket", "winter", "clothing", "outerwear", "wearable"], kind="object",
            template="object_rigid", drawn="front", main="coat", tier=1,
            aliases=["overcoat", "winter coat", "jacket"])
REAL_H = 100

# part id: (parent, z); sleeves hang behind the body, the wear spot sits on top
SKELETON = {"body": (None, 0), "sleeve_r": ("body", -1), "sleeve_l": ("body", -1), "wear": ("body", 1)}

PROPS = {
    "rounded": {"H": 150, "nk": 22, "sh": 44, "sy": 16, "ah": 30, "hw": 40, "vd": 50, "sx": 36, "sl": 84,
                "s0": 14, "s1": 13, "so": 10, "cb": 12, "pk": 44, "pw": 10},
    "simple": {"H": 160, "nk": 19, "sh": 42, "sy": 14, "ah": 30, "hw": 41, "vd": 54, "sx": 35, "sl": 92,
               "s0": 13, "s1": 11, "so": 9, "cb": 11, "pk": 46, "pw": 10},
    "professional": {"H": 172, "nk": 15, "sh": 40, "sy": 15, "ah": 30, "hw": 40, "vd": 62, "sx": 34, "sl": 100,
                     "s0": 11, "s1": 9, "so": 8, "cb": 9, "pk": 50, "pw": 10},
}
ARMPIT = 28


def joints(P):
    T = -P["H"]
    sx = P["sx"]
    return {"body": (0.0, 0.0), "sleeve_r": (-sx, T + P["sy"] + 4), "sleeve_l": (sx, T + P["sy"] + 4),
            "wear": (0.0, T)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, z=z)


def hull_pts(P):
    """The body outline corners (collar top, shoulders, sides, hem), clockwise from the top left."""
    T, nk, sh, sy, hw, ah = -P["H"], P["nk"], P["sh"], P["sy"], P["hw"], P["ah"]
    ya = T + sy + ARMPIT
    return [(-nk, T), (nk, T), (sh, T + sy), (ah, ya), (hw, 0), (-hw, 0), (-ah, ya), (-sh, T + sy)]


def half_at(P, y):
    """The body's half width at height y (between the armpit and the hem)."""
    T, sy, hw, ah = -P["H"], P["sy"], P["hw"], P["ah"]
    ya = T + sy + ARMPIT
    if y <= ya:
        return ah
    return ah + (hw - ah) * (y - ya) / (0 - ya)


def crease(P, side, w=4.0):
    """The under-arm crease: a thin shade strip inside the body's side from the armpit down to the cuff line
    (where the sleeve behind meets the body)."""
    T = -P["H"]
    ya, yc = T + P["sy"] + ARMPIT + 2, T + P["sy"] + P["sl"] - 4
    a, c = half_at(P, ya) - 1.5, half_at(P, yc) - 1.5
    return [(side * a, ya), (side * c, yc), (side * (c - w), yc), (side * (a - w), ya + 4)]


def sleeve_pts(P, side):
    """A sleeve as a tapered quad from the shoulder joint to the cuff (side -1 = viewer's left)."""
    T = -P["H"]
    x0, y0 = side * P["sx"], T + P["sy"] - 2
    x1, y1 = side * (P["sx"] + P["so"]), T + P["sy"] + P["sl"]
    s0, s1 = P["s0"], P["s1"]
    return [(x0 - s0, y0), (x0 + s0, y0), (x1 + s1, y1), (x1 - s1, y1)], (x1, y1)


def lining_v(P, e=3.0):
    T, nk, vd = -P["H"], P["nk"], P["vd"]
    return [(-nk + e, T + e), (nk - e, T + e), (0, T + vd)]


def lapel(P, side, e=3.0, wide=1.0):
    """One lapel: a band from the collar corner down the V's edge, widening to the notch (side -1 = left)."""
    T, nk, vd = -P["H"], P["nk"], P["vd"]
    s = side
    return [(s * (nk - e), T + e), (s * (nk + 7 * wide), T + 5), (s * (nk + 6 * wide), T + vd * 0.55),
            (s * 2, T + vd + 3), (0, T + vd)]


def open_strip(P, w0=3.0, w1=12.0):
    """The open front: the lining showing from the V's point down to the hem, widening."""
    T, vd = -P["H"], P["vd"]
    return [(-w0, T + vd - 2), (w0, T + vd - 2), (w1, -2), (-w1, -2)]


def button_ys(P, n=3):
    T, vd = -P["H"], P["vd"]
    top, bot = T + vd + 14, -P["pk"] - 8
    return [top + (bot - top) * i / (n - 1) for i in range(n)]


def draw_rounded(r, J, P):
    T = -P["H"]
    part(r, J, "body")
    for name in (None, "open"):
        r.draw(name)
        r.poly(soft(hull_pts(P), [10, 10, 12, 8, 12, 12, 8, 12], count=64), "$coat", smooth=True)
        for s in (-1, 1):
            r.poly(soft(crease(P, s, 5), 2, count=16), "$coat.shade", smooth=True, stroke="none")
        r.poly(soft(lining_v(P), 3, count=18), "$lining", smooth=True, stroke="none")
        if name:
            r.poly(soft(open_strip(P, 4, 13), 3, count=30), "$lining", smooth=True, stroke="none")
        for s in (-1, 1):
            r.poly(soft(lapel(P, s, wide=1.2), [2, 4, 4, 2, 1], count=26), "$collar", smooth=True, stroke="none")
        if not name:
            r.poly([(1, T + P["vd"] + 4), (5, T + P["vd"] + 6), (5, -6), (1, -6)], "$coat.shade", stroke="none")
        bx = -13 if name else 0
        for y in button_ys(P):
            r.circle(bx, y, 5.5, "$button", stroke="none")
        for s in (-1, 1):
            cx = s * P["hw"] * 0.55
            r.capsule((cx - P["pw"], -P["pk"]), (cx + P["pw"], -P["pk"]), 4, fill="$coat.shade", stroke="none")
    r.draw()
    for pid, s in (("sleeve_r", -1), ("sleeve_l", 1)):
        part(r, J, pid)
        q, (x1, y1) = sleeve_pts(P, s)
        a = ((q[0][0] + q[1][0]) / 2, q[0][1] + P["s0"])
        r.capsule(a, (x1, y1 - P["s1"] + 3), P["s0"], P["s1"], fill="$coat")
        r.capsule((x1 - P["s1"] + 8, y1 - 6), (x1 + P["s1"] - 8, y1 - 6), 4.5, fill="$collar", stroke="none")
    part(r, J, "wear")


def draw_simple(r, J, P):
    T, H = -P["H"], P["H"]
    part(r, J, "body")
    hull = fillet(hull_pts(P), [3, 3, 5, 4, 3, 3, 4, 5], 3)
    for name in (None, "open"):
        r.draw(name)
        r.poly(hull, "$coat")
        for s in (-1, 1):
            r.poly(crease(P, s, 4), "$coat.shade", stroke="none")
        _lit, dark = shade_split(hull, (P["hw"] * 0.1, 2), (P["hw"] + 6, -H * 0.5), least=6)
        if dark:
            r.poly(dark, "$coat.shade", stroke="none")
        r.poly(lining_v(P), "$lining", stroke="none")
        if name:
            r.poly(open_strip(P, 3, 12), "$lining", stroke="none")
        for s in (-1, 1):
            r.poly(lapel(P, s), "$collar", stroke="none")
        bx = -12 if name else 0
        for y in button_ys(P):
            r.poly(fillet([(bx - 4.5, y - 4.5), (bx + 4.5, y - 4.5), (bx + 4.5, y + 4.5), (bx - 4.5, y + 4.5)],
                          1.5, 2), "$button", stroke="none")
        for s in (-1, 1):
            cx = s * P["hw"] * 0.55
            y = -P["pk"]
            r.poly([(cx - P["pw"], y - 4), (cx + P["pw"], y - 4), (cx + P["pw"] - 1, y + 4),
                    (cx - P["pw"] + 1, y + 4)], "$collar", stroke="none")
    r.draw()
    for pid, s in (("sleeve_r", -1), ("sleeve_l", 1)):
        part(r, J, pid)
        q, (x1, y1) = sleeve_pts(P, s)
        r.poly(fillet(q, [2, 2, 3, 3], 3), "$coat")
        if s > 0:
            _lit, dark = shade_split(q, (x1 - 12, y1), (x1 + 14, y1 - P["sl"] * 0.55), least=6)
            if dark:
                r.poly(dark, "$coat.shade", stroke="none")
        cb = P["cb"]
        r.poly([(x1 - P["s1"] + 2.5, y1 - cb), (x1 + P["s1"] - 2.5, y1 - cb), (x1 + P["s1"] - 2.5, y1 - 2.5),
                (x1 - P["s1"] + 2.5, y1 - 2.5)], "$collar", stroke="none")
    part(r, J, "wear")


def draw_professional(r, J, P):
    T, H, hw = -P["H"], P["H"], P["hw"]
    part(r, J, "body")
    nk, sh, sy = P["nk"], P["sh"], P["sy"]
    ah, ya = P["ah"], T + sy + ARMPIT
    hull = fillet([(-nk, T), (nk, T), (sh, T + sy), (ah, ya), (ah - 1, ya + 30), (hw, 0), (-hw, 0),
                   (-ah + 1, ya + 30), (-ah, ya), (-sh, T + sy)], [3, 3, 6, 4, 10, 2, 2, 10, 4, 6], 4)
    for name in (None, "open"):
        r.draw(name)
        r.poly(hull, "$coat")
        r.poly([(ah - 8, ya + 4), (ah - 2, ya + 4), (hw - 2, -2), (hw - 13, -2)], "$coat.shade", stroke="none")
        r.poly(crease(P, -1, 3), "$coat.shade", stroke="none")
        r.poly(soft([(-sh + 5, T + sy + 3), (-nk - 5, T + 6), (-nk - 3, T + 9), (-sh + 6, T + sy + 7)], 2,
                    count=16), "$coat.light", stroke="none")
        r.poly(lining_v(P, 2), "$lining", stroke="none")
        if name:
            r.poly(open_strip(P, 2, 10), "$lining", stroke="none")
        else:
            r.poly([(2, T + P["vd"] + 2), (4.5, T + P["vd"] + 4), (4.5, -3), (2, -3)], "$coat.shade",
                   stroke="none")
        for s in (-1, 1):
            lp = [(s * (nk - 2), T + 2), (s * (nk + 6), T + 4), (s * (nk + 9), T + 22), (s * (nk + 4), T + 24),
                  (s * (nk + 8), T + 30), (s * 2, T + P["vd"] + 2), (0, T + P["vd"])]
            r.poly(lp, "$collar")
        bx = -11 if name else 0
        for y in button_ys(P, 4):
            r.circle(bx, y, 3.6, "$button")
        for s in (-1, 1):
            cx, y = s * hw * 0.55, -P["pk"]
            r.poly([(cx - P["pw"], y - 3), (cx + P["pw"], y - 3), (cx + P["pw"] - 1, y + 4),
                    (cx - P["pw"] + 1, y + 4)], "$coat")
    r.draw()
    for pid, s in (("sleeve_r", -1), ("sleeve_l", 1)):
        part(r, J, pid)
        q, (x1, y1) = sleeve_pts(P, s)
        q = [q[0], q[1], (q[1][0] + s * 2 + P["so"] * 0.5, (q[1][1] + q[2][1]) / 2), q[2], q[3]]
        r.poly(fillet(q, [4, 4, 8, 3, 3], 4), "$coat")
        e = q[2] if s > 0 else q[1]
        r.poly([(e[0] - 6, e[1] + 6), (e[0] - 1, e[1] + 6), (q[2][0] - 1.5, y1 - P["cb"]),
                (q[2][0] - 6, y1 - P["cb"])], "$coat.shade", stroke="none")
        cb = P["cb"]
        r.poly([(x1 - P["s1"] + 0.5, y1 - cb), (x1 + P["s1"] - 0.5, y1 - cb), (x1 + P["s1"], y1),
                (x1 - P["s1"], y1)], "$coat.shade", stroke="none")
    part(r, J, "wear")


COLOURS = {
    "rounded": {"coat": "#de8a3a", "collar": "#a8571c", "button": "#5d3a1e", "lining": "#5d3a1e",
                "line": "#5a2e0e"},
    "simple": {"coat": "#c98a4b", "collar": "#8f5a2c", "button": "#5d4037", "lining": "#5d4037",
               "line": "#6b4423"},
    "professional": {"coat": "#b47d4a", "collar": "#7f5230", "button": "#5d4037", "lining": "#4a3424",
                     "line": "#48321e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the coat: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Coat", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0))}, **META)
    r.view("front", {})
    r.state("buttoned", {"body": {"swap": "plain"}})
    r.state("open", {"body": {"swap": "open"}})
    r.wear("spine", "top", fit=1.6 if style == "rounded" else 1.3)
    r.data["description"] = (
        f"{style.capitalize()} knee-length camel brown overcoat, front view, standing on its hem: darker collar "
        "and lapels round a lining V, buttons down the front, two pockets, sleeves hanging from the shoulders "
        "(parts sleeve_r on the viewer's left, sleeve_l on the right, pivots at the shoulders). States buttoned "
        "(rest) and open (unbuttoned: the lining shows down the front). " + r.wear_text() + " The coat is 100 cm, shoulder to knee of a 172 cm person.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "coat"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"coat-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
