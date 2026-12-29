#!/usr/bin/env python3
""""person feeding baby" in every style (rounded, simple, professional): a parent with a wrapped baby in one arm,
feeding it with a bottle held in the other hand.

Body, head, hair, face and proportions come from ``_person_base.py``; the baby from ``_baby.py``: ``baby`` (the
blanket, on the spine), ``baby_head`` and ``baby_eyes``. The near arm carries it (no share of the motions' swing); the
far hand holds the bottle at the baby's mouth. ``prop_hold`` marks the near hand as busy, so a wave lifts the bottle
hand. Variants: baby awake / asleep, and gender, hair_style, skin_tone, beard, headwear from the base.

    python scripts/dev/assets/items/person_feeding_baby.py                     # check sheets (no save)
    python scripts/dev/assets/items/person_feeding_baby.py --variants          # + variant grids (light + dark)
    python scripts/dev/assets/items/person_feeding_baby.py --style simple --save

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _baby as BB  # noqa: E402
import _person_base as PB  # noqa: E402

META = dict(id="person_feeding_baby", name="person feeding baby", emoji="1F9D1 200D 1F37C", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=172, plan="upright", drawn="side",
            main="shirt", tier=2,
            tags=["person feeding baby", "feeding", "baby", "bottle", "milk", "parent", "nursing", "newborn",
                  "care", "people", "family"],
            aliases=["parent feeding baby", "bottle feeding", "feeding a baby"])

COLOURS = {
    "rounded": {"shirt": "#5cc46a", "line": "#1f4a24", "trousers": "#3d6fd8", "shoe": "#6b3a1e", "scarf": "#ffd23f",
                "milk": "#ffffff"},
    "simple": {"shirt": "#5cc46a", "line": "#2f6b38", "trousers": "#6b7280", "scarf": "#ffd23f", "milk": "#fff3dc"},
    "professional": {"shirt": "#4e9a58", "line": "#25492a", "trousers": "#666b74", "scarf": "#e2b843",
                     "collar": "#f8efdc"},
}
MILK = {"rounded": "$milk", "simple": "$milk", "professional": "$collar"}

# per view: the baby's head centre and foot end, the near palm and its elbow's fold, then the bottle's angle (degrees,
# up from the viewer's right), the far palm's place along it and the far elbow's fold. Facing views: the palm lies
# level with the far shoulder and inside it, so the elbow hangs
LAY = {
    "rounded": {"R": 14, "bottle": (31, 7.0),
                "side": ((27, -78), (42, -48), (34, -46), -1, 30, 0.8, -1),
                "three_quarter": ((27, -78), (42, -48), (34, -46), -1, 30, 0.8, -1),
                "front": ((-10, -80), (15, -53), (0, -52), -1, 8, 0.55, 1)},
    "simple": {"R": 12.5, "bottle": (33, 6.4),
               "side": ((28, -100), (43, -70), (34, -71), -1, 30, 0.8, -1),
               "three_quarter": ((15, -99), (-9, -73), (0, -71), 1, 142, 0.58, -1),
               "front": ((-11, -99), (16, -73), (3, -71), -1, 38, 0.58, 1)},
    "professional": {"R": 10, "bottle": (28, 4.8),
                     "side": ((33, -122), (46, -93), (37, -94), -1, 30, 0.82, -1),
                     "three_quarter": ((14, -119), (-9, -94), (1, -92), 1, 142, 0.58, -1),
                     "front": ((-12, -119), (13, -94), (2, -92), -1, 38, 0.58, 1)},
}
NEAR = ("arm_upper_r", "arm_lower_r")
FAR = ("arm_upper_l", "arm_lower_l")
IDLE = {"arm_upper_l": 8, "arm_lower_l": -8}


def the_baby(style, view):
    head, foot = LAY[style][view][:2]
    return BB.Baby(style, head, foot, LAY[style]["R"])


def bottle_axis(style, view):
    """(teat tip, unit vector teat -> bottom, length, half width, grip point)."""
    m = the_baby(style, view).at(0.56, 0)
    ln, hw = LAY[style]["bottle"]
    g = LAY[style][view][5]
    a = math.radians(LAY[style][view][4])
    u = (math.cos(a), -math.sin(a))
    return m, u, ln, hw, (m[0] + u[0] * ln * g, m[1] + u[1] * ln * g)


def rot(p, c, deg):
    a = math.radians(deg)
    x, y = p[0] - c[0], p[1] - c[1]
    return [c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a)]


def bottle(r, style, view, back):
    """Bottle from the teat (at the mouth) to its bottom; ``back`` maps a laid-out point onto the hanging arm."""
    m, u, ln, hw, _g = bottle_axis(style, view)
    n = (-u[1], u[0])

    def at(pts):
        return [back([m[0] + u[0] * a * ln + n[0] * b * hw, m[1] + u[1] * a * ln + n[1] * b * hw]) for a, b in pts]
    crisp = style == "simple"
    body = [(0.3, -1), (0.92, -1), (1.0, -0.72), (1.0, 0.72), (0.92, 1), (0.3, 1)]
    teat = [(0.2, 0.62), (0.07, 0.36), (-0.02, 0.32), (-0.02, -0.32), (0.07, -0.36), (0.2, -0.62)]
    rnd = style == "rounded"
    r.poly(PB.even(at(body + teat), 1.6) if rnd else at(body + teat), "$skin.shade", smooth=rnd)
    r.poly(PB.even(at(body), 1.6) if rnd else at(body), MILK[style], stroke="none", smooth=rnd)
    collar = at([(0.28, -1), (0.45, -1), (0.45, 1), (0.28, 1)])
    r.poly(PB.even(collar, 1.6) if rnd else collar, "$trousers", stroke="none", smooth=rnd)
    if style == "professional":
        r.poly(at([(0.54, -0.6), (0.92, -0.6), (0.92, -0.25), (0.54, -0.25)]), "#ffffff", stroke="none", smooth=False)
    elif crisp:
        s = 1 if (n[0] + n[1]) > 0 else -1
        r.poly(at([(0.46, s), (0.94, s), (0.94, s * 0.4), (0.46, s * 0.4)]), MILK[style] + ".shade", stroke="none",
               smooth=False)


def held(js, u, w):
    """Laid-out point -> the point on the hanging arm that the pose (u, w) carries there."""
    s, e, _h = js

    def back(p):
        return rot(rot(p, s, -u), e, -w)
    return back


def build(style: str):
    outfit = PB.Outfit(top="shirt", colours=COLOURS[style], legs_under=True)
    r = PB.build(style, META, preset="adult", outfit=outfit)
    if style == "rounded":
        BB.forward(r, 7)
    by = {p["id"]: p for p in r.data["parts"]}
    views = PB.ALL_VIEWS
    lay, babies = LAY[style], {v: the_baby(style, v) for v in views}
    jv = {v: BB.joints_in(r, v) for v in views}
    far = {v: BB.arm_pose(jv[v], bottle_axis(style, v)[4], lay[v][6]) for v in views}
    near = {v: BB.arm_pose(BB.joints_in(r, v, "r"), lay[v][2], lay[v][3]) for v in views}

    c = list(babies["side"].c)
    for pid, parent, z in (("baby", "spine", 15), ("baby_head", "baby", 16), ("baby_eyes", "baby_head", 16.5)):
        r.part(pid, c, parent=parent, z=z)
        for v in views:
            b = babies[v]
            PB.into(r, "", v)
            if pid == "baby":
                b.wrap(r, "$scarf")
            elif pid == "baby_head":
                b.head(r, "")
                b.fold(r, "$scarf")
            else:
                b.eyes(r, "open")
                PB.into(r, "asleep", v)
                b.eyes(r, "shut")
        r.draw()
    # part "bottle" (std prop), not "prop": the engine keeps a part named prop level, a bottle turns with the hand
    hand = jv["side"][2]
    r.part("bottle", [hand[0], hand[1] + 4], parent="hand_l", std="prop", z=17)
    for v in views:
        PB.into(r, "", v)
        bottle(r, style, v, held(jv[v], *far[v]))
    r.draw()
    r.part("prop_hold", list(by["hand_r"]["joint"]), parent="hand_r", z=23)  # drawing-less: that hand is busy

    for i, pid in enumerate(NEAR):
        by[pid]["rest"], by[pid]["swing"] = round(near["side"][i], 2), 0
    by["hand_r"]["swing"] = 0
    for i, pid in enumerate(FAR):
        by[pid]["rest"], by[pid]["swing"] = round(far["side"][i] - IDLE[pid], 2), 0.18
    by["hand_l"]["z"], by["hand_l"]["swing"] = 16.8, 0
    for v in PB.VIEWS:
        vp = r.data["views"][v]
        for i in (0, 1):
            vp.setdefault(NEAR[i], {})["rotate"] = round(near[v][i] - near["side"][i], 2)
            vp.setdefault(FAR[i], {})["rotate"] = round(far[v][i] - far["side"][i], 2)
        for pid in ("baby", "baby_head", "baby_eyes"):
            vp[pid] = {"swap": v, "joint_x": babies[v].c[0], "joint_y": babies[v].c[1]}
        vp["bottle"] = {"swap": v, "joint_x": round(jv[v][2][0], 2)}
        if v == "front" or style != "rounded":  # facing: both arms lie before the body, the baby in the near one's crook
            for pid, z in (("arm_upper_l", 6), ("arm_lower_l", 20.8), ("hand_l", 20.9), ("bottle", 20.95 if style == "rounded" else 20.7), ("baby", 20.2),
                           ("baby_head", 20.4), ("baby_eyes", 20.5)):
                vp.setdefault(pid, {})["z"] = z
    r.variant("baby", "awake", swaps={})
    r.variant("baby", "asleep", swaps={"baby_eyes": "asleep"})
    r.data["description"] = r.data["description"].replace(
        "variants gender", "a wrapped baby in the near arm, a bottle at its mouth in the far hand (it stays at the "
        "mouth while they walk; a wave only lifts it a little); variants baby (awake / asleep), gender")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(
        PB.ROOT, "referencematerial", "polish", "shots", "night", "I2", "person_feeding_baby"))


if __name__ == "__main__":
    sys.exit(main())
