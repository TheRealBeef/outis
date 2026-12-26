"""Shared finish for the hand glyphs (thumbs_up, waving_hand, index_pointing_up): drawn face-on (front, the
same flat glyph in every view) and an effect anchor (asset.wear) so ``attach {"to": "<person>"}`` floats the
hand up beside the head; one description sentence for it.
"""
from __future__ import annotations

from outis_anim import bounds

VIEWS = ("front", "side", "three_quarter")


def finish(r, fit=0.6):
    """Views + the effect anchor: the hand stands up beside the head's top on the viewer's right, about ``fit`` x
    the head's width wide. Call after ground() and the drawing (bounds of the rest drawing)."""
    for v in VIEWS:
        r.view(v, {})
    x0, y0, x1, y1 = bounds(r.shapes())
    w, h = x1 - x0, y1 - y0
    r.wear("head", "top", fit=fit, fit_to="head", spot=((x0 + x1) / 2 - 0.85 * w, 0.12 * h), pid="wear")
    return r


def effect_text(r):
    """The attach sentence for the description (after finish())."""
    return (r.wear_text().replace("Wearable", "Effect").replace("puts it on", "floats it up beside the head")
            + " Or attach it near a hand (part hand_r, point top).")
