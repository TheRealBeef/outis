#!/usr/bin/env python3
"""Traffic light in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root: pole + foot plate on y 0) -> housing (signal head with hood visors and three dark
  lenses) -> lamp_red / lamp_amber / lamp_green (the lit lenses) and glow / glow_2 / glow_3 (their halos, behind
  the housing);
- ``PROPS``: proportions per style (housing box, lens radius and spacing, pole);
- ``draw_<style>(r, J, P)``: that style's own shapes, for both orientations;
- ``build(style)``: skeleton + drawing + metadata + states (red / amber / green / off) + orientation variant.

    python scripts/dev/assets/items/traffic_light.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/traffic_light.py --style simple --save

Drawn front (items table): the signal face on a pole, red on top. The rest drawing lights red; a state
lights one (its glow on, the others dark) or none. Orientation variant: vertical (drawn) or horizontal (the
head turned into a row on a taller pole, red on the left). The variant swaps every part's main drawing, and
the states swap to "plain" (= the variant's drawing) or "off" (empty), so states work in both orientations;
that is why the glows are plain drawings shown at rest too (r.glow's own "on" swap would keep the vertical
place).

Styles differ by shape language: rounded = one soft rounded housing hull, round hood caps, chunky pole with an oval
foot, flat lenses; simple = straight-sided box with small corners, trapezoid hoods, one straight-chord shade on the
housing and each lens; professional = real-ratio head with a backplate edge, hood visors, thin pole on a base
plate, hard shade + white gloss streak on each lens.

Rig coords: y down, ground at y 0 (the foot), x 0 under the pole; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, _glow_shapes, shade_split  # noqa: E402

META = dict(id="traffic_light", name="traffic light", emoji="1F6A5", group="travel_places",
            subgroup="transport-ground", kind="prop", template="object_rigid", drawn="front", main="housing", tier=1,
            tags=["traffic light", "traffic signal", "stop light", "signal", "road", "street", "red", "amber",
                  "green"], aliases=["traffic signal", "stop light", "stoplight"])

LAMPS = ("red", "amber", "green")
GLOWS = {"red": "glow", "amber": "glow_2", "green": "glow_3"}
SKELETON = {"body": (None, 0), "housing": ("body", 1),
            "glow": ("housing", -3), "glow_2": ("housing", -3), "glow_3": ("housing", -3),
            "lamp_red": ("housing", 2), "lamp_amber": ("housing", 2), "lamp_green": ("housing", 2)}

PROPS = {
    "rounded": {"H": 180, "hw": 29, "hh": 118, "R": 16, "sp": 37, "pw": 8, "fw": 24, "fh": 11},
    "simple": {"H": 180, "hw": 26, "hh": 114, "R": 15, "sp": 35, "pw": 7, "fw": 21, "fh": 9},
    "professional": {"H": 180, "hw": 22, "hh": 104, "R": 12.5, "sp": 31, "pw": 4.5, "fw": 16, "fh": 6},
}


def joints(P):
    top = -P["H"]
    cy = top + P["hh"] / 2
    return {"body": (0, 0), "housing": (0, cy), "pole_top": (0, top + P["hh"])}


def layout(P, orient):
    """Housing box, lens centres {lamp: (x, y)} and the pole top y for one orientation."""
    top = -P["H"]
    if orient == "v":
        box = (-P["hw"], top, P["hw"], top + P["hh"])
        cy = top + P["hh"] / 2
        lens = {k: (0, cy + (i - 1) * P["sp"]) for i, k in enumerate(LAMPS)}
    else:
        box = (-P["hh"] / 2, top, P["hh"] / 2, top + 2 * P["hw"])
        cy = top + P["hw"]
        lens = {k: ((i - 1) * P["sp"], cy) for i, k in enumerate(LAMPS)}
    return box, lens, box[3]


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"body": "body"}.get(pid)
    at = J["housing"] if pid != "body" else J["body"]
    return r.part(pid, list(at), parent=parent, std=std, z=z)


def lamps_and_glows(r, J, P, style, lens_fn):
    """Lit lenses (plain = the vertical drawing, "h" = horizontal, "off" = none) and their glows (same set)."""
    for k in LAMPS:
        part(r, J, f"lamp_{k}")
        lens_fn(r, *layout(P, "v")[1][k], k)
        r.draw("h")
        lens_fn(r, *layout(P, "h")[1][k], k)
        r.draw("off")
        r.draw()
    for k in LAMPS:
        pid = GLOWS[k]
        part(r, J, pid)
        rr = P["R"] * GLOW_K[style]
        p = r._cur
        n, w = GLOW_RAYS[style], RAY_W[style]

        def halo(at):
            out = _glow_shapes(*at, rr, GLOW[style][k], n, w)
            if style == "simple":
                out = [{"shape": "poly", "points": [list(q) for q in facets(sh["cx"], sh["cy"], sh["r"])],
                        "fill": sh["fill"], "opacity": sh["opacity"], "smooth": False, "stroke": "none"}
                       if sh["shape"] == "circle" else sh for sh in out]
            return out
        p["shapes"] = halo(layout(P, "v")[1][k])
        p["swaps"] = {"h": {"shapes": halo(layout(P, "h")[1][k])},
                      "off": {"shapes": []}}


def rounded_body(r, P, orient):
    _, _, pt = layout(P, orient)
    pw = P["pw"]
    r.rrect(-pw, pt - 8, pw * 2, -pt + 8 - P["fh"] * 0.5, pw, "$pole")
    r.ellipse(0, -P["fh"] / 2, P["fw"], P["fh"] / 2, "$pole")
    r.rrect(pw * 0.15, pt, pw * 0.85, -pt - P["fh"], pw * 0.4, "$pole.shade", stroke="none")


def rounded_housing(r, P, orient):
    (x0, y0, x1, y1), lens, _ = layout(P, orient)
    w, h = x1 - x0, y1 - y0
    r.rrect(x0, y0, w, h, min(w, h) * 0.42, "$housing")
    if orient == "v":
        r.rrect(x1 - w * 0.26, y0 + h * 0.12, w * 0.16, h * 0.76, w * 0.08, "$housing.shade", stroke="none")
    else:
        r.rrect(x0 + w * 0.08, y1 - h * 0.24, w * 0.84, h * 0.14, h * 0.07, "$housing.shade", stroke="none")
    for (cx, cy) in lens.values():
        R = P["R"]
        r.ellipse(cx, cy - R * 0.22, R * 1.22, R * 1.14, "$hood", stroke="none")
        r.ellipse(cx, cy, R, R, "$lens", stroke="none")


def rounded_lens(r, cx, cy, k):
    R = PROPS["rounded"]["R"]
    r.ellipse(cx, cy, R, R, f"${k}", stroke="none")


def draw_rounded(r, J, P):
    part(r, J, "body")
    rounded_body(r, P, "v")
    r.draw("h")
    rounded_body(r, P, "h")
    r.draw()
    part(r, J, "housing")
    rounded_housing(r, P, "v")
    r.draw("h")
    rounded_housing(r, P, "h")
    r.draw()
    lamps_and_glows(r, J, P, "rounded", rounded_lens)


def simple_body(r, P, orient):
    _, _, pt = layout(P, orient)
    pw, fw, fh = P["pw"], P["fw"], P["fh"]
    r.poly([(-pw, pt - 6), (pw, pt - 6), (pw, -fh + 1), (-pw, -fh + 1)], "$pole")
    r.poly([(-fw * 0.7, -fh), (fw * 0.7, -fh), (fw, 0), (-fw, 0)], "$pole")
    r.poly([(pw * 0.1, pt), (pw - 0.5, pt), (pw - 0.5, -fh), (pw * 0.1, -fh)], "$pole.shade", stroke="none")


def simple_housing(r, P, orient):
    (x0, y0, x1, y1), lens, _ = layout(P, orient)
    w, h = x1 - x0, y1 - y0
    box = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    r.rect(x0, y0, w, h, "$housing", r=min(w, h) * 0.12)
    _, dark = shade_split(box, (x0 + w * 0.55, y1 + 1), (x1 + 1, y0 + h * 0.35), least=6)
    if dark:
        r.poly(dark, "$housing.shade", stroke="none")
    R = P["R"]
    for (cx, cy) in lens.values():
        r.poly([(cx - R * 1.25, cy - R * 0.1), (cx - R * 0.95, cy - R * 1.3), (cx + R * 0.95, cy - R * 1.3),
                (cx + R * 1.25, cy - R * 0.1)], "$hood", stroke="none")
        r.poly(facets(cx, cy, R), "$lens", stroke="none")


def facets(cx, cy, R, n=12):
    """A round lens as n flat facets (simple's cut-card round things)."""
    return [(round(cx + R * math.cos(2 * math.pi * (i + 0.5) / n), 2), round(cy + R * math.sin(2 * math.pi * (i + 0.5) / n), 2))
            for i in range(n)]


def simple_lens(r, cx, cy, k):
    R = PROPS["simple"]["R"]
    pts = facets(cx, cy, R)
    r.poly(pts, f"${k}", stroke="none")
    _, dark = shade_split(pts, (cx - R, cy + R * 0.55), (cx + R * 0.55, cy - R), least=4)
    if dark:
        r.poly(dark, f"${k}.shade", stroke="none")


def draw_simple(r, J, P):
    part(r, J, "body")
    simple_body(r, P, "v")
    r.draw("h")
    simple_body(r, P, "h")
    r.draw()
    part(r, J, "housing")
    simple_housing(r, P, "v")
    r.draw("h")
    simple_housing(r, P, "h")
    r.draw()
    lamps_and_glows(r, J, P, "simple", simple_lens)


def pro_body(r, P, orient):
    _, _, pt = layout(P, orient)
    pw, fw, fh = P["pw"], P["fw"], P["fh"]
    r.rect(-pw, pt - 4, pw * 2, -pt + 4 - fh + 1, "$pole", r=1)
    r.rect(-pw * 1.6, -fh - 7, pw * 3.2, 7, "$pole", r=1.5)
    r.path(f"M {-fw} 0 L {-fw * 0.8} {-fh} L {fw * 0.8} {-fh} L {fw} 0 Z", "$pole")
    r.rect(pw * 0.25, pt, pw * 0.75, -pt - fh - 7, "$pole.shade", r=0.5, stroke="none")


def pro_housing(r, P, orient):
    (x0, y0, x1, y1), lens, _ = layout(P, orient)
    w, h = x1 - x0, y1 - y0
    e = 3.5
    r.rect(x0 - e, y0 - e, w + 2 * e, h + 2 * e, "$plate", r=4)
    r.rect(x0, y0, w, h, "$housing", r=3)
    if orient == "v":
        r.rect(x1 - w * 0.2, y0 + 1, w * 0.2 - 1, h - 2, "$housing.shade", r=1.5, stroke="none")
    else:
        r.rect(x0 + 1, y1 - h * 0.2, w - 2, h * 0.2 - 1, "$housing.shade", r=1.5, stroke="none")
    R = P["R"]
    for (cx, cy) in lens.values():
        r.ellipse(cx, cy, R + 2.5, R + 2.5, "$hood", stroke="none")
        r.path(f"M {cx - R - 4} {cy + 1} C {cx - R - 4} {cy - R * 1.5} {cx + R + 4} {cy - R * 1.5} "
               f"{cx + R + 4} {cy + 1} L {cx + R + 1} {cy + 1} C {cx + R + 1} {cy - R * 1.15} "
               f"{cx - R - 1} {cy - R * 1.15} {cx - R - 1} {cy + 1} Z", "$visor")
        r.ellipse(cx, cy, R, R, "$lens", stroke="none")


def pro_lens(r, cx, cy, k):
    R = PROPS["professional"]["R"]
    r.ellipse(cx, cy, R, R, f"${k}")
    r.path(f"M {cx + R * 0.62} {cy - R * 0.66} C {cx + R * 1.05} {cy - R * 0.1} {cx + R * 0.8} {cy + R * 0.75} "
           f"{cx + R * 0.05} {cy + R * 0.9} C {cx + R * 0.55} {cy + R * 0.5} {cx + R * 0.75} {cy} "
           f"{cx + R * 0.62} {cy - R * 0.66} Z", f"${k}.shade", stroke="none")
    r.ellipse(cx - R * 0.42, cy - R * 0.36, R * 0.13, R * 0.32, "#ffffff", rotate=40, stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body")
    pro_body(r, P, "v")
    r.draw("h")
    pro_body(r, P, "h")
    r.draw()
    part(r, J, "housing")
    pro_housing(r, P, "v")
    r.draw("h")
    pro_housing(r, P, "h")
    r.draw()
    lamps_and_glows(r, J, P, "professional", pro_lens)


COLOURS = {
    "rounded": {"housing": "#5a6270", "hood": "#3e444f", "lens": "#2f343c", "pole": "#9aa3ad",
                "red": "#e8443a", "amber": "#ffb627", "green": "#5cc46a", "line": "#22262d"},
    "simple": {"housing": "#5f6775", "hood": "#434956", "lens": "#30353d", "pole": "#9aa3ad",
               "red": "#e8443a", "amber": "#ffb627", "green": "#5cc46a", "line": "#2c313a"},
    "professional": {"housing": "#4f5763", "plate": "#6b7380", "hood": "#2c3139", "visor": "#5a626e",
                     "lens": "#262a31", "pole": "#9b9ea3",
                     "red": "#d4473b", "amber": "#e8a93a", "green": "#4ea85b", "line": "#262b33"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {s: {"red": "#ff6a5a", "amber": "#ffc94a", "green": "#6ee08a"} for s in DRAW}
GLOW_K = {"rounded": 1.55, "simple": 1.55, "professional": 1.6}
GLOW_RAYS = {"rounded": 0, "simple": 0, "professional": 0}
RAY_W = {"rounded": 4, "simple": 4, "professional": 2.2}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"h": 360, "w": 105}
LOOK = {"rounded": "a soft rounded slate housing with round hood caps on a chunky grey pole",
        "simple": "a crisp slate box with trapezoid hoods and one straight shade cut, on a straight grey pole",
        "professional": "a slate signal head with a backplate edge and hood visors on a thin grey pole, glossy "
                        "lenses"}


REST = "red"


def relight(r):
    for k in LAMPS:
        for pid in (f"lamp_{k}", GLOWS[k]):
            p = next(q for q in r.data["parts"] if q["id"] == pid)
            sw = p.setdefault("swaps", {})
            sw["on"] = {"shapes": list(p["shapes"])}
            sw["on@h"] = {"shapes": list(sw["h"]["shapes"])}
            if k != REST:
                p["shapes"] = []
                sw["h"] = {"shapes": []}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Traffic light", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    relight(r)
    for lit in LAMPS + ("off",):
        pose = {}
        for k in LAMPS:
            on = "on" if k == lit else "off"
            pose[f"lamp_{k}"] = {"swap": on}
            pose[GLOWS[k]] = {"swap": on}
        r.state(lit, pose)
    r.variant("orientation", "vertical", swaps={})
    r.variant("orientation", "horizontal", swaps={pid: "h" for pid in SKELETON})
    r.data["description"] = (f"{style.capitalize()} traffic light, front view: {LOOK[style]}; three lenses red "
                             "(top), amber, green, red lit at rest; states red / amber / green (that lens lit and "
                             "glowing, the others dark) and off; orientation vertical or horizontal (a row on a "
                             "taller pole, red on the left).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "traffic_light"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"traffic_light-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
