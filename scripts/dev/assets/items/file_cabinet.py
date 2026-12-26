#!/usr/bin/env python3
"""File cabinet in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the steel cabinet with its two lower drawers, the top drawer's dark slot) +
  box (the top drawer's tray: left side and the open top with hanging folders, child of the drawer, under the
  cover) + cover (the cabinet faces the tray slides out from under: left end, front band above the slot, top) +
  drawer (the top drawer's front, slides out) + handle (std handle: its pull, rides on the drawer);
- ``PROPS``: proportions per style (front width, height, depth shift, plinth, top band, corner radius, pull);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (closed, open).

    python scripts/dev/assets/items/file_cabinet.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/file_cabinet.py --style simple --save

Drawn three-quarter: the cabinet stands upright, front to the viewer turned a little right (the depth recedes
up-left: the left end and the top show). The top drawer slides straight out towards the viewer (down-right in the
three-quarter view, right in the side view) by the state's x / y: no hinge, no swap, so it never snaps. Its tray
is always drawn and sits under ``cover`` (the faces above / left of the slot), so only the part that is out shows.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, shade_split, in_px  # noqa: E402

META = dict(id="file_cabinet", name="file cabinet", emoji="1F5C4 FE0F", group="objects", subgroup="office",
            tags=["file cabinet", "filing cabinet", "cabinet", "drawers", "files", "folders", "office", "archive"],
            kind="object", template="object_hinged", size_cm={"h": 102}, drawn="three_quarter", main="steel",
            tier=1, aliases=["filing cabinet", "file drawer"])

SKELETON = {"body": (None, 0, "body"), "box": ("drawer", 1, None), "cover": ("body", 2, None),
            "drawer": ("body", 3, None), "handle": ("drawer", 4, "handle")}

PROPS = {
    "rounded": {"W": 92, "H": 150, "k": 34, "dy": 24, "D": 88, "B": 10, "T": 9, "e": 7, "g": 7, "rr": 13,
                "o": 0.75, "pw": 0.42, "pt": 9, "lw": 26, "lh": 12},
    "simple": {"W": 86, "H": 156, "k": 32, "dy": 22, "D": 92, "B": 9, "T": 7, "e": 6, "g": 6, "rr": 4,
               "o": 0.75, "pw": 0.4, "pt": 7, "lw": 24, "lh": 11},
    "professional": {"W": 78, "H": 164, "k": 34, "dy": 21, "D": 98, "B": 8, "T": 5, "e": 4, "g": 4, "rr": 2,
                     "o": 0.75, "pw": 0.36, "pt": 5, "lw": 22, "lh": 10},
}


class Geo:
    """The three-quarter cabinet shared by every style: pt(u, h, v) = a point on the cabinet (u 0..1 left to
    right, h px above the ground, v 0..1 front to back; v < 0 = in front of the cabinet)."""

    def __init__(self, P):
        self.P = P
        self.x0 = -P["W"] / 2 + P["k"] / 2
        H, B, T, g = P["H"], P["B"], P["T"], P["g"]
        dh = (H - T - B - 2 * g) / 3
        self.dr = [(B + i * (dh + g), B + i * (dh + g) + dh) for i in range(3)]
        self.ue = P["e"] / P["W"]

    def pt(self, u, h, v):
        P = self.P
        return [round(self.x0 + u * P["W"] - v * P["k"], 2), round(-h - v * P["dy"], 2)]

    def hull(self, h0, h1):
        p = self.pt
        return [p(0, h0, 0), p(1, h0, 0), p(1, h1, 0), p(1, h1, 1), p(0, h1, 1), p(0, h0, 1)]

    def front(self, h0, h1, u0=0.0, u1=1.0, v=0.0):
        p = self.pt
        return [p(u0, h0, v), p(u1, h0, v), p(u1, h1, v), p(u0, h1, v)]

    def end(self, h0, h1, v0=0.0, v1=1.0, u=0.0):
        p = self.pt
        return [p(u, h0, v0), p(u, h1, v0), p(u, h1, v1), p(u, h0, v1)]

    def top(self, h, u0=0.0, u1=1.0, v0=0.0, v1=1.0):
        p = self.pt
        return [p(u0, h, v0), p(u1, h, v0), p(u1, h, v1), p(u0, h, v1)]

    def panel(self, i):
        """Drawer i's front."""
        h0, h1 = self.dr[i]
        return self.ue, 1 - self.ue, h0, h1

    def shift(self):
        """The open drawer's slide: (dx, dy) rig px for the pull-out o (towards the viewer)."""
        o = self.P["o"]
        return round(o * self.P["k"], 2), round(o * self.P["dy"], 2)


def joints(G, P):
    u0, u1, h0, h1 = G.panel(2)
    mid = tuple(G.pt(0.5, (h0 + h1) / 2, 0))
    return {"body": (0.0, 0.0), "box": mid, "cover": (0.0, -P["H"] / 2), "drawer": mid,
            "handle": tuple(G.pt(0.5, pull_h(G, 2), 0))}


def pull_h(G, i):
    h0, h1 = G.dr[i]
    return h0 + (h1 - h0) * 0.42


def label_h(G, i):
    h0, h1 = G.dr[i]
    return h0 + (h1 - h0) * 0.72


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def softpts(pts, rad, step=3.0):
    """Filleted corners, evenly spaced points (rounded's smooth hull; also the clip window)."""
    out = []
    n = len(pts)
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % n]
        da, db = math.dist(a, p) or 1, math.dist(b, p) or 1
        ka, kb = min(rad, da * 0.45) / da, min(rad, db * 0.45) / db
        p0 = [p[0] + (a[0] - p[0]) * ka, p[1] + (a[1] - p[1]) * ka]
        p1 = [p[0] + (b[0] - p[0]) * kb, p[1] + (b[1] - p[1]) * kb]
        for j in range(7):
            t = j / 6
            out.append([(1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p[0] + t * t * p1[0],
                        (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p[1] + t * t * p1[1]])
    return [[round(x, 2), round(y, 2)] for x, y in even(out, step)]


def convex(pts):
    """Convex hull (monotone chain) of a point list: a clip window from a smoothed outline (even() leaves
    hairline dents)."""
    ps = sorted({(round(x, 2), round(y, 2)) for x, y in pts})

    def half(seq):
        out = []
        for p in seq:
            while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                     - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out
    lo, hi = half(ps), half(ps[::-1])
    return [list(p) for p in lo[:-1] + hi[:-1]]


def cut(pts, win):
    return [list(q) for q in clip(pts, convex(win))]


def folders(G, P):
    """Hanging folders in the tray as the drawer stands closed (local: v 0 = the drawer front): back to front, each
    a sheet across the tray with a tab peeking over the rim."""
    u0, u1, h0, h1 = G.panel(2)
    out = []
    for j, (v, tab) in enumerate(((0.62, 0.62), (0.44, 0.2), (0.26, 0.5))):
        a, b = u0 + 0.12, u1 - 0.08
        sheet = [G.pt(a, h1 - 8, v), G.pt(b, h1 - 8, v), G.pt(b, h1 + 1, v), G.pt(a, h1 + 1, v)]
        t0 = a + (b - a - 0.28) * tab
        tabp = [G.pt(t0, h1, v), G.pt(t0 + 0.28, h1, v), G.pt(t0 + 0.25, h1 + 6, v), G.pt(t0 + 0.03, h1 + 6, v)]
        out.append((sheet, tabp, j))
    return out


def tray(G, P):
    """The top drawer's tray (local, closed): opening at the rim, left wall; v 0 .. o + a little."""
    u0, u1, h0, h1 = G.panel(2)
    d = P["o"] + 0.06
    return G.top(h1, u0, u1, 0, d), G.end(h0 + 2, h1, 0, d, u=u0)


def side_geo(P):
    D, H = P["D"], P["H"]
    return [[-D / 2, -H], [D / 2, -H], [D / 2, 0], [-D / 2, 0]]


def side_drawers(G, P):
    """(h0, h1) of each drawer front in the side view (front at x D / 2)."""
    return G.dr


def draw_rounded(r, J, P):
    G = Geo(P)
    H, B, rr, D = P["H"], P["B"], P["rr"], P["D"]
    hull = softpts(G.hull(0, H), rr)
    part(r, J, "body")
    r.poly(hull, "$steel", smooth=True)
    r.poly(cut(G.end(0, H), hull), "$steel.shade", stroke="none")
    r.poly(cut(G.front(0, B), hull), "$steel.shade", stroke="none")
    bay = G.front(B - P["g"] / 2, G.dr[2][1] + P["g"] / 2, G.ue - 0.02, 1 - G.ue + 0.02)
    r.poly(softpts(bay, 4, 2), "$steel.shade", smooth=True, stroke="none")
    for i in range(3):
        u0, u1, h0, h1 = G.panel(i)
        q = softpts(G.front(h0, h1, u0, u1), 5, 2)
        r.poly(q, "$inside" if i == 2 else "$steel", smooth=True, stroke="none")
        if i < 2:
            drawer_face(r, G, P, i, "rounded", body=True)
    r.draw("side")
    side = side_geo(P)
    r.poly(softpts(side, rr), "$steel", smooth=True)
    for i in range(2):
        side_pull(r, G, P, i, "rounded")
    r.draw()
    part(r, J, "box")
    opening, wall = tray(G, P)
    r.poly(softpts(opening, 3, 2), "$inside", smooth=True)
    for sheet, tabp, j in folders(G, P):
        r.poly(softpts(sheet + [], 2, 2), "$folder", smooth=True, stroke="none")
        r.poly(softpts(tabp, 2, 1.5), "$folder", smooth=True, stroke="none")
    r.poly(softpts(wall, 3, 2), "$steel.shade", smooth=True)
    r.draw("side")
    side_tray(r, G, P, "rounded")
    r.draw()
    part(r, J, "cover")
    hb = G.dr[2][1]
    r.poly(cut(G.top(H), hull), "$steel", stroke="none")
    r.poly(cut(G.front(hb, H + 2), hull), "$steel", stroke="none")
    r.poly(cut(G.front(G.dr[2][0] - P["g"], hb + 1, 0, G.ue), hull), "$steel", stroke="none")
    r.poly(cut(G.end(0, H), hull), "$steel.shade", stroke="none")
    r.draw("side")
    r.poly(softpts(side, rr), "$steel", smooth=True, stroke="none")
    r.poly(cut([[-D / 2, -B], [D / 2, -B], [D / 2, 0], [-D / 2, 0]], softpts(side, rr)), "$steel.shade",
           stroke="none")
    r.draw()
    part(r, J, "drawer")
    u0, u1, h0, h1 = G.panel(2)
    r.poly(softpts(G.front(h0, h1, u0, u1), 5, 2), "$steel", smooth=True)
    drawer_face(r, G, P, 2, "rounded")
    r.draw("side")
    side_front(r, G, P, "rounded")
    r.draw()
    part(r, J, "handle")
    pull(r, G, P, 2, "rounded")
    r.draw("side")
    side_pull(r, G, P, 2, "rounded", own=True)
    r.draw()


def draw_simple(r, J, P):
    G = Geo(P)
    H, B, D = P["H"], P["B"], P["D"]
    hull = G.hull(0, H)
    part(r, J, "body")
    r.poly(hull, "$steel")
    r.poly(G.end(0, H), "$steel.shade", stroke="none")
    bay = G.front(B - P["g"] / 2, G.dr[2][1] + P["g"] / 2, G.ue - 0.02, 1 - G.ue + 0.02)
    r.poly(bay, "$steel.shade", stroke="none")
    for i in range(3):
        u0, u1, h0, h1 = G.panel(i)
        r.poly(G.front(h0, h1, u0, u1), "$inside" if i == 2 else "$steel", stroke="none")
    lit, dark = shade_split(G.front(0, G.dr[1][1] + P["g"] / 2), G.pt(0.5, -2, 0),
                            G.pt(1.02, G.dr[1][1] * 0.9, 0), least=6)
    if dark:
        r.poly([list(q) for q in dark], "$steel.shade", stroke="none")
    r.poly(G.front(0, B), "$steel.shade", stroke="none")
    for i in range(2):
        drawer_face(r, G, P, i, "simple", body=True)
    r.draw("side")
    side = side_geo(P)
    r.poly(side, "$steel")
    for i in range(2):
        side_pull(r, G, P, i, "simple")
    r.draw()
    part(r, J, "box")
    opening, wall = tray(G, P)
    r.poly(opening, "$inside")
    for sheet, tabp, j in folders(G, P):
        r.poly(sheet, "$folder", stroke="none")
        r.poly(tabp, "$folder", stroke="none")
    r.poly(wall, "$steel.shade")
    r.draw("side")
    side_tray(r, G, P, "simple")
    r.draw()
    part(r, J, "cover")
    hb = G.dr[2][1]
    r.poly(G.top(H), "$steel", stroke="none")
    r.poly(G.front(hb, H), "$steel", stroke="none")
    r.poly(G.front(G.dr[2][0] - P["g"], hb + 1, -0.01, G.ue - 0.01), "$steel", stroke="none")
    r.poly(G.end(0, H), "$steel.shade", stroke="none")
    r.draw("side")
    r.poly(side, "$steel", stroke="none")
    lit, dark = shade_split(side, (-D * 0.1, 2), (D / 2 + 2, -H * 0.5), least=6)
    if dark:
        r.poly([list(q) for q in dark], "$steel.shade", stroke="none")
    r.poly([[-D / 2, -B], [D / 2, -B], [D / 2, 0], [-D / 2, 0]], "$steel.shade", stroke="none")
    r.draw()
    part(r, J, "drawer")
    u0, u1, h0, h1 = G.panel(2)
    r.poly(G.front(h0, h1, u0, u1), "$steel")
    drawer_face(r, G, P, 2, "simple")
    r.draw("side")
    side_front(r, G, P, "simple")
    r.draw()
    part(r, J, "handle")
    pull(r, G, P, 2, "simple")
    r.draw("side")
    side_pull(r, G, P, 2, "simple", own=True)
    r.draw()


def draw_professional(r, J, P):
    G = Geo(P)
    H, B, D = P["H"], P["B"], P["D"]
    hull = G.hull(0, H)
    part(r, J, "body")
    r.poly(hull, "$steel")
    r.poly(G.end(0, H), "$steel.shade")
    r.poly(G.top(H), "$steel.light")
    bay = G.front(B - P["g"] / 2, G.dr[2][1] + P["g"] / 2, G.ue - 0.015, 1 - G.ue + 0.015)
    r.poly(bay, "$steel.shade", stroke="none")
    for i in range(3):
        u0, u1, h0, h1 = G.panel(i)
        r.poly(G.front(h0, h1, u0, u1), "$inside" if i == 2 else "$steel")
        if i < 2:
            r.poly(G.front(h0, h0 + 3, u0, u1), "$steel.shade", stroke="none")
            drawer_face(r, G, P, i, "professional", body=True)
    r.poly(G.front(0, B), "$base")
    r.draw("side")
    side = side_geo(P)
    r.poly(side, "$steel")
    for i in range(2):
        side_pull(r, G, P, i, "professional")
    r.draw()
    part(r, J, "box")
    opening, wall = tray(G, P)
    r.poly(opening, "$inside")
    for sheet, tabp, j in folders(G, P):
        r.poly(sheet, "$folder")
        r.poly(tabp, "$folder")
    r.poly(wall, "$steel.shade")
    r.draw("side")
    side_tray(r, G, P, "professional")
    r.draw()
    part(r, J, "cover")
    hb = G.dr[2][1]
    r.poly(G.top(H), "$steel.light")
    r.poly(G.front(hb, H), "$steel")
    r.poly(G.front(G.dr[2][0] - P["g"], hb + 1, 0, G.ue - 0.015), "$steel", stroke="none")
    r.poly(G.end(0, H), "$steel.shade")
    r.draw("side")
    r.poly(side, "$steel")
    r.poly([[-D / 2, -B], [D / 2, -B], [D / 2, 0], [-D / 2, 0]], "$base")
    r.poly([[-D / 2 + 4, -H + 3], [-D / 2 + 10, -H + 3], [-D / 2 + 10, -H * 0.55], [-D / 2 + 4, -H * 0.55]],
           "$steel.light", stroke="none")
    r.draw()
    part(r, J, "drawer")
    u0, u1, h0, h1 = G.panel(2)
    r.poly(G.front(h0, h1, u0, u1), "$steel")
    r.poly(G.front(h0, h0 + 3, u0, u1), "$steel.shade", stroke="none")
    r.poly([G.pt(u0 + 0.05, h1 - 4, 0), G.pt(u0 + 0.2, h1 - 4, 0), G.pt(u0 + 0.1, h1 - 8, 0),
            G.pt(u0 + 0.05, h0 + 6, 0)], "$steel.light", stroke="none")
    drawer_face(r, G, P, 2, "professional")
    r.draw("side")
    side_front(r, G, P, "professional")
    r.draw()
    part(r, J, "handle")
    pull(r, G, P, 2, "professional")
    r.draw("side")
    side_pull(r, G, P, 2, "professional", own=True)
    r.draw()


def drawer_face(r, G, P, i, style, body=False):
    """Label frame with its card on drawer i (and, in the body, the pull of a static drawer)."""
    cx, cy = G.pt(0.5, label_h(G, i), 0)
    lw, lh = P["lw"], P["lh"]
    if style == "rounded":
        r.rrect(cx - lw / 2, cy - lh / 2, lw, lh, 4, "$pull", stroke="none")
        r.rrect(cx - lw / 2 + 3, cy - lh / 2 + 3, lw - 6, lh - 6, 2, "$card", stroke="none")
    elif style == "simple":
        r.rect(cx - lw / 2, cy - lh / 2, lw, lh, "$pull", stroke="none")
        r.rect(cx - lw / 2 + 3, cy - lh / 2 + 3, lw - 6, lh - 6, "$card", stroke="none")
    else:
        r.rrect(cx - lw / 2, cy - lh / 2, lw, lh, 1, "$chrome")
        r.rect(cx - lw / 2 + 2, cy - lh / 2 + 2, lw - 4, lh - 4, "$card")
        r.rect(cx - lw / 2 + 5, cy - 1.2, lw - 10, 2.4, "$card.shade", stroke="none")
    if body:
        pull(r, G, P, i, style)


def pull(r, G, P, i, style):
    cx, cy = G.pt(0.5, pull_h(G, i), 0)
    w, t = P["pw"] * P["W"] * (1 - 2 * G.ue), P["pt"]
    if style == "rounded":
        r.capsule([cx - w / 2 + t / 2, cy], [cx + w / 2 - t / 2, cy], t / 2, fill="$pull", stroke="none")
    elif style == "simple":
        r.poly([[cx - w / 2, cy - t / 2], [cx + w / 2, cy - t / 2], [cx + w / 2 - 2, cy + t / 2],
                [cx - w / 2 + 2, cy + t / 2]], "$pull", stroke="none")
    else:
        r.rrect(cx - w / 2, cy - t / 2, w, t, t / 2, "$chrome")
        r.rect(cx - w / 2 + 3, cy - t / 2 + 0.8, w * 0.4, 2.4, "$chrome.light", stroke="none")


def side_pull(r, G, P, i, style, own=False):
    """The pull seen from the side: a short bump past the drawer front."""
    D = P["D"]
    y = -pull_h(G, i)
    t = P["pt"]
    x = D / 2 + (3 if own else 0)
    if style == "rounded":
        r.rrect(x - 3, y - t / 2, 9, t, t / 2, "$pull")
    elif style == "simple":
        r.poly([[x - 2, y - t / 2], [x + 5, y - t / 2], [x + 6, y + t / 2], [x - 2, y + t / 2]], "$pull")
    else:
        r.rrect(x - 1, y - t / 2, 6, t, 1.5, "$chrome")


def side_front(r, G, P, style):
    """The top drawer's front seen from the side: a thin slab on the cabinet's front edge."""
    D = P["D"]
    h0, h1 = G.dr[2]
    if style == "rounded":
        r.rrect(D / 2 - 6, -h1, 9, h1 - h0, 3, "$steel")
    elif style == "simple":
        r.rect(D / 2 - 5, -h1, 7, h1 - h0, "$steel")
    else:
        r.rect(D / 2 - 4, -h1, 5, h1 - h0, "$steel")


def side_tray(r, G, P, style):
    """The tray's side wall in the side view (local, closed: inside the cabinet, under the cover) + folder tabs."""
    D = P["D"]
    h0, h1 = G.dr[2]
    d = P["o"] * D + 6
    pts = [[D / 2 - d, -h1 + 1], [D / 2 - 2, -h1 + 1], [D / 2 - 2, -h0 - 2], [D / 2 - d, -h0 - 2]]
    if style == "rounded":
        r.rrect(D / 2 - d, -h1 + 1, d - 2, h1 - h0 - 3, 3, "$steel.shade")
    elif style == "simple":
        r.poly(pts, "$steel.shade")
    else:
        r.poly(pts, "$steel.shade")


COLOURS = {
    "rounded": {"steel": "#9aa3ad", "inside": "#555a63", "pull": "#5a616c", "card": "#fff3dc", "folder": "#f0c060",
                "line": "#2f3a48"},
    "simple": {"steel": "#a3acb6", "inside": "#555a63", "pull": "#5a616c", "card": "#fff3dc", "folder": "#ffd23f",
               "line": "#4e5763"},
    "professional": {"steel": "#9ba1a8", "inside": "#575c64", "chrome": "#d5dbe2", "base": "#6b7178",
                     "card": "#f8efdc", "folder": "#e2b843", "line": "#3d4248"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the file cabinet: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G, P)
    r = Rig("File cabinet", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {pid: {"swap": "side"} for pid in ("body", "box", "cover", "drawer", "handle")})
    dx, dy = G.shift()
    ds = round(P["o"] * P["D"], 2)
    r.state("closed", {"drawer": {"x": 0, "y": 0}})
    r.state("open", {"drawer": {"x": in_px(dx), "y": in_px(dy)}})
    r.state("closed@side", {"drawer": {"x": 0, "y": 0}})
    r.state("open@side", {"drawer": {"x": in_px(ds), "y": 0}})
    r.data["description"] = (f"{style.capitalize()} grey steel three-drawer file cabinet, three-quarter view from the "
                             "front (left end and top showing); side view; states closed and open (the top drawer "
                             "slides out towards the viewer, showing hanging manila folders inside).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "file_cabinet"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"file_cabinet-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
