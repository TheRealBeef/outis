#!/usr/bin/env python3
""""bowl with spoon" (a blue ceramic bowl heaped with rice / porridge, a spoon standing in it) in every style
(rounded, simple, professional) from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, on y 0: the bowl and its foot ring) + food (the heap, behind the rim so the rim cuts
  it) + spoon (behind the heap, pivot where it enters the food; another material sticking out of the silhouette,
  so its own part, no std);
- ``PROPS``: proportions per style (rim half width, wall height, foot, heap height, spoon length / lean / widths);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view.

    python scripts/dev/assets/items/bowl_with_spoon.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/bowl_with_spoon.py --style simple --save

Side view (the bowl's known face). Rounded = one soft squat bowl hull with a fat cream band, a smooth lumpy heap,
a chunky pill-ended handle, one soft shade crescent lower right, no gloss; simple = faceted bowl and heap,
straight tapered handle, straight-chord shades; professional = real-ratio bowl with foot ring, thin band, heap
with a hard shade, gloss streaks on the glaze and the steel.

Default motion: pulse (food). Served cold or warm: no steam emitter. Rig coords: y down, ground at y 0, x 0 under
the bowl centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, soft, spline  # noqa: E402

META = dict(id="bowl_with_spoon", name="bowl with spoon", emoji="1F963", group="food_drink",
            subgroup="food-prepared", kind="food", template="object_rigid", drawn="side", main="bowl", tier=1,
            size_cm={"h": 14, "w": 16},
            tags=["bowl", "spoon", "cereal", "rice", "porridge", "congee", "soup", "breakfast", "meal", "food"],
            aliases=["cereal bowl", "rice bowl", "porridge", "bowl of cereal"])

SKELETON = {"body": (None, 0, "body"), "food": ("body", -1, None), "spoon": ("body", -2, None)}

PROPS = {
    "rounded": {"W": 64, "H": 54, "fh": 8, "fw": 0.42, "heap": 26, "sag": 3, "b0": 0.42, "b1": 0.62, "L": 66,
                "lean": 38, "sx": 0.22, "sy": 6, "wn": 11, "we": 18,
                "lumps": {"xs": (-0.74, -0.52, -0.3, -0.04, 0.22, 0.46, 0.7), "ks": (0.48, 0.82, 0.7, 1.0, 0.8, 0.84, 0.46)}},
    "simple": {"W": 64, "H": 54, "fh": 8, "fw": 0.4, "heap": 22, "sag": 0, "b0": 0.44, "b1": 0.6, "L": 66,
               "lean": 38, "sx": 0.22, "sy": 6, "wn": 9, "we": 15},
    "professional": {"W": 66, "H": 50, "fh": 7, "fw": 0.38, "heap": 20, "sag": 2.5, "b0": 0.5, "b1": 0.6, "L": 70,
                     "lean": 38, "sx": 0.22, "sy": 5, "wn": 5, "we": 10},
}


def entry(P):
    """Where the spoon goes into the heap (its pivot)."""
    return (round(P["W"] * P["sx"], 2), round(-P["H"] - P["heap"] + P["sy"] + 4, 2))


def spoon_axis(P):
    """Unit vector up the handle (y down) and the across normal (lower right +)."""
    a = math.radians(P["lean"])
    d = (math.sin(a), -math.cos(a))
    return d, (-d[1], d[0])


def joints(P):
    return {"body": (0.0, -P["H"] * 0.5), "food": (0.0, float(-P["H"])), "spoon": entry(P)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def bowl_half(P, y):
    """Bowl wall half width at height y (y in [-H, -fh]): a quarter ellipse from the rim to the foot."""
    u = (y + P["H"]) / (P["H"] - P["fh"])
    return P["W"] * math.sqrt(max(0.0, 1 - (0.9 * u) ** 2))


def bowl_profile(P, n=8):
    """[(y, half width)] from the rim down to the foot ring's floor."""
    H, fh, W = P["H"], P["fh"], P["W"]
    prof = [(round(-H + (H - fh) * j / n, 2), round(bowl_half(P, -H + (H - fh) * j / n), 2)) for j in range(n + 1)]
    fw = W * P["fw"]
    return prof + [(-fh, fw), (0.0, fw + 2)]


def bowl_pts(P, n=8, rim_n=10):
    """The bowl's outline: the front rim bowed down by sag across the top, the wall, the foot ring."""
    prof = bowl_profile(P, n)
    right = [(w, y) for y, w in prof]
    left = [(-w, y) for y, w in reversed(prof)]
    H, W, s = P["H"], P["W"], P["sag"]
    rim = [(round(-W + 2 * W * j / rim_n, 2), round(-H + s * math.sin(math.pi * j / rim_n), 2))
           for j in range(1, rim_n)]
    return right + left + rim[:: -1][::-1]


def band_pts(P, inset=1.5, n=8):
    """The cream band round the wall, between b0 and b1, its edges bowed like the rim."""
    H = P["H"]
    ya, yb = -H * P["b1"], -H * P["b0"]
    s = P["sag"] * 0.8

    def edge(y, rev):
        xa = bowl_half(P, y) - inset
        pts = [(round(-xa + 2 * xa * j / n, 2), round(y + s * math.sin(math.pi * j / n), 2)) for j in range(n + 1)]
        return pts[::-1] if rev else pts
    return edge(ya, False) + edge(yb, True)


HEAP = {"xs": (-0.74, -0.45, -0.05, 0.36, 0.7), "ks": (0.5, 0.9, 1.0, 0.84, 0.48)}


def heap_pts(P):
    """The heap's control points: from inside the bowl on the left, over the lumps, back down on the right (the
    side points stay well inside the rim so a curve through them never bulges past the wall)."""
    H, W, hp = P["H"], P["W"], P["heap"]
    lumps = P.get("lumps", HEAP)
    top = [(round(W * x, 2), round(-H - hp * k, 2)) for x, k in zip(lumps["xs"], lumps["ks"])]
    return [(W * 0.72, -H + 10), (W * 0.84, -H + 1)] + top[::-1] + [(-W * 0.84, -H + 1), (-W * 0.72, -H + 10)]


def handle_pts(P, cap_n=8, back=16):
    """The spoon handle: from hidden inside the heap up to the rounded end, widening from neck to end."""
    d, nrm = spoon_axis(P)
    x0, y0 = entry(P)
    start = (x0 - d[0] * back, y0 - d[1] * back)
    L = P["L"]
    wn, we = P["wn"], P["we"]
    end_c = (x0 + d[0] * (L - we / 2), y0 + d[1] * (L - we / 2))
    left = [(start[0] - nrm[0] * wn / 2, start[1] - nrm[1] * wn / 2),
            (x0 + d[0] * L * 0.45 - nrm[0] * wn * 0.55, y0 + d[1] * L * 0.45 - nrm[1] * wn * 0.55),
            (end_c[0] - nrm[0] * we / 2, end_c[1] - nrm[1] * we / 2)]
    cap = []
    for j in range(1, cap_n):
        t = math.pi * j / cap_n
        cx = end_c[0] + d[0] * math.sin(t) * we / 2 - nrm[0] * math.cos(t) * we / 2
        cy = end_c[1] + d[1] * math.sin(t) * we / 2 - nrm[1] * math.cos(t) * we / 2
        cap.append((cx, cy))
    right = [(end_c[0] + nrm[0] * we / 2, end_c[1] + nrm[1] * we / 2),
             (x0 + d[0] * L * 0.45 + nrm[0] * wn * 0.55, y0 + d[1] * L * 0.45 + nrm[1] * wn * 0.55),
             (start[0] + nrm[0] * wn / 2, start[1] + nrm[1] * wn / 2)]
    return [(round(x, 2), round(y, 2)) for x, y in left + cap + right]


def along(P, t, v=0.0):
    """A point t of the way up the handle (0 = entry, 1 = end), v px across (lower right +)."""
    d, nrm = spoon_axis(P)
    x0, y0 = entry(P)
    return (x0 + d[0] * P["L"] * t + nrm[0] * v, y0 + d[1] * P["L"] * t + nrm[1] * v)


def streak(P, t0, t1, v0, v1, w):
    a, b = along(P, t0, v0), along(P, t1, v1)
    _, nrm = spoon_axis(P)
    h = w / 2
    return [(a[0] - nrm[0] * h, a[1] - nrm[1] * h), (b[0] - nrm[0] * h, b[1] - nrm[1] * h),
            (b[0] + nrm[0] * h, b[1] + nrm[1] * h), (a[0] + nrm[0] * h, a[1] + nrm[1] * h)]


def draw_rounded(r, J, P):
    H, W, fh = P["H"], P["W"], P["fh"]
    part(r, J, "body")
    r.poly(soft(bowl_pts(P), 7, 40), "$bowl", smooth=True)
    r.poly(crescent(0, -H, W - 5, H - fh - 5, -5, 95, 15), "$bowl.shade", smooth=True, stroke="none")
    r.poly(soft(band_pts(P, 2.5), 4, 28), "$band", smooth=True, stroke="none")
    part(r, J, "food")
    r.poly(soft(heap_pts(P), 5, 44), "$food", smooth=True)
    part(r, J, "spoon")
    r.poly(soft(handle_pts(P), 3, 30), "$spoon", smooth=True)


def draw_simple(r, J, P):
    H, W = P["H"], P["W"]
    part(r, J, "body")
    bowl = bowl_pts(P, n=4, rim_n=2)
    r.poly(bowl, "$bowl")
    a, b = (-W * 0.35, 4), (W * 1.1, -H * 0.95)
    lit, dark = chord_split(bowl, a, b, least=6)
    if dark:
        r.poly(dark, "$bowl.shade", stroke="none")
    ya, yb = -H * P["b1"], -H * P["b0"]
    bnd = [(-bowl_half(P, ya) + 1.5, ya), (bowl_half(P, ya) - 1.5, ya), (bowl_half(P, yb) - 1.5, yb),
           (-bowl_half(P, yb) + 1.5, yb)]
    lit, dark = chord_split(bnd, a, b, least=4)
    r.poly(lit or bnd, "$band", stroke="none")
    if dark:
        r.poly(dark, "$band.shade", stroke="none")
    part(r, J, "food")
    heap = heap_pts(P)
    r.poly(heap, "$food")
    lit, dark = chord_split(heap, (W * 0.1, -H + 2), (W * 0.62, -H - P["heap"] * 1.1), least=5)
    if dark:
        r.poly(dark, "$food.shade", stroke="none")
    part(r, J, "spoon")
    hp = handle_pts(P, cap_n=3)
    r.poly(hp, "$spoon")
    sh = streak(P, -0.2, 0.92, P["wn"] * 0.25, P["we"] * 0.25, P["wn"] * 0.4)
    r.poly(sh, "$spoon.shade", stroke="none")


def draw_professional(r, J, P):
    H, W, fh = P["H"], P["W"], P["fh"]
    part(r, J, "body")
    r.poly(soft(bowl_pts(P, n=10), 1.5, 60), "$bowl", smooth=True)
    r.poly(band_pts(P, 0.6, 10), "$band")
    r.poly(crescent(0, -H, W - 3, H - fh - 3, 0, 85, 9), "$bowl.shade", smooth=True, stroke="none")
    r.poly(crescent(0, -H, W - 5, H - fh - 5, 146, 176, 4), "$bowl.light", smooth=True, stroke="none")
    part(r, J, "food")
    heap = heap_pts(P)
    r.poly(spline(heap, 6), "$food")
    hp = P["heap"]
    r.poly(crescent(0, -H + 2, W * 0.76, hp * 0.86, -58, 0, 9), "$food.shade", smooth=True, stroke="none")
    part(r, J, "spoon")
    r.poly(soft(handle_pts(P, cap_n=10), 1, 40), "$spoon", smooth=True)
    r.poly(soft(streak(P, -0.1, 0.9, P["wn"] * 0.22, P["we"] * 0.22, P["wn"] * 0.36), 1, 16), "$spoon.shade",
           smooth=True, stroke="none")
    r.poly(soft(streak(P, 0.3, 0.8, -P["wn"] * 0.2, -P["we"] * 0.22, 1.6), 0.6, 12), "#ffffff", smooth=True,
           stroke="none")


COLOURS = {
    "rounded": {"bowl": "#3d8bff", "band": "#fff3dc", "food": "#fffdf6", "spoon": "#b8c4d2", "line": "#143468"},
    "simple": {"bowl": "#3d8bff", "band": "#fff3dc", "food": "#fffdf6", "spoon": "#b8c4d2", "line": "#1c4689"},
    "professional": {"bowl": "#3a7cc4", "band": "#f8efdc", "food": "#fbf8f1", "spoon": "#c4cad1",
                     "line": "#17324e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft squat blue bowl with a fat cream band and a chunky spoon handle",
        "simple": "a faceted blue bowl and heap with a straight spoon handle and straight-chord shades",
        "professional": "a real-ratio blue glazed bowl on a foot ring with a slim steel spoon and gloss streaks"}


def build(style: str) -> Rig:
    """One style of the bowl with spoon: the shared skeleton and metadata, that style's drawing and view."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bowl with spoon", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.data["description"] = (f"{style.capitalize()} bowl heaped with rice / porridge, a spoon standing in it, side "
                             f"view: {LOOK[style]}; pulses (food).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "bowl_with_spoon"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bowl_with_spoon-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
