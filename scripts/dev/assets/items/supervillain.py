#!/usr/bin/env python3
"""supervillain in every style (rounded, simple, professional), on the shared person body.

Body, head, hair, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds a purple suit with a gold belt and a gold claw mark on the chest, dark
gauntlets and knee boots, a green eye mask with slanted pale eye holes (part "mask"), a long green cape with a jagged
hem (part "cape") and its tall pointed collar (part "cape_collar"). Hands stay free for every motion.

States: masked (rest) | unmasked (the mask off) | cape_up (the cape gathered at the hips, for sitting and lying).

    python scripts/dev/assets/items/supervillain.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/supervillain.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/supervillain.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="supervillain", name="supervillain", emoji="1F9B9", group="people_body", subgroup="person-fantasy",
            kind="character", template="biped", size_cm=180, plan="upright", drawn="side", main="shirt", tier=3,
            tags=["supervillain", "villain", "evil", "bad guy", "criminal", "superpower", "cape", "mask", "comic",
                  "fantasy", "people", "character"],
            aliases=["villain", "evil mastermind"])

COLOURS = {
    "rounded": {"shirt": "#8f55ee", "cape": "#3fbf5f", "shoe": "#5f4a66", "gold": "#ffd23f", "socket": "#fff3dc",
                "scarf": "#8f55ee", "hair": "#5f4a66", "line": "#2f1660"},
    "simple": {"shirt": "#8f5cf0", "cape": "#4cb85c", "shoe": "#5f4a66", "gold": "#ffd23f", "socket": "#fff3dc",
               "scarf": "#8f5cf0", "hair": "#5f4a66", "line": "#4b2f91"},
    "professional": {"shirt": "#7455a4", "cape": "#4a8f58", "shoe": "#6a5a70", "gold": "#e2b843", "socket": "#f8efdc",
                     "scarf": "#7455a4", "hair": "#5a4a5e", "line": "#33244f"},
}


def _at(c, pts):
    """Points in head units (0, 0 = skull centre, 1 = its half width / half height) -> rig px."""
    cx, cy, rx, ry = c.head
    return [[cx + x * rx, cy + y * ry] for x, y in pts]


def _mirror(half):
    """A symmetric outline from its right half (top centre to bottom centre)."""
    return half + [[-x, y] for x, y in reversed(half) if abs(x) > 1e-6]


def _cloth(c, pts, fill, cut=2.0, **kw):
    """A cloth shape with pointed corners in the style's own edge: soft, cut card or crisp contour."""
    if c.style == "rounded":
        from outis_anim import even, fillet
        return c.r.poly(even(fillet(pts, 4.5), 2.4), fill, smooth=True, **kw)
    return c.r.poly(PB.chamfer(pts, cut if c.style == "simple" else 0.8), fill, smooth=False, **kw)


# ── eye mask ──────────────────────────────────────────────────────────────

EYES = {"rounded": {"side": [(0.52, 1.0)], "front": [(-0.36, 1.0), (0.36, 1.0)], "three_quarter": [(0.11, 0.95), (0.63, 1.0)]},
        "crisp": {"side": [(0.45, 1.0)], "front": [(-0.38, 1.0), (0.38, 1.0)], "three_quarter": [(0.05, 1.0), (0.62, 0.8)]}}
MASK = {"side": [[1.13, -0.02], [0.98, -0.3], [0.62, -0.3], [0.1, -0.36], [-0.52, -0.62], [-0.3, -0.12], [-0.02, 0.2],
                 [0.4, 0.34], [0.84, 0.3], [1.06, 0.16]],
        "front": _mirror([[0, -0.14], [0.3, -0.34], [0.72, -0.4], [1.2, -0.66], [1.02, -0.02], [0.76, 0.26], [0.4, 0.34],
                          [0.12, 0.16]]),
        "three_quarter": [[0.4, -0.14], [0.12, -0.34], [-0.28, -0.4], [-0.86, -0.66], [-0.62, -0.06], [-0.34, 0.24],
                          [0.06, 0.34], [0.34, 0.16], [0.5, 0.2], [0.7, 0.32], [0.9, 0.22], [1.02, -0.02],
                          [0.94, -0.36], [0.64, -0.32]]}


def mask(c) -> None:
    """Winged eye mask; the pale holes slant down to the nose (the menace), so dot eyes, blinks and brows read."""
    eyes = EYES["rounded" if c.style == "rounded" else "crisp"][c.view]
    dy = -0.07 if c.style == "rounded" else 0.02
    _cloth(c, _at(c, [[x, y + dy] for x, y in MASK[c.view]]), "$cape", cut=1.2)
    for i, (x, k) in enumerate(eyes):
        o = -1 if c.view == "side" or (i == 0 and len(eyes) == 2) else 1    # the outer corner's side
        pts = [[-0.25, -0.04], [0.27, -0.25], [0.25, 0.1], [0.06, 0.22], [-0.18, 0.18]]
        c.r.poly(_at(c, [[x + o * px * k, dy + py] for px, py in pts]), "$socket", stroke="none", smooth=False)


# ── cape and its collar ───────────────────────────────────────────────────

def _shoulder(c):
    """(y of the cape's top, half width at the shoulders) for the style's torso."""
    P, st = c.P, c.style
    if st == "rounded":
        return P["Sy"] - 8, {"side": 16, "front": 25, "three_quarter": 20}[c.view]
    w = {"side": P["tw"], "front": P["fw"], "three_quarter": (P["tw"] + P["fw"]) / 2}[c.view]
    return P["Sy"] + (1 if st == "simple" else 2), w * 0.44


def cape(c, up=False) -> None:
    """Behind the body, from the shoulders to the shins, flaring to a hem of big points; ``up``: gathered at the hips."""
    P, v, st = c.P, c.view, c.style
    top, half = _shoulder(c)
    hem = P["Ky"] + (P["Ay"] - P["Ky"]) * 0.55
    notch = (P["Ay"] - P["Hy"]) * (0.13 if st == "rounded" else 0.11)
    flare = {"rounded": 25, "simple": 20, "professional": 19}[st]
    if up:
        hem, flare, notch = P["Hy"] - 2, flare * 0.6, notch * 0.7
    if v == "front":
        w = half + flare
        pts = [[half * 0.6, top - 3], [half + 2, top + 4], [half + flare * 0.62, (top + hem) / 2], [w, hem],
               [w * 0.6, hem - notch], [w * 0.3, hem], [0, hem - notch]]
        _cloth(c, _mirror([[0, top - 3]] + pts), "$cape.shade")
        return
    k = 1.0 if v == "side" else 0.85
    xb = -half - flare * 1.25 * k
    x1 = half * (0.2 if v == "side" else 0.75)
    span = x1 - xb
    pts = [[half * 0.3, top - 3], [-half * 0.8, top - 1], [-half - flare * 0.32 * k, top + (hem - top) * 0.3],
           [-half - flare * 0.75 * k, top + (hem - top) * 0.68], [xb, hem], [xb + span * 0.26, hem - notch],
           [xb + span * 0.5, hem], [xb + span * 0.75, hem - notch], [x1, hem - notch * 0.4]]
    _cloth(c, pts, "$cape")
    if st != "rounded":     # one fold running down to the hem's second point (rounded stays flat)
        y0, y1 = top + (hem - top) * 0.34, hem - notch - 3
        r = c.r
        r.poly([[-half - flare * 0.1 * k, y0], [xb + span * 0.42, y1], [xb + span * 0.27, y1]], "$cape.shade",
               stroke="none", smooth=False)


def collar(c) -> None:
    """The tall collar: two points standing up beside the head, closed on the chest by a gold clasp."""
    r, st, v = c.r, c.style, c.view
    cx, cy, rx, ry = c.head
    chin = cy + ry
    top, half = _shoulder(c)
    S = c.P["Sy"]
    out = {"rounded": 11, "simple": 11, "professional": 10}[st]
    drop = {"rounded": 15, "simple": 13, "professional": 12}[st]
    ytip = cy + ry * {"rounded": 0.12, "simple": 0.1, "professional": 0.05}[st]
    nw = rx * 0.5
    if v == "side":
        tip = [cx - rx - out, ytip]
        pts = [tip, [-half * 0.95, top + 5], [-half * 0.1, S + drop * 0.55], [half * 0.72, S + drop * 0.5],
               [cx + nw * 1.1, chin + (S - chin) * 0.35], [cx - nw * 0.8, chin - 1], [cx - rx * 0.7, cy + ry * 0.45]]
        _cloth(c, pts, "$cape")
        gx, gy = half * 0.45, S + drop * 0.3
    elif v == "front":
        for s in (-1, 1):
            _cloth(c, [[cx + s * x, y] for x, y in (
                (rx + out, ytip), (half * 0.98, top + 5), (half * 0.45, S + drop * 0.85), (0.5, S + drop),
                (nw * 0.75, chin + (S - chin) * 0.5), (rx * 0.8, cy + ry * 0.62))], "$cape")
        gx, gy = cx, S + drop * 0.72
    else:
        _cloth(c, [[cx - rx - out, ytip], [-half * 0.98, top + 5], [-half * 0.3, S + drop * 0.85], [cx + 3.5, S + drop],
                   [cx - nw * 0.5, chin + (S - chin) * 0.5], [cx - rx * 0.7, cy + ry * 0.62]], "$cape")
        _cloth(c, [[cx + rx + out * 0.45, ytip + ry * 0.2], [half * 0.98, top + 6], [half * 0.6, S + drop * 0.8],
                   [cx + 2.5, S + drop], [cx + nw * 0.9, chin + (S - chin) * 0.5], [cx + rx * 0.75, cy + ry * 0.62]],
               "$cape")
        gx, gy = cx + 3, S + drop * 0.72
    g = {"rounded": 4.4, "simple": 3.8, "professional": 2.8}[st]
    if st == "simple":
        r.poly([[gx - g, gy - g], [gx + g, gy - g], [gx + g, gy + g], [gx - g, gy + g]], "$gold", stroke="none")
    else:
        r.ellipse(gx, gy, g, g, "$gold", stroke="none")


# ── suit: claw mark, belt ─────────────────────────────────────────────────

def suit(c) -> None:
    r, st, v = c.r, c.style, c.view
    x0, x1, _top, waist, _hem = c.torso
    S, w = c.P["Sy"], x1 - x0
    ins = {"rounded": w * 0.13, "simple": 2.6, "professional": 1.8}[st]
    if c.gender == "woman" and st != "rounded":
        ins += w * 0.05
    bh = {"rounded": 7.0, "simple": 7.0, "professional": 5.6}[st]
    y1 = waist - {"rounded": 4.0, "simple": 2.0, "professional": 3.0}[st]
    y0 = y1 - bh
    r.poly([[x0 + ins, y0], [x1 - ins, y0], [x1 - ins, y1], [x0 + ins, y1]], "$gold", stroke="none", smooth=False)
    if v == "side":
        return
    cx = c.head[0] + (2 if v == "three_quarter" else 0)
    k = bh * 0.62
    r.poly(PB.chamfer([[cx - k, y0 - 1], [cx + k, y0 - 1], [cx + k, y1 + 1], [cx - k, y1 + 1]], 1.2), "$gold.shade",
           stroke="none", smooth=False)
    if st == "rounded":      # the short bean body has no room between collar and belt
        return
    drop = {"simple": 13, "professional": 12}[st]
    ya, yb = S + drop + 5, y0 - 5
    sw = {"simple": 4.4, "professional": 3.6}[st]
    for i in (-1, 0, 1):
        x = cx + i * sw * 1.9
        a, b = ya + (2 if i else 0), yb - (3 if i else 0)
        r.poly([[x + 2.4, a], [x + 2.4 + sw * 0.6, a], [x + sw * 0.5, (a + b) / 2 + 2], [x - 2.6, b],
                [x - sw * 0.5, (a + b) / 2]], "$gold", stroke="none", smooth=False)


# ── build ─────────────────────────────────────────────────────────────────

def _recolour(p, old, new):
    for d in [p] + list((p.get("swaps") or {}).values()):
        for sh in d.get("shapes") or []:
            for key in ("fill", "stroke"):
                if isinstance(sh.get(key), str) and sh[key].startswith(old):
                    sh[key] = sh[key].replace(old, new)


def _smirk(r, style):
    """The rest mouth: one corner pulled up (the expressions keep the face kit's own mouths)."""
    mouth = next(p for p in r.data["parts"] if p["id"] == "mouth")
    for v, d in [("side", mouth)] + [(v, mouth["swaps"][v]) for v in PB.VIEWS]:
        back = 4.5 if style == "rounded" and v != "front" else 0    # rounded's mouth sits at the cheek's edge
        for sh in d.get("shapes") or []:
            if sh.get("shape") == "line":
                xs = [q[0] for q in sh["points"]]
                x0, x1, y = min(xs) - back, max(xs) - back, max(q[1] for q in sh["points"])
                w = x1 - x0
                sh["points"] = [[x0, y - w * 0.06], [x0 + w * 0.5, y], [x0 + w * 0.85, y - w * 0.16],
                                [x1 + w * 0.12, y - w * 0.46]]


def build(style: str):
    ctxs = {}
    outfit = PB.Outfit(top="shirt", sleeves="short", bottom="trousers", shoes="boots", collar=False,
                       colours=dict(COLOURS[style]), details=suit, headwear=lambda c: ctxs.__setitem__(c.view, c))
    r = PB.build(style, META, preset="adult", outfit=outfit)
    # headwear only lent its drawing contexts: no hat on this role
    r.data["parts"] = [p for p in r.data["parts"] if p["id"] != "headwear"]
    for pose in r.data["views"].values():
        pose.pop("headwear", None)
    r.data["variants"]["headwear"].pop("none", None)
    parts = {p["id"]: p for p in r.data["parts"]}
    for pid in ("arm_lower_l", "arm_lower_r", "hand_l", "hand_r"):      # gauntlets
        _recolour(parts[pid], "$skin", "$shoe")
    for p in r.data["parts"]:
        _recolour(p, "$trousers", "$shirt")
    for slot in ("trousers", "collar"):
        r.data["colours"].pop(slot, None)

    def extra(pid, parent, joint, z, drawings, front_z=None):
        r.part(pid, list(joint), parent=parent, z=z)
        for v in PB.ALL_VIEWS:
            for name, fn in drawings.items():
                PB.into(r, name, v)
                if fn:
                    fn(ctxs[v])
        r.draw()
        for v in PB.VIEWS:
            r.data["views"][v][pid] = {"swap": v, **({"z": front_z} if v == "front" and front_z is not None else {})}

    neck = parts["neck"]["joint"]
    extra("cape", "spine", neck, -1, {"": cape, "up": lambda c: cape(c, up=True)}, front_z=-25)
    extra("cape_collar", "spine", neck, 5.5, {"": collar})
    extra("mask", "head", parts["head"]["joint"], 8.7, {"": mask, "off": None})
    _smirk(r, style)
    r.state("masked", {"mask": {"swap": "plain"}, "cape": {"swap": "plain"}})
    r.state("unmasked", {"mask": {"swap": "off"}, "cape": {"swap": "plain"}})
    # the cape turns stiffly with the back: seated or lying, the long hem would go under the floor
    r.state("cape_up", {"mask": {"swap": "plain"}, "cape": {"swap": "up"}})
    r.data["description"] = r.data["description"].replace(
        "variants gender", "purple suit, gold belt and claw mark, green cape with a tall pointed collar, gauntlets "
        "and boots; states masked (rest: green eye mask) / unmasked / cape_up (the cape gathered at the hips: set it before sit, kneel, lie_down or sleep); hands free; variants gender")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                               "night", "I2", "supervillain"))


if __name__ == "__main__":
    sys.exit(main())
