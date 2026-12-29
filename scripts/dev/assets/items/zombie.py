#!/usr/bin/env python3
""""zombie" in every style (rounded, simple, professional), on the shared person body (``_person_base.py``).

Drawn here: sickly green skin, shadowed eyes, a slack mouth with two teeth, a stitched scar, straggly hair (long for the
woman), a slouch, a torn off-white shirt with a loose red tie and a ragged hem (part "rags"), torn sleeves and trouser
legs, one shoe lost (the near foot is bare). Both hands stay free.

States: plain | reaching (arms held out) | slumped (arms dangling forward).
Variants: gender person / man / woman; colour green (as drawn) / grey / blue skin.

    python scripts/dev/assets/items/zombie.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/zombie.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
import _rounded as RD  # noqa: E402
from outis_anim import bounds, even  # noqa: E402

META = dict(id="zombie", name="zombie", emoji="1F9DF", group="people_body", subgroup="person-fantasy",
            kind="character", template="biped", plan="upright", drawn="side", main="skin", tier=3, size_cm=172,
            tags=["zombie", "undead", "walking dead", "monster", "horror", "halloween", "fantasy", "people",
                  "character"], aliases=["undead", "walking dead"])
VIEWS = PB.ALL_VIEWS
NONE = {"stroke": "none"}
STOOP = {"rounded": 5.0, "simple": 9.0, "professional": 14.0}
COLOURS = {
    "rounded": {"skin": "#7ed06a", "line": "#234a1f", "shirt": "#fff3dc", "trousers": "#5f86b8", "shoe": "#8a5a3c",
                "hair": "#5d4a45", "tie": "#e8443a", "bruise": "#8f7fb0", "eye": "#2b2118", "tooth": "#fff3dc"},
    "simple": {"skin": "#7ed06a", "line": "#3d7033", "shirt": "#fff3dc", "trousers": "#6a88b0", "shoe": "#8a5a3c",
               "hair": "#5d4a45", "tie": "#e8443a", "bruise": "#8f7fb0", "eye": "#2b2118", "tooth": "#fff3dc"},
    "professional": {"skin": "#86ad72", "line": "#36482d", "shirt": "#f1ead9", "trousers": "#64758c", "shoe": "#7a4a2a",
                     "hair": "#614d47", "tie": "#c94a3f", "bruise": "#7f7592", "eye": "#262b33", "tooth": "#f8efdc"},
}
COATS = {
    "grey": {"rounded": ("#a9b2ab", "#343d38"), "simple": ("#a9b2ab", "#525e57"), "professional": ("#a0a69f", "#3c433e")},
    "blue": {"rounded": ("#6fb4e8", "#173c5c"), "simple": ("#6fb4e8", "#2f6690"), "professional": ("#7f9fb8", "#2c4254")},
}

# head units: (u, v) = (x / rx, y / ry) from the skull's centre
EYES = {"rounded": {"side": [(.52, -.07)], "front": [(-.36, 0), (.36, 0)], "three_quarter": [(.63, -.04), (.11, -.04)]},
        "crisp": {"side": [(.45, .02)], "front": [(-.38, .02), (.38, .02)], "three_quarter": [(.05, .02), (.62, .02)]}}
HAIR = {
    "side": [(-1.0, .3), (-1.24, .12), (-1.06, -.2), (-1.3, -.5), (-.98, -.7), (-1.0, -1.08), (-.58, -1.02), (-.3, -1.34),
             (.02, -1.08), (.4, -1.28), (.56, -.98), (.98, -.88), (.8, -.52), (.52, -.7), (.3, -.36), (.06, -.62),
             (-.16, -.24), (-.4, -.42), (-.52, .06), (-.72, -.06)],
    "front": [(-1.02, .22), (-1.24, .02), (-1.08, -.34), (-1.28, -.66), (-.9, -.8), (-.78, -1.16), (-.38, -1.06),
              (-.1, -1.34), (.2, -1.08), (.56, -1.24), (.72, -.9), (1.14, -.8), (1.06, -.44), (1.24, -.14), (1.02, .08),
              (.86, -.1), (.84, -.46), (.58, -.66), (.36, -.4), (.14, -.68), (-.12, -.42), (-.36, -.68), (-.6, -.34),
              (-.84, -.44), (-.88, -.06)],
    "three_quarter": [(-1.0, .28), (-1.24, .08), (-1.08, -.3), (-1.28, -.6), (-.92, -.78), (-.86, -1.12), (-.44, -1.05),
                      (-.16, -1.34), (.14, -1.08), (.5, -1.25), (.66, -.92), (1.06, -.82), (.98, -.42), (.8, -.62),
                      (.56, -.38), (.34, -.66), (.08, -.4), (-.16, -.66), (-.36, -.26), (-.56, -.4), (-.62, .04),
                      (-.8, -.02)],
}
# the woman's straggly lengths, under the same crown
LOCKS = {
    "side": [[(-.9, -.6), (-.36, -.4), (-.42, .3), (-.3, .9), (-.5, 1.2), (-.62, 1.0), (-.8, 1.55), (-1.0, 1.15),
              (-1.26, 1.4), (-1.2, .4)]],
    "front": [[(-.98, -.6), (-.84, -.3), (-.88, .4), (-.76, 1.0), (-.92, 1.3), (-1.02, 1.05), (-1.22, 1.5), (-1.3, .9),
               (-1.24, 0)],
              [(.98, -.6), (.84, -.3), (.88, .4), (.76, .9), (.94, 1.15), (1.04, .95), (1.2, 1.4), (1.3, .8), (1.24, 0)]],
    "three_quarter": [[(-.9, -.6), (-.56, -.3), (-.62, .4), (-.5, 1.0), (-.72, 1.25), (-.82, 1.0), (-1.04, 1.5),
                       (-1.24, .95), (-1.2, .1)]],
}
MOUTH = {"side": [(.28, .44), (.56, .4), (.8, .46), (.7, .7), (.46, .74), (.3, .64)],
         "front": [(-.36, .46), (0, .4), (.36, .5), (.28, .74), (-.04, .8), (-.3, .68)],
         "three_quarter": [(.04, .46), (.36, .4), (.68, .5), (.6, .74), (.32, .8), (.08, .68)]}
SCAR = {"side": ((-.3, .2), (.12, .6)), "front": ((-.82, .3), (-.5, .62)), "three_quarter": ((-.5, .28), (-.16, .62))}

# a hand held out at the viewer, its fingers hanging (hand sizes from its centre)
CLAW = [(-.85, -.95), (.85, -.95), (1.08, -.1), (1.0, 1.15), (.52, 1.15), (.4, .5), (.28, 1.45), (-.28, 1.45), (-.4, .5),
        (-.52, 1.15), (-1.0, 1.15), (-1.08, -.1)]


def outline(sh):
    """A limb shape (capsule or poly) as points."""
    if sh["shape"] == "capsule":
        (ax, ay), (bx, by), n = sh["a"], sh["b"], 24
        t = math.degrees(math.atan2(by - ay, bx - ax))
        return PB.ell(ax, ay, sh["r"], sh["r"], t + 90, t + 270, n) + PB.ell(bx, by, sh["r2"], sh["r2"], t - 90, t + 90, n)
    return sh["points"]


class Zombie:
    def __init__(self, style):
        self.style = style
        self.P = P = PB.scaled(style, "adult")
        outfit = PB.Outfit(top="shirt", sleeves="short", collar=False, details=self.shirt)
        if style == "rounded":
            self.r = PB.build_rounded(P, outfit, "bald")
            self.heads = {v: (cx, -122.0, 28.0 if v == "front" else 27.0, 27.0)
                          for v, cx in (("side", 4.0), ("front", 0.0), ("three_quarter", 3.0))}
        else:
            self.r = PB.build_crisp(style, P, outfit, "bald")
            G = PB.Geo(P)
            self.heads = {v: (G.hcx[v], G.cy, G.rx, G.ry) for v in VIEWS}
        self.parts = {p["id"]: p for p in self.r.data["parts"]}

    def at(self, v, uv):
        cx, cy, rx, ry = self.heads[v]
        return [[round(cx + a * rx, 2), round(cy + b * ry, 2)] for a, b in uv]

    def cloth(self, pts, fill, rad=2.6, **kw):
        """A ragged outline in the style's own corners."""
        if self.style == "rounded":
            return RD.rpoly(self.r, pts, fill, rad=rad, **kw)
        return self.r.poly(PB.chamfer(pts, 1.0 if self.style == "simple" else .5), fill, smooth=False, **kw)

    def drawings(self, pid):
        """(drawing name, its record) of a body part's own drawings."""
        p = self.parts[pid]
        return [(None, p)] + [(n, d) for n, d in (p.get("swaps") or {}).items() if d.get("shapes")]

    # ── clothes ──

    def shirt(self, c):
        """Loose tie with a torn end, a rip in the shirt showing the skin."""
        x0, x1, top, waist, _hem = c.torso
        S, w, st = c.P["Sy"], x1 - x0, self.style
        H = waist - S
        cx = {"side": x1 - w * .24, "front": 0.0, "three_quarter": 1.5 + w * .1}[c.view]
        if st == "rounded":
            cx = {"side": 11.0, "front": 0.0, "three_quarter": 6.0}[c.view]
        k = {"rounded": 1.25, "simple": 1.1, "professional": .95}[st]
        y0 = S - (2 if st == "rounded" else 1)
        ln = H * (.62 if st != "rounded" else .72)
        c.r.poly([[cx - 3.4 * k, y0], [cx + 3.4 * k, y0 + 1], [cx + 2 * k, y0 + 6 * k], [cx - 2.2 * k, y0 + 5.4 * k]],
                 "$tie.shade", **NONE)
        c.r.poly([[cx - 1.8 * k, y0 + 5.2 * k], [cx + 1.8 * k, y0 + 5.6 * k], [cx + 1.2 * k, y0 + ln * .85],
                  [cx - .6 * k, y0 + ln * .74], [cx - 2.6 * k, y0 + ln], [cx - 5.4 * k, y0 + ln * .86]], "$tie", **NONE)
        if c.view == "side":
            rx, ry = x0 + w * .36, S + H * .7
        else:
            rx, ry = cx + w * .22, S + H * .56
        if st == "rounded":
            ry = S + H * .34
        ln2, wd = {"rounded": (6.5, 2.4), "simple": (7, 2.6), "professional": (7, 1.7)}[st]
        for ox, oy in ((-wd * 1.5, -wd), (wd * 1.5, wd)):       # two claw rips
            x, y = rx + ox, ry + oy
            c.r.poly([[x + ln2 * .55, y - ln2 * .9], [x + wd * 1.1, y + wd * .4], [x - ln2 * .55, y + ln2 * .9],
                      [x - wd * 1.1, y - wd * .4]], "$skin", smooth=False, **NONE)

    def rags(self):
        """The shirt tail: a ragged hem over the trousers, following each presentation's hips."""
        P, st = self.P, self.style
        Hy = P["Hy"]
        drop = {"rounded": 9.0, "simple": 11.0, "professional": 13.0}[st]
        bite = {"rounded": 7.0, "simple": 6.5, "professional": 5.5}[st]
        self.r.part("rags", [0, Hy], parent="spine", z=18 if st == "rounded" else 5.5)
        for g in PB.GENDERS:
            for v in VIEWS:
                name = PB.dname("" if g == "person" else g, v)
                src = self.parts["spine"] if name is None else self.parts["spine"]["swaps"][name]
                body = src["shapes"][:1]
                bx0, _t, bx1, by1 = bounds(body)
                if st == "rounded":
                    x0, x1, y0 = bx0 + .5, bx1 - .5, Hy - 16     # over the leg's ring
                else:
                    low = [q[0] for q in body[0]["points"] if q[1] > by1 - 3]
                    x0, x1, y0 = min(low), max(low), Hy - 3
                n, y1 = 6, Hy + drop
                hem = [[x1 - (x1 - x0) * i / n, y1 - (bite if i % 2 else (0, 2.5, -1, 1.5)[i // 2])] for i in range(n + 1)]
                self.r.draw(name)
                self.cloth([[x0, y0], [x1, y0]] + hem, "$shirt")
        self.r.draw()
        for v in PB.VIEWS:
            self.r.data["views"][v]["rags"] = {"swap": v}

    def torn(self, pid, k, bite):
        """A limb whose cloth stops short: below a ragged edge the limb's own outline is skin (inside the limb, so the
        silhouette stays the shared body's)."""
        r = self.r
        for name, d in list(self.drawings(pid)):
            base = d["shapes"][0]
            tone = ".shade" if base["fill"].endswith(".shade") else ""
            d["shapes"] = d["shapes"][:1]
            ring = even(outline(base), .6)
            _x0, y0, _x1, y1 = bounds([base])
            cut = y0 + (y1 - y0) * k
            n = len(ring)
            start = next(i for i in range(n) if ring[i][1] >= cut > ring[i - 1][1])
            low = []
            for i in range(n):
                q = ring[(start + i) % n]
                if q[1] < cut:
                    break
                low.append(q)
            (ax, ay), (bx, by) = low[-1], low[0]
            edge = [[ax + (bx - ax) * t, ay + (by - ay) * t + o * bite]
                    for t, o in ((.2, .9), (.42, -.7), (.62, .6), (.82, -.8))]
            keep = low[::3] + ([low[-1]] if (len(low) - 1) % 3 else [])
            r.on(pid, name).poly(keep + edge, f"$skin{tone}", smooth=False, **NONE)
        r.draw()

    def clothes(self):
        bite = {"rounded": 3.5, "simple": 4.5, "professional": 5.0}[self.style]
        for s in ("l", "r"):
            self.torn(f"arm_upper_{s}", .7, bite)
        self.torn("leg_lower_r", .48, bite)
        self.torn("leg_lower_l", .74, bite)
        for _n, d in self.drawings("foot_r"):
            d["shapes"] = d["shapes"][:1]
            d["shapes"][0]["fill"] = d["shapes"][0]["fill"].replace("$shoe", "$skin")
        if self.style == "professional":     # bare pieces tuck under the torn cloth: no colour edge across the skin
            for pid, z in (("arm_lower_l", -20.5), ("arm_lower_r", 19.5), ("foot_r", 2.5)):
                self.parts[pid]["z"] = z
            self.r.data["views"]["front"]["arm_lower_l"]["z"] = 19.5
        self.rags()

    def shoulders(self):
        """Drawing-less pivots over the arms (states turn them; clips keep turning the arms), and the front view's
        arms held out towards the viewer: one foreshortened drawing in place of the three arm pieces."""
        r, P, st = self.r, self.P, self.style
        order = r.data["parts"]
        size = {"rounded": 8.0, "simple": 7.6, "professional": 6.4}[st]
        for s in ("l", "r"):
            arm = self.parts[f"arm_upper_{s}"]
            jx, jy = arm["joint"]
            r.part(f"shoulder_{s}", [jx, jy], parent="spine", z=arm["z"])
            order.insert(order.index(arm), order.pop())
            arm["parent"] = f"shoulder_{s}"
            for v in PB.VIEWS:
                x = r.data["views"][v].get(arm["id"], {}).get("joint_x")
                if x is not None:
                    r.data["views"][v][f"shoulder_{s}"] = {"joint_x": x}
            x = r.data["views"]["front"][arm["id"]]["joint_x"]
            o = 1 if x > 0 else -1
            w = P["arm"][0]
            top = (x, jy + (1 if st != "professional" else 3))
            hx, hy = x - o * w * .1, jy + {"rounded": 13, "simple": 21, "professional": 25}[st]
            r.on(arm["id"], "reach")
            r.draw("reach@front")
            pen = PB.Pen(r, st)
            pen.limb(top, (hx, hy - size * .9), w, w * 1.12, "$shirt")
            self.cloth([[hx + a * size, hy + b * size] for a, b in CLAW], "$skin", rad=2.4)
            for pid in (f"arm_lower_{s}", f"hand_{s}"):
                for name in ("gone", "gone@front"):
                    r.on(pid, name)
        r.draw()

    # ── head ──

    def face(self):
        r, st = self.r, self.style
        lw = PB.FACE_LW[st]
        eyes = EYES["rounded" if st == "rounded" else "crisp"]
        for n, d in self.drawings("head"):
            d["shapes"] = [sh for sh in d["shapes"] if sh.get("shape") != "line" and sh.get("fill") != "$cheek"]
        if "mouth" not in self.parts:
            r.part("mouth", self.at("side", [(.54, .56)])[0], parent="head", std="mouth", z=10)
        for p in r.data["parts"]:
            if p["id"] in ("mouth", "hair"):
                p["shapes"], p["swaps"] = [], {}
            if p["id"] == "jaw":
                p["shapes"], p["swaps"] = [], {v: {"shapes": []} for v in PB.VIEWS}
        for v in VIEWS:
            r.on("head", None if v == "side" else v)
            _cx, _cy, rx, ry = self.heads[v]
            for i, uv in enumerate(eyes[v]):
                x, y = self.at(v, [uv])[0]
                k = (1.0, .78)[i] * (.86 if v == "three_quarter" else 1)
                a, b = rx * .27 * k, ry * .33 * k
                if st == "simple":
                    r.poly(PB.chamfer([[x - a, y - b * .5], [x - a * .3, y - b], [x + a * .7, y - b * .8], [x + a, y + b * .3],
                                       [x + a * .3, y + b * 1.1], [x - a * .7, y + b * .8]], 1), "$bruise", **NONE)
                else:
                    r.ellipse(x, y + b * .12, a, b, "$bruise", **NONE)
            (ax, ay), (bx, by) = self.at(v, SCAR[v])
            r.line([[ax, ay], [bx, by]], "$line", lw, smooth=False)
            dx, dy = bx - ax, by - ay
            for t in (.2, .75):
                mx, my, q = ax + dx * t, ay + dy * t, .26
                r.line([[mx - dy * q, my + dx * q], [mx + dy * q, my - dx * q]], "$line", lw, smooth=False)
            m = MOUTH[v]
            r.on("mouth", None if v == "side" else v)
            r.line(self.at(v, m[:3]), "$eye", lw, smooth=st != "simple")
            r.poly(self.at(v, m), "$eye", smooth=st != "simple", **NONE)
            u0, u1 = m[0][0], m[2][0]
            t, th = {"rounded": (.16, .16), "simple": (.24, .23), "professional": (.19, .17)}[st]
            a, b = u0 + (u1 - u0) * .18, u0 + (u1 - u0) * (.46 if v == "side" else .54)
            r.poly(self.at(v, [(a, .45), (a + t, .45), (a + t, .45 + th), (a, .45 + th)]), "$tooth", smooth=False, **NONE)
            if st != "simple":
                r.poly(self.at(v, [(b, .72), (b + t, .72), (b + t, .72 - th), (b, .72 - th)]), "$tooth", smooth=False,
                       **NONE)
            for name in ("", "long"):
                r.on("hair", PB.dname(name, v))
                if name:
                    for lock in LOCKS[v]:
                        self.cloth(self.at(v, lock), "$hair", rad=4)
                self.cloth(self.at(v, HAIR[v]), "$hair", rad=4)
        r.draw()
        for v in PB.VIEWS:
            for pid in ("mouth", "hair", "jaw"):
                r.data["views"][v][pid] = {**(r.data["views"][v].get(pid) or {}), "swap": v}


def build(style: str):
    import _faces
    z = Zombie(style)
    r = z.r
    z.clothes()
    z.face()
    PB.stoop(r, z.P, STOOP[style])
    z.shoulders()
    r.data["colours"] = dict(COLOURS[style])
    r.data["name"] = "Zombie"
    r.asset(style=style, age="adult", **META)
    r.data["merge_outline"] = ["arm_upper_r"] + (["arm_upper_l"] if style == "professional" else []) + ["rags"]
    arms = [f"{p}_{s}" for p in ("arm_upper", "arm_lower", "hand") for s in ("l", "r")]
    rest = {pid: {"swap": "plain"} for pid in arms}
    out = {pid: {"swap": "reach" if pid.startswith("arm_upper") else "gone"} for pid in arms}
    for name, (near, far) in {"plain": (0, 0), "reaching": (-74, -92), "slumped": (-16, -26)}.items():
        r.state(name, {"shoulder_r": near, "shoulder_l": far, **rest})
        r.state(f"{name}@front", {"shoulder_r": 0, "shoulder_l": 0, **(out if name == "reaching" else rest)})
    r.variant("gender", "person", colours={})
    r.variant("gender", "man", swaps={"spine": "man", "hips": "man", "rags": "man"})
    r.variant("gender", "woman", swaps={"spine": "woman", "hips": "woman", "rags": "woman", "hair": "long",
                                        "eye_r": "lashes"})
    r.variant("colour", "green", colours={})
    for name, by_style in COATS.items():
        skin, line = by_style[style]
        r.variant("colour", name, colours={"skin": skin, "line": line})
    label = {"rounded": "Rounded (picture-book)", "simple": "Simple (cut card)", "professional": "Professional"}[style]
    r.data["description"] = (f"{label} zombie, side view facing right; three-quarter and front views: green skin, shadowed "
                             "eyes, a slack mouth, a stitched scar, straggly hair, torn shirt with a loose red tie, ragged "
                             "trousers, one bare foot; hands free. States plain, reaching (arms held out), slumped; "
                             "variants gender (person / man / woman), colour (green / grey / blue skin).")
    return _faces.add(r, style)


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots", "night",
                                                               "I2", "zombie"))


if __name__ == "__main__":
    sys.exit(main())
