#!/usr/bin/env python3
""""waving hand" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the short wrist, standing on y 0) and prop (the open hand: palm, four fingers
  and the thumb, pivot at the wrist joint), the same in every style; the built-in float clip swings the prop
  about the wrist (the wave) while the whole glyph bobs; its own motion hand_wave rocks it wider
- ``PROPS``: per style the palm size, finger widths / lengths, fan, thumb and wrist;
- ``draw_<style>(r, P, F)``: that style's own construction in the hand's upright frame ``F`` (x right, y down,
  wrist at 0), tilted ``TILT`` degrees like a waving hand;
- ``build(style)``: skeleton + drawing + ground + metadata + skin_tone variants (skin and the ink per tone).

    python scripts/dev/assets/items/waving_hand.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/waving_hand.py --style simple --save

A raised right hand, palm out (thumb on the viewer's right), fingers a little spread: a hello / goodbye effect
glyph to attach beside a character. Rounded = a squeezy-toy mitt of round pills on a soft palm blob, flat;
simple = cut-card tapered fingers with small corners on a faceted palm, one straight-chord shade lower right;
professional = real-ratio hand (slim tapered fingers, thenar bulge), hard shade down the right edge, creases as
shade fills, a light streak top left.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import colorsys
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft, spline, thick  # noqa: E402
from _hands import effect_text, finish  # noqa: E402

from src import constants as C  # noqa: E402

META = dict(id="waving_hand", name="waving hand", emoji="1F44B", group="people_body", subgroup="hand-fingers-open",
            tags=["waving hand", "wave", "hand", "hello", "hi", "goodbye", "bye", "greeting", "palm", "gesture"],
            kind="prop", template="object_rigid", drawn="front", main="skin", tier=1,
            aliases=["hand wave", "waving", "hello hand"])

SKELETON = {"body": (None, 0, "body"), "prop": ("body", 1, "prop")}

TILT = 10.0
REAL_H = 21.0

PROPS = {
    "rounded": {"pw": 86, "ph": 64, "wh": 34, "ww": 52, "fw": 21, "fl": (40, 52, 56, 50), "fan": (-17, -6, 5, 16),
                "th": (42, 22, 58, 0.30), "rr": 26},
    "simple": {"pw": 80, "ph": 66, "wh": 32, "ww": 48, "fw": 18, "fl": (42, 56, 60, 54), "fan": (-15, -5, 4, 13),
               "th": (44, 19, 56, 0.32), "rr": 6},
    "professional": {"pw": 80, "ph": 70, "wh": 36, "ww": 46, "fw": 15, "fl": (46, 62, 68, 62),
                     "fan": (-14, -5, 3, 12), "th": (48, 17, 60, 0.30), "rr": 12},
}


class Frame:
    """Upright hand coords (x right, y down, wrist bottom at 0) -> rig px tilted TILT to the right."""

    def __init__(self, tilt=TILT):
        a = math.radians(tilt)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(x * self.c - y * self.s, 2), round(x * self.s + y * self.c, 2)] for x, y in pts]

    def pt(self, x, y):
        return self([(x, y)])[0]


def part(r, pid, at=(0, 0)):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(at), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def fingers(P):
    """[(base (x, y), tip (x, y), width)] pinky .. index, then the thumb; bases sunk into the palm top."""
    pw, ph, wh, fw = P["pw"], P["ph"], P["wh"], P["fw"]
    top = -(wh + ph) + 4
    out = []
    widths = [fw * k for k in (0.84, 0.95, 1.0, 1.0)]
    span = pw - widths[0] / 2 - widths[3] / 2 - 4
    x0 = -pw / 2 + widths[0] / 2 + 2
    for i, (L, a, w) in enumerate(zip(P["fl"], P["fan"], widths)):
        bx = x0 + span * i / 3
        by = top + w * 0.7 + (3 if i in (0, 3) else 0)
        ar = math.radians(a)
        out.append(((bx, by), (bx + L * math.sin(ar), by - L * math.cos(ar)), w))
    tl, tw, ta, tu = P["th"]
    bx, by = pw / 2 - tw * 0.55, -wh - ph * tu
    ar = math.radians(ta)
    out.append(((bx, by), (bx + tl * math.sin(ar), by - tl * math.cos(ar)), tw))
    return out


def finger_quad(base, tip, w0, w1):
    """A tapered quad from base to tip."""
    dx, dy = tip[0] - base[0], tip[1] - base[1]
    n = math.hypot(dx, dy)
    nx, ny = -dy / n, dx / n
    return [(base[0] + nx * w0 / 2, base[1] + ny * w0 / 2), (tip[0] + nx * w1 / 2, tip[1] + ny * w1 / 2),
            (tip[0] - nx * w1 / 2, tip[1] - ny * w1 / 2), (base[0] - nx * w0 / 2, base[1] - ny * w0 / 2)]


def wrist_joint(P):
    return (0.0, -P["wh"] * 0.8)


def draw_rounded(r, P, F):
    pw, ph, wh, ww = P["pw"], P["ph"], P["wh"], P["ww"]
    part(r, "body", F.pt(0, 0))
    r.poly(F(even(soft(box(-ww / 2, -wh - 10, ww / 2, 0), ww * 0.42, 40), 3)), "$skin.shade", smooth=True)
    part(r, "prop", F.pt(*wrist_joint(P)))
    r.poly(F(even(soft(box(-pw / 2, -wh - ph, pw / 2, -wh + 4), P["rr"], 56), 3)), "$skin", smooth=True)
    for (b, t, w) in fingers(P):
        r.capsule(F.pt(*b), F.pt(*t), w / 2, fill="$skin")
    r.ellipse(*F.pt(pw * 0.06, -wh - ph * 0.42), pw * 0.24, ph * 0.22, "$palm", stroke="none")


def draw_simple(r, P, F):
    pw, ph, wh, ww = P["pw"], P["ph"], P["wh"], P["ww"]
    part(r, "body", F.pt(0, 0))
    r.poly(F(fillet(box(-ww / 2, -wh - 8, ww / 2, 0), 5, 2)), "$skin.shade")
    part(r, "prop", F.pt(*wrist_joint(P)))
    palm = [(-pw / 2 + 4, -wh + 2), (-pw / 2, -wh - ph * 0.55), (-pw / 2 + 6, -wh - ph), (pw / 2 - 6, -wh - ph),
            (pw / 2, -wh - ph * 0.5), (ww / 2 + 2, -wh + 2)]
    palm = fillet(palm, P["rr"], 2)
    r.poly(F(palm), "$skin")
    for (b, t, w) in fingers(P):
        r.poly(F(fillet(finger_quad(b, t, w, w * 0.86), w * 0.15, 2)), "$skin")
    _, dark = shade_split(palm, (pw * 0.05, -wh + 4), (pw / 2 + 2, -wh - ph * 0.62), least=6)
    if dark:
        r.poly(F(dark), "$skin.shade", stroke="none")


def hand_outline(P):
    """One contour of the palm, the four fingers (round tips) and the thumb (professional: one colour area, so no
    inner lines between the pieces)."""
    pw, ph, wh, ww = P["pw"], P["ph"], P["wh"], P["ww"]
    fs = fingers(P)
    out = [(-ww / 2 - 1, -wh + 4), (-pw / 2, -wh - ph * 0.45)]

    def digit(b, t, w0, w1, root):
        dx, dy = t[0] - b[0], t[1] - b[1]
        n = math.hypot(dx, dy)
        d = (dx / n, dy / n)
        lf = (d[1], -d[0])
        b = (b[0] - d[0] * root, b[1] - d[1] * root)
        pts = [(b[0] + lf[0] * w0 / 2, b[1] + lf[1] * w0 / 2)]
        for k in range(9):
            th = math.pi * k / 8
            pts.append((t[0] + w1 / 2 * (math.cos(th) * lf[0] + math.sin(th) * d[0]),
                        t[1] + w1 / 2 * (math.cos(th) * lf[1] + math.sin(th) * d[1])))
        pts.append((b[0] - lf[0] * w0 / 2, b[1] - lf[1] * w0 / 2))
        return pts

    for (b, t, w) in fs[:4]:
        out += digit(b, t, w, w * 0.84, w * 0.55)
    b, t, w = fs[4]
    out += digit(b, t, w * 1.45, w * 0.9, 0)
    out += [(pw / 2 - 2, -wh - ph * 0.08), (ww / 2 + 1, -wh + 4)]
    return out


def palm_hull(P):
    pw, ph, wh, ww = P["pw"], P["ph"], P["wh"], P["ww"]
    tl, tw, ta, tu = P["th"]
    a = math.radians(ta)
    bx, by = pw / 2 - tw * 0.55, -wh - ph * tu
    up = (bx - math.cos(a) * tw * 0.62 + 2, by - math.sin(a) * tw * 0.62 + 2)
    return [(-ww / 2 - 1, -wh + 4), (-pw / 2 + 2, -wh - ph * 0.45), (-pw / 2 + 4, -wh - ph + 10),
            (pw * 0.3, -wh - ph + 10), up, (pw / 2 - 5, -wh - ph * 0.1), (ww / 2 - 1, -wh + 4)]


def draw_professional(r, P, F):
    pw, ph, wh, ww = P["pw"], P["ph"], P["wh"], P["ww"]
    part(r, "body", F.pt(0, 0))
    r.poly(F(even(soft([(-ww / 2, 0), (-ww / 2 - 2, -wh - 8), (ww / 2 + 2, -wh - 8), (ww / 2, 0)], 8, 32), 3)),
           "$skin", smooth=True)
    part(r, "prop", F.pt(*wrist_joint(P)))
    r.poly(F(fillet(hand_outline(P), 2.5, 3)), "$skin")
    _, dark = shade_split(palm_hull(P), (pw * 0.36, -wh - ph * 0.9), (pw * 0.16, -wh + 6), least=6)
    if dark:
        r.poly(F(dark), "$skin.shade", stroke="none")
    r.poly(F(thick([(-pw * 0.34, -wh - ph * 0.64), (-pw * 0.05, -wh - ph * 0.7), (pw * 0.24, -wh - ph * 0.62)],
                   2.2)), "$skin.shade", stroke="none")
    r.poly(F(thick(spline([(pw * 0.26, -wh - ph * 0.58), (pw * 0.0, -wh - ph * 0.48), (-pw * 0.07, -wh - ph * 0.26),
                           (-pw * 0.03, -wh - ph * 0.06)], 5, closed=False), 2.2)), "$skin.shade", stroke="none")
    r.poly(F(soft([(-pw / 2 + 6, -wh - ph * 0.86), (-pw / 2 + 10.5, -wh - ph * 0.9), (-pw / 2 + 10, -wh - ph * 0.42),
                   (-pw / 2 + 6.5, -wh - ph * 0.38)], 2.2, 16)), "$skin.light", stroke="none")


def ink(hexcol, light, sat_min=0.35):
    """The skin hue at lightness ``light`` (the style's ink rule)."""
    rr, gg, bb = (int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, _, s = colorsys.rgb_to_hls(rr, gg, bb)
    r2, g2, b2 = colorsys.hls_to_rgb(h, light, max(s, sat_min))
    return "#%02x%02x%02x" % tuple(round(v * 255) for v in (r2, g2, b2))


SKIN = {"rounded": "#ffc08a", "simple": "#f7bd8c", "professional": "#e8b58d"}
INK_L = {"rounded": 0.2, "simple": 0.3, "professional": 0.24}
PALM = {"rounded": "#ffd9b8"}


def colours(style, skin=None):
    skin = skin or SKIN[style]
    out = {"skin": skin, "line": ink(skin, INK_L[style])}
    if style in PALM:
        out["palm"] = PALM[style]
    return out


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a squeezy-toy mitt of chunky round fingers on a soft palm, flat skin",
        "simple": "cut-card tapered fingers on a faceted palm with a straight-chord shade",
        "professional": "a real-ratio hand with slim fingers, a hard edge shade, crease fills and a light streak"}


def _make(style):
    r = Rig("Waving hand", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=colours(style))
    P = PROPS[style]
    DRAW[style](r, P, Frame())
    r.data["merge_outline"] = ["prop"]
    r.ground()
    return r


def _size():
    """size_cm from the middle style (simple): REAL_H = the drawn height."""
    x0, y0, x1, y1 = bounds(_make("simple").shapes())
    k = REAL_H / (y1 - y0)
    return {"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 4.0}


def build(style: str) -> Rig:
    r = _make(style)
    r.asset(style=style, size_cm=_size(), **META)
    finish(r)
    r.variant("skin_tone", "default", colours={})
    for tone, hexcol in C.ASSET_SKIN_TONES.items():
        cols = {"skin": hexcol, "line": ink(hexcol, min(INK_L[style], 0.16) if tone == "dark" else INK_L[style])}
        if style in PALM:
            cols["palm"] = ink(hexcol, min(0.92, colorsys.rgb_to_hls(
                *(int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)))[1] + 0.07), 0.2)
        r.variant("skin_tone", tone, colours=cols)
    r.data["description"] = (
        f"{style.capitalize()} waving hand: a raised open right hand, palm out (thumb on the viewer's right), "
        f"fingers a little spread, leaning {TILT:g} degrees: {LOOK[style]}. Parts: body = the wrist stub (root, on "
        f"the ground line), prop = the hand (pivot at the wrist): its own motion hand_wave rocks the hand to and "
        f"fro (the wave; float bobs it); skin_tone light / medium_light / medium / medium_dark / dark recolours skin "
        f"and ink. A hello / goodbye effect glyph, no ground shadow, drawn face-on. " + effect_text(r))
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "waving_hand"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"waving_hand-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
