#!/usr/bin/env python3
""""adhesive bandage" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the fabric strip with its vent holes, pivot at its centre) and pad (the gauze pad,
  its own part so a colour variant or a scene can tell it apart), the same in every style;
- ``PROPS``: per style the strip length / width, end radius, pad share and vent-hole layout;
- ``draw_<style>(r, P, F)``: that style's own construction in the strip's local frame ``F`` (u along the strip,
  v across), turned to ``ANGLE`` like the emoji;
- ``build(style)``: skeleton + drawing + ground + metadata + strip colour variants (tan / pink / blue).

    python scripts/dev/assets/items/adhesive_bandage.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/adhesive_bandage.py --style simple --save

A plaster lying face up, leaning about 40 degrees (long thin thing rule), right end up: a tan fabric strip with
round ends, rows of small vent holes on both tabs and a white gauze pad in the middle. Rounded = one soft chunky
strip with a pillowy pad, flat; simple = crisp cut-card strip with faceted ends, square vent holes and one
straight-chord shade along the lower edge; professional = real 7.2 x 1.9 cm ratio, thin colour edge round the pad, a hard underside
shade, a quilted pad and a light streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="adhesive_bandage", name="adhesive bandage", emoji="1FA79", group="objects", subgroup="medical",
            tags=["adhesive bandage", "bandage", "plaster", "band-aid", "first aid", "injury", "wound", "medical",
                  "heal", "ouch"],
            kind="object", template="object_rigid", drawn="side", main="strip", tier=1,
            aliases=["plaster", "band aid", "sticking plaster"])

SKELETON = {"body": (None, 0, "body"), "pad": ("body", 1, None)}

ANGLE = 40.0
REAL_L = 7.2

PROPS = {
    "rounded": {"L": 186, "W": 62, "rad": 30, "pad": 0.36, "pw": 9, "cols": 2, "rows": 2, "hr": 3.6, "hx": 13,
                "hs": 15},
    "simple": {"L": 190, "W": 56, "rad": 0, "pad": 0.36, "pw": 7, "cols": 2, "rows": 3, "hr": 2.8, "hx": 12,
               "hs": 13},
    "professional": {"L": 196, "W": 52, "rad": 24, "pad": 0.34, "pw": 5, "cols": 3, "rows": 3, "hr": 1.8,
                     "hx": 9, "hs": 10},
}


class Frame:
    """Local (u along the strip, v across, v down) -> rig px turned to ANGLE (before r.ground())."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)] for u, v in pts]

    def pt(self, u, v):
        return self([(u, v)])[0]


def part(r, pid, at=(0, 0)):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(at), parent=parent, std=std, z=z)


def box(u0, v0, u1, v1):
    return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]


def holes(P):
    """Vent-hole centres (u, v) on both tabs, mirrored about the pad."""
    pl = P["L"] * P["pad"] / 2
    rows = P["rows"]
    vs = [0.0] if rows == 1 else [(-0.5 + i / (rows - 1)) * P["W"] * 0.46 for i in range(rows)]
    out = []
    for side in (-1, 1):
        for c in range(P["cols"]):
            u = side * (pl + P["hx"] + c * P["hs"])
            for k, v in enumerate(vs):
                out.append((u + (side * P["hs"] * 0.5 if (k % 2 and P["cols"] > 1) else 0), v))
    return out


def draw_rounded(r, P, F):
    L, W = P["L"], P["W"]
    part(r, "body")
    r.poly(F(even(soft(box(-L / 2, -W / 2, L / 2, W / 2), P["rad"], 56), 4)), "$strip", smooth=True)
    for u, v in holes(P):
        r.circle(*F.pt(u, v), P["hr"], "$strip.shade", stroke="none")
    part(r, "pad")
    pl, pw = L * P["pad"] / 2, W / 2 - P["pw"]
    r.poly(F(even(soft(box(-pl, -pw, pl, pw), 11, 40), 3)), "$pad", smooth=True, stroke="none")


def draw_simple(r, P, F):
    L, W = P["L"], P["W"]
    cu = L / 2 - W / 2 * 0.92
    right = [(cu + math.cos(a) * W / 2 * 0.92, math.sin(a) * W / 2)
             for a in (-math.pi / 2 + math.pi * i / 4 for i in range(5))]
    left = [(-u, -v) for u, v in right]
    strip = fillet(right + left, 2.5, 2)
    part(r, "body")
    r.poly(F(strip), "$strip")
    _, dark = shade_split(strip, (-L * 0.15, W / 2 + 2), (L / 2 + 2, W * 0.02), least=6)
    if dark:
        r.poly(F(dark), "$strip.shade", stroke="none")
    for u, v in holes(P):
        h = P["hr"]
        r.poly(F(box(u - h, v - h, u + h, v + h)), "$strip.shade", stroke="none")
    part(r, "pad")
    pl, pw = L * P["pad"] / 2, W / 2 - P["pw"]
    pad = fillet(box(-pl, -pw, pl, pw), 3, 2)
    r.poly(F(pad), "$pad", stroke="none")


def draw_professional(r, P, F):
    L, W = P["L"], P["W"]
    strip = even(soft(box(-L / 2, -W / 2, L / 2, W / 2), P["rad"], 64), 3)
    part(r, "body")
    r.poly(F(strip), "$strip", smooth=True)
    band = clip(strip, box(-L / 2 - 2, W / 2 - 8, L / 2 + 2, W / 2 + 2))
    if band:
        r.poly(F(band), "$strip.shade", stroke="none")
    r.poly(F(soft(box(-L / 2 + 14, -W / 2 + 5, -L * 0.24, -W / 2 + 8.5), 1.7, 16)), "$strip.light",
           stroke="none")
    for u, v in holes(P):
        r.circle(*F.pt(u, v), P["hr"], "$strip.shade", stroke="none")
    part(r, "pad")
    pl, pw = L * P["pad"] / 2, W / 2 - P["pw"]
    pad = fillet(box(-pl, -pw, pl, pw), 3, 3)
    r.poly(F(pad), "$pad")
    r.poly(F(clip(pad, box(-pl - 1, pw - 5, pl + 1, pw + 1))), "$pad.shade", stroke="none")
    for i in range(5):
        for j in range(3):
            u = -pl + pl * 2 * (i + 0.5) / 5
            v = -pw + (pw * 2 - 5) * (j + 0.5) / 3
            r.circle(*F.pt(u, v), 1.3, "$pad.shade", stroke="none")


COLOURS = {
    "rounded": {"strip": "#eda65e", "pad": "#fff3dc", "line": "#5a3510"},
    "simple": {"strip": "#e8a560", "pad": "#fff3dc", "line": "#7d5228"},
    "professional": {"strip": "#cf9f6e", "pad": "#f8efdc", "line": "#533f2c"},
}
STRIP = {
    "tan": {s: (c["strip"], c["line"]) for s, c in COLOURS.items()},
    "pink": {"rounded": ("#ff8fa3", "#6a1e30"), "simple": ("#ff8fa3", "#9a3a50"),
             "professional": ("#d98a9a", "#573038")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#1f4f99"),
             "professional": ("#3a7cc4", "#1d3e62")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft chunky strip with a pillowy pad and round vent dots",
        "simple": "a crisp cut-card strip with faceted ends, square vent holes and a straight-chord shade",
        "professional": "a real-ratio strip with a quilted gauze pad, an underside shade and a light streak"}


def _make(style):
    r = Rig("Adhesive bandage", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=COLOURS[style])
    DRAW[style](r, PROPS[style], Frame())
    r.ground()
    return r


def _size():
    """size_cm from the middle style (simple): real length REAL_L, drawn box at the lean."""
    x0, y0, x1, y1 = bounds(_make("simple").shapes())
    k = REAL_L / PROPS["simple"]["L"]
    return {"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 0.3}


def build(style: str) -> Rig:
    r = _make(style)
    r.asset(style=style, size_cm=_size(), **META)
    r.view("side", {})
    for name, cols in STRIP.items():
        fill, ink = cols[style]
        r.variant("colour", name, colours={"strip": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} adhesive bandage (plaster) lying face up, leaning about 40 "
                             f"degrees with the right end up: {LOOK[style]}; tan fabric strip, white gauze pad "
                             f"(part pad); strip colours tan / pink / blue. To stick it on a character, attach it "
                             f"to a body part (e.g. the head or a hand, point centre) at a small scale.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "adhesive_bandage"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"adhesive_bandage-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
