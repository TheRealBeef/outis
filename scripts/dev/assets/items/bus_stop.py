#!/usr/bin/env python3
"""Bus stop in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root on y 0: posts and glass back wall of the shelter) + roof, poster, bench, pole, sign (the
  flag with a white bus) and two drawing-less spots: ``seat`` (a person sits there) and ``text`` (the stop's name on
  the roof edge), the same in every style;
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes;
- states off (rest) / on: the shelter light at night (warm glass, lit poster, lamp glow under the roof).

    python scripts/dev/assets/items/bus_stop.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/bus_stop.py --style simple --save

Seen face-on from the road. Rounded = pillowy roof, pill posts, one soft glass hull; simple = a slanted cut-card roof,
square posts, straight chord shades; professional = a slim cantilever roof, framed panes with gloss, a slatted bench,
a timetable and a round pole.

Rig coords: y down, ground at y 0, light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, fillet, shade_split  # noqa: E402

META = dict(id="bus_stop", name="bus stop", emoji="1F68F", group="travel_places", subgroup="transport-ground",
            tags=["bus stop", "bus shelter", "bus", "stop", "shelter", "waiting", "public transport", "street", "road",
                  "sign", "bench"],
            kind="prop", template="object_rigid", size_cm={"h": 320, "w": 385}, drawn="front", main="paint", tier=2)

# part: (parent, z)
SKELETON = {"body": (None, 0), "poster": ("body", 1), "roof": ("body", 2), "bench": ("body", 3), "pole": ("body", -2),
            "sign": ("pole", 4), "seat": ("body", 5), "text": ("roof", 6)}

# x0..x1 the roof, top / rh its top and thickness, in the posts' inset, pw post width, gb the glass's bottom, px the
# pole's x, sw x sh the sign, dw pole width, b0..b1 the bench, sy its seat height, bt its thickness, po the poster box
PROPS = {
    "rounded": {"H": 200, "x0": -42, "x1": 122, "top": 141, "rh": 22, "in": 12, "pw": 12, "gb": 26, "px": -92,
                "sw": 62, "sh": 58, "dw": 12, "b0": 0, "b1": 76, "sy": 34, "bt": 12, "po": (60, -107, 33, 53)},
    "simple": {"H": 200, "x0": -44, "x1": 122, "top": 143, "rh": 20, "in": 12, "pw": 13, "gb": 24, "px": -92,
               "sw": 58, "sh": 56, "dw": 13, "b0": 0, "b1": 78, "sy": 32, "bt": 9, "po": (61, -110, 32, 54)},
    "professional": {"H": 200, "x0": -50, "x1": 126, "top": 146, "rh": 14, "in": 10, "pw": 5, "gb": 13, "px": -92,
                     "sw": 48, "sh": 48, "dw": 6, "b0": -20, "b1": 66, "sy": 29, "bt": 5, "po": (74, -114, 34, 58)},
}


def joints(P):
    return {"body": (0.0, 0.0), "poster": (P["po"][0] + P["po"][2] / 2, P["po"][1] + P["po"][3] / 2),
            "roof": ((P["x0"] + P["x1"]) / 2, -P["top"] + P["rh"]), "bench": ((P["b0"] + P["b1"]) / 2, 0.0),
            "pole": (P["px"], 0.0), "sign": (P["px"], -P["H"] + P["sh"] / 2),
            "seat": ((P["b0"] + P["b1"]) / 2, -P["sy"]),
            "text": ((P["x0"] + P["x1"]) / 2, -P["top"] + P["rh"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, z=z, **({"std": "body"} if pid == "body" else {}))


def spots(r, J):
    for pid in ("seat", "text"):
        part(r, J, pid)


def posts(P):
    """Left x of the two shelter posts."""
    return P["x0"] + P["in"], P["x1"] - P["in"] - P["pw"]


# --------------------------------------------------------------------------------------------------- rounded
def draw_rounded(r, J, P):
    a, b = posts(P)
    pw, dw, under = P["pw"], P["dw"], -P["top"] + P["rh"]

    def shelter(glass):
        r.rrect(a + 2, under - 8, b + pw - a - 4, -P["gb"] - under + 8, 12, glass)
        for x in (a, b):
            r.rrect(x, under - 8, pw, -under + 8, pw / 2, "$metal")

    part(r, J, "body")
    shelter("$glass")
    r.draw("lit")
    shelter("$lit")
    r.draw()
    x, y, w, h = P["po"]
    part(r, J, "poster")
    r.rrect(x, y, w, h, 7, "$poster", stroke="none")
    r.rrect(x + 4, y + 4, w - 8, 9, 4.5, "$paint", stroke="none")
    for i in range(3):                           # a timetable: line number, time
        ly = y + 20.5 + i * 11.5
        r.circle(x + 8, ly, 3.6, "$bench", stroke="none")
        r.capsule([x + 18.5, ly], [x + w - 7.5, ly], 3.2, fill="$metal", stroke="none")
    part(r, J, "roof")
    r.rrect(P["x0"], -P["top"], P["x1"] - P["x0"], P["rh"], P["rh"] / 2, "$paint")
    part(r, J, "bench")
    for lx in (P["b0"] + 14, P["b1"] - 14):
        r.capsule([lx, -P["sy"] + 8], [lx, -5.5], 5.5, fill="$metal")
    r.rrect(P["b0"], -P["sy"], P["b1"] - P["b0"], P["bt"], P["bt"] / 2, "$bench")
    part(r, J, "pole")
    r.rrect(P["px"] - dw / 2, -P["H"] + 20, dw, P["H"] - 20, dw / 2, "$metal")
    r.rrect(P["px"] - 17, -11, 34, 11, 5.5, "$metal")
    part(r, J, "sign")
    cx, cy = J["sign"]
    r.rrect(cx - P["sw"] / 2, cy - P["sh"] / 2, P["sw"], P["sh"], 16, "$paint")
    r.rrect(cx - 22, cy - 15, 44, 27, 8, "$bus", stroke="none")
    for wx in (cx - 16.5, cx - 4.5):
        r.rrect(wx, cy - 9.5, 7.5, 9, 2.6, "$paint", stroke="none")
    r.rrect(cx + 7.5, cy - 9.5, 10.5, 9, 2.6, "$paint", stroke="none")
    for wx in (cx - 11.5, cx + 11.5):
        r.ellipse(wx, cy + 12, 6.4, 6.4, "$bus", stroke="none")
    spots(r, J)


# ---------------------------------------------------------------------------------------------------- simple
def chord(r, pts, a, b, fill, least=6):
    _lit, dark = shade_split(pts, a, b, least=least)
    if dark:
        r.poly(dark, fill, stroke="none")


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def draw_simple(r, J, P):
    a, b = posts(P)
    pw, dw, under = P["pw"], P["dw"], -P["top"] + P["rh"]

    def shelter(glass):
        pane = box(a + 2, under - 5, b + pw - a - 4, -P["gb"] - under + 5)
        r.poly(pane, glass)
        chord(r, pane, (a + 52, -P["gb"] + 1), (b + pw, -P["gb"] - 74), f"{glass}.shade")
        for x in (a, b):
            r.rect(x, under - 5, pw, -under + 5, "$metal", r=1)
        r.rect(b + pw / 2, under - 5, pw / 2, -under + 5, "$metal.shade", stroke="none")

    part(r, J, "body")
    shelter("$glass")
    r.draw("lit")
    shelter("$lit")
    r.draw()
    x, y, w, h = P["po"]
    part(r, J, "poster")
    r.rect(x, y, w, h, "$poster", r=1.5, stroke="none")
    r.rect(x, y, w, 12, "$paint", r=1.5, stroke="none")
    for i in range(3):                           # a timetable: line number, time
        ly = y + 18 + i * 11.5
        r.rect(x + 4, ly, 7, 7, "$bench", stroke="none")
        r.rect(x + 14.5, ly + 0.3, w - 19 - (i % 2) * 3, 6.4, "$metal", stroke="none")
    part(r, J, "roof")
    lid = fillet([(P["x0"], -P["top"]), (P["x1"], -P["top"]), (P["x1"] - 8, under), (P["x0"] + 8, under)], 2.5, 3)
    r.poly(lid, "$paint")
    chord(r, lid, (P["x1"] - 46, under + 1), (P["x1"] - 14, -P["top"] - 1), "$paint.shade")
    part(r, J, "bench")
    for lx in (P["b0"] + 14, P["b1"] - 14):
        r.poly([(lx - 6, -P["sy"] + 4), (lx + 6, -P["sy"] + 4), (lx + 4, 0), (lx - 4, 0)], "$metal")
    r.rect(P["b0"], -P["sy"], P["b1"] - P["b0"], P["bt"], "$bench", r=1.2)
    part(r, J, "pole")
    r.rect(P["px"] - dw / 2, -P["H"] + 20, dw, P["H"] - 20, "$metal", r=1)
    r.rect(P["px"], -P["H"] + 60, dw / 2, P["H"] - 62, "$metal.shade", stroke="none")
    r.poly([(P["px"] - 11, -9), (P["px"] + 11, -9), (P["px"] + 16, 0), (P["px"] - 16, 0)], "$metal")
    part(r, J, "sign")
    cx, cy = J["sign"]
    plate = fillet(box(cx - P["sw"] / 2, cy - P["sh"] / 2, P["sw"], P["sh"]), 5, 3)
    r.poly(plate, "$paint")
    chord(r, plate, (cx - 14, cy + P["sh"] / 2 + 1), (cx + P["sw"] / 2 + 1, cy - 14), "$paint.shade")
    r.poly([(cx - 22, cy - 15), (cx + 18, cy - 15), (cx + 22, cy - 2), (cx + 22, cy + 11), (cx - 22, cy + 11)], "$bus",
           stroke="none")
    for wx in (cx - 17, cx - 5):
        r.rect(wx, cy - 10, 7.5, 9, "$paint", stroke="none")
    r.poly([(cx + 7, cy - 10), (cx + 16, cy - 10), (cx + 19, cy - 1), (cx + 7, cy - 1)], "$paint", stroke="none")
    for wx in (cx - 11.5, cx + 11.5):
        r.ellipse(wx, cy + 11, 6, 6, "$bus", stroke="none")
    spots(r, J)


# ---------------------------------------------------------------------------------------------- professional
def draw_professional(r, J, P):
    a, b = posts(P)
    pw, dw, under = P["pw"], P["dw"], -P["top"] + P["rh"]
    n = 3
    step = (b - a) / n

    def shelter(glass):
        r.rect(a, under - 2, b + pw - a, -P["gb"] - under + 2, "$metal", r=1)
        for i in range(n):
            x, y, w, h = a + i * step + pw, under + 1, step - pw, -P["gb"] - under - 5
            r.rect(x, y, w, h, glass)
            if i < n - 1:
                for d, t in ((0.18, 7), (0.42, 3)):
                    r.poly([(x + w * d + 11, y + 8), (x + w * d + 11 + t, y + 8), (x + w * d - 3 + t, y + 50),
                            (x + w * d - 3, y + 50)], "#ffffff", stroke="none")
        for x in (a, b):
            r.rect(x, under - 2, pw, -under + 2, "$metal")
            r.rect(x + pw - 3, under - 2, 3, -under + 1.2, "$metal.shade", stroke="none")
            r.rect(x - 3, -3.2, pw + 6, 3.2, "$metal")

    part(r, J, "body")
    shelter("$glass")
    r.draw("lit")
    shelter("$lit")
    r.draw()
    x, y, w, h = P["po"]
    part(r, J, "poster")
    r.rect(x, y, w, h, "$metal", r=1.5)
    r.rect(x + 3, y + 3, w - 6, h - 6, "$poster")
    r.rect(x + 3, y + 3, w - 6, 9, "$paint", stroke="none")
    for i in range(5):
        r.rect(x + 7, y + 17 + i * 7.2, 5, 3.2, "$bench", stroke="none")
        r.rect(x + 15, y + 17 + i * 7.2, w - 23 - (i % 2) * 3, 3.2, "$metal", stroke="none")
    part(r, J, "roof")
    r.poly(fillet([(P["x0"], -P["top"]), (P["x1"], -P["top"]), (P["x1"], under - 2), (P["x1"] - 4, under),
                   (P["x0"] + 4, under), (P["x0"], under - 2)], 1.5, 3), "$paint")
    r.rect(P["x0"] + 3, under - 3.4, P["x1"] - P["x0"] - 6, 3.4, "$paint.shade", stroke="none")
    r.rect(P["x0"] + 4, -P["top"] + 1.8, 60, 3.1, "$paint.light", stroke="none")
    part(r, J, "bench")
    for lx in (P["b0"] + 14, P["b1"] - 14):
        r.rect(lx - 2, -P["sy"] + 3, 4, P["sy"] - 3, "$metal")
        r.rect(lx - 6, -3, 12, 3, "$metal", r=1)
    r.rect(P["b0"], -P["sy"] - 17, P["b1"] - P["b0"], 6, "$bench", r=1.5)
    for lx in (P["b0"] + 14, P["b1"] - 14):
        r.rect(lx - 1.7, -P["sy"] - 11, 3.4, 12, "$metal")
    r.rect(P["b0"] - 2, -P["sy"], P["b1"] - P["b0"] + 4, P["bt"] + 2, "$bench", r=1.5)
    r.rect(P["b0"], -P["sy"] + P["bt"] - 1.2, P["b1"] - P["b0"], 3.2, "$bench.shade", stroke="none")
    part(r, J, "pole")
    px = P["px"]
    r.rect(px - dw / 2, -P["H"] + 10, dw, P["H"] - 10, "$metal", r=1)
    r.rect(px, -P["H"] + 40, 3, P["H"] - 44, "$metal.shade", stroke="none")
    r.rect(px - 10, -4, 20, 4, "$metal", r=1)
    r.rect(px - 10, -104, 20, 28, "$metal", r=1.2)
    r.rect(px - 7.5, -101.5, 15, 23, "$poster")
    for i in range(3):
        r.rect(px - 5, -97 + i * 6, 10, 3.1, "$metal", stroke="none")
    part(r, J, "sign")
    cx, cy = J["sign"]
    r.rect(cx - P["sw"] / 2, cy - P["sh"] / 2, P["sw"], P["sh"], "$bus", r=5)
    plate = fillet(box(cx - P["sw"] / 2 + 2.8, cy - P["sh"] / 2 + 2.8, P["sw"] - 5.6, P["sh"] - 5.6), 3, 4)
    r.poly(plate, "$paint")
    chord(r, plate, (cx - 8, cy + P["sh"] / 2), (cx + P["sw"] / 2, cy - 8), "$paint.shade", least=3)
    r.poly(fillet([(cx - 17, cy - 12), (cx + 14.5, cy - 12), (cx + 17, cy - 1), (cx + 17, cy + 8), (cx - 17, cy + 8)],
                  2, 3), "$bus", stroke="none")
    for i in range(3):
        r.rect(cx - 14.2 + i * 7.6, cy - 8.6, 5.4, 7, "$paint", stroke="none")
    r.poly([(cx + 8.6, cy - 8.6), (cx + 12.6, cy - 8.6), (cx + 14.3, cy - 1.6), (cx + 8.6, cy - 1.6)], "$paint",
           stroke="none")
    for wx in (cx - 9, cx + 9):
        r.ellipse(wx, cy + 8.5, 4.4, 4.4, "$bus", stroke="none")
        r.ellipse(wx, cy + 8.5, 1.7, 1.7, "$paint", stroke="none")
    spots(r, J)


COLOURS = {
    "rounded": {"paint": "#3d8bff", "glass": "#bfe3ff", "lit": "#ffeca6", "metal": "#9aa3ad", "bench": "#ff9a3d",
                "poster": "#fff3dc", "bus": "#ffffff", "line": "#143468"},
    "simple": {"paint": "#3d8bff", "glass": "#bfe3ff", "lit": "#ffe795", "metal": "#9aa3ad", "bench": "#f0923a",
               "poster": "#fff3dc", "bus": "#ffffff", "line": "#25549a"},
    "professional": {"paint": "#3a7cc4", "glass": "#cfe3ef", "lit": "#f6e6ae", "metal": "#9b9ea3", "bench": "#b87a45",
                     "poster": "#f8efdc", "bus": "#f6f8fa", "line": "#173250"},
}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a pillowy blue roof on pill posts, one soft glass wall, a chunky orange bench",
        "simple": "a slanted cut-card roof on square posts, a glass wall with one straight shade, a block bench",
        "professional": "a slim blue roof over three framed panes, a timetable case and a wooden bench with a back"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bus stop", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("front", {})
    r.state("off", {"body": {"swap": "plain"}})
    r.state("on", {"body": {"swap": "lit"}})
    cx, under = J["roof"][0], -P["top"] + P["rh"]
    r.glow((cx, under + 5), 11, GLOW[style], states=("on",), rays=0, parent="body", z=1)
    r.ground()
    w, h = round((P["x1"] - P["x0"]) * 0.86), round(P["rh"] * 0.7)
    r.data["description"] = (
        f"{style.capitalize()} bus stop seen face-on from the road: {LOOK[style]}, and a pole with a blue sign showing "
        "a white bus. Stands still. States off (rest) / on (the shelter light at night). Spots: part seat (a person "
        f"sits on the bench), part text (the stop's name on the roof edge: attach a text element, box {w} x {h} rig px, "
        "white). About 3.2 m tall at the sign, the roof 2.2 m; people wait in front of it.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "bus_stop"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bus_stop-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
