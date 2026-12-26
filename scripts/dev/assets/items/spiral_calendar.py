#!/usr/bin/env python3
""""spiral calendar" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/spiral_calendar.py                        # every style: check sheets
    python scripts/dev/assets/items/spiral_calendar.py --style simple --save  # check, and save when clear

Spiral-bound month calendar seen face on (items table: drawn front, views front): a white page with a red month
band, a row of slanted wire coils looping over the top edge through punched holes, a grid of day cells with
today marked red, the next sheets peeking out behind the lower right. Same family as "calendar" (red + white,
same inks per style) but no day number and many coils instead of two rings. One rigid piece (object_rigid).

Styles differ by construction: rounded = one soft hull, few fat pill coils, chunky round day dots, flat front;
simple = cut-card block, square slanted coil tabs, square cells, one straight-chord shade;
professional = real ratio, many slim coils with a lit streak, header shade + gloss, a full 4 x 7 grid.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="spiral_calendar", name="spiral calendar", emoji="1F5D3 FE0F", group="objects", subgroup="office",
            tags=["calendar", "spiral", "month", "date", "schedule", "office", "planner"], kind="object",
            template="object_rigid", size_cm={"h": 20, "w": 22, "d": 1}, drawn="front", main="page", tier=2,
            aliases=["spiral calendar pad", "month calendar", "wall calendar"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"W": 146, "H": 124, "hdr": 32, "r": 20, "n": 6, "wire": 4.5, "rise": 15, "lean": 4, "back": 7,
                "rows": 3, "cols": 5},
    "simple": {"W": 144, "H": 126, "hdr": 30, "r": 6, "n": 7, "wire": 4, "rise": 13, "lean": 4, "back": 6,
               "rows": 4, "cols": 6},
    "professional": {"W": 142, "H": 128, "hdr": 26, "r": 4, "n": 11, "wire": 1.9, "rise": 11, "lean": 3,
                     "back": 4, "rows": 4, "cols": 7},
}


def joints(P):
    return {"body": (0, -P["H"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def rr_pts(x, y, w, h, rt, rb, n=6):
    """Rectangle polygon with top corner radius rt and bottom corner radius rb (evenly spaced arc points)."""
    def arc(cx, cy, rad, a0, a1):
        if rad <= 0:
            return [(cx, cy)]
        return [(cx + rad * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                 cy + rad * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    return (arc(x + rt, y + rt, rt, 180, 270) + arc(x + w - rt, y + rt, rt, 270, 360)
            + arc(x + w - rb, y + h - rb, rb, 0, 90) + arc(x + rb, y + h - rb, rb, 90, 180))


def page_box(P):
    """Front page: x, y, w, h (the next sheets peek out by back to the lower right, standing on y 0)."""
    b = P["back"]
    return (-P["W"] / 2 - b / 2, -P["H"], P["W"], P["H"] - b)


def coil_xs(P, x, w):
    """Coil centres spread across the top edge (a margin of about one pitch each side)."""
    n = P["n"]
    pitch = (w - 0.2 * w) / (n - 1)
    return [x + 0.1 * w + i * pitch for i in range(n)]


def cells(P, x, y, w, h, pad, gap):
    """Day cell boxes (x, y, w, h) filling the page under the month band."""
    gx, gy = x + pad, y + P["hdr"] + pad
    gw, gh = w - 2 * pad, h - P["hdr"] - 2 * pad
    cw, ch = gw / P["cols"], gh / P["rows"]
    return [(gx + c * cw + gap / 2, gy + rw * ch + gap / 2, cw - gap, ch - gap, rw, c)
            for rw in range(P["rows"]) for c in range(P["cols"])]


def draw_rounded(r, J, P):
    x, y, w, h = page_box(P)
    b, rad = P["back"], P["r"]
    part(r, J, "body")
    r.rrect(x + b, y + b, w, h, rad, "$page.shade")
    r.rrect(x, y, w, h, rad, "$page")
    hb = y + P["hdr"]
    r.rrect(x, y, w, P["hdr"] + 2 * rad, rad, "$cover", stroke="none")
    r.rrect(x, hb, w, 2 * rad, 2, "$page", stroke="none")
    r.capsule((x + w * 0.34, y + P["hdr"] * 0.62), (x + w * 0.66, y + P["hdr"] * 0.62), 4.5, fill="$label",
              stroke="none")
    for (cx, cy, cw, ch, row, col) in cells(P, x, y, w, h, 9, 7):
        fill = "$cover" if (row, col) == (1, 2) else "$grid"
        r.rrect(cx, cy, cw, ch, min(cw, ch) * 0.4, fill, stroke="none")
    lean = P["lean"]
    for cx in coil_xs(P, x, w):
        r.ellipse(cx + lean, y + 10, P["wire"] * 0.95, 4, "$hole", stroke="none")
        r.capsule((cx - lean, y - P["rise"] + P["wire"]), (cx + lean, y + 9), P["wire"], fill="$ring")


def draw_simple(r, J, P):
    x, y, w, h = page_box(P)
    b, rad = P["back"], P["r"]
    part(r, J, "body")
    r.rrect(x + b, y + b, w, h, rad, "$page.shade")
    r.rrect(x, y, w, h, rad, "$page")
    corner = rr_pts(x, y, w, h, rad, rad, n=3)[8:12]
    r.poly([(x + w, y + h * 0.5)] + corner + [(x + w * 0.45, y + h)],
           "$page.shade", stroke="none")
    r.poly(rr_pts(x, y, w, P["hdr"], rad, 0, n=3), "$cover", stroke="none")
    r.poly([(x + w, y + P["hdr"] * 0.25), (x + w, y + P["hdr"]), (x + w * 0.62, y + P["hdr"])],
           "$cover.shade", stroke="none")
    r.rect(x + w * 0.32, y + P["hdr"] * 0.5, w * 0.36, 7, "$label", r=1, stroke="none")
    for (cx, cy, cw, ch, row, col) in cells(P, x, y, w, h, 8, 5):
        fill = "$cover" if (row, col) == (1, 3) else "$grid"
        r.rect(cx, cy, cw, ch, fill, r=1, stroke="none")
    lean, t = P["lean"], P["wire"]
    for cx in coil_xs(P, x, w):
        r.rect(cx + lean - t, y + 6, 2 * t + 1, 6, "$hole", r=0.8, stroke="none")
        top, bot = y - P["rise"], y + 10
        r.poly([(cx - lean - t, top), (cx - lean + t, top), (cx + lean + t, bot), (cx + lean - t, bot)],
               "$ring")


def draw_professional(r, J, P):
    x, y, w, h = page_box(P)
    b, rad = P["back"], P["r"]
    part(r, J, "body")
    r.rrect(x + b, y + b, w, h, rad, "$page.shade")
    r.rrect(x, y, w, h, rad, "$page")
    r.poly([(x, y + h - 6), (x + w, y + h - 6), (x + w, y + h - rad), (x + w - rad, y + h), (x + rad, y + h),
            (x, y + h - rad)], "$page.shade", stroke="none")
    r.poly(rr_pts(x, y, w, P["hdr"], rad, 0, n=3), "$cover")
    r.rect(x, y + P["hdr"] - 6, w, 6, "$cover.shade", stroke="none")
    r.ellipse(x + w * 0.12, y + P["hdr"] * 0.6, w * 0.06, 2, "#ffffff", rotate=-8, stroke="none")
    r.rect(x + w * 0.37, y + P["hdr"] * 0.42, w * 0.26, 5, "$label", r=1.5, stroke="none")
    for (cx, cy, cw, ch, row, col) in cells(P, x, y, w, h, 7, 2.6):
        fill = "$cover" if (row, col) == (1, 4) else "$grid"
        r.rect(cx, cy, cw, ch, fill, r=1, stroke="none")
    lean, t = P["lean"], P["wire"]
    for cx in coil_xs(P, x, w):
        r.ellipse(cx + lean, y + 8, t * 1.4, 2.4, "$hole", stroke="none")
        r.capsule((cx - lean, y - P["rise"] + t), (cx + lean, y + 7), t, fill="$ring")


COLOURS = {
    "rounded": {"page": "#ffffff", "cover": "#e8443a", "ring": "#b8c4d2", "hole": "#5a1410", "label": "#fff3dc",
                "grid": "#e4e4ee", "line": "#5a1410"},
    "simple": {"page": "#ffffff", "cover": "#e8443a", "ring": "#b8c4d2", "hole": "#94261f", "label": "#fff3dc",
               "grid": "#e2e2ea", "line": "#94261f"},
    "professional": {"page": "#f7f6f2", "cover": "#c94a3f", "ring": "#c4cad1", "hole": "#501d19",
                     "label": "#f8efdc", "grid": "#dcdcd8", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Spiral calendar", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    look = {"rounded": "soft rounded", "simple": "crisp cut-card", "professional": "clean"}[style]
    r.data["description"] = (f"{style.capitalize()} spiral calendar, front view: {look} white page with a red "
                             "month band, a row of slanted wire coils looping over the top edge and a grid of day "
                             "cells with today in red; the next sheets peek out behind. One rigid piece.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "spiral_calendar"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"spiral_calendar-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
