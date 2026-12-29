#!/usr/bin/env python3
"""Oil lamp stand (a tall brass temple lamp: a stepped foot, a turned stem, a wide oil dish with three flames, a pointed
finial) in every style, from the room fixture kit (_fixture.py). Drawn front-on. Real size 135 x 52 x 52 cm; a floor
item. States lit (rest: flames + glow) and out.

    python scripts/dev/assets/items/oil_lamp_stand.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, poly, run  # noqa: E402

META = dict(id="oil_lamp_stand", name="oil lamp stand", group="objects", subgroup="light & video",
            tags=["oil lamp", "diya", "standing lamp", "brass lamp", "temple", "flame", "diwali", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 135, "w": 52, "d": 52}, drawn="front",
            main="brass", tier=2, aliases=["kuthuvilakku", "samai", "temple lamp"])
SKELETON = {"body": (None, 0, "body"), "flames": ("body", 2, None)}
PROPS = {"rounded": {"H": 190, "F": 66, "D": 72, "t": 5.0}, "simple": {"H": 190, "F": 66, "D": 72, "t": 4.6},
         "professional": {"H": 192, "F": 62, "D": 74, "t": 3.6}}
COLOURS = {
    "rounded": {"brass": "#ffc93c", "oil": "#c9762a", "flame": "#ff7a2e", "core": "#fff0a0", "line": "#5a3a0c"},
    "simple": {"brass": "#ffc83a", "oil": "#b96a24", "flame": "#ff7a2e", "core": "#fff0a0", "line": "#8a5a12"},
    "professional": {"brass": "#d9a93f", "oil": "#8f5a26", "flame": "#e0682f", "core": "#f6dd8a", "line": "#4f3a14"},
}


def _disc(r, style, y, w, h, tone=""):
    """A turned disc of the lamp (its foot line y), one tone darker where it lies on another disc."""
    fill = "$brass" + ("" if style == "professional" else tone)
    if style == "rounded":
        r.rrect(-w / 2, y - h, w, h, h / 2, fill)
    elif style == "simple":
        k = min(h * .5, w * .2)
        r.poly([[-w / 2, y], [-w / 2, y - h * .5], [-w / 2 + k, y - h], [w / 2 - k, y - h], [w / 2, y - h * .5],
                [w / 2, y]], fill)
    else:
        r.rrect(-w / 2, y - h, w, h, min(3.0, h * .35), "$brass")
        r.rect(w * .12, y - h + 1.5, w * .3, h - 3, "$brass.shade", stroke="none")


def _flame(r, style, x, y, w, h, fill, **kw):
    if style == "simple":
        r.poly([[x - w * .3, y], [x - w / 2, y - h * .36], [x, y - h], [x + w / 2, y - h * .36], [x + w * .3, y]], fill,
               **kw)
    else:
        r.path(f"M {x} {y} C {x - w * .7} {y} {x - w * .6} {y - h * .5} {x} {y - h} C {x + w * .6} {y - h * .5} "
               f"{x + w * .7} {y} {x} {y} Z", fill, **kw)


def build(style: str) -> Rig:
    P = PROPS[style]
    H, F, D, t = (P[k] for k in ("H", "F", "D", "t"))
    r = Rig("Oil lamp stand", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    dish = -H + 52.0
    r.part("body", [0.0, 0.0], std="body", z=0)
    r.rrect(-t, dish, 2 * t, -dish - 10, 0 if style == "simple" else 2, "$brass")
    _disc(r, style, 0, F, 11)
    _disc(r, style, -10, F * .66, 10, ".shade")
    for y, w, h in ((-19, 26, 13), (-62, 23, 12), (dish + 26, 26, 11)):
        _disc(r, style, y, w, h, "" if y == -19 else ".shade")
    # the back rim with the oil, then the dish's front over it
    r.ellipse(0, dish, D / 2, 7.5, "$brass")
    r.ellipse(0, dish, D / 2 - 7, 4.4, "$oil", stroke="none")
    a = D / 2
    if style == "simple":
        r.poly([[-a, dish], [a, dish], [a * .62, dish + 13], [a * .2, dish + 18], [-a * .2, dish + 18],
                [-a * .62, dish + 13]], "$brass")
        r.poly([[a * .1, dish + 18], [a * .4, dish + 1.5], [a - 2, dish + 1.5], [a * .62, dish + 13], [a * .2, dish + 18]],
               "$brass.shade", stroke="none")
    else:
        r.path(f"M {-a} {dish} C {-a * .7} {dish + 24} {a * .7} {dish + 24} {a} {dish} C {a * .6} {dish + 7} {-a * .6} "
               f"{dish + 7} {-a} {dish} Z", "$brass")
    poly(r, style, [[-t, dish + 3], [-t - 3, dish - 16], [-t, dish - 24], [0, -H], [t, dish - 24], [t + 3, dish - 16],
                    [t, dish + 3]], "$brass", rad=1.5)

    r.part("flames", [0.0, dish], parent="body", z=2)
    for x, k in ((-a * .74, 1.0), (a * .74, 1.0), (-a * .36, .78), (a * .36, .78)):
        _flame(r, style, x, dish + 1, 13 * k, 27 * k, "$flame")
        if k == 1.0:
            _flame(r, style, x, dish, 6.4, 13, "$core", stroke="none")
    r.draw("out")
    r.draw(None)
    r.view("front", {})
    r.state("lit", {"flames": 0})
    r.state("out", {"flames": {"swap": "out"}})
    for i, s in enumerate((-1, 1)):
        r.glow([s * a * .74, dish - 10], 10, "#ffc24a", states=("lit",), parent="body", rays=0, rest=True, z=1,
               pid="glow" if not i else "glow_2")
    r.data["description"] = (f"{style.capitalize()} brass temple oil lamp seen front-on: a stepped round foot, a turned "
                             "stem, a wide oil dish with four small flames, a pointed finial; states lit (as drawn, "
                             "glows) / out. Room fixture: any floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("oil_lamp_stand", build))
