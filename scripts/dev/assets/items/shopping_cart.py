#!/usr/bin/env python3
"""Shopping cart in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: wire basket, frame, lower rack, handle; front of the cart to the right) + wheel_1 (rear
  caster) / wheel_2 (front caster), each joint at its axle so the wheels spin + basket (drawing-less spot on the
  basket floor: things attach there);
- ``PROPS``: proportions per style (basket corners, floor, rack, wheel size, handle);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front).

    python scripts/dev/assets/items/shopping_cart.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/shopping_cart.py --style simple --save

Drawn side, facing right: the basket leans out at the front, the handle sticks up and back at the rear, a lower
rack between the legs, two casters (the far pair hidden behind them). Front view: the basket's front face, the
handle bar behind its top, two casters. Rig coords: y down, ground at y 0, x 0 under the centre; light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="shopping_cart", name="shopping cart", emoji="1F6D2", group="objects", subgroup="household",
            tags=["shopping cart", "cart", "trolley", "shopping", "supermarket", "store", "groceries"],
            kind="object", template="vehicle_wheeled", size_cm={"h": 105, "w": 95, "d": 60}, drawn="side",
            main="wire", tier=1, aliases=["shopping trolley", "trolley"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", 1, "wheel_1"), "wheel_2": ("body", 1, "wheel_2"),
            "basket": ("body", 2, None), "handle": ("body", -1, None)}

PROPS = {
    "rounded": {"top": -116, "floor": -62, "rt": -58, "ft": 70, "rb": -48, "fb": 42, "bar": -30, "R": 14,
                "w1": -42, "w2": 38, "hx": -74, "hy": -144, "g": 11, "cols": 3, "rows": 2, "rim": 11, "rod": 6,
                "fw": 36, "fwb": 30, "fc": 22},
    "simple": {"top": -124, "floor": -68, "rt": -58, "ft": 70, "rb": -48, "fb": 42, "bar": -28, "R": 12,
               "w1": -42, "w2": 38, "hx": -74, "hy": -142, "g": 9, "cols": 4, "rows": 2, "rim": 9, "rod": 4.5,
               "fw": 38, "fwb": 31, "fc": 23},
    "professional": {"top": -128, "floor": -72, "rt": -56, "ft": 70, "rb": -46, "fb": 44, "bar": -26, "R": 10,
                     "w1": -40, "w2": 40, "hx": -72, "hy": -146, "g": 6.5, "cols": 5, "rows": 3, "rim": 7,
                     "rod": 3, "fw": 37, "fwb": 31, "fc": 24},
}


def joints(P):
    return {"body": (0.0, 0.0), "wheel_1": (P["w1"], -P["R"]), "wheel_2": (P["w2"], -P["R"]),
            "basket": ((P["rb"] + P["fb"]) / 2, P["floor"]), "handle": (P["rt"] + 4, P["top"] + 6)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def quad_pt(q, u, v):
    """Bilinear point in quad q (rear-top, front-top, front-bottom, rear-bottom): u 0..1 rear to front, v 0..1
    top to bottom."""
    a, b, c, d = q
    top = [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u]
    bot = [d[0] + (c[0] - d[0]) * u, d[1] + (c[1] - d[1]) * u]
    return [round(top[0] + (bot[0] - top[0]) * v, 2), round(top[1] + (bot[1] - top[1]) * v, 2)]


def mesh(q, cols, rows, bar, v0=0.0):
    out = []
    for i in range(cols):
        for j in range(rows):
            u0, u1 = (i + bar / 2) / cols, (i + 1 - bar / 2) / cols
            vv0 = v0 + (1 - v0) * (j + bar / 2) / rows
            vv1 = v0 + (1 - v0) * (j + 1 - bar / 2) / rows
            out.append([quad_pt(q, u0, vv0), quad_pt(q, u1, vv0), quad_pt(q, u1, vv1), quad_pt(q, u0, vv1)])
    return out


def soft(pts, rad, n=3):
    """Rounded: each corner replaced by a short quadratic curve (fillet of about ``rad``)."""
    out = []
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % len(pts)]
        da, db = math.dist(a, p) or 1, math.dist(b, p) or 1
        ka, kb = min(rad, da * 0.45) / da, min(rad, db * 0.45) / db
        p0 = [p[0] + (a[0] - p[0]) * ka, p[1] + (a[1] - p[1]) * ka]
        p1 = [p[0] + (b[0] - p[0]) * kb, p[1] + (b[1] - p[1]) * kb]
        for j in range(n + 1):
            t = j / n
            out.append([round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p[0] + t * t * p1[0], 2),
                        round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p[1] + t * t * p1[1], 2)])
    return out


def even(pts, step):
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n = max(1, int(math.dist(p, q) // max(step, 1)))
        out += [[round(p[0] + (q[0] - p[0]) * j / n, 2), round(p[1] + (q[1] - p[1]) * j / n, 2)] for j in range(n)]
    return out


def spoly(r, pts, fill, rad, **kw):
    """Rounded's soft poly: filleted corners, evenly spaced points, smoothed."""
    return r.poly(even(soft(pts, rad), max(rad * 0.6, 3)), fill, smooth=True, **kw)


def rod(a, b, w, w2=None):
    """A straight rod a -> b as a quad, half width w."""
    w2 = w if w2 is None else w2
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1
    nx, ny = -dy / n, dx / n
    return [[a[0] + nx * w, a[1] + ny * w], [b[0] + nx * w2, b[1] + ny * w2], [b[0] - nx * w2, b[1] - ny * w2],
            [a[0] - nx * w, a[1] - ny * w]]


def basket_quad(P):
    return [[P["rt"], P["top"]], [P["ft"], P["top"]], [P["fb"], P["floor"]], [P["rb"], P["floor"]]]


def front_quad(P):
    return [[-P["fw"], P["top"]], [P["fw"], P["top"]], [P["fwb"], P["floor"]], [-P["fwb"], P["floor"]]]


def legs(P):
    """Side frame: rear leg (basket rear-bottom down to the rack), front leg, the rack bar; fork tops."""
    rear = ([P["rb"] + 4, P["floor"] + 2], [P["w1"] - 2, P["bar"]])
    front = ([P["fb"] - 6, P["floor"] + 2], [P["w2"], P["bar"]])
    bar = ([P["w1"] - 8, P["bar"]], [P["w2"] + 8, P["bar"]])
    return rear, front, bar


def handle_arm(P):
    """Rear basket corner up and back to the grip."""
    return ([P["rt"] + 4, P["top"] + 6], [P["hx"], P["hy"]])


def draw_rounded(r, J, P):
    R, rodw, hy, g = P["R"], P["rod"], P["hy"], P["g"]
    q, fq = basket_quad(P), front_quad(P)
    rear, front, bar = legs(P)
    a, b = handle_arm(P)
    part(r, J, "handle")
    r.capsule(a, b, rodw, fill="$wire")
    r.circle(P["hx"], hy, g, "$trim")
    r.draw("front")
    for s in (-1, 1):
        r.capsule([s * (P["fw"] - 6), hy], [s * (P["fw"] - 5), P["top"] + 8], rodw, fill="$wire")
    r.capsule([-P["fw"] + 2, hy], [P["fw"] - 2, hy], g, fill="$trim")
    r.draw()
    part(r, J, "body")
    spoly(r, q, "$wire", 12)
    r.capsule(*rear, rodw, fill="$wire")
    r.capsule(*front, rodw, fill="$wire")
    r.capsule(*bar, rodw + 1, fill="$wire")
    for k in ("w1", "w2"):
        r.capsule([P[k], P["bar"]], [P[k], -R], rodw - 1, fill="$wire.shade")
    for h in mesh(q, P["cols"], P["rows"], 0.34, v0=0.22):
        spoly(r, h, "$hole", 5, stroke="none")
    spoly(r, [quad_pt(q, 0.02, 0.02), quad_pt(q, 0.98, 0.02), quad_pt(q, 0.98, 0.2), quad_pt(q, 0.02, 0.2)],
          "$trim", 5, stroke="none")
    r.draw("front")
    spoly(r, fq, "$wire", 12)
    for s in (-1, 1):
        r.capsule([s * (P["fwb"] - 8), P["floor"] + 2], [s * P["fc"], P["bar"]], rodw, fill="$wire")
        r.capsule([s * P["fc"], P["bar"]], [s * P["fc"], -R], rodw - 1, fill="$wire.shade")
    r.capsule([-P["fc"] - 8, P["bar"]], [P["fc"] + 8, P["bar"]], rodw + 1, fill="$wire")
    for h in mesh(fq, 2, P["rows"], 0.34, v0=0.22):
        spoly(r, h, "$hole", 5, stroke="none")
    spoly(r, [quad_pt(fq, 0.02, 0.02), quad_pt(fq, 0.98, 0.02), quad_pt(fq, 0.98, 0.2), quad_pt(fq, 0.02, 0.2)],
          "$trim", 5, stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.42, "$wire", stroke="none")
        r.draw("front").rrect(s * P["fc"] - 7, -2 * R, 14, 2 * R, 6, "$tyre").draw()
    part(r, J, "basket")


def draw_simple(r, J, P):
    R, rodw, hy, g = P["R"], P["rod"], P["hy"], P["g"]
    q, fq = basket_quad(P), front_quad(P)
    rear, front, bar = legs(P)
    a, b = handle_arm(P)
    hx = P["hx"]
    c = g * 0.4
    part(r, J, "handle")
    r.poly(rod(a, b, rodw), "$wire")
    r.poly([[hx - g, hy - g + c], [hx - g + c, hy - g], [hx + g - c, hy - g], [hx + g, hy - g + c],
            [hx + g, hy + g - c], [hx + g - c, hy + g], [hx - g + c, hy + g], [hx - g, hy + g - c]], "$trim")
    r.draw("front")
    for s in (-1, 1):
        r.poly(rod([s * (P["fw"] - 6), hy], [s * (P["fw"] - 5), P["top"] + 8], rodw), "$wire")
    fw = P["fw"] + 2
    r.poly([[-fw, hy - g], [fw, hy - g], [fw, hy + g], [-fw, hy + g]], "$trim")
    r.draw()
    part(r, J, "body")
    r.poly(q, "$wire")
    dark = chord_split(q, quad_pt(q, 0.35, 1.0), quad_pt(q, 1.0, 0.35), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$wire.shade", stroke="none")
    r.poly(rod(*rear, rodw), "$wire")
    r.poly(rod(*front, rodw), "$wire")
    r.poly(rod(bar[0], bar[1], rodw + 1), "$wire")
    for k in ("w1", "w2"):
        r.poly(rod([P[k], P["bar"]], [P[k], -R], rodw - 1), "$wire.shade")
    for h in mesh(q, P["cols"], P["rows"], 0.3, v0=0.2):
        r.poly(h, "$hole", stroke="none")
    r.poly([quad_pt(q, 0, 0), quad_pt(q, 1, 0), quad_pt(q, 1, 0.17), quad_pt(q, 0, 0.17)], "$trim", stroke="none")
    r.draw("front")
    r.poly(fq, "$wire")
    dark = chord_split(fq, quad_pt(fq, 0.4, 1.0), quad_pt(fq, 1.0, 0.4), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$wire.shade", stroke="none")
    for s in (-1, 1):
        r.poly(rod([s * (P["fwb"] - 8), P["floor"] + 2], [s * P["fc"], P["bar"]], rodw), "$wire")
        r.poly(rod([s * P["fc"], P["bar"]], [s * P["fc"], -R], rodw - 1), "$wire.shade")
    r.poly(rod([-P["fc"] - 8, P["bar"]], [P["fc"] + 8, P["bar"]], rodw + 1), "$wire")
    for h in mesh(fq, 3, P["rows"], 0.3, v0=0.2):
        r.poly(h, "$hole", stroke="none")
    r.poly([quad_pt(fq, 0, 0), quad_pt(fq, 1, 0), quad_pt(fq, 1, 0.17), quad_pt(fq, 0, 0.17)], "$trim",
           stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.42, "$wire", stroke="none")
        x = s * P["fc"]
        r.draw("front").poly([[x - 6, -2 * R + 1], [x + 6, -2 * R + 1], [x + 6, -1], [x - 6, -1]], "$tyre").draw()
    part(r, J, "basket")


def draw_professional(r, J, P):
    R, rodw, hy, g = P["R"], P["rod"], P["hy"], P["g"]
    q, fq = basket_quad(P), front_quad(P)
    rear, front, bar = legs(P)
    a, b = handle_arm(P)
    hx = P["hx"]
    part(r, J, "handle")
    r.capsule(a, b, rodw, fill="$wire")
    r.circle(hx, hy, g, "$trim")
    r.ellipse(hx - g * 0.3, hy - g * 0.4, g * 0.5, g * 0.26, "$trim.light", rotate=-30, stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.capsule([s * (P["fw"] - 5), hy], [s * (P["fw"] - 4), P["top"] + 6], rodw, fill="$wire")
    r.rrect(-P["fw"] - 2, hy - g, 2 * P["fw"] + 4, 2 * g, g * 0.9, "$trim")
    r.rrect(-P["fw"] + 4, hy - g * 0.6, P["fw"] * 0.7, g * 0.4, g * 0.2, "$trim.light", stroke="none")
    r.draw()
    part(r, J, "body")
    r.poly(q, "$wire")
    r.capsule(*rear, rodw, fill="$wire")
    r.capsule(*front, rodw, fill="$wire")
    r.capsule(*bar, rodw, fill="$wire")
    r.capsule([P["w1"] + 6, P["bar"] - rodw - 3], [P["w2"] - 6, P["bar"] - rodw - 3], rodw * 0.8,
              fill="$wire")
    for k in ("w1", "w2"):
        r.poly(rod([P[k], P["bar"]], [P[k], -R], rodw, rodw * 0.8), "$wire.shade")
    for h in mesh(q, P["cols"], P["rows"], 0.26, v0=0.18):
        r.poly(h, "$hole", stroke="none")
    r.poly([quad_pt(q, 0, 0.88), quad_pt(q, 1, 0.88), quad_pt(q, 1, 1), quad_pt(q, 0, 1)], "$wire.shade",
           stroke="none")
    r.poly([quad_pt(q, 0, 0), quad_pt(q, 1, 0), quad_pt(q, 1, 0.14), quad_pt(q, 0, 0.14)], "$trim")
    r.poly([quad_pt(q, 0.04, 0.03), quad_pt(q, 0.42, 0.03), quad_pt(q, 0.4, 0.08), quad_pt(q, 0.05, 0.08)],
           "$trim.light", stroke="none")
    r.draw("front")
    r.poly(fq, "$wire")
    for s in (-1, 1):
        r.capsule([s * (P["fwb"] - 6), P["floor"] + 2], [s * P["fc"], P["bar"]], rodw, fill="$wire")
        r.poly(rod([s * P["fc"], P["bar"]], [s * P["fc"], -R], rodw, rodw * 0.8), "$wire.shade")
    r.capsule([-P["fc"] - 6, P["bar"]], [P["fc"] + 6, P["bar"]], rodw, fill="$wire")
    for h in mesh(fq, 4, P["rows"], 0.26, v0=0.18):
        r.poly(h, "$hole", stroke="none")
    r.poly([quad_pt(fq, 0, 0.88), quad_pt(fq, 1, 0.88), quad_pt(fq, 1, 1), quad_pt(fq, 0, 1)], "$wire.shade",
           stroke="none")
    r.poly([quad_pt(fq, 0, 0), quad_pt(fq, 1, 0), quad_pt(fq, 1, 0.14), quad_pt(fq, 0, 0.14)], "$trim")
    r.poly([quad_pt(fq, 0.05, 0.03), quad_pt(fq, 0.45, 0.03), quad_pt(fq, 0.43, 0.08), quad_pt(fq, 0.06, 0.08)],
           "$trim.light", stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.45, "$wire")
        x = s * P["fc"]
        r.draw("front").rrect(x - 4.5, -2 * R, 9, 2 * R, 3, "$tyre").draw()
    part(r, J, "basket")


COLOURS = {
    "rounded": {"wire": "#b8c4d2", "hole": "#6b7686", "trim": "#e8443a", "tyre": "#575d68", "line": "#2b3240"},
    "simple": {"wire": "#b8c4d2", "hole": "#7b8696", "trim": "#e8443a", "tyre": "#575d68", "line": "#48505c"},
    "professional": {"wire": "#c4cad1", "hole": "#8b929b", "trim": "#c94a3f", "tyre": "#555a63", "line": "#41464e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the shopping cart: the shared skeleton and metadata, that style's drawing and views."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Shopping cart", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.view("front", {"body": {"swap": "front"}, "handle": {"swap": "front"}, "wheel_1": {"swap": "front", "z": 1},
                     "wheel_2": {"swap": "front", "z": 1}})
    r.data["description"] = (f"{style.capitalize()} supermarket shopping cart: silver wire basket with a red rim, "
                             "red handle grip at the rear, lower rack, two casters; side view facing right; front "
                             "view; rolls with spinning wheels; things attach on the basket floor (part basket).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "shopping_cart"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"shopping_cart-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
