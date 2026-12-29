#!/usr/bin/env python3
""""alien" in every style (rounded, simple, professional): a small, friendly visitor on the shared person skeleton.

The body (joints, arms, legs, views) is ``_person_base.py`` at this item's own proportions; drawn here per style:
the head (a wide cranium over a small chin, no hair, nose or ears), the big slanted almond eyes, two antennae
with ball tips hanging off the ear joints (``ear_r`` near, ``ear_l`` far: every ear motion moves them), and the sleeveless
suit with a round badge. Bare green arms, shins and feet.

    python scripts/dev/assets/items/alien.py --out <folder>             # every style: check sheets (no save)
    python scripts/dev/assets/items/alien.py --style simple --save      # check, and save when clear

States: plain, droop (antennae hang to the sides), perked (antennae straight up). Variants: colour green (as
drawn), grey, blue. Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0).
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
from outis_anim import crescent, even, fillet, shade_split  # noqa: E402

META = dict(id="alien", name="alien", emoji="1F47D", group="smileys_emotion", subgroup="face-costume",
            kind="character", template="biped", plan="upright", drawn="side", main="skin", tier=3, age="child",
            size_cm=120, tags=["alien", "extraterrestrial", "space", "ufo", "martian", "visitor", "character",
                               "science fiction"], aliases=["extraterrestrial", "martian", "et"])

# leg / torso / arm / head / width factors on the adult body of each style (the same joints)
BODY = {"size_cm": 120,
        "rounded": dict(leg=0.72, torso=0.7, arm=0.92, head=1.0, neck=0.7, limbw=0.86, bodyw=0.82, spread=6),
        "simple": dict(leg=0.72, torso=0.74, arm=0.8, head=0.98, neck=0.8, limbw=0.8, bodyw=0.7),
        "professional": dict(leg=0.66, torso=0.64, arm=0.76, head=1.12, neck=0.9, limbw=0.76, bodyw=0.62)}

COLOURS = {
    "rounded": {"skin": "#5cc46a", "shirt": "#9b6bff", "trousers": "#9b6bff", "badge": "#ffd23f", "eye": "#1f2430",
                "line": "#1c4a26"},
    "simple": {"skin": "#5cc46a", "shirt": "#9b6bff", "trousers": "#9b6bff", "badge": "#ffd23f", "eye": "#1f2430",
               "line": "#2f7040"},
    "professional": {"skin": "#6fae6a", "shirt": "#7b5ea8", "trousers": "#7b5ea8", "badge": "#e2b843",
                     "eye": "#20242c", "line": "#2c4a2e"},
}
COATS = {"grey": {"rounded": ("#a9b2bd", "#2c3f5a"), "simple": ("#a9b2bd", "#525c6a"),
                  "professional": ("#a3a8ae", "#3a4049")},
         "blue": {"rounded": ("#4fa3f7", "#143a68"), "simple": ("#4fa3f7", "#285f96"),
                  "professional": ("#5b94c8", "#223f5c")}}

# head half width / height against the base head, chin narrowness, how far the chin sits forward (side)
HEAD = {"rounded": dict(wx=1.08, chin=0.4, fwd=0.1), "simple": dict(wx=1.06, chin=0.5, fwd=0.14),
        "professional": dict(wx=1.0, chin=0.52, fwd=0.16)}
# eye half length / half width (of the head's half height), tilt of the outer corner upwards (degrees)
EYE = {"rounded": (0.34, 0.23, 32), "simple": (0.33, 0.2, 32), "professional": (0.33, 0.17, 30)}
# antenna: length / lean (of the head's half height), stalk and ball radius
ANT = {"rounded": (0.42, 0.24, 2.8, 6.4), "simple": (0.46, 0.26, 2.2, 5.2), "professional": (0.5, 0.26, 1.2, 3.1)}


def head_points(style, v, H, n):
    """The head's outline: a wide round cranium narrowing to a small chin; the side view's chin sits forward."""
    cx, cy, rx, ry = H
    K = HEAD[style]
    fwd = {"side": K["fwd"], "front": 0.0, "three_quarter": K["fwd"] * 0.45}[v]
    out = []
    for i in range(n):
        a = math.radians(-90 + 360.0 * (i + 0.5) / n)
        s = math.sin(a)
        low = max(0.0, s + 0.1) / 1.1
        x = rx * math.cos(a) * (1 - K["chin"] * low ** 1.3) + rx * fwd * (s if s > 0 else s * 0.6)
        out.append([round(cx + x, 2), round(cy + ry * s, 2)])
    return out


def draw_head(r, style, heads):
    r.on("head")
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        cx, cy, rx, ry = heads[v]
        if style == "simple":
            pts = fillet(head_points(style, v, heads[v], 12), 2)
            r.poly(pts, "$skin")
            _lit, dark = shade_split(pts, (cx - rx * 0.1, cy + ry * 1.1), (cx + rx * 1.1, cy + ry * 0.05), least=5)
            if dark:
                r.poly(dark, "$skin.shade", stroke="none")
            continue
        r.poly(even(head_points(style, v, heads[v], 48), 3.0 if style == "rounded" else 1.6), "$skin", smooth=True)
        if style == "professional":
            r.poly(crescent(cx, cy - ry * 0.06, rx * 0.9, ry * 0.9, -20, 48, rx * 0.16), "$skin.shade", smooth=True,
                   stroke="none")
            r.ellipse(cx - rx * 0.42, cy - ry * 0.62, rx * 0.26, ry * 0.09, "$skin.light", rotate=-32, stroke="none")
    r.draw()


def eye_spots(style, v, H):
    """[(x, y, half length, half width, tilt)] of the eyes in a view (tilt: the outer corner up)."""
    cx, cy, rx, ry = H
    a, b, t = EYE[style]
    a, b = a * ry, b * ry
    y = cy + ry * 0.12
    if v == "front":
        return [(cx - rx * 0.44, y, a, b, t), (cx + rx * 0.44, y, a, b, -t)]
    if v == "side":
        return [(cx + rx * 0.5, y, a * 0.92, b * 0.86, t)]
    return [(cx - rx * 0.12, y, a, b, t), (cx + rx * 0.66, y, a * 0.8, b * 0.8, -t)]


def almond(x, y, a, b, tilt, n=24):
    """A pointed oval (professional's eye)."""
    c, s = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    out = []
    for i in range(n):
        q = 2 * math.pi * i / n
        px, py = a * math.cos(q), b * math.copysign(abs(math.sin(q)) ** 1.25, math.sin(q))
        out.append([round(x + px * c - py * s, 2), round(y + px * s + py * c, 2)])
    return out


def draw_eyes(r, style, heads):
    r.on("eye_r")
    lw = {"rounded": 2.8, "simple": 2.4, "professional": 1.4}[style]
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        for x, y, a, b, t in eye_spots(style, v, heads[v]):
            if style == "professional":
                r.poly(almond(x, y, a, b, t), "$eye", smooth=True, stroke="none")
            else:
                r.ellipse(x, y, a, b, "$eye", rotate=t, stroke="none")
            if style != "simple":
                r.circle(x + a * 0.12, y - b * 0.55, max(b * 0.3, 2.5 if style == "rounded" else 1.2), "#ffffff",
                         stroke="none")
        PB.into(r, "closed", v)
        for x, y, a, _b, t in eye_spots(style, v, heads[v]):
            k = math.sin(math.radians(t)) * 0.5
            w = a * 0.8
            r.line([[x - w, y - w * k], [x, y + w * 0.32], [x + w, y + w * k]], "$eye", lw)
    r.draw()


def draw_mouth(r, style, heads):
    r.on("mouth")
    lw = {"rounded": 2.4, "simple": 2.4, "professional": 1.4}[style]
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        cx, cy, rx, ry = heads[v]
        x = cx + rx * {"side": 0.36, "front": 0.0, "three_quarter": 0.26}[v]
        w = rx * (0.16 if v != "front" else 0.18)
        y = cy + ry * 0.66
        r.line([[x - w, y - w * 0.3], [x, y + w * 0.32], [x + w, y - w * 0.3]], "$line", lw)
    r.draw()


def antenna_base(style, v, s, H):
    """(base inside the head top, lean direction) of one antenna."""
    cx, cy, rx, ry = H
    if v == "front":
        d = PB.fsign(v, s)
        return cx + d * rx * 0.36, cy - ry * 0.8, d
    near = {"side": (0.12, 1.0), "three_quarter": (0.42, 1.0)}[v]
    far = {"side": (-0.32, -0.55), "three_quarter": (-0.34, -0.9)}[v]
    fx, d = near if s == "r" else far
    return cx + rx * fx, cy - ry * 0.82, d


def draw_antennae(r, style, heads):
    """ear_<s> = the drawing-less pivot on the head; antenna_<s> (stalk) and tip_<s> (ball) hang off it."""
    ln, lean, sr, br = ANT[style]
    joints = {}
    for s, z in (("l", 5.4), ("r", 5.6)):
        spots = {}
        for v in PB.ALL_VIEWS:
            _cx, _cy, _rx, ry = heads[v]
            bx, by, d = antenna_base(style, v, s, heads[v])
            spots[v] = ((round(bx, 2), round(by, 2)),
                        (round(bx + d * lean * ry, 2), round(by - (0.2 + ln) * ry, 2)))
        base, tip = spots["side"]
        r.part(f"ear_{s}", list(base), parent="head", std=f"ear_{s}", z=z)
        r.part(f"antenna_{s}", list(base), parent=f"ear_{s}", z=z)
        for v, (a, b) in spots.items():
            PB.into(r, "", v)
            tone = ".shade" if s == "l" and v != "front" else ""
            r.capsule(list(a), list(b), sr * 1.25, sr, f"$skin{tone}")
        r.draw()
        r.part(f"tip_{s}", list(tip), parent=f"antenna_{s}", z=z + 0.1)
        for v, (_a, (x, y)) in spots.items():
            PB.into(r, "", v)
            tone = ".shade" if s == "l" and v != "front" else ""
            if style == "simple":
                r.poly(fillet([[x + br * 1.06 * math.cos(math.radians(q)), y + br * 1.06 * math.sin(math.radians(q))]
                               for q in range(22, 382, 45)], 1), f"$badge{tone}")
            else:
                r.circle(x, y, br, f"$badge{tone}")
        r.draw()
        for v, (a, b) in spots.items():
            joints[(f"ear_{s}", v)] = joints[(f"antenna_{s}", v)] = a
            joints[(f"tip_{s}", v)] = b
    return joints


def badge(ctx):
    """The round badge on the chest."""
    x0, x1, top, waist, _hem = ctx.torso
    w, h = x1 - x0, waist - top
    rad = max(w * 0.15, 3.0) if ctx.style != "professional" else w * 0.13
    x = {"side": x1 - w * 0.3, "front": (x0 + x1) / 2, "three_quarter": (x0 + x1) / 2 + w * 0.12}[ctx.view]
    y = top + h * (0.42 if ctx.style != "rounded" else 0.55)
    if ctx.style == "simple":
        ctx.r.poly([[x + rad * math.cos(math.radians(a)), y + rad * math.sin(math.radians(a))]
                    for a in range(22, 382, 45)], "$badge", stroke="none")
    else:
        ctx.r.circle(x, y, rad, "$badge", stroke="none")


def seat(r, style, P):
    """simple / professional: the suit's rounded seat, so the torso runs into the thighs with no hem step."""
    r.on("hips")
    H = P["Hy"]
    for v in PB.ALL_VIEWS:
        PB.into(r, "", v)
        spine = next(p for p in r.data["parts"] if p["id"] == "spine")
        sh = (spine if v == "side" else spine["swaps"][v])["shapes"][0]["points"]
        low = [x for x, y in sh if y > H - 2]
        x0, x1 = min(low), max(low)
        c, w = (x0 + x1) / 2, x1 - x0
        pts = [[x0, H - 6], [x1, H - 6], [x1, H + 5], [c + w * 0.36, H + 15], [c - w * 0.36, H + 15], [x0, H + 5]]
        r.poly(fillet(pts, 2 if style == "simple" else 4), "$trousers")
    r.draw()


def refill(part, old, new):
    for d in [part] + list((part.get("swaps") or {}).values()):
        for sh in d["shapes"]:
            if isinstance(sh.get("fill"), str) and sh["fill"].split(".")[0] == old:
                sh["fill"] = new + sh["fill"][len(old):]


def build(style: str):
    import _faces
    PB.PRESETS["alien"] = BODY
    P = PB.scaled(style, "alien")
    outfit = PB.Outfit(top="shirt", sleeves="none", bottom="shorts", details=badge, collar=False)
    r = PB.build_rounded(P, outfit, "bald") if style == "rounded" else PB.build_crisp(style, P, outfit, "bald")
    cy, half = -P["top"] + P["hd"] / 2, P["hd"] / 2
    rx = half * HEAD[style]["wx"]
    mid = {"side": 3.0 if style == "rounded" else 2.0, "front": 0.0, "three_quarter": 2.0}
    heads = {v: (mid[v], cy, rx * (1.0 if v != "side" else 0.98), half) for v in PB.ALL_VIEWS}

    parts = r.data["parts"]
    parts[:] = [p for p in parts if p["id"] not in ("hair", "jaw", "mouth")]
    for v in r.data["views"].values():
        for pid in ("hair", "jaw", "mouth"):
            v.pop(pid, None)
    for p in parts:
        if p["id"] in ("head", "eye_r") or (p["id"] == "hips" and style != "rounded"):
            p["shapes"], p["swaps"] = [], {}
        if p["id"].startswith("foot"):
            refill(p, "$shoe", "$skin")
        p["swaps"] = {k: d for k, d in (p.get("swaps") or {}).items() if k.split("@")[0] not in ("man", "woman")}
    if style != "rounded":
        seat(r, style, P)
    draw_head(r, style, heads)
    draw_eyes(r, style, heads)
    side = eye_spots(style, "side", heads["side"])[0]
    r.on("eye_r")._cur["joint"] = [round(side[0], 2), round(side[1], 2)]
    hx, hy, hrx, hry = heads["side"]
    r.part("mouth", [round(hx + hrx * 0.36, 2), round(hy + hry * 0.66, 2)], parent="head", std="mouth", z=10)
    draw_mouth(r, style, heads)
    at = draw_antennae(r, style, heads)
    for v in PB.VIEWS:
        pose = r.data["views"][v]
        for (pid, w), (jx, jy) in at.items():
            if w == v:
                pose[pid] = {**({} if pid.startswith("ear") else {"swap": v}), "joint_x": jx, "joint_y": jy}
        pose["head"] = {**(pose.get("head") or {}), "swap": v}
        pose["eye_r"] = {**(pose.get("eye_r") or {}), "swap": v}
        pose["mouth"] = {"swap": v}

    r.data["colours"] = dict(COLOURS[style])
    r.data["name"] = "Alien"
    r.asset(style=style, **META)
    r.data["merge_outline"] = ["arm_upper_r", "arm_upper_l", "leg_upper_r", "leg_upper_l"]
    r.state("plain", {"ear_r": 0, "ear_l": 0})
    r.state("droop", {"ear_r": 76, "ear_l": -76})
    r.state("droop@front", {"ear_r": -76, "ear_l": 76})
    r.state("perked", {"ear_r": -20, "ear_l": 12})
    r.state("perked@front", {"ear_r": 20, "ear_l": -20})
    r.variant("colour", "green", colours={})
    for name, by_style in COATS.items():
        skin, line = by_style[style]
        r.variant("colour", name, colours={"skin": skin, "line": line})
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} little alien, side view facing right; three-quarter and front views: green "
                             "skin, a big head narrowing to a small chin, large slanted dark eyes, two antennae with "
                             "yellow ball tips (parts ear_r / ear_l), a sleeveless purple suit with a yellow badge. "
                             "States plain, droop (antennae hang), perked (antennae up); variant colour green / grey "
                             "/ blue.")
    return _faces.add(r, style)


if __name__ == "__main__":
    sys.exit(PB.main(build, META, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots", "night",
                                                            "I2", "alien")))
