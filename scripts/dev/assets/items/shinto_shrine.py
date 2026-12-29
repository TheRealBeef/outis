#!/usr/bin/env python3
"""Shinto shrine (a torii gate on stone steps between two stone lanterns) in every style from one shared structure (the
asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: two low stone tiers) + gate (the torii: two leaning posts, tie beam, double lintel
  with upturned ends, plaque) + rope (straw rope under the tie beam) + shide_1 / shide_2 (zigzag paper streamers, each
  jointed where it hangs from the rope) + lantern_l / lantern_r (stone lanterns) + lamp_l / lamp_r (their windows:
  dark, drawing "on" lit), the same in every style;
- ``PROPS``: proportions per style (tiers, posts, beams, rope, streamers, lanterns);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states off / on (lanterns lit) / breeze (the streamers blow aside).

    python scripts/dev/assets/items/shinto_shrine.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/shinto_shrine.py --style simple --save

Large scenery (place-religious): no root motion; only the streamers and the lantern light change.

Styles differ by shape language: rounded = fat log posts and a sagging pillow lintel; simple = cut-card beams of
straight facets, one straight-chord shade per block; professional = slim posts at real ratios, a lintel that sweeps up
at its ends, twisted rope, six-part lanterns.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, even, fillet  # noqa: E402

META = dict(id="shinto_shrine", name="Shinto shrine", emoji="26E9 FE0F", group="travel_places",
            subgroup="place-religious", kind="place", template="object_rigid", size_cm={"h": 600, "w": 800},
            drawn="side", main="gate", tier=3,
            tags=["shrine", "shinto", "torii", "gate", "japan", "japanese", "religion", "kami", "building", "place"],
            aliases=["torii", "torii gate", "jinja", "japanese shrine"])

SKELETON = {"body": (None, 0), "gate": ("body", 1), "shide_1": ("body", 3), "shide_2": ("body", 3),
            "rope": ("body", 4), "lantern_l": ("body", 2), "lantern_r": ("body", 2), "lamp_l": ("lantern_l", 3),
            "lamp_r": ("lantern_r", 3)}

# tiers = (half width, top half width, step y, top y); post = (x at the foot, x at the top, half width foot, top);
# tie = (half width, top y, bottom y); lintel = (half width, top y, bottom y, lift of the ends), cap = the dark beam
# on it (same keys); shide = (x, top y, width, height); lantern = (x, half width of its roof, height)
PROPS = {
    "rounded": {"tiers": (128, 120, -9, -18), "post": (56, 53, 9.5, 8.5), "tie": (78, -114, -100),
                "lintel": (86, -152, -140, 5), "cap": (98, -167, -150, 9), "shide": (19, -98, 24, 46),
                "lantern": (106, 16, 60)},
    "simple": {"tiers": (114, 106, -8, -16), "post": (52, 47, 8, 7), "tie": (70, -112, -100),
               "lintel": (82, -146, -134, 5), "cap": (94, -159, -145, 9), "shide": (17, -94, 15, 32),
               "lantern": (91, 15, 58)},
    "professional": {"tiers": (112, 105, -6, -12), "post": (52, 46.5, 5.6, 4.8), "tie": (68, -116, -107.5),
                     "lintel": (78, -145, -136.5, 6), "cap": (89, -153, -144.5, 9), "shide": (19, -100, 12, 27),
                     "lantern": (87, 13, 56)},
}


def joints(P):
    sx, sy, _, _ = P["shide"]
    lx, _, lh = P["lantern"]
    top = P["tiers"][3]
    wy = top - lh * 0.6
    return {"body": (0, 0), "gate": (0, top), "rope": (0, P["tie"][2]), "shide_1": (-sx, sy), "shide_2": (sx, sy),
            "lantern_l": (-lx, top), "lantern_r": (lx, top), "lamp_l": (-lx, wy), "lamp_r": (lx, wy)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, z=z)


def mirror(right):
    """Closed outline from its right half (top to bottom): the left half mirrored."""
    return [list(p) for p in right] + [[-x, y] for x, y in reversed(right)]


def at(pts, cx):
    return [[x + cx, y] for x, y in pts]


def puff(r, pts, rad, fill, **kw):
    r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **kw)


def sweep(beam, power, n=8, slant=0.0):
    """A beam whose ends lift: ``power`` = how late the curve starts, ``slant`` = its cut ends lean out upwards."""
    hw, y0, y1, lift = beam
    xs = [hw * (2 * i / (2 * n) * 1.0 - 0.5) * 2 for i in range(n + 1)]

    def y(x, base):
        return base - lift * abs(x / hw) ** power
    return ([[x + (slant if i == n else -slant if i == 0 else 0), y(x, y0)] for i, x in enumerate(xs)]
            + [[x, y(x, y1)] for x in reversed(xs)])


def post(P, s, a=-1.0, b=1.0, y0=None, y1=None):
    """A slice of the leaning post on side ``s``: from share ``a`` to ``b`` across it, between two heights."""
    xf, xt, hf, ht = P["post"]
    foot, top = P["tiers"][3], P["lintel"][2] - 3
    y0, y1 = top if y0 is None else y0, foot if y1 is None else y1

    def pt(k, y):
        t = (y - foot) / (top - foot)
        return [s * (xf + (xt - xf) * t) + k * (hf + (ht - hf) * t), y]
    return [pt(a, y0), pt(b, y0), pt(b, y1), pt(a, y1)]


def zigzag(cx, y, w, h):
    """A folded paper streamer: three panels, each hanging from the last one's outer corner."""
    p, d, q = w * 0.56, h / 3, w * 0.22
    x0 = cx - w / 2
    out = []
    for i in range(3):
        out.append((x0 + q * i, y + d * i))
    right = [pt for x, yy in out for pt in ([x + p, yy + (0 if yy == y else 2)], [x + p, yy + d + 2])]
    left = [pt for x, yy in reversed(out) for pt in ([x, yy + d], [x, yy])]
    return right + left


def fold(r, cx, y, w, h):
    """The streamer's middle panel, turned away from the light."""
    x, d = cx - w / 2 + w * 0.22, h / 3
    r.rect(x, y + d + 2, w * 0.56, d - 2, "$paper.shade", stroke="none")


# rounded ------------------------------------------------------------------------------------------------------------

def draw_rounded(r, J, P):
    w0, w1, ys, yt = P["tiers"]
    part(r, J, "body")
    puff(r, mirror([[w1, yt], [w0, ys - 3], [w0, 0]]), [6, 5, 5, 5, 5, 6], "$stone")
    r.rrect(-w0 + 6, ys, 2 * w0 - 12, 5.6, 2.8, "$stone.shade", stroke="none")
    part(r, J, "gate")
    for s in (-1, 1):
        puff(r, post(P, s), 3, "$gate")
    tw, t0, t1 = P["tie"]
    r.rrect(-tw, t0, 2 * tw, t1 - t0, 6, "$gate")
    r.rrect(-9, P["lintel"][2] - 4, 18, t0 - P["lintel"][2] + 8, 3, "$gate")
    puff(r, sweep(P["lintel"], 2), 5, "$gate")
    for s in (-1, 1):
        puff(r, post(P, s, -0.98, 0.98, yt - 14, yt), 3, "$cap", stroke="none")
    puff(r, sweep(P["cap"], 2, slant=2), 7, "$cap")
    r.rrect(-10, -143, 20, 27, 5, "$gold", stroke="none")
    r.rrect(-4, -137, 8, 15, 3, "$cap", stroke="none")
    for i, s in ((1, -1), (2, 1)):
        part(r, J, f"shide_{i}")
        x, y, w, h = P["shide"]
        d, p, q = h / 2, w * 0.6, w * 0.4   # two panels: a third one's notches fill with the thick ink
        x0 = s * x - w / 2
        r.poly(fillet([[x0, y], [x0 + p, y], [x0 + p, y + d - 3], [x0 + p + q, y + d - 3], [x0 + p + q, y + 2 * d],
                       [x0 + q, y + 2 * d], [x0 + q, y + d + 3], [x0, y + d + 3]], 1.2), "$paper")
        r.rect(x0 + q + 1.5, y + d - 1, p - 3, 7, "$paper.shade", stroke="none")
    part(r, J, "rope")
    hw = P["post"][1] - 2
    puff(r, sweep((hw, t1 - 5, t1 + 7, 3), 2), 5, "$rope", stroke="none")
    for x in (-36, -18, 0, 18, 36):
        puff(r, [[x - 1, t1 - 3], [x + 5, t1 - 3], [x + 1, t1 + 5], [x - 5, t1 + 5]], 1.5, "$rope.shade",
             stroke="none")
    _, rw, lh = P["lantern"]
    for s, pid in ((-1, "l"), (1, "r")):
        part(r, J, f"lantern_{pid}")
        cx = J[f"lantern_{pid}"][0]
        r.rrect(cx - 6.5, yt - lh * 0.5, 13, lh * 0.5, 4, "$stone")
        r.rrect(cx - 12, yt - 9, 24, 10, 4, "$stone")
        r.rrect(cx - 10.5, yt - lh * 0.8, 21, lh * 0.42, 5, "$stone")
        r.circle(cx, yt - lh + 2, 5, "$stone")
        puff(r, at(mirror([[4, yt - lh + 3], [rw, yt - lh * 0.75], [rw - 2, yt - lh * 0.68]]), cx),
             [3, 4, 3, 3, 4, 3], "$stone")
        part(r, J, f"lamp_{pid}")
        cy = J[f"lamp_{pid}"][1] + 3
        for name, fill in ((None, "$window"), ("on", "$light")):
            if name:
                r.draw(name)
            r.rrect(cx - 5.5, cy - 6, 11, 13, 4, fill, stroke="none")
        r.draw()


# simple -------------------------------------------------------------------------------------------------------------

def draw_simple(r, J, P):
    w0, w1, ys, yt = P["tiers"]
    part(r, J, "body")
    r.poly(mirror([[w1, yt], [w1, ys], [w0, ys], [w0, 0]]), "$stone")
    r.poly([[-w0, ys + 2.3], [w0, ys + 2.3], [w0, 0], [-w0, 0]], "$stone.shade", stroke="none")
    part(r, J, "gate")
    for s in (-1, 1):
        r.poly(post(P, s), "$gate")
    tw, t0, t1 = P["tie"]
    r.rect(-tw, t0, 2 * tw, t1 - t0, "$gate")
    r.rect(-8, P["lintel"][2] - 3, 16, t0 - P["lintel"][2] + 6, "$gate")
    for s in (-1, 1):
        r.poly(post(P, s, 0.2, 1), "$gate.shade", stroke="none")
        r.poly(post(P, s, y0=yt - 13), "$cap", stroke="none")

    def bent(beam, slant):
        hw, y0, y1, lift = beam
        k = hw * 0.55
        return mirror([[k, y0], [hw + slant, y0 - lift], [hw, y1 - lift], [k, y1]])
    hw, y0, y1, lift = P["lintel"]
    r.poly(bent(P["lintel"], 0), "$gate")
    r.poly([[hw * 0.55, y1 - 5.5], [hw, y1 - lift - 5.5], [hw, y1 - lift], [hw * 0.55, y1], [-hw * 0.55, y1],
            [-hw * 0.55, y1 - 5.5]], "$gate.shade", stroke="none")
    r.poly(bent(P["cap"], 4), "$cap")
    r.rect(-10, -137, 20, 25, "$gold", r=1.5, stroke="none")
    r.rect(-4, -131, 8, 13, "$cap", stroke="none")
    for i, s in ((1, -1), (2, 1)):
        part(r, J, f"shide_{i}")
        x, y, w, h = P["shide"]
        r.poly(zigzag(s * x, y, w, h), "$paper")
        fold(r, s * x, y, w, h)
    part(r, J, "rope")
    hx = P["post"][1] - 1
    r.poly([[-hx, t1 - 7], [0, t1 - 4], [hx, t1 - 7], [hx, t1 + 3], [0, t1 + 7], [-hx, t1 + 3]], "$rope",
           stroke="none")
    for x in (-31, -16, 0, 16, 31):
        r.poly([[x, t1 - 4], [x + 6, t1 - 4], [x + 1, t1 + 4], [x - 5, t1 + 4]], "$rope.shade", stroke="none")
    _, rw, lh = P["lantern"]
    for pid in "lr":
        part(r, J, f"lantern_{pid}")
        cx = J[f"lantern_{pid}"][0]
        r.poly(at(mirror([[5, yt - lh * 0.5], [6.5, yt]]), cx), "$stone")
        r.poly(at(mirror([[9, yt - 8], [12, yt]]), cx), "$stone")
        r.poly(at(mirror([[9, yt - lh * 0.8], [9, yt - lh * 0.46], [12, yt - lh * 0.46], [9, yt - lh * 0.36]]), cx),
               "$stone")
        r.poly(at(mirror([[0.5, yt - lh - 3], [5, yt - lh + 3], [3, yt - lh + 9]]), cx), "$stone")
        r.poly(at(mirror([[4, yt - lh + 6], [rw, yt - lh * 0.75], [rw - 1, yt - lh * 0.66]]), cx), "$stone")
        r.poly(at([[4, yt - lh + 6], [rw, yt - lh * 0.75], [rw - 1, yt - lh * 0.66], [-2, yt - lh * 0.66]], cx),
               "$stone.shade", stroke="none")
        part(r, J, f"lamp_{pid}")
        cy = J[f"lamp_{pid}"][1] + 3
        for name, fill in ((None, "$window"), ("on", "$light")):
            if name:
                r.draw(name)
            r.rect(cx - 5, cy - 5, 10, 10, fill, stroke="none")
        r.draw()


# professional -------------------------------------------------------------------------------------------------------

def draw_professional(r, J, P):
    w0, w1, ys, yt = P["tiers"]
    part(r, J, "body")
    r.rrect(-w0, ys, 2 * w0, -ys, 0.8, "$stone")
    r.rrect(-w1, yt, 2 * w1, ys - yt, 0.8, "$stone")
    r.rect(-w0 + 0.6, -3, 2 * w0 - 1.2, 3, "$stone.shade", stroke="none")
    r.rect(-w1 + 0.6, ys - 2.8, 2 * w1 - 1.2, 2.8, "$stone.shade", stroke="none")
    part(r, J, "gate")
    tw, t0, t1 = P["tie"]
    hw, y0, y1, lift = P["lintel"]
    r.rect(-tw, t0, 2 * tw, t1 - t0, "$gate")
    r.rect(-tw, t1 - 3, 2 * tw, 3, "$gate.shade", stroke="none")
    for s in (-1, 1):
        r.poly(post(P, s), "$gate")
        r.poly(post(P, s, 0.35, 1), "$gate.shade", stroke="none")
        r.poly(post(P, s, -0.72, -0.2, -92, -44), "$gate.light", stroke="none")
        r.poly(post(P, s, -1.25, 1.25, yt - 12, yt), "$cap")
        r.rect(s * 57.5 - 2.5, t0 - 3, 5, 4, "$gate")
    r.rect(-4.5, y1 - 2, 9, t0 - y1 + 4, "$gate")
    r.poly(sweep(P["lintel"], 2.6, n=16), "$gate")
    r.poly(sweep((hw, y1 - 3, y1, lift), 2.6, n=16), "$gate.shade", stroke="none")
    r.poly(sweep(P["cap"], 2.6, n=16, slant=2.5), "$cap")
    r.poly(sweep((78, P["cap"][1] + 1.6, P["cap"][1] + 4.4, 6.2), 2.6, n=16)[:9]
           + sweep((78, P["cap"][1] + 1.6, P["cap"][1] + 4.4, 6.2), 2.6, n=16)[-9:], "$cap.light", stroke="none")
    r.rect(-8, y1 + 1, 16, 20, "$gold", r=0.8)
    r.rect(-4.5, y1 + 4.5, 9, 13, "$cap", stroke="none")
    for i, s in ((1, -1), (2, 1)):
        part(r, J, f"shide_{i}")
        x, y, w, h = P["shide"]
        r.poly(zigzag(s * x, y, w, h), "$paper")
        d, q = h / 3, w * 0.22
        for k in (1, 2):
            r.rect(s * x - w / 2 + q * k + 0.4, y + d * k + 2.2, w * 0.56 - 0.8, 2.8, "$paper.shade", stroke="none")
    part(r, J, "rope")
    hx = P["post"][1] - 3
    rope = (hx, t1 - 0.5, t1 + 6.5, 4)
    r.poly(sweep(rope, 2, n=16), "$rope")
    for i in range(-4, 5):
        x = i * 9.4
        y = t1 + 3 - 4 * (x / hx) ** 2
        r.poly([[x - 0.2, y - 3], [x + 3, y - 3], [x + 0.4, y + 3], [x - 2.8, y + 3]], "$rope.shade", stroke="none")
    _, rw, lh = P["lantern"]
    for pid in "lr":
        part(r, J, f"lantern_{pid}")
        cx = J[f"lantern_{pid}"][0]
        r.poly(at(mirror([[4, yt - lh * 0.52], [4.4, yt - 5]]), cx), "$stone")
        r.rect(cx + 1.4, yt - lh * 0.46, 2.8, lh * 0.46 - 6, "$stone.shade", stroke="none")
        r.poly(at(mirror([[7, yt - 6], [10, yt - 3], [10, yt]]), cx), "$stone")
        r.rect(cx - 7.5, yt - lh * 0.74, 15, lh * 0.24, "$stone")
        r.poly(at(mirror([[10.5, yt - lh * 0.52], [10.5, yt - lh * 0.47], [5, yt - lh * 0.4]]), cx), "$stone")
        r.poly(at(mirror([[0.4, yt - lh], [2.8, yt - lh + 4.5], [1.8, yt - lh + 8]]), cx), "$stone")
        roof = [[2.5, yt - lh + 7], [6, yt - lh * 0.82], [rw - 1, yt - lh * 0.765], [rw + 0.5, yt - lh * 0.79],
                [rw, yt - lh * 0.71]]
        r.poly(at(mirror(roof), cx), "$stone")
        r.poly(at([[rw * 0.3, yt - lh * 0.84], [6, yt - lh * 0.82], [rw - 1, yt - lh * 0.765], [rw - 0.5, yt - lh * 0.715],
                   [2, yt - lh * 0.715]], cx), "$stone.shade", stroke="none")
        part(r, J, f"lamp_{pid}")
        cy = J[f"lamp_{pid}"][1] - 1
        for name, fill in ((None, "$window"), ("on", "$light")):
            if name:
                r.draw(name)
            r.rect(cx - 4.4, cy - 4, 8.8, 8.6, fill, stroke="none")
            r.rect(cx - 1.5, cy - 4, 3, 8.6, "$stone", stroke="none")
        r.draw()


COLOURS = {
    "rounded": {"gate": "#f0452e", "cap": "#5b6270", "stone": "#aab3bf", "rope": "#ffd23f", "paper": "#ffffff",
                "gold": "#ffd23f", "window": "#4a4f5a", "light": "#ffe27a", "line": "#5c1610"},
    "simple": {"gate": "#e8503a", "cap": "#5b6270", "stone": "#aab3bd", "rope": "#ffd23f", "paper": "#ffffff",
               "gold": "#ffd23f", "window": "#4a4f5a", "light": "#ffe27a", "line": "#8c2a1c"},
    "professional": {"gate": "#cb4a37", "cap": "#59606b", "stone": "#a9adb3", "rope": "#d9b25a", "paper": "#fbfaf6",
                     "gold": "#e2b843", "window": "#3b4048", "light": "#f6d676", "line": "#541d15"},
}
GLOW = {"rounded": "#ffe27a", "simple": "#ffe27a", "professional": "#f6d676"}
GLOW_R = {"rounded": 21, "simple": 18, "professional": 17}
BREEZE = {"rounded": (-14, -10), "simple": (-20, -14), "professional": (-20, -14)}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat log posts under a pillowy lintel",
        "simple": "cut-card beams of straight facets, one straight-chord shade per block",
        "professional": "slim leaning posts at real ratios, a lintel that sweeps up at its ends, twisted rope"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Shinto shrine", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})

    def pose(lamp, a, b):
        return {"lamp_l": {"swap": lamp}, "lamp_r": {"swap": lamp}, "shide_1": {"rotate": a}, "shide_2": {"rotate": b}}
    r.state("off", pose("plain", 0, 0))
    r.state("on", pose("on", 0, 0))
    r.state("breeze", pose("plain", *BREEZE[style]))
    for pid, name in (("lamp_l", "glow"), ("lamp_r", "glow_2")):
        x, y = J[pid]
        r.glow((x, y + 2), GLOW_R[style], GLOW[style], states=("on",), rays=0, pid=name, parent="body", z=-5)
    r.data["description"] = (f"{style.capitalize()} Shinto shrine entrance, seen face-on: {LOOK[style]}; a vermilion "
                             "torii gate with a dark cap beam and a gold-framed plaque, a straw rope with two white "
                             "zigzag paper streamers, two grey stone lanterns, low stone steps. States off (rest) / "
                             "on (both lanterns lit and glowing) / breeze (the paper streamers blow aside).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "shinto_shrine"),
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
        sheet.save(os.path.join(a.out, f"shinto_shrine-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
