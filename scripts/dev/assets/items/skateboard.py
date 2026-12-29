#!/usr/bin/env python3
"""Skateboard in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: deck with its grip tape, the two metal trucks) + wheel_1 (rear) / wheel_2 (front), each
  joint at its axle so the wheels spin + deck (drawing-less spot on top of the board: a rider stands there)
  + belly (the board's underside with its rear truck, seen from the front only: folded flat behind the nose, it grows
  when the nose goes up);
- ``PROPS``: proportions per style (deck height, thickness, kick, wheel size);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states + colour variants.

    python scripts/dev/assets/items/skateboard.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/skateboard.py --style simple --save

Drawn side, facing right: a long thin deck, nose and tail kicked up, a truck and a wheel under each end (the far pair
hidden behind them). Front view: the underside of the kicked nose, the truck and its two wheels. States: flat, nose_up
(tail stamped on the ground). Rig coords: y down, ground at y 0, x 0
under the centre; light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, in_px, spline  # noqa: E402

META = dict(id="skateboard", name="skateboard", emoji="1F6F9", group="travel_places", subgroup="transport-ground",
            tags=["skateboard", "board", "skate", "skater", "skating", "skatepark", "wheels", "sport", "trick"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 14, "w": 80, "d": 20}, drawn="side",
            main="deck", tier=2, aliases=["skate board", "board"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", 1, "wheel_1"), "wheel_2": ("body", 1, "wheel_2"),
            "deck": ("body", 2, None), "belly": ("body", -2, None)}

# L half length, b where the kick starts, top / t deck top and thickness, kick rise of the tips, w axle x, R wheel,
# grip tape thickness, fw half width seen from the front
PROPS = {
    "rounded": {"L": 98, "b": 63, "top": -34, "t": 13, "kick": 8, "w": 47, "R": 13, "grip": 5, "fw": 31},
    "simple": {"L": 100, "b": 66, "top": -32, "t": 10, "kick": 11, "w": 50, "R": 12, "grip": 4.2, "fw": 30},
    "professional": {"L": 100, "b": 66, "top": -26.6, "t": 7.6, "kick": 10, "w": 54, "R": 8.6, "grip": 2.8, "fw": 25},
}


def joints(P):
    return {"body": (0.0, 0.0), "wheel_1": (-P["w"], -P["R"]), "wheel_2": (P["w"], -P["R"]), "deck": (0.0, P["top"]),
            "belly": (0.0, fold_y(P))}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def curved(P):
    """Top edge of the board, tail to nose, with a soft bend into each kick."""
    L, b, y, k = P["L"], P["b"], P["top"], P["kick"]
    ctrl = [[-L, y - k], [-(L + b) / 2, y - k * 0.42], [-b, y - 0.4], [-b * 0.5, y], [b * 0.5, y], [b, y - 0.4],
            [(L + b) / 2, y - k * 0.42], [L, y - k]]
    return spline(ctrl, per=6, closed=False)


def straight(P):
    """Top edge in three straight cuts (tail, middle, nose)."""
    L, b, y, k = P["L"], P["b"], P["top"], P["kick"]
    return [[-L, y - k], [-b, y], [b, y], [L, y - k]]


def band(top, d0, d1, trim=0.0):
    """The strip between ``d0`` and ``d1`` px under the edge ``top``; ``trim`` px shorter at both ends."""
    lo, hi = top[0][0] + trim, top[-1][0] - trim
    pts = [p for p in top if lo < p[0] < hi]
    ends = []
    for x in (lo, hi):
        i = next(i for i in range(len(top) - 1) if top[i][0] - 1e-6 <= x <= top[i + 1][0] + 1e-6)
        a, c = top[i], top[i + 1]
        ends.append([x, a[1] + (c[1] - a[1]) * (x - a[0]) / (c[0] - a[0])])
    edge = [ends[0], *pts, ends[1]]
    return [[x, y + d0] for x, y in edge] + [[x, y + d1] for x, y in reversed(edge)]


def nose_up(P):
    """(degrees, root y in px): turned until the tail's underside and the rear wheel both stand on the ground."""
    pts = [p for p in band(curved(P) if P is not PROPS["simple"] else straight(P), 0, P["t"]) if p[0] < 0]
    hub = (-P["w"], -P["R"])
    for tenth in range(20, 600):
        a = math.radians(-tenth / 10)
        c, s = math.cos(a), math.sin(a)
        wheel = hub[0] * s + hub[1] * c + P["R"]
        if max(x * s + y * c for x, y in pts) >= wheel:
            return -tenth / 10, -wheel
    raise ValueError("the tail never reaches the ground")


def rise(P):
    """How far (px) the nose tip climbs in nose_up."""
    deg, dy = nose_up(P)
    a = math.radians(deg)
    tip = P["top"] - P["kick"]
    return tip - (P["L"] * math.sin(a) + tip * math.cos(a) + dy)


FOLD = 0.055  # the belly's drawn height as a share of its height in nose_up
AWAY = 0.93  # and its width: the tail end is further away than the nose


def fold_y(P):
    """Where the flat belly hides: inside the nose, at its widest line."""
    return P["top"] - P["kick"] + 7


def folded(r, P):
    """poly() for the belly: points given as in nose_up (ground at y 0), drawn squashed at ``fold_y``."""
    def lay(pts, fill, **kw):
        r.poly([[x * AWAY, fold_y(P) + y * FOLD] for x, y in pts], fill, **kw)
    return lay


def box(x, y, w, h, rad=0.0):
    pts = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    return fillet(pts, rad, 4) if rad else pts


def print_dots(r, x, y, ring, rad):
    """Three printed dots round the wheel's face, so its turning shows."""
    for i in range(3):
        a = math.radians(120 * i - 90)
        r.circle(x + ring * math.cos(a), y + ring * math.sin(a), rad, "$deck", stroke="none")


def draw_rounded(r, J, P):
    R, w, t, top, fw = P["R"], P["w"], P["t"], P["top"], P["fw"]
    edge = curved(P)
    low = top + t
    part(r, J, "body")
    for s in (-1, 1):
        r.poly(even(fillet([[s * w - 13, low - 5], [s * w + 13, low - 5], [s * w + 6, -R + 5], [s * w - 6, -R + 5]],
                           4), 3), "$truck", smooth=True)
    n = len(edge)
    hull = band(edge, 0, t)
    rad = [t * 0.48 if i in (0, n - 1, n, 2 * n - 1) else 0 for i in range(2 * n)]
    r.poly(even(fillet(hull, rad), 3), "$deck", smooth=True)
    r.poly(fillet(band(edge, 0.4, P["grip"] + 0.4, trim=5), 2), "$grip", stroke="none")
    r.draw("front")
    r.capsule([-fw + 9, -R], [fw - 9, -R], 4, fill="$truck")
    r.poly(even(fillet([[-13, low - 4], [13, low - 4], [9, -R + 6], [-9, -R + 6]], 4), 3), "$truck", smooth=True)
    y0 = top - P["kick"]
    face = fillet([[-fw, y0], [fw, y0], [fw, low], [-fw, low]], [7, 7, 10, 10], 5)
    r.poly(even(face, 3), "$deck", smooth=True)
    r.poly(clip(face, [[-fw, y0], [fw, y0], [fw, y0 + P["grip"]], [-fw, y0 + P["grip"]]]), "$grip", stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$wheel").circle(wx, wy, R * 0.4, "$hub", stroke="none")
        print_dots(r, wx, wy, R * 0.7, 2.6)
        r.draw("front").rrect(s * (fw - 9) - 8, -2 * R, 16, 2 * R, 6, "$wheel").draw()
    part(r, J, "deck")
    part(r, J, "belly")
    lay = folded(r.draw("front"), P)
    high = -rise(P) + low - 4
    lay(even(fillet([[-fw + 4, high], [fw - 4, high], [fw - 4, 0], [-fw + 4, 0]], [2, 2, 12, 12], 5), 3), "$deck",
           smooth=True)
    lay(even(fillet([[-13, -2 * R - 8], [13, -2 * R - 8], [9, -R + 4], [-9, -R + 4]], 4), 3), "$truck",
           stroke="none", smooth=True)
    lay(box(-fw + 9, -R - 4, 2 * fw - 18, 8), "$truck", stroke="none")
    for s in (-1, 1):
        lay(box(s * (fw - 9) - 8, -2 * R, 16, 2 * R, 6), "$wheel")
    r.draw()


def draw_simple(r, J, P):
    R, w, t, top, fw = P["R"], P["w"], P["t"], P["top"], P["fw"]
    edge = straight(P)
    low = top + t
    part(r, J, "body")
    for s in (-1, 1):
        r.poly([[s * w - 13, low - 2], [s * w + 13, low - 2], [s * w + 5, -R + 4], [s * w - 5, -R + 4]], "$truck")
    r.poly(fillet(band(edge, 0, t), [1.5, 0, 0, 1.5, 4, 0, 0, 4], 2), "$deck")
    r.poly([[-P["b"] + 4, low - 3], [P["b"], low - 3], [P["L"] - 3, low - P["kick"] - 3], [P["L"] - 5, low - P["kick"]],
            [P["b"], low], [-P["b"] + 4, low]], "$deck.shade", stroke="none")
    r.poly(band(edge, 0, P["grip"], trim=1), "$grip", stroke="none")
    r.draw("front")
    r.poly([[-fw + 8, -R - 3.5], [fw - 8, -R - 3.5], [fw - 8, -R + 3.5], [-fw + 8, -R + 3.5]], "$truck")
    r.poly([[-13, low - 2], [13, low - 2], [8, -R + 5], [-8, -R + 5]], "$truck")
    y0 = top - P["kick"]
    r.poly([[-fw + 3, y0], [fw - 3, y0], [fw, y0 + 5], [fw - 7, low], [-fw + 7, low], [-fw, y0 + 5]], "$deck")
    r.poly([[fw - 14, y0 + 2], [fw - 3, y0 + 2], [fw, y0 + 5], [fw - 7, low], [-fw + 20, low]], "$deck.shade",
           stroke="none")
    r.poly([[-fw + 3, y0], [fw - 3, y0], [fw - 0.6, y0 + P["grip"]], [-fw + 0.6, y0 + P["grip"]]], "$grip",
           stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$wheel").circle(wx, wy, R * 0.42, "$hub", stroke="none")
        print_dots(r, wx, wy, R * 0.7, 2.6)
        x = s * (fw - 7)
        r.draw("front").poly(fillet([[x - 7, -2 * R], [x + 7, -2 * R], [x + 7, 0], [x - 7, 0]], 2, 2), "$wheel").draw()
    part(r, J, "deck")
    part(r, J, "belly")
    lay = folded(r.draw("front"), P)
    high = -rise(P) + low - 4
    lay([[-fw + 7, high], [fw - 7, high], [fw - 7, -9], [fw - 16, 0], [-fw + 16, 0], [-fw + 7, -9]], "$deck")
    lay([[fw - 14, high], [fw - 7, high], [fw - 7, -9], [fw - 16, 0], [-fw + 16, 0], [-fw + 14, -3]],
           "$deck.shade", stroke="none")
    lay([[-13, -2 * R - 9], [13, -2 * R - 9], [8, -R + 5], [-8, -R + 5]], "$truck", stroke="none")
    lay(box(-fw + 8, -R - 3.5, 2 * fw - 16, 7), "$truck", stroke="none")
    for s in (-1, 1):
        x = s * (fw - 7)
        lay(fillet([[x - 7, -2 * R], [x + 7, -2 * R], [x + 7, 0], [x - 7, 0]], 2, 2), "$wheel")
    r.draw()


def draw_professional(r, J, P):
    R, w, t, top, fw = P["R"], P["w"], P["t"], P["top"], P["fw"]
    edge = curved(P)
    low = top + t
    part(r, J, "body")
    for s in (-1, 1):
        r.poly(fillet([[s * w - 11, low - 1], [s * w + 11, low - 1], [s * w + 10, low + 2.4], [s * w + 5, low + 3.4],
                       [s * w + 3.4, -R + 3], [s * w - 3.4, -R + 3], [s * w - 5, low + 3.4],
                       [s * w - 10, low + 2.4]], 1, 2), "$truck")
        r.rect(s * w - 9.5, low, 19, 2.7, "$truck.shade", stroke="none")
    n = len(edge)
    rad = [t * 0.45 if i in (0, n - 1, n, 2 * n - 1) else 0 for i in range(2 * n)]
    r.poly(fillet(band(edge, 0, t), rad, 3), "$deck")
    r.poly(band(edge, t - 2.7, t, trim=4), "$deck.shade", stroke="none")
    r.poly(band(edge, 0, P["grip"], trim=2), "$grip", stroke="none")
    r.draw("front")
    r.rrect(-fw + 6, -R - 1.8, 2 * fw - 12, 3.6, 1.6, "$truck")
    r.poly(fillet([[-9, low - 1], [9, low - 1], [8, low + 3], [12, -R - 2.4], [11, -R + 3], [-11, -R + 3],
                   [-12, -R - 2.4], [-8, low + 3]], 1.2, 2), "$truck")
    r.rect(-7.5, low, 15, 2.7, "$truck.shade", stroke="none")
    y0 = top - P["kick"]
    r.poly(fillet([[-fw, y0], [fw, y0], [fw - 0.6, y0 + 6], [fw - 7, low], [-fw + 7, low], [-fw + 0.6, y0 + 6]],
                  [1.5, 1.5, 3, 5, 5, 3], 4), "$deck")
    r.poly(fillet([[-fw + 7, low - 3.4], [fw - 7, low - 3.4], [fw - 10, low - 0.4], [-fw + 10, low - 0.4]],
                  1, 2), "$deck.shade", stroke="none")
    r.rect(-fw + 0.6, y0, 2 * fw - 1.2, P["grip"], "$grip", stroke="none")
    r.capsule([-fw + 6, y0 + 6], [-fw + 17, y0 + 6], 1.3, fill="$deck.light", stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$wheel").circle(wx, wy, R * 0.46, "$hub")
        r.circle(wx, wy, R * 0.17, "$truck.shade", stroke="none")
        print_dots(r, wx, wy, R * 0.73, 1.3)
        r.draw("front").rrect(s * (fw - 6) - 5, -2 * R, 10, 2 * R, 2.4, "$wheel")
        r.rrect(s * (fw - 6) - 3, -2 * R + 2, 2.4, R, 1.2, "$wheel.light", stroke="none").draw()
    part(r, J, "deck")
    part(r, J, "belly")
    lay = folded(r.draw("front"), P)
    high = -rise(P) + low - 3
    lay(fillet([[-fw + 7, high], [fw - 7, high], [fw - 3, high + 12], [fw - 3, -12], [fw - 10, 0], [-fw + 10, 0],
                   [-fw + 3, -12], [-fw + 3, high + 12]], [0, 0, 3, 5, 6, 6, 5, 3], 4), "$deck")
    lay(fillet([[-fw + 4, -12], [fw - 4, -12], [fw - 11, -0.6], [-fw + 11, -0.6]], [0, 0, 5, 5], 4), "$deck.shade",
           stroke="none")
    lay(box(-10, -2 * R - 9, 20, 9), "$truck")
    lay(fillet([[-8, -2 * R - 3], [8, -2 * R - 3], [12, -R - 2.4], [11, -R + 3], [-11, -R + 3], [-12, -R - 2.4]],
                  1.2, 2), "$truck")
    lay(box(-fw + 6, -R - 1.8, 2 * fw - 12, 3.6), "$truck")
    for s in (-1, 1):
        lay(box(s * (fw - 6) - 5, -2 * R, 10, 2 * R, 2.4), "$wheel")
    r.draw()


COLOURS = {
    "rounded": {"deck": "#e8443a", "grip": "#4a4f5a", "truck": "#b8c4d2", "wheel": "#ffd23f", "hub": "#fff3dc",
                "line": "#5a1410"},
    "simple": {"deck": "#e8443a", "grip": "#4a4f5a", "truck": "#b8c4d2", "wheel": "#ffd23f", "hub": "#fff3dc",
               "line": "#891710"},
    "professional": {"deck": "#c94a3f", "grip": "#5b616c", "truck": "#c4cad1", "wheel": "#e2b843", "hub": "#f8efdc",
                     "line": "#501d19"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#1a4a94"),
             "professional": ("#3a7cc4", "#17324e")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "purple": {"rounded": ("#9b6bff", "#35206a"), "simple": ("#9b6bff", "#4c2a9c"),
               "professional": ("#7b5ea8", "#312643")},
    "orange": {"rounded": ("#ff7a2e", "#5a2a10"), "simple": ("#ff9a2e", "#8c4a10"),
               "professional": ("#d9843a", "#573517")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky toy deck with soft tips on fat wheels",
        "simple": "a cut-card deck in three straight cuts with a hard shade edge",
        "professional": "a slim real-ratio deck with a shaded underside, base plates and small hubbed wheels"}


def build(style: str) -> Rig:
    """One style of the skateboard: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Skateboard", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.mark("deck", use="stand")
    r.view("side", {})
    up = rise(P)
    deg, dy = nose_up(P)
    axle = {k: {"swap": "front", "z": -1} for k in ("wheel_1", "wheel_2")}
    r.view("front", {"body": {"swap": "front"}, "belly": {"swap": "front"}, **axle})
    still = {"swap": "plain", "y": 0, "scale_y": 1}
    r.state("flat", {"body": {"rotate": 0, "y": 0}, "belly": still})
    r.state("nose_up", {"body": {"rotate": deg, "y": in_px(dy)}, "belly": still})
    r.state("flat@front", {"body": {"swap": "front", "rotate": 0, "y": 0},
                           "belly": {"swap": "front", "scale_y": 1, "y": 0}, **axle})
    r.state("nose_up@front", {"body": {"swap": "front", "rotate": 0, "y": in_px(-up)},
                              "belly": {"swap": "front", "scale_y": 1 / FOLD, "y": in_px(up - fold_y(P))}, **axle})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"deck": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} red skateboard (side view facing right): {LOOK[style]}, dark grip "
                             "tape on top, silver trucks, yellow wheels; front view; colour variants "
                             f"{', '.join(VARIANTS)}. Drives with spinning wheels; states flat / nose_up (tail "
                             "stamped on the ground, nose in the air). Drawing-less part deck on top of the board: a "
                             "rider stands there with attach part deck, point joint.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I4",
                                                  "skateboard"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"skateboard-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
