#!/usr/bin/env python3
""""newspaper" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the folded front page) + back (the inner sheets peeking out at the top and the
  right: another sheet outside the front page's silhouette, so its own part), the same in every style;
- ``PROPS``: proportions per style (page size, corner radius, back sheet offset, column layout);
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/newspaper.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/newspaper.py --style simple --save  # check, and save when clear

Folded tabloid seen face on (items table: drawn front, views front), standing upright: an off-white front page with
a dark masthead bar, a headline bar, a blue photo block (sky + hill) and grey text columns; the inner sheets a
shade darker behind it, showing at the top and down the right. One rigid piece (nothing moves).
Rounded = soft toy hull, chunky pill text lines; simple = cut-card page, straight-chord shade on its lower right,
block text bars; professional = real ratio, thin text lines, a fold crease, a gloss streak on the photo.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="newspaper", name="newspaper", emoji="1F4F0", group="objects", subgroup="book-paper",
            tags=["newspaper", "news", "paper", "press", "headline", "daily", "journal", "article"],
            kind="object", template="object_rigid", size_cm={"h": 38, "w": 29, "d": 1}, drawn="front",
            main="paper", tier=1, aliases=["news", "paper", "daily paper", "press"])

SKELETON = {"body": (None, 0), "back": ("body", -1)}

PROPS = {
    "rounded": {"W": 118, "H": 150, "r": 16, "bx": 14, "by": 12, "m": 13, "mast": 18, "hl": 9, "lw": 7,
                "gap": 13, "pw": 0.48, "ph": 38},
    "simple": {"W": 110, "H": 142, "r": 5, "bx": 12, "by": 10, "m": 11, "mast": 16, "hl": 8, "lw": 6,
               "gap": 11, "pw": 0.48, "ph": 38},
    "professional": {"W": 104, "H": 142, "r": 2, "bx": 9, "by": 7, "m": 8, "mast": 12, "hl": 6, "lw": 3,
                     "gap": 6.5, "hg": 1.4, "pw": 0.5, "ph": 38},
}


def joints(P):
    return {"body": (0.0, -P["H"] / 2), "back": (P["bx"] / 2, -P["H"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def rr_pts(x, y, w, h, rad, n=4):
    """Rounded-rectangle polygon (evenly spaced arc points per corner)."""
    def arc(cx, cy, a0, a1):
        if rad <= 0:
            return [(cx, cy)]
        return [(cx + rad * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                 cy + rad * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    return (arc(x + rad, y + rad, 180, 270) + arc(x + w - rad, y + rad, 270, 360)
            + arc(x + w - rad, y + h - rad, 0, 90) + arc(x + rad, y + h - rad, 90, 180))


def page_box(P):
    """Front page: bottom edge on the ground, centred a little left (the back sheets fill the right)."""
    x0 = -(P["W"] + P["bx"]) / 2
    return x0, -P["H"], P["W"], P["H"]


def back_box(P):
    x, y, w, h = page_box(P)
    return x + P["bx"], y - P["by"], w, h + P["by"]


def layout(P):
    """Masthead, headline, photo box and the text rows (left column beside the photo, then full width)."""
    x, y, w, h = page_box(P)
    m = P["m"]
    ix0, ix1 = x + m, x + w - m
    mast = (ix0, y + m, ix1 - ix0, P["mast"])
    hy = y + m + P["mast"] + P["gap"] * P.get("hg", 0.7)
    head = (ix0, hy, (ix1 - ix0) * 0.82, P["hl"])
    py = hy + P["hl"] + P["gap"] * 0.8
    pw = (ix1 - ix0) * P["pw"]
    photo = (ix0, py, pw, P["ph"])
    rows = []
    ry = py + P["lw"] / 2
    while ry < py + P["ph"] - P["lw"] / 2 + 0.1:
        rows.append((ry, ix0 + pw + P["gap"] * 0.8, ix1))
        ry += P["gap"]
    ry = py + P["ph"] + P["gap"] * 0.9
    cw = (ix1 - ix0 - P["gap"]) / 2
    end = y + h - m - P["lw"] / 2
    n = max(2, math.ceil((end - ry) / P["gap"]) + 1)
    step = (end - ry) / (n - 1)
    for k in range(n):
        for c, short in ((0, k % 3 == 2), (1, k % 3 == 1)):
            c0 = ix0 + c * (cw + P["gap"])
            rows.append((ry + k * step, c0, c0 + cw * (0.55 if short else 1)))
    return mast, head, photo, rows


def draw_rounded(r, J, P):
    part(r, J, "body")
    x, y, w, h = page_box(P)
    r.rrect(x, y, w, h, P["r"], "$paper")
    mast, head, photo, rows = layout(P)
    r.rrect(*mast, mast[3] / 2, "$ink", stroke="none")
    r.capsule((head[0] + head[3] / 2, head[1] + head[3] / 2), (head[0] + head[2] - head[3] / 2,
              head[1] + head[3] / 2), head[3] / 2, fill="$ink", stroke="none")
    px, py, pw, ph = photo
    r.rrect(px, py, pw, ph, 8, "$photo", stroke="none")
    r.path(f"M {px} {py + ph * 0.72} Q {px + pw * 0.45} {py + ph * 0.3} {px + pw} {py + ph * 0.66} "
           f"L {px + pw} {py + ph - 8} Q {px + pw} {py + ph} {px + pw - 8} {py + ph} L {px + 8} {py + ph} "
           f"Q {px} {py + ph} {px} {py + ph - 8} Z", "$hill", stroke="none")
    r.ellipse(px + pw * 0.74, py + ph * 0.28, 5.5, 5.5, "$sun", stroke="none")
    for ry, x0, x1 in rows:
        r.capsule((x0 + P["lw"] / 2, ry), (x1 - P["lw"] / 2, ry), P["lw"] / 2, fill="$text", stroke="none")
    part(r, J, "back")
    r.rrect(*back_box(P), P["r"], "$sheet")


def draw_simple(r, J, P):
    part(r, J, "body")
    x, y, w, h = page_box(P)
    page = rr_pts(x, y, w, h, P["r"], n=2)
    r.poly(page, "$paper")
    _, dark = chord_split(page, (x + w * 0.5, y + h), (x + w, y + h * 0.74), least=6)
    if dark:
        r.poly(dark, "$paper.shade", stroke="none")
    mast, head, photo, rows = layout(P)
    r.rrect(*mast, 2, "$ink", stroke="none")
    r.rrect(*head, 1, "$ink", stroke="none")
    px, py, pw, ph = photo
    r.rrect(px, py, pw, ph, 2, "$photo", stroke="none")
    r.poly([(px, py + ph * 0.75), (px + pw * 0.3, py + ph * 0.45), (px + pw * 0.55, py + ph * 0.62),
            (px + pw * 0.8, py + ph * 0.38), (px + pw, py + ph * 0.56), (px + pw, py + ph), (px, py + ph)],
           "$hill", stroke="none")
    r.rrect(px + pw * 0.66, py + ph * 0.12, 9, 9, 1, "$sun", stroke="none")
    for ry, x0, x1 in rows:
        r.rrect(x0, ry - P["lw"] / 2, x1 - x0, P["lw"], 0.8, "$text", stroke="none")
    part(r, J, "back")
    bx, by, bw, bh = back_box(P)
    r.poly(rr_pts(bx, by, bw, bh, P["r"], n=2), "$sheet")


def draw_professional(r, J, P):
    part(r, J, "body")
    x, y, w, h = page_box(P)
    r.rrect(x, y, w, h, P["r"], "$paper")
    r.poly([(x + w - 4, y + 2), (x + w - 1, y + 2), (x + w - 1, y + h - 1), (x + 2, y + h - 1),
            (x + 2, y + h - 3.5), (x + w - 4, y + h - 3.5)], "$paper.shade", stroke="none")
    mast, head, photo, rows = layout(P)
    r.rrect(*mast, 1, "$ink", stroke="none")
    r.rrect(mast[0], mast[1] + mast[3] + 2.5, mast[2], 2, 0, "$ink", stroke="none")
    r.rrect(*head, 1, "$ink", stroke="none")
    px, py, pw, ph = photo
    r.rrect(px, py, pw, ph, 1, "$photo", stroke="none")
    r.path(f"M {px} {py + ph * 0.74} C {px + pw * 0.25} {py + ph * 0.5} {px + pw * 0.5} {py + ph * 0.48} "
           f"{px + pw * 0.7} {py + ph * 0.6} S {px + pw * 0.92} {py + ph * 0.55} {px + pw} {py + ph * 0.5} "
           f"L {px + pw} {py + ph} L {px} {py + ph} Z", "$hill", stroke="none")
    r.ellipse(px + pw * 0.72, py + ph * 0.26, 4, 4, "$sun", stroke="none")
    r.ellipse(px + pw * 0.22, py + ph * 0.18, 1.3, 7, "#ffffff", rotate=60, stroke="none")
    for ry, x0, x1 in rows:
        r.rrect(x0, ry - P["lw"] / 2, x1 - x0, P["lw"], 0.8, "$text", stroke="none")
    part(r, J, "back")
    bx, by, bw, bh = back_box(P)
    r.rrect(bx, by, bw, bh, P["r"], "$sheet")
    r.poly([(bx + bw - 3.5, by + 2), (bx + bw - 1, by + 2), (bx + bw - 1, by + bh - 1),
            (bx + bw - 3.5, by + bh - 1)], "$sheet.shade", stroke="none")


COLOURS = {
    "rounded": {"paper": "#fbf8f0", "sheet": "#ddd6c6", "ink": "#4a4f5a", "text": "#9aa3ad", "photo": "#bfe3ff",
                "hill": "#3d8bff", "sun": "#ffd23f", "line": "#3a3128"},
    "simple": {"paper": "#fbf8f0", "sheet": "#ddd6c6", "ink": "#4a4f5a", "text": "#9aa3ad", "photo": "#bfe3ff",
               "hill": "#3d8bff", "sun": "#ffd23f", "line": "#6a5f50"},
    "professional": {"paper": "#f8f6f0", "sheet": "#e4dfd3", "ink": "#3a3f47", "text": "#9b9ea3",
                     "photo": "#a9c3dd", "hill": "#3a7cc4", "sun": "#e2b843", "line": "#4a453d"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Newspaper", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    meta = dict(META)
    h = P["H"] + P["by"]
    meta["size_cm"] = {"h": 38, "w": round(38 * (P["W"] + P["bx"]) / h, 1), "d": 1}
    r.asset(style=style, **meta)
    look = {"rounded": "soft rounded", "simple": "crisp cut-card", "professional": "clean"}[style]
    r.data["description"] = (f"{style.capitalize()} newspaper, front view: {look} folded off-white front page with "
                             "a dark masthead, a headline, a blue photo and grey text columns; the inner sheets a "
                             "shade darker behind it. One rigid piece.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "newspaper"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"newspaper-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
