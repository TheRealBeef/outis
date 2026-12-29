#!/usr/bin/env python3
""""Mx Claus" in every style (rounded, simple, professional), on the shared person body (``_person_base.py``).

A plump figure in a red fur-trimmed jacket with a belt and buckle, red trousers, fur-topped boots and a floppy red hat
with a fur band and pompom; white hair. Gender person (plain) | man (full white beard) | woman (long hair); beard
beard | none, hair_style, skin_tone, headwear and the hair colour param work in every view. No held prop.

    python scripts/dev/assets/items/mx_claus.py --variants              # check sheets + variant grids (no save)
    python scripts/dev/assets/items/mx_claus.py --style simple --save   # save when clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
from outis_anim import even, fillet  # noqa: E402

META = dict(id="mx_claus", name="Mx Claus", emoji="1F9D1 200D 1F384", group="people_body",
            subgroup="person-fantasy", kind="character", template="biped", size_cm=186, plan="upright", drawn="side",
            main="shirt", tier=3, age="older",
            tags=["mx claus", "claus", "santa", "santa claus", "mrs claus", "christmas", "holiday", "winter",
                  "fantasy", "people", "character"],
            aliases=["santa", "santa claus", "mrs claus", "father christmas", "mother christmas"])

# the adult body, plumper
PB.PRESETS.setdefault("claus", {"size_cm": 186, "bodyw": 1.14, "limbw": 1.05,
                                 "professional": {"bodyw": 1.05, "limbw": 1.05}})

COLOURS = {
    "rounded": {"shirt": "#e8443a", "scarf": "#ffffff", "trousers": "#e8443a", "shoe": "#5b6472", "fur": "#ffffff",
                "gold": "#ffd23f", "hair": "#f1f3f7", "mouth": "#5a1410", "brow": "#8f8a88", "line": "#5a1410"},
    "simple": {"shirt": "#e8443a", "scarf": "#ffffff", "trousers": "#e8443a", "shoe": "#5b6472", "fur": "#ffffff",
               "gold": "#ffd23f", "hair": "#f1f3f7", "brow": "#8f8a88", "line": "#86251f"},
    "professional": {"shirt": "#c94a3f", "scarf": "#faf8f4", "trousers": "#c94a3f", "shoe": "#686e78",
                     "fur": "#faf8f4", "gold": "#e2b843", "hair": "#eceef2", "collar": "#faf8f4", "brow": "#8a8684",
                     "line": "#501e19"},
}
INS = {"rounded": 3.2, "simple": 1.8, "professional": 1.0}
# the renderer turns hair that merges with a skin tone black: a silver / a purer white with enough contrast there
TONE_HAIR = {"light": "#9a958f", "medium_light": "#ffffff"}


def blob(r, st, pts, fill, rad=5.0, **kw):
    """One outline in the style's own hand: soft, cut corners, or a smooth contour."""
    if st == "simple":
        return r.poly(PB.chamfer(pts, 1.8), fill, smooth=False, **kw)
    return r.poly(even(fillet(pts, rad), 2.2 if st == "rounded" else 1.5), fill, smooth=True, **kw)


def drawing(r, pid, name):
    p = next(q for q in r.data["parts"] if q["id"] == pid)
    return p["shapes"] if not name else p["swaps"][name]["shapes"]


def edges(shapes, y):
    """(left, right) x of the outlined polygons of a drawing at height y."""
    xs = []
    for sh in shapes:
        pts = sh.get("points")
        if pts and sh.get("stroke") != "none":
            xs += [a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) for a, b in zip(pts, pts[1:] + pts[:1])
                   if a[1] != b[1] and min(a[1], b[1]) <= y <= max(a[1], b[1])]
    return min(xs), max(xs)


def suit(c: PB.Ctx) -> None:
    """Round belly, fur front edge, belt with a buckle, fur hem."""
    r, st, v = c.r, c.style, c.view
    x0, x1, top, waist, hem = c.torso
    S, w, ins = c.P["Sy"], x1 - x0, INS[st]
    rnd, simple = st == "rounded", st == "simple"
    shapes = drawing(r, "spine", PB.dname("" if c.gender == "person" else c.gender, v))
    slim = 0.95 if c.gender == "woman" else 1.0
    by = S + (waist - S) * 0.62
    bh = (waist - S) * 0.56
    mid = (x0 + x1) / 2
    if v == "side":
        bx, bw = mid + w * 0.16, w * 0.5 * slim
    else:
        bx, bw = mid + (w * 0.05 if v == "three_quarter" else 0), w * 0.52 * slim
    n = 10 if simple else 32
    r.poly(PB.ell(bx, by, bw, bh, 18, 378, n + 1)[:-1], "$shirt", smooth=not simple)

    def band(y0, y1, fill, sag=0.0, pad=ins):
        a, b = edges(shapes, y0), edges(shapes, y1)
        m0, m1 = (a[0] + a[1]) / 2, (b[0] + b[1]) / 2
        pts = [[a[0] + pad, y0], [m0, y0 + sag], [a[1] - pad, y0], [b[1] - pad, y1], [m1, y1 + sag], [b[0] + pad, y1]]
        r.poly(pts, fill, smooth=False, stroke="none")

    belt_h = {"rounded": 7.0, "simple": 7.0, "professional": 6.5}[st]
    hem_h = {"rounded": 6.4, "simple": 6.4, "professional": 6.0}[st]
    belt = waist - belt_h * {"rounded": 1.65, "simple": 1.0, "professional": 1.4}[st]
    hem_y = hem - ins - hem_h
    ew = {"rounded": 7.0, "simple": 7.0, "professional": 5.6}[st]
    y0 = S - (2 if rnd else 1)
    ys = [y0 + (hem_y + 1 - y0) * i / 8 for i in range(9)]
    if v == "side":
        front = [[edges(shapes, y)[1] - ins, y] for y in ys]
        r.poly(front + [[x - ew * 0.8, y] for x, y in reversed(front)], "$fur", stroke="none", smooth=False)
        gx = edges(shapes, belt + belt_h / 2)[1] - ins - belt_h * 0.6
        gw = belt_h * 0.62
    else:
        cx = c.head[0]
        if v == "three_quarter":  # rounded: clear of the near arm
            cx = x0 + w * 0.82 if rnd else cx + w * 0.12
        r.poly([[cx - ew / 2, y0], [cx + ew / 2, y0], [cx + ew / 2, hem_y + 1], [cx - ew / 2, hem_y + 1]], "$fur",
               stroke="none", smooth=False)
        gx, gw = cx, belt_h * 0.86
    if not rnd:  # the lower right of the coat in one hard shade
        a = edges(shapes, belt - 1)[1] - ins
        b = edges(shapes, S + (belt - S) * 0.35)[1] - ins
        if v != "side":
            r.poly([[a - w * 0.2, belt], [a, belt], [b, S + (belt - S) * 0.35]], "$shirt.shade", stroke="none",
                   smooth=False)
    band(hem_y, hem - ins, "$fur")
    band(belt, belt + belt_h, "$shoe", sag=0.0 if v == "side" else 0.8)
    gh = belt_h / 2 + (1.3 if st != "professional" else 0.8)
    gy = belt + belt_h / 2 + (0 if v == "side" else 0.6)
    t = {"rounded": 2.6, "simple": 2.6, "professional": 1.6}[st]
    box = [[gx - gw, gy - gh], [gx + gw, gy - gh], [gx + gw, gy + gh], [gx - gw, gy + gh]]
    if v == "side":
        r.poly(box, "$gold", stroke="none", smooth=False)
    else:
        inner = [[gx - gw + t, gy - gh + t], [gx + gw - t, gy - gh + t], [gx + gw - t, gy + gh - t],
                 [gx - gw + t, gy + gh - t]]
        r.poly(box, "$gold", stroke="none", smooth=False)
        r.poly(inner, "$shoe", stroke="none", smooth=False)


HEADS = {}

# head units (rx, ry) from the skull centre; side view, the tip flops back
HAT = [(1.02, -0.6), (0.95, -1.05), (0.6, -1.52), (0.08, -1.86), (-0.55, -1.84), (-1.15, -1.5), (-1.58, -0.92),
       (-1.68, -0.3), (-1.2, -0.2), (-1.0, -0.5)]
FOLD = [(-0.25, -1.35), (-0.85, -1.26), (-1.24, -0.94), (-1.36, -0.55), (-1.16, -0.7), (-0.9, -0.96)]


def hat(c: PB.Ctx) -> None:
    """A floppy cone over the crown: the tip hangs behind (side), to the viewer's right (front); fur band, pompom."""
    r, st, v = c.r, c.style, c.view
    cx, cy, rx, ry = c.head
    HEADS[(st, v)] = c.head
    m = -1 if v == "front" else 1
    kx = 0.96 if st == "rounded" else 1.04

    def at(u, w):
        return [cx + m * u * rx * kx, cy + w * ry]
    blob(r, st, [at(*q) for q in HAT], "$shirt", rad=5 if st == "rounded" else 2.5)
    if st != "rounded":
        r.poly([at(*q) for q in FOLD], "$shirt.shade", stroke="none", smooth=False)
    if st == "professional":
        r.poly([at(0.05, -1.55), at(0.42, -1.4), at(0.62, -1.1), at(0.52, -1.08), at(0.3, -1.32), at(0.0, -1.45)][::1],
               "$shirt.light", stroke="none", smooth=False)
    pr = ry * 0.29
    px, py = at(-1.46, -0.14)
    ball = PB.ell(px, py, pr, pr, 22.5, 382.5, 9 if st == "simple" else 25)[:-1]
    r.poly(ball, "$shirt", smooth=st != "simple")  # joins the hat's outline; the fur lies on it
    yf, yb, sag = {"side": (-0.46, -0.26, 0.02), "three_quarter": (-0.4, -0.36, 0.06), "front": (-0.38, -0.38, 0.08)}[v]
    if st == "professional" and v != "side":
        sag += 0.08  # over the parting of the fringe
    th, hw = 0.4, 1.13
    low = [(hw, yf), (0.4, yf * 0.7 + yb * 0.3 + sag), (-0.4, yf * 0.3 + yb * 0.7 + sag), (-hw, yb)]
    pts = [at(*q) for q in low] + [at(u, w - th) for u, w in reversed(low)]
    blob(r, st, pts, "$shirt", rad=5 if st == "rounded" else 2.5)
    r.poly(ball, "$fur", stroke="none", smooth=st != "simple")
    blob(r, st, pts, "$fur", rad=5 if st == "rounded" else 2.5, stroke="none")


BEARD = {
    "side": [(-0.22, 0.0), (-0.12, 0.7), (0.12, 1.3), (0.55, 1.72), (0.95, 1.5), (1.16, 1.0), (1.06, 0.5), (0.72, 0.36),
             (0.38, 0.4), (0.12, 0.05)],
    "front": [(-1.0, 0.0), (-0.98, 0.72), (-0.68, 1.36), (0.0, 1.8), (0.68, 1.36), (0.98, 0.72), (1.0, 0.0), (0.8, 0.05),
              (0.62, 0.42), (0.2, 0.32), (0.0, 0.38), (-0.2, 0.32), (-0.62, 0.42), (-0.8, 0.05)],
    "three_quarter": [(-0.52, 0.0), (-0.5, 0.72), (-0.2, 1.36), (0.36, 1.78), (0.86, 1.4), (1.08, 0.8), (1.02, 0.42),
                      (0.66, 0.34), (0.42, 0.38), (0.0, 0.42), (-0.28, 0.05)],
}


def beards(r, st) -> None:
    """The full beard ("beard" drawing of the jaw, every view) and an empty "none"."""
    for v in PB.ALL_VIEWS:
        cx, cy, rx, ry = HEADS[(st, v)]
        name = PB.dname("beard", v)
        r.on("jaw", name)
        drawing(r, "jaw", name).clear()
        pts = [[cx + u * rx, cy + w * ry] for u, w in BEARD[v]]
        blob(r, st, pts, "$hair", rad=4 if st == "rounded" else 2.0)
        if st != "rounded":
            i = max(range(len(pts)), key=lambda k: pts[k][1])
            tip, right = pts[i], pts[i + 1]
            up = pts[i + 2]
            r.poly([[tip[0] + 0.6, tip[1] - 2.2], [right[0] - 1.2, right[1] - 1.0], [up[0] - 1.4, up[1]]],
                   "$hair.shade", stroke="none", smooth=False)
        r.on("jaw", PB.dname("none", v))
    r.draw()


def cuffs(r, st) -> None:
    """Fur at the wrists; boot shafts with a fur top over the trousers: on the limb's own drawing in every view."""
    P = PB.scaled(st, "claus")
    J = {p["id"]: p["joint"] for p in r.data["parts"]}
    h = {"rounded": 7.0, "simple": 6.4, "professional": 5.4}[st]
    out = {"rounded": 1.6, "simple": 1.4, "professional": 1.2}[st]
    rad = 2.6 if st == "rounded" else 1.6
    boot = P["Ky"] + (P["Ay"] - P["Ky"]) * {"rounded": 0.42, "simple": 0.36, "professional": 0.34}[st]

    def box(cx, a, y0, y1, fill, **kw):
        blob(r, st, [[cx - a, y0], [cx + a, y0], [cx + a, y1], [cx - a, y1]], fill, rad=rad, **kw)
    for s in ("l", "r"):
        for seg, end in (("arm_lower", "hand"), ("leg_lower", "foot")):
            pid, ref = f"{seg}_{s}", f"{end}_{s}"
            part = next(p for p in r.data["parts"] if p["id"] == pid)
            for v in PB.ALL_VIEWS:
                if v != "side" and v not in part["swaps"]:
                    continue
                cx = J[ref][0] if v == "side" else r.data["views"][v].get(ref, {}).get("joint_x", J[ref][0])
                r.on(pid, None if v == "side" else v)
                sh = ".shade" if (s == "l" and v != "front") else ""
                if seg == "arm_lower":
                    y = P["Wy"] - h * 0.62
                    box(cx, P["arm"][1] / 2 + out, y - h / 2, y + h / 2, "$fur" + sh)
                else:
                    a = P["leg"][1] / 2 + 0.8
                    if st == "professional" and v != "front":  # (front: a gap stays between the boots)
                        a += 1
                    y1 = 0 if st == "rounded" else P["Ay"] + 2
                    if st != "simple":  # the shaft is wider than the shin: the trouser hull under it
                        box(cx, a, boot, y1, "$trousers" + sh)
                        box(cx, a, boot, y1, "$shoe" + sh, stroke="none")
                    else:
                        box(cx, a, boot, y1, "$shoe" + sh)
                    box(cx, a + out, boot - h / 2, boot + h / 2, "$fur" + sh)
    r.draw()


def mouth_lines(r, least: float) -> None:
    """The hat raises the smallest feature past the face kit's thinnest mouth line."""
    mouth = next(p for p in r.data["parts"] if p["id"] == "mouth")
    for d in [mouth] + list((mouth.get("swaps") or {}).values()):
        for sh in d.get("shapes") or []:
            if sh.get("shape") == "line" and sh.get("width", 9) < least:
                sh["width"] = least


def jacket_over_legs(r) -> None:
    """Rounded draws its legs over the top by default: the jacket hangs over them, in every view."""
    z = {"leg_upper": 1.0, "leg_lower": 1.1, "foot": 1.2}
    for p in r.data["parts"]:
        if p["id"][:-2] in z and p["id"].endswith("_r"):
            p["z"] = z[p["id"][:-2]]
    for view in r.data["views"].values():
        for pid, spec in view.items():
            if pid[:-2] in z and isinstance(spec, dict) and spec.get("z", 0) > z[pid[:-2]]:
                spec["z"] = z[pid[:-2]] - (0.4 if pid.endswith("_l") else 0)


def brow_ink(r) -> None:
    """Brows in a grey: white ones vanish on the skin."""
    brow = next(p for p in r.data["parts"] if p["id"] == "brow_r")
    for d in (brow.get("swaps") or {}).values():
        for sh in d.get("shapes") or []:
            for k in ("stroke", "fill"):
                if sh.get(k) == "$hair":
                    sh[k] = "$brow"


OUTFIT = dict(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", collar=False, details=suit, headwear=hat)


def build(style: str):
    r = PB.build(style, META, preset="claus", outfit=PB.Outfit(colours=dict(COLOURS[style]), **OUTFIT), hair="short",
                 name="Mx Claus")
    if style == "rounded":
        jacket_over_legs(r)
    cuffs(r, style)
    beards(r, style)
    brow_ink(r)
    if style == "professional":
        mouth_lines(r, 1.3)
    r.data["variants"]["gender"]["man"]["swaps"]["jaw"] = "beard"
    r.variant("beard", "none", swaps={"jaw": "none"})
    for tone, col in TONE_HAIR.items():
        r.data["variants"]["skin_tone"][tone].setdefault("colours", {})["hair"] = col
    r.data["description"] += (" Red fur-trimmed jacket with a belt and gold buckle, red trousers, boots, a floppy red "
                              "hat with a pompom, white hair; gender man wears a full white beard (beard none = "
                              "clean-shaven).")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots", "night",
                                                                "I2", "mx_claus"))


if __name__ == "__main__":
    sys.exit(main())
