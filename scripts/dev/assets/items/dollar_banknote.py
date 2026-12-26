#!/usr/bin/env python3
""""dollar banknote" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the note, standing on its long edge on y 0) + face (the printed side: frame, central
  medallion with a dollar sign, a "1" rosette at each end; drawing "back" = frame + one big "1" rosette) + rim (the
  edge-on slab shown while the note turns over), the same in every style;
- ``PROPS``: per style the note size and corner radius;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states front / back (the note turns over: the body folds
  through edge-on with scale_x, the face swaps at the crossing). Default motion: float (items table).

    python scripts/dev/assets/items/dollar_banknote.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/dollar_banknote.py --style simple --save

Rounded = one soft toy hull, flat, a chunky cream medallion and round end rosettes; simple = cut paper, small
corners, faceted medallion and rosettes, block "1"s, one straight chord shade over the lower right; professional =
real note ratio (15.6 x 6.6 cm), muted sage, thin frame lines, an oval portrait-free medallion, serial stubs, a hard
shade along the lower / right edge and one light streak top left.

Rig coords: y down, ground at y 0, x 0 under the note centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, ellipse_points, fillet, shade_split, thick  # noqa: E402
from _digits import block_digits  # noqa: E402

META = dict(id="dollar_banknote", name="dollar banknote", emoji="1F4B5", group="objects", subgroup="money",
            tags=["dollar banknote", "banknote", "dollar", "bill", "cash", "money", "note", "payment", "price"],
            kind="object", template="object_rigid", drawn="side", main="paper", tier=1,
            size_cm={"h": 6.6, "w": 15.6}, aliases=["dollar bill", "banknote", "cash", "money"])

SKELETON = {"body": (None, 0), "rim": ("body", -1), "face": ("body", 1)}

PROPS = {
    "rounded": {"W": 232, "H": 104, "R": 16},
    "simple": {"W": 234, "H": 100, "R": 6},
    "professional": {"W": 236, "H": 100, "R": 3},
}

COLOURS = {
    "rounded": {"paper": "#5cc46a", "print": "#d4f5d8", "sign": "#2a7a36", "line": "#1f4a24"},
    "simple": {"paper": "#5cc46a", "print": "#dff7e2", "sign": "#2f7a3a", "line": "#37763f"},
    "professional": {"paper": "#86b98a", "print": "#e6efdc", "sign": "#2f6b3c", "line": "#354a37"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    return {"body": (0, 0), "rim": (0, 0), "face": (0, 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


class Pen:
    """Draws on the rig, optionally mirrored about x 0: the back is drawn pre-flipped, so the turned-over note
    (scale_x -1) shows it the right way round with the shade still lower right."""

    def __init__(self, r, flip=False):
        self.r, self.k = r, -1 if flip else 1

    def _p(self, pts):
        return [(self.k * x, y) for x, y in pts]

    def poly(self, pts, fill, holes=None, **kw):
        return self.r.poly(self._p(pts), fill, holes=[self._p(h) for h in holes] if holes else None, **kw)

    def rect(self, x, y, w, h, fill, r=0, holes=None, **kw):
        pts = fillet([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], r, 6) if r else \
            [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        return self.poly(pts, fill, holes=holes, **kw)

    def ellipse(self, cx, cy, rx, ry, fill, rotate=0, **kw):
        return self.r.ellipse(self.k * cx, cy, rx, ry, fill, rotate=self.k * rotate, **kw)


def box(x, y, w, h, rad=0):
    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    return [tuple(p) for p in fillet(pts, rad, 6)] if rad else pts


def s_curve(cx, cy, h, n=10, squash=0.95):
    """Centre line of the dollar sign's S (height h), from the upper right end to the lower left end."""
    ry = h / 4
    rx = ry * squash
    up = [(cx + rx * math.cos(math.radians(a)), cy - ry + ry * math.sin(math.radians(a)))
          for a in [-25 - (245 * i / n) for i in range(n + 1)]]
    lo = [(cx + rx * math.cos(math.radians(a)), cy + ry + ry * math.sin(math.radians(a)))
          for a in [-90 + (245 * i / n) for i in range(1, n + 1)]]
    return up + lo


def dollar(d, cx, cy, h, w, fill, n=10, crisp=False):
    """Dollar sign: one S stroke plus a vertical bar (stroke none: a print on the note)."""
    bw = w * 0.8
    d.rect(cx - bw / 2, cy - h / 2 - h * 0.13, bw, h * 1.26, fill, r=0 if crisp else bw / 2.2, stroke="none")
    d.poly(thick(s_curve(cx, cy, h - w, n), w, join="mitre" if crisp else "round",
                 cap="butt" if crisp else "round"), fill, stroke="none")


def one(d, cx, cy, h, w, fill, crisp=False):
    """A "1": a stem with a flag (stroke-none thick strokes)."""
    cap = "butt" if crisp else "round"
    top = (cx + h * 0.04, cy - h / 2 + w * 0.3)
    d.poly(thick([top, (cx + h * 0.04, cy + h / 2)], w, cap=cap), fill, stroke="none")
    d.poly(thick([(cx - h * 0.26, cy - h * 0.24), top], w * 0.9, cap=cap), fill, stroke="none")


def rounded_face(d, P, back=False):
    W, H = P["W"], P["H"]
    L, cy = -W / 2, -H / 2
    d.rect(L + 9, -H + 9, W - 18, H - 18, "$print", r=10, holes=[box(L + 16, -H + 16, W - 32, H - 32, 6)],
           stroke="none")
    if back:
        d.ellipse(0, cy, 44, 30, "$print", stroke="none")
        one(d, 0, cy, 36, 10, "$sign")
        for sx in (-1, 1):
            d.ellipse(sx * (W / 2 - 40), cy, 13, 13, "$print", stroke="none")
        return
    d.ellipse(0, cy, 30, 31, "$print", stroke="none")
    dollar(d, 0, cy, 40, 9, "$sign")
    for sx in (-1, 1):
        d.ellipse(sx * (W / 2 - 46), cy, 18, 18, "$print", stroke="none")
        one(d, sx * (W / 2 - 46) - 1, cy, 22, 7, "$sign")


def draw_rounded(r, J, P):
    part(r, J, "body").rrect(-P["W"] / 2, -P["H"], P["W"], P["H"], P["R"], "$paper")
    part(r, J, "rim").rrect(-6, -P["H"], 12, P["H"], 6, "$paper.shade")
    part(r, J, "face")
    r.draw()
    rounded_face(Pen(r), P)
    r.draw("back")
    rounded_face(Pen(r, flip=True), P, back=True)
    r.draw()


def facets(cx, cy, rx, ry, n):
    return [(cx + rx * math.cos(math.tau * (i + 0.5) / n), cy + ry * math.sin(math.tau * (i + 0.5) / n))
            for i in range(n)]


def simple_face(d, P, back=False):
    W, H, R = P["W"], P["H"], P["R"]
    L, cy = -W / 2, -H / 2
    _lit, dark = shade_split(box(L + 1.5, -H + 1.5, W - 3, H - 3, R - 1.5), (L + W * 0.3, 1),
                             (W / 2 + 1, -H * 0.72), least=6)
    if dark:
        d.poly(dark, "$paper.shade", stroke="none")
    d.rect(L + 9, -H + 9, W - 18, H - 18, "$print", r=3, holes=[box(L + 16, -H + 16, W - 32, H - 32)],
           stroke="none")
    if back:
        d.poly(facets(0, cy, 44, 30, 10), "$print", stroke="none")
        for q in block_digits(0, cy, 34, 9, "1"):
            d.poly(q, "$sign", stroke="none")
        for sx in (-1, 1):
            d.poly(facets(sx * (W / 2 - 40), cy, 13, 13, 8), "$print", stroke="none")
        return
    d.poly(facets(0, cy, 30, 31, 10), "$print", stroke="none")
    dollar(d, 0, cy, 40, 9, "$sign", n=7, crisp=True)
    for sx in (-1, 1):
        d.poly(facets(sx * (W / 2 - 46), cy, 18, 18, 8), "$print", stroke="none")
        for q in block_digits(sx * (W / 2 - 46), cy, 20, 6, "1"):
            d.poly(q, "$sign", stroke="none")


def draw_simple(r, J, P):
    part(r, J, "body").rrect(-P["W"] / 2, -P["H"], P["W"], P["H"], P["R"], "$paper")
    part(r, J, "rim").rrect(-6, -P["H"], 12, P["H"], 2, "$paper.shade")
    part(r, J, "face")
    r.draw()
    simple_face(Pen(r), P)
    r.draw("back")
    simple_face(Pen(r, flip=True), P, back=True)
    r.draw()


def professional_face(d, P, back=False):
    W, H = P["W"], P["H"]
    L, Rt, cy = -W / 2, W / 2, -H / 2
    d.poly([(Rt - 1, -H + 4), (Rt - 1, -1), (L + 4, -1), (L + 7, -4.5), (Rt - 4.5, -4.5), (Rt - 4.5, -H + 7)],
           "$paper.shade", stroke="none")
    d.rect(L + 7, -H + 7, W - 14, H - 14, "$print", holes=[box(L + 12, -H + 12, W - 24, H - 24)])
    d.rect(L + 15, -H + 15, W - 30, H - 30, "$sign", holes=[box(L + 16.6, -H + 16.6, W - 33.2, H - 33.2)],
           stroke="none")
    d.ellipse(L + 44, -H + 5.4, 26, 1.6, "$paper.light", stroke="none")
    if back:
        d.ellipse(0, cy, 42, 27, "$print")
        d.poly(ellipse_points(0, cy, 36, 21), "$sign", holes=[ellipse_points(0, cy, 34.4, 19.4)], stroke="none")
        one(d, 0, cy, 28, 5.5, "$sign")
        for sx in (-1, 1):
            d.ellipse(sx * (W / 2 - 36), cy, 11, 11, "$print")
            one(d, sx * (W / 2 - 36) - 0.5, cy, 12, 2.8, "$sign")
        return
    d.ellipse(0, cy, 27, 30, "$print")
    d.poly(ellipse_points(0, cy, 22.5, 25.5), "$sign", holes=[ellipse_points(0, cy, 21, 24)], stroke="none")
    dollar(d, 0, cy, 34, 5.5, "$sign")
    for sx in (-1, 1):
        d.ellipse(sx * (W / 2 - 46), cy, 15, 15, "$print")
        one(d, sx * (W / 2 - 46) - 0.5, cy, 16, 3.4, "$sign")
    for x0, y0 in ((L + 24, -H + 22), (Rt - 64, -27)):
        for k in range(5):
            d.rect(x0 + k * 8, y0, 5.5, 5, "$sign", stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body").rrect(-P["W"] / 2, -P["H"], P["W"], P["H"], P["R"], "$paper")
    part(r, J, "rim").rrect(-5, -P["H"], 10, P["H"], 2, "$paper.shade")
    part(r, J, "face")
    r.draw()
    professional_face(Pen(r), P)
    r.draw("back")
    professional_face(Pen(r, flip=True), P, back=True)
    r.draw()


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "soft toy hull, flat, chunky cream medallion and round rosettes",
        "simple": "crisp cut paper, faceted medallion, block 1s, one chord shade",
        "professional": "real note ratio, muted sage, thin frame lines, serial stubs, hard edge shade"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Dollar banknote", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("front", {"body": {"scale_x": 1}, "face": {"swap": "plain", "scale_x": 1}})
    r.state("back", {"body": {"scale_x": -1}, "face": {"swap": "back", "scale_x": -1}})
    r.data["description"] = (f"{style.capitalize()} green dollar banknote standing on its long edge ({LOOK[style]}): "
                             "a light frame band, a central medallion with a dollar sign, a \"1\" rosette at each "
                             "end; states front / back (turns over: one big \"1\" rosette on the back); default "
                             "motion float. Held by a person at hand_r (point centre).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "dollar_banknote"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"dollar_banknote-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
