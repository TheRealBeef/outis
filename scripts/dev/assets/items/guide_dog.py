#!/usr/bin/env python3
"""The guide dog in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): the dog's skeleton and per-style bodies (dog.py, _rounded.dog) + a
working harness: girth strap behind the front legs, chest strap with a white reflective band, and a rigid
handle rising up and back from the harness (its own part, so scenes and clips can find it).

    python scripts/dev/assets/items/guide_dog.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/guide_dog.py --style simple --save  # check, and save when the self-check is clear

Yellow Labrador-type dog. Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, convex  # noqa: E402

import dog as D  # noqa: E402

META = dict(id="guide_dog", name="guide dog", emoji="1F9AE", group="animals_nature", subgroup="animal-mammal",
            tags=["guide dog", "assistance dog", "service dog", "dog", "animal", "mammal", "harness", "labrador",
                  "blind", "accessibility"],
            kind="creature", template="quadruped", size_cm={"h": 65, "w": 85, "d": 34}, plan="paw", drawn="side",
            main="fur", tier=2, aliases=["seeing eye dog", "assistance dog"])

COLOURS = {
    "rounded": {"fur": "#f5c24a", "belly": "#fff3dc", "ear": "#d99a3a", "nose": "#2b2118", "eye": "#2b2118",
                "tongue": "#ff8fa3", "harness": "#6d4128", "reflect": "#ffffff", "line": "#5a400f"},
    "simple": {"fur": "#f2c25a", "belly": "#fff3dc", "ear": "#d9a24a", "nose": "#3b2416", "eye": "#2b2118",
               "collar": "#6d4128", "harness": "#6d4128", "reflect": "#ffffff", "line": "#8a6519"},
    "professional": {"fur": "#e2bd7a", "belly": "#f8efdc", "ear": "#c99d5c", "nose": "#4a2e1e", "eye": "#262b33",
                     "collar": "#6b4430", "tag": "#c4cad1", "harness": "#6b4430", "reflect": "#f8f8f8",
                     "line": "#5a4627"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
HANDLE = {"rounded": {"w": 6.5, "grip": (10, 8), "up": 0.42, "back": 0.2},
          "simple": {"w": 5.5, "grip": (9, 7), "up": 0.4, "back": 0.24, "front_up": 0.25},
          "professional": {"w": 4.0, "grip": (8, 5.5), "up": 0.38, "back": 0.24, "front_up": 0.0}}


def inset(pts, d):
    """A convex outline moved d px in towards its centroid (markings kept an outline width inside)."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    out = []
    for x, y in pts:
        n = math.hypot(x - cx, y - cy) or 1.0
        out.append([x - (x - cx) / n * d, y - (y - cy) / n * d])
    return out


def band(a, b, w):
    """A straight strap a -> b, w wide (four corners)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / n * w / 2, dx / n * w / 2
    return [[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny], [b[0] - nx, b[1] - ny], [a[0] - nx, a[1] - ny]]


def handle(r: Rig, style: str, root, top, front_xs, front_y, front_top):
    """The rigid handle: side = one bar root -> top with the grip (crossbar end-on); front = the U behind the head."""
    H = HANDLE[style]
    gw, gh = H["grip"]
    r.part("handle", list(root), parent="chest", z=5)
    if style == "rounded":
        r.capsule(root, top, H["w"] / 2, H["w"] / 2, "$harness")
        r.ellipse(top[0], top[1], gw / 2, gh / 2, "$harness")
    elif style == "simple":
        r.poly(band(root, top, H["w"]), "$harness")
        r.rect(top[0] - gw / 2, top[1] - gh / 2, gw, gh, "$harness", r=0.9)
    else:
        r.poly(band(root, top, H["w"]), "$harness", smooth=False)
        r.rrect(top[0] - gw / 2, top[1] - gh / 2, gw, gh, 2, "$harness")
    r.draw("front")
    w = H["w"]
    for x in front_xs:
        if style == "rounded":
            r.capsule([x, front_y], [x, front_top], w / 2, w / 2, "$harness")
        else:
            r.poly(band([x, front_y], [x, front_top], w), "$harness")
    x0, x1 = min(front_xs), max(front_xs)
    if style == "rounded":
        r.capsule([x0, front_top], [x1, front_top], gh / 2, gh / 2, "$harness")
    else:
        r.rect(x0 - w / 2, front_top - w / 2, x1 - x0 + w, w, "$harness", r=0.7 if style == "simple" else 1.5)
    r.draw()


def strap_shapes(r: Rig, pieces, window, d, reflect_w, smooth, reflect_on=-1):
    """Strap bands clipped inside ``window`` (inset d); band ``reflect_on`` carries a white reflective stripe."""
    win = inset(convex(window), d)
    for i, (a, b, w) in enumerate(pieces):
        pc = clip(band(a, b, w), win)
        if pc:
            r.poly(pc, "$harness", stroke="none", smooth=False)
        if i == reflect_on % len(pieces) and reflect_w:
            pc = clip(band(a, b, reflect_w), win)
            if pc:
                r.poly(pc, "$reflect", stroke="none", smooth=False)


def ellipse_pts(cx, cy, rx, ry, n=24):
    return [[cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)] for i in range(n)]


def build_rounded() -> Rig:
    """Rounded: the rounded dog's blobs (_rounded.dog), a neck pivot, harness straps and the handle."""
    import _rounded
    r = _rounded.dog("Guide dog")
    r.data["colours"] = dict(COLOURS["rounded"])
    r.data["asset"] = {}
    r.asset(style="rounded", **{**META, "size_cm": {"h": 65, "w": 95, "d": 40}})
    neck = next(p for p in r.data["parts"] if p["id"] == "neck")
    neck["joint"], neck["z"] = [22, -56], 4
    chest = ellipse_pts(12, -44, 24, 23)
    r.on("chest")
    strap_shapes(r, [((6, -70), (6, -18), 6.5), ((4, -58), (40, -50), 6.0)], chest, 2.0, 2.4, False)
    fchest = ellipse_pts(6, -44, 22, 21)
    r.on("chest", "front")
    strap_shapes(r, [((-20, -53), (32, -53), 7.0)], fchest, 2.0, 2.6, False)
    r.draw()
    handle(r, "rounded", (6, -62), (-14, -94), (-8, 20), -60, -94)
    r.data["views"]["front"]["handle"] = {"swap": "front", "z": -1}
    r.data["description"] = ("Rounded (picture-book) yellow Labrador guide dog in a brown working harness with a "
                             "rigid handle, side view facing right; front view; trots; blinks.")
    return r


def build_body(style: str) -> Rig:
    if style == "rounded":
        return build_rounded()
    P = D.PROPS[style]
    J = D.joints(P)
    r = Rig("Guide dog", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    D.DRAW[style](r, J, P)
    bl, bh, leg, lw = P["bl"], P["bh"], P["leg"], P["lw"]
    T = -(leg + bh)
    _hips, chest, _bib = D.body_pts(P)
    ax = J["arm_upper_r"][0]
    gx = ax - lw * 0.85 - bl * 0.04
    gw = bl * (0.09 if style == "simple" else 0.065)
    r.on("chest")
    pieces = [((gx, T - 4), (gx, D.belly(P, gx / bl) + 4), gw)]
    strap_shapes(r, pieces, chest, 2.0, bl * (0.044 if style == "simple" else 0.022), False, reflect_on=0)
    fchest, _fbib, _fneck, _fcollar = D.front_body_pts(P, J)
    r.on("chest", "front")
    W = P["cw"] * P.get("fw", D.FRONT_W)
    sy = T + bh * 0.62
    strap_shapes(r, [((-W, sy), (W, sy), bh * 0.2)], fchest, 2.0 if style == "simple" else 1.4, bh * 0.075, False)
    r.draw()
    H = HANDLE[style]
    height = leg + bh
    top = (gx - bl * H["back"], T - height * H["up"])
    handle(r, style, (gx, T + 4), top, (-W * 0.2, W * 0.2), T + 3, D.front_hy(P, J) - P["head"] * H["front_up"])
    r.data["merge_outline"] = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
    r.data["description"] = (f"{style.capitalize()} yellow Labrador guide dog in a brown working harness with a "
                             "rigid handle, side view facing right; front view; walks, blinks.")
    return D.front_view(r, {"handle": -1})


def build(style: str) -> Rig:
    import _faces
    return _faces.add(build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "guide_dog"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or ["rounded", "simple", "professional"]:
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"guide_dog-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
