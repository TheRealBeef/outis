#!/usr/bin/env python3
"""Socks in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) = the near (right) sock, sock_l = the far (left) sock behind it, wear
  (drawing-less: the near sole's centre), the same in every style;
- ``PROPS``: per style the sock's height, leg, foot and cuff sizes, the pair's spacing and the front view's widths;
- ``draw_<style>(r, P)``: that style's side construction (one sock, toe to the right); ``front_<style>``: one sock
  toe-on;
- ``build(style)``: skeleton + drawings + front view + states (pair / one) + colour variants + metadata.

    python scripts/dev/assets/items/socks.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/socks.py --style simple --save

A pair of crew socks standing side by side: ribbed cuff, two stripes round the leg, contrast heel and toe. Rounded =
one soft toy hull with round patches; simple = straight-sided card cut with chamfered heel and toe and straight
shade chords; professional = a real-ratio sock (calf taper, ankle, rounded toe, cuff ribs, ankle folds).

Worn: sized from the wearer's foot (just over the shoe), one copy on each foot in state "one".

Rig coords: y down, ground at y 0, x 0 under the pair's centre; light from the top left.
"""
from __future__ import annotations

import argparse
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, fillet, in_px, soft, spline, split_pieces  # noqa: E402

META = dict(id="socks", name="socks", emoji="1F9E6", group="objects", subgroup="clothing",
            tags=["socks", "sock", "pair", "stocking", "footwear", "hosiery", "knitted", "clothing", "wearable"],
            kind="object", template="object_rigid", drawn="side", main="sock", tier=2,
            aliases=["sock", "pair of socks", "crew socks"])
FOOT_CM = 24.0
F = 124.0

SKELETON = {"body": (None, 0), "sock_l": ("body", -1)}

# H height, lx leg centre, lt / lb leg half width at the top / ankle, fh foot height, ch cuff height, step the far
# sock's offset; front view: fw foot, fl leg half widths, gap between the two; flare = the ankle
# curve the stripes stay above; worn = foot length in the wearer's foot lengths
PROPS = {
    "rounded": {"H": 128, "lx": -25, "lt": 36, "lb": 36, "fh": 58, "ch": 27, "step": -104, "fw": 47, "fl": 39,
                "gap": 22, "worn": 1.12},
    "simple": {"H": 136, "lx": -27, "lt": 36, "lb": 33, "fh": 50, "ch": 25, "step": -96, "fw": 52, "fl": 41,
               "gap": 18, "worn": 1.24},
    "professional": {"H": 150, "lx": -28, "lt": 32, "lb": 25, "fh": 42, "ch": 24, "flare": 18, "step": -84,
                     "fw": 45, "fl": 35, "gap": 14, "worn": 1.26},
}

COLOURS = {
    "rounded": {"sock": "#9b6bff", "trim": "#ffd23f", "stripe": "#fff3dc", "line": "#341d70"},
    "simple": {"sock": "#9b6bff", "trim": "#ffd23f", "stripe": "#fff3dc", "line": "#4c2c96"},
    "professional": {"sock": "#7b5ea8", "trim": "#e2b843", "stripe": "#f8efdc", "line": "#33254c"},
}
VARIANTS = {
    "rounded": {"blue": ("#3d8bff", "#143468"), "red": ("#e8443a", "#5a1410"), "green": ("#5cc46a", "#1f4a24"),
                "grey": ("#9aa3ad", "#39414b")},
    "simple": {"blue": ("#3d8bff", "#1f4f9c"), "red": ("#e8443a", "#8c231c"), "green": ("#5cc46a", "#2b6e36"),
               "grey": ("#9aa3ad", "#4d5661")},
    "professional": {"blue": ("#3a7cc4", "#1a3858"), "red": ("#c94a3f", "#55201b"), "green": ("#4e9a58", "#234a29"),
                     "grey": ("#9b9ea3", "#3f444c")},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def lay(r, points, window, fill, least=3.0):
    """The part of ``points`` inside the convex ``window`` as borderless fills (slivers dropped)."""
    out = []
    for pc in split_pieces(clip(points, window)):
        x0, y0 = min(p[0] for p in pc), min(p[1] for p in pc)
        x1, y1 = max(p[0] for p in pc), max(p[1] for p in pc)
        if x1 - x0 >= least and y1 - y0 >= least:
            r.poly(pc, fill, stroke="none")
            out.append(pc)
    return out


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def disc(cx, cy, rx, ry=None, n=36):
    import math
    ry = ry or rx
    return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]


def stripes(P):
    """The two stripes' top and bottom heights under the cuff."""
    top = -P["H"] + P["ch"]
    room = P["H"] - P["ch"] - P["fh"] - P.get("flare", 0)
    w = room * 0.21
    return [(top + room * 0.24, top + room * 0.24 + w), (top + room * 0.7, top + room * 0.7 + w)]


# side view: one sock, foot centred on x 0
def draw_rounded(r, P):
    H, lx, w, fh, h = P["H"], P["lx"], P["lt"], P["fh"], F / 2
    hull = soft([(lx - w, -H + 10), (lx + w, -H + 10), (lx + w, -fh - 4), (h - 14, -fh + 2), (h, -fh / 2),
                 (h - 4, 0), (-h + 1, 0), (-h + 1, -fh)], [8, 8, 20, 26, 24, 24, 30, 30], count=96)
    r.poly(hull, "$sock", smooth=True)
    lay(r, hull, disc(-h + 4, -8, 33), "$trim")
    lay(r, hull, disc(h + 4, -22, 26, 40), "$trim")
    for a, b in stripes(P):
        lay(r, hull, box(-F, a, F, b), "$stripe")
    r.rrect(lx - w - 6, -H, 2 * w + 12, P["ch"], P["ch"] / 2 - 0.5, "$trim")


def draw_simple(r, P):
    H, lx, lt, lb, fh, h = P["H"], P["lx"], P["lt"], P["lb"], P["fh"], F / 2
    hull = fillet([(lx - lt, -H + 6), (lx + lt, -H + 6), (lx + lb, -fh - 6), (h - 24, -fh + 6), (h, -fh / 2),
                   (h - 2, -8), (h - 12, 0), (-h + 14, 0), (-h, -16), (lx - lb, -fh - 6)],
                  [0, 0, 5, 5, 4, 3, 3, 4, 4, 4], 3)
    dark = [[(-h * 0.5, 3), (h + 6, -fh * 0.52), (h + 6, 6)],
            [(lx + lt * 0.72, -H - 4), (lx + 2 * lt, -H - 4), (lx + 2 * lt, -fh - 2), (lx + lb * 0.42, -fh - 2)]]

    def both(points, slot, window):
        for pc in lay(r, points, window, "$" + slot):
            for d in dark:
                lay(r, pc, d, f"${slot}.shade", 4)

    r.poly(hull, "$sock")
    for d in dark:
        lay(r, hull, d, "$sock.shade", 4)
    both(hull, "trim", [(-h - 20, -42), (-h + 12, -42), (-h + 38, 4), (-h - 20, 4)])
    both(hull, "trim", [(h - 26, -fh - 20), (h + 20, -fh - 20), (h + 20, 6), (h - 18, 6)])
    for a, b in stripes(P):
        both(hull, "stripe", box(-F, a, F, b))
    cuff = fillet(box(lx - lt - 5, -H, lx + lt + 5, -H + P["ch"]), 4, 3)
    r.poly(cuff, "$trim")
    lay(r, cuff, [(lx + lt * 0.76, -H - 4), (lx + 2 * lt, -H - 4), (lx + 2 * lt, 0), (lx + lt * 0.68, 0)],
        "$trim.shade")


def sag(x0, x1, y0, y1, d):
    """A band curving down by ``d`` in the middle (a stripe round a leg)."""
    n = 10
    ts = [i / n for i in range(n + 1)]
    f = [4 * d * t * (1 - t) for t in ts]
    return ([(x0 + (x1 - x0) * t, y0 + k) for t, k in zip(ts, f)]
            + [(x0 + (x1 - x0) * t, y1 + k) for t, k in zip(reversed(ts), reversed(f))])


def draw_professional(r, P):
    H, lx, lt, lb, fh, h = P["H"], P["lx"], P["lt"], P["lb"], P["fh"], F / 2
    left, right = lx - lt, lx + lt
    hull = spline([(left, -H + 8), (left + 1, -H + 40), (lx - lb - 3, -fh - 26), (lx - lb - 4, -fh + 2),
                   (-h, -20), (-h + 5, -5), (-h + 20, 0), (-10, -2.5), (h - 22, 0), (h - 5, -5), (h, -17),
                   (h - 7, -30), (h - 28, -fh + 5), (14, -fh - 5), (lx + lb + 4, -fh - 20),
                   (right - 2, -H + 44), (right, -H + 8)], 6)
    r.poly(hull, "$sock")
    lay(r, hull, [(-h + 14, -7), (h + 4, -10), (h + 4, 8), (-h + 14, 8)], "$sock.shade")
    lay(r, hull, [(right - 10, -H + 8), (F, -H + 8), (F, -fh - 18), (lx + lb - 5, -fh - 18)], "$sock.shade")
    r.poly(spline([(lx + lb + 4, -fh - 7), (lx + 8, -fh - 1), (lx - 7, -fh + 9), (lx + 8, -fh + 4),
                   (lx + lb + 6, -fh - 2)], 5), "$sock.shade", stroke="none")
    lay(r, hull, disc(-h + 1, -7, 28, 29), "$trim")
    lay(r, hull, disc(h + 9, -18, 34, 40), "$trim")
    r.poly(spline([(h - 21, -4), (h - 9, -8), (h - 3, -18), (h - 5, -7), (h - 11, -3)], 4), "$trim.shade",
           stroke="none")
    for a, b in stripes(P):
        for band in on_leg(r, sag(lx - lt - 8, lx + lt + 8, a, b, 5), hull, a, b, "$stripe"):
            right_edge = max(x for x, _y in band)
            lay(r, band, box(right_edge - 9, a - 5, F, b + 9), "$stripe.shade")
    r.capsule((left + 9, -H + P["ch"] + 7), (left + 9.5, -H + P["ch"] + 13), 2.2, fill="$sock.light", stroke="none")
    cuff_rib(r, P, lx, lt + 3, 5)


def on_leg(r, band, hull, y0, y1, fill):
    """A band across the leg, cut to the hull's own edges between y0 and y1 + its sag (the leg there as a quad)."""
    def edge(y, pick):
        xs = []
        for (ax, ay), (bx, by) in zip(hull, hull[1:] + hull[:1]):
            if ay != by and min(ay, by) <= y <= max(ay, by):
                xs.append(ax + (bx - ax) * (y - ay) / (by - ay))
        return pick(xs)
    lo, hi = y0 - 1, y1 + 6
    quad = [(edge(lo, min), lo), (edge(lo, max), lo), (edge(hi, max), hi), (edge(hi, min), hi)]
    return lay(r, band, quad, fill)


def cuff_rib(r, P, cx, half, n):
    H, ch = P["H"], P["ch"]
    cuff = fillet(box(cx - half, -H, cx + half, -H + ch), 4, 4)
    r.poly(cuff, "$trim")
    gap = 2 * half / n
    for i in range(1, n):
        x = cx - half + gap * i
        r.rect(x - 1.5, -H + 4, 3, ch - 8, "$trim.shade", stroke="none")
    lay(r, cuff, box(cx + half - 7, -H - 2, cx + half + 2, -H + ch + 2), "$trim.shade")


# front view: one sock toe-on, centred on cx
def front_rounded(r, P, cx):
    H, fl, fw, fh = P["H"], P["fl"], P["fw"], P["fh"]
    hull = soft([(cx - fl, -H + 10), (cx + fl, -H + 10), (cx + fl, -fh), (cx + fw, -fh * 0.6), (cx + fw, 0),
                 (cx - fw, 0), (cx - fw, -fh * 0.6), (cx - fl, -fh)], [8, 8, 12, 12, 26, 26, 12, 12], count=90)
    r.poly(hull, "$sock", smooth=True)
    lay(r, hull, disc(cx, 2, fw + 8, 34), "$trim")
    for a, b in stripes(P):
        lay(r, hull, box(cx - F, a, cx + F, b), "$stripe")
    r.rrect(cx - fl - 6, -H, 2 * fl + 12, P["ch"], P["ch"] / 2 - 0.5, "$trim")


def front_simple(r, P, cx):
    H, fl, fw, fh = P["H"], P["fl"], P["fw"], P["fh"]
    hull = fillet([(cx - fl, -H + 6), (cx + fl, -H + 6), (cx + fl - 3, -fh), (cx + fw, -fh * 0.55), (cx + fw, -9),
                   (cx + fw - 9, 0), (cx - fw + 9, 0), (cx - fw, -9), (cx - fw, -fh * 0.55), (cx - fl + 3, -fh)],
                  [0, 0, 4, 4, 3, 3, 3, 3, 4, 4], 3)
    dark = [(cx + fl * 0.7, -H - 4), (cx + 2 * fw, -H - 4), (cx + 2 * fw, 6), (cx + fw * 0.3, 6)]
    r.poly(hull, "$sock")
    lay(r, hull, dark, "$sock.shade", 4)
    for slot, win in [("trim", box(cx - F, -22, cx + F, 6))] + [
            ("stripe", box(cx - F, a, cx + F, b)) for a, b in stripes(P)]:
        for pc in lay(r, hull, win, "$" + slot):
            lay(r, pc, dark, f"${slot}.shade", 4)
    cuff = fillet(box(cx - fl - 5, -H, cx + fl + 5, -H + P["ch"]), 4, 3)
    r.poly(cuff, "$trim")
    lay(r, cuff, dark, "$trim.shade")


def front_professional(r, P, cx):
    H, fl, fw, fh = P["H"], P["fl"], P["fw"], P["fh"]
    n = fl - 6
    side = [(fl, -H + 8), (fl - 1, -H + 42), (n, -fh - 20), (n + 1, -fh), (fw - 3, -24), (fw, -12), (fw - 7, -2),
            (fw - 20, 0)]
    hull = spline([(cx + x, y) for x, y in side] + [(cx - x, y) for x, y in reversed(side)], 6)
    r.poly(hull, "$sock")
    lay(r, hull, [(cx + fl - 9, -H + 8), (cx + F, -H + 8), (cx + F, -2), (cx + fw - 13, -2)], "$sock.shade")
    r.poly(spline([(cx - n + 3, -fh - 6), (cx - 4, -fh + 2), (cx + n - 6, -fh - 4), (cx - 4, -fh + 6)], 5),
           "$sock.shade", stroke="none")
    toe = lay(r, hull, disc(cx, 4, fw + 8, 27), "$trim")
    for pc in toe:
        lay(r, pc, box(cx - F, -6, cx + F, 6), "$trim.shade")
    for a, b in stripes(P):
        for band in on_leg(r, sag(cx - fl - 8, cx + fl + 8, a, b, 5), hull, a, b, "$stripe"):
            right_edge = max(x for x, _y in band)
            lay(r, band, box(right_edge - 8, a - 5, cx + F, b + 9), "$stripe.shade")
    r.capsule((cx - fl + 9, -H + P["ch"] + 7), (cx - fl + 9.5, -H + P["ch"] + 13), 2.2, fill="$sock.light",
              stroke="none")
    cuff_rib(r, P, cx, fl + 3, 5)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
FRONT = {"rounded": front_rounded, "simple": front_simple, "professional": front_professional}
LOOK = {"rounded": "chunky soft toy socks with a pill cuff and round heel and toe patches",
        "simple": "straight-cut card socks with chamfered heels and toes and straight shade chords",
        "professional": "real-ratio crew socks with a ribbed cuff, tapered ankle and small ankle folds"}


def moved_far(shapes, dx):
    """The near sock's shapes moved ``dx``, every fill in the shade tone (the far sock)."""
    from outis_anim import _moved
    out = []
    for sh in shapes:
        fill = str(sh.get("fill"))
        if fill.endswith(".light"):
            continue
        q = _moved(copy.deepcopy(sh), dx, 0.0)
        if fill in ("$sock", "$trim", "$stripe"):
            q["fill"] = fill + ".shade"
        out.append(q)
    return out


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Socks", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    c = P["fw"] + P["gap"] / 2
    r.part("body", [0, 0], std="body", z=SKELETON["body"][1])
    DRAW[style](r, P)
    near = copy.deepcopy(r._cur["shapes"])
    r.draw("front")
    FRONT[style](r, P, -c)
    r.draw()
    r.part("sock_l", [P["step"] + P["lx"], 0], parent=SKELETON["sock_l"][0], z=SKELETON["sock_l"][1])
    r._cur["shapes"] = moved_far(near, P["step"])
    r.draw("none")
    r.draw("none@front")
    r.draw("front")
    FRONT[style](r, P, c)
    r.draw()
    gdx, _gdy = r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    nx0, _ny0, nx1, _ny1 = bounds(near)  # an attached copy (state one) is sized by its single sock
    cm = FOOT_CM / F
    r.view("front", {"body": "front", "sock_l": "front"})
    r.state("pair", {"sock_l": "plain"})
    r.state("one", {"sock_l": "none"})
    for name, (cloth, ink) in VARIANTS[style].items():
        r.variant("colour", name, colours={"sock": cloth, "line": ink})
    size = {"h": round(cm * (y1 - y0), 1), "w": round(cm * (x1 - x0), 1), "d": round(cm * 2 * (c + P["fw"]), 1)}
    r.asset(style=style, size_cm=size, **META)
    r.wear("foot_r", "bottom", fit=round(P["worn"] * (nx1 - nx0) / F, 3), spot=(gdx, -1.0),
           pair=("foot_r", "foot_l"), pair_state="one")
    r.data["views"]["front"]["wear"] = {"x": in_px(round(-c, 3))}
    r.data["description"] = (
        f"{style.capitalize()} purple crew socks, a pair: {LOOK[style]}; yellow cuff, heel and toe, two cream "
        "stripes. Side view: the near (right) sock, toe to the right, the far (left) sock behind it in the shade "
        "tones; front view: both toe-on, side by side. States pair (rest) and one (a single sock). Param colour: "
        "blue, red, green, grey cloth. " + r.wear_text() + " One attach puts a sock on each foot.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "socks"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"socks-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
