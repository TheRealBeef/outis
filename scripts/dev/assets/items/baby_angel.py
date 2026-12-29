#!/usr/bin/env python3
""""baby angel" in every style (rounded, simple, professional), on the shared person body (preset "baby").

Body, head, face, proportions and the gender / hair_style / skin_tone variants come from ``_person_base.py``; this
role adds a white gown with a gold sash, bare feet (they follow skin_tone), a gold halo floating over the head
(headwear: variant headwear none) and two feathered wings on the back (parts wing_r / wing_l on the spine with
"open" and "down" drawings, so the built-in flap and fly clips play). States: spread (wings raised) and folded (tucked down).

    python scripts/dev/assets/items/baby_angel.py                         # check sheets (no save)
    python scripts/dev/assets/items/baby_angel.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/baby_angel.py --style simple --save   # save when the self-check is clear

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
from outis_anim import even, fillet  # noqa: E402

META = dict(id="baby_angel", name="baby angel", emoji="1F47C", group="people_body", subgroup="person-fantasy",
            kind="character", template="biped", size_cm={"h": 92, "d": 84}, plan="upright", drawn="side",
            main="shirt", tier=3,
            tags=["angel", "baby", "cherub", "halo", "wings", "fantasy", "fairy tale", "church", "christmas", "people",
                  "character"],
            aliases=["angel", "cherub", "little angel"])

COLOURS = {
    "rounded": {"shirt": "#ffffff", "trousers": "#ffffff", "scarf": "#bfe3ff", "hair": "#f0b040",
                "gold": "#ffd23f", "wing": "#d6ecff", "line": "#2c3a50"},
    "simple": {"shirt": "#ffffff", "trousers": "#ffffff", "scarf": "#c6e2fb", "hair": "#e0a040",
               "gold": "#ffd23f", "wing": "#d3e8fb", "line": "#45546a"},
    "professional": {"shirt": "#f8f6f0", "trousers": "#f8f6f0", "scarf": "#c4d6e8", "hair": "#c99a52",
                     "gold": "#e2b843", "wing": "#dbe5ef", "line": "#4a5566"},
}
# halo: outer half width (head radii), outer half height, band (px), gap over the hair (px), tilt
HALO = {
    "rounded": dict(w=0.84, ry=12.9, band=3.9, gap=4.0, tilt=-6),
    "simple": dict(w=1.0, ry=7.4, band=3.6, gap=5.5, tilt=-6),
    "professional": dict(w=1.02, ry=5.0, band=2.4, gap=4.5, tilt=-6),
}
# the "baby" preset with a bigger head (the halo and the curls add height above it) on a slightly shorter body
PRESET = {"rounded": dict(head=1.15, leg=0.58, torso=0.66), "simple": dict(head=1.06), "professional": dict(head=0.98)}
# feathers of one wing (wing units, shoulder at 0, 0, pointing back = -x): (base x, y, angle from straight back,
# up positive, length), leading edge first
# ("open" stays under 60 degrees: the flap clip turns it up to 34 more, clear of the face)
FEATHERS = {
    "rest": [(-0.16, -0.34, 46, 0.80), (-0.14, -0.20, 22, 0.80), (-0.10, -0.06, -2, 0.66), (-0.04, 0.06, -28, 0.46)],
    "open": [(-0.12, -0.36, 60, 0.90), (-0.14, -0.24, 38, 0.92), (-0.12, -0.10, 16, 0.80), (-0.06, 0.03, -8, 0.58)],
    "down": [(-0.22, -0.06, 4, 0.78), (-0.20, 0.04, -20, 0.82), (-0.12, 0.10, -44, 0.74), (-0.02, 0.10, -68, 0.52)],
}
# rounded: lower and flatter, clear of the big head
FEATHERS_ROUNDED = {
    "rest": [(-0.22, -0.16, 30, 0.80), (-0.20, -0.04, 6, 0.82), (-0.14, 0.08, -18, 0.70), (-0.06, 0.16, -44, 0.50)],
    "open": [(-0.20, -0.22, 48, 0.86), (-0.20, -0.12, 25, 0.90), (-0.15, 0.0, 2, 0.80), (-0.07, 0.10, -22, 0.58)],
    "down": FEATHERS["down"],
}
# folded: every feather hangs down along the back, close together
FOLDED = [(-0.05, 0.0, -48, 0.66), (-0.03, 0.05, -61, 0.74), (0.0, 0.09, -74, 0.72), (0.04, 0.12, -86, 0.6)]
WING = {
    "rounded": dict(len=50, w=0.27, front=1.0, tq=(1.0, 0.9)),
    "simple": dict(len=50, w=0.25, front=1.0, tq=(1.0, 0.84)),
    "professional": dict(len=50, w=0.2, front=0.96, tq=(0.96, 0.62)),
}
# rounded: a flatter crown of curls than the shared "curly" (cx, cy, r in the pilot head's px), room for the halo
CURLS = {
    "side": ((-20, -118, 9), (-21, -132, 9.5), (-11, -143, 10), (4, -147, 10), (18, -141, 9.5), (-12, -126, 8)),
    "front": ((-26, -118, 9), (-26, -132, 9.5), (-15, -143, 10), (0, -147, 10), (15, -143, 10), (26, -132, 9.5),
              (26, -118, 9)),
    "three_quarter": ((-24, -118, 9), (-24, -132, 9.5), (-12, -143, 10), (4, -147, 10), (18, -142, 9.5),
                      (28, -132, 8)),
}
WING_Z = {"side": {"r": 14, "l": -26}, "front": {"r": -30, "l": -30}, "three_quarter": {"r": -28, "l": -30}}


def halo(c: PB.Ctx) -> None:
    """A gold ring over the head, seen a little from above, see-through in the middle."""
    r, st = c.r, c.style
    q = HALO[st]
    cx, cy, rx, ry = c.head
    n = 14 if st == "simple" else 36
    a, b = rx * q["w"], q["ry"]
    hy = cy - ry * 1.12 - q["gap"] - b
    t = math.radians(q["tilt"] if c.view != "front" else 0)

    def ring(ra, rb):
        out = []
        for i in range(n):
            u = 2 * math.pi * (i + 0.5) / n
            x, y = ra * math.cos(u), rb * math.sin(u)
            out.append([cx + x * math.cos(t) - y * math.sin(t), hy + x * math.sin(t) + y * math.cos(t)])
        return out
    k = q["band"]
    r.poly(ring(a, b), "$gold", holes=[ring(a - k * 1.25, b - k)])


def sash(c: PB.Ctx) -> None:
    """A gold sash round the waist of the gown."""
    x0, x1, top, waist, _hem = c.torso
    h = {"rounded": 5.0, "simple": 5.0, "professional": 3.4}[c.style]
    y = {"rounded": top + (waist - top) * 0.62, "simple": waist - 7, "professional": waist - 6}[c.style]
    if c.style == "rounded":
        lo, hi = x0 + 3.2, x1 - 3.2
    else:
        pts = c.r.data["parts"][-1]
        shapes = pts["shapes"] if c.view == "side" and c.gender == "person" else \
            pts["swaps"][PB.dname("" if c.gender == "person" else c.gender, c.view)]["shapes"]
        hull = shapes[0]["points"]
        xs = [p[0] + (q[0] - p[0]) * (y - p[1]) / (q[1] - p[1])
              for p, q in zip(hull, hull[1:] + hull[:1]) if min(p[1], q[1]) <= y <= max(p[1], q[1]) and p[1] != q[1]]
        ins = 1.8 if c.style == "simple" else 1.0
        lo, hi = min(xs) + ins, max(xs) - ins
    c.r.poly([[lo, y - h / 2], [hi, y - h / 2], [hi, y + h / 2], [lo, y + h / 2]], "$gold", stroke="none")


def feather(style, base, ang, ln, w):
    """One feather blade from its base: a pill (rounded), a straight pointed blade (simple), a curved leaf tip
    (professional). Points run up the leading side and back down the trailing side."""
    a = math.radians(ang)
    ux, uy = -math.cos(a), -math.sin(a)
    nx, ny = uy, -ux

    def at(u, v):
        return [base[0] + ux * u + nx * v, base[1] + uy * u + ny * v]
    if style == "simple":
        return [at(-w * 0.3, w * 0.42), at(ln * 0.62, w * 0.5), at(ln, w * 0.1), at(ln * 0.8, -w * 0.5),
                at(-w * 0.3, -w * 0.42)]
    return [at(-w * 0.3, w * 0.36), at(ln * 0.35, w * 0.48), at(ln * 0.72, w * 0.5), at(ln * 0.94, w * 0.26), at(ln, -w * 0.04),
            at(ln * 0.9, -w * 0.34), at(ln * 0.66, -w * 0.5), at(ln * 0.3, -w * 0.46), at(-w * 0.3, -w * 0.36)]


def draw_wing(r, style, S, kind, sx, far):
    """The wing at shoulder S, sx = -1 mirrors it (the far side of a facing view), |sx| < 1 = turned away."""
    q = WING[style]
    L, w = q["len"], q["w"] * q["len"]
    fill = "$wing.shade" if far else "$wing"

    def P(p):
        return [S[0] + p[0] * L * sx, S[1] + p[1] * L]
    fs = FOLDED if kind == "folded" else (FEATHERS_ROUNDED if style == "rounded" else FEATHERS)[kind]
    # trailing feathers first: each leading one lies over the next
    for bx, by, ang, ln in reversed(fs):
        pts = [[(x / L), (y / L)] for x, y in feather(style, (bx * L, by * L), ang, ln * L, w)]
        if style == "rounded":
            a = math.radians(ang)
            tip = (bx - math.cos(a) * (ln - q["w"] / 2), by - math.sin(a) * (ln - q["w"] / 2))
            r.capsule(P((bx, by)), P(tip), w * 0.5, w * 0.5, fill)
        elif style == "simple":
            r.poly(PB.chamfer([P(p) for p in pts], 1.4), fill)
        else:
            r.poly([P(p) for p in pts], fill, smooth=True)
        if style == "professional" and not far:  # the trailing half of each feather: one soft crease of shade
            a = math.radians(ang)
            ux, uy = -math.cos(a), -math.sin(a)
            nx, ny = uy, -ux
            half = q["w"] / 2

            def at(u, v):
                return P((bx + ux * u + nx * v, by + uy * u + ny * v))
            r.poly([at(ln * 0.42, -half * 0.72), at(ln * 0.66, -half * 0.76), at(ln * 0.88, -half * 0.42),
                    at(ln * 0.7, -half * 0.3), at(ln * 0.42, -half * 0.42)], "$wing.shade", stroke="none", smooth=True)
    # the arm with its coverts: one mass from the shoulder over every feather base
    top, last = fs[0], fs[-1]
    arm = [(0.1, 0.06), (0.02, -0.14), (top[0] + 0.1, top[1] - 0.06), (top[0] - 0.06, top[1] - 0.1),
           (top[0] - 0.2, top[1] + 0.02), (fs[1][0] - 0.2, fs[1][1] + 0.04), (fs[2][0] - 0.16, fs[2][1] + 0.04),
           (last[0] - 0.08, last[1] + 0.08), (0.06, 0.16)]
    pts = [P(p) for p in arm]
    if style == "simple":
        r.poly(PB.chamfer(pts, 1.6), fill)
        if not far and sx > 0:
            for bx, by, ang, ln in fs:  # the trailing half of each blade, cut by one straight chord
                a = math.radians(ang)
                ux, uy = -math.cos(a), -math.sin(a)
                nx, ny = uy, -ux
                h = q["w"] / 2
                r.poly([P((bx + ux * u + nx * v, by + uy * u + ny * v))
                        for u, v in ((ln * 0.5, -h * 0.72), (ln * 0.78, -h * 0.72), (ln * 0.93, -h * 0.02))],
                       "$wing.shade", stroke="none")
    elif style == "rounded":
        r.poly(even(fillet(pts, 5), 3), fill, smooth=True)
    else:
        r.poly(even(fillet(pts, 4), 2.4), fill, smooth=True)


def wings(r, style):
    """Two wings on the back: parts wing_r / wing_l on the spine, every kind in every view."""
    joints = {p["id"]: p["joint"] for p in r.data["parts"]}
    q = WING[style]
    sy = joints["arm_upper_r"][1] + (2 if style == "rounded" else 5)
    P = PB.scaled(style, "baby_angel")
    back = -P["tw"] / 2 * (0.7 if style == "rounded" else 0.72)
    fx = P["fw"] * (0.3 if style == "rounded" else 0.2)
    at = {"side": {"r": (back, sy), "l": (back + 5, sy - 3)},
          "front": {"r": (-fx, sy), "l": (fx, sy)},
          "three_quarter": {"r": (-fx - 2, sy), "l": (fx, sy)}}
    for s in ("l", "r"):
        pid = f"wing_{s}"
        r.part(pid, list(at["side"][s]), parent="spine", std=pid, z=WING_Z["side"][s])
        for kind in ("rest", "open", "down", "folded"):
            for v in PB.ALL_VIEWS:
                PB.into(r, "" if kind == "rest" else kind, v)
                far = s == "l" and v != "front"
                k = 1.0 if v == "side" else q["front"] if v == "front" else q["tq"][0 if s == "r" else 1]
                sx = -k if (s == "l" and v != "side") else k
                draw_wing(r, style, at[v][s], kind, sx, far)
        r.draw()
        for v in PB.VIEWS:
            r.data["views"][v][pid] = {"swap": v, "z": WING_Z[v][s], "joint_x": round(at[v][s][0], 2)}


def barefoot(r) -> None:
    """The shoe drawings in the skin slot: bare feet that follow skin_tone."""
    for p in r.data["parts"]:
        for d in [p] + list((p.get("swaps") or {}).values()):
            d["shapes"] = [sh for sh in d.get("shapes") or []
                           if not (sh.get("fill") == "$shoe.shade" and sh.get("stroke") == "none")]
            for sh in d["shapes"]:
                if str(sh.get("fill", "")).startswith("$shoe"):
                    sh["fill"] = sh["fill"].replace("$shoe", "$skin")
    r.data["colours"].pop("shoe", None)


def curls(r, P) -> None:
    """simple: the plain hair as a crown of faceted curls (octagons) over the cut-card cap."""
    G = PB.Geo(P)
    part = next(p for p in r.data["parts"] if p["id"] == "hair")
    for name in (None, "curly"):
        for v in PB.ALL_VIEWS:
            d = part if name is None and v == "side" else part["swaps"][PB.dname(name or "", v)]
            d["shapes"] = []
            r.on("hair", None if d is part else PB.dname(name or "", v))
            r.poly(PB.chamfer(G.hair_cap("short", v), 2.2), "$hair")
            x0 = {"side": 4, "front": 0, "three_quarter": 3}[v]
            for x, y, rr in PB.R_CURLS[v]:
                cx, cy = G.hcx[v] + (x - x0) / 27 * G.rx, G.cy + (y + 120) / 27 * G.ry
                a = rr / 27 * G.ry * 1.05
                r.poly([[cx + a * math.cos(math.radians(t)), cy + a * math.sin(math.radians(t))]
                        for t in range(22, 382, 45)], "$hair")
    r.draw()


def soft_curls(r, P) -> None:
    """rounded: the plain and curly hair as the flatter crown of round curls."""
    k = P["hd"] / PB.ADULT["rounded"]["hd"]
    hcy = -P["top"] + P["hd"] / 2
    part = next(p for p in r.data["parts"] if p["id"] == "hair")
    for name in ("", "curly"):
        for v in PB.ALL_VIEWS:
            dn = PB.dname(name, v)
            (part["swaps"][dn] if dn else part)["shapes"] = []
            r.on("hair", dn)
            for x, y, rr in CURLS[v]:
                r.circle(x * k, hcy + (y + 122) * k, rr * k, "$hair")
    r.draw()


def gown_hem(r, P) -> None:
    """professional: the skirt with small round hem corners."""
    G = PB.Geo(P)
    part = next(p for p in r.data["parts"] if p["id"] == "skirt")
    for g in PB.GENDERS:
        for v in PB.ALL_VIEWS:
            name = PB.dname("" if g == "person" else g, v)
            d = part["swaps"][name] if name else part
            d["shapes"] = []
            r.on("skirt", name).poly(fillet(G.skirt(v, g), [0, 0, 2.4, 2.4]), "$shirt")
    r.draw()


def build(style: str):
    base = PB.PRESETS["baby"]
    PB.PRESETS["baby_angel"] = {**base, style: {**base[style], **PRESET[style]}}
    P = PB.scaled(style, "baby_angel")
    outfit = PB.Outfit(top="dress", sleeves="short", shoes="shoes", collar=False, colours=dict(COLOURS[style]),
                       details=sash, headwear=halo)
    r = PB.build(style, {**META, "age": "baby"}, preset="baby_angel", outfit=outfit, hair="curly")
    del r.data["variants"]["beard"]
    g = r.data["variants"]["gender"]
    g["boy"], g["girl"] = dict(g["man"]), dict(g["woman"])
    if style == "simple":
        curls(r, P)
    elif style == "professional":
        gown_hem(r, P)
    else:
        soft_curls(r, P)
    barefoot(r)
    wings(r, style)
    r.state("spread", {"wing_r": {"swap": "open"}, "wing_l": {"swap": "open"}})
    r.state("folded", {"wing_r": {"swap": "folded"}, "wing_l": {"swap": "folded"}})
    r.data["description"] = r.data["description"].replace("(baby_angel)", "(baby)").replace("skin_tone, beard, ",
                                                                                              "skin_tone, ")
    r.data["description"] += (" A baby angel: a white gown with a gold sash, bare feet, a gold halo over the head and "
                              "two pale feathered wings that flap and fly; states spread (raised) and folded (tucked down along the "
                              "back).")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "_scratch", "assets", "night", "I2",
                                                                "baby_angel"))


if __name__ == "__main__":
    sys.exit(main())
