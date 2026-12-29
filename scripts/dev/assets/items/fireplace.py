#!/usr/bin/env python3
"""Fireplace (brick surround, white mantelshelf, dark firebox with logs and a fire, stone hearth) in every style, from
the room fixture kit (_fixture.py). States lit (rest: flames + glow) and out (logs only). Drawn front-on. Real size
115 x 140 x 40 cm; items row room {place floor, clear_cm 80}.

    python scripts/dev/assets/items/fireplace.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, run, slab, top_band  # noqa: E402

META = dict(id="fireplace", name="fireplace", group="objects", subgroup="household",
            tags=["fireplace", "hearth", "mantelpiece", "chimney", "fire", "living room", "cosy", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 115, "w": 144, "d": 40}, drawn="front",
            main="brick", tier=2, aliases=["hearth", "mantelpiece", "open fire"])
SKELETON = {"body": (None, 0, "body"), "fire": ("body", 2, None), "logs": ("body", 3, None)}
PROPS = {"rounded": {"W": 164, "H": 140, "M": 14, "o": 9, "D": 7, "S": 11, "OW": 88, "OH": 80, "rows": 5},
         "simple": {"W": 164, "H": 140, "M": 12, "o": 9, "D": 7, "S": 10, "OW": 90, "OH": 80, "rows": 6},
         "professional": {"W": 166, "H": 140, "M": 9, "o": 8, "D": 6, "S": 8, "OW": 92, "OH": 80, "rows": 8}}
COLOURS = {
    "rounded": {"brick": "#d9694f", "mantel": "#fff3dc", "hearth": "#a9adb5", "firebox": "#3b2a2a", "log": "#8a5a36",
                "flame": "#ff7a2e", "core": "#ffd23f", "line": "#4a231a"},
    "simple": {"brick": "#cf5c44", "mantel": "#f6f1e7", "hearth": "#a4a9b1", "firebox": "#3a2b2b", "log": "#8a5a36",
               "flame": "#ff7a2e", "core": "#ffd23f", "line": "#6b2f22"},
    "professional": {"brick": "#a9553f", "mantel": "#f1ece1", "hearth": "#9b9ea3", "firebox": "#2f2525",
                     "log": "#75502f", "flame": "#d6603a", "core": "#e9c24e", "line": "#43241b"},
}


def _bricks(r, style, x, y, w, h, rows, skip):
    """Joint lines of a running bond as thin shade strips, left out where ``skip`` (x0, x1, y0) opens."""
    t = {"rounded": 4.8, "simple": 5.4, "professional": 2.4}[style]
    rh, bw = h / rows, h / rows * 2.3
    sx0, sx1, sy = skip
    for i in range(rows):
        yy = y + i * rh
        spans = [(x, x + w)] if yy + rh * 0.5 < sy else [(x, sx0), (sx1, x + w)]
        for a, b in spans:
            if i and b - a > 6:
                r.rect(a + 2, yy - t / 2, b - a - 4, t, "$brick.shade", stroke="none")
            q = x + (bw / 2 if i % 2 else bw)
            while q < x + w - 4:
                if a + 5 < q < b - 5:
                    r.rect(q - t / 2, yy + t / 2, t, rh - t, "$brick.shade", stroke="none")
                q += bw


def _tongues(style, w, h):
    """The flame's outline round (0, 0) = its base centre."""
    if style == "simple":
        return [[-.42 * w, 0], [.42 * w, 0], [.5 * w, -.34 * h], [.4 * w, -.74 * h], [.22 * w, -.5 * h],
                [.02 * w, -h], [-.2 * w, -.52 * h], [-.38 * w, -.8 * h], [-.5 * w, -.36 * h]]
    return None


def _flame(r, style, cx, by, w, h, fill, **kw):
    pts = _tongues(style, w, h)
    if pts:
        r.poly([[cx + a, by + b] for a, b in pts], fill, **kw)
        return
    k = 0.10 if style == "rounded" else 0.0   # rounded: blunter tongues

    def q(a, b):
        return f"{cx + a * w:.2f} {by + b * h:.2f}"
    r.path(f"M {q(-.36, 0)} C {q(-.6, -.2)} {q(-.52, -.5)} {q(-.38 + k * .3, -.78 + k)} "
           f"C {q(-.36, -.6)} {q(-.26, -.5)} {q(-.2, -.5)} C {q(-.2, -.75)} {q(-.08, -.9)} {q(.03, -1)} "
           f"C {q(.06, -.8)} {q(.2, -.7)} {q(.2, -.48)} C {q(.28, -.52)} {q(.34, -.6)} {q(.4 - k * .3, -.74 + k)} "
           f"C {q(.54, -.5)} {q(.6, -.2)} {q(.36, 0)} Z", fill, **kw)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, M, o, D, S, OW, OH = (P[k] for k in ("W", "H", "M", "o", "D", "S", "OW", "OH"))
    r = Rig("Fireplace", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    J = {"body": [0.0, 0.0], "fire": [0.0, -S - 10], "logs": [0.0, -S]}
    r.part("body", J["body"], std="body", z=0)
    x0, top = -W / 2, -H + M
    r.rect(x0, top, W, -S - top, "$brick", r=5 if style == "rounded" else 0)
    _bricks(r, style, x0, top + D, W, -S - top - D, P["rows"], (-OW / 2 - 7, OW / 2 + 7, -S - OH - 7))
    rise = {"rounded": 26.0, "simple": 16.0, "professional": 14.0}[style]
    def arch(g):
        a, b, c = OW / 2 + g, -S - OH + rise - g, -S - OH - g
        if style == "simple":
            return f"M {-a} {-S} L {-a} {b} L {-a + rise * 1.4} {c} L {a - rise * 1.4} {c} L {a} {b} L {a} {-S} Z"
        return f"M {-a} {-S} L {-a} {b} C {-a * .7} {c} {a * .7} {c} {a} {b} L {a} {-S} Z"
    r.path(arch(6), "$mantel")
    r.path(arch(0), "$firebox", stroke="none")
    slab(r, style, x0 - o, -S, W + 2 * o, S, "$hearth", shade=style == "simple")
    top_band(r, style, x0 - o, -H + D, W + 2 * o, D, "$mantel")
    slab(r, style, x0 - o, -H + D, W + 2 * o, M, "$mantel", shade=style == "professional")
    if style != "rounded":
        r.rect(x0 + 2, -H + D + M + 1, W - 4, 5.0, "$brick.shade", stroke="none")

    r.part("fire", J["fire"], parent="body", z=2)
    def flames(k):
        _flame(r, style, 0.0, J["fire"][1] + 2, OW * 0.6 * k, OH * 0.66 * k, "$flame")
        _flame(r, style, 0.0, J["fire"][1] + 2, OW * 0.34 * k, OH * 0.4 * k, "$core", stroke="none")
    flames(1.0)
    r.draw("out")
    r.draw(None)
    r.part("logs", J["logs"], parent="body", z=3)
    t = {"rounded": 7.5, "simple": 7.0, "professional": 6.0}[style]
    for (ax, ay), (bx, by) in (((-OW * .32, -t), (OW * .3, -t - 4)), ((-OW * .28, -t - 9), (OW * .32, -t - 1))):
        if style == "simple":
            r.poly([[ax, ay - t * .9 - S], [bx, by - t * .9 - S], [bx, by + t * .9 - S], [ax, ay + t * .9 - S]], "$log")
        else:
            r.capsule([ax, ay - S], [bx, by - S], t * .9, fill="$log")
        r.ellipse(bx, by - S, t * .5, t * .72, "$log.light", stroke="none")
    r.view("front", {})
    r.state("lit", {"fire": 0})
    r.state("out", {"fire": {"swap": "out"}})
    r.glow([0.0, -S - 32], 24, "#ffb347", states=("lit",), parent="body", rays=0, rest=True, z=1)
    r.data["description"] = (f"{style.capitalize()} fireplace seen front-on: a red brick surround, a cream mantelshelf, "
                             "a dark firebox with two logs and a fire, a grey stone hearth; state lit (as drawn, glows) "
                             "/ out (logs only). Room fixture: a floor_back_* slot against the back wall.")
    return r


if __name__ == "__main__":
    sys.exit(run("fireplace", build))
