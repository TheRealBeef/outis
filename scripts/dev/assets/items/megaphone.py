#!/usr/bin/env python3
"""Megaphone in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: red flared cone, cream mouthpiece at the narrow end, cream bell rim with the dark
  inside of the bell at the wide end) + handle (charcoal pistol grip under the cone, behind it) + trigger (in front
  of the grip: pulled in state on) + grip (drawing-less, on the handle: where a hand holds it) + piece_1-3 (sound
  arcs out of the bell, drawn only in state on: ``ripple`` bobs them in turn);
- ``PROPS``: proportions per style (length, mouthpiece, cone, bell, handle);
- ``draw_<style>(r, P, F)``: that style's own shapes, drawn along the megaphone (u from the mouthpiece end to the
  bell, v across it, + = the lower side) and tilted by ``F`` a little up, bell up and right;
- ``build(style)``: skeleton + drawing + metadata + view + states (off, on), grounded with ``r.ground()``.

    python scripts/dev/assets/items/megaphone.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/megaphone.py --style simple --save

Holdable: r.wear("hand_r", "centre") with the ``grip`` part: attach {"to": <person>} puts it in the right hand.
Default motion ripple (items row). Light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import (Rig, bounds, crescent, ellipse_points, even, fillet, shade_split, soft,  # noqa: E402
                        thick)

META = dict(id="megaphone", name="megaphone", emoji="1F4E3", group="objects", subgroup="sound",
            tags=["megaphone", "bullhorn", "loudhailer", "announce", "announcement", "shout", "loud", "sound",
                  "cheer", "protest", "holdable"], kind="object", template="object_rigid", drawn="side",
            main="shell", tier=1, aliases=["bullhorn", "loudhailer", "loud hailer"])

SKELETON = {"body": (None, 0, "body"), "handle": ("body", -1, None), "trigger": ("body", -2, None),
            "grip": ("handle", 1, None),
            "piece_1": ("body", 4, None), "piece_2": ("body", 4, None), "piece_3": ("body", 4, None)}

ANGLE = 8.0
REAL_CM = 34.0

PROPS = {
    "rounded": {"L": 176, "mw": 15, "mu": 20, "c0": 22, "c1": 46, "ub": 146, "R": 62, "ex": 19, "rim": 11,
                "flare": 1.25, "hu": 66, "hl": 50, "hw0": 15, "hw1": 13, "slant": 14,
                "a_w": 9, "a_gap": 26, "a_s": 28, "a_a": 0},
    "simple": {"L": 184, "mw": 13, "mu": 18, "c0": 19, "c1": 44, "ub": 154, "R": 58, "ex": 15, "rim": 9,
               "flare": 1.0, "hu": 70, "hl": 50, "hw0": 13, "hw1": 11, "slant": 14,
               "a_w": 7, "a_gap": 20, "a_s": 23, "a_a": 0},
    "professional": {"L": 200, "mw": 10, "mu": 20, "c0": 15, "c1": 46, "ub": 170, "R": 58, "ex": 13, "rim": 6,
                     "flare": 1.35, "hu": 80, "hl": 52, "hw0": 10, "hw1": 9, "slant": 12,
                     "a_w": 4.5, "a_gap": 14, "a_s": 15, "a_a": 0},
}

COLOURS = {
    "rounded": {"shell": "#e8443a", "rim": "#fff3dc", "inside": "#4a4f5a", "handle": "#5d6470",
                "trigger": "#9aa3ad", "sound": "#fff3dc", "line": "#5a1410"},
    "simple": {"shell": "#e8443a", "rim": "#fff3dc", "inside": "#4a4f5a", "handle": "#5f6570",
               "trigger": "#9aa3ad", "sound": "#fff3dc", "line": "#8c2a22"},
    "professional": {"shell": "#c94a3f", "rim": "#f8efdc", "inside": "#3b3f46", "handle": "#5a5f68",
                     "trigger": "#9b9ea3", "sound": "#f8efdc", "line": "#501d19"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u along the megaphone, v across it, + down) -> rig px, tilted ANGLE (u points a little up)."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)] for u, v in pts]

    def pt(self, u, v=0.0):
        return self([(u, v)])[0]


def hwc(P, u):
    """The cone's half width at u (mouthpiece end -> bell rim start, flaring)."""
    t = max(0.0, min(1.0, (u - P["mu"]) / (P["ub"] - P["mu"])))
    return P["c0"] + (P["c1"] - P["c0"]) * t ** P["flare"]


def cone_local(P, n=10):
    """The cone (local): from a little inside the mouthpiece to a little inside the rim."""
    us = [P["mu"] - 6 + (P["ub"] + 4 - P["mu"] + 6) * i / n for i in range(n + 1)]
    top = [(u, -hwc(P, u)) for u in us]
    return top + [(u, hwc(P, u)) for u in reversed(us)]


def oc(P):
    """Centre of the bell opening ellipse (local)."""
    return P["L"] - P["ex"], 0.0


def rim_local(P, n=14):
    """The bell rim band (local): from the cone's end flaring to the opening's right half."""
    cu, _ = oc(P)
    out = [(P["ub"] - 2, -P["c1"] - 1)]
    for i in range(n + 1):
        t = -math.pi / 2 + math.pi * i / n
        out.append((cu + P["ex"] * math.cos(t), P["R"] * math.sin(t)))
    out.append((P["ub"] - 2, P["c1"] + 1))
    return out


def mouth_local(P, rad):
    return fillet([(0, -P["mw"]), (P["mu"] + 4, -P["mw"]), (P["mu"] + 4, P["mw"]), (0, P["mw"])],
                  [rad, 0, 0, rad], 5)


def handle_local(P, rad):
    """Pistol grip (local): the top hidden inside the cone, leaning back by ``slant``, a rounded foot."""
    top_v = hwc(P, P["hu"]) - 10
    a = math.radians(P["slant"])
    bu, bv = P["hu"] - (P["hl"] + 10) * math.sin(a), top_v + (P["hl"] + 10) * math.cos(a)
    nx, ny = math.cos(a), math.sin(a)
    return fillet([(P["hu"] - P["hw0"], top_v), (P["hu"] + P["hw0"], top_v),
                   (bu + P["hw1"] * nx, bv + P["hw1"] * ny), (bu - P["hw1"] * nx, bv - P["hw1"] * ny)],
                  [0, 0, rad, rad], 6)


def trigger_local(P, rad):
    """Trigger (local): a short tab hanging from the cone in front of the grip."""
    u0 = P["hu"] + P["hw0"] + 2
    v0 = hwc(P, u0) - 6
    h = P["hl"] * 0.42
    w = P["hw0"] * 0.75
    return fillet([(u0 - 1, v0), (u0 + w, v0), (u0 + w * 0.7, v0 + h), (u0 - 1, v0 + h * 0.92)],
                  [0, 0, rad, rad], 5)


def arc_centre(P):
    cu, _ = oc(P)
    return cu - P["R"] * 1.4, 0.0


def arc_line(P, k, n=9):
    """Sound arc k (1-3), local: bulging right, past the bell."""
    cu, cv = arc_centre(P)
    rad = P["R"] * 1.4 + P["ex"] + P["a_gap"] + (k - 1) * P["a_s"]
    a = math.degrees(math.asin(min(0.95, P["R"] * (0.6 + 0.14 * (k - 1)) / rad)))
    return [(cu + rad * math.cos(math.radians(-a + 2 * a * i / (n - 1))),
             cv + rad * math.sin(math.radians(-a + 2 * a * i / (n - 1)))) for i in range(n)]


def joints(P, F):
    a = math.radians(P["slant"])
    gu = P["hu"] - (hwc(P, P["hu"]) * 0 + P["hl"] * 0.45) * math.sin(a)
    gv = hwc(P, P["hu"]) + P["hl"] * 0.45 * math.cos(a)
    u0 = P["hu"] + P["hw0"] + 2
    j = {"body": F.pt(P["L"] * 0.5, 0), "handle": F.pt(P["hu"], hwc(P, P["hu"]) - 4),
         "trigger": F.pt(u0 + 2, hwc(P, u0) - 3), "grip": F.pt(gu, gv)}
    for k in (1, 2, 3):
        pts = arc_line(P, k)
        j[f"piece_{k}"] = F.pt(*pts[len(pts) // 2])
    return j


J_CUR: dict = {}


def part(r, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J_CUR[pid]), parent=parent, std=std, z=z)


def arcs(r, P, F, one):
    """The three sound arcs, each its own part (ripple bobs them in turn), drawn only in drawing "wave"."""
    for k in (1, 2, 3):
        part(r, f"piece_{k}")
        r.draw("wave")
        one(F(arc_line(P, k)))
        r.draw()


def grip_parts(r, P, F, draw_handle, draw_trigger):
    part(r, "trigger")
    draw_trigger()
    part(r, "handle")
    draw_handle()
    part(r, "grip")


def draw_rounded(r, P, F):
    part(r, "body")
    r.poly(F(soft(cone_local(P), 8, 40)), "$shell", smooth=True)
    r.poly(F(soft(mouth_local(P, 9), 4, 20)), "$rim", smooth=True)
    r.poly(F(soft(rim_local(P), 6, 34)), "$rim", smooth=True)
    cu, cv = oc(P)
    x, y = F.pt(cu + 2, cv)
    r.ellipse(x, y, P["ex"] - P["rim"] * 0.45, P["R"] - P["rim"], "$inside", rotate=-ANGLE, stroke="none")
    us = [P["mu"] + 6 + (P["ub"] - 8 - P["mu"] - 6) * i / 8 for i in range(9)]
    band = [(u, hwc(P, u) * 0.38) for u in us] + [(u, hwc(P, u) - 6) for u in reversed(us)]
    r.poly(F(soft(band, 6, 28)), "$shell.shade", smooth=True, stroke="none")

    def handle():
        r.poly(F(soft(handle_local(P, 11), 5, 26)), "$handle", smooth=True)

    def trig():
        r.poly(F(soft(trigger_local(P, 5), 3, 16)), "$trigger", smooth=True)

    grip_parts(r, P, F, handle, trig)
    arcs(r, P, F, lambda pts: r.poly(thick(pts, P["a_w"]), "$sound"))


def draw_simple(r, P, F):
    part(r, "body")
    cone = F(fillet(cone_local(P, 2), 3, 3))
    r.poly(cone, "$shell")
    lit, dark = shade_split(cone, F.pt(P["mu"] - 10, hwc(P, P["mu"]) * 0.1), F.pt(P["ub"] + 10, P["c1"] * 0.42),
                            least=6)
    for pc in ([dark] if dark and isinstance(dark[0][0], (int, float)) else dark or []):
        r.poly([list(p) for p in pc], "$shell.shade", stroke="none")
    r.poly(F(mouth_local(P, 3)), "$rim")
    rim = F(fillet(rim_local(P, 6), 2, 3))
    r.poly(rim, "$rim")
    cu, cv = oc(P)
    ins = [(cu + 1.5 + (P["ex"] - P["rim"] * 0.5) * math.cos(math.tau * (i + 0.5) / 10),
            cv + (P["R"] - P["rim"]) * math.sin(math.tau * (i + 0.5) / 10)) for i in range(10)]
    r.poly(F(ins), "$inside", stroke="none")

    def handle():
        r.poly(F(handle_local(P, 3)), "$handle")

    def trig():
        r.poly(F(trigger_local(P, 2)), "$trigger")

    grip_parts(r, P, F, handle, trig)
    arcs(r, P, F, lambda pts: r.poly(thick(pts[::2], P["a_w"], join="mitre", cap="butt"), "$sound"))


def draw_professional(r, P, F):
    part(r, "body")
    r.poly(F(even(fillet(cone_local(P, 14), 2, 3), 3)), "$shell", smooth=True)
    us = [P["mu"] + 2 + (P["ub"] - P["mu"]) * i / 10 for i in range(11)]
    r.poly(F([(u, hwc(P, u) * 0.45) for u in us] + [(u, hwc(P, u) - 1.4) for u in reversed(us)]),
           "$shell.shade", stroke="none")
    gl = [P["mu"] + 18 + (P["ub"] - P["mu"] - 40) * i / 8 for i in range(9)]
    r.poly(F([(u, -hwc(P, u) * 0.72) for u in gl] + [(u, -hwc(P, u) * 0.56) for u in reversed(gl)]),
           "$shell.light", stroke="none")
    r.poly(F(even(mouth_local(P, 5), 2)), "$rim", smooth=True)
    r.poly(F(even(rim_local(P, 18), 3)), "$rim", smooth=True)
    cu, cv = oc(P)
    x, y = F.pt(cu + 1.5, cv)
    r.ellipse(x, y, P["ex"] - P["rim"] * 0.5, P["R"] - P["rim"], "$inside", rotate=-ANGLE, stroke="none")
    r.poly(crescent(x, y, P["ex"] - P["rim"] * 0.5 - 1, P["R"] - P["rim"] - 1, 200, 320, 4, rotate=-ANGLE),
           "#555a63", smooth=True, stroke="none")

    def handle():
        r.poly(F(even(handle_local(P, 7), 2)), "$handle", smooth=True)
        a = math.radians(P["slant"])
        top_v = hwc(P, P["hu"]) + 2
        nx, ny = math.cos(a), math.sin(a)
        d0, d1 = 4, P["hl"] - 14
        pts = [(P["hu"] - d * math.sin(a), top_v + d * math.cos(a)) for d in (d0, d1)]
        r.poly(F([(pts[0][0] + (P["hw0"] - 2.5) * nx, pts[0][1] + (P["hw0"] - 2.5) * ny),
                  (pts[0][0] + P["hw0"] * 0.3 * nx, pts[0][1] + P["hw0"] * 0.3 * ny),
                  (pts[1][0] + P["hw1"] * 0.3 * nx, pts[1][1] + P["hw1"] * 0.3 * ny),
                  (pts[1][0] + (P["hw1"] - 2.5) * nx, pts[1][1] + (P["hw1"] - 2.5) * ny)]),
               "$handle.shade", stroke="none")

    def trig():
        r.poly(F(trigger_local(P, 2)), "$trigger")

    grip_parts(r, P, F, handle, trig)
    arcs(r, P, F, lambda pts: r.poly(thick(pts, P["a_w"]), "$sound"))


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    """One style of the megaphone: the shared skeleton and metadata, that style's drawing, view and states."""
    global J_CUR
    P = PROPS[style]
    F = Frame()
    J_CUR = joints(P, F)
    r = Rig("Megaphone", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, P, F)
    r.view("side", {})
    arcs_on = {f"piece_{i}": {"swap": "wave"} for i in (1, 2, 3)}
    arcs_off = {f"piece_{i}": {"swap": "plain"} for i in (1, 2, 3)}
    r.state("off", {"trigger": {"rotate": 0}, **arcs_off})
    r.state("on", {"trigger": {"rotate": 14}, **arcs_on})
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_CM / P["L"]
    r.asset(size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": round(2 * P["R"] * k, 1)})
    look = {"rounded": "chunky toy", "simple": "crisp cut-card", "professional": "clean real-ratio"}
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} {look[style]} handheld megaphone seen from the side, bell up and right: a red flared "
        "cone with a cream mouthpiece and a cream bell rim round the dark opening, a charcoal pistol grip with a "
        "trigger under the cone; states off and on (trigger pulled, three sound arcs out of the bell that the "
        "ripple clip bobs in turn). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "megaphone"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"megaphone-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
