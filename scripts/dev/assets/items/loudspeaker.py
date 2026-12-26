#!/usr/bin/env python3
""""loudspeaker" (a public-address horn speaker) in every style (rounded, simple, professional) from one shared
structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the base plate + post) + horn (the flared horn, its driver can and the U-bracket clamp;
  pivots on the bracket bolt, so a state aims it up) + piece_1-3 (sound arcs out of the bell, drawn only in the
  "on" / "aimed" states: ``ripple`` bobs them in turn), the same in every style;
- ``PROPS``: proportions per style (horn length / flare, driver, bracket, post, base, arcs);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded one soft toy hull with a round bell, simple
  straight-sided faceted horn with chord shades, professional real-ratio horn with a phase plug and a gloss);
- ``build(style)``: skeleton + drawing + metadata + the side view + states (off, on = sound arcs, aimed = horn
  tilted up on its bolt, sounding).

    python scripts/dev/assets/items/loudspeaker.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/loudspeaker.py --style simple --save

Drawn side (bell to the right). Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
Not the hand-held megaphone (its own item): this one stands / mounts on a post.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, crescent, even, fillet, shade_split, thick  # noqa: E402

HORN_CM = 46
META = dict(id="loudspeaker", name="loudspeaker", emoji="1F4E2", group="objects", subgroup="sound",
            tags=["loudspeaker", "speaker", "public address", "pa", "horn", "announcement", "sound", "loud",
                  "broadcast", "alert"],
            kind="object", template="object_rigid", drawn="side", main="horn", tier=1,
            aliases=["public address loudspeaker", "pa speaker", "horn speaker", "tannoy"])

SKELETON = {"body": (None, 0, "body"), "horn": ("body", 1, None),
            "piece_1": ("horn", 3, None), "piece_2": ("horn", 3, None), "piece_3": ("horn", 3, None)}

PROPS = {
    "rounded": {"AY": -108, "x0": -40, "x1": 78, "h0": 15, "h1": 54, "fl": 2.0, "rim": 13, "DL": 44, "DH": 27,
                "BX": 0.12, "BD": 44, "pw": 8, "BW": 40, "BH": 13, "arc_w": 9, "arc_r": 26, "arc_s": 24,
                "arc_a": 34},
    "simple": {"AY": -106, "x0": -40, "x1": 80, "h0": 14, "h1": 52, "fl": 1.8, "rim": 9, "DL": 44, "DH": 25,
               "BX": 0.12, "BD": 42, "pw": 7, "BW": 40, "BH": 11, "arc_w": 8, "arc_r": 22, "arc_s": 22, "arc_a": 36},
    "professional": {"AY": -104, "x0": -38, "x1": 82, "h0": 11, "h1": 50, "fl": 2.4, "rim": 7, "DL": 42, "DH": 22,
                     "BX": 0.12, "BD": 40, "pw": 4.5, "BW": 34, "BH": 7, "arc_w": 4.5, "arc_r": 18, "arc_s": 17,
                     "arc_a": 36},
}


def half(P, t):
    """Horn half height at t (0 throat .. 1 bell): an exponential-ish flare."""
    return P["h0"] + (P["h1"] - P["h0"]) * t ** P["fl"]


def horn_outline(P, n=12, lip=0.0):
    """The horn's outline (top edge throat -> bell, bottom edge back), the bell end at x1 (+ lip)."""
    top, bot = [], []
    for i in range(n + 1):
        t = i / n
        x = P["x0"] + (P["x1"] - P["x0"]) * t
        hh = half(P, t) + (lip if i == n else 0.0)
        top.append([x, P["AY"] - hh])
        bot.append([x, P["AY"] + hh])
    return [[P["x0"] - 4, P["AY"] - P["h0"]]] + top + list(reversed(bot)) + [[P["x0"] - 4, P["AY"] + P["h0"]]]


def bolt(P):
    return (P["x0"] + (P["x1"] - P["x0"]) * P["BX"], P["AY"] + P["BD"])


def driver_box(P):
    return P["x0"] - P["DL"], P["AY"] - P["DH"], P["x0"] + 6, P["AY"] + P["DH"]


def bracket_line(P):
    """The U-bracket's centre line: from the clamp band round the throat down to the bolt."""
    bx, by = bolt(P)
    cx = bx
    top = P["AY"] + half(P, P["BX"]) - 2
    return [[cx - 13, top], [cx - 13, by - 6], [cx - 6, by], [cx + 6, by], [cx + 13, by - 6], [cx + 13, top]]


def arc_line(P, k, n=9):
    """Sound arc k (1-3): an arc opening to the left (bulging right), right of the bell."""
    cx, cy = P["x1"], P["AY"]
    rad = P["arc_r"] + P["rim"] + (k - 1) * P["arc_s"]
    a = P["arc_a"] * (1 + 0.1 * (k - 1))
    return [(cx + rad * math.cos(math.radians(-a + 2 * a * i / (n - 1))),
             cy + rad * math.sin(math.radians(-a + 2 * a * i / (n - 1)))) for i in range(n)]


def joints(P):
    bx, by = bolt(P)
    j = {"body": (bx, by / 2), "horn": (bx, by)}
    for k in (1, 2, 3):
        j[f"piece_{k}"] = (P["x1"] + P["arc_r"] + P["rim"] + (k - 1) * P["arc_s"], P["AY"])
    return j


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def facets(cx, cy, rx, ry, n, rot=0.0):
    return [[cx + rx * math.cos(math.radians(rot + 360 * i / n)), cy + ry * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def arcs(r, J, P, one):
    """The three sound arcs, each its own part (ripple bobs them in turn), drawn only in drawing "wave"."""
    for k in (1, 2, 3):
        part(r, J, f"piece_{k}")
        r.draw("wave")
        one(arc_line(P, k))
        r.draw()


def draw_rounded(r, J, P):
    bx, by = bolt(P)
    part(r, J, "body")
    r.rrect(bx - P["BW"], -P["BH"], 2 * P["BW"], P["BH"], P["BH"] / 2, "$metal")
    r.capsule([bx, -P["BH"] + 4], [bx, by + 2], P["pw"], P["pw"], fill="$metal")
    part(r, J, "horn")
    top = P["AY"] + half(P, P["BX"]) - 4
    r.poly(even(fillet([[bx - 16, top], [bx + 16, top], [bx + 9, by + 4], [bx - 9, by + 4]], 6), 3), "$metal",
           smooth=True)
    r.circle(bx, by, 9, "$metal")
    dx0, dy0, dx1, dy1 = driver_box(P)
    r.rrect(dx0, dy0, dx1 - dx0, dy1 - dy0, P["DH"] * 0.8, "$driver")
    r.poly(even(fillet(horn_outline(P, 10), 6), 3), "$horn", smooth=True)
    t0 = P["BX"]
    r.poly(even(fillet(box(bx - 15, P["AY"] - half(P, t0) - 2, bx + 15, P["AY"] + half(P, t0) + 2), 6), 3),
           "$metal", smooth=True, stroke="none")
    sh = [[P["x0"] + 20, P["AY"] + half(P, 0.17) - 1]]
    for i in range(3, 11):
        t = i / 10
        sh.append([P["x0"] + (P["x1"] - P["x0"]) * t, P["AY"] + half(P, t) - 3])
    for i in range(10, 2, -1):
        t = i / 10
        sh.append([P["x0"] + (P["x1"] - P["x0"]) * t - 2, P["AY"] + half(P, t) * 0.55])
    r.poly(sh, "$horn.shade", smooth=True, stroke="none")
    r.ellipse(P["x1"], P["AY"], P["rim"], P["h1"] + 5, "$horn")
    r.ellipse(P["x1"] + 1, P["AY"], P["rim"] * 0.55, P["h1"] * 0.78, "$throat", stroke="none")
    arcs(r, J, P, lambda pts: r.poly(even(thick(pts, P["arc_w"]), 3), "$sound", smooth=True))


def chorded(r, pts, fill, a, b):
    """A stroked fill with its lower-right chord piece in the fill's shade tone."""
    r.poly(pts, fill)
    _, dark = shade_split(pts, a, b, least=5)
    if dark:
        r.poly(dark, fill + ".shade", stroke="none")


def draw_simple(r, J, P):
    bx, by = bolt(P)
    part(r, J, "body")
    r.poly(fillet(box(bx - P["BW"], -P["BH"], bx + P["BW"], 0), 3, 2), "$metal")
    r.poly(box(bx - P["pw"], -P["BH"] + 2, bx + P["pw"], by + 2), "$metal")
    part(r, J, "horn")
    r.poly(thick(bracket_line(P), 8, join="mitre", cap="butt"), "$metal")
    r.poly(facets(bx, by, 8, 8, 6, 30), "$metal")
    dx0, dy0, dx1, dy1 = driver_box(P)
    chorded(r, fillet(box(dx0, dy0, dx1, dy1), 5, 2), "$driver",
            (dx0 + 6, dy1 + 1), (dx1 + 1, P["AY"] + 2))
    horn = fillet(horn_outline(P, 4), 3, 2)
    chorded(r, horn, "$horn", (P["x0"] + 10, P["AY"] + P["h0"] + 2), (P["x1"] + 2, P["AY"] + 8))
    t0 = P["BX"]
    r.poly(box(bx - 13, P["AY"] - half(P, t0) - 1, bx + 13, P["AY"] + half(P, t0) + 1), "$metal",
           stroke="none")
    lip = facets(P["x1"], P["AY"], P["rim"], P["h1"] + 4, 10, 0)
    chorded(r, lip, "$horn", (P["x1"] - P["rim"], P["AY"] + P["h1"] * 0.6), (P["x1"] + P["rim"], P["AY"] + 6))
    r.poly(facets(P["x1"] + 1, P["AY"], P["rim"] * 0.5, P["h1"] * 0.78, 10, 0), "$throat", stroke="none")
    arcs(r, J, P, lambda pts: r.poly(thick(pts[::2], P["arc_w"], join="mitre", cap="butt"), "$sound"))


def draw_professional(r, J, P):
    bx, by = bolt(P)
    part(r, J, "body")
    r.poly(fillet(box(bx - P["BW"], -P["BH"], bx + P["BW"], 0), 2), "$metal")
    r.poly(box(bx - P["pw"], -P["BH"] + 1, bx + P["pw"], by + 2), "$metal")
    r.poly(box(bx + P["pw"] * 0.1, -P["BH"] + 1, bx + P["pw"] - 0.8, by + 1), "$metal.shade", stroke="none")
    part(r, J, "horn")
    r.poly(thick(bracket_line(P), 5, join="mitre", cap="butt"), "$metal")
    r.circle(bx, by, 5, "$metal")
    dx0, dy0, dx1, dy1 = driver_box(P)
    r.poly(fillet(box(dx0, dy0, dx1, dy1), 5), "$driver")
    for k in (0.25, 0.45, 0.65):
        x = dx0 + (dx1 - dx0) * k
        r.poly(box(x - 1.4, dy0 + 10, x + 1.4, dy1 - 5), "$driver.shade", stroke="none")
    r.poly([[dx0 + 6, dy0 + 4], [dx0 + 24, dy0 + 4], [dx0 + 22, dy0 + 7], [dx0 + 6, dy0 + 7]], "$driver.light",
           stroke="none")
    r.poly(horn_outline(P, 16), "$horn")
    sh = [[P["x0"] + 4, P["AY"] + P["h0"] * 0.35]]
    for i in range(1, 17):
        t = i / 16
        sh.append([P["x0"] + (P["x1"] - P["x0"]) * t, P["AY"] + half(P, t) * 0.45])
    for i in range(16, -1, -1):
        t = i / 16
        sh.append([P["x0"] + (P["x1"] - P["x0"]) * t, P["AY"] + half(P, t) - 1.2])
    r.poly(sh, "$horn.shade", stroke="none")
    gl = []
    for i in range(4, 12):
        t = i / 16
        gl.append([P["x0"] + (P["x1"] - P["x0"]) * t, P["AY"] - half(P, t) * 0.74])
    for i in range(11, 3, -1):
        t = i / 16
        gl.append([P["x0"] + (P["x1"] - P["x0"]) * t, P["AY"] - half(P, t) * (0.6 - 0.1 * (i - 4) / 8)])
    r.poly(gl, "$horn.light", stroke="none")
    t0 = P["BX"]
    r.poly(fillet(box(bx - 9, P["AY"] - half(P, t0) - 1.5, bx + 9, P["AY"] + half(P, t0) + 1.5), 2), "$metal")
    r.ellipse(P["x1"], P["AY"], P["rim"], P["h1"] + 3, "$horn")
    r.ellipse(P["x1"] + 0.5, P["AY"], P["rim"] * 0.6, P["h1"] * 0.86, "$throat", stroke="none")
    r.ellipse(P["x1"] + 0.8, P["AY"], P["rim"] * 0.34, P["h1"] * 0.22, "$driver")
    arcs(r, J, P, lambda pts: r.poly(thick(pts, P["arc_w"]), "$sound"))


COLOURS = {
    "rounded": {"horn": "#f4f6f8", "metal": "#9aa3ad", "driver": "#5d636e", "throat": "#4a4f5a", "sound": "#bfe3ff",
                "line": "#2f3a48"},
    "simple": {"horn": "#f2f3f5", "metal": "#9aa3ad", "driver": "#5d636e", "throat": "#4a4f5a", "sound": "#8fc4ff",
               "line": "#4c5562"},
    "professional": {"horn": "#eef0f2", "metal": "#9b9ea3", "driver": "#555a63", "throat": "#3a3f47",
                     "sound": "#9cc7ec", "line": "#3a4049"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the loudspeaker: the shared skeleton and metadata, that style's drawing, the view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Loudspeaker", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    bx0, by0, bx1, by1 = bounds(r.shapes())
    k = HORN_CM / (P["x1"] + P["rim"] - (P["x0"] - P["DL"]))
    meta = dict(META)
    meta["size_cm"] = {"h": round((by1 - by0) * k, 1), "w": round((bx1 - bx0) * k, 1), "d": 32}
    r.asset(style=style, **meta)
    r.view("side", {})
    on = {f"piece_{i}": {"swap": "wave"} for i in (1, 2, 3)}
    off = {f"piece_{i}": {"swap": "plain"} for i in (1, 2, 3)}
    r.state("off", {"horn": {"rotate": 0}, **off})
    r.state("on", {"horn": {"rotate": 0}, **on})
    r.state("aimed", {"horn": {"rotate": -14}, **on})
    r.data["description"] = (f"{style.capitalize()} loudspeaker: a public-address horn speaker (white flared horn "
                             "with a dark throat, a charcoal driver can at the back) clamped in a grey U-bracket on "
                             "a short post and base plate, bell to the right; states off, on (three light blue "
                             "sound arcs out of the bell that the ripple clip bobs in turn) and aimed (the horn "
                             "tilted up on its bracket bolt, sounding). Mount it on a pole or a wall by its base.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "loudspeaker"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"loudspeaker-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
