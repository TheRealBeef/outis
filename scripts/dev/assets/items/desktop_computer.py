#!/usr/bin/env python3
""""desktop computer" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: monitor housing + neck + foot) + screen (std screen, the glass laid on the face), the same
  in every style;
- ``PROPS``: proportions per style (panel size, bezel, chin, neck, foot, corner radius);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded soft toy hulls, simple straight-sided card with a
  chord shade, professional real-ratio slim monitor with a gloss streak);
- ``build(style)``: skeleton + drawing + metadata + the front view + states (on = lit desktop, off = dark glass).

    python scripts/dev/assets/items/desktop_computer.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/desktop_computer.py --style simple --save

Drawn front (items table): a monitor on a stand, its screen to the viewer, the right edge showing a little (the far
side, in the shade tone). Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="desktop_computer", name="desktop computer", emoji="1F5A5 FE0F", group="objects", subgroup="computer",
            tags=["computer", "desktop", "monitor", "screen", "pc", "display", "office", "work"], kind="object",
            template="object_rigid", size_cm={"h": 44, "w": 54, "d": 20}, drawn="front", main="case", tier=1,
            aliases=["computer", "monitor", "desktop", "pc"])

SKELETON = {"body": (None, 0), "stand": ("body", -2), "foot": ("body", -1), "screen": ("body", 2)}

PROPS = {
    "rounded": {"W": 168, "PH": 112, "e": 7, "rr": 18, "b": 11, "chin": 22, "NW": 34, "NH": 26, "FW": 96, "FH": 14},
    "simple": {"W": 172, "PH": 110, "e": 6, "rr": 8, "b": 8, "chin": 16, "NW": 26, "NH": 30, "FW": 92, "FH": 10},
    "professional": {"W": 178, "PH": 108, "e": 4, "rr": 5, "b": 4, "chin": 9, "NW": 20, "NH": 34, "FW": 86,
                     "FH": 8},
}


def height(P):
    return P["PH"] + P["NH"] + P["FH"]


def joints(P):
    return {"body": (0.0, -height(P) / 2), "stand": (neck_x(P), -P["FH"]), "foot": (neck_x(P), -P["FH"] / 2), "screen": (0.0, -height(P) / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=None if pid in ("stand", "foot") else pid, z=z)


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def round_corners(pts, rad, n=6):
    """Closed polygon with every corner filleted (quadratic) at ``rad``: straight sides, round corners."""
    out, k = [], len(pts)
    for i, (x, y) in enumerate(pts):
        (ax, ay), (bx, by) = pts[i - 1], pts[(i + 1) % k]
        ua, ub = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
        cut = min(rad, ua * 0.45, ub * 0.45)
        p0 = (x + (ax - x) / ua * cut, y + (ay - y) / ua * cut)
        p1 = (x + (bx - x) / ub * cut, y + (by - y) / ub * cut)
        for j in range(n + 1):
            t = j / n
            out.append([round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * x + t * t * p1[0], 2),
                        round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * y + t * t * p1[1], 2)])
    return out


def panel_box(P):
    W, e = P["W"], P["e"]
    x0 = -(W + e) / 2
    y1 = -(P["NH"] + P["FH"])
    return x0, y1 - P["PH"], x0 + W, y1


def glass_box(P):
    x0, y0, x1, y1 = panel_box(P)
    return x0 + P["b"], y0 + P["b"], x1 - P["b"], y1 - P["chin"]


def neck_x(P):
    """Neck centre: under the face's centre."""
    x0, _, x1, _ = panel_box(P)
    return (x0 + x1) / 2


def windows(P):
    """Two app windows on the desktop + the taskbar: boxes in glass coordinates."""
    gx0, gy0, gx1, gy1 = glass_box(P)
    gw, gh = gx1 - gx0, gy1 - gy0
    task = (gx0, gy1 - gh * 0.13, gx1, gy1)
    w1 = (gx0 + gw * 0.08, gy0 + gh * 0.12, gx0 + gw * 0.56, gy0 + gh * 0.66)
    w2 = (gx0 + gw * 0.46, gy0 + gh * 0.30, gx0 + gw * 0.90, gy0 + gh * 0.78)
    return w1, w2, task


def rpath(r, x0, y0, x1, y1, rad, fill, **kw):
    """Rounded: a soft rounded rect as a path (quadratic corners), never a sharp poly."""
    rad = min(rad, (x1 - x0) / 2, (y1 - y0) / 2)
    d = (f"M {x0 + rad:.2f} {y0:.2f} L {x1 - rad:.2f} {y0:.2f} Q {x1:.2f} {y0:.2f} {x1:.2f} {y0 + rad:.2f} "
         f"L {x1:.2f} {y1 - rad:.2f} Q {x1:.2f} {y1:.2f} {x1 - rad:.2f} {y1:.2f} L {x0 + rad:.2f} {y1:.2f} "
         f"Q {x0:.2f} {y1:.2f} {x0:.2f} {y1 - rad:.2f} L {x0:.2f} {y0 + rad:.2f} Q {x0:.2f} {y0:.2f} "
         f"{x0 + rad:.2f} {y0:.2f} Z")
    return r.path(d, fill, **kw)


def draw_rounded(r, J, P):
    x0, y0, x1, y1 = panel_box(P)
    rr, e, cx = P["rr"], P["e"], neck_x(P)
    nw, nh, fw, fh = P["NW"], P["NH"], P["FW"], P["FH"]
    part(r, J, "stand")
    rpath(r, cx - nw / 2, y1 - 10, cx + nw / 2, -fh / 2, nw * 0.3, "$case.shade")
    part(r, J, "foot")
    r.ellipse(cx, -fh / 2, fw / 2, fh / 2, "$case")
    part(r, J, "body")
    rpath(r, x0, y0, x1 + e, y1, rr, "$case.shade")
    rpath(r, x0, y0, x1, y1, rr, "$case", stroke="none")
    r.circle(x1 - P["b"] - 6, y1 - P["chin"] / 2, 4.2, "$power", stroke="none")
    part(r, J, "screen")
    gx0, gy0, gx1, gy1 = glass_box(P)
    rpath(r, gx0, gy0, gx1, gy1, 9, "$display", stroke="none")
    (a0, a1, a2, a3), (b0, b1, b2, b3), (t0, t1, t2, t3) = windows(P)
    rpath(r, a0, a1, a2, a3, 7, "$win", stroke="none")
    rpath(r, a0, a1, a2, a1 + 12, 6, "$app1", stroke="none")
    rpath(r, b0, b1, b2, b3, 7, "$win", stroke="none")
    rpath(r, b0, b1, b2, b1 + 12, 6, "$app2", stroke="none")
    rpath(r, t0 + 4, t1, t2 - 4, t3 - 4, 5, "$bar", stroke="none")
    r.draw("off")
    rpath(r, gx0, gy0, gx1, gy1, 9, "$glass", stroke="none")
    r.draw()


def draw_simple(r, J, P):
    x0, y0, x1, y1 = panel_box(P)
    rr, e, cx = P["rr"], P["e"], neck_x(P)
    nw, nh, fw, fh = P["NW"], P["NH"], P["FW"], P["FH"]
    part(r, J, "stand")
    r.poly(round_corners([[cx - nw / 2, y1 - 6], [cx + nw / 2, y1 - 6], [cx + nw * 0.62, -fh + 2],
                          [cx - nw * 0.62, -fh + 2]], 2, n=2), "$case.shade")
    part(r, J, "foot")
    r.poly(round_corners([[cx - fw / 2 + 6, -fh], [cx + fw / 2 - 6, -fh], [cx + fw / 2, 0], [cx - fw / 2, 0]],
                         2, n=2), "$case")
    r.poly(box(cx + fw * 0.12, -fh + 1, cx + fw / 2 - 4, -1), "$case.shade", stroke="none")
    part(r, J, "body")
    r.poly(round_corners(box(x0, y0, x1 + e, y1), rr, n=3), "$case.shade")
    face = round_corners(box(x0, y0, x1, y1), rr, n=3)
    _, dark = chord_split(face, (x0 + P["W"] * 0.45, y1 + 1), (x1 + 1, y0 + P["PH"] * 0.45))
    r.poly(face, "$case", stroke="none")
    if dark:
        r.poly(dark, "$case.shade", stroke="none")
    r.poly(box(x1 - P["b"] - 12, y1 - P["chin"] / 2 - 2.5, x1 - P["b"] - 4, y1 - P["chin"] / 2 + 2.5), "$power",
           stroke="none")
    part(r, J, "screen")
    gx0, gy0, gx1, gy1 = glass_box(P)
    glass = round_corners(box(gx0, gy0, gx1, gy1), 3, n=2)
    r.poly(glass, "$display", stroke="none")
    (a0, a1, a2, a3), (b0, b1, b2, b3), (t0, t1, t2, t3) = windows(P)
    r.poly(box(a0, a1, a2, a3), "$win", stroke="none")
    r.poly(box(a0, a1, a2, a1 + 10), "$app1", stroke="none")
    r.poly(box(b0, b1, b2, b3), "$win", stroke="none")
    r.poly(box(b0, b1, b2, b1 + 10), "$app2", stroke="none")
    r.poly(box(t0, t1, t2, t3), "$bar", stroke="none")
    shade = [[gx1, gy0 + (gy1 - gy0) * 0.5], [gx1, gy1], [gx0 + (gx1 - gx0) * 0.55, gy1]]
    r.poly(shade, "$display.shade", stroke="none")
    r.draw("off")
    r.poly(glass, "$glass", stroke="none")
    r.poly(shade, "$glass.shade", stroke="none")
    r.draw()


def gloss(gx0, gy0):
    """One slim diagonal gloss streak across the glass's top-left corner."""
    return [[gx0 + 3, gy0 + 22], [gx0 + 22, gy0 + 3], [gx0 + 30, gy0 + 3], [gx0 + 3, gy0 + 30]]


def draw_professional(r, J, P):
    x0, y0, x1, y1 = panel_box(P)
    rr, e, cx = P["rr"], P["e"], neck_x(P)
    nw, nh, fw, fh = P["NW"], P["NH"], P["FW"], P["FH"]
    part(r, J, "stand")
    neck = [[cx - nw / 2, y1 - 4], [cx + nw / 2, y1 - 4], [cx + nw / 2 + 3, -fh + 1], [cx - nw / 2 - 3, -fh + 1]]
    r.poly(round_corners(neck, 2, n=2), "$case")
    r.poly([[cx + nw * 0.1, y1 - 4], [cx + nw / 2 - 0.5, y1 - 4], [cx + nw / 2 + 2.2, -fh + 1],
            [cx + nw * 0.1 + 1, -fh + 1]], "$case.shade", stroke="none")
    part(r, J, "foot")
    r.poly(round_corners([[cx - fw / 2 + 8, -fh], [cx + fw / 2 - 8, -fh], [cx + fw / 2, -1.5], [cx + fw / 2 - 2, 0],
                          [cx - fw / 2 + 2, 0], [cx - fw / 2, -1.5]], 3, n=3), "$case")
    r.poly([[cx - fw / 2 + 1.5, -3.2], [cx + fw / 2 - 1.5, -3.2], [cx + fw / 2 - 2.5, -0.5], [cx - fw / 2 + 2.5, -0.5]],
           "$case.shade", stroke="none")
    part(r, J, "body")
    r.poly(round_corners(box(x0, y0, x1 + e, y1), rr), "$case.shade")
    r.poly(round_corners(box(x0, y0, x1, y1), rr), "$case")
    r.poly(round_corners(box(x0 + 1.5, y0 + 1.5, x1 - 1.5, y1 - P["chin"]), rr - 1.5), "$bezel",
           stroke="none")
    r.poly(box(x1 - 15, y1 - P["chin"] / 2 - 1.5, x1 - 9, y1 - P["chin"] / 2 + 1.5), "$app3", stroke="none")
    part(r, J, "screen")
    gx0, gy0, gx1, gy1 = glass_box(P)
    glass = box(gx0, gy0, gx1, gy1)
    shade = [[gx1, gy0 + (gy1 - gy0) * 0.45], [gx1, gy1], [gx0 + (gx1 - gx0) * 0.5, gy1]]
    r.poly(glass, "$display")
    r.poly(shade, "$display.shade", stroke="none")
    (a0, a1, a2, a3), (b0, b1, b2, b3), (t0, t1, t2, t3) = windows(P)
    for (w0, w1, w2, w3), app in (((a0, a1, a2, a3), "$app1"), ((b0, b1, b2, b3), "$app2")):
        r.poly(round_corners(box(w0, w1, w2, w3), 2, n=2), "$win", stroke="none")
        r.poly(round_corners(box(w0, w1, w2, w1 + 7), 2, n=2), app, stroke="none")
        for k in range(3):
            yy = w1 + 13 + k * 7
            if yy + 3 < w3 - 3:
                r.poly(box(w0 + 5, yy, w0 + (w2 - w0) * (0.8 - 0.15 * k), yy + 2.6), "$win.shade", stroke="none")
    r.poly(box(t0, t1, t2, t3), "$bar", stroke="none")
    for k in range(4):
        ix = t0 + 8 + k * 11
        r.poly(box(ix, t1 + 2.5, ix + 7, t3 - 2.5), ("$app1", "$app2", "$app3", "$win")[k], stroke="none")
    r.poly(gloss(gx0, gy0), "#ffffff", stroke="none")
    r.draw("off")
    r.poly(glass, "$glass")
    r.poly(shade, "$glass.shade", stroke="none")
    r.poly(gloss(gx0, gy0), "$glass.light", stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"case": "#b8c4d2", "display": "#3d8bff", "win": "#fff3dc", "app1": "#ffd23f", "app2": "#5cc46a",
                "bar": "#2e3d57", "glass": "#2e3d57", "power": "#5cc46a", "line": "#232d40"},
    "simple": {"case": "#b8c4d2", "display": "#8fc4ff", "win": "#fff3dc", "app1": "#ffd23f", "app2": "#e8443a",
               "bar": "#4a4f5a", "glass": "#4a5a70", "power": "#5cc46a", "line": "#2a4a6f"},
    "professional": {"case": "#c4cad1", "bezel": "#262b33", "display": "#6a9fd6", "win": "#f8efdc",
                     "app1": "#3a7cc4", "app2": "#c94a3f", "app3": "#4e9a58", "bar": "#2c3a4c", "glass": "#4a5868",
                     "line": "#455061"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the computer: the shared skeleton and metadata, that style's drawing, the view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Desktop computer", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    meta = dict(META)
    meta["size_cm"] = {"h": 44, "w": round(44 * (P["W"] + P["e"]) / height(P), 1), "d": 20}
    r.asset(style=style, **meta)
    DRAW[style](r, J, P)
    r.view("front", {})
    r.state("on", {"screen": {"swap": "plain"}})
    r.state("off", {"screen": {"swap": "off"}})
    r.data["description"] = (f"{style.capitalize()} desktop computer: a silver monitor on a stand, seen from the "
                             "front; states on (lit desktop with app windows) and off (dark glass).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "desktop_computer"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"desktop_computer-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
