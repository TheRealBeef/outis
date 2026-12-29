#!/usr/bin/env python3
"""fairy in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard variants come from ``_person_base.py``;
this role adds a leaf-green dress with a petal hem and a gold belt, green slippers, a crown of pink flowers (headwear:
variant headwear none), a star wand in the near hand (part "wand", std prop) and two butterfly wings on the back
(parts wing_r / wing_l on the spine with "open" and "down" drawings, so the built-in flap and fly clips play).

States: standing (rest, wings half closed) | spread (wings wide open) | magic (sparkles round the wand's star).

    python scripts/dev/assets/items/fairy.py                         # check sheets (no save)
    python scripts/dev/assets/items/fairy.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/fairy.py --style simple --save   # save when the self-check is clear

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
from baby_angel import sash  # noqa: E402
from outis_anim import even, fillet, spline  # noqa: E402

META = dict(id="fairy", name="fairy", emoji="1F9DA", group="people_body", subgroup="person-fantasy",
            kind="character", template="biped", size_cm={"h": 150, "d": 120}, plan="upright", drawn="side",
            main="shirt", tier=3,
            tags=["fairy", "pixie", "wings", "magic", "wand", "fairy tale", "fantasy", "flying", "forest", "flower",
                  "people", "character"],
            aliases=["pixie", "sprite", "fairy godmother"])

COLOURS = {
    "rounded": {"shirt": "#5cc46a", "scarf": "#ff8fa3", "gold": "#ffd23f", "wing": "#a9dcff",
                "hair": "#e8743a", "line": "#1c4a26"},
    "simple": {"shirt": "#5cc46a", "scarf": "#ff8fa3", "gold": "#ffd23f", "wing": "#a9d6f7",
               "cell": "#d3e9fb", "hair": "#d9702e", "line": "#2f7040"},
    "professional": {"shirt": "#4e9a58", "scarf": "#dc8a9c", "gold": "#e2b843", "wing": "#b3d3ea", "hair": "#a85a32",
                     "line": "#24502c"},
}
# one wing = an upper and a lower blade: (angle from straight back, up positive; length; width), in wing units
BLADES = {
    "rest": ((20, 0.9, 0.46), (-34, 0.62, 0.38)),
    "open": ((50, 1.04, 0.52), (0, 0.72, 0.42)),
    "down": ((-8, 1.0, 0.52), (-52, 0.68, 0.42)),
    "spread": ((40, 1.36, 0.66), (-14, 1.0, 0.54)),
}
# rounded: flatter, clear of the big head when flap turns the open wing further up
OPEN_ROUNDED = ((42, 1.04, 0.52), (-10, 0.72, 0.42))
WING = {
    "rounded": dict(len=58, front=1.0, tq=(1.0, 0.88)),
    "simple": dict(len=64, front=1.0, tq=(1.0, 0.82)),
    "professional": dict(len=74, front=0.94, tq=(0.94, 0.66)),
}
# blade outline along its axis: (share of the length, share of the width; + = the leading edge)
OUTLINE = {
    "simple": [(-0.04, 0.12), (0.45, 0.42), (0.84, 0.5), (1.0, 0.2), (0.94, -0.26), (0.68, -0.5), (0.3, -0.36),
               (-0.04, -0.12)],
    "professional": [(-0.04, 0.1), (0.3, 0.3), (0.66, 0.47), (0.92, 0.46), (1.0, 0.27), (0.93, -0.06), (0.8, -0.38),
                     (0.6, -0.5), (0.3, -0.34), (-0.04, -0.1)],
}
WING_Z = {"side": {"r": -24, "l": -27}, "front": {"r": -30, "l": -30}, "three_quarter": {"r": -28, "l": -30}}
# length, half width, star
WAND = {"rounded": (25, 2.6, 10.5), "simple": (27, 1.9, 9.5), "professional": (30, 1.25, 7.5)}


# ── dress: petal hem ──────────────────────────────────────────────────────

def petal_skirt(r, style, P) -> None:
    """The skirt redrawn with a hem of hanging petals (every presentation and view)."""
    G = None if style == "rounded" else PB.Geo(P)
    part = next(p for p in r.data["parts"] if p["id"] == "skirt")
    H, K = P["Hy"], P["Ky"]
    drop = {"rounded": 5.0, "simple": 7.0, "professional": 8.0}[style]
    for g in PB.GENDERS:
        for v in PB.ALL_VIEWS:
            name = PB.dname("" if g == "person" else g, v)
            d = part["swaps"][name] if name else part
            if G is None:   # the shared rounded skirt's box
                hip = {"person": 1.0, "man": 0.86, "woman": 1.2 if v != "front" else 1.0}[g]
                half = {"side": 21, "front": 20, "three_quarter": 22}[v] * hip * 1.1
                o = 1 if v == "three_quarter" else 0
                x0, x1, y0 = o - half, o + half, H - 10
            else:
                hull = G.skirt(v, g)
                xs = [p[0] for p in hull]
                x0, x1, y0 = min(xs), max(xs), min(p[1] for p in hull)
            mid = (x0 + x1) / 2
            top = (x1 - x0) / 2 * (0.72 if style == "rounded" else 0.74)
            y1 = K - 2 if style == "rounded" else K - (K - H) * (0.14 if g != "man" else 0.3)
            n = 3 if v == "side" else 4 if style != "professional" else 5
            w = (x1 - x0) / n
            hem = []
            for i in range(n):      # right to left
                a = x1 - i * w
                if style == "simple":
                    hem += [[a, y1 - drop * 0.5], [a - w / 2, y1 + drop]]
                elif style == "rounded":
                    hem += [[a - w / 2 + w / 2 * math.cos(math.radians(t)), y1 + drop * math.sin(math.radians(t))]
                            for t in (0, 40, 90, 140)]
                else:
                    hem += [[a, y1 - drop * 0.5], [a - w * 0.12, y1 + drop * 0.3], [a - w / 2, y1 + drop],
                            [a - w * 0.88, y1 + drop * 0.3]]
            hem.append([x0, y1 - (0 if style == "rounded" else drop * 0.5)])
            pts = [[mid - top, y0], [mid + top, y0]] + hem
            d["shapes"] = []
            r.on("skirt", name)
            if style == "simple":
                r.poly(PB.chamfer(pts, 1.6), "$shirt")
            elif style == "rounded":
                r.poly(even(fillet(pts, 3), 2.4), "$shirt", smooth=True)
            else:
                r.poly(fillet(pts, 1.8), "$shirt")
            if style == "rounded":
                continue
            for i in range(1, n):   # the fold between two petals, narrowing up to the waist
                x = x1 - i * w
                yb, yt = y1 - drop * 0.5 - 1.5, y0 + (y1 - y0) * 0.42
                xt = mid + (x - mid) * 0.8
                k = 3.4 if style == "simple" else 1.5
                r.poly([[xt, yt], [x + k, yb], [x - k * 0.4, yb]], "$shirt.shade", stroke="none")
    r.draw()


# ── flower crown ──────────────────────────────────────────────────────────

def flower(r, style, x, y, a) -> None:
    if style == "simple":
        r.poly([[x + (a if i % 2 == 0 else a * 0.72) * math.cos(math.radians(-90 + 36 * i)),
                 y + (a if i % 2 == 0 else a * 0.72) * math.sin(math.radians(-90 + 36 * i))] for i in range(10)],
               "$scarf")
    else:
        for i in range(5):
            t = math.radians(-90 + 72 * i)
            r.circle(x + a * 0.52 * math.cos(t), y + a * 0.52 * math.sin(t), a * 0.5, "$scarf")
    r.circle(x, y, a * 0.36, "$gold", stroke="none")


def crown(c: PB.Ctx) -> None:
    """Pink flowers in a ring over the top of the hair."""
    cx, cy, rx, ry = c.head
    st = c.style
    a = {"rounded": 8.2, "simple": 6.4, "professional": 4.6}[st]
    ang = {"side": (-150, -118, -86, -54), "front": (-150, -120, -90, -60, -30),
           "three_quarter": (-152, -122, -92, -62, -34)}[c.view]
    if st == "rounded":
        ang = {"side": (-142, -100, -58), "front": (-142, -90, -38), "three_quarter": (-142, -94, -46)}[c.view]
    k = {"rounded": 0.98, "simple": 0.98, "professional": 1.0}[st]
    order = sorted(ang, key=lambda t: -abs(t + 90))   # the middle flower on top
    for t in order:
        flower(c.r, st, cx + rx * k * math.cos(math.radians(t)), cy + ry * k * math.sin(math.radians(t)), a)


# ── wand ──────────────────────────────────────────────────────────────────

def star(cx, cy, ro, n=5, ri=0.5, turn=0.0):
    return [[cx + (ro if i % 2 == 0 else ro * ri) * math.cos(math.radians(-90 + turn + 180 / n * i)),
             cy + (ro if i % 2 == 0 else ro * ri) * math.sin(math.radians(-90 + turn + 180 / n * i))]
            for i in range(2 * n)]


def wand(c: PB.Ctx, magic: bool = False) -> None:
    """A thin wand out of the fist, a star at its tip; it leans on along the hand, so a raised hand points it up."""
    r, st, v = c.r, c.style, c.view
    x, y = c.hand[0], c.hand[1]
    ln, w, R = WAND[st]
    ang = math.radians(112 if v == "front" else 52)
    ux, uy = math.cos(ang), math.sin(ang)
    a, b = (x - ux * 4, y - uy * 4), (x + ux * ln, y + uy * ln)
    if st == "simple":
        nx, ny = -uy * w, ux * w
        r.poly([[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny], [b[0] - nx, b[1] - ny], [a[0] - nx, a[1] - ny]],
               "$gold")
    else:
        r.capsule(a, b, w, w, "$gold")
    turn = math.degrees(ang) + 90
    pts = star(b[0] + ux * R * 0.5, b[1] + uy * R * 0.5, R, 5,
               {"rounded": 0.6, "simple": 0.5, "professional": 0.46}[st], turn)
    if st == "rounded":
        r.poly(even(fillet(pts, 2.4), 2), "$gold", smooth=True)
    else:
        r.poly(pts, "$gold")
    if magic:   # four-pointed sparkles round the star, over and beside it (clear of the ground and the skirt)
        s = R * 0.64
        for t in ((-112, -164, 158) if v == "front" else (-68, -16, 30)):
            q = math.radians(t)
            r.poly(star(b[0] + ux * R * 0.5 + math.cos(q) * R * 2.4, b[1] + uy * R * 0.5 + math.sin(q) * R * 2.4,
                        s, 4, 0.42), "$gold")


# ── wings ─────────────────────────────────────────────────────────────────

def blade(style, ang, ln, w, grow=1.0, slide=0.0):
    """One wing blade's points in wing units (shoulder 0, 0; back = -x), scaled by ``grow`` about its middle."""
    a = math.radians(ang)
    ux, uy = -math.cos(a), -math.sin(a)
    nx, ny = -uy * -1, ux * -1
    if style == "rounded":     # an egg: narrow at the shoulder, a big round tip
        prof = []
        for i in range(24):
            t = 2 * math.pi * i / 24
            u = 0.5 + 0.54 * math.cos(t)
            prof.append((u, 0.5 * math.sin(t) * (0.55 + 0.5 * u)))
    else:
        prof = OUTLINE[style]
    out = []
    for u, v in prof:
        u, v = 0.58 + slide + (u - 0.58) * grow, v * grow
        out.append([ux * u * ln - nx * v * w, uy * u * ln - ny * v * w])
    return out


def draw_wing(r, style, S, kind, sx, far) -> None:
    L = WING[style]["len"]
    fill = "$wing.shade" if far else "$wing"

    def at(pts):
        return [[S[0] + p[0] * L * sx, S[1] + p[1] * L] for p in pts]

    def put(pts, f, **kw):
        if style == "simple":
            r.poly(PB.chamfer(pts, 1.6), f, **kw)
        elif style == "rounded":
            r.poly(even(pts, 3), f, smooth=True, **kw)
        else:
            r.poly(spline(pts, per=5), f, **kw)
    pair = OPEN_ROUNDED if (style, kind) == ("rounded", "open") else BLADES[kind]
    for ang, ln, w in reversed(pair):       # the lower blade first, the upper one over it
        put(at(blade(style, ang, ln, w)), fill)
        if far:
            continue
        if style == "professional":     # two cells with a vein between them
            a = math.radians(ang)
            ux, uy = -math.cos(a), -math.sin(a)

            def cell(pts):
                return at([[ux * u * ln - uy * v * w, uy * u * ln + ux * v * w] for u, v in pts])
            r.poly(spline(cell([(0.34, 0.05), (0.62, 0.3), (0.86, 0.33), (0.89, 0.14), (0.66, 0.05)]), per=5),
                   "$wing.light", stroke="none")
            r.poly(spline(cell([(0.34, -0.06), (0.66, -0.05), (0.84, -0.05), (0.75, -0.3), (0.6, -0.36)]), per=5),
                   "$wing.light", stroke="none")
        else:
            put(at(blade(style, ang, ln, w, 0.56, 0.06)), "$cell" if style == "simple" else "#ffffff", stroke="none")


def wings(r, style) -> None:
    joints = {p["id"]: p["joint"] for p in r.data["parts"]}
    q, P = WING[style], PB.scaled(style, "adult")
    sy = joints["arm_upper_r"][1] + {"rounded": 4, "simple": 6, "professional": 8}[style]
    back = -P["tw"] / 2 * 0.62
    fx = P["fw"] * (0.22 if style == "rounded" else 0.16)
    pos = {"side": {"r": (back, sy), "l": (back + 6, sy - 4)},
           "front": {"r": (-fx, sy), "l": (fx, sy)},
           "three_quarter": {"r": (-fx - 2, sy), "l": (fx, sy)}}
    for s in ("l", "r"):
        pid = f"wing_{s}"
        r.part(pid, list(pos["side"][s]), parent="spine", std=pid, z=WING_Z["side"][s])
        for kind in ("rest", "open", "down", "spread"):
            for v in PB.ALL_VIEWS:
                PB.into(r, "" if kind == "rest" else kind, v)
                k = 1.0 if v == "side" else q["front"] if v == "front" else q["tq"][0 if s == "r" else 1]
                draw_wing(r, style, pos[v][s], kind, -k if (s == "l" and v != "side") else k, s == "l" and v != "front")
        r.draw()
        for v in PB.VIEWS:
            r.data["views"][v][pid] = {"swap": v, "z": WING_Z[v][s], "joint_x": round(pos[v][s][0], 2)}


# ── build ─────────────────────────────────────────────────────────────────

def slippers(r) -> None:
    """The shoes in the dress's own green."""
    for p in r.data["parts"]:
        for d in [p] + list((p.get("swaps") or {}).values()):
            for sh in d.get("shapes") or []:
                if str(sh.get("fill", "")).startswith("$shoe"):
                    sh["fill"] = sh["fill"].replace("$shoe", "$shirt")


def build(style: str):
    ctxs = {}

    def held(c):
        ctxs[c.view] = c
        wand(c)

    outfit = PB.Outfit(top="dress", sleeves="none", collar=False, colours=dict(COLOURS[style]), details=sash,
                       headwear=crown, prop=held, prop_behind=True)
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="bun")
    P = PB.scaled(style, "adult")
    petal_skirt(r, style, P)
    slippers(r)
    for slot in ("shoe", "trousers", "collar"):
        r.data["colours"].pop(slot, None)
    for v in PB.ALL_VIEWS:
        r.on("prop", PB.dname("magic", v))
        wand(ctxs[v], magic=True)
    r.draw()
    wings(r, style)

    for v in PB.VIEWS:   # the fist wraps the wand in every view
        view = r.data["views"][v]
        hand = view.get("hand_r", {}).get("z", next(p["z"] for p in r.data["parts"] if p["id"] == "hand_r"))
        view["wand"] = {**view.pop("prop", {}), "z": hand - 0.5}
    # part "wand" (std prop), not "prop": the engine keeps a part named prop level, a wand points with the hand
    next(p for p in r.data["parts"] if p["id"] == "prop")["id"] = "wand"

    def look(wing, tip):
        return {"wing_r": {"swap": wing}, "wing_l": {"swap": wing}, "wand": {"swap": tip}}
    r.state("standing", look("plain", "plain"))
    r.state("spread", look("spread", "plain"))
    r.state("magic", look("plain", "magic"))
    r.data["description"] += (" A fairy: a green dress with a petal hem and a gold belt, a crown of pink flowers "
                              "(headwear none = without), a star wand in the near hand and two pale blue butterfly "
                              "wings that flap and fly; states standing / spread (wings wide open) / magic (sparkles "
                              "round the wand's star, in any pose or motion: raise the arm with point / reach).")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                               "night", "I2", "fairy"))


if __name__ == "__main__":
    sys.exit(main())
