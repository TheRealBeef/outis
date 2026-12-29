#!/usr/bin/env python3
""""goggles" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the one-piece frame with its wide lens), strap (the elastic band behind it), fog and
  glint (state-only, on the lens) and wear (drawing-less: the point that sits on the wearer's eyes);
- ``PROPS``: per style the frame and lens control outlines, strap sizes and real size;
- ``draw_<style>(r, J, P)``: that style's own front (drawn) and side (profile) drawings;
- ``build(style)``: skeleton + drawing + metadata + views (front, side) + states (clear, glint, fogged).

    python scripts/dev/assets/items/goggles.py --out <dir>            # every style: check sheets (no save)
    python scripts/dev/assets/items/goggles.py --style simple --save

Told from glasses by one wide lens over both eyes, a deep frame with a nose notch and a broad strap.
Rig coords: y down, the frame's lowest edge on y 0, x 0 at the nose; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, fillet, shade_split, soft, split_pieces, spline, thick  # noqa: E402

META = dict(id="goggles", name="goggles", emoji="1F97D", group="objects", subgroup="clothing",
            tags=["goggles", "safety goggles", "ski goggles", "snow goggles", "eye protection", "lab", "workshop",
                  "eyewear", "clothing", "accessory", "wearable", "face"],
            kind="object", template="object_rigid", drawn="front", main="frame", tier=2)

SKELETON = {"body": (None, 0, "body"), "strap": ("body", -2, None), "fog": ("body", 2, None),
            "glint": ("body", 3, None), "wear": ("body", 4, None)}

# half: the frame's right half from the top centre round to the nose notch; t: frame band; W: half width with strap;
# strap: (half height at the frame, at the end); cup: the frame's depth in the side view;
# eye: how high the wearer's eyes sit (share of the height), fwd: how far in front of the eye the profile sits
PROPS = {
    "rounded": {"half": [(0, -106), (62, -110), (102, -92), (106, -44), (84, -2), (42, 0), (22, -30), (0, -38)],
                "t": 17, "W": 130, "strap": (21, 17), "cup": 88, "eye": 0.54, "fwd": 8, "star": 16,
                "size": {"h": 9, "w": 21, "d": 21}},
    "simple": {"half": [(0, -100), (70, -100), (102, -80), (100, -34), (76, 0), (40, 0), (18, -30), (0, -30)],
               "t": 14, "W": 126, "strap": (18, 15), "cup": 80, "eye": 0.42, "fwd": 28, "star": 15,
               "size": {"h": 8.5, "w": 21, "d": 21}},
    "professional": {"half": [(0, -97), (58, -100), (95, -89), (106, -58), (97, -20), (70, -1), (42, -2),
                              (21, -21), (0, -31)],
                     "t": 9, "W": 126, "strap": (17, 13), "cup": 70, "eye": 0.52, "fwd": 28, "star": 13,
                     "size": {"h": 8.5, "w": 21, "d": 21}},
}


def mirror(half):
    return half + [(-x, y) for x, y in reversed(half) if x > 0]


def inset(pts, d):
    """A closed outline moved inward by d (mitre joints; the points run clockwise on screen)."""
    out = []
    n = len(pts)
    for i in range(n):
        (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[(i + 1) % n]
        l1, l2 = math.hypot(x1 - x0, y1 - y0), math.hypot(x2 - x1, y2 - y1)
        n1, n2 = (-(y1 - y0) / l1, (x1 - x0) / l1), (-(y2 - y1) / l2, (x2 - x1) / l2)
        k = d / max(0.35, 1 + n1[0] * n2[0] + n1[1] * n2[1])
        out.append((x1 + (n1[0] + n2[0]) * k, y1 + (n1[1] + n2[1]) * k))
    return out


def rim_band(pts, start, end, depth, gap=0.0):
    """A shade / gloss band along a dense outline, clockwise from the point nearest start to the one nearest end,
    tapering at both ends."""
    n = len(pts)
    i0, i1 = (min(range(n), key=lambda i: math.dist(pts[i], q)) for q in (start, end))
    run = [(i0 + k) % n for k in range((i1 - i0) % n + 1)]
    outer, inner = inset(pts, gap) if gap else pts, []
    for k, i in enumerate(run):
        s = max(0.0, math.sin(math.pi * k / (len(run) - 1))) ** 0.6
        inner.append(inset(pts, gap + max(0.4, depth * s))[i])
    return [outer[i] for i in run] + inner[::-1]


def joints(P):
    h = max(-y for _, y in P["half"])
    return {"body": (0.0, -h / 2), "strap": (0.0, -h * 0.56), "fog": (0.0, -h * 0.56),
            "glint": (-58.0, -h * 0.66), "wear": (0.0, -h * P["eye"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def star(cx, cy, R, k):
    return [(cx + (R if i % 2 == 0 else R * k) * math.sin(math.pi / 4 * i),
             cy - (R if i % 2 == 0 else R * k) * math.cos(math.pi / 4 * i)) for i in range(8)]


def front_strap(P, y, sgn):
    """One side's band: from behind the frame out to where it turns round the head."""
    h0, h1 = P["strap"]
    W = P["W"]
    return [(sgn * x, y + dy) for x, dy in ((84, -h0), (W - 5, -h1 - 1), (W, -h1 * 0.5), (W, h1 * 0.5),
                                           (W - 5, h1 + 1), (84, h0))]


def side_strap(P, y, back):
    """The band from the frame to the back of the head, bowed a little over the ear."""
    x0, h0, h1 = P["W"] - P["cup"] + 12, P["strap"][0] * 0.82, P["strap"][1] * 0.82
    mid = (x0 + back) / 2
    return [(x0, y - h0), (mid, y - h1 - 7), (back + 9, y - h1 + 4), (back, y - h1 * 0.4 + 6),
            (back, y + h1 * 0.6 + 6), (back + 9, y + h1 + 6), (mid, y + h1 - 5), (x0, y + h0)]


def side_lug(P, y):
    """The clip that joins the band to the frame."""
    x, h = P["W"] - P["cup"], P["strap"][0]
    return [(x - 16, y - h * 0.95), (x + 12, y - h * 1.2), (x + 12, y + h * 1.2), (x - 16, y + h * 0.95)]


def side_cup(P, h):
    """The frame in profile: deep, the lens side (right) bulging, the face side (left) hollowed a little."""
    W, c = P["W"], P["cup"]
    return [(W - c, -h * 0.9), (W - c * 0.45, -h), (W - c * 0.12, -h * 0.85), (W, -h * 0.52),
            (W - c * 0.13, -h * 0.18), (W - c * 0.48, 0), (W - c, -h * 0.08), (W - c * 0.88, -h * 0.5)]


def side_lens(P, h):
    """The wrap-round lens seen from the side."""
    W, c, t = P["W"], P["cup"], P["t"]
    return [(W - c * 0.6, -h * 0.97 + t), (W - c * 0.44, -h + t), (W - c * 0.12 - t * 0.6, -h * 0.85 + t * 0.6),
            (W - t * 0.8, -h * 0.52), (W - c * 0.13 - t * 0.6, -h * 0.18 - t * 0.6), (W - c * 0.47, -t),
            (W - c * 0.62, -h * 0.03 - t), (W - c * 0.52, -h * 0.5)]


def extras(r, J, P, lens, lens_side, streaks, shape, k):
    """The state-only drawings: mist on the lens with two wiped streaks, and a sparkle."""
    h = max(-y for _, y in P["half"])
    part(r, J, "fog")
    r.draw("on")
    shape(lens, "$mist")
    for a, b, w in streaks:
        r.poly(thick([a, b], w), "$lens", stroke="none")
    r.draw("on@side")
    shape(lens_side, "$mist")
    r.draw()
    part(r, J, "glint")
    r.draw("on")
    r.poly(star(*J["glint"], P["star"], k), "#ffffff", stroke="none")
    r.draw("on@side")
    r.poly(star(P["W"] - P["cup"] * 0.32, -h * 0.66, P["star"] * 0.6, k), "#ffffff", stroke="none")
    r.draw()
    part(r, J, "wear")


def draw_rounded(r, J, P):
    h, y = max(-y for _, y in P["half"]), J["strap"][1]
    rough = mirror(P["half"])
    lens = soft(inset(rough, P["t"]), 26, 120)

    def blob(pts, fill):
        r.poly(pts, fill, smooth=True, stroke="none")

    part(r, J, "strap")
    for s in (-1, 1):
        r.poly(soft(front_strap(P, y, s), 9, 48), "$strap", smooth=True)
    r.draw("side")
    r.poly(soft(side_strap(P, y, -P["W"]), 10, 70), "$strap", smooth=True)
    r.draw()
    part(r, J, "body")
    r.poly(soft(rough, 34, 120), "$frame", smooth=True)
    blob(lens, "$lens")
    blob(rim_band(lens, (90, -66), (52, -18), 11), "$lens.shade")
    r.draw("side")
    r.poly(soft(side_lug(P, y), 6, 40), "$frame", smooth=True)
    r.poly(soft(side_cup(P, h), 14, 70), "$frame", smooth=True)
    ls = soft(side_lens(P, h), 9, 80)
    blob(ls, "$lens")
    blob(rim_band(ls, (P["W"] - P["t"], -h * 0.5), (P["W"] - P["cup"] * 0.5, -P["t"]), 7), "$lens.shade")
    r.draw()
    extras(r, J, P, lens, ls, [((-66, -44), (-42, -76), 11), ((-40, -42), (-22, -66), 9)], blob, 0.32)


def draw_simple(r, J, P):
    h, y = max(-y for _, y in P["half"]), J["strap"][1]
    rough = mirror(P["half"])
    lens = fillet(inset(rough, P["t"]), 4)

    def flat(pts, fill):
        r.poly(pts, fill, stroke="none")

    part(r, J, "strap")
    for s in (-1, 1):
        r.poly(fillet(front_strap(P, y, s), 2), "$strap")
    r.draw("side")
    r.poly(fillet(side_strap(P, y, -P["W"]), 2), "$strap")
    r.draw()
    part(r, J, "body")
    r.poly(fillet(rough, 5), "$frame")
    flat(lens, "$lens")
    _, dark = shade_split(lens, (28, 10), (104, -84), least=6)
    for pc in split_pieces(dark):
        flat(pc, "$lens.shade")
    r.draw("side")
    r.poly(fillet(side_lug(P, y), 2), "$frame")
    r.poly(fillet(side_cup(P, h), 4), "$frame")
    ls = fillet(side_lens(P, h), 2)
    flat(ls, "$lens")
    _, dark = shade_split(ls, (P["W"] - P["cup"] * 0.62, 6), (P["W"], -h * 0.62), least=6)
    for pc in split_pieces(dark):
        flat(pc, "$lens.shade")
    r.draw()
    extras(r, J, P, lens, ls, [((-66, -40), (-42, -72), 10), ((-40, -38), (-22, -62), 8)], flat, 0.3)


def draw_professional(r, J, P):
    h, y = max(-y for _, y in P["half"]), J["strap"][1]
    rough = mirror(P["half"])
    frame = spline(rough, per=8)
    lens = spline(inset(rough, P["t"]), per=8)

    def flat(pts, fill):
        r.poly(pts, fill, stroke="none")

    part(r, J, "strap")
    for s in (-1, 1):
        r.poly(fillet(front_strap(P, y, s), 3), "$strap")
        flat([(s * 84, y + 6), (s * (P["W"] - 2), y + 4), (s * (P["W"] - 6), y + P["strap"][1] - 2),
              (s * 84, y + P["strap"][0] - 2)], "$strap.shade")
    r.draw("side")
    band = side_strap(P, y, -P["W"])
    r.poly(fillet(band, 4), "$strap")
    n = len(band)
    low = [((band[i][0] + band[n - 1 - i][0]) / 2, band[n - 1 - i][1] * 0.68 + band[i][1] * 0.32) for i in range(3)]
    flat([(band[7][0], low[0][1]), low[1], (band[5][0], low[2][1]), (band[5][0], band[5][1] - 2),
          (band[6][0], band[6][1] - 2), (band[7][0], band[7][1] - 2)], "$strap.shade")
    # the slider that sets the band's length
    r.rrect(-34, y - 20, 12, 32, 3, "$strap.light")
    r.draw()
    part(r, J, "body")
    r.poly(frame, "$frame")
    flat(rim_band(frame, (105, -48), (34, -6), 4.5, gap=1), "$frame.shade")
    for x in (-36, 0, 36):
        r.rrect(x - 9, -h + 2.6 + (1.2 if x == 0 else 0), 18, 3.4, 1.7, "$frame.shade", stroke="none")
    r.poly(lens, "$lens")
    flat(rim_band(lens, (96, -66), (44, -14), 10, gap=1), "$lens.shade")
    flat(rim_band(lens, (-96, -56), (-50, -90), 6, gap=7), "#ffffff")
    r.draw("side")
    r.poly(fillet(side_lug(P, y), 3), "$frame")
    r.poly(spline(side_cup(P, h), per=8), "$frame")
    ls = spline(side_lens(P, h), per=8)
    r.poly(ls, "$lens")
    flat(rim_band(ls, (P["W"] - P["t"], -h * 0.5), (P["W"] - P["cup"] * 0.5, -P["t"]), 7, gap=1), "$lens.shade")
    flat(rim_band(ls, (P["W"] - P["cup"] * 0.55, -h * 0.55), (P["W"] - P["cup"] * 0.45, -h), 4, gap=5), "#ffffff")
    r.draw()
    extras(r, J, P, inset(lens, 1), ls, [((-68, -38), (-44, -72), 9), ((-42, -38), (-24, -64), 7)], flat, 0.22)


COLOURS = {
    "rounded": {"frame": "#3d8bff", "lens": "#c9e9ff", "lens_shade": "#9fcdf3", "mist": "#f4f8fb",
                "strap": "#667085", "line": "#143468"},
    "simple": {"frame": "#3d8bff", "lens": "#c9e9ff", "lens_shade": "#9fcdf3", "mist": "#f4f8fb",
                "strap": "#667085", "line": "#22549e"},
    "professional": {"frame": "#3a7cc4", "lens": "#cfe4f2", "lens_shade": "#a5c5dc", "mist": "#f2f5f7",
                "strap": "#626a78", "line": "#1b3f69"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky soft blue frame round one wide sky lens, a fat strap",
        "simple": "a cut-card faceted blue frame, one wide lens with a straight-chord shade, a flat strap",
        "professional": "a slim blue frame with vents, one wide lens with a hard shade and a white gloss streak, an "
                        "elastic strap with a slider"}
FIT = {"rounded": 0.95, "simple": 1.0, "professional": 1.0}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Goggles", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.view("front", {})
    r.view("side", {"body": {"swap": "side"}, "strap": {"swap": "side"},
                    "wear": {"joint_x": P["W"] - P["cup"] * 0.62 - P["fwd"]}})
    for name, fog, glint in (("clear", 0, 0), ("glint", 0, 1), ("fogged", 1, 0)):
        for view in ("", "@side"):
            r.state(name + view, {"fog": {"swap": "on" + view if fog else "plain"},
                                  "glint": {"swap": "on" + view if glint else "plain"}})
    r.ground()
    r.wear("eye_r", "centre", fit=FIT[style], fit_to="head")
    # fit_to ahead of fit: attach.parse skips a hint's fit_to once fit is filled, then measures the eye, not the head
    hint = r.data["asset"]["wear"]
    r.data["asset"]["wear"] = {"fit_to": hint.pop("fit_to"), **hint}
    r.data["description"] = (
        f"{style.capitalize()} safety / snow goggles seen from the front: {LOOK[style]}; side view = the profile "
        "(deep frame edge-on, the strap running round the back of the head). One rigid piece (no default motion); "
        "states clear / glint (a white sparkle on the lens) / fogged (misted lens). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                  "goggles"), help="folder for check sheets")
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
        sheet.save(os.path.join(a.out, f"goggles-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(name, "issues:", found or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
