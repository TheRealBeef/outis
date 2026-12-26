#!/usr/bin/env python3
"""Thumbs up hand glyph in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, the whole hand: a fist with four curled fingers stacked on the knuckle side, the
  thumb straight up, a short wrist under it, the wrist on y 0), the same in every style; its default motion is
  ``float`` (a bob beside a character); pulse / shake suit too;
- ``PROPS``: proportions per style (finger rows, thumb, palm, wrist);
- ``draw_<style>(pen, P)``: that style's own shapes, drawn through a ``Pen`` so the same code draws the hand
  upright (main drawing) and turned over (the ``down`` drawing: thumbs down); shade and gloss are placed in
  world space after the turn, so the light stays top left in both;
- ``build(style)``: skeleton + drawing + metadata + states (up / down) + the skin_tone variants.

    python scripts/dev/assets/items/thumbs_up.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/thumbs_up.py --style simple --save

Styles differ by shape language: rounded = chunky overlapping blobs (a round palm, pill fingers, a fat pill
thumb), thick deep ink, flat with shade creases only; simple = cut-card blocks (square-ended finger bars, a
tapered faceted thumb) with one straight chord shading the lower right of each piece; professional = a slimmer
real-ratio hand (tapered fingers, a thumb with its nail), thin ink, a hard shade under each finger and a white
gloss streak on the top-left.
No face (an effect element can carry one). An effect next to a character: attach it beside the head ({"attach":
{"to": <id>, "part": "head", "point": "top", "at": [dx, dy]}}); it casts no ground shadow (items row). States
``up`` (rest) and ``down`` (thumbs down: the hand turned over). Nominal size h 20 cm: scale it in the scene.

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import colorsys
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, chord_split, crescent, even, fillet, half_turn  # noqa: E402
from _hands import effect_text, finish  # noqa: E402

META = dict(id="thumbs_up", name="thumbs up", emoji="1F44D", group="people_body", subgroup="hand-fingers-closed",
            tags=["hand", "thumbs up", "thumb", "like", "approve", "yes", "ok", "gesture", "effect", "symbol"],
            kind="prop", template="object_rigid", drawn="front", main="skin", tier=1)

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"rows": [(-97, 46, 12), (-75, 48, 12), (-53, 44, 12), (-32, 34, 11)], "fx0": -12,
                "thumb": ((-30, -98), (-22, -148), 18, 17), "palm": (-16, -64, 36, 42),
                "wrist": (-44, -6, -30, 14)},
    "simple": {"rows": [(-96, 44, 11), (-74, 46, 11), (-52, 42, 11), (-31, 33, 10)], "fx0": -14,
               "thumb": ((-30, -100), (-24, -156), 16, 12), "palm": (-17, -64, 34, 44),
               "wrist": (-42, -8, -26, 3)},
    "professional": {"rows": [(-100, 42, 10), (-80, 44, 10), (-60, 41, 10), (-41, 33, 9)], "fx0": -12,
                     "thumb": ((-28, -104), (-20, -160), 13, 10), "palm": (-14, -70, 30, 40),
                     "wrist": (-40, -10, -32, 8)},
}

SKIN = {"rounded": "#ffd23f", "simple": "#ffd23f", "professional": "#e2b843"}


class Pen:
    """Draws on the rig's current drawing through a map: ``flip`` turns the hand over (180 deg about ``c``)."""

    def __init__(self, r, flip=False, c=(0.0, 0.0)):
        self.r, self.flip, self.c = r, flip, c

    def p(self, x, y):
        if not self.flip:
            return (round(x, 2), round(y, 2))
        return (round(2 * self.c[0] - x, 2), round(2 * self.c[1] - y, 2))

    def pts(self, pts):
        return [self.p(x, y) for x, y in pts]

    def poly(self, pts, fill, **kw):
        return self.r.poly(self.pts(pts), fill, **kw)

    def capsule(self, a, b, r1, r2, fill, **kw):
        return self.r.capsule(self.p(*a), self.p(*b), r1, r2, fill=fill, **kw)

    def ellipse(self, cx, cy, rx, ry, fill, rotate=0, **kw):
        x, y = self.p(cx, cy)
        return self.r.ellipse(x, y, rx, ry, fill, rotate=rotate, **kw)


def part(r, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, [0.0, -80.0], parent=parent, std=pid, z=z)


def draw_rounded(pen, P):
    x0, x1, wy, wr = P["wrist"]
    pen.r.rrect(*_rect(pen, x0, wy, x1 - x0, -wy), wr, "$skin")
    cx, cy, rx, ry = P["palm"]
    pen.ellipse(cx, cy, rx, ry, "$skin")
    for y, xe, h in P["rows"]:
        pen.capsule((P["fx0"], y), (xe - h, y), h, h, "$skin")
    (bx, by), (tx, ty), w0, w1 = P["thumb"]
    pen.capsule((bx, by), (tx, ty), w0, w1, "$skin")
    rows = P["rows"]
    for (y0, e0, h0), (y1, e1, h1) in zip(rows, rows[1:]):
        ym = (y0 + y1) / 2
        e = min(e0, e1)
        pen.capsule((e - 26, ym), (e - 9, ym), 2.4, 2.4, "$skin.shade", stroke="none")
    y0, e0, h0 = rows[0]
    pen.capsule((bx + w0 - 2, y0 - h0 + 6), (bx + w0 + 22, y0 - h0 + 4), 2.4, 2.4, "$skin.shade", stroke="none")


def _rect(pen, x, y, w, h):
    """A rect's top-left + size after the pen's map (a turn keeps it axis-aligned)."""
    (ax, ay), (bx, by) = pen.p(x, y), pen.p(x + w, y + h)
    return min(ax, bx), min(ay, by), abs(bx - ax), abs(by - ay)


def _pieces_simple(P):
    """Simple's blocks in local coords (wrist, palm, finger bars, thumb), each with its corner radius."""
    x0, x1, wy, wr = P["wrist"]
    out = [fillet([(x0, wy), (x1, wy), (x1 - 2, 0), (x0 + 2, 0)], wr)]
    cx, cy, rx, ry = P["palm"]
    out.append(fillet([(cx - rx, cy - ry + 8), (cx - rx + 10, cy - ry), (cx + rx, cy - ry), (cx + rx, cy + ry),
                       (cx - rx + 8, cy + ry), (cx - rx, cy + ry - 10)], 3))
    for y, xe, h in P["rows"]:
        out.append(fillet([(P["fx0"], y - h), (xe - 3, y - h), (xe, y - h + 4), (xe, y + h - 4), (xe - 3, y + h),
                           (P["fx0"], y + h)], 2))
    (bx, by), (tx, ty), w0, w1 = P["thumb"]
    out.append(fillet([(bx - w0, by), (tx - w1, ty + 8), (tx - w1 + 7, ty), (tx + w1 - 7, ty), (tx + w1, ty + 8),
                       (bx + w0, by)], 2))
    return out


def draw_simple(pen, P):
    pieces = [pen.pts(pc) for pc in _pieces_simple(P)]
    xs = [p[0] for pc in pieces for p in pc]
    ys = [p[1] for pc in pieces for p in pc]
    gx0, gx1, gy0, gy1 = min(xs), max(xs), min(ys), max(ys)
    H = gy1 - gy0
    a, b = (gx0 - 4, gy0 + H * 0.98), (gx1 + 4, gy0 + H * 0.52)
    for pc in pieces:
        pen.r.poly(pc, "$skin")
        lit, dark = chord_split(pc, a, b, least=5)
        if dark:
            pen.r.poly(dark, "$skin.shade", stroke="none")
    rows = P["rows"]
    for (y0, e0, h0), (y1, e1, h1) in zip(rows, rows[1:]):
        ym, e = (y0 + y1) / 2, min(e0, e1)
        pen.poly([(e - 24, ym - 2.3), (e - 6, ym - 2.3), (e - 6, ym + 2.3), (e - 24, ym + 2.3)], "$skin.shade",
                 stroke="none")


def draw_professional(pen, P):
    x0, x1, wy, wr = P["wrist"]
    wrist = [(x0, wy - 10), (x1, wy - 10), (x1 + 2, 0), (x0 - 3, 0)]
    pen.poly(even(fillet(wrist, [0, 0, 3, 3]), 3), "$skin")
    cx, cy, rx, ry = P["palm"]
    pen.ellipse(cx, cy, rx, ry, "$skin")
    rows = P["rows"]
    for y, xe, h in rows:
        pen.capsule((P["fx0"], y), (xe - h, y + 1), h + 1, h - 1, "$skin")
    (bx, by), (tx, ty), w0, w1 = P["thumb"]
    pen.capsule((bx, by), (tx, ty), w0, w1, "$skin")
    pen.poly(even(fillet([(tx - w1 + 4, ty + 14), (tx - w1 + 5, ty - 5), (tx + w1 - 4, ty - 6),
                          (tx + w1 - 3, ty + 13)], 4), 2), "$nail", smooth=True)
    side = -1 if pen.flip else 1
    for y, xe, h in rows:
        yb, yt = y + side * (h - 0.8), y + side * (h - 6.0)
        xa, xb = P["fx0"] + 2, xe - h + 2
        pen.poly(even([(xa, yb), (xb, yb), (xb + 4, yb - side * 1.5), (xb + 2, yt + side * 0.8), (xb - 6, yt),
                       (xa, yt)], 2), "$skin.shade", smooth=True, stroke="none")
    mx, my = pen.p((bx + tx) / 2, (by + ty) / 2 + 6)
    pen.r.poly(crescent(mx, my, w1 - 2, (by - ty) / 2, -70, 70, 5), "$skin.shade", smooth=True, stroke="none")
    if not pen.flip:
        gx, gy = tx - w1 + 5, ty + 22
        pen.r.ellipse(gx, gy, 2.6, 11, "#ffffff", rotate=8, stroke="none", opacity=0.85)
    else:
        y, xe, h = rows[-1]
        gx, gy = pen.p(xe - h - 4, y + h - 4)
        pen.r.ellipse(gx, gy, 11, 2.4, "#ffffff", rotate=-4, stroke="none", opacity=0.85)


def ink(fill: str, style: str) -> str:
    """The style's outline ink for a fill: rounded deep (lightness about 0.2), simple mid-dark (about 0.30),
    professional the hue darkened (about x0.4)."""
    rr, gg, bb = (int(fill[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(rr, gg, bb)
    if style == "rounded":
        l2 = min(0.2, l * 0.5)
    elif style == "simple":
        l2 = min(0.32, l * 0.62)
    else:
        l2 = min(0.24, l * 0.42)
    r2, g2, b2 = colorsys.hls_to_rgb(h, l2, min(max(s, 0.45), 0.75))
    return "#%02x%02x%02x" % tuple(round(c * 255) for c in (r2, g2, b2))


def nail(fill: str) -> str:
    """A thumbnail: the skin lifted towards a pale pink."""
    rr, gg, bb = (int(fill[i:i + 2], 16) for i in (1, 3, 5))
    t = 0.45
    return "#%02x%02x%02x" % (round(rr + (0xfb - rr) * t), round(gg + (0xe4 - gg) * t), round(bb + (0xe0 - bb) * t))


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky overlapping blobs (round palm, pill fingers, a fat pill thumb) with shade creases",
        "simple": "cut-card blocks (square finger bars, a tapered faceted thumb) with straight-chord shades",
        "professional": "a real-ratio hand with a thumbnail, hard under-shades and a gloss streak"}
TONES = {"light": "#f4d3b5", "medium_light": "#e2b48c", "medium": "#c68f63", "medium_dark": "#8d5a3b",
         "dark": "#5a3826"}


def colours_for(skin: str, style: str) -> dict:
    out = {"skin": skin, "line": ink(skin, style)}
    if style == "professional":
        out["nail"] = nail(skin)
    return out


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Thumbs up", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=colours_for(SKIN[style], style))
    part(r, "body")
    DRAW[style](Pen(r), P)
    x0, y0, x1, y1 = bounds(r.shapes())
    c = ((x0 + x1) / 2, (y0 + y1) / 2)
    r.data["parts"][0]["joint"] = [round(c[0], 2), round(c[1], 2)]
    r.draw("down")
    DRAW[style](Pen(r, flip=True, c=c), P)
    body = r.data["parts"][0]
    body["swaps"]["down"]["shapes"] = half_turn(body["swaps"]["down"]["shapes"], c)
    r.draw()
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    h = 20.0
    r.asset(style=style, size_cm={"h": h, "w": round(h * (x1 - x0) / (y1 - y0), 1)}, **META)
    r.state("up", {"body": {"swap": "plain", "rotate": 0}})
    r.state("down", {"body": {"swap": "down", "rotate": 180}})
    finish(r)
    r.variant("skin_tone", "default", colours={})
    for tone, hexcol in TONES.items():
        r.variant("skin_tone", tone, colours=colours_for(hexcol, style))
    r.data["description"] = (f"{style.capitalize()} thumbs up: {LOOK[style]}. One piece (float bobs it; pulse / "
                             "shake suit too); states up (rest) and down (thumbs down: the hand turns over). No "
                             "face, no ground shadow. " + effect_text(r) + " skin_tone variants " + ", ".join(TONES)
                             + " (the person's tones). Drawn face-on (every view the same glyph).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "thumbs_up"),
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
        sheet.save(os.path.join(a.out, f"thumbs_up-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
