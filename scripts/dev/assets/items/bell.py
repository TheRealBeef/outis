#!/usr/bin/env python3
""""bell" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the dome, lip band and top loop) + clapper (std prop: the ball under the lip, pivot
  high inside the dome, behind it: the shake clip swings it) + slash (state muted: the red bar across) +
  piece_1 / piece_2 (ring lines left / right, drawn only in the "ringing" state), the same in every style;
- ``PROPS``: proportions per style (dome profile, lip band, loop, clapper, ring lines, slash);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded one soft hull with the lip laid on and a soft
  shade band, simple faceted dome + straight lip card with chord shades, professional real-ratio contour with an
  edged lip, a hard shade band and a gloss streak);
- ``build(style)``: skeleton + drawing + metadata + the side view + states (quiet = rest, ringing = ring lines +
  the clapper swung, muted = the slash, the "bell with slash" emoji) + how a hand holds it (by the loop).

    python scripts/dev/assets/items/bell.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/bell.py --style simple --save

Drawn side. Rig coords: y down, ground at y 0 (the clapper ball's bottom), x 0 under the centre; light from the
top left. Default motion shake (items row): the bell rattles and the clapper swings.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, shade_split, soft, spline, thick  # noqa: E402

BELL_CM = 14
META = dict(id="bell", name="bell", emoji="1F514", group="objects", subgroup="sound",
            tags=["bell", "ring", "ringing", "chime", "notification", "alert", "sound", "handbell", "mute"],
            kind="object", template="object_rigid", drawn="side", main="bell", tier=1,
            aliases=["handbell", "notification bell", "bell with slash", "muted bell"])

SKELETON = {"body": (None, 0, "body"), "clapper": ("body", -1, "prop"), "slash": ("body", 6, None),
            "piece_1": ("body", 4, None), "piece_2": ("body", 4, None)}

PROPS = {
    "rounded": {"prof": [(0, -130), (22, -127), (37, -115), (43, -96), (47, -72), (54, -50), (62, -36), (70, -28)],
                "LW": 72, "LT": -32, "LB": -10, "LO": -141, "lr": 16, "li": 7.5, "CB": 13, "CP": -52,
                "AR": 90, "AS": 17, "AW": 8, "SW": 14},
    "simple": {"prof": [(0, -130), (20, -129), (34, -121), (41, -106), (45, -80), (50, -56), (58, -40), (68, -31)],
               "LW": 72, "LT": -33, "LB": -10, "LO": -141, "lr": 14, "li": 7, "CB": 12, "CP": -52,
               "AR": 88, "AS": 15, "AW": 7, "SW": 11},
    "professional": {"prof": [(0, -128), (20, -126), (33, -117), (39, -100), (43, -78), (49, -56), (57, -41),
                              (63, -33)],
                     "LW": 70, "LT": -30, "LB": -11, "LO": -137, "lr": 11, "li": 6.5, "CB": 11, "CP": -50,
                     "AR": 86, "AS": 12, "AW": 4, "SW": 7},
}
CENTRE_Y = -72


def joints(P):
    return {"body": (0.0, CENTRE_Y), "clapper": (0.0, P["CP"]), "slash": (0.0, CENTRE_Y),
            "piece_1": (-P["AR"], CENTRE_Y + 8), "piece_2": (P["AR"], CENTRE_Y + 8)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(right):
    """A closed outline from the right half (top -> bottom), the left half mirrored back up."""
    return [list(p) for p in right] + [[-x, y] for x, y in reversed(right) if x > 0]


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def side_band(right, depth, inset, y0, y1):
    pts = [(x - inset, y) for x, y in spline(right, per=8, closed=False) if y0 <= y <= y1]
    inner = []
    n = len(pts) - 1
    for i, (x, y) in enumerate(pts):
        inner.append((x - depth * math.sin(math.pi * i / n), y))
    return [list(p) for p in pts] + [list(p) for p in reversed(inner[1:-1])]


def ring_line(P, k, side, n=7):
    """Ring line k (0, 1) on side -1 (left) / 1 (right): a short arc about the dome centre."""
    rad = P["AR"] + k * P["AS"]
    a0, a1 = -24 + 4 * k, 24 - 4 * k
    cy = CENTRE_Y + 8
    return [(side * rad * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
             cy + rad * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1)))) for i in range(n)]


def rings(r, J, P, one):
    """piece_1 (left) / piece_2 (right): two ring lines each, drawn only in drawing "wave"."""
    for pid, side in (("piece_1", -1), ("piece_2", 1)):
        part(r, J, pid)
        r.draw("wave")
        for k in (0, 1):
            one(ring_line(P, k, side))
        r.draw()


def slash_line(P):
    return (-P["LW"] + 6, P["LO"] + 2), (P["LW"] - 4, P["LB"] + 2)


def draw_rounded(r, J, P):
    part(r, J, "clapper")
    r.capsule([0, P["CP"]], [0, -P["CB"]], 6, fill="$clapper")
    r.circle(0, -P["CB"], P["CB"], "$clapper")
    part(r, J, "body")
    right = P["prof"] + [(P["LW"], P["LT"] + 6), (P["LW"], P["LB"] + 4), (P["LW"] - 6, P["LB"])]
    hull = soft(mirror(right), 6, count=44)
    r.poly(hull, "$bell", smooth=True)
    r.ring(0, P["LO"], P["lr"], P["li"], "$bell")
    lip = clip(hull, box(-P["LW"] - 4, P["LT"], P["LW"] + 4, P["LB"] + 1))
    if lip:
        r.poly(lip, "$lip", stroke="none")
    r.poly(side_band(P["prof"], 13, 6, -112, P["LT"] - 2), "$bell.shade", smooth=True, stroke="none")
    part(r, J, "slash")
    r.draw("slash")
    a, b = slash_line(P)
    r.capsule(list(a), list(b), P["SW"] / 2, fill="$slash")
    r.draw()
    rings(r, J, P, lambda pts: r.poly(thick(pts, P["AW"]), "$sound"))


def chorded(r, pts, fill, a, b, stroke=True):
    r.poly(pts, fill) if stroke else r.poly(pts, fill, stroke="none")
    _, dark = shade_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, fill + ".shade", stroke="none")


def facets(cx, cy, rad, n, rot=0.0):
    return [[cx + rad * math.cos(math.radians(rot + 360 * i / n)), cy + rad * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def draw_simple(r, J, P):
    part(r, J, "clapper")
    r.poly(box(-4, P["CP"], 4, -P["CB"]), "$clapper")
    r.poly(facets(0, -P["CB"], P["CB"], 8, 22.5), "$clapper")
    part(r, J, "body")
    dome = mirror(P["prof"] + [(P["LW"] - 4, P["LT"] + 4)])
    chorded(r, dome, "$bell", (16, -136), (66, -20))
    lo, lr, li = P["LO"], P["lr"], P["li"]
    r.rect(-lr, lo - lr, 2 * lr, 2 * lr + 6, "$bell", r=3, holes=[box(-li, lo - li, li, lo + li)])
    lip = [[-P["LW"], P["LT"]], [P["LW"], P["LT"]], [P["LW"], P["LB"]], [-P["LW"], P["LB"]]]
    chorded(r, lip, "$lip", (20, P["LB"] + 2), (P["LW"] + 4, P["LT"] - 4))
    part(r, J, "slash")
    r.draw("slash")
    a, b = slash_line(P)
    r.poly(thick([a, b], P["SW"], join="mitre", cap="butt"), "$slash")
    r.draw()
    rings(r, J, P, lambda pts: r.poly(thick(pts[::3], P["AW"], join="mitre", cap="butt"), "$sound"))


def draw_professional(r, J, P):
    part(r, J, "clapper")
    r.capsule([0, P["CP"]], [0, -P["CB"]], 3, fill="$clapper")
    r.circle(0, -P["CB"], P["CB"], "$clapper")
    r.poly(side_band([(P["CB"] * math.cos(math.radians(a)), -P["CB"] + P["CB"] * math.sin(math.radians(a)))
                      for a in range(-80, 81, 20)], 4, 1.5, -P["CB"] * 2, 0), "$clapper.shade", stroke="none")
    part(r, J, "body")
    r.ring(0, P["LO"], P["lr"], P["li"], "$bell")
    half = spline(P["prof"] + [(P["LW"] - 8, P["LT"] + 6)], per=6, closed=False)
    dome = [list(p) for p in half] + [[-x, y] for x, y in reversed(half) if x > 0]
    r.poly(dome, "$bell")
    r.poly(side_band(P["prof"], 10, 1.5, -116, P["LT"]), "$bell.shade", stroke="none")
    r.poly(soft([[-30, -112], [-22, -121], [-27, -104], [-35, -80], [-38, -78]], 2, count=16), "$bell.light",
           stroke="none")
    r.rrect(-P["LW"], P["LT"], 2 * P["LW"], P["LB"] - P["LT"], 4, "$lip")
    r.poly(box(-P["LW"] + 6, P["LB"] - 5, P["LW"] - 6, P["LB"] - 1.5), "$lip.shade", stroke="none")
    part(r, J, "slash")
    r.draw("slash")
    a, b = slash_line(P)
    r.poly(thick([a, b], P["SW"]), "$slash")
    r.draw()
    rings(r, J, P, lambda pts: r.poly(thick(pts, P["AW"]), "$sound"))


COLOURS = {
    "rounded": {"bell": "#ffd23f", "lip": "#f0b040", "clapper": "#c98a4b", "sound": "#fff3dc", "slash": "#e8443a",
                "line": "#5a3a10"},
    "simple": {"bell": "#ffd23f", "lip": "#f0b040", "clapper": "#c98a4b", "sound": "#fff3dc", "slash": "#e8443a",
               "line": "#8a6418"},
    "professional": {"bell": "#e2b843", "lip": "#c9962f", "clapper": "#975f3c", "sound": "#f8efdc",
                     "slash": "#c94a3f", "line": "#5a4719"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the bell: the shared skeleton and metadata, that style's drawing, the view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bell", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    k = BELL_CM / (-(P["LO"] - P["lr"]))
    meta = dict(META)
    meta["size_cm"] = {"h": BELL_CM, "w": round(2 * P["LW"] * k, 1), "d": round(2 * P["LW"] * k, 1)}
    r.asset(style=style, **meta)
    r.view("side", {})
    off = {"piece_1": {"swap": "plain"}, "piece_2": {"swap": "plain"}}
    on = {"piece_1": {"swap": "wave"}, "piece_2": {"swap": "wave"}}
    r.state("quiet", {"clapper": {"rotate": 0}, "slash": {"swap": "plain"}, **off})
    r.state("ringing", {"clapper": {"rotate": 14}, "slash": {"swap": "plain"}, **on})
    r.state("muted", {"clapper": {"rotate": 0}, "slash": {"swap": "slash"}, **off})
    r.wear("hand_r", "centre", fit="held", spot=(0.0, P["LO"]))
    r.data["description"] = (
        f"{style.capitalize()} golden bell seen from the side: a rounded dome flaring to a darker gold lip band, a "
        "loop on top and a bronze clapper ball peeking under the lip (part clapper, pivot high inside the dome: the "
        "default shake motion rattles the bell and swings it). States quiet (rest), ringing (ring lines either side "
        "and the clapper swung) and muted (a red slash across: the bell-with-slash notification sign). "
        + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "bell"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bell-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
