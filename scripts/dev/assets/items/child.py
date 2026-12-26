#!/usr/bin/env python3
""""child" in every style (rounded, simple, professional) on the shared person body.

Body, head, hair, face, variants and joints come from ``_person_base.py`` (preset "child": shorter legs and torso,
bigger head share); this item adds the outfit: a bright tee with a stripe (rounded yellow = the headscarf slot, others cream),
shorts, shoes. No held prop (a plain child; every hand motion stays free). Variants: gender person / man / woman (+ the catalogue's boy / girl as
the same drawings), hair_style, skin_tone default + the 5 emoji tones, headwear headscarf; hair colour = the
catalogue hair param. No beard (the base drops it for the young presets).

    python scripts/dev/assets/items/child.py --variants               # check sheets + variant grids, no save
    python scripts/dev/assets/items/child.py --style simple --save    # save when the self-check is clear
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="child", name="child", emoji="1F9D2", group="people_body", subgroup="person", kind="character",
            template="biped", size_cm=122, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["child", "kid", "people", "human", "young", "character"], aliases=["kid"])
VIEWS = PB.VIEWS

TEE = {"rounded": "#e8443a", "simple": "#e8443a", "professional": "#c94a3f"}
SHORTS = {"rounded": "#3d6fd8", "simple": "#4a6fb0", "professional": "#2c4c7c"}
STRIPE = {"rounded": "#ffd23f", "simple": "#fff3dc", "professional": "#f8efdc"}
LINE = {"rounded": "#6a2018", "simple": "#7a2a22", "professional": "#5a221d"}


def stripe(ctx: PB.Ctx) -> None:
    """A light band across the chest, inset from the torso's sides (a kid's striped tee)."""
    x0, x1, top, waist, hem = ctx.torso
    h = waist - top
    inset = {"rounded": 0.07 if ctx.view == "side" else 0.12, "simple": 0.1,
             "professional": 0.12}[ctx.style] * (x1 - x0)
    if ctx.gender == "woman" and ctx.style != "professional":
        inset *= 1.2
    yc = top + h * (0.5 if ctx.style == "rounded" else 0.42)
    bh = max(h * {"rounded": 0.24, "simple": 0.2}.get(ctx.style, 0.17), 4.0)
    pts = [[x0 + inset, yc - bh / 2], [x1 - inset, yc - bh / 2], [x1 - inset, yc + bh / 2], [x0 + inset, yc + bh / 2]]
    ctx.pen.shape(pts, "$scarf" if ctx.style == "rounded" else "$stripe", tight=True, stroke="none")


def build(style: str):
    outfit = PB.Outfit(top="tee", bottom="shorts", shoes="shoes",
                       colours={"shirt": TEE[style], "trousers": SHORTS[style], "line": LINE[style],
                                **({"scarf": STRIPE[style]} if style == "rounded" else {"stripe": STRIPE[style]})},
                       details=stripe)
    return PB.build(style, META, preset="child", outfit=outfit)


if __name__ == "__main__":
    sys.exit(PB.main(build, META))
