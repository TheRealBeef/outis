#!/usr/bin/env python3
"""Purse (a clasp coin purse) in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the soft pouch, on y 0, front face to the viewer) + frame_back (the far half of the
  metal frame with the lining inside it) + clasp_back (its ball) + coins (inside, hidden while shut) + frame (the
  near half of the frame with the cloth it holds, on the hinge line between the two rivets) + clasp (its ball) +
  rivets (the two hinge pins, still) + grip (drawing-less, at the top of the frame: where a hand holds it);
- ``PROPS``: proportions per style (pouch and frame half widths, hinge height, frame rise, band and ball sizes);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (closed, open).

    python scripts/dev/assets/items/purse.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/purse.py --style simple --save

States: ``closed`` (the rest drawing); ``open`` = the near half of the frame tips towards the viewer (scale_y about
the hinge line, its ball comes down with it) and shows the lining and the coins. Rig coords: y down, ground at y 0,
x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even, in_px, spline  # noqa: E402

META = dict(id="purse", name="purse", emoji="1F45B", group="objects", subgroup="clothing",
            tags=["purse", "coin purse", "wallet", "change purse", "money", "coins", "accessory", "wearable", "carry"],
            kind="object", template="object_rigid", size_cm={"h": 10.5, "w": 11.5}, drawn="side", main="pouch",
            tier=2, aliases=["coin purse", "change purse", "clasp purse"])

SKELETON = {"body": (None, 0, "body"), "frame_back": ("body", -3, None), "clasp_back": ("frame_back", -2, None),
            "coins": ("body", -1, None), "frame": ("body", 2, None), "clasp": ("frame", 4, None),
            "rivets": ("body", 3, None),
            "grip": ("frame_back", -3, None)}

# B pouch half width, W frame half width, H hinge height, A frame rise, t band width, k ball radius, gap ball offset
PROPS = {
    "rounded": {"B": 80, "W": 58, "H": 76, "A": 48, "t": 12, "k": 11, "gap": 10},
    "simple": {"B": 77, "W": 57, "H": 78, "A": 46, "t": 10, "k": 9.5, "gap": 9},
    "professional": {"B": 76, "W": 58, "H": 80, "A": 44, "t": 6.5, "k": 7.5, "gap": 7},
}
OPEN = 0.32


def joints(P):
    H, A, k, g = P["H"], P["A"], P["k"], P["gap"]
    return {"body": (0.0, -H * 0.5), "frame_back": (0.0, -H), "clasp_back": (-g, -H - A - k * 0.6),
            "coins": (0.0, -H), "frame": (0.0, -H), "rivets": (0.0, -H), "clasp": (g, -H - A - k * 0.6),
            "grip": (0.0, -H - A)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(right):
    """A closed outline from its right half (top centre -> bottom centre), mirrored to the left."""
    return [list(p) for p in right] + [[-x, y] for x, y in reversed(right) if abs(x) > 0.01]


def arch(P, inset=0.0, foot=0.0, power=2.6, n=28):
    """The frame's arch (a superellipse half: flat top, round shoulders), left foot -> right foot, ``inset`` px in;
    ``foot`` px of straight leg below the hinge line."""
    w, a, H = P["W"] - inset, P["A"] - inset, P["H"]
    out = [[-w, -H + foot]] if foot else []
    for j in range(n + 1):
        t = math.pi * (1 - j / n)
        c, s = math.cos(t), math.sin(t)
        out.append([round(math.copysign(abs(c) ** (2 / power), c) * w, 2), round(-H - abs(s) ** (2 / power) * a, 2)])
    return out + ([[w, -H + foot]] if foot else [])


def arch_simple(P, inset=0.0, foot=0.0):
    """The faceted arch: straight legs leaning in, cut shoulders, a flat top."""
    w, a, H = P["W"] - inset, P["A"] - inset, P["H"]
    half = [[w, -H], [w * 0.93, -H - a * 0.62], [w * 0.66, -H - a]]
    if foot:
        half.insert(0, [w, -H + foot])
    return [[-x, y] for x, y in half] + half[::-1]


def draw_rounded(r, J, P):
    B, W, H, A, t, k = (P[x] for x in ("B", "W", "H", "A", "t", "k"))
    lip = A * OPEN * 0.7
    part(r, J, "body")
    pouch = even(spline(mirror([[0, -H - lip], [W * 0.6, -H - lip * 0.8], [W, -H + 2], [B * 0.96, -H * 0.7],
                                [B, -H * 0.4], [B * 0.8, -H * 0.1], [B * 0.45, -0.6], [0, 0]]), per=8), 4)
    r.poly(pouch, "$pouch", smooth=True)
    r.poly(crescent(0, -H * 0.46, B - 9, H * 0.46 - 6, -10, 105, 13, 30), "$pouch.shade", stroke="none")
    part(r, J, "frame_back")
    r.poly(even(arch(P, foot=6), 4), "$gold", smooth=True)
    r.poly(arch(P, inset=t, foot=6), "$lining", stroke="none")
    part(r, J, "clasp_back")
    r.circle(*J["clasp_back"], k, "$gold")
    r.circle(*J["clasp_back"], k - 0.5, "$gold.shade", stroke="none")
    r.ellipse(0, -H - A + 1, 4, 4, "$gold", stroke="none")
    part(r, J, "coins")
    for x, y, c in ((-20, -H - 17, 15), (19, -H - 16, 15), (0, -H - 20, 15)):
        r.circle(x, y, c, "$coin.shade", stroke="none")
        r.circle(x, y, c - 3.5, "$coin", stroke="none")
    part(r, J, "frame")
    r.poly(even(arch(P, foot=6), 4), "$gold", smooth=True)
    r.poly(arch(P, inset=t, foot=8), "$pouch", stroke="none")
    part(r, J, "rivets")
    for s in (-1, 1):
        r.circle(s * (W - t / 2), -H + 5, t * 0.62, "$gold", stroke="none")
    part(r, J, "clasp")
    r.circle(*J["clasp"], k, "$gold")
    part(r, J, "grip")


def draw_simple(r, J, P):
    B, W, H, A, t, k = (P[x] for x in ("B", "W", "H", "A", "t", "k"))
    lip = A * OPEN * 0.7
    part(r, J, "body")
    pouch = mirror([[W * 0.6, -H - lip], [W, -H], [B * 0.95, -H * 0.66], [B, -H * 0.34], [B * 0.76, -5], [B * 0.68, 0]])
    r.poly(pouch, "$pouch")
    _, dark = chord_split(pouch, (B * 0.02, 0), (B, -H * 0.62), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$pouch.shade", stroke="none")
    part(r, J, "frame_back")
    r.poly(arch_simple(P, foot=5), "$gold")
    r.poly(arch_simple(P, inset=t, foot=5), "$lining", stroke="none")

    def ball(cx, cy, c, fill, **kw):
        r.poly([[round(cx + c * math.cos(math.radians(22.5 + 45 * j)), 2),
                 round(cy + c * math.sin(math.radians(22.5 + 45 * j)), 2)] for j in range(8)], fill, **kw)
    part(r, J, "clasp_back")
    ball(*J["clasp_back"], k, "$gold")
    ball(*J["clasp_back"], k - 0.5, "$gold.shade", stroke="none")
    part(r, J, "coins")
    for x, y, c in ((-20, -H - 16, 15), (19, -H - 15, 15), (0, -H - 19, 15)):
        ball(x, y, c, "$coin.shade", stroke="none")
        ball(x, y, c - 3.5, "$coin", stroke="none")
    part(r, J, "frame")
    r.poly(arch_simple(P, foot=5), "$gold")
    r.poly(arch_simple(P, inset=t, foot=6), "$pouch", stroke="none")
    part(r, J, "rivets")
    for s in (-1, 1):
        x, e = s * (W - t / 2), t * 0.6
        r.poly([[x - e, -H + 5 - e], [x + e, -H + 5 - e], [x + e, -H + 5 + e], [x - e, -H + 5 + e]], "$gold",
               stroke="none")
    part(r, J, "clasp")
    ball(*J["clasp"], k, "$gold")
    part(r, J, "grip")


def draw_professional(r, J, P):
    B, W, H, A, t, k = (P[x] for x in ("B", "W", "H", "A", "t", "k"))
    lip = A * OPEN * 0.7
    part(r, J, "body")
    pouch = even(spline(mirror([[0, -H - lip], [W * 0.6, -H - lip * 0.8], [W - 1, -H + 1], [B * 0.93, -H * 0.76],
                                [B, -H * 0.46], [B * 0.88, -H * 0.17], [B * 0.6, -1.5], [B * 0.3, 0], [0, 0]]),
                        per=8), 3)
    r.poly(pouch, "$pouch", smooth=True)
    r.poly(crescent(0, -H * 0.48, B - 2.5, H * 0.48 - 2, -8, 112, 11), "$pouch.shade", stroke="none")
    # gathers: the cloth pulled into the frame
    for x, lean, drop in ((-40, -9, 25), (-20, -4, 32), (0, 0, 27), (20, 4, 33), (40, 9, 25)):
        r.poly([[x - 2.2, -H + 3], [x + 2.2, -H + 3], [x + lean + 0.4, -H + drop]], "$pouch.shade", stroke="none")
    r.poly(even(spline([[-B * 0.86, -H * 0.42], [-B * 0.8, -H * 0.64], [-B * 0.69, -H * 0.76], [-B * 0.72, -H * 0.6],
                        [-B * 0.79, -H * 0.4]], per=6), 2), "$pouch.light",
           smooth=True, stroke="none")
    part(r, J, "frame_back")
    r.poly(arch(P, foot=3, power=3.0), "$gold")
    r.poly(arch(P, inset=t, foot=3, power=3.0), "$lining", stroke="none")
    part(r, J, "clasp_back")
    x, y = J["clasp_back"]
    r.circle(x, y, k, "$gold")
    r.ellipse(x - 2.2, y - 2.6, 2.6, 1.4, "$gold.light", stroke="none", rotate=-35)
    part(r, J, "coins")
    for x, y, c in ((-21, -H - 15, 14), (20, -H - 14, 14), (0, -H - 19, 14)):
        r.circle(x, y, c, "$coin")
        r.ring(x, y, c - 2.5, c - 4, "$coin.shade", stroke="none")
    part(r, J, "frame")
    r.poly(arch(P, foot=3, power=3.0), "$gold")
    r.poly(arch(P, inset=t, foot=5, power=3.0), "$pouch", stroke="none")
    inner = arch(P, inset=1.6, power=3.0)
    r.poly(inner[5:13] + arch(P, inset=3.4, power=3.0)[5:13][::-1], "$gold.light", stroke="none")
    part(r, J, "rivets")
    for s in (-1, 1):
        r.circle(s * (W - t / 2), -H, 4.6, "$gold")
    part(r, J, "clasp")
    x, y = J["clasp"]
    r.circle(x, y, k, "$gold")
    r.ellipse(x - 2.2, y - 2.6, 2.6, 1.4, "$gold.light", stroke="none", rotate=-35)
    part(r, J, "grip")


COLOURS = {
    "rounded": {"pouch": "#e8443a", "gold": "#ffd23f", "coin": "#c9d3de", "lining": "#7a1c18", "line": "#5a1410"},
    "simple": {"pouch": "#e8443a", "gold": "#ffd23f", "coin": "#c9d3de", "lining": "#7d2620", "line": "#8f2a22"},
    "professional": {"pouch": "#c94a3f", "gold": "#e2b843", "coin": "#c4cad1", "lining": "#64231e",
                     "line": "#521c18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the purse: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Purse", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("closed", {"frame": {"scale_y": 1}, "clasp": {"y": in_px(0)}})
    r.state("open", {"frame": {"scale_y": OPEN}, "clasp": {"y": in_px(round(P["A"] * (1 - OPEN), 1))}})
    r.wear("hand_r", "centre", fit="held", spot=J["grip"])
    r.data["description"] = (
        f"{style.capitalize()} red coin purse, front face on: a soft round pouch gathered into a gold metal frame "
        "with a two-ball clasp on top; states closed and open (the near half of the frame tips forward, the dark "
        "lining and silver coins show). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "purse"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    bad = 0
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"purse-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
