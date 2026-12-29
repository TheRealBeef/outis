#!/usr/bin/env python3
"""Railway station in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: ticket hall, clock tower, arched train shed with its track and platforms), train
  (seen from the front in the shed, pivot at the track's vanishing point: scaling it there drives it along the track),
  door_l / door_r (leaves of the entrance under the clock, hinged at the jambs), hand_hour / hand_minute (pivot at the
  dial centre, the built-in tick clip turns them), the same in every style;
- ``PROPS``: proportions per style (hall, tower, shed arch, doorway, dial, train, windows);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (closed / open / train_away) + the lights-on variant.

    python scripts/dev/assets/items/station.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/station.py --style simple --save

Styles differ by shape language: rounded = a soft toy hull, pill windows, a pillow roof and a bubble-nosed train;
simple = cut-card blocks, a faceted shed arch and dial, one straight-chord shade; professional = real ratios, cornices,
corner stones, sashes, a ribbed glass fan and a finial, gloss on the glass.

Rig coords: y down, ground at y 0; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]
sys.path.append(HERE)  # last: calendar.py here must not hide the standard library's

from outis_anim import Rig, bounds, chord_split, clip, split_pieces  # noqa: E402

META = dict(id="station", name="station", emoji="1F689", group="travel_places", subgroup="transport-ground",
            tags=["station", "railway station", "train station", "train", "railway", "platform", "travel", "building",
                  "clock", "clock tower", "city", "place"], kind="place", template="object_rigid", drawn="side", main="walls",
            tier=2, aliases=["train station", "railway station", "rail station", "metro station"])
REAL_H = 1300
FAR = 0.25  # the far end of the shed: everything there is drawn at this share of its size at the front

SKELETON = {"body": (None, 0), "train": ("body", 1), "door_l": ("body", 1), "door_r": ("body", 1),
            "hand_hour": ("body", 2), "hand_minute": ("body", 3)}

# hall = (x0, x1, wall height, roof top), tower = (centre x, half width, wall height, peak), shed = (centre x, half
# width, spring height, rise, band width), eye = height of the track's vanishing point, door = (half width, height),
# dial = (centre height, radius), train = (half width, bottom, top), wins = window centres, win = (half width, top, bottom)
PROPS = {
    "rounded": {"hall": (-116, -50, 58, 82), "tower": (-34, 26, 116, 152), "shed": (56, 66, 48, 58, 10), "eye": 21,
                "door": (15, 38), "dial": (86, 20.5), "train": (25, 0, 58), "wins": (-101, -76), "win": (8.5, -44, -15)},
    "simple": {"hall": (-116, -50, 58, 82), "tower": (-34, 26, 116, 152), "shed": (56, 66, 48, 58, 10), "eye": 21,
               "door": (15, 38), "dial": (86, 20.5), "train": (24, 0, 58), "wins": (-101, -76), "win": (9, -44, -15)},
    "professional": {"hall": (-122, -48, 56, 78), "tower": (-32, 19, 118, 150), "shed": (56, 68, 46, 58, 8), "eye": 21,
                     "door": (11.5, 35), "dial": (96, 12.5), "train": (22, 0, 55), "wins": (-108.5, -86, -63.5),
                     "win": (6.5, -42, -15)},
}


def joints(P):
    tx, (dw, dh), sx = P["tower"][0], P["door"], P["shed"][0]
    dial = (tx, -P["dial"][0])
    return {"body": (0, 0), "train": (sx, -P["eye"]), "door_l": (tx - dw, -dh / 2), "door_r": (tx + dw, -dh / 2),
            "hand_hour": dial, "hand_minute": dial}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"std": pid} if pid == "body" else {}
    return r.part(pid, list(J[pid]), parent=parent, z=z, **std)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def rpoly(r, pts, fill, rad=4.0, **kw):
    import _rounded
    return _rounded.rpoly(r, [list(p) for p in pts], fill, rad=rad, **kw)


def arch(cx, hw, spring, rise, n, foot=0.0):
    """Outline of an arched shape standing on y ``foot``: straight sides up to ``spring``, then half an ellipse in n
    straight pieces."""
    top = [(cx - hw * math.cos(math.pi * i / n), -spring - rise * math.sin(math.pi * i / n)) for i in range(n + 1)]
    return [(cx - hw, foot)] + top + [(cx + hw, foot)]


def track(r, P, inner, rail):
    """Inside of the shed: daylight at the far end, two platforms and the rails, all running to the vanishing point."""
    cx, eye = P["shed"][0], P["eye"]
    half, high = P["train"][0] + 4, 9.0

    def far(x, y):
        return cx + (x - cx) * FAR, -eye + (y + eye) * FAR
    x0, x1 = cx - inner, cx + inner
    fy = far(cx, 0)[1]
    r.poly([(cx - 13, fy), (cx - 13, -33), (cx - 7, -40), (cx + 7, -40), (cx + 13, -33), (cx + 13, fy)], "$glass",
           stroke="none")
    r.poly([(cx - half, 0), far(cx - half, 0), far(cx + half, 0), (cx + half, 0)], "$roof.shade", stroke="none")
    for s in (-1, 1):
        a, b = cx + s * half * 0.55, cx + s * (half * 0.55 - rail)
        r.poly([(a, 0), far(a, 0), far(b, 0), (b, 0)], "$paving", stroke="none")
        wall, lip = (x0 if s < 0 else x1), cx + s * half
        fx, ty = far(lip, -high)
        r.poly([(wall, -high), (lip, -high), (fx, ty), (wall, ty)], "$paving", stroke="none")
        r.poly(rect(min(wall, lip), -high, max(wall, lip), 0), "$paving.shade", stroke="none")


def fan(r, P, inner, spring, rise, base, ribs, w, n):
    """The glass fan over the trains: a half-ellipse pane above ``base``, its ribs running to the middle of the bar."""
    cx = P["shed"][0]
    pane = [q for q in arch(cx, inner, spring, rise, n) if q[1] < -base]
    k = math.sqrt(max(0.0, 1 - ((base - spring) / rise) ** 2)) * inner
    pane = [(cx - k, -base)] + pane + [(cx + k, -base)]
    r.poly(pane, "$glass", stroke="none")
    for i in range(1, ribs + 1):
        a = math.pi * i / (ribs + 1)
        dx, dy = math.cos(a), -math.sin(a)
        nx, ny = -dy * w / 2, dx * w / 2
        ex, ey = cx + dx * 200, -base + dy * 200
        bar = [(cx - nx, -base - ny), (cx + nx, -base + ny), (ex + nx, ey + ny), (ex - nx, ey - ny)]
        for pc in split_pieces(clip(bar, pane)):
            r.poly(pc, "$roof", stroke="none")
    return pane, k


def train_out(P, cut, low):
    """Front of the train: a box with cut shoulders."""
    cx, (hw, bot, top) = P["shed"][0], P["train"]
    return [(cx - hw, -bot - low), (cx - hw, -top + cut * 1.2), (cx - hw + cut, -top), (cx + hw - cut, -top),
            (cx + hw, -top + cut * 1.2), (cx + hw, -bot - low), (cx + hw - low, -bot), (cx - hw + low, -bot)]


def hand(r, cx, cy, deg, length, w, soft):
    a = math.radians(deg)
    x, y = cx + length * math.sin(a), cy - length * math.cos(a)
    if soft:
        r.capsule([cx, cy], [round(x, 2), round(y, 2)], w / 2, fill="$inside", stroke="none")
        return
    nx, ny = math.cos(a) * w / 2, math.sin(a) * w / 2
    bx, by = cx - math.sin(a) * w / 2, cy + math.cos(a) * w / 2
    r.poly([(bx - nx, by - ny), (bx + nx, by + ny), (x + nx, y + ny), (x - nx, y - ny)], "$inside", stroke="none")


def hands(r, J, P, w, soft):
    cx, cy = J["hand_hour"]
    R = P["dial"][1]
    part(r, J, "hand_hour")
    hand(r, cx, cy, 300, R * 0.4, w, soft)
    part(r, J, "hand_minute")
    hand(r, cx, cy, 60, R * 0.56, w, soft)


def draw_rounded(r, J, P):
    hx0, hx1, wh, ht = P["hall"]
    tx, tw, th, pk = P["tower"]
    cx, hw, spring, rise, band = P["shed"]
    part(r, J, "body")
    rpoly(r, rect(hx0, -wh, hx1 + 14, 0), "$walls", rad=8)
    rpoly(r, [(hx0 - 7, -wh + 6), (hx0 + 9, -ht), (hx1 + 12, -ht), (hx1 + 12, -wh + 6)], "$roof", rad=9)
    rpoly(r, arch(cx, hw, spring, rise, 24), "$walls", rad=7)
    inner = hw - band - 5
    r.poly(arch(cx, hw - 5, spring, rise - 5, 28), "$trim", stroke="none")
    r.poly(arch(cx, inner, spring, rise - band - 5, 28), "$inside", stroke="none")
    track(r, P, inner, 7)
    _pane, k = fan(r, P, inner, spring, rise - band - 5, 66, 3, 6.6, 28)
    r.poly(rect(cx - k - 1, -67.5, cx + k + 1, -61), "$roof", stroke="none")
    rpoly(r, rect(tx - tw, -th, tx + tw, 0), "$walls", rad=6)
    rpoly(r, [(tx - tw - 9, -th + 7), (tx - tw - 6, -th - 6), (tx - 6, -pk), (tx + 6, -pk), (tx + tw + 6, -th - 6),
              (tx + tw + 9, -th + 7)], "$roof", rad=9)
    cy, R = P["dial"]
    r.circle(tx, -cy, R, "$roof", stroke="none")
    r.circle(tx, -cy, R - 6.3, "$trim", stroke="none")
    w, y0, y1 = P["win"]
    for x in P["wins"]:
        r.rrect(x - w - 1, y0, 2 * w + 2, y1 - y0, w, "$glass", stroke="none")
    dw, dh = P["door"]
    r.rrect(tx - dw - 7, -dh - 14, 2 * dw + 14, 11, 5.5, "$trim", stroke="none")
    r.poly(rect(tx - dw, -dh, tx + dw, 0), "$inside", stroke="none")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        a, b = sorted((tx + s * dw, tx + s * 1.3))
        r.rrect(a, -dh, b - a, dh, 2, "$wood", stroke="none")
        r.rrect(a + 3.4, -dh + 5, b - a - 6.8, 15, 3, "$glass", stroke="none")
    hw2, bot, top = P["train"]
    part(r, J, "train")
    r.rrect(cx - hw2, -top, 2 * hw2, top - bot, 17, "$train", stroke="none")
    r.rrect(cx - hw2 + 6, -top + 8, 2 * hw2 - 12, 20, 8, "$glass", stroke="none")
    r.rrect(cx - hw2 + 1, -bot - 11, 2 * hw2 - 2, 11, 5.5, "$roof", stroke="none")
    for s in (-1, 1):
        r.circle(cx + s * 14, -bot - 18.5, 4.6, "$lamp", stroke="none")
    hands(r, J, P, 6.3, True)


def low_right(pts, a, b):
    """The piece of a face below the light line a -> b (simple's one straight shade)."""
    out = []
    for pc in chord_split(pts, a, b, 6):
        if pc:
            mx, my = sum(p[0] for p in pc) / len(pc), sum(p[1] for p in pc) / len(pc)
            if (b[0] - a[0]) * (my - a[1]) - (b[1] - a[1]) * (mx - a[0]) > 0:
                out.append(pc)
    return out


def draw_simple(r, J, P):
    hx0, hx1, wh, ht = P["hall"]
    tx, tw, th, pk = P["tower"]
    cx, hw, spring, rise, band = P["shed"]

    def shaded(pts, fill, a, b, **kw):
        r.poly(pts, fill, **kw)
        for pc in low_right(pts, a, b):
            r.poly(pc, f"{fill}.shade", stroke="none")

    part(r, J, "body")
    shaded(rect(hx0, -wh, hx1 + 14, 0), "$walls", (hx0 + 14, 0), (hx1 + 14, -wh))
    r.poly([(hx0 - 7, -wh + 5), (hx0 + 10, -ht), (hx1 + 12, -ht), (hx1 + 12, -wh + 5)], "$roof")
    outer = arch(cx, hw, spring, rise, 8)
    shaded(outer, "$walls", (cx + 20, 0), (cx + hw + 30, -rise - spring + 20))
    inner = hw - band - 5
    r.poly(arch(cx, hw - 5, spring, rise - 5, 8), "$trim", stroke="none")
    r.poly(arch(cx, inner, spring, rise - band - 5, 8), "$inside", stroke="none")
    track(r, P, inner, 7)
    pane, k = fan(r, P, inner, spring, rise - band - 5, 66, 3, 6.6, 8)
    r.poly(rect(cx - k - 1, -67.5, cx + k + 1, -61), "$roof", stroke="none")
    shaded(rect(tx - tw, -th, tx + tw, 0), "$walls", (tx - 4, 0), (tx + tw + 6, -th + 10))
    roof = [(tx - tw - 8, -th + 6), (tx - tw - 8, -th - 3), (tx - 5, -pk), (tx + 5, -pk), (tx + tw + 8, -th - 3),
            (tx + tw + 8, -th + 6)]
    r.poly(roof, "$roof")
    r.poly([(tx + 5, -pk), (tx + tw + 8, -th - 3), (tx + tw + 8, -th + 6), (tx + 12, -th + 6)], "$roof.shade",
           stroke="none")
    cy, R = P["dial"]
    for rad, fill in ((R, "$roof"), (R - 6.3, "$trim")):
        r.poly([(tx + rad * math.cos(math.pi * (i + 0.5) / 5), -cy + rad * math.sin(math.pi * (i + 0.5) / 5))
                for i in range(10)], fill, stroke="none")
    w, y0, y1 = P["win"]
    for x in P["wins"]:
        pane = [(x - w, y1), (x - w, y0 + 5), (x - w + 5, y0), (x + w - 5, y0), (x + w, y0 + 5), (x + w, y1)]
        shaded(pane, "$glass", (x - w + 3, y1), (x + w, y0 + 7), stroke="none")
    dw, dh = P["door"]
    r.poly(rect(tx - dw - 6, -dh - 13, tx + dw + 6, -dh - 4), "$trim", stroke="none")
    r.poly(rect(tx - dw, -dh, tx + dw, 0), "$inside", stroke="none")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        a, b = sorted((tx + s * dw, tx + s))
        r.poly(rect(a, -dh, b, 0), "$wood" if s < 0 else "$wood.shade", stroke="none")
        r.poly(rect(a + 3.6, -dh + 5, b - 3.6, -dh + 19), "$glass", stroke="none")
    hw2, bot, top = P["train"]
    part(r, J, "train")
    out = train_out(P, 9, 3)
    shaded(out, "$train", (cx - 4, -bot), (cx + hw2 + 2, -top + 16), stroke="none")
    pane = [(cx - hw2 + 6, -top + 28), (cx - hw2 + 6, -top + 13), (cx - hw2 + 12, -top + 7), (cx + hw2 - 12, -top + 7),
            (cx + hw2 - 6, -top + 13), (cx + hw2 - 6, -top + 28)]
    shaded(pane, "$glass", (cx - 2, -top + 28), (cx + hw2 - 6, -top + 9), stroke="none")
    r.poly([(cx - hw2, -bot - 11), (cx + hw2, -bot - 11), (cx + hw2 - 4, -bot), (cx - hw2 + 4, -bot)], "$roof",
           stroke="none")
    for s in (-1, 1):
        r.poly(rect(cx + s * 14 - 4, -bot - 23, cx + s * 14 + 4, -bot - 15), "$lamp", stroke="none")
    hands(r, J, P, 6.3, False)


def draw_professional(r, J, P):
    hx0, hx1, wh, ht = P["hall"]
    tx, tw, th, pk = P["tower"]
    cx, hw, spring, rise, band = P["shed"]
    part(r, J, "body")
    # ticket hall
    r.poly(rect(hx0, -wh, hx1, 0), "$walls")
    r.poly(rect(hx0, -wh + 4, hx1, -wh + 9), "$walls.shade", stroke="none")
    r.poly(rect(tx - tw - 5, -wh + 4, tx - tw, -6), "$walls.shade", stroke="none")
    r.poly([(hx0 - 5, -wh), (hx0 + 9, -ht), (tx - tw, -ht), (tx - tw, -wh)], "$roof")
    r.poly([(hx0 + 10, -ht + 3), (hx0 + 42, -ht + 3), (hx0 + 40, -ht + 6.5), (hx0 + 8, -ht + 6.5)], "$roof.light",
           stroke="none")
    r.poly(rect(hx0 - 6, -wh - 1, tx - tw, -wh + 4), "$trim")
    # train shed
    r.poly(arch(cx, hw, spring, rise, 40), "$walls")
    r.poly([(cx + hw - 5, 0)] + [(cx + (hw - d) * math.cos(a), -spring - (rise - d) * math.sin(a))
                                 for d, rng in ((5, range(0, 9)), (0, range(8, -1, -1)))
                                 for a in (math.pi * i / 18 for i in rng)] + [(cx + hw, 0)], "$walls.shade", stroke="none")
    inner = hw - band - 7
    r.poly(arch(cx, hw - 7, spring, rise - 7, 40), "$trim")
    r.poly(arch(cx, inner, spring, rise - band - 7, 40), "$inside", stroke="none")
    track(r, P, inner, 4)
    pane, k = fan(r, P, inner - 1, spring, rise - band - 8, 62, 5, 3.3, 40)
    ring = [(cx + (p[0] - cx) * 0.55, -62 + (p[1] + 62) * 0.55) for p in pane]
    hole = [(cx + (p[0] - cx) * 0.44, -62 + (p[1] + 62) * 0.42) for p in pane]
    r.poly(ring + hole[::-1], "$roof", stroke="none")
    r.poly(rect(cx - k - 0.5, -63, cx + k + 0.5, -59), "$roof", stroke="none")
    key = -spring - rise + 4
    r.poly([(cx - 5, key - 3), (cx + 5, key - 3), (cx + 3.6, key + 13), (cx - 3.6, key + 13)], "$trim")
    # tower
    r.poly(rect(tx - tw, -th, tx + tw, 0), "$walls")
    r.poly(rect(tx + tw - 5, -th + 5, tx + tw, -6), "$walls.shade", stroke="none")
    for s in (-1, 1):  # corner stones, long and short in turn
        teeth = [(tx + s * (tw - (7 if i % 2 else 4)), y) for i in range(9) for y in (-6 - i * 8, -14 - i * 8)]
        r.poly([(tx + s * tw, -6)] + teeth + [(tx + s * tw, teeth[-1][1])], "$trim" if s < 0 else "$trim.shade",
               stroke="none")
    r.poly(rect(tx - 2.2, -pk - 9, tx + 2.2, -pk + 4), "$lamp")
    r.poly([(tx - tw - 3, -th - 3), (tx - 2.5, -pk), (tx + 2.5, -pk), (tx + tw + 3, -th - 3)], "$roof")
    r.poly([(tx + 2.5, -pk), (tx + tw + 3, -th - 3), (tx + 7, -th - 3)], "$roof.shade", stroke="none")
    r.poly(rect(tx - tw - 5, -th - 4, tx + tw + 5, -th + 3), "$trim")
    r.poly(rect(tx - tw - 5, -th - 0.5, tx + tw + 5, -th + 3), "$trim.shade", stroke="none")
    r.poly(rect(tx - tw - 2, -78, tx + tw + 2, -73), "$trim")
    cy, R = P["dial"]
    r.circle(tx, -cy, R + 1.5, "$roof")
    r.circle(tx, -cy, R - 2, "$trim")
    # hall windows
    w, y0, y1 = P["win"]
    for x in P["wins"]:
        for g, fill in ((2.4, "$trim"), (0, "$glass")):
            r.poly([(x - w - g, y1 + g)] + [(x - (w + g) * math.cos(math.pi * i / 14),
                                             y0 + w - (w + g) * math.sin(math.pi * i / 14)) for i in range(15)]
                   + [(x + w + g, y1 + g)], fill)
        r.poly(rect(x - 1.7, y0, x + 1.7, y1), "$trim", stroke="none")
    # entrance
    dw, dh = P["door"]
    r.poly(rect(tx - dw - 3, -dh - 8, tx + dw + 3, 0), "$trim")
    r.poly(rect(tx - dw, -dh, tx + dw, 0), "$inside", stroke="none")
    r.poly(rect(tx - tw + 0.5, -dh - 15, tx + tw - 0.5, -dh - 7), "$roof")
    for a, b in ((hx0 - 1, tx - dw - 3), (tx + dw + 3, tx + tw + 1)):
        r.poly(rect(a, -6, b, 0), "$paving")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        a, b = sorted((tx + s * dw, tx + s * 0.3))
        r.poly(rect(a, -dh, b, 0), "$wood")
        r.poly(rect(a + 2.6, -dh + 3.5, b - 2.6, -12), "$glass")
    # train
    hw2, bot, top = P["train"]
    part(r, J, "train")
    out = train_out(P, 7, 3)
    from outis_anim import fillet
    r.poly([list(q) for q in fillet(out, [2, 5, 6, 6, 5, 2, 2, 2])], "$train")
    r.poly([(cx + hw2 - 4, -bot - 9), (cx + hw2 - 4, -top + 12), (cx + hw2 - 0.5, -top + 13), (cx + hw2 - 0.5, -bot - 9)],
           "$train.shade", stroke="none")
    r.poly([(cx - hw2 + 9, -top + 2), (cx - 2, -top + 2), (cx - 4, -top + 5.4), (cx - hw2 + 6, -top + 5.4)], "$train.light",
           stroke="none")
    r.poly([(cx - hw2 + 4, -top + 23), (cx - hw2 + 5.5, -top + 8), (cx + hw2 - 5.5, -top + 8), (cx + hw2 - 4, -top + 23)],
           "$glass")
    r.poly(rect(cx - 1.7, -top + 8, cx + 1.7, -top + 23), "$train", stroke="none")
    r.poly([(cx - hw2 + 7, -top + 20), (cx - hw2 + 12, -top + 10), (cx - hw2 + 15.5, -top + 10), (cx - hw2 + 10.5, -top + 20)],
           "$trim", stroke="none")
    r.poly(rect(cx - hw2 + 0.5, -top + 27, cx + hw2 - 0.5, -top + 32), "$trim", stroke="none")
    r.poly([(cx - hw2 + 1, -bot - 9), (cx + hw2 - 1, -bot - 9), (cx + hw2 - 4, -bot), (cx - hw2 + 4, -bot)], "$roof")
    for s in (-1, 1):
        r.circle(cx + s * 14.5, -bot - 14, 3, "$lamp")
    hands(r, J, P, 3.2, False)


COLOURS = {
    "rounded": {"walls": "#e8443a", "trim": "#fff3dc", "roof": "#5b6880", "glass": "#bfe3ff", "train": "#3d8bff",
                "lamp": "#ffd23f", "wood": "#b06a34", "inside": "#4a3f4c", "paving": "#c3c9d1",
                "line": "#5a1410"},
    "simple": {"walls": "#e8553f", "trim": "#fff3dc", "roof": "#5f6d86", "glass": "#a9d4ff", "train": "#3d8bff",
               "lamp": "#ffd23f", "wood": "#b8733c", "inside": "#4a3f4c", "paving": "#b8c0ca",
                "line": "#8a2a1c"},
    "professional": {"walls": "#b9553f", "trim": "#f1e6cf", "roof": "#56657a", "glass": "#a9cbe6", "train": "#3a7cc4",
                     "lamp": "#e2b843", "wood": "#8a5637", "inside": "#40414a", "paving": "#a7abb1",
                "line": "#4a211a"},
}
# dusk: the walls dim so the lit glass and dial stand out
LIGHTS = {"rounded": {"glass": "#ffe98a", "walls": "#a83238", "trim": "#e6d5b0", "roof": "#434e66"},
          "simple": {"glass": "#ffe98a", "walls": "#a93a35", "trim": "#e6d5b0", "roof": "#465268"},
          "professional": {"glass": "#ffe693", "walls": "#803a30", "trim": "#d8c9a6", "roof": "#4d5a6d"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy hull, pill windows, a pillow roof and a bubble-nosed train",
        "simple": "crisp cut-card blocks, a faceted arch and dial and one straight shade cut",
        "professional": "real ratios, cornices, corner stones, sash windows, a ribbed glass fan and gloss on the glass"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Station", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1)})
    r.view("side", {})
    for name, door, near in (("closed", 1, 1), ("open", 0.18, 1), ("train_away", 1, FAR)):
        r.state(name, {"door_l": {"scale_x": door}, "door_r": {"scale_x": door}, "train": {"scale_x": near, "scale_y": near}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (
        f"{style.capitalize()} railway station, front ({LOOK[style]}): a red brick ticket hall and clock tower with cream "
        "trim and slate roofs beside an arched train shed with a glass fan, a blue train standing at the platforms. "
        "States: closed, open (the entrance under the clock), train_away (the train is far down the track; closed after "
        "it brings the train in, train_away after closed sends it off). The clock's hands turn with the tick clip. "
        "Large scenery (backdrop or street piece); variant lights on (dusk, warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I4",
                                                  "station"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"station-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
