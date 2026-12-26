#!/usr/bin/env python3
""""video_game" (a game controller) in every style (rounded, simple, professional) from one shared structure
(the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the shell with two handle grips, a darker underside edge, start / select pills) +
  bumper (shoulder buttons peeking over the top edge, behind the shell) + dpad (the cross, pressed in "playing") +
  stick_l / stick_r (thumbsticks; the left one pushed in "playing") + piece_1-4 (the four face buttons: ripple
  presses them in turn; piece_1 pressed in "playing") + grip (drawing-less, on the left handle: where a hand holds
  it), the same in every style;
- ``PROPS``: proportions per style (shell, edge depth, grips, controls);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded overlapping soft blobs, simple straight-sided
  card with chord shades and faceted buttons, professional real-ratio contour with a gloss streak);
- ``build(style)``: skeleton + drawing + metadata + the side view + states (idle, playing).

    python scripts/dev/assets/items/video_game.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/video_game.py --style simple --save

Drawn side = the face it is known by (seen from above, grips down). Rig coords: y down, ground at y 0, x 0 under
the centre; light from the top left. Holdable: r.wear("hand_r", "centre") with the ``grip`` part. Default motion
shake (rumble, items row).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, spline, in_px  # noqa: E402

REAL_W_CM = 15.5
META = dict(id="video_game", name="video game", emoji="1F3AE", group="activities", subgroup="game",
            tags=["video game", "game controller", "gamepad", "controller", "joypad", "console", "gaming", "play",
                  "holdable"], kind="object", template="object_rigid", drawn="side", main="case", tier=1,
            aliases=["game controller", "gamepad", "joypad", "controller"])

SKELETON = {"body": (None, 0, "body"), "bumper": ("body", -1, None), "dpad": ("body", 2, None),
            "stick_l": ("body", 2, None), "stick_r": ("body", 2, None),
            "piece_1": ("body", 3, None), "piece_2": ("body", 3, None), "piece_3": ("body", 3, None),
            "piece_4": ("body", 3, None)}

PROPS = {
    "rounded": {"W": 184, "H": 112, "e": 9, "dp": (-0.27, 0.66), "da": 6.5, "dl": 17, "bt": (0.27, 0.66),
                "bo": 15, "br": 7.5, "st": 0.12, "sy": 0.42, "sr": 14, "sc": 9, "bw": 21, "bh": 6},
    "simple": {"W": 188, "H": 112, "e": 8, "dp": (-0.27, 0.65), "da": 6, "dl": 16, "bt": (0.27, 0.65),
               "bo": 15, "br": 7.5, "st": 0.12, "sy": 0.44, "sr": 13, "sc": 8.5, "bw": 26, "bh": 9},
    "professional": {"W": 194, "H": 116, "e": 6, "dp": (-0.27, 0.63), "da": 4.5, "dl": 12.5, "bt": (0.28, 0.63),
                     "bo": 12, "br": 5.6, "st": 0.13, "sy": 0.42, "sr": 11, "sc": 7.5, "bw": 24, "bh": 7},
}

BUTTONS = {"piece_1": (0, 1, "$green"), "piece_2": (1, 0, "$red"), "piece_3": (-1, 0, "$blue"),
           "piece_4": (0, -1, "$yellow")}


def face_y(P, s):
    """y of a height share s on the face (0 = face bottom, 1 = face top); the face sits e above the ground."""
    return -P["e"] - P["H"] * s


def joints(P):
    W = P["W"]
    j = {"body": (0.0, face_y(P, 0.5)), "bumper": (0.0, face_y(P, 1.0)),
         "dpad": (P["dp"][0] * W, face_y(P, P["dp"][1])),
         "stick_l": (-P["st"] * W, face_y(P, P["sy"])), "stick_r": (P["st"] * W, face_y(P, P["sy"]))}
    bx, by = P["bt"][0] * W, face_y(P, P["bt"][1])
    for pid, (dx, dy, _) in BUTTONS.items():
        j[pid] = (bx + dx * P["bo"], by + dy * P["bo"])
    return j


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def cross(cx, cy, a, l):
    return [[cx - a, cy - l], [cx + a, cy - l], [cx + a, cy - a], [cx + l, cy - a], [cx + l, cy + a],
            [cx + a, cy + a], [cx + a, cy + l], [cx - a, cy + l], [cx - a, cy + a], [cx - l, cy + a],
            [cx - l, cy - a], [cx - a, cy - a]]


def facets(cx, cy, rad, n, rot=0.0):
    return [[cx + rad * math.cos(math.radians(rot + 360 * i / n)), cy + rad * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def shifted(pts, dy):
    return [[x, y + dy] for x, y in pts]


def pills(r, J, P, draw_pill):
    """Start / select: two small pills either side of the centre line, above the sticks."""
    W = P["W"]
    y = face_y(P, 0.72)
    for s in (-1, 1):
        draw_pill(s * W * 0.075, y)


def buttons(r, J, P, draw_button, draw_down):
    for pid, (_, _, fill) in BUTTONS.items():
        part(r, J, pid)
        x, y = J[pid]
        draw_button(x, y, fill)
        if pid == "piece_1":
            r.draw("down")
            draw_down(x, y, fill)
            r.draw()


def rounded_shell(r, P, dy, fill, stroke=None):
    W, H = P["W"], P["H"]
    kw = {} if stroke is None else {"stroke": stroke}
    top, bot = face_y(P, 1.0) + dy, face_y(P, 0.38) + dy
    r.rrect(-W * 0.39, top, W * 0.78, bot - top, H * 0.27, fill, **kw)
    for s in (-1, 1):
        r.ellipse(s * W * 0.31, face_y(P, 0.34) + dy, W * 0.165, H * 0.32, fill, rotate=s * -24, **kw)


def draw_rounded(r, J, P):
    W = P["W"]
    part(r, J, "bumper")
    by = face_y(P, 1.0)
    for s in (-1, 1):
        r.rrect(s * W * 0.23 - P["bw"], by - P["bh"], 2 * P["bw"], P["bh"] + 12, 7, "$bumper")
    part(r, J, "body")
    rounded_shell(r, P, P["e"], "$case.shade")
    rounded_shell(r, P, 0, "$case")
    pills(r, J, P, lambda x, y: r.capsule([x - 6, y], [x + 6, y], 3.4, fill="$pill", stroke="none"))
    part(r, J, "dpad")
    dx, dy = J["dpad"]
    dp = even(fillet(cross(dx, dy, P["da"], P["dl"]), 3.5), 2.5)
    r.poly(dp, "$dark", smooth=True, stroke="none")
    r.draw("down")
    r.poly(dp, "$dark", smooth=True, stroke="none")
    r.poly(even(fillet([[dx + P["da"] + 1, dy - P["da"]], [dx + P["dl"], dy - P["da"]], [dx + P["dl"], dy + P["da"]],
                        [dx + P["da"] + 1, dy + P["da"]]], 2.5), 2), "$cap", smooth=True, stroke="none")
    r.draw()
    for sid in ("stick_l", "stick_r"):
        part(r, J, sid)
        x, y = J[sid]
        r.circle(x, y, P["sr"], "$dark", stroke="none")
        r.circle(x, y, P["sc"], "$cap", stroke="none")
    buttons(r, J, P, lambda x, y, f: r.circle(x, y, P["br"], f, stroke="none"),
            lambda x, y, f: r.circle(x, y + 1, P["br"] * 0.8, f + ".shade", stroke="none"))


def simple_outline(P):
    W, H = P["W"], P["H"]
    half = [(0.0, 1.0), (0.36, 1.0), (0.47, 0.88), (0.5, 0.5), (0.47, 0.06), (0.4, 0.0), (0.29, 0.0),
            (0.2, 0.3), (0.1, 0.36)]
    pts = [[x * W, face_y(P, y)] for x, y in half[1:]]
    pts += [[-x * W, face_y(P, y)] for x, y in reversed(half[1:])]
    return fillet(pts, 5, 3)


def chorded(r, pts, fill, a, b, stroke="none"):
    """A fill with its lower-right chord piece in the fill's shade tone."""
    if stroke == "none":
        r.poly(pts, fill, stroke="none")
    else:
        r.poly(pts, fill)
    _, dark = shade_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, fill + ".shade", stroke="none")


def draw_simple(r, J, P):
    W = P["W"]
    part(r, J, "bumper")
    by = face_y(P, 1.0)
    for s in (-1, 1):
        x0 = s * W * 0.27 - P["bw"]
        r.poly(fillet([[x0, by + 8], [x0 + 4, by - P["bh"]], [x0 + 2 * P["bw"] - 4, by - P["bh"]],
                       [x0 + 2 * P["bw"], by + 8]], 3, 2), "$bumper")
    part(r, J, "body")
    face = simple_outline(P)
    r.poly(shifted(face, P["e"]), "$case.shade")
    r.poly(face, "$case")
    _, dark = shade_split(face, (W * 0.06, 2), (W * 0.56, face_y(P, 0.62)), least=4)
    if dark:
        r.poly(dark, "$case.shade", stroke="none")
    pills(r, J, P, lambda x, y: r.poly(fillet([[x - 8, y - 3], [x + 8, y - 3], [x + 8, y + 3], [x - 8, y + 3]], 2.5, 2),
                                        "$pill", stroke="none"))
    part(r, J, "dpad")
    dx, dy = J["dpad"]
    r.poly(cross(dx, dy, P["da"], P["dl"]), "$dark", stroke="none")
    r.draw("down")
    r.poly(cross(dx, dy, P["da"], P["dl"]), "$dark", stroke="none")
    r.poly([[dx + P["da"] + 1, dy - P["da"]], [dx + P["dl"], dy - P["da"]], [dx + P["dl"], dy + P["da"]],
            [dx + P["da"] + 1, dy + P["da"]]], "$cap", stroke="none")
    r.draw()
    for sid in ("stick_l", "stick_r"):
        part(r, J, sid)
        x, y = J[sid]
        r.poly(facets(x, y, P["sr"], 8, 22.5), "$dark", stroke="none")
        chorded(r, facets(x, y, P["sc"], 8, 22.5), "$cap", (x - P["sc"], y + P["sc"] * 0.5),
                (x + P["sc"], y - P["sc"] * 0.3))
    buttons(r, J, P, lambda x, y, f: r.poly(facets(x, y, P["br"], 8, 22.5), f, stroke="none"),
            lambda x, y, f: r.poly(facets(x, y + 1, P["br"] * 0.8, 8, 22.5), f + ".shade", stroke="none"))


def pro_outline(P):
    W, H = P["W"], P["H"]
    half = [(0.0, 1.0), (0.3, 0.99), (0.44, 0.9), (0.5, 0.62), (0.49, 0.2), (0.43, 0.01), (0.34, 0.03),
            (0.24, 0.26), (0.12, 0.34)]
    ctrl = [[x * W, face_y(P, y)] for x, y in half]
    ctrl += [[-x * W, face_y(P, y)] for x, y in reversed(half[1:])]
    return spline(ctrl, per=6)


def draw_professional(r, J, P):
    W, H = P["W"], P["H"]
    part(r, J, "bumper")
    by = face_y(P, 1.0)
    for s in (-1, 1):
        cx = s * W * 0.29
        r.poly(fillet([[cx - P["bw"], by + 8], [cx - P["bw"] + 3, by - P["bh"]], [cx + P["bw"] - 3, by - P["bh"]],
                       [cx + P["bw"], by + 8]], 3, 3), "$bumper")
    part(r, J, "body")
    face = pro_outline(P)
    r.poly(shifted(face, P["e"]), "$case.shade")
    r.poly(face, "$case")
    r.poly([[-W * 0.36, face_y(P, 0.93)], [-W * 0.14, face_y(P, 0.97)], [-W * 0.15, face_y(P, 0.92)],
            [-W * 0.37, face_y(P, 0.88)]], "$case.light", stroke="none")
    for s in (-1, 1):
        x, y = s * P["st"] * W, face_y(P, P["sy"])
        r.circle(x, y, P["sr"] + 3, "$case.shade", stroke="none")
    pills(r, J, P, lambda x, y: r.capsule([x - 5, y], [x + 5, y], 2.6, fill="$pill"))
    r.circle(0, face_y(P, 0.84), 6, "$pill")
    part(r, J, "dpad")
    dx, dy = J["dpad"]
    dp = fillet(cross(dx, dy, P["da"], P["dl"]), 1.5, 2)
    r.circle(dx, dy, P["dl"] + 3, "$case.shade", stroke="none")
    r.poly(dp, "$dark")
    r.draw("down")
    r.circle(dx, dy, P["dl"] + 3, "$case.shade", stroke="none")
    r.poly(dp, "$dark")
    r.poly([[dx + P["da"] + 1, dy - P["da"] + 1], [dx + P["dl"] - 1, dy - P["da"] + 1],
            [dx + P["dl"] - 1, dy + P["da"] - 1], [dx + P["da"] + 1, dy + P["da"] - 1]], "$cap", stroke="none")
    r.draw()
    for sid in ("stick_l", "stick_r"):
        part(r, J, sid)
        x, y = J[sid]
        r.circle(x, y, P["sr"], "$dark")
        r.circle(x, y, P["sc"], "$cap", stroke="none")
        r.ellipse(x - P["sc"] * 0.35, y - P["sc"] * 0.4, P["sc"] * 0.42, P["sc"] * 0.2, "$cap.light", rotate=-25,
                  stroke="none")
    buttons(r, J, P, lambda x, y, f: r.circle(x, y, P["br"], f),
            lambda x, y, f: r.circle(x, y + 0.8, P["br"] * 0.82, f + ".shade"))


COLOURS = {
    "rounded": {"case": "#9aa3ad", "bumper": "#5d636e", "dark": "#4a4f5a", "cap": "#7d838e", "pill": "#dde2e8",
                "green": "#5cc46a", "red": "#e8443a", "blue": "#3d8bff", "yellow": "#ffd23f", "line": "#2b3038"},
    "simple": {"case": "#9aa3ad", "bumper": "#5d636e", "dark": "#4a4f5a", "cap": "#7d838e", "pill": "#dde2e8",
               "green": "#5cc46a", "red": "#e8443a", "blue": "#3d8bff", "yellow": "#ffd23f", "line": "#4a515c"},
    "professional": {"case": "#9b9ea3", "bumper": "#5d636e", "dark": "#555a63", "cap": "#6b717b", "pill": "#d6dade",
                     "green": "#4e9a58", "red": "#c94a3f", "blue": "#3a7cc4", "yellow": "#e2b843",
                     "line": "#3c3f44"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}

def build(style: str) -> Rig:
    """One style of the video game controller: the shared skeleton and metadata, that style's drawing, view and
    states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Video game", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("idle", {"piece_1": {"swap": "plain"}, "dpad": {"swap": "plain"}, "stick_l": {"x": 0}})
    r.state("playing", {"piece_1": {"swap": "down"}, "dpad": {"swap": "down"}, "stick_l": {"x": in_px(4)}})
    bx0, _, _, by1 = bounds(r.shapes())
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    sx, sy = x0 - bx0, y1 - by1
    k = REAL_W_CM / (x1 - x0)
    meta = dict(META)
    meta["size_cm"] = {"h": round((y1 - y0) * k, 1), "w": REAL_W_CM, "d": 6}
    r.asset(style=style, **meta)
    r.wear("hand_r", "centre", fit="held", spot=(-P["W"] * 0.31 + sx, face_y(P, 0.3) + sy))
    look = {"rounded": "chunky toy", "simple": "crisp cut-card", "professional": "clean real-ratio"}
    r.data["description"] = (
        f"{style.capitalize()} {look[style]} video game controller seen from above, grips down: a grey gamepad with "
        "charcoal shoulder bumpers, a d-pad on the left, two thumbsticks, four green / red / blue / yellow face "
        "buttons (piece_1-4: ripple presses them in turn) and start / select pills; default motion shake (rumble); "
        "states idle and playing (a button and the d-pad pressed, the left stick pushed). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "video_game"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"video_game-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
