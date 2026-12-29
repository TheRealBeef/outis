#!/usr/bin/env python3
"""Lab coat in every style (rounded, simple, professional) from one shared structure.

- ``SKELETON``: body (root, hem on y 0) + sleeve_r / sleeve_l (behind the body, pivots at the shoulders; ``_r`` on
  the viewer's left) + wear (drawing-less: the collar's centre);
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes, with the ``open`` body;
- ``build(style)``: skeleton + drawing + metadata + states (buttoned / open).

    python scripts/dev/assets/items/lab_coat.py [--style simple] [--out DIR] [--save]

A white knee-length coat: notched lapels, pens in the breast pocket, two big patch pockets, long plain sleeves.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, fillet, shade_split, soft  # noqa: E402

META = dict(id="lab_coat", name="lab coat", emoji="1F97C", group="objects", subgroup="clothing",
            tags=["lab coat", "white coat", "scientist", "doctor", "laboratory", "science", "clothing", "wearable"],
            kind="object", template="object_rigid", drawn="front", main="coat", tier=2,
            aliases=["white coat", "laboratory coat", "doctor's coat"])
REAL_H = 105

SKELETON = {"body": (None, 0), "sleeve_r": ("body", -1), "sleeve_l": ("body", -1), "wear": ("body", 1)}

# H height; nk / sh / ah / hw half widths of neck, shoulders, chest, hem; sy shoulder drop; vd V depth;
# sl / so sleeve length and outward lean; s0 / s1 sleeve half widths; px / py / pw / ph patch pocket;
# bx / by / bw / bh breast pocket (top centre, half width, height); wy the wear spot below the collar top
PROPS = {
    "rounded": {"H": 144, "nk": 21, "sh": 46, "sy": 17, "ah": 36, "hw": 48, "vd": 42, "sl": 84, "so": 15,
                "s0": 15, "s1": 13, "px": 26, "py": 42, "pw": 13, "ph": 25, "bx": 22, "by": 84, "bw": 9, "bh": 16,
                "wy": -9},
    "simple": {"H": 148, "nk": 18, "sh": 47, "sy": 15, "ah": 36, "hw": 48, "vd": 45, "sl": 90, "so": 12,
               "s0": 14, "s1": 12, "px": 26, "py": 42, "pw": 13, "ph": 25, "bx": 21, "by": 88, "bw": 9, "bh": 17,
               "wy": 5},
    "professional": {"H": 156, "nk": 14, "sh": 46, "sy": 14, "ah": 36, "hw": 45, "vd": 52, "sl": 96, "so": 9,
                     "s0": 12, "s1": 10, "px": 25, "py": 62, "pw": 12, "ph": 28, "bx": 21, "by": 98, "bw": 8,
                     "bh": 17, "wy": 3},
}


def joints(P):
    T, x = -P["H"], P["sh"] - 9
    return {"body": (0.0, 0.0), "sleeve_r": (-x, T + P["sy"] + 6), "sleeve_l": (x, T + P["sy"] + 6),
            "wear": (0.0, T + P["wy"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, z=z)


def cuff(J, P, side):
    x, y = J["sleeve_r" if side < 0 else "sleeve_l"]
    return x + side * P["so"], y + P["sl"]


def box(cx, top, hw, h, taper=0.0):
    return [(cx - hw, top), (cx + hw, top), (cx + hw - taper, top + h), (cx - hw + taper, top + h)]


def opening(P, opened, e, hem):
    """Where the inside shows: the neck V, or one gap from the neck to the hem when unbuttoned."""
    T, nk, vd = -P["H"], P["nk"], P["vd"]
    if not opened:
        return [(-nk + e, T + e), (nk - e, T + e), (0, T + vd)]
    return [(-nk + e, T + e), (nk - e, T + e), (8, T + vd), (15, -hem), (-15, -hem), (-8, T + vd)]


def buttons(P, n, opened=None):
    """Button heights; the open front shows only those above the patch pockets."""
    top, bot = -P["H"] + P["vd"] + 13, -P["py"] + P["ph"] - 2
    ys = [top + (bot - top) * i / (n - 1) for i in range(n)]
    return [y for y in ys if y < -P["py"] - 6] if opened else ys


def draw_rounded(r, J, P):
    T, nk, sh, ah, hw, vd = -P["H"], P["nk"], P["sh"], P["ah"], P["hw"], P["vd"]
    ys = T + P["sy"]
    part(r, J, "body")
    hull = soft([(-nk, T), (nk, T), (sh, ys), (ah + 2, ys + 34), (hw, 0), (-hw, 0), (-ah - 2, ys + 34), (-sh, ys)],
                [10, 10, 14, 14, 16, 16, 14, 14], count=72)
    for name in (None, "open"):
        r.draw(name)
        gap = 7 if name else 0
        r.poly(hull, "$coat", smooth=True)
        for s in (-1, 1):
            r.capsule((s * (ah - 1), ys + 34), (s * (ah + 3), ys + 66), 2.6, fill="$coat.shade", stroke="none")
        r.poly(soft(opening(P, name, 4, 6), 3, count=56 if name else 20), "$inside", smooth=True, stroke="none")
        if not name:
            r.capsule((2, T + vd + 4), (2, -8), 2.2, fill="$coat.shade", stroke="none")
        for s in (-1, 1):
            for dx, dy, fill in ((3.5, 4, "$coat.shade"), (0, 0, "$coat")):
                r.poly(soft([(s * (nk - 5), T + 4), (s * (nk + 6 + dx), T + 7), (s * (nk + 7 + dx), T + vd * 0.55 + dy),
                             (s * (1.5 + gap), T + vd + 4 + dy)], [2, 5, 6, 2], count=30), fill, smooth=True, stroke="none")
        for y in buttons(P, 3, name):
            r.circle(-18 if name else 2, y, 5, "$button", stroke="none")
        for s in (-1, 1):
            cx = s * (P["px"] + (3 if name else 0))
            r.rect(cx - P["pw"], -P["py"], 2 * P["pw"], P["ph"], "$pocket", r=7, stroke="none")
            r.capsule((cx - P["pw"] + 4, -P["py"] + 4), (cx + P["pw"] - 4, -P["py"] + 4), 4, fill="$coat.shade",
                      stroke="none")
        bx, by, bw = P["bx"] + 1, -P["by"], P["bw"]
        r.capsule((bx - 4, by - 7), (bx - 4, by + 5), 3, fill="$pen", stroke="none")
        r.capsule((bx + 4, by - 5), (bx + 4, by + 5), 3, fill="$pen2", stroke="none")
        r.rect(bx - bw, by, 2 * bw, P["bh"], "$pocket", r=5, stroke="none")
    r.draw()
    for pid, s in (("sleeve_r", -1), ("sleeve_l", 1)):
        part(r, J, pid)
        x, y = cuff(J, P, s)
        jx, jy = J[pid]
        r.capsule((jx, jy + 4), (x, y - P["s1"]), P["s0"], P["s1"], fill="$coat")
        r.capsule((x - 6, y - 11), (x + 6, y - 12), 2.4, fill="$coat.shade", stroke="none")
    part(r, J, "wear")


def draw_simple(r, J, P):
    T, H, nk, sh, ah, hw, vd = -P["H"], P["H"], P["nk"], P["sh"], P["ah"], P["hw"], P["vd"]
    ys = T + P["sy"]
    part(r, J, "body")
    hull = fillet([(-nk, T), (nk, T), (sh, ys), (ah, ys + 32), (hw, 0), (-hw, 0), (-ah, ys + 32), (-sh, ys)],
                  [3, 3, 5, 4, 3, 3, 4, 5], 3)
    for name in (None, "open"):
        r.draw(name)
        gap = 7 if name else 0
        r.poly(hull, "$coat")
        _lit, dark = shade_split(hull, (hw * 0.15, 2), (hw + 6, -H * 0.5), least=6)
        if dark:
            r.poly(dark, "$coat.shade", stroke="none")
        for s in (-1, 1):
            r.poly([(s * (ah - 1), ys + 34), (s * (ah + 3.5), ys + 74), (s * ah, ys + 74), (s * (ah - 5), ys + 36)],
                   "$coat.shade", stroke="none")
        r.poly(opening(P, name, 3, 3), "$inside", stroke="none")
        if not name:
            r.poly([(0, T + vd + 4), (4, T + vd + 4), (4, -4), (0, -4)], "$coat.shade", stroke="none")
        for s in (-1, 1):
            for dx, dy, fill in ((4, 4, "$coat.shade"), (0, 0, "$pocket")):
                r.poly([(s * (nk - 4), T + 3), (s * (nk + 5 + dx), T + 5.5), (s * (nk + 8 + dx), T + vd * 0.5 + dy),
                        (s * (1 + gap), T + vd + 3 + dy), (s * gap, T + vd)], fill, stroke="none")
        bx = -17 if name else 2
        for y in buttons(P, 3, name):
            r.poly(fillet(box(bx, y - 4.5, 4.5, 9), 1.3, 2), "$button", stroke="none")
        for s in (-1, 1):
            cx = s * (P["px"] + (3 if name else 0))
            r.poly(fillet(box(cx, -P["py"], P["pw"], P["ph"]), [1, 1, 4, 4], 2), "$pocket", stroke="none")
            r.poly(box(cx, -P["py"], P["pw"], 6), "$trim", stroke="none")
        bx, by = P["bx"] + 1, -P["by"]
        r.poly(box(bx - 4, by - 10, 2.8, 14), "$pen", stroke="none")
        r.poly(box(bx + 4, by - 7, 2.8, 12), "$pen2", stroke="none")
        r.poly(fillet(box(bx, by, P["bw"], P["bh"]), [1, 1, 3, 3], 2), "$pocket", stroke="none")
        r.poly(box(bx, by, P["bw"], 4.5), "$trim", stroke="none")
    r.draw()
    for pid, s in (("sleeve_r", -1), ("sleeve_l", 1)):
        part(r, J, pid)
        (jx, jy), (x, y) = J[pid], cuff(J, P, s)
        s0, s1 = P["s0"], P["s1"]
        q = [(jx - s0, jy - 7), (jx + s0, jy - 7), (x + s1, y), (x - s1, y)]
        r.poly(fillet(q, [2, 2, 3, 3], 3), "$coat")
        _lit, dark = shade_split(q, (x - 8, y), (x + 15, y - 46), least=6)
        if dark:
            r.poly(dark, "$coat.shade", stroke="none")
        r.poly(box(x - s * 0.8, y - 14, s1 - 2.4, 4.6), "$trim", stroke="none")
    part(r, J, "wear")


def draw_professional(r, J, P):
    T, nk, sh, ah, hw, vd = -P["H"], P["nk"], P["sh"], P["ah"], P["hw"], P["vd"]
    ys = T + P["sy"]
    ya = ys + 32
    part(r, J, "body")
    hull = fillet([(-nk, T), (nk, T), (sh, ys), (ah, ya), (ah - 1, ya + 32), (hw, 0), (-hw, 0), (-ah + 1, ya + 32),
                   (-ah, ya), (-sh, ys)], [3, 3, 7, 4, 14, 2, 2, 14, 4, 7], 4)
    for name in (None, "open"):
        r.draw(name)
        gap = 7 if name else 0
        r.poly(hull, "$coat")
        r.poly([(ah - 7, ya + 3), (ah - 1.5, ya + 3), (ah - 2.5, ya + 32), (hw - 1.5, -1.5), (hw - 11, -1.5),
                (ah - 8, ya + 32)], "$coat.shade", stroke="none")
        r.poly([(-ah + 1.5, ya + 2), (-ah + 4.5, ya + 4), (-ah + 4, ya + 40), (-ah + 1.5, ya + 40)], "$coat.shade",
               stroke="none")
        r.poly(soft([(-sh + 5, ys + 5), (-nk - 9, T + 9), (-nk - 8, T + 12.5), (-sh + 6, ys + 9)], 1.5, count=16),
               "#ffffff", stroke="none")
        r.poly(opening(P, name, 2, 1), "$inside")
        if not name:
            r.poly([(3, T + vd + 2), (5.4, T + vd + 2), (5.4, -2), (3, -2)], "$coat.shade", stroke="none")
        for s in (-1, 1):
            r.poly([(s * (nk + 6), T + 6), (s * (nk + 13), T + 27), (s * (nk + 11), T + 34), (s * (4 + gap), T + vd + 6),
                    (s * (2 + gap), T + vd)], "$coat.shade", stroke="none")
            r.poly([(s * (nk - 2), T + 1.5), (s * (nk + 5), T + 3.5), (s * (nk + 8), T + 19), (s * (nk + 2), T + 21),
                    (s * (nk + 9), T + 27), (s * (1.5 + gap), T + vd + 2), (s * gap, T + vd)], "$coat")
        for y in buttons(P, 4, name):
            r.circle(-15 if name else 0, y, 3.2, "$button")
        for s in (-1, 1):
            cx = s * (P["px"] + (2 if name else 0))
            r.poly(fillet(box(cx, -P["py"], P["pw"], P["ph"]), [0.5, 0.5, 4, 4], 3), "$coat")
            r.poly(box(cx, -P["py"] + 4.5, P["pw"] - 1, 2.2), "$coat.shade", stroke="none")
        bx, by, bw = P["bx"] + 1, -P["by"], P["bw"]
        r.poly(box(bx - 3.5, by - 9, 1.9, 14), "$pen")
        r.poly(box(bx + 2, by - 6.5, 1.9, 12), "$pen2")
        r.poly(fillet(box(bx, by, bw, P["bh"]), [0.5, 0.5, 3, 3], 3), "$coat")
        r.poly(box(bx, by + 3.5, bw - 1, 2.2), "$coat.shade", stroke="none")
    r.draw()
    for pid, s in (("sleeve_r", -1), ("sleeve_l", 1)):
        part(r, J, pid)
        (jx, jy), (x, y) = J[pid], cuff(J, P, s)
        s0, s1 = P["s0"], P["s1"]
        q = [(jx - s0, jy - 8), (jx + s0, jy - 8), (x + s1, y), (x - s1, y)]
        mid = ((q[1][0] + q[2][0]) / 2 + 1.5, (q[1][1] + q[2][1]) / 2) if s > 0 else None
        mid_l = ((q[0][0] + q[3][0]) / 2 - 1.5, (q[0][1] + q[3][1]) / 2) if s < 0 else None
        pts = [q[0], q[1]] + ([mid] if mid else []) + [q[2], q[3]] + ([mid_l] if mid_l else [])
        r.poly(fillet(pts, [5, 5, 20, 2, 2] if mid else [5, 5, 2, 2, 20], 5), "$coat")
        r.poly([(x + s1 - 5.5, y - 48), (x + s1 - 1.6, y - 48), (x + s1 - 1.2, y - 1.5), (x + s1 - 6, y - 1.5)],
               "$coat.shade", stroke="none")
        r.poly(box(x, y - 11, s1 - 1.2, 2.2), "$coat.shade", stroke="none")
    part(r, J, "wear")


COLOURS = {
    "rounded": {"coat": "#ffffff", "pocket": "#dfeaf5", "inside": "#8fb2d6", "button": "#5f7690", "pen": "#3d8bff",
                "pen2": "#e8443a", "line": "#2f3a48"},
    "simple": {"coat": "#f4f6f8", "pocket": "#dde6ee", "trim": "#a9b9c8", "inside": "#8ea6bd", "button": "#5f7285",
               "pen": "#3d8bff", "pen2": "#e8443a", "line": "#46535f"},
    "professional": {"coat": "#eceff2", "inside": "#93a3b3", "button": "#c4cad1", "pen": "#3a7cc4",
                     "pen2": "#c94a3f", "line": "#434c57"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 1.9, "simple": 1.6, "professional": 1.5}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Lab coat", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0))}, **META)
    r.view("front", {})
    r.state("buttoned", {"body": {"swap": "plain"}})
    r.state("open", {"body": {"swap": "open"}})
    r.wear("spine", "top", fit=FIT[style])
    r.data["description"] = (
        f"{style.capitalize()} white knee-length lab coat, front view, standing on its hem: notched lapels round a "
        "V neck, buttons down the front, a breast pocket with a blue and a red pen, two patch pockets, long sleeves "
        "(parts sleeve_r on the viewer's left, sleeve_l on the right, pivots at the shoulders). States buttoned "
        "(rest) and open (unbuttoned: the inside shows down the front). " + r.wear_text()
        + f" The coat is {REAL_H} cm, shoulder to knee of a 172 cm person.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "lab_coat"),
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
        sheet.save(os.path.join(a.out, f"lab_coat-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
