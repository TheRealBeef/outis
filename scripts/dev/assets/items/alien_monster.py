#!/usr/bin/env python3
"""Alien monster in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets): a friendly arcade-game monster, seen face-on.

- ``SKELETON``: body (root: the low block the legs hang from, mostly behind the hull) + head (the wide hull with its
  spots: it carries the face, antennae and arms, so they stay on it when it tilts) + antenna_r / antenna_l (pivots at
  their roots) + arm_r (viewer's left) / arm_l (pivots at the sides, two-pronged claws) + four legs leg_1 ... leg_4
  (viewer's left to right, their tops behind the body)
  + eye_r (both eyes; the face kit derives blink / expressions) + mouth;
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states + variants + face drawings (``_faces.add``).

    python scripts/dev/assets/items/alien_monster.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/alien_monster.py --style simple --save

States plain / step_left / step_right (played in turn: the arcade march, two legs up at a time) / arms_up. Colour
variants purple (as drawn), green, blue. Rig coords: y down, ground at y 0, x 0 under the centre; light top left.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, bounds, fillet, in_px, shade_split  # noqa: E402

META = dict(id="alien_monster", name="alien monster", emoji="1F47E", group="smileys_emotion",
            subgroup="face-costume", kind="character", template="object_rigid", drawn="front", main="skin", tier=3,
            tags=["alien monster", "alien", "monster", "space invader", "arcade", "video game", "retro", "creature",
                  "ufo", "pixel"],
            aliases=["space monster", "arcade alien", "game monster", "invader"])
H_CM = 90.0

SKELETON = {"leg_1": ("body", -2, None), "leg_2": ("body", -3, None), "leg_3": ("body", -3, None),
            "leg_4": ("body", -2, None), "arm_r": ("head", -1, None), "arm_l": ("head", -1, None),
            "antenna_r": ("head", -1, None), "antenna_l": ("head", -1, None), "body": (None, 0, "body"),
            "head": ("body", 1, None), "eye_r": ("head", 5, None), "mouth": ("head", 6, None)}

# legs: centre x of the inner / outer pair; leg: half width; arm: shoulder x, y; ant: root x, y; eye: x, y
PROPS = {
    "rounded": {"legs": (18.5, 55), "leg": 8, "arm": (60, -66), "ant": (24, -112), "eye": (24, -75), "mouth": -50},
    "simple": {"legs": (17, 50), "leg": 9, "arm": (62, -66), "ant": (19, -114), "eye": (24, -75), "mouth": -50},
    "professional": {"legs": (16, 47), "leg": 7.5, "arm": (60, -68), "ant": (22, -116), "eye": (23, -81),
                     "mouth": -54},
}


def joints(P):
    (a, b), (sx, sy), (tx, ty) = P["legs"], P["arm"], P["ant"]
    return {"body": (0.0, -30.0), "head": (0.0, -44.0), "leg_1": (-b, -34.0), "leg_2": (-a, -34.0),
            "leg_3": (a, -34.0), "leg_4": (b, -34.0), "arm_r": (-sx, sy), "arm_l": (sx, sy),
            "antenna_r": (-tx, ty), "antenna_l": (tx, ty), "eye_r": (0.0, P["eye"][1]), "mouth": (0.0, P["mouth"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(pts):
    """The right half of an outline (top to bottom) closed with its mirror."""
    return [list(p) for p in pts] + [[-x, y] for x, y in reversed(pts)]


def flip(pts, s):
    return [[s * x, y] for x, y in pts]


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def side_parts(J):
    """(part id, side) of the paired parts: -1 = viewer's left."""
    return [("arm_r", -1), ("arm_l", 1)], [("antenna_r", -1), ("antenna_l", 1)]


def draw_rounded(r, J, P):
    arms, ants = side_parts(J)
    part(r, J, "body")
    r.ellipse(0, -48, 63, 23, "$skin")
    part(r, J, "head")
    r.ellipse(0, -76, 63, 45, "$skin")
    r.ellipse(0, -54, 66, 24, "$skin")
    for x, y, k in ((-44, -44, 5.5), (0, -35, 5.5), (44, -44, 5.5)):
        r.ellipse(x, y, k * 1.2, k, "$spot", stroke="none")
    for i, x in enumerate((-P["legs"][1], -P["legs"][0], P["legs"][0], P["legs"][1])):
        part(r, J, f"leg_{i + 1}")
        w = P["leg"]
        r.capsule([x, -40], [x, -w - 0.5], w, fill="$skin")
        r.ellipse(x, -7.5, w + 1, 7.5, "$skin")
    for pid, s in arms:
        part(r, J, pid)
        x, y = J[pid]
        r.capsule([x - s * 6, y], [x + s * 22, y + 20], 9, fill="$skin")
        r.capsule([x + s * 22, y + 20], [x + s * 35, y + 14], 6.5, fill="$skin")
        r.capsule([x + s * 22, y + 20], [x + s * 20, y + 36], 6.5, fill="$skin")
    for pid, s in ants:
        part(r, J, pid)
        x, y = J[pid]
        r.capsule([x, y + 6], [x + s * 9, y - 17], 5.5, fill="$skin")
        r.circle(x + s * 11, y - 23, 10, "$tip")
    ex, ey = P["eye"]
    part(r, J, "eye_r")
    for s in (-1, 1):
        r.ellipse(s * ex, ey, 14.5, 16, "$patch", stroke="none")
    for s in (-1, 1):
        r.ellipse(s * ex, ey + 1, 7.5, 9.5, "$eye", stroke="none")
        r.circle(s * ex + 2.5, ey - 3, 2.8, "#ffffff", stroke="none")
    r.draw("closed")
    for s in (-1, 1):
        r.ellipse(s * ex, ey, 14.5, 16, "$patch", stroke="none")
    for s in (-1, 1):
        r.line([[s * ex - 8, ey], [s * ex, ey + 5], [s * ex + 8, ey]], "$eye", 3.4)
    r.draw()
    part(r, J, "mouth")
    my = P["mouth"]
    r.line([[-14, my - 2], [-7, my + 1.5], [0, my + 2.5], [7, my + 1.5], [14, my - 2]], "$line", 3.6)


def draw_simple(r, J, P):
    arms, ants = side_parts(J)
    part(r, J, "body")
    r.poly(fillet(rect(-60, -84, 60, -28), 2.5), "$skin")
    # one straight chord over the lower right, cut on the plain blocks the hull is made of
    a, b = (14, -24), (70, -84)
    _lit, dark = shade_split(rect(-60, -66, 59.7, -28), a, b, least=4)
    r.poly([list(p) for p in dark], "$skin.shade", stroke="none")
    part(r, J, "head")
    r.poly(fillet(mirror([[30, -118], [30, -106], [48, -106], [48, -92], [66, -92], [66, -44]]), 2.5), "$skin")
    _lit, dark = shade_split(rect(-66, -91, 65.7, -44.3), a, b, least=4)
    r.poly([list(p) for p in dark], "$skin.shade", stroke="none")
    for x, y in ((-54, -62), (-54, -50), (34, -54)):
        r.poly(rect(x, y, x + 12, y + 8), "$spot", stroke="none")
    for i, (x, s) in enumerate(((-P["legs"][1], -1), (-P["legs"][0], -1), (P["legs"][0], 1), (P["legs"][1], 1))):
        part(r, J, f"leg_{i + 1}")
        w = P["leg"]
        r.poly(fillet([[x - w, -40], [x + w, -40], [x + w, 0], [x - w, 0]], 1.8), "$skin")
    for pid, s in arms:
        part(r, J, pid)
        x, y = J[pid]
        r.poly(fillet([[x + s * dx, y + dy] for dx, dy in
                       ((-6, -9), (20, -9), (20, 9), (38, 9), (38, 21), (28, 21), (28, 33), (10, 33), (10, 9),
                        (-6, 9))], 1.8), "$skin")
    for pid, s in ants:
        part(r, J, pid)
        x, y = J[pid]
        r.poly(rect(min(x - 5, x + 5), y - 16, x + 5, y + 8), "$skin")
        r.poly(fillet(flip(rect(P["ant"][0] - 1, y - 31, P["ant"][0] + 17, y - 14), s), 1.8), "$tip")
    ex, ey = P["eye"]
    part(r, J, "eye_r")
    for s in (-1, 1):
        r.poly(fillet(rect(s * ex - 14, ey - 15, s * ex + 14, ey + 15), 2), "$patch", stroke="none")
    for s in (-1, 1):
        r.ellipse(s * ex, ey + 1, 6.8, 8.6, "$eye", stroke="none")
    r.draw("closed")
    for s in (-1, 1):
        r.poly(fillet(rect(s * ex - 14, ey - 15, s * ex + 14, ey + 15), 2), "$patch", stroke="none")
    for s in (-1, 1):
        r.line([[s * ex - 8, ey], [s * ex, ey + 4.5], [s * ex + 8, ey]], "$eye", 3, smooth=False)
    r.draw()
    part(r, J, "mouth")
    my = P["mouth"]
    r.line([[-14, my - 2.5], [-7, my + 2], [7, my + 2], [14, my - 2.5]], "$line", 3.2, smooth=False)


def draw_professional(r, J, P):
    arms, ants = side_parts(J)
    part(r, J, "body")
    r.poly(fillet(mirror([[55, -84], [55, -38], [46, -38], [46, -30]]), 1.6), "$skin")
    r.poly([[36, -61], [54, -61], [54, -39], [45, -39], [45, -31], [-45, -31], [-45, -38], [36, -38]],
           "$skin.shade", stroke="none")
    part(r, J, "head")
    r.poly(fillet(mirror([[26, -122], [26, -114], [40, -114], [40, -105], [52, -105], [52, -94], [62, -94],
                          [62, -48]]), 1.6), "$skin")
    # the shaded underside and right flank follow the steps
    r.poly([[52, -94], [61, -94], [61, -49], [36, -49], [36, -53], [46, -53], [46, -60], [52, -60]],
           "$skin.shade", stroke="none")
    r.poly(fillet([[-56, -88], [-46, -88], [-46, -99], [-41, -99], [-41, -84], [-52, -84], [-52, -70],
                   [-56, -70]], 1), "$skin.light", stroke="none")
    for x, y in ((-46, -64), (-36, -57), (30, -57)):
        r.poly(rect(x, y, x + 7, y + 5), "$spot", stroke="none")
    for i, (x, s) in enumerate(((-P["legs"][1], -1), (-P["legs"][0], -1), (P["legs"][0], 1), (P["legs"][1], 1))):
        part(r, J, f"leg_{i + 1}")
        w = P["leg"]
        toe = s * 7
        pts = [[x - w, -42], [x + w, -42], [x + w, -9], [x + w, 0], [x - w, 0], [x - w, -9]]
        if s > 0:
            pts[2:4] = [[x + w, -9], [x + w + toe, -9], [x + w + toe, 0]]
        else:
            pts[4:6] = [[x - w + toe, 0], [x - w + toe, -9], [x - w, -9]]
        r.poly(fillet(pts, 1.4), "$skin")
        r.poly(rect(x + w - 4.5, -30, x + w - 1, -9), "$skin.shade", stroke="none")
    for pid, s in arms:
        part(r, J, pid)
        x, y = J[pid]
        r.poly(fillet([[x + s * dx, y + dy] for dx, dy in
                       ((-6, -7), (15, -7), (15, 3), (25, 3), (25, 14), (38, 14), (38, 21), (25, 21), (25, 28),
                        (31, 28), (31, 35), (17, 35), (17, 14), (12, 14), (12, 7), (-6, 7))], 1.2), "$skin")
    for pid, s in ants:
        part(r, J, pid)
        x, y = J[pid]
        r.poly(fillet([[x + s * dx, y + dy] for dx, dy in
                       ((-4, 6), (-4, -12), (4, -12), (4, -22), (12, -22), (12, -6), (4, -6), (4, 6))], 1),
               "$skin")
        r.poly(fillet(flip(rect(P["ant"][0] + 2, y - 34, P["ant"][0] + 16, y - 21), s), 1.4), "$tip")
    ex, ey = P["eye"]
    part(r, J, "eye_r")
    for s in (-1, 1):
        r.poly(fillet(rect(s * ex - 11.5, ey - 12, s * ex + 11.5, ey + 12), 1.6), "$patch", stroke="none")
    for s in (-1, 1):
        r.ellipse(s * ex, ey + 1, 4.8, 6.4, "$eye", stroke="none")
        r.circle(s * ex + 1.7, ey - 1.8, 1.8, "#ffffff", stroke="none")
    r.draw("closed")
    for s in (-1, 1):
        r.poly(fillet(rect(s * ex - 11.5, ey - 12, s * ex + 11.5, ey + 12), 1.6), "$patch", stroke="none")
    for s in (-1, 1):
        r.line([[s * ex - 6, ey], [s * ex, ey + 3.5], [s * ex + 6, ey]], "$eye", 2)
    r.draw()
    part(r, J, "mouth")
    my = P["mouth"]
    r.line([[-14, my - 2], [-7, my + 1.5], [0, my + 2.4], [7, my + 1.5], [14, my - 2]], "$line", 2.2)


COLOURS = {
    "rounded": {"skin": "#9b5cff", "patch": "#fff3dc", "spot": "#c7a3ff", "tip": "#ff8fa3", "eye": "#2b2118",
                "line": "#3e1a72"},
    "simple": {"skin": "#9b6bff", "patch": "#fff3dc", "spot": "#c9b0ff", "tip": "#ff8fa3", "eye": "#2b2118",
               "line": "#46248c"},
    "professional": {"skin": "#7b5ea8", "patch": "#f8efdc", "spot": "#a48bc9", "tip": "#d9728a", "eye": "#262b33",
                     "line": "#3c2a5a"},
}
VARIANTS = {
    "rounded": {"green": ("#5cc46a", "#a6e3ae", "#1c4a25"), "blue": ("#3d8bff", "#9cc5ff", "#143468")},
    "simple": {"green": ("#5cc46a", "#a6e3ae", "#276a33"), "blue": ("#3d8bff", "#9cc5ff", "#1c4a96")},
    "professional": {"green": ("#4e9a58", "#8cc394", "#1f4426"), "blue": ("#3a7cc4", "#82aedd", "#1b3a5e")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft squeezy blob with pill arms and legs",
        "simple": "bold cut-card blocks in big steps with one straight-chord shade",
        "professional": "tidy small pixel steps with a shaded flank and a light streak"}


def _body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Alien monster", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm={"h": H_CM, "w": 110.0}, **META)
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.data["asset"]["size_cm"] = {"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0), 1)}
    rest = {f"leg_{i}": {"y": 0} for i in (1, 2, 3, 4)}
    rest.update({"arm_r": 0, "arm_l": 0, "antenna_r": 0, "antenna_l": 0})
    up = {"y": in_px(-10)}
    r.state("plain", rest)
    r.state("step_left", {**rest, "leg_1": up, "leg_3": up, "arm_r": 50, "arm_l": 0, "antenna_r": -10,
                          "antenna_l": -10})
    r.state("step_right", {**rest, "leg_2": up, "leg_4": up, "arm_r": 0, "arm_l": -50, "antenna_r": 10,
                           "antenna_l": 10})
    r.state("arms_up", {**rest, "arm_r": 100, "arm_l": -100, "antenna_r": -8, "antenna_l": 8})
    c = COLOURS[style]
    r.variant("colour", "purple", colours={k: c[k] for k in ("skin", "spot", "line")})
    for name, (skin, spot, line) in VARIANTS[style].items():
        r.variant("colour", name, colours={"skin": skin, "spot": spot, "line": line})
    return r


def low_brows(r) -> None:
    """The kit's brows narrower and flatter: there is little room between the eyes and the top of the hull."""
    brow = next(p for p in r.data["parts"] if p["id"] == "brow_r")
    for name, d in (brow.get("swaps") or {}).items():
        for sh in d.get("shapes") or []:
            xs, ys = [x for x, _y in sh["points"]], [y for _x, y in sh["points"]]
            mid, low = (min(xs) + max(xs)) / 2, max(ys)
            drop = 1.5 if name.startswith("raised") else 0
            sh["points"] = [[round(mid + (x - mid) * 0.72, 2), round(low + drop + (y - low) * 0.5, 2)]
                            for x, y in sh["points"]]
            sh["width"] = round(sh["width"] * 0.8, 2)


def build(style: str) -> Rig:
    """One style of the alien monster: the shared skeleton and metadata, that style's drawing, view, states, face."""
    import _faces
    r = _faces.add(_body(style), style)
    low_brows(r)
    r.view("front", {})  # after the face kit: _faces.add would give the drawn view's own mouth a "front" swap
    r.data["description"] = (
        f"{style.capitalize()} friendly arcade-game alien monster face-on: one wide purple body with stepped sides, "
        "two antennae with pink tips, big cream eye patches with dark eyes, a small smile, pale spots, two-pronged "
        "claw arms at the sides and four short legs. Arms arm_r (viewer's left) / arm_l turn at the sides, the "
        "antennae at their roots. States plain, step_left / step_right (play them in turn while it moves: the arcade "
        "march) and arms_up; colour variants purple (as drawn), green, blue; default motion sway. Its own face parts "
        f"(eye_r, brow_r, mouth) blink, smile and talk. {LOOK[style].capitalize()}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                  "alien_monster"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"alien_monster-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
