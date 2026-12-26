#!/usr/bin/env python3
""""office worker" in every style (rounded, simple, professional) on the shared person body.

Body, head, hair, face, variants and joints come from ``_person_base.py`` (preset "adult"); this item adds the
outfit: a suit jacket to the hip over a light shirt (lapels + tie for person / man, an open-necked blouse V for
woman), grey trousers, shoes, and a briefcase held in the near hand (``prop`` on hand_r, the fist over its
handle). Variants: gender person / man / woman, hair_style, skin_tone default + the 5 emoji tones, beard,
headwear headscarf; hair colour = the catalogue hair param.

    python scripts/dev/assets/items/office_worker.py --variants               # sheets + variant grids, no save
    python scripts/dev/assets/items/office_worker.py --style simple --save    # save when the self-check is clear
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="office_worker", name="office worker", emoji="1F9D1 200D 1F4BC", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=172, plan="upright", drawn="side",
            main="shirt", tier=1,
            tags=["office worker", "office", "worker", "business", "businessperson", "suit", "briefcase", "people",
                  "job", "character"],
            aliases=["businessperson", "office_worker", "man_office_worker", "woman_office_worker"])
VIEWS = PB.VIEWS

JACKET = {"rounded": "#3d7be8", "simple": "#3f6fd0", "professional": "#34598f"}
TROUSERS = {"rounded": "#5d6470", "simple": "#636b78", "professional": "#666b74"}
LINE = {"rounded": "#143468", "simple": "#283f75", "professional": "#1f3556"}
TIE = {"rounded": "#e8443a", "simple": "#e8443a", "professional": "#c94a3f"}
COLLAR = {"simple": "#fff3dc", "professional": "#f8efdc"}
CASE = {"rounded": "#8a5a32", "simple": "#8a5a32", "professional": "#7a4a2a"}
CASE_WH = {"rounded": (34, 24), "simple": (28, 21), "professional": (36, 26)}


def WHITE(ctx: PB.Ctx) -> str:
    """The shirt / clasp light: rounded uses the eyes' catchlight white (no extra palette slot)."""
    return "#ffffff" if ctx.style == "rounded" else "$collar"


def suit(ctx: PB.Ctx) -> None:
    """Shirt opening, lapels and tie (person / man) or an open blouse V (woman) on the jacket front."""
    x0, x1, top, waist, hem = ctx.torso
    cx, cy, hrx, hry = ctx.head
    rd = ctx.style == "rounded"
    tie = ctx.gender != "woman"
    if rd:
        vtop = cy + hry - 1.5
    else:
        vtop = top - 4.5
    depth = (waist - vtop) * (0.5 if tie else 0.42)
    if ctx.view == "side":
        fx = x1 - {"rounded": 7.5, "simple": 6.5, "professional": 10.5}[ctx.style]
        if ctx.style == "professional":
            vtop = top - 0.5
        ctx.r.poly([[fx - 3.5, vtop], [fx + 3.5, vtop], [fx + 2.5, vtop + depth * 0.9], [fx - 2.5, vtop + depth * 0.9]],
                   WHITE(ctx), stroke="none")
        if tie:
            ctx.r.poly([[fx - 1.2, vtop + 1], [fx + 3.4, vtop + 1], [fx + 3.0, vtop + depth * 1.15],
                        [fx + 0.9, vtop + depth * 1.3], [fx - 1.2, vtop + depth * 1.15]], "$scarf", stroke="none")
        return
    c = cx + (1.0 if ctx.view == "three_quarter" else 0.0)
    tw = x1 - x0
    nw = tw * (0.2 if rd else 0.17) * (0.85 if ctx.view == "three_quarter" else 1.0)
    lw = nw * 1.55
    ctx.r.poly([[c - lw, vtop], [c + lw, vtop], [c, vtop + depth * 1.12]], "$shirt.shade", stroke="none")
    ctx.r.poly([[c - nw, vtop], [c + nw, vtop], [c, vtop + depth]], WHITE(ctx), stroke="none")
    if tie:
        kw = max(nw * 0.42, 2.6)
        bw = max(nw * 0.5, 3.0)
        ky = vtop + max(depth * 0.16, 4.6)
        ctx.r.poly([[c - kw, vtop + 0.5], [c + kw, vtop + 0.5], [c + kw * 0.6, ky], [c - kw * 0.6, ky]], "$scarf",
                   stroke="none")
        ctx.r.poly([[c - kw * 0.6, ky], [c + kw * 0.6, ky], [c + bw, vtop + depth * 1.25], [c, vtop + depth * 1.42],
                    [c - bw, vtop + depth * 1.25]], "$scarf", stroke="none")


def briefcase(ctx: PB.Ctx) -> None:
    """A briefcase hanging from the near fist: handle under the fist, the broad face in the side view, the edge
    seen from the front, foreshortened in three-quarter."""
    hx, hy, hr = ctx.hand
    w, h = CASE_WH[ctx.style]
    k = {"side": 1.0, "three_quarter": 0.62, "front": 0.36}[ctx.view]
    cw = w * k
    top = hy + hr * 0.55
    rd, simple, pro = ctx.style == "rounded", ctx.style == "simple", ctx.style == "professional"
    hw = min(max(w * 0.22, hr * 1.1), cw / 2 + 1) if ctx.view != "front" else cw / 2
    hw = min(hw, cw / 2)
    if hw < cw / 2 - 0.5:
        body = [[hx - hw, hy - hr * 0.2], [hx + hw, hy - hr * 0.2], [hx + hw, top], [hx + cw / 2, top],
                [hx + cw / 2, top + h], [hx - cw / 2, top + h], [hx - cw / 2, top], [hx - hw, top]]
    else:
        body = [[hx - cw / 2, hy - hr * 0.2], [hx + cw / 2, hy - hr * 0.2], [hx + cw / 2, top + h],
                [hx - cw / 2, top + h]]
    ctx.pen.shape(body, "$shoe", tight=True)
    if ctx.view == "front":
        return
    if simple:
        ctx.r.poly([[hx + cw / 2 - 1.2, top + h * 0.35], [hx + cw / 2 - 1.2, top + h - 1.2],
                    [hx - cw / 2 + cw * 0.35, top + h - 1.2]], "$shoe.shade", stroke="none")
    if pro:
        ctx.r.poly([[hx - cw / 2 + 1, top + h * 0.3], [hx + cw / 2 - 1, top + h * 0.3],
                    [hx + cw / 2 - 1, top + h * 0.3 + 2.4], [hx - cw / 2 + 1, top + h * 0.3 + 2.4]], "$shoe.shade",
                   stroke="none")
        ctx.r.poly([[hx - cw / 2 + 2.5, top + 2.2], [hx - cw / 2 + cw * 0.45, top + 2.2],
                    [hx - cw / 2 + cw * 0.42, top + 4.6], [hx - cw / 2 + 2.5, top + 4.6]], "$shoe.light",
                   stroke="none")
    pw, ph = max(cw * 0.18, 5.0 if not pro else 3.2), max(h * 0.16, 4.6 if not pro else 3.0)
    py = top + h * (0.3 if not rd else 0.28)
    ctx.r.poly([[hx - pw / 2, py - ph / 2], [hx + pw / 2, py - ph / 2], [hx + pw / 2, py + ph / 2],
                [hx - pw / 2, py + ph / 2]], WHITE(ctx), stroke="none")


def build(style: str):
    cols = {"shirt": JACKET[style], "trousers": TROUSERS[style], "line": LINE[style], "scarf": TIE[style],
            "shoe": CASE[style]}
    if style in COLLAR:
        cols["collar"] = COLLAR[style]
    outfit = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", collar=False,
                       colours=cols, details=suit, prop=briefcase, prop_behind=True)
    return PB.build(style, META, preset="adult", outfit=outfit)


def main(argv=None) -> int:
    return PB.main(build, META, argv)


if __name__ == "__main__":
    sys.exit(main())
