#!/usr/bin/env python3
""""person with skullcap" in every style (rounded, simple, professional), on the shared person body.

Body, head, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this item adds a round close-fitting skullcap (headwear: a slate dome with a darker band and a
red knob on top, worn above the brow so the hair shows below it; variant headwear none) and a jade green hip-length
jacket with a stand-up collar and pale gold knot buttons. Every presentation wears the same clothes. No held prop.

    python scripts/dev/assets/items/person_with_skullcap.py                         # check sheets (no save)
    python scripts/dev/assets/items/person_with_skullcap.py --variants              # + variant grids
    python scripts/dev/assets/items/person_with_skullcap.py --style simple --save   # save when clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402
from outis_anim import bounds  # noqa: E402

META = dict(id="person_with_skullcap", name="person with skullcap", emoji="1F472", group="people_body",
            subgroup="person-role", kind="character", template="biped", size_cm=178, plan="upright", drawn="side",
            main="shirt", tier=2,
            tags=["skullcap", "cap", "hat", "jacket", "traditional", "people", "person", "character"],
            aliases=["skullcap", "person in a skullcap"])

COLOURS = {
    "rounded": {"shirt": "#2fb878", "line": "#124a30", "trousers": "#566488", "scarf": "#566488",
                "shoe": "#566488", "trim": "#ffe08a", "knob": "#e8443a", "hair": "#5a3a28"},
    "simple": {"shirt": "#3fae72", "line": "#22603e", "trousers": "#77808e", "scarf": "#4c5a78",
               "shoe": "#5f6675", "trim": "#ffe08a", "knob": "#e8443a", "hair": "#5a3a28"},
    "professional": {"shirt": "#468f6c", "line": "#1f4a36", "trousers": "#666b74", "scarf": "#465069",
                     "shoe": "#666b74", "trim": "#ecd9a0", "knob": "#c94a3f", "hair": "#54382a"},
}
# dome width / height over the skull (shares of rx / ry), band edge above the head centre (front, back)
CAP = {"rounded": (1.12, 1.17, 0.46, 0.26), "simple": (1.15, 1.18, 0.46, 0.28),
       "professional": (1.13, 1.17, 0.44, 0.24)}
INSET = {"rounded": 2.8, "simple": 1.8, "professional": 1.0}


def skullcap(c: PB.Ctx) -> None:
    """Close dome over the crown, a darker band along its edge, a red knob on top. Side: the edge drops to the
    back of the head."""
    cx, cy, rx, ry = c.head
    s, v = c.style, c.view
    kx, ky, front, back = CAP[s]
    if v == "front":
        back = front = (front + back) / 2 + 0.04
    elif v == "three_quarter":
        back = (front + back) / 2
    wx, wy = rx * kx, ry * ky
    yr, yl = cy - ry * front, cy - ry * back

    def edge(y, side):
        return cx + side * wx * max(0.0, 1 - ((y - cy) / wy) ** 2) ** 0.5

    a, b = [edge(yl, -1), yl], [edge(yr, 1), yr]
    n = 9 if s == "simple" else 21
    al = PB.math.degrees(PB.math.atan2((yl - cy) / wy, (a[0] - cx) / wx)) % 360
    ar = PB.math.degrees(PB.math.atan2((yr - cy) / wy, (b[0] - cx) / wx)) % 360
    dome = PB.ell(cx, cy, wx, wy, al, ar, n)
    sag = ry * (0.07 if v != "side" else 0.03)
    low = [[b[0] + (a[0] - b[0]) * t, b[1] + (a[1] - b[1]) * t + sag * 4 * t * (1 - t)]
           for t in ((0.5,) if s == "simple" else (0.2, 0.4, 0.6, 0.8))]
    kr = ry * {"rounded": 0.21, "simple": 0.22, "professional": 0.2}[s]
    ty = cy - wy - kr * 0.5
    # one hull for dome + knob (one outline), the knob's colour laid on its bump
    ball = PB.ell(cx, ty, kr, kr, 22.5, 337.5, 8) if s == "simple" else PB.ell(cx, ty, kr, kr, 0, 345, 24)
    rim = [q for q in dome if PB.math.hypot(q[0] - cx, q[1] - ty) > kr * 1.02]
    bump = [q for q in ball if ((q[0] - cx) / wx) ** 2 + ((q[1] - cy) / wy) ** 2 > 1.0]
    bump.sort(key=lambda q: PB.math.atan2(q[0] - cx, ty - q[1]))  # left foot, over the top, right foot
    hull = [q for q in rim if q[0] < cx] + bump + [q for q in rim if q[0] >= cx] + low
    if s == "rounded":
        c.r.poly(PB.even(hull, 1.8), "$scarf", smooth=True)
    else:
        c.r.poly(hull, "$scarf", smooth=False)
    c.r.poly(ball, "$knob", stroke="none", smooth=s != "simple")
    ins = INSET[s]
    bh = ry * {"rounded": 0.24, "simple": 0.28, "professional": 0.2}[s]
    lo = [[p[0], p[1] - 0.4] for p in [a] + low[::-1] + [b]]  # the band runs to the edge of the dome
    hi = [[p[0], p[1] - bh] for p in lo]
    for q, side in ((lo[0], -1), (lo[-1], 1), (hi[0], -1), (hi[-1], 1)):
        q[0] = edge(q[1], side) - side * (2.0 if s == "simple" else 0.6)
    if s == "simple":  # one straight chord on the lower right of the dome
        x1 = edge(cy - wy * 0.8, 1) - ins
        c.r.poly([[cx + wx * 0.12, hi[-1][1] + 2], [x1, cy - wy * 0.8], hi[-1]], "$scarf.shade", stroke="none",
                 smooth=False)
    if s == "professional":  # panel seams meeting at the knob, a gloss streak at the top left
        yb = hi[len(hi) // 2][1] + 0.6
        for t in {"side": (-0.42, 0.42), "front": (-0.45, 0.45), "three_quarter": (-0.28, 0.6)}[v]:
            x = cx + wx * t
            q = cx + wx * t * 0.75
            m = cy - wy * 0.8
            c.r.poly([[cx + t * 2 - 0.3, cy - wy + 1.4], [cx + t * 2 + 0.3, cy - wy + 1.4], [q + 0.5, m],
                      [x + 0.55, yb], [x - 0.55, yb], [q - 0.5, m]], "$scarf.shade", stroke="none", smooth=False)
        c.r.poly(PB.ell(cx, cy, wx * 0.84, wy * 0.9, 212, 240, 6) + PB.ell(cx, cy, wx * 0.72, wy * 0.8, 238, 214, 6),
                 "$scarf.light", stroke="none", smooth=False)
    c.r.poly(lo + hi[::-1], "$scarf.shade", stroke="none", smooth=False)


def jacket(c: PB.Ctx) -> None:
    """Stand-up collar and knot buttons (a loop bar with a round knot) down the front opening."""
    r, s, v = c.r, c.style, c.view
    x0, x1, top, waist, hem = c.torso
    w, S = x1 - x0, c.P["Sy"]
    rnd, pro = s == "rounded", s == "professional"
    k = max(0.8, c.k)
    bx = {"side": x1 - w * (0.15 if not pro else 0.2), "front": (x0 + x1) / 2,
          "three_quarter": x0 + w * (0.8 if rnd else 0.6)}[v]
    fold = {"rounded": 2.1, "simple": 2.2, "professional": 1.15}[s]
    ya, yz = S + (4 if not pro else 6), hem - INSET[s] - (1.5 if not rnd else 3)
    r.poly([[bx - fold, ya], [bx + fold, ya], [bx + fold, yz], [bx - fold, yz]], "$shirt.shade", stroke="none",
           smooth=False)
    hw = {"rounded": 6.4, "simple": 6.6, "professional": 5.2}[s] * k * ({"side": 0.58 if not pro else 0.72, "three_quarter": 0.75 if rnd else 1.0}.get(v, 1.0))
    hh = {"rounded": 2.4, "simple": 2.4, "professional": 1.3}[s]
    kn = hh * (1.45 if not pro else 1.7)
    if rnd:  # stand-up collar: a band under the chin (the other styles: on the neck, see collar())
        cw, nx = 9.5 * k, {"side": 2.0, "three_quarter": 1.0}.get(v, 0.0)
        r.rrect(nx - cw, S - 13, cw * 2, 9, 2.5, "$shirt.shade", stroke="none")
    n = 3 if not pro else 4
    y0, y1 = S + (hem - S) * (0.2 if not pro else 0.16), S + (hem - S) * 0.8
    for i in range(n):
        y = y0 + (y1 - y0) * i / (n - 1)
        if s == "simple":
            r.poly(PB.chamfer([[bx - hw, y - hh], [bx + hw, y - hh], [bx + hw, y + hh], [bx - hw, y + hh]], 1.0),
                   "$trim", stroke="none", smooth=False)
        else:
            r.capsule((bx - hw + hh, y), (bx + hw - hh, y), hh, hh, "$trim", stroke="none")
            r.ellipse(bx, y, kn, kn, "$trim", stroke="none")


def collar(r, style: str) -> None:
    """The stand-up collar round the lower neck (simple / professional), in every view."""
    neck = next(p for p in r.data["parts"] if p["id"] == "neck")
    S = PB.ADULT[style]["Sy"]
    up = {"simple": 9.0, "professional": 11.5}[style]
    for v in PB.ALL_VIEWS:
        d = neck if v == "side" else neck["swaps"][v]
        x0, _y0, x1, _y1 = bounds(d["shapes"])
        r.on("neck", None if v == "side" else v)
        r.poly([[x0 + 0.2, S - up], [x1 - 0.2, S - up], [x1 - 0.2, S - 1], [x0 + 0.2, S - 1]], "$shirt.shade",
               stroke="none", smooth=False)
    r.draw()


def jacket_over_legs(r) -> None:
    """Rounded draws its legs over the top by default: the hip-length jacket hangs over them, in every view."""
    z = {"leg_upper": 1.0, "leg_lower": 1.1, "foot": 1.2}
    for p in r.data["parts"]:
        if p["id"][:-2] in z and p["id"].endswith("_r"):
            p["z"] = z[p["id"][:-2]]
    for view in r.data["views"].values():
        for pid, spec in view.items():
            if pid[:-2] in z and isinstance(spec, dict) and spec.get("z", 0) > z[pid[:-2]]:
                spec["z"] = z[pid[:-2]] - (0.4 if pid.endswith("_l") else 0)


OUTFIT = PB.Outfit(top="jacket", sleeves="long", bottom="trousers", shoes="shoes", collar=False, details=jacket,
                   headwear=skullcap)


def build(style: str):
    r = PB.build(style, META, preset="adult", outfit=OUTFIT, hair="cropped", colours=COLOURS[style])
    if style == "rounded":  # the jacket hangs over the near leg
        for p in r.data["parts"]:
            if p["id"] in ("leg_upper_r", "leg_lower_r", "foot_r"):
                p["z"] = {"leg_upper_r": 1.0, "leg_lower_r": 1.1, "foot_r": 1.2}[p["id"]]
    if style == "rounded":
        jacket_over_legs(r)
    else:
        collar(r, style)
    r.data["description"] += (" Round slate skullcap with a red knob; green jacket with a stand-up collar and pale "
                              "gold knot buttons.")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                                "night", "I2", "person_with_skullcap"))


if __name__ == "__main__":
    sys.exit(main())
