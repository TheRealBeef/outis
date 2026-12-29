#!/usr/bin/env python3
"""Temple shrine (a stepped stone plinth, two pillars, a dark niche with a golden seated Ganesha on a lotus base, a
marigold garland under the lintel, a curved spire with a golden finial) in every style, from the room fixture kit
(_fixture.py). Drawn front-on. Real size 350 x 250 x 90 cm; items row room {place floor, clear_cm 100}.

    python scripts/dev/assets/items/temple_shrine.py [--save]
"""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="temple_shrine", name="temple shrine", group="objects", subgroup="household",
            tags=["temple shrine", "shrine", "mandir", "altar", "sanctum", "ganesha", "statue", "worship", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 350, "w": 258, "d": 90}, drawn="front",
            main="stone", tier=2, aliases=["mandir altar", "temple altar", "sanctum"])
SKELETON = {"body": (None, 0, "body"), "statue": ("body", 2, None), "garland": ("body", 3, None)}
PROPS = {"rounded": {"W": 164, "S": 12, "PW": 20, "PH": 88, "L": 15, "T": 70},
         "simple": {"W": 164, "S": 12, "PW": 18, "PH": 88, "L": 14, "T": 71},
         "professional": {"W": 164, "S": 11, "PW": 14, "PH": 92, "L": 11, "T": 73}}
COLOURS = {
    "rounded": {"stone": "#ff9f4a", "step": "#fff3dc", "niche": "#8a2f3c", "gold": "#ffd23f", "ear": "#e0a020", "flower": "#ff7a2e",
                "line": "#5a2a0c"},
    "simple": {"stone": "#ff9a3e", "step": "#fff3dc", "niche": "#8a2f3c", "gold": "#ffd23f", "ear": "#e0a020", "flower": "#f2622a",
               "line": "#964a12"},
    "professional": {"stone": "#d98d52", "step": "#f1e7d3", "niche": "#5e2530", "gold": "#e2b843",
                     "flower": "#dd6a30", "line": "#5a3216"},
}


def _spire(r, style, y, w, h):
    """The curved tower: its outline from (-w/2, y) up to the finial's foot, gold bands, the pot finial."""
    a = w / 2
    top = y - h * 0.7
    if style == "simple":
        r.poly([[-a, y], [-a * .92, y - h * .34], [-a * .62, y - h * .62], [-a * .26, top], [a * .26, top],
                [a * .62, y - h * .62], [a * .92, y - h * .34], [a, y]], "$stone")
        r.poly([[a * .3, y], [a * .26, top], [a * .62, y - h * .62], [a * .92, y - h * .34], [a, y]], "$stone.shade",
               stroke="none")
    else:
        r.path(f"M {-a} {y} C {-a} {y - h * .42} {-a * .55} {y - h * .62} {-a * .24} {top} L {a * .24} {top} "
               f"C {a * .55} {y - h * .62} {a} {y - h * .42} {a} {y} Z", "$stone")
    if style == "professional":
        for k in (-.5, 0, .5):
            r.path(f"M {a * (k - .07)} {y} C {a * (k - .07)} {y - h * .42} {a * k * .55} {y - h * .62} {a * k * .3} "
                   f"{top + 3} C {a * k * .62} {y - h * .62} {a * (k + .07)} {y - h * .42} {a * (k + .07)} {y} Z",
                   "$stone.shade", stroke="none")
    bw = {"rounded": 7.0, "simple": 6.0, "professional": 5.0}[style]
    for f, k in ((.2, .97), (.46, .8)):
        yy = y - h * f
        if style == "rounded":
            r.capsule([-a * k + 2, yy], [a * k - 2, yy], bw / 2, fill="$gold")
        else:
            r.rect(-a * k, yy - bw / 2, 2 * a * k, bw, "$gold")
    r.ellipse(0, top, a * .36, 5.5, "$gold")
    r.ellipse(0, top - 9, 7.5, 6.5, "$gold")
    poly(r, style, [[-3.6, top - 13], [3.6, top - 13], [0.8, y - h], [-0.8, y - h]], "$gold", rad=1.0)


def _ganesha_flat(r, style, y):
    """The statue where only the silhouette is lined: big plain masses told apart by colour (red wrap, dark ears, light
    trunk with its own edge, white tusks)."""
    smooth = style == "rounded"

    def blob(pts, fill, rad=5.0, **kw):
        poly(r, style, pts, fill, rad=rad, **kw)
    for i in range(3):
        x = (i - 1) * 22
        blob([[x - 13, y], [x - 11, y - 8], [x, y - 13], [x + 11, y - 8], [x + 13, y]], "$step.shade" if i % 2 else "$step", 2.0)
    b = y - 9
    blob([[-31, b], [-31, b - 7], [-17, b - 15], [17, b - 15], [31, b - 7], [31, b]], "$flower")
    blob([[-15, b - 9], [-17, b - 21], [-11, b - 33], [11, b - 33], [17, b - 21], [15, b - 9]], "$gold")
    for s in (-1, 1):
        r.capsule([s * 14, b - 28], [s * 25, b - 15], 4.4, fill="$gold.shade")
    hy = b - 44
    for s in (-1, 1):
        blob([[s * 8, hy - 11], [s * 21, hy - 14], [s * 29, hy - 5], [s * 26, hy + 8], [s * 15, hy + 13], [s * 8, hy + 8]],
             "$ear", 6.0)
    blob([[-13, hy - 9], [13, hy - 9], [14, hy + 3], [8, hy + 12], [-8, hy + 12], [-14, hy + 3]], "$gold", 6.0)
    blob([[-13, hy - 8], [-9, hy - 16], [0, hy - 27], [9, hy - 16], [13, hy - 8]], "$flower", 2.0)
    for s in (-1, 1):
        r.poly([[s * 5, hy + 8], [s * 10, hy + 7], [s * 11, hy + 15]], "$step", stroke="none")
        r.circle(s * 8, hy - 1, 2.9, "$line", stroke="none")
    trunk = [[0, hy + 1], [0, hy + 14], [-1, hy + 25], [-10, hy + 27]]
    r.line(trunk, "$line", 12.4, smooth=smooth)
    r.line(trunk, "$gold", 8.0, smooth=smooth)


def _ganesha(r, style, y):
    """The seated statue on its lotus base, foot line y: crossed legs, belly, arms, ears, head, trunk, crown. The
    outline-only styles part overlapping gold by tone (ears, arms and legs one tone darker)."""
    far = "$gold" if style == "professional" else "$gold.shade"
    n = 5
    for i in range(n):
        x = (i - (n - 1) / 2) * 11.5
        poly(r, style, [[x - 7, y], [x - 6.5, y - 7], [x, y - 13], [x + 6.5, y - 7], [x + 7, y]],
             "$step" if i % 2 or style == "professional" else "$step.shade", rad=2.0)
    b = y - 9
    if style == "simple":
        r.poly([[-26, b], [-26, b - 7], [-14, b - 14], [14, b - 14], [26, b - 7], [26, b]], far)
        r.poly([[-13, b - 8], [-16, b - 22], [-10, b - 35], [10, b - 35], [16, b - 22], [13, b - 8]], "$gold")
    else:
        r.capsule([-20, b - 6], [20, b - 6], 6.5, fill=far)
        r.ellipse(0, b - 20, 15 if style == "rounded" else 14, 15, "$gold")
    t = {"rounded": 4.2, "simple": 3.8, "professional": 3.3}[style]
    for s in (-1, 1):
        r.capsule([s * 13, b - 29], [s * 23, b - 19], t, fill=far)
        r.capsule([s * 23, b - 19], [s * (22 if s < 0 else 14), b - (31 if s < 0 else 13)], t, fill=far)
    hy = b - 43
    for s in (-1, 1):
        poly(r, style, [[s * 6, hy - 8], [s * 17, hy - 11], [s * 23, hy - 3], [s * 19, hy + 7], [s * 11, hy + 10],
                        [s * 6, hy + 6]], far, rad=4.0)
    if style == "simple":
        r.poly([[-11, hy - 8], [11, hy - 8], [12, hy + 3], [6, hy + 10], [-6, hy + 10], [-12, hy + 3]], "$gold")
    else:
        r.ellipse(0, hy, 11.5, 11, "$gold")
    poly(r, style, [[-11, hy - 7], [-9, hy - 14], [-4, hy - 19], [0, hy - 26], [4, hy - 19], [9, hy - 14], [11, hy - 7]],
         "$flower", rad=1.5)
    # the trunk: down the face, its tip curled to the left hand side
    w = {"rounded": 7.4, "simple": 7.0, "professional": 6.0}[style]
    pts = [[0, hy + 2], [1, hy + 11], [0, hy + 19], [-7, hy + 22]]
    r.line(pts, "$line", w + 3.2, smooth=style != "simple")
    r.line(pts, "$gold", w, smooth=style != "simple")
    e = {"rounded": 2.8, "simple": 2.7, "professional": 1.8}[style]
    for s in (-1, 1):
        r.circle(s * 6.4, hy - 1.5, e, "$line", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, S, PW, PH, L, T = (P[k] for k in ("W", "S", "PW", "PH", "L", "T"))
    r = Rig("Temple shrine", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    base = -3 * S
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2 + 14, base - PH, W - 28, PH, "$stone.shade", shade=False)
    for i, inset in enumerate((0, 7, 14)):
        slab(r, style, -W / 2 + inset, -(i + 1) * S, W - 2 * inset, S, "$step", shade=style == "professional")
        if i < 2 and style != "professional":   # the tread above casts a tone on this riser
            r.rrect(-W / 2 + inset + 9, -(i + 1) * S, W - 2 * inset - 18, 5.4, 2 if style == "rounded" else 0,
                    "$step.shade", stroke="none")
    nw, nt = W / 2 - 14 - PW - 5, base - PH + 6
    if style == "simple":
        r.poly([[-nw, base], [-nw, nt + 18], [-nw + 16, nt], [nw - 16, nt], [nw, nt + 18], [nw, base]], "$niche")
    else:
        r.path(f"M {-nw} {base} L {-nw} {nt + 26} C {-nw} {nt + 6} {-nw * .4} {nt} 0 {nt} C {nw * .4} {nt} {nw} "
               f"{nt + 6} {nw} {nt + 26} L {nw} {base} Z", "$niche")
    for s in (-1, 1):
        x = s * (W / 2 - 16 - PW / 2)
        slab(r, style, x - PW / 2, base - PH, PW, PH, "$stone", shade=style != "rounded", gloss=style == "professional")
        for yy, hh in ((base - 9, 9), (base - PH, 9), (base - PH * .52, 6)):
            if style == "simple" and hh == 6:
                continue
            slab(r, style, x - PW / 2 - 4, yy, PW + 8, hh, "$gold", shade=False)
    slab(r, style, -W / 2 + 6, base - PH - L, W - 12, L, "$stone", shade=style == "professional")
    _spire(r, style, base - PH - L, W * .7, T)
    for s in (-1, 1):
        x, y = s * W * .4, base - PH - L
        poly(r, style, [[x - 10, y], [x - 8, y - 11], [x, y - 24], [x + 8, y - 11], [x + 10, y]], "$gold", rad=2.0)

    r.part("statue", [0.0, base], parent="body", z=2)
    (_ganesha if style == "professional" else _ganesha_flat)(r, style, base)

    r.part("garland", [0.0, nt], parent="body", z=3)
    k = {"rounded": 5.0, "simple": 5.2, "professional": 4.0}[style]
    n = {"rounded": 11, "simple": 9, "professional": 13}[style]
    for i in range(n):
        u = -1 + 2 * i / (n - 1)
        x, y = u * (nw - 1), nt + 3 + 7 * abs(math.sin(u * math.pi))
        if style == "simple":
            r.poly([[x - k, y], [x, y - k], [x + k, y], [x, y + k]], "$flower")
        else:
            r.circle(x, y, k, "$flower")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} Hindu temple shrine seen front-on: a stepped cream plinth, two "
                             "orange sandstone pillars with gold bands, a dark red niche with a golden Ganesha seated "
                             "on a lotus base (part statue), a marigold garland (part garland), a curved spire with a "
                             "golden finial. Room fixture: a floor_back_* slot, clear floor in front.")
    return r


if __name__ == "__main__":
    sys.exit(run("temple_shrine", build))
