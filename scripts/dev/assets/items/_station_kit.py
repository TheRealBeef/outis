"""Small shapes the railway station fixtures share (departure_board, ticket_window, platform_gate, waiting_bench,
ticket_machine, arched_window, entrance_doors), on top of the room fixture kit (_fixture.py)."""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, fillet  # noqa: E402
from _fixture import LINE_W, poly  # noqa: E402


def start(meta, style, colours, about):
    """The rig with its one part, ready to draw on."""
    r = Rig(meta["name"][0].upper() + meta["name"][1:], "object",
            line={"colour": "$line", "width": LINE_W[style]}, colours=colours[style])
    r.asset(style=style, kind="object", template="object_rigid", drawn="front", tier=2, group="objects", **meta)
    r.part("body", [0.0, 0.0], std="body", z=0)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} {about}"
    return r


def arch(x, y, w, h, rise, n=24, foot=0.0):
    """Outline of an opening of width w standing on y, h high to the top of its arch (rise = height of the curve);
    foot = radius of its two foot corners."""
    pts = [[x, y], [x, y - h + rise]]
    for i in range(1, n):
        a = math.pi * (1 - i / n)
        pts.append([round(x + w / 2 + math.cos(a) * w / 2, 2), round(y - h + rise - math.sin(a) * rise, 2)])
    pts += [[x + w, y - h + rise], [x + w, y]]
    return [list(q) for q in fillet(pts, [foot] + [0] * (len(pts) - 2) + [foot], 8)] if foot else pts


def glare(r, x, y, w, h, fill="$glass"):
    """One slanted light streak on a pane."""
    r.poly([[x + w * 0.16, y + h * 0.88], [x + w * 0.34, y + h * 0.88], [x + w * 0.66, y + h * 0.12],
            [x + w * 0.48, y + h * 0.12]], f"{fill}.light", stroke="none")


def train_icon(r, style, cx, cy, h, ink, ground, lamps=True):
    """Train seen from the front: body, windscreen, two lamps, the rails."""
    w = h * 0.72
    x, y = cx - w / 2, cy - h / 2
    rad = {"rounded": 0.28, "simple": 0.1, "professional": 0.2}[style] * w
    r.rrect(x, y, w, h * 0.7, rad, ink, stroke="none")
    r.rrect(x + w * 0.16, y + h * 0.13, w * 0.68, h * 0.27, rad * 0.4, ground, stroke="none")
    for sx in (-1, 1):
        if lamps:
            r.circle(cx + sx * w * 0.24, y + h * 0.54, h * 0.07, ground, stroke="none")
        r.poly([[cx + sx * w * 0.16, y + h * 0.75], [cx + sx * w * 0.36, y + h * 0.75], [cx + sx * w * 0.56, y + h],
                [cx + sx * w * 0.34, y + h]], ink, stroke="none")


def ticket_icon(r, style, cx, cy, w, fill, ink, t):
    """Ticket: a card with a notch in each short side, a tear line and a print line, ``t`` px thick."""
    h, n = w * 0.52, w * 0.09
    x, y = cx - w / 2, cy - h / 2
    pts = [[x, y], [x + w, y], [x + w, cy - n], [x + w - n, cy], [x + w, cy + n], [x + w, y + h], [x, y + h],
           [x, cy + n], [x + n, cy], [x, cy - n]]
    poly(r, style, pts, fill, rad=w * 0.04, stroke="none")
    r.line([[cx + w * 0.2, cy - h * 0.34], [cx + w * 0.2, cy + h * 0.34]], ink, max(2.6, t * 0.52), smooth=False)
    r.rect(x + w * 0.18, cy - t / 2, w * 0.36, t, ink, stroke="none")
