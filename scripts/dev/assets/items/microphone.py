#!/usr/bin/env python3
"""Microphone in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the handheld mic, one piece: tapered charcoal handle, silver collar ring, silver ball
  grille with a darker mesh) + grip (drawing-less, on the handle: where a hand holds it) + led (the on-air light
  on the handle's switch plate: dark when off, red when on);
- ``PROPS``: proportions per style (mic length, ball radius, handle half widths, collar);
- ``draw_<style>(r, P, F)``: that style's own shapes, drawn along the mic (u from the handle end to the ball tip,
  v across it, + = the lower-right side) and turned by ``F`` to lean 40 degrees, ball up and right;
- ``build(style)``: skeleton + drawing + metadata + view + states (off, on), grounded with ``r.ground()``.

    python scripts/dev/assets/items/microphone.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/microphone.py --style simple --save

Holdable: a person holds it by the ``grip`` part in the right hand: attach {"to": <person>, "part": "hand_r",
"point": "centre", "at": [<grip offset>]} (the description names the grip's offset from the anchor in rig px).
Default motion sway (items row). Light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, crescent, ellipse_points, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="microphone", name="microphone", emoji="1F3A4", group="objects", subgroup="music",
            tags=["microphone", "mic", "sing", "singing", "karaoke", "music", "voice", "speech", "podcast",
                  "holdable"], kind="object", template="object_rigid", drawn="side", main="handle", tier=1,
            aliases=["mic", "karaoke"])

SKELETON = {"body": (None, 0, "body"), "grip": ("body", 1, None), "led": ("body", 2, None)}

ANGLE = 40.0
REAL_CM = 19.0

PROPS = {
    "rounded": {"L": 176, "R": 40, "hb": 15, "ht": 21, "c0": 96, "c1": 112, "hc": 27, "su": 13, "sv": 8.5,
                "lr": 4.5, "rad": 13},
    "simple": {"L": 184, "R": 35, "hb": 13, "ht": 18, "c0": 104, "c1": 120, "hc": 24, "su": 12, "sv": 7.5,
               "lr": 4, "rad": 3},
    "professional": {"L": 196, "R": 28, "hb": 10, "ht": 14.5, "c0": 124, "c1": 140, "hc": 19, "su": 10,
                     "sv": 6, "lr": 3, "rad": 4},
}

COLOURS = {
    "rounded": {"handle": "#717987", "metal": "#b8c4d2", "collar": "#8592a3", "mesh": "#7d8896", "plate": "#3f444c",
                "led_off": "#8a6a6a", "led": "#ff3b30", "line": "#2f3a48"},
    "simple": {"handle": "#6b727e", "metal": "#b8c4d2", "mesh": "#848e9b", "plate": "#40454d",
               "led_off": "#8c7070", "led": "#e8443a", "line": "#353a43"},
    "professional": {"handle": "#555a63", "metal": "#c4cad1", "mesh": "#878e98", "plate": "#3b3f46",
                     "led_off": "#86686a", "led": "#e0453a", "line": "#22252a"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u along the mic, v across it) -> rig px, turned to ANGLE (u points up and right)."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)] for u, v in pts]

    def pt(self, u, v=0.0):
        return self([(u, v)])[0]


def joints(P, F):
    return {"body": F.pt(P["c0"], 0), "grip": F.pt(P["c0"] * 0.36, 0), "led": F.pt(P["c0"] * 0.7, 0)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def hw(P, u):
    """The handle's half width at u (straight taper from the end to the collar)."""
    return P["hb"] + (P["ht"] - P["hb"]) * max(0.0, min(1.0, u / P["c0"]))


def handle_local(P, rad):
    """The handle (local): the end at u 0, up to a little inside the collar; end corners rounded by ``rad``."""
    u1 = P["c0"] + 4
    return fillet([(0, -P["hb"]), (u1, -hw(P, u1)), (u1, hw(P, u1)), (0, P["hb"])], [rad, 0, 0, rad], 6)


def ball_c(P):
    return P["L"] - P["R"], 0.0


def mesh_lines(P, inset, step, width):
    """Diagonal lattice lines over the ball (local), each a slim quad; clip them to the ball window yourself."""
    cu, cv = ball_c(P)
    R = P["R"] - inset
    out = []
    for sgn in (1, -1):
        k = -R * 1.5
        while k <= R * 1.5:
            a = (cu + k - sgn * R * 1.6, cv - R * 1.6)
            b = (cu + k + sgn * R * 1.6, cv + R * 1.6)
            dx, dy = b[0] - a[0], b[1] - a[1]
            d = math.hypot(dx, dy)
            nx, ny = -dy / d * width / 2, dx / d * width / 2
            out.append([(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny),
                        (a[0] - nx, a[1] - ny)])
            k += step
    return out


def draw_rounded(r, P, F):
    part(r, J_CUR, "body")
    r.poly(F(even(handle_local(P, P["rad"]), 4)), "$handle", smooth=True)
    u0, u1 = 10, P["c0"] - 2
    band = [(u0, hw(P, u0) * 0.35), (u1, hw(P, u1) * 0.35), (u1, hw(P, u1) - 4), (u0, hw(P, u0) - 4)]
    r.poly(F(even(fillet(band, 4, 4), 3)), "$handle.shade", smooth=True, stroke="none")
    cu, cv = ball_c(P)
    bx, by = F.pt(cu, cv)
    r.circle(bx, by, P["R"], "$metal")
    r.poly(crescent(bx, by, P["R"] - 4, P["R"] - 4, -10, 140, 11), "$metal.shade", smooth=True, stroke="none")
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            if abs(i) + abs(j) > 1 and (i, j) != (1, 1):
                continue
            x, y = F.pt(cu + i * P["R"] * 0.4, cv + j * P["R"] * 0.4)
            r.circle(x, y, 3.6, "$mesh", stroke="none")
    col = [(P["c0"], -P["hc"]), (P["c1"], -P["hc"]), (P["c1"], P["hc"]), (P["c0"], P["hc"])]
    r.poly(F(even(fillet(col, 7, 5), 3)), "$collar", smooth=True)
    r.poly(F(even(fillet([(P["c0"] + 3, P["hc"] * 0.3), (P["c1"] - 3, P["hc"] * 0.3), (P["c1"] - 3, P["hc"] - 4),
                          (P["c0"] + 3, P["hc"] - 4)], 3, 3), 2)), "$collar.shade", smooth=True, stroke="none")
    plate(r, P, F, 5)
    part(r, J_CUR, "grip")
    led(r, P, F)


def plate(r, P, F, plate_r):
    """The switch plate on the handle (body drawing, stroke none)."""
    uc, su, sv = P["c0"] * 0.7, P["su"], P["sv"]
    r.poly(F(fillet([(uc - su, -sv), (uc + su, -sv), (uc + su, sv), (uc - su, sv)], plate_r, 4)), "$plate",
           stroke="none")


def led(r, P, F, gloss=False):
    """The led part: plain = off, ``on`` = red."""
    uc, su = P["c0"] * 0.7, P["su"]
    part(r, J_CUR, "led")
    x, y = F.pt(uc + su * 0.35, 0)
    r.circle(x, y, P["lr"], "$led_off", stroke="none")
    r.draw("on")
    r.circle(x, y, P["lr"], "$led", stroke="none")
    if gloss:
        gx, gy = F.pt(uc + su * 0.35 + P["lr"] * 0.35, -P["lr"] * 0.35)
        r.circle(gx, gy, max(1.0, P["lr"] * 0.35), "#ffffff", stroke="none")
    r.draw()


def draw_simple(r, P, F):
    part(r, J_CUR, "body")
    hl = F(handle_local(P, P["rad"]))
    r.poly(hl, "$handle")
    lit, dark = shade_split(hl, F.pt(-10, hw(P, 0) * 0.3), F.pt(P["c0"] + 20, hw(P, P["c0"]) * 0.3), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$handle.shade", stroke="none")
    cu, cv = ball_c(P)
    R = P["R"]
    facets = [(cu + R * math.cos(math.tau * (i + 0.5) / 12), cv + R * math.sin(math.tau * (i + 0.5) / 12))
              for i in range(12)]
    ball = F(facets)
    r.poly(ball, "$metal")
    win = F([(cu + (R - 6) * math.cos(math.tau * (i + 0.5) / 12), cv + (R - 6) * math.sin(math.tau * (i + 0.5) / 12))
             for i in range(12)])
    for q in mesh_lines(P, 0, R * 0.55, 3.2):
        c = clip(F(q), win)
        if c:
            r.poly([list(p) for p in c], "$mesh", stroke="none")
    lit, dark = shade_split(ball, F.pt(cu - R * 1.2, R * 0.28), F.pt(cu + R * 1.2, R * 0.28), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$metal.shade", stroke="none")
    col = F(fillet([(P["c0"], -P["hc"]), (P["c1"], -P["hc"]), (P["c1"], P["hc"]), (P["c0"], P["hc"])], 2.5, 3))
    r.poly(col, "$metal")
    lit, dark = shade_split(col, F.pt(P["c0"] - 5, P["hc"] * 0.35), F.pt(P["c1"] + 5, P["hc"] * 0.35), least=5)
    if dark:
        r.poly([list(p) for p in dark], "$metal.shade", stroke="none")
    plate(r, P, F, 1.5)
    part(r, J_CUR, "grip")
    led(r, P, F)


def draw_professional(r, P, F):
    part(r, J_CUR, "body")
    hl = F(even(handle_local(P, P["rad"]), 3))
    r.poly(hl, "$handle", smooth=True)
    u0, u1 = 6, P["c0"] - 1
    r.poly(F([(u0, hw(P, u0) * 0.4), (u1, hw(P, u1) * 0.4), (u1, hw(P, u1) - 1.6), (u0, hw(P, u0) - 1.6)]),
           "$handle.shade", stroke="none")
    r.poly(F([(u0 + 14, -hw(P, u0 + 14) * 0.62), (u1 - 26, -hw(P, u1 - 26) * 0.62),
              (u1 - 30, -hw(P, u1 - 30) * 0.4), (u0 + 16, -hw(P, u0 + 16) * 0.4)]),
           "$handle.light", stroke="none")
    cu, cv = ball_c(P)
    R = P["R"]
    bx, by = F.pt(cu, cv)
    r.circle(bx, by, R, "$metal")
    win = ellipse_points(bx, by, R - 2.5, R - 2.5, 24)
    for q in mesh_lines(P, 0, R * 0.32, 1.6):
        c = clip(F(q), win)
        if c:
            r.poly([list(p) for p in c], "$mesh", stroke="none")
    r.poly(crescent(bx, by, R - 1.5, R - 1.5, -15, 150, 9), "$metal.shade", smooth=True, stroke="none")
    r.ellipse(bx - R * 0.48, by - R * 0.48, R * 0.3, R * 0.12, "$metal.light", rotate=-45, stroke="none")
    col = F(fillet([(P["c0"], -P["hc"]), (P["c1"], -P["hc"]), (P["c1"], P["hc"]), (P["c0"], P["hc"])], 2, 3))
    r.poly(col, "$metal")
    r.poly(F([(P["c0"] + 1, P["hc"] * 0.45), (P["c1"] - 1, P["hc"] * 0.45), (P["c1"] - 1, P["hc"] - 1.2),
              (P["c0"] + 1, P["hc"] - 1.2)]), "$metal.shade", stroke="none")
    r.poly(F([(P["c0"] + 3, -P["hc"] * 0.75), (P["c1"] - 3, -P["hc"] * 0.75), (P["c1"] - 3, -P["hc"] * 0.4),
              (P["c0"] + 3, -P["hc"] * 0.4)]), "$metal.light", stroke="none")
    plate(r, P, F, 1.5)
    part(r, J_CUR, "grip")
    led(r, P, F, gloss=True)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
J_CUR: dict = {}


def build(style: str) -> Rig:
    """One style of the microphone: the shared skeleton and metadata, that style's drawing, view and states."""
    global J_CUR
    P = PROPS[style]
    F = Frame()
    J_CUR = joints(P, F)
    r = Rig("Microphone", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, P, F)
    r.view("side", {})
    r.state("off", {"led": {"swap": "plain"}})
    r.state("on", {"led": {"swap": "on"}})
    dx, dy = r.ground()
    x, y = F.pt(P["c0"] * 0.7 + P["su"] * 0.35, 0)
    r.glow((x + dx, y + dy), P["lr"] * 2.2, COLOURS[style]["led"], states=("on",), rays=0, parent="body", z=3)
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_CM / (P["L"] + 0.0)
    r.asset(size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": round(2 * P["R"] * k, 1)})
    g = next(p for p in r.data["parts"] if p["id"] == "grip")["joint"]
    look = {"rounded": "chunky toy", "simple": "crisp cut-card", "professional": "clean real-ratio"}
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} {look[style]} handheld microphone leaning 40 degrees, ball up and right: a charcoal "
        "tapered handle with a switch plate, a silver collar ring and a silver ball grille with a darker mesh; "
        "states off (dark light) and on (red on-air light). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "microphone"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"microphone-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
