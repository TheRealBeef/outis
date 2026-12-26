#!/usr/bin/env python3
"""Violin in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the violin itself: body, neck, pegbox, scroll, fingerboard, bridge, tailpiece, f-holes,
  strings), pegs (behind the pegbox, only the heads peek out), grip (drawing-less, on the neck: where a hand
  holds it) and prop (the bow, in front, pivot at the frog), the same in every style;
- ``PROPS``: per style the outline profile (half widths along the axis), neck / scroll size, bow length and
  thickness;
- ``draw_<style>(r, P, F, B)``: that style's own construction in the violin's local frame ``F`` (t along the axis
  from the tail end, v across, cm) and the bow's frame ``B`` (s from the frog to the tip, w across, cm);
- ``build(style)``: skeleton + drawing + ground + metadata + states (bow / no bow).

    python scripts/dev/assets/items/violin.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/violin.py --style simple --save

A violin seen face on, leaning about 40 degrees from upright (long thin thing rule), scroll up and right, with its
bow laid across the strings the other way (tip up-left), like a crossed pair. Default motion ``sway`` (items row):
the bow strokes to and fro about the frog (the prop part) while the violin rocks a little: a cheap "playing"
loop. Rounded = a chunky toy violin (plump bouts, fat neck, big round scroll), flat with one soft shade along the
lower right rim; simple = a cut-card violin with faceted bouts and a square-cut scroll, one straight-chord shade;
professional = real 59 cm proportions, pointed corners, a hard shade along the lower right rim and a light streak
on the upper left of the bouts, four strings.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft, spline, thick, in_px  # noqa: E402

META = dict(id="violin", name="violin", emoji="1F3BB", group="objects", subgroup="musical-instrument",
            tags=["violin", "fiddle", "instrument", "music", "string", "strings", "bow", "classical", "orchestra",
                  "play", "wearable", "holdable"],
            kind="object", template="object_rigid", drawn="side", main="wood", tier=1,
            aliases=["fiddle", "viola"])

SKELETON = {"body": (None, 0, "body"), "pegs": ("body", -1, None), "grip": ("body", 1, None),
            "prop": ("body", 2, "prop")}

ANGLE = 50.0
BOW_ANGLE = 140.0
REAL = {"len": 59.0, "body": 35.5}

PROPS = {
    "rounded": {"K": 3.2, "prof": [(0, 0), (0.6, 6.0), (2.5, 9.4), (6, 11.2), (10, 11.0), (13, 9.6), (16, 8.4),
                                   (18.5, 8.6), (21, 9.4), (24.5, 9.8), (28.5, 9.2), (32, 7.2), (34.6, 3.6),
                                   (35.5, 0)],
                "nh": 2.2, "ph": 2.4, "sr": 3.4, "bow": 66, "cross": (19.0, 0.38), "st": 1.8, "hr": 1.5,
                "gap": 0.0, "fb": (2.6, 1.9), "peg": 1.5},
    "simple": {"K": 3.2, "prof": [(0, 0), (0.8, 5.0), (3.5, 9.6), (8, 10.8), (12.5, 9.6), (14.6, 8.0), (15.4, 6.2), (17.6, 5.6),
                                  (19.8, 6.2), (20.6, 7.6), (22.5, 8.8), (28, 8.8), (32.5, 6.6), (35.5, 0)],
               "nh": 1.8, "ph": 2.0, "sr": 2.9, "bow": 68, "cross": (19.0, 0.38), "st": 1.5, "hr": 1.3,
               "gap": 0.0, "fb": (2.3, 1.6), "peg": 1.3},
    "professional": {"K": 3.2, "prof": [(0, 0), (0.5, 4.6), (1.8, 7.6), (4, 9.6), (7.5, 10.3), (11, 9.8),
                                        (13.4, 8.6), (14.6, 8.4), (15.2, 6.6), (17.2, 5.6), (19.4, 6.2),
                                        (20.2, 7.6), (20.8, 7.4), (23, 8.2), (26.5, 8.3), (30, 7.5), (33, 5.6),
                                        (34.8, 2.8), (35.5, 0)],
                     "nh": 1.25, "ph": 1.35, "sr": 2.2, "bow": 74, "cross": (18.5, 0.4), "st": 1.0, "hr": 0.8,
                     "gap": 1.1, "fb": (2.1, 1.2), "peg": 1.0},
}
NECK = (35.0, 48.5)
PEGBOX = (48.5, 55.0)
BRIDGE_T, FB_END, TAIL = 16.0, 21.5, (1.4, 12.0)


class Frame:
    """Local (t along the axis, v across: + = the lower-right side) in cm -> rig px (before r.ground())."""

    def __init__(self, K, angle=ANGLE, origin=(0.0, 0.0)):
        a = math.radians(angle)
        self.K, self.c, self.s, self.o = K, math.cos(a), math.sin(a), origin

    def __call__(self, pts):
        K, c, s, (ox, oy) = self.K, self.c, self.s, self.o
        return [[round(ox + K * (t * c + v * s), 2), round(oy + K * (-t * s + v * c), 2)] for t, v in pts]

    def pt(self, t, v=0.0):
        return self([(t, v)])[0]


def frames(P):
    """Violin frame F and bow frame B (s from the frog, w across: + = the stick side, up-right)."""
    F = Frame(P["K"])
    ct, share = P["cross"]
    cx, cy = F.pt(ct, 0)
    a = math.radians(BOW_ANGLE)
    d = (math.cos(a), -math.sin(a))
    s0 = share * P["bow"] * P["K"]
    frog = (cx - d[0] * s0, cy - d[1] * s0)
    return F, Frame(P["K"], BOW_ANGLE, frog)


def part(r, pid, at=(0, 0)):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(at), parent=parent, std=std, z=z)


def outline(P):
    """Body outline (t, v), right (v+) side up the profile then the left side back down."""
    right = [(t, hw) for t, hw in P["prof"]]
    left = [(t, -hw) for t, hw in reversed(P["prof"][1:-1])]
    return right + left


def rim(P, t0, t1, depth, side=1, n=14):
    """A crescent hugging the body rim on one side between t0 and t1 (tapering to nothing at both ends)."""
    prof = P["prof"]

    def hw(t):
        for (ta, a), (tb, b) in zip(prof, prof[1:]):
            if ta <= t <= tb:
                return a + (b - a) * (t - ta) / max(tb - ta, 1e-6)
        return 0.0
    ts = [t0 + (t1 - t0) * i / n for i in range(n + 1)]
    outer = [(t, side * (hw(t) - 0.15)) for t in ts]
    inner = [(t, side * (hw(t) - 0.15 - depth * math.sin(math.pi * (t - t0) / (t1 - t0)))) for t in reversed(ts)]
    return outer + inner


def box(t0, v0, t1, v1):
    return [(t0, v0), (t1, v0), (t1, v1), (t0, v1)]


def taper(t0, h0, t1, h1):
    return [(t0, -h0), (t1, -h1), (t1, h1), (t0, h0)]


def fhole(side, P, k=1.0):
    """f-hole centre line (t, v) on one side of the bridge: a long S from the lower eye up to the upper eye."""
    v = side * 3.6 * k
    return [(BRIDGE_T - 4.2, v + side * 0.9 * k), (BRIDGE_T - 1.6, v + side * 0.1 * k),
            (BRIDGE_T + 1.6, v - side * 0.1 * k), (BRIDGE_T + 4.2, v - side * 0.9 * k)]


def draw_rounded(r, P, F, B):
    part(r, "body")
    r.poly(F(even(soft(outline(P), 2.2, 64), 1.0)), "$wood", smooth=True)
    r.poly(F(soft(taper(NECK[0] - 1, P["nh"] * 1.1, PEGBOX[1], P["ph"]), 0.8, 20)), "$wood", smooth=True)
    sc = F.pt(PEGBOX[1] + P["sr"] * 0.55, 0)
    r.circle(sc[0], sc[1], P["sr"] * P["K"], "$wood")
    r.poly(F(rim(P, 1.2, 15.0, 2.2)), "$wood.shade", smooth=True, stroke="none")
    r.poly(F(rim(P, 20.2, 34.0, 1.8)), "$wood.shade", smooth=True, stroke="none")
    r.circle(sc[0], sc[1], P["sr"] * P["K"] * 0.45, "$wood.shade", stroke="none")
    fw0, fw1 = P["fb"]
    r.poly(F(soft(taper(FB_END, fw0, NECK[1], fw1), 0.7, 16)), "$ebony", smooth=True, stroke="none")
    r.poly(F(soft(taper(TAIL[0], 2.6, TAIL[1], 1.6), 0.9, 18)), "$ebony", smooth=True, stroke="none")
    for side in (-1, 1):
        r.poly(thick(F(spline([(t, v * 1.25) for t, v in fhole(side, P)], 4, closed=False)), 5.2),
               "$hole", stroke="none")
    for v in (-0.9, 0.9):
        r.poly(thick(F([(TAIL[1] - 0.6, v * 1.2), (NECK[1] + 0.2, v * 0.7)]), 3.0), "$string", stroke="none")
    r.poly(F(soft(box(BRIDGE_T - 0.8, -3.6, BRIDGE_T + 0.8, 3.6), 0.6, 14)), "$bridge", smooth=True,
           stroke="none")
    part(r, "pegs", F.pt(51.5, 0))
    for t in (50.0, 53.2):
        for side in (-1, 1):
            a, b = F.pt(t, 0), F.pt(t, side * (P["ph"] + P["peg"] * 1.6))
            r.capsule(a, b, P["peg"] * P["K"], fill="$ebony_peg")
    part(r, "grip", F.pt(42.0, 0))
    L = P["bow"]
    part(r, "prop", B.pt(2.0, 0.6))
    top = P["hr"] / 2 + P["st"] / 2
    r.capsule(B.pt(-1.0, top), B.pt(L - 0.6, top + 0.3), P["st"] * P["K"] / 2, fill="$stick")
    r.capsule(B.pt(3.0, 0.0), B.pt(L - 2.0, 0.0), P["hr"] * P["K"] / 2, fill="$hair")
    r.poly(B(soft(box(L - 2.8, -0.9, L + 0.3, P["hr"] / 2 + P["st"] + 0.6), 0.8, 16)), "$stick", smooth=True)
    r.poly(B(soft(box(-0.4, -1.4, 4.8, P["hr"] / 2 + P["st"]), 1.0, 18)), "$frog", smooth=True)


def draw_simple(r, P, F, B):
    part(r, "body")
    body = fillet(outline(P), 0.35, 2)
    r.poly(F(body), "$wood")
    r.poly(F(fillet(taper(NECK[0] - 1, P["nh"], PEGBOX[1], P["ph"]), 0.25, 2)), "$wood")
    sr = P["sr"]
    sc = PEGBOX[1] + sr * 0.6
    head = [(sc + sr * math.cos(a), sr * math.sin(a)) for a in (math.pi * 2 * i / 8 + math.pi / 8 for i in range(8))]
    r.poly(F(head), "$wood")
    _, dark = shade_split(body, (-1.0, 3.4), (37.0, 3.4), least=1.5)
    if dark:
        r.poly(F(dark), "$wood.shade", stroke="none")
    _, dark = shade_split(head, (sc - sr - 1, sr * 0.15), (sc + sr + 1, sr * 0.15), least=0.8)
    if dark:
        r.poly(F(dark), "$wood.shade", stroke="none")
    fw0, fw1 = P["fb"]
    r.poly(F(taper(FB_END, fw0, NECK[1], fw1)), "$ebony", stroke="none")
    r.poly(F(fillet(taper(TAIL[0], 2.4, TAIL[1], 1.4), 0.3, 2)), "$ebony", stroke="none")
    for side in (-1, 1):
        r.poly(thick(F(fhole(side, P, 1.15)), 4.2, join="mitre", cap="butt"), "$hole", stroke="none")
    for v in (-0.75, 0.75):
        r.poly(thick(F([(TAIL[1] - 0.5, v * 1.1), (NECK[1] + 0.2, v * 0.65)]), 2.6, cap="butt"), "$string",
               stroke="none")
    r.poly(F(box(BRIDGE_T - 0.7, -3.3, BRIDGE_T + 0.7, 3.3)), "$bridge", stroke="none")
    part(r, "pegs", F.pt(51.5, 0))
    for t in (50.0, 53.2):
        for side in (-1, 1):
            r.poly(F(box(t - P["peg"], 0, t + P["peg"], side * (P["ph"] + P["peg"] * 1.8))), "$ebony_peg")
    part(r, "grip", F.pt(42.0, 0))
    L = P["bow"]
    part(r, "prop", B.pt(2.0, 0.6))
    top = P["hr"] / 2 + P["st"] / 2
    r.poly(thick(B([(-1.0, top), (L * 0.5, top - 0.1), (L - 0.6, top + 0.3)]), P["st"] * P["K"], join="mitre",
                 cap="butt"), "$stick")
    r.poly(thick(B([(3.0, 0.0), (L - 2.0, 0.0)]), P["hr"] * P["K"], cap="butt"), "$hair")
    r.poly(B([(L - 2.6, -0.8), (L + 0.2, -0.2), (L + 0.2, top + P["st"] / 2 + 0.4), (L - 2.6, top + 0.2)]), "$stick")
    r.poly(B(fillet(box(-0.4, -1.3, 4.6, top + P["st"] / 2), 0.25, 2)), "$frog")


def draw_professional(r, P, F, B):
    part(r, "body")
    body = even(spline(outline(P), 4), 0.6)
    r.poly(F(body), "$wood", smooth=True)
    r.poly(F(fillet(taper(NECK[0] - 1, P["nh"], PEGBOX[1], P["ph"]), 0.3, 3)), "$wood")
    sc = F.pt(PEGBOX[1] + P["sr"] * 0.6, 0)
    r.circle(sc[0], sc[1], P["sr"] * P["K"], "$wood")
    r.poly(F(rim(P, 1.0, 14.0, 1.3)), "$wood.shade", smooth=True, stroke="none")
    r.poly(F(rim(P, 20.6, 34.4, 1.1)), "$wood.shade", smooth=True, stroke="none")
    r.poly(F(rim(P, 3.0, 11.0, 0.7, side=-1)), "$wood.light", smooth=True, stroke="none")
    r.poly(F(rim(P, 23.0, 30.0, 0.6, side=-1)), "$wood.light", smooth=True, stroke="none")
    r.circle(sc[0], sc[1], P["sr"] * P["K"] * 0.5, "$wood.shade", stroke="none")
    fw0, fw1 = P["fb"]
    r.poly(F(fillet(taper(FB_END, fw0, NECK[1], fw1), 0.3, 2)), "$ebony")
    r.poly(F(fillet(taper(TAIL[0], 2.1, TAIL[1], 1.1), 0.4, 3)), "$ebony")
    for side in (-1, 1):
        r.poly(thick(F(spline(fhole(side, P), 4, closed=False)), 2.6), "$hole", stroke="none")
    for v in (-1.5, -0.5, 0.5, 1.5):
        r.poly(thick(F([(TAIL[1] - 0.4, v * 0.95), (NECK[1] + 0.1, v * 0.5)]), 1.2, cap="butt"), "$string",
               stroke="none")
    r.poly(F(fillet(box(BRIDGE_T - 0.5, -2.6, BRIDGE_T + 0.5, 2.6), 0.2, 2)), "$bridge")
    part(r, "pegs", F.pt(51.5, 0))
    for t in (50.0, 53.2):
        for side in (-1, 1):
            a, b = F.pt(t, side * P["ph"]), F.pt(t, side * (P["ph"] + 1.8))
            r.capsule(a, b, P["peg"] * P["K"] * 0.6, P["peg"] * P["K"], fill="$ebony_peg")
    part(r, "grip", F.pt(42.0, 0))
    L = P["bow"]
    part(r, "prop", B.pt(2.0, 0.6))
    g = P["gap"]
    stick = [(-0.8, 1.5), (L * 0.25, 0.8 + g), (L * 0.5, 0.6 + g), (L * 0.75, 0.8 + g), (L - 0.8, 1.6)]
    r.poly(thick(B(spline(stick, 6, closed=False)), P["st"] * P["K"]), "$stick")
    r.poly(thick(B([(4.0, 0.0), (L - 1.8, 0.2)]), P["hr"] * P["K"], cap="butt"), "$hair")
    r.poly(B(fillet([(L - 2.2, -0.4), (L + 0.2, 0.9), (L + 0.2, 2.1), (L - 1.6, 1.6)], 0.3, 2)), "$stick")
    r.poly(B(fillet(box(0.0, -0.7, 4.4, 1.6), 0.3, 2)), "$frog")
    r.poly(B(fillet(box(-1.4, 0.2, 0.0, 1.4), 0.25, 2)), "$metal")


COLOURS = {
    "rounded": {"wood": "#e07a2c", "ebony": "#4a4f5a", "ebony_peg": "#5d4037", "hole": "#4a2410",
                "bridge": "#ffe0a8", "string": "#fff3dc", "stick": "#a8501e", "hair": "#fff3dc", "frog": "#5d4037",
                "line": "#5a2a0c"},
    "simple": {"wood": "#e0863a", "ebony": "#4a4f5a", "ebony_peg": "#5d4037", "hole": "#5a2a10",
               "bridge": "#ffe0a8", "string": "#fff3dc", "stick": "#b05a28", "hair": "#fff3dc", "frog": "#5d4037",
               "line": "#86461a"},
    "professional": {"wood": "#b8662e", "ebony": "#555a63", "ebony_peg": "#5d4037", "hole": "#3a1c0c",
                     "bridge": "#e8c894", "string": "#d8d8d0", "stick": "#8a4424", "hair": "#f8efdc",
                     "frog": "#555a63", "metal": "#c4cad1", "line": "#4a2812"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky toy violin with plump bouts, a fat neck, a big round scroll and a chunky two-tone bow",
        "simple": "a cut-card violin with faceted bouts, a square-cut scroll, a straight-chord shade and a crisp bow",
        "professional": "a real-ratio violin with pointed corners, four strings, a rim shade and a light streak, and "
                        "a slim cambered bow"}


def _make(style):
    P = PROPS[style]
    r = Rig("Violin", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    F, B = frames(P)
    DRAW[style](r, P, F, B)
    r.draw("off")
    r.draw()
    r.ground()
    return r


def _size():
    """size_cm from the middle style (simple): violin real length REAL['len'] along the axis."""
    x0, y0, x1, y1 = bounds(_make("simple").shapes())
    k = 1.0 / PROPS["simple"]["K"]
    return {"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 12.0}


def build(style: str) -> Rig:
    r = _make(style)
    r.asset(style=style, size_cm=_size(), **META)
    r.view("side", {})
    low = bounds([sh for p in r.data["parts"] if p["id"] != "prop" for sh in p["shapes"]])[3]
    r.state("bow", {"prop": {"swap": "plain"}, "body": {"y": 0}})
    r.state("no_bow", {"prop": {"swap": "off"}, "body": {"y": in_px(round(-low, 2))}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} violin face on, leaning about 40 degrees with the scroll up and right, its bow laid "
        f"across the strings the other way (tip up-left): {LOOK[style]}; orange-brown varnished wood, black "
        f"fingerboard and tailpiece, cream bow hair. States bow (as drawn) and no_bow (the bow put away). Default "
        f"motion sway: the bow (part prop, pivot at the frog) strokes to and fro. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "violin"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"violin-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
