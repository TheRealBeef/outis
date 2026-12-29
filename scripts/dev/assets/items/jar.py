#!/usr/bin/env python3
"""Jar in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making assets prompt):
SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A clear glass storage jar with a screw lid,
seen from the side and a touch from above.

- ``SKELETON``: body (root: the glass, standing on y 0) + contents (empty / jam / cookies) + glare (front of the
  glass) + lid (joint at the middle of its lower edge) + inside (drawing-less: the jar's floor, where a scene
  puts a thing in); r.wear adds the hand's own grip part;
- states closed / lifted (lid held above the mouth) / open (lid lying beside the jar);
- variants contents empty / jam / honey / cookies, lid_colour red / blue / green / gold.

    python scripts/dev/assets/items/jar.py --out <folder>                 # every style: check sheets
    python scripts/dev/assets/items/jar.py --style simple --save          # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the jar. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, even, fillet, in_px, soft  # noqa: E402

META = dict(id="jar", name="jar", emoji="1FAD9", group="food_drink", subgroup="dishware", tier=2, kind="object",
            template="object_rigid", drawn="side", main="glass", size_cm={"h": 14, "w": 10},
            tags=["jar", "glass", "lid", "container", "storage", "jam", "honey", "cookies", "preserve", "kitchen"],
            aliases=["glass jar", "jam jar", "cookie jar", "honey jar", "mason jar"])

SKELETON = {"body": (None, 0), "contents": ("body", 1), "glare": ("body", 2), "lid": ("body", 3),
            "inside": ("body", 1)}

# W glass half width, H mouth height, N neck half width, S shoulder height, ry mouth depth, i wall, b base,
# L lid half width, lh lid skirt height, over = how far the skirt reaches below the mouth, fill = contents level
PROPS = {
    "rounded": {"W": 50, "H": 112, "N": 36, "S": 84, "ry": 8, "i": 8, "b": 11, "L": 43, "lh": 20, "over": 13,
                "fill": 70},
    "simple": {"W": 48, "H": 114, "N": 35, "S": 90, "ry": 8, "i": 7, "b": 9, "L": 40, "lh": 19, "over": 13,
               "fill": 74},
    "professional": {"W": 47, "H": 118, "N": 36, "S": 93, "ry": 7, "i": 4.5, "b": 8, "L": 39.5, "lh": 17,
                     "over": 13, "fill": 76},
}


def joints(P):
    return {"body": (0, 0), "contents": (0, -P["b"]), "glare": (0, -P["S"] / 2), "lid": (0, -P["H"] + P["over"]),
            "inside": (0, -P["b"] - 2), "grip": (0, -P["S"] * 0.5)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std={"body": "body"}.get(pid), z=z)


def outline(P, inset=0.0, base=0.0):
    """Rough corners of the glass, bottom left round to the bottom right, ``inset`` inside the wall."""
    W, N = P["W"] - inset, P["N"] - inset
    top = -P["H"] + (0 if not inset else 4)
    return [(-W, -base), (-W, -P["S"] + inset * 0.4), (-N, -P["S"] - 11), (-N, top), (N, top), (N, -P["S"] - 11),
            (W, -P["S"] + inset * 0.4), (W, -base)]


def facet_oval(cx, cy, rx, ry, n=10):
    return [(round(cx - rx * math.cos(math.tau * j / n), 2), round(cy - ry * math.sin(math.tau * j / n), 2))
            for j in range(n)]


def below(y):
    return [(-300, y), (300, y), (300, 60), (-300, 60)]


def right_of(x_top, x_bot, y_top=-300):
    return [(x_top, y_top), (300, y_top), (300, 60), (x_bot, 60)]


COOKIES = [(-0.47, 0.26, -8), (0.47, 0.25, 9), (0.0, 0.4, 3), (-0.48, 0.57, 12), (0.48, 0.56, -9),
           (0.02, 0.73, -5), (-0.47, 0.92, -13), (0.47, 0.9, 11)]


def cookies(r, P, draw):
    """Eight cookies heaped in the jar, lowest first; draw(cx, cy, rx, ry, tilt) puts one down."""
    w, y0, h = P["W"] - P["i"] - 2, -P["b"] - 1, P["fill"] - P["b"]
    rx, ry = w * 0.5, h * 0.165
    for fx, fy, tilt in COOKIES:
        draw(fx * w, y0 - fy * h, rx, ry, tilt)


def draw_rounded(r, J, P):
    W, H, N, ry, i, b, L, lh = (P[k] for k in ("W", "H", "N", "ry", "i", "b", "L", "lh"))
    hull = soft(outline(P), [20, 18, 6, 2, 2, 6, 18, 20], 60)
    inner = soft(outline(P, i, b), [13, 12, 4, 1, 1, 4, 12, 13], 60)
    part(r, J, "body")
    r.poly(hull, "$glass", smooth=True)
    r.ellipse(0, -H, N + 3, ry, "$glass")
    r.poly(inner, "$inner", smooth=True, stroke="none")
    r.ellipse(0, -H, N - 4, ry - 3.5, "$glass.shade", stroke="none")
    part(r, J, "contents")
    xr, yb = W - i, -b

    def soft_band(top):
        """A soft shade band down the right wall, from ``top`` to the floor."""
        return soft([(xr * 0.72, top), (xr, top), (xr, yb - 9), (xr - 8, yb), (xr * 0.36, yb), (xr * 0.6, yb - 16)],
                    [6, 1, 5, 6, 6, 16], 40)
    band = soft_band(-P["S"] + 9)
    r.poly(band, "$inner.shade", smooth=True, stroke="none")
    r.draw("jam")
    r.poly(clip(inner, below(-P["fill"])), "$fill", stroke="none")
    r.poly(soft_band(-P["fill"]), "$fill.shade", smooth=True, stroke="none")
    r.ellipse(0, -P["fill"], W - i, 6, "$fill.light", stroke="none")
    r.draw("cookies")

    def one(x, y, rx, h, tilt):
        r.ellipse(x, y + 4.5, rx, h, "$cookie.shade", rotate=tilt, stroke="none")
        r.ellipse(x, y, rx, h, "$cookie", rotate=tilt, stroke="none")
        for dx, dy in ((-0.45, -0.1), (0.1, 0.3), (0.5, -0.2)):
            r.ellipse(x + dx * rx, y + dy * h + dx * rx * math.tan(math.radians(tilt)), 3, 2.6, "$chip", stroke="none")
    cookies(r, P, one)
    r.draw()
    part(r, J, "glare")
    part(r, J, "lid")
    y1 = -H + P["over"]
    top = y1 - lh - 5
    lid = soft([(-L, y1), (-L, top), (L, top), (L, y1)], [9, 13, 13, 9], 44)
    r.poly(lid, "$lid", smooth=True)
    r.poly(soft([(L * 0.68, top + 3), (L - 1, top + 9), (L - 1, y1 - 5), (L - 6, y1 - 1), (L * 0.4, y1 - 1),
                 (L * 0.6, y1 - 8)], [4, 6, 4, 3, 4, 8], 32), "$lid.shade", smooth=True, stroke="none")


def draw_simple(r, J, P):
    W, H, N, ry, i, b, L, lh = (P[k] for k in ("W", "H", "N", "ry", "i", "b", "L", "lh"))
    hull = fillet(outline(P), [6, 4, 2, 0, 0, 2, 4, 6], 3)
    inner = fillet(outline(P, i, b), [4, 3, 1, 0, 0, 1, 3, 4], 3)
    a, z = (-W * 0.2, 8), (W * 1.1, -P["S"] * 0.92)
    part(r, J, "body")
    r.poly(hull, "$glass")
    r.poly(facet_oval(0, -H, N + 3, ry), "$glass")
    r.poly(inner, "$inner", stroke="none")
    r.poly(facet_oval(0, -H, N - 3, ry - 3), "$glass.shade", stroke="none")
    body = clip(inner, below(-P["S"] - 1))
    part(r, J, "contents")

    def cut(pts, slot):
        lit, dark = chord_split(pts, a, z, least=6)
        r.poly(lit, f"${slot}", stroke="none")
        if dark:
            r.poly(dark, f"${slot}.shade", stroke="none")
    _lit, dark = chord_split(body, a, z, least=6)
    r.poly(dark, "$inner.shade", stroke="none")
    r.draw("jam")
    cut(clip(inner, below(-P["fill"])), "fill")
    r.poly(facet_oval(0, -P["fill"], W - i, 6), "$fill.light", stroke="none")
    r.draw("cookies")

    def one(x, y, rx, h, tilt):
        t = math.radians(tilt)
        pts = [(x + (px - x) * math.cos(t) - (py - y) * math.sin(t),
                y + (px - x) * math.sin(t) + (py - y) * math.cos(t))
               for px, py in facet_oval(x, y, rx, h, 8)]
        r.poly([(px, py + 4.5) for px, py in pts], "$cookie.shade", stroke="none")
        r.poly(pts, "$cookie", stroke="none")
        for dx, dy in ((-0.45, -0.1), (0.1, 0.3), (0.5, -0.2)):
            r.rect(x + dx * rx - 2.5, y + dy * h + dx * rx * math.tan(t) - 2, 5, 4, "$chip", stroke="none")
    cookies(r, P, one)
    r.draw()
    part(r, J, "glare")
    part(r, J, "lid")
    y1 = -H + P["over"]
    top = y1 - lh
    lid = fillet([(-L, y1), (-L, top), (-L + 7, top - 6), (L - 7, top - 6), (L, top), (L, y1)], [3, 1, 2, 2, 1, 3], 2)
    lit, dark = chord_split(lid, (L * 0.2, y1 + 3), (L * 0.85, top - 9), least=5)
    r.poly(lid, "$lid")
    if dark:
        r.poly(dark, "$lid.shade", stroke="none")


def draw_professional(r, J, P):
    W, H, N, ry, i, b, L, lh = (P[k] for k in ("W", "H", "N", "ry", "i", "b", "L", "lh"))
    hull = fillet(outline(P), [9, 13, 5, 0, 0, 5, 13, 9], 5)
    inner = fillet(outline(P, i, b), [7, 11, 4, 0, 0, 4, 11, 7], 5)
    part(r, J, "body")
    r.poly(hull, "$glass")
    r.ellipse(0, -H, N + 2, ry, "$glass")
    r.poly(inner, "$inner", stroke="none")
    r.ellipse(0, -H, N - 2, ry - 2, "$glass.shade")
    for y in (-H + 11, -H + 16.5):
        r.poly([(-N, y), (N, y + 1.5), (N, y + 3.5), (-N, y + 2)], "$glass.shade", stroke="none")
    body = clip(inner, below(-P["S"] - 4))
    side = right_of(W * 0.62, W * 0.62)
    part(r, J, "contents")
    r.poly(clip(body, side), "$inner.shade", stroke="none")
    r.ellipse(0, -b - 5, W - i - 6, 4, "$inner.shade", stroke="none")
    r.draw("jam")
    jam = clip(inner, below(-P["fill"]))
    r.poly(jam, "$fill")
    r.poly(clip(jam, side), "$fill.shade", stroke="none")
    r.ellipse(0, -P["fill"], W - i, 5, "$fill.light", stroke="none")
    r.draw("cookies")

    def one(x, y, rx, h, tilt):
        r.ellipse(x, y + 3.6, rx, h, "$cookie.shade", rotate=tilt)
        r.ellipse(x, y, rx, h, "$cookie", rotate=tilt, stroke="none")
        for dx, dy in ((-0.6, 0.0), (-0.2, -0.45), (0.05, 0.4), (0.35, -0.2), (0.65, 0.15)):
            r.ellipse(x + dx * rx, y + dy * h + dx * rx * math.tan(math.radians(tilt)), 2.3, 1.8, "$chip",
                      stroke="none")
    cookies(r, P, one)
    r.draw()
    part(r, J, "glare")
    x, y0, y1 = -W * 0.74, -P["S"] + 9, -P["S"] * 0.36
    r.poly(even([(x, y0), (x + 6, y0 - 1), (x + 5, y1), (x + 1.5, y1)], 4), "#ffffff", smooth=True, stroke="none")
    part(r, J, "lid")
    y1 = -H + P["over"]
    top = y1 - lh
    skirt = fillet([(-L, y1), (-L, top), (L, top), (L, y1)], [3, 0, 0, 3], 4)
    r.poly(skirt, "$lid")
    r.ellipse(0, top, L, 6, "$lid")
    r.poly(clip(skirt, right_of(L * 0.62, L * 0.62)), "$lid.shade", stroke="none")
    for k in range(-5, 5):
        gx = L * math.sin(math.radians(k * 15 + 3))
        r.rect(gx - 0.9, top + 7.5, 1.8, lh - 10, "$lid.shade", r=0.6, stroke="none")
    r.ellipse(0, top - 0.6, L - 5, 3.6, "$lid.light", stroke="none")


COLOURS = {
    "rounded": {"glass": "#c6e6ff", "inner": "#eaf6ff", "inner_shade": "#b2d3ee", "lid": "#e8443a", "fill": "#e8443a",
                "cookie": "#d99a4e", "chip": "#5d4037", "line": "#22384f"},
    "simple": {"glass": "#cbe7fb", "inner": "#e8f4fd", "inner_shade": "#b2d0e8", "lid": "#e8443a", "fill": "#e8443a",
               "cookie": "#d99a4e", "chip": "#5d4037", "line": "#3f5d7a"},
    "professional": {"glass": "#d3e6f4", "inner": "#ebf4fa", "inner_shade": "#b9cfdf", "lid": "#c94a3f",
                     "fill": "#b8433c", "cookie": "#cf9f6e", "chip": "#5d4037", "line": "#34485c"},
}
LID = {"blue": ("#3d8bff", "#3d8bff", "#3a7cc4"), "green": ("#5cc46a", "#5cc46a", "#4e9a58"),
       "gold": ("#f0b040", "#ffd23f", "#e2b843")}
HONEY = ("#ffb52e", "#ffb52e", "#dfa03a")
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky soft jar with a fat round lid",
        "simple": "a straight-sided jar with cut corners and one chord shade",
        "professional": "a thin-walled jar with a screw neck, a ribbed lid and a white gloss streak"}


def build(style: str) -> Rig:
    P, k = PROPS[style], list(DRAW).index(style)
    J = joints(P)
    r = Rig("Jar", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    part(r, J, "inside")
    r.view("side", {})
    r.state("closed", {"lid": {"x": 0, "y": 0, "rotate": 0}})
    r.state("lifted", {"lid": {"x": in_px(12), "y": in_px(-34), "rotate": 14}})
    r.state("open", {"lid": {"x": in_px(P["W"] + P["L"] + 20), "y": in_px(P["H"] - P["over"]), "rotate": 0,
                               "arc": in_px(P["H"] + 20)}})
    r.variant("contents", "empty", colours={})
    r.variant("contents", "jam", swaps={"contents": "jam"})
    r.variant("contents", "honey", swaps={"contents": "jam"}, colours={"fill": HONEY[k]})
    r.variant("contents", "cookies", swaps={"contents": "cookies"})
    r.variant("lid_colour", "red", colours={"lid": COLOURS[style]["lid"]})
    for name, cols in LID.items():
        r.variant("lid_colour", name, colours={"lid": cols[k]})
    r.wear("hand_r", "centre", fit="held", spot=J["grip"])
    r.data["description"] = (f"{style.capitalize()} glass jar with a screw lid, side view: {LOOK[style]}. States "
                             "closed / lifted (lid held above the mouth) / open (lid lying beside the jar); the "
                             "lid goes over the rim and down by itself. Contents empty / jam / honey / cookies; lid_colour "
                             "red / blue / green / gold. Part inside = the jar's floor: attach a small thing there "
                             "to put it in. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "jar"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"jar-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
