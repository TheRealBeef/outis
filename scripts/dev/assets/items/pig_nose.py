#!/usr/bin/env python3
""""pig nose" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the snout disc) and nostrils (both nostrils, pivot between them, so the "flare"
  state widens them: a sniff), the same in every style;
- ``PROPS``: per style the disc width / height and the nostril size / spacing;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + ground + metadata + states (plain / flare).

    python scripts/dev/assets/items/pig_nose.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/pig_nose.py --style simple --save

A pig's snout seen face-on (drawn front, like the emoji): a pink oval disc, wider than tall, with two dark rose
oval nostrils side by side. Rounded = one soft squeezy-toy disc with a soft lower-right crescent; simple = a
12-facet cut-card disc with one straight-chord shade and faceted nostrils; professional = a real-ratio disc with
a hard lower-right shade, a light streak top left and nostrils set in a deeper pink recess.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, fillet, shade_split  # noqa: E402

META = dict(id="pig_nose", name="pig nose", emoji="1F43D", group="animals_nature", subgroup="animal-mammal",
            tags=["pig nose", "snout", "pig", "nose", "oink", "sniff", "farm animal", "piggy"],
            kind="prop", template="object_rigid", drawn="front", main="snout", tier=2,
            size_cm={"h": 6, "w": 8, "d": 4}, aliases=["pig snout", "snout"])

SKELETON = {"body": (None, 0, "body"), "nostrils": ("body", 1, None)}

PROPS = {
    "rounded": {"W": 172, "H": 130, "nx": 27, "nrx": 12.5, "nry": 24, "tilt": 9, "ny": 0},
    "simple": {"W": 168, "H": 126, "nx": 28, "nrx": 12, "nry": 23, "tilt": 0, "ny": 0},
    "professional": {"W": 176, "H": 132, "nx": 30, "nrx": 10.5, "nry": 21, "tilt": 12, "ny": 2},
}
FLARE = {"scale_x": 1.22, "scale_y": 1.12}


def part(r, pid, at=(0, 0)):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(at), parent=parent, std=std, z=z)


def facets(cx, cy, rx, ry, n, rot=0.0, off=0.5):
    """An ellipse as n straight facets (simple's round things), turned rot degrees."""
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for k in range(n):
        a = 2 * math.pi * (k + off) / n
        ex, ey = rx * math.cos(a), ry * math.sin(a)
        out.append((round(cx + ex * c - ey * s, 2), round(cy + ex * s + ey * c, 2)))
    return out


def centre(P):
    return 0.0, -P["H"] / 2


def nostril_centres(P):
    cx, cy = centre(P)
    y = cy - P["ny"]
    return [(-P["nx"], y, P["tilt"]), (P["nx"], y, -P["tilt"])]


def draw_rounded(r, P):
    cx, cy = centre(P)
    rx, ry = P["W"] / 2, P["H"] / 2
    part(r, "body", (cx, cy))
    r.ellipse(cx, cy, rx, ry, "$snout")
    r.poly(crescent(cx, cy, rx - 5, ry - 5, 5, 115, 15), "$snout.shade", smooth=True, stroke="none")
    part(r, "nostrils", (cx, cy - P["ny"]))
    for x, y, t in nostril_centres(P):
        r.ellipse(x, y, P["nrx"], P["nry"], "$nostril", rotate=t, stroke="none")


def draw_simple(r, P):
    cx, cy = centre(P)
    rx, ry = P["W"] / 2, P["H"] / 2
    disc = fillet(facets(cx, cy, rx, ry, 12), 3, 2)
    part(r, "body", (cx, cy))
    r.poly(disc, "$snout")
    _, dark = shade_split(disc, (cx - rx * 0.45, cy + ry + 4), (cx + rx + 4, cy - ry * 0.12), least=6)
    if dark:
        r.poly(dark, "$snout.shade", stroke="none")
    part(r, "nostrils", (cx, cy - P["ny"]))
    for x, y, t in nostril_centres(P):
        r.poly(facets(x, y, P["nrx"], P["nry"], 8, t, 0.0), "$nostril", stroke="none")


def draw_professional(r, P):
    cx, cy = centre(P)
    rx, ry = P["W"] / 2, P["H"] / 2
    part(r, "body", (cx, cy))
    r.ellipse(cx, cy, rx, ry, "$snout")
    r.poly(crescent(cx, cy, rx - 1.5, ry - 1.5, 10, 125, 13), "$snout.shade", smooth=True, stroke="none")
    r.ellipse(cx - rx * 0.46, cy - ry * 0.62, rx * 0.2, ry * 0.065, "$snout.light", rotate=-24, stroke="none")
    part(r, "nostrils", (cx, cy - P["ny"]))
    for x, y, t in nostril_centres(P):
        r.ellipse(x + 1.0, y + 1.5, P["nrx"] + 4.0, P["nry"] + 4.5, "$snout.shade", rotate=t, stroke="none")
        r.ellipse(x, y, P["nrx"], P["nry"], "$nostril", rotate=t, stroke="none")


COLOURS = {
    "rounded": {"snout": "#ff8fa3", "nostril": "#7a2a3c", "line": "#6a1e30"},
    "simple": {"snout": "#ff8fa3", "nostril": "#7a2a3c", "line": "#9a3a50"},
    "professional": {"snout": "#d98a9a", "nostril": "#6a2e3a", "line": "#573038"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft squeezy-toy disc with a soft lower-right shade",
        "simple": "a crisp 12-facet cut-card disc with a straight-chord shade and faceted nostrils",
        "professional": "a real-ratio disc with a hard lower-right shade, a light streak and recessed nostrils"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Pig nose", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    r.ground()
    r.asset(style=style, **META)
    r.view("front", {})
    r.state("plain", {"nostrils": {"scale_x": 1, "scale_y": 1}})
    r.state("flare", {"nostrils": dict(FLARE)})
    r.data["description"] = (f"{style.capitalize()} pig nose (snout) seen face-on, like the emoji: {LOOK[style]}; "
                             "a pink oval snout disc, wider than tall, with two dark rose oval nostrils (part "
                             "nostrils). States: plain, flare (the nostrils widen: a sniff; do flare / plain in "
                             "turn). Default motion pulse. One rigid disc; for a pig, use the pig rig.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "pig_nose"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"pig_nose-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
