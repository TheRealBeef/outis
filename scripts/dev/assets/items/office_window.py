#!/usr/bin/env python3
"""Wide office window with a slatted blind half down, in every style. States open / closed (the blind). Room extra (kit: _fixture.py, guide: Making interiors).

    python scripts/dev/assets/items/office_window.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from _fixture import run, slab  # noqa: E402
from _room_extras import by, start  # noqa: E402

META = dict(id="office_window", name="office window", size_cm={"h": 130, "w": 190, "d": 8}, main="frame", shadow="none",
            tags=["window", "wide window", "blind", "venetian blind", "office", "fixture"],
            aliases=["wide window", "window with blind"])
COLOURS = {
    "rounded": {"frame": "#aeb9c5", "glass": "#bfe3ff", "town": "#8fb6dc", "blind": "#fff6e4", "line": "#2f3a48"},
    "simple": {"frame": "#a9b5c1", "glass": "#bfe0ff", "town": "#8fb3da", "blind": "#fbf2df", "line": "#4e5966"},
    "professional": {"frame": "#a7afb8", "glass": "#b8d2e3", "town": "#8da6ba", "blind": "#f1eadb", "line": "#3a424b"},
}


def _slats(r, style, w, top, n, pitch):
    for i in range(n):
        y = top + i * pitch
        r.rect(-w / 2, y, w, pitch - by(style, 2.0, 2.0, 1.4), "$blind", stroke="none")
        r.rect(-w / 2, y + pitch - by(style, 5.0, 5.0, 3.6), w, by(style, 5.0, 5.0, 3.0), "$blind.shade", stroke="none")


def build(style):
    W, H = 190.0, 130.0
    r = start(META, style, COLOURS, "wide office window seen front-on: a grey frame with two panes, a town outside and a cream "
              "slatted blind (states open: half down, closed: all the way). Room fixture: a wall or side slot.")
    t = by(style, 10.0, 9.0, 7.0)
    slab(r, style, -W / 2, -H, W, H, "$frame", shade=False)
    gw, gh = W - 2 * t, H - 2 * t
    r.rect(-gw / 2, -H + t, gw, gh, "$glass", stroke="none")
    for x, w, h in ((-80, 26, 34), (-50, 22, 52), (-24, 18, 26), (14, 24, 44), (40, 18, 30), (60, 22, 58)):
        r.rect(x, -t - h, w, h, "$town", stroke="none")
    r.rect(-t * .4, -H + t, t * .8, gh, "$frame", stroke="none")
    r.part("blind", [0.0, -H + t], parent="body", z=1)
    pitch = gh / 9
    _slats(r, style, gw, -H + t, 4, pitch)
    r.draw("down")
    _slats(r, style, gw, -H + t, 9, pitch)
    r.draw(None)
    r.state("open", {"blind": {"swap": "plain"}})
    r.state("closed", {"blind": {"swap": "down"}})
    return r


if __name__ == "__main__":
    sys.exit(run("office_window", build))
