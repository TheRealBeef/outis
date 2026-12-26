#!/usr/bin/env python3
"""Door in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the frame with the dark doorway, the right jamb's inner face and the threshold)
  + door (std door: the leaf, its joint on the hinge at the right jamb's foot) + door_side (the leaf as the side
  view shows it, its own pivot on the side-view hinge);
- ``PROPS``: proportions per style (opening, frame, depth, corner radius, knob, open fold);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (closed, open).

    python scripts/dev/assets/items/door.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/door.py --style simple --save

Drawn three-quarter: a panelled door in its frame, the frame's depth receding up-left (the left end and the top
show). Open = the leaf swings into the room on its right-hand hinge (three-quarter: scale_x about the hinge joint,
the leaf narrows against the right jamb and the dark doorway shows; side, drawn edge-on like the window: the frame
slab with the leaf's edge mid-depth, door_side widens from behind the slab to the leaf seen swung back).
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="door", name="door", emoji="1F6AA", group="objects", subgroup="household",
            tags=["door", "doorway", "entrance", "exit", "front door", "house", "home", "open", "close"],
            kind="object", template="object_hinged", size_cm={"h": 215}, drawn="three_quarter", main="wood", tier=1)

SKELETON = {"body": (None, 0, "body"), "door": ("body", 2, "door"), "door_side": ("body", -1, None)}

PROPS = {
    "rounded": {"W": 76, "H": 146, "t": 13, "tt": 14, "k": 14, "dy": 11, "Ds": 22, "rr": 11, "kr": 6.5,
                "open": 0.34, "sopen": 1.0, "th": 6},
    "simple": {"W": 74, "H": 152, "t": 10, "tt": 11, "k": 14, "dy": 10, "Ds": 20, "rr": 2.5, "kr": 5.5,
               "open": 0.34, "sopen": 1.0, "th": 5},
    "professional": {"W": 72, "H": 158, "t": 8, "tt": 9, "k": 13, "dy": 9, "Ds": 18, "rr": 1.5, "kr": 4,
                     "open": 0.34, "sopen": 1.0, "th": 4},
}


class Geo:
    """The three-quarter frame shared by every style (front plane at depth 0, back plane shifted by -k, -dy)."""

    def __init__(self, P):
        self.P = P
        self.X0 = round(-(P["W"] / 2 + P["t"]) + P["k"] / 2, 2)
        self.X1 = round(self.X0 + P["W"] + 2 * P["t"], 2)
        self.ox0 = round(self.X0 + P["t"], 2)
        self.ox1 = round(self.ox0 + P["W"], 2)
        self.Hf = P["H"] + P["tt"]

    def hull(self):
        """The frame slab: front face + left end + top as one hexagon."""
        P, X0, X1, Hf = self.P, self.X0, self.X1, self.Hf
        k, dy = P["k"], P["dy"]
        return [[X0, 0], [X1, 0], [X1, -Hf], [X1 - k, -Hf - dy], [X0 - k, -Hf - dy], [X0 - k, -dy]]

    def end(self):
        P, X0, Hf = self.P, self.X0, self.Hf
        return [[X0, 0], [X0, -Hf], [X0 - P["k"], -Hf - P["dy"]], [X0 - P["k"], -P["dy"]]]

    def top(self):
        P, X0, X1, Hf = self.P, self.X0, self.X1, self.Hf
        return [[X0, -Hf], [X1, -Hf], [X1 - P["k"], -Hf - P["dy"]], [X0 - P["k"], -Hf - P["dy"]]]

    def hole(self):
        return [[self.ox0, 0], [self.ox1, 0], [self.ox1, -self.P["H"]], [self.ox0, -self.P["H"]]]

    def jamb(self):
        """The right jamb's inner face, seen through the opening (it faces left, towards the viewer's side)."""
        P, ox1, H = self.P, self.ox1, self.P["H"]
        return [[ox1, -H], [ox1, 0], [ox1 - P["k"], -P["dy"]], [ox1 - P["k"], -H]]

    def sill(self):
        P = self.P
        return [[self.ox0, 0], [self.ox1, 0], [self.ox1 - P["k"], -P["dy"]], [self.ox0, -P["dy"]]]

    def leaf(self, u0=0.0, u1=1.0, h0=0.0, h1=1.0):
        """A rectangle on the leaf (u 0..1 left to right, h 0..1 bottom to top)."""
        P, ox0 = self.P, self.ox0
        x0, x1 = ox0 + u0 * P["W"], ox0 + u1 * P["W"]
        y0, y1 = -h0 * P["H"] - (1.5 if h0 == 0 else 0), -h1 * P["H"]
        return [[round(x0, 2), round(y0, 2)], [round(x1, 2), round(y0, 2)], [round(x1, 2), round(y1, 2)],
                [round(x0, 2), round(y1, 2)]]

    def pt(self, u, h):
        P = self.P
        return [round(self.ox0 + u * P["W"], 2), round(-h * P["H"], 2)]


PANELS = ((0.2, 0.8, 0.56, 0.9), (0.2, 0.8, 0.1, 0.45))
KNOB = (0.14, 0.47)


def joints(G, P):
    hx = P["th"] / 2
    return {"body": (0.0, 0.0), "door": (G.ox1, 0.0), "door_side": (hx, 0.0)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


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
    """Extra points along long edges about ``step`` apart (smoothing overshoots where short fillet segments meet
    long straight edges)."""
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n = max(1, int(math.dist(p, q) // max(step, 1)))
        out += [[round(p[0] + (q[0] - p[0]) * j / n, 2), round(p[1] + (q[1] - p[1]) * j / n, 2)] for j in range(n)]
    return out


def spoly(r, pts, fill, rad, **kw):
    """Rounded's soft poly: filleted corners, evenly spaced points, smoothed."""
    return r.poly(even(soft(pts, rad), max(rad * 0.6, 3)), fill, smooth=True, **kw)


def facet(cx, cy, rad, n=8):
    return [[round(cx + rad * math.cos(2 * math.pi * (i + 0.5) / n), 2),
             round(cy + rad * math.sin(2 * math.pi * (i + 0.5) / n), 2)] for i in range(n)]


def side_leaf(P, hx):
    """The leaf seen swung back in the side view: from the hinge (hx) out to the left, full height."""
    W, H = P["W"], P["H"]
    return [[hx - W, 0], [hx, 0], [hx, -H], [hx - W, -H]], W, H


def side_edge(P):
    """Side view: the closed leaf seen on edge, a wood strip mid-depth in the frame slab (under the head)."""
    th = P["th"]
    return [[-th / 2, -P["H"]], [th / 2, -P["H"]], [th / 2, -1.5], [-th / 2, -1.5]]


def edge_drawing(r, P, hx):
    """door_side's "edge" drawing (the side view at rest): the face already folded behind the slab."""
    w = P["W"] * side_shut(P)
    r.draw("edge")
    r.poly([[hx - w, 0], [hx, 0], [hx, -P["H"]], [hx - w, -P["H"]]], "$wood", stroke="none")
    r.draw()


def style_of(r):
    return (r.data.get("asset") or {}).get("style")


def leaf_edge(r, P, G, style):
    """The closed leaf on edge, in the slab (side view), on the door part: "side" at rest / closed, "side_open"
    empty once it swings out (was on the frame: stayed in the slab when open)."""
    r.draw("side")
    edge = side_edge(P)
    r.poly(edge, "$wood", stroke="none")
    if style == "simple":
        chord(r, edge, (-P["Ds"] / 2, 0), (P["Ds"] / 2, -G.Hf * 0.5), "$wood.shade")
    r.draw("side_open")
    r.draw()


def side_shut(P):
    """door_side's closed squash: the leaf folded behind the slab, from the hinge to the slab's far (left) edge."""
    return round((P["th"] / 2 + P["Ds"] / 2 - 2) / P["W"], 4)


def draw_rounded(r, J, P):
    G = Geo(P)
    rr = P["rr"]
    part(r, J, "body")
    spoly(r, G.hull(), "$frame", rr)
    spoly(r, G.end(), "$frame.shade", 3, stroke="none")
    spoly(r, G.hole(), "$dark", rr * 0.6, stroke="none")
    r.poly(G.jamb(), "$frame.shade", stroke="none")
    r.poly(G.sill(), "$frame", stroke="none")
    Ds, Hf = P["Ds"], G.Hf
    r.draw("side")
    spoly(r, [[-Ds / 2, -Hf], [Ds / 2, -Hf], [Ds / 2, 0], [-Ds / 2, 0]], "$frame", 6)
    r.draw()
    part(r, J, "door")
    spoly(r, G.leaf(), "$wood", rr * 0.6)
    for u0, u1, h0, h1 in PANELS:
        spoly(r, G.leaf(u0, u1, h0, h1), "$panel", 6, stroke="none")
    kx, ky = G.pt(*KNOB)
    r.circle(kx, ky, P["kr"], "$brass", stroke="none")
    leaf_edge(r, P, G, style_of(r))
    part(r, J, "door_side")
    hx = J["door_side"][0]
    edge_drawing(r, P, hx)
    leaf, W, H = side_leaf(P, hx)
    r.draw("side")
    spoly(r, leaf, "$wood", rr * 0.6)
    for u0, u1, h0, h1 in PANELS:
        spoly(r, [[hx - W * (1 - u0), -H * h0], [hx - W * (1 - u1), -H * h0], [hx - W * (1 - u1), -H * h1],
                  [hx - W * (1 - u0), -H * h1]], "$panel", 6, stroke="none")
    r.circle(hx - W * (1 - KNOB[0]), -H * KNOB[1], P["kr"], "$brass", stroke="none")
    r.draw()


def chord(r, pts, a, b, fill):
    dark = chord_split(pts, a, b, least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], fill, stroke="none")


def draw_simple(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    r.poly(G.hull(), "$frame")
    r.poly(G.end(), "$frame.shade", stroke="none")
    r.poly(G.hole(), "$dark", stroke="none")
    r.poly(G.jamb(), "$frame.shade", stroke="none")
    r.poly(G.sill(), "$frame", stroke="none")
    Ds, Hf = P["Ds"], G.Hf
    r.draw("side").poly([[-Ds / 2, -Hf], [Ds / 2, -Hf], [Ds / 2, 0], [-Ds / 2, 0]], "$frame")
    chord(r, [[-Ds / 2, -Hf], [Ds / 2, -Hf], [Ds / 2, 0], [-Ds / 2, 0]], (-Ds / 2, 0), (Ds / 2, -Hf * 0.5),
          "$frame.shade")
    r.draw()
    part(r, J, "door")
    leaf = G.leaf()
    r.poly(leaf, "$wood")
    a, b = G.pt(0.3, 0), G.pt(1, 0.5)
    for u0, u1, h0, h1 in PANELS:
        pan = G.leaf(u0, u1, h0, h1)
        lit, dark = chord_split(pan, a, b, least=3)
        r.poly([list(p) for p in (lit or pan)], "$panel", stroke="none")
    chord(r, leaf, a, b, "$wood.shade")
    for u0, u1, h0, h1 in PANELS:
        dark = chord_split(G.leaf(u0, u1, h0, h1), a, b, least=3)[1]
        if dark:
            r.poly([list(p) for p in dark], "$panel.shade", stroke="none")
    kx, ky = G.pt(*KNOB)
    r.poly(facet(kx, ky, P["kr"], 8), "$brass", stroke="none")
    leaf_edge(r, P, G, style_of(r))
    part(r, J, "door_side")
    hx = J["door_side"][0]
    edge_drawing(r, P, hx)
    leaf, W, H = side_leaf(P, hx)
    r.draw("side").poly(leaf, "$wood")
    for u0, u1, h0, h1 in PANELS:
        r.poly([[hx - W * (1 - u0), -H * h0], [hx - W * (1 - u1), -H * h0], [hx - W * (1 - u1), -H * h1],
                [hx - W * (1 - u0), -H * h1]], "$panel", stroke="none")
    chord(r, leaf, (hx - W * 0.7, 0), (hx, -H * 0.5), "$wood.shade")
    r.poly(facet(hx - W * (1 - KNOB[0]), -H * KNOB[1], P["kr"], 8), "$brass", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    r.poly(G.hull(), "$frame")
    r.poly(G.end(), "$frame.shade")
    r.poly(G.top(), "$frame.light")
    r.poly(G.hole(), "$dark", stroke="none")
    r.poly(G.jamb(), "$frame.shade")
    r.poly(G.sill(), "$frame")
    Ds, Hf = P["Ds"], G.Hf
    r.draw("side").poly([[-Ds / 2, -Hf], [Ds / 2, -Hf], [Ds / 2, 0], [-Ds / 2, 0]], "$frame")
    r.poly([[-Ds / 2, -Hf], [-Ds / 2 + 5, -Hf], [-Ds / 2 + 5, 0], [-Ds / 2, 0]], "$frame.shade", stroke="none")
    r.draw()
    part(r, J, "door")
    r.poly(G.leaf(), "$wood")
    for u0, u1, h0, h1 in PANELS:
        r.rrect(*_box(G.leaf(u0, u1, h0, h1)), 1.5, "$panel")
        x0, y0, w, h = _box(G.leaf(u0, u1, h0, h1))
        r.poly([[x0, y0], [x0 + w, y0], [x0 + w - 3, y0 + 3], [x0 + 3, y0 + 3], [x0 + 3, y0 + h - 3],
                [x0, y0 + h]], "$panel.shade", stroke="none")
    r.poly(G.leaf(0.9, 1.0, 0.0, 1.0), "$wood.shade", stroke="none")
    for h in (0.16, 0.82):
        x, y = G.pt(0.985, h)
        r.rrect(x - 2.5, y - 7, 4, 14, 1, "$metal")
    kx, ky = G.pt(*KNOB)
    r.rrect(kx - 3, ky - 11, 6, 22, 2, "$brass.shade")
    r.circle(kx, ky, P["kr"], "$brass")
    r.poly([[kx - 2.6, ky - 1.0], [kx - 1.2, ky - 3.2], [kx + 0.4, ky - 2.6], [kx - 1.6, ky - 0.2]], "$brass.light",
           stroke="none")
    a, b, c, d = G.pt(0.06, 0.62), G.pt(0.11, 0.62), G.pt(0.11, 0.9), G.pt(0.06, 0.9)
    r.poly([a, b, c, d], "$wood.light", stroke="none")
    leaf_edge(r, P, G, style_of(r))
    part(r, J, "door_side")
    hx = J["door_side"][0]
    edge_drawing(r, P, hx)
    leaf, W, H = side_leaf(P, hx)
    r.draw("side").poly(leaf, "$wood")
    for u0, u1, h0, h1 in PANELS:
        x0, x1 = hx - W * (1 - u0), hx - W * (1 - u1)
        r.rrect(x0, -H * h1, x1 - x0, H * (h1 - h0), 1.5, "$panel")
    r.poly([[hx - W * 0.12, 0], [hx, 0], [hx, -H], [hx - W * 0.12, -H]], "$wood.shade", stroke="none")
    r.circle(hx - W * (1 - KNOB[0]), -H * KNOB[1], P["kr"], "$brass")
    r.draw()


def _box(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


COLOURS = {
    "rounded": {"wood": "#c9733a", "panel": "#e0955a", "frame": "#ffe2b0", "brass": "#ffd23f", "dark": "#4a3a30",
                "line": "#4f2a0e"},
    "simple": {"wood": "#c98a4b", "panel": "#dda56a", "frame": "#fff3dc", "brass": "#ffd23f", "dark": "#4a4038",
               "line": "#6b4423"},
    "professional": {"wood": "#975f3c", "panel": "#a96f48", "frame": "#efe3cc", "brass": "#e2b843",
                     "metal": "#9b9ea3", "dark": "#3a3029", "line": "#3c2618"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the door: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G, P)
    r = Rig("Door", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    # side view edge-on: the slab shows the leaf's edge; the face (door_side) folds behind the slab (closed:
    # the face squashed; the rest pose: "edge", the same fold drawn; squashing a thin edge strip would stretch
    # ~10x)
    shut = side_shut(P)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "door": {"swap": "side"},
                    "door_side": {"swap": "edge"}})
    r.state("closed", {"door": {"scale_x": 1}, "door_side": {"scale_x": 1}})
    r.state("open", {"door": {"scale_x": P["open"]}, "door_side": {"scale_x": 1}})
    r.state("closed@side", {"door": {"swap": "side", "scale_x": 1}, "door_side": {"swap": "side", "scale_x": shut}})
    r.state("open@side", {"door": {"swap": "side_open", "scale_x": 1},
                          "door_side": {"swap": "side", "scale_x": P["sopen"]}})
    r.data["description"] = (f"{style.capitalize()} panelled wooden door in its frame, three-quarter view from the "
                             "front; side view; states closed and open (the leaf swings into the room on its "
                             "right-hand hinge, the dark doorway shows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "door"),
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
        sheet.save(os.path.join(a.out, f"door-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
