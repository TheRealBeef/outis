#!/usr/bin/env python3
"""Love hotel in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) + door / door_l (the two entrance doors, each sliding to its own jamb: states
  closed / open) + sign (the roof heart: state on lights it), the same in every style;
- ``PROPS``: proportions per style (half width, wall height, door half width / height, heart centre / half width);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states, the sign's glow and the lights-on variant.

    python scripts/dev/assets/items/love_hotel.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/love_hotel.py --style simple --save

A small pink hotel known by the big red heart standing on its roof. Styles differ by shape language: rounded = one
soft toy hull, arched windows round a heart window, scalloped canopy; simple = cut-card blocks with a stepped roof
edge, a faceted heart, one straight-chord shade; professional = a four-floor block with a shaded side face, window
bays, a cornice, the heart on a sign frame with a gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, chord_split, even, soft  # noqa: E402

META = dict(id="love_hotel", name="love hotel", emoji="1F3E9", group="travel_places", subgroup="place-building",
            tags=["hotel", "love", "heart", "building", "romance", "couple", "night", "city"],
            kind="place", template="object_rigid", drawn="side", main="wall", tier=2,
            aliases=["romance hotel", "couples hotel", "heart hotel"])
REAL_H = 1700

SKELETON = {"body": (None, 0), "door": ("body", 1), "door_l": ("body", 1), "sign": ("body", 2)}

# door = (half width, height), heart = (centre y, half width)
PROPS = {
    "rounded": {"w": 66, "h": 118, "door": (19, 36), "heart": (-147, 33)},
    "simple": {"w": 64, "h": 116, "door": (18, 34), "heart": (-153, 32)},
    "professional": {"w": 62, "h": 138, "door": (13, 24), "heart": (-168, 24)},
}
DOOR_X = {"rounded": 0, "simple": 0, "professional": -10}


def joints(P, style):
    hw, dh = P["door"]
    x = DOOR_X[style]
    return {"body": (0, 0), "door": (x - hw, -dh / 2), "door_l": (x + hw, -dh / 2),
            "sign": (x if style == "professional" else 0, P["heart"][0])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid in ("body", "door") else None, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def heart(cx, cy, hw, n=48):
    """A smooth heart outline centred on (cx, cy), half width hw."""
    k = hw / 16
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        out.append((cx + k * 16 * math.sin(t) ** 3,
                    cy - k * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t) + 2.5)))
    return out


def cut_heart(cx, cy, hw):
    """A heart cut from card: straight sides only."""
    half = [(0, -0.55), (0.3, -0.88), (0.68, -0.88), (1, -0.5), (1, -0.08), (0, 0.95)]
    pts = half + [(-x, y) for x, y in reversed(half[1:-1])]
    return [(cx + x * hw, cy + y * hw) for x, y in pts]


def arch(x, y0, y1, hw):
    return [(x - hw, y1)] + [(x - hw * math.cos(math.radians(a)), y0 + hw - hw * math.sin(math.radians(a)))
                             for a in range(0, 181, 15)] + [(x + hw, y1)]


def draw_rounded(r, J, P):
    w, h, (dw, dh), (hy, hh) = P["w"], P["h"], P["door"], P["heart"]
    part(r, J, "body")
    r.rrect(-w, -h, w * 2, h, 16, "$wall")
    r.rrect(-w - 7, -h - 7, w * 2 + 14, 19, 9.5, "$trim")
    for y in (-94, -60):
        for x in (-42, 42):
            r.poly(arch(x, y, y + 25, 11), "$window", stroke="none")
    r.poly(even(heart(0, -78, 17), 2.5), "$window", smooth=True, stroke="none")
    r.rect(-dw, -dh + 1, dw * 2, dh - 1, "$hall", stroke="none")
    r.rrect(-dw - 7, -dh - 15, dw * 2 + 14, 11, 5, "$trim", stroke="none")
    for i in range(4):
        r.circle(-dw - 7 + (dw * 2 + 14) * (i + 0.5) / 4, -dh - 5, 6.5, "$trim", stroke="none")
    for pid, s in (("door", -1), ("door_l", 1)):
        part(r, J, pid)
        r.rect(min(0, s * dw), -dh + 1, dw, dh - 1, "$door" if s < 0 else "$door.shade", stroke="none")
        r.rrect(s * 6 - 2.5, -dh * 0.66, 5, 14, 2.5, "$trim", stroke="none")
    part(r, J, "sign")
    pts = soft(heart(0, hy, hh), 5, 48)
    r.poly(pts, "$heart", smooth=True)
    r.draw("lit")
    r.poly(pts, "$heart", smooth=True)
    r.poly(even(heart(0, hy, hh * 0.6), 2.5), "$neon", smooth=True, stroke="none")
    r.draw()


def draw_simple(r, J, P):
    w, h, (dw, dh), (hy, hh) = P["w"], P["h"], P["door"], P["heart"]
    a, b = (w + 2, -h * 0.72), (-w * 0.1, 2)

    def shaded(pts, fill, a=a, b=b):
        lit, dark = chord_split(pts, a, b, 5)
        mid = lambda pc: sum((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) for x, y in pc)  # noqa: E731
        if lit and dark:
            if mid(lit) < 0:
                lit, dark = dark, lit
            r.poly(lit, fill, stroke="none")
            r.poly(dark, f"{fill}.shade", stroke="none")
        else:
            r.poly(pts, f"{fill}.shade" if mid(pts) < 0 else fill, stroke="none")

    part(r, J, "body")
    r.rrect(-w, -h, w * 2, h, 2, "$wall")
    r.poly([(-w - 6, -h + 4), (-w - 6, -h - 8), (-28, -h - 8), (-28, -h - 18), (28, -h - 18), (28, -h - 8),
            (w + 6, -h - 8), (w + 6, -h + 4)], "$trim")
    shaded(rect(-w, -h + 4, w, 0), "$wall")
    for y in (-100, -68):
        for x in (-43, 43):
            shaded(rect(x - 11, y, x + 11, y + 22), "$window")
    shaded(cut_heart(0, -80, 18), "$window")
    r.poly(rect(-dw, -dh, dw, 0), "$hall", stroke="none")
    r.poly([(-dw - 5, -dh - 11), (dw + 5, -dh - 11), (dw + 11, -dh), (-dw - 11, -dh)], "$trim", stroke="none")
    for pid, s in (("door", -1), ("door_l", 1)):
        part(r, J, pid)
        r.poly(rect(min(0, s * dw), -dh, max(0, s * dw), 0), "$door" if s < 0 else "$door.shade", stroke="none")
        r.poly(rect(s * 5.5 - 2.5, -dh * 0.62, s * 5.5 + 2.5, -dh * 0.28), "$trim", stroke="none")
    part(r, J, "sign")
    pts = cut_heart(0, hy, hh)
    ha, hb = (hh * 0.8, hy - hh), (0, hy + hh)
    r.poly(pts, "$heart")
    shaded(pts, "$heart", ha, hb)
    r.draw("lit")
    r.poly(pts, "$heart")
    r.poly(cut_heart(0, hy, hh * 0.6), "$neon", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    w, h, (dw, dh), (hy, hh) = P["w"], P["h"], P["door"], P["heart"]
    cx = DOOR_X["professional"]
    face = w - 20          # the front face ends here, the shaded side face runs on to w
    part(r, J, "body")
    for x in (cx - 13, cx + 13):
        r.poly(rect(x - 1.8, hy - 2, x + 1.8, -h - 6), "$frame")
    r.poly(rect(cx - 20, -h - 11, cx + 20, -h), "$frame")
    r.poly(rect(-w, -h, w, 0), "$wall")
    r.poly(rect(face, -h, w, 0), "$wall.shade", stroke="none")
    r.poly(rect(-w - 3, -h - 4, w + 3, -h + 4), "$trim")
    r.poly(rect(face, -h - 3, w + 2, -h + 3), "$trim.shade", stroke="none")
    xs = (-47, -22.4, 2.4, 27)
    for y in (-124, -96, -68):
        r.poly(rect(-w, y + 19, face, y + 22), "$trim", stroke="none")
        for x in xs:
            r.poly(rect(x - 7.5, y, x + 7.5, y + 18), "$window")
        r.poly(rect(face + 7, y, w - 6, y + 18), "$window.shade", stroke="none")
    for x in (xs[0], xs[3]):
        r.poly(rect(x - 7.5, -30, x + 7.5, -10), "$window")
    r.poly([(-53, -114), (-47.5, -122), (-44, -122), (-53, -109)], "#ffffff", stroke="none")
    r.poly(rect(cx - dw, -dh, cx + dw, 0), "$hall")
    r.poly(rect(cx - dw - 6, -dh - 7, cx + dw + 6, -dh), "$trim")
    r.poly(rect(cx - dw - 6, -dh - 2.6, cx + dw + 6, -dh), "$trim.shade", stroke="none")
    for pid, s in (("door", -1), ("door_l", 1)):
        x = J[pid][0]
        part(r, J, pid)
        r.poly(rect(min(x, cx), -dh, max(x, cx), 0), "$door")
        r.poly(rect(cx + s * 6.5 - 3.4, -dh + 4, cx + s * 6.5 + 3.4, -6), "$window", stroke="none")
    part(r, J, "sign")
    pts = heart(cx, hy, hh, 60)
    gloss = soft([(cx - 18.5, hy - 7), (cx - 15.5, hy - 14), (cx - 9.5, hy - 17.5), (cx - 8, hy - 15.5),
                  (cx - 13, hy - 12), (cx - 15.5, hy - 5.5)], 1.2, 30)
    r.poly(pts, "$heart", smooth=True)
    lit, dark = chord_split(heart(cx, hy, hh - 1.2, 60), (cx + hh, hy - hh * 0.35), (cx - hh * 0.2, hy + hh), 5)
    low = max((lit, dark), key=lambda pc: sum(p[0] for p in pc) / max(1, len(pc)))
    r.poly(low, "$heart.shade", stroke="none")
    r.poly(gloss, "#ffffff", smooth=True, stroke="none")
    r.draw("lit")
    r.poly(pts, "$heart", smooth=True)
    r.poly(heart(cx, hy, hh * 0.66, 48), "$neon", smooth=True, stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"wall": "#ff8fa3", "trim": "#fff3dc", "window": "#bfe3ff", "door": "#9b6bff", "hall": "#ffd23f",
                "heart": "#e8443a", "neon": "#ffd9e2", "line": "#5e1222"},
    "simple": {"wall": "#ff8fa3", "trim": "#fff3dc", "window": "#bfe3ff", "door": "#9b6bff", "hall": "#ffd23f",
               "heart": "#e8443a", "neon": "#ffd9e2", "line": "#97303f"},
    "professional": {"wall": "#dc8fa2", "trim": "#f8efdc", "window": "#a9cbe8", "door": "#7b5ea8",
                     "hall": "#e2b843", "heart": "#c94a3f", "neon": "#f7d3dc", "frame": "#9b9ea3",
                     "line": "#5c2a38"},
}
LIGHTS = {s: {"window": "#ffd23f" if s != "professional" else "#e2b843"} for s in COLOURS}
GLOW = {"rounded": "#ff8fa3", "simple": "#ff8fa3", "professional": "#e79aac"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy block with arched windows, a heart window and a scalloped canopy",
        "simple": "crisp cut-card blocks, a stepped roof edge, a faceted heart and one straight shade cut",
        "professional": "a four-floor block with a shaded side face, cornice, floor bands and the heart on a frame"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P, style)
    r = Rig("Love hotel", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1)})
    r.view("side", {})
    shut, slid = {"scale_x": 1}, {"scale_x": 0.2}
    r.state("closed", {"door": shut, "door_l": shut, "sign": {"swap": "plain"}})
    r.state("open", {"door": slid, "door_l": slid, "sign": {"swap": "plain"}})
    r.state("on", {"door": shut, "door_l": shut, "sign": {"swap": "lit"}})
    r.glow(J["sign"], P["heart"][1], GLOW[style], states=("on",), parent="body")
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} love hotel, front facade ({LOOK[style]}): pink walls, a big red "
                             "heart sign on the roof, purple double doors; large scenery (stays put); states "
                             "closed / open (the doors slide apart onto a warm hall) and on (the heart lit and "
                             "glowing, doors closed); variant lights on (warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3",
                                                  "love_hotel"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"love_hotel-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
