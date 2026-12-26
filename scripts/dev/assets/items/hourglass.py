#!/usr/bin/env python3
""""hourglass" (a sand timer: two glass bulbs pinched to a neck between two wooden end plates on turned posts)
in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the wooden frame, end plates + posts) + glass (the bulbs, behind the frame) +
  sand_top (pivot at the neck: drains by shrinking into it) + sand_bottom (pivot on the base: the pile) + stream
  (the falling thread, pivot at the neck) + shine (shade / gloss over the sand) + grip (drawing-less: where a hand
  holds it); the same in every style;
- ``PROPS``: per style height, plate height / half width, bulb half width, neck, glass inset, post size / place;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states running (rest) / done.

    python scripts/dev/assets/items/hourglass.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/hourglass.py --style simple --save

States: ``running`` = the rest drawing (sand half in the top bulb, a thin stream, a pile in the bottom);
``done`` = the top sand shrunk into the neck, the stream gone (shrinks up into the neck), the bottom pile full.

Styles: rounded = chunky soft plates and fat pill posts, a soft glass hull with a shade band down the right;
simple = cut-card plates and straight posts, faceted bulbs with a straight-chord shade; professional = real-ratio
two-tier plates and slim turned posts, hard shade strips and white gloss streaks on the glass.
Rig coords: y down, ground at y 0 (the bottom plate), x 0 on the axis; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft  # noqa: E402

HEIGHT_CM = 20.0
META = dict(id="hourglass", name="hourglass", emoji="231B", group="travel_places", subgroup="time",
            tags=["hourglass", "sand timer", "timer", "time", "waiting", "countdown", "sand", "holdable"],
            kind="object", template="object_rigid", drawn="side", main="wood", tier=1,
            aliases=["hourglass", "sand timer", "sandglass", "egg timer", "hourglass done"])

SKELETON = {"body": (None, 0, "body"), "glass": ("body", -5, None), "sand_bottom": ("body", -4, None),
            "sand_top": ("body", -4, None), "stream": ("body", -3, None), "shine": ("body", -2, None),
            "grip": ("body", 1, None)}

PROPS = {
    "rounded": {"H": 168, "ph": 19, "pw": 68, "W": 26, "nk": 8.5, "i": 4.5, "px": 54, "pr": 7.5, "sw": 2.4,
                "top": 0.42, "bot": (0.24, 0.42), "full": (0.56, 0.74)},
    "simple": {"H": 170, "ph": 16, "pw": 57, "W": 32, "nk": 7, "i": 4, "px": 47, "pr": 5.5, "sw": 2.3,
               "top": 0.42, "bot": (0.24, 0.42), "full": (0.56, 0.74)},
    "professional": {"H": 172, "ph": 12, "pw": 50, "W": 34, "nk": 4.5, "i": 2.4, "px": 42.5, "pr": 3.6, "sw": 1.2,
                     "top": 0.42, "bot": (0.24, 0.42), "full": (0.56, 0.74)},
}

COLOURS = {
    "rounded": {"wood": "#c98a4b", "glass": "#e4f3ff", "sand": "#f0b040", "line": "#4a2a10"},
    "simple": {"wood": "#c98a4b", "glass": "#dcefff", "sand": "#ffd23f", "line": "#7a4a20"},
    "professional": {"wood": "#975f3c", "glass": "#e2eef7", "sand": "#e2b843", "line": "#3c2618"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def geo(P):
    """Glass top / bottom y (tucked 3 px under the plates), the neck y."""
    H, ph = P["H"], P["ph"]
    return {"g0": -H + ph - 3, "g1": -ph + 3, "mid": -H / 2}


def hw(P, s):
    """Bulb half width at s (0 = the rim at a plate, 1 = the neck): fullest a third of the way in."""
    return P["nk"] + (P["W"] - P["nk"]) * math.sin(math.pi * (0.25 + 0.75 * s))


def yat(P, s, top=True):
    g = geo(P)
    a = g["g0"] if top else g["g1"]
    return a + (g["mid"] - a) * s


def profile(P, top=True, n=12, inset=0.0, s0=0.0, s1=1.0):
    """Right-side points of one bulb from s0 to s1 (inset px inside the glass, never under 1 px)."""
    out = []
    for k in range(n + 1):
        s = s0 + (s1 - s0) * k / n
        out.append((round(max(hw(P, s) - inset, 1.0), 2), round(yat(P, s, top), 2)))
    return out


def mirror(pts):
    return [(-x, y) for x, y in reversed(pts)]


def glass_hull(P, n=12):
    """Both bulbs: down the right side (top rim -> neck -> bottom rim), back up the left."""
    right = profile(P, True, n) + list(reversed(profile(P, False, n)))[1:]
    return right + mirror(right)


def bulb(P, top, n=12, inset=0.0):
    """One bulb's closed outline (rim edge + both sides to the neck)."""
    side = profile(P, top, n, inset)
    return side + mirror(side)


def sand_top_pts(P, n=10):
    """Top sand: from the surface level down to the neck, the surface dipping a little in the middle."""
    i, s = P["i"], P["top"]
    side = profile(P, True, n, i, s, 0.985)
    y0 = side[0][1]
    surf = [(-side[0][0], y0), (-side[0][0] * 0.45, y0 + 1.5), (0, y0 + 5), (side[0][0] * 0.45, y0 + 1.5)]
    return surf + side + [(0, geo(P)["mid"] + 1)] + mirror(side)[:-1]


def pile_pts(P, side_s, peak_s, n=8):
    """Bottom pile: the base, up the right inner side to side_s, a mound to the peak, down the left."""
    i = P["i"]
    side = list(reversed(profile(P, False, n, i, 0.0, side_s)))
    xs, ys = side[0]
    peak = (0.0, yat(P, peak_s, False))
    shoulder = (xs * 0.45, ys + (peak[1] - ys) * 0.72)
    mound = [(-xs, ys), (-shoulder[0], shoulder[1]), peak, shoulder]
    return mound + [(xs, ys)] + side[1:] + mirror(side)[:-1]


def part(r, P, pid):
    g = geo(P)
    joints = {"body": (0, g["mid"]), "glass": (0, g["mid"]), "sand_top": (0, g["mid"]),
              "sand_bottom": (0, g["g1"]), "stream": (0, g["mid"]), "shine": (0, g["mid"]), "grip": (0, g["mid"])}
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(joints[pid]), parent=parent, std=std, z=z)


def stream_rect(P, peak_s):
    g = geo(P)
    top = g["mid"] - 2
    return -P["sw"], top, P["sw"] * 2, yat(P, peak_s, False) + 2 - top


def draw_rounded(r, P):
    g = geo(P)
    H, ph, pw, px, pr = P["H"], P["ph"], P["pw"], P["px"], P["pr"]
    part(r, P, "body")
    r.rrect(-pw, -ph, pw * 2, ph, ph * 0.48, "$wood")
    r.rrect(-pw, -H, pw * 2, ph, ph * 0.48, "$wood")
    for s in (-1, 1):
        r.capsule([s * px, -H + ph * 0.5], [s * px, -ph * 0.5], pr, fill="$wood")
    r.rrect(-pw + 6, -ph + ph * 0.55, pw * 2 - 12, ph * 0.3, ph * 0.15, "$wood.shade", stroke="none")
    r.rrect(-pw + 6, -H + ph * 0.55, pw * 2 - 12, ph * 0.3, ph * 0.15, "$wood.shade", stroke="none")
    part(r, P, "glass")
    r.poly(soft(glass_hull(P, 14), 4, 72), "$glass", smooth=True)
    for top in (True, False):
        outer = profile(P, top, 8, P["i"] - 1.5, 0.12, 0.78)
        inner = [(x - 7, y) for x, y in profile(P, top, 8, P["i"] - 1.5, 0.22, 0.68)]
        r.poly(soft(outer + list(reversed(inner)), 3, 28), "$glass.shade", smooth=True, stroke="none")
    part(r, P, "sand_bottom")
    r.poly(soft(pile_pts(P, *P["bot"]), 3, 40), "$sand", smooth=True, stroke="none")
    r.draw("full")
    r.poly(soft(pile_pts(P, *P["full"]), 3, 40), "$sand", smooth=True, stroke="none")
    r.draw()
    part(r, P, "sand_top")
    r.poly(soft(sand_top_pts(P), 2.5, 40), "$sand", smooth=True, stroke="none")
    part(r, P, "stream")
    x, y, w, h = stream_rect(P, P["bot"][1])
    r.rect(x, y, w, h, "$sand", r=w / 2, stroke="none")
    part(r, P, "shine")
    part(r, P, "grip")


def draw_simple(r, P):
    g = geo(P)
    H, ph, pw, px, pr, i = P["H"], P["ph"], P["pw"], P["px"], P["pr"], P["i"]
    part(r, P, "body")
    r.rect(-pw, -ph, pw * 2, ph, "$wood", r=2.5)
    r.rect(-pw, -H, pw * 2, ph, "$wood", r=2.5)
    for s in (-1, 1):
        r.rect(s * px - pr, -H + ph - 2, pr * 2, H - ph * 2 + 4, "$wood", r=1.2)
    for y in (-ph, -H):
        r.rect(-pw + 2, y + ph * 0.62, pw * 2 - 4, ph * 0.38 - 1.5, "$wood.shade", stroke="none")
    for s in (-1, 1):
        r.rect(s * px + pr * 0.05, -H + ph + 1, pr * 0.95, H - ph * 2 - 2, "$wood.shade", stroke="none")
    part(r, P, "glass")
    r.poly(fillet(glass_hull(P, 5), 1.5, 2), "$glass")
    for top in (True, False):
        b = bulb(P, top, 5, 1.6)
        ym = yat(P, 0.55, top)
        a, c = (-P["W"], ym + 22), (P["W"], ym - 10)
        _, dk = shade_split(b, a, c, least=4)
        if dk:
            r.poly(dk, "$glass.shade", stroke="none")
    part(r, P, "sand_bottom")
    for name, lv in ((None, P["bot"]), ("full", P["full"])):
        if name:
            r.draw(name)
        pile = pile_pts(P, *lv, n=4)
        r.poly(pile, "$sand", stroke="none")
        lit, dk = shade_split(pile, (6, g["g1"] + 4), (P["W"], yat(P, lv[0], False) - 2), least=4)
        if dk:
            r.poly(dk, "$sand.shade", stroke="none")
        if name:
            r.draw()
    part(r, P, "sand_top")
    r.poly(sand_top_pts(P, 4), "$sand", stroke="none")
    part(r, P, "stream")
    x, y, w, h = stream_rect(P, P["bot"][1])
    r.rect(x, y, w, h, "$sand", stroke="none")
    part(r, P, "shine")
    part(r, P, "grip")


def draw_professional(r, P):
    g = geo(P)
    H, ph, pw, px, pr, i = P["H"], P["ph"], P["pw"], P["px"], P["pr"], P["i"]
    part(r, P, "body")
    lip = ph * 0.45
    r.rect(-pw, -ph + lip, pw * 2, ph - lip, "$wood", r=2)
    r.rect(-pw + 5, -ph, pw * 2 - 10, lip + 1, "$wood", r=1.5)
    r.rect(-pw, -H, pw * 2, ph - lip, "$wood", r=2)
    r.rect(-pw + 5, -H + ph - lip - 1, pw * 2 - 10, lip + 1, "$wood", r=1.5)
    for s in (-1, 1):
        x = s * px
        r.rect(x - pr, -H + ph - 1, pr * 2, H - ph * 2 + 2, "$wood", r=pr * 0.6)
        for yb in (-H + ph + 5, -ph - 5):
            r.ellipse(x, yb, pr + 1.6, 3.2, "$wood")
        r.rect(x + pr * 0.15, -H + ph + 9, pr * 0.7, H - ph * 2 - 18, "$wood.shade", stroke="none")
    r.rect(-pw + 1.5, -ph * 0.42, pw * 2 - 3, ph * 0.3, "$wood.shade", stroke="none")
    r.rect(-pw + 1.5, -H + (ph - lip) * 0.6, pw * 2 - 3, (ph - lip) * 0.32, "$wood.shade", stroke="none")
    part(r, P, "glass")
    r.poly(fillet(glass_hull(P, 16), 1.2, 2), "$glass")
    for top in (True, False):
        outer = profile(P, top, 8, 1.2, 0.06, 0.86)
        inner = [(x - 4.5, y) for x, y in profile(P, top, 8, 1.2, 0.14, 0.78)]
        r.poly(outer + list(reversed(inner)), "$glass.shade", stroke="none")
    part(r, P, "sand_bottom")
    for name, lv in ((None, P["bot"]), ("full", P["full"])):
        if name:
            r.draw(name)
        pile = pile_pts(P, *lv, n=10)
        r.poly(fillet(pile, 1.5, 2), "$sand")
        _, dk = shade_split(pile, (3, g["g1"]), (P["W"], yat(P, lv[0] + 0.1, False)), least=2)
        if dk:
            r.poly(dk, "$sand.shade", stroke="none")
        if name:
            r.draw()
    part(r, P, "sand_top")
    st = sand_top_pts(P, 10)
    r.poly(fillet(st, 1.2, 2), "$sand")
    _, dk = shade_split(st, (2, g["mid"] + 2), (P["W"], yat(P, P["top"], True) + 4), least=2)
    if dk:
        r.poly(dk, "$sand.shade", stroke="none")
    part(r, P, "stream")
    x, y, w, h = stream_rect(P, P["bot"][1])
    r.rect(x, y, w, h, "$sand", stroke="none")
    part(r, P, "shine")
    for top in (True, False):
        s0, s1 = (0.1, 0.42) if top else (0.62, 0.9)
        out = [(-x + 3.2, y) for x, y in profile(P, top, 6, 0, s0, s1)]
        inn = [(x + 3.0, y) for x, y in out]
        r.poly(soft(out + list(reversed(inn)), 1.2, 18), "#ffffff", smooth=True, stroke="none")
    part(r, P, "grip")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "chunky soft slab plates on fat pill posts round one soft glass hull",
        "simple": "cut-card plates and straight posts round faceted bulbs with a straight-chord shade",
        "professional": "two-tier end plates and slim turned posts at real ratios, hard shade strips and white "
                        "gloss streaks on the glass"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Hourglass", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = HEIGHT_CM / (y1 - y0)
    meta = dict(META)
    meta["size_cm"] = {"h": HEIGHT_CM, "w": round((x1 - x0) * k, 1), "d": round((x1 - x0) * k, 1)}
    r.asset(style=style, **meta)
    r.view("side", {})
    r.state("running", {"sand_top": {"scale_x": 1, "scale_y": 1}, "stream": {"scale_y": 1},
                        "sand_bottom": {"swap": "plain"}})
    r.state("done", {"sand_top": {"scale_x": 0.06, "scale_y": 0.06}, "stream": {"scale_y": 0.06},
                     "sand_bottom": {"swap": "full"}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} hourglass (sand timer): {LOOK[style]}; a warm brown wooden "
                             "frame, near-white glass bulbs with a faint light-blue tint pinched to a narrow neck, "
                             "golden sand. States running (rest: sand half in the top bulb, a thin stream falling "
                             "onto a pile) / done (top bulb empty, the stream gone, the bottom pile full): the top "
                             "sand drains into the neck between them. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "hourglass"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"hourglass-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
