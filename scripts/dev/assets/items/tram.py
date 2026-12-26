#!/usr/bin/env python3
"""Tram in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the car body, a double-ended streetcar, front cab to the right) + wheel_1 .. wheel_4
  (rear bogie wheel_1 / wheel_2, front bogie wheel_3 / wheel_4; each joint at its axle so the wheels roll) +
  bogie_1 / bogie_2 (the bogie frames behind the wheels) + door / door_2 (the two leaves of the middle doorway)
  + pantograph (on the roof, joint at its base);
- ``PROPS``: proportions per style (half length, roof, window band, wheel size, doorway, pantograph);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states (closed, open).

    python scripts/dev/assets/items/tram.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/tram.py --style simple --save

States: ``closed`` = both door leaves over the doorway (the rest drawing); ``open`` = the leaves slide apart along
the body wall (x), the dark doorway showing. Drives with rolling wheels (vehicle template default).

Rig coords: y down, ground (rail top) at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, even, fillet, shade_split, thick, in_px  # noqa: E402

META = dict(id="tram", name="tram", emoji="1F68A", group="travel_places", subgroup="transport-ground",
            tags=["tram", "streetcar", "trolley", "light rail", "rail", "vehicle", "transport", "city"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 380, "w": 1000, "d": 265}, drawn="side",
            main="body", tier=1, aliases=["streetcar", "trolley car", "light rail car"])

SKELETON = {"body": (None, 0, "body"), "bogie_1": ("body", -3, None), "bogie_2": ("body", -3, None),
            "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "wheel_3": ("body", -1, "wheel_3"), "wheel_4": ("body", -1, "wheel_4"),
            "door": ("body", 1, "door"), "door_2": ("body", 2, None), "pantograph": ("body", -2, None)}

PROPS = {
    "rounded": {"hl": 158, "top": -112, "sk": -15, "lean": 12, "knee": -40, "wt": -90, "wb": -58, "rb": -97,
                "R": 13, "bx": 98, "ws": 22, "dw": 22, "n": 2, "cab": 26, "px": -30, "pt": -140, "fw": 52},
    "simple": {"hl": 168, "top": -116, "sk": -14, "lean": 10, "knee": -36, "wt": -94, "wb": -62, "rb": -100,
               "R": 12, "bx": 108, "ws": 21, "dw": 20, "n": 3, "cab": 26, "px": -30, "pt": -146, "fw": 52},
    "professional": {"hl": 174, "top": -118, "sk": -13, "lean": 9, "knee": -34, "wt": -96, "wb": -64, "rb": -102,
                     "R": 11, "bx": 114, "ws": 20, "dw": 19, "n": 3, "cab": 24, "px": -30, "pt": -150, "fw": 53},
}
OPEN_SLIDE = 0.9


def joints(P):
    R, bx, ws = P["R"], P["bx"], P["ws"]
    return {"body": (0.0, 0.0), "bogie_1": (-bx, -R), "bogie_2": (bx, -R),
            "wheel_1": (-bx - ws, -R), "wheel_2": (-bx + ws, -R), "wheel_3": (bx - ws, -R),
            "wheel_4": (bx + ws, -R), "door": (-P["dw"] / 2, (P["wt"] + P["sk"]) / 2),
            "door_2": (P["dw"] / 2, (P["wt"] + P["sk"]) / 2), "pantograph": (P["px"], P["top"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def hull(P):
    """Side outline: long box, both cab ends leaning in above the knee line."""
    hl, top, sk, lean, knee = P["hl"], P["top"], P["sk"], P["lean"], P["knee"]
    return [(-hl + lean, top), (hl - lean, top), (hl, knee), (hl, sk), (-hl, sk), (-hl, knee)]


def end_x(P, y):
    """The right end's x at height y (the left end mirrors it)."""
    hl, top, lean, knee = P["hl"], P["top"], P["lean"], P["knee"]
    if y >= knee:
        return hl
    return hl - lean * (knee - y) / (knee - top)


def windows(P):
    """Side window boxes (x0, x1) between the doorway and the cab windows, both sides."""
    hl, dw, cab, n = P["hl"], P["dw"], P["cab"], P["n"]
    g = 6
    x0, x1 = dw + 9, hl - cab - 4
    w = (x1 - x0 - g * (n - 1)) / n
    out = []
    for i in range(n):
        a = x0 + i * (w + g)
        out += [(a, a + w), (-a - w, -a)]
    return out


def cab_window(P, s, inset=4.0):
    """The end windscreen in the side view (s 1 = front / right, -1 = rear / left), following the lean."""
    hl, cab, wt, wb = P["hl"], P["cab"], P["wt"], P["wb"]
    a = hl - cab + 2
    pts = [(a, wt), (end_x(P, wt) - inset, wt), (end_x(P, wb) - inset, wb), (a, wb)]
    return [(s * x, y) for x, y in pts]


def roof_band(P, h):
    """The white upper band: the hull above rb."""
    win = [(-P["hl"] - 5, P["top"] - 5), (P["hl"] + 5, P["top"] - 5), (P["hl"] + 5, P["rb"]),
           (-P["hl"] - 5, P["rb"])]
    return clip(h, win)


def panto_side(P):
    """Single-arm pantograph: base on the roof, knee forward, head over the base; the contact bar."""
    x, top, pt = P["px"], P["top"], P["pt"]
    knee = (x + 30, top - (top - pt) * 0.45)
    return [(x - 4, top - 3), knee, (x - 2, pt + 3)], ((x - 22, pt), (x + 18, pt))


def front_box(P):
    fw, top, sk = P["fw"], P["top"], P["sk"]
    return fw, top, sk


def spoly(r, pts, fill, rad, **kw):
    return r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **kw)


def draw_rounded(r, J, P):
    R, top, sk, wt, wb, dw = P["R"], P["top"], P["sk"], P["wt"], P["wb"], P["dw"]
    h = hull(P)
    soft_hull = even(fillet(h, [16, 16, 8, 10, 10, 8]), 3)
    for k in (1, 2):
        bx, by = J[f"bogie_{k}"]
        part(r, J, f"bogie_{k}")
        r.rrect(bx - P["ws"] - 8, by - 9, 2 * P["ws"] + 16, 16, 7, "$metal")
        r.draw("front").rrect(-P["fw"] + 6, by - 9, 2 * P["fw"] - 12, 15, 7, "$metal").draw()
    part(r, J, "pantograph")
    _arm, bar = panto_side(P)
    r.capsule((P["px"] - 6, top - 3), (P["px"] + 4, P["pt"] + 3), 4.6, fill="$metal")
    r.capsule(*bar, 4.6, fill="$metal")
    r.rrect(P["px"] - 13, top - 7, 26, 10, 5, "$metal")
    r.draw("front")
    r.capsule((-12, top - 3), (-20, P["pt"] + 3), 4.6, fill="$metal")
    r.capsule((12, top - 3), (20, P["pt"] + 3), 4.6, fill="$metal")
    r.capsule((-30, P["pt"]), (30, P["pt"]), 4.6, fill="$metal")
    r.draw()
    part(r, J, "body")
    r.poly(soft_hull, "$body", smooth=True)
    band = roof_band(P, soft_hull)
    if band:
        r.poly(band, "$roof", stroke="none")
    r.rrect(-P["hl"] + 6, sk - 9, 2 * P["hl"] - 12, 6, 3, "$body.shade", stroke="none")
    for a, b in windows(P):
        r.rrect(a, wt, b - a, wb - wt, 8, "$window", stroke="none")
    for s in (1, -1):
        spoly(r, cab_window(P, s, 6), "$window", 6, stroke="none")
    r.rrect(-dw, wt - 4, 2 * dw, sk - 3 - (wt - 4), 5, "$dark", stroke="none")
    r.circle(P["hl"] - 11, -30, 6, "$lamp", stroke="none")
    r.circle(-P["hl"] + 11, -30, 5, "$tail", stroke="none")
    fw = P["fw"]
    r.draw("front")
    r.rrect(-fw, top, 2 * fw, sk - top, 16, "$body")
    r.rrect(-fw + 5, top + 4, 2 * fw - 10, P["rb"] - top - 2, 9, "$roof", stroke="none")
    r.rrect(-fw + 9, wt, 2 * fw - 18, wb - wt + 6, 10, "$window", stroke="none")
    for s in (-1, 1):
        r.circle(s * (fw - 15), -32, 7, "$lamp", stroke="none")
    r.rrect(-fw + 6, sk - 9, 2 * fw - 12, 6, 3, "$body.shade", stroke="none")
    r.draw()
    for k in (1, 2):
        part(r, J, ("door", "door_2")[k - 1])
        x0 = -dw if k == 1 else 1
        r.rrect(x0, wt - 4, dw - 1, sk - 3 - (wt - 4), 4, "$body", stroke="none")
        r.rrect(x0 + 4, wt + 1, dw - 9, wb - wt + 6, 5, "$window", stroke="none")
        r.draw("front").draw()
    for k in range(1, 5):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre")
        r.circle(wx, wy, R * 0.5, "$metal", stroke="none")
        r.rrect(wx - R * 0.5, wy - 1.8, R, 3.6, 1.8, "$tyre", stroke="none")
        x = (-1 if k <= 2 else 1) * (P["fw"] - 14)
        r.draw("front").rrect(x - 6, -2 * R, 12, 2 * R, 5, "$tyre").draw()


def draw_simple(r, J, P):
    R, top, sk, wt, wb, dw = P["R"], P["top"], P["sk"], P["wt"], P["wb"], P["dw"]
    h = fillet(hull(P), [5, 5, 3, 3, 3, 3], n=2)
    for k in (1, 2):
        bx, by = J[f"bogie_{k}"]
        part(r, J, f"bogie_{k}")
        r.rect(bx - P["ws"] - 7, by - 8, 2 * P["ws"] + 14, 13, "$metal", r=2)
        r.draw("front").rect(-P["fw"] + 6, by - 8, 2 * P["fw"] - 12, 12, "$metal", r=2).draw()
    part(r, J, "pantograph")
    arm, bar = panto_side(P)
    r.poly(thick(arm, 4.5, join="mitre", cap="butt"), "$metal")
    (bx0, by), (bx1, _) = bar
    r.poly([(bx0, by - 2.5), (bx1, by - 2.5), (bx1 - 9, by + 6.5), (bx0 + 9, by + 6.5)], "$metal")
    r.rect(P["px"] - 12, top - 7, 24, 9, "$metal")
    r.draw("front")
    mid = (top + P["pt"]) / 2
    r.poly(thick([(-13, top - 3), (-22, mid), (-4, P["pt"] + 2)], 4.5, join="mitre", cap="butt"), "$metal")
    r.poly(thick([(13, top - 3), (22, mid), (4, P["pt"] + 2)], 4.5, join="mitre", cap="butt"), "$metal")
    r.rect(-28, P["pt"] - 2.5, 56, 5, "$metal")
    r.draw()
    part(r, J, "body")
    r.poly(h, "$body")
    band = roof_band(P, h)
    if band:
        r.poly(band, "$roof", stroke="none")
    dark = shade_split(h, (-P["hl"] * 0.1, sk), (P["hl"], -48), least=6)[1]
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    for a, b in windows(P):
        r.rect(a, wt, b - a, wb - wt, "$window", r=2, stroke="none")
    for s in (1, -1):
        r.poly(cab_window(P, s, 5), "$window", stroke="none")
    r.rect(-dw, wt - 4, 2 * dw, sk - 3 - (wt - 4), "$dark", r=2, stroke="none")
    r.rect(P["hl"] - 13, -34, 9, 9, "$lamp", r=1, stroke="none")
    r.rect(-P["hl"] + 4, -34, 9, 9, "$tail", r=1, stroke="none")
    fw = P["fw"]
    r.draw("front")
    fh = [(-fw + 6, top), (fw - 6, top), (fw, P["knee"]), (fw, sk), (-fw, sk), (-fw, P["knee"])]
    fh = fillet(fh, [4, 4, 3, 3, 3, 3], n=2)
    r.poly(fh, "$body")
    rb = clip(fh, [(-fw - 5, top - 5), (fw + 5, top - 5), (fw + 5, P["rb"]), (-fw - 5, P["rb"])])
    if rb:
        r.poly(rb, "$roof", stroke="none")
    dark = shade_split(fh, (-fw * 0.2, sk), (fw, -50), least=6)[1]
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.rect(-fw + 9, wt, 2 * fw - 18, wb - wt + 6, "$window", r=2, stroke="none")
    for s in (-1, 1):
        r.rect(s * (fw - 15) - 5, -36, 10, 9, "$lamp", r=1, stroke="none")
    r.draw()
    for k in (1, 2):
        part(r, J, ("door", "door_2")[k - 1])
        x0 = -dw if k == 1 else 1
        r.rect(x0, wt - 4, dw - 1, sk - 3 - (wt - 4), "$body", r=1.5, stroke="none")
        r.rect(x0 + 4, wt + 1, dw - 9, wb - wt + 4, "$window", r=1.5, stroke="none")
        r.draw("front").draw()
    for k in range(1, 5):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre")
        q = R * 0.6
        r.poly([(wx - q, wy - q * 0.2), (wx - q * 0.2, wy - q), (wx + q, wy + q * 0.2), (wx + q * 0.2, wy + q)],
               "$metal", stroke="none")
        x = (-1 if k <= 2 else 1) * (P["fw"] - 14)
        r.draw("front").rect(x - 5.5, -2 * R, 11, 2 * R, "$tyre", r=2).draw()


def draw_professional(r, J, P):
    R, top, sk, wt, wb, dw = P["R"], P["top"], P["sk"], P["wt"], P["wb"], P["dw"]
    h = fillet(hull(P), [7, 7, 3, 2, 2, 3], n=3)
    for k in (1, 2):
        bx, by = J[f"bogie_{k}"]
        part(r, J, f"bogie_{k}")
        r.rect(bx - P["ws"] - 7, by - 7, 2 * P["ws"] + 14, 11, "$metal", r=2)
        r.rect(bx - 4, by - 4, 8, 8, "$metal.shade", r=1, stroke="none")
        r.draw("front").rect(-P["fw"] + 6, by - 7, 2 * P["fw"] - 12, 10, "$metal", r=2).draw()
    part(r, J, "pantograph")
    arm, bar = panto_side(P)
    r.poly(thick(arm, 3.2, join="mitre", cap="butt"), "$metal")
    r.rect(bar[0][0], bar[0][1] - 2, bar[1][0] - bar[0][0], 4, "$metal", r=1.5)
    r.rect(P["px"] - 10, top - 4, 20, 5, "$metal", r=1)
    r.draw("front")
    mid = (top + P["pt"]) / 2
    r.poly(thick([(-12, top - 2), (-21, mid), (-4, P["pt"] + 2)], 3.2, join="mitre", cap="butt"), "$metal")
    r.poly(thick([(12, top - 2), (21, mid), (4, P["pt"] + 2)], 3.2, join="mitre", cap="butt"), "$metal")
    r.rect(-27, P["pt"] - 2, 54, 4, "$metal", r=1.5)
    r.draw()
    part(r, J, "body")
    r.poly(h, "$body")
    band = roof_band(P, h)
    if band:
        r.poly(band, "$roof")
    r.rect(-P["hl"] + 1, sk - 8, 2 * P["hl"] - 2, 7, "$body.shade", stroke="none")
    r.rect(-P["hl"] + 1, -45, 2 * P["hl"] - 2, 5, "$roof", r=1)
    for a, b in windows(P):
        r.rect(a, wt, b - a, wb - wt, "$window", r=2)
        r.poly([(a + 3, wt + 3), (a + 10, wt + 3), (a + 7.5, wb - 6), (a + 3, wb - 6)], "$window.light",
               stroke="none")
    for s in (1, -1):
        r.poly(cab_window(P, s, 4), "$window")
    r.rect(-dw, wt - 4, 2 * dw, sk - 3 - (wt - 4), "$dark", r=1.5, stroke="none")
    r.rect(P["hl"] - 10, -34, 7, 7, "$lamp", r=2)
    r.rect(-P["hl"] + 3, -34, 6, 7, "$tail", r=2)
    r.poly([(-P["hl"] + 20, P["top"] + 3), (-P["hl"] * 0.25, P["top"] + 3), (-P["hl"] * 0.27, P["top"] + 7.5),
            (-P["hl"] + 19, P["top"] + 7.5)], "$roof.light", stroke="none")
    fw = P["fw"]
    r.draw("front")
    fh = fillet([(-fw + 5, top), (fw - 5, top), (fw, P["knee"]), (fw, sk), (-fw, sk), (-fw, P["knee"])],
                [6, 6, 2, 2, 2, 2], n=3)
    r.poly(fh, "$body")
    rb = clip(fh, [(-fw - 5, top - 5), (fw + 5, top - 5), (fw + 5, P["rb"]), (-fw - 5, P["rb"])])
    if rb:
        r.poly(rb, "$roof")
    r.rect(-fw + 1, sk - 8, 2 * fw - 2, 7, "$body.shade", stroke="none")
    r.rect(-fw + 1, -45, 2 * fw - 2, 5, "$roof", r=1)
    r.rect(-fw + 7, wt, 2 * fw - 14, wb - wt + 8, "$window", r=3)
    r.poly([(-fw + 11, wt + 3), (-fw + 19, wt + 3), (-fw + 15.5, wb - 2), (-fw + 11, wb - 2)], "$window.light",
           stroke="none")
    for s in (-1, 1):
        r.rect(s * (fw - 13) - 4.5, -34, 9, 7, "$lamp", r=2)
    r.rect(-fw * 0.45, P["rb"] + 1, fw * 0.9, 6, "$dark", r=1, stroke="none")
    r.draw()
    for k in (1, 2):
        part(r, J, ("door", "door_2")[k - 1])
        x0 = -dw if k == 1 else 1
        r.rect(x0, wt - 4, dw - 1, sk - 3 - (wt - 4), "$body", r=1)
        r.rect(x0 + 3, wt + 1, dw - 7, wb - wt + 4, "$window", r=1.5)
        r.draw("front").draw()
    for k in range(1, 5):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre")
        r.circle(wx, wy, R * 0.62, "$metal")
        r.circle(wx, wy, R * 0.22, "$metal.shade", stroke="none")
        for dy in (-1, 1):
            r.circle(wx, wy + dy * R * 0.42, 2.2, "$tyre", stroke="none")
        x = (-1 if k <= 2 else 1) * (P["fw"] - 14)
        r.draw("front").rect(x - 4.5, -2 * R, 9, 2 * R, "$tyre", r=2).draw()


COLOURS = {
    "rounded": {"body": "#ffd23f", "roof": "#fff3dc", "window": "#bfe3ff", "metal": "#9aa3ad", "tyre": "#575d68",
                "dark": "#4a4f5a", "lamp": "#fff8c4", "tail": "#e8443a", "line": "#5a4510"},
    "simple": {"body": "#ffd23f", "roof": "#fff3dc", "window": "#bfe3ff", "metal": "#9aa3ad", "tyre": "#575d68",
               "dark": "#4a4f5a", "lamp": "#fff8c4", "tail": "#e8443a", "line": "#8f6d14"},
    "professional": {"body": "#e2b843", "roof": "#f8efdc", "window": "#b9d6ee", "metal": "#9b9ea3",
                     "tyre": "#555a63", "dark": "#4a4f5a", "lamp": "#fff4c8", "tail": "#c94a3f",
                     "line": "#5a4518"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the tram: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Tram", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    front = {pid: {"swap": "front"} for pid in SKELETON}
    r.view("front", front)
    slide = (P["dw"] - 1) * OPEN_SLIDE
    r.state("closed", {"door": {"x": 0}, "door_2": {"x": 0}})
    r.state("open", {"door": {"x": in_px(-slide)}, "door_2": {"x": in_px(slide)}})
    r.data["description"] = (f"{style.capitalize()} tram (streetcar): long yellow car with a white roof band, a "
                             "row of windows, a middle double door, a pantograph on the roof and two bogies of "
                             "small wheels; side view facing right, front view; drives with rolling wheels; "
                             "states closed / open (the door leaves slide apart).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "tram"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"tram-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
