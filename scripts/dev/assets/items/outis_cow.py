#!/usr/bin/env python3
"""The Outis mascot, the cow from the app logo, as a rounded-only rig that mirrors the logo.

    python scripts/dev/assets/items/outis_cow.py          # check sheet + logo overlay (no save)
    python scripts/dev/assets/items/outis_cow.py --save   # check, and save when the self-check is clear

Source: the welcome-boat SVG in static/index.html. Every shape below is the logo's, in the logo's 64-unit
box (the cow group's translate(8.2 6.2) scale(0.8) already applied): rounded-box body, three light spots
(holes in the logo), a rounded-box head, the light square muzzle with one light nostril, one light eye dot,
one ear (an accent ellipse in a light ring), the curled tail, four straight block legs. Rig px = logo units
x K; x 0 under the body centre, y 0 at the deck line the hooves stand on. Light details stay light (the
logo's holes show the page; here the spot tint), the far legs keep the coat colour like the logo.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

STYLE = "rounded"
META = dict(id="outis_cow", name="Outis cow", group="animals_nature", subgroup="animal-mammal",
            tags=["cow", "mascot", "outis", "animal", "mammal", "logo"], kind="creature", template="quadruped",
            plan="hoofed", drawn="side", main="fur", aliases=["outis cow", "cow mascot", "outis mascot"])
REAL_H = 150
K = 5.8
CX, GY = 31.4, 44.0

BODY = (18.6, 24.6, 44.2, 39.0, 6.4)
HEAD = (39.4, 18.2, 49.8, 30.2, 4.4)
MUZZLE = (45.0, 25.0, 53.8, 32.2, 3.2)
NOSTRIL = (51.0, 27.8, 0.72)
EYE = (44.2, 23.0, 1.04)
EAR = (40.2, 20.6, 3.36, 1.36, -25)
EAR_RING = (40.2, 20.6, 4.24, 2.16, -25)
SPOTS = [(26.6, 30.2, 4.0, 3.04, -15), (35.8, 28.2, 2.4, 1.76, 0), (33.0, 35.0, 2.08, 1.44, 0)]
TAIL = ((19.4, 30.2), (14.6, 31.8), (15.8, 37.4), 1.76)
LEGS = {"leg_r": (21.5, 35.0), "leg_l": (27.5, 37.0), "arm_l": (36.0, 37.0), "arm_r": (42.0, 34.0)}
LEG_W = 3.0
OUTLINE = 0.022

SKELETON = {
    "hips": (None, 0), "chest": ("hips", -1), "head": ("chest", 6), "nose": ("head", 7), "eye_r": ("head", 9),
    "ear_r": ("head", 8), "brow_r": ("head", 10), "mouth": ("nose", 8), "tail_1": ("hips", -4), "tail_2": ("tail_1", -5),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"arm_upper_l": -3, "arm_upper_r": -3, "arm_lower_l": -2, "arm_lower_r": -2, "hand_l": -1, "hand_r": -1,
           "tail_1": -10, "tail_2": -11, "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -12,
           "leg_lower_r": -12, "foot_l": -12, "foot_r": -12}
COLOURS = {"fur": "#e8744f", "muzzle": "#f1ac95", "spot": "#fdeee8", "mouth": "#8a3a22", "line": "#a3472a"}
LINE_W = 3


def P(x, y):
    """Logo units -> rig px."""
    return [round((x - CX) * K, 2), round((y - GY) * K, 2)]


def L(v):
    return round(v * K, 2)


def rbox(x0, y0, x1, y1, rad, n=5, sq=()):
    """A rounded box (logo units) as an evenly spaced smooth polygon in rig px; corners in sq stay square."""
    rad = min(rad, (x1 - x0) / 2, (y1 - y0) / 2)
    out = []
    for name, cx, cy, a0 in (("tr", x1 - rad, y0 + rad, -90), ("br", x1 - rad, y1 - rad, 0),
                             ("bl", x0 + rad, y1 - rad, 90), ("tl", x0 + rad, y0 + rad, 180)):
        if name in sq:
            out.append(P(x1 if name in ("tr", "br") else x0, y0 if name in ("tr", "tl") else y1))
            continue
        for i in range(n + 1):
            a = math.radians(a0 + 90.0 * i / n)
            out.append(P(cx + rad * math.cos(a), cy + rad * math.sin(a)))
    return out


def oval(cx, cy, rx, ry, rot=0.0, n=16):
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    return [P(cx + rx * math.cos(2 * math.pi * i / n) * c - ry * math.sin(2 * math.pi * i / n) * s,
              cy + rx * math.cos(2 * math.pi * i / n) * s + ry * math.sin(2 * math.pi * i / n) * c) for i in range(n)]


def bez(p0, p1, p2, t):
    return ((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
            (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1])


def ribbon(cl, w0, w1):
    left, right = [], []
    n = len(cl)
    for i, p in enumerate(cl):
        q0, q1 = cl[max(0, i - 1)], cl[min(n - 1, i + 1)]
        dx, dy = q1[0] - q0[0], q1[1] - q0[1]
        d = math.hypot(dx, dy) or 1.0
        w = (w0 + (w1 - w0) * i / (n - 1)) / 2
        left.append(P(p[0] - dy / d * w, p[1] + dx / d * w))
        right.append(P(p[0] + dy / d * w, p[1] - dx / d * w))
    dx, dy = cl[-1][0] - cl[-2][0], cl[-1][1] - cl[-2][1]
    d = math.hypot(dx, dy) or 1.0
    tip = [P(cl[-1][0] + dx / d * w1 * 0.5, cl[-1][1] + dy / d * w1 * 0.5)]
    return left + tip + right[::-1]


def joints():
    J = {"hips": P(25.0, 31.8), "chest": P(37.5, 31.8), "head": P(42.0, 28.5), "nose": P(46.5, 28.6),
         "eye_r": P(*EYE[:2]), "ear_r": P(42.6, 19.6),
         "brow_r": P(EYE[0], EYE[1] - 2.0), "mouth": P(49.8, 30.6), "tail_1": P(19.6, 30.4), "tail_2": P(15.6, 33.0)}
    for key, (x, top) in LEGS.items():
        kind, s = key.split("_")
        if kind == "arm":
            J[f"arm_upper_{s}"] = P(x, top + 0.8)
            J[f"arm_lower_{s}"] = P(x - 0.1, 39.4)
            J[f"hand_{s}"] = P(x, 41.6)
        else:
            J[f"leg_upper_{s}"] = P(x, top + 0.8)
            J[f"leg_lower_{s}"] = P(x + 0.15, 39.2)
            J[f"foot_{s}"] = P(x - 0.1, 41.6)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, J[pid], parent=parent, std=pid, z=z)


def leg_box(x, y0, y1, bottom=False):
    """A straight block leg piece (logo units): the logo's 3-unit-wide bar, small soft corners."""
    return rbox(x - LEG_W / 2, y0, x + LEG_W / 2, y1, 0.7 if bottom else 0.5, 3)


EYE_FRONT = [(CX - 2.4, 22.0), (CX + 2.4, 22.0)]
MOUTH_SIDE, MOUTH_FRONT = (49.8, 30.6), (CX, 29.5)
BROW_SIDE = (EYE[0] + 0.7, EYE[1] - 1.9)


def _eye(r, kind, x, y, side=1):
    rr = EYE[2]
    if kind == "open":
        r.circle(*P(x, y), L(rr), "$spot", stroke="none")
    elif kind == "wide":
        r.circle(*P(x, y), L(rr * 1.3), "$spot", stroke="none")
    elif kind == "half":
        r.poly([P(x - rr, y)] + [P(x + rr * math.cos(math.pi * i / 6), y + rr * math.sin(math.pi * i / 6))
                                 for i in range(7)], "$spot", smooth=True, stroke="none")
    elif kind in ("angry", "sad"):
        dy = rr * 0.55 * (side if kind == "angry" else -side)
        pts = [P(x - rr, y - dy)] + [P(x + rr * math.cos(math.pi * i / 6), y + rr * math.sin(math.pi * i / 6))
                                     for i in range(7)]
        pts[-1] = P(x - rr * 1.0, y - dy)
        pts.insert(1, P(x + rr, y + dy))
        r.poly(pts, "$spot", smooth=True, stroke="none")
    elif kind == "happy":
        r.line([P(x - 1.1, y + 0.4), P(x, y - 0.5), P(x + 1.1, y + 0.4)], "$spot", L(0.55))
    else:
        r.line([P(x - 1.1, y), P(x, y + 0.5), P(x + 1.1, y)], "$spot", L(0.55))


def _brow(r, kind, x, y, side=1):
    tilt = {"raised": (0.0, -0.5), "frown": (0.5 * side, 0.4), "sad": (-0.5 * side, 0.2)}[kind]
    r.line([P(x - 1.2, y - tilt[0] + tilt[1]), P(x + 1.2, y + tilt[0] + tilt[1])], "$spot", L(0.5))


def _mouth(r, kind, x, y):
    if kind in ("smile", "frown", "mbp", "fv"):
        d = {"smile": 0.8, "frown": -0.7, "mbp": 0.0, "fv": 0.15}[kind]
        w = 1.6 if kind in ("smile", "frown") else 1.0
        r.line([P(x - w, y - d * 0.5), P(x, y + d * 0.5), P(x + w, y - d * 0.5)], "$mouth", L(0.45))
        return
    rx, ry = {"grin": (1.7, 0.75), "open": (1.1, 0.85), "a": (1.1, 0.85), "o": (0.7, 0.7),
              "e": (1.3, 0.45), "u": (0.45, 0.45), "wq": (0.45, 0.45), "l": (0.8, 0.5), "etc": (0.8, 0.45)}[kind]
    if kind == "grin":
        r.poly([P(x - rx, y - 0.3)] + [P(x + rx * math.cos(math.pi * i / 6), y - 0.3 + ry * 2 * math.sin(math.pi * i / 6))
                                       for i in range(7)], "$mouth", smooth=True, stroke="none")
    else:
        r.ellipse(*P(x, y), L(rx), L(ry), "$mouth", stroke="none")


EYE_KINDS = ("closed", "half", "happy", "wide", "angry", "sad")
BROW_KINDS = ("raised", "frown", "sad")
MOUTH_KINDS = ("smile", "grin", "frown", "open", "o", "a", "e", "u", "mbp", "fv", "l", "wq", "etc")


def face_parts(r, J):
    part(r, J, "eye_r")
    _eye(r, "open", *EYE[:2])
    r.draw("front")
    for i, (x, y) in enumerate(EYE_FRONT):
        _eye(r, "open", x, y, side=-1 if i else 1)
    for k in EYE_KINDS:
        r.draw(k)
        _eye(r, k, *EYE[:2])
        r.draw(f"{k}@front")
        for i, (x, y) in enumerate(EYE_FRONT):
            _eye(r, k, x, y, side=-1 if i else 1)
    r.draw()
    part(r, J, "brow_r")
    r.draw("front").draw()
    for k in BROW_KINDS:
        r.draw(k)
        _brow(r, k, *BROW_SIDE)
        r.draw(f"{k}@front")
        for i, (x, y) in enumerate(EYE_FRONT):
            _brow(r, k, x, y - 2.0, side=-1 if i else 1)
    r.draw()
    part(r, J, "mouth")
    r.draw("front").draw()
    for k in MOUTH_KINDS:
        r.draw(k)
        _mouth(r, k, *MOUTH_SIDE)
        r.draw(f"{k}@front")
        _mouth(r, k, *MOUTH_FRONT)
    r.draw()


FW = 15.0
F_TOP = 26.6


def build() -> Rig:
    J = joints()
    r = Rig("Outis cow", "quadruped", line={"colour": "$line", "width": LINE_W}, colours=dict(COLOURS))
    r.asset(style=STYLE, size_cm={"h": REAL_H, "w": 0, "d": 0}, **META)
    x0, y0, x1, y1, rad = BODY

    part(r, J, "hips").poly(rbox(x0, y0, x1, y1, rad), "$fur", smooth=True)
    for sx, sy, rx, ry, rot in SPOTS:
        r.ellipse(*P(sx, sy), L(rx), L(ry), "$spot", rotate=rot, stroke="none")
    r.draw("front").draw()
    part(r, J, "chest")
    r.draw("front").poly(rbox(CX - FW / 2, F_TOP, CX + FW / 2, y1 + 0.6, 4.6), "$fur", smooth=True)
    r.ellipse(*P(CX + 2.6, 35.0), L(2.0), L(1.4), "$spot", stroke="none")
    r.draw()

    hx0, hy0, hx1, hy1, hr = HEAD
    part(r, J, "head").poly(rbox(hx0, hy0, hx1, hy1, hr), "$fur", smooth=True)
    fh = (CX - 5.4, 17.6, CX + 5.4, 29.6, 4.0)
    r.draw("front").poly(rbox(*fh), "$fur", smooth=True).draw()

    mx0, my0, mx1, my1, mr = MUZZLE
    part(r, J, "nose").poly(rbox(mx0, my0, mx1, my1, mr), "$muzzle", smooth=True)
    r.circle(*P(*NOSTRIL[:2]), L(NOSTRIL[2]), "$spot", stroke="none")
    r.draw("front").poly(rbox(CX - 4.6, 24.8, CX + 4.6, 31.4, 2.8), "$muzzle", smooth=True)
    for s in (-1, 1):
        r.circle(*P(CX + s * 2.1, 27.9), L(0.72), "$spot", stroke="none")
    r.draw()

    face_parts(r, J)

    part(r, J, "ear_r").poly(oval(*EAR_RING), "$spot", smooth=True)
    r.poly(oval(*EAR), "$fur", smooth=True, stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.poly(oval(CX + s * 7.0, 19.6, 3.7, 2.0, -s * 18), "$spot", smooth=True)
        r.poly(oval(CX + s * 7.0, 19.6, 2.9, 1.25, -s * 18), "$fur", smooth=True, stroke="none")
    r.draw()

    p0, p1, p2, tw = TAIL
    cl = [bez(p0, p1, p2, i / 12) for i in range(13)]
    part(r, J, "tail_1").poly(ribbon([(p0[0] + 0.8, p0[1] - 0.1)] + cl[1:8], tw * 1.05, tw * 0.9), "$fur",
                              smooth=True)
    r.draw("front").draw()
    part(r, J, "tail_2").poly(ribbon(cl[6:], tw * 0.92, tw * 0.62), "$fur", smooth=True)
    r.draw("front").draw()

    for key, (x, top) in LEGS.items():
        kind, s = key.split("_")
        fx = CX + (-1 if s == "r" else 1) * FW * 0.27
        if kind == "arm":
            names = (f"arm_upper_{s}", f"arm_lower_{s}", f"hand_{s}")
        else:
            names = (f"leg_upper_{s}", f"leg_lower_{s}", f"foot_{s}")
        ys = (top, 39.4 - 0.9, 41.6 - 0.9, GY)
        for i, pid in enumerate(names):
            part(r, J, pid).poly(leg_box(x, ys[i], ys[i + 1] + (0.9 if i < 2 else 0), bottom=i == 2), "$fur",
                                 smooth=True)
            r.draw("front")
            if kind == "arm":
                r.poly(leg_box(fx, (37.0 if i == 0 else ys[i]), ys[i + 1] + (0.9 if i < 2 else 0), bottom=i == 2),
                       "$fur", smooth=True)
            r.draw()

    r.render(outline_weight=OUTLINE)
    r.data["merge_outline"] = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
    r.data["description"] = ("The Outis cow (the app logo's mascot, rounded style only): coral cow with three light "
                             "spots, a light square muzzle, one ringed ear, a light eye dot and a curled tail on four "
                             "block legs; side view facing right, front view; walks, hops, blinks, takes a face.")
    import _standard
    _standard.fill(r.data)
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_Z[p["id"]]} if p["id"] in FRONT_Z else {})}
    for pid, (fx, fy) in (("mouth", MOUTH_FRONT), ("eye_r", (CX, EYE_FRONT[0][1])), ("brow_r", (CX, EYE_FRONT[0][1] - 2.0))):
        jx, jy = P(fx, fy)
        pose.setdefault(pid, {"swap": "front"}).update(joint_x=jx, joint_y=jy)
    r.view("front", pose)
    return r


def sized() -> dict:
    """The rig with size_cm w / d from its own drawn boxes (real height REAL_H)."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as R
    raw = build().data
    rig, _e = R.validate_rig(raw)
    x0, y0, x1, y1 = R.bounds(rig)
    fx0, fy0, fx1, fy1 = R.bounds(AS.prepare(rig, {"view": "front"}, "view")[0])
    raw["asset"]["size_cm"] = {"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0)),
                               "d": round(REAL_H * (fx1 - fx0) / (fy1 - fy0))}
    return raw


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c", "outis"),
                    help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the pack when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    raw = sized()
    sheet, found = SH.check_sheet(raw)
    sheet.save(os.path.join(a.out, f"outis_cow-{STYLE}-sheet{a.tag}.png"))
    if a.save and not found:
        print("saved", AS.save_item(raw))
    print(STYLE, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
