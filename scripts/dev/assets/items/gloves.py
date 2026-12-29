#!/usr/bin/env python3
""""gloves" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) = the near glove, glove_l = the far glove behind it, wear (drawing-less: the
  wrist of the worn drawing, lands on the wearer's wrist joint);
- ``PROPS``: per style the hand proportions (the frame of waving_hand's ``fingers``), the cuff and the worn mitt;
- ``draw_<style>`` one upright glove, ``worn_<style>`` one glove hanging from a wrist (side: thumb forward,
  front: thumb over the middle, so one drawing suits both hands);
- ``build(style)``: skeleton + drawings + views (front, side) + states (pair, single, one) + colour variants.

    python scripts/dev/assets/items/gloves.py --out <dir>            # every style: check sheets (no save)
    python scripts/dev/assets/items/gloves.py --style simple --save

A pair of red knitted gloves with cream ribbed cuffs, fingers up, leaning apart in a V with the thumbs outside.
Rig coords: y down, ground at y 0, x 0 under the pair's centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, _moved, bounds, fillet, shade_split, soft, spline, thick  # noqa: E402
from waving_hand import box, finger_quad, fingers, hand_outline  # noqa: E402

META = dict(id="gloves", name="gloves", emoji="1F9E4", group="objects", subgroup="clothing",
            tags=["gloves", "glove", "winter gloves", "knitted gloves", "hand", "warm", "winter", "cold", "clothing",
                  "wearable", "pair"],
            kind="object", template="object_rigid", drawn="front", main="glove", tier=2)
REAL_L = 25.0

SKELETON = {"body": (None, 0, "body"), "glove_l": ("body", -1, None)}

# pw / ph palm, wh / ww wrist, fw finger width, fl / fan finger lengths / angles, th thumb (length, width, angle, up);
# cuff: (width at the hand, at the hem, height); tilt / dx: how far each glove leans and stands from the middle;
# worn: (width, length below the wrist, cuff width, cuff height); cover: worn width / the person's hand width
PROPS = {
    "rounded": {"pw": 84, "ph": 60, "wh": 34, "ww": 62, "fw": 23, "fl": (30, 42, 46, 38), "fan": (-20, -7, 6, 19),
                "th": (36, 25, 56, 0.34), "rr": 26, "cuff": (76, 80, 36), "tilt": 15, "dx": 52,
                "worn": (88, 84, 74, 34), "cover": 1.45},
    "simple": {"pw": 78, "ph": 62, "wh": 32, "ww": 56, "fw": 19, "fl": (36, 48, 52, 44), "fan": (-15, -5, 5, 14),
               "th": (40, 21, 52, 0.32), "rr": 6, "cuff": (64, 74, 36), "tilt": 14, "dx": 49,
               "worn": (80, 104, 66, 36), "cover": 1.5},
    "professional": {"pw": 74, "ph": 70, "wh": 38, "ww": 52, "fw": 17, "fl": (44, 58, 63, 56),
                     "fan": (-10, -3, 3, 10), "th": (46, 19, 42, 0.30), "rr": 12, "cuff": (56, 60, 42), "tilt": 13,
                     "dx": 45, "worn": (78, 96, 56, 42), "cover": 1.4},
}

COLOURS = {
    "rounded": {"glove": "#e8443a", "cuff": "#fff3dc", "line": "#5a1410"},
    "simple": {"glove": "#e8443a", "cuff": "#fff3dc", "line": "#8c2119"},
    "professional": {"glove": "#c94a3f", "cuff": "#f8efdc", "line": "#571d18"},
}
VARIANTS = {
    "rounded": {"blue": ("#3d8bff", "#143468"), "green": ("#5cc46a", "#1f4a24"), "grey": ("#9aa3ad", "#2f3a48")},
    "simple": {"blue": ("#3d8bff", "#1f4f9c"), "green": ("#5cc46a", "#2c6b37"), "grey": ("#9aa3ad", "#46505c")},
    "professional": {"blue": ("#3a7cc4", "#1a3858"), "green": ("#4e9a58", "#1f4425"), "grey": ("#9b9ea3", "#3d4147")},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Pen:
    """Draws one glove given in upright coords (x right, y down, hem at 0, thumb on the right) on the rig:
    mirrored by ``side``, leaned outward by ``tilt`` degrees, moved to ``dx``."""

    def __init__(self, r, side=1, tilt=0.0, dx=0.0):
        a = math.radians(tilt * side)
        self.r, self.side, self.dx = r, side, dx
        self.c, self.s = math.cos(a), math.sin(a)

    def pts(self, pts):
        out = []
        for x, y in pts:
            x *= self.side
            out.append((round(x * self.c - y * self.s + self.dx, 2), round(x * self.s + y * self.c, 2)))
        return out

    def poly(self, pts, fill, **kw):
        if pts:
            self.r.poly(self.pts(pts), fill, **kw)

    def capsule(self, a, b, rad, fill, **kw):
        a, b = self.pts([a, b])
        self.r.capsule(a, b, rad, fill=fill, **kw)

    def shade(self, pts, a, b, fill, least=6):
        """The straight-chord shade, always on the lower right of the drawing whichever way the glove is turned."""
        q = self.pts(pts)
        _lit, dark = shade_split(q, *self.pts([a, b]), least=least)
        if dark:
            self.r.poly(dark, fill, stroke="none")


def cuff_outline(w0, w1, h, y0=0.0):
    """The cuff from its hem (width w1, y0) up to the hand (width w0)."""
    return [(-w0 / 2, y0 - h), (w0 / 2, y0 - h), (w1 / 2, y0), (-w1 / 2, y0)]


def ribs(pen, w, y0, y1, n, thickness):
    for i in range(n):
        x = w * ((i + 1) / (n + 1) - 0.5)
        pen.capsule((x, y0), (x, y1), thickness / 2, "$cuff.shade", stroke="none")


def draw_rounded(pen, P):
    pw, ph, wh = P["pw"], P["ph"], P["wh"]
    pen.poly(soft(box(-pw / 2, -wh - ph, pw / 2, -wh + 8), P["rr"], 40), "$glove", smooth=True)
    for b, t, w in fingers(P):
        pen.capsule(b, t, w / 2, "$glove")
    w0, w1, h = P["cuff"]
    pen.poly(soft(cuff_outline(w0, w1, h), 14, 40), "$cuff", smooth=True)
    ribs(pen, w1, -h + 12, -12, 3, 8)


def draw_simple(pen, P):
    pw, ph, wh, ww = P["pw"], P["ph"], P["wh"], P["ww"]
    palm = fillet([(-ww / 2, -wh + 4), (-pw / 2, -wh - ph * 0.5), (-pw / 2 + 5, -wh - ph), (pw / 2 - 5, -wh - ph),
                   (pw / 2, -wh - ph * 0.45), (ww / 2, -wh + 4)], P["rr"], 2)
    pen.poly(palm, "$glove")
    for b, t, w in fingers(P):
        pen.poly(fillet(finger_quad(b, t, w, w * 0.84), w * 0.15, 2), "$glove")
    e = pen.side
    pen.shade(palm, (e * pw * 0.02, -wh + 6), (e * (pw / 2 + 2), -wh - ph * 0.66), "$glove.shade")
    w0, w1, h = P["cuff"]
    cuff = fillet(cuff_outline(w0, w1, h), 4, 2)
    pen.poly(cuff, "$cuff")
    for i in range(3):
        x = (i - 1) * 0.25
        pen.poly([(x * w0 - 2.4, -h + 8), (x * w0 + 2.4, -h + 8), (x * w1 + 2.4, -7), (x * w1 - 2.4, -7)],
                 "$cuff.shade", stroke="none")


def draw_professional(pen, P):
    pw, ph, wh = P["pw"], P["ph"], P["wh"]
    pen.poly(fillet(hand_outline(P), 2.5, 3), "$glove")
    e = pen.side
    edge = [(e * x, y) for x, y in
            [(pw * 0.5, -wh - ph * 0.42), (pw * 0.46, -wh - ph * 0.1), (P["ww"] * 0.48, -wh + 2),
             (pw * 0.06, -wh + 2), (pw * 0.26, -wh - ph * 0.2)]] if e > 0 else \
        [(pw * 0.44, -wh - ph * 0.8), (pw * 0.46, -wh - ph * 0.45), (P["ww"] * 0.48, -wh + 2),
         (pw * 0.06, -wh + 2), (pw * 0.3, -wh - ph * 0.3)]
    pen.poly([(e * x, y) for x, y in spline(edge, 5)], "$glove.shade", stroke="none")
    for (b, _t, _w), k in zip(fingers(P)[1:4], (0.46, 0.42, 0.46)):
        pen.poly(thick([(b[0] * 0.92, b[1] + 6), (b[0] * 0.82, -wh - ph * k)], 3.4), "$glove.shade", stroke="none")
    w0, w1, h = P["cuff"]
    pen.poly(fillet(cuff_outline(w0, w1, h), 4, 3), "$cuff")
    ribs(pen, w1, -h + 6, -6, 5, 3.4)
    b, t, w = fingers(P)[2]
    q = [(b[0] + (t[0] - b[0]) * k + e * -w * 0.2, b[1] + (t[1] - b[1]) * k) for k in (0.35, 0.95)]
    pen.capsule(q[0], q[1], 1.9, "$glove.light", stroke="none")


# one worn glove in shares of its (width, length): the wrist at (0, 0), fingers down
SIDE = [(-0.34, -0.1), (-0.46, 0.28), (-0.45, 0.62), (-0.32, 0.9), (-0.08, 1.0), (0.12, 0.9), (0.2, 0.68),
        (0.34, 0.74), (0.48, 0.62), (0.46, 0.38), (0.36, 0.14), (0.32, -0.1)]
FRONT = [(-0.34, -0.1), (-0.48, 0.3), (-0.45, 0.66), (-0.27, 0.93), (0, 1.0), (0.27, 0.93), (0.45, 0.66),
         (0.48, 0.3), (0.34, -0.1)]


def scaled(shares, w, h, y0):
    return [(x * w, y0 + y * h) for x, y in shares]


def thumb_front(r, rad, y_top, y_tip, rim):
    """The thumb over the middle of a hand seen edge-on: its own tone inside a shade rim (no inner line)."""
    r.capsule((0, y_top), (0, y_tip), rad + rim, fill="$glove.shade", stroke="none")
    r.capsule((0, y_top), (0, y_tip), rad, fill="$glove", stroke="none")


def worn(r, style, P, front):
    """One glove hanging from a wrist at (0, y0): fingertips on y 0, the cuff above the wrist."""
    w, h, cw, ch = P["worn"]
    y0 = -h
    pen = Pen(r)
    if style == "rounded":
        if front:
            r.ellipse(0, y0 + h * 0.5, w * 0.48, h * 0.5, "$glove")
            thumb_front(r, w * 0.13, y0 + h * 0.2, y0 + h * 0.56, 8)
        else:
            r.ellipse(-w * 0.09, y0 + h * 0.5, w * 0.4, h * 0.5, "$glove")
            r.capsule((w * 0.18, y0 + h * 0.3), (w * 0.34, y0 + h * 0.56), w * 0.15, fill="$glove")
        pen.poly([(x, y + y0 + ch * 0.35) for x, y in soft(cuff_outline(cw, cw * 1.04, ch), 14, 40)], "$cuff",
                 smooth=True)
        for i in (-1, 0, 1):
            r.capsule((i * cw * 0.25, y0 - ch * 0.38), (i * cw * 0.25, y0 + ch * 0.05), 4, fill="$cuff.shade",
                      stroke="none")
        return
    if style == "simple":
        shares = [(-0.36, -0.05), (-0.48, 0.3), (-0.44, 0.92), (-0.36, 1.0), (0.36, 1.0), (0.44, 0.92), (0.48, 0.3),
                  (0.36, -0.05)] if front else \
            [(-0.36, -0.05), (-0.48, 0.3), (-0.44, 0.92), (-0.36, 1.0), (0.08, 1.0), (0.16, 0.92), (0.2, 0.62),
             (0.32, 0.74), (0.48, 0.66), (0.44, 0.24), (0.36, -0.05)]
        hull = fillet(scaled(shares, w, h, y0), 5, 2)
        r.poly(hull, "$glove")
        cut = ((-0.02, 1.04), (0.52, 0.5)) if front else ((-0.2, 1.04), (0.22, 0.6))
        _lit, dark = shade_split(hull, *scaled(cut, w, h, y0), least=6)
        if dark:
            r.poly(dark, "$glove.shade", stroke="none")
        if front:
            for d, fill in ((7, "$glove.shade"), (0, "$glove")):
                r.poly(fillet([(-w * 0.12 - d, y0), (w * 0.12 + d, y0), (w * 0.1 + d, y0 + h * 0.6 + d),
                               (-w * 0.1 - d, y0 + h * 0.6 + d)], 5, 2), fill, stroke="none")
        cuff = fillet(cuff_outline(cw * 1.1, cw, ch, y0 + ch * 0.3), 4, 2)
        r.poly(cuff, "$cuff")
        for i in (-1, 0, 1):
            r.rect(i * cw * 0.25 - 2.4, y0 - ch * 0.48, 4.8, ch * 0.56, "$cuff.shade", stroke="none")
        return
    hull = spline(scaled(FRONT if front else SIDE, w, h, y0), 6)
    r.poly(hull, "$glove")
    if front:
        r.poly(spline(scaled([(0.3, 0.9), (0.44, 0.64), (0.46, 0.32), (0.35, 0.3), (0.3, 0.6)], w, h, y0), 5),
               "$glove.shade", stroke="none")
        thumb_front(r, w * 0.12, y0 + h * 0.1, y0 + h * 0.52, 4)
    else:
        for x in (-0.28, -0.12, 0.03):
            r.poly(thick(scaled([(x - 0.01, 0.55), (x, 0.88)], w, h, y0), 3.4), "$glove.shade", stroke="none")
        r.poly(thick(scaled([(0.2, 0.68), (0.16, 0.5), (0.18, 0.34)], w, h, y0), 3.4), "$glove.shade",
               stroke="none")
    r.capsule(*scaled([(-0.36, 0.3), (-0.36, 0.55)], w, h, y0), 1.9, fill="$glove.light", stroke="none")
    r.poly(fillet(cuff_outline(cw * 1.04, cw, ch, y0 + 6), 4, 3), "$cuff")
    for i in range(5):
        x = cw * ((i + 1) / 6 - 0.5)
        r.capsule((x, y0 + 1), (x, y0 + 1 - ch + 10), 1.7, fill="$cuff.shade", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "chunky pill fingers, a fat cream cuff with three ribs",
        "simple": "cut-card tapered fingers, a flared cream cuff, one straight-chord shade",
        "professional": "slim real-ratio fingers with stitched darts on the back, a fine-ribbed cream cuff, a hard "
                        "shade and a light streak"}


def centre(r, name):
    """The current part's drawing ``name`` stood on y 0 with x 0 in its middle."""
    shapes = r._cur["swaps"][name]["shapes"]
    x0, _y0, x1, y1 = bounds(shapes)
    shapes[:] = [_moved(sh, -(x0 + x1) / 2, -y1) for sh in shapes]


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Gloves", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.part("body", [0, 0], std="body", z=SKELETON["body"][1])
    DRAW[style](Pen(r, -1, P["tilt"], -P["dx"]), P)
    r.part("glove_l", [P["dx"], 0], parent="body", z=SKELETON["glove_l"][1])
    DRAW[style](Pen(r, 1, P["tilt"], P["dx"]), P)
    r.draw("none")
    r.draw()
    r.ground()
    r._cur = r.data["parts"][0]
    r.draw("single")
    DRAW[style](Pen(r, -1, P["tilt"], 0), P)
    centre(r, "single")
    r.draw("one")
    worn(r, style, P, True)
    r.draw("one@side")
    worn(r, style, P, False)
    r.draw()
    x0, y0, x1, y1 = bounds(r.shapes())
    probe = Rig("one", "object")
    probe.part("body", [0, 0])
    DRAW[style](Pen(probe), P)
    _a, top, _b, hem = bounds(probe.shapes())
    cm = REAL_L / (hem - top)
    r.view("front", {})
    r.view("side", {})
    for name, near, far in (("pair", "plain", "plain"), ("single", "single", "none"), ("one", "one", "none")):
        r.state(name, {"body": {"swap": near}, "glove_l": {"swap": far}})
        r.state(name + "@side", {"body": {"swap": near + "@side" if near == "one" else near},
                                 "glove_l": {"swap": far}})
    for word, (main, ink) in VARIANTS[style].items():
        r.variant("colour", word, colours={"glove": main, "line": ink})
    r.asset(style=style, size_cm={"h": round(cm * (y1 - y0), 1), "w": round(cm * (x1 - x0), 1), "d": 4}, **META)
    r.wear("hand_r", "joint", fit=P["cover"], spot=(0, -P["worn"][1]),
           pid="wear", pair=("hand_r", "hand_l"), pair_state="one")
    # worn, not held: without a follow of its own a thing on a hand keeps upright while the arm swings
    r.data["asset"]["wear"]["follow"] = "position_rotation"
    r.data["description"] = (
        f"{style.capitalize()} pair of red knitted gloves with cream ribbed cuffs, fingers up, leaning apart in a V: "
        f"{LOOK[style]}. States pair (at rest) / single (one glove on its own) / one (a glove hanging from a wrist, "
        "as worn); param colour blue / green / grey recolours the knit. "
        + r.wear_text().replace("Holdable", "Wearable").replace("puts it in the hand", "puts a glove on each hand"))
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                  "gloves"), help="folder for check sheets")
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
        sheet.save(os.path.join(a.out, f"gloves-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
