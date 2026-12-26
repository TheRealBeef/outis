#!/usr/bin/env python3
""""radio" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the case, speaker grille, control panel, volume knob) + handle (carry handle, behind
  the case top) + antenna (telescopic rod, behind the case) + screen (std screen: the tuning window, lit or dull)
  + dial (the tuning knob, turns between states) + piece_1-3 (sound arcs out of the speaker side, drawn only in the
  "on" state: ``ripple`` bobs them in turn), the same in every style;
- ``PROPS``: proportions per style (case, corner radius, handle, antenna, speaker, arcs);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded soft toy hull, simple straight-sided card with
  chord shades and a faceted grille, professional real-ratio case with a gloss streak);
- ``build(style)``: skeleton + drawing + metadata + the side view + states (on = lit window + sound arcs, off = dull
  window, the tuning knob turned back).

    python scripts/dev/assets/items/radio.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/radio.py --style simple --save

Drawn side (the long face: speaker left, panel right). Rig coords: y down, ground at y 0, x 0 under the centre;
light from the top left. A person carries it by the ``handle`` part (attach to its joint).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, thick  # noqa: E402

CASE_CM = 17
META = dict(id="radio", name="radio", emoji="1F4FB", group="objects", subgroup="music",
            tags=["radio", "transistor", "portable", "music", "broadcast", "sound", "speaker", "antenna", "retro"],
            kind="object", template="object_rigid", drawn="side", main="case", tier=1,
            aliases=["transistor radio", "portable radio", "wireless"])

SKELETON = {"body": (None, 0, "body"), "handle": ("body", -1, None), "antenna": ("body", -2, None),
            "screen": ("body", 2, "screen"), "dial": ("body", 3, None),
            "piece_1": ("body", 4, None), "piece_2": ("body", 4, None), "piece_3": ("body", 4, None)}

PROPS = {
    "rounded": {"W": 172, "H": 104, "e": 7, "rr": 26, "HH": 36, "hw": 11, "HX": (0.16, 0.64), "AL": 78, "AA": 22,
                "ar": 4.2, "tip": 7.5, "SR": 0.34, "arc_w": 8, "arc_r": 30, "arc_s": 32, "arc_a": 36},
    "simple": {"W": 176, "H": 100, "e": 6, "rr": 10, "HH": 32, "hw": 9, "HX": (0.16, 0.62), "AL": 82, "AA": 22,
               "ar": 3.4, "tip": 6, "SR": 0.33, "arc_w": 7, "arc_r": 24, "arc_s": 24, "arc_a": 40},
    "professional": {"W": 180, "H": 100, "e": 5, "rr": 7, "HH": 28, "hw": 6, "HX": (0.18, 0.62), "AL": 88, "AA": 22,
                     "ar": 2.2, "tip": 4, "SR": 0.33, "arc_w": 4.5, "arc_r": 20, "arc_s": 18, "arc_a": 40},
}


def case_box(P):
    x0 = -(P["W"] + P["e"]) / 2
    return x0, -P["H"], x0 + P["W"], 0.0


def speaker(P):
    x0, y0, x1, y1 = case_box(P)
    return x0 + P["W"] * 0.28, y0 + P["H"] * 0.54, P["H"] * P["SR"]


def panel_box(P):
    """The control panel right of the speaker."""
    x0, y0, x1, y1 = case_box(P)
    return x0 + P["W"] * 0.56, y0 + P["H"] * 0.15, x1 - P["W"] * 0.07, y1 - P["H"] * 0.15


def window_box(P):
    px0, py0, px1, py1 = panel_box(P)
    ph, m = py1 - py0, (px1 - px0) * 0.08
    return px0 + m, py0 + ph * 0.1, px1 - m, py0 + ph * 0.46


def knobs(P):
    """Tuning knob (the dial part) and volume knob centres + radius."""
    px0, py0, px1, py1 = panel_box(P)
    pw, ph = px1 - px0, py1 - py0
    rk = ph * 0.17
    y = py0 + ph * 0.73
    return (px0 + pw * 0.27, y), (px0 + pw * 0.73, y), rk


def handle_line(P, n=6):
    """The carry handle's centre line: up from the case top, across, down (rounded corners)."""
    x0, y0, _, _ = case_box(P)
    a, b = x0 + P["W"] * P["HX"][0], x0 + P["W"] * P["HX"][1]
    top, bot, rad = y0 - P["HH"] + P["hw"] / 2, y0 + P["hw"], P["HH"] * 0.45
    pts = [(a, bot)]
    for i in range(n + 1):
        t = math.pi - (math.pi / 2) * i / n
        pts.append((a + rad + rad * math.cos(t), top + rad - rad * math.sin(t)))
    for i in range(n + 1):
        t = math.pi / 2 - (math.pi / 2) * i / n
        pts.append((b - rad + rad * math.cos(t), top + rad - rad * math.sin(t)))
    pts.append((b, bot))
    return pts


def antenna_pts(P):
    """Base (on the case top, right) and the tip."""
    x0, y0, x1, _ = case_box(P)
    base = (x1 - P["W"] * 0.12, y0 + 4)
    a = math.radians(P["AA"])
    return base, (base[0] + P["AL"] * math.sin(a), base[1] - P["AL"] * math.cos(a))


def arc_centre(P):
    x0, _, _, _ = case_box(P)
    _, cy, _ = speaker(P)
    return x0 + 2, cy


def arc_line(P, k, n=9):
    """Sound arc k (1-3): an arc opening to the right, left of the case."""
    cx, cy = arc_centre(P)
    rad = P["arc_r"] + (k - 1) * P["arc_s"]
    a = P["arc_a"] * (1 - 0.12 * (k - 1))
    return [(cx - rad * math.cos(math.radians(-a + 2 * a * i / (n - 1))),
             cy + rad * math.sin(math.radians(-a + 2 * a * i / (n - 1)))) for i in range(n)]


def joints(P):
    x0, y0, x1, y1 = case_box(P)
    (dx, dy), _, _ = knobs(P)
    wx0, wy0, wx1, wy1 = window_box(P)
    base, _ = antenna_pts(P)
    h = handle_line(P)
    j = {"body": ((x0 + x1) / 2, (y0 + y1) / 2), "handle": ((h[0][0] + h[-1][0]) / 2, y0 - P["HH"] + P["hw"] / 2),
         "antenna": base, "screen": ((wx0 + wx1) / 2, (wy0 + wy1) / 2), "dial": (dx, dy)}
    cx, cy = arc_centre(P)
    for k in (1, 2, 3):
        j[f"piece_{k}"] = (cx - P["arc_r"] - (k - 1) * P["arc_s"], cy)
    return j


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def rbox(x0, y0, x1, y1, rad, n=4):
    return fillet(box(x0, y0, x1, y1), rad, n)


def facets(cx, cy, rad, n, rot=0.0):
    return [[cx + rad * math.cos(math.radians(rot + 360 * i / n)), cy + rad * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def arcs(r, J, P, one):
    """The three sound arcs, each its own part (ripple bobs them in turn), drawn only in drawing "wave"."""
    for k in (1, 2, 3):
        part(r, J, f"piece_{k}")
        r.draw("wave")
        one(arc_line(P, k))
        r.draw()


def ticks(r, P, fill, w):
    """Tuning scale tick marks + the needle inside the window (stroke none)."""
    wx0, wy0, wx1, wy1 = window_box(P)
    ww, wh = wx1 - wx0, wy1 - wy0
    for i in range(4):
        x = wx0 + ww * (0.16 + 0.22 * i)
        r.poly(box(x - w / 2, wy0 + wh * 0.22, x + w / 2, wy0 + wh * 0.5), fill, stroke="none")
    nx = wx0 + ww * 0.49
    r.poly(box(nx - w * 0.6, wy0 + wh * 0.14, nx + w * 0.6, wy1 - wh * 0.14), "$needle", stroke="none")


def draw_rounded(r, J, P):
    x0, y0, x1, y1 = case_box(P)
    e, rr = P["e"], P["rr"]
    part(r, J, "antenna")
    base, tip = antenna_pts(P)
    r.capsule([base[0], base[1] + 6], tip, P["ar"], P["ar"] * 0.75, fill="$metal")
    r.circle(tip[0], tip[1], P["tip"], "$metal")
    part(r, J, "handle")
    r.poly(even(thick(handle_line(P), P["hw"]), 3), "$metal", smooth=True)
    part(r, J, "body")
    r.rrect(x0, y0, x1 + e - x0, y1 - y0, rr, "$case.shade")
    r.rrect(x0, y0, x1 - x0, y1 - y0, rr, "$case", stroke="none")
    sx, sy, sr = speaker(P)
    r.circle(sx, sy, sr, "$grille", stroke="none")
    r.circle(sx, sy, sr * 0.62, "$cone", stroke="none")
    r.circle(sx, sy, sr * 0.3, "$grille", stroke="none")
    px0, py0, px1, py1 = panel_box(P)
    r.rrect(px0, py0, px1 - px0, py1 - py0, 12, "$metal", stroke="none")
    _, (vx, vy), rk = knobs(P)
    r.circle(vx, vy, rk, "$knob", stroke="none")
    part(r, J, "screen")
    wx0, wy0, wx1, wy1 = window_box(P)
    r.rrect(wx0, wy0, wx1 - wx0, wy1 - wy0, 7, "$lit", stroke="none")
    ticks(r, P, "$scale", 5)
    r.draw("off")
    r.rrect(wx0, wy0, wx1 - wx0, wy1 - wy0, 7, "$dull", stroke="none")
    ticks(r, P, "$scale", 5)
    r.draw()
    part(r, J, "dial")
    (dx, dy), _, rk = knobs(P)
    r.circle(dx, dy, rk, "$knob", stroke="none")
    r.capsule([dx, dy], [dx, dy - rk * 0.7], 2.4, fill="$metal", stroke="none")
    arcs(r, J, P, lambda pts: r.poly(thick(pts, P["arc_w"]), "$sound"))


def chorded(r, pts, fill, a, b, stroke="none"):
    """A fill with its lower-right chord piece in the fill's shade tone."""
    r.poly(pts, fill, stroke=stroke) if stroke == "none" else r.poly(pts, fill)
    _, dark = shade_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, fill + ".shade", stroke="none")


def draw_simple(r, J, P):
    x0, y0, x1, y1 = case_box(P)
    e, rr = P["e"], P["rr"]
    part(r, J, "antenna")
    base, tip = antenna_pts(P)
    sx0, sy0 = base[0], base[1] + 6
    dx, dy = tip[0] - sx0, tip[1] - sy0
    ln = math.hypot(dx, dy)
    nx, ny = -dy / ln, dx / ln
    w0, w1 = P["ar"], P["ar"] * 0.7
    r.poly([[sx0 + nx * w0, sy0 + ny * w0], [tip[0] + nx * w1, tip[1] + ny * w1],
            [tip[0] - nx * w1, tip[1] - ny * w1], [sx0 - nx * w0, sy0 - ny * w0]], "$metal")
    r.poly(facets(tip[0], tip[1], P["tip"], 6, 30), "$metal")
    part(r, J, "handle")
    r.poly(thick(handle_line(P, 1), P["hw"], join="mitre", cap="butt"), "$metal")
    part(r, J, "body")
    r.poly(rbox(x0, y0, x1 + e, y1, rr, 3), "$case.shade")
    chorded(r, rbox(x0, y0, x1, y1, rr, 3), "$case", (x0 + P["W"] * 0.35, y1 + 1), (x1 + 1, y0 + P["H"] * 0.3))
    sx, sy, sr = speaker(P)
    grille = facets(sx, sy, sr, 8, 22.5)
    chorded(r, grille, "$grille", (sx - sr, sy + sr * 0.55), (sx + sr, sy - sr * 0.15))
    for k in (-1, 0, 1):
        yy = sy + k * sr * 0.36
        half = sr * (0.62 if k else 0.72)
        r.poly(box(sx - half, yy - 2.5, sx + half, yy + 2.5), "$cone", stroke="none")
    px0, py0, px1, py1 = panel_box(P)
    chorded(r, rbox(px0, py0, px1, py1, 4, 2), "$metal", (px0 - 1, py1 - (py1 - py0) * 0.15),
            (px1 + 1, py1 - (py1 - py0) * 0.45))
    _, (vx, vy), rk = knobs(P)
    r.poly(facets(vx, vy, rk, 8, 22.5), "$knob", stroke="none")
    part(r, J, "screen")
    wx0, wy0, wx1, wy1 = window_box(P)
    win = rbox(wx0, wy0, wx1, wy1, 3, 2)
    ca, cb = (wx0 + (wx1 - wx0) * 0.5, wy1 + 1), (wx1 + 1, wy0 + (wy1 - wy0) * 0.2)
    chorded(r, win, "$lit", ca, cb)
    ticks(r, P, "$scale", 5)
    r.draw("off")
    chorded(r, win, "$dull", ca, cb)
    ticks(r, P, "$scale", 5)
    r.draw()
    part(r, J, "dial")
    (dx, dy), _, rk = knobs(P)
    r.poly(facets(dx, dy, rk, 8, 22.5), "$knob", stroke="none")
    r.poly(box(dx - 2.6, dy - rk * 0.82, dx + 2.6, dy), "$metal", stroke="none")
    arcs(r, J, P, lambda pts: r.poly(thick(pts[::2], P["arc_w"], join="mitre", cap="butt"), "$sound"))


def draw_professional(r, J, P):
    x0, y0, x1, y1 = case_box(P)
    e, rr = P["e"], P["rr"]
    part(r, J, "antenna")
    base, tip = antenna_pts(P)
    mid = (base[0] + (tip[0] - base[0]) * 0.55, base[1] + (tip[1] - base[1]) * 0.55)
    r.capsule([base[0], base[1] + 6], mid, P["ar"] + 0.8, P["ar"] + 0.5, fill="$metal")
    r.capsule(mid, tip, P["ar"], P["ar"] * 0.8, fill="$metal")
    r.circle(tip[0], tip[1], P["tip"], "$metal")
    part(r, J, "handle")
    r.poly(thick(handle_line(P, 5), P["hw"]), "$metal")
    part(r, J, "body")
    r.poly(rbox(x0, y0, x1 + e, y1, rr), "$case.shade")
    r.poly(rbox(x0, y0, x1, y1, rr), "$case", stroke="none")
    r.poly(box(x0 + rr, y1 - 5, x1 - 1, y1 - 1), "$case.shade", stroke="none")
    r.poly([[x0 + 14, y0 + 5], [x0 + 44, y0 + 5], [x0 + 40, y0 + 9], [x0 + 10, y0 + 9]], "$case.light",
           stroke="none")
    sx, sy, sr = speaker(P)
    r.circle(sx, sy, sr + 3, "$metal")
    r.circle(sx, sy, sr, "$grille", stroke="none")
    for row in range(-3, 4):
        for col in range(-3, 4):
            px, py = sx + col * sr * 0.27, sy + row * sr * 0.27
            if math.hypot(px - sx, py - sy) < sr * 0.8:
                r.circle(px, py, 1.6, "$cone", stroke="none")
    px0, py0, px1, py1 = panel_box(P)
    r.poly(rbox(px0, py0, px1, py1, 3), "$metal")
    r.poly(box(px0 + 3, py1 - 4, px1 - 3, py1 - 1.5), "$metal.shade", stroke="none")
    _, (vx, vy), rk = knobs(P)
    r.circle(vx, vy, rk, "$knob")
    part(r, J, "screen")
    wx0, wy0, wx1, wy1 = window_box(P)
    win = rbox(wx0, wy0, wx1, wy1, 2)
    r.poly(win, "$lit")
    ticks(r, P, "$scale", 2.6)
    r.draw("off")
    r.poly(win, "$dull")
    ticks(r, P, "$scale", 2.6)
    r.draw()
    part(r, J, "dial")
    (dx, dy), _, rk = knobs(P)
    r.circle(dx, dy, rk, "$knob")
    r.poly(box(dx - 1.3, dy - rk * 0.82, dx + 1.3, dy - rk * 0.1), "$metal", stroke="none")
    arcs(r, J, P, lambda pts: r.poly(thick(pts, P["arc_w"]), "$sound"))


COLOURS = {
    "rounded": {"case": "#e8443a", "metal": "#b8c4d2", "knob": "#4a4f5a", "grille": "#4a4f5a", "cone": "#7d838e",
                "lit": "#ffe27a", "dull": "#c9c4b4", "scale": "#4a4f5a", "needle": "#e8443a", "sound": "#fff3dc",
                "line": "#5a1410"},
    "simple": {"case": "#e8443a", "metal": "#b8c4d2", "knob": "#4a4f5a", "grille": "#4a4f5a", "cone": "#7d838e",
               "lit": "#ffe27a", "dull": "#c9c4b4", "scale": "#4a4f5a", "needle": "#e8443a", "sound": "#fff3dc",
               "line": "#8c2a22"},
    "professional": {"case": "#c94a3f", "metal": "#c4cad1", "knob": "#555a63", "grille": "#3a3f47", "cone": "#6b717b",
                     "lit": "#f2d27a", "dull": "#b9b5a8", "scale": "#3a3f47", "needle": "#c94a3f",
                     "sound": "#f8efdc", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the radio: the shared skeleton and metadata, that style's drawing, the view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Radio", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    bx0, by0, bx1, by1 = bounds(r.shapes())
    k = CASE_CM / P["H"]
    meta = dict(META)
    meta["size_cm"] = {"h": round((by1 - by0) * k, 1), "w": round((bx1 - bx0) * k, 1), "d": 10}
    r.asset(style=style, **meta)
    r.view("side", {})
    arcs_on = {f"piece_{i}": {"swap": "wave"} for i in (1, 2, 3)}
    arcs_off = {f"piece_{i}": {"swap": "plain"} for i in (1, 2, 3)}
    r.state("on", {"screen": {"swap": "plain"}, "dial": {"rotate": 0}, **arcs_on})
    r.state("off", {"screen": {"swap": "off"}, "dial": {"rotate": -70}, **arcs_off})
    r.data["description"] = (f"{style.capitalize()} radio: a retro red portable with a chrome carry handle, a "
                             "telescopic antenna, a round speaker grille and a tuning panel, seen from the front; "
                             "states on (warm lit tuning window, three sound arcs out of the speaker side that the "
                             "ripple clip bobs in turn) and off (dull window, tuning knob turned back). A person "
                             "carries it by the handle part (attach to its joint, point top).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "radio"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"radio-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
