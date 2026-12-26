#!/usr/bin/env python3
""""pill" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the coloured body half, pivot at its round end on the ground) + cap (the white cap
  half over the body's open end, pivot at the seam; slides off in the "open" state), the same in every style;
- ``PROPS``: per style the capsule's length, radius, seam place and the cap's lip;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states (closed / open) + colour variants.

    python scripts/dev/assets/items/pill.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/pill.py --style simple --save

A two-piece medicine capsule leaning at 40 degrees (lean rule for long thin things): the red body half at the lower
left, its round end on the ground, the white cap half up and right. Rounded = a chunky soft toy capsule, flat, a
soft shade band down the lower-right side; simple = cut-card capsule with faceted ends, a small square step at the
cap and one straight-chord shade; professional = real-ratio capsule, a slim lip at the cap's rim, hard shade on the
underside and a white gloss streak along the top left.

Local coords: u along the capsule from the body's round end (0) to the cap's round end (L), v across it (+ = the
lower-right side); turned to 40 degrees, then r.ground() stands the lowest point on y 0 and centres x. No default
motion of its own; states closed (plain) / open (the cap slides off along the axis).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, fillet, shade_split, in_px  # noqa: E402

META = dict(id="pill", name="pill", emoji="1F48A", group="objects", subgroup="medical",
            tags=["pill", "capsule", "medicine", "drug", "tablet", "medication", "pharmacy", "health", "dose",
                  "vitamin"],
            kind="object", template="object_rigid", drawn="side", main="shell", tier=1,
            aliases=["capsule", "medicine", "tablet"])

SKELETON = {"body": (None, 0), "cap": ("body", 1)}

ANGLE = 40.0
REAL_L = 2.2

PROPS = {
    "rounded": {"L": 176, "R": 38, "us": 84, "ue": 112, "lip": 1.5, "open": 58},
    "simple": {"L": 184, "R": 34, "us": 88, "ue": 116, "lip": 2.0, "open": 60},
    "professional": {"L": 192, "R": 33, "us": 92, "ue": 122, "lip": 1.2, "open": 62},
}

COLOURS = {
    "rounded": {"shell": "#e8443a", "cap": "#fff3dc", "line": "#5a1410"},
    "simple": {"shell": "#e8443a", "cap": "#fff3dc", "line": "#8a2a20"},
    "professional": {"shell": "#c94a3f", "cap": "#f3f1ec", "gloss": "#ffffff", "line": "#501d19"},
}
VARIANTS = {
    "blue": {"rounded": {"shell": "#3d8bff", "line": "#143468"}, "simple": {"shell": "#3d8bff", "line": "#1f4f9a"},
             "professional": {"shell": "#3a7cc4", "line": "#1a3658"}},
    "yellow": {"rounded": {"shell": "#ffd23f", "line": "#5a4410"}, "simple": {"shell": "#ffd23f", "line": "#8a6a1a"},
               "professional": {"shell": "#e2b843", "line": "#5a4618"}},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE (before r.ground() moves the whole drawing)."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)] for u, v in pts]

    def pt(self, u, v):
        return self([(u, v)])[0]

    def along(self, d):
        """Rig px offset of a slide d along the axis."""
        return round(d * self.c, 2), round(-d * self.s, 2)


def arc(cu, R, a0, a1, n):
    """n + 1 points of a half circle round (cu, 0), angles in degrees (0 = +u, 90 = +v)."""
    return [(cu + R * math.cos(math.radians(a0 + (a1 - a0) * k / n)),
             R * math.sin(math.radians(a0 + (a1 - a0) * k / n))) for k in range(n + 1)]


def body_half(P, n, end_rad):
    """The body half (local): round end at u 0, a flat open end at ue (corners end_rad)."""
    R, ue = P["R"], P["ue"]
    pts = arc(R, R, 90, 270, n) + [(ue, -R), (ue, R)]
    return fillet(pts, [0] * (n + 1) + [end_rad, end_rad]) if end_rad else pts


def cap_half(P, n, end_rad):
    """The cap half (local): a flat rim at us (corners end_rad), round end at L, a lip wider than the body."""
    R, L, us = P["R"] + P["lip"], P["L"], P["us"]
    pts = [(us, R)] + [(us, -R)] + arc(L - P["R"], R, -90, 90, n)
    return fillet(pts, [end_rad, end_rad] + [0] * (n + 1)) if end_rad else pts


def underside(P, v0, u0=-5, u1=None):
    """A convex window over the lower-right side of the capsule."""
    u1 = P["L"] + 5 if u1 is None else u1
    return [(u0, v0), (u1, v0), (u1, P["R"] + 8), (u0, P["R"] + 8)]


def topside(P, v0, u0=-5, u1=None):
    u1 = P["L"] + 5 if u1 is None else u1
    return [(u0, -P["R"] - 8), (u1, -P["R"] - 8), (u1, v0), (u0, v0)]


def parts(r, P, F):
    r.part("body", F.pt(P["R"], 0), parent=None, std="body", z=SKELETON["body"][1])


def cap_part(r, P, F):
    r.part("cap", F.pt(P["us"], 0), parent="body", z=SKELETON["cap"][1])


def draw_rounded(r, P, F):
    R = P["R"]
    parts(r, P, F)
    body = even(body_half(P, 12, 10), 3)
    r.poly(F(body), "$shell", smooth=True)
    band = clip(body, underside(P, R * 0.42))
    if band:
        r.poly(F(band), "$shell.shade", stroke="none")
    cap_part(r, P, F)
    cap = even(cap_half(P, 12, 7), 3)
    r.poly(F(cap), "$cap", smooth=True)
    band = clip(cap, underside(P, R * 0.42))
    if band:
        r.poly(F(band), "$cap.shade", stroke="none")


def draw_simple(r, P, F):
    R = P["R"]
    parts(r, P, F)
    body = body_half(P, 4, 3)
    r.poly(F(body), "$shell")
    a, b = (-5, R * 0.3), (P["L"] + 5, R * 0.18)
    _, dark = shade_split(body, a, b, least=6)
    if dark:
        r.poly(F(dark), "$shell.shade", stroke="none")
    cap_part(r, P, F)
    cap = cap_half(P, 4, 3)
    r.poly(F(cap), "$cap")
    _, dark = shade_split(cap, a, b, least=6)
    if dark:
        r.poly(F(dark), "$cap.shade", stroke="none")


def draw_professional(r, P, F):
    R = P["R"]
    parts(r, P, F)
    body = body_half(P, 20, 3)
    r.poly(F(body), "$shell")
    sh = clip(body, underside(P, R * 0.5))
    if sh:
        r.poly(F(sh), "$shell.shade", stroke="none")
    streak = [(R * 0.75, -R * 0.6), (P["us"] - 24, -R * 0.64), (P["us"] - 22, -R * 0.48), (R * 0.8, -R * 0.44)]
    r.poly(F(fillet(streak, 3)), "$gloss", stroke="none")
    cap_part(r, P, F)
    cap = cap_half(P, 20, 2.5)
    r.poly(F(cap), "$cap")
    sh = clip(cap, underside(P, R * 0.5))
    if sh:
        r.poly(F(sh), "$cap.shade", stroke="none")
    rim = [(P["us"] + 1, -R - P["lip"] + 2), (P["us"] + 5, -R - P["lip"] + 2), (P["us"] + 5, R + P["lip"] - 2),
           (P["us"] + 1, R + P["lip"] - 2)]
    r.poly(F(rim), "$cap.shade", stroke="none")
    streak = [(P["us"] + 16, -R * 0.6), (P["L"] - R * 1.0, -R * 0.64), (P["L"] - R * 1.02, -R * 0.48),
              (P["us"] + 18, -R * 0.44)]
    r.poly(F(fillet(streak, 3)), "$gloss", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "chunky soft toy capsule, flat, a soft shade band down the lower-right side",
        "simple": "cut-card capsule with faceted ends, a square step at the cap and one straight-chord shade",
        "professional": "real-ratio capsule with a slim cap lip, a hard underside shade and white gloss streaks"}


def _make(style):
    P = PROPS[style]
    F = Frame()
    r = Rig("Pill", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P, F)
    r.ground()
    dx, dy = F.along(P["open"])
    r.state("closed", {"cap": {"x": 0, "y": 0}})
    r.state("open", {"cap": {"x": in_px(dx), "y": in_px(dy)}})
    return r


def _size():
    """size_cm from the middle style (simple): real length REAL_L, drawn box at the lean."""
    r = _make("simple")
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_L / PROPS["simple"]["L"]
    return {"h": round((y1 - y0) * k, 2), "w": round((x1 - x0) * k, 2), "d": 0.8}


def build(style: str) -> Rig:
    r = _make(style)
    r.asset(style=style, size_cm=_size(), **META)
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    r.data["description"] = (f"{style.capitalize()} two-piece medicine capsule leaning at 40 degrees, red body half "
                             f"at the lower left on the ground, white cap half up and right: {LOOK[style]}; states "
                             f"closed / open (the cap slides off along the axis); colour variants blue and yellow.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "pill"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"pill-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
