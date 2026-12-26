#!/usr/bin/env python3
"""Teddy bear in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: a plush bear sitting face-on: the torso with a cream belly patch and the two
  stubby legs stuck out towards the viewer, cream paw pads on the soles) + head (pivot at the neck: ears, muzzle,
  nose) + eye_r (both button eyes; the face kit derives blink / expressions) + mouth (the stitched mouth) + arm_r
  (viewer's left) / arm_l (pivots at the shoulders) + bow (red ribbon at the neck) + grip (drawing-less, on the
  viewer's right shoulder: where a hand holds it);
- ``PROPS``: proportions per style (head radius / centre, torso, arms, feet);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states + face drawings (``_faces.add``).

    python scripts/dev/assets/items/teddy_bear.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/teddy_bear.py --style simple --save

Default motion sway (items row): the plush rocks gently. States plain / arms_up (both arms raised for a hug) /
wave (the near arm waves). Holdable: the drawing-less ``grip`` part is the hand point. Rig coords: y down, ground at
y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="teddy_bear", name="teddy bear", emoji="1F9F8", group="activities", subgroup="game",
            tags=["teddy bear", "teddy", "plush", "soft toy", "stuffed animal", "toy", "bear", "cuddly", "holdable"],
            kind="object", template="object_rigid", drawn="front", main="fur", tier=1,
            aliases=["teddy", "stuffed bear", "plush bear", "soft toy"])

SKELETON = {"body": (None, 0, "body"), "arm_l": ("body", 1, None), "head": ("body", 3, None),
            "eye_r": ("head", 5, None), "mouth": ("head", 6, None), "bow": ("body", 4, None),
            "arm_r": ("body", 2, None), "grip": ("body", 1, None)}

PROPS = {
    "rounded": {"hr": 36, "hw": 38, "hy": -114, "er": 14, "ex": 30, "ey": -27, "bw": 38, "bh": 42, "by": -48,
                "sx": 27, "sy": -80, "ax": 21, "ay": 38, "aw": 11, "fx": 26, "fw": 17, "fh": 15},
    "simple": {"hr": 33, "hw": 37, "hy": -112, "er": 13, "ex": 29, "ey": -25, "bw": 36, "bh": 42, "by": -48,
               "sx": 27, "sy": -80, "ax": 20, "ay": 38, "aw": 10, "fx": 26, "fw": 17, "fh": 14},
    "professional": {"hr": 29, "hw": 32, "hy": -122, "er": 11.5, "ex": 25, "ey": -22, "bw": 34, "bh": 50,
                     "by": -54, "sx": 25, "sy": -92, "ax": 19, "ay": 40, "aw": 9.5, "fx": 25, "fw": 15, "fh": 13},
}


def joints(P):
    hy, sx, sy = P["hy"], P["sx"], P["sy"]
    return {"body": (0.0, P["by"]), "head": (0.0, hy + P["hr"] * 0.8), "eye_r": (0.0, hy - P["hr"] * 0.12),
            "mouth": (0.0, hy + P["hr"] * 0.45), "bow": (0.0, hy + P["hr"] + 2), "arm_r": (-sx, sy),
            "arm_l": (sx, sy), "grip": (sx * 0.6, sy - 2)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def oval(cx, cy, rx, ry, n, a0=-90.0):
    """n corners on an ellipse, the first at a0 degrees (y down: -90 = top)."""
    return [[round(cx + rx * math.cos(math.radians(a0 + 360.0 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(a0 + 360.0 * i / n)), 2)] for i in range(n)]


def arm_end(P, s):
    """Paw end of the arm on side s (-1 viewer's left = arm_r, 1 viewer's right = arm_l)."""
    return (s * (P["sx"] + P["ax"]), P["sy"] + P["ay"])


def face_spots(P):
    """(eye x offset, eye y, muzzle cx, cy, rx, ry, nose rx, ry, nose y)."""
    hr, hy = P["hr"], P["hy"]
    return (hr * 0.4, hy - hr * 0.12, 0.0, hy + hr * 0.38, hr * 0.46, hr * 0.36, hr * 0.17, hr * 0.12,
            hy + hr * 0.2)


def mouth_line(P, mcy, k=1.0):
    """Stitched mouth under the nose: a soft w (curved, so the face kit treats it as a front mouth)."""
    hr = P["hr"]
    w, y = hr * 0.2 * k, mcy + hr * 0.08
    return [[-w, y - 1.5], [-w * 0.5, y + 1.5], [0, y - 1], [w * 0.5, y + 1.5], [w, y - 1.5]]


def draw_rounded(r, J, P):
    hr, hw, hy, er = P["hr"], P["hw"], P["hy"], P["er"]
    bw, bh, by = P["bw"], P["bh"], P["by"]
    part(r, J, "body")
    r.ellipse(0, by, bw, bh, "$fur")
    r.ellipse(0, by + 6, bw * 0.58, bh * 0.6, "$belly", stroke="none")
    for s in (-1, 1):
        fx = s * P["fx"]
        r.ellipse(fx, -P["fh"], P["fw"], P["fh"], "$fur")
        r.ellipse(fx, -P["fh"] + 1, P["fw"] * 0.58, P["fh"] * 0.6, "$belly", stroke="none")
    part(r, J, "arm_l")
    a = (P["sx"], P["sy"])
    b = arm_end(P, 1)
    r.capsule(list(a), list(b), P["aw"], fill="$fur")
    part(r, J, "head")
    for s in (-1, 1):
        r.circle(s * P["ex"], hy + P["ey"], er, "$fur")
    r.ellipse(0, hy, hw, hr, "$fur")
    for s in (-1, 1):
        r.circle(s * P["ex"] * 1.02, hy + P["ey"] - 1, er * 0.5, "$belly", stroke="none")
    ex, ey, mx, my, mrx, mry, nrx, nry, ny = face_spots(P)
    r.ellipse(mx, my, mrx, mry, "$belly", stroke="none")
    r.ellipse(0, ny, nrx, nry, "$nose", stroke="none")
    part(r, J, "eye_r")
    for s in (-1, 1):
        x = s * ex
        r.ellipse(x, ey, hr * 0.1, hr * 0.13, "$eye", stroke="none")
        r.circle(x + hr * 0.035, ey - hr * 0.05, max(2.5, hr * 0.045), "#ffffff", stroke="none")
    r.draw("closed")
    for s in (-1, 1):
        x = s * ex
        r.line([[x - hr * 0.12, ey - 0.5], [x, ey + hr * 0.08], [x + hr * 0.12, ey - 0.5]], "$eye", 3.2)
    r.draw()
    part(r, J, "mouth")
    r.line(mouth_line(P, my), "$line", 3.0)
    part(r, J, "bow")
    bx, byy = J["bow"]
    for s in (-1, 1):
        r.poly(even(soft([[s * 4, byy - 3], [s * 17, byy - 11], [s * 20, byy + 1], [s * 16, byy + 10],
                          [s * 4, byy + 4]], 5, count=24), 3), "$bow", smooth=True)
    r.circle(0, byy, 6, "$bow")
    part(r, J, "arm_r")
    a = (-P["sx"], P["sy"])
    b = arm_end(P, -1)
    r.capsule(list(a), list(b), P["aw"], fill="$fur")
    part(r, J, "grip")


def tquad(a, b, w0, w1):
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy)
    nx, ny = -dy / d, dx / d
    return [[a[0] + nx * w0, a[1] + ny * w0], [b[0] + nx * w1, b[1] + ny * w1], [b[0] - nx * w1, b[1] - ny * w1],
            [a[0] - nx * w0, a[1] - ny * w0]]


def draw_simple(r, J, P):
    hr, hw, hy, er = P["hr"], P["hw"], P["hy"], P["er"]
    bw, bh, by = P["bw"], P["bh"], P["by"]
    part(r, J, "body")
    torso = fillet([[-bw * 0.72, by - bh], [bw * 0.72, by - bh], [bw, by - bh * 0.2], [bw * 0.92, by + bh * 0.8],
                    [bw * 0.55, by + bh], [-bw * 0.55, by + bh], [-bw * 0.92, by + bh * 0.8],
                    [-bw, by - bh * 0.2]], 4)
    r.poly(torso, "$fur")
    lit, dark = shade_split(torso, (bw * 0.1, by + bh), (bw + 4, by - bh * 0.25), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$fur.shade", stroke="none")
    r.poly(fillet([[-bw * 0.42, by - bh * 0.4], [bw * 0.42, by - bh * 0.4], [bw * 0.55, by + bh * 0.2],
                   [bw * 0.4, by + bh * 0.72], [-bw * 0.4, by + bh * 0.72], [-bw * 0.55, by + bh * 0.2]], 3),
           "$belly", stroke="none")
    for s in (-1, 1):
        fx, fw, fh = s * P["fx"], P["fw"], P["fh"]
        foot = fillet(oval(fx, -fh, fw, fh, 8, -90 + 22.5), 2)
        r.poly(foot, "$fur")
        r.poly(oval(fx, -fh + 1, fw * 0.56, fh * 0.58, 6, -90), "$belly", stroke="none")
    part(r, J, "arm_l")
    a, b = (P["sx"], P["sy"]), arm_end(P, 1)
    r.poly(fillet(tquad(a, b, P["aw"], P["aw"] * 0.85), 3), "$fur")
    part(r, J, "head")
    for s in (-1, 1):
        r.poly(fillet(oval(s * P["ex"], hy + P["ey"], er, er, 7, -90), 2), "$fur")
    head = fillet(oval(0, hy, hw, hr, 12, -90 + 15), 3)
    r.poly(head, "$fur")
    lit, dark = shade_split(head, (hw * 0.05, hy + hr + 2), (hw + 2, hy + hr * 0.1), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$fur.shade", stroke="none")
    for s in (-1, 1):
        r.poly(oval(s * P["ex"] * 1.02, hy + P["ey"] - 1, er * 0.5, er * 0.5, 6, -90), "$belly", stroke="none")
    ex, ey, mx, my, mrx, mry, nrx, nry, ny = face_spots(P)
    r.poly(fillet(oval(mx, my, mrx, mry, 8, -90 + 22.5), 2), "$belly", stroke="none")
    r.poly([[-nrx, ny - nry], [nrx, ny - nry], [nrx * 0.4, ny + nry], [-nrx * 0.4, ny + nry]], "$nose",
           stroke="none")
    part(r, J, "eye_r")
    for s in (-1, 1):
        r.ellipse(s * ex, ey, hr * 0.09, hr * 0.115, "$eye", stroke="none")
    r.draw("closed")
    for s in (-1, 1):
        x = s * ex
        r.line([[x - hr * 0.11, ey], [x, ey + hr * 0.07], [x + hr * 0.11, ey]], "$eye", 2.6, smooth=False)
    r.draw()
    part(r, J, "mouth")
    r.line(mouth_line(P, my), "$line", 2.6, smooth=False)
    part(r, J, "bow")
    bx, byy = J["bow"]
    for s in (-1, 1):
        r.poly(fillet([[s * 4, byy - 3], [s * 18, byy - 10], [s * 18, byy + 9], [s * 4, byy + 3]], 2), "$bow")
    r.poly(fillet([[-6, byy - 6], [6, byy - 6], [6, byy + 6], [-6, byy + 6]], 2), "$bow")
    part(r, J, "arm_r")
    a, b = (-P["sx"], P["sy"]), arm_end(P, -1)
    r.poly(fillet(tquad(a, b, P["aw"], P["aw"] * 0.85), 3), "$fur")
    part(r, J, "grip")


def draw_professional(r, J, P):
    hr, hw, hy, er = P["hr"], P["hw"], P["hy"], P["er"]
    bw, bh, by = P["bw"], P["bh"], P["by"]
    part(r, J, "body")
    torso = even(soft([[-bw * 0.62, by - bh], [bw * 0.62, by - bh], [bw, by + bh * 0.05], [bw * 0.86, by + bh],
                       [-bw * 0.86, by + bh], [-bw, by + bh * 0.05]], 18, count=48), 3)
    r.poly(torso, "$fur", smooth=True)
    r.poly(even(soft([[bw * 0.5, by - bh * 0.7], [bw * 0.9, by - bh * 0.05], [bw * 0.78, by + bh * 0.9],
                      [bw * 0.48, by + bh * 0.92], [bw * 0.66, by + bh * 0.1]], 8, count=28), 3), "$fur.shade",
           smooth=True, stroke="none")
    r.ellipse(0, by + bh * 0.18, bw * 0.48, bh * 0.52, "$belly", stroke="none")
    for s in (-1, 1):
        fx, fw, fh = s * P["fx"], P["fw"], P["fh"]
        r.ellipse(fx, -fh, fw, fh, "$fur")
        r.ellipse(fx, -fh + 1, fw * 0.58, fh * 0.62, "$pad", stroke="none")
    part(r, J, "arm_l")
    a, b = (P["sx"], P["sy"]), arm_end(P, 1)
    r.capsule(list(a), list(b), P["aw"], P["aw"] * 0.92, fill="$fur")
    part(r, J, "head")
    for s in (-1, 1):
        r.circle(s * P["ex"], hy + P["ey"], er, "$fur")
    r.ellipse(0, hy, hw, hr, "$fur")
    r.poly(even(soft([[hw * 0.55, hy - hr * 0.55], [hw * 0.98, hy], [hw * 0.55, hy + hr * 0.92],
                      [hw * 0.72, hy + hr * 0.1]], 6, count=24), 3), "$fur.shade", smooth=True, stroke="none")
    r.poly(even([[-hw * 0.66, hy - hr * 0.42], [-hw * 0.42, hy - hr * 0.72], [-hw * 0.36, hy - hr * 0.67],
                 [-hw * 0.6, hy - hr * 0.36]], 1.5), "$fur.light", smooth=True, stroke="none")
    for s in (-1, 1):
        r.circle(s * P["ex"] * 1.02, hy + P["ey"] - 0.5, er * 0.52, "$pad", stroke="none")
    ex, ey, mx, my, mrx, mry, nrx, nry, ny = face_spots(P)
    r.ellipse(mx, my, mrx, mry, "$belly", stroke="none")
    r.ellipse(0, ny, nrx, nry, "$nose", stroke="none")
    part(r, J, "eye_r")
    for s in (-1, 1):
        x = s * ex
        r.ellipse(x, ey, hr * 0.08, hr * 0.105, "$eye", stroke="none")
        r.circle(x + hr * 0.03, ey - hr * 0.04, hr * 0.035, "#ffffff", stroke="none")
    r.draw("closed")
    for s in (-1, 1):
        x = s * ex
        r.line([[x - hr * 0.1, ey - 0.5], [x, ey + hr * 0.06], [x + hr * 0.1, ey - 0.5]], "$eye", 1.8)
    r.draw()
    part(r, J, "mouth")
    r.line(mouth_line(P, my), "$line", 1.8)
    part(r, J, "bow")
    bx, byy = J["bow"]
    for s in (-1, 1):
        r.poly(even(soft([[s * 3, byy - 2], [s * 14, byy - 9], [s * 16, byy + 1], [s * 13, byy + 8],
                          [s * 3, byy + 3]], 3, count=22), 2), "$bow", smooth=True)
        r.poly([[s * 3, byy + 2], [s * 7, byy + 15], [s * 11, byy + 13], [s * 5, byy + 2]], "$bow")
    r.poly([[9, byy + 1], [14, byy - 2], [14.5, byy + 2], [11, byy + 6]], "$bow.shade", stroke="none")
    r.ellipse(0, byy, 4.5, 5, "$bow")
    part(r, J, "arm_r")
    a, b = (-P["sx"], P["sy"]), arm_end(P, -1)
    r.capsule(list(a), list(b), P["aw"], P["aw"] * 0.92, fill="$fur")
    part(r, J, "grip")


COLOURS = {
    "rounded": {"fur": "#c98a4b", "belly": "#fff3dc", "nose": "#4a2f22", "eye": "#2b2118", "bow": "#e8443a",
                "line": "#5a3414"},
    "simple": {"fur": "#c98a4b", "belly": "#f6dcb4", "nose": "#4a2f22", "eye": "#2b2118", "bow": "#e8443a",
               "line": "#7d5226"},
    "professional": {"fur": "#b07a48", "belly": "#e8cfa6", "pad": "#d9b98c", "nose": "#3a2518", "eye": "#262b33",
                     "bow": "#c94a3f", "line": "#4a2e1c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
H_CM = 35.0


def _body(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Teddy bear", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm={"h": H_CM, "w": 30.0}, **META)
    DRAW[style](r, J, P)
    r.ground()
    from outis_anim import bounds
    x0, y0, x1, y1 = bounds(r.shapes())
    r.data["asset"]["size_cm"] = {"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0), 1)}
    r.state("plain", {"arm_r": 0, "arm_l": 0})
    r.state("arms_up", {"arm_r": 120, "arm_l": -120})
    r.state("wave", {"arm_r": 105, "arm_l": 0})
    return r


def build(style: str) -> Rig:
    """One style of the teddy bear: the shared skeleton and metadata, that style's drawing, view, states, face."""
    import _faces
    r = _faces.add(_body(style), style)
    r.view("front", {})  # after the face kit: _faces.add would give the drawn view's own mouth a "front" swap
    g = next(p for p in r.data["parts"] if p["id"] == "grip")["joint"]
    r.wear("hand_r", "centre", fit="held", spot=g)
    r.data["description"] = (
        f"{style.capitalize()} plush teddy bear sitting face-on: golden-brown fur, round ears with cream insides, a "
        "cream muzzle with a dark brown nose and a stitched mouth, dark button eyes, a cream belly patch, stubby legs "
        "stuck out towards the viewer with cream paw pads, and a red ribbon bow at the neck. Arms arm_r (viewer's "
        "left) / arm_l turn at the shoulders; states plain, arms_up (raised for a hug), wave (the near arm waves); "
        "default motion sway (it rocks gently). Its own face parts (eye_r, brow_r, mouth) blink, smile and talk. "
        + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "teddy_bear"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"teddy_bear-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
