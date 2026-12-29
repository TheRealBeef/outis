#!/usr/bin/env python3
"""The shared person body for "person" and every people role (baby, child, older_person, teacher, cook ...).
Roles add clothing and props only; body, head, hair, face, proportions, presentation and skin are drawn
here, per style (rounded = pilot-1 chunky blobs and pills, simple = crisp cut card, professional = clean
clipart), on ONE skeleton, so every built-in motion works on every role and every variant.

API (role builders: ``sys.path`` holds items/, then ``import _person_base as PB``)

    META = dict(id="cook", name="cook", emoji="1F9D1 200D 1F373", group="people_body", subgroup="person-role",
                kind="character", template="biped", plan="upright", drawn="side", main="shirt", tier=1,
                size_cm=172, tags=[...])
    def build(style):
        outfit = PB.Outfit(top="coat", sleeves="long", colours={"shirt": "#ffffff"}, details=apron,
                           headwear=toque, prop=spoon)
        return PB.build(style, META, preset="adult", outfit=outfit)
    if __name__ == "__main__":
        sys.exit(PB.main(build, META))        # check sheets, --variants grid, --save, --style, --out, --tag

- ``build(style, meta, preset="adult", outfit=None, hair=None, colours=None, name=None) -> Rig`` (faces added
  via ``_faces.add``; standard joints filled). ``meta``: the item's shared metadata (size_cm defaults to the
  preset's). ``hair``: the plain hair drawing (default "short"; "cropped" sits under any headwear).
  ``colours``: slot overrides on top of the style's defaults (outfit colours apply after these).
- ``PRESETS`` (``preset=``): "baby", "child", "adult", "older": proportions on the SAME standard joints (leg /
  torso / arm / head / width factors per style, inside each style's head-share band; older = a slight stoop
  in the side / three-quarter views, grey hair by default; baby = no neck to speak of, chubby short limbs).
- ``Outfit`` slots (all optional):
  top "shirt" | "tee" (short sleeves) | "jacket" (to the hip) | "coat" (to the knee, covers the thighs)
      | "dress" (top + skirt in the top slot); ``sleeves`` "" (style default: rounded short, others long) |
      "long" | "short" | "none";
  bottom "trousers" | "shorts" | "skirt" (own "skirt" part on the hips, over the legs; bare legs show the
      ``legs`` slot when colours gives one, else skin, so they follow skin_tone);
  shoes "shoes" | "boots" (knee-high: the lower leg in the shoe slot);
  colours {slot: colour}: "shirt" (top), "trousers" (bottom), "shoe", "legs", plus any role slot the callables
      use (keep the main = asset.main slot inside the items-table hue family);
  details(ctx): markings on the torso (spine part) drawn for EVERY presentation x view: badge, buttons, tie,
      apron, pocket; stroke "none" (or the professional colour-edge rule: a fill in its own slot);
  headwear(ctx): drawings on the "headwear" part (child of head, over the hair); a "headwear" variant "none"
      (bare head) is added for it;
  prop(ctx): drawings on the "prop" part (std prop, child of hand_r, joint in the fist): held tool / object;
      ``prop_behind`` = under the hand (the fist wraps it);
  legs_under (rounded): the near leg hangs under the top's hem, else its ring is drawn over it (default: only under a
      jacket, coat, dress or skirt; a shirt asks for it with True).
- ``Ctx`` (what the callables get, one call per view, and per presentation for details): ``r`` (the Rig,
  current part + drawing already selected: just draw), ``pen`` (style drawing: ``pen.shape(pts, fill,
  tight=False)``, ``pen.limb``; rounded smooth, simple chamfered, professional smooth), ``style``, ``view``
  ("side" | "front" | "three_quarter"), ``gender``, ``P`` (proportions), ``head`` (cx, cy, rx, ry: the skull
  ellipse; top = cy - ry), ``torso`` (x0, x1, top, waist, hem: the drawn torso box in this view), ``hand``
  (x, y, r: the near hand's centre and size in this view), ``k`` (head scale vs the adult, for sizes),
  ``lw`` (the style's face line width).

- ``creature(style, P, outfit, bare=("torso", "feet"), lean=0) -> Rig``: the bare body for a creature: every joint and
  limb of the person, no hair / gender / beard drawings, no variants, head / eyes / mouth / jaw left empty for the
  builder's own drawings; ``bare`` body areas ("torso", "legs", "feet") are drawn in the ``skin`` slot.
- rounded ``P["arm_x"]``: the near shoulder's x in the side view (default 3). A raised hand clears a big face only
  with the shoulder forward and a longer arm (``Ey`` / ``Wy`` lower): at the adult's proportions it stays at the mouth.

Variants every result carries (all views, every one a real swap / colour set):
  gender person (neutral: plain) | man (squarer shoulders, straight boxy top, narrower hips, cropped hair) |
      woman (sloped shoulders, fitted waist + flared hem, wider hips, long hair, lash flick);
  hair_style short | cropped (covered-friendly) | long | curly | bun | bald (the "hair" param also takes these);
  skin_tone default | light | medium_light | medium | medium_dark | dark (the emoji tones; darker tones also get
      a darker eye / mouth ink so the face still reads); hair colour = the catalogue "hair" / "hair_colour"
      param (black, brown, blond, red, white, grey or #rrggbb: assets.PARAM_SLOTS, no variant needed);
  beard beard; headwear headscarf (+ none when the outfit has headwear).

    python scripts/dev/assets/items/person.py --variants      # person: sheets + variant grids, no save

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import argparse
import math
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
for _p in (ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from outis_anim import Rig  # noqa: E402
from src import constants as C  # noqa: E402

STYLES = ("rounded", "simple", "professional")
VIEWS = ("front", "three_quarter")
ALL_VIEWS = ("side",) + VIEWS
GENDERS = ("person", "man", "woman")
GENDER_HAIR = {"man": "cropped", "woman": "long"}
HAIR_STYLES = ("short", "cropped", "long", "curly", "bun", "bald")
SKIN_TONES = tuple(C.ASSET_SKIN_TONES)
# darker tones: the dark face ink would melt into the skin; a darker eye / mouth ink keeps the face readable
TONE_INK = {"medium_dark": {"eye": "#120c09", "mouth": "#3b1b12"},
            "dark": {"eye": "#0b0806", "mouth": "#24110a", "cheek": "#b4584c"}}

SKELETON = {
    "hips": (None, 0, 0, 0), "skirt": ("hips", 4.5, 4.5, 4.5), "spine": ("hips", 5, 5, 5), "neck": ("spine", 1, 1, 1), "head": ("neck", 6, 6, 6),
    "hair": ("head", 8, 8, 8), "headwear": ("head", 8.5, 8.5, 8.5),
    "jaw": ("head", 7, 7, 7), "eye_r": ("head", 9, 9, 9), "mouth": ("head", 10, 10, 10),
    "arm_upper_l": ("spine", -20, 20, -20), "arm_lower_l": ("arm_upper_l", -19, 21, -19),
    "hand_l": ("arm_lower_l", -18, 22, -18),
    "arm_upper_r": ("spine", 20, 20, 20), "arm_lower_r": ("arm_upper_r", 21, 21, 21),
    "hand_r": ("arm_lower_r", 22, 22, 22), "prop": ("hand_r", 23, 23, 23),
    "leg_upper_l": ("hips", -15, 2, -15), "leg_lower_l": ("leg_upper_l", -14, 3, -14), "foot_l": ("leg_lower_l", -13, 4, -13),
    "leg_upper_r": ("hips", 2, 2, 2), "leg_lower_r": ("leg_upper_r", 3, 3, 3), "foot_r": ("leg_lower_r", 4, 4, 4),
}

ADULT = {
    "rounded": dict(hd=54, top=149, Sy=-84, Hy=-50, Ky=-26, Ay=-8, Ey=-62, Wy=-44, hl=8, tw=36, fw=42,
                    arm=(15, 13), leg=(18, 16), foot=(12, 6)),
    "simple": dict(hd=40, top=162, Sy=-112, Hy=-64, Ky=-34, Ay=-8, Ey=-85, Wy=-57, hl=13, tw=36, fw=54,
                   arm=(14, 12), leg=(19, 15), foot=(21, 9), rx=0.5, nk=6, hand_w=0.85, angular=True,
                   bend=-2.5),  # bend < 0: the idle's soft elbow leaves the side hand hanging straight
    "professional": dict(hd=31, top=179, Sy=-137, Hy=-88, Ky=-46, Ay=-7, Ey=-107, Wy=-78, hl=11, tw=46, fw=60,
                         arm=(12.5, 9.5), leg=(23, 12), foot=(23, 9), rx=0.44, nk=6, shoulders=True, arm_fwd=3,
                         bend=3.5, neck_w=0.62, hand_w=0.95, knee=1.5),
}

PRESETS = {
    "adult": {"size_cm": 172},
    "older": {"size_cm": 166, "leg": 0.97, "torso": 0.98, "bodyw": 1.04, "stoop": 4.0, "hair": "#b9b4ae"},
    "child": {"size_cm": 122,
              "rounded": dict(leg=0.72, torso=0.7, arm=0.9, head=1.0, neck=0.7, limbw=0.92, bodyw=0.88,
                              spread=5),
              "simple": dict(leg=0.72, torso=0.74, arm=0.76, head=0.9, neck=0.7, limbw=0.9, bodyw=0.86),
              "professional": dict(leg=0.62, torso=0.66, arm=0.72, head=0.95, neck=0.7, limbw=0.84, bodyw=0.74)},
    "baby": {"size_cm": 76,
             "rounded": dict(leg=0.62, torso=0.72, arm=0.88, head=0.88, spread=5, neck=0.35, limbw=1.0, bodyw=0.98,
                             foot=0.95),
             "simple": dict(leg=0.5, torso=0.62, arm=0.68, head=0.82, neck=0.4, limbw=0.95, bodyw=0.95, foot=0.75),
             "professional": dict(leg=0.44, torso=0.56, arm=0.64, head=0.86, neck=0.4, limbw=0.95, bodyw=0.76,
                                  foot=0.7)},
}

COLOURS = {
    "rounded": {"skin": "#ffd2a8", "hair": "#6b3a1e", "shirt": "#ffb020", "trousers": "#3d6fd8",
                "shoe": "#70503f", "eye": "#2b2118", "mouth": "#b5523a", "cheek": "#ff9a8a", "scarf": "#9b6bff",
                "line": "#3a2414"},
    "simple": {"shirt": "#3d8bff", "trousers": "#6b7280", "shoe": "#7a4a26", "hair": "#7a4a26", "skin": "#ffd2a8",
               "eye": "#2b2118", "scarf": "#ff9a2e", "line": "#33507f"},
    "professional": {"shirt": "#3a7cc4", "trousers": "#666b74", "shoe": "#7a4a2a", "hair": "#6d4428",
                     "skin": "#efc6a2", "eye": "#262b33", "collar": "#f8efdc", "scarf": "#d9843a",
                     "line": "#2e4867"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FACE_LW = {"rounded": 2.4, "simple": 2.4, "professional": 1.4}

# idle (motions: biped) spreads the arms for the side view; facing views cancel most of it (arms hang
# mirrored)
VIEW_ROT = {"front": {"arm_upper_r": 4, "arm_lower_r": 12, "arm_upper_l": -5, "arm_lower_l": 8},
            "three_quarter": {"arm_upper_r": 4, "arm_lower_r": 8}}
PRO_STANCE = {"front": {"hips": 1.5, "spine": -2, "leg_upper_r": -1.5, "leg_upper_l": -0.5, "leg_lower_l": 3,
                        "foot_l": -2.5, "arm_upper_r": 2.5, "arm_lower_r": 5, "arm_upper_l": -3, "arm_lower_l": -2},
              "three_quarter": {"hips": 1, "spine": -1.5, "leg_lower_l": 2, "foot_l": -2, "arm_lower_r": 4}}


@dataclass
class Outfit:
    """Clothing + props on the shared body (see the module docstring)."""
    top: str = "shirt"
    sleeves: str = ""
    bottom: str = "trousers"
    shoes: str = "shoes"
    colours: Dict[str, str] = field(default_factory=dict)
    details: Optional[Callable[["Ctx"], Any]] = None
    headwear: Optional[Callable[["Ctx"], Any]] = None
    prop: Optional[Callable[["Ctx"], Any]] = None
    prop_behind: bool = False
    collar: bool = True
    legs_under: Optional[bool] = None

    def tucked(self) -> bool:
        """rounded: the legs hang under the top's hem (None: every long top, dress and skirt)."""
        if self.legs_under is not None:
            return self.legs_under
        return self.top in ("jacket", "coat", "dress") or self.bottom == "skirt"

    def sleeve(self, style: str) -> str:
        if self.sleeves:
            return self.sleeves
        if self.top == "tee":
            return "short"
        return "short" if style == "rounded" and self.top in ("shirt", "dress") else "long"


@dataclass
class Ctx:
    r: Rig
    pen: Any
    style: str
    view: str
    gender: str
    P: Dict[str, Any]
    head: tuple
    torso: tuple
    hand: tuple
    k: float
    lw: float


# ── shared geometry helpers ───────────────────────────────────────────────

def ell(cx, cy, rx, ry, a0, a1, n=None):
    """Points on an ellipse from angle a0 to a1 (degrees; 0 = right, -90 = top since y is down)."""
    n = n or max(3, int(abs(a1 - a0) / 15) + 1)
    return [[cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1)))] for i in range(n)]


def chamfer(pts, c):
    """Each corner cut by c along both edges: crisp shapes with small 'rounded' corners (simple style)."""
    out = []
    for i, p in enumerate(pts):
        for q in (pts[i - 1], pts[(i + 1) % len(pts)]):
            d = math.hypot(q[0] - p[0], q[1] - p[1]) or 1
            k = min(c, d * 0.3) / d
            out.append([p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k])
    return out


def even(pts, step):
    """Evenly spaced points round a closed outline (smooth polys overshoot on uneven spacing)."""
    out, n = [], len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        k = max(1, int(d / step))
        out += [[a[0] + (b[0] - a[0]) * j / k, a[1] + (b[1] - a[1]) * j / k] for j in range(k)]
    return out


def dname(base: str, view: str) -> Optional[str]:
    """Drawing name: base "" = plain (side: main drawing, else the view's drawing); else base / base@view."""
    if not base:
        return None if view == "side" else view
    return base if view == "side" else f"{base}@{view}"


def into(r: Rig, base: str, view: str) -> Rig:
    return r.draw(dname(base, view))


def scaled(style: str, preset: str) -> Dict[str, Any]:
    """The style's adult proportions moved to an age preset (same keys, so the same joints)."""
    P = dict(ADULT[style])
    pr = PRESETS[preset]
    f = {**{k: v for k, v in pr.items() if k in ("leg", "torso", "arm", "head", "neck", "limbw", "bodyw", "foot",
                                                  "spread")},
         **(pr.get(style) or {})}
    if not any(k in f for k in ("leg", "torso", "arm", "head", "neck", "limbw", "bodyw", "foot")):
        return P
    leg, torso, arm, head = f.get("leg", 1), f.get("torso", 1), f.get("arm", 1), f.get("head", 1)
    chin = -P["top"] + P["hd"]
    gap = P["Sy"] - chin
    Ay = P["Ay"] * max(leg, 0.75)
    Ky = Ay + (P["Ky"] - P["Ay"]) * leg
    Hy = Ay + (P["Hy"] - P["Ay"]) * leg
    Sy = Hy + (P["Sy"] - P["Hy"]) * torso
    P.update(Ay=round(Ay, 2), Ky=round(Ky, 2), Hy=round(Hy, 2), Sy=round(Sy, 2),
             Ey=round(Sy + (P["Ey"] - P["Sy"]) * arm, 2), Wy=round(Sy + (P["Wy"] - P["Sy"]) * arm, 2),
             hl=P["hl"] * math.sqrt(arm), hd=P["hd"] * head)
    chin2 = Sy - gap * f.get("neck", 1)
    P["top"] = round(P["hd"] - chin2, 2)
    bw, lw = f.get("bodyw", 1), f.get("limbw", 1)
    P["tw"], P["fw"] = P["tw"] * bw, P["fw"] * bw
    P["arm"] = tuple(w * lw for w in P["arm"])
    P["leg"] = tuple(w * lw for w in P["leg"])
    P["foot"] = (P["foot"][0] * f.get("foot", lw), P["foot"][1] * min(1.0, f.get("foot", lw)))
    P["bw"], P["lw_k"], P["head_k"] = bw, lw, head
    P["spread"] = f.get("spread", 0.0)
    return P


# ── simple / professional: shared outline geometry, each style's pen ──────

class Pen:
    """One style's way of drawing the shared outlines."""

    def __init__(self, r, style):
        self.r, self.style = r, style
        self.crisp = style == "simple"
        self.round = style == "rounded"

    def shape(self, pts, fill, tight=False, **kw):
        """tight: straight sides, small round corners (a hem, a sole), not a Catmull-Rom bulge."""
        if self.crisp:
            return self.r.poly(chamfer(pts, 2.2), fill, **kw)
        if self.round:
            return self.r.poly(even(chamfer(pts, 4.0), 3.0), fill, smooth=True, **kw)
        return self.r.poly(chamfer(pts, 1.6) if tight else pts, fill, smooth=True, **kw)

    def limb(self, a, b, w0, w1, fill):
        """A limb segment from joint a to joint b, reaching past both joints (overlap when it turns); rounded: a
        pill of one width."""
        if self.round:
            return self.r.capsule(a, b, (w0 + w1) / 4, (w0 + w1) / 4, fill)
        if not self.crisp:
            return self.r.capsule(a, b, w0 / 2, w1 / 2, fill)
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy) or 1
        ux, uy, nx, ny = dx / ln, dy / ln, -dy / ln, dx / ln
        a2 = (a[0] - ux * w0 * 0.35, a[1] - uy * w0 * 0.35)
        b2 = (b[0] + ux * w1 * 0.3, b[1] + uy * w1 * 0.3)
        pts = [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2],
               [b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]
        return self.r.poly(chamfer(pts, 2.6), fill)


CUT = {"person": (0.0, 1.0, 1.0, 1.0), "man": (2.0, 0.97, 0.86, 0.88), "woman": (-1.5, 0.84, 1.14, 1.14)}


class Geo:
    """Shared outlines for every view, from the proportions (simple / professional)."""

    def __init__(self, P):
        self.P = P
        hd = P["hd"]
        self.ry = hd / 2
        self.rx = hd * P["rx"]
        self.cy = -P["top"] + self.ry
        self.chin = self.cy + self.ry
        self.hcx = {"side": 2.0, "front": 0.0, "three_quarter": 1.5}

    def width(self, view):
        P = self.P
        return {"side": P["tw"], "front": P["fw"], "three_quarter": (P["tw"] + P["fw"]) / 2}[view]

    def hem(self, top):
        """Top hem y below the hips: shirt / dress top 4, jacket 12, coat to above the knee."""
        P = self.P
        H = P["Hy"]
        return {"jacket": H + (P["Ky"] - H) * 0.32, "coat": P["Ky"] - (P["Ky"] - H) * 0.12}.get(top, H + 4)

    def torso(self, view, gender="person", top="shirt"):
        P = self.P
        if P.get("shoulders"):
            return self.torso_shoulders(view, gender, top)
        S, H = P["Sy"], P["Hy"]
        lift, wk, hk, _hp = CUT[gender]
        hem = self.hem(top)
        w = self.width(view)
        h = w / 2
        long_top = hem > H + 5
        mid = S + (H - S) * 0.62
        if view == "side":
            L = max(lift, 0.0)
            hx = (hk - 1) * 10
            pts = [[-h + 3 - L, S - 4 - L * 0.6], [h - 2, S - 4], [h + 1 + L, S + (H - S) * 0.35]]
            if gender == "woman":
                pts.append([h - 2.5, mid])
            if long_top:
                fl = (hem - H - 4) * 0.08
                pts += [[h - 1 + hx, H + 4], [h - 1 + hx + fl, hem], [-h + 1 - hx - fl, hem], [-h + 1 - hx, H + 4]]
            else:
                pts += [[h - 1 + hx, hem], [-h + 1 - hx, hem]]
            back = [[-h + 2, mid], [-h + 0.5, S + (H - S) * 0.3]] if gender == "woman" else [[-h, S + (H - S) * 0.4]]
            return pts + back
        o = 1.5 if view == "three_quarter" else 0
        if gender == "woman":
            sh = [[-h + 6 + o, S - 3.5], [h - 6 + o, S - 3.5], [h - 1 + o, S + 5]]
            corner = [[-h + 1 + o, S + 5]]
        else:
            sh = [[-h + 4 + o - lift, S - 4 - lift * 0.4], [h - 4 + o + lift, S - 4 - lift * 0.4],
                  [h + o, S + 4 - lift]]
            corner = [[-h + o, S + 4 - lift]]
        right = [[h * wk * 0.95 + o, mid]] if gender != "person" else []
        left = [[-h * wk * 0.95 + o, mid]] if gender != "person" else []
        hx = h * 0.86 * hk
        if long_top:
            fl = (hem - H - 4) * 0.12
            hemr, heml = [[hx + o, H + 4], [hx + fl + o, hem]], [[-hx - fl + o, hem], [-hx + o, H + 4]]
        else:
            hemr, heml = [[hx + o, hem]], [[-hx + o, hem]]
        return sh + right + hemr + heml + left + corner

    def torso_shoulders(self, view, gender="person", top="shirt"):
        """Neck base, sloped shoulders, a slight waist and a straight hem (professional).
        three_quarter: turned (near half wider than the far half)."""
        P = self.P
        S, H = P["Sy"], P["Hy"]
        lift, wk, hk, _hp = CUT[gender]
        hem = self.hem(top)
        low = hem > H + 6
        w = self.width(view)
        h = w / 2
        nw = self.rx * 0.36
        mid = S + (H - S) * 0.55
        if view == "side":
            wf = {"woman": -1.5, "man": 0.5}.get(gender, 0)
            pts = [[-h + 1.5, S + 1], [-h * 0.45, S - 4], [-1 - nw, S - 6], [1 + nw, S - 6], [h * 0.55, S - 3],
                   [h + 0.5, S + 5], [h + 2 + max(lift, 0) * 0.6, S + (H - S) * 0.32], [h + wf, mid]]
            if low:
                pts += [[h - 1, H + 3], [h + (hem - H) * 0.05, hem - 1.5], [h - 1 + (hem - H) * 0.05, hem],
                        [-h + 2 - (hem - H) * 0.05, hem], [-h + 1 - (hem - H) * 0.05, hem - 1.5], [-h + 1, H + 3]]
            else:
                pts += [[h - 1 + (hk - 1) * 8, H + 3], [h - 2.5 + (hk - 1) * 8, H + 4.5],
                        [-h + 2 - (hk - 1) * 8, H + 4.5], [-h + 1 - (hk - 1) * 8, H + 3]]
            return pts + [[-h + 0.5 - wf * 0.6, mid], [-h - 1, S + (H - S) * 0.22]]
        near, far = (h * 1.1, h * 0.86) if view == "three_quarter" else (h, h)
        o = 1.5 if view == "three_quarter" else 0
        sl = -lift
        hn, hf = near * 0.93 * hk, far * 0.93 * hk
        if low:
            fl = (hem - H) * 0.1
            hem_r = [[o + hn, H + 3], [o + hn + fl, hem - 1.5], [o + hn + fl - 1, hem]]
            hem_l = [[o - hf - fl + 1, hem], [o - hf - fl, hem - 1.5], [o - hf, H + 3]]
        else:
            hem_r = [[o + hn, H + 3], [o + near * 0.9 * hk, H + 4.5]]
            hem_l = [[o - far * 0.9 * hk, H + 4.5], [o - hf, H + 3]]
        return ([[o - far + 0.5, S + 7 + sl * 0.5], [o - far * 0.8, S + 0.5 + sl], [o - far * 0.45, S - 2.5 + sl * 0.4],
                 [o - nw, S - 5], [o + nw, S - 5], [o + near * 0.45, S - 2.5 + sl * 0.4],
                 [o + near * 0.8, S + 0.5 + sl], [o + near - 0.5, S + 7 + sl * 0.5], [o + near, S + 12],
                 [o + near * 0.9 * wk, mid]] + hem_r + hem_l + [[o - far * 0.9 * wk, mid], [o - far, S + 12]])

    def hips(self, view, gender="person"):
        P = self.P
        H = P["Hy"]
        hp = CUT[gender][3] if view != "side" else 1.0
        w = self.width(view) * (0.92 if view == "side" else 0.86) * hp
        o = 1.5 if view == "three_quarter" else 0
        if self.P.get("shoulders") and view == "three_quarter":
            return [[-w * 0.43 + o, H - 6], [w * 0.55 + o, H - 6], [w * 0.55 + o, H + 9], [-w * 0.43 + o, H + 9]]
        return [[-w / 2 + o, H - 6], [w / 2 + o, H - 6], [w / 2 + o, H + 9], [-w / 2 + o, H + 9]]

    def skirt(self, view, gender="person"):
        """Waist to just below the knee, flared (any presentation can wear one)."""
        P = self.P
        H, K = P["Hy"], P["Ky"]
        w = self.width(view) * (0.92 if view == "side" else 0.9) * CUT[gender][3]
        o = 1.5 if view == "three_quarter" else 0
        y1 = K + (P["Ay"] - K) * 0.15
        fl = (y1 - H) * (0.18 if view != "side" else 0.12)
        return [[-w / 2 + o, H - 6], [w / 2 + o, H - 6], [w / 2 + fl + o, y1], [-w / 2 - fl + o, y1]]

    def arm_x(self, view, s):
        w = self.width(view)
        aw = self.P["arm"][0]
        if view == "side":
            return self.P.get("arm_fwd", 1) if s == "r" else -2
        if self.P.get("shoulders"):
            if view == "front":
                return (w / 2 - aw * 0.05) * fsign(view, s)
            return w / 2 * 1.1 + 0.5 if s == "r" else -w / 2 * 0.86 + 5.5
        if view == "front":
            return (w / 2 + aw * 0.35) * fsign(view, s)
        return w / 2 - 1.5 if s == "r" else -w / 2 + 4

    def leg_x(self, view, s):
        w = self.width(view)
        if view == "side":
            return 2 if s == "r" else -2
        if view == "front":
            return w * 0.22 * fsign(view, s)
        return w * 0.2 + 1.5 if s == "r" else -w * 0.16 + 1.5

    def hair(self, kind, view):
        """Hair / headscarf drawings: list of point lists (filled $hair or $scarf; the first one stroked)."""
        cx, cy, rx, ry = self.hcx[view], self.cy, self.rx, self.ry
        o = 1.1
        if kind == "headscarf":
            if view == "side":
                return [ell(cx, cy, rx * 1.12, ry * 1.12, -50, -200) + [
                    [cx - rx * 1.2, cy + ry * 1.18], [cx - rx * 1.12, cy + ry * 1.34], [cx - rx * 0.92, cy + ry * 1.3],
                    [cx - rx * 0.8, cy + ry * 1.15], [cx - rx * 0.2, cy + ry * 1.12], [cx + rx * 0.3, cy + ry * 1.08],
                    [cx + rx * 0.2, cy + ry * 0.75], [cx + rx * 0.05, cy + ry * 0.2],
                    [cx + rx * 0.3, cy - ry * 0.45], [cx + rx * 0.62, cy - ry * 0.78]]]
            fc = cx + (rx * 0.25 if view == "three_quarter" else 0)
            return [ell(cx, cy, rx * 1.13, ry * 1.12, 80, -260, 22) + ell(fc, cy + ry * 0.08, rx * 0.8, ry * 0.86, 100, 440, 22)]
        if kind == "bald":
            if view == "side":
                return [[[cx - rx * 1.02, cy - ry * 0.25], [cx - rx * 0.75, cy - ry * 0.2], [cx - rx * 0.55, cy + ry * 0.25],
                         [cx - rx * 0.85, cy + ry * 0.45], [cx - rx * 1.03, cy + ry * 0.15]]]
            sides = [-1, 1] if view == "front" else [-1]
            return [[[cx + s * rx * 1.03, cy - ry * 0.25], [cx + s * rx * 0.86, cy - ry * 0.2],
                     [cx + s * rx * 0.84, cy + ry * 0.2], [cx + s * rx * 1.02, cy + ry * 0.25]] for s in sides]
        if kind == "cropped":
            return [self.cropped(view)]
        bun = []
        if kind == "bun":
            bx, by = {"side": (cx - rx * 1.0, cy - ry * 0.95), "front": (cx, cy - ry * 1.12),
                      "three_quarter": (cx - rx * 0.55, cy - ry * 1.0)}[view]
            br = ry * 0.36
            bun = [ell(bx, by, br, br, 0, 360, 16)[:-1] if not self.P.get("angular")
                   else [[bx + br * math.cos(math.radians(a)), by + br * math.sin(math.radians(a))]
                         for a in range(0, 360, 45)]]
            kind = "tied"
        if self.P.get("angular"):
            return bun + [self.hair_cap(kind, view)]
        curly = kind == "curly"

        def outer(a0, a1, n):
            pts = ell(cx, cy, rx * o, ry * o, a0, a1, n)
            if curly:
                pts = [[cx + (x - cx) * (1.1 if i % 2 else 0.98), cy + (y - cy) * (1.1 if i % 2 else 0.98)]
                       for i, (x, y) in enumerate(pts)]
            return pts
        low = 1.55 if kind == "long" else None
        if view == "side":
            pts = outer(-30, -200, 13 if curly else 9)
            if low:
                pts += [[cx - rx * 1.1, cy + ry * low], [cx - rx * 0.35, cy + ry * low]]
            return bun + [pts + [[cx - rx * 0.3, cy + ry * 0.15], [cx - rx * 0.1, cy - ry * 0.32],
                                 [cx + rx * 0.45, cy - ry * 0.4], [cx + rx * 0.75, cy - ry * 0.5]]]
        if view == "front":
            pts = outer(12, -192, 17 if curly else 13)
            left = [[cx - rx * 0.88, cy + ry * 0.15], [cx - rx * 0.86, cy - ry * 0.42]]
            right = [[cx + rx * 0.86, cy - ry * 0.42], [cx + rx * 0.88, cy + ry * 0.15]]
            if low:
                pts = [[cx + rx * 1.12, cy + ry * low]] + pts + [[cx - rx * 1.12, cy + ry * low], [cx - rx * 0.86, cy + ry * low]]
                right = right[:1] + [[cx + rx * 0.86, cy + ry * low]]
            return bun + [pts + left + [[cx - rx * 0.1, cy - ry * 0.4], [cx + rx * 0.1, cy - ry * 0.28]] + right]
        pts = outer(10, -196, 17 if curly else 13)
        left = [[cx - rx * 0.55, cy + ry * 0.35], [cx - rx * 0.4, cy - ry * 0.3]]
        right = [[cx + rx * 0.95, cy - ry * 0.4], [cx + rx * 1.0, cy + ry * 0.05]]
        if low:
            pts = [[cx + rx * 1.1, cy + ry * 1.2]] + pts + [[cx - rx * 1.12, cy + ry * low], [cx - rx * 0.6, cy + ry * low]]
            right = right[:1] + [[cx + rx * 0.98, cy + ry * 1.2]]
        return bun + [pts + left + [[cx + rx * 0.3, cy - ry * 0.42]] + right]

    def cropped(self, view):
        cx, cy, rx, ry = self.hcx[view], self.cy, self.rx, self.ry
        o = 1.04
        if self.P.get("angular"):
            top = cy - ry * 1.04
            if view == "side":
                return [[cx - rx * 1.04, cy + ry * 0.05], [cx - rx * 1.05, cy - ry * 0.55], [cx - rx * 0.6, top],
                        [cx + rx * 0.45, top], [cx + rx * 0.8, cy - ry * 0.62], [cx + rx * 0.55, cy - ry * 0.55],
                        [cx - rx * 0.3, cy - ry * 0.5], [cx - rx * 0.55, cy + ry * 0.05]]
            k = 0.2 if view == "three_quarter" else 0.0
            return [[cx - rx * 1.04, cy - ry * 0.05], [cx - rx * 1.04, cy - ry * 0.55], [cx - rx * 0.6, top],
                    [cx + rx * 0.6, top], [cx + rx * 1.04, cy - ry * 0.55], [cx + rx * 1.04, cy - ry * 0.05],
                    [cx + rx * 0.88, cy - ry * 0.05], [cx + rx * 0.84, cy - ry * 0.55], [cx + rx * k, cy - ry * 0.62],
                    [cx - rx * 0.84, cy - ry * 0.55], [cx - rx * 0.88, cy - ry * 0.05]]
        if view == "side":
            return ell(cx, cy, rx * o, ry * o, -35, -195, 10) + [
                [cx - rx * 0.6, cy + ry * 0.05], [cx - rx * 0.3, cy - ry * 0.5], [cx + rx * 0.5, cy - ry * 0.58]]
        if view == "front":
            return ell(cx, cy, rx * o, ry * o, 8, -188, 14) + [
                [cx - rx * 0.88, cy - ry * 0.1], [cx - rx * 0.82, cy - ry * 0.52], [cx, cy - ry * 0.6],
                [cx + rx * 0.82, cy - ry * 0.52], [cx + rx * 0.88, cy - ry * 0.1]]
        return ell(cx, cy, rx * o, ry * o, 0, -192, 14) + [
            [cx - rx * 0.6, cy + ry * 0.05], [cx - rx * 0.45, cy - ry * 0.5], [cx + rx * 0.35, cy - ry * 0.6],
            [cx + rx * 0.92, cy - ry * 0.45], [cx + rx * 0.98, cy - ry * 0.05]]

    def hair_cap(self, kind, view):
        """simple's hair = an angular cap (flat crown, straight fringe, square sideburns); curly gets a zigzag
        crown, long drops straight to the shoulders; tied = the short cap swept back (a bun sits behind it)."""
        cx, cy, rx, ry = self.hcx[view], self.cy, self.rx, self.ry
        low = ry * (1.55 if kind == "long" else 0.12)

        def crown(x0, x1, y):
            if kind != "curly":
                return [[x0, y], [x1, y]]
            n = 5
            return [[x0 + (x1 - x0) * i / n, y - (2.5 if i % 2 else 0)] for i in range(n + 1)]
        top = cy - ry * 1.1
        if view == "side":
            return ([[cx - rx * 1.08, cy + low], [cx - rx * 1.1, cy - ry * 0.55], [cx - rx * 0.62, top - 0.5]]
                    + crown(cx - rx * 0.4, cx + rx * 0.45, top)
                    + [[cx + rx * 0.85, cy - ry * 0.7], [cx + rx * 0.78, cy - ry * 0.38], [cx + rx * 0.05, cy - ry * 0.42],
                       [cx - rx * 0.25, cy + ry * 0.05], [cx - rx * 0.6, cy + (low if kind == "long" else ry * 0.12)]])
        k = 0.25 if view == "three_quarter" else 0.0
        lf, rt = (1.12, 1.0) if view == "three_quarter" else (1.08, 1.08)
        return ([[cx - rx * lf, cy + low], [cx - rx * lf, cy - ry * 0.55], [cx - rx * 0.62, top]]
                + crown(cx - rx * 0.35, cx + rx * 0.45, top - 0.5)
                + [[cx + rx * 0.68, top], [cx + rx * rt, cy - ry * 0.55], [cx + rx * rt, cy + low],
                   [cx + rx * (rt - 0.18), cy + (low if kind == "long" else ry * 0.12)],
                   [cx + rx * (rt - 0.16), cy - ry * 0.4], [cx + rx * k, cy - ry * 0.48],
                   [cx - rx * (0.86 - k), cy - ry * 0.4],
                   [cx - rx * (lf - 0.18), cy + (low if kind == "long" else ry * 0.12)]])

    def beard(self, view):
        cx, cy, rx, ry = self.hcx[view], self.cy, self.rx, self.ry
        if view == "side":
            return [[cx - rx * 0.15, cy + ry * 0.1], [cx + rx * 0.05, cy + ry * 0.55], [cx + rx * 0.4, cy + ry * 1.05],
                    [cx + rx * 0.85, cy + ry * 0.95], [cx + rx * 1.0, cy + ry * 0.55], [cx + rx * 0.75, cy + ry * 0.5],
                    [cx + rx * 0.4, cy + ry * 0.4], [cx + rx * 0.15, cy + ry * 0.1]]
        fc = cx + (rx * 0.25 if view == "three_quarter" else 0)
        sl = 0.75 if view == "three_quarter" else 1.0
        return ([[fc + rx * 1.0 * (0.85 if view == "three_quarter" else 1), cy + ry * 0.05]]
                + ell(fc, cy + ry * 0.05, rx * 0.98, ry * 1.05, 10, 170, 9)
                + [[fc - rx * 0.98 * sl, cy + ry * 0.05], [fc - rx * 0.6 * sl, cy + ry * 0.42], [fc, cy + ry * 0.38],
                   [fc + rx * 0.6, cy + ry * 0.42]])


def head_outline(cx, cy, rx, ry, nose):
    """The head as one smooth outline with the nose bump in it (no separate nose disc with its own edge)."""
    pts = []
    for i in range(24):
        a = -180 + i * 15
        k = 1 + nose * math.exp(-((a - 12) / 11) ** 2)
        pts.append([cx + rx * k * math.cos(math.radians(a)), cy + ry * k * math.sin(math.radians(a))])
    return pts


def fsign(view, s):
    """x sign of side ``s`` ("l" / "r") in ``view``: front = the near side (_r) on the viewer's left, other views
    _r toward +x."""
    if view == "front":
        return -1 if s == "r" else 1
    return 1 if s == "r" else -1


def part(r, J, pid):
    parent, z, _zf, _zq = SKELETON[pid]
    return r.part(pid, [round(J[pid][0], 3), round(J[pid][1], 3)], parent=parent,
                  std=None if pid in ("headwear", "skirt") else pid, z=z)


def joints(P, G):
    cx = G.hcx["side"]
    J = {"hips": (0, P["Hy"]), "skirt": (0, P["Hy"]), "spine": (0, P["Hy"] - 5), "neck": (1, G.chin + 3), "head": (cx, G.chin),
         "hair": (cx, G.cy - G.ry), "headwear": (cx, G.cy - G.ry), "jaw": (cx + G.rx * 0.5, G.chin - 2),
         "eye_r": (cx + G.rx * 0.45, G.cy), "mouth": (cx + G.rx * 0.4, G.cy + G.ry * 0.5)}
    for s in ("l", "r"):
        ax, lx = G.arm_x("side", s), G.leg_x("side", s)
        J[f"arm_upper_{s}"] = (ax, P["Sy"] + 5)
        J[f"arm_lower_{s}"] = (ax + 1, P["Ey"])
        J[f"hand_{s}"] = (ax + 1.5 + P.get("bend", 0), P["Wy"])
        J[f"leg_upper_{s}"] = (lx, P["Hy"])
        J[f"leg_lower_{s}"] = (lx + P.get("knee", 0), P["Ky"])
        J[f"foot_{s}"] = (lx, P["Ay"])
    J["prop"] = (J["hand_r"][0], P["Wy"] + P["hl"] * 0.45)
    return J


def hand_at(G, view, s="r"):
    P = G.P
    hx = G.arm_x(view, s) + 1.5 + (0 if view == "side" else fsign(view, s) * 1.2)
    hx += P.get("bend", 0) if view != "front" else 0
    return hx, P["Wy"] + P["hl"] * 0.45, P["arm"][1] * P.get("hand_w", 1.08) / 2


def leg_fills(outfit: Outfit):
    """(upper, lower) leg fill slot for the bottom; bare legs = skin (follows skin_tone) unless "legs" is given
    (tights, socks)."""
    bare = "legs" if "legs" in (outfit.colours or {}) else "skin"
    if outfit.bottom == "skirt" or outfit.top == "dress":
        up, low = bare, bare
    elif outfit.bottom == "shorts":
        up, low = "trousers", bare
    else:
        up, low = "trousers", "trousers"
    return up, "shoe" if outfit.shoes == "boots" else low


def arm_fills(outfit: Outfit, style: str):
    sl = outfit.sleeve(style)
    return {"long": ("shirt", "shirt"), "short": ("shirt", "skin"), "none": ("skin", "skin")}[sl]


def neckline(r, G, v, g, style):
    """The presentation's neckline on the top: woman a scoop neck (skin, stroke none), man / person a shirt
    collar (professional: the light collar V; simple: man only, two shade collar points)."""
    P = G.P
    S = P["Sy"]
    if v == "side":
        c = G.width("side") * 0.25
    else:
        c = G.hcx[v] + (1.5 if v == "three_quarter" else 0)
    nw = G.rx * P.get("neck_w", 0.5)
    if g == "woman":
        if v != "side":
            k = 0.85 if v == "three_quarter" else 1.0
            pts = [[c - nw * 0.95 * k, S - 4.5]] + ell(c, S - 4.5, nw * 0.95 * k, 6.5, 170, 10, 7) + \
                [[c + nw * 0.95 * k, S - 4.5]]
            r.poly(pts, "$skin", smooth=style != "simple", stroke="none")
        return
    if style == "professional":
        r.poly([[c - 3.5, S - 4], [c + 3.5, S - 4], [c, S + 2]], "$collar", smooth=False)
        return
    if style == "simple" and g == "man":
        for s_ in ((-1, 1) if v == "front" else (1,) if v == "side" else (-1, 1)):
            r.poly([[c + s_ * nw * 0.2, S - 4], [c + s_ * nw * 0.95, S - 4], [c + s_ * nw * 0.15, S + 3.5]],
                   "$shirt.shade", stroke="none")


def draw_body(r, pen, G, J, style, outfit: Outfit):
    P = G.P
    pro = style == "professional"
    up_fill, low_fill = leg_fills(outfit)
    au_fill, al_fill = arm_fills(outfit, style)
    skirt = outfit.bottom == "skirt" or outfit.top == "dress"
    part(r, J, "hips")
    for g in GENDERS:
        for v in ALL_VIEWS:
            into(r, "" if g == "person" else g, v)
            pen.shape(G.hips(v, g), "$trousers" if not skirt else ("$shirt" if outfit.top == "dress" else "$trousers"),
                      tight=bool(P.get("shoulders")))
    if skirt:
        part(r, J, "skirt")
        for g in GENDERS:
            for v in ALL_VIEWS:
                into(r, "" if g == "person" else g, v)
                pen.shape(G.skirt(v, g), "$shirt" if outfit.top == "dress" else "$trousers", tight=True)
    part(r, J, "spine")
    for g in GENDERS:
        for v in ALL_VIEWS:
            into(r, "" if g == "person" else g, v)
            top = "shirt" if outfit.top in ("tee", "dress") else outfit.top
            t = G.torso(v, g, top)
            pen.shape(t, "$shirt", tight=bool(P.get("shoulders")))
            x0, x1 = min(p[0] for p in t), max(p[0] for p in t)
            if outfit.collar:
                neckline(r, G, v, g, style)
            if outfit.details:
                hb = (G.hcx[v], G.cy, G.rx, G.ry)
                outfit.details(Ctx(r, pen, style, v, g, P, hb, (x0, x1, P["Sy"], P["Hy"], max(p[1] for p in t)),
                                   hand_at(G, v), P["hd"] / ADULT[style]["hd"], FACE_LW[style]))
    part(r, J, "neck")
    for v in ALL_VIEWS:
        into(r, "", v)
        nx = 1 if v == "side" else G.hcx[v]
        nw = G.rx * P.get("neck_w", 0.5)
        pen.shape([[nx - nw / 2, G.chin - 6], [nx + nw / 2, G.chin - 6], [nx + nw / 2, P["Sy"] + 2],
                   [nx - nw / 2, P["Sy"] + 2]], "$skin.shade")
    r.draw()
    for s in ("l", "r"):
        far = s == "l"
        sh = ".shade" if far else ""
        aw, lw = P["arm"], P["leg"]
        for seg, a, b, w, slot in (("arm_upper", P["Sy"] + 5, P["Ey"], (aw[0], (aw[0] + aw[1]) / 2), au_fill),
                                   ("arm_lower", P["Ey"], P["Wy"], ((aw[0] + aw[1]) / 2, aw[1]), al_fill)):
            part(r, J, f"{seg}_{s}")
            for v in ALL_VIEWS:
                into(r, "", v)
                ax = G.arm_x(v, s)
                spread = 0 if v == "side" else fsign(v, s) * (1.2 if seg == "arm_lower" else 0)
                off = 1 if seg == "arm_lower" else 0
                fill = f"${slot}{sh}" if (v != "front" and far) else f"${slot}"
                a0 = a
                if seg == "arm_upper" and P.get("shoulders"):
                    a0 = a + (2.5 if v == "side" else 4.5)
                x0, x1 = ax + off, ax + off + 0.5 + spread
                if seg == "arm_lower" and v != "front":
                    x1 += P.get("bend", 0)
                pen.limb((x0, a0), (x1, b), w[0], w[1], fill)
                if P.get("shoulders") and not (far and v != "front"):
                    k = -1 if v != "front" else -fsign(v, s)
                    top = a0 + (3 if seg == "arm_upper" else 1)
                    r.line([[x0 + k * (w[0] / 2 - 0.9), top], [x1 + k * (w[1] / 2 - 0.9), b - 1]], f"${slot}.shade",
                           1.25, smooth=False)
        part(r, J, f"hand_{s}")
        for v in ALL_VIEWS:
            into(r, "", v)
            hx = G.arm_x(v, s) + 1.5 + (0 if v == "side" else fsign(v, s) * 1.2)
            hx += P.get("bend", 0) if v != "front" else 0
            fill = "$skin.shade" if (far and v != "front") else "$skin"
            hw = aw[1] * P.get("hand_w", 1.08)
            y0, y1 = P["Wy"] - 2, P["Wy"] + P["hl"]
            if pro:
                tdir = 1 if v != "front" else -fsign(v, s)
                r.poly([[hx - hw / 2, y0], [hx + hw / 2, y0], [hx + hw / 2 + 0.5, y1 - 2], [hx, y1 + 0.5],
                        [hx - hw / 2 - 0.5, y1 - 2]], fill, smooth=True)
                r.poly([[hx + tdir * hw * 0.3, y0 + 2.5], [hx + tdir * (hw / 2 + 1.8), y0 + 4],
                        [hx + tdir * (hw / 2 + 1.5), y0 + 6.5], [hx + tdir * hw * 0.3, y0 + 6.5]], fill, smooth=True)
            else:
                r.poly(chamfer([[hx - hw / 2, y0], [hx + hw / 2, y0], [hx + hw / 2, y1 - 1.5],
                                [hx + hw * 0.3, y1], [hx - hw / 2, y1]], 1.6), fill)
        kw = lw[1] + (lw[0] - lw[1]) * (0.3 if P.get("shoulders") else 0.5)
        for seg, a, b, w, slot in (("leg_upper", P["Hy"], P["Ky"], (lw[0], kw), up_fill),
                                   ("leg_lower", P["Ky"], P["Ay"], (kw * (0.95 if P.get("shoulders") else 1), lw[1]),
                                    low_fill)):
            part(r, J, f"{seg}_{s}")
            for v in ALL_VIEWS:
                into(r, "", v)
                lx = G.leg_x(v, s)
                fill = f"${slot}{sh}" if (far and v != "front") else f"${slot}"
                kx = lx + (P.get("knee", 0) if v != "front" else 0)
                pen.limb((lx if seg == "leg_upper" else kx, a), (kx if seg == "leg_upper" else lx, b), w[0], w[1], fill)
        part(r, J, f"foot_{s}")
        fl, fh = P["foot"]
        for v in ALL_VIEWS:
            into(r, "", v)
            lx = G.leg_x(v, s)
            fill = f"$shoe{sh}" if (far and v != "front") else "$shoe"
            shoe = bool(P.get("shoulders"))
            if v == "side" and shoe:
                bx, tx = lx - lw[1] / 2 - 1.5, lx + fl - lw[1] / 2
                pts = [[bx + 0.5, P["Ay"] - 2], [lx + lw[1] / 2, P["Ay"] - 2], [tx - fl * 0.45, -fh * 0.72],
                       [tx - 2.5, -fh * 0.55], [tx, -fh * 0.25], [tx - 0.3, 0], [bx, 0], [bx - 0.3, -fh * 0.5]]
            elif v == "side":
                pts = [[lx - lw[1] / 2 - 1, P["Ay"] - 2], [lx + lw[1] / 2, P["Ay"] - 2],
                       [lx + fl - lw[1] / 2, -fh * 0.55], [lx + fl - lw[1] / 2, 0], [lx - lw[1] / 2 - 1.5, 0]]
            elif v == "front":
                fw = lw[1] + 3
                pts = [[lx - fw / 2, P["Ay"] - 2], [lx + fw / 2, P["Ay"] - 2], [lx + fw / 2 + 0.5, 0],
                       [lx - fw / 2 - 0.5, 0]]
            else:
                fw = lw[1] + 1
                pts = [[lx - fw / 2, P["Ay"] - 2], [lx + fw / 2, P["Ay"] - 2], [lx + fw / 2 + fl * 0.35, -fh * 0.4],
                       [lx + fw / 2 + fl * 0.35, 0], [lx - fw / 2 - 0.5, 0]]
            pen.shape(pts, fill, tight=shoe)
            if shoe and not (far and v != "front"):
                xs = [p[0] for p in pts]
                pen.shape([[min(xs) + 0.3, -2.4], [max(xs) - 0.3, -2.4], [max(xs) - 0.5, 0], [min(xs) + 0.5, 0]],
                          "$shoe.shade", tight=True, stroke="none")
    r.draw()


def draw_head(r, pen, G, J, style, hair="short", outfit: Optional[Outfit] = None):
    P = G.P
    hd, rx, ry, cy = P["hd"], G.rx, G.ry, G.cy
    simple, pro = style in ("simple", "rounded"), style == "professional"
    part(r, J, "head")
    for v in ALL_VIEWS:
        into(r, "", v)
        cx = G.hcx[v]
        if v == "side":
            r.ellipse(cx - rx * 0.08, cy + ry * 0.08, rx * 0.17, ry * 0.2, "$skin")
            r.poly(head_outline(cx, cy, rx, ry, 0.2), "$skin", smooth=True)
            if style != "simple":
                r.ellipse(cx - rx * 0.08, cy + ry * 0.08, max(rx * 0.08, 1.4), ry * 0.11, "$skin.shade",
                          stroke="none")
        elif v == "front":
            for s in (-1, 1):
                r.ellipse(cx + s * rx * 0.98, cy + ry * 0.08, rx * 0.15, ry * 0.18, "$skin")
            r.ellipse(cx, cy, rx, ry, "$skin")
            r.ellipse(cx, cy + ry * 0.22, rx * 0.1, ry * 0.08, "$skin.shade", stroke="none")
        else:
            r.ellipse(cx - rx * 0.62, cy + ry * 0.08, rx * 0.15, ry * 0.19, "$skin")
            r.poly(head_outline(cx, cy, rx, ry, 0.14), "$skin", smooth=True)
        if pro:
            r.ellipse(cx - rx * 0.4, cy - ry * 0.62, rx * 0.26, ry * 0.1, "$skin.light", rotate=-25, stroke="none")
    ex = {"side": [(G.hcx["side"] + rx * 0.45, 1.0)],
          "front": [(G.hcx["front"] - rx * 0.38, 1.0), (G.hcx["front"] + rx * 0.38, 1.0)],
          "three_quarter": [(G.hcx["three_quarter"] + rx * 0.05, 1.0), (G.hcx["three_quarter"] + rx * 0.62, 0.78)]}
    ey = cy + ry * 0.02
    part(r, J, "eye_r")
    lw = {"rounded": 2.8, "simple": 2.4, "professional": 1.4}[style]
    outer = {"side": (1,), "front": (-1, 1), "three_quarter": (-1, 1)}
    for lashes in (False, True):
        for v in ALL_VIEWS:
            into(r, "lashes" if lashes else "", v)
            for (x, k), o in zip(ex[v], outer[v]):
                ew = hd * {"rounded": 0.065, "simple": 0.06, "professional": 0.055}[style] * k
                eh = hd * (0.08 if pro else 0.085)
                if simple:
                    r.ellipse(x, ey, hd * 0.06 * k, hd * 0.075, "$eye", stroke="none")
                else:
                    r.ellipse(x, ey, hd * 0.055 * k, hd * 0.08, "$eye", stroke="none")
                    r.circle(x + hd * 0.018, ey - hd * 0.03, max(hd * 0.033, 1.3), "#ffffff", stroke="none")
                if lashes:
                    bx, by = x + o * ew * 0.9, ey - eh * 0.35
                    r.line([[bx, by], [bx + o * ew * 0.8, by - eh * 0.18]], "$eye", lw * 0.7, smooth=False)
    r.draw()
    for v in ALL_VIEWS:
        into(r, "closed", v)
        for x, k in ex[v]:
            w = hd * 0.07 * k
            r.line([[x - w, ey], [x, ey + w * 0.5], [x + w, ey]], "$eye", lw)
    r.draw()
    part(r, J, "mouth")
    for v in ALL_VIEWS:
        into(r, "", v)
        if v == "side" and pro:
            mx = G.hcx[v] + rx * 0.7
            r.line([[mx - rx * 0.2, cy + ry * 0.58], [mx, cy + ry * 0.55]], "$eye", lw * 0.8, smooth=False)
        elif v == "side":
            mx = G.hcx[v] + rx * 0.4
            r.line([[mx - rx * 0.13, cy + ry * 0.47], [mx + rx * 0.01, cy + ry * 0.55], [mx + rx * 0.15, cy + ry * 0.47]],
                   "$eye", lw)
        else:
            mx = G.hcx[v] + (rx * 0.34 if v == "three_quarter" else 0)
            w = rx * (0.2 if v == "front" else 0.17)
            r.line([[mx - w, cy + ry * 0.48], [mx, cy + ry * 0.58], [mx + w, cy + ry * 0.48]], "$eye", lw)
    r.draw()
    part(r, J, "hair")
    for kind, name in [(hair, "")] + [(k, k) for k in HAIR_STYLES] + [("headscarf", "headscarf")]:
        fill = "$scarf" if kind == "headscarf" else "$hair"
        for v in ALL_VIEWS:
            into(r, name, v)
            for pts in G.hair(kind, v):
                pen.shape(pts, fill)
    r.draw()
    part(r, J, "jaw")
    for v in VIEWS:
        r.draw(v)
    for v in ALL_VIEWS:
        into(r, "beard", v)
        pen.shape(G.beard(v), "$hair")
    r.draw()


def view_joints(G, v):
    """Where a facing view draws the limb pivots (view joint_x), so motions turn the limbs about them."""
    P = G.P
    out = {}
    for s in ("l", "r"):
        ax = G.arm_x(v, s)
        spread = fsign(v, s) * 1.2
        out[f"arm_upper_{s}"] = ax
        out[f"arm_lower_{s}"] = ax + 1
        out[f"hand_{s}"] = ax + 1.5 + spread + (P.get("bend", 0) if v != "front" else 0)
        for seg in ("leg_upper", "leg_lower", "foot"):
            out[f"{seg}_{s}"] = G.leg_x(v, s)
    out["prop"] = hand_at(G, v)[0]
    out["neck"] = out["head"] = out["hair"] = out["headwear"] = G.hcx[v]
    return out


def set_views(r, G, style=""):
    for v in VIEWS:
        col = 2 if v == "front" else 3
        pose = {}
        jx = view_joints(G, v)
        for p in r.data["parts"]:
            if v in (p.get("swaps") or {}):
                z = SKELETON[p["id"]][col]
                pose[p["id"]] = {"swap": v, **({"z": z} if z != SKELETON[p["id"]][1] else {})}
                rot = VIEW_ROT[v].get(p["id"], 0) + (PRO_STANCE[v].get(p["id"], 0) if style == "professional" else 0)
                if rot:
                    pose[p["id"]]["rotate"] = rot
                if p["id"] in jx and p["id"] not in ("hair", "headwear"):
                    pose[p["id"]]["joint_x"] = round(jx[p["id"]], 2)
        r.view(v, pose)
    return r


def _clip_ctx(r, pen, style, P, G, view, gender="person"):
    return Ctx(r, pen, style, view, gender, P, (G.hcx[view], G.cy, G.rx, G.ry), (0, 0, P["Sy"], P["Hy"], P["Hy"]),
               hand_at(G, view), P["hd"] / ADULT[style]["hd"], FACE_LW[style])


def build_crisp(style, P, outfit, hair) -> Rig:
    """simple / professional body."""
    G = Geo(P)
    J = joints(P, G)
    r = Rig("Person", "biped", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    pen = Pen(r, style)
    draw_body(r, pen, G, J, style, outfit)
    draw_head(r, pen, G, J, style, hair, outfit)
    extras(r, J, style, P, outfit, lambda v: _clip_ctx(r, pen, style, P, G, v))
    r.data["merge_outline"] = ["arm_upper_r"] + (["arm_upper_l"] if P.get("shoulders") else [])
    set_views(r, G, style)
    return r


def extras(r, J, style, P, outfit, ctx_of):
    """The outfit's headwear and held prop parts (drawn per view by the role's callables)."""
    if outfit.headwear:
        part(r, J, "headwear")
        for v in ALL_VIEWS:
            into(r, "", v)
            outfit.headwear(ctx_of(v))
        for v in ALL_VIEWS:
            into(r, "none", v)
        r.draw()
    if outfit.prop:
        part(r, J, "prop")
        if outfit.prop_behind:
            r.data["parts"][-1]["z"] = SKELETON["hand_r"][1] - 0.5
        for v in ALL_VIEWS:
            into(r, "", v)
            outfit.prop(ctx_of(v))
        r.draw()


# ── rounded: the pilot-1 picture-book person, parametrised ────────────────

def _xd(d: str, f) -> str:
    """Map every coordinate pair of absolute path data (M / L / Q / C / Z) through f(x, y)."""
    out, nums = [], []
    for tok in re.findall(r"[A-Za-z]|-?\d+(?:\.\d+)?", d):
        if tok.isalpha():
            out.append(tok)
            continue
        nums.append(float(tok))
        if len(nums) == 2:
            x, y = f(*nums)
            out += [f"{x:.2f}", f"{y:.2f}"]
            nums = []
    return " ".join(out)


R_HAIR = {
    "short": {"side": "M -24 -110 Q -32 -146 0 -152 Q 26 -154 32 -132 Q 18 -140 6 -134 Q -6 -130 -10 -118 "
                      "Q -16 -106 -24 -110 Z",
              "front": "M -29 -112 Q -34 -150 0 -153 Q 34 -150 29 -112 Q 26 -132 12 -136 Q 0 -128 -12 -136 "
                       "Q -26 -132 -29 -112 Z",
              "three_quarter": "M -26 -112 Q -32 -150 2 -153 Q 30 -152 31 -128 Q 18 -138 8 -132 Q -4 -134 -12 -124 "
                               "Q -18 -110 -26 -112 Z"},
    "cropped": {"side": "M -22 -116 Q -28 -148 2 -150.5 Q 24 -151 29 -137 Q 18 -142 8 -141 Q -4 -139 -10 -130 "
                        "Q -15 -118 -22 -116 Z",
                "front": "M -26.5 -122 Q -30 -150 0 -151 Q 30 -150 26.5 -122 Q 24 -138 12 -141 Q 0 -139 -12 -141 "
                         "Q -24 -138 -26.5 -122 Z",
                "three_quarter": "M -23 -120 Q -28 -150 3 -151 Q 28 -150 29 -132 Q 18 -141 8 -141 "
                                 "Q -4 -140 -12 -132 Q -17 -120 -23 -120 Z"},
    "long": {"side": "M -26 -86 Q -36 -146 0 -152 Q 26 -154 32 -132 Q 18 -140 6 -134 Q -6 -130 -8 -116 "
                     "Q -8 -96 -12 -86 Z"},
    "headscarf": {"side": "M -30 -100 Q -36 -150 2 -156 Q 32 -154 34 -128 Q 22 -138 8 -136 Q 4 -128 10 -104 "
                          "Q -4 -92 -30 -100 Z",
                  "three_quarter": "M -32 -104 Q -38 -156 2 -158 Q 34 -156 33 -122 Q 26 -136 6 -137 "
                                   "Q -8 -132 -12 -118 Q -14 -100 -2 -92 Q -22 -88 -32 -104 Z"},
}
R_LONG_FRONT = ("M -26 -134 Q -38 -126 -37 -104 L -36 -88 Q -31 -84 -25 -88 Q -27 -108 -24 -124 Z",
                "M 26 -134 Q 38 -126 37 -104 L 36 -88 Q 31 -84 25 -88 Q 27 -108 24 -124 Z")
R_LONG_TQ = "M -22 -136 Q -36 -128 -36 -104 L -35 -88 Q -29 -83 -22 -88 Q -24 -108 -18 -124 Z"
R_SCARF_FRONT = ("M -34 -110 Q -38 -158 0 -159 Q 38 -158 34 -110 Q 30 -134 0 -137 Q -30 -134 -34 -110 Z",
                 "M -26 -132 Q -38 -124 -35 -104 Q -30 -90 -12 -90 Q -26 -102 -24 -124 Z",
                 "M 26 -132 Q 38 -124 35 -104 Q 30 -90 12 -90 Q 26 -102 24 -124 Z")
R_CURLS = {"side": ((-20, -118, 9), (-22, -134, 10), (-10, -146, 11), (6, -150, 11), (21, -142, 10), (-12, -126, 8)),
           "front": ((-26, -118, 9), (-27, -134, 10), (-15, -147, 11), (2, -152, 11), (18, -147, 11), (27, -134, 10),
                     (26, -118, 9)),
           "three_quarter": ((-24, -118, 9), (-25, -134, 10), (-12, -147, 11), (5, -152, 11), (20, -146, 10),
                             (28, -134, 8))}
R_BUN = {"side": (-19, -146, 10), "front": (0, -155, 10), "three_quarter": (-13, -151, 10)}
R_BEARD = {"side": "M -2 -118 Q 0 -98 14 -94 Q 28 -94 32 -106 Q 22 -100 12 -106 Q 4 -112 -2 -118 Z",
           "front": "M -24 -116 Q -24 -94 0 -91 Q 24 -94 24 -116 Q 16 -100 7 -99 Q 0 -98 -7 -99 Q -16 -100 -24 -116 Z",
           "three_quarter": "M -14 -118 Q -12 -96 10 -92 Q 28 -94 30 -110 Q 22 -100 14 -100 Q 4 -100 -14 -118 Z"}
R_EYES = {"side": ((18, -124, 3.8, 5.2),), "front": ((-10, -122, 3.8, 5.2), (10, -122, 3.8, 5.2)),
          "three_quarter": ((6, -123, 3.4, 5.0), (20, -123, 3.8, 5.2))}


def build_rounded(P, outfit, hair) -> Rig:
    """Picture-book person: big round head (about 0.4 of the height), bean body, stubby pill legs, arms long
    enough (shoulder low on the torso) that a wave clears the face; dot eyes with a catchlight, blush cheeks."""
    import _rounded as RD
    A = ADULT["rounded"]
    k = P["hd"] / A["hd"]
    bw, lk = P.get("bw", 1.0), P.get("lw_k", 1.0)
    hcy = -P["top"] + P["hd"] / 2
    chin = hcy + P["hd"] / 2

    def H(x, y):
        return x * k, hcy + (y + 122) * k

    def hp(d):
        return _xd(d, H)
    S, Hy, Ky, Ay, Ey, Wy = P["Sy"], P["Hy"], P["Ky"], P["Ay"], P["Ey"], P["Wy"]
    r = Rig("Person", "biped", line={"colour": "$line", "width": 3}, colours=dict(COLOURS["rounded"]))
    pen = Pen(r, "rounded")
    up_fill, low_fill = leg_fills(outfit)
    au_fill, al_fill = arm_fills(outfit, "rounded")
    skirt = outfit.bottom == "skirt" or outfit.top == "dress"
    bfill = "$shirt" if outfit.top == "dress" else "$trousers"
    cut = {"person": (1.0, 1.0, 1.0), "man": (0.86, 1.2, 0.86), "woman": (1.0, 0.86, 1.2)}
    hem_drop = {"jacket": (Ky - Hy) * 0.3, "coat": (Ky - Hy) * 0.82}.get(outfit.top, 0.0)
    r.part("hips", [0, Hy], std="hips", z=0)
    for g in GENDERS:
        cb, ct, ch = cut[g]
        for v, rx_ in (("side", 18), ("front", 22), ("three_quarter", 20)):
            into(r, "" if g == "person" else g, v)
            r.ellipse(1 if v == "three_quarter" else 0, Hy, rx_ * bw * ch, 13 * bw, bfill if skirt else "$trousers")
    r.draw()
    if skirt:
        r.part("skirt", [0, Hy], parent="hips", z=4.5)
        for g in GENDERS:
            ch = cut[g][2]
            for v, r0, o in (("side", 18, 0), ("front", 17, 0), ("three_quarter", 19, 1)):
                into(r, "" if g == "person" else g, v)
                sw = (r0 + 3) * bw * min(ch, 1.0 if v == "front" else ch)
                RD.rpoly(r, [[o - sw * 0.75, Hy - 10], [o + sw * 0.75, Hy - 10], [o + sw * 1.1, Ky + 3],
                             [o - sw * 1.1, Ky + 3]], bfill, rad=6)
        r.draw()
    r.part("spine", [0, Hy - 6], parent="hips", std="spine", z=2)
    for g in GENDERS:
        cb, ct, ch = cut[g]
        for v, (r0, r1), o in (("side", (18, 16), 0), ("front", (21, 19), 0), ("three_quarter", (20, 18), 1)):
            into(r, "" if g == "person" else g, v)
            y0 = Hy - 8
            r_bot, r_top = r0 * bw * cb, r1 * bw * ct
            if hem_drop or g == "woman":
                hy = Hy + (hem_drop or 4)
                hr = r0 * bw * ((0.98 if v == "front" else 1.06) if hem_drop else 1.12) * cb
                top = ell(o + (1 if v != "front" else 0), S, r_top, r_top, 180, 360, 13)
                pts = top + [[o + r_bot, y0 - 4], [o + hr, hy], [o - hr, hy], [o - r_bot, y0 - 4]]
                r.poly(even(chamfer(pts, 5), 3), "$shirt", smooth=True)
            else:
                r.capsule([o, y0], [o + (1 if v != "front" else 0), S], r_bot, r_top, "$shirt")
            if outfit.details:
                outfit.details(Ctx(r, pen, "rounded", v, g, P, (H(4 if v == "side" else 3 if o else 0, -122)[0], hcy,
                                                                 27 * k, 27 * k),
                                   (o - r0 * bw, o + r0 * bw, S - r1 * bw, Hy, Hy + max(hem_drop, 4)),
                                   (3, Wy + 4, 7 * lk), k, FACE_LW["rounded"]))
    r.draw()
    r.part("neck", [2, S - 4], parent="spine", std="neck", z=1)
    for v, x in (("side", 2), ("front", 0), ("three_quarter", 1)):
        into(r, "", v)
        r.capsule([x, S - 2], [x, max(S - 14, chin - 3)], 6 * k, 6 * k, "$skin.shade")
    r.draw()
    r.part("head", [2, chin - 1], parent="neck", std="head", z=6)
    hx, hy = H(4, -122)
    r.ellipse(hx, hy, 27 * k, 27 * k, "$skin")
    r.ellipse(*H(31, -116), 5 * k, 5.5 * k, "$skin")
    r.ellipse(*H(-6, -120), 5 * k, 7 * k, "$skin.shade")
    r.ellipse(*H(16, -110), 5 * k, 3 * k, "$cheek").line([H(17, -104), H(22, -102.5), H(26, -105.5)], "$mouth", 2.4)
    r.draw("front").ellipse(*H(-28, -120), 5 * k, 7 * k, "$skin").ellipse(*H(28, -120), 5 * k, 7 * k, "$skin")
    r.ellipse(*H(0, -122), 28 * k, 27 * k, "$skin").ellipse(*H(-14, -110), 5 * k, 3 * k, "$cheek")
    r.ellipse(*H(14, -110), 5 * k, 3 * k, "$cheek")
    r.line([H(-6, -104), H(0, -101), H(6, -104)], "$mouth", 2.4).draw()
    r.draw("three_quarter").ellipse(*H(3, -122), 27 * k, 27 * k, "$skin").ellipse(*H(-20, -120), 5 * k, 7 * k,
                                                                                    "$skin.shade")
    r.ellipse(*H(28, -114), 4 * k, 4.5 * k, "$skin").ellipse(*H(22, -108), 4.5 * k, 3 * k, "$cheek")
    r.line([H(10, -103), H(16, -101), H(21, -104)], "$mouth", 2.4).draw()
    r.part("eye_r", list(H(18, -124)), parent="head", std="eye_r", z=9)
    for lashes in (False, True):
        for v in ALL_VIEWS:
            into(r, "lashes" if lashes else "", v)
            for i, (x, y, erx, ery) in enumerate(R_EYES[v]):
                RD.eye(r, *H(x, y), erx * k, ery * k)
                if lashes:
                    o = 1 if (v == "side" or i == len(R_EYES[v]) - 1) else -1
                    bx, by = H(x + o * erx * 0.85, y - ery * 0.45)
                    r.line([[bx, by], [bx + o * 3.0 * k, by - 1.2 * k]], "$eye", 1.8, smooth=False)
    for v in ALL_VIEWS:
        into(r, "closed", v)
        for x, y, erx, _ery in R_EYES[v]:
            RD.closed_eye(r, *H(x, y), erx * k)
    r.draw()
    r.part("hair", list(H(-2, -136)), parent="head", std="hair", z=8)

    def draw_hair(kind, v):
        if kind == "bald":
            return
        if kind == "curly":
            for cx, cy, rr in R_CURLS[v]:
                r.circle(*H(cx, cy), rr * k, "$hair")
            return
        if kind == "headscarf":
            if v == "front":
                for d in R_SCARF_FRONT:
                    r.path(hp(d), "$scarf")
            else:
                r.path(hp(R_HAIR["headscarf"][v]), "$scarf")
            return
        if kind == "bun":
            bx, by, br = R_BUN[v]
            r.circle(*H(bx, by), br * k, "$hair")
            kind = "short"
        if kind == "long":
            if v == "side":
                r.path(hp(R_HAIR["long"]["side"]), "$hair")
                return
            r.path(hp(R_HAIR["short"][v]), "$hair")
            for d in (R_LONG_FRONT if v == "front" else (R_LONG_TQ,)):
                r.path(hp(d), "$hair")
            return
        r.path(hp(R_HAIR[kind][v]), "$hair")
    for kind, name in [(hair, "")] + [(kk, kk) for kk in HAIR_STYLES] + [("headscarf", "headscarf")]:
        for v in ALL_VIEWS:
            into(r, name, v)
            draw_hair(kind, v)
    r.draw()
    r.part("jaw", list(H(20, -104)), parent="head", std="jaw", z=7)
    r.draw("front").draw()
    r.draw("three_quarter").draw()
    for v in ALL_VIEWS:
        into(r, "beard", v)
        r.path(hp(R_BEARD[v]), "$hair")
    r.draw()
    au, al = P["arm"][0] / 2, P["arm"][1] / 2
    lu, ll = P["leg"][0] / 2, P["leg"][1] / 2
    fl, fh = P["foot"]
    fxa = 27 * bw
    near_x = P.get("arm_x", 3)
    under = {"leg_upper": 1.0, "leg_lower": 1.1, "foot": 1.2} if outfit.tucked() else {}
    for s, dx, z, sh in (("l", -4, -20, ".shade"), ("r", near_x, 20, "")):
        fxs = -fxa if s == "r" else fxa
        r.part(f"arm_upper_{s}", [dx, S], parent="spine", std=f"arm_upper_{s}", z=z)
        r.capsule([dx, S], [dx + 1, Ey], au, au - 0.5, f"${au_fill}" + sh)
        r.draw("front").capsule([fxs, S], [fxs * 1.08, Ey], au, au - 0.5, f"${au_fill}").draw()
        r.part(f"arm_lower_{s}", [dx + 1, Ey], parent=f"arm_upper_{s}", std=f"arm_lower_{s}", z=z + 1)
        r.capsule([dx + 1, Ey], [dx + 2, Wy], al, al - 0.5, f"${al_fill}" + sh)
        r.draw("front").capsule([fxs * 1.08, Ey], [fxs * 1.12, Wy], al, al - 0.5, f"${al_fill}").draw()
        r.part(f"hand_{s}", [dx + 2, Wy], parent=f"arm_lower_{s}", std=f"hand_{s}", z=z + 2)
        r.circle(dx + 3, Wy + 4 * lk, 7 * lk, "$skin" + sh)
        r.draw("front").circle(fxs * 1.12, Wy + 4 * lk, 7 * lk, "$skin").draw()
        lx = -2.0 if s == "l" else 1.5
        lf = (-9 if s == "r" else 9) * bw
        r.part(f"leg_upper_{s}", [lx, Hy + 4], parent="hips", std=f"leg_upper_{s}",
               z=under.get("leg_upper", z - 5) if s == "r" else z - 5)
        r.capsule([lx, Hy + 4], [lx, Ky], lu, lu - 0.5, f"${up_fill}" + sh)
        r.draw("front").capsule([lf, Hy + 4], [lf, Ky], lu, lu - 0.5, f"${up_fill}").draw()
        r.part(f"leg_lower_{s}", [lx, Ky], parent=f"leg_upper_{s}", std=f"leg_lower_{s}",
               z=under.get("leg_lower", z - 4) if s == "r" else z - 4)
        r.capsule([lx, Ky], [lx, Ay], ll + 0.5, ll, f"${low_fill}" + sh)
        r.draw("front").capsule([lf, Ky], [lf, Ay], ll + 0.5, ll, f"${low_fill}").draw()
        r.part(f"foot_{s}", [lx, Ay + 1], parent=f"leg_lower_{s}", std=f"foot_{s}",
               z=under.get("foot", z - 3) if s == "r" else z - 3)
        r.ellipse(lx + fl * 0.5, -fh, fl, fh, "$shoe" + sh)
        r.draw("front").ellipse(lf + (-3 if s == "r" else 3) * bw, -fh, fl * 0.84, fh, "$shoe").draw()
    J = {p["id"]: p["joint"] for p in r.data["parts"]}
    J["prop"] = [near_x + 1.5, Wy + 4 * lk]
    J["headwear"] = list(H(-2, -136))

    def ctx_of(v):
        hcx = {"side": H(4, 0)[0], "front": 0.0, "three_quarter": H(3, 0)[0]}[v]
        hand = {"side": (near_x + 3, Wy + 4 * lk), "front": (-fxa * 1.12, Wy + 4 * lk),
                "three_quarter": (near_x + 3, Wy + 4 * lk)}[v]
        return Ctx(r, pen, "rounded", v, "person", P, (hcx, hcy, (28 if v == "front" else 27) * k, 27 * k),
                   (-18 * bw, 18 * bw, S - 16 * bw, Hy, Hy + max(hem_drop, 4)), (*hand, 7 * lk), k, FACE_LW["rounded"])
    extras(r, {pid: tuple(j) for pid, j in J.items()}, "rounded", P, outfit, ctx_of)
    fx = {"prop": {"joint_x": round(-fxa * 1.12, 2)}}
    for s, kk in (("r", -1), ("l", 1)):
        spread = P.get("spread", 0.0)
        # (the far arm hangs straight against the short torso: no ink-filled wedge; the near arm clears the
        # legs)
        fx.update({f"arm_upper_{s}": {"joint_x": round(fxa * kk, 2), "rotate": 4 + spread if s == "r" else -5 + spread},
                   f"arm_lower_{s}": {"joint_x": round(fxa * 1.08 * kk, 2), "rotate": 12 if s == "r" else 8},
                   f"hand_{s}": {"joint_x": round(fxa * 1.12 * kk, 2)},
                   f"leg_upper_{s}": {"joint_x": round(9 * bw * kk, 2)}, f"leg_lower_{s}": {"joint_x": round(9 * bw * kk, 2)},
                   f"foot_{s}": {"joint_x": round(9 * bw * kk, 2)}})
    far = {f"{k}_l": under[k] - 0.4 if under else z for k, z in (("leg_upper", 15), ("leg_lower", 16), ("foot", 17))}
    RD.views(r, "front", {"arm_upper_l": 20, "arm_lower_l": 21, "hand_l": 22, **far, "prop": 23}, fx)
    RD.views(r, "three_quarter", {})
    return r


# ── common: variants, stoop, metadata ─────────────────────────────────────

def stoop(r: Rig, P: Dict[str, Any], px: float) -> None:
    """Older: lean the upper body forward (side full, three-quarter half): x += px * height above the hips."""
    if not px:
        return
    H, top = P["Hy"], -P["top"]
    upper = {"spine", "neck", "head", "hair", "headwear", "jaw", "eye_r", "mouth", "brow_r", "arm_upper_l",
             "arm_lower_l", "hand_l", "arm_upper_r", "arm_lower_r", "hand_r", "prop", "ear_l", "ear_r"}

    def f(y, k):
        return px * k * max(0.0, min(1.0, (H - y) / (H - top)))

    def mv(sh, k):
        for a, b in (("cx", "cy"), ("x", "y")):
            if a in sh:
                sh[a] += f(sh[b], k)
        for key in ("a", "b"):
            if key in sh:
                sh[key] = [sh[key][0] + f(sh[key][1], k), sh[key][1]]
        if "points" in sh:
            sh["points"] = [[x + f(y, k), y] for x, y in sh["points"]]
        if "d" in sh:
            sh["d"] = _xd(sh["d"], lambda x, y: (x + f(y, k), y))
    for p in r.data["parts"]:
        if p["id"] not in upper:
            continue
        p["joint"] = [p["joint"][0] + f(p["joint"][1], 1.0), p["joint"][1]]
        for sh in p.get("shapes") or []:
            mv(sh, 1.0)
        for name, dr in (p.get("swaps") or {}).items():
            k = 0.0 if (name == "front" or name.endswith("@front")) else \
                0.5 if (name == "three_quarter" or name.endswith("@three_quarter")) else 1.0
            for sh in dr.get("shapes") or []:
                mv(sh, k)
    for v, pose in (r.data.get("views") or {}).items():
        k = 0.0 if v == "front" else 0.5
        for pid, pr in pose.items():
            if pid in upper and isinstance(pr, dict):
                j = next(p["joint"] for p in r.data["parts"] if p["id"] == pid)
                if "joint_x" in pr:
                    pr["joint_x"] = round(pr["joint_x"] + f(j[1], k), 2)
                elif k != 1.0:
                    pr["joint_x"] = round(j[0] - f(j[1], 1.0) + f(j[1], k), 2)


BARE = {"torso": "shirt", "legs": "trousers", "feet": "shoe"}


def creature(style: str, P: Dict[str, Any], outfit: Outfit, bare=("torso", "feet"), lean: float = 0.0) -> Rig:
    """The person's skeleton and body for a creature that draws its own head (module docstring)."""
    r = build_rounded(P, outfit, "bald") if style == "rounded" else build_crisp(style, P, outfit, "bald")
    stoop(r, P, lean)
    own = ("head", "eye_r", "mouth", "jaw")
    r.data["parts"] = [p for p in r.data["parts"] if p["id"] != "hair"]
    slots = {f"${BARE[b]}" for b in bare}
    for p in r.data["parts"]:
        if p["id"] in own:
            p["shapes"], p["swaps"] = [], {}
            continue
        p["swaps"] = {k: d for k, d in (p.get("swaps") or {}).items() if k.split("@")[0] not in ("man", "woman")}
        for d in [p] + list(p["swaps"].values()):
            for sh in d.get("shapes") or []:
                slot, _, tone = str(sh.get("fill") or "").partition(".")
                if slot in slots:
                    sh["fill"] = "$skin" + (f".{tone}" if tone else "")
    for pose in r.data["views"].values():
        pose.pop("hair", None)
    return r


YOUNG = ("baby", "child")


def add_variants(r: Rig, style: str, outfit: Outfit, hair: str, preset: str = "adult") -> None:
    cols = r.data["colours"]
    r.variant("gender", "person", colours={})
    for g in ("man", "woman"):
        sw = {"spine": g, "hips": g}
        if any(p["id"] == "skirt" for p in r.data["parts"]):
            sw["skirt"] = g
        if GENDER_HAIR.get(g) and GENDER_HAIR[g] != hair:
            sw["hair"] = GENDER_HAIR[g]
        if g == "woman":
            sw["eye_r"] = "lashes"
        r.variant("gender", g, swaps=sw)
    for kind in HAIR_STYLES:
        r.variant("hair_style", kind, swaps={"hair": kind})
    r.variant("skin_tone", "default", colours={})
    for tone, hexcol in C.ASSET_SKIN_TONES.items():
        extra = {k: v for k, v in (TONE_INK.get(tone) or {}).items() if k in cols}
        r.variant("skin_tone", tone, colours={"skin": hexcol, **extra})
    if preset not in YOUNG:
        r.variant("beard", "beard", swaps={"jaw": "beard"})
    else:
        g = r.data["variants"]["gender"]
        g["boy"], g["girl"] = dict(g["man"]), dict(g["woman"])
    r.variant("headwear", "headscarf", swaps={"hair": "headscarf"})
    if outfit.headwear:
        r.variant("headwear", "none", swaps={"headwear": "none"})


def build(style: str, meta: Dict[str, Any], preset: str = "adult", outfit: Optional[Outfit] = None,
          hair: Optional[str] = None, colours: Optional[Dict[str, str]] = None, name: Optional[str] = None,
          props: Optional[Dict[str, Any]] = None) -> Rig:
    """The person body in one style + the role's outfit + every variant + the face contract (module docstring);
    ``props`` = body measures of the preset to change (e.g. rounded ``arm_x``)."""
    import _faces
    outfit = outfit or Outfit()
    hair = hair or "short"
    P = {**scaled(style, preset), **(props or {})}
    r = build_rounded(P, outfit, hair) if style == "rounded" else build_crisp(style, P, outfit, hair)
    pr = PRESETS[preset]
    if pr.get("hair"):
        r.data["colours"]["hair"] = pr["hair"]
    r.data["colours"].update(colours or {})
    r.data["colours"].update(outfit.colours or {})
    r.data["name"] = name or str(meta.get("name") or "Person").replace("_", " ").capitalize()
    r.asset(style=style, **{"size_cm": pr["size_cm"], "age": preset, **meta})
    stoop(r, P, pr.get("stoop", 0.0) if style != "rounded" else pr.get("stoop", 0.0) * 0.5)
    add_variants(r, style, outfit, hair, preset)
    if style == "rounded":
        r.data["merge_outline"] = ["arm_upper_r"]
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} {meta.get('name', 'person').replace('_', ' ')} ({preset}), side view facing "
                             "right; three-quarter and front views; variants gender (person / man / woman), "
                             "hair_style, skin_tone, beard, headwear in every view; hair colour param.")
    return _faces.add(r, style)


# ── check sheets / variant grids / save (role builders' CLI) ──────────────

def variant_picks(raw: Dict[str, Any]):
    """Every variant value (one at a time), the hair colours, then a few combinations."""
    picks = [{}]
    for p, vals in (raw.get("variants") or {}).items():
        picks += [{p: v} for v in vals if v not in ("default", "person")]
    picks += [{"hair": c} for c in C.ASSET_HAIR_COLOURS]
    picks += [{"gender": "woman", "skin_tone": "dark", "hair_style": "curly"},
              {"gender": "man", "skin_tone": "medium", "beard": "beard"},
              {"gender": "woman", "headwear": "headscarf", "skin_tone": "medium_dark"},
              {"gender": "man", "skin_tone": "light", "hair": "red", "hair_style": "bun"}]
    have = set(raw.get("variants") or {}) | {"hair"}
    return [pk for pk in picks if set(pk) <= have and pk.get("gender") not in ("boy", "girl")]


def variant_grid(raw, out: str, dark: bool = False) -> None:
    """Rows = views, columns = every variant / param value + combos (the sheet's variants row is capped)."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import asset_sheet as SH
    picks = variant_picks(raw)
    rows = []
    for view in ("",) + VIEWS:
        rows.append([SH._shot(raw, extra={"variant": pk, **({"view": view} if view else {})}, px=220)[0]
                     for pk in picks])
    cw = max(t.width for row in rows for t in row) + 6
    lab = 30
    w = cw * len(picks)
    h = lab + sum(max(t.height for t in row) + 8 for row in rows)
    sheet = Image.new("RGBA", (w, h), "#24262b" if dark else "#f4f1ea")
    dr = ImageDraw.Draw(sheet)
    for i, pk in enumerate(picks):
        txt = " ".join(str(v) for v in pk.values()) or "default"
        dr.text((i * cw + 2, 2), txt[:22], fill="#d8d8d8" if dark else "#333333")
        dr.text((i * cw + 2, 14), txt[22:44], fill="#d8d8d8" if dark else "#333333")
    y = lab
    for row in rows:
        rh = max(t.height for t in row)
        for i, t in enumerate(row):
            sheet.alpha_composite(t, (i * cw + (cw - t.width) // 2, y + rh - t.height))
        y += rh + 8
    sheet.save(out)


def main(build_fn, meta: Dict[str, Any], argv=None, default_out: str = "") -> int:
    """Role builder CLI: check sheets per style (no save), --variants grids light + dark, --save when clear."""
    ap = argparse.ArgumentParser(description=f"{meta.get('name', 'person')} in every style (shared person body)")
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=default_out or os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                                 "batch3", str(meta.get("id", "person"))))
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--variants", action="store_true", help="also grids: every variant / param x every view")
    ap.add_argument("--no-sheet", action="store_true", help="skip the check sheet (variant grids only)")
    ap.add_argument("--tag", default="", help="suffix for the sheet file names (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    iid = meta.get("id", "person")
    bad = 0
    for style in a.style or list(STYLES):
        raw = build_fn(style).data
        if a.variants:
            variant_grid(raw, os.path.join(a.out, f"{iid}-{style}-variants{a.tag}.png"))
            variant_grid(raw, os.path.join(a.out, f"{iid}-{style}-variants-dark{a.tag}.png"), dark=True)
        found = []
        if not a.no_sheet:
            sheet, found = SH.check_sheet(raw)
            sheet.save(os.path.join(a.out, f"{iid}-{style}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        bad += bool(found)
        print(style, "issues:", found or "none")
    return 1 if bad else 0
