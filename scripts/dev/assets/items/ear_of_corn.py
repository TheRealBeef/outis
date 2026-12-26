#!/usr/bin/env python3
""""ear of corn" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the yellow cob; pivot at the stalk end) + stalk (own part: another material sticking
  out at the base) + prop (the near husk, sways from the base) with husk_up (front upper husk) and husk_far
  (far husk behind the cob, shade tone) hanging off it; the same in every style;
- ``PROPS``: per style the cob's length / thickness, tip roundness, husk length / flare and kernel grid;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/ear_of_corn.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/ear_of_corn.py --style simple --save

Long thin thing: leans about 40 deg like the emoji, stalk end down at the lower left, the cob's tip up at the right;
green husk leaves wrap the lower half and peel open. Rounded = one chunky soft cob hull with staggered round
kernel dots, fat bean husks; simple = a cut-card cob (straight sides, chamfered tip) with square kernel cells and a
straight-chord shade, kite husks; professional = slim real-ratio cob, kernel grid creases, shade underside +
gloss streak, long pointed husks.

Local coords: u along the cob from the stalk end (0) to the tip (L), v across it (+ = the lower-right side);
turned to ANGLE and shifted so the lowest point stands on y 0 and the box centre sits over x 0.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="ear_of_corn", name="ear of corn", emoji="1F33D", group="food_drink", subgroup="food-vegetable",
            tags=["corn", "maize", "ear of corn", "corn on the cob", "vegetable", "food", "harvest", "yellow"],
            kind="food", template="object_rigid", drawn="side", main="corn", tier=1)

SKELETON = {"body": (None, 0), "stalk": ("body", -2), "prop": ("body", 2), "husk_up": ("prop", 1),
            "husk_far": ("prop", -3)}

ANGLE = 40.0
COB_CM = 19.0

PROPS = {
    "rounded": {"L": 128, "T": 58, "base": 0.78, "tip": 0.55, "S": 16, "sw": 0.36, "H": 0.66, "flare": 0.42,
                "kr": 6, "kc": 3},
    "simple": {"L": 140, "T": 50, "base": 0.8, "tip": 0.4, "S": 16, "sw": 0.32, "H": 0.64, "flare": 0.4,
               "kr": 6, "kc": 3},
    "professional": {"L": 150, "T": 40, "base": 0.82, "tip": 0.45, "S": 14, "sw": 0.3, "H": 0.68, "flare": 0.42,
                     "kr": 9, "kc": 4},
}

COLOURS = {
    "rounded": {"corn": "#ffd23f", "husk": "#5cc46a", "stalk": "#b9c86a", "line": "#5a4210"},
    "simple": {"corn": "#ffd23f", "husk": "#5cc46a", "stalk": "#b9c86a", "line": "#94700e"},
    "professional": {"corn": "#e2b843", "husk": "#4e9a58", "stalk": "#aab468", "line": "#5a4818"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE, then shifted by off."""

    def __init__(self, off=(0.0, 0.0)):
        a = math.radians(ANGLE)
        self.c, self.s, self.off = math.cos(a), math.sin(a), off

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s + self.off[0], 2), round(-u * self.s + v * self.c + self.off[1], 2)]
                for u, v in pts]


def half(P, u):
    """Half-width of the cob at u: from the blunt stalk end, widest at a third, slowly narrowing, a round tip."""
    L, T = P["L"], P["T"]
    cu = L - P["tip"] * T * 0.5
    if u <= cu:
        t = max(u, 0.0) / cu
        body = 1.0 - 0.28 * max(0.0, t - 0.3) ** 1.6 / 0.7 ** 1.6
        rise = P["base"] + (1 - P["base"]) * min(1.0, t / 0.3) ** 0.6
        return T / 2 * min(body, rise)
    k = min(1.0, (u - cu) / (L - cu))
    return T / 2 * 0.72 * math.sqrt(max(0.0, 1 - k * k))


def cob_pts(P, n=26):
    """Cob outline (local), clockwise: the upper side from the stalk end to the tip, round the cap, back below."""
    L, T = P["L"], P["T"]
    cu = L - P["tip"] * T * 0.5
    us = [cu * i / n for i in range(n + 1)]
    cap = [cu + (L - cu) * math.sin(math.pi / 2 * j / 8) for j in range(1, 9)]
    upper = [(u, -half(P, u)) for u in us + cap]
    lower = [(u, half(P, u)) for u in reversed(us + cap[:-1])]
    return upper + lower


def kernels(P, u0=0.36, u1=0.93, stagger=False):
    """Kernel grid cells (u, v, du, dv) on the visible cob face (rows along the cob; staggered = brick bond)."""
    L, rows, cols = P["L"], P["kr"], P["kc"]
    du = (u1 - u0) * L / rows
    out = []
    for i in range(rows):
        u = (u0 * L) + du * (i + 0.5)
        hw = half(P, u)
        dv = 2 * hw * 0.8 / cols
        shift = 0.5 if stagger and i % 2 else 0.0
        for j in range(cols + (1 if shift else 0)):
            v = -hw * 0.8 + dv * (j + 0.5 - shift)
            if abs(v) > hw * 0.82 - dv * 0.25:
                continue
            out.append((u, v, du, dv))
    return out


def husk(P, side, near=True):
    """Husk leaf outline (local): from the stalk end along one side of the cob, flaring off it at the tip.

    side +1 = the lower-right side (v +), -1 = the upper-left side; near husks wrap over the cob's face."""
    L, T = P["L"], P["T"]
    H, fl = P["H"] * L, P["flare"] * T
    wrap = 0.55 if near else 0.0
    s = side
    hw = lambda u: half(P, u)  # noqa: E731
    outer = [(-5, s * hw(0) * 1.08), (H * 0.25, s * (hw(H * 0.25) + 2)), (H * 0.55, s * (hw(H * 0.55) + fl * 0.3)),
             (H * 0.85, s * (hw(H * 0.85) + fl * 0.8)), (H, s * (hw(H) + fl * 1.25))]
    inner = [(H * 0.82, s * (hw(H * 0.82) + fl * 0.15)), (H * 0.6, s * hw(H * 0.6) * (1 - wrap * 0.9)),
             (H * 0.32, s * hw(H * 0.32) * (1 - wrap * 1.5)), (-2, s * hw(0) * (1 - wrap * 1.7))]
    return outer + inner


def part(r, F, pid, at):
    parent, z = SKELETON[pid]
    return r.part(pid, F([at])[0], parent=parent, std=pid if pid in ("body", "prop") else None, z=z)


def stalk_pts(P):
    S, w = P["S"], P["T"] * P["sw"]
    return [(-S, -w * 0.5), (6, -w * 0.62), (6, w * 0.62), (-S, w * 0.5)]


def draw_rounded(r, P, F):
    L = P["L"]
    part(r, F, "body", (0, 0))
    r.poly(F(cob_pts(P)), "$corn", smooth=True)
    for u, v, du, dv in kernels(P, stagger=True):
        cx, cy = F([(u, v)])[0]
        r.ellipse(cx, cy, du * 0.34, dv * 0.3, "$corn.shade", rotate=-ANGLE, stroke="none")
    part(r, F, "stalk", (0, 0))
    S, w = P["S"], P["T"] * P["sw"]
    a, b = F([(-S + w / 2, 0), (8, 0)])
    r.capsule(a, b, w / 2, fill="$stalk")
    part(r, F, "prop", (2, 0))
    r.poly(F(husk(P, 1)), "$husk", smooth=True)
    part(r, F, "husk_up", (2, 0))
    r.poly(F(husk(P, -1)), "$husk", smooth=True)
    part(r, F, "husk_far", (2, 0))
    far = [(u * 0.92, v * 1.08) for u, v in husk(P, -1, near=False)]
    r.poly(F(far), "$husk.shade", smooth=True)


def draw_simple(r, P, F):
    L, T = P["L"], P["T"]
    cu = L - P["tip"] * T * 0.5
    us = [0, L * 0.3, L * 0.62, cu]
    k = T * 0.16
    face = ([(u, -half(P, u)) for u in us] + [(L - k * 0.4, -T * 0.2), (L, 0), (L - k * 0.4, T * 0.2)]
            + [(u, half(P, u)) for u in reversed(us)])
    part(r, F, "body", (0, 0))
    r.poly(F(face), "$corn")
    lit, dark = chord_split(face, (0, T * 0.12), (L, T * 0.02), least=3)
    if dark:
        r.poly(F(dark), "$corn.shade", stroke="none")
    for u, v, du, dv in kernels(P):
        if v > half(P, u) * 0.05:
            continue
        hu, hv = du * 0.32, dv * 0.3
        r.poly(F([(u - hu, v - hv), (u + hu, v - hv), (u + hu, v + hv), (u - hu, v + hv)]), "$corn.shade",
               stroke="none")
    part(r, F, "stalk", (0, 0))
    r.poly(F(stalk_pts(P)), "$stalk")
    part(r, F, "prop", (2, 0))
    h = husk(P, 1)
    r.poly(F([h[0], h[2], h[4], h[6], h[8]]), "$husk")
    part(r, F, "husk_up", (2, 0))
    h = husk(P, -1)
    r.poly(F([h[0], h[2], h[4], h[6], h[8]]), "$husk")
    part(r, F, "husk_far", (2, 0))
    h = [(u * 0.92, v * 1.08) for u, v in husk(P, -1, near=False)]
    r.poly(F([h[0], h[2], h[4], h[5], h[8]]), "$husk.shade")


def draw_professional(r, P, F):
    L = P["L"]
    part(r, F, "body", (0, 0))
    r.poly(F(cob_pts(P, n=32)), "$corn", smooth=True)
    us = [L * f for f in (0.3, 0.45, 0.6, 0.75, 0.88, 0.95)]
    r.poly(F([(u, half(P, u) * 0.35) for u in us] + [(u, half(P, u) - 0.6) for u in reversed(us)]),
           "$corn.shade", smooth=True, stroke="none")
    for u, v, du, dv in kernels(P, 0.34, 0.95):
        hu, hv = du * 0.4, dv * 0.38
        if v > half(P, u) * 0.3:
            continue
        r.poly(F([(u - hu, v - hv), (u + hu, v - hv), (u + hu, v + hv), (u - hu, v + hv)]), "$corn.light",
               stroke="none")
    us2 = [L * f for f in (0.45, 0.6, 0.75, 0.86)]
    r.poly(F([(us2[0], -half(P, us2[0]) * 0.62), (us2[-1], -half(P, us2[-1]) * 0.66),
              (us2[-1], -half(P, us2[-1]) * 0.5), (us2[0], -half(P, us2[0]) * 0.5)]), "#ffffff", smooth=True,
           stroke="none")
    part(r, F, "stalk", (0, 0))
    r.poly(F(stalk_pts(P)), "$stalk")
    S, w = P["S"], P["T"] * P["sw"]
    r.poly(F([(-S, -w * 0.5), (-S + 3, -w * 0.52), (-S + 3, w * 0.52), (-S, w * 0.5)]), "$stalk.shade",
           stroke="none")
    part(r, F, "prop", (2, 0))
    h = husk(P, 1)
    r.poly(F(h), "$husk", smooth=True)
    r.poly(F([(P["H"] * L * 0.15, half(P, 10) * 0.6), (P["H"] * L * 0.9, half(P, P["H"] * L * 0.9) + 6),
              (P["H"] * L * 0.9, half(P, P["H"] * L * 0.9) + 8), (P["H"] * L * 0.15, half(P, 10) * 0.6 + 2)]),
           "$husk.shade", stroke="none")
    part(r, F, "husk_up", (2, 0))
    r.poly(F(husk(P, -1)), "$husk", smooth=True)
    part(r, F, "husk_far", (2, 0))
    far = [(u * 0.92, v * 1.08) for u, v in husk(P, -1, near=False)]
    r.poly(F(far), "$husk.shade", smooth=True)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def _make(style, off):
    P = PROPS[style]
    r = Rig("Ear of corn", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P, Frame(off))
    return r


def _bounds(style):
    probe = _make(style, (0.0, 0.0))
    probe.asset(style=style, size_cm={"h": 20}, **META)
    from src.gallery.visuals import rigs as RG
    return RG.bounds(RG.validate_rig(probe.data)[0])


def build(style: str) -> Rig:
    x0, y0, x1, y1 = _bounds(style)
    r = _make(style, (-(x0 + x1) / 2, -y1))
    sx0, sy0, sx1, sy1 = _bounds("simple")
    k = COB_CM / PROPS["simple"]["L"]
    meta = dict(META)
    meta["size_cm"] = {"h": round((sy1 - sy0) * k, 1), "w": round((sx1 - sx0) * k, 1), "d": 5.0}
    r.asset(style=style, **meta)
    look = {"rounded": "chunky soft toy", "simple": "crisp cut-card", "professional": "clean real-ratio"}
    r.data["description"] = (f"{style.capitalize()} {look[style]} ear of corn leaning like the emoji, stalk end down "
                             "at the lower left, tip up at the right: yellow kernel cob, green husks peeling open "
                             "(sway).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "ear_of_corn"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ear_of_corn-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
