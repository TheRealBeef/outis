#!/usr/bin/env python3
""""index pointing up" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the fist on its wrist stub, palm to the viewer, three curled fingers rolled across the
  palm on the viewer's left and the thumb folded over them), finger (the raised index, pivot at its knuckle, so the
  ``fist`` state can fold it down), the same in every style;
- ``PROPS``: per style the fist box, wrist, finger length / width, roll and thumb layout;
- ``draw_<style>(r, P)``: that style's own construction (rounded soft blobs and pills, simple cut-card blocks,
  professional real-ratio contours);
- ``build(style)``: skeleton + drawing + ground + metadata + states (point / fist) + skin_tone variants.

    python scripts/dev/assets/items/index_pointing_up.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/index_pointing_up.py --style simple --save

A right hand seen from the palm side, the index finger raised straight up ("one!", "attention", "listen"): fist on
a short wrist stub, middle / ring / little fingers curled into the palm as three rolls on the viewer's left, the
thumb folded across them from the right. Standalone hand glyph: an attachable effect beside a character (attach
to the head, point top / a hand), default motion float (a little bob).

Rig coords: y down, ground at y 0 (the wrist's cut end), x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import colorsys
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, fillet, shade_split, soft  # noqa: E402
from _hands import effect_text, finish  # noqa: E402

META = dict(id="index_pointing_up", name="index pointing up", emoji="261D FE0F", group="people_body",
            subgroup="hand-single-finger",
            tags=["index pointing up", "hand", "finger", "point", "pointing up", "index", "one", "attention",
                  "idea", "up", "gesture"],
            kind="prop", template="object_rigid", drawn="front", main="skin", tier=1,
            aliases=["pointing up", "finger up", "point up", "number one"])

SKELETON = {"body": (None, 0, "body"), "finger": ("body", -1, None)}

REAL_H = 19.0

PROPS = {
    "rounded": {"fist": (-48, -112, 46, -30), "frad": 28, "wrist": (25, -40), "fx": 20, "fb": -96, "ft": -184,
                "fr": (12, 10.5), "rolls": (-54, 6, (-102, -80, -58), 12.5), "thumb": ((32, -48), (-6, -64), 13)},
    "simple": {"fist": (-46, -110, 44, -32), "frad": 7, "wrist": (23, -40), "fx": 20, "fb": -96, "ft": -182,
               "fr": (11, 9), "rolls": (-52, 6, (-100, -79, -58), 10.5), "thumb": ((32, -50), (-6, -64), 11)},
    "professional": {"fist": (-40, -104, 40, -30), "frad": 16, "wrist": (21, -40), "fx": 18, "fb": -92,
                     "ft": -186, "fr": (12, 10.5), "rolls": (-45, 4, (-96, -79, -62), 9),
                     "thumb": ((29, -48), (-6, -64), 10)},
}


def part(r, pid, at=(0, 0)):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(at), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def quad(a, b, r0, r1):
    """A tapered quad from a (half width r0) to b (half width r1)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = (dx * dx + dy * dy) ** 0.5 or 1.0
    nx, ny = -dy / n, dx / n
    return [(a[0] + nx * r0, a[1] + ny * r0), (b[0] + nx * r1, b[1] + ny * r1),
            (b[0] - nx * r1, b[1] - ny * r1), (a[0] - nx * r0, a[1] - ny * r0)]


def draw_rounded(r, P):
    x0, y0, x1, y1 = P["fist"]
    ww, wt = P["wrist"]
    rx0, rx1, rows, rr = P["rolls"]
    (ta, tb, tr) = P["thumb"]
    part(r, "body")
    hull = even(soft(box(x0, y0, x1, y1), P["frad"], 48), 3)
    r.poly(even(soft(box(-ww, wt - 14, ww - 2, 0), 12, 32), 3), "$skin", smooth=True)
    r.poly(hull, "$skin", smooth=True)
    for y in rows:
        r.capsule((rx0 + rr, y), (rx1, y), rr, fill="$skin")
    r.capsule((ta[0], ta[1] + 4), (tb[0] + 1, tb[1] + 4), tr, tr * 0.92, fill="$skin.shade",
              stroke="none")
    r.capsule(ta, tb, tr, tr * 0.92, fill="$skin")
    for y in rows[:-1]:
        r.capsule((rx0 + rr + 2, y + rr - 1), (rx1 - 2, y + rr - 1), 2.7, fill="$skin.shade", stroke="none")
    part(r, "finger", (P["fx"], P["fb"]))
    fr0, fr1 = P["fr"]
    r.capsule((P["fx"], P["fb"] + 18), (P["fx"], P["ft"] + fr1), fr0, fr1, fill="$skin")
    r.draw("fold")
    r.capsule((P["fx"] - 12, P["fb"] - 10), (P["fx"] + 8, P["fb"] - 10), rr + 1, fill="$skin")
    r.draw()


def draw_simple(r, P):
    x0, y0, x1, y1 = P["fist"]
    ww, wt = P["wrist"]
    rx0, rx1, rows, rr = P["rolls"]
    (ta, tb, tr) = P["thumb"]
    part(r, "body")
    r.poly(fillet(box(-ww, wt - 14, ww - 2, 0), 3, 2), "$skin")
    fist = fillet([(x0, y0 + 6), (x0 + 8, y0), (x1 - 8, y0), (x1, y0 + 8), (x1, y1 - 12), (x1 - 12, y1),
                   (x0 + 10, y1), (x0, y1 - 10)], P["frad"], 2)
    r.poly(fist, "$skin")
    _, dark = shade_split(fist, (x0 + 30, y1 + 2), (x1 + 2, y0 + 44), least=6)
    if dark:
        r.poly(dark, "$skin.shade", stroke="none")
    for y in rows:
        r.poly(fillet(box(rx0, y - rr, rx1, y + rr), 4, 2), "$skin")
    r.poly(fillet(quad((ta[0], ta[1] + 5), (tb[0] + 1, tb[1] + 5), tr, tr * 0.85), 3, 2), "$skin.shade",
           stroke="none")
    r.poly(fillet(quad(ta, tb, tr, tr * 0.85), 3, 2), "$skin")
    for y in rows[:-1]:
        r.poly(box(rx0 + 5, y + rr - 5, rx1 - 4, y + rr), "$skin.shade", stroke="none")
    part(r, "finger", (P["fx"], P["fb"]))
    fr0, fr1 = P["fr"]
    fx, fb, ft = P["fx"], P["fb"], P["ft"]
    finger = fillet([(fx - fr0, fb + 18), (fx - fr1, ft + 8), (fx - fr1 + 5, ft), (fx + fr1 - 5, ft),
                     (fx + fr1, ft + 8), (fx + fr0, fb + 18)], 2.5, 2)
    r.poly(finger, "$skin")
    _, dark = shade_split(finger, (fx + 3, fb + 20), (fx + fr1 * 0.55, ft - 2), least=5)
    if dark:
        r.poly(dark, "$skin.shade", stroke="none")
    r.draw("fold")
    r.poly(fillet(box(fx - fr0 - 4, fb - 22, fx + fr0, fb + 4), 4, 2), "$skin")
    r.draw()


def draw_professional(r, P):
    x0, y0, x1, y1 = P["fist"]
    ww, wt = P["wrist"]
    rx0, rx1, rows, rr = P["rolls"]
    (ta, tb, tr) = P["thumb"]
    part(r, "body")
    wrist = even(soft([(-ww, wt - 14), (ww - 2, wt - 14), (ww - 4, 0), (-ww + 3, 0)], 6, 28), 3)
    r.poly(wrist, "$skin", smooth=True)
    palm = even(soft([(x0 + 2, y0 + 4), (x1 - 4, y0), (x1, y0 + 30), (x1 - 2, y1 - 10), (x1 - 16, y1 + 2),
                      (x0 + 14, y1 + 2), (x0, y1 - 14)], P["frad"], 56), 3)
    r.poly(palm, "$skin", smooth=True)
    sh = clip(palm, box(x1 - 14, y0 - 2, x1 + 2, y1 + 4))
    if sh:
        r.poly(sh, "$skin.shade", stroke="none")
    r.poly(clip(wrist, box(ww - 9, y1 + 2, ww + 2, 1)), "$skin.shade", stroke="none")
    for y in rows:
        r.capsule((rx0 + rr, y), (rx1, y), rr, rr * 0.92, fill="$skin")
    r.capsule(ta, tb, tr, tr * 0.86, fill="$skin")
    for y in rows:
        r.capsule((rx0 + rr + 1, y + rr - 1.2), (rx1 - 3, y + rr - 1.2), 1.3, fill="$skin.shade", stroke="none")
    r.capsule((tb[0] + 3, tb[1] + tr - 0.5), (ta[0] - 9, ta[1] + tr - 1), 1.5, fill="$skin.shade",
              stroke="none")
    r.ellipse(tb[0] + 8, tb[1] - 1.5, 6.5, 4.6, "$nail", rotate=-14)
    part(r, "finger", (P["fx"], P["fb"]))
    fr0, fr1 = P["fr"]
    fx, fb, ft = P["fx"], P["fb"], P["ft"]
    finger = even(soft([(fx - fr0, fb + 16), (fx - fr1, ft + 10), (fx - fr1 * 0.4, ft), (fx + fr1 * 0.4, ft),
                        (fx + fr1, ft + 10), (fx + fr0, fb + 16)], fr1 * 0.9, 40), 2.5)
    r.poly(finger, "$skin", smooth=True)
    r.poly(clip(finger, box(fx + fr1 * 0.45, ft - 2, fx + fr0 + 2, fb + 18)), "$skin.shade", stroke="none")
    for y in (fb - 34, fb - 62):
        r.capsule((fx - fr1 * 0.5, y), (fx + fr1 * 0.35, y), 1.2, fill="$skin.shade", stroke="none")
    r.poly(soft(box(fx - fr1 * 0.62, ft + 14, fx - fr1 * 0.25, ft + 40), 1.6, 16), "$skin.light",
           stroke="none")
    r.draw("fold")
    r.capsule((fx - 9, fb - 8), (fx + 6, fb - 8), rr + 1, rr, fill="$skin")
    r.draw()


SKIN = {"rounded": "#ffbe86", "simple": "#fcbc88", "professional": "#e4ae86"}
INK_L = {"rounded": 0.2, "simple": 0.3, "professional": None}


def ink(style, hexcol):
    """The style's outline ink from a skin tone: rounded deep (lightness 0.2), simple mid-dark (0.3), professional
    the tone darkened x0.4; dark tones go darker still (x0.5) so the ink stays under the fill."""
    rgb = [int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    h, l, s = colorsys.rgb_to_hls(*rgb)
    target = INK_L[style]
    if target is None or l * 0.62 < (target or 0):
        q = [c * (0.4 if l > 0.45 else 0.5) for c in rgb]
    else:
        q = colorsys.hls_to_rgb(h, target, min(1.0, s * 0.75))
    return "#" + "".join(f"{round(c * 255):02x}" for c in q)


def colours(style):
    out = {"skin": SKIN[style], "line": ink(style, SKIN[style])}
    if style == "professional":
        out["nail"] = "#f6dccb"
    return out


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a squeezy-toy mitten fist with fat pill rolls and a chunky pill index",
        "simple": "a crisp cut-card fist with bar rolls, a tapered thumb and a straight-chord shade",
        "professional": "a real-ratio hand with a slim tapered index, thin shade creases, a thumb nail and a "
                        "light streak"}


def _make(style):
    r = Rig("Index pointing up", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=colours(style))
    DRAW[style](r, PROPS[style])
    r.data["merge_outline"] = ["finger"]
    r.ground()
    return r


def _size():
    """size_cm from the middle style (simple): real height REAL_H, width as drawn."""
    x0, y0, x1, y1 = bounds(_make("simple").shapes())
    k = REAL_H / (y1 - y0)
    return {"h": REAL_H, "w": round((x1 - x0) * k, 1), "d": 5.0}


def build(style: str) -> Rig:
    r = _make(style)
    r.asset(style=style, size_cm=_size(), **META)
    finish(r)
    r.state("point", {"finger": {"swap": "plain"}})
    r.state("fist", {"finger": {"swap": "fold"}})
    r.variant("skin_tone", "default", colours={})
    import src.constants as C
    for tone, hexcol in C.ASSET_SKIN_TONES.items():
        r.variant("skin_tone", tone, colours={"skin": hexcol, "line": ink(style, hexcol)})
    r.data["description"] = (f"{style.capitalize()} hand pointing up (right hand, palm to the viewer, index finger "
                             f"raised): {LOOK[style]}. Parts: body (fist on the wrist stub), finger (the raised "
                             f"index, pivot at the knuckle). States point (rest) / fist (index folded down). "
                             f"skin_tone light / medium_light / medium / medium_dark / dark. Default motion float "
                             f"(a little bob); no ground shadow; drawn face-on. " + effect_text(r))
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "index_pointing_up"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"index_pointing_up-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
