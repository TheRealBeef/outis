#!/usr/bin/env python3
"""Basketball in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the ball's centre, resting on y 0), shade (steady: the lower-right shade and,
  in professional, the gloss keep the light top left while the ball rolls), seams (turn with the ball), the same
  in every style; the items row's ``spin`` motion rolls it in place, a scene's element ``bounce`` fx bounces it;
- ``PROPS``: proportions per style (radius, seam width, seam tilt);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the grip (held in the hand).

    python scripts/dev/assets/items/basketball.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/basketball.py --style simple --save

Seams are one sphere model (two crossing great circles + two curved side seams, turned and projected) so every
style shows the same ball; each style draws them its own way: rounded = chunky round-capped seam bands on one
soft disc, one soft shade crescent lower right, no gloss; simple = a 14-facet ball with straight-segment
(mitre) seams and one straight-chord shade; professional = a true circle with thin seams, a hard shade crescent
and a white gloss streak top left.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, crescent, split_pieces, thick  # noqa: E402

META = dict(id="basketball", name="basketball", emoji="1F3C0", group="activities", subgroup="sport",
            tags=["basketball", "ball", "sport", "hoops", "game", "bounce"], kind="object", template="object_rigid",
            drawn="side", main="ball", tier=1, aliases=["basket ball"])

SKELETON = {"body": (None, 0, None), "shade": ("body", 1, True), "seams": ("body", 2, None)}

PROPS = {
    "rounded": {"R": 62, "sw": 6.5, "inset": 4.5, "turn": (24, -18, -24), "k": 0.6, "step": 4,
                "size": {"h": 24, "w": 24}},
    "simple": {"R": 62, "sw": 5.0, "inset": 3.5, "turn": (24, -18, -24), "k": 0.6, "n": 14, "step": 22.5,
               "size": {"h": 24, "w": 24}},
    "professional": {"R": 64, "sw": 3.0, "inset": 1.6, "turn": (24, -18, -24), "k": 0.6, "step": 3,
                     "size": {"h": 24, "w": 24}},
}


def part(r, J, pid):
    parent, z, steady = SKELETON[pid]
    if pid == "body":
        return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)
    return r.part(pid, list(J["body"]), parent=parent, z=z, steady=steady)


def ngon(cx, cy, rad, n, rot=0.0):
    return [(cx + rad * math.cos(math.radians(rot + 360.0 * i / n)),
             cy + rad * math.sin(math.radians(rot + 360.0 * i / n))) for i in range(n)]


def _turn(p, yaw, pitch, roll):
    x, y, z = p
    a = math.radians(yaw)
    x, z = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
    a = math.radians(pitch)
    y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    a = math.radians(roll)
    x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    return x, y, z


def seam_runs(P, cx, cy):
    """The seams' visible runs (front half of the sphere), each a polyline in rig px."""
    k = P["k"]
    s = math.sqrt(1 - k * k)
    circles = [lambda t: (math.cos(t), 0.0, math.sin(t)),
               lambda t: (0.0, math.cos(t), math.sin(t)),
               lambda t: (k, s * math.cos(t), s * math.sin(t)),
               lambda t: (-k, s * math.cos(t), s * math.sin(t))]
    R, step = P["R"], P["step"]
    runs = []
    for f in circles:
        pts3 = [_turn(f(math.radians(d)), *P["turn"]) for d in [i * step for i in range(int(round(360 / step)))]]
        # start the walk at a hidden point so a run never wraps across the list end
        start = min(range(len(pts3)), key=lambda i: pts3[i][2])
        pts3 = pts3[start:] + pts3[:start]
        cur = []
        for i, (x, y, z) in enumerate(pts3 + [pts3[0]]):
            if z > -0.02:
                if not cur and i:
                    cur.append(_rim(pts3[i - 1], (x, y, z)))
                cur.append((x, y, z))
            elif cur:
                cur.append(_rim(cur[-1], (x, y, z)))
                runs.append(cur)
                cur = []
        if cur:
            runs.append(cur)
    return [[(cx + R * x, cy + R * y) for x, y, _z in run] for run in runs if len(run) >= 2]


def _rim(a, b):
    t = a[2] / (a[2] - b[2]) if a[2] != b[2] else 0.0
    p = [a[i] + (b[i] - a[i]) * t for i in range(3)]
    d = math.hypot(p[0], p[1]) or 1.0
    return p[0] / d, p[1] / d, 0.0


def draw_seams(r, P, cx, cy, window, join):
    for run in seam_runs(P, cx, cy):
        band = thick(run, P["sw"], join=join, cap="round" if join == "round" else "butt")
        for pc in split_pieces(clip(band, window)):
            r.poly(pc, "$seam", stroke="none")


def draw_rounded(r, J, P):
    R = P["R"]
    cx, cy = J["body"]
    part(r, J, "body")
    r.circle(cx, cy, R, "$ball")
    part(r, J, "shade")
    r.poly(crescent(cx, cy, R - 4, R - 4, -25, 115, 15), "$ball.shade", smooth=True, stroke="none")
    part(r, J, "seams")
    draw_seams(r, P, cx, cy, ngon(cx, cy, R - P["inset"], 48), "round")


def draw_simple(r, J, P):
    R, n = P["R"], P["n"]
    cx, cy = J["body"]
    disc = ngon(cx, cy, R, n, 90 - 180.0 / n)
    part(r, J, "body")
    r.poly(disc, "$ball")
    part(r, J, "shade")
    inner = ngon(cx, cy, R - 1.5, n, 90 - 180.0 / n)
    a, b = (cx - R * 0.55, cy + R + 4), (cx + R + 4, cy - R * 0.5)
    _lit, dark = chord_split(inner, a, b, least=6)
    if dark:
        r.poly(dark, "$ball.shade", stroke="none")
    part(r, J, "seams")
    draw_seams(r, P, cx, cy, ngon(cx, cy, R - P["inset"] - 1, n, 90 - 180.0 / n), "mitre")


def draw_professional(r, J, P):
    R = P["R"]
    cx, cy = J["body"]
    part(r, J, "body")
    r.circle(cx, cy, R, "$ball")
    part(r, J, "shade")
    r.poly(crescent(cx, cy, R - 1.5, R - 1.5, -35, 125, 13), "$ball.shade", smooth=True, stroke="none")
    gx, gy = cx - R * 0.5, cy - R * 0.5
    r.ellipse(gx, gy, 5.5, 16, "#ffffff", rotate=45, stroke="none")
    part(r, J, "seams")
    draw_seams(r, P, cx, cy, ngon(cx, cy, R - P["inset"], 64), "round")


COLOURS = {
    "rounded": {"ball": "#ff7a2e", "seam": "#4a2410", "line": "#5a2410"},
    "simple": {"ball": "#ff9a2e", "seam": "#5d3015", "line": "#8c4a12"},
    "professional": {"ball": "#d9843a", "seam": "#3a2414", "line": "#57351a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft orange disc with chunky dark seam bands", "simple": "a 14-facet orange ball with "
        "straight-segment seams", "professional": "a round orange ball with thin dark seams and a gloss streak"}

def build(style: str) -> Rig:
    P = PROPS[style]
    J = {"body": (0, -P["R"])}
    r = Rig("Basketball", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.ground()
    R = P["R"]
    r.wear("hand_r", "centre", fit="held", spot=(-R * 0.15, -R * 0.35))
    r.data["description"] = (f"{style.capitalize()} basketball: {LOOK[style]} (two crossing seams and two curved "
                             f"side seams). Rolls in place with spin (the seams turn, the shade and gloss stay "
                             f"lower right / top left); a scene element's bounce fx bounces it on the floor "
                             f"(\"bounce\": {{\"times\": 3, \"dx\": 40}}). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "basketball"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"basketball-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
