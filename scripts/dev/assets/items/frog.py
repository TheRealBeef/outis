#!/usr/bin/env python3
"""The frog in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/hamster.py. The frog keeps the quadruped template's bones with the hopping plan (rabbit / kangaroo
hops), so hop / walk clips retarget. Only the skeleton (part ids, parents, z), joint names and metadata are
shared; every style builds its own bodies.

    python scripts/dev/assets/items/frog.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/frog.py --style simple --save  # check, and save when the self-check is clear

Sitting green frog: a body sloping down from the raised head to a low rump, a broad flat head with a wide mouth,
big eye bulges on top, short straight forelegs, folded hind legs (a big thigh, the shin tucked back, a long flat
webbed foot reaching forward). No tail and no ears: tail_1 and ear_l are empty standard joints, ear_r is the
tympanum disc behind the eye. Front view: the wide head over a squat barrel, the eye bulges either side on top,
a cream throat and belly, forelegs apart, the folded hind legs splayed out wide.
Colour variants recolour the whole coat (green = as drawn, brown).
Rig coords face right, y down, ground at y 0, x 0 under the body; _r = near side (z > 0), _l = far side.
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

META = dict(id="frog", name="frog", emoji="1F438", group="animals_nature", subgroup="animal-amphibian",
            tags=["frog", "animal", "amphibian", "toad", "pond"], kind="creature", template="quadruped",
            plan="hopping", drawn="side", main="fur", tier=1)

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "neck": ("chest", 4), "head": ("neck", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 8), "tail_1": ("hips", -4),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -22), "leg_lower_l": ("leg_upper_l", -23), "foot_l": ("leg_lower_l", -24),
    "arm_upper_r": ("chest", 20), "arm_lower_r": ("arm_upper_r", 21), "hand_r": ("arm_lower_r", 22),
    "leg_upper_r": ("hips", 18), "leg_lower_r": ("leg_upper_r", 17), "foot_r": ("leg_lower_r", 16),
}
FRONT_Z = {"arm_upper_l": 3, "arm_upper_r": 3, "arm_lower_l": 3, "arm_lower_r": 3, "hand_l": 4, "hand_r": 4,
           "leg_upper_l": -12, "leg_upper_r": -12, "leg_lower_l": -13, "leg_lower_r": -13, "foot_l": -11,
           "foot_r": -11, "tail_1": -14, "ear_l": 3, "ear_r": 8}
MERGE = ["leg_upper_r", "arm_upper_r", "leg_upper_l", "arm_upper_l"]
NONE = {"stroke": "none"}


def part(r, pid, joint, z=None):
    parent, z0 = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z0 if z is None else z)


def front_view(r, z=None):
    z = FRONT_Z if z is None else z
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": z[p["id"]]} if p["id"] in z else {})}
    return r.view("front", pose)


def sym(half, cx=0.0):
    """A symmetric outline from its right half (top to bottom, x >= cx)."""
    return [[x, y] for x, y in half] + [[2 * cx - x, y] for x, y in reversed(half)]


def mirror(pts):
    return [[-x, y] for x, y in pts]


def seg(a, b, w0, w1, ext=2.0):
    """A tapered quad from joint a to b, reaching ext past a into the parent."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux
    a2 = (a[0] - ux * ext, a[1] - uy * ext)
    b2 = (b[0] + ux * ext * 0.3, b[1] + uy * ext * 0.3)
    return [[a2[0] + nx * w0 / 2, a2[1] + ny * w0 / 2], [b2[0] + nx * w1 / 2, b2[1] + ny * w1 / 2],
            [b2[0] - nx * w1 / 2, b2[1] - ny * w1 / 2], [a2[0] - nx * w0 / 2, a2[1] - ny * w0 / 2]]


def facets(cx, cy, rx, ry, n=8, rot=0.0):
    """A round thing as n flat facets (simple)."""
    return [[cx + rx * math.cos(math.radians(rot + 360 * i / n)), cy + ry * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def empties(r, pids, joints):
    """Standard joints the frog hardly shows: empty plain and front drawings."""
    for pid in pids:
        part(r, pid, joints[pid])
        r.draw("front").draw()


def eyes(r, ex, ey, fxs, fy, eye, blink):
    """eye_r: the near eye (side) / both eyes (front), open + closed."""
    part(r, "eye_r", (ex, ey))
    eye(r, ex, ey)
    r.draw("front")
    for x in fxs:
        eye(r, x, fy)
    r.draw("closed")
    blink(r, ex, ey)
    r.draw("closed@front")
    for x in fxs:
        blink(r, x, fy)
    r.draw()


# ── rounded: overlapping blobs and pills ──────────────────────────────────

def draw_rounded(r):
    import _rounded as RD
    part(r, "hips", (-12, -30)).ellipse(-10, -32, 36, 21, "$fur", rotate=-16)
    r.draw("front").ellipse(0, -30, 30, 20, "$fur").draw()
    part(r, "chest", (16, -38)).ellipse(16, -38, 21, 19, "$fur")
    r.draw("front").ellipse(0, -34, 25, 19, "$fur").ellipse(0, -27, 7, 10, "$belly", **NONE).draw()
    part(r, "neck", (30, -46))
    r.draw("front").draw()
    part(r, "head", (30, -50)).ellipse(40, -54, 27, 15, "$fur").circle(36, -67, 11, "$fur")
    r.ellipse(42, -44.5, 14, 3.8, "$belly", **NONE)
    r.line([[65, -51], [52, -49], [34, -49]], "$line", 2.6)
    r.draw("front").ellipse(0, -52, 31, 14, "$fur").circle(-17, -64, 11, "$fur").circle(17, -64, 11, "$fur")
    r.ellipse(0, -42, 16, 4.5, "$belly", **NONE)
    r.line([[-19, -49], [0, -46], [19, -49]], "$line", 2.6)
    r.draw()
    eyes(r, 37, -68, (-17, 17), -65, lambda r_, x, y: RD.eye(r_, x, y, 5.2, 6.2),
         lambda r_, x, y: RD.closed_eye(r_, x, y, 5.2))
    part(r, "ear_r", (22, -54)).circle(22, -54, 5, "$fur.shade", **NONE)
    r.draw("front").draw()
    empties(r, ("ear_l", "tail_1"), {"ear_l": (20, -60), "tail_1": (-44, -26)})
    for s, dx, far in (("l", -6, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 30 + dx, -30 + dx
        fxf = 13 if far else -13
        part(r, f"arm_upper_{s}", (fx, -32)).capsule((fx, -32), (fx + 2, -17), 5.5, 5, fill)
        r.draw("front").capsule((fxf, -34), (fxf, -17), 5.5, 5, "$fur").draw()
        part(r, f"arm_lower_{s}", (fx + 2, -17)).capsule((fx + 2, -17), (fx + 4, -6), 5, 4.6, fill)
        r.draw("front").capsule((fxf, -17), (fxf, -6), 5, 4.6, "$fur").draw()
        part(r, f"hand_{s}", (fx + 4, -5)).ellipse(fx + 9, -4.5, 9, 4.5, fill)
        r.draw("front").ellipse(fxf * 1.12, -4.5, 8.5, 4.5, "$fur").draw()
        hfx = 33 if far else -33
        part(r, f"leg_upper_{s}", (hx, -28)).ellipse(hx + 15, -21, 21, 12, fill, rotate=10)
        r.draw("front").ellipse(hfx, -20, 11, 13, "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx + 32, -16)).capsule((hx + 32, -16), (hx + 2, -7), 5.5, 4.6, fill)
        r.draw("front").draw()
        part(r, f"foot_{s}", (hx + 2, -6)).ellipse(hx + 22, -4.5, 22, 4.5, fill)
        r.draw("front").ellipse(hfx * 1.1, -4.5, 10, 4.5, "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── simple: straight-sided faceted blocks, tapered quad legs, flat feet, one chord shade ───

def draw_simple(r):
    import dog as D
    hips = [[-46, -20], [-48, -30], [-42, -42], [-30, -51], [-14, -57], [2, -59], [14, -58], [16, -18], [-10, -12],
            [-34, -13]]
    _, dark = chord_split(hips, (-50, -16), (20, -32), least=4)
    part(r, "hips", (-14, -30)).poly(hips, "$fur")
    if dark:
        r.poly(dark, "$fur.shade", **NONE)
    r.draw("front")
    barrel = [[-22, -46], [22, -46], [30, -36], [30, -22], [22, -14], [-22, -14], [-30, -22], [-30, -36]]
    r.poly(barrel, "$fur")
    _, fdark = chord_split(barrel, (-8, -10), (36, -34), least=4)
    if fdark:
        r.poly(fdark, "$fur.shade", **NONE)
    r.draw()
    chest = [[0, -58], [16, -58], [30, -49], [36, -36], [32, -22], [20, -17], [0, -17]]
    part(r, "chest", (16, -38)).poly(chest, "$fur")
    r.draw("front")
    r.poly(sym([[0, -38], [6, -37], [7, -28], [5, -22], [0, -21]]), "$belly", **NONE).draw()
    part(r, "neck", (30, -46))
    r.draw("front").draw()
    head = [[16, -56], [22, -66], [28, -75], [37, -79], [46, -75], [50, -67], [57, -62], [62, -56], [61, -50],
            [54, -46], [34, -46], [20, -48]]
    part(r, "head", (30, -50)).poly(head, "$fur")
    _, hdark = chord_split(head, (30, -44), (66, -56), least=4)
    if hdark:
        r.poly(hdark, "$fur.shade", **NONE)
    r.line([[60, -51.5], [50, -50.5], [34, -50.5]], "$line", 2.4, smooth=False)
    r.draw("front")
    fh = sym([[0, -60], [6, -62], [10, -72], [17, -76], [25, -72], [28, -62], [32, -52], [26, -42], [12, -39],
              [0, -39]])
    r.poly(fh, "$fur")
    _, fhd = chord_split(fh, (6, -36), (36, -56), least=4)
    if fhd:
        r.poly(fhd, "$fur.shade", **NONE)
    r.poly(sym([[0, -44], [12, -44], [18, -42], [10, -40], [0, -40]]), "$belly", **NONE)
    r.line([[-20, -48], [-8, -46], [8, -46], [20, -48]], "$line", 2.4, smooth=False)
    r.draw()
    eyes(r, 37, -67, (-17, 17), -66, lambda r_, x, y: D._eye_plain(r_, x, y, 50),
         lambda r_, x, y: D._blink(2.6)(r_, x, y, 50))
    part(r, "ear_r", (22, -55)).poly(facets(22, -55, 4.8, 4.8, 8, 22.5), "$fur.shade", **NONE)
    r.draw("front").draw()
    empties(r, ("ear_l", "tail_1"), {"ear_l": (20, -60), "tail_1": (-44, -26)})
    for s, dx, far in (("l", -6, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 30 + dx, -30 + dx
        fxf = 13 if far else -13
        part(r, f"arm_upper_{s}", (fx, -32)).poly(seg((fx, -34), (fx + 2, -17), 11, 9.5, ext=3), fill)
        r.draw("front").poly(seg((fxf, -34), (fxf, -17), 11, 9.5, ext=2), "$fur").draw()
        part(r, f"arm_lower_{s}", (fx + 2, -17)).poly(seg((fx + 2, -17), (fx + 4, -6), 9.5, 8, ext=3), fill)
        r.draw("front").poly(seg((fxf, -17), (fxf, -6), 9.5, 8, ext=3), "$fur").draw()
        part(r, f"hand_{s}", (fx + 4, -5)).poly([[fx - 1, 0], [fx, -8], [fx + 10, -8], [fx + 18, -3],
                                                 [fx + 18, 0]], fill)
        hx0 = fxf * 1.12
        r.draw("front").poly([[hx0 - 8, 0], [hx0 - 6, -8], [hx0 + 6, -8], [hx0 + 8, 0]], "$fur").draw()
        hfx = 33 if far else -33
        thigh = [[hx - 4, -34], [hx + 12, -36], [hx + 30, -30], [hx + 36, -20], [hx + 30, -11], [hx + 8, -11],
                 [hx - 6, -20]]
        part(r, f"leg_upper_{s}", (hx, -28)).poly(thigh, fill)
        r.draw("front").poly([[hfx - 10, -32], [hfx + 10, -32], [hfx + 12, -18], [hfx + 8, -8], [hfx - 8, -8],
                              [hfx - 12, -18]], "$fur.shade").draw()
        part(r, f"leg_lower_{s}", (hx + 32, -16)).poly(seg((hx + 32, -16), (hx + 2, -7), 11, 8.5, ext=3), fill)
        r.draw("front").draw()
        part(r, f"foot_{s}", (hx + 2, -6)).poly([[hx - 2, 0], [hx - 1, -9], [hx + 26, -8], [hx + 44, -3],
                                                 [hx + 45, 0]], fill)
        fx0 = hfx * 1.1
        r.draw("front").poly([[fx0 - 10, 0], [fx0 - 8, -8], [fx0 + 8, -8], [fx0 + 10, 0]], "$fur.shade").draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


# ── professional: real frog contour, thin ink, colour edges, one shade + gloss ───

def draw_professional(r):
    import dog as D
    hips = [[-48, -20], [-50, -30], [-42, -40], [-24, -48], [-2, -52], [16, -52], [20, -16], [-10, -12],
            [-34, -13]]
    part(r, "hips", (-14, -30)).poly(hips, "$fur", smooth=True)
    r.poly([[-46, -20], [-34, -14.5], [-10, -13.5], [15, -16.5], [15, -21], [-10, -19], [-34, -20], [-46.5, -25]],
           "$fur.shade", smooth=True, **NONE)
    r.ellipse(-16, -45, 12, 2.4, "$fur.light", rotate=-14, **NONE)
    r.draw("front")
    barrel = [[-22, -44], [22, -44], [30, -34], [30, -22], [22, -14], [-22, -14], [-30, -22], [-30, -34]]
    r.poly(barrel, "$fur", smooth=True)
    r.poly([[30, -28], [24, -15], [8, -14], [22, -20], [28, -30]], "$fur.shade", smooth=True, **NONE).draw()
    chest = [[0, -52], [18, -52], [32, -44], [36, -32], [32, -21], [20, -15], [0, -15]]
    part(r, "chest", (16, -36)).poly(chest, "$fur", smooth=True)
    r.draw("front")
    r.poly(sym([[0, -36], [6, -35], [7, -27], [5, -20], [0, -19]]), "$belly", smooth=True).draw()
    part(r, "neck", (30, -44))
    r.draw("front").draw()
    head = [[16, -52], [24, -60], [30, -66], [36, -68], [42, -65], [46, -59], [57, -57], [64, -53], [65, -48],
            [57, -44], [36, -44], [20, -46]]
    part(r, "head", (30, -48)).poly(head, "$fur", smooth=True)
    r.ellipse(50, -56, 5, 1.4, "$fur.light", rotate=-14, **NONE)
    r.line([[63.5, -49], [52, -48], [36, -48]], "$line", 1.6)
    r.draw("front")
    fh = sym([[0, -56], [6, -58], [10, -66], [16, -69], [22, -66], [26, -58], [32, -50], [28, -42], [14, -38],
              [0, -37.5]])
    r.poly(fh, "$fur", smooth=True)
    r.poly(sym([[0, -42], [14, -41.5], [24, -43], [14, -38.5], [0, -38]]), "$belly", smooth=True)
    r.ellipse(-20, -64, 4.5, 1.3, "$fur.light", rotate=-20, **NONE)
    r.line([[-21, -46], [0, -43.5], [21, -46]], "$line", 1.6)
    r.draw()
    eyes(r, 37, -61, (-16, 16), -61, lambda r_, x, y: D._eye_oval(r_, x, y, 48),
         lambda r_, x, y: D._blink(2)(r_, x, y, 44))
    part(r, "ear_r", (24, -52)).ellipse(24, -52, 4.2, 4.6, "$fur.shade", **NONE)
    r.draw("front").draw()
    empties(r, ("ear_l", "tail_1"), {"ear_l": (20, -58), "tail_1": (-46, -24)})
    for s, dx, far in (("l", -6, True), ("r", 0, False)):
        fill = "$fur.shade" if far else "$fur"
        fx, hx = 30 + dx, -30 + dx
        fxf = 13 if far else -13
        part(r, f"arm_upper_{s}", (fx, -30)).poly(seg((fx, -32), (fx + 2, -16), 8, 6.5, ext=3), fill, smooth=True)
        r.draw("front").poly(seg((fxf, -32), (fxf, -16), 8, 6.5, ext=2), "$fur", smooth=True).draw()
        part(r, f"arm_lower_{s}", (fx + 2, -16)).poly(seg((fx + 2, -16), (fx + 4, -4), 6.5, 5, ext=3), fill,
                                                     smooth=True)
        r.draw("front").poly(seg((fxf, -16), (fxf, -4), 6.5, 5, ext=3), "$fur", smooth=True).draw()
        part(r, f"hand_{s}", (fx + 4, -4)).poly([[fx - 1, 0], [fx + 1, -5], [fx + 7, -5], [fx + 13, -2.5],
                                                 [fx + 15, 0], [fx + 9, 0.0], [fx + 7, -1.2], [fx + 5, 0]], fill,
                                                smooth=True)
        hx0 = fxf * 1.12
        r.draw("front").poly([[hx0 - 7, 0], [hx0 - 4, -5], [hx0 + 4, -5], [hx0 + 7, 0], [hx0 + 2, -1.2],
                              [hx0 - 2, -1.2]], "$fur", smooth=True).draw()
        hfx = 32 if far else -32
        thigh = [[hx - 4, -32], [hx + 14, -36], [hx + 30, -30], [hx + 36, -20], [hx + 30, -12], [hx + 8, -11],
                 [hx - 6, -18]]
        part(r, f"leg_upper_{s}", (hx, -26)).poly(thigh, fill, smooth=True)
        r.draw("front").poly([[hfx - 9, -30], [hfx + 9, -30], [hfx + 11, -16], [hfx + 7, -6], [hfx - 7, -6],
                              [hfx - 11, -16]], "$fur.shade", smooth=True).draw()
        part(r, f"leg_lower_{s}", (hx + 32, -15)).poly(seg((hx + 32, -15), (hx + 2, -6), 8, 5.5, ext=3), fill,
                                                      smooth=True)
        r.draw("front").draw()
        part(r, f"foot_{s}", (hx + 2, -5)).poly([[hx - 2, 0], [hx - 1, -6], [hx + 26, -5], [hx + 42, -3],
                                                 [hx + 48, 0], [hx + 40, 0], [hx + 36, -1.5], [hx + 32, 0]], fill,
                                                smooth=True)
        fx0 = hfx * 1.1
        r.draw("front").poly([[fx0 - 9, 0], [fx0 - 6, -6], [fx0 + 6, -6], [fx0 + 9, 0], [fx0 + 3, -1.5],
                              [fx0 - 3, -1.5]], "$fur.shade", smooth=True).draw()
    r.data["merge_outline"] = list(MERGE)
    return front_view(r)


COLOURS = {
    "rounded": {"fur": "#5cc46a", "belly": "#fff3dc", "eye": "#2b2118", "line": "#1f4a24"},
    "simple": {"fur": "#5cc46a", "belly": "#fff3dc", "eye": "#2b2118", "line": "#357a3e"},
    "professional": {"fur": "#4e9a58", "belly": "#f1ebc6", "eye": "#262b33", "line": "#244a2a"},
}
VARIANTS = {
    "rounded": {"brown": {"fur": "#b07a4a", "line": "#4a2a12"}},
    "simple": {"brown": {"fur": "#b98552", "line": "#6b4422"}},
    "professional": {"brown": {"fur": "#975f3c", "line": "#4a2e18"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 6, "w": 8.5, "d": 7.5}, "simple": {"h": 6, "w": 8.5, "d": 7.5},
        "professional": {"h": 6, "w": 9.5, "d": 7.5}}


def _build_body(style: str) -> Rig:
    """One style of the frog: the shared skeleton and metadata, that style's own drawing."""
    r = Rig("Frog", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} green frog sitting with big eye bulges, a wide mouth, a cream "
                             "throat and folded hind legs, side view facing right; front view; hops, blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "frog"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"frog-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
