#!/usr/bin/env python3
""""calendar" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/calendar.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/calendar.py --style simple --save  # check, and save when clear

Desk calendar seen face on (items table: drawn front, views front): a page with a red header band, two binding
rings poking above the top edge, a big day number "14", the next sheets peeking out behind the lower right.
One rigid piece (object_rigid: body only).

Styles differ by construction: rounded = one soft hull, pill rings, chunky round-capped number, no shade on the
flat front; simple = cut-card block with small corners, square ring tabs, block digits, one straight-chord shade;
professional = real ratio, thin edges, header shade strip + gloss streak, slim rings, day grid.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

import _digits as D  # noqa: E402
from outis_anim import Rig  # noqa: E402

META = dict(id="calendar", name="calendar", emoji="1F4C5", group="objects", subgroup="office",
            tags=["calendar", "date", "day", "month", "schedule", "office", "planner"], kind="object",
            template="object_rigid", size_cm={"h": 20, "w": 17.5, "d": 2}, drawn="front", main="page", tier=1,
            aliases=["date", "desk calendar", "calendar page"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"W": 128, "H": 124, "hdr": 38, "r": 24, "ring": 7.5, "rise": 16, "ring_x": 30, "back": 7},
    "simple": {"W": 124, "H": 128, "hdr": 34, "r": 6, "ring": 6.5, "rise": 14, "ring_x": 30, "back": 6},
    "professional": {"W": 118, "H": 130, "hdr": 30, "r": 5, "ring": 3.6, "rise": 12, "ring_x": 30, "back": 4},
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


def number_strokes(cx, cy, h, gap=0.18, aspect=0.62):
    """The day number "14": stroke lists centred on cx, cy, h tall (shared glyphs: _digits.py)."""
    return D.number_strokes(cx, cy, h, "14", gap=gap, aspect=aspect)


def draw_rounded(r, J, P):
    x, y, w, h = page_box(P)
    b, rad = P["back"], P["r"]
    part(r, J, "body")
    r.rrect(x + b, y + b, w, h, rad, "$page.shade")
    r.rrect(x, y, w, h, rad, "$page")
    hb = y + P["hdr"]
    r.rrect(x, y, w, P["hdr"] + 2 * rad, rad, "$cover", stroke="none")
    r.rrect(x, hb, w, 2 * rad, 2, "$page", stroke="none")
    r.capsule((x + w * 0.32, y + P["hdr"] * 0.5), (x + w * 0.68, y + P["hdr"] * 0.5), 5, fill="$label",
              stroke="none")
    cx = x + w / 2
    for sx in (-1, 1):
        rx = cx + sx * P["ring_x"]
        r.ellipse(rx, y + 10, P["ring"] * 0.9, 5, "$hole", stroke="none")
        r.capsule((rx, y - P["rise"] + P["ring"]), (rx, y + 8), P["ring"], fill="$ring")
    ny = y + P["hdr"] + (h - P["hdr"]) * 0.5
    for s in number_strokes(cx, ny, (h - P["hdr"]) * 0.5):
        r.line(s, "$num", 10, smooth=False)


def block_digits(cx, cy, h, t):
    """Block digits "14" from straight-sided quads (t = bar thickness; _digits.py)."""
    return D.block_digits(cx, cy, h, t, "14", gap=0.2)


def draw_simple(r, J, P):
    x, y, w, h = page_box(P)
    b, rad = P["back"], P["r"]
    part(r, J, "body")
    r.rrect(x + b, y + b, w, h, rad, "$page.shade")
    r.rrect(x, y, w, h, rad, "$page")
    corner = rr_pts(x, y, w, h, rad, rad, n=3)[8:12]
    r.poly([(x + w, y + h * 0.52)] + corner + [(x + w * 0.42, y + h)],
           "$page.shade", stroke="none")
    r.poly(rr_pts(x, y, w, P["hdr"], rad, 0, n=3), "$cover", stroke="none")
    r.poly([(x + w, y + P["hdr"] * 0.25), (x + w, y + P["hdr"]), (x + w * 0.62, y + P["hdr"])],
           "$cover.shade", stroke="none")
    r.rrect(x + w * 0.3, y + P["hdr"] * 0.4, w * 0.4, 8, 1, "$label", stroke="none")
    cx = x + w / 2
    for sx in (-1, 1):
        rx = cx + sx * P["ring_x"]
        r.rrect(rx - P["ring"] * 0.9, y + 6, P["ring"] * 1.8, 6, 0.8, "$hole", stroke="none")
        r.rrect(rx - P["ring"], y - P["rise"], P["ring"] * 2, P["rise"] + 10, 2, "$ring")
    ny = y + P["hdr"] + (h - P["hdr"]) * 0.5
    for q in block_digits(cx - 3, ny, (h - P["hdr"]) * 0.5, 9):
        r.poly(q, "$num", stroke="none")


def draw_professional(r, J, P):
    x, y, w, h = page_box(P)
    b, rad = P["back"], P["r"]
    part(r, J, "body")
    r.rrect(x + b, y + b, w, h, rad, "$page.shade")
    r.rrect(x, y, w, h, rad, "$page")
    r.poly([(x, y + h - 7), (x + w, y + h - 7), (x + w, y + h - rad), (x + w - rad, y + h), (x + rad, y + h),
            (x, y + h - rad)], "$page.shade", stroke="none")
    r.poly(rr_pts(x, y, w, P["hdr"], rad, 0, n=3), "$cover")
    r.poly([(x, y + P["hdr"] - 7), (x + w, y + P["hdr"] - 7), (x + w, y + P["hdr"]), (x, y + P["hdr"])],
           "$cover.shade", stroke="none")
    r.ellipse(x + w * 0.15, y + P["hdr"] * 0.55, w * 0.07, 2, "#ffffff", rotate=-8, stroke="none")
    r.rrect(x + w * 0.36, y + P["hdr"] * 0.36, w * 0.28, 6, 1.5, "$label", stroke="none")
    cx = x + w / 2
    for sx in (-1, 1):
        rx = cx + sx * P["ring_x"]
        r.ellipse(rx, y + 8, P["ring"] * 1.2, 2.6, "$hole", stroke="none")
        r.capsule((rx, y - P["rise"] + P["ring"]), (rx, y + 7), P["ring"], fill="$ring")
        r.line([(rx - 1.2, y - P["rise"] + P["ring"] + 1), (rx - 1.2, y + 1)], "#ffffff", 1.2, smooth=False)
    top = y + P["hdr"] + 8
    nh = (h - P["hdr"]) * 0.42
    for s in number_strokes(cx, top + nh / 2, nh, aspect=0.55):
        r.line(s, "$num", 6.5, smooth=False)
    cw, gap = (w - 22) / 7, 2.6
    gy = top + nh + 9
    for row in range(2):
        for col in range(7):
            fill = "$cover" if (row, col) == (0, 3) else "$grid"
            r.rrect(x + 11 + col * cw + gap / 2, gy + row * (cw * 0.8), cw - gap, cw * 0.8 - gap, 1, fill,
                    stroke="none")


COLOURS = {
    "rounded": {"page": "#ffffff", "cover": "#e8443a", "ring": "#b8c4d2", "hole": "#5a1410", "label": "#fff3dc",
                "num": "#4a4f5a", "line": "#5a1410"},
    "simple": {"page": "#ffffff", "cover": "#e8443a", "ring": "#b8c4d2", "hole": "#94261f", "label": "#fff3dc",
               "num": "#4a4f5a", "line": "#94261f"},
    "professional": {"page": "#f7f6f2", "cover": "#c94a3f", "ring": "#c4cad1", "hole": "#501d19",
                     "label": "#f8efdc", "num": "#262b33", "grid": "#dcdcd8", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Calendar", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    look = {"rounded": "soft rounded", "simple": "crisp cut-card", "professional": "clean"}[style]
    r.data["description"] = (f"{style.capitalize()} calendar, front view: {look} white page with a red header "
                             "band, two binding rings on top and the day number 14; the next sheets peek out "
                             "behind. One rigid piece.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "calendar"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"calendar-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
