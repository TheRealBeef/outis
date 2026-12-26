#!/usr/bin/env python3
""""computer mouse" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root shell, on y 0) -> button (the front-top button cap, pivot at its back end), wheel
  (scroll wheel peeking over the shell), cord (cable out of the front); the same in every style;
- ``PROPS``: per style the shell length / height, base band, button split, wheel and cord sizes;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + view + states (rest, click: the button pressed).

    python scripts/dev/assets/items/computer_mouse.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/computer_mouse.py --style simple --save

Side view facing right (front = the cord end): a low hump, highest a little behind the middle (the palm rest),
sloping down to the buttons; a dark base band; a blue scroll wheel peeking over the split; the grey cord leaves
the front, drops to the ground and trails off. Rounded = one soft egg hull, flat; simple = a faceted hump of
straight cuts, one chord shade; professional = a real-ratio low shell, underside shade, gloss streak, the
button seam edged by the renderer.

Rig coords: y down, ground at y 0, x 0 under the shell centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent  # noqa: E402,F401

META = dict(id="computer_mouse", name="computer mouse", emoji="1F5B1 FE0F", group="objects", subgroup="computer",
            tags=["mouse", "computer mouse", "click", "pointer", "desk", "office", "computer"], kind="object",
            template="object_rigid", drawn="side", main="shell", tier=1)
H_CM = 4.0

SKELETON = {"body": (None, 0), "cord": ("body", -2), "wheel": ("body", -1), "button": ("body", 2)}

PROPS = {
    "rounded": {"L": 268, "H": 100, "peak": -0.22, "base": 15, "split": -0.08, "cap": 16, "wheel": 11, "cord": 9,
                "front_h": 0.3, "rear_h": 0.26},
    "simple": {"L": 276, "H": 98, "peak": -0.2, "base": 13, "split": -0.06, "cap": 15, "wheel": 10, "cord": 7,
               "front_h": 0.28, "rear_h": 0.24},
    "professional": {"L": 300, "H": 96, "peak": -0.26, "base": 9, "split": -0.04, "cap": 13, "wheel": 9,
                     "cord": 5, "front_h": 0.26, "rear_h": 0.2},
}

COLOURS = {
    "rounded": {"shell": "#b8c4d2", "base": "#4a4f5a", "wheel": "#3d8bff", "cord": "#6b7686", "line": "#272e38"},
    "simple": {"shell": "#b8c4d2", "base": "#4a4f5a", "wheel": "#3d8bff", "cord": "#646e7d", "line": "#46505e"},
    "professional": {"shell": "#c4cad1", "base": "#5a5f68", "wheel": "#3a7cc4", "cord": "#62676f",
                     "line": "#4b5058"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
CLICK = 6.5


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, joint, parent=parent, std="body" if pid == "body" else None, z=z)


def top_y(P, x, round_ends=2.0):
    """The shell's top line at x: a hump highest at the peak, falling to front_h at the front and a bit more at the
    rear (superellipse arcs, exponent round_ends: 2 = ellipse)."""
    L, H = P["L"], P["H"]
    x0, x1 = -L / 2, L / 2
    pk = P["peak"] * L / 2
    if x <= pk:
        u, lo = (pk - x) / (pk - x0), H * P["rear_h"]
    else:
        u, lo = (x - pk) / (x1 - pk), H * P["front_h"]
    u = min(max(u, 0.0), 1.0)
    e = round_ends if x <= pk else round_ends * 0.78
    return -(lo + (H - lo) * (1 - u ** e) ** (1 / e))


def cord_tube(P, start, pts_mid, w):
    """A tube polygon round a centre line (start -> mids), both ends round-ish: the cord."""
    c = [start] + pts_mid
    left, right = [], []
    for i, (x, y) in enumerate(c):
        a = c[max(i - 1, 0)]
        b = c[min(i + 1, len(c) - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1
        nx, ny = -dy / d * w / 2, dx / d * w / 2
        left.append((x + nx, y + ny))
        right.append((x - nx, y - ny))
    return left + list(reversed(right))


def cord_line(P, ground_lift):
    """The cord's centre line: out of the front low on the nose, a soft arc down to the ground, then trailing off."""
    L, H = P["L"], P["H"]
    x1 = L / 2
    y0 = -H * P["front_h"] * 0.55
    w = P["cord"]
    gy = -w / 2 - ground_lift
    return (x1 - 10, y0), [(x1 + 6, y0 - 1), (x1 + 22, y0 + 4), (x1 + 34, y0 * 0.45), (x1 + 44, gy - 2),
                           (x1 + 60, gy), (x1 + 80, gy), (x1 + 98, gy - 1)]


def hull_rounded(P, dip=0.0, x_from=None):
    L, H = P["L"], P["H"]
    x0, x1 = -L / 2, L / 2
    n = 26
    top = []
    for i in range(n + 1):
        x = x0 + 3 + (L - 6) * i / n
        y = top_y(P, x)
        if dip and x_from is not None and x > x_from:
            y += dip * min(1.0, (x - x_from) / 14)
        top.append((x, y))
    fh = H * P["front_h"]
    rh = H * P["rear_h"]
    bot = [(x1 - 14 - (L - 28) * i / 6, 0) for i in range(7)]
    return top + [(x1 + 1, -fh * 0.55), (x1 - 3, -fh * 0.2)] + bot + [(x0 - 1, -rh * 0.3), (x0 - 2, -rh * 0.75)]


def cap_points(P, xs, thick, top, ext=4):
    """The button cap: the top line from the split over the nose and down the front face to the cord, thick px
    deep (reaching back into the body); top = the style's own top-line points from xs to the nose."""
    L, H = P["L"], P["H"]
    x1 = L / 2
    fh = H * P["front_h"]
    fx, fy = top[-1]
    nose = [(x1 + 1, -fh * 0.72), (x1 - 1, -fh * 0.5), (x1 - 8, -fh * 0.42)]
    inner = [(x, y + thick) for x, y in reversed(top[:-1]) if x < x1 - thick * 0.9]
    return list(top) + nose + inner + [(xs - ext, top[0][1] + thick * 0.6)]


def draw_rounded(r, P):
    L, H = P["L"], P["H"]
    x0, x1 = -L / 2, L / 2
    xs = P["split"] * L / 2
    part(r, "body", [0, 0])
    r.poly(hull_rounded(P, dip=P["cap"] * 0.55, x_from=xs + 6), "$shell", smooth=True)
    b = P["base"]
    r.poly([(x0 + 11, -b), (x1 - 11, -b), (x1 - 18, -3), (x0 + 18, -3)], "$base", stroke="none")
    wx = xs + 16
    part(r, "wheel", [wx, top_y(P, wx) + 4])
    r.ellipse(wx, top_y(P, wx) + 1, P["wheel"] * 1.2, P["wheel"] * 1.15, "$wheel")
    st, mids = cord_line(P, 0)
    part(r, "cord", list(st))
    r.poly(cord_tube(P, st, mids, P["cord"]), "$cord", smooth=True)
    part(r, "button", [xs, top_y(P, xs)])
    n = 14
    top = [(xs + (x1 - 4 - xs) * i / n, top_y(P, xs + (x1 - 4 - xs) * i / n)) for i in range(n + 1)]
    r.poly(cap_points(P, xs, P["cap"], top), "$shell", smooth=True)


def facets_simple(P, xa, xb, n):
    return [(xa + (xb - xa) * i / n, top_y(P, xa + (xb - xa) * i / n, 2.0)) for i in range(n + 1)]


def draw_simple(r, P):
    L, H = P["L"], P["H"]
    x0, x1 = -L / 2, L / 2
    xs = P["split"] * L / 2
    fh = H * P["front_h"]
    part(r, "body", [0, 0])
    dip = P["cap"] * 0.55
    top = facets_simple(P, x0 + 4, x1 - 4, 9)
    top = [(x, y + (dip if x > xs + 8 else 0)) for x, y in top]
    shell = top + [(x1, -fh * 0.5), (x1 - 3, -3), (x1 - 9, 0), (x0 + 9, 0), (x0 + 1, -3), (x0, -fh * 0.6)]
    r.poly(shell, "$shell")
    lit, dark = chord_split(shell, (x0 - 4, -H * 0.12), (x1 + 4, -H * 0.62), least=6)
    if dark:
        r.poly(dark, "$shell.shade", stroke="none")
    b = P["base"]
    r.poly([(x0 + 8, -b), (x1 - 8, -b), (x1 - 12, -3), (x0 + 12, -3)], "$base", stroke="none")
    wx = xs + 15
    part(r, "wheel", [wx, top_y(P, wx) + 4])
    w = P["wheel"]
    r.rrect(wx - w * 1.1, top_y(P, wx) - w + 2, w * 2.2, w * 2, 2.5, "$wheel")
    st, mids = cord_line(P, 0)
    part(r, "cord", list(st))
    r.poly(cord_tube(P, st, mids, P["cord"]), "$cord")
    part(r, "button", [xs, top_y(P, xs)])
    ctop = facets_simple(P, xs, x1 - 4, 5)
    cap = cap_points(P, xs, P["cap"], ctop)
    r.poly(cap, "$shell")


def draw_professional(r, P):
    L, H = P["L"], P["H"]
    x0, x1 = -L / 2, L / 2
    xs = P["split"] * L / 2
    fh = H * P["front_h"]
    part(r, "body", [0, 0])
    dip = P["cap"] * 0.5
    n = 30
    top = []
    for i in range(n + 1):
        x = x0 + 2 + (L - 4) * i / n
        y = top_y(P, x, 2.3)
        if x > xs + 4:
            y += dip * min(1.0, (x - xs - 4) / 10)
        top.append((x, y))
    b = P["base"]
    rh = H * P["rear_h"]
    bot = [(x1 - 8 - (L - 16) * i / 7, 0) for i in range(8)]
    shell = top + [(x1 + 1, -fh * 0.6), (x1, -b * 0.6)] + bot + [(x0, -b * 0.6), (x0 - 1, -rh * 0.7)]
    r.poly(shell, "$shell", smooth=True)
    sh = [(x0 + 18, -b - 8), (x1 - 22, -b - 8), (x1 - 16, -b - 4), (x1 - 22, -b), (x0 + 20, -b),
          (x0 + 14, -b - 4)]
    r.poly(sh, "$shell.shade", smooth=True, stroke="none")
    gl = [(x, top_y(P, x, 2.3) + 6) for x in (x0 + 30, x0 + 55, x0 + 85, x0 + 112)]
    gl += [(x, top_y(P, x, 2.3) + 10.5) for x in (x0 + 108, x0 + 84, x0 + 56, x0 + 34)]
    r.poly(gl, "$shell.light", smooth=True, stroke="none")
    r.rrect(x0 + 5, -b, L - 10, b, 3, "$base")
    wx = xs + 14
    part(r, "wheel", [wx, top_y(P, wx, 2.3) + 4])
    w = P["wheel"]
    r.ellipse(wx, top_y(P, wx, 2.3) + 2, w * 1.2, w * 1.1, "$wheel")
    st, mids = cord_line(P, 0)
    part(r, "cord", list(st))
    r.poly(cord_tube(P, st, mids, P["cord"]), "$cord", smooth=True)
    part(r, "button", [xs, top_y(P, xs, 2.3)])
    nn = 16
    ctop = [(xs + (x1 - 3 - xs) * i / nn, top_y(P, xs + (x1 - 3 - xs) * i / nn, 2.3)) for i in range(nn + 1)]
    cap = cap_points(P, xs, P["cap"], ctop, ext=3)
    r.poly(cap, "$shell", smooth=True)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Computer mouse", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    st, mids = cord_line(P, 0)
    w_px = (mids[-1][0] + P["cord"] / 2) - (-P["L"] / 2)
    h_px = P["H"]
    meta = dict(META)
    meta["size_cm"] = {"h": H_CM, "w": round(H_CM * w_px / h_px, 1), "d": 6.5}
    r.asset(style=style, **meta)
    r.view("side", {})
    r.state("rest", {"button": {"rotate": 0}})
    r.state("click", {"button": {"rotate": CLICK}})
    look = {"rounded": "chunky soft", "simple": "crisp faceted", "professional": "clean real-ratio"}[style]
    r.data["description"] = (f"{style.capitalize()} computer mouse, side view: a {look} grey shell with a dark "
                             "base, a blue scroll wheel peeking over the button and a grey cord trailing off the "
                             "front; click presses the button.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "computer_mouse"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"computer_mouse-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
