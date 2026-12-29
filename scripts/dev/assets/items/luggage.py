#!/usr/bin/env python3
"""Luggage (a rolling hard-shell suitcase) in every style (rounded, simple, professional) from one shared structure
(the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the back half shell, its open side packed with folded clothes) + wheel_1 (rear)
  / wheel_2 (front), joints at the axles + handle (std handle: the telescopic handle, behind the shell; it slides up
  out of the case) + grip (drawing-less, on the handle's bar: where a hand holds it) + lid (std lid: the front half
  shell, hinged on the case's left edge) + tag (std prop: the luggage tag, hangs from the handle's foot);
- ``PROPS``: proportions per style (shell, wheels, handle, tag);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states (handle_down, handle_up, rolling,
  open).

    python scripts/dev/assets/items/luggage.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/luggage.py --style simple --save

Drawn side: the case stands upright on its wheels, its wide face to the viewer. Front view: its narrow end, the lid's
half on the viewer's left. handle_up slides the handle out; rolling tips the case forward on its front wheel with the
handle out, ready to be pulled; open swings the lid round on the left edge (scale_x through edge-on, the drawing
swaps at the crossing), clothes inside.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet, in_px  # noqa: E402

META = dict(id="luggage", name="luggage", emoji="1F9F3", group="travel_places", subgroup="hotel",
            tags=["luggage", "suitcase", "baggage", "trolley case", "travel", "trip", "holiday", "packing", "airport",
                  "hotel", "carry"],
            kind="object", template="vehicle_wheeled", size_cm={"h": 60, "w": 39, "d": 23}, drawn="side",
            main="shell", tier=3, aliases=["suitcase", "baggage", "rolling suitcase"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "handle": ("body", -2, "handle"), "grip": ("handle", 1, None), "lid": ("body", 2, "lid"),
            "tag": ("body", 3, "prop")}

# W, H, D shell; lift = its underside over the ground; R wheel radius, wx axle; hw, hh, ht handle half width,
# height over the shell, bar; up = slide; rr corner; th tag height
PROPS = {
    "rounded": {"W": 98, "H": 116, "D": 60, "lift": 12, "R": 10, "wx": 36, "hw": 25, "hh": 25, "ht": 8, "up": 62,
                "rr": 20, "tw": 17, "th": 25, "ts": 9},
    "simple": {"W": 96, "H": 120, "D": 58, "lift": 11, "R": 9, "wx": 37, "hw": 22, "hh": 21, "ht": 7, "up": 64,
               "rr": 8, "tw": 16, "th": 24, "ts": 9},
    "professional": {"W": 94, "H": 128, "D": 58, "lift": 9, "R": 7, "wx": 38, "hw": 18, "hh": 17, "ht": 4.5,
                     "up": 68, "rr": 9, "tw": 13, "th": 21, "ts": 9},
}
TILT = 38
SWING = 0.86


def joints(P):
    top = -P["lift"] - P["H"]
    return {"body": (0.0, 0.0), "wheel_1": (-P["wx"], -P["R"]), "wheel_2": (P["wx"], -P["R"]),
            "handle": (0.0, top), "grip": (0.0, top - P["hh"] + P["ht"] / 2),
            "lid": (-P["W"] / 2, -P["lift"] - P["H"] / 2), "tag": (P["hw"] - P["ht"] / 2, top - 3)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def spoly(r, pts, fill, rad, **kw):
    return r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **kw)


def facet(cx, cy, rad, n=10):
    return [[round(cx + rad * math.cos(2 * math.pi * (i + 0.5) / n), 2),
             round(cy + rad * math.sin(2 * math.pi * (i + 0.5) / n), 2)] for i in range(n)]


def u_bar(hw, top, foot, t, c):
    """The telescopic handle: a U of thickness t, its bar's top at ``top``, the rods down to ``foot``."""
    ci = max(c - t * 0.5, 0)
    return fillet([[-hw, foot], [-hw, top], [hw, top], [hw, foot], [hw - t, foot], [hw - t, top + t],
                   [-hw + t, top + t], [-hw + t, foot]], [0, c, c, 0, 0, ci, ci, 0])


def chord(r, pts, a, b, fill):
    dark = chord_split(pts, a, b, least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], fill, stroke="none")


def geo(P):
    """x0, y0 (top), x1, y1 (bottom) of the shell's wide face."""
    return -P["W"] / 2, -P["lift"] - P["H"], P["W"] / 2, -P["lift"]


def piles(P, m):
    """The packed side inside a rim of ``m``: (slot, box) of each folded pile, top left first."""
    x0, y0, x1, y1 = geo(P)
    x0, y0, x1, y1 = x0 + m, y0 + m, x1 - m, y1 - m
    w, h, g = x1 - x0, y1 - y0, 4
    xm, ya, yb = x0 + w * 0.52, y0 + h * 0.4, y0 + h * 0.68
    return [("cloth", (x0 + g, y0 + g, xm - g / 2, ya - g / 2)), ("cloth_2", (xm + g / 2, y0 + g, x1 - g, yb - g / 2)),
            ("cloth_3", (x0 + g, ya + g / 2, xm - g / 2, y1 - g)), ("cloth", (xm + g / 2, yb + g / 2, x1 - g, y1 - g))]


def pocket(P, m):
    """The open lid's lining panel and its net pocket (drawn over the shut lid; the open state mirrors them)."""
    x0, y0, x1, y1 = geo(P)
    return box(x0 + m, y0 + m, x1 - m, y1 - m), box(x0 + m + 7, y0 + P["H"] * 0.5, x1 - m - 7, y1 - m - 7)


def draw_rounded(r, J, P):
    x0, y0, x1, y1 = geo(P)
    W, H, D, R, rr = P["W"], P["H"], P["D"], P["R"], P["rr"]
    hull = box(x0, y0, x1, y1)
    part(r, J, "body")
    spoly(r, hull, "$shell", rr)
    spoly(r, box(x0 + 8, y0 + 8, x1 - 8, y1 - 8), "$lining", rr - 7, stroke="none")
    for slot, b in piles(P, 9):
        spoly(r, box(*b), f"${slot}", 8, stroke="none")
    r.draw("front")
    spoly(r, box(-1, y0, D / 2, y1), "$shell", [4, rr * 0.75, rr * 0.75, 4])
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$wheel").circle(wx, wy, R * 0.4, "$metal", stroke="none")
        s = -1 if k == 1 else 1
        r.draw("front").rrect(s * D * 0.27 - 6, -2 * R, 12, 2 * R, 5.5, "$wheel").draw()
    wheel_off(r)
    part(r, J, "handle")
    top = y0 - P["hh"]
    foot = y0 + P["up"] + 8
    r.poly(even(u_bar(P["hw"], top, foot, P["ht"], 12), 3), "$wheel", smooth=True)
    r.draw("front").capsule([D * 0.2, top + 5], [D * 0.2, foot], 4.5, fill="$wheel").draw()
    part(r, J, "grip")
    part(r, J, "lid")
    spoly(r, hull, "$shell", rr)
    r.poly(even(fillet([[x1 - 3, y0 + H * 0.3], [x1 - 3, y1 - 3], [x0 + W * 0.3, y1 - 3], [x1 - 24, y1 - 13],
                        [x1 - 12, y1 - 26]], [2, rr - 2, 2, 10, 10]), 3), "$shell.shade", smooth=True, stroke="none")
    for f in (0.24, 0.5, 0.76):
        x = x0 + W * f
        r.capsule([x, y0 + 21], [x, y1 - 21], 4.5, fill="$rib", stroke="none")
    r.draw("inside")
    spoly(r, hull, "$shell", rr)
    a, b = pocket(P, 8)
    spoly(r, a, "$lining", rr - 7, stroke="none")
    spoly(r, b, "$lining.shade", 9, stroke="none")
    r.draw("front")
    spoly(r, box(-D / 2, y0, 1, y1), "$shell", [rr * 0.75, 4, 4, rr * 0.75])
    r.capsule([0, y0 + 9], [0, y1 - 9], 2.6, fill="$rib", stroke="none")
    r.draw("inside@front").draw()
    tag_rounded(r, J, P)


def wheel_off(r):
    """The lid's wheel from the end: gone with the lid once it is swung behind the case (open, front view)."""
    r.on("wheel_1").draw("off@front").draw()


def tag_rounded(r, J, P):
    x, y = J["tag"]
    part(r, J, "tag")
    tw, th, ts = P["tw"] / 2, P["th"], P["ts"]
    r.capsule([x, y], [x, y + ts + 4], 2.6, fill="$tag")
    spoly(r, box(x - tw, y + ts, x + tw, y + ts + th), "$tag", 6)
    r.capsule([x - 3, y + ts + th * 0.6], [x + 3, y + ts + th * 0.6], 2.4, fill="$lining", stroke="none")
    r.draw("front").draw()


def draw_simple(r, J, P):
    x0, y0, x1, y1 = geo(P)
    W, H, D, R, rr = P["W"], P["H"], P["D"], P["R"], P["rr"]
    hull = cut(box(x0, y0, x1, y1), rr)
    part(r, J, "body")
    r.poly(hull, "$shell")
    r.poly(cut(box(x0 + 6, y0 + 6, x1 - 6, y1 - 6), rr - 3), "$lining", stroke="none")
    for slot, b in piles(P, 7):
        r.poly(box(*b), f"${slot}", stroke="none")
        chord(r, box(*b), (b[0] + (b[2] - b[0]) * 0.35, b[3]), (b[2], b[1] + (b[3] - b[1]) * 0.45),
              f"${slot}.shade")
    r.draw("front")
    half = cut(box(-1, y0, D / 2, y1), [0, rr, rr, 0])
    r.poly(half, "$shell")
    chord(r, half, (0, y1 + 8), (D / 2, y0 + H * 0.5), "$shell.shade")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$wheel").circle(wx, wy, R * 0.4, "$metal", stroke="none")
        s = -1 if k == 1 else 1
        x = s * D * 0.28
        r.draw("front").poly(box(x - 5.5, -2 * R, x + 5.5, 0), "$wheel").draw()
    wheel_off(r)
    part(r, J, "handle")
    top = y0 - P["hh"]
    foot = y0 + P["up"] + 8
    hw, t = P["hw"], P["ht"]
    r.poly([[-hw, foot], [-hw, top + 4], [-hw + 4, top], [hw - 4, top], [hw, top + 4], [hw, foot], [hw - t, foot],
            [hw - t, top + t], [-hw + t, top + t], [-hw + t, foot]], "$wheel")
    x = D * 0.2
    r.draw("front").poly(box(x - 4, top, x + 4, foot), "$wheel").draw()
    part(r, J, "grip")
    part(r, J, "lid")
    r.poly(hull, "$shell")
    a, b = (x0 + W * 0.3, y1), (x1, y0 + H * 0.38)
    chord(r, hull, a, b, "$shell.shade")
    for f in (0.24, 0.5, 0.76):
        x = x0 + W * f
        r.poly(box(x - 4, y0 + 16, x + 4, y1 - 16), "$rib", stroke="none")
    r.draw("inside")
    r.poly(hull, "$shell")
    pa, pb = pocket(P, 6)
    r.poly(cut(pa, rr - 3), "$lining", stroke="none")
    r.poly(pb, "$lining.shade", stroke="none")
    r.draw("front")
    r.poly(cut(box(-D / 2, y0, 1, y1), [rr, 0, 0, rr]), "$shell")
    r.poly(box(-2, y0 + 5, 2, y1 - 5), "$rib", stroke="none")
    r.draw("inside@front").draw()
    x, y = J["tag"]
    part(r, J, "tag")
    tw, th, ts = P["tw"] / 2, P["th"], P["ts"]
    r.poly(box(x - 2.5, y, x + 2.5, y + ts + 4), "$tag")
    body = [[x - tw + 5, y + ts], [x + tw - 5, y + ts], [x + tw, y + ts + 6], [x + tw, y + ts + th],
            [x - tw, y + ts + th], [x - tw, y + ts + 6]]
    r.poly(body, "$tag")
    r.poly(box(x - tw + 4, y + ts + th * 0.5, x + tw - 4, y + ts + th * 0.5 + 5), "$lining", stroke="none")
    r.draw("front").draw()


def cut(pts, c):
    """Straight corner cuts (simple's small facets), c = one size or one per corner."""
    c = c if isinstance(c, (list, tuple)) else [c] * len(pts)
    out = []
    for i, p in enumerate(pts):
        if c[i] <= 0:
            out.append(list(p))
            continue
        for q in (pts[i - 1], pts[(i + 1) % len(pts)]):
            d = math.dist(p, q)
            out.append([round(p[0] + (q[0] - p[0]) * c[i] / d, 2), round(p[1] + (q[1] - p[1]) * c[i] / d, 2)])
    return out


def draw_professional(r, J, P):
    x0, y0, x1, y1 = geo(P)
    W, H, D, R, rr = P["W"], P["H"], P["D"], P["R"], P["rr"]
    part(r, J, "body")
    r.rrect(x0, y0, W, H, rr, "$shell")
    r.rrect(x0 + 4, y0 + 4, W - 8, H - 8, rr - 3, "$lining")
    for slot, b in piles(P, 4):
        bx, by, bw, bh = b[0], b[1], b[2] - b[0], b[3] - b[1]
        r.rrect(bx, by, bw, bh, 3, f"${slot}")
        n = 3 if bh > 50 else 2
        for i in range(1, n):
            y = by + bh * i / n
            r.poly([[bx + 3, y - 1.1], [bx + bw - 1, y - 1.1], [bx + bw - 1, y + 1.1], [bx + 3, y + 1.1]],
                   f"${slot}.shade", stroke="none")
    xm = x0 + W * 0.5
    for s in (-1, 1):  # the crossed packing straps
        r.poly([[xm - s * (W / 2 - 6) - 2, y0 + 10], [xm - s * (W / 2 - 6) + 2, y0 + 10], [xm + 2, y0 + H * 0.52],
                [xm - 2, y0 + H * 0.52]], "$wheel", stroke="none")
    r.rrect(xm - 5, y0 + H * 0.5 - 4, 10, 8, 2, "$wheel", stroke="none")
    r.draw("front")
    r.poly(fillet(box(-1, y0, D / 2, y1), [0, 6, 6, 0]), "$shell")
    r.poly(fillet(box(D / 2 - 7, y0 + 1, D / 2 - 1, y1 - 1), [0, 5, 5, 0]), "$shell.shade", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.poly([[wx - 6, y1 - 3], [wx + 6, y1 - 3], [wx + 3.5, wy], [wx - 3.5, wy]], "$metal")
        r.circle(wx, wy, R, "$wheel").circle(wx, wy, R * 0.45, "$metal", stroke="none")
        s = -1 if k == 1 else 1
        x = s * D * 0.3
        r.draw("front")
        r.rrect(x - 6.5, y1 - 2, 13, 6, 1.5, "$metal")
        r.rrect(x - 5, -2 * R, 4.4, 2 * R, 1.8, "$wheel").rrect(x + 0.6, -2 * R, 4.4, 2 * R, 1.8, "$wheel")
        r.draw()
    wheel_off(r)
    part(r, J, "handle")
    top = y0 - P["hh"]
    foot = y0 + P["up"] + 8
    hw, t = P["hw"], P["ht"]
    r.poly(u_bar(hw - 1, top + 1, foot, t, 4), "$metal")
    for s in (-1, 1):
        r.poly(box(s * (hw - 1 - t / 2) - 1.1, top + 12, s * (hw - 1 - t / 2) + 1.1, foot - 1), "$metal.shade",
               stroke="none")
    r.rrect(-hw - 1, top, 2 * hw + 2, t + 3.5, 3.5, "$wheel")
    r.poly(box(-hw + 4, top + 1.8, hw * 0.2, top + 4), "$wheel.light", stroke="none")
    x = D * 0.2
    r.draw("front")
    r.poly(box(x - 2.2, top + 3, x + 2.2, foot), "$metal")
    r.rrect(x - 4, top, 8, t + 3.5, 2.5, "$wheel")
    r.draw()
    part(r, J, "grip")
    part(r, J, "lid")
    r.rrect(x0, y0, W, H, rr, "$shell")
    r.poly(fillet([[x1 - 10, y0 + 6], [x1 - 1, y0 + 6], [x1 - 1, y1 - 1], [x0 + 8, y1 - 1], [x0 + 8, y1 - 10],
                   [x1 - 10, y1 - 10]], [2, 4, rr - 1, 2, 1, 5]), "$shell.shade", stroke="none")
    for f in (0.2, 0.35, 0.5, 0.65, 0.8):
        x = x0 + W * f
        r.rrect(x - 2.6, y0 + 15, 5.2, H - 32, 2.6, "$rib", stroke="none")
    r.poly(fillet([[x0 + 5, y0 + 12], [x0 + 9.5, y0 + 9], [x0 + 9.5, y0 + H * 0.42], [x0 + 5, y0 + H * 0.46]], 2),
           "$shell.light", stroke="none")
    for cx, cy, sx, sy in ((x0, y1, 1, -1), (x1, y1, -1, -1)):  # corner guards
        r.poly(fillet([[cx, cy + sy * 17], [cx, cy], [cx + sx * 17, cy]], [2, rr, 2]), "$wheel")
    r.draw("inside")
    r.rrect(x0, y0, W, H, rr, "$shell")
    a, b = pocket(P, 4)
    r.rrect(a[0][0], a[0][1], a[2][0] - a[0][0], a[2][1] - a[0][1], rr - 3, "$lining")
    r.rrect(b[0][0], b[0][1], b[2][0] - b[0][0], b[2][1] - b[0][1], 3, "$lining.shade")
    r.rrect(b[0][0], b[0][1], b[2][0] - b[0][0], 4, 1.5, "$wheel", stroke="none")
    r.draw("front")
    r.poly(fillet(box(-D / 2, y0, 1, y1), [6, 0, 0, 6]), "$shell")
    r.poly(box(-D / 2 + 4, y0 + 8, -D / 2 + 8, y0 + H * 0.45), "$shell.light", stroke="none")
    r.poly(box(-1.6, y0 + 1, 1.6, y1 - 1), "$wheel", stroke="none")
    r.rrect(-5, y0 + H * 0.3, 10, 15, 2, "$metal")
    r.draw("inside@front").draw()
    x, y = J["tag"]
    part(r, J, "tag")
    tw, th, ts = P["tw"] / 2, P["th"], P["ts"]
    r.poly(box(x - 1.4, y, x + 1.4, y + ts + 3), "$wheel")
    r.poly(fillet([[x - tw + 4, y + ts], [x + tw - 4, y + ts], [x + tw, y + ts + 5], [x + tw, y + ts + th],
                   [x - tw, y + ts + th], [x - tw, y + ts + 5]], 1.5), "$tag")
    r.rrect(x - tw + 2.6, y + ts + 8, 2 * tw - 5.2, th - 11, 1, "$lining")
    r.draw("front").draw()


COLOURS = {
    "rounded": {"shell": "#3d8bff", "rib": "#1f63d1", "wheel": "#5d6675", "metal": "#b8c4d2", "tag": "#ffd23f",
                "lining": "#fff3dc", "cloth": "#ff6b5e", "cloth_2": "#ffd23f", "cloth_3": "#5cc46a",
                "line": "#143468"},
    "simple": {"shell": "#3d8bff", "rib": "#2467cf", "wheel": "#5d6675", "metal": "#b8c4d2", "tag": "#ffd23f",
               "lining": "#fff3dc", "cloth": "#e8443a", "cloth_2": "#ffd23f", "cloth_3": "#5cc46a",
               "line": "#24559c"},
    "professional": {"shell": "#3a7cc4", "rib": "#2c64a3", "wheel": "#555a63", "metal": "#c4cad1", "tag": "#d9843a",
                     "lining": "#f8efdc", "cloth": "#c94a3f", "cloth_2": "#e2b843", "cloth_3": "#4e9a58",
                     "line": "#1b3f69"},
}
VARIANTS = {
    "rounded": {"red": {"shell": "#e8443a", "rib": "#b82a22", "line": "#5a1410"},
                "yellow": {"shell": "#ffd23f", "rib": "#e0a51c", "line": "#5a3a10", "tag": "#ff7a2e"}},
    "simple": {"red": {"shell": "#e8443a", "rib": "#bd2f27", "line": "#8f2720"},
               "yellow": {"shell": "#ffd23f", "rib": "#dea41f", "line": "#8a6414", "tag": "#ff9a2e"}},
    "professional": {"red": {"shell": "#c94a3f", "rib": "#a5372e", "line": "#571d18"},
                     "yellow": {"shell": "#e2b843", "rib": "#c0962a", "line": "#5c4711", "tag": "#c94a3f"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def poses(P):
    """Every state in both views: {state: {part: channels}}; absolute, so each one sets the same parts."""
    up = in_px(-P["up"])
    a = math.radians(TILT)
    drop = P["R"] * math.cos(a) - P["R"] - P["wx"] * math.sin(a)  # the front wheel stays on y 0
    still, tipped = {"rotate": 0, "y": 0}, {"rotate": TILT, "y": in_px(drop)}
    shut, wide = {"swap": "plain", "scale_x": 1}, {"swap": "inside", "scale_x": -SWING}
    out = {}
    for name, body, y, lid, tag in (("handle_down", still, 0, shut, 0), ("handle_up", still, up, shut, 0),
                                    ("rolling", tipped, up, shut, -TILT), ("open", still, 0, wide, 0)):
        out[name] = {"body": {**body, "swap": "plain"}, "handle": {"y": y, "swap": "plain"}, "lid": dict(lid),
                     "wheel_1": {"swap": "plain"},
                     "tag": {"rotate": tag, "swap": "plain"}}
        out[name + "@front"] = {"body": {**still, "swap": "front"}, "handle": {"y": y, "swap": "front"},
                                "lid": {"swap": "inside@front" if name == "open" else "front", "scale_x": 1},
                                "wheel_1": {"swap": "off@front" if name == "open" else "front"},
                                "tag": {"rotate": 0, "swap": "front"}}
    return out


def build(style: str) -> Rig:
    """One style of the luggage: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Luggage", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.view("front", {p: {"swap": "front"} for p in ("body", "wheel_1", "wheel_2", "handle", "lid", "tag")})
    for name, pose in poses(P).items():
        r.state(name, pose)
    for word, cols in VARIANTS[style].items():
        r.variant("colour", word, colours=cols)
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} hard-shell suitcase standing on its wheels, wide face on, a luggage tag on the handle; "
        "front view = its narrow end; states handle_down (rest), handle_up (telescopic handle out), rolling (tipped "
        "forward on its front wheel, handle out, to be pulled along by the handle) and open (the front half swung "
        "round on the left edge, folded clothes inside); colour variants red, yellow; drives on its wheels. "
        + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "luggage"),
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
        sheet.save(os.path.join(a.out, f"luggage-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
