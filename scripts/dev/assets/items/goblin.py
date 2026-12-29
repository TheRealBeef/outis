#!/usr/bin/env python3
""""goblin" in every style (rounded, simple, professional): a small green folk-tale goblin on the shared person
skeleton (``_person_base.py``), with its own proportions, head, ears and tunic.

Short legs, long arms, a slight stoop, bare feet; a bald head with a long drooping nose, a jutting chin, one fang and
big pointed ears (own parts, so they turn with the head); a ragged brown tunic with a dark belt and a gold buckle.
Both hands stay free. Variants: colour (red, grey) recolours the skin in every view.

    python scripts/dev/assets/items/goblin.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/goblin.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
import _rounded as RD  # noqa: E402
from outis_anim import Rig, bounds, chord_split, spline  # noqa: E402

META = dict(id="goblin", name="goblin", emoji="1F47A", group="smileys_emotion", subgroup="face-costume",
            kind="character", template="biped", plan="upright", drawn="side", main="skin", tier=3, size_cm=110,
            tags=["goblin", "creature", "monster", "fantasy", "fairy tale", "folklore", "character"],
            aliases=["hobgoblin", "imp"])
VIEWS = ("side", "three_quarter", "front")

PROPS = {
    "rounded": dict(PB.ADULT["rounded"], hd=52, top=124, Sy=-63, Hy=-36, Ky=-20, Ay=-8, Ey=-40, Wy=-19,
                    arm_x=9, leg=(15, 13), foot=(13, 6.5), spread=4, bw=1.08),
    "simple": dict(PB.ADULT["simple"], hd=41, top=134, Sy=-88, Hy=-47, Ky=-26, Ay=-8, Ey=-61, Wy=-34, tw=36, fw=48,
                   arm=(12.5, 10), foot=(25, 9), hand_w=1.4),
    "professional": dict(PB.ADULT["professional"], hd=31, top=164, Sy=-128, Hy=-72, Ky=-39, Ay=-7, Ey=-93, Wy=-58,
                         tw=43, fw=54, foot=(27, 9), hand_w=1.15, neck_w=0.8),
}
STOOP = {"rounded": 5.0, "simple": 8.0, "professional": 13.0}
COLOURS = {
    "rounded": {"skin": "#5cc46a", "line": "#1f4a24", "shirt": "#b5713c", "belt": "#5d4037", "buckle": "#ffd23f",
                "eye": "#2b2118", "tooth": "#fff3dc"},
    "simple": {"skin": "#5cc46a", "line": "#2f6b39", "shirt": "#b98552", "belt": "#5d4037", "buckle": "#ffd23f",
               "eye": "#2b2118", "tooth": "#fff3dc"},
    "professional": {"skin": "#4e9a58", "line": "#244a2a", "shirt": "#975f3c", "belt": "#5d4037", "buckle": "#e2b843",
                     "eye": "#262b33", "tooth": "#f8efdc"},
}
COATS = {
    "rounded": {"red": {"skin": "#e8443a", "line": "#5a1410"}, "grey": {"skin": "#9aa3ad", "line": "#343a42"}},
    "simple": {"red": {"skin": "#e8443a", "line": "#8a2820"}, "grey": {"skin": "#9aa3ad", "line": "#4a5058"}},
    "professional": {"red": {"skin": "#c94a3f", "line": "#55201b"}, "grey": {"skin": "#9b9ea3", "line": "#3c3f44"}},
}
NONE = {"stroke": "none"}

# head points in head units: (u, v) = (x / rx, y / ry) from the skull's centre
HEAD = {
    "simple": {
        "side": [(-.95, -.3), (-.62, -.88), (-.15, -1), (.4, -.95), (.8, -.55), (.86, -.2), (1.42, .02), (1.84, .42),
                 (1.68, .62), (1.3, .36), (.92, .36), (.84, .6), (1.04, .82), (.8, 1), (.25, .96), (-.5, .6), (-.9, .25)],
        "front": [(-1.02, -.3), (-.62, -.88), (-.25, -1), (.25, -1), (.62, -.88), (1.02, -.3), (.95, .2), (.5, .78),
                  (.2, 1), (-.2, 1), (-.5, .78), (-.95, .2)],
        "three_quarter": [(-1, -.3), (-.64, -.88), (-.2, -1), (.32, -.98), (.76, -.7), (.98, -.25), (.95, .25),
                          (.76, .74), (.5, 1), (.15, .98), (-.45, .68), (-.92, .2)]},
    "professional": {
        "side": [(-.98, -.1), (-.88, -.52), (-.55, -.87), (-.1, -1), (.35, -.95), (.7, -.7), (.88, -.42), (.84, -.2),
                 (1.15, -.08), (1.55, .14), (1.8, .46), (1.74, .66), (1.54, .56), (1.3, .36), (.95, .32), (.9, .48),
                 (.82, .62), (1.0, .78), (.96, .96), (.68, 1), (.2, .88), (-.35, .66), (-.8, .35)],
        "front": [(-1.02, -.15), (-.92, -.55), (-.55, -.9), (0, -1), (.55, -.9), (.92, -.55), (1.02, -.15), (.9, .28),
                  (.62, .68), (.28, .96), (0, 1), (-.28, .96), (-.62, .68), (-.9, .28)],
        "three_quarter": [(-1, -.12), (-.88, -.55), (-.5, -.9), (.05, -1), (.55, -.9), (.88, -.55), (.98, -.15),
                          (.92, .28), (.8, .68), (.58, .96), (.32, 1), (-.05, .9), (-.5, .65), (-.88, .28)]},
}
# noses of the facing views (the side view's is in the head outline)
NOSE = {
    "front": [(-.1, -.2), (.1, -.2), (.2, .14), (.26, .32), (.12, .48), (-.12, .48), (-.26, .32), (-.2, .14)],
    "three_quarter": [(.24, -.2), (.5, -.2), (.95, .06), (1.38, .4), (1.32, .6), (1.08, .54), (.7, .36), (.3, .3)],
}
# ears: base top, belly top, tip, belly bottom, base bottom
EAR = {
    "side": {"r": [(-.12, -.34), (-.75, -.62), (-1.95, -.86), (-1.2, .02), (-.22, .3)],
             "l": [(-.3, -.6), (-.7, -1.02), (-1.5, -1.4), (-1.05, -.66), (-.6, -.25)]},
    "front": {"r": [(-.8, -.42), (-1.35, -.62), (-2.3, -.72), (-1.62, .06), (-.8, .28)]},
    "three_quarter": {"r": [(-.62, -.38), (-1.2, -.6), (-2.1, -.76), (-1.42, .06), (-.66, .3)],
                      "l": [(.7, -.42), (1.12, -.6), (1.72, -.7), (1.38, -.1), (.8, .16)]},
}
EAR["front"]["l"] = [(-u, v) for u, v in EAR["front"]["r"]]
EAR_Z = {"side": (8, 3), "front": (3, 3), "three_quarter": (8, 3)}
EYE = {"side": [(.44, 1.0)], "front": [(-.42, 1.0), (.42, 1.0)], "three_quarter": [(.02, 1.0), (.66, .85)]}
MOUTH = {"side": [(.22, .5), (.46, .66), (.74, .58)], "front": [(-.32, .6), (0, .74), (.32, .6)],
         "three_quarter": [(.12, .56), (.4, .74), (.7, .6)]}
FANG = {"side": .5, "front": .2, "three_quarter": .28}


class Head:
    """Head units to rig coords in one view (the stoop carries the head forward)."""

    def __init__(self, style, P, view):
        self.ry = P["hd"] / 2
        self.rx = self.ry * {"rounded": 1.0, "simple": 1.04, "professional": .96}[style]
        self.cy = -P["top"] + self.ry
        k = {"side": 1.0, "three_quarter": .5, "front": 0.0}[view]
        lean = STOOP[style] * k * (P["Hy"] - self.cy) / (P["Hy"] + P["top"])
        self.cx = {"side": 3.0, "three_quarter": 1.5, "front": 0.0}[view] + lean

    def at(self, u, v):
        return [round(self.cx + u * self.rx, 2), round(self.cy + v * self.ry, 2)]

    def pts(self, uv):
        return [self.at(u, v) for u, v in uv]


def drawing(view):
    return None if view == "side" else view


def redraw(r: Rig, pid: str) -> None:
    """Empty a part of the shared person body, ready for the goblin's own drawings."""
    p = next(p for p in r.data["parts"] if p["id"] == pid)
    p["shapes"], p["swaps"] = [], {}


def leaf(uv, k):
    """The ear pulled in towards its middle: the inner ear."""
    mx = sum(u for u, _ in uv) / len(uv)
    my = sum(v for _, v in uv) / len(uv)
    return [(mx + (u - mx) * k, my + (v - my) * k) for u, v in uv]


def flesh(r, style, pts, fill, **kw):
    if style == "simple":
        return r.poly(PB.chamfer(pts, 1.6), fill, **kw)
    if style == "rounded":
        return RD.rpoly(r, pts, fill, rad=9, **kw)
    return r.poly(pts, fill, smooth=True, **kw)


def skull(r, style, H, v):
    if style == "rounded":
        r.ellipse(*H.at(0, 0), H.rx, H.ry, "$skin")
        if v == "side":
            r.ellipse(*H.at(.55, .68), H.rx * .4, H.ry * .32, "$skin")
            line = H.pts(spline([(.6, 0), (.98, .04), (1.24, .22), (1.34, .52)], per=2, closed=False))
            w = [H.rx * (.28 - .08 * i / (len(line) - 1)) for i in range(len(line))]
            for i in range(len(line) - 1):
                r.capsule(line[i], line[i + 1], w[i], w[i + 1], "$skin")
        elif v == "three_quarter":
            r.capsule(H.at(.42, .02), H.at(1.08, .26), H.rx * .2, H.rx * .24, "$skin")
            r.poly(H.pts([(.5, .22), (.8, .33), (1.05, .41), (1.2, .36), (1.02, .46), (.74, .42)]), "$skin.shade",
                   smooth=True, **NONE)
        else:
            r.poly(H.pts(NOSE[v]), "$skin.shade", smooth=True, **NONE)
        return
    hull = H.pts(HEAD[style][v])
    flesh(r, style, hull, "$skin")
    if style == "simple":
        a, b = {"side": ((1.1, .5), (-.5, .72)), "front": ((1.1, -.1), (.1, 1.1)),
                "three_quarter": ((1.1, .1), (.1, 1.1))}[v]
        if v != "side":
            _lit, dark = chord_split(PB.chamfer(hull, 1.6), H.at(*a), H.at(*b), least=4)
            if dark and sum(p[0] for p in dark) / len(dark) < sum(p[0] for p in _lit) / len(_lit):
                dark = _lit
            if dark:
                r.poly(dark, "$skin.shade", **NONE)
    if v == "three_quarter":
        flesh(r, style, H.pts(NOSE[v]), "$skin")
        r.poly(H.pts([(.36, .22), (.72, .3), (1.1, .48), (1.3, .54), (1.08, .53), (.7, .4), (.34, .34)]),
               "$skin.shade", smooth=style != "simple", **NONE)
    elif v == "front":
        flesh(r, style, H.pts(NOSE[v]), "$skin.shade", **NONE)
        if style == "professional":
            flesh(r, style, H.pts([(-.1, -.2), (.06, -.2), (.1, .12), (.13, .3), (0, .38), (-.17, .3), (-.15, .12)]),
                  "$skin", **NONE)
    if style == "professional":
        r.ellipse(*H.at(-.3, -.66), H.rx * .26, H.ry * .09, "$skin.light", rotate=-25, **NONE)


def draw_face(r, style, P):
    heads = {v: Head(style, P, v) for v in VIEWS}
    hd = P["hd"]
    if not any(p["id"] == "mouth" for p in r.data["parts"]):
        r.part("mouth", [0, 0], parent="head", std="mouth", z=10)
    for s in ("l", "r"):
        r.part(f"ear_{s}", heads["side"].at(-.3, -.05), parent="head", std=f"ear_{s}", z=EAR_Z["side"][s == "l"])
    lw = PB.FACE_LW[style]
    for v in VIEWS:
        H, d = heads[v], drawing(v)
        r.on("head", d)
        skull(r, style, H, v)
        for s in ("l", "r"):
            r.on(f"ear_{s}", d)
            far = s == "l" and v != "front"
            uv = EAR[v][s]
            flesh(r, style, H.pts(uv), "$skin.shade" if far else "$skin")
            if not far:
                flesh(r, style, H.pts(leaf(uv, .56)), "$skin.shade", **NONE)
        r.on("eye_r", d)
        ey = -.1
        for u, k in EYE[v]:
            x, y = H.at(u, ey)
            if style == "rounded":
                RD.eye(r, x, y, 3.9 * k, 5.2)
            elif style == "simple":
                r.ellipse(x, y, hd * .062 * k, hd * .078, "$eye", **NONE)
            else:
                r.ellipse(x, y, hd * .058 * k, hd * .08, "$eye", **NONE)
                r.circle(x + hd * .018, y - hd * .03, max(hd * .033, 1.3), "#ffffff", **NONE)
        r.on("eye_r", PB.dname("closed", v))
        for u, k in EYE[v]:
            x, y = H.at(u, ey)
            if style == "rounded":
                RD.closed_eye(r, x, y, 3.9 * k)
            else:
                w = hd * .07 * k
                r.line([[x - w, y], [x, y + w * .5], [x + w, y]], "$eye", lw)
        r.on("mouth", d).line(H.pts(MOUTH[v]), "$line", lw)
        fx, w = FANG[v], {"rounded": .085, "simple": .1, "professional": .09}[style]
        top = {"side": .62, "front": .66, "three_quarter": .68}[v]
        r.on("jaw", d).poly(H.pts([(fx - w, top), (fx + w, top), (fx, top + .2)]), "$tooth", **NONE)
    joints = {"head": (-.05, 1), "eye_r": (.44, -.1), "mouth": (.48, .58), "jaw": (.5, .6)}
    for p in r.data["parts"]:
        if p["id"] in joints:
            p["joint"] = heads["side"].at(*joints[p["id"]])
        p.setdefault("swaps", {})
    ears = {"side": {"r": (-.3, -.05)}, "front": {"r": (-.85, -.05), "l": (.85, -.05)},
            "three_quarter": {"r": (-.65, -.05), "l": (.75, -.1)}}
    for v in ("front", "three_quarter"):
        pose, H = r.data["views"][v], heads[v]
        pose["head"] = {"swap": v, "joint_x": H.at(0, 1)[0]}
        pose["eye_r"] = {"swap": v, "joint_x": H.at(EYE[v][0][0], 0)[0]}
        pose["jaw"] = {"swap": v, "joint_x": H.at(FANG[v], 0)[0]}
        pose["mouth"] = {"swap": v}
        for i, s in enumerate(("r", "l")):
            pose[f"ear_{s}"] = {"swap": v, "z": EAR_Z[v][i], "joint_x": H.at(*ears[v][s])[0]}


def draw_tunic(r, style, P):
    """The skirt of the tunic: a torn zigzag hem, a belt over the waist and its buckle."""
    redraw(r, "skirt")
    part = next(p for p in r.data["parts"] if p["id"] == "skirt")
    part["z"] = 18 if style == "rounded" else 5.5  # over the leg tops (rounded legs sit in front of the torso)
    Hy, Ky, Ay = P["Hy"], P["Ky"], P["Ay"]
    y1 = Ky + (Ay - Ky) * {"rounded": .15, "simple": .1, "professional": 0.0}[style]
    y0 = Hy - {"rounded": 8, "simple": 7, "professional": 7}[style]
    tooth = {"rounded": 5.5, "simple": 6, "professional": 6}[style]
    bh = {"rounded": 7, "simple": 7, "professional": 5.5}[style]
    for v in VIEWS:
        r.on("skirt", drawing(v))
        half = {"rounded": {"side": 19, "front": 25, "three_quarter": 20}[v],
                "simple": {"side": P["tw"] / 2, "front": P["fw"] * .45, "three_quarter": (P["tw"] + P["fw"]) * .24}[v],
                "professional": {"side": P["tw"] / 2 - .5, "front": P["fw"] * .47,
                                 "three_quarter": (P["tw"] + P["fw"]) * .25}[v]}[style]
        o = 1.5 if v == "three_quarter" else 0
        low = half + {"rounded": 3, "simple": 4, "professional": 3}[style]
        n = 6
        hem = [[o + low - 2 * low * i / n, y1 + (tooth * .5 if i % 2 else -tooth * .5)] for i in range(n + 1)]
        pts = [[o - half, y0], [o + half, y0]] + hem
        if style == "rounded":
            RD.rpoly(r, pts, "$shirt", rad=3.5)
        else:
            r.poly(PB.chamfer(pts, 1.4), "$shirt")
        if style != "rounded":
            r.poly([[o + half * .62, y0 + bh], [o + half - 2, y0 + bh], [o + low - 3, y1 - tooth * .7],
                    [o + low * .68, y1 - tooth * .3]], "$shirt.shade", **NONE)
        e = {"rounded": 3.2, "simple": 2.2, "professional": 1.2}[style]
        b0 = y0 + e
        r.poly([[o - half + e * .6, b0], [o + half - e * .6, b0], [o + half - e * .4, b0 + bh],
                [o - half + e * .4, b0 + bh]], "$belt", **NONE)
        bx = o + {"side": half * .55, "front": 0, "three_quarter": half * .3}[v]
        bw = bh * (.45 if v == "side" else .62)
        r.poly([[bx - bw, b0 + .4], [bx + bw, b0 + .4], [bx + bw, b0 + bh - .4], [bx - bw, b0 + bh - .4]],
               "$buckle", **NONE)


def claws(r, style, P):
    """Two blunt toe claws on each bare foot (side views: along the toe; front: side by side)."""
    w = {"rounded": 4.2, "simple": 4.2, "professional": 2.8}[style]
    e = {"rounded": 2.6, "simple": 1.2, "professional": .8}[style]
    for s in ("l", "r"):
        part = next(p for p in r.data["parts"] if p["id"] == f"foot_{s}")
        for v in VIEWS:
            shapes = part["shapes"] if v == "side" else (part["swaps"].get(v) or {}).get("shapes")
            if not shapes:
                continue
            x0, y0, x1, _y1 = bounds(shapes[:1])
            mid = (x0 + x1) / 2
            xs = [mid - w * 1.0, mid + w * 1.0] if v == "front" else [x1 - e - w * .9, x1 - e - w * 2.7]
            if style == "rounded" and v != "front":
                xs = [x - 2.0 for x in xs]
            r.on(part["id"], drawing(v))
            tone = "$tooth.shade" if s == "l" and v != "front" else "$tooth"
            for x in xs:
                r.poly([[x - w * .5, -e], [x - w * .4, -e - w * .9], [x + w * .4, -e - w * .9], [x + w * .5, -e]],
                       tone, **NONE)


def build(style: str):
    import _faces
    P = dict(PROPS[style])
    outfit = PB.Outfit(top="dress", sleeves="none", collar=False)
    r = PB.creature(style, P, outfit, bare=("feet",), lean=STOOP[style])
    if style == "rounded":  # a stout front torso that meets the arms: no ink-filled slot between them
        spine = next(p for p in r.data["parts"] if p["id"] == "spine")
        for sh in spine["swaps"]["front"]["shapes"]:
            for key in ("r", "r2"):
                if key in sh:
                    sh[key] *= 1.2
    claws(r, style, P)
    draw_tunic(r, style, P)
    draw_face(r, style, P)
    if style == "rounded":  # the near arm hangs against the tunic, as the far one: no ink-filled wedge
        r.data["views"]["front"]["arm_upper_r"]["rotate"] = 0
        r.data["views"]["front"]["arm_lower_r"]["rotate"] = 4
    r.data["colours"] = dict(COLOURS[style])
    r.data["name"] = "Goblin"
    r.data["merge_outline"] = ["arm_upper_r"] + (["arm_upper_l"] if style == "professional" else [])
    r.asset(style=style, **META)
    for name, cols in COATS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} green goblin with big pointed ears, a long drooping nose, one fang "
                             "and a ragged brown tunic, side view facing right; three-quarter and front views; both "
                             "hands free; colour variants red and grey.")
    return _faces.add(r, style)


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets", "goblin"))


if __name__ == "__main__":
    sys.exit(main())
