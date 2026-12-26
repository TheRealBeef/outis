#!/usr/bin/env python3
"""Tornado in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root on y 0: the dust cloud where the funnel touches down + the funnel's thin tip) and
  piece_1 ... piece_4 (the swirl bands, bottom -> top, each in front of the one below, pivots at their centres),
  the same in every style. Default motion ripple (items row): the bands churn one after another up the funnel
  (the whirl); the built-in spin turns the whole drawing about its centre, which turns a funnel upside down;
- ``PROPS``: band centres / half sizes per style;
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded: stacked overlapping ellipse bands, soft shade
  crescent under each, round dust puffs; simple: faceted cut-card bands with a straight-chord shade, a faceted
  dust mound; professional: swept swirl bands bowed like rings seen from below, a hard underside shade and a
  light streak top left, a smooth dust contour);
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/tornado.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/tornado.py --style simple --save

Rig coords: y down, ground at y 0 (the dust cloud's base), x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, crescent, even, fillet, shade_split, spline  # noqa: E402

META = dict(id="tornado", name="tornado", emoji="1F32A FE0F", group="travel_places", subgroup="sky & weather",
            tags=["tornado", "twister", "whirlwind", "funnel", "storm", "weather", "wind", "sky"], kind="prop",
            template="object_rigid", drawn="side", main="funnel", tier=1,
            aliases=["twister", "whirlwind", "cyclone funnel", "funnel cloud"])
H_CM = 300

BANDS = ("piece_1", "piece_2", "piece_3", "piece_4")
SKELETON = {"body": (None, 0, "body"), "piece_1": ("body", 1, None), "piece_2": ("body", 2, None),
            "piece_3": ("body", 3, None), "piece_4": ("body", 4, None)}

PROPS = {
    "rounded": {"bands": [(-8, -86, 24, 16), (-4, -110, 38, 19), (4, -136, 54, 21), (14, -164, 70, 24)],
                "tip": [(8, -14, 6), (2, -40, 9), (-6, -66, 13), (-8, -86, 16)],
                "dust": [(-26, -16, 16), (0, -22, 20), (26, -15, 15)], "dust_w": 52},
    "simple": {"bands": [(-8, -86, 23, 15), (-4, -110, 37, 18), (4, -136, 53, 20), (14, -164, 69, 23)],
               "tip": [(8, -14, 5), (2, -40, 8), (-6, -66, 12), (-8, -86, 15)],
               "dust": [], "dust_w": 52},
    "professional": {"bands": [(-8, -88, 21, 17), (-4, -110, 34, 20), (4, -136, 50, 23), (14, -162, 66, 25)],
                     "tip": [(8, -10, 3.5), (2, -38, 6), (-6, -66, 10), (-8, -88, 13)],
                     "dust": [], "dust_w": 50},
}


def joints(P):
    J = {"body": (0, 0)}
    for pid, (cx, cy, _hw, _hh) in zip(BANDS, P["bands"]):
        J[pid] = (cx, cy)
    return J


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def tip_outline(P, smooth=True):
    """Tapered funnel tip: a closed outline round the centre points (bottom -> top), rounded bottom."""
    c = P["tip"]
    if smooth:
        c = spline([(x, y) for x, y, _w in c], per=6, closed=False)
        ws = P["tip"]
        n = len(c)
        widths = [ws[0][2] + (ws[-1][2] - ws[0][2]) * (i / (n - 1)) ** 1.2 for i in range(n)]
    else:
        widths = [w for _x, _y, w in c]
        c = [(x, y) for x, y, _w in c]
    left, right = [], []
    for i, (x, y) in enumerate(c):
        a, b = c[max(i - 1, 0)], c[min(i + 1, len(c) - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L, dx / L
        left.append((x + nx * widths[i], y + ny * widths[i]))
        right.append((x - nx * widths[i], y - ny * widths[i]))
    x0, y0 = c[0]
    w0 = widths[0]
    cap = [(x0 + w0 * math.cos(math.radians(a)), y0 + w0 * 0.8 * math.sin(math.radians(a))) for a in range(20, 170, 30)]
    return right + list(reversed(left)) + cap if smooth else right + list(reversed(left))


def core_outline(P, k=0.5):
    """The funnel's hidden core behind the bands (body part): band centres at k of each half width, so a band
    lifted by the ripple shows more funnel behind it, never a gap."""
    b = P["bands"]
    left = [(cx - hw * k, cy) for cx, cy, hw, _hh in b]
    right = [(cx + hw * k, cy) for cx, cy, hw, _hh in reversed(b)]
    return left + right


def ell(cx, cy, rx, ry, n=36):
    return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]


def draw_rounded(r, J, P):
    part(r, J, "body")
    r.poly(even(fillet(core_outline(P), 8), 3), "$funnel", smooth=True)
    r.poly(even(tip_outline(P), 3), "$funnel", smooth=True)
    for cx, cy, rad in P["dust"]:
        r.circle(cx, cy, rad, "$dust")
    r.poly(crescent(4, -16, 42, 13, 10, 120, 6), "$dust.shade", smooth=True, stroke="none")
    for pid, (cx, cy, hw, hh) in zip(BANDS, P["bands"]):
        part(r, J, pid)
        r.ellipse(cx, cy, hw, hh, "$funnel")
        r.poly(crescent(cx, cy, hw - 4, hh - 4, 15, 150, max(4.5, hh * 0.32)), "$funnel.shade", smooth=True,
               stroke="none")


def facet_band(cx, cy, hw, hh):
    """A faceted lens band: flat-ish top line, straight facets round the ends and the bowed underside."""
    return [(cx - hw * 0.72, cy - hh), (cx + hw * 0.72, cy - hh), (cx + hw, cy - hh * 0.3), (cx + hw * 0.9, cy + hh * 0.35),
            (cx + hw * 0.55, cy + hh * 0.85), (cx, cy + hh), (cx - hw * 0.55, cy + hh * 0.85),
            (cx - hw * 0.9, cy + hh * 0.35), (cx - hw, cy - hh * 0.3)]


def draw_simple(r, J, P):
    part(r, J, "body")
    r.poly(fillet(core_outline(P), 3), "$funnel")
    r.poly(tip_outline(P, smooth=False) + [(P["tip"][0][0], 0)], "$funnel")
    dust = [(-50, 0), (50, 0), (48, -10), (36, -22), (18, -28), (6, -36), (-12, -36), (-24, -28), (-40, -24),
            (-50, -12)]
    r.poly(dust, "$dust")
    _lit, dark = shade_split(dust, (50, -16), (-6, 0), least=6)
    if dark:
        r.poly(dark, "$dust.shade", stroke="none")
    for pid, (cx, cy, hw, hh) in zip(BANDS, P["bands"]):
        part(r, J, pid)
        pts = facet_band(cx, cy, hw, hh)
        r.poly(pts, "$funnel")
        _lit, dark = shade_split(pts, (cx + hw * 1.05, cy - hh * 0.2), (cx - hw * 0.4, cy + hh * 1.05), least=6)
        if dark:
            r.poly(dark, "$funnel.shade", stroke="none")


def swirl_band(cx, cy, hw, hh, n=40):
    """A bowed band: top edge a shallow arc, underside a deep arc (a ring seen from below), soft tapered ends."""
    top, bot = [], []
    for i in range(n + 1):
        t = -1 + 2 * i / n
        x = cx + hw * t
        end = (1 - t * t) ** 0.5
        top.append((x, cy - hh * 0.55 * end - hh * 0.25 * t * t + hh * 0.1 * t))
        bot.append((x, cy + hh * 0.45 * end + hh * 0.35 * (1 - t * t) - hh * 0.25 * t * t + hh * 0.1 * t))
    return top + list(reversed(bot))[1:-1]


def draw_professional(r, J, P):
    part(r, J, "body")
    r.poly(even(fillet(core_outline(P), 6), 3), "$funnel", smooth=True)
    r.poly(even(tip_outline(P), 3), "$funnel", smooth=True)
    dust = even(fillet([(-48, 0), (48, 0), (46, -10), (30, -20), (16, -24), (4, -32), (-14, -30), (-26, -22),
                        (-42, -18), (-50, -8)], 7), 3)
    r.poly(dust, "$dust", smooth=True)
    r.poly([(-46, -2), (46, -2), (44, -8), (20, -9), (0, -6), (-30, -7)], "$dust.shade", stroke="none")
    for pid, (cx, cy, hw, hh) in zip(BANDS, P["bands"]):
        part(r, J, pid)
        pts = swirl_band(cx, cy, hw, hh)
        r.poly(pts, "$funnel", smooth=True)
        win = [(cx - hw * 2, cy + hh * 0.18), (cx + hw * 2, cy - hh * 0.02), (cx + hw * 2, cy + hh * 3),
               (cx - hw * 2, cy + hh * 3)]
        sh = clip(pts, win)
        if sh:
            r.poly(sh, "$funnel.shade", stroke="none")
        r.ellipse(cx - hw * 0.45, cy - hh * 0.18, hw * 0.22, max(1.8, hh * 0.09), "$funnel.light", rotate=-4,
                  stroke="none")


COLOURS = {
    "rounded": {"funnel": "#9aa3ad", "dust": "#c98a4b", "line": "#2b333d"},
    "simple": {"funnel": "#9aa3ad", "dust": "#c98a4b", "line": "#4a525c"},
    "professional": {"funnel": "#9b9ea3", "dust": "#cf9f6e", "line": "#41454b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Tornado", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    from outis_anim import bounds
    x0, y0, x1, _y1 = bounds(r.shapes())
    meta = dict(META)
    meta["size_cm"] = {"h": H_CM, "w": round(H_CM * (x1 - x0) / -y0)}
    r.asset(style=style, **meta)
    r.view("side", {})
    look = {"rounded": "chunky round", "simple": "faceted", "professional": "swept"}[style]
    r.data["description"] = (
        f"{style.capitalize()} tornado, side view: a grey funnel of {look} swirl bands widening upward from a thin "
        "tip that touches down in a tan dust cloud. The bands are parts piece_1 (bottom) ... piece_4 (top): the "
        "default ripple motion churns them one after another up the funnel (the whirl); drift moves it along.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "tornado"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"tornado-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
