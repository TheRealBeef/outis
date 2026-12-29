"""Shared kit for hand tools and the things they are used on (mop, brush, easel, watering can, piano, pot ...):
one construction per style for solids, faces, round masses and shade, plus the builders' command line. Structure
only: each item script keeps its own SKELETON / PROPS / META and drawings.

    from _tool_kit import Frame, LINE_W, cli, dark, disc, face, hull, note, spindle
"""
from __future__ import annotations

import argparse
import math
import os

from outis_anim import even, fillet, shade_split, soft

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u along the tool, v across it, + = its lower-right side) -> rig px, turned up ``angle`` degrees."""

    def __init__(self, angle, at=(0.0, 0.0)):
        a = math.radians(angle)
        self.c, self.s, self.at = math.cos(a), math.sin(a), at

    def __call__(self, pts):
        return [[round(self.at[0] + u * self.c + v * self.s, 2), round(self.at[1] - u * self.s + v * self.c, 2)]
                for u, v in pts]

    def pt(self, u, v=0.0):
        return self([(u, v)])[0]


def turned(p, c, deg):
    """``p`` turned ``deg`` (clockwise on screen) about ``c``."""
    a = math.radians(deg)
    x, y = p[0] - c[0], p[1] - c[1]
    return [round(c[0] + x * math.cos(a) - y * math.sin(a), 2), round(c[1] + x * math.sin(a) + y * math.cos(a), 2)]


def hull(r, style, pts, fill, rad=8.0, **kw):
    """A solid's outline: rounded soft and smooth, simple crisp small corners, professional tidy corners."""
    pts = [list(q) for q in pts]
    if style == "rounded":
        holes = kw.pop("holes", None)
        if holes:
            kw["holes"] = [even(fillet(h, rad * 0.8), 3) for h in holes]
        return r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **kw)
    return r.poly(fillet(pts, min(rad, 2.5) if style == "simple" else rad * 0.5), fill, **kw)


def face(r, style, pts, fill, rad=4.0):
    """A stroke-none face or marking laid on a solid."""
    return hull(r, style, pts, fill, rad, stroke="none")


def facets(cx, cy, rx, ry, n=12):
    """A round thing as ``n`` flat sides, level at the top and the bottom."""
    return [[round(cx + rx * math.cos(math.tau * (i + 0.5) / n), 2),
             round(cy + ry * math.sin(math.tau * (i + 0.5) / n), 2)] for i in range(n)]


def disc(r, style, cx, cy, rx, ry, fill, n=12, **kw):
    """A round thing: an ellipse, in simple a few flat facets."""
    if style == "simple":
        return r.poly(facets(cx, cy, rx, ry, n), fill, **kw)
    return r.ellipse(cx, cy, rx, ry, fill, **kw)


def dark(r, pts, a, b, fill, least=3.0):
    """The lower-right piece of ``pts`` cut by the straight line a -> b, laid on in ``fill``."""
    _lit, low = shade_split([list(q) for q in pts], a, b, least=least)
    if low:
        r.poly(low, fill, stroke="none")


def spindle(prof):
    """A turned piece's closed outline (local) from [(u, half width), ...]."""
    return [(u, -w) for u, w in prof] + [(u, w) for u, w in reversed(prof)]


def note(r, style, cx, cy, h, fill="$note"):
    """A quaver ``h`` tall round (cx, cy)."""
    rx = h * (0.27 if style == "professional" else 0.33)
    sw = h * (0.12 if style == "professional" else 0.21)
    sx, top, foot = cx + rx * 0.7, cy - h * 0.5, cy + h * 0.36
    flag = [[sx - sw, top], [sx, top], [sx + h * 0.36, top + h * 0.26], [sx + h * 0.34, top + h * 0.54],
            [sx, top + h * 0.32], [sx, foot], [sx - sw, foot]]
    hull(r, style, flag, fill, 2.0)
    if style == "simple":
        r.poly(facets(cx - sw * 0.3, foot, rx, rx * 0.78, 8), fill)
    else:
        r.ellipse(cx - sw * 0.3, foot, rx, rx * 0.76, fill, rotate=-20)


def cli(build, item, doc, argv=None) -> int:
    """Check sheets of every style (or --style); --save writes the packs whose self-check is clear."""
    ap = argparse.ArgumentParser(description=doc.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", item), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    left = 0
    for name in a.style or list(LINE_W):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"{item}-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        left += bool(found)
        print(name, "issues:", found or "none")
    return 1 if left else 0


__all__ = ["Frame", "LINE_W", "ROOT", "cli", "dark", "disc", "face", "facets", "hull", "note", "soft", "spindle", "turned"]
