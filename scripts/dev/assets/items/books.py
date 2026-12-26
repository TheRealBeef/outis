#!/usr/bin/env python3
""""books" (a stack of three books) in every style (rounded, simple, professional) from one shared structure
(the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0), the same in every style (one piece: nothing moves);
- ``PROPS``: per style the three books (length, thickness, offset, tilt, spine side) and board / spine sizes;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/books.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/books.py --style simple --save

Side view of a stack lying flat: red (bottom, main), blue, green (top, a little askew). Each book shows its
covers as bands top and bottom, the cream page block between them and the spine at one end.
Rounded = chunky soft blocks, flat; simple = straight-sided cut-card blocks, one chord shade per page block;
professional = thinner real-ratio books, rounded spines, underside shade, gloss streak on the covers, page lines.

Rig coords: y down, ground at y 0, x 0 under the stack centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig  # noqa: E402

META = dict(id="books", name="books", emoji="1F4DA", group="objects", subgroup="book-paper",
            tags=["books", "book", "stack", "reading", "library", "study", "school"], kind="object",
            template="object_rigid", size_cm={"h": 14, "w": 26, "d": 19}, ground=[0, 0], drawn="side",
            main="red", tier=1, aliases=["book stack", "stack of books", "library"])

SKELETON = {"body": (None, 0), "book_2": ("body", 1), "book_3": ("book_2", 2)}
PART = ["body", "book_2", "book_3"]

PROPS = {
    "rounded": {"books": [("red", 150, 40, 0, 0, "l"), ("blue", 132, 36, 6, 0, "r"), ("green", 124, 34, -4, -5, "l")],
                "board": 9, "spine": 20, "rad": 13},
    "simple": {"books": [("red", 164, 36, 0, 0, "l"), ("blue", 148, 34, 7, 0, "r"), ("green", 140, 32, -5, -4, "l")],
               "board": 7, "spine": 16, "rad": 4},
    "professional": {"books": [("red", 196, 36, 0, 0, "l"), ("blue", 182, 32, 8, 0, "r"), ("green", 174, 30, -6, -3, "l")],
                     "board": 4.5, "spine": 9, "rad": 3},
}

COLOURS = {
    "rounded": {"red": "#e8443a", "blue": "#3d8bff", "green": "#5cc46a", "pages": "#fff3dc", "band": "#ffd23f",
                "line": "#5a1410"},
    "simple": {"red": "#e8443a", "blue": "#3d8bff", "green": "#5cc46a", "pages": "#fff3dc", "band": "#ffd23f",
               "line": "#94261f"},
    "professional": {"red": "#c94a3f", "blue": "#3a7cc4", "green": "#4e9a58", "pages": "#f8efdc",
                     "band": "#e2b843", "line": "#501d19"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def part(r, P, i):
    """Start book i's part (joint at its bottom centre)."""
    pid = PART[i]
    parent, z = SKELETON[pid]
    piv = stack(P)[i][7]
    return r.part(pid, [piv[0], piv[1]], parent=parent, std=pid if pid == "body" else None, z=z)


def stack(P):
    """Each book's frame: (slot, x0, x1, y_top, y_bottom, tilt, spine side, pivot), bottom to top."""
    out, y = [], 0.0
    for slot, L, t, dx, tilt, side in P["books"]:
        x0, x1 = dx - L / 2, dx + L / 2
        lift = abs(math.sin(math.radians(tilt))) * L * 0.5 if tilt else 0
        bot = y - lift * 0.4
        out.append((slot, x0, x1, bot - t, bot, tilt, side, (dx, bot)))
        y = bot - t
    return out


def rot(pts, tilt, piv):
    if not tilt:
        return [list(p) for p in pts]
    a = math.radians(tilt)
    c, s = math.cos(a), math.sin(a)
    return [[piv[0] + (x - piv[0]) * c - (y - piv[1]) * s, piv[1] + (x - piv[0]) * s + (y - piv[1]) * c]
            for x, y in pts]


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def rpoly(r, pts, fill, rad, **kw):
    """Polygon with rounded corners (quadratic curve at each corner, rad px back)."""
    n, out = len(pts), []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]

        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(rad, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        out.append(f"{'M' if not i else 'L'} {a[0]:.1f} {a[1]:.1f} Q {p1[0]:.1f} {p1[1]:.1f} {b[0]:.1f} {b[1]:.1f}")
    return r.path(" ".join(out) + " Z", fill, **kw)


def page_box(P, x0, x1, y0, y1, side, overhang):
    """The page block between the covers: from the spine to just short of the fore-edge."""
    b, s = P["board"], P["spine"]
    if side == "l":
        return x0 + s, y0 + b, x1 - overhang, y1 - b
    return x0 + overhang, y0 + b, x1 - s, y1 - b


def draw_rounded(r, P):
    for i, (slot, x0, x1, y0, y1, tilt, side, piv) in enumerate(stack(P)):
        part(r, P, i)
        rpoly(r, rot(box(x0, y0, x1, y1), tilt, piv), f"${slot}", P["rad"])
        px0, py0, px1, py1 = page_box(P, x0, x1, y0, y1, side, 6)
        rpoly(r, rot(box(px0, py0, px1, py1), tilt, piv), "$pages", 5, stroke="none")
        sx = x0 + 6 if side == "l" else x1 - 12
        rpoly(r, rot(box(sx, y0 + (y1 - y0) * 0.36, sx + 6, y1 - (y1 - y0) * 0.36), tilt, piv), "$band", 2,
              stroke="none")


def draw_simple(r, P):
    for i, (slot, x0, x1, y0, y1, tilt, side, piv) in enumerate(stack(P)):
        part(r, P, i)
        rpoly(r, rot(box(x0, y0, x1, y1), tilt, piv), f"${slot}", P["rad"])
        r.poly(rot(box(x0 + 3, y1 - P["board"] + 1, x1 - 3, y1 - 1.5), tilt, piv), f"${slot}.shade", stroke="none")
        px0, py0, px1, py1 = page_box(P, x0, x1, y0, y1, side, 5)
        r.poly(rot(box(px0, py0, px1, py1), tilt, piv), "$pages", stroke="none")
        w = px1 - px0
        r.poly(rot([(px1, py0 + (py1 - py0) * 0.15), (px1, py1), (px1 - w * 0.55, py1)], tilt, piv),
               "$pages.shade", stroke="none")
        sx = x0 + 4 if side == "l" else x1 - 10
        r.poly(rot(box(sx, y0 + (y1 - y0) * 0.3, sx + 6, y1 - (y1 - y0) * 0.3), tilt, piv), "$band",
               stroke="none")


def draw_professional(r, P):
    b, s = P["board"], P["spine"]
    for i, (slot, x0, x1, y0, y1, tilt, side, piv) in enumerate(stack(P)):
        part(r, P, i)
        t = y1 - y0
        bulge = s * 0.9
        if side == "l":
            d = (f"M {x0 + s} {y0} L {x1 - 2} {y0} Q {x1} {y0} {x1} {y0 + 2} L {x1} {y1 - 2} Q {x1} {y1} {x1 - 2} {y1} "
                 f"L {x0 + s} {y1} C {x0 + s - bulge} {y1} {x0 + s - bulge} {y0} {x0 + s} {y0} Z")
        else:
            d = (f"M {x1 - s} {y0} L {x0 + 2} {y0} Q {x0} {y0} {x0} {y0 + 2} L {x0} {y1 - 2} Q {x0} {y1} {x0 + 2} {y1} "
                 f"L {x1 - s} {y1} C {x1 - s + bulge} {y1} {x1 - s + bulge} {y0} {x1 - s} {y0} Z")
        if tilt:
            from_pts = _path_rot(d, tilt, piv)
            r.path(from_pts, f"${slot}")
        else:
            r.path(d, f"${slot}")
        r.poly(rot(box(x0 + s * 0.6, y1 - b, x1 - 1, y1 - 0.8), tilt, piv), f"${slot}.shade", stroke="none")
        px0, py0, px1, py1 = page_box(P, x0, x1, y0, y1, side, 3.5)
        r.poly(rot(box(px0, py0, px1, py1), tilt, piv), "$pages")
        yy = py0 + (py1 - py0) * 0.45
        r.poly(rot(box(px0 + 5, yy - 1.3, px1 - 4, yy + 1.3), tilt, piv), "$pages.shade", stroke="none")
        r.poly(rot(box(px0, py1 - 3, px1, py1), tilt, piv), "$pages.shade", stroke="none")
        sx = x0 + s * 0.45 if side == "l" else x1 - s * 1.0
        for f in (0.3, 0.58):
            r.poly(rot(box(sx, y0 + t * f, sx + s * 0.55, y0 + t * f + 3), tilt, piv), "$band", stroke="none")
        gl0 = x0 + s + 8 if side == "l" else x0 + 10
        r.poly(rot([(gl0, y0 + 1.0), (gl0 + (x1 - x0) * 0.32, y0 + 1.0), (gl0 + (x1 - x0) * 0.3, y0 + 3.6),
                    (gl0 + 2, y0 + 3.6)], tilt, piv), f"${slot}.light", stroke="none")


def _path_rot(d, tilt, piv):
    """Rotate every coordinate pair of a path made of M / L / Q / C commands."""
    import re
    toks = re.findall(r"[A-Za-z]|-?\d+(?:\.\d+)?", d)
    out, nums = [], []

    def flush():
        for i in range(0, len(nums), 2):
            (x, y), = rot([(nums[i], nums[i + 1])], tilt, piv)
            out.append(f"{x:.1f} {y:.1f}")
        nums.clear()
    for tk in toks:
        if tk.isalpha():
            flush()
            out.append(tk)
        else:
            nums.append(float(tk))
    flush()
    return " ".join(out)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Books", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    fr = stack(P)
    h = -min(min(f[3] for f in fr), 0) + abs(math.sin(math.radians(P["books"][-1][4]))) * P["books"][-1][1] * 0.5
    w = max(f[2] for f in fr) - min(f[1] for f in fr)
    meta = dict(META)
    meta["size_cm"] = {"h": 14, "w": round(14 * w / h, 1), "d": 19}
    r.asset(style=style, **meta)
    look = {"rounded": "chunky soft", "simple": "crisp cut-card", "professional": "clean real-ratio"}[style]
    r.data["description"] = (f"{style.capitalize()} stack of three books, side view: {look} red, blue and green "
                             "books with cream page edges and spine bands; the top one a little askew.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23e", "books"),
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
        sheet.save(os.path.join(a.out, f"books-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
