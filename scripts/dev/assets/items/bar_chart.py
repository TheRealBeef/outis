#!/usr/bin/env python3
""""bar chart" (four coloured bars on a base with an upright axis) in every style (rounded, simple,
professional) from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the base and the axis, on y 0) + bar_1..bar_4 (each pivots at its foot on the base
  top), the same in every style;
- ``PROPS``: per style the base / axis / bar sizes and the bar heights;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states (high = as drawn, low = the bars shrunk: the bars grow
  or fall when the state changes).

    python scripts/dev/assets/items/bar_chart.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/bar_chart.py --style simple --save

Rounded = chunky soft bars on a soft L hull, flat; simple = straight-sided cut-card bars, one chord shade down
each bar's right; professional = slim real-ratio bars with a shaded side face, a lit top face and a gloss
streak, a thin slab base with axis ticks.

Rig coords: y down, ground at y 0, x 0 under the chart centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="bar_chart", name="bar chart", emoji="1F4CA", group="objects", subgroup="office",
            tags=["bar chart", "chart", "graph", "statistics", "data", "report", "results", "presentation"],
            kind="object", template="object_rigid", drawn="side", main="blue", tier=1,
            aliases=["bar graph", "column chart", "stats"])

# body = base + axis (root); bars hang off it, behind it (their feet tuck under the base top)
SKELETON = {"body": (None, 0), "bar_1": ("body", -1), "bar_2": ("body", -1), "bar_3": ("body", -1),
            "bar_4": ("body", -1)}
BARS = ["bar_1", "bar_2", "bar_3", "bar_4"]
SLOTS = ["green", "orange", "red", "blue"]
HEIGHT_CM = 20
LOW = [0.75, 0.45, 0.6, 0.35]

PROPS = {
    "rounded": {"x0": -104, "x1": 114, "base": 18, "axis": (16, 152), "bar": 24, "gap": 25,
                "h": [62, 106, 82, 130], "rad": 11},
    "simple": {"x0": -100, "x1": 102, "base": 14, "axis": (13, 150), "bar": 30, "gap": 15,
               "h": [60, 104, 80, 128], "rad": 3},
    "professional": {"x0": -100, "x1": 104, "base": 9, "axis": (7, 150), "bar": 26, "gap": 17,
                     "h": [58, 102, 78, 126], "rad": 2, "depth": (8, -6)},
}

COLOURS = {
    "rounded": {"blue": "#3d8bff", "green": "#5cc46a", "orange": "#ff7a2e", "red": "#e8443a", "frame": "#9aa3ad",
                "line": "#143468"},
    "simple": {"blue": "#3d8bff", "green": "#5cc46a", "orange": "#ff9a2e", "red": "#e8443a", "frame": "#9aa3ad",
               "line": "#1f4f9e"},
    "professional": {"blue": "#3a7cc4", "green": "#4e9a58", "orange": "#d9843a", "red": "#c94a3f",
                     "frame": "#9b9ea3", "line": "#183253"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def bars(P):
    """Each bar's frame (slot, x0, x1, y_top, y_foot); y_foot = the base top."""
    top = -P["base"]
    x = P["x0"] + P["axis"][0]
    out = []
    for slot, h in zip(SLOTS, P["h"]):
        x += P["gap"]
        out.append((slot, x, x + P["bar"], top - h, top))
        x += P["bar"]
    return out


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, joint, parent=parent, std="body" if pid == "body" else None, z=z)


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def rpoly(r, pts, fill, rad, **kw):
    """Polygon with rounded corners (quadratic curve at each corner, rad px back); rad may be a list."""
    n, out = len(pts), []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        ri = rad[i] if isinstance(rad, (list, tuple)) else rad

        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(ri, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        out.append(f"{'M' if not i else 'L'} {a[0]:.1f} {a[1]:.1f} Q {p1[0]:.1f} {p1[1]:.1f} {b[0]:.1f} {b[1]:.1f}")
    return r.path(" ".join(out) + " Z", fill, **kw)


def frame_pts(P):
    """The L of base + axis, clockwise from the bottom left."""
    x0, x1, b = P["x0"], P["x1"], P["base"]
    aw, ah = P["axis"]
    return [(x0, -ah), (x0 + aw, -ah), (x0 + aw, -b), (x1, -b), (x1, 0), (x0, 0)]


def draw_rounded(r, P):
    rad = P["rad"]
    part(r, "body", [0, 0])
    rpoly(r, frame_pts(P), "$frame", [rad, rad, 7, rad, rad, rad])
    for pid, (slot, x0, x1, y0, y1) in zip(BARS, bars(P)):
        part(r, pid, [(x0 + x1) / 2, y1])
        rpoly(r, box(x0, y0, x1, y1 + 10), f"${slot}", [rad, rad, 2, 2])


def draw_simple(r, P):
    rad = P["rad"]
    part(r, "body", [0, 0])
    rpoly(r, frame_pts(P), "$frame", rad)
    aw, ah = P["axis"]
    r.poly([(P["x0"] + aw - 8, -ah + 2), (P["x0"] + aw - 2, -ah + 2), (P["x0"] + aw - 2, -P["base"] + 0.5),
            (P["x1"] - 2, -P["base"] + 0.5), (P["x1"] - 2, -1.5), (P["x0"] + 2, -1.5), (P["x0"] + 2, -7.5),
            (P["x0"] + aw - 8, -7.5)], "$frame.shade", stroke="none")
    for pid, (slot, x0, x1, y0, y1) in zip(BARS, bars(P)):
        part(r, pid, [(x0 + x1) / 2, y1])
        rpoly(r, box(x0, y0, x1, y1 + 6), f"${slot}", rad)
        w = x1 - x0
        _, dark = chord_split(box(x0 + 1.5, y0 + 1.5, x1 - 1.5, y1), (x0 + w * 0.6, y1), (x0 + w * 0.7, y0 + 1.5))
        r.poly(dark, f"${slot}.shade", stroke="none")


def draw_professional(r, P):
    dx, dy = P["depth"]
    aw, ah = P["axis"]
    x0, x1, b = P["x0"], P["x1"], P["base"]
    part(r, "body", [0, 0])
    hull = [(x0, -ah), (x0 + aw, -ah), (x0 + aw, -b + dy), (x1 + dx, -b + dy), (x1 + dx, -dy * 0 - 2),
            (x1, 0), (x0, 0)]
    rpoly(r, hull, "$frame", P["rad"])
    r.poly([(x0 + aw, -b), (x0 + aw + 1.5, -b + dy + 1.2), (x1 + dx - 1.5, -b + dy + 1.2), (x1 - 0.5, -b)],
           "$frame.light", stroke="none")
    r.poly([(x1 - 0.5, -b + 0.8), (x1 + dx - 1.2, -b + dy + 1.6), (x1 + dx - 1.2, -2.6), (x1 - 0.5, -1.0)],
           "$frame.shade", stroke="none")
    r.poly(box(x0 + 1.5, -4.0, x1 - 1.0, -1.0), "$frame.shade", stroke="none")
    for k in range(1, 5):
        y = -b - (ah - b) * k / 5
        r.poly(box(x0 + aw * 0.3, y - 1.4, x0 + aw - 0.8, y + 1.4), "$frame.shade", stroke="none")
    for pid, (slot, bx0, bx1, y0, y1) in zip(BARS, bars(P)):
        part(r, pid, [(bx0 + bx1) / 2, y1])
        foot = y1 + 4
        r.poly([(bx0, y0), (bx0 + dx, y0 + dy), (bx1 + dx, y0 + dy), (bx1 + dx, y1 + dy), (bx1, foot),
                (bx0, foot)], f"${slot}")
        r.poly([(bx1, y0 + 0.5), (bx1 + dx - 0.8, y0 + dy + 1.2), (bx1 + dx - 0.8, y1 + dy), (bx1, y1 + 2)],
               f"${slot}.shade", stroke="none")
        r.poly([(bx0 + 1.0, y0 - 0.4), (bx0 + dx + 0.8, y0 + dy + 0.8), (bx1 + dx - 0.8, y0 + dy + 0.8),
                (bx1 - 0.3, y0 - 0.4)], f"${slot}.light", stroke="none")
        h = y1 - y0
        r.poly([(bx0 + 4, y0 + 5), (bx0 + 8, y0 + 5), (bx0 + 7, y0 + 5 + h * 0.42), (bx0 + 4, y0 + 5 + h * 0.4)],
               f"${slot}.light", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Bar chart", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    r.state("high", {pid: {"scale_y": 1} for pid in BARS})
    r.state("low", {pid: {"scale_y": k} for pid, k in zip(BARS, LOW)})
    h = P["axis"][1]
    w = P["x1"] - P["x0"] + P.get("depth", (0, 0))[0]
    meta = dict(META)
    meta["size_cm"] = {"h": HEIGHT_CM, "w": round(HEIGHT_CM * w / h, 1)}
    r.asset(style=style, **meta)
    look = {"rounded": "chunky soft", "simple": "crisp cut-card", "professional": "clean slim"}[style]
    r.data["description"] = (f"{style.capitalize()} bar chart, side view: {look} green, orange, red and blue bars "
                             "on a grey base with an upright axis; states high (as drawn) and low (bars shrunk).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "bar_chart"),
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
        sheet.save(os.path.join(a.out, f"bar_chart-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
