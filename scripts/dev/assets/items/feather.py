#!/usr/bin/env python3
"""Feather in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole feather: vane + shaft, joint at its middle so fall / spin turn it about
  its centre) and grip (drawing-less, on the bare quill: where a hand holds it), the same in every style;
- ``PROPS``: proportions per style (length, vane half widths, quill share, shaft curl, splits);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the white / brown / red colour variants + how it is held.

    python scripts/dev/assets/items/feather.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/feather.py --style simple --save

One loose flight feather lying at a slant, tip up and right, the bare quill down and left (a long thin thing), the
shaft curling gently; the vane is narrow on the leading (upper-left) side and wide on the trailing (lower-right)
side with a split or two in its edge. Styles differ by shape language: rounded = one plump soft vane with a blunt
round tip, one wide soft split, a fat pale shaft and a pill quill, flat (no shade, no gloss); simple = cut-card
vane: straight-sided facets with small corners and two straight V splits, the lower-right half cut off by the
straight shaft in one hard shade; professional = real-ratio curved vane with three splits, a
tapered pale shaft, the lower-right half in a hard shade, thin barb creases and a gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, chord_split, even, fillet, ribbon  # noqa: E402

META = dict(id="feather", name="feather", emoji="1FAB6", group="animals_nature", subgroup="animal-bird",
            tags=["feather", "plume", "quill", "bird", "light", "soft", "tickle", "nature"], kind="prop",
            template="object_rigid", drawn="side", main="vane", tier=2,
            aliases=["plume", "bird feather", "quill feather"])
LENGTH_CM = 24.0

SKELETON = {"body": (None, 0), "grip": ("body", 1)}

PROPS = {
    "rounded": {"L": 196, "Wa": 22, "Wb": 34, "Q": 0.2, "p": 0.7, "bend": -9, "sw": 11, "rib": 6.0,
                "splits": [(1, 0.5, 0.6, 26)]},
    "simple": {"L": 200, "Wa": 20, "Wb": 31, "Q": 0.19, "sw": 9, "rib": 5.0,
               "splits": [(1, 0.42, 0.55, 13), (-1, 0.62, 0.5, 11)]},
    "professional": {"L": 204, "Wa": 17, "Wb": 27, "Q": 0.18, "p": 0.62, "bend": -8, "sw": 6.0, "rib": 3.0,
                     "splits": [(1, 0.36, 0.5, 9), (1, 0.66, 0.45, 8), (-1, 0.52, 0.55, 7)],
                     "barbs": [0.2, 0.28, 0.46, 0.56, 0.76, 0.84]},
}
LEAN = -42.0
GRIP_U = 0.08


def axes():
    a = math.radians(LEAN)
    return (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))


def to_xy(P, u, v):
    """Feather coords (u along the shaft from the quill end, v across, + = lower right) -> rig px; the middle sits
    on (0, 0) and the shaft curls by ``bend``."""
    d, n = axes()
    t = min(max(u / P["L"], 0.0), 1.0)
    v = v + P.get("bend", 0.0) * math.sin(math.pi * t)
    u = u - P["L"] * 0.5
    return (round(d[0] * u + n[0] * v, 2), round(d[1] * u + n[1] * v, 2))


def xy(P, pts):
    return [to_xy(P, u, v) for u, v in pts]


def joints(P):
    return {"body": (0.0, 0.0), "grip": to_xy(P, P["L"] * GRIP_U, 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def vane_w(P, t, side):
    """Vane half width at t (0 = vane base, 1 = tip) on one side: narrow at the base, widest past a third, a
    blunt rounded tip (the square root keeps it full near the end)."""
    W = P["Wa"] if side < 0 else P["Wb"]
    s = math.sin(math.pi * min(max(t, 0.0), 1.0) ** P.get("p", 0.7))
    return W * math.sqrt(max(s, 0.0))


def vane_uv(P, n=48, side=None):
    """The vane outline in (u, v): up the leading (-) side from the base to the tip, back down the trailing (+)
    side, each split cut in as a V running back towards the base (along the barbs)."""
    L, Q = P["L"], P["Q"]
    u0 = L * Q - 2
    span = L - u0

    def edge(sg):
        pts = []
        cuts = sorted((t, k, m) for s, t, k, m in P["splits"] if s == sg)
        for i in range(n + 1):
            t = i / n
            skip = False
            for tc, k, m in cuts:
                if abs(t - tc) * span < m * 0.5:
                    skip = True
            if not skip:
                pts.append((t, u0 + t * span, sg * vane_w(P, t, sg)))
            for tc, k, m in cuts:
                if (i - 1) / n < tc <= t:
                    lo, hi = tc - m * 0.5 / span, tc + m * 0.5 / span
                    root_t = tc - m * 0.2 / span
                    pts += [(lo, u0 + lo * span, sg * vane_w(P, lo, sg)),
                            (root_t, u0 + root_t * span, sg * vane_w(P, root_t, sg) * (1 - k)),
                            (hi, u0 + hi * span, sg * vane_w(P, hi, sg))]
        pts.sort(key=lambda q: q[0])
        return [(u, v) for _, u, v in pts]

    up, down = edge(-1), edge(1)
    return up + list(reversed(down[1:-1]))


def draw_rounded(r, J, P):
    part(r, J, "body")
    r.poly(even(xy(P, vane_uv(P, 56)), 3), "$vane", smooth=True)
    r.capsule(to_xy(P, P["L"] * P["Q"] + 8, 0), to_xy(P, 4, 0), P["sw"] / 2, P["sw"] / 2.4, fill="$shaft")
    rib = [to_xy(P, u, 0) for u in range(int(P["L"] * P["Q"]), int(P["L"] * 0.9), 4)]
    r.poly(ribbon(rib, P["rib"], P["rib"] * 0.5), "$shaft", stroke="none", smooth=True)
    part(r, J, "grip")


SIMPLE_SIDE = [(0.0, 0.35), (0.12, 0.8), (0.35, 1.0), (0.62, 0.92), (0.84, 0.66), (0.95, 0.34), (1.0, 0.0)]


def simple_w(P, t, side):
    W = P["Wa"] if side < 0 else P["Wb"]
    for (t0, w0), (t1, w1) in zip(SIMPLE_SIDE, SIMPLE_SIDE[1:]):
        if t0 <= t <= t1:
            return W * (w0 + (w1 - w0) * (t - t0) / (t1 - t0))
    return 0.0


def simple_vane(P):
    L, Q = P["L"], P["Q"]
    u0 = L * Q - 2
    span = L - u0

    def edge(sg):
        pts = [(t, u0 + t * span, sg * simple_w(P, t, sg)) for t, _ in SIMPLE_SIDE[:-1]]
        for s, tc, k, m in P["splits"]:
            if s != sg:
                continue
            lo, hi, rt = tc - m * 0.5 / span, tc + m * 0.5 / span, tc - m * 0.2 / span
            pts = [q for q in pts if not lo - 0.02 < q[0] < hi + 0.02]
            pts += [(lo, u0 + lo * span, sg * simple_w(P, lo, sg)),
                    (rt, u0 + rt * span, sg * simple_w(P, rt, sg) * (1 - k)),
                    (hi, u0 + hi * span, sg * simple_w(P, hi, sg))]
        pts.sort(key=lambda q: q[0])
        return [(u, v) for _, u, v in pts]

    up, down = edge(-1), edge(1)
    tip = (L, 0.0)
    return up + [tip] + list(reversed(down))


def draw_simple(r, J, P):
    part(r, J, "body")
    uv = simple_vane(P)
    rad = [2.0] * len(uv)
    tip = uv.index((P["L"], 0.0))
    rad[tip] = 3.0
    pts = fillet(xy(P, uv), rad, n=3)
    r.poly(pts, "$vane")
    sw = P["sw"] / 2
    qu = P["L"] * P["Q"] + 6
    r.poly(xy(P, [(qu, -sw), (2, -sw * 0.6), (0, 0), (2, sw * 0.6), (qu, sw)]), "$shaft")
    lit, dark = chord_split(pts, to_xy(P, P["L"] * P["Q"] - 10, 0), to_xy(P, P["L"] + 10, 0), least=6)
    if dark:
        r.poly(dark, "$vane.shade", stroke="none")
    w = P["rib"] / 2
    r.poly(xy(P, [(qu - 4, -w), (P["L"] * 0.88, -w * 0.4), (P["L"] * 0.88, w * 0.4), (qu - 4, w)]), "$shaft",
           stroke="none")
    part(r, J, "grip")


def draw_professional(r, J, P):
    part(r, J, "body")
    L, Q = P["L"], P["Q"]
    uv = vane_uv(P, 80)
    u0 = L * Q
    lead = [q for q in uv if q[1] <= 0]
    trail = [q for q in uv if q[1] > 0]
    r.poly(xy(P, lead + trail), "$vane")
    edge = [(u, v * 0.88) for u, v in reversed(trail) if u0 < u < L * 0.98]
    r.poly(xy(P, [(u0 + 2, 1.0)] + edge + [(L * 0.97, 0.6)] +
              [(u, 1.0) for u, _ in reversed(edge[2:-2])]), "$vane.shade", stroke="none")
    for t in P["barbs"]:
        u = u0 + t * (L - u0)
        for sg in (-1, 1):
            h = vane_w(P, t, sg) * 0.8
            fill = "$vane.shade" if sg < 0 else "$vane.light"
            r.poly(ribbon(xy(P, [(u, sg * 2.5), (u + h * 0.5, sg * h * 0.55), (u + h * 0.9, sg * h)]), 1.6, 0.6),
                   fill, stroke="none")
    r.poly(ribbon([to_xy(P, u, 0) for u in (u0 + 10, u0 * 0.6, u0 * 0.25, 1.0)], P["sw"], P["sw"] * 0.7),
           "$shaft")
    rib = [to_xy(P, u, 0) for u in range(int(u0 + 6), int(L * 0.94), 4)]
    r.poly(ribbon(rib, P["rib"], P["rib"] * 0.35), "$shaft", stroke="none")
    g = to_xy(P, L * 0.5, -P["Wa"] * 0.5)
    r.ellipse(g[0], g[1], L * 0.07, 1.8, "#ffffff", rotate=LEAN - 2, stroke="none")
    part(r, J, "grip")


COLOURS = {
    "rounded": {"vane": "#3d8bff", "shaft": "#fff3dc", "line": "#143468"},
    "simple": {"vane": "#3d8bff", "shaft": "#fff3dc", "line": "#26569e"},
    "professional": {"vane": "#3a7cc4", "shaft": "#f8efdc", "line": "#17324e"},
}
VARIANTS = {
    "white": {
        "rounded": {"vane": "#f5f5f2", "shaft": "#d9dde3", "line": "#4a4f5a"},
        "simple": {"vane": "#f2f2ee", "shaft": "#cdd2d8", "line": "#6a707a"},
        "professional": {"vane": "#eef0f2", "shaft": "#c4cad1", "line": "#5a6068"},
    },
    "brown": {
        "rounded": {"vane": "#c98a4b", "shaft": "#fff3dc", "line": "#4a2a10"},
        "simple": {"vane": "#c98a4b", "shaft": "#fff3dc", "line": "#6a4018"},
        "professional": {"vane": "#975f3c", "shaft": "#f8efdc", "line": "#3c2618"},
    },
    "red": {
        "rounded": {"vane": "#e8443a", "shaft": "#fff3dc", "line": "#5a1410"},
        "simple": {"vane": "#e8443a", "shaft": "#fff3dc", "line": "#8a2218"},
        "professional": {"vane": "#c94a3f", "shaft": "#f8efdc", "line": "#501d19"},
    },
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a plump soft vane with a blunt round tip, one wide split and a fat pale shaft, flat",
        "simple": "a straight-sided faceted vane with two V splits, the lower-right half in one hard chord shade",
        "professional": "a real-ratio curved vane with three splits, thin barb creases, hard half "
                        "shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Feather", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = LENGTH_CM / P["L"]
    r.asset(style=style, size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 0.5}, **META)
    for name, by_style in VARIANTS.items():
        r.variant("colour", name, colours=by_style[style])
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} loose bird feather lying at a slant, tip up and right, bare "
                             f"quill down and left: {LOOK[style]}; blue by default, colour variants white, brown, "
                             "red; flutters down and settles by default. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "feather"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"feather-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
