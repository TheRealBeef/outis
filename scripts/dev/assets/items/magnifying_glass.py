#!/usr/bin/env python3
"""Magnifying glass in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root: the lens, rim + glass) + ferrule (the metal collar, another material) + handle (the
  grip), the same in every style;
- ``PROPS``: proportions per style (lens radius, rim width, ferrule, grip);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the black colour variant.

    python scripts/dev/assets/items/magnifying_glass.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/magnifying_glass.py --style simple --save

Side view of a hand magnifier tilted 45 degrees, facing right: the round lens up on the right, the handle running
down to the lower left, its end on the ground. Rounded = a chunky round rim with a fat pill handle, flat, a soft
shade crescent in the glass; simple = a faceted 12-sided rim and glass, straight-sided handle, one straight-chord
shade per piece; professional = real-ratio thin rim, slim flared grip, thin colour edges, hard shade + a white
gloss streak on the glass.

Rig coords: y down, ground at y 0, x 0 under the drawing's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="magnifying_glass", name="magnifying glass", emoji="1F50D", group="objects",
            subgroup="light & video",
            tags=["magnifying glass", "magnifier", "search", "find", "zoom", "lens", "inspect", "detective"],
            kind="object", template="object_rigid", drawn="side", main="frame", tier=1,
            aliases=["magnifier", "hand lens", "search"])
REAL_LENGTH_CM = 25.0

SKELETON = {"body": (None, 0), "ferrule": ("body", -1), "handle": ("body", -2)}

PROPS = {
    "rounded": {"lens": (50, 12), "ferrule": (14, 26), "grip": (66, 28, 32)},
    "simple": {"lens": (47, 9), "ferrule": (15, 22), "grip": (76, 22, 26), "square_end": True, "cut": 3.5},
    "professional": {"lens": (43, 6), "ferrule": (15, 16), "grip": (92, 13, 17)},
}
S = math.sqrt(0.5)
D = (-S, S)
N = (S, S)


def at(u, v=0.0, o=(0.0, 0.0)):
    """Axis frame -> rig px: u along the handle from the lens centre, v across it (+ = lower right side)."""
    return (round(o[0] + u * D[0] + v * N[0], 2), round(o[1] + u * D[1] + v * N[1], 2))


def origin(P):
    """Lens centre in rig px: handle end on y 0, the whole drawing centred on x 0."""
    R, _t = P["lens"]
    f, _fw = P["ferrule"]
    L, _w0, w1 = P["grip"]
    end = R + f + L
    if P.get("square_end"):
        lo_y = (end - P.get("cut", 0.0)) * S + w1 / 2 * S
    else:
        lo_y = (end - w1 / 2) * S + w1 / 2
    lo_x = at(end, 0)[0] - w1 / 2
    cx = -(lo_x + R) / 2
    return (round(cx, 2), round(-lo_y, 2))


def joints(P):
    o = origin(P)
    R = P["lens"][0]
    return {"body": o, "ferrule": at(R - 2, 0, o), "handle": at(R + P["ferrule"][0], 0, o)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def ax_quad(o, u0, u1, w0, w1, cut=0.0):
    """A straight-sided piece along the handle axis, corners cut by ``cut``."""
    if not cut:
        return [at(u0, -w0 / 2, o), at(u1, -w1 / 2, o), at(u1, w1 / 2, o), at(u0, w0 / 2, o)]
    return [at(u0, -w0 / 2 + cut, o), at(u0 + cut, -w0 / 2, o), at(u1 - cut, -w1 / 2, o), at(u1, -w1 / 2 + cut, o),
            at(u1, w1 / 2 - cut, o), at(u1 - cut, w1 / 2, o), at(u0 + cut, w0 / 2, o), at(u0, w0 / 2 - cut, o)]


def facets(cx, cy, rad, n=12, a0=15.0):
    return [(round(cx + rad * math.cos(math.radians(a0 + 360 * i / n)), 2),
             round(cy + rad * math.sin(math.radians(a0 + 360 * i / n)), 2)) for i in range(n)]


def draw_rounded(r, J, P):
    o = J["body"]
    R, t = P["lens"]
    f, fw = P["ferrule"]
    L, w0, w1 = P["grip"]
    part(r, J, "body")
    r.circle(o[0], o[1], R, "$frame")
    r.circle(o[0], o[1], R - t, "$glass", stroke="none")
    r.poly(crescent(o[0], o[1], R - t - 1, R - t - 1, -25, 125, 13), "$glass.shade", smooth=True, stroke="none")
    part(r, J, "ferrule")
    r.capsule(at(R - 8, 0, o), at(R + f, 0, o), fw / 2, fill="$metal")
    part(r, J, "handle")
    r.capsule(at(R + f - 4, 0, o), at(R + f + L - w1 / 2, 0, o), w0 / 2, w1 / 2, fill="$frame")


def draw_simple(r, J, P):
    o = J["body"]
    R, t = P["lens"]
    f, fw = P["ferrule"]
    L, w0, w1 = P["grip"]
    part(r, J, "body")
    rim = facets(o[0], o[1], R)
    r.poly(rim, "$frame")
    _, dark = chord_split(rim, (o[0] - R * 0.6, o[1] + R * 0.7), (o[0] + R * 0.7, o[1] - R * 0.6), least=6)
    if dark:
        r.poly(dark, "$frame.shade", stroke="none")
    glass = facets(o[0], o[1], R - t)
    r.poly(glass, "$glass", stroke="none")
    _, dark = chord_split(glass, (o[0] - R * 0.45, o[1] + R * 0.8), (o[0] + R * 0.8, o[1] - R * 0.45), least=6)
    if dark:
        r.poly(dark, "$glass.shade", stroke="none")
    part(r, J, "ferrule")
    fer = ax_quad(o, R - 6, R + f, fw, fw, cut=2.5)
    r.poly(fer, "$metal")
    _, dark = chord_split(fer, at(R + f + 5, 1, o), at(R - 10, 1, o), least=3)
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")
    part(r, J, "handle")
    grip = ax_quad(o, R + f - 3, R + f + L, w0, w1, cut=3.5)
    r.poly(grip, "$frame")
    _, dark = chord_split(grip, at(R + f + L + 5, 1.5, o), at(R + f - 8, 1.5, o), least=4)
    if dark:
        r.poly(dark, "$frame.shade", stroke="none")


def draw_professional(r, J, P):
    o = J["body"]
    R, t = P["lens"]
    f, fw = P["ferrule"]
    L, w0, w1 = P["grip"]
    part(r, J, "body")
    r.circle(o[0], o[1], R, "$frame")
    r.poly(crescent(o[0], o[1], R - 0.8, R - 0.8, -10, 110, t * 0.55), "$frame.shade", smooth=True, stroke="none")
    r.circle(o[0], o[1], R - t, "$glass")
    r.poly(crescent(o[0], o[1], R - t - 1.2, R - t - 1.2, -15, 115, 9), "$glass.shade", smooth=True,
           stroke="none")
    g = (o[0] - (R - t) * 0.5, o[1] - (R - t) * 0.5)
    r.ellipse(g[0], g[1], 12, 3.2, "#ffffff", rotate=-45, stroke="none")
    part(r, J, "ferrule")
    fer = ax_quad(o, R - 5, R + f, fw, fw, cut=1.5)
    r.poly(fer, "$metal")
    r.poly([at(R - 1, 1, o), at(R + f - 1, 1, o), at(R + f - 1, fw / 2 - 1, o), at(R - 1, fw / 2 - 1, o)],
           "$metal.shade", stroke="none")
    part(r, J, "handle")
    u0, u1 = R + f - 3, R + f + L
    side = []
    for i in range(9):
        k = i / 8
        side.append((u0 + (u1 - u0 - w1 / 2) * k, w0 / 2 + (w1 - w0) / 2 * k ** 2 - 1.2 * math.sin(math.pi * k)))
    cap = [(u1 - w1 / 2 + w1 / 2 * math.sin(math.radians(a)), w1 / 2 * math.cos(math.radians(a)))
           for a in range(30, 151, 30)]
    contour = [at(u, -w, o) for u, w in side] + [at(u, -v, o) for u, v in cap] + \
        [at(u, w, o) for u, w in reversed(side)]
    r.poly(contour, "$frame", smooth=True)
    band = side[1:]
    inner = [w * (0.55 if i in (0, len(band) - 1) else 0.15) for i, (_u, w) in enumerate(band)]
    r.poly([at(u, w - 0.4, o) for u, w in band] + [at(u, v, o) for (u, _w), v in reversed(list(zip(band, inner)))],
           "$frame.shade", stroke="none")
    r.capsule(at(u0 + 8, -w0 / 2 + 3.2, o), at(u1 - w1 * 1.2, -w1 / 2 + 3.6, o), 1.3, fill="$frame.light",
              stroke="none")


COLOURS = {
    "rounded": {"frame": "#e8443a", "glass": "#bfe3ff", "metal": "#b8c4d2", "line": "#5a1410"},
    "simple": {"frame": "#e8443a", "glass": "#bfe3ff", "metal": "#b8c4d2", "line": "#94261f"},
    "professional": {"frame": "#c94a3f", "glass": "#d4e8f6", "metal": "#c4cad1", "line": "#501d19"},
}
VARIANTS = {
    "black": {"rounded": {"frame": "#5d6370", "line": "#22252b"},
              "simple": {"frame": "#5d6370", "line": "#33363d"},
              "professional": {"frame": "#585d66", "line": "#22252b"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky round rim, fat pill handle, flat glass with a soft shade crescent",
        "simple": "12-facet rim and glass, straight-sided tapered handle, one chord shade per piece",
        "professional": "thin rim, slim flared grip, metal ferrule, hard shade and a gloss streak on the glass"}


def size_cm(P):
    R = P["lens"][0]
    f = P["ferrule"][0]
    L, _w0, w1 = P["grip"]
    o = origin(P)
    end = at(R + f + L, 0, o)
    w = (o[0] + R) - (end[0] - w1 / 2)
    h = -(o[1] - R)
    ppc = (2 * R + f + L) / REAL_LENGTH_CM
    return {"h": round(h / ppc, 1), "w": round(w / ppc, 1)}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Magnifying glass", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=COLOURS[style])
    r.asset(style=style, size_cm=size_cm(P), **META)
    DRAW[style](r, J, P)
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    r.data["description"] = (f"{style.capitalize()} red hand magnifier tilted 45 degrees, lens up on the right, "
                             f"handle down to the lower left: {LOOK[style]}; colour variant black.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "magnifying_glass"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"magnifying_glass-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
