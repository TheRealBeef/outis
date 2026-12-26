#!/usr/bin/env python3
"""Light bulb in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: screw base) + tip (contact tip, on y 0) + screen (the glass globe: lit / off drawings);
- ``PROPS``: proportions per style (globe radius, neck, base size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states on / off.

    python scripts/dev/assets/items/light_bulb.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/light_bulb.py --style simple --save

Styles differ by shape language: rounded = one soft pear hull, chunky rounded base with two shade bands, a soft
shade crescent, no gloss; simple = faceted globe (straight cuts), block base with straight thread strips, one
straight-chord shade; professional = real bulb ratio, smooth contour, filament, hard shade + white gloss streak,
thread bands as shade fills.

Rig coords: y down, ground at y 0 (the contact tip), x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="light_bulb", name="light bulb", emoji="1F4A1", group="objects", subgroup="light & video",
            tags=["light bulb", "bulb", "lamp", "light", "idea", "electric"], kind="object", template="object_rigid",
            size_cm={"h": 11, "w": 6}, drawn="side", main="glass", tier=1, aliases=["bulb", "idea"])

SKELETON = {"body": (None, 0), "screen": ("body", -1), "tip": ("body", -2)}

PROPS = {
    "rounded": {"R": 45, "H": 150, "neck": 27, "base_w": 27, "base_h": 34, "tip_h": 12, "tip_w": 13, "threads": 2},
    "simple": {"R": 46, "H": 150, "neck": 23, "base_w": 23, "base_h": 36, "tip_h": 11, "tip_w": 10, "threads": 3},
    "professional": {"R": 41, "H": 150, "neck": 19, "base_w": 19, "base_h": 36, "tip_h": 10, "tip_w": 8,
                     "threads": 4},
}


def joints(P):
    base_top = -(P["tip_h"] + P["base_h"])
    return {"body": (0, 0), "screen": (0, base_top), "tip": (0, -P["tip_h"]), "globe": (0, -P["H"] + P["R"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid in ("body", "screen") else None, z=z)


def draw_rounded(r, J, P):
    R, H = P["R"], P["H"]
    cx, cy = J["globe"]
    bt = J["screen"][1]
    bw, th = P["base_w"], P["tip_h"]
    part(r, J, "body")
    r.rrect(-bw, bt, bw * 2, P["base_h"] + 2, 10, "$metal")
    for k in range(P["threads"]):
        y = bt + P["base_h"] * (0.33 + 0.36 * k)
        r.capsule([-bw + 5, y], [bw - 5, y], 3.6, 3.6, "$metal.shade", stroke="none")
    part(r, J, "tip")
    r.rrect(-P["tip_w"], -th - 6, P["tip_w"] * 2, th + 6, P["tip_w"] * 0.8, "$tip")
    part(r, J, "screen")
    d = (f"M {-P['neck']} {bt + 6} "
         f"C {-P['neck']} {bt - 10} {-R} {cy + R * 0.55} {-R} {cy} "
         f"C {-R} {cy - R * 0.62} {-R * 0.56} {cy - R} 0 {cy - R} "
         f"C {R * 0.56} {cy - R} {R} {cy - R * 0.62} {R} {cy} "
         f"C {R} {cy + R * 0.55} {P['neck']} {bt - 10} {P['neck']} {bt + 6} Z")
    r.path(d, "$glass")
    r.path(f"M {R * 0.62} {cy - R * 0.62} C {R * 1.02} {cy - R * 0.2} {R * 0.92} {cy + R * 0.5} {R * 0.42} "
           f"{cy + R * 0.86} C {R * 0.5} {cy + R * 0.42} {R * 0.62} {cy - R * 0.1} {R * 0.62} {cy - R * 0.62} Z",
           "$glass.shade", stroke="none")
    r.draw("off")
    r.path(d, "$glass_off")
    r.path(f"M {R * 0.62} {cy - R * 0.62} C {R * 1.02} {cy - R * 0.2} {R * 0.92} {cy + R * 0.5} {R * 0.42} "
           f"{cy + R * 0.86} C {R * 0.5} {cy + R * 0.42} {R * 0.62} {cy - R * 0.1} {R * 0.62} {cy - R * 0.62} Z",
           "$glass_off.shade", stroke="none")
    r.draw()


def simple_glass(P):
    cx, cy = joints(P)["globe"]
    R = P["R"]
    bt = joints(P)["screen"][1]
    pts = []
    for a in range(-135, 136, 27):
        t = math.radians(a)
        pts.append((round(cx + R * math.sin(t), 1), round(cy - R * math.cos(t), 1)))
    return [(-P["neck"], bt + 6), (-P["neck"], bt - 8)] + pts + [(P["neck"], bt - 8), (P["neck"], bt + 6)]


def draw_simple(r, J, P):
    bt = J["screen"][1]
    bw, th, tw = P["base_w"], P["tip_h"], P["tip_w"]
    part(r, J, "body")
    r.rrect(-bw, bt, bw * 2, P["base_h"] + 1, 3, "$metal")
    for k in range(P["threads"]):
        y = bt + P["base_h"] * (0.22 + 0.27 * k)
        r.poly([(-bw + 3, y), (bw - 3, y + 3), (bw - 3, y + 7), (-bw + 3, y + 4)], "$metal.shade", stroke="none")
    part(r, J, "tip")
    r.poly([(-tw, -th - 4), (tw, -th - 4), (tw * 0.7, 0), (-tw * 0.7, 0)], "$tip")
    part(r, J, "screen")
    pts = simple_glass(P)
    r.poly(pts, "$glass")
    right = [p for p in pts[2:-2] if p[0] > P["R"] * 0.5]
    sh = right + [(P["neck"], bt - 8), (P["neck"], bt + 6), (2, bt + 6)]
    r.poly(sh, "$glass.shade", stroke="none")
    r.draw("off")
    r.poly(pts, "$glass_off")
    r.poly(sh, "$glass_off.shade", stroke="none")
    r.draw()


def pro_glass(P):
    cx, cy = joints(P)["globe"]
    R, n = P["R"], P["neck"]
    bt = joints(P)["screen"][1]
    return (f"M {-n} {bt + 6} L {-n} {bt - 4} "
            f"C {-n} {bt - 16} {-R} {cy + R * 0.6} {-R} {cy} "
            f"C {-R} {cy - R * 0.56} {-R * 0.56} {cy - R} 0 {cy - R} "
            f"C {R * 0.56} {cy - R} {R} {cy - R * 0.56} {R} {cy} "
            f"C {R} {cy + R * 0.6} {n} {bt - 16} {n} {bt - 4} L {n} {bt + 6} Z")


def draw_professional(r, J, P):
    bt = J["screen"][1]
    cx, cy = J["globe"]
    R = P["R"]
    bw, th, tw = P["base_w"], P["tip_h"], P["tip_w"]
    part(r, J, "body")
    r.rrect(-bw, bt, bw * 2, P["base_h"] + 1, 2.5, "$metal")
    for k in range(P["threads"]):
        y = bt + 4 + P["base_h"] * 0.22 * k
        r.poly([(-bw + 1, y), (bw - 1, y + 2.5), (bw - 1, y + 5.5), (-bw + 1, y + 3)], "$metal.shade",
               stroke="none")
    r.poly([(bw * 0.45, bt + 1), (bw - 1, bt + 1), (bw - 1, bt + P["base_h"]), (bw * 0.45, bt + P["base_h"])],
           "$metal.shade", stroke="none")
    part(r, J, "tip")
    r.path(f"M {-tw} {-th - 3} L {tw} {-th - 3} L {tw * 0.8} -2 Q {tw * 0.6} 0 0 0 Q {-tw * 0.6} 0 {-tw * 0.8} -2 Z",
           "$tip")
    part(r, J, "screen")
    d = pro_glass(P)

    def glass(fill):
        r.path(d, fill)
        r.path(f"M {R * 0.5} {cy - R * 0.84} C {R * 1.0} {cy - R * 0.4} {R * 1.02} {cy + R * 0.42} {P['neck'] - 1.5} "
               f"{bt - 6} L {P['neck'] * 0.4} {bt - 6} C {R * 0.72} {cy + R * 0.3} {R * 0.78} {cy - R * 0.36} "
               f"{R * 0.5} {cy - R * 0.84} Z", f"{fill}.shade", stroke="none")

    glass("$glass")
    r.line([(-6, bt + 2), (-7, cy + R * 0.3), (-11, cy)], "$filament", 1.3, smooth=False)
    r.line([(6, bt + 2), (7, cy + R * 0.3), (11, cy)], "$filament", 1.3, smooth=False)
    r.line([(-11, cy), (-7, cy - 4), (-3, cy), (1, cy - 4), (5, cy), (9, cy - 4), (11, cy)], "$filament", 1.3,
           smooth=True)
    r.ellipse(-R * 0.5, cy - R * 0.42, R * 0.09, R * 0.24, "#ffffff", rotate=32, stroke="none")
    r.draw("off")
    glass("$glass_off")
    r.line([(-6, bt + 2), (-7, cy + R * 0.3), (-11, cy)], "$filament", 1.3, smooth=False)
    r.line([(6, bt + 2), (7, cy + R * 0.3), (11, cy)], "$filament", 1.3, smooth=False)
    r.line([(-11, cy), (-7, cy - 4), (-3, cy), (1, cy - 4), (5, cy), (9, cy - 4), (11, cy)], "$filament", 1.3,
           smooth=True)
    r.ellipse(-R * 0.5, cy - R * 0.42, R * 0.09, R * 0.24, "#ffffff", rotate=32, stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"glass": "#ffd23f", "glass_off": "#eef1f5", "metal": "#b8c4d2", "tip": "#5d636e",
                "line": "#5a4510"},
    "simple": {"glass": "#ffd23f", "glass_off": "#eef1f5", "metal": "#b8c4d2", "tip": "#5d636e",
               "line": "#8a6a12"},
    "professional": {"glass": "#e2b843", "glass_off": "#eceff2", "metal": "#c4cad1", "tip": "#5a5f68",
                     "filament": "#7a5a1a", "line": "#5a4a1b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_RAYS = {"rounded": 8, "simple": 8, "professional": 12}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SHAPE = {"rounded": "soft pear-shaped", "simple": "faceted", "professional": "smooth"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Light bulb", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("on", {"screen": {"swap": "plain"}})
    r.state("off", {"screen": {"swap": "off"}})
    r.glow(J["globe"], P["R"], GLOW[style], states=("on",), rays=GLOW_RAYS[style], parent="body", z=-5)
    r.data["description"] = (f"{style.capitalize()} light bulb, side view: {SHAPE[style]} glass globe on a silver "
                             "screw base; states on (yellow glass, glow and rays) / off (pale glass).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "light_bulb"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"light_bulb-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
