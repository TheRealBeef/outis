#!/usr/bin/env python3
"""merperson in every style (rounded, simple, professional), on the shared person body.

Head, face, hair, torso, arms and the gender / hair_style / skin_tone / beard variants come from ``_person_base.py``;
this item swaps the legs for one fish tail: the near leg chain draws it (thigh, shin, fluke on foot_r), the far leg
keeps the same pivots with no drawing, so every biped clip bends the tail at the knee (sit = the tail hangs over the
edge). Plan hopping: ashore it gets about by hops on the fluke. A scalloped waist (part "waist") covers the seam,
a bandeau top (none on the man presentation) and a starfish in the hair (headwear part: variant none).

States: upright (rest) | swimming (stretched out, one arm ahead; front and three-quarter: arms wide, tail
swept aside).

    python scripts/dev/assets/items/merperson.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/merperson.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/merperson.py --style simple --save   # save when the self-check is clear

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
from outis_anim import clip, soft  # noqa: E402

META = dict(id="merperson", name="merperson", emoji="1F9DC", group="people_body", subgroup="person-fantasy",
            kind="character", template="biped", size_cm=175, age="adult", plan="hopping", drawn="side", main="tail",
            tier=3,
            tags=["merperson", "mermaid", "merman", "mermaids", "sea", "ocean", "fairytale", "fantasy", "tail",
                  "swimming", "people", "character"],
            aliases=["mermaid", "merman", "siren"])

COLOURS = {
    "rounded": {"tail": "#27c47c", "fin": "#8df0c0", "top": "#9b6bff", "star": "#ffd23f", "hair": "#d9502a",
                "line": "#0c4a30"},
    "simple": {"tail": "#36bf7d", "fin": "#97e8bf", "top": "#9b6bff", "star": "#ffd23f", "hair": "#c9502c",
               "line": "#1f6e48"},
    "professional": {"tail": "#3c9a6c", "fin": "#93cdae", "top": "#7b5ea8", "star": "#e2b843", "hair": "#94452a",
                     "line": "#1c4a35"},
}
# the tail is longer than the person's legs (rounded people have short ones)
PB.PRESETS["merperson"] = {"size_cm": 175, "rounded": dict(leg=1.32), "simple": dict(leg=1.12), "professional": {}}

# fluke height and half spread, half widths at knee / ankle, tail bend (knee x, ankle x in the side view)
TAIL = {
    "rounded": dict(fh=22, span=32, knee=13.5, ankle=7.5, bend=(4, -5), hw=(18, 21, 19.5)),
    "simple": dict(fh=23, span=33, knee=11, ankle=5.5, bend=(5, -6), hw=(17, 24, 21)),
    "professional": dict(fh=24, span=31, knee=12, ankle=4.8, bend=(5, -7), hw=(20.5, 26, 24.5)),
}
# share of the span: left lobe, right lobe
LOBES = {"side": (1.12, 0.8), "front": (1.0, 1.0), "three_quarter": (1.08, 0.9)}


def centre(style, P, v):
    """(hip, knee, ankle) of the tail in a view."""
    T = TAIL[style]
    k = {"side": 1.0, "front": 0.0, "three_quarter": 0.7}[v]
    o = 0 if v != "three_quarter" else 1
    hy, ay = P["Hy"], -T["fh"]
    return (o, hy), (o + T["bend"][0] * k, hy + (ay - hy) * 0.52), (o + T["bend"][1] * k, ay)


def hip_w(style, v):
    return TAIL[style]["hw"][PB.ALL_VIEWS.index(v)]


# ── top, starfish ─────────────────────────────────────────────────────────

def hull_at(c, y):
    """Half width of the drawn torso at y, and its centre (rounded: the bean's straight sides)."""
    x0, x1 = c.torso[0], c.torso[1]
    return (x0 + x1) / 2, (x1 - x0) / 2


def bandeau(c) -> None:
    if c.gender == "man":
        return
    r, st, v, P = c.r, c.style, c.view, c.P
    S, H = P["Sy"], P["Hy"]
    y0 = S + {"rounded": -5, "simple": 5, "professional": 9}[st]
    y1 = S + (H - S) * {"rounded": 0.42, "simple": 0.48, "professional": 0.5}[st]
    n = 2 if v == "side" else 3
    mid, h = hull_at(c, y0)
    dip = {"rounded": 4, "simple": 4, "professional": 3.5}[st]
    w = 2 * h / n
    edge = []
    for i in range(n):      # scallops along the lower edge, right to left
        a = mid + h - w * i
        if st == "simple":
            edge += [[a, y1 - dip], [a - w / 2, y1]]
        else:
            edge += [[a - w * u, y1 - dip + dip * math.sin(math.pi * u)] for u in (0, .2, .4, .6, .8)]
    band = [[mid - h, y0], [mid + h, y0]] + edge + [[mid - h, y1 - dip]]
    if st == "rounded":
        hr = h * (0.9 if c.gender == "woman" else 1.0) - 1.2
        hull = [[mid - hr, y0 - 9], [mid + hr, y0 - 9], [mid + hr, y1 + 9], [mid - hr, y1 + 9]]
    else:
        G = PB.Geo(P)
        t = G.torso(v, c.gender, "shirt")
        hull = t
    pts = clip(hull, [[mid - h - 9, y0], [mid + h + 9, y0], [mid + h + 9, y1], [mid - h - 9, y1]])
    # the torso's own sides, the scalloped lower edge between them
    xs = [p[0] for p in pts]
    lo = [p[0] for p in pts if p[1] > y1 - 1]
    xl, xr = (min(lo), max(lo)) if lo else (min(xs), max(xs))
    ups = [p for p in pts if p[1] <= y1 - dip - 0.5]
    left = sorted([p for p in ups if p[0] < mid], key=lambda p: -p[1])
    right = sorted([p for p in ups if p[0] >= mid], key=lambda p: p[1])
    k = (xr - xl) / (2 * h)
    low = [[xl + (x - (mid - h)) * k, y] for x, y in edge + [[mid - h, y1 - dip]]]
    ins = 0.8
    r.poly([[x + (ins if x < mid else -ins), y] for x, y in left + right + low], "$top", smooth=False, stroke="none")


def starfish(c) -> None:
    cx, cy, rx, ry = c.head
    st, v = c.style, c.view
    R = {"rounded": 9.5, "simple": 7.5, "professional": 5.6}[st]
    x, y = {"side": (-0.3, -0.72), "front": (-0.66, -0.72), "three_quarter": (-0.42, -0.74)}[v]
    if st == "rounded":
        x, y = {"side": (-0.3, -0.72), "front": (-0.6, -0.72), "three_quarter": (-0.42, -0.74)}[v]
    x, y = cx + x * rx, cy + y * ry
    ri = {"rounded": 0.58, "simple": 0.48, "professional": 0.46}[st]
    pts = [[x + (R if i % 2 == 0 else R * ri) * math.cos(math.radians(-100 + 36 * i)),
            y + (R if i % 2 == 0 else R * ri) * math.sin(math.radians(-100 + 36 * i))] for i in range(10)]
    if st == "simple":
        c.r.poly(pts, "$star", smooth=False)
    else:
        c.r.poly(soft(pts, 2.2 if st == "rounded" else 1.0, count=50), "$star", smooth=True)


# ── tail ──────────────────────────────────────────────────────────────────

def seg(r, style, a, b, wa, wb, fill):
    """One tail piece from a to b (half widths), a round or faceted end past both joints so it bends closed."""
    if style != "simple":
        r.capsule(a, b, wa, wb, fill)
        return
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    ux, uy = dx / n, dy / n

    def at(p, along, w):
        return [p[0] + ux * along - uy * w, p[1] + uy * along + ux * w]
    r.poly([at(a, -wa * 0.7, -wa * 0.6), at(a, 0, -wa), at(b, 0, -wb), at(b, wb * 0.7, -wb * 0.6),
            at(b, wb * 0.7, wb * 0.6), at(b, 0, wb), at(a, 0, wa), at(a, -wa * 0.7, wa * 0.6)], fill, smooth=False)


def fluke(r, style, v, ankle):
    """Two lobes spreading from the ankle down to the ground, a notch between them."""
    T = TAIL[style]
    F, W, a = T["fh"], T["span"], T["ankle"]
    x, y = ankle
    lk, rk = LOBES[v]

    def lobe(s, k):
        w = W * k * s
        if style == "simple":
            return [[x + s * a * 0.9, y - 5], [x + w * 0.42, y + F * 0.2], [x + w, y + F * 0.24],
                    [x + w * 0.84, y + F * 0.72], [x + w * 0.52, y + F], [x + w * 0.3, y + F]]
        if style == "rounded":
            return [[x + s * a * 0.9, y - 5], [x + w * 0.4, y + F * 0.14], [x + w * 0.86, y + F * 0.06],
                    [x + w, y + F * 0.4], [x + w * 0.74, y + F * 0.92], [x + w * 0.42, y + F], [x + w * 0.24, y + F]]
        return [[x + s * a * 0.8, y - 6], [x + s * a * 1.2, y + F * 0.1], [x + w * 0.5, y + F * 0.26],
                [x + w * 0.98, y + F * 0.2], [x + w * 0.9, y + F * 0.55], [x + w * 0.66, y + F * 0.88],
                [x + w * 0.42, y + F], [x + w * 0.2, y + F * 0.84]]
    notch = [[x, y + F * {"rounded": 0.62, "simple": 0.58, "professional": 0.58}[style]]]
    pts = lobe(1, rk) + notch + lobe(-1, lk)[::-1]
    if style == "simple":
        r.poly(PB.chamfer(pts, 1.8), "$fin", smooth=False)
    else:
        r.poly(soft(pts, 6 if style == "rounded" else 2.4, count=80), "$fin", smooth=True)
    if style == "rounded":
        return
    for s, k in ((-1, lk), (1, rk)):    # one ray per lobe
        w = W * k * s
        t = 1.7 if style == "simple" else 0.9
        p0, p1 = (x + w * 0.22, y + F * 0.3), (x + w * 0.7, y + F * 0.62)
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        n = math.hypot(dx, dy)
        r.poly([list(p0), [p1[0] - dy / n * t, p1[1] + dx / n * t], [p1[0] + dy / n * t, p1[1] - dx / n * t]],
               "$fin.shade", smooth=False, stroke="none")


def scales(r, rows):
    """Professional: rows of small scale crescents, [(x, y, [offsets])]."""
    s = 3.4
    for cx, cy, offs in rows:
        for o in offs:
            x = cx + o
            r.poly([[x - s, cy], [x - s * 0.6, cy + s * 0.75], [x, cy + s], [x + s * 0.6, cy + s * 0.75], [x + s, cy],
                    [x, cy + s * 0.45]], "$tail.shade", smooth=False, stroke="none")


def shade_side(r, a, b, wa, wb, cap=False):
    """Simple: one straight-edged shade strip down the right of a tail piece (``cap``: over its top facet too)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)

    def at(p, along, w):
        return [p[0] + dx / n * along + dy / n * w, p[1] + dy / n * along - dx / n * w]
    head = [at(a, -wa * 0.7, wa * 0.36), at(a, -wa * 0.7, wa * 0.6)] if cap else []
    r.poly(head + [at(a, 0, wa * 0.97), at(b, 0, wb * 0.97), at(b, 0, wb * 0.25), at(a, 0, wa * 0.36)],
           "$tail.shade", smooth=False, stroke="none")


def thigh(style, P, v):
    """The upper tail piece: top, knee, half width at the top."""
    hip, knee, _ankle = centre(style, P, v)
    return (hip[0], hip[1] + (6 if style != "professional" else 3)), knee, hip_w(style, v) * 0.94


def tail_at(style, P, v, y):
    """Half width and centre x of the upper tail piece at height y."""
    top, knee, w = thigh(style, P, v)
    t = max(0.0, (y - top[1]) / (knee[1] - top[1]))
    return w + (TAIL[style]["knee"] - w) * t, top[0] + (knee[0] - top[0]) * t


def waist(r, style, P, v, g):
    """The tail's scalloped top edge over the bare midriff."""
    H = P["Hy"]
    x = centre(style, P, v)[0][0]
    kg = {"person": 1.0, "man": 0.95, "woman": 1.1}[g]
    w0 = hip_w(style, v) * kg + 1.2
    drop = {"rounded": 14, "simple": 15, "professional": 20}[style]
    w1, x1 = tail_at(style, P, v, H + drop)
    w1 += 0.4
    if style != "rounded":      # as wide as the torso's hem in this view
        xs = [p[0] for p in PB.Geo(P).torso(v, g, "shirt") if p[1] > H - 4]
        x, w0 = (min(xs) + max(xs)) / 2, (max(xs) - min(xs)) / 2 + 1.4
    up = {"rounded": 7, "simple": 9, "professional": 11}[style]
    low = {"rounded": 3, "simple": 5, "professional": 9}[style]
    dx = w0 * 0.25 if v == "side" else 0       # the dip sits at the belly
    top = [[x - w0, H - up - 2], [x - w0 * 0.45 + dx, H - up + 2.5], [x + dx, H - up + 6],
           [x + w0 * 0.5 + dx * 0.6, H - up + 2.5], [x + w0, H - up - 2]]
    pts = top + [[x + w0 + 0.3, H + low], [x1 + w1, H + drop], [x1 - w1, H + drop], [x - w0 - 0.3, H + low]]
    if style == "simple":
        r.poly(PB.chamfer(pts, 1.6), "$tail", smooth=False)
    else:
        r.poly(soft(pts, 4 if style == "rounded" else 2, count=70), "$tail", smooth=True)
    if style == "professional":
        scales(r, [(x + dx * 0.5, H + y, offs) for y, offs in ((-1, (-5, 5)), (5, (-10, 0, 10)), (11, (-5, 5)))])
        gx = x - w0 * 0.78
        r.poly(soft([[gx - 1, H - 4], [gx + 1.4, H - 4], [gx + 3, H + 9], [gx + 1.2, H + 9]], 0.8), "$tail.light",
               smooth=True, stroke="none")


def _recolour(p, old, new):
    for d in [p] + list((p.get("swaps") or {}).values()):
        for sh in d.get("shapes") or []:
            for key in ("fill", "stroke"):
                if isinstance(sh.get(key), str) and (sh[key] == old or sh[key].startswith(old + ".")):
                    sh[key] = sh[key].replace(old, new)


def retail(r, style, P):
    """Swap the leg drawings for the tail; both leg chains share its pivots."""
    parts = {p["id"]: p for p in r.data["parts"]}
    T = TAIL[style]
    for s in ("l", "r"):
        for i, name in enumerate(("leg_upper", "leg_lower", "foot")):
            p = parts[f"{name}_{s}"]
            p["shapes"] = []
            p["joint"] = [round(q, 2) for q in centre(style, P, "side")[i]]
            for v in PB.VIEWS:
                p.setdefault("swaps", {})[v] = {"shapes": []}
                pose = r.data["views"][v].setdefault(p["id"], {})
                pose.pop("rotate", None)
                pose.update(swap=v, joint_x=round(centre(style, P, v)[i][0], 2))
            if s == "r":
                p["z"] = (5.2, 5.3, 5.1)[i]
                for v in PB.VIEWS:
                    r.data["views"][v][p["id"]].pop("z", None)
    for v in PB.ALL_VIEWS:
        d = None if v == "side" else v
        ankle = centre(style, P, v)[2]
        top, knee, w = thigh(style, P, v)
        r.on("leg_upper_r", d)
        seg(r, style, top, knee, w, T["knee"], "$tail")
        if style == "simple":
            y = P["Hy"] + 16
            tw, tx = tail_at(style, P, v, y)
            shade_side(r, (tx, y), knee, tw, T["knee"])
        r.draw()
        r.on("leg_lower_r", d)
        seg(r, style, knee, ankle, T["knee"], T["ankle"], "$tail")
        if style == "professional":
            scales(r, [(knee[0] + (ankle[0] - knee[0]) * t, knee[1] + (ankle[1] - knee[1]) * t, offs)
                       for t, offs in ((-0.12, (-4.5, 4.5)), (0.1, (0,)))])
        if style == "simple":
            shade_side(r, knee, ankle, T["knee"], T["ankle"], cap=True)
        r.draw()
        r.on("foot_r", d)
        fluke(r, style, v, ankle)
        r.draw()


def build(style: str):
    outfit = PB.Outfit(top="shirt", sleeves="none", bottom="trousers", collar=False, colours=dict(COLOURS[style]),
                       details=bandeau, headwear=starfish)
    r = PB.build(style, META, preset="merperson", outfit=outfit, hair="long")
    P = PB.scaled(style, "merperson")
    for p in r.data["parts"]:
        _recolour(p, "$trousers", "$tail")
        _recolour(p, "$shirt", "$skin")
    for slot in ("trousers", "shirt", "shoe", "collar"):
        r.data["colours"].pop(slot, None)
    retail(r, style, P)
    r.part("waist", [0, P["Hy"]], parent="hips", z=5.6)
    for g in PB.GENDERS:
        for v in PB.ALL_VIEWS:
            PB.into(r, "" if g == "person" else g, v)
            waist(r, style, P, v, g)
    r.draw()
    for v in PB.VIEWS:
        r.data["views"][v]["waist"] = {"swap": v}
    for g in ("man", "woman"):
        r.data["variants"]["gender"][g]["swaps"]["waist"] = g
    # drawing-less pivots the swimming state turns, so the view drawings keep their own rest turns
    parts = {p["id"]: p for p in r.data["parts"]}
    order = r.data["parts"]
    for pid, kids in (("raise_r", ["arm_upper_r"]), ("raise_l", ["arm_upper_l"]),
                      ("sweep", ["leg_upper_r", "leg_upper_l"])):
        kid = parts[kids[0]]
        order.insert(min(order.index(parts[k]) for k in kids),
                     {"id": pid, "joint": list(kid["joint"]), "parent": kid["parent"], "z": kid["z"], "shapes": []})
        for k in kids:
            parts[k]["parent"] = pid
        for v in PB.VIEWS:
            jx = r.data["views"][v].get(kids[0], {}).get("joint_x")
            if jx is not None:
                r.data["views"][v][pid] = {"joint_x": jx}
    for v in PB.VIEWS if style != "rounded" else ():    # facing views: the bare shoulder runs into the chest, the outline starts at the armpit
        for s in ("r",) if v == "three_quarter" else ("r", "l"):
            up = parts[f"arm_upper_{s}"]
            jx, jy = r.data["views"][v].get(up["id"], {}).get("joint_x", up["joint"][0]), up["joint"][1]
            aw = P["arm"][0] / 2
            off, dy, rad = (0.95, 0.25, 0.95) if style == "simple" else (0.62, 0.1, 0.8)
            side = 1 if (v == "front" and s == "r") else -1
            r.on(up["id"], v).circle(jx + side * aw * off, jy + aw * dy, aw * rad, "$skin", stroke="none").draw()
    for v in PB.VIEWS:      # one tail: no weight-on-one-leg stance
        for pid in ("hips", "spine"):
            r.data["views"][v].get(pid, {}).pop("rotate", None)
    # bare arms over a bare chest: the near arm keeps its own outline
    r.data["merge_outline"] = [m for m in r.data["merge_outline"] if not m.startswith("arm_")] + ["leg_upper_r", "leg_lower_r", "waist"]

    still = {"hips": {"rotate": 0, "y": 0}, **{pid: {"rotate": 0} for pid in (
        "head", "raise_r", "raise_l", "sweep", "leg_lower_r", "leg_lower_l", "foot_r", "foot_l")}}
    r.state("upright", still)
    r.state("swimming", {**still, "hips": {"rotate": 72, "y": 0}, "head": {"rotate": -52}, "raise_r": {"rotate": -154},
                         "raise_l": {"rotate": 16}, "sweep": {"rotate": 10},
                         **{f"{k}_{s}": {"rotate": a} for k, a in (("leg_lower", 16), ("foot", 14)) for s in "rl"}})
    for v, near, far in (("front", 62, -62), ("three_quarter", -62, 62)):   # facing: treads water, tail swept aside
        r.state(f"swimming@{v}", {**still, "raise_r": {"rotate": near}, "raise_l": {"rotate": far},
                                  "sweep": {"rotate": -20 if v == "front" else 20}})
    r.data["description"] = r.data["description"].replace("(merperson)", "(adult)").replace(
        "variants gender", "a sea-green fish tail with a wide fluke instead of legs, purple bandeau top (bare chest on "
        "the man presentation), starfish in the hair; gets about ashore by hops on the fluke; states upright / "
        "swimming (stretched out, one arm ahead; from the front and three-quarter arms wide, tail swept aside: lift it into the water "
        "with the scene position); variants gender").replace(
        "headwear in every view", "headwear (none = no starfish) in every view")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                               "night", "I2", "merperson"))


if __name__ == "__main__":
    sys.exit(main())
