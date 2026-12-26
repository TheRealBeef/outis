#!/usr/bin/env python3
""""person" in every style (rounded, simple, professional).

The body, head, hair, face, proportions and variants live in ``_person_base.py`` (shared with every people role:
baby, child, older_person, teacher, cook ...); this item is the plain adult in the default outfit (shirt,
trousers, shoes). Variants: gender person / man / woman, hair_style short / cropped / long / curly / bun / bald,
skin_tone default + the 5 emoji tones, beard, headwear headscarf; hair colour = the catalogue hair param.

    python scripts/dev/assets/items/person.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/person.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/person.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="person", name="person", emoji="1F9D1", group="people_body", subgroup="person", kind="character",
            template="biped", size_cm=172, plan="upright", drawn="side", main="shirt", tier=1,
            tags=["person", "people", "human", "adult", "character"], aliases=["human", "adult"])
VIEWS = PB.VIEWS
PROPS = PB.ADULT


def build(style: str):
    return PB.build(style, META, preset="adult")


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
