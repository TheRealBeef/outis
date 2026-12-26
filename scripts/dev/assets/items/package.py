#!/usr/bin/env python3
"""package (cardboard box) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the box with its open top drawn dark) + lid (std lid: the back flap, joint on the
  back top edge) + flap (the front flap, joint on the front top edge) + hinge_side / front_side (drawing-less
  side-view pivots) carrying lid_side / flap_side (the flaps as the side view shows them), the same in every style;
- ``PROPS``: proportions per style (front width / height, top depth, flap sizes, corner radius);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states closed / open.

    python scripts/dev/assets/items/package.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/package.py --style simple --save

Drawn three-quarter: the front faces the viewer, the top recedes up-left, the left face shows. Closed (the main
drawing) the two flaps lie on the top, taped along their seam. Open: the back flap stands up behind (scale_y
1 -> -1 about the back edge), the front flap hangs out over the front (scale_y 1 -> -1 about the front edge);
both swap drawings at the edge-on crossing. Side view: the pivots turn the flap slabs.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right / left face).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, even, fillet  # noqa: E402

META = dict(id="package", name="package", emoji="1F4E6", group="objects", subgroup="mail",
            tags=["package", "parcel", "box", "cardboard", "delivery", "shipping", "mail"], kind="object",
            template="object_hinged", size_cm={"h": 36}, drawn="three_quarter", main="box", tier=1,
            aliases=["parcel", "box", "cardboard box"])

SKELETON = {"body": (None, 0), "lid": ("body", 2), "flap": ("body", 3), "lid_side": ("body", 2),
            "flap_side": ("body", 3)}

PROPS = {
    "rounded": {"W": 148, "H": 98, "k": 32, "dy": 40, "Hf": 50, "ho": 40, "sh": 8, "D": 128, "th": 7, "rr": 7,
                "tw": 0.32, "back": 16, "lean_side": 0.75},
    "simple": {"W": 152, "H": 96, "k": 34, "dy": 40, "Hf": 52, "ho": 42, "sh": 8, "D": 130, "th": 5, "rr": 3,
               "tw": 0.3, "back": 16},
    "professional": {"W": 156, "H": 100, "k": 34, "dy": 40, "Hf": 56, "ho": 44, "sh": 9, "D": 136, "th": 3.5,
                     "rr": 1.5, "tw": 0.26, "back": 14},
}


class Geo:
    """The three-quarter projection shared by every style: top(u, v) a point on the box top (u 0..1 left to right,
    v 0..1 front to back), ground(u, v) the same point on the ground."""

    def __init__(self, P):
        self.P = P
        self.fx0 = -P["W"] / 2 + P["k"] / 2
        self.HY = -P["H"] - P["dy"]
        self.FY = -P["H"]

    def top(self, u, v, lift=0.0):
        P = self.P
        return [round(self.fx0 + u * P["W"] - v * P["k"], 2), round(-P["H"] - v * P["dy"] - lift, 2)]

    def ground(self, u, v):
        P = self.P
        return [round(self.fx0 + u * P["W"] - v * P["k"], 2), round(-v * P["dy"], 2)]

    def front(self, u0=0.0, u1=1.0, h0=0.0, h1=1.0):
        """A rectangle on the front face: u across, h up (0 ground, 1 top)."""
        P = self.P
        x0, x1 = self.fx0 + u0 * P["W"], self.fx0 + u1 * P["W"]
        return [[x0, -h0 * P["H"]], [x1, -h0 * P["H"]], [x1, -h1 * P["H"]], [x0, -h1 * P["H"]]]

    def left(self):
        return [self.top(0, 0), self.top(0, 1), self.ground(0, 1), self.ground(0, 0)]

    def topq(self, v0=0.0, v1=1.0, u0=0.0, u1=1.0):
        return [self.top(u0, v0), self.top(u1, v0), self.top(u1, v1), self.top(u0, v1)]

    def hull(self):
        return [self.ground(0, 0), self.ground(1, 0), self.top(1, 0), self.top(1, 1), self.top(0, 1),
                self.ground(0, 1)]

    def back_open(self, inset=0.0):
        """The back flap standing up on the back edge, leaning back a little (its inner face to the viewer)."""
        P = self.P
        a, b = self.top(0, 1), self.top(1, 1)
        lean = P["k"] * 0.18
        return [[a[0] + inset, a[1]], [b[0] - inset, b[1]], [b[0] - lean - inset, b[1] - P["Hf"] + inset],
                [a[0] - lean + inset, a[1] - P["Hf"] + inset]]

    def front_open(self, inset=0.0):
        """The front flap hanging out over the front face (its outer face to the viewer)."""
        P = self.P
        a, b = self.top(0, 0), self.top(1, 0)
        return [[a[0] + inset, a[1]], [b[0] - inset, b[1]], [b[0] + P["sh"] - inset, b[1] + P["ho"] - inset],
                [a[0] + P["sh"] + inset, a[1] + P["ho"] - inset]]


def mirror(pts, hy):
    """Points mirrored about the hinge line y = hy: drawn so, the open state's scale_y -1 lays them back."""
    return [[x, round(2 * hy - y, 2)] for x, y in pts]


def joints(G):
    P = G.P
    return {"body": (0.0, 0.0), "lid": (G.top(0.5, 1)[0], G.HY), "flap": (G.top(0.5, 0)[0], G.FY),
            "lid_side": (-P["D"] / 2, -P["H"]), "flap_side": (P["D"] / 2, -P["H"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid in ("body", "lid") else None, z=z)


def blob(r, pts, fill, rad, **kw):
    """Rounded's soft poly: corners filleted by about ``rad`` (outis_anim.fillet), points evenly spaced, smooth."""
    return r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **kw)


def left_of(pts, x):
    """The part of an outline left of the vertical line x (the left face cut from the hull: the same rounded rim,
    nothing past the outline)."""
    return clip(pts, [(x - 1000, -1000), (x, -1000), (x, 1000), (x - 1000, 1000)])


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def empty_views(r, *names):
    for n in names:
        r.draw(n)
    return r.draw()


def tape_band(G, v0, v1):
    return G.topq(v0, v1)


def side_parts(r, J, P, shape, tape):
    """The side-view flaps (the camera a little above: the top shows as a band dy tall). Drawn "side" = closed
    (each flap half the band, taped where they meet), "up@side" = open, mirrored about the hinge: the open state's
    scale_x -1 lays it back (the back flap standing up, leaning back; the front flap hanging out over the front)."""
    D, H, dy = P["D"], P["H"], P["dy"]
    t = P["tw"] * D * 0.25
    lean, hx = P["k"] * P.get("lean_side", 0.45), -D / 2
    part(r, J, "lid_side")
    r.draw("side")
    shape(r, rect(hx, -H - dy, 0, -H))
    tape(r, rect(-t, -H - dy, 0, -H))
    r.draw("up")
    r.draw("up@side")
    up = [[hx, -H], [hx, -H - dy], [hx - lean, -H - dy - P["Hf"]], [hx - lean, -H - P["Hf"]]]
    shape(r, [[round(2 * hx - x, 2), y] for x, y in up])
    r.draw()
    part(r, J, "flap_side")
    hx = D / 2
    r.draw("side")
    shape(r, rect(0, -H - dy, hx, -H))
    tape(r, rect(0, -H - dy, t, -H))
    r.draw("up")
    r.draw("up@side")
    op = [[hx, -H - dy], [hx, -H], [hx + P["sh"] + 4, -H + P["ho"]], [hx + P["sh"] + 4, -H - dy + P["ho"]]]
    shape(r, [[round(2 * hx - x, 2), y] for x, y in op])
    tape(r, [[round(2 * hx - x, 2), y] for x, y in (op[2], op[3], [op[3][0] - 0.5, op[3][1] - P["ho"] * 0.18],
                                                    [op[2][0] - 0.5, op[2][1] - P["ho"] * 0.18])])
    r.draw()


def draw_rounded(r, J, P):
    G = Geo(P)
    rr = P["rr"]
    part(r, J, "body")
    hull = fillet(G.hull(), rr)
    r.poly(even(hull, 3), "$box", smooth=True)
    r.poly(left_of(hull, G.fx0), "$box.shade", stroke="none")
    blob(r, G.topq(0.06, 0.94, 0.05, 0.95), "$inside", 6, stroke="none")
    blob(r, G.topq(0.62, 0.94, 0.05, 0.95), "$box.shade", 5, stroke="none")
    blob(r, G.front(0.5, 0.88, 0.14, 0.42), "$label", 5, stroke="none")
    for i, w in enumerate((0.7, 0.45)):
        y = -P["H"] * (0.33 - i * 0.1)
        x0 = G.fx0 + P["W"] * 0.56
        r.capsule([x0, y], [x0 + P["W"] * 0.26 * w, y], 2.6, 2.6, "$text", stroke="none")
    r.draw("side")
    D, H, dy = P["D"], P["H"], P["dy"]
    blob(r, rect(-D / 2, -H - dy, D / 2, 0), "$box", rr)
    blob(r, rect(-D / 2 + 4, -H - dy + 4, D / 2 - 4, -H - 2), "$inside", 6, stroke="none")
    blob(r, rect(-D * 0.08, -H + 1.5, D * 0.08, -H * 0.62), "$tape", 4, stroke="none")
    r.draw()
    tw = P["tw"] / 2
    part(r, J, "lid")
    r.poly(clip(hull, G.topq(0.5, 1)), "$top", stroke="none")
    blob(r, G.topq(0.5, 0.5 + tw, 0.02, 0.98), "$tape", 2.5, stroke="none")
    r.draw("up")
    blob(r, mirror(G.back_open(), G.HY), "$box", 6)
    blob(r, mirror(G.back_open(5), G.HY), "$box.shade", 5, stroke="none")
    empty_views(r, "side", "up@side")
    part(r, J, "flap")  # front flap: closed on the front half, open hanging out over the front
    r.poly(clip(hull, G.topq(0, 0.5)), "$top", stroke="none")
    blob(r, G.topq(0.5 - tw, 0.5, 0.02, 0.98), "$tape", 2.5, stroke="none")
    r.draw("up")
    blob(r, mirror(G.front_open(), G.FY), "$top", 6)
    a, b = G.front_open()[2:]
    blob(r, mirror([[b[0] + 2, b[1] - P["ho"] * 0.18], [a[0] - 2, a[1] - P["ho"] * 0.18], a, b], G.FY), "$tape", 2.5,
         stroke="none")
    empty_views(r, "side", "up@side")
    side_parts(r, J, P, lambda r_, pts: blob(r_, pts, "$top", 3),
               lambda r_, pts: blob(r_, pts, "$tape", 1.5, stroke="none"))


def draw_simple(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    front = G.front()
    lit, dark = chord_split(front, [G.fx0 + P["W"] * 0.52, 0], [G.fx0 + P["W"], -P["H"] * 0.62], least=6)
    r.poly(G.hull(), "$box")
    if dark:
        r.poly(dark, "$box.shade", stroke="none")
    r.poly(G.left(), "$box.shade", stroke="none")
    r.poly(G.topq(0.06, 0.94, 0.05, 0.95), "$inside", stroke="none")
    r.poly(G.topq(0.62, 0.94, 0.05, 0.95), "$box.shade", stroke="none")
    r.poly(G.front(0.48, 0.86, 0.14, 0.42), "$label", stroke="none")
    for i, w in enumerate((0.7, 0.45)):
        y = -P["H"] * (0.33 - i * 0.1)
        x0 = G.fx0 + P["W"] * 0.53
        r.poly(rect(x0, y - 2.6, x0 + P["W"] * 0.28 * w, y + 2.6), "$text", stroke="none")
    r.draw("side")
    D, H, dy = P["D"], P["H"], P["dy"]
    side = rect(-D / 2, -H, D / 2, 0)
    r.poly(rect(-D / 2, -H - dy, D / 2, 0), "$box")
    r.poly(rect(-D / 2 + 3, -H - dy + 3, D / 2 - 3, -H - 1), "$inside", stroke="none")
    _, dk = chord_split(side, [P["D"] * 0.05, 0], [P["D"] / 2, -P["H"] * 0.62], least=6)
    if dk:
        r.poly(dk, "$box.shade", stroke="none")
    r.poly(rect(-P["D"] * 0.08, -P["H"] + 1, P["D"] * 0.08, -P["H"] * 0.62), "$tape", stroke="none")
    r.draw()
    tw = P["tw"] / 2
    part(r, J, "lid")
    r.poly(G.topq(0.5, 1), "$top")
    r.poly(G.topq(0.5, 0.5 + tw), "$tape", stroke="none")
    r.draw("up")
    r.poly(mirror(G.back_open(), G.HY), "$box")
    r.poly(mirror(G.back_open(5), G.HY), "$box.shade", stroke="none")
    empty_views(r, "side", "up@side")
    part(r, J, "flap")
    r.poly(G.topq(0, 0.5), "$top")
    r.poly(G.topq(0.5 - tw, 0.5), "$tape", stroke="none")
    r.draw("up")
    op = G.front_open()
    r.poly(mirror(op, G.FY), "$top")
    a, b = op[2:]
    r.poly(mirror([[b[0], b[1] - P["ho"] * 0.18], [a[0], a[1] - P["ho"] * 0.18], a, b], G.FY), "$tape",
           stroke="none")
    empty_views(r, "side", "up@side")
    side_parts(r, J, P, lambda r_, pts: r_.poly(pts, "$top"), lambda r_, pts: r_.poly(pts, "$tape", stroke="none"))


def draw_professional(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    r.poly(G.hull(), "$box")
    r.poly(G.left(), "$box.shade")
    r.poly(G.topq(), "$box.light")
    r.poly(G.topq(0.05, 0.95, 0.04, 0.96), "$inside")
    r.poly(G.topq(0.6, 0.95, 0.04, 0.96), "$box.shade", stroke="none")
    r.poly(G.front(0.5, 0.9, 0.12, 0.44), "$label")
    x0 = G.fx0 + P["W"] * 0.545
    for i, w in enumerate((0.8, 0.55, 0.7)):
        y = -P["H"] * (0.38 - i * 0.065)
        r.poly(rect(x0, y - 1.4, x0 + P["W"] * 0.3 * w, y + 1.4), "$text", stroke="none")
    for i in range(7):
        x = x0 + i * 4.4
        r.poly(rect(x, -P["H"] * 0.21, x + (2.4 if i % 3 else 3.2), -P["H"] * 0.15), "$text.shade", stroke="none")
    r.draw("side")
    D, H, dy = P["D"], P["H"], P["dy"]
    r.poly(rect(-D / 2, -H, D / 2, 0), "$box.shade")
    r.poly(rect(-D / 2, -H - dy, D / 2, -H), "$box.light")
    r.poly(rect(-D / 2 + 2.5, -H - dy + 2.5, D / 2 - 2.5, -H - 1.5), "$inside")
    r.poly(rect(-P["D"] * 0.07, -P["H"], P["D"] * 0.07, -P["H"] * 0.6), "$tape")
    r.draw()
    tw = P["tw"] / 2
    part(r, J, "lid")
    r.poly(G.topq(0.5, 1), "$box.light")
    r.poly(G.topq(0.5, 0.5 + tw), "$tape")
    r.draw("up")
    r.poly(mirror(G.back_open(), G.HY), "$box")
    r.poly(mirror(G.back_open(4), G.HY), "$box.shade", stroke="none")
    empty_views(r, "side", "up@side")
    part(r, J, "flap")
    r.poly(G.topq(0, 0.5), "$box.light")
    r.poly(G.topq(0.5 - tw, 0.5), "$tape")
    r.poly([G.top(0.08, 0.5 - tw * 0.75), G.top(0.36, 0.5 - tw * 0.75), G.top(0.35, 0.5 - tw * 0.2),
            G.top(0.07, 0.5 - tw * 0.2)], "#ffffff", stroke="none")
    r.draw("up")
    op = G.front_open()
    r.poly(mirror(op, G.FY), "$box.light")
    a, b = op[2:]
    r.poly(mirror([[b[0], b[1] - P["ho"] * 0.16], [a[0], a[1] - P["ho"] * 0.16], a, b], G.FY), "$tape")
    empty_views(r, "side", "up@side")
    side_parts(r, J, P, lambda r_, pts: r_.poly(pts, "$box.light"), lambda r_, pts: r_.poly(pts, "$tape"))


COLOURS = {
    "rounded": {"box": "#e09a4a", "top": "#f5c67f", "inside": "#8a5626", "tape": "#fff3dc", "label": "#ffffff",
                "text": "#9aa3ad", "line": "#5a3410"},
    "simple": {"box": "#d9944c", "top": "#f0bf78", "inside": "#8a5a2e", "tape": "#fff3dc", "label": "#ffffff",
               "text": "#9aa3ad", "line": "#7d4e1e"},
    "professional": {"box": "#c99560", "inside": "#7d5530", "tape": "#e8d2a6", "label": "#f8f5ee",
                     "text": "#9b9ea3", "line": "#523a20"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def split_folds(r, G):
    """Each fold through edge-on as two parts: the closed drawing (the part itself) and the open drawing (a new
    ``<id>_open`` part on the same hinge), so each narrows on its own schedule: at the crossing (half the blend) the
    collapsed flap must lie inside the box's edge, or a hairline pokes past it (the closed flaps are parallelograms
    wider than their hinge by k / 2; the open ones lean or hang out). Returns the scale (x in the three-quarter
    view, y for the side view's back flap) each part holds while its drawing is hidden; pivots sit mid-range."""
    P = G.P
    W, k, fx0, lean, sh = P["W"], P["k"], G.fx0, P["k"] * 0.18, P["sh"]
    safe = 0.96
    m_closed = (W / 2 - k / 4) / (W / 2 + k / 4) * safe
    spec = {  # part: (pivot, crossing scale the hidden side must reach)
        "lid": ((fx0 + W / 2 - 3 * k / 4, G.HY), m_closed),
        "flap": ((fx0 + W / 2 - k / 4, G.FY), m_closed),
        "lid_open": ((fx0 + W / 2 - k - lean / 2, G.HY), (W - lean) / (W + lean) * safe),
        "flap_open": ((fx0 + (W + sh) / 2, G.FY), (W - sh) / (W + sh) * safe),
        "lid_side_open": ((-P["D"] / 2, -P["H"]), P["dy"] / (P["dy"] + P["Hf"]) * safe),
    }
    parts = {p["id"]: p for p in r.data["parts"]}
    for pid in ("lid", "flap", "lid_side"):
        src = parts[pid]
        new = {"id": pid + "_open", "joint": list(src["joint"]), "shapes": [], "parent": "body", "z": src["z"],
               "swaps": {}}
        for name in ("up", "up@side"):
            new["swaps"][name] = src["swaps"].get(name, {"shapes": []})
            src["swaps"][name] = {"shapes": []}
        new["swaps"]["side"] = {"shapes": []}
        r.data["parts"].insert(r.data["parts"].index(src) + 1, new)
        parts[new["id"]] = new
    for pid, (pivot, _) in spec.items():
        parts[pid]["joint"] = [round(pivot[0], 2), round(pivot[1], 2)]
    return {pid: round(2 * m - 1, 4) for pid, (_, m) in spec.items()}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Package", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {pid: {"swap": "side"} for pid in ("body", "lid", "flap", "lid_open", "flap_open", "lid_side",
                                                      "lid_side_open", "flap_side")})
    fold = split_folds(r, G)
    shut = {"swap": "plain", "scale_y": 1, "scale_x": 1}
    up = {"swap": "up", "scale_y": -1, "scale_x": 1}
    side = {"swap": "side", "scale_y": 1, "scale_x": 1}
    hidden = {pid: shut for pid in ("lid_side", "lid_side_open", "flap_side")}
    r.state("closed", {"lid": shut, "flap": shut, "lid_open": dict(shut, scale_x=fold["lid_open"]),
                       "flap_open": dict(shut, scale_x=fold["flap_open"]), **hidden})
    r.state("open", {"lid": dict(up, scale_x=fold["lid"]), "flap": dict(up, scale_x=fold["flap"]),
                     "lid_open": up, "flap_open": up, **hidden})
    flat = {pid: side for pid in ("lid", "flap", "lid_open", "flap_open")}
    r.state("closed@side", {**flat, "lid_side": side, "flap_side": side,
                            "lid_side_open": dict(side, scale_y=fold["lid_side_open"])})
    turn = {"swap": "up", "scale_y": 1, "scale_x": -1}
    r.state("open@side", {**flat, "lid_side": turn, "flap_side": turn, "lid_side_open": turn})
    look = {"rounded": "chunky soft", "simple": "crisp cut-card", "professional": "clean"}[style]
    r.data["description"] = (f"{style.capitalize()} {look} kraft cardboard package, three-quarter view, taped flaps "
                             "and a white label; side view; states closed, open (the flaps fold out on their "
                             "hinges).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch2",
                                                  "package"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"package-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
