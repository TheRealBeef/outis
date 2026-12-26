#!/usr/bin/env python3
"""The service dog in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): the dog's SKELETON / PROPS / joints / per-style body drawing
(items/dog.py, rounded body items/_rounded.py) + a working vest drawn per style (vest_<style>) + META.

    python scripts/dev/assets/items/service_dog.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/service_dog.py --style simple --save  # check, and save when the self-check is clear

Golden Labrador-type dog in a red working vest: a saddle blanket over the withers and back (one piece on the chest,
one on the hips, same colour so walking shows no seam), a girth strap behind the forelegs, a light ID patch, a
chest strap across the front view; red collar. Same bones as the dog, so dog clips and verbs retarget.
Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, convex, fillet, even  # noqa: E402

import dog as D  # noqa: E402

META = dict(id="service_dog", name="service dog", emoji="1F415 200D 1F9BA", group="animals_nature",
            subgroup="animal-mammal", tags=["service dog", "assistance dog", "working dog", "dog", "animal", "mammal",
                                            "vest", "labrador"],
            kind="creature", template="quadruped", size_cm={"h": 65, "w": 85, "d": 34}, plan="paw", drawn="side",
            main="fur", tier=2, aliases=["assistance dog", "working dog"])

VEST = {"rounded": {"vest": "#e8443a", "patch": "#fff3dc", "line": "#5a3410"},
        "simple": {"vest": "#e8443a", "patch": "#fff3dc", "collar": "#e8443a"},
        "professional": {"vest": "#c94a3f", "patch": "#f8efdc", "collar": "#c94a3f"}}


def _first(r: Rig, pid: str, drawing: str | None = None):
    p = next(p for p in r.data["parts"] if p["id"] == pid)
    shapes = p["shapes"] if not drawing else p["swaps"][drawing]["shapes"]
    return shapes[0]


def _pts(sh) -> list:
    """A shape's outline as points (poly points, or an ellipse sampled)."""
    if "points" in sh:
        return [list(p) for p in sh["points"]]
    return D.ring(sh["cx"], sh["cy"], sh["rx"], sh["ry"], 32, rot=sh.get("rotate", 0))


def _inside(pts, window, inset=0.0):
    """pts clipped to the window's convex hull, pulled ``inset`` px in towards its centre."""
    win = convex(window)
    if inset:
        cx = sum(p[0] for p in win) / len(win)
        cy = sum(p[1] for p in win) / len(win)
        win = [[x + (cx - x) * inset / max(1.0, abs(cx - x) + abs(cy - y)) * 1.4,
                y + (cy - y) * inset / max(1.0, abs(cx - x) + abs(cy - y)) * 1.4] for x, y in win]
    return [list(p) for p in clip(pts, win)]


def _vest_box(P, f0, f1, depth):
    """A saddle blanket from x = f0 to f1 (x body length), from above the back to depth x body height below it."""
    bl, bh, leg = P["bl"], P["bh"], P["leg"]
    T = -(leg + bh)
    return [[bl * f0, T - 6], [bl * f1, T - 6], [bl * f1, T + bh * depth], [bl * (f0 + f1) / 2, T + bh * (depth + 0.06)],
            [bl * f0, T + bh * depth]]


F1 = 0.21


def _vest_crisp(r: Rig, P, J, style: str) -> None:
    bl, bh, leg = P["bl"], P["bh"], P["leg"]
    T = -(leg + bh)
    smooth = style == "professional"
    hips_win, chest_win = _pts(_first(r, "hips")), _pts(_first(r, "chest"))
    soft_ = (lambda pts: even(fillet(pts, 4), 1.5)) if smooth else (lambda pts: pts)
    back = _inside(soft_(_vest_box(P, -0.2, 0.05, 0.66)), hips_win)
    r.on("hips").poly(back, "$vest", smooth=False, stroke="none")
    front = _inside(soft_(_vest_box(P, -0.3, F1, 0.66)), chest_win)
    r.on("chest").poly(front, "$vest", smooth=False, stroke="none")
    gx = bl * 0.15
    strap = _inside([[gx - 3.5, T + bh * 0.5], [gx + 3.5, T + bh * 0.5], [gx + 3.5, -leg + 4], [gx - 3.5, -leg + 4]],
                    chest_win)
    r.poly(strap, "$vest", stroke="none")
    if style == "professional":
        lo = _inside([[bl * -0.3, T + bh * 0.54], [bl * F1, T + bh * 0.54], [bl * F1, T + bh * 0.8],
                      [bl * -0.3, T + bh * 0.8]], front)
        r.poly(lo, "$vest.shade", stroke="none")
        r.ellipse(bl * 0.02, T + bh * 0.12, bl * 0.09, bh * 0.045, "$vest.light", stroke="none")
    else:
        lo = _inside([[bl * 0.06, T + bh * 0.8], [bl * F1, T + bh * 0.36], [bl * F1, T + bh * 0.8]], front)
        if len(lo) >= 3:
            r.poly(lo, "$vest.shade", stroke="none")
    pw, ph = bl * 0.16, bh * 0.2
    px, py = bl * 0.015, T + bh * 0.3
    patch = [[px - pw / 2, py - ph / 2], [px + pw / 2, py - ph / 2], [px + pw / 2, py + ph / 2],
             [px - pw / 2, py + ph / 2]]
    r.poly(fillet(patch, ph * (0.35 if smooth else 0.15)) if smooth else patch, "$patch", stroke="none")
    fchest = _pts(_first(r, "chest", "front"))
    W = P["cw"] * P.get("fw", D.FRONT_W)
    r.on("chest", "front")
    for s in (-1, 1):
        side = [[s * W * 0.3, T - 4], [s * W * 0.6, T - 4], [s * W * 0.6, T + bh * 0.58], [s * W * 0.3, T + bh * 0.5]]
        side = _inside(even(fillet(side, 3), 2) if smooth else side, fchest)
        r.poly(side, "$vest", stroke="none")
    band = _inside([[-W, T + bh * 0.5], [W, T + bh * 0.5], [W, T + bh * 0.5 + 6], [-W, T + bh * 0.5 + 6]],
                   fchest)
    r.poly(band, "$vest", stroke="none")
    r.draw()


def _vest_rounded(r: Rig) -> None:
    chest = _first(r, "chest")
    hips = _first(r, "hips")
    cw = D.ring(chest["cx"], chest["cy"], chest["rx"] - 0.5, chest["ry"] - 0.5, 40)
    hw = D.ring(hips["cx"], hips["cy"], hips["rx"] - 0.5, hips["ry"] - 0.5, 40)
    top = min(chest["cy"] - chest["ry"], hips["cy"] - hips["ry"]) - 6

    def blanket(x0, x1, low):  # soft corners (the clip keeps them: rounded is never crisp)
        return even(fillet([[x0, top], [x1, top], [x1, low], [(x0 + x1) / 2, low + 3], [x0, low]], 7), 1.5)
    r.on("hips").poly(_inside(blanket(-26, 2, -41), hw), "$vest", stroke="none")
    r.on("chest").poly(_inside(blanket(-40, 22, -41), cw), "$vest", stroke="none")
    r.poly(_inside([[14, -46], [20, -46], [20, -15], [14, -15]], cw), "$vest", stroke="none")
    r.poly(even(fillet([[-6, -60], [8, -60], [8, -51], [-6, -51]], 4), 2), "$patch", smooth=True, stroke="none")
    fr = _first(r, "chest", "front")
    fw = D.ring(fr["cx"], fr["cy"], fr["rx"] - 0.5, fr["ry"] - 0.5, 40)
    X = fr["cx"]
    r.on("chest", "front")
    for s in (-1, 1):
        r.poly(_inside([[X + s * 12, -70], [X + s * 26, -70], [X + s * 26, -40], [X + s * 12, -40]], fw), "$vest",
               stroke="none")
    r.poly(_inside([[X - 26, -40], [X + 26, -40], [X + 26, -33], [X - 26, -33]], fw), "$vest", stroke="none")
    r.draw()


def build_body(style: str) -> Rig:
    """One style: the dog's skeleton and body (its own construction per style) + this style's vest + META."""
    if style == "rounded":
        import _rounded
        r = _rounded.dog("Service dog")
        r.data["colours"].update(VEST["rounded"])
        _vest_rounded(r)
        r.data["asset"] = {}
        r.asset(style="rounded", **{**META, "size_cm": {"h": 65, "w": 95, "d": 40}})
        r.data["description"] = ("Rounded (picture-book) golden service dog in a red working vest with a light ID "
                                 "patch, side view facing right; front view; trots; blinks.")
        return r
    P = D.PROPS[style]
    J = D.joints(P)
    r = Rig("Service dog", "quadruped", line={"colour": "$line", "width": D.LINE_W[style]},
            colours={**D.COLOURS[style], **VEST[style]})
    r.asset(style=style, **META)
    D.DRAW[style](r, J, P)
    _vest_crisp(r, P, J, style)
    r.data["merge_outline"] = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
    r.data["description"] = (f"{style.capitalize()} golden Labrador-type service dog in a red working vest with a "
                             "light ID patch and a girth strap, red collar, side view facing right; front view; "
                             "walks, blinks.")
    return D.front_view(r)


def build(style: str) -> Rig:
    import _faces
    return _faces.add(build_body(style), style)


DRAW = {"rounded": None, "simple": None, "professional": None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "service_dog"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"service_dog-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
