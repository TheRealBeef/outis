#!/usr/bin/env python3
"""Money bag in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the sack, pivot at its middle), top (the ruffled cloth above the tie, behind the
  cord) and tie (the cord round the neck: another material that sticks out of the silhouette, its own part);
- ``PROPS``: proportions per style (sack width, neck, ruffle flare);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata. Default motion: sway (items table).

    python scripts/dev/assets/items/money_bag.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/money_bag.py --style simple --save

Styles differ by shape language: rounded = one soft pear hull, a pill cord with a dangling end, three round ruffle
lobes, a chunky green dollar sign, one lower-right shade crescent, no gloss; simple = a faceted sack cut by one
straight chord, a squared cord, pointed ruffle tips, a faceted dollar sign; professional = a real-ratio burlap
sack with fold creases, a knotted cord, hard shade + one gloss streak, a thin dollar sign.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="money_bag", name="money bag", emoji="1F4B0", group="objects", subgroup="money",
            tags=["money bag", "money", "sack", "cash", "dollar", "treasure", "savings", "wealth"], kind="object",
            template="object_rigid", drawn="side", main="sack", tier=1, aliases=["moneybag", "bag of money"])

SKELETON = {"body": (None, 0, "body"), "top": ("body", -1, None), "tie": ("body", 1, None)}

PROPS = {
    "rounded": {"W": 76, "neck": 22, "ny": -116, "fl": 50, "th": -168, "size": {"h": 40, "w": 36}},
    "simple": {"W": 72, "neck": 20, "ny": -118, "fl": 46, "th": -170, "size": {"h": 40, "w": 34}},
    "professional": {"W": 66, "neck": 17, "ny": -128, "fl": 40, "th": -176, "size": {"h": 42, "w": 31}},
}


def joints(P):
    return {"body": (0, -60), "top": (0, P["ny"] - 4), "tie": (0, P["ny"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(right):
    """Right-side outline (top to bottom) -> the closed shape (right down, left back up)."""
    return list(right) + [(-x, y) for x, y in reversed(right) if abs(x) > 0.01]


def thick(pts, w):
    """A stroked polyline as one closed polygon (w = full width), for stroke-none glyph strokes."""
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        a = pts[max(i - 1, 0)]
        b = pts[min(i + 1, len(pts) - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / n * w / 2, dx / n * w / 2
        left.append((x + nx, y + ny))
        right.append((x - nx, y - ny))
    return left + list(reversed(right))


def s_curve(cx, cy, h, n=10, squash=0.78):
    """Centre line of the dollar sign's S (height h), from the upper right end to the lower left end."""
    ry = h / 4
    rx = ry * squash * 1.25
    up = [(cx + rx * math.cos(math.radians(a)), cy - ry + ry * math.sin(math.radians(a)))
          for a in [-25 - (245 * i / n) for i in range(n + 1)]]
    lo = [(cx + rx * math.cos(math.radians(a)), cy + ry + ry * math.sin(math.radians(a)))
          for a in [-90 + (245 * i / n) for i in range(1, n + 1)]]
    return up + lo


def dollar(r, cx, cy, h, w, fill, n=10, bar=None, smooth=True):
    """Dollar sign: an S stroke plus one vertical bar (stroke none: a marking on the sack)."""
    bw = bar or w * 0.8
    r.rrect(cx - bw / 2, cy - h / 2 - h * 0.14, bw, h * 1.28, bw / 2 if smooth else 0.5, fill, stroke="none")
    r.poly(thick(s_curve(cx, cy, h - w, n), w), fill, smooth=smooth, stroke="none")


def draw_rounded(r, J, P):
    W, nk, ny, fl, th = P["W"], P["neck"], P["ny"], P["fl"], P["th"]
    part(r, J, "body")
    right = [(nk, ny), (nk + 12, ny + 12), (W * 0.62, ny + 30), (W * 0.88, -72), (W, -48), (W * 0.98, -24),
             (W * 0.84, -6), (W * 0.5, 0), (0, 0)]
    r.poly(mirror(right), "$sack", smooth=True)
    r.poly(crescent(0, -50, W - 6, 44, -20, 105, 15), "$sack.shade", smooth=True, stroke="none")
    dollar(r, -4, -50, 54, 11, "$sign")
    part(r, J, "top")
    r.poly([(-nk + 2, ny + 8), (-nk - 6, ny - 8), (-fl + 6, th + 26), (0, th + 24), (fl - 6, th + 26),
            (nk + 6, ny - 8), (nk - 2, ny + 8)], "$sack", smooth=True)
    r.ellipse(-fl + 16, th + 20, 19, 17, "$sack")
    r.ellipse(fl - 16, th + 20, 19, 17, "$sack")
    r.ellipse(0, th + 15, 21, 18, "$sack")
    r.poly([(-nk + 6, ny + 4), (-fl + 14, th + 30), (-fl + 26, th + 26), (-nk + 14, ny + 2)], "$sack.shade",
           smooth=True, stroke="none")
    r.poly([(nk - 6, ny + 4), (fl - 14, th + 30), (fl - 26, th + 26), (nk - 14, ny + 2)], "$sack.shade",
           smooth=True, stroke="none")
    part(r, J, "tie")
    r.capsule((-nk - 6, ny), (nk + 6, ny), 8, fill="$cord")
    r.capsule((nk - 2, ny + 2), (nk + 14, ny + 22), 5, fill="$cord")


def draw_simple(r, J, P):
    W, nk, ny, fl, th = P["W"], P["neck"], P["ny"], P["fl"], P["th"]
    part(r, J, "body")
    right = [(nk, ny), (nk + 16, ny + 18), (W * 0.74, ny + 38), (W * 0.95, -64), (W, -38), (W * 0.9, -12),
             (W * 0.72, 0), (0, 0)]
    sack = mirror(right)
    lit, dark = chord_split(sack, (-W * 0.2, 4), (W * 1.1, -84), least=6)
    r.poly(sack, "$sack")
    if dark:
        r.poly(dark, "$sack.shade", stroke="none")
    dollar(r, -4, -50, 52, 11, "$sign", n=5, bar=8, smooth=False)
    part(r, J, "top")
    ruffle = [(-nk + 2, ny + 6), (-fl, th + 20), (-fl + 10, th + 4), (-fl * 0.42, th + 18), (0, th),
              (fl * 0.42, th + 18), (fl - 10, th + 4), (fl, th + 20), (nk - 2, ny + 6)]
    r.poly(ruffle, "$sack")
    _, fold = chord_split(ruffle, (2, ny + 8), (fl * 0.6, th - 4), least=6)
    if fold:
        r.poly(fold, "$sack.shade", stroke="none")
    part(r, J, "tie")
    r.rrect(-nk - 8, ny - 7, 2 * nk + 16, 14, 2, "$cord")
    r.poly([(nk - 2, ny + 4), (nk + 8, ny + 4), (nk + 16, ny + 24), (nk + 8, ny + 26)], "$cord")


def draw_professional(r, J, P):
    W, nk, ny, fl, th = P["W"], P["neck"], P["ny"], P["fl"], P["th"]
    part(r, J, "body")
    right = [(nk, ny), (nk + 10, ny + 14), (W * 0.62, ny + 36), (W * 0.88, -74), (W, -46), (W * 0.97, -20),
             (W * 0.8, -4), (W * 0.45, 0), (0, 0)]
    r.poly(mirror(right), "$sack", smooth=True)
    r.poly(crescent(0, -48, W - 3, 44, -25, 110, 13), "$sack.shade", smooth=True, stroke="none")
    for sx, ex, ey in ((-6, -22, -84), (6, 26, -88), (-10, -44, -70)):
        r.poly(thick([(sx, ny + 10), ((sx + ex) / 2 + 2, (ny + 10 + ey) / 2), (ex, ey)], 2.6)[:3] +
               thick([(sx, ny + 10), ((sx + ex) / 2 + 2, (ny + 10 + ey) / 2), (ex, ey)], 0.6)[3:],
               "$sack.shade", smooth=True, stroke="none")
    r.ellipse(-W * 0.55, -70, 4.5, 15, "$sack.light", rotate=30, stroke="none")
    dollar(r, -2, -46, 46, 7, "$sign")
    part(r, J, "top")
    r.poly([(-nk + 2, ny + 6), (-fl, th + 14), (-fl + 12, th + 4), (-fl * 0.3, th + 10), (0, th),
            (fl * 0.3, th + 10), (fl - 12, th + 4), (fl, th + 14), (nk - 2, ny + 6)], "$sack", smooth=True)
    r.poly([(nk - 3, ny + 4), (fl - 4, th + 15), (fl * 0.35, th + 14), (nk - 12, ny + 2)], "$sack.shade",
           smooth=True, stroke="none")
    r.poly([(-nk + 8, ny + 2), (-fl * 0.3 - 2, th + 13), (-fl * 0.3 + 4, th + 13), (-nk + 12, ny + 2)],
           "$sack.shade", stroke="none")
    part(r, J, "tie")
    r.rrect(-nk - 6, ny - 5, 2 * nk + 12, 10, 4, "$cord")
    r.ellipse(nk + 2, ny, 6, 6, "$cord")
    r.capsule((nk + 2, ny + 3), (nk + 9, ny + 26), 2.6, r2=2.0, fill="$cord")
    r.capsule((nk, ny + 3), (nk - 2, ny + 22), 2.4, r2=1.8, fill="$cord")


COLOURS = {
    "rounded": {"sack": "#f0a84e", "cord": "#b5652e", "sign": "#5cc46a", "line": "#5a3a10"},
    "simple": {"sack": "#f5c26b", "cord": "#c0703a", "sign": "#5cc46a", "line": "#8a5a1c"},
    "professional": {"sack": "#cf9f6e", "cord": "#975f3c", "sign": "#4e9a58", "line": "#533f2c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft pear sack with round ruffle lobes and a chunky green dollar sign",
        "simple": "faceted cut-card sack with pointed ruffle tips and a faceted dollar sign",
        "professional": "burlap sack with fold creases, a knotted cord and a green dollar sign"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Money bag", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} money bag tied at the neck with a cord, a ruffled top and a "
                             f"dollar sign on the front: {LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "money_bag"),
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
        sheet.save(os.path.join(a.out, f"money_bag-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
