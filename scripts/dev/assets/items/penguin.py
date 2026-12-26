#!/usr/bin/env python3
"""The penguin (1F427) in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + PROPS + each style's own draw_<style>(r, J, P)
+ build(style), as items/bird.py / items/bat.py. Only the skeleton (part ids, parents, z), joint names and metadata
are shared; every style builds its own bodies (rounded blobs and pills, simple faceted blocks, professional
real-ratio contours).

    python scripts/dev/assets/items/penguin.py                         # every style: check sheets (no save)
    python scripts/dev/assets/items/penguin.py --style simple --save   # check, and save when the self-check is clear

Bird template, plan waddling: an upright penguin standing on two short orange feet, side view facing right.
Blue-black back, head, flippers and stubby tail; a white belly from the throat down; an orange beak; a small yellow
patch at the side of the neck; the dark eye sits on a white face patch (rounded / simple) or a white eye ring
(professional) so it reads on the black head. Skeleton = the bird template incl. an empty neck (hips -> neck ->
head) so long-necked birds share the bones. Flippers: "open" = raised up and back (upstroke), "down" = swept
forward and down (downstroke); smooth paddles, no feather notches (a penguin's flipper has none).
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

from outis_anim import Rig, chord_split, crescent, even, fillet  # noqa: E402

META = dict(id="penguin", name="penguin", emoji="1F427", group="animals_nature", subgroup="animal-bird",
            tags=["penguin", "bird", "animal", "antarctic", "winter", "flightless"], kind="creature",
            template="bird", plan="waddling", drawn="side", main="body", tier=1, size_cm={"h": 70, "w": 42})

SKELETON = {
    "hips": (None, 0), "neck": ("hips", 5), "head": ("neck", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", -2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
PROPS = {
    "rounded": {"leg": 7, "bw": 30, "bh": 40, "hr": 25, "beak": 15, "fl": 40, "fw": 17, "tail": 13, "far": 7},
    "simple": {"leg": 7, "bw": 30, "bh": 42, "hr": 23, "beak": 15, "fl": 40, "fw": 15, "tail": 13, "far": 7},
    "professional": {"leg": 6, "bw": 30, "bh": 52, "hr": 17, "beak": 17, "fl": 48, "fw": 13, "tail": 13, "far": 6,
                     "hip": 0.4, "root": 0.35},
}
WING_ANG = {"rest": {False: 100, True: 132}, "open": {False: -138, True: -158}, "down": {False: 52, True: 74}}
NONE = {"stroke": "none"}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr = P["leg"], P["bw"], P["bh"], P["hr"]
    cy = -(leg + bh)
    hc = (bw * 0.2, cy - bh * 0.78 - hr * 0.55)
    J = {"hips": (0, cy + bh * P.get("root", 0.0)), "_c": (0, cy), "_hc": hc,
         "neck": (bw * 0.12, cy - bh * 0.78), "head": (bw * 0.12, cy - bh * 0.78),
         "eye_r": (hc[0] + hr * 0.42, hc[1] - hr * 0.1), "jaw": (hc[0] + hr * 0.86, hc[1] + hr * 0.1),
         "tail_1": (-bw * 0.72, cy + bh * 0.66)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.1 + dx, cy - bh * 0.42)
        J[f"wing_tip_{s}"] = (bw * 0.0 + dx, cy + bh * 0.35)
        lx = bw * 0.12 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P.get("hip", 0.4))
        J[f"leg_lower_{s}"] = (lx, -leg - 1)
        J[f"foot_{s}"] = (lx + 1, -2.5)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    j = J[pid]
    return r.part(pid, [round(j[0], 2), round(j[1], 2)], parent=parent, std=pid, z=z)


def _sel(r, pid):
    """Select an existing part again (later shapes / draw() go to it)."""
    r._cur = next(p for p in r.data["parts"] if p["id"] == pid)
    r._into = None
    return r


def quad(x0, y0, x1, y1, w0, w1):
    """A tapered limb quad from to."""
    dx, dy = x1 - x0, y1 - y0
    n = math.hypot(dx, dy) or 1
    nx, ny = -dy / n, dx / n
    return [[x0 + nx * w0 / 2, y0 + ny * w0 / 2], [x1 + nx * w1 / 2, y1 + ny * w1 / 2],
            [x1 - nx * w1 / 2, y1 - ny * w1 / 2], [x0 - nx * w0 / 2, y0 - ny * w0 / 2]]


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


FLIP_SMOOTH = [(-0.06, 0.3), (0.2, 0.5), (0.55, 0.44), (0.84, 0.28), (0.98, 0.1), (1.02, -0.06), (0.93, -0.26),
               (0.64, -0.42), (0.3, -0.48), (0.0, -0.32)]
FLIP_CUT = [(-0.06, 0.32), (0.3, 0.5), (0.86, 0.3), (1.0, 0.04), (0.9, -0.26), (0.3, -0.48), (0.0, -0.32)]


def flipper(P, J, s, kind, prof):
    L, W = P["fl"], P["fw"]
    sx, sy = J[f"wing_{s}"]
    ang = math.radians(WING_ANG[kind][s == "l"])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    if nx < 0 or (abs(nx) < 1e-6 and ny > 0):
        nx, ny = -nx, -ny
    return [[sx + ux * a * L + nx * b * W, sy + uy * a * L + ny * b * W] for a, b in prof]


def flippers(r, J, P, prof, smooth, near="$body", far="$body.shade", step=3):
    """Rest flippers (near on the body side, far fanned back behind the back) + open / down drawings; the
    wing tips stay empty (the paddle is one piece)."""
    def pts(s, kind):
        p = flipper(P, J, s, kind, prof)
        return even(p, step) if smooth else p
    for s, fill in (("l", far), ("r", near)):
        part(r, J, f"wing_{s}").poly(pts(s, "rest"), fill, smooth=smooth)
        part(r, J, f"wing_tip_{s}")
    for s, fill in (("l", far), ("r", near)):
        for kind in ("open", "down"):
            _sel(r, f"wing_{s}").draw(kind).poly(pts(s, kind), fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def draw_rounded(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").capsule([x, y], [x, -P["leg"] - 2], 7, 6.5,
                                             "$body.shade" if s == "l" else "$body")
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").capsule([x, y - 2], [x + 1, -4], 4.5, 4.5, lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").ellipse(x + 5, -4, 10, 4, lg)
    part(r, J, "hips").ellipse(cx, cy, bw, bh, "$body")
    r.ellipse(cx + bw * 0.3, cy + bh * 0.12, bw * 0.6, bh * 0.8, "$belly", **NONE)
    part(r, J, "neck")
    part(r, J, "head").circle(hx, hy, hr, "$body")
    r.ellipse(hx + hr * 0.34, hy + hr * 0.16, hr * 0.5, hr * 0.56, "$belly", **NONE)
    r.ellipse(hx - hr * 0.3, hy + hr * 0.56, hr * 0.26, hr * 0.17, "$collar", rotate=-25, **NONE)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.14, hr * 0.18, "$eye", **NONE)
    r.circle(ex + hr * 0.05, ey - hr * 0.07, max(2.4, hr * 0.065), "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.18, ey], [ex, ey + hr * 0.12], [ex + hr * 0.18, ey]], "$eye", 2.8)
    r.draw()
    jx, jy = J["jaw"]
    b = P["beak"]
    part(r, J, "jaw").poly(even([[jx - 3, jy - hr * 0.22], [jx + b * 0.55, jy - hr * 0.14], [jx + b, jy + hr * 0.04],
                                 [jx + b * 0.45, jy + hr * 0.2], [jx - 3, jy + hr * 0.24]], 2.5), "$beak", smooth=True)
    tx, ty = J["tail_1"]
    t = P["tail"]
    part(r, J, "tail_1").poly(even([[tx + 7, ty - 6], [tx - t * 0.6, ty + 1], [tx - t, ty + 7], [tx - t * 0.3, ty + 9],
                                    [tx + 7, ty + 6]], 2.5), "$body.shade", smooth=True)
    flippers(r, J, P, FLIP_SMOOTH, True)


SIMPLE_BODY = [(0.3, -1.0), (0.72, -0.78), (0.95, -0.35), (1.0, 0.15), (0.88, 0.6), (0.55, 0.92), (0.0, 1.0),
               (-0.55, 0.92), (-0.9, 0.55), (-0.98, 0.0), (-0.82, -0.5), (-0.4, -0.92)]
SIMPLE_BELLY = [(0.45, -0.8), (0.82, -0.4), (0.88, 0.15), (0.78, 0.56), (0.5, 0.84), (0.0, 0.92), (-0.28, 0.8),
                (-0.12, 0.2), (0.12, -0.42)]
SIMPLE_HEAD = [(0.98, -0.06), (0.8, -0.62), (0.3, -0.96), (-0.35, -0.94), (-0.84, -0.55), (-0.98, 0.08),
               (-0.72, 0.68), (-0.1, 0.96), (0.62, 0.78), (0.96, 0.36)]
SIMPLE_FACE = [(0.84, -0.18), (0.6, -0.56), (0.1, -0.5), (-0.14, -0.05), (0.0, 0.62), (0.5, 0.7), (0.82, 0.34)]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(quad(x, y, x, -P["leg"] - 1, 13, 11), "$body.shade" if s == "l" else "$body")
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 2, x + 1, -4, 8, 7), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 5, 0], [x - 4, -6], [x + 9, -6], [x + 16, -1.5], [x + 15, 0]], lg)
    body = _at(SIMPLE_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(body, "$body")
    belly = _at(SIMPLE_BELLY, cx, cy, bw, bh)
    r.poly(belly, "$belly", **NONE)
    _, dark = chord_split(belly, [cx - bw * 0.1, cy + bh * 1.0], [cx + bw * 1.0, cy + bh * 0.05], least=4)
    if dark:
        r.poly(dark, "$belly.shade", **NONE)
    part(r, J, "neck")
    head = _at(SIMPLE_HEAD, hx, hy, hr, hr)
    part(r, J, "head").poly(head, "$body")
    face = _at(SIMPLE_FACE, hx, hy, hr, hr)
    r.poly(face, "$belly", **NONE)
    _, dark = chord_split(face, [hx - hr * 0.2, hy + hr * 0.9], [hx + hr * 1.0, hy + hr * 0.1], least=4)
    if dark:
        r.poly(dark, "$belly.shade", **NONE)
    r.poly([[hx - hr * 0.55, hy + hr * 0.42], [hx - hr * 0.1, hy + hr * 0.5], [hx - hr * 0.2, hy + hr * 0.8],
            [hx - hr * 0.55, hy + hr * 0.66]], "$collar", **NONE)
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", **NONE)
    r.draw("closed").line([[ex - hr * 0.16, ey], [ex, ey + hr * 0.08], [ex + hr * 0.16, ey]], "$eye", 2.4,
                          smooth=False)
    r.draw()
    jx, jy = J["jaw"]
    b = P["beak"]
    part(r, J, "jaw").poly([[jx - 3, jy - hr * 0.22], [jx + b * 0.6, jy - hr * 0.12], [jx + b, jy + hr * 0.06],
                            [jx - 3, jy + hr * 0.24]], "$beak")
    tx, ty = J["tail_1"]
    t = P["tail"]
    part(r, J, "tail_1").poly([[tx + 7, ty - 6], [tx - t, ty + 7], [tx - t * 0.2, ty + 9], [tx + 7, ty + 6]],
                              "$body.shade")
    flippers(r, J, P, FLIP_CUT, False)


PRO_BODY = [(0.4, -0.94), (0.76, -0.62), (0.97, -0.12), (0.97, 0.38), (0.78, 0.8), (0.32, 1.0), (-0.3, 0.98),
            (-0.72, 0.8), (-0.92, 0.38), (-0.88, -0.2), (-0.62, -0.7), (-0.15, -0.98)]
PRO_BELLY = [(0.46, -0.84), (0.76, -0.54), (0.91, -0.1), (0.9, 0.38), (0.72, 0.76), (0.3, 0.93), (-0.15, 0.9),
             (-0.28, 0.62), (-0.06, 0.12), (0.12, -0.4), (0.28, -0.74)]
PRO_HEAD = [(0.98, 0.04), (0.74, -0.6), (0.1, -0.98), (-0.6, -0.8), (-0.96, -0.12), (-0.8, 0.56), (-0.12, 0.96),
            (0.6, 0.74)]


def draw_professional(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cx, cy = J["_c"]
    hx, hy = J["_hc"]
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        x, y = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}").poly(even(quad(x, y, x, -P["leg"] - 1, 12, 9), 2), "$body.shade" if s == "l"
                                          else "$body", smooth=True)
        x, y = J[f"leg_lower_{s}"]
        part(r, J, f"leg_lower_{s}").poly(quad(x, y - 2, x + 1, -3, 6, 5), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}").poly([[x - 4, 0], [x - 4, -3.5], [x + 3, -4.8], [x + 10, -3.6], [x + 14.5, -1.2],
                                      [x + 15, 0], [x + 11, -0.9], [x + 10, 0], [x + 6, -0.9], [x + 5, 0]], lg)
    body = _at(PRO_BODY, cx, cy, bw, bh)
    part(r, J, "hips").poly(even(fillet(body, 14), 3), "$body", smooth=True)
    r.poly(even(fillet(_at(PRO_BELLY, cx, cy, bw, bh), 12), 3), "$belly", smooth=True)
    r.poly(crescent(cx + bw * 0.12, cy + bh * 0.05, bw * 0.74, bh * 0.85, 25, 120, bw * 0.16), "$belly.shade",
           smooth=True, **NONE)
    r.ellipse(cx - bw * 0.52, cy - bh * 0.42, bw * 0.06, bh * 0.16, "$body.light", rotate=18, **NONE)
    part(r, J, "neck")
    part(r, J, "head").poly(even(fillet(_at(PRO_HEAD, hx, hy, hr, hr), 9), 2), "$body", smooth=True)
    r.ellipse(hx - hr * 0.3, hy - hr * 0.56, hr * 0.34, hr * 0.12, "$body.light", rotate=-24, **NONE)
    r.poly(even(fillet([[hx - hr * 0.5, hy + hr * 0.2], [hx - hr * 0.1, hy + hr * 0.36], [hx + hr * 0.05, hy + hr * 0.62],
                 [hx - hr * 0.2, hy + hr * 0.84], [hx - hr * 0.58, hy + hr * 0.6]], 3), 1.2), "$collar", smooth=True,
           **NONE)
    ex, ey = J["eye_r"]
    r.ellipse(ex, ey, hr * 0.2, hr * 0.22, "$belly", **NONE)
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.11, hr * 0.14, "$eye", **NONE)
    r.circle(ex + hr * 0.035, ey - hr * 0.05, hr * 0.045, "#ffffff", **NONE)
    r.draw("closed").line([[ex - hr * 0.14, ey], [ex, ey + hr * 0.07], [ex + hr * 0.14, ey]], "$eye", 1.6)
    r.draw()
    jx, jy = J["jaw"]
    b = P["beak"]
    part(r, J, "jaw").poly(even([[jx - 3, jy - hr * 0.2], [jx + b * 0.5, jy - hr * 0.12], [jx + b, jy + hr * 0.08],
                                 [jx + b * 0.5, jy + hr * 0.14], [jx - 3, jy + hr * 0.2]], 2), "$beak", smooth=True)
    tx, ty = J["tail_1"]
    t = P["tail"]
    part(r, J, "tail_1").poly(even([[tx + 7, ty - 5], [tx - t * 0.6, ty + 2], [tx - t, ty + 7], [tx - t * 0.3, ty + 8],
                                    [tx + 7, ty + 5]], 2), "$body.shade", smooth=True)
    flippers(r, J, P, FLIP_SMOOTH, True, step=2.5)


COLOURS = {
    "rounded": {"body": "#343b4a", "belly": "#fff3dc", "beak": "#ff7a2e", "leg": "#ff9a2e", "collar": "#ffd23f",
                "eye": "#1d2029", "line": "#181c24"},
    "simple": {"body": "#3a4150", "belly": "#f4f3ee", "beak": "#ff9a2e", "leg": "#ff9a2e", "collar": "#ffd23f",
               "eye": "#1d2029", "line": "#1e222b"},
    "professional": {"body": "#2f343d", "belly": "#f8f8f4", "beak": "#d9843a", "leg": "#d9843a", "collar": "#e2b843",
                     "eye": "#1b1e24", "line": "#17191e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def _build_body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Penguin", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["gait"] = "walk"
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "wing_l"]
    r.data["description"] = (f"{style.capitalize()} penguin, side view facing right: blue-black back, white front, "
                             "orange beak and feet; waddles, flaps its flippers.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "penguin"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"penguin-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
