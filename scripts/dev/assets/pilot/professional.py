#!/usr/bin/env python3
"""PILOT REFERENCE ONLY: built under the pre-freeze style sheets; the packs it saved were deleted. Rebuild
items with one builder per item for all styles (Making assets guide); read this for geometry.  the
professional-style pilot assets, built with the asset prompt (Manual/Agent/Guides/ Making assets: silhouette
first, style proportions, template joints, overlaps at joints, shade regions, views / states / variants,
real size, check sheet). One builder function per item; the rabbit is the worked example (now
scripts/dev/assets/items/rabbit.py).

    python scripts/dev/assets/pilot/professional.py                    # build all, check sheets, save clean ones
    python scripts/dev/assets/pilot/professional.py --item person --no-save

Rig coords: facing right, y down, ground y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
Style render options come from resources/assets/styles/professional.json (never copied here).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

STYLE = "professional"


def rr(x, y, w, h, r):
    """Rounded rectangle path (top-left x, y; size w, h; corner radius r)."""
    r = min(r, w / 2, h / 2)
    return (f"M{x + r},{y} H{x + w - r} A{r},{r} 0 0 1 {x + w},{y + r} V{y + h - r} A{r},{r} 0 0 1 {x + w - r},{y + h}"
            f" H{x + r} A{r},{r} 0 0 1 {x},{y + h - r} V{y + r} A{r},{r} 0 0 1 {x + r},{y} Z")


def views(r: Rig, name: str, z=None) -> Rig:
    """View ``name``: every part with a drawing of that name swaps to it (``z``: {part: z | {z, rotate}})."""
    pose = {}
    for p in r.data["parts"]:
        if name in (p.get("swaps") or {}):
            extra = (z or {}).get(p["id"])
            pose[p["id"]] = {"swap": name, **(extra if isinstance(extra, dict) else
                                              {"z": extra} if extra is not None else {})}
    return r.view(name, pose)


# ── person (biped) ────────────────────────────────────────────────────────

SKIN, HAIR, SHIRT, TROUSERS, SHOE = "#e2b393", "#4a4048", "#3d7cc9", "#41597a", "#574d57"


def _hair_front(r: Rig, cx: float, back: float, name: str) -> None:
    """Front (back = 0) / three-quarter (back > 0: the far side shows more of the back of the head) forms of the
    hair variants, as "<variant>@<view>" drawings of the hair part."""
    L, R_ = cx - 13.5 - back, cx + 13.5
    r.draw(name).path(f"M{L},-156 C{L - 1},-168 {cx - 7},-174 {cx},-174 C{cx + 7},-174 {R_ + 1},-168 {R_},-156 "
                      f"C{R_ - 3},-163 {cx + 5},-166 {cx},-166 C{cx - 5},-166 {L + 2},-163 {L},-156 Z", "$hair").draw()
    v = name
    r.draw(f"long@{v}").path(f"M{L},-156 C{L - 1},-168 {cx - 7},-174 {cx},-174 C{cx + 7},-174 {R_ + 1},-168 {R_},-156 "
                             f"L{R_ + 1.5},-136 C{R_ - 1},-133 {R_ - 4},-134 {R_ - 5},-137 L{R_ - 3},-153 "
                             f"C{R_ - 5},-163 {L + 5},-163 {L + 3},-153 L{L + 5},-137 C{L + 4},-134 {L + 1},-133 "
                             f"{L - 1.5},-136 Z", "$hair").draw()
    r.draw(f"curly@{v}").path(f"M{L - 1},-154 C{L - 4},-160 {L - 1},-166 {L + 3},-167 C{L + 3},-173 {cx - 4},-176 "
                              f"{cx},-174 C{cx + 4},-177 {R_ - 2},-174 {R_ - 3},-168 C{R_ + 2},-167 {R_ + 4},-160 "
                              f"{R_ + 1},-154 C{R_ - 2},-162 {cx + 5},-165 {cx},-165 C{cx - 5},-165 {L + 2},-162 "
                              f"{L - 1},-154 Z", "$hair").draw()
    r.draw(f"bald@{v}").path(f"M{L + 0.6},-163 C{L - 0.6},-158 {L},-153 {L + 2.2},-150 C{L + 2.2},-154 {L + 2.4},-159 "
                             f"{L + 3},-163 Z", "$hair")
    if not back:
        r.path(f"M{R_ - 0.6},-163 C{R_ + 0.6},-158 {R_},-153 {R_ - 2.2},-150 C{R_ - 2.2},-154 {R_ - 2.4},-159 "
               f"{R_ - 3},-163 Z", "$hair")
    r.draw()
    r.draw(f"headscarf@{v}").path(f"M{L - 2},-140 C{L - 4},-152 {L - 3},-170 {cx},-177 C{R_ + 3},-170 {R_ + 4},-152 "
                                  f"{R_ + 2},-140 L{R_ - 3},-140 C{R_ - 2},-151 {R_ - 2},-163 {cx},-167 "
                                  f"C{L + 2},-163 {L + 2},-151 {L + 3},-140 Z", "$scarf")
    r.path(f"M{L - 2},-142 C{cx - 6},-133 {cx + 6},-133 {R_ + 2},-142 L{R_ + 2},-137 C{cx + 6},-128 {cx - 6},-128 "
           f"{L - 2},-137 Z", "$scarf").draw()


def person() -> Rig:
    """Office explainer person (geometric): accent shirt, slate-navy trousers, small dot eyes; side, three-quarter
    and front views; variants gender / hair_style / beard / headwear, each drawn for every view."""
    r = Rig("Person", "biped", colours={"skin": SKIN, "hair": HAIR, "shirt": SHIRT, "trousers": TROUSERS,
                                        "shoe": SHOE, "eye": "#2d2a32", "collar": "#cfd6de", "scarf": "#d98c52"})
    r.asset(id="person", name="person", emoji="1F9D1", group="people_body", subgroup="person", style=STYLE,
            kind="character", template="biped", size_cm=172, drawn="side", main="shirt", tier=1,
            tags=["person", "people", "office", "worker", "human"], aliases=["human", "office worker"])
    r.part("hips", [0, -86], std="hips", z=0).path(rr(-14, -97, 27, 19, 6), "$trousers")
    r.draw("front").path(rr(-15, -97, 30, 19, 6), "$trousers").draw()
    r.draw("tq").path(rr(-14, -97, 29, 19, 6), "$trousers").draw()
    r.part("spine", [0, -92], parent="hips", std="spine", z=5)
    r.path("M-13,-136 C-13,-142 -9,-144 -4,-144 L6,-144 C11,-144 13,-141 13,-136 L11,-91 C11,-87 9,-85 6,-85 "
           "L-7,-85 C-10,-85 -12,-87 -12,-91 Z", "$shirt")
    r.poly([[5, -144], [11, -144], [9, -137]], "$collar")
    r.draw("front").path("M-17,-137 C-17,-142 -14,-144 -10,-144 L10,-144 C14,-144 17,-142 17,-137 L14,-90 "
                         "C14,-87 12,-85 9,-85 L-9,-85 C-12,-85 -14,-87 -14,-90 Z", "$shirt")
    r.poly([[-6, -144], [6, -144], [0, -135]], "$collar").draw()
    r.draw("tq").path("M-14,-137 C-14,-142 -11,-144 -7,-144 L9,-144 C13,-144 16,-142 16,-137 L13,-90 "
                      "C13,-87 11,-85 8,-85 L-9,-85 C-12,-85 -13,-87 -13,-90 Z", "$shirt")
    r.poly([[2, -144], [12, -144], [7, -135]], "$collar").draw()
    r.part("neck", [2, -142], parent="spine", std="neck", z=1).capsule([2, -140], [3, -149], 4.2, 4.2, "$skin.shade")
    r.draw("front").capsule([0, -140], [0, -149], 4.2, 4.2, "$skin.shade").draw()
    r.draw("tq").capsule([2, -140], [2, -149], 4.2, 4.2, "$skin.shade").draw()
    r.part("head", [3, -147], parent="neck", std="head", z=6).circle(4, -158, 13, "$skin")
    r.circle(16.2, -156.5, 2.6, "$skin")
    r.draw("front").circle(0, -158, 13, "$skin").circle(-13, -157, 3, "$skin").circle(13, -157, 3, "$skin")
    r.line([[-3, -150], [3, -150]], "$eye", 1.6, smooth=False).draw()
    r.draw("tq").circle(3, -158, 13, "$skin").circle(-9.5, -157, 3, "$skin").circle(15.5, -156, 2.6, "$skin")
    r.line([[7, -150], [11, -150]], "$eye", 1.6, smooth=False).draw()
    r.part("eye_r", [11, -160], parent="head", std="eye_r", z=9).circle(11, -160, 1.8, "$eye")
    r.draw("front").circle(-4.5, -160, 1.8, "$eye").circle(4.5, -160, 1.8, "$eye").draw()
    r.draw("tq").circle(4, -160, 1.8, "$eye").circle(11.5, -160, 1.8, "$eye").draw()
    r.draw("closed").line([[9.2, -160], [12.8, -160]], "$eye", 1.4, smooth=False).draw()
    r.draw("closed@front").line([[-6.3, -160], [-2.7, -160]], "$eye", 1.4, smooth=False)
    r.line([[2.7, -160], [6.3, -160]], "$eye", 1.4, smooth=False).draw()
    r.draw("closed@three_quarter").line([[2.2, -160], [5.8, -160]], "$eye", 1.4, smooth=False)
    r.line([[9.7, -160], [13.3, -160]], "$eye", 1.4, smooth=False).draw()
    r.part("hair", [2, -166], parent="head", std="hair", z=8)
    r.path("M-11,-150 C-15,-160 -10,-173 3,-173 C12,-173 18,-168 17.5,-163 C12,-166 5,-165 1,-162 "
           "C-2,-159 -3,-154 -5,-149 Z", "$hair")
    r.draw("long").path("M-12,-134 C-17,-152 -12,-173 3,-173 C12,-173 18,-168 17.5,-163 C12,-166 5,-165 1,-162 "
                        "C-1,-156 -1,-146 -3,-134 Z", "$hair").draw()
    r.draw("headscarf").path("M16,-165 C12,-172 2,-176 -6,-172 C-16,-166 -17,-148 -14,-134 C-4,-130 7,-131 13,-136 "
                             "C12,-141 9,-145 7,-147 C5,-152 4,-158 7,-163 C10,-165 13,-165 16,-165 Z", "$scarf").draw()
    r.draw("curly").path("M-12,-150 C-18,-156 -16,-166 -10,-169 C-8,-176 2,-178 6,-174 C12,-177 19,-171 17,-165 "
                         "C20,-161 16,-159 14,-162 C10,-164 5,-164 1,-161 C-2,-158 -2,-154 -5,-149 C-8,-146 -12,-147 "
                         "-12,-150 Z", "$hair").draw()
    r.draw("bald").path("M-8.5,-162 C-10.5,-156 -9.5,-151 -6,-148 C-6.5,-152 -6.5,-157 -5,-161 Z", "$hair").draw()
    _hair_front(r, 0, 0, "front")
    _hair_front(r, 3, 2.5, "tq")
    r.part("jaw", [8, -148], parent="head", std="jaw", z=7).draw("front").draw("tq").draw()
    r.draw("beard").path("M-2,-155 C-1,-148 4,-143 10,-143 C15,-143 18,-147 17,-151 C14,-149 11,-149 8,-150 "
                         "C5,-150 3,-153 2,-156 Z", "$hair").draw()
    for v, cx, w in (("front", 0, 12), ("tq", 3.5, 11.5)):
        r.draw(f"beard@{v}").path(f"M{cx - w},-155 C{cx - w},-143 {cx - 6},-139 {cx},-139 C{cx + 6},-139 "
                                  f"{cx + w + 0.5},-143 {cx + w + 0.5},-155 C{cx + 8},-149 {cx + 4},-147.5 {cx},-147.5 "
                                  f"C{cx - 4},-147.5 {cx - 8},-149 {cx - w},-155 Z", "$hair").draw()
    for s, z in (("l", -20), ("r", 20)):
        sh = ".shade" if s == "l" else ""
        dx = -3 if s == "l" else 1
        fx = -16.5 if s == "l" else 16.5
        fo = -1 if s == "l" else 1
        tx = -12.5 if s == "l" else 10.5
        r.part(f"arm_upper_{s}", [dx, -137], parent="spine", std=f"arm_upper_{s}", z=z)
        r.capsule([dx, -137], [dx + 1, -113], 5.4, 4.7, f"$shirt{sh}")
        r.draw("front").capsule([fx, -137], [fx + fo * 1.5, -113], 5.4, 4.7, "$shirt").draw()
        r.draw("tq").capsule([tx, -137], [tx + 1, -113], 5.4, 4.7, f"$shirt{sh}").draw()
        r.part(f"arm_lower_{s}", [dx + 1, -113], parent=f"arm_upper_{s}", std=f"arm_lower_{s}", z=z + 1)
        r.capsule([dx + 1, -113], [dx + 1.6, -94], 4.7, 4.0, f"$shirt{sh}")
        r.draw("front").capsule([fx + fo * 1.5, -113], [fx + fo * 2.2, -94], 4.7, 4.0, "$shirt").draw()
        r.draw("tq").capsule([tx + 1, -113], [tx + 1.6, -94], 4.7, 4.0, f"$shirt{sh}").draw()
        r.part(f"hand_{s}", [dx + 1.6, -94], parent=f"arm_lower_{s}", std=f"hand_{s}", z=z + 2)
        if s == "r":
            r.capsule([dx + 1.6, -94], [dx + 2.6, -88], 3.9, 3.5, "$skin")
        else:
            r.capsule([dx + 1.6, -94], [dx + 2, -91], 3.6, 3.3, "$skin.shade")
        r.draw("front").capsule([fx + fo * 2.2, -94], [fx + fo * 2.6, -88], 3.9, 3.5, "$skin").draw()
        r.draw("tq").capsule([tx + 1.6, -94], [tx + 2.6, -88], 3.9, 3.5, f"$skin{sh}").draw()
        lx = -2.5 if s == "l" else 2.5
        fl = -7 if s == "l" else 7
        tl = -4 if s == "l" else 5
        r.part(f"leg_upper_{s}", [lx, -84], parent="hips", std=f"leg_upper_{s}", z=z - 5 if s == "l" else 2)
        r.capsule([lx, -84], [lx, -43], 7.4, 6.4, f"$trousers{sh}")
        r.draw("front").capsule([fl, -84], [fl, -43], 7.4, 6.4, "$trousers").draw()
        r.draw("tq").capsule([tl, -84], [tl, -43], 7.4, 6.4, f"$trousers{sh}").draw()
        r.part(f"leg_lower_{s}", [lx, -43], parent=f"leg_upper_{s}", std=f"leg_lower_{s}", z=z - 4 if s == "l" else 3)
        r.capsule([lx, -43], [lx, -7], 6.4, 5.4, f"$trousers{sh}")
        r.draw("front").capsule([fl, -43], [fl, -7], 6.4, 5.4, "$trousers").draw()
        r.draw("tq").capsule([tl, -43], [tl, -7], 6.4, 5.4, f"$trousers{sh}").draw()
        r.part(f"foot_{s}", [lx, -7], parent=f"leg_lower_{s}", std=f"foot_{s}", z=z - 3 if s == "l" else 4)
        r.capsule([lx - 3, -4.5], [lx + 10, -4.5], 4.5, 4.5, f"$shoe{sh}")
        r.draw("front").ellipse(fl + (1 if s == "r" else -1), -4.5, 6.5, 4.5, "$shoe").draw()
        r.draw("tq").capsule([tl - 1, -4.5], [tl + 6, -4.5], 4.5, 4.5, f"$shoe{sh}").draw()
    r.variant("gender", "man", colours={})
    r.variant("gender", "woman", swaps={"hair": "long"})
    r.variant("hair_style", "curly", swaps={"hair": "curly"})
    r.variant("hair_style", "bald", swaps={"hair": "bald"})
    r.variant("beard", "beard", swaps={"jaw": "beard"})
    r.variant("headwear", "headscarf", swaps={"hair": "headscarf"})
    r.data["description"] = ("Professional (explainer) person, geometric, side view facing right; three-quarter and "
                             "front views; variants gender / hair_style / beard / headwear in every view; skin_tone "
                             "and hair_colour params.")
    # front: the idle's side spread (upper arms -7 / +8, forearms -12 / -8 degrees) cancelled, so both arms
    # hang mirrored as drawn
    front_z = {"arm_upper_l": {"z": 20, "rotate": -8}, "arm_lower_l": {"z": 21, "rotate": 8}, "hand_l": 22,
               "leg_upper_l": 2, "leg_lower_l": 3, "foot_l": 4, "arm_upper_r": {"rotate": 7},
               "arm_lower_r": {"rotate": 12}}
    views(r, "front", front_z)
    return views(r, "tq")


# ── quadrupeds ────────────────────────────────────────────────────────────

def quad_legs(r: Rig, *, fx, hx, sh_y, hip_y, leg, thigh, upper="$fur", lower="$fur", paw=None, far=(6, -2),
              front=(9, 20), hock=5, paw_len=1.6, sock=None, sock_share=0.34, front_top=None):
    """Four tapered legs on chest / hips (quadruped template joints): fx / hx = front / hind leg x, sh_y / hip_y
    = shoulder / hip joint y, leg = leg radius at the top (tapers to 0.8 at the paw), thigh = (rx, ry) of the
    haunch. Far side (_l) in the shade tone, offset ``far``. ``sock``: colour of the lower ``sock_share`` of the
    legs and the paws. Front view: front legs at +-front[0] from ``front_top`` (default the shoulder) down, one
    rounded mitt per paw; hind paws at +-front[1]."""
    paw = paw or lower
    tip = leg * 0.8
    ft = sh_y if front_top is None else front_top
    for s in ("l", "r"):
        dx, dy = far if s == "l" else (0, 0)
        sh = ".shade" if s == "l" else ""
        z = -20 if s == "l" else 20
        u, lo, pw = (c + sh for c in (upper, lower, paw))
        sk = (sock + sh) if sock else None
        sgn = -1 if s == "l" else 1
        x, y = fx + dx, sh_y + dy
        knee = y / 2
        top_sock = -abs(sh_y) * sock_share
        r.part(f"arm_upper_{s}", [x, y], parent="chest", std=f"arm_upper_{s}", z=z)
        r.capsule([x, y], [x + 1, knee], leg + 1, leg * 0.9, u)
        r.draw("front").capsule([sgn * front[0], ft], [sgn * front[0], ft / 2], leg + 0.6, leg * 0.9, upper).draw()
        r.part(f"arm_lower_{s}", [x + 1, knee], parent=f"arm_upper_{s}", std=f"arm_lower_{s}", z=z + 1)
        r.capsule([x + 1, knee], [x + 1.5, -tip], leg * 0.9, tip, lo)
        if sk:
            r.capsule([x + 1.35, top_sock], [x + 1.5, -tip], tip * 1.02, tip * 1.02, sk)
        r.draw("front").capsule([sgn * front[0], ft / 2], [sgn * front[0], -tip * 1.5], leg * 0.9, tip, lower)
        if sock:
            r.capsule([sgn * front[0], top_sock * 0.8], [sgn * front[0], -tip * 1.5], tip * 1.02, tip * 1.02, sock)
        r.draw()
        r.part(f"hand_{s}", [x + 1.5, -tip], parent=f"arm_lower_{s}", std=f"hand_{s}", z=z + 2)
        r.capsule([x + 1, -tip], [x + 1.5 + leg * paw_len, -tip], tip, tip, sk or pw)
        r.draw("front").ellipse(sgn * front[0], -tip * 0.95, tip * 1.45, tip * 0.95, sock or paw).draw()
        x, y = hx + dx, hip_y + dy
        r.part(f"leg_upper_{s}", [x, y], parent="hips", std=f"leg_upper_{s}", z=z)
        if s == "r":
            r.ellipse(x - 2.5, y + thigh[1] * 0.45, thigh[0] + 1.5, thigh[1] + 1.5, upper + ".shade")
        r.ellipse(x, y + thigh[1] * 0.4, thigh[0], thigh[1], u)
        ky = y + thigh[1] * 1.25
        r.draw("front").draw()
        r.part(f"leg_lower_{s}", [x - hock, ky], parent=f"leg_upper_{s}", std=f"leg_lower_{s}", z=z + 1)
        r.capsule([x - hock, ky], [x - hock * 0.4, -tip], leg * 0.9, tip, lo)
        if sk:
            r.capsule([x - hock * 0.45, top_sock], [x - hock * 0.4, -tip], tip * 1.02, tip * 1.02, sk)
        r.draw("front").draw()
        r.part(f"foot_{s}", [x - hock * 0.4, -tip], parent=f"leg_lower_{s}", std=f"foot_{s}", z=z + 2)
        r.capsule([x - hock * 0.4 - 1, -tip], [x - hock * 0.4 + leg * paw_len, -tip], tip, tip, sk or pw)
        r.draw("front").ellipse(sgn * front[1], -tip * 0.95, tip * 1.55, tip * 0.95, sock or paw).draw()
    return r


QUAD_FRONT_Z = {"arm_upper_l": 20, "arm_lower_l": 21, "hand_l": 22, "foot_l": 3, "foot_r": 3, "tail_1": -10,
                "tail_2": -11, "tail_3": -12, "ear_l": 8}

PALE = "#cfd6de"  # light fur / bellies (white would melt into the light page)


def fox() -> Rig:
    """Front view sits (paws together, tail round the feet)."""
    r = Rig("Fox", "quadruped", colours={"fur": "#c98552", "belly": PALE, "sock": "#4a3a35", "sock_shade": "#4a3a35",
                                         "eye": "#2d2a32", "nose": "#4a3a35"})
    r.asset(id="fox", name="fox", emoji="1F98A", group="animals_nature", subgroup="animal-mammal", style=STYLE,
            kind="creature", template="quadruped", size_cm=45, drawn="side", main="fur", tier=1,
            tags=["fox", "animal", "mammal", "wild"])
    Y = -12
    r.part("hips", [-30, -52 + Y], std="hips", z=0).ellipse(-31, -48 + Y, 26, 16, "$fur.shade")
    r.ellipse(-30, -51 + Y, 27, 16, "$fur")
    r.draw("front").ellipse(0, -24, 22, 22, "$fur.shade")
    r.capsule([14, -9], [30, -7], 8, 6.5, "$fur").circle(33, -7, 6, "$belly").draw()
    r.part("chest", [6, -54 + Y], parent="hips", std="chest", z=2).ellipse(7, -50 + Y, 26, 16, "$fur.shade")
    r.ellipse(8, -54 + Y, 27, 16, "$fur").ellipse(29, -50 + Y, 8.5, 12.5, "$belly", rotate=-15)
    r.draw("front").ellipse(0, -46, 16, 28, "$fur").ellipse(0, -46, 8.5, 21, "$belly").draw()
    r.part("head", [30, -64 + Y], parent="chest", std="head", z=6).capsule([28, -62 + Y], [40, -72 + Y], 8, 9, "$fur")
    r.circle(44, -78 + Y, 14, "$fur").poly([[48, -89 + Y], [76, -77 + Y], [70, -72 + Y], [48, -68 + Y]], "$fur")
    r.poly([[35, -77 + Y], [52, -74 + Y], [69, -72.6 + Y], [50, -68.5 + Y], [40, -67 + Y]], "$belly", smooth=True)
    r.circle(75, -77 + Y, 3.4, "$nose")
    r.draw("front").circle(0, -86, 15, "$fur").poly([[-15, -86], [0, -69], [15, -86], [0, -78]], "$belly")
    r.circle(0, -73, 3.4, "$nose").draw()
    r.part("eye_r", [52, -82 + Y], parent="head", std="eye_r", z=9).circle(52, -82 + Y, 2.4, "$eye")
    r.draw("front").circle(-6, -88, 2.3, "$eye").circle(6, -88, 2.3, "$eye").draw()
    r.draw("closed").line([[49.5, -82 + Y], [54.5, -82 + Y]], "$eye", 1.8, smooth=False).draw()
    r.draw("closed@front").line([[-8.5, -88], [-3.5, -88]], "$eye", 1.8, smooth=False)
    r.line([[3.5, -88], [8.5, -88]], "$eye", 1.8, smooth=False).draw()
    r.part("ear_l", [36, -88 + Y], parent="head", std="ear_l", z=3)
    r.poly([[30, -88 + Y], [33, -110 + Y], [44, -91 + Y]], "$fur.shade")
    r.draw("front").poly([[6, -97], [14, -117], [16, -91]], "$fur")
    r.poly([[9, -98], [13.5, -110], [14, -95]], "$sock").draw()
    r.part("ear_r", [42, -88 + Y], parent="head", std="ear_r", z=8)
    r.poly([[36, -89 + Y], [42, -112 + Y], [51, -90 + Y]], "$fur").poly([[40, -90 + Y], [42.5, -104 + Y], [47, -91 + Y]],
                                                                       "$sock")
    r.draw("front").poly([[-6, -97], [-14, -117], [-16, -91]], "$fur")
    r.poly([[-9, -98], [-13.5, -110], [-14, -95]], "$sock").draw()
    r.part("tail_1", [-52, -56 + Y], parent="hips", std="tail_1", z=-4)
    r.capsule([-52, -56 + Y], [-74, -50 + Y], 8, 11, "$fur")
    r.draw("front").draw()
    r.part("tail_2", [-74, -50 + Y], parent="tail_1", std="tail_2", z=-5)
    r.capsule([-74, -50 + Y], [-94, -38 + Y], 11, 9, "$fur").circle(-97, -36 + Y, 8.5, "$belly")
    r.draw("front").draw()
    quad_legs(r, fx=20, hx=-32, sh_y=-46 + Y, hip_y=-52 + Y, leg=4.2, thigh=(12, 15), sock="$sock", far=(6, -2),
              front=(5.5, 15), front_top=-40)
    r.data["description"] = ("Professional (explainer) fox, geometric, side view facing right; front view sitting "
                             "(paws together, tail round the feet).")
    return views(r, "front", QUAD_FRONT_Z)


def dog() -> Rig:
    """Dog: sturdy body, square muzzle, floppy ear, tail up; tan with a pale chest and an accent collar."""
    r = Rig("Dog", "quadruped", colours={"fur": "#b98a5e", "belly": PALE, "ear": "#7a5a3e", "collar": "#3d7cc9",
                                         "nose": "#3a3036"})
    r.asset(id="dog", name="dog", emoji="1F415", group="animals_nature", subgroup="animal-mammal", style=STYLE,
            kind="creature", template="quadruped", size_cm=60, drawn="side", main="fur", tier=1,
            tags=["dog", "animal", "mammal", "pet"])
    r.part("hips", [-30, -60], std="hips", z=0).ellipse(-31, -57, 26, 20, "$fur.shade").ellipse(-30, -60, 27, 20, "$fur")
    r.draw("front").ellipse(0, -54, 26, 21, "$fur.shade").draw()
    r.part("chest", [6, -62], parent="hips", std="chest", z=2).ellipse(7, -59, 29, 22, "$fur.shade")
    r.ellipse(8, -63, 30, 22, "$fur").ellipse(30, -58, 10, 15, "$belly", rotate=-15)
    r.draw("front").capsule([0, -66], [0, -82], 11, 10, "$fur").ellipse(0, -58, 22, 24, "$fur")
    r.ellipse(0, -53, 11, 17, "$belly")
    r.path("M-11,-80 C-6,-75 6,-75 11,-80 L11.5,-75 C6,-69.5 -6,-69.5 -11.5,-75 Z", "$collar").draw()
    r.part("head", [30, -76], parent="chest", std="head", z=6).circle(44, -92, 16, "$fur")
    r.path(rr(48, -98, 28, 19, 8), "$fur").circle(75, -95, 4.2, "$nose")
    r.path("M27,-80 C31,-74 37,-71 43,-71 L42,-66 C35,-66 28,-70 24,-76 Z", "$collar")
    r.draw("front").circle(0, -94, 17, "$fur").path(rr(-10, -91, 20, 15, 7), "$belly").circle(0, -88, 4.2, "$nose")
    r.draw()
    r.part("eye_r", [52, -100], parent="head", std="eye_r", z=9).circle(52, -100, 2.6, "$nose")
    r.draw("front").circle(-7, -98, 2.5, "$nose").circle(7, -98, 2.5, "$nose").draw()
    r.draw("closed").line([[49.5, -100], [54.5, -100]], "$nose", 1.8, smooth=False).draw()
    r.draw("closed@front").line([[-9.5, -98], [-4.5, -98]], "$nose", 1.8, smooth=False)
    r.line([[4.5, -98], [9.5, -98]], "$nose", 1.8, smooth=False).draw()
    r.part("ear_l", [44, -104], parent="head", std="ear_l", z=3).draw("front")
    r.capsule([14, -104], [19, -84], 6.5, 5.5, "$ear").draw()
    r.part("ear_r", [40, -104], parent="head", std="ear_r", z=8).capsule([40, -104], [34, -82], 7, 6, "$ear")
    r.draw("front").capsule([-14, -104], [-19, -84], 6.5, 5.5, "$ear").draw()
    r.part("tail_1", [-54, -70], parent="hips", std="tail_1", z=-4).capsule([-54, -70], [-66, -86], 5, 4.5, "$fur")
    r.draw("front").draw()
    r.part("tail_2", [-66, -86], parent="tail_1", std="tail_2", z=-5).capsule([-66, -86], [-70, -102], 4.5, 3.5, "$fur")
    r.draw("front").draw()
    quad_legs(r, fx=22, hx=-32, sh_y=-54, hip_y=-60, leg=5.2, thigh=(13, 17), far=(6, -2), front=(10, 18))
    r.data["gait"] = "walk"
    r.data["description"] = "Professional (explainer) dog, geometric, side view facing right; front view; accent collar."
    return views(r, "front", QUAD_FRONT_Z)


def cat() -> Rig:
    """Cat: compact body, round head low on the shoulders, upright ears, long tail curving up; slate grey, pale
    muzzle, tapered legs. Front view: tail curled round the feet."""
    r = Rig("Cat", "quadruped", colours={"fur": "#6f7c8a", "belly": PALE, "inner": "#d4a596", "eye": "#2d2a32"})
    r.asset(id="cat", name="cat", emoji="1F408", group="animals_nature", subgroup="animal-mammal", style=STYLE,
            kind="creature", template="quadruped", size_cm=30, drawn="side", main="fur", tier=1,
            tags=["cat", "animal", "mammal", "pet"], aliases=["kitten"])
    r.part("hips", [-26, -40], std="hips", z=0).ellipse(-26, -37.5, 21, 15, "$fur.shade").ellipse(-25, -40, 22, 15, "$fur")
    r.draw("front").ellipse(0, -34, 20, 16, "$fur.shade")
    r.capsule([6, -3.4], [17, -3.6], 3.4, 3.4, "$fur").capsule([17, -3.6], [23, -10], 3.4, 3, "$fur").draw()
    r.part("chest", [4, -42], parent="hips", std="chest", z=2).ellipse(3, -40.5, 23, 15, "$fur.shade")
    r.ellipse(4, -43, 24, 15, "$fur").capsule([16, -44], [22, -50], 8, 8, "$fur")
    r.draw("front").ellipse(0, -42, 16, 19, "$fur").ellipse(0, -38, 8, 13, "$belly").draw()
    hx, hy = -4, 5
    r.part("head", [22 + hx, -50 + hy], parent="chest", std="head", z=6)
    r.circle(34 + hx, -64 + hy, 13, "$fur")
    r.ellipse(43 + hx, -59 + hy, 6.5, 5, "$belly").circle(47.5 + hx, -62 + hy, 2.2, "$inner")
    r.draw("front").circle(0, -64, 15, "$fur").ellipse(0, -56, 7.5, 5.5, "$belly").circle(0, -59, 2.2, "$inner").draw()
    r.part("eye_r", [40 + hx, -67 + hy], parent="head", std="eye_r", z=9).ellipse(40 + hx, -67 + hy, 1.9, 2.6, "$eye")
    r.draw("front").ellipse(-6, -66, 1.9, 2.6, "$eye").ellipse(6, -66, 1.9, 2.6, "$eye").draw()
    r.draw("closed").line([[38 + hx, -67 + hy], [42.5 + hx, -66.5 + hy]], "$eye", 1.6, smooth=False).draw()
    r.draw("closed@front").line([[-8.3, -66], [-3.7, -66]], "$eye", 1.6, smooth=False)
    r.line([[3.7, -66], [8.3, -66]], "$eye", 1.6, smooth=False).draw()
    r.part("ear_l", [26 + hx, -74 + hy], parent="head", std="ear_l", z=3)
    r.poly([[21 + hx, -72 + hy], [24 + hx, -88 + hy], [32 + hx, -76 + hy]], "$fur.shade")
    r.draw("front").poly([[5, -74], [13, -88], [15, -68]], "$fur").poly([[7.5, -75], [12, -83], [13, -72]], "$inner").draw()
    r.part("ear_r", [32 + hx, -75 + hy], parent="head", std="ear_r", z=8)
    r.poly([[27 + hx, -75 + hy], [32 + hx, -91 + hy], [39 + hx, -76 + hy]], "$fur")
    r.poly([[30 + hx, -76 + hy], [32 + hx, -86 + hy], [36 + hx, -77 + hy]], "$inner")
    r.draw("front").poly([[-5, -74], [-13, -88], [-15, -68]], "$fur").poly([[-7.5, -75], [-12, -83], [-13, -72]],
                                                                         "$inner").draw()
    r.part("tail_1", [-44, -44], parent="hips", std="tail_1", z=-4).capsule([-44, -44], [-58, -52], 3.8, 3.6, "$fur")
    r.draw("front").draw()
    r.part("tail_2", [-58, -52], parent="tail_1", std="tail_2", z=-5).capsule([-58, -52], [-64, -68], 3.6, 3.4, "$fur")
    r.draw("front").draw()
    r.part("tail_3", [-64, -68], parent="tail_2", std="tail_3", z=-6).capsule([-64, -68], [-60, -82], 3.4, 3.2, "$fur")
    r.draw("front").draw()
    quad_legs(r, fx=16, hx=-28, sh_y=-38, hip_y=-40, leg=3.8, thigh=(10, 12), far=(5, -2), front=(7, 13))
    r.data["description"] = ("Professional (explainer) cat, geometric, side view facing right; front view (tail "
                             "round the feet).")
    return views(r, "front", QUAD_FRONT_Z)


# ── bird, plant ───────────────────────────────────────────────────────────

def bird() -> Rig:
    """Songbird: egg body tilted up, round head, short wedge beak (the accent), tapered tail, thin short legs with
    two toes; slate blue with a pale breast."""
    r = Rig("Bird", "bird", colours={"body": "#4a6fa5", "belly": PALE, "beak": "#c98e5e", "leg": "#4f6275",
                                     "eye": "#2d2a32"})
    r.asset(id="bird", name="bird", emoji="1F426", group="animals_nature", subgroup="animal-bird", style=STYLE,
            kind="creature", template="bird", size_cm=15, drawn="side", main="body", tier=1,
            tags=["bird", "animal", "songbird"], aliases=["songbird"])
    r.part("hips", [0, -28], std="hips", z=0).ellipse(-1, -25, 21, 14, "$body.shade", rotate=-18)
    r.ellipse(0, -28, 21, 14, "$body", rotate=-18).ellipse(6, -23.5, 12, 8, "$belly", rotate=-30)
    r.part("head", [12, -40], parent="hips", std="head", z=4).circle(17, -47, 11, "$body")
    r.ellipse(21, -41, 6, 4.5, "$belly", rotate=-20).poly([[26, -51], [37, -47], [26, -43]], "$beak")
    r.part("eye_r", [20, -50], parent="head", std="eye_r", z=6).circle(20.5, -50, 2, "$eye")
    r.draw("closed").line([[18.5, -50], [22.5, -50]], "$eye", 1.4, smooth=False).draw()
    r.part("wing_l", [4, -35], parent="hips", std="wing_l", z=-3).ellipse(-5, -35, 16, 7, "$body.shade", rotate=-12)
    r.part("wing_r", [3, -33], parent="hips", std="wing_r", z=5).ellipse(-7, -30, 16, 7.5, "$body.shade", rotate=-8)
    r.part("tail_1", [-17, -23], parent="hips", std="tail_1", z=-4)
    r.poly([[-13, -30], [-34, -38], [-33, -33], [-14, -20]], "$body.shade")
    r.data["parts"][-1]["swing"] = 0.4
    for s_, dx, z in (("l", -3, -5), ("r", 1, 6)):
        lg = "$leg.shade" if s_ == "l" else "$leg"
        r.part(f"leg_upper_{s_}", [dx, -16], parent="hips", std=f"leg_upper_{s_}", z=z)
        r.capsule([dx, -16], [dx + 0.6, -9], 1.3, 1.2, lg)
        r.part(f"leg_lower_{s_}", [dx + 0.6, -9], parent=f"leg_upper_{s_}", std=f"leg_lower_{s_}", z=z)
        r.capsule([dx + 0.6, -9], [dx + 1, -2.4], 1.2, 1.1, lg)
        r.part(f"foot_{s_}", [dx + 1, -2.2], parent=f"leg_lower_{s_}", std=f"foot_{s_}", z=z + 1)
        r.line([[dx + 1, -2.4], [dx + 5.5, -0.8]], lg, 1.8).line([[dx + 1, -2.4], [dx - 2.5, -0.8]], lg, 1.8)
    r.data["gait"] = "hop"
    r.data["description"] = "Professional (explainer) songbird, side view facing right; hops."
    return r


def deciduous_tree() -> Rig:
    """Tree: short, slightly flared trunk (about a third of the height) with the crown overlapping its top; crown of
    three overlapping circles with one flat shade side (no outline)."""
    r = Rig("Tree", "plant", colours={"leaf": "#58a27c", "bark": "#8a6a52"})
    r.asset(id="deciduous_tree", name="deciduous tree", emoji="1F333", group="animals_nature", subgroup="plant-other",
            style=STYLE, kind="plant", template="plant", size_cm=600, drawn="side", main="leaf", tier=1,
            tags=["tree", "plant", "nature", "park"], aliases=["tree"])
    r.part("stem_1", [0, 0], std="stem_1", z=0)
    r.path("M-11,0 C-7.5,-4 -7,-12 -6.5,-20 L-6,-66 L6,-66 L6.5,-20 C7,-12 7.5,-4 11,0 Z", "$bark")
    r.part("stem_2", [0, -56], parent="stem_1", std="stem_2", z=1)
    r.circle(-22, -86, 30, "$leaf.shade").circle(24, -90, 32, "$leaf.shade").circle(2, -122, 38, "$leaf.shade")
    r.circle(-24, -90, 28, "$leaf").circle(20, -94, 30, "$leaf").circle(-1, -126, 35, "$leaf")
    r.data["description"] = "Professional (explainer) deciduous tree, round geometric crown; sways."
    return r


# ── objects ───────────────────────────────────────────────────────────────

def hot_beverage() -> Rig:
    """Mug of coffee: straight accent-blue mug, round handle at the back, coffee seen at the rim, two slate steam
    wisps on their own part (sways)."""
    r = Rig("Hot beverage", "object", colours={"mug": "#3d7cc9", "coffee": "#6b4a35", "steam": "#9aa5b1"})
    r.asset(id="hot_beverage", name="hot beverage", emoji="2615", group="food_drink", subgroup="drink", style=STYLE,
            kind="food", template="object_rigid", size_cm={"h": 16, "w": 11}, drawn="side", main="mug", tier=1,
            tags=["coffee", "tea", "mug", "cup", "drink", "hot", "office"], aliases=["coffee", "mug", "tea", "cup"])
    r.part("body", [0, 0], std="body", z=0)
    r.line([[-20, -36], [-31, -34], [-31, -16], [-20, -14]], "$mug.shade", 6.5)
    r.path(rr(-21, -46, 42, 46, 6), "$mug").path(rr(9, -46, 12, 46, 6), "$mug.shade")
    r.ellipse(0, -46, 21, 4.5, "$mug.shade").ellipse(0, -45.5, 18, 3.2, "$coffee")
    r.part("prop", [0, -50], parent="body", std="prop", z=1)
    r.line([[-7, -54], [-11, -62], [-5, -70], [-9, -80]], "$steam", 4)
    r.line([[5, -54], [1, -63], [7, -72], [3, -82]], "$steam", 4)
    r.data["description"] = "Professional (explainer) mug of coffee with steam, side view; the steam sways."
    return r


def red_apple() -> Rig:
    """Apple: two-lobed round body (the main colour, desaturated), flat shade on the far side, stem and one leaf."""
    r = Rig("Red apple", "object", colours={"apple": "#c25247", "stem": "#6b4a35", "leaf": "#58a27c"})
    r.asset(id="red_apple", name="red apple", emoji="1F34E", group="food_drink", subgroup="food-fruit", style=STYLE,
            kind="food", template="object_rigid", size_cm=8, drawn="side", main="apple", tier=1,
            tags=["apple", "fruit", "food", "healthy"], aliases=["apple"])
    r.part("body", [0, 0], std="body", z=0)
    r.capsule([0, -44], [3, -54], 2.4, 2, "$stem")
    r.path("M0,-42 C-8,-48 -30,-48 -31,-26 C-32,-8 -16,1 -7,0 C-4,-1 -2,-2 0,-1 C2,-2 4,-1 7,0 C16,1 32,-8 31,-26 "
           "C30,-48 8,-48 0,-42 Z", "$apple")
    r.path("M8,-45 C20,-47 31,-40 31,-26 C32,-8 16,1 7,0 C4,-1 2,-2 0,-1 C10,-6 17,-18 16,-30 C15,-38 12,-43 8,-45 Z",
           "$apple.shade")
    r.ellipse(12, -52, 9, 4, "$leaf", rotate=-25)
    r.data["description"] = "Professional (explainer) red apple, side view; colour variant via the apple slot."
    return r


def chair() -> Rig:
    """Chair: wooden frame with a navy seat cushion and back pad; side view and a three-quarter view (seat as a
    rhombus on four legs)."""
    r = Rig("Chair", "object", colours={"wood": "#a77b5a", "cushion": "#24436b"})
    r.asset(id="chair", name="chair", emoji="1FA91", group="objects", subgroup="household", style=STYLE, kind="object",
            template="object_rigid", size_cm={"h": 85, "w": 45}, drawn="side", main="cushion", tier=1,
            tags=["chair", "seat", "furniture", "office", "home"], aliases=["seat"])
    r.part("body", [0, 0], std="body", z=0)
    r.path(rr(-18, -50, 6, 50, 3), "$wood.shade").path(rr(19, -50, 6, 50, 3), "$wood.shade")
    r.path(rr(-24, -50, 7, 50, 3.5), "$wood").path(rr(14, -50, 7, 50, 3.5), "$wood")
    r.path(rr(-24, -128, 7, 82, 3.5), "$wood")
    r.path(rr(-26, -55, 50, 8, 4), "$wood")
    r.path(rr(-20, -63, 44, 10, 5), "$cushion")
    r.path(rr(-27, -122, 13, 52, 5), "$cushion")
    r.draw("tq")
    r.path(rr(-27, -42, 6, 42, 3), "$wood.shade").path(rr(6, -48, 6, 40, 3), "$wood.shade")
    r.path(rr(-12, -45, 7, 45, 3.5), "$wood").path(rr(20, -50, 7, 46, 3.5), "$wood")
    r.path("M-27,-128 C-27,-131 -25,-132 -22,-131 L6,-124 C9,-123 10,-121 10,-118 L10,-61 L-27,-55 Z", "$wood.shade")
    r.path("M-24,-125 C-24,-127 -22,-128 -20,-127 L4,-121 C6,-120 7,-119 7,-117 L7,-72 L-24,-77 Z", "$cushion")
    r.path("M-30,-56 L-10,-48 L30,-54 L10,-62 Z", "$wood").path("M-30,-56 L-10,-48 L-10,-43 L-30,-51 Z", "$wood.shade")
    r.path("M-10,-48 L30,-54 L30,-49 L-10,-43 Z", "$wood.shade")
    r.path("M-26,-60 C-27,-62 -26,-63 -24,-63.5 L9,-68 C11,-68 12,-67.5 13.5,-67 L27,-60 C28,-59 27,-58 25.5,-57.5 "
           "L-8,-52.5 C-10,-52.3 -11,-52.5 -12,-53 Z", "$cushion")
    r.draw()
    r.view("three_quarter", {"body": "tq"})
    r.data["description"] = ("Professional (explainer) chair, side view facing right (seat front on the right); "
                             "three-quarter view.")
    return r


def laptop() -> Rig:
    """Laptop, drawn from the front (its face is its identity): screen in the lid, keyboard deck below. States
    open / closed (lid) and on / off (screen) in both views; the side view turns the lid on its hinge."""
    r = Rig("Laptop", "object", colours={"metal": "#9aa5b1", "deck": "#4f6275", "screen": "#24436b",
                                         "glow": "#7fa9dc"})
    r.asset(id="laptop", name="laptop", emoji="1F4BB", group="objects", subgroup="computer", style=STYLE, kind="object",
            template="object_hinged", size_cm={"h": 22, "w": 32}, drawn="front", main="metal", tier=1,
            tags=["laptop", "computer", "notebook", "office", "work", "tech"], aliases=["notebook computer"])
    r.part("body", [0, -4], std="body", z=0)
    r.path("M-38,0 L38,0 L33,-9 L-33,-9 Z", "$metal").path("M-30,-2.5 L30,-2.5 L27,-7.5 L-27,-7.5 Z", "$deck")
    r.path(rr(-38, -2, 76, 2, 1), "$metal.shade")
    r.draw("side").path(rr(-30, -5, 62, 5, 2.5), "$metal").path(rr(-30, -2, 62, 2, 1), "$metal.shade")
    r.path(rr(-26, -6.5, 50, 2.5, 1.25), "$deck").draw()
    r.part("lid", [-28, -4], parent="body", std="lid", z=2)
    r.path(rr(-33, -64, 66, 56, 3), "$metal")
    r.draw("closed").path("M-35,-1 L35,-1 L32,-11 L-32,-11 Z", "$metal").path("M-35,-1 L35,-1 L35,0 L-35,0 Z",
                                                                               "$metal.shade").draw()
    r.draw("side").capsule([-28, -4], [-36, -63], 2.6, 2.6, "$metal").draw()
    r.draw("closed@side").capsule([-28, -4], [-36, -63], 2.6, 2.6, "$metal").draw()
    r.part("screen", [-27, -8], parent="lid", std="screen", z=3).path(rr(-29, -60, 58, 48, 2), "$screen")
    r.draw("on").path(rr(-29, -60, 58, 48, 2), "$glow").path(rr(-23, -53, 26, 4.5, 2.25), "$screen")
    r.path(rr(-23, -44, 40, 4.5, 2.25), "$screen").path(rr(-23, -35, 32, 4.5, 2.25), "$screen").draw()
    r.draw("hidden").draw()
    r.draw("side").capsule([-26.2, -9], [-33.6, -60], 1.2, 1.2, "$screen").draw()
    r.draw("on@side").capsule([-26.2, -9], [-33.6, -60], 1.6, 1.6, "$glow").draw()
    r.draw("hidden@side").draw()
    r.state("open", {"lid": "plain", "screen": "plain"})
    r.state("closed", {"lid": "closed", "screen": "hidden"})
    r.state("on", {"lid": "plain", "screen": "on"})
    r.state("off", {"lid": "plain", "screen": "plain"})
    r.state("open@side", {"lid": {"rotate": 0, "swap": "plain"}, "screen": "plain"})
    r.state("closed@side", {"lid": {"rotate": 97.7, "swap": "closed"}, "screen": "hidden"})
    r.state("on@side", {"lid": {"rotate": 0, "swap": "plain"}, "screen": "on"})
    r.state("off@side", {"lid": {"rotate": 0, "swap": "plain"}, "screen": "plain"})
    r.view("side", {"body": "side", "lid": "side", "screen": "side"})
    r.data["description"] = ("Professional (explainer) laptop, drawn from the front; side view (hinged lid, screen "
                             "faces right); states open / closed / on / off in both views.")
    return r


def automobile() -> Rig:
    """Car: compact hatchback silhouette in the accent blue, pale windows, plain hub discs, head and rear lamps;
    wheels spin on their axles; front view with the tyres tucked under the body skirt."""
    r = Rig("Automobile", "vehicle", colours={"body": "#3d7cc9", "glass": "#cfd6de", "tyre": "#3d4149",
                                              "hub": "#9aa5b1", "lamp": "#cfd6de", "rear": "#d98c52"})
    r.asset(id="automobile", name="automobile", emoji="1F697", group="travel_places", subgroup="transport-ground",
            style=STYLE, kind="vehicle", template="vehicle_wheeled", size_cm={"h": 150, "w": 420}, drawn="side",
            main="body", tier=1, tags=["car", "automobile", "vehicle", "transport", "drive"], aliases=["car"])
    r.part("body", [0, -16], std="body", z=0)
    r.path("M-78,-18 C-80,-30 -78,-38 -70,-40 L-46,-42 C-38,-58 -26,-64 -8,-64 L18,-64 C30,-64 40,-56 50,-44 L70,-40 "
           "C80,-38 82,-30 80,-18 C80,-14 77,-12 74,-12 L-74,-12 C-77,-12 -78,-14 -78,-18 Z", "$body")
    r.path("M-78,-22 L80,-22 C80,-16 78,-12 74,-12 L-74,-12 C-77,-12 -78,-16 -78,-22 Z", "$body.shade")
    r.path("M-40,-44 C-33,-56 -24,-59 -12,-59 L-12,-44 Z", "$glass")
    r.path("M-7,-59 L17,-59 C28,-59 36,-52 42,-44 L-7,-44 Z", "$glass")
    r.path(rr(69, -37, 7, 5, 2.5), "$lamp").path(rr(-79, -37, 5, 6, 2), "$rear")
    r.circle(-50, -16, 17, "$body.shade").circle(48, -16, 17, "$body.shade")
    r.draw("front")
    r.path(rr(-38, -14, 13, 14, 4), "$tyre").path(rr(25, -14, 13, 14, 4), "$tyre")
    r.path("M-46,-7 C-48,-30 -46,-38 -40,-40 L-34,-58 C-32,-62 -28,-64 -24,-64 L24,-64 C28,-64 32,-62 34,-58 L40,-40 "
           "C46,-38 48,-30 46,-7 Z", "$body")
    r.path("M-30,-42 L-26,-58 L26,-58 L30,-42 Z", "$glass").path(rr(-46, -16, 92, 9, 3), "$body.shade")
    r.circle(-34, -30, 5, "$lamp").circle(34, -30, 5, "$lamp").path(rr(-16, -30, 32, 6, 3), "$body.shade")
    r.draw()
    for i, x in ((1, -50), (2, 48)):
        r.part(f"wheel_{i}", [x, -14], parent="body", std=f"wheel_{i}", z=2)
        r.circle(x, -14, 14, "$tyre").circle(x, -14, 7.5, "$hub").circle(x + 2.2, -14, 2.4, "$hub.shade")
        r.draw("front").draw()
    r.view("front", {"body": "front", "wheel_1": "front", "wheel_2": "front"})
    r.data["description"] = "Professional (explainer) car, side view facing right; wheels spin; front view."
    return r


ITEMS = {"person": person, "fox": fox, "dog": dog, "cat": cat, "bird": bird, "deciduous_tree": deciduous_tree,
         "hot_beverage": hot_beverage, "laptop": laptop, "automobile": automobile, "red_apple": red_apple,
         "chair": chair}


def build(name: str) -> Rig:
    r = ITEMS[name]()
    if "tq" in (r.data.get("views") or {}):
        r.data["views"]["three_quarter"] = r.data["views"].pop("tq")
    return r


def variant_strip(raw, out: str) -> None:
    """The check sheet has no variants row: one still per rig variant and catalogue colour param (side + front)."""
    from PIL import Image
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import emoji_catalogue as EC
    picks = [{}] + [{p: v} for p, vals in (raw.get("variants") or {}).items() for v in vals]
    params = (EC.find(raw["asset"]["id"]) or {}).get("params") or {}
    for p in ("skin_tone", "hair_colour", "colour"):
        if p in params and p not in (raw.get("variants") or {}):
            picks += [{p: v} for v in params[p]]
    tiles = []
    for pick in picks:
        for view in ("", "front") if "front" in (raw.get("views") or {}) else ("",):
            im, _n = SH._shot(raw, extra={"variant": pick, **({"view": view} if view else {})}, px=360)
            tiles.append(im)
    h = max(t.height for t in tiles)
    sheet = Image.new("RGBA", (sum(t.width + 12 for t in tiles), h + 8), "#f4f1ea")
    x = 0
    for t in tiles:
        sheet.alpha_composite(t, (x, h - t.height + 4))
        x += t.width + 12
    sheet.save(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--item", action="append", help="only these items")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "professional"))
    ap.add_argument("--no-save", action="store_true")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import emoji_catalogue as EC
    os.makedirs(a.out, exist_ok=True)
    for name in a.item or list(ITEMS):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"{name}-sheet.png"))
        print(name, "issues:", found or "none")
        if raw.get("variants") or any(k in ((EC.find(name) or {}).get("params") or {})
                                      for k in ("skin_tone", "hair_colour", "colour")):
            variant_strip(raw, os.path.join(a.out, f"{name}-variants.png"))
        if not a.no_save and not found:
            print("saved", AS.save_item(raw))
    return 0


if __name__ == "__main__":
    sys.exit(main())
