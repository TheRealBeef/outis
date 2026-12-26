#!/usr/bin/env python3
"""Printer in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the case, paper slot, output tray) + paper_in (the blank sheet standing in the
  feeder behind the case) + paper (the printed sheet, between the case and the cover) + cover (the upper front
  face over the slot, with the control panel), the same in every style;
- ``PROPS``: proportions per style (width, case height, corner radius);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states idle / printing / done.

    python scripts/dev/assets/items/printer.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/printer.py --style simple --save

The printed sheet slides out of the slot (state y, held as drawn and played by "do"): idle = up behind the cover
(hidden), printing = half out, done = out on the tray (the rest drawing / poster).

Rig coords: y down, ground at y 0, x 0 under the centre; front face drawn (the side view); light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, in_px  # noqa: E402

META = dict(id="printer", name="printer", emoji="1F5A8 FE0F", group="objects", subgroup="computer",
            tags=["printer", "print", "paper", "office", "document", "computer"], kind="object",
            template="object_rigid", size_cm={"h": 36, "w": 46}, drawn="side", main="case", tier=1)

SKELETON = {"body": (None, 0), "paper_in": ("body", -1), "paper": ("body", 1), "cover": ("body", 2)}

PROPS = {
    "rounded": {"W": 168, "H": 86, "HUMP": 100, "SLOT": 56, "SH": 34, "R": 20, "IN": 132},
    "simple": {"W": 170, "H": 86, "HUMP": 99, "SLOT": 56, "SH": 34, "R": 5, "IN": 132},
    "professional": {"W": 172, "H": 84, "HUMP": 97, "SLOT": 55, "SH": 34, "R": 4, "IN": 134},
}


def joints(P):
    return {"body": (0, 0), "paper_in": (0, -P["HUMP"]), "paper": (0, -P["SLOT"]), "cover": (0, -P["SLOT"])}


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


def hull(P, inset=0.0, bottom=0.0):
    """The case outline: a box with the feeder hump on top (front view), inset px inside, cut at y = -bottom."""
    W, H, HU = P["W"] / 2 - inset, P["H"] - inset, P["HUMP"] - inset
    hx = W * 0.68
    return [(-W, -bottom - inset), (-W, -H), (-hx - 6, -H), (-hx, -HU), (hx, -HU), (hx + 6, -H), (W, -H),
            (W, -bottom - inset)]


def cover_pts(P, inset):
    """The upper front face (slot up to the top, hump included)."""
    pts = hull(P, inset, 0)
    s = P["SLOT"] - 3
    return [(pts[0][0], -s)] + pts[1:-1] + [(pts[-1][0], -s)]


def sheet(r, P, style, x0, w, top, stroke):
    """The printed sheet (white, grey print lines), top hidden under the cover."""
    rad = {"rounded": 4, "simple": 1.5, "professional": 1}[style]
    th = {"rounded": 4, "simple": 3.4, "professional": 2.2}[style]
    kw = {} if stroke else {"stroke": "none"}
    r.rrect(x0, top, w, P["SH"] + 6, rad, "$paper", **kw)
    for i, k in enumerate((0.7, 0.55, 0.35)):
        y = top + 12 + i * 7.5
        r.rrect(x0 + 8, y, (w - 16) * k, th, th / 2 if style == "rounded" else th * 0.12, "$text", stroke="none")


def draw_rounded(r, J, P):
    W, H, R = P["W"] / 2, P["H"], P["R"]
    part(r, J, "body").path(rpath(hull(P), [R, R, 8, 12, 12, 8, R, R]), "$case")
    r.rrect(-W + 10, -18, 2 * W - 20, 12, 6, "$case.shade", stroke="none")
    r.capsule([-W * 0.66, -P["SLOT"] + 3], [W * 0.66, -P["SLOT"] + 3], 4.5, 4.5, "$dark", stroke="none")
    r.rrect(-W * 0.62, -22, W * 1.24, 9, 4.5, "$dark", stroke="none")
    part(r, J, "paper_in")
    iw = W * 0.52
    r.rrect(-iw, -P["IN"], 2 * iw, P["IN"] - P["HUMP"] + 14, 6, "$paper")
    part(r, J, "paper")
    sheet(r, P, "rounded", -W * 0.5, W, -P["SLOT"] - 4, stroke=False)
    part(r, J, "cover")
    rads = [2, R - 2, 8, 12, 12, 8, R - 2, 2]
    r.path(rpath(cover_pts(P, 1.5), rads), "$case", stroke="none")
    r.rrect(W * 0.3, -H + 10, W * 0.36, 15, 6, "$screen", stroke="none")
    r.circle(W * 0.82, -H + 17.5, 6, "$button", stroke="none")
    r.circle(-W * 0.78, -H + 17.5, 4.5, "$dark", stroke="none")
    r.draw()


def draw_simple(r, J, P):
    W, H, R = P["W"] / 2, P["H"], P["R"]
    part(r, J, "body").path(rpath(hull(P), [R, R, 2, 3, 3, 2, R, R]), "$case")
    face = [(-W + 1.5, -1.5), (-W + 1.5, -P["SLOT"] + 2), (W - 1.5, -P["SLOT"] + 2), (W - 1.5, -1.5)]
    _, dark = chord_split(face, (W * 0.05, -1.5), (W - 1.5, -P["SLOT"] * 0.78), least=6)
    if dark:
        r.poly(dark, "$case.shade", stroke="none")
    r.rrect(-W * 0.66, -P["SLOT"], W * 1.32, 7, 1, "$dark", stroke="none")
    r.poly([(-W * 0.66, -22), (W * 0.66, -22), (W * 0.6, -12), (-W * 0.6, -12)], "$dark", stroke="none")
    part(r, J, "paper_in")
    iw = W * 0.52
    r.rrect(-iw, -P["IN"], 2 * iw, P["IN"] - P["HUMP"] + 14, 1.5, "$paper")
    part(r, J, "paper")
    sheet(r, P, "simple", -W * 0.5, W, -P["SLOT"] - 4, stroke=False)
    part(r, J, "cover")
    r.path(rpath(cover_pts(P, 1.5), [1, R - 1, 2, 3, 3, 2, R - 1, 1]), "$case", stroke="none")
    r.rrect(W * 0.3, -H + 10, W * 0.36, 15, 2, "$screen", stroke="none")
    r.rrect(W * 0.76, -H + 12, 11, 11, 1.5, "$button", stroke="none")
    r.rrect(-W * 0.82, -H + 13.5, 8, 8, 1.2, "$dark", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    W, H, R = P["W"] / 2, P["H"], P["R"]
    part(r, J, "body").path(rpath(hull(P), [R, R, 2, 3, 3, 2, R, R]), "$case")
    r.poly([(W - 12, -P["SLOT"] + 2), (W - 0.8, -P["SLOT"] + 2), (W - 0.8, -0.8), (W - 12, -0.8)],
           "$case.shade", stroke="none")
    r.path(rpath([(-W, -11), (W, -11), (W, 0), (-W, 0)], [0, 0, R, R]),
           "$base")
    r.rrect(-W * 0.66, -P["SLOT"] - 1, W * 1.32, 6, 1, "$dark")
    r.poly([(-W * 0.64, -24), (W * 0.64, -24), (W * 0.6, -14), (-W * 0.6, -14)], "$dark")
    part(r, J, "paper_in")
    iw = W * 0.5
    r.rrect(-iw, -P["IN"], 2 * iw, P["IN"] - P["HUMP"] + 14, 1, "$paper")
    r.poly([(iw - 8, -P["IN"] + 0.8), (iw - 0.8, -P["IN"] + 0.8), (iw - 0.8, -P["HUMP"]), (iw - 8, -P["HUMP"])],
           "$paper.shade", stroke="none")
    part(r, J, "paper")
    sheet(r, P, "professional", -W * 0.48, W * 0.96, -P["SLOT"] - 4, stroke=True)
    part(r, J, "cover")
    r.path(rpath(cover_pts(P, 0.8), [1, R, 2, 3, 3, 2, R, 1]), "$case", stroke="none")
    r.poly([(W - 12, -H + 0.8), (W - 0.8, -H + 0.8), (W - 0.8, -P["SLOT"] + 3), (W - 12, -P["SLOT"] + 3)],
           "$case.shade", stroke="none")
    r.poly([(-W * 0.66, -P["SLOT"] + 2.2), (W * 0.66, -P["SLOT"] + 2.2), (W * 0.66 - 1.5, -P["SLOT"] - 0.6),
            (-W * 0.66 + 1.5, -P["SLOT"] - 0.6)], "$case.shade", stroke="none")
    r.rrect(W * 0.3, -H + 9, W * 0.34, 13, 1.5, "$screen")
    r.circle(W * 0.78, -H + 15.5, 4.6, "$button")
    r.circle(-W * 0.8, -H + 15.5, 3.2, "$base")
    hx = W * 0.68
    r.ellipse(-hx + 16, -P["HUMP"] + 6.5, 2.2, 11, "#ffffff", rotate=68, stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"case": "#c9d1dc", "dark": "#4a4f5a", "paper": "#ffffff", "text": "#9aa3ad", "screen": "#3d8bff",
                "button": "#5cc46a", "line": "#323a47"},
    "simple": {"case": "#c9d1dc", "dark": "#4a4f5a", "paper": "#ffffff", "text": "#9aa3ad", "screen": "#3d8bff",
               "button": "#5cc46a", "line": "#4f5866"},
    "professional": {"case": "#d3d8de", "base": "#5b636d", "dark": "#555c66", "paper": "#ffffff", "text": "#9b9ea3",
                     "screen": "#6a9fd6", "button": "#4e9a58", "line": "#4a525d"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Printer", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("idle", {"paper": {"y": in_px(-P["SH"])}})
    r.state("printing", {"paper": {"y": in_px(-P["SH"] / 2)}})
    r.state("done", {"paper": {"y": 0}})
    shape = {"rounded": "soft rounded toy", "simple": "crisp cut-card", "professional": "clean office"}[style]
    r.data["description"] = (f"{style.capitalize()} light grey desktop printer, {shape}, seen from the front: "
                             "blank sheet in the feeder, printed sheet out of the slot onto the tray, blue screen "
                             "and green button; states idle (no sheet), printing (half out), done (sheet out).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch2",
                                                  "printer"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet_img, found = SH.check_sheet(raw)
        sheet_img.save(os.path.join(a.out, f"printer-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
