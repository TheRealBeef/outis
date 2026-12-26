#!/usr/bin/env python3
""""book" (a closed hardback, emoji 1F4D5) in every style (rounded, simple, professional) from one shared
structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the page block lying flat, back board band, spine wrap, ribbon) + spine (the
  round back along the hinge, for the edge-on frames) + half (the opened back half lying behind, folds) + lid
  (std lid: the front cover, on the spine hinge, folds);
- ``PROPS``: proportions per style (width along the spine, depth shift, page block thickness, board, corners);
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + views + states (closed, open) + colour variants.

    python scripts/dev/assets/items/book.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/book.py --style simple --save

Drawn three-quarter: the book lies flat, front cover up, spine at the back (the hinge line); the fore-edge faces
the viewer and the top edge shows at the left end (the depth recedes up-left). The cover is a back-hinged lid:
``lid`` (closed cover, hinge_fold, scale_y -1 lays it shut) and ``half`` (the opened back half: inside board and
pages lying flat behind, z below) fold through edge-on together; open = two page spreads meeting at the gutter.
Three-quarter only (items row views): a flat book's side view is a slab a third as tall, which the sheet's
same-height-per-view check refuses.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, hinge_fold, shade_split  # noqa: E402

META = dict(id="book", name="book", emoji="1F4D5", group="objects", subgroup="book-paper",
            tags=["book", "closed book", "hardback", "reading", "read", "study", "school", "library", "novel"],
            kind="object", template="object_hinged", size_cm={"h": 13}, drawn="three_quarter", main="cover",
            tier=1, aliases=["closed book", "red book", "hardback", "open book"])

SKELETON = {"body": (None, 0, "body"), "spine": ("body", -2, None), "half": ("body", -1, None),
            "lid": ("body", 2, "lid")}

PROPS = {
    "rounded": {"W": 160, "k": 28, "dy": 56, "T": 34, "c": 10, "rr": 12, "e": 0.0, "rib": 10},
    "simple": {"W": 166, "k": 28, "dy": 58, "T": 32, "c": 8, "rr": 3, "e": 0.0, "rib": 9},
    "professional": {"W": 180, "k": 28, "dy": 66, "T": 26, "c": 5, "rr": 2.5, "e": 0.008, "rib": 7},
}


class Geo:
    """The flat book shared by every style: pt(u, h, v) = a point (u 0..1 left to right, h px above the ground,
    v 0 front (fore-edge) .. 1 back (spine); v 1..2 = the opened back half lying behind)."""

    def __init__(self, P):
        self.P = P
        self.x0 = -P["W"] / 2 + P["k"] / 2
        self.HY = -P["T"] - P["dy"]
        self.b = 1.0

    def pt(self, u, h, v):
        P = self.P
        return [round(self.x0 + u * P["W"] - v * P["k"], 2), round(-h - v * P["dy"], 2)]

    def slab(self, h0, h1, u0=0.0, u1=1.0, v0=0.0, v1=1.0):
        """Front face + left end + top of a box: one hexagon."""
        p = self.pt
        return [p(u0, h0, v0), p(u1, h0, v0), p(u1, h1, v0), p(u1, h1, v1), p(u0, h1, v1), p(u0, h0, v1)]

    def front(self, h0, h1, u0=0.0, u1=1.0, v=0.0):
        p = self.pt
        return [p(u0, h0, v), p(u1, h0, v), p(u1, h1, v), p(u0, h1, v)]

    def end(self, h0, h1, v0=0.0, v1=1.0, u=0.0):
        p = self.pt
        return [p(u, h0, v0), p(u, h1, v0), p(u, h1, v1), p(u, h0, v1)]

    def top(self, h, u0=0.0, u1=1.0, v0=0.0, v1=1.0):
        p = self.pt
        return [p(u0, h, v0), p(u1, h, v0), p(u1, h, v1), p(u0, h, v1)]

    def band(self, h0, h1, v1=1.0):
        p = self.pt
        return [p(1, h0, 0), p(1, h1, 0), p(0, h1, 0), p(0, h1, v1), p(0, h0, v1), p(0, h0, 0)]

    def fold(self, pts):
        return [list(q) for q in hinge_fold(pts, self.HY, self.b)]


def joints(G, P):
    hinge = (G.pt(0.5, P["T"], 1)[0], G.HY)
    return {"body": (0.0, 0.0), "spine": hinge, "half": hinge, "lid": hinge}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def empty(r, *names):
    for n in names:
        r.draw(n)
    return r.draw()


def ident(p):
    return p


def spoly(r, pts, fill, rads, **kw):
    """Rounded's soft poly: filleted corners, evenly spaced points, smoothed."""
    return r.poly([list(q) for q in even(fillet(pts, rads, 6), 3)], fill, smooth=True, **kw)


def ribbon_pts(G, P):
    """The bookmark ribbon hanging down the fore-edge from under the cover, a V notch at its end."""
    x, top = G.pt(0.7, P["T"], 0)
    w, bot = P["rib"], -P["c"] - 6
    return [[x - w / 2, top + 1], [x + w / 2, top + 1], [x + w / 2, bot], [x, bot - w * 0.55], [x - w / 2, bot]]


def draw_rounded(r, J, P):
    G = Geo(P)
    T, c, rr = P["T"], P["c"], P["rr"]
    part(r, J, "body")
    spoly(r, G.slab(0, T), "$pages", [rr, rr, 4, 4, 4, rr])
    spoly(r, G.front(c - 1, T, 0, 1), "$pages.shade", 0, stroke="none")
    spoly(r, G.band(0, c), "$cover", [rr, 0, 0, 0, 3, rr], stroke="none")
    spoly(r, G.end(0, T, 0.8, 1.0), "$cover", [3, 3, 0, 0], stroke="none")
    spoly(r, G.top(T, 0.03, 0.97, 0.9, 1.0), "$pages.shade", [3, 3, 0, 0], stroke="none")
    spoly(r, ribbon_pts(G, P), "$cover", 2, stroke="none")
    part(r, J, "spine")
    a, b = G.pt(0, T + c / 2, 1), G.pt(1, T + c / 2, 1)
    r.capsule([a[0] + rr + 4, a[1]], [b[0] - rr - 6, b[1]], c / 2 + 1, fill="$cover")
    part(r, J, "half")
    r.draw("open")
    spoly(r, G.slab(0, T, 0, 1, 1, 2), "$cover", [rr, 4, 4, 4, rr, rr])
    spoly(r, G.top(T, 0.035, 0.965, 1.0, 1.9), "$pages", [2, 2, 6, 6], stroke="none")
    spoly(r, G.end(c, T, 1.0, 1.9), "$pages", [0, 0, 2, 2], stroke="none")
    spoly(r, G.top(T, 0.035, 0.965, 1.0, 1.08), "$pages.shade", [0, 0, 3, 3], stroke="none")
    empty(r, "shut")
    part(r, J, "lid")

    def closed(m):
        spoly(r, m(G.slab(T - 2, T + c)), "$cover", [3, 3, rr, rr, rr, 3])
        spoly(r, m(G.top(T + c, 0.3, 0.72, 0.28, 0.66)), "$gold", [4, 4, 4, 4], stroke="none")

    closed(ident)
    r.draw("down")
    closed(G.fold)
    empty(r, "open")


def draw_simple(r, J, P):
    G = Geo(P)
    T, c = P["T"], P["c"]
    part(r, J, "body")
    r.poly(G.slab(0, T), "$pages")
    r.poly(G.band(0, c), "$cover", stroke="none")
    r.poly(G.end(0, T, 0.82, 1.0), "$cover", stroke="none")
    r.poly(G.front(c, T, 0, 1), "$pages.shade", stroke="none")
    r.poly(G.top(T, 0.03, 0.97, 0.91, 1.0), "$pages.shade", stroke="none")
    r.poly(ribbon_pts(G, P), "$cover", stroke="none")
    part(r, J, "spine")
    a, b = G.pt(0.06, T + c, 1), G.pt(0.9, T + c, 1)
    r.poly([[a[0], a[1] - 1], [b[0], b[1] - 1], [b[0], b[1] + c], [a[0], a[1] + c]], "$cover")
    part(r, J, "half")
    r.draw("open")
    r.poly(G.slab(0, T, 0, 1, 1, 2), "$cover")
    r.poly(G.top(T, 0.035, 0.965, 1.0, 1.92), "$pages", stroke="none")
    r.poly(G.end(c, T, 1.0, 1.92), "$pages", stroke="none")
    r.poly(G.top(T, 0.035, 0.965, 1.0, 1.08), "$pages.shade", stroke="none")
    empty(r, "shut")
    part(r, J, "lid")

    def closed(m):
        top = G.top(T + c, 0, 1, 0, 1)
        r.poly(m(G.slab(T - 2, T + c)), "$cover")
        _l, dk = shade_split(top, G.pt(0.62, T + c, 0), G.pt(1, T + c, 0.62), least=6)
        if dk:
            r.poly(m([list(q) for q in dk]), "$cover.shade", stroke="none")
        r.poly(m(G.front(T - 2, T + c)), "$cover.shade", stroke="none")
        r.poly(m(G.top(T + c, 0.3, 0.7, 0.3, 0.66)), "$gold", stroke="none")

    closed(ident)
    r.draw("down")
    closed(G.fold)
    empty(r, "open")


def draw_professional(r, J, P):
    G = Geo(P)
    T, c = P["T"], P["c"]
    part(r, J, "body")
    r.poly(G.slab(0, T), "$pages")
    r.poly(G.band(0, c), "$cover")
    r.poly(G.end(0, T, 0.86, 1.0), "$cover")
    h = c + (T - c) * 0.5
    r.poly(G.front(h - 1.5, h + 1.5, 0.02, 0.98), "$pages.shade", stroke="none")
    r.poly(G.end(h - 1.5, h + 1.5, 0.04, 0.84), "$pages.shade", stroke="none")
    r.poly(G.top(T, 0.02, 0.98, 0.93, 1.0), "$pages.shade", stroke="none")
    for v in (0.22, 0.34, 0.46, 0.58, 0.7):
        r.poly(G.top(T, 0.12, 0.88 if v < 0.7 else 0.6, v, v + 0.048), "$pages.shade", stroke="none")
    r.poly(ribbon_pts(G, P), "$cover")
    part(r, J, "spine")
    a, b = G.pt(0, T + c / 2, 1), G.pt(1, T + c / 2, 1)
    r.capsule([a[0] + 4, a[1]], [b[0] - 8, b[1]], c / 2 + 2, fill="$cover")
    part(r, J, "half")
    r.draw("open")
    r.poly(G.slab(0, T, -P["e"], 1 + P["e"], 1, 2), "$cover")
    r.poly(G.top(T, 0.02, 0.98, 1.0, 1.95), "$pages")
    r.poly(G.end(c, T, 1.0, 1.95), "$pages")
    r.poly(G.top(T, 0.02, 0.98, 1.0, 1.07), "$pages.shade", stroke="none")
    for v in (1.3, 1.42, 1.54, 1.66, 1.78):
        r.poly(G.top(T, 0.12, 0.88 if v < 1.7 else 0.55, v, v + 0.048), "$pages.shade", stroke="none")
    empty(r, "shut")
    part(r, J, "lid")
    e = P["e"]

    def closed(m):
        r.poly(m(G.slab(T - 1, T + c, -e, 1 + e, -0.02, 1)), "$cover")
        r.poly(m(G.front(T - 1, T + c * 0.5, -e, 1 + e, -0.02)), "$cover.shade", stroke="none")
        r.poly(m(G.top(T + c, 0.3, 0.7, 0.3, 0.64)), "$gold")
        r.poly(m(G.top(T + c, 0.36, 0.64, 0.42, 0.48)), "$gold.shade", stroke="none")
        r.poly(m(G.top(T + c, 0.06, 0.13, 0.86, 0.94)), "$gold")
        a1, a2 = G.pt(0.05, T + c, 0.82), G.pt(0.3, T + c, 0.82)
        b1, b2 = G.pt(0.28, T + c, 0.74), G.pt(0.05, T + c, 0.74)
        r.poly(m([a1, a2, b1, b2]), "$cover.light", stroke="none")

    closed(ident)
    r.draw("down")
    closed(G.fold)
    empty(r, "open")


COLOURS = {
    "rounded": {"cover": "#e8443a", "pages": "#fff3dc", "gold": "#f0b040", "line": "#5a1410"},
    "simple": {"cover": "#e8443a", "pages": "#fff3dc", "gold": "#ffd23f", "line": "#8e2a22"},
    "professional": {"cover": "#c94a3f", "pages": "#f8efdc", "gold": "#e2b843", "line": "#521e19"},
}
VARIANTS = {
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f6e38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "orange": {"rounded": ("#ff7a2e", "#5a2a0e"), "simple": ("#ff9a2e", "#94521a"),
               "professional": ("#d9843a", "#583518")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky soft toy book", "simple": "a crisp cut-card book with straight-chord shade",
        "professional": "a thin real-ratio hardback with page lines, a gloss streak and a gold title label"}


def build(style: str) -> Rig:
    """One style of the book: the shared skeleton and metadata, that style's drawing, views, states, variants."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G, P)
    r = Rig("Book", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    b = G.b
    r.state("closed", {"lid": {"swap": "down", "scale_y": -b}, "half": {"swap": "shut", "scale_y": -b}})
    r.state("open", {"lid": {"swap": "open", "scale_y": 1}, "half": {"swap": "open", "scale_y": 1}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"cover": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} closed hardback book lying flat, cover up, spine at the back, "
                             f"three-quarter view from the front: {LOOK[style]}; red cover, cream pages, gold "
                             "label, bookmark ribbon; states closed and open (the cover "
                             "swings back over the spine and lies flat: two page spreads); colour variants "
                             f"{', '.join(VARIANTS)}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "book"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"book-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
