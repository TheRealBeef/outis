#!/usr/bin/env python3
"""The "rounded" drawings of the pilot items: the first pilot's chunky picture-book assets, kept as drawn and
ported to the current format (neck + hands, absolute states, open / down wings, three_quarter views, item
hue families). Rounded builds its own bodies here (blobs, pills, big heads); only the skeleton names and the
metadata (each item builder's META) are shared with the other styles. Each item builder's build("rounded")
calls build(<item>) here; rabbit draws its rounded body in items/rabbit.py (the worked example); laptop /
chair keep theirs in their builders.

Rig coords face right, y down, ground at y 0, _r = near side (z > 0), _l = far side (z < 0, "$slot.shade").
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE, os.path.dirname(HERE)]

from outis_anim import Rig  # noqa: E402

STYLE = "rounded"
WHITE = "#ffffff"


def meta(r: Rig, **kw) -> Rig:
    """Placeholder metadata while drawing; build() replaces it with the item builder's shared META."""
    kw.setdefault("drawn", "side")
    r.asset(style=STYLE, tier=1, **kw)
    return r


def closed_eye(r: Rig, x: float, y: float, rx: float) -> Rig:
    """Closed eye (blink): a short downward arc in the eye colour where the open eye sits."""
    return r.line([[x - rx * 1.15, y - 0.5], [x, y + rx * 0.75], [x + rx * 1.15, y - 0.5]], "$eye", max(2.8, rx * 0.65))


def _shift_d(d: str, dx: float, dy: float) -> str:
    import re
    out, n = [], 0
    for tok in re.findall(r"[A-Za-z]|-?\d+(?:\.\d+)?", d):
        if tok.isalpha():
            out.append(tok)
            n = 0
            continue
        v = float(tok) + (dx if n % 2 == 0 else dy)
        out.append(f"{v:g}")
        n += 1
    return " ".join(out)


def shift(r: Rig, dy: float, dx: float = 0.0) -> Rig:
    """Move every part drawn so far (joints and every drawing) by (dx, dy): raise a body to lengthen the legs."""
    def mv(sh):
        for a, b in (("cx", "cy"), ("x", "y")):
            if a in sh:
                sh[a] += dx
                sh[b] += dy
        for k in ("a", "b"):
            if k in sh:
                sh[k] = [sh[k][0] + dx, sh[k][1] + dy]
        if "points" in sh:
            sh["points"] = [[x + dx, y + dy] for x, y in sh["points"]]
        if "d" in sh:
            sh["d"] = _shift_d(sh["d"], dx, dy)
    for p in r.data["parts"]:
        p["joint"] = [p["joint"][0] + dx, p["joint"][1] + dy]
        for sh in p.get("shapes") or []:
            mv(sh)
        for dr in (p.get("swaps") or {}).values():
            for sh in dr.get("shapes") or []:
                mv(sh)
    return r


def eye(r: Rig, x: float, y: float, rx: float, ry: float) -> Rig:
    """Dot eye: solid dark oval, one white catchlight up and towards the facing side (stroke none: no rim)."""
    return r.ellipse(x, y, rx, ry, "$eye", stroke="none").circle(x + rx * 0.35, y - ry * 0.4, max(2.5, rx * 0.45),
                                                                 WHITE, stroke="none")


def rpoly(r: Rig, pts, fill: str, rad: float = 4, **kw) -> Rig:
    """A polygon with rounded corners (path, quadratic curves at each corner, ``rad`` px back from it)."""
    import math
    n, out = len(pts), []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(rad, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        out.append(f"{'M' if not i else 'L'} {a[0]:.1f} {a[1]:.1f} Q {p1[0]:g} {p1[1]:g} {b[0]:.1f} {b[1]:.1f}")
    return r.path(" ".join(out) + " Z", fill, **kw)


def views(r: Rig, name: str, z: dict, extra: dict | None = None) -> Rig:
    """Every part with a ``name`` drawing swaps to it (z from ``z`` where given; ``extra`` = more view keys per
    part: joint_x where the view draws the pivot, rotate to cancel the idle arm spread)."""
    pose = {}
    for p in r.data["parts"]:
        if name in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": name, **({"z": z[p["id"]]} if p["id"] in z else {}),
                             **((extra or {}).get(p["id"]) or {})}
    return r.view(name, pose)


QUAD_FRONT_Z = {"leg_upper_l": 1, "leg_upper_r": 1, "leg_lower_l": 1, "leg_lower_r": 1, "foot_l": 3, "foot_r": 3,
                "arm_upper_l": 20, "arm_upper_r": 20, "arm_lower_l": 21, "arm_lower_r": 21, "hand_l": 22,
                "hand_r": 22, "ear_l": 3, "ear_r": 8, "tail_1": -10, "tail_2": -11, "tail_3": -12}


def quad_legs(r: Rig, *, fx: float, hx: float, top_f: float, top_h: float, X: float, limb: float, low: str,
              paw: str, knee: float = -12, thigh: tuple = (17, 15), front_sep: float = 8, hind_sep: float = 22) -> None:
    """Four short, thick stub legs (rounded ends on each joint), far side shaded and set back; front-view drawings."""
    for s, dx, z in (("l", 7, -20), ("r", 0, 20)):
        far = s == "l"
        fill = "$fur.shade" if far else "$fur"
        lo = (low + ".shade") if far else low
        pw = (paw + ".shade") if far else paw
        x = fx + dx
        xf = X + (front_sep if far else -front_sep)
        r.part(f"arm_upper_{s}", [x, top_f], parent="chest", std=f"arm_upper_{s}", z=z)
        r.capsule([x, top_f], [x + 1, knee], limb + 0.8, limb, fill)
        r.draw("front").capsule([xf, top_f], [xf, knee], limb, limb - 0.3, "$fur").draw()
        r.part(f"arm_lower_{s}", [x + 1, knee], parent=f"arm_upper_{s}", std=f"arm_lower_{s}", z=z + 1)
        r.capsule([x + 1, knee], [x + 1, -5], limb, limb - 0.5, lo)
        r.draw("front").capsule([xf, knee], [xf, -5], limb - 0.3, limb - 0.8, low).draw()
        r.part(f"hand_{s}", [x + 1, -5], parent=f"arm_lower_{s}", std=f"hand_{s}", z=z + 2)
        r.ellipse(x + 5, -5, limb + 2, 5, pw)
        r.draw("front").ellipse(xf, -5, limb + 1, 5, paw).draw()
        h = hx + dx * 0.6
        hf = X + (hind_sep if far else -hind_sep)
        r.part(f"leg_upper_{s}", [h, top_h], parent="hips", std=f"leg_upper_{s}", z=z)
        r.ellipse(h - 2, top_h + 10, thigh[0], thigh[1], fill, rotate=-15)
        r.draw("front").ellipse(hf, top_h + 12, 10, 14, "$fur").draw()
        r.part(f"leg_lower_{s}", [h - 6, knee], parent=f"leg_upper_{s}", std=f"leg_lower_{s}", z=z + 1)
        r.capsule([h - 6, knee], [h - 6, -5], limb, limb - 0.5, lo)
        r.draw("front").draw()
        r.part(f"foot_{s}", [h - 6, -5], parent=f"leg_lower_{s}", std=f"foot_{s}", z=z + 2)
        r.ellipse(h - 2, -5, limb + 2, 5, pw)
        r.draw("front").ellipse(hf + (2 if far else -2), -5, limb + 1, 5, paw).draw()


# ── animals ───────────────────────────────────────────────────────────────

def fox() -> Rig:
    """Body raised 8 px over the pilot so the legs are long enough for the stride to show."""
    r = Rig("Fox", "quadruped", line={"colour": "$line", "width": 3},
            colours={"fur": "#ff7a2e", "belly": "#fff3dc", "sock": "#5a3020", "inner": "#5a3020", "nose": "#2b2118",
                     "eye": "#2b2118", "line": "#5a2410"})
    meta(r, id="fox", name="fox", emoji="1F98A", group="animals_nature", subgroup="animal-mammal", kind="creature",
         template="quadruped", size_cm=45, main="fur", tags=["fox", "animal", "mammal", "wild"])
    X = 6
    r.part("hips", [-14, -44], std="hips", z=0).ellipse(-16, -44, 28, 20, "$fur")
    r.draw("front").ellipse(X, -42, 26, 24, "$fur").draw()
    r.part("chest", [12, -48], parent="hips", std="chest", z=2).ellipse(12, -48, 22, 21, "$fur")
    r.ellipse(24, -42, 10, 13, "$belly", rotate=-15)
    r.draw("front").ellipse(X, -48, 21, 20, "$fur").ellipse(X, -42, 12, 14, "$belly").draw()
    r.part("head", [24, -64], parent="chest", std="head", z=6).ellipse(32, -86, 28, 24, "$fur")
    r.path("M 48 -98 Q 66 -90 80 -80 Q 72 -70 50 -70 Z", "$fur")
    cheek = "M 6 -84 Q 10 -64 30 -62 Q 58 -62 79 -77 Q 62 -76 48 -80 Q 30 -82 20 -90 Q 10 -90 6 -84 Z"
    r.path(cheek, "$fur").ellipse(78, -79, 5.5, 4.5, "$fur")
    r.path(cheek, "$belly", stroke="none")
    r.ellipse(78, -79, 5.5, 4.5, "$nose", stroke="none")
    r.draw("front").ellipse(X, -86, 29, 24, "$fur")
    r.path(f"M {X - 28} -84 Q {X - 16} -62 {X} -64 Q {X + 16} -62 {X + 28} -84 Q {X + 14} -74 {X} -76 "
           f"Q {X - 14} -74 {X - 28} -84 Z", "$belly")
    r.ellipse(X, -72, 10, 8, "$belly").ellipse(X, -75, 5.5, 4.5, "$nose", stroke="none").draw()
    r.part("eye_r", [48, -92], parent="head", std="eye_r", z=9)
    eye(r, 48, -92, 4.6, 6)
    r.draw("front")
    for ex in (X - 12, X + 12):
        eye(r, ex, -90, 4.6, 6)
    r.draw("closed")
    closed_eye(r, 48, -92, 4.6)
    r.draw("closed@front")
    for ex in (X - 12, X + 12):
        closed_eye(r, ex, -90, 4.6)
    r.draw()
    r.part("ear_l", [20, -104], parent="head", std="ear_l", z=3)
    r.path("M 6 -102 Q 10 -130 18 -140 Q 32 -126 34 -104 Z", "$fur.shade")
    r.draw("front").path(f"M {X + 6} -102 Q {X + 14} -130 {X + 26} -138 Q {X + 32} -118 {X + 28} -94 Z", "$fur")
    r.path(f"M {X + 12} -102 Q {X + 17} -122 {X + 24} -128 Q {X + 27} -114 {X + 25} -100 Z", "$inner").draw()
    r.part("ear_r", [32, -106], parent="head", std="ear_r", z=8)
    r.path("M 18 -104 Q 24 -134 34 -144 Q 46 -128 46 -102 Z", "$fur")
    r.path("M 25 -106 Q 29 -126 34 -132 Q 40 -120 40 -106 Z", "$inner")
    r.draw("front").path(f"M {X - 6} -102 Q {X - 14} -130 {X - 26} -138 Q {X - 32} -118 {X - 28} -94 Z", "$fur")
    r.path(f"M {X - 12} -102 Q {X - 17} -122 {X - 24} -128 Q {X - 27} -114 {X - 25} -100 Z", "$inner").draw()
    r.part("tail_1", [-38, -50], parent="hips", std="tail_1", z=-4).capsule([-38, -50], [-58, -62], 10, 15, "$fur")
    r.draw("front").capsule([X + 22, -30], [X + 38, -52], 10, 14, "$fur").draw()
    r.part("tail_2", [-58, -62], parent="tail_1", std="tail_2", z=-5).capsule([-58, -62], [-82, -66], 15, 16, "$fur")
    r.draw("front").circle(X + 40, -60, 12, "$belly").draw()
    r.part("tail_3", [-82, -66], parent="tail_2", std="tail_3", z=-3).capsule([-82, -66], [-100, -64], 15, 7, "$belly")
    r.draw("front").draw()
    shift(r, -8)
    quad_legs(r, fx=16, hx=-24, top_f=-44, top_h=-54, X=X, limb=6.5, low="$fur", paw="$sock", knee=-24,
              thigh=(16, 14))
    r.data["merge_outline"] = ["leg_upper_r"]
    r.data["description"] = "Simple (childish) fox, side view facing right; front view; trots; blinks."
    return views(r, "front", QUAD_FRONT_Z)


def dog(name: str = "Dog") -> Rig:
    """Golden dog: round head, rounded cream muzzle, big floppy brown ears, wagging upright tail. ``name``: the rig
    name (a dog breed or role item built on this body)."""
    r = Rig(name, "quadruped", line={"colour": "$line", "width": 3},
            colours={"fur": "#f0b040", "belly": "#fff3dc", "ear": "#a8622c", "nose": "#2b2118",
                     "eye": "#2b2118", "tongue": "#ff8fa3", "line": "#5a3410"})
    meta(r, id="dog", name="dog", emoji="1F415", group="animals_nature", subgroup="animal-mammal", kind="creature",
         template="quadruped", size_cm=55, main="fur", tags=["dog", "animal", "mammal", "pet"], aliases=["puppy"])
    X = 6
    r.part("hips", [-14, -40], std="hips", z=0).ellipse(-16, -40, 28, 21, "$fur")
    r.draw("front").ellipse(X, -40, 23, 21, "$fur").draw()
    r.part("chest", [12, -44], parent="hips", std="chest", z=2).ellipse(12, -44, 24, 23, "$fur")
    r.ellipse(26, -38, 10, 14, "$belly", rotate=-15)
    r.draw("front").ellipse(X, -44, 22, 21, "$fur").ellipse(X, -38, 13, 14, "$belly").draw()
    r.part("neck", [28, -62], parent="chest", std="neck", z=5)
    r.part("head", [28, -62], parent="neck", std="head", z=6).ellipse(34, -82, 25, 23, "$fur")
    muzzle = "M 44 -84 Q 66 -86 72 -76 Q 74 -64 62 -62 Q 50 -60 44 -66 Z"
    r.path(muzzle, "$fur").ellipse(70, -80, 6, 5, "$fur")
    r.path(muzzle, "$belly", stroke="none")
    r.ellipse(70, -80, 6, 5, "$nose", stroke="none")
    r.line([[56, -66], [62, -64], [67, -67]], "$line", 2.6)
    r.draw("front").ellipse(X, -82, 28, 24, "$fur").ellipse(X, -70, 15, 11, "$belly")
    r.ellipse(X, -75, 6.5, 5, "$nose", stroke="none").line([[X - 6, -66], [X, -64], [X + 6, -66]], "$line", 2.6).draw()
    r.part("eye_r", [48, -88], parent="head", std="eye_r", z=9)
    eye(r, 48, -88, 4.4, 5.8)
    r.draw("front")
    for ex in (X - 11, X + 11):
        eye(r, ex, -88, 4.4, 5.8)
    r.draw("closed")
    closed_eye(r, 48, -88, 4.4)
    r.draw("closed@front")
    for ex in (X - 11, X + 11):
        closed_eye(r, ex, -88, 4.4)
    r.draw()
    r.part("ear_l", [20, -98], parent="head", std="ear_l", z=3).ellipse(23, -86, 9.5, 18, "$ear.shade", rotate=14)
    r.draw("front").ellipse(X + 24, -80, 8.5, 18, "$ear", rotate=-10).draw()
    r.part("ear_r", [28, -100], parent="head", std="ear_r", z=8).ellipse(22, -84, 11, 20, "$ear", rotate=14)
    r.draw("front").ellipse(X - 24, -80, 8.5, 18, "$ear", rotate=10).draw()
    r.part("tail_1", [-40, -48], parent="hips", std="tail_1", z=-4).capsule([-40, -48], [-52, -64], 6.5, 6.5, "$fur")
    r.draw("front").capsule([X + 18, -30], [X + 32, -40], 6, 5.5, "$fur").draw()
    r.part("tail_2", [-52, -64], parent="tail_1", std="tail_2", z=-5).capsule([-52, -64], [-54, -80], 6.5, 3, "$fur")
    r.draw("front").capsule([X + 32, -40], [X + 44, -50], 5.5, 3, "$fur").draw()
    quad_legs(r, fx=18, hx=-26, top_f=-30, top_h=-42, X=X, limb=7.5, low="$fur", paw="$fur", knee=-16,
              thigh=(18, 16), front_sep=9, hind_sep=18)
    r.data["merge_outline"] = ["leg_upper_r"]
    r.data["description"] = "Simple (childish) dog, side view facing right; front view; trots; blinks."
    return views(r, "front", {**QUAD_FRONT_Z, "ear_l": 8})


def cat() -> Rig:
    """Grey cat (its real colour): round head, pointed ears with pink insides, small pink nose, white paws, long
    tail curling up."""
    r = Rig("Cat", "quadruped", line={"colour": "$line", "width": 3},
            colours={"fur": "#9aa3ad", "belly": "#fff3dc", "inner": "#ff8fa3", "nose": "#ff6f8a", "eye": "#2b2118",
                     "line": "#2e333b"})
    meta(r, id="cat", name="cat", emoji="1F408", group="animals_nature", subgroup="animal-mammal", kind="creature",
         template="quadruped", size_cm=30, main="fur", tags=["cat", "animal", "mammal", "pet"], aliases=["kitten"])
    X = 6
    r.part("hips", [-12, -32], std="hips", z=0).ellipse(-14, -32, 26, 18, "$fur")
    r.draw("front").ellipse(X, -30, 24, 20, "$fur").draw()
    r.part("chest", [10, -36], parent="hips", std="chest", z=2).ellipse(10, -36, 20, 19, "$fur")
    r.ellipse(21, -31, 9, 12, "$belly", rotate=-15)
    r.draw("front").ellipse(X, -36, 19, 18, "$fur").ellipse(X, -31, 11, 13, "$belly").draw()
    r.part("head", [22, -52], parent="chest", std="head", z=6).ellipse(30, -70, 25, 21, "$fur")
    r.ellipse(46, -63, 11, 8, "$fur").ellipse(46, -63, 11, 8, "$belly", stroke="none")
    r.path("M 51 -70 Q 56 -71 55 -67 Q 53 -64 51 -66 Z", "$nose", stroke="none")
    r.line([[46, -61], [50, -59], [53, -62]], "$line", 2.4)
    r.draw("front").ellipse(X, -70, 27, 22, "$fur").ellipse(X, -62, 13, 9, "$belly")
    r.ellipse(X, -66, 4.5, 3.5, "$nose", stroke="none")
    r.line([[X - 6, -60], [X - 2.5, -58], [X, -61], [X + 2.5, -58], [X + 6, -60]], "$line", 2.4).draw()
    r.part("eye_r", [40, -75], parent="head", std="eye_r", z=9)
    eye(r, 40, -75, 4.4, 6)
    r.draw("front")
    for ex in (X - 11, X + 11):
        eye(r, ex, -75, 4.4, 6)
    r.draw("closed")
    closed_eye(r, 40, -75, 4.4)
    r.draw("closed@front")
    for ex in (X - 11, X + 11):
        closed_eye(r, ex, -75, 4.4)
    r.draw()
    r.part("ear_l", [18, -84], parent="head", std="ear_l", z=3)
    r.path("M 6 -80 Q 8 -100 14 -108 Q 26 -98 30 -84 Z", "$fur.shade")
    r.draw("front").path(f"M {X + 4} -86 Q {X + 14} -104 {X + 23} -110 Q {X + 27} -96 {X + 26} -78 Z", "$fur")
    r.path(f"M {X + 10} -86 Q {X + 16} -98 {X + 21} -102 Q {X + 23} -94 {X + 22} -84 Z", "$inner").draw()
    r.part("ear_r", [32, -86], parent="head", std="ear_r", z=8)
    r.path("M 20 -84 Q 24 -104 30 -112 Q 42 -100 42 -84 Z", "$fur")
    r.path("M 26 -86 Q 29 -100 31 -104 Q 37 -96 37 -86 Z", "$inner")
    r.draw("front").path(f"M {X - 4} -86 Q {X - 14} -104 {X - 23} -110 Q {X - 27} -96 {X - 26} -78 Z", "$fur")
    r.path(f"M {X - 10} -86 Q {X - 16} -98 {X - 21} -102 Q {X - 23} -94 {X - 22} -84 Z", "$inner").draw()
    r.part("tail_1", [-36, -38], parent="hips", std="tail_1", z=-4).capsule([-36, -38], [-54, -46], 6, 6, "$fur")
    r.draw("front").path(f"M {X + 16} -22 Q {X + 41} -24 {X + 41} -44 Q {X + 41} -59 {X + 31} -61 "
                         f"Q {X + 24} -56 {X + 19} -46 Q {X + 17} -34 {X + 14} -32 Z", "$fur").draw()
    r.part("tail_2", [-54, -46], parent="tail_1", std="tail_2", z=-5).capsule([-54, -46], [-64, -62], 6, 6, "$fur")
    r.draw("front").draw()
    r.part("tail_3", [-64, -62], parent="tail_2", std="tail_3", z=-6).capsule([-64, -62], [-60, -80], 6, 3, "$fur")
    r.draw("front").draw()
    quad_legs(r, fx=14, hx=-22, top_f=-24, top_h=-34, X=X, limb=6, low="$fur", paw="$belly", knee=-11,
              thigh=(15, 13), front_sep=7, hind_sep=19)
    r.data["merge_outline"] = ["leg_upper_r"]
    r.variant("colour", "black", colours={"fur": "#2e3138", "belly": "#2e3138", "eye": "#ffd23f", "line": "#5c6370"})
    r.data["description"] = "Simple (childish) grey cat, side view facing right; front view; walks; blinks."
    return views(r, "front", QUAD_FRONT_Z)


def bird() -> Rig:
    """Round blue bird: one big ball body, big head, short pointed orange beak, one cream throat-to-belly patch,
    little wings that flap, fan tail, stick legs."""
    r = Rig("Bird", "bird", line={"colour": "$line", "width": 3},
            colours={"body": "#3d8bff", "belly": "#fff3dc", "beak": "#ff9a2e", "leg": "#ff9a2e", "eye": "#2b2118",
                     "line": "#143468"})
    meta(r, id="bird", name="bird", emoji="1F426", group="animals_nature", subgroup="animal-bird", kind="creature",
         template="bird", size_cm=15, main="body", tags=["bird", "animal", "songbird"])
    r.part("hips", [0, -28], std="hips", z=0).ellipse(-2, -30, 24, 19, "$body")
    r.part("head", [12, -44], parent="hips", std="head", z=4).circle(16, -56, 18, "$body")
    r.part("breast", [14, -30], parent="hips", z=4.5)
    r.path("M 24 -50 Q 34 -46 30 -32 Q 26 -16 12 -13 Q 4 -13 6 -22 Q 14 -30 16 -44 Q 18 -50 24 -50 Z", "$belly")
    r.part("eye_r", [22, -60], parent="head", std="eye_r", z=6)
    eye(r, 22, -60, 3.6, 4.8)
    r.draw("closed")
    closed_eye(r, 22, -60, 3.6)
    r.draw()
    r.part("jaw", [31, -56], parent="head", std="jaw", z=5)
    r.path("M 30 -62 Q 42 -60 47 -55 Q 40 -51 30 -51 Z", "$beak")
    r.part("tail_1", [-22, -34], parent="hips", std="tail_1", z=-3)
    r.path("M -18 -38 Q -34 -50 -44 -50 Q -42 -38 -40 -30 Q -30 -28 -18 -28 Z", "$body.shade")
    up = [[6, -42], [5, -58], [0, -74], [-9, -88], [-17, -90], [-18, -82], [-26, -80], [-25, -70], [-32, -66],
          [-26, -56], [-16, -46]]
    down = [[x, -84 - y] for x, y in up]
    for s, dx, dy, z, fill in (("l", -7, -3, -2, "$body.shade"), ("r", 0, 0, 5, "$body")):
        r.part(f"wing_{s}", [2 + dx, -40 + dy], parent="hips", std=f"wing_{s}", z=z)
        if s == "l":
            r.path("M 4 -42 Q -8 -58 -24 -54 Q -20 -42 -8 -34 Z", fill)
        else:
            r.path("M 4 -38 Q -6 -44 -26 -36 Q -20 -24 -4 -24 Q 4 -28 4 -38 Z", fill)
        fan = -6 if s == "l" else 0
        r.draw("open").poly([[x + dx + fan, y + dy] for x, y in up], fill, smooth=True).draw()
        r.draw("down").poly([[x + dx + fan, y + dy] for x, y in down], fill, smooth=True).draw()
    for s, x, z, fill in (("l", -6, -4, "$leg.shade"), ("r", 2, 3, "$leg")):
        r.part(f"leg_upper_{s}", [x, -20], parent="hips", std=f"leg_upper_{s}", z=z)
        r.line([[x, -20], [x, -9]], fill, 4, smooth=False)
        r.part(f"leg_lower_{s}", [x, -9], parent=f"leg_upper_{s}", std=f"leg_lower_{s}", z=z + 0.1)
        r.line([[x, -10], [x, -2]], fill, 4, smooth=False)
        r.part(f"foot_{s}", [x, -2], parent=f"leg_lower_{s}", std=f"foot_{s}", z=z + 0.2)
        r.line([[x - 3, -2], [x + 8, -2]], fill, 4, smooth=False)
    r.variant("colour", "black", colours={"body": "#3b3a40", "belly": "#6b6870", "beak": "#ff9a2e",
                                          "leg": "#ff9a2e", "line": "#141317"})
    r.data["gait"] = "hop"
    r.data["description"] = "Simple (childish) round bird, side view facing right; hops, flaps, blinks."
    return r


# ── people ────────────────────────────────────────────────────────────────

def person() -> Rig:
    """The rounded person is drawn by _person_base.build_rounded (the same picture-book body, parametrised for the
    people roles: presets, presentation, hair, outfits)."""
    import _person_base as PB
    import person as item
    return PB.build("rounded", item.META)


# ── plants, food, objects, vehicles ───────────────────────────────────────

def deciduous_tree() -> Rig:
    """Lollipop-cloud tree: a still root flare on the ground, a tapered trunk (stem_1, pivot above the flare), one
    big round crown of overlapping lobes that trails the trunk (stem_2, stem_3 lag)."""
    r = Rig("Deciduous tree", "plant", line={"colour": "$line", "width": 3},
            colours={"leaf": "#5cc46a", "bark": "#a0623a", "line": "#1f4a24"})
    meta(r, id="deciduous_tree", name="deciduous tree", emoji="1F333", group="animals_nature",
         subgroup="plant-other", kind="plant", template="plant", size_cm=600, main="leaf",
         tags=["tree", "plant", "nature", "park"], aliases=["tree", "oak tree"])
    r.part("roots", [0, 0], z=1)
    r.poly([[-22, 0], [-12, -7], [-10, -22], [10, -22], [12, -7], [22, 0]], "$bark", smooth=True)
    r.part("stem_1", [0, -16], parent="roots", std="stem_1", z=0)
    r.poly([[-10, -12], [-9, -40], [-8, -80], [8, -80], [9, -40], [10, -12]], "$bark", smooth=True)
    r.part("stem_2", [0, -74], parent="stem_1", std="stem_2", z=2, lag=0.12)
    for cx, cy, rr, fill in ((-40, -108, 34, "$leaf.shade"), (36, -106, 34, "$leaf.shade"), (0, -100, 36, "$leaf"),
                             (-30, -138, 38, "$leaf"), (28, -140, 38, "$leaf")):
        r.circle(cx, cy, rr, fill)
    r.part("stem_3", [0, -150], parent="stem_2", std="stem_3", z=3, lag=0.24)
    r.circle(0, -170, 40, "$leaf")
    r.data["description"] = ("Simple (childish) round-crowned tree: still roots, trunk (stem_1), crown (stem_2, "
                             "stem_3) that trails the trunk as it sways.")
    return r


def hot_beverage() -> Rig:
    """Chunky yellow mug of coffee seen a little from above (coffee showing), handle at the back, three steam curls
    that waver (prop: pale steam with a warm grey edge so it shows on the light page)."""
    r = Rig("Hot beverage", "object", line={"colour": "$line", "width": 3},
            colours={"mug": "#ffd23f", "coffee": "#7a4424", "steam": "#f4f6fa", "steam_edge": "#adb7c4",
                     "line": "#5a3a10"})
    meta(r, id="hot_beverage", name="hot beverage", emoji="2615", group="food_drink", subgroup="drink",
         kind="food", template="object_rigid", size_cm=15, main="mug",
         tags=["mug", "coffee", "tea", "cup", "drink", "hot"], aliases=["coffee", "tea", "mug", "cup of coffee"])
    r.part("body", [0, 0], std="body", z=0)
    # handle: one closed C (ends tucked well inside the mug wall, so its closing edge never shows)
    r.path("M -16 -42 Q -42 -45 -41 -27 Q -40 -9 -16 -11 L -16 -18 Q -33 -18 -33 -27 Q -33 -36 -16 -35 Z",
           "$mug")
    r.path("M -24 -48 L 24 -48 L 22 -8 Q 21 0 13 0 L -13 0 Q -21 0 -22 -8 Z", "$mug")
    r.ellipse(0, -48, 24, 6, "$mug")
    r.ellipse(0, -47.5, 19, 4, "$coffee")
    r.path("M 8 -44 L 22 -44 L 21 -10 Q 20 -4 14 -4 L 8 -4 Z", "$mug.shade")
    r.part("prop", [0, -54], parent="body", std="prop", z=2, lag=0.1)
    for x in (-10, 2, 14):
        pts = [[x, -56], [x - 4, -64], [x + 2, -72], [x - 2, -80]]
        r.line(pts, "$steam_edge", 6.5)
        r.line(pts, "$steam", 3.5)
    r.data["description"] = "Simple (childish) yellow mug of hot coffee with wavering steam (prop sways)."
    return r


def laptop() -> Rig:
    """Silver laptop drawn from the front and a little above (screen and keyboard read; a pure side view is just an
    L), so drawn = front. lid = the screen panel on the hinge; states closed / open / on swap its drawings."""
    r = Rig("Laptop", "object", line={"colour": "$line", "width": 3},
            colours={"case": "#b8c4d2", "keys": "#4a5566", "screen": "#3d8bff", "glass": "#26364f",
                     "glow": "#ffffff", "line": "#33445f"})
    meta(r, id="laptop", name="laptop", emoji="1F4BB", group="objects", subgroup="computer", kind="object",
         template="object_hinged", size_cm={"h": 22, "w": 33}, main="case", drawn="front",
         tags=["laptop", "computer", "notebook", "work", "office"], aliases=["notebook computer", "computer"])
    r.part("body", [0, 0], std="body", z=0)
    rpoly(r, [[-56, -9], [56, -9], [56, 0], [-56, 0]], "$case.shade", rad=4)
    rpoly(r, [[-54, -8], [54, -8], [42, -24], [-42, -24]], "$case", rad=4)
    rpoly(r, [[-40, -12], [40, -12], [34, -21], [-34, -21]], "$keys", rad=2.5)
    r.part("lid", [0, -22], parent="body", std="lid", z=2)
    lid = [[-44, -22], [44, -22], [48, -92], [-48, -92]]
    rpoly(r, lid, "$case", rad=6)
    r.draw("open")
    rpoly(r, lid, "$case", rad=6)
    r.draw("closed")
    rpoly(r, [[-52, -11], [52, -11], [42, -26], [-42, -26]], "$case", rad=4)
    r.ellipse(0, -18, 6, 3, "$case.shade").draw()
    r.part("screen", [0, -27], parent="lid", std="screen", z=3)
    glass = [[-37, -29], [37, -29], [40, -85], [-40, -85]]
    rpoly(r, glass, "$glass", rad=3)
    r.draw("off")
    rpoly(r, glass, "$glass", rad=3)
    r.draw("on")
    rpoly(r, glass, "$screen", rad=3)
    for y, w in ((-74, 26), (-61, 54), (-48, 40)):
        rpoly(r, [[-30, y], [-30 + w, y], [-30 + w, y + 6], [-30, y + 6]], "$glow", rad=2.5)
    r.draw("hidden").draw()
    r.state("closed", {"lid": {"swap": "closed"}, "screen": {"swap": "hidden"}})
    r.state("open", {"lid": {"swap": "open"}, "screen": {"swap": "off"}})
    r.state("on", {"lid": {"swap": "open"}, "screen": {"swap": "on"}})
    r.data["description"] = "Simple (childish) silver laptop, front view from a little above; states closed / open / on."
    return r


def automobile() -> Rig:
    """Round red bubble car, side view: one long body blob, big cabin windows, small headlight, two chunky wheels
    with hubs (wheel_1 rear, wheel_2 front, joints on the axles). Front view at the real width (narrower than the
    car is long): grille, plate, bumper, small headlights. size_cm states the cartoon squash (w 350, not 420)."""
    r = Rig("Automobile", "vehicle", line={"colour": "$line", "width": 3},
            colours={"body": "#e8443a", "window": "#bfe3ff", "tyre": "#555a63", "hub": "#d7dde4",
                     "light": "#ffd23f", "tail": "#ff9a2e", "grille": "#5a1410", "plate": "#fff3dc",
                     "line": "#5a1410"})
    meta(r, id="automobile", name="automobile", emoji="1F697", group="travel_places", subgroup="transport-ground",
         kind="vehicle", template="vehicle_wheeled", size_cm={"h": 150, "w": 350, "d": 170}, main="body",
         tags=["car", "vehicle", "transport", "road"], aliases=["car"])
    r.part("body", [0, -20], std="body", z=0)
    r.path("M -96 -18 Q -100 -44 -82 -50 L -52 -54 Q -38 -86 0 -86 Q 34 -86 50 -56 L 84 -50 Q 102 -44 100 -20 "
           "Q 100 -12 92 -12 L -90 -12 Q -96 -12 -96 -18 Z", "$body")
    r.path("M -44 -56 Q -32 -78 -6 -78 L -6 -56 Z", "$window")
    r.path("M 2 -78 Q 30 -78 42 -56 L 2 -56 Z", "$window")
    r.ellipse(95, -38, 4, 5, "$light").ellipse(-94, -38, 3, 5, "$tail")
    r.path("M -90 -24 L 94 -24 Q 96 -14 90 -14 L -86 -14 Q -92 -14 -90 -24 Z", "$body.shade")
    r.draw("front")
    r.path("M -46 -14 Q -50 -46 -40 -52 Q -32 -86 0 -86 Q 32 -86 40 -52 Q 50 -46 46 -14 Z", "$body")
    r.path("M -31 -56 Q -25 -78 0 -78 Q 25 -78 31 -56 Z", "$window")
    rpoly(r, [[-20, -44], [20, -44], [20, -32], [-20, -32]], "$grille", rad=3)
    r.ellipse(-34, -40, 5, 4, "$light").ellipse(34, -40, 5, 4, "$light")
    rpoly(r, [[-48, -26], [48, -26], [48, -14], [-48, -14]], "$body.shade", rad=5)
    rpoly(r, [[-11, -24], [11, -24], [11, -17], [-11, -17]], "$plate", rad=1.5)
    r.draw()
    for i, x in ((1, -62), (2, 62)):
        r.part(f"wheel_{i}", [x, -18], parent="body", std=f"wheel_{i}", z=2)
        r.circle(x, -18, 18, "$tyre").circle(x, -18, 9, "$hub").capsule([x - 6.5, -18], [x + 6.5, -18], 2.5, 2.5,
                                                                         "$hub.shade")
        r.draw("front").rrect(-44 if i == 1 else 32, -20, 12, 20, 4, "$tyre").draw()
    views(r, "front", {"wheel_1": -1, "wheel_2": -1})
    r.data["description"] = ("Simple (childish) red bubble car, side view facing right; front view (grille, "
                             "bumper, plate); drives with spinning wheels.")
    return r


def red_apple() -> Rig:
    """Plump red apple: two-lobed top with a dip, brown stem, one green leaf, a shade crescent on the lower right
    (the light is top left)."""
    r = Rig("Red apple", "object", line={"colour": "$line", "width": 3},
            colours={"apple": "#e8443a", "stem": "#7a4424", "leaf": "#5cc46a", "line": "#5a1410"})
    meta(r, id="red_apple", name="red apple", emoji="1F34E", group="food_drink", subgroup="food-fruit",
         kind="food", template="object_rigid", size_cm=8, main="apple", tags=["apple", "fruit", "food", "red"],
         aliases=["apple"])
    r.part("body", [0, 0], std="body", z=0)
    r.capsule([0, -48], [5, -64], 3, 2.6, "$stem")
    r.path("M 4 -56 Q 18 -70 32 -64 Q 22 -50 4 -56 Z", "$leaf")
    r.path("M 0 -48 Q -14 -58 -28 -52 Q -42 -44 -40 -24 Q -38 -4 -20 0 Q -8 2 0 -2 Q 8 2 20 0 Q 38 -4 40 -24 "
           "Q 42 -44 28 -52 Q 14 -58 0 -48 Z", "$apple")
    r.path("M 30 -40 Q 40 -26 34 -14 Q 26 -2 12 -1 Q 30 -12 30 -40 Z", "$apple.shade")
    r.variant("colour", "green", colours={"apple": "#5cc46a", "leaf": "#3d8f4a", "line": "#254e2a"})
    r.data["description"] = "Simple (childish) red apple with a leaf."
    return r


def chair() -> Rig:
    """Chunky wooden chair seen from the side and a little above: the seat top shows as a thin rounded slab with a
    red cushion, the near legs drawn in full, the far legs short shaded stubs behind, a tall rounded backrest."""
    r = Rig("Chair", "object", line={"colour": "$line", "width": 3},
            colours={"wood": "#d4863b", "seat": "#e8443a", "line": "#4a2410"})
    meta(r, id="chair", name="chair", emoji="1FA91", group="objects", subgroup="household", kind="object",
         template="object_rigid", size_cm={"h": 90, "w": 60}, main="wood",
         tags=["chair", "seat", "furniture", "household"])
    r.part("body", [0, -45], std="body", z=0)
    for x, top in ((48, -70), (-20, -70)):
        r.capsule([x, top], [x, -14], 4.5, 4.5, "$wood.shade")
    rpoly(r, [[-37, -56], [-21, -71], [-19, -122], [-35, -110]], "$wood", rad=7)
    rpoly(r, [[-31, -64], [-24, -71], [-23, -112], [-30, -106]], "$wood.shade", rad=3)
    rpoly(r, [[-36, -58], [34, -58], [50, -71], [-20, -71]], "$wood", rad=4)
    rpoly(r, [[-24, -61], [30, -61], [42, -69], [-12, -69]], "$seat", rad=4)
    rpoly(r, [[-36, -58], [34, -58], [34, -48], [-36, -48]], "$wood.shade", rad=4)
    r.capsule([-30, -50], [-30, -5], 5, 5, "$wood")
    r.capsule([27, -50], [27, -5], 5, 5, "$wood")
    r.data["description"] = "Simple (childish) wooden chair with a red cushion, side view from a little above."
    return r


ITEMS = {"person": person, "fox": fox, "dog": dog, "cat": cat, "bird": bird, "deciduous_tree": deciduous_tree,
         "hot_beverage": hot_beverage, "automobile": automobile, "red_apple": red_apple}
RMETA = {"bird": {"size_cm": {"h": 11, "w": 13}}, "hot_beverage": {"size_cm": {"h": 16, "w": 13, "d": 8.4}},
         "red_apple": {"size_cm": {"h": 10, "w": 12, "d": 12}}, "dog": {"size_cm": {"h": 65, "w": 95, "d": 40}}}


def shared_meta(item: str) -> dict:
    """The item builder's META (the metadata every style shares)."""
    import importlib
    return dict(importlib.import_module(item).META)


def build(item: str) -> Rig:
    """The rounded rig of one pilot item: this file's drawing + the item's shared metadata."""
    r = ITEMS[item]()
    r.data["asset"] = {}
    r.asset(style=STYLE, **{**shared_meta(item), **RMETA.get(item, {})})
    r.data["description"] = r.data.get("description", "").replace("Simple (childish)", "Rounded (picture-book)")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", action="append", help="only these items")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23d",
                                                  "rounded_restore", "sheets"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the pack when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    bad = 0
    for name in a.only or list(ITEMS):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"{name}-rounded-sheet{a.tag}.png"))
        print(name, "issues:", found or "none")
        if found:
            bad += 1
        elif a.save:
            print("  saved", AS.save_item(raw))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
