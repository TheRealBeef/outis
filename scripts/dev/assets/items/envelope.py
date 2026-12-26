#!/usr/bin/env python3
"""Envelope in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) + letter (behind the pocket) + pocket (front faces) + flap (hinged on the top
  edge) + trail (state-only speed lines), the same in every style;
- ``PROPS``: proportions per style (width, height, corner radius, flap depth);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states closed / open / sending / arriving.

    python scripts/dev/assets/items/envelope.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/envelope.py --style simple --save

The flap folds about its hinge (scale_y 1 <-> -1: closed in front of the letter, open behind it, drawing and z
swap at the edge-on crossing). sending = flap open, the letter sliding in; arriving = closed with speed lines.

Rig coords: y down, ground at y 0 (the envelope stands on its long edge), x 0 under the centre; light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="envelope", name="envelope", emoji="2709", group="objects", subgroup="mail",
            tags=["envelope", "letter", "mail", "post", "message", "email"], kind="object", template="object_rigid",
            size_cm={"h": 11, "w": 22}, drawn="side", main="paper", tier=1,
            aliases=["letter", "mail", "incoming envelope", "envelope with arrow"])

SKELETON = {"body": (None, 0), "trail": ("body", -1), "letter": ("body", 1), "pocket": ("body", 2),
            "flap": ("body", 4)}
FLAP_OPEN_Z = 0.5

PROPS = {
    "rounded": {"W": 172, "H": 100, "R": 16, "tip": 0.6, "apex": 0.5},
    "simple": {"W": 176, "H": 100, "R": 5, "tip": 0.58, "apex": 0.48},
    "professional": {"W": 190, "H": 95, "R": 3, "tip": 0.56, "apex": 0.46},
}


def joints(P):
    return {"body": (0, 0), "trail": (-P["W"] / 2, -P["H"] / 2), "letter": (0, -P["H"]), "pocket": (0, 0),
            "flap": (0, -P["H"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def rpath(pts, rads):
    """SVG path of a polygon with a corner radius per point (quadratic curve rad px back from each corner)."""
    n, out = len(pts), []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        rad = rads[i] if isinstance(rads, (list, tuple)) else rads

        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(rad, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        out.append(f"{'M' if not i else 'L'} {a[0]:.1f} {a[1]:.1f} Q {p1[0]:g} {p1[1]:g} {b[0]:.1f} {b[1]:.1f}")
    return " ".join(out) + " Z"


def strip(a, b, w):
    """A thin straight quad from a to b, w wide (a crease drawn as a fill, never a line)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy) or 1
    nx, ny = -dy / d * w / 2, dx / d * w / 2
    return [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)]


def octagon(cx, cy, rad, n=8, rot=22.5):
    return [(cx + rad * math.cos(math.radians(rot + 360 * i / n)), cy + rad * math.sin(math.radians(rot + 360 * i / n)))
            for i in range(n)]


def heart(cx, cy, s):
    """Small heart seal path centred on (cx, cy), s = half width."""
    return (f"M {cx:.1f} {cy + s * 0.95:.1f} C {cx - s * 1.3:.1f} {cy + s * 0.1:.1f} {cx - s * 1.0:.1f} "
            f"{cy - s * 1.05:.1f} {cx:.1f} {cy - s * 0.45:.1f} C {cx + s * 1.0:.1f} {cy - s * 1.05:.1f} "
            f"{cx + s * 1.3:.1f} {cy + s * 0.1:.1f} {cx:.1f} {cy + s * 0.95:.1f} Z")


def letter_and_trail(r, J, P, style):
    """State-only parts: the letter sheet (white, grey text lines) and the arriving speed lines."""
    W, H = P["W"], P["H"]
    lw, top = W * 0.33, -H * 1.36
    part(r, J, "letter")
    rad = {"rounded": 7, "simple": 2, "professional": 1.5}[style]
    th = {"rounded": 5, "simple": 4, "professional": 2.6}[style]
    gap = H * 0.11
    for name, y0 in (("sheet", top), ("sheet_in", top + H * 0.3)):
        r.draw(name)
        r.rrect(-lw, y0, 2 * lw, H * 0.95, rad, "$letter")
        for i in range(3):
            y = y0 + H * 0.14 + i * gap
            x1 = lw * (0.62 if i < 2 else 0.2)
            r.rrect(-lw * 0.7, y, lw * 0.7 + x1, th, th / 2 if style == "rounded" else th * 0.2, "$text",
                    stroke="none")
    r.draw()
    part(r, J, "trail")
    r.draw("lines")
    x0 = -W / 2 - 14
    for i, (dy, L) in enumerate(((-H * 0.3, 46), (0, 64), (H * 0.3, 40))):
        y = -H / 2 + dy
        if style == "rounded":
            r.capsule([x0 - L, y], [x0, y], 5, 5, "$trail", stroke="none")
        elif style == "simple":
            r.poly([(x0 - L, y - 1.5), (x0, y - 4.5), (x0, y + 4.5), (x0 - L, y + 1.5)], "$trail", stroke="none")
        else:
            r.poly([(x0 - L, y - 0.8), (x0, y - 2.6), (x0, y + 2.6), (x0 - L, y + 0.8)], "$trail", stroke="none")
    r.draw()


def draw_rounded(r, J, P):
    W, H, R = P["W"], P["H"], P["R"]
    L, Rt = -W / 2, W / 2
    apex = (0, -H * P["apex"])
    part(r, J, "body").rrect(L, -H, W, H, R, "$paper")
    r.path(rpath([(L + 8, -H + 5), (Rt - 8, -H + 5), apex], [4, 4, 10]), "$inside", stroke="none")
    letter_and_trail(r, J, P, "rounded")
    part(r, J, "pocket")
    r.path(rpath([(L + 1, -H + 1), apex, (Rt - 1, -H + 1), (Rt - 1, -1), (L + 1, -1)], [R - 1, 12, R - 1, R - 1, R - 1]),
           "$paper", stroke="none")
    for a in ((L + 14, -10), (Rt - 14, -10)):
        r.capsule(list(a), [a[0] * 0.18, -H * 0.42], 2.6, 2.6, "$paper.shade", stroke="none")
    part(r, J, "flap")
    tip = (0, -H * (1 - P["tip"]))
    fl = [(L + 2, -H + 1), (Rt - 2, -H + 1), tip]
    r.path(rpath([(L + 6, -H + 7), (Rt - 6, -H + 7), (tip[0], tip[1] + 9)], [6, 6, 16]), "$paper.shade",
           stroke="none")
    r.path(rpath(fl, [R - 2, R - 2, 16]), "$paper")
    r.path(heart(tip[0], tip[1] - 12, 13), "$seal", stroke="none")
    r.draw("inside")
    r.path(rpath(fl, [R - 2, R - 2, 16]), "$inside")
    r.draw()


def draw_simple(r, J, P):
    W, H, R = P["W"], P["H"], P["R"]
    L, Rt = -W / 2, W / 2
    apex = (0, -H * P["apex"])
    part(r, J, "body").rrect(L, -H, W, H, R, "$paper")
    r.poly([(L + 4, -H + 3), (Rt - 4, -H + 3), apex], "$inside", stroke="none")
    letter_and_trail(r, J, P, "simple")
    part(r, J, "pocket")
    r.path(rpath([(L + 1, -H + 1), apex, (Rt - 1, -H + 1), (Rt - 1, -1), (L + 1, -1)], [R - 1, 1, R - 1, R - 1, R - 1]),
           "$paper", stroke="none")
    r.path(rpath([(Rt - 1, -H * 0.62), (Rt - 1, -1), (W * 0.06, -1)], [1, R - 1, 1]), "$paper.shade", stroke="none")
    for a in ((L + 6, -4), (Rt - 6, -4)):
        r.poly(strip(a, (a[0] * 0.12, -H * 0.43), 3.2), "$paper.shade", stroke="none")
    part(r, J, "flap")
    tip = (0, -H * (1 - P["tip"]))
    fl = [(L + 1, -H + 0.5), (Rt - 1, -H + 0.5), tip]
    r.poly([(L + 4, -H + 5), (Rt - 4, -H + 5), (tip[0], tip[1] + 7)], "$paper.shade", stroke="none")
    r.path(rpath(fl, [R - 1, R - 1, 2]), "$paper")
    r.poly(octagon(tip[0], tip[1] - 12, 12), "$seal", stroke="none")
    r.draw("inside")
    r.path(rpath(fl, [R - 1, R - 1, 2]), "$inside")
    r.draw()


def draw_professional(r, J, P):
    W, H, R = P["W"], P["H"], P["R"]
    L, Rt = -W / 2, W / 2
    apex = (0, -H * P["apex"])
    part(r, J, "body").rrect(L, -H, W, H, R, "$paper")
    r.poly([(L + 2, -H + 1.5), (Rt - 2, -H + 1.5), apex], "$inside", stroke="none")
    letter_and_trail(r, J, P, "professional")
    part(r, J, "pocket")
    mid = (0, -H * 0.36)
    r.poly([(L + 0.5, -H + 0.5), apex, mid, (L + 0.5, -0.5)], "$side", stroke="none")
    r.poly([(Rt - 0.5, -H + 0.5), apex, mid, (Rt - 0.5, -0.5)], "$side", stroke="none")
    r.poly([(L + 0.5, -0.5), mid, (Rt - 0.5, -0.5)], "$paper")
    r.poly([(Rt - 0.5, -0.5), mid, (W * 0.18, -H * 0.2), (W * 0.14, -0.5)], "$paper.shade", stroke="none")
    part(r, J, "flap")
    tip = (0, -H * (1 - P["tip"]))
    fl = [(L + 0.5, -H + 0.5), (Rt - 0.5, -H + 0.5), tip]
    r.poly([(L + 3, -H + 2), (Rt - 3, -H + 2), (tip[0], tip[1] + 4)], "$paper.shade", stroke="none")
    r.path(rpath(fl, [R, R, 3]), "$paper")
    r.circle(tip[0], tip[1] - 9, 10, "$seal")
    r.ellipse(tip[0] - 3.5, tip[1] - 13, 2.2, 4.2, "#ffffff", rotate=35, stroke="none")
    r.draw("inside")
    r.path(rpath(fl, [R, R, 3]), "$inside")
    r.draw()


COLOURS = {
    "rounded": {"paper": "#fbf6ea", "inside": "#e2d6bf", "seal": "#e8443a", "letter": "#ffffff", "text": "#9aa3ad",
                "trail": "#9aa3ad", "line": "#3a3128"},
    "simple": {"paper": "#fbf6ea", "inside": "#ddd2bd", "seal": "#e8443a", "letter": "#ffffff", "text": "#9aa3ad",
               "trail": "#9aa3ad", "line": "#6a5f50"},
    "professional": {"paper": "#f8f5ee", "side": "#ebe5d8", "inside": "#d8cfbe", "seal": "#c94a3f",
                     "letter": "#ffffff", "text": "#9b9ea3", "trail": "#9b9ea3", "line": "#4a453d"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Envelope", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    up = {"swap": "inside", "scale_y": -1, "z": FLAP_OPEN_Z}
    down = {"swap": "plain", "scale_y": 1, "z": SKELETON["flap"][1]}
    r.state("closed", {"flap": down, "letter": {"swap": "plain"}, "trail": {"swap": "plain"}})
    r.state("open", {"flap": up, "letter": {"swap": "sheet"}, "trail": {"swap": "plain"}})
    r.state("sending", {"flap": up, "letter": {"swap": "sheet_in"}, "trail": {"swap": "plain"}})
    r.state("arriving", {"flap": down, "letter": {"swap": "plain"}, "trail": {"swap": "lines"}})
    shape = {"rounded": "soft rounded", "simple": "crisp cut-card", "professional": "clean DL"}[style]
    r.data["description"] = (f"{style.capitalize()} white envelope, {shape}, flap side with a red seal; states "
                             "closed, open (flap folds up, letter out), sending (letter slides in), arriving "
                             "(speed lines).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "envelope"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"envelope-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
