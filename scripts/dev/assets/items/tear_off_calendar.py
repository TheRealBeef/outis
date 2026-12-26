#!/usr/bin/env python3
""""tear-off calendar" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/tear_off_calendar.py                        # every style: check sheets
    python scripts/dev/assets/items/tear_off_calendar.py --style simple --save  # check, and save when clear

Day-by-day tear-off pad seen face on (items table: drawn front, views front): a red backing board with a hang
hole, a thick pad of white pages glued under a binding strip, torn stubs of yesterday's page under the strip, a
big day number "17" with a red month bar, the lower right corner of the top page curling up. Same family as
"calendar" (red + white, same inks and digit kit per style). One rigid piece (object_rigid: body only).

Styles differ by construction: rounded = soft hulls, round hole, chunky round-capped number, soft curl;
simple = cut-card blocks, faceted hole, block digits, straight-chord shade, flat folded corner;
professional = real ratio, thin edges, page-edge strips, gloss streak, slim number, weekday line.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

import _digits as D  # noqa: E402
from outis_anim import Rig, even  # noqa: E402

META = dict(id="tear_off_calendar", name="tear-off calendar", emoji="1F4C6", group="objects", subgroup="office",
            tags=["calendar", "tear-off", "date", "day", "daily", "office", "pad"], kind="object",
            template="object_rigid", size_cm={"h": 22, "w": 15, "d": 4}, drawn="front", main="page", tier=2,
            aliases=["tear-off calendar", "daily calendar", "day pad", "block calendar"])

SKELETON = {"body": (None, 0)}

# rig px: W board width, H board height, top = board band above the pad, m = board margin round the pad, r
# corner radius, hole = hang hole radius, T = pad thickness at the foot, curl = curled corner size
PROPS = {
    "rounded": {"W": 112, "H": 160, "top": 34, "m": 9, "r": 18, "hole": 8, "T": 11, "curl": 30},
    "simple": {"W": 108, "H": 160, "top": 32, "m": 8, "r": 5, "hole": 6, "T": 10, "curl": 22},
    "professional": {"W": 106, "H": 160, "top": 30, "m": 7, "r": 4, "hole": 4.5, "T": 9, "curl": 24},
}


def joints(P):
    return {"body": (0, -P["H"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def circle_pts(cx, cy, rad, n=24, a0=0.0):
    return [(cx + rad * math.cos(math.radians(a0 + 360 * i / n)), cy + rad * math.sin(math.radians(a0 + 360 * i / n)))
            for i in range(n)]


def rr_pts(x, y, w, h, rt, rb, n=6):
    """Rectangle polygon with top corner radius rt and bottom corner radius rb (evenly spaced arc points)."""
    def arc(cx, cy, rad, a0, a1):
        if rad <= 0:
            return [(cx, cy)]
        return [(cx + rad * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                 cy + rad * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    return (arc(x + rt, y + rt, rt, 180, 270) + arc(x + w - rt, y + rt, rt, 270, 360)
            + arc(x + w - rb, y + h - rb, rb, 0, 90) + arc(x + rb, y + h - rb, rb, 90, 180))


def boxes(P):
    """Board (x, y, w, h) and pad (x, y, w, h) boxes; the pad hangs under the board's top band."""
    W, H, m = P["W"], P["H"], P["m"]
    board = (-W / 2, -H, W, H)
    pad = (-W / 2 + m, -H + P["top"], W - 2 * m, H - P["top"] - m)
    return board, pad


def teeth(x0, x1, y, depth, step):
    """Torn stubs: a sawtooth strip hanging from y (depth deep, step wide), closed along its top."""
    n = max(2, int(round((x1 - x0) / step)))
    s = (x1 - x0) / n
    pts = [(x0, y)]
    for i in range(n):
        pts += [(x0 + s * (i + 0.5), y + depth * (0.75 if i % 2 else 1.0)), (x0 + s * (i + 1), y)]
    return pts


ONE = {"1": [[(0.2, 0.22), (0.58, 0.0), (0.58, 1.0)]]}


def number_strokes(cx, cy, h, text="17", gap=0.2, aspect=0.6):
    return D.number_strokes(cx, cy, h, text, gap=gap, aspect=aspect, glyphs=ONE)


def block_digits(cx, cy, h, t):
    """Block digits "17" from straight-sided quads (t = bar thickness; _digits.py)."""
    return D.block_digits(cx, cy, h, t, "17", gap=0.22)


def curl_flap(xr, yb, c, bulge=0.0, n=8):
    """The top page's lower right corner folded up: the corner triangle mirrored over the fold line (from
    (xr, yb - c) to (xr - c, yb)), its free edge bowed out by bulge (a soft curl)."""
    a, b = (xr, yb - c), (xr - c, yb)
    tip = (xr - c, yb - c)
    if not bulge:
        return [a, tip, b]
    pts = [a]
    for i in range(1, n):
        t = i / n
        ctl = (tip[0] - bulge, tip[1] - bulge)
        x = (1 - t) ** 2 * a[0] + 2 * (1 - t) * t * ctl[0] + t * t * b[0]
        y = (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * ctl[1] + t * t * b[1]
        pts.append((x, y))
    return pts + [b]


def draw_rounded(r, J, P):
    (bx, by, bw, bh), (px, py, pw, ph) = boxes(P)
    rad, T, c = P["r"], P["T"], P["curl"]
    part(r, J, "body")
    r.poly(even(rr_pts(bx, by, bw, bh, rad, rad), 5), "$cover", smooth=True,
           holes=[circle_pts(0, by + P["top"] * 0.45, P["hole"])])  # board + hang hole
    r.rrect(px, py, pw, ph, rad * 0.5, "$page.shade")
    fh = ph - T
    r.rrect(px, py, pw, fh, rad * 0.5, "$page", stroke="none")
    r.rrect(px - 1, py - 4, pw + 2, 12, 4, "$cover.shade", stroke="none")
    r.poly(teeth(px + 2, px + pw - 2, py + 8, 7, 12), "$page.shade", stroke="none")
    cx = px + pw / 2
    r.capsule((cx - pw * 0.24, py + 27), (cx + pw * 0.24, py + 27), 5, fill="$cover", stroke="none")
    for s in number_strokes(cx - 2, py + 27 + (fh - 27) * 0.5, (fh - 27) * 0.46):
        r.line(s, "$num", 10, smooth=False)
    r.poly(even(curl_flap(px + pw, py + fh, c, 5), 4), "$page.shade", smooth=True)


def draw_simple(r, J, P):
    (bx, by, bw, bh), (px, py, pw, ph) = boxes(P)
    rad, T, c = P["r"], P["T"], P["curl"]
    part(r, J, "body")
    r.poly(rr_pts(bx, by, bw, bh, rad, rad, n=3), "$cover",
           holes=[circle_pts(0, by + P["top"] * 0.45, P["hole"], n=8, a0=22.5)])
    r.poly([(bx + bw, by + bh * 0.3), (bx + bw, by + bh - rad), (bx + bw - rad, by + bh),
            (bx + bw * 0.3, by + bh)], "$cover.shade", stroke="none")
    r.rrect(px, py, pw, ph, 2, "$page.shade")
    fh = ph - T
    r.rect(px, py, pw, fh, "$page", r=2, stroke="none")
    r.rect(px - 1, py - 3, pw + 2, 10, "$cover.shade", stroke="none")
    r.poly(teeth(px + 2, px + pw - 2, py + 7, 6, 11), "$page.shade", stroke="none")
    cx = px + pw / 2
    r.rect(cx - pw * 0.26, py + 21, pw * 0.52, 8, "$cover", r=1, stroke="none")
    for q in block_digits(cx - 2, py + 29 + (fh - 29) * 0.5, (fh - 29) * 0.48, 9):
        r.poly(q, "$num", stroke="none")
    r.poly(curl_flap(px + pw, py + fh, c), "$page.shade")


def draw_professional(r, J, P):
    (bx, by, bw, bh), (px, py, pw, ph) = boxes(P)
    rad, T, c = P["r"], P["T"], P["curl"]
    part(r, J, "body")
    r.poly(rr_pts(bx, by, bw, bh, rad, rad, n=4), "$cover",
           holes=[circle_pts(0, by + P["top"] * 0.42, P["hole"])])  # board + hang hole
    r.rect(bx + bw - 6, by + rad, 6, bh - 2 * rad, "$cover.shade", stroke="none")
    r.ellipse(bx + bw * 0.2, by + P["top"] * 0.42, bw * 0.08, 2, "#ffffff", rotate=-8, stroke="none")
    r.rect(px, py, pw, ph, "$page.shade", r=1.5)
    for k in (1, 2):
        r.rect(px + 1, py + ph - T + k * T / 3 - 1, pw - 2, 2, "$page_edge", stroke="none")
    fh = ph - T
    r.rect(px, py, pw, fh, "$page", r=1.5, stroke="none")
    r.rect(px - 1, py - 3, pw + 2, 9, "$cover.shade", stroke="none")
    r.poly(teeth(px + 1, px + pw - 1, py + 6, 4, 7), "$page.shade", stroke="none")
    cx = px + pw / 2
    r.rect(cx - pw * 0.3, py + 16, pw * 0.6, 7, "$cover", r=1)
    r.rect(cx - pw * 0.16, py + 18.4, pw * 0.32, 2.2, "$label", stroke="none")
    nh = (fh - 30) * 0.5
    ny = py + 30 + nh * 0.62
    for s in number_strokes(cx - 1, ny, nh, aspect=0.52):
        r.line(s, "$num", 6.5, smooth=False)
    r.rect(cx - pw * 0.22, ny + nh * 0.5 + 9, pw * 0.44, 3, "$grid", r=1, stroke="none")
    flap = curl_flap(px + pw, py + fh, c, 3)
    r.poly(flap, "$page.shade")
    r.poly([flap[0], flap[len(flap) // 2], flap[-1]], "$page_edge", stroke="none")


COLOURS = {
    "rounded": {"page": "#ffffff", "cover": "#e8443a", "num": "#4a4f5a", "line": "#5a1410"},
    "simple": {"page": "#ffffff", "cover": "#e8443a", "num": "#4a4f5a", "line": "#94261f"},
    "professional": {"page": "#f7f6f2", "page_edge": "#cfcdc6", "cover": "#c94a3f", "label": "#f8efdc",
                     "num": "#262b33", "grid": "#c9c9c4", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Tear-off calendar", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    look = {"rounded": "soft rounded", "simple": "crisp cut-card", "professional": "clean"}[style]
    r.data["description"] = (f"{style.capitalize()} tear-off calendar, front view: {look} red backing board with a "
                             "hang hole, a thick pad of white day pages under a binding strip with torn stubs, the "
                             "day number 17 under a red month bar, the top page's corner curling up. One rigid piece.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "tear_off_calendar"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"tear_off_calendar-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
