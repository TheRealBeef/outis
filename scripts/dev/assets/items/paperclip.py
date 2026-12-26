#!/usr/bin/env python3
""""paperclip" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0), the same in every style (one piece: nothing moves);
- ``PROPS``: per style the wire width, lane spacing and the bends' heights;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/paperclip.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/paperclip.py --style simple --save

Side view of a clip standing on its big outer bend. The wire is one filled ribbon round its centre line.
Rounded = a chunky toy clip, three lanes (the classic icon spiral), round bends and caps, flat silver;
simple = the same three lanes bent square with chamfered corners, flat-cut ends, one straight chord shade on the
lower right; professional = a real-ratio Gem clip (four lanes, two nested loops), thin wire, shade on the right /
underside and a white gloss streak on the outer left leg.

Rig coords: y down, ground at y 0, x 0 under the clip centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="paperclip", name="paperclip", emoji="1F4CE", group="objects", subgroup="office",
            tags=["paperclip", "paper clip", "clip", "attachment", "attach", "office", "stationery", "wire"],
            kind="object", template="object_rigid", drawn="side", main="metal", tier=1,
            aliases=["paper clip", "attachment", "gem clip"])
REAL_H = 3.3

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"w": 12, "s": 35, "H": 176, "lanes": 3, "free_l": 0.74, "free_m": 0.33},
    "simple": {"w": 11, "s": 25, "H": 170, "lanes": 3, "free_l": 0.74, "free_m": 0.32, "chamfer": 0.5},
    "professional": {"w": 7, "s": 16, "H": 172, "lanes": 4, "free_a": 0.66, "free_b": 0.75, "inner": 0.27},
}

COLOURS = {
    "rounded": {"metal": "#b8c4d2", "line": "#28313d"},
    "simple": {"metal": "#b8c4d2", "line": "#465264"},
    "professional": {"metal": "#c4cad1", "line": "#4c5158", "gloss": "#ffffff"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def arc(cx, cy, R, a0, a1, step=8.0):
    """Points on a circle from angle a0 to a1 (degrees, 0 = right, 90 = down)."""
    n = max(2, int(abs(a1 - a0) / step))
    return [(cx + R * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + R * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def dedupe(pts):
    out = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > 0.3:
            out.append(p)
    return out


def resample(pts, step):
    """The polyline pts as evenly spaced points (``step`` px apart; smooth polys need even spacing)."""
    pts = dedupe(pts)
    seg = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
    total = sum(seg)
    n = max(2, round(total / step))
    out, i, acc = [], 0, 0.0
    for k in range(n + 1):
        d = total * k / n
        while i < len(seg) - 1 and acc + seg[i] < d:
            acc += seg[i]
            i += 1
        t = (d - acc) / seg[i] if seg[i] else 0
        a, b = pts[i], pts[i + 1]
        out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def ribbon(pts, w, cap="round", sides=False):
    """A filled wire of width w round the centre line pts (mitred joins; round or flat caps). sides=True gives
    the (left, right) offset lines instead."""
    pts = dedupe(pts)
    n, h = len(pts), w / 2
    left, right = [], []
    for i in range(n):
        p = pts[i]
        dirs = []
        if i > 0:
            dirs.append((p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]))
        if i < n - 1:
            dirs.append((pts[i + 1][0] - p[0], pts[i + 1][1] - p[1]))
        nrm = []
        for dx, dy in dirs:
            d = math.hypot(dx, dy) or 1
            nrm.append((-dy / d, dx / d))
        nx, ny = sum(v[0] for v in nrm), sum(v[1] for v in nrm)
        d = math.hypot(nx, ny) or 1
        nx, ny = nx / d, ny / d
        k = h / max(0.5, nx * nrm[0][0] + ny * nrm[0][1])
        left.append((p[0] + nx * k, p[1] + ny * k))
        right.append((p[0] - nx * k, p[1] - ny * k))

    if sides:
        return left, right
    out = list(left)
    if cap == "round":
        out += _cap(pts[-1], pts[-2], h)
    out += right[::-1]
    if cap == "round":
        out += _cap(pts[0], pts[1], h)
    return [(round(x, 2), round(y, 2)) for x, y in out]


def _cap(p, q, h):
    """Round end at p (the line arrives from q): from the left offset round the tip to the right offset."""
    a = math.degrees(math.atan2(p[1] - q[1], p[0] - q[0]))
    return [(p[0] + h * math.cos(math.radians(a + 90 - t)), p[1] + h * math.sin(math.radians(a + 90 - t)))
            for t in range(15, 180, 15)]


def arc_strip(cx, cy, R, width, a0, a1, fade=0.4):
    """A shade strip inside a bend's outer rim (radius R) from angle a0 to a1, full width at a0, fading to
    nothing over the last ``fade`` of the way."""
    rim = arc(cx, cy, R, a0, a1, 6.0)
    n = len(rim) - 1
    inner = []
    for i, (x, y) in enumerate(rim):
        t = i / n
        k = width * min(1.0, (1 - t) / fade) if fade else width
        d = math.hypot(x - cx, y - cy) or 1
        inner.append((x + (cx - x) / d * k, y + (cy - y) / d * k))
    return [(round(x, 2), round(y, 2)) for x, y in rim + inner[::-1][1:-1]]


def spiral3(P, square=False):
    """The icon spiral, three lanes x -s, 0, +s: free end (left lane, high) down, the big bend under it to the
    right lane, up, the small top bend to the middle lane, down to the middle free end."""
    s, w, H = P["s"], P["w"], P["H"]
    yb = -(s + w / 2)
    rt = s / 2
    yt = -H + rt + w / 2
    yl, ym = -H * P["free_l"], -H * P["free_m"]
    if not square:
        return [(-s, yl)] + arc(0, yb, s, 180, 0) + arc(rt, yt, rt, 0, -180) + [(0, ym)]
    c = P["chamfer"] * s
    ct = P["chamfer"] * rt
    ybot, ytop = -w / 2, -H + w / 2
    return [(-s, yl), (-s, ybot - c), (-s + c, ybot), (s - c, ybot), (s, ybot - c),
            (s, ytop + ct), (s - ct, ytop), (ct, ytop), (0, ytop + ct), (0, ym)]


def gem(P):
    """The Gem clip, four lanes x -1.5s, -0.5s, +0.5s, +1.5s: outer free leg (right) down, the outer bend to the
    left, up, the top bend to the inner right lane, down, the inner bend to the inner left lane, up to its end."""
    s, w, H = P["s"], P["w"], P["H"]
    a, b = 1.5 * s, 0.5 * s
    yo = -(a + w / 2)
    rt = (a + b) / 2
    xt = (b - a) / 2
    yt = -H + rt + w / 2
    yi = -H * P["inner"]
    return ([(a, -H * P["free_a"])] + arc(0, yo, a, 0, 180) + arc(xt, yt, rt, 180, 360)
            + arc(0, yi, b, 0, 180) + [(-b, -H * P["free_b"])])


def part(r):
    return r.part("body", [0, 0], parent=None, std="body", z=0)


def draw_rounded(r, P):
    part(r)
    r.poly(ribbon(resample(spiral3(P), 7.0), P["w"], "round"), "$metal", smooth=True)


def draw_simple(r, P):
    part(r)
    line = spiral3(P, square=True)
    r.poly(ribbon(line, P["w"], "flat"), "$metal")
    H, s = P["H"], P["s"]
    left, right = ribbon(line, P["w"], "flat", sides=True)
    a, b = (-s * 2.2, 0), (s * 2.2, -H * 0.62)
    runs, cur = [], []
    for i in range(len(line) - 1):
        quad = [left[i], left[i + 1], right[i + 1], right[i]]
        if chord_split(quad, a, b)[1]:
            cur.append(i)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    for run in runs:
        i, j = run[0], run[-1] + 1
        _lit, dark = chord_split(left[i:j + 1] + right[i:j + 1][::-1], a, b, least=5)
        if dark:
            r.poly(dark, "$metal.shade", stroke="none")


def draw_professional(r, P):
    part(r)
    w, s, H = P["w"], P["s"], P["H"]
    r.poly(ribbon(gem(P), w, "round"), "$metal")
    a, b = 1.5 * s, 0.5 * s
    yo, yi = -(a + w / 2), -H * P["inner"]
    rt, xt = (a + b) / 2, (b - a) / 2
    yt = -H + rt + w / 2
    sw = w * 0.36
    e = w / 2 - 0.6

    def strip(x, y0, y1):
        return [(x + e - sw, y0), (x + e, y0), (x + e, y1), (x + e - sw, y1)]
    for x, y0, y1 in ((a, -H * P["free_a"] + 1, yo), (-a, yt, yo), (b, yt, yi), (-b, -H * P["free_b"] + 1, yi)):
        r.poly(strip(x, min(y0, y1), max(y0, y1)), "$metal.shade", stroke="none")
    r.poly(arc_strip(0, yo, a + e, sw, 0, 150), "$metal.shade", stroke="none")
    r.poly(arc_strip(0, yi, b + e, sw, 0, 150), "$metal.shade", stroke="none")
    g = w / 2 - 1.7
    line = arc(xt, yt, rt + g, 250, 180, 5.0) + [(-a - g, yt + 52)]
    r.poly(streak(resample(line, 4.0), 2.6), "$gloss", stroke="none")


def streak(pts, wmax):
    """A tapered streak along pts: wmax wide in the middle, pointed at both ends."""
    n = len(pts) - 1
    left, right = [], []
    for i, p in enumerate(pts):
        q0, q1 = pts[max(0, i - 1)], pts[min(n, i + 1)]
        dx, dy = q1[0] - q0[0], q1[1] - q0[1]
        d = math.hypot(dx, dy) or 1
        k = wmax / 2 * math.sin(math.pi * i / n) ** 0.6
        left.append((p[0] - dy / d * k, p[1] + dx / d * k))
        right.append((p[0] + dy / d * k, p[1] - dx / d * k))
    return [(round(x, 2), round(y, 2)) for x, y in left + right[::-1][1:-1]]


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Paperclip", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    wire = r.data["parts"][0]["shapes"][0]["points"]
    xs, ys = [p[0] for p in wire], [p[1] for p in wire]
    meta = dict(META)
    meta["size_cm"] = {"h": REAL_H, "w": round(REAL_H * (max(xs) - min(xs)) / (max(ys) - min(ys)), 2)}
    r.asset(style=style, **meta)
    look = {"rounded": "chunky toy clip with round bends", "simple": "square-bent clip with chamfered corners",
            "professional": "real-ratio Gem clip with two nested loops"}[style]
    r.data["description"] = f"{style.capitalize()} silver paperclip standing on its bend, side view: {look}."
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "paperclip"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"paperclip-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
