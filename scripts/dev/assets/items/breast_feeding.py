#!/usr/bin/env python3
""""breast-feeding" in every style (rounded, simple, professional): a mother nursing a swaddled baby at her chest.

Body, head, hair, face and proportions come from ``_person_base.py`` (adult, her hair in a bun, the fitted top as
the plain drawing). This role adds the baby (``_baby.py``): ``baby`` (the blanket, on the spine) and ``baby_head`` (in
profile at her clothed chest). The near arm carries it: turned to the baby at rest, no share of the motions' swing
(``swing`` 0). ``prop_hold`` marks that hand as busy, so a wave goes to the far arm.

Variants: baby feeding (eyes shut, the rest look) / awake (it looks up and smiles); hair_style, skin_tone (mother and baby), headwear headscarf, all from the base.

    python scripts/dev/assets/items/breast_feeding.py                     # check sheets for every style (no save)
    python scripts/dev/assets/items/breast_feeding.py --variants          # + variant grids (light + dark)
    python scripts/dev/assets/items/breast_feeding.py --style simple --save

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _baby as BB  # noqa: E402
import _person_base as PB  # noqa: E402

META = dict(id="breast_feeding", name="breast-feeding", emoji="1F931", group="people_body", subgroup="person-role",
            kind="character", template="biped", size_cm=168, plan="upright", drawn="side", main="shirt", tier=2,
            tags=["breast-feeding", "breastfeeding", "nursing", "mother", "baby", "infant", "feeding", "parent",
                  "people", "role"],
            aliases=["breastfeeding", "nursing mother", "mother and baby"])
VIEWS = PB.VIEWS

COLOURS = {
    "rounded": {"shirt": "#5cc46a", "trousers": "#3d6fd8", "wrap": "#bfe3ff", "shoe": "#6b3a1e",
                "line": "#1f4a24"},
    "simple": {"shirt": "#5cc46a", "trousers": "#4a78c8", "wrap": "#c6e2fb", "line": "#2f7038"},
    "professional": {"shirt": "#4e9a58", "trousers": "#4f6f99", "wrap": "#c4d6e8", "line": "#234a2a"},
}
# per view: the baby's head centre and foot end, then where the near palm holds it and which way the elbow folds
BABY = {
    "rounded": {"R": 15, "side": ((29, -76), (41, -47), (34, -45), -1),
                "three_quarter": ((29, -76), (41, -47), (34, -45), -1),
                "front": ((-8, -82), (18, -58), (2, -55), -1)},
    "simple": {"R": 12, "side": ((27, -103), (42, -74), (33, -74), -1),
               "three_quarter": ((9, -103), (-14, -77), (-3, -75), 1),
               "front": ((-10, -102), (19, -79), (4, -77), -1)},
    "professional": {"R": 10, "side": ((32, -125), (45, -96), (36, -97), -1),
                     "three_quarter": ((14, -124), (-11, -100), (0, -98), 1),
                     "front": ((-11, -124), (16, -100), (4, -98), -1)},
}
NOD = 7  # side / three-quarter: her head turned down to the baby
NEAR = ("arm_upper_r", "arm_lower_r")


def the_baby(style, view) -> BB.Baby:
    head, foot, _palm, _bend = BABY[style][view]
    # the face turns to her chest: back in the side view, up in the facing ones
    return BB.Baby(style, head, foot, BABY[style]["R"], "chest", up=1 if view == "side" or (
        style == "rounded" and view == "three_quarter") else -1)


def fitted(r, style) -> None:
    """The base's fitted top and hips as the plain drawing (in every view); no other presentations or beard."""
    for p in r.data["parts"]:
        if p["id"] in ("spine", "hips"):
            sw = p["swaps"]
            p["shapes"] = sw["woman"]["shapes"]
            for v in VIEWS:
                sw[v] = sw[f"woman@{v}"]
            for n in [n for n in sw if n.split("@")[0] in ("man", "woman")]:
                del sw[n]
            if p["id"] == "hips" and style != "rounded":  # inside the hem: the arms no longer cover the hips' corners
                for d in [p] + [sw[v] for v in VIEWS]:
                    for sh in d["shapes"]:
                        mid = sum(x for x, _y in sh["points"]) / len(sh["points"])
                        sh["points"] = [[mid + (x - mid) * 0.84, y] for x, y in sh["points"]]
        elif p["id"] == "jaw":
            for n in [n for n in p["swaps"] if n.startswith("beard")]:
                del p["swaps"][n]
        elif p["id"] == "eye_r":
            for n in [n for n in p["swaps"] if n.startswith("lashes")]:
                del p["swaps"][n]
    for k in ("gender", "beard"):
        r.data["variants"].pop(k, None)


def build(style: str):
    outfit = PB.Outfit(top="shirt", colours=COLOURS[style], legs_under=True)
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="bun")
    fitted(r, style)
    if style == "rounded":
        BB.forward(r, 11)
        parts = {p["id"]: p for p in r.data["parts"]}
        parts["arm_upper_l"]["swing"], parts["arm_lower_l"]["swing"] = 0.92, 0.35
    views = PB.ALL_VIEWS
    babies = {v: the_baby(style, v) for v in views}
    for pid, z, parent in (("baby", 15, "spine"), ("baby_head", 16, "baby")):
        r.part(pid, list(babies["side"].c), parent=parent, z=z)
        for v in views:
            b = babies[v]
            PB.into(r, "", v)
            if pid == "baby":
                b.wrap(r)
                continue
            b.head(r)
            b.fold(r)
            PB.into(r, "awake", v)
            b.head(r, "open")
            b.smile(r)
            b.fold(r)
        r.draw()
    # drawing-less: tells the gestures this hand is busy, so the other one waves
    parts = {p["id"]: p for p in r.data["parts"]}
    r.part("prop_hold", list(parts["hand_r"]["joint"]), parent="hand_r", z=23)
    pose = {v: BB.arm_pose(BB.joints_in(r, v, "r"), BABY[style][v][2], BABY[style][v][3]) for v in views}
    for pid, a in zip(NEAR, pose["side"]):
        parts[pid]["rest"], parts[pid]["swing"] = round(a, 2), 0
    parts["hand_r"]["swing"] = 0
    parts["head"]["rest"] = NOD
    r.data["views"]["front"]["head"]["rotate"] = -NOD
    for v in VIEWS:
        ps = r.data["views"][v]
        for pid, a, a0 in zip(NEAR, pose[v], pose["side"]):
            ps.setdefault(pid, {})["rotate"] = round(a - a0, 2)
        for pid in ("baby", "baby_head"):
            jx, jy = babies[v].c
            ps[pid] = {"swap": v, "joint_x": jx, "joint_y": jy}
            if v == "front" or style != "rounded":  # in the crook: over the upper arm, under the forearm
                ps[pid]["z"] = 20.2 if pid == "baby" else 20.4
    r.variant("baby", "feeding", swaps={})
    r.variant("baby", "awake", swaps={"baby_head": "awake"})
    r.data["description"] = (f"{style.capitalize()} mother breast-feeding a wrapped baby held at her chest, side view "
                             "facing right; three-quarter and front views; the near arm keeps the baby in every motion, "
                             "the far arm is free for gestures (a wave); variants baby (feeding, its eyes shut / "
                             "awake, it looks up at her and smiles), hair_style, skin_tone (mother and baby), "
                             "headwear; hair colour param.")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                                "night", "I2", "breast_feeding"))


if __name__ == "__main__":
    sys.exit(main())
