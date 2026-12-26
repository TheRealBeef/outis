#!/usr/bin/env python3
"""Toolbox in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the open base box) + lid (std lid: the closed lid with its handle, on the back
  hinge line) + lid_face (the open lid's inside, standing behind the box, same hinge) + rim (the lid's edge for
  the edge-on frames) + tools (state-only: tool handles that show when open) + hinge_side / lid_side (the lid as
  the side view shows it, on the side-view hinge);
- ``PROPS``: proportions per style (width, base height, lid height, depth, corner radius, handle);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (closed, open).

    python scripts/dev/assets/items/toolbox.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/toolbox.py --style simple --save

Drawn three-quarter: the front faces the viewer turned a little right (the depth recedes up-left, the left end and
the top show). The lid hinges on the back top edge: in the three-quarter view two parts on that hinge fold through
edge-on (scale_y 1 <-> -b, drawings swap at the crossing): ``lid_face`` (the open lid's inside, behind the body)
and ``lid`` (the closed lid, drawn mirrored about the hinge and stretched by 1 / b, so scale -b lays it shut).
The rest drawing (no state) is the closed box. Side view: ``hinge_side`` (drawing-less pivot on the back top edge)
turns ``lid_side``. Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, even, fillet  # noqa: E402

META = dict(id="toolbox", name="toolbox", emoji="1F9F0", group="objects", subgroup="tool",
            tags=["toolbox", "tools", "box", "repair", "fix", "maintenance", "workshop"], kind="object",
            template="object_hinged", size_cm={"h": 32}, drawn="three_quarter", main="case", tier=1,
            aliases=["tool box", "tool chest", "toolkit"])

SKELETON = {"body": (None, 0, "body"), "rim": ("body", -2, None), "lid_face": ("body", -1, None),
            "tools": ("body", 1, None), "lid": ("body", 2, "lid"), "hinge_side": ("body", 2, None),
            "lid_side": ("hinge_side", 2, None), "handle": ("hinge_side", 3, "handle")}

PROPS = {
    "rounded": {"W": 168, "Hb": 64, "L": 24, "k": 22, "dy": 26, "S": 72, "t": 8, "rr": 6, "ha": 34, "hh": 26,
                "ht": 9, "lean": 105},
    "simple": {"W": 174, "Hb": 64, "L": 24, "k": 22, "dy": 25, "S": 74, "t": 8, "rr": 3, "ha": 30, "hh": 26,
               "ht": 8, "lean": 105},
    "professional": {"W": 180, "Hb": 66, "L": 22, "k": 20, "dy": 22, "S": 76, "t": 8, "rr": 2.5, "ha": 28,
                     "hh": 20, "ht": 6, "lean": 105},
}


class Geo:
    """The three-quarter box shared by every style: pt(u, h, v) = a point on the box (u 0..1 left to right, h px
    above the ground, v 0..1 front to back); scr(u, s) = a point on the open lid's inside (s 0..1 hinge to top)."""

    def __init__(self, P):
        self.P = P
        self.x0 = -P["W"] / 2 + P["k"] / 2
        self.HY = -P["Hb"] - P["dy"]
        self.b = round((P["dy"] + P["L"]) / P["S"], 4)

    def pt(self, u, h, v):
        P = self.P
        return [round(self.x0 + u * P["W"] - v * P["k"], 2), round(-h - v * P["dy"], 2)]

    def scr(self, u, s):
        P = self.P
        return [round(self.x0 - P["k"] + u * P["W"] - s * P["t"], 2), round(self.HY - s * P["S"], 2)]

    def hull(self, h0, h1):
        """The slab between heights h0 and h1: front face + left end + top as one hexagon."""
        p = self.pt
        return [p(0, h0, 0), p(1, h0, 0), p(1, h1, 0), p(1, h1, 1), p(0, h1, 1), p(0, h0, 1)]

    def front(self, h0, h1, u0=0.0, u1=1.0):
        p = self.pt
        return [p(u0, h0, 0), p(u1, h0, 0), p(u1, h1, 0), p(u0, h1, 0)]

    def end(self, h0, h1):
        p = self.pt
        return [p(0, h0, 0), p(0, h1, 0), p(0, h1, 1), p(0, h0, 1)]

    def top(self, h, u0=0.0, u1=1.0, v0=0.0, v1=1.0):
        p = self.pt
        return [p(u0, h, v0), p(u1, h, v0), p(u1, h, v1), p(u0, h, v1)]

    def face(self, u0, u1, s0, s1):
        return [self.scr(u0, s0), self.scr(u1, s0), self.scr(u1, s1), self.scr(u0, s1)]

    def mirror(self, pts):
        """Closed-lid points drawn mirrored about the hinge line and stretched by 1 / b: the closed state's
        scale_y -b lays them back where they belong."""
        return [[x, round(self.HY - (y - self.HY) / self.b, 2)] for x, y in pts]


def joints(G, P):
    hinge = (G.pt(0.5, P["Hb"], 1)[0], G.HY)
    side = (-P["S"] / 2, -P["Hb"])
    return {"body": (0.0, 0.0), "rim": hinge, "lid_face": hinge, "tools": tuple(G.pt(0.5, P["Hb"], 0.5)),
            "lid": hinge, "hinge_side": side, "lid_side": side, "handle": hinge}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def handle_u(cx, cy, a, hh, t, c=0.0):
    """A squared U handle standing on (cx, cy): outer half width a, height hh, bar thickness t, corner cut c;
    the feet sink 3 px into the top."""
    o = [[cx - a, cy + 3], [cx - a, cy - hh + c], [cx - a + c, cy - hh], [cx + a - c, cy - hh], [cx + a, cy - hh + c],
         [cx + a, cy + 3]]
    ci = max(c - t * 0.4, 0)
    i = [[cx + a - t, cy + 3], [cx + a - t, cy - hh + t + ci], [cx + a - t - ci, cy - hh + t],
         [cx - a + t + ci, cy - hh + t], [cx - a + t, cy - hh + t + ci], [cx - a + t, cy + 3]]
    return o + i


def empty(r, *names):
    for n in names:
        r.draw(n)
    return r.draw()


def lid_shapes(G, P):
    """The closed lid as it lies on the base: hull, left end band, front band, top (unmirrored), handle base."""
    Hb, L = P["Hb"], P["L"]
    e = 3 / P["W"]
    p = G.pt
    h0, h1 = Hb - 2, Hb + L
    hull = [p(-e, h0, 0), p(1 + e, h0, 0), p(1 + e, h1, 0), p(1 + e, h1, 1), p(-e, h1, 1), p(-e, h0, 1)]
    end = [p(-e, h0, 0), p(-e, h1, 0), p(-e, h1, 1), p(-e, h0, 1)]
    front = [p(-e, h0, 0), p(1 + e, h0, 0), p(1 + e, h1, 0), p(-e, h1, 0)]
    return dict(hull=hull, end=end, front=front, top=G.top(Hb + L, -e, 1 + e), hc=G.pt(0.5, Hb + L, 0.5))


def handle_part(r, J, G, P, draw3q, drawside):
    """The handle: its own part (another material sticking out of the lid), folding with the lid in the
    three-quarter view (same hinge, same states) and turning with hinge_side in the side view."""
    part(r, J, "handle")
    draw3q(lambda p: p)
    r.draw("down")
    draw3q(G.mirror)
    r.draw("side")
    drawside()
    empty(r, "down@side", "open", "open@side")


def tool_shapes(G, P):
    """Tool tops above the base's opening: screwdriver (handle, shaft) and an open-end wrench (shank, head)."""
    Hb = P["Hb"]
    bx, by = G.pt(0.3, Hb + 3, 0.35)
    sd = dict(shaft=(bx, by, bx - 3, by - 22), handle=(bx - 3, by - 22, bx - 7, by - 50))
    wx, wy = G.pt(0.66, Hb + 3, 0.45)
    wr = dict(shank=(wx, wy, wx + 6, wy - 34), head=(wx + 7, wy - 40))
    return sd, wr


def wrench_head(cx, cy, rad, n=14):
    """An open-end wrench head: a disc with a square jaw cut out at the top (a C shape)."""
    out = []
    a0, a1 = -60, 240
    for j in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * j / n)
        out.append([round(cx + rad * math.cos(a), 2), round(cy + rad * math.sin(a), 2)])
    jw = rad * 0.42
    out += [[round(cx - jw, 2), round(cy - rad * 0.7, 2)], [round(cx - jw, 2), round(cy - rad * 0.05, 2)],
            [round(cx + jw, 2), round(cy - rad * 0.05, 2)], [round(cx + jw, 2), round(cy - rad * 0.7, 2)]]
    return out


def side_parts(P):
    S, Hb, L = P["S"], P["Hb"], P["L"]
    base = [[-S / 2, -Hb], [S / 2, -Hb], [S / 2, 0], [-S / 2, 0]]
    lid = [[-S / 2, -Hb - L], [S / 2, -Hb - L], [S / 2, -Hb + 1], [-S / 2, -Hb + 1]]
    return base, lid


def corners(pts, rads, n=4):
    """fillet() with a radius per corner (0 = a sharp corner: a flush joint the next piece covers)."""
    out = []
    for i, rad in enumerate(rads):
        if rad <= 0:
            out.append(tuple(pts[i]))
            continue
        out += fillet([pts[i - 1], pts[i], pts[(i + 1) % len(pts)]], rad, n)[n + 1:2 * n + 2]
    return out


def shell(r, pts, fill, **kw):
    """A stroked rounded piece: its filleted outline evenly resampled, smooth (the smoothing then follows the
    fillets instead of overshooting into knobs)."""
    return r.poly(even(pts, 3), fill, smooth=True, **kw)


def left_of(pts, x):
    """The part of an outline left of the vertical line x (an end face cut from its hull: same rounded rim)."""
    return clip(pts, [(x - 1000, -1000), (x, -1000), (x, 1000), (x - 1000, 1000)])


def draw_rounded(r, J, P):
    G = Geo(P)
    rr, Hb, L = P["rr"], P["Hb"], P["L"]
    ov = rr + 3
    part(r, J, "body")
    base = fillet(G.hull(0, Hb), rr)
    shell(r, base, "$case")
    r.poly(left_of(base, G.x0), "$case.shade", stroke="none")
    r.poly(fillet(G.top(Hb, 0.06, 0.94, 0.14, 0.88), 5), "$inside", stroke="none")
    for u in (0.15, 0.85):
        x, y = G.pt(u, Hb - 1, 0)
        r.rect(x - 6, y, 12, 6, "$metal", r=2.5, stroke="none")
    base_s, lid_s = side_parts(P)
    r.draw("side")
    shell(r, corners(base_s, (3, 3, rr, rr)), "$case")
    r.rect(P["S"] / 2 - 9, -Hb + 4, 6, 10, "$metal", r=2.5, stroke="none")
    r.draw()
    part(r, J, "rim")
    x0, x1 = G.pt(0, Hb, 1)[0], G.pt(1, Hb, 1)[0]
    shell(r, fillet([[x0 + 2, G.HY - L + 2], [x1 - 2, G.HY - L + 2], [x1 - 2, G.HY + 1], [x0 + 2, G.HY + 1]], 6),
           "$case")
    empty(r, "side")
    part(r, J, "lid_face")
    r.draw("face")
    shell(r, fillet(G.face(0, 1, 0, 1), rr), "$case")
    r.poly(fillet(G.face(0.07, 0.93, 0.12, 0.88), 6), "$case.shade", stroke="none")
    empty(r, "face@side", "shut", "shut@side", "side")
    part(r, J, "tools")
    sd, wr = tool_shapes(G, P)
    r.draw("out")
    r.capsule(list(sd["shaft"][:2]), list(sd["shaft"][2:]), 3.5, fill="$metal")
    r.capsule(list(sd["handle"][:2]), list(sd["handle"][2:]), 8, fill="$grip")
    r.capsule(list(wr["shank"][:2]), list(wr["shank"][2:]), 5, fill="$metal")
    r.poly(wrench_head(*wr["head"], 13), "$metal", smooth=True)
    r.draw("out@side")
    r.capsule([2, -Hb - 2], [0, -Hb - 22], 3.5, fill="$metal")
    r.capsule([0, -Hb - 22], [-3, -Hb - 46], 8, fill="$grip")
    empty(r, "side")
    part(r, J, "lid")
    p = G.pt
    h0, h1 = Hb - ov, Hb + L
    lo_r, lo_l = p(1, h0, 0), p(0, h0, 1)
    lid = corners([p(0, h0, 0), [lo_r[0] - 2, lo_r[1]], p(1, h0 + 4, 0), p(1, h1, 0), p(1, h1, 1), p(0, h1, 1),
                   p(0, h0 + 4, 1), [lo_l[0] + 2, lo_l[1]]], (0, 0, 0, rr, rr, rr, 0, 0))
    hc = G.pt(0.5, h1, 0.5)

    def closed(mir):
        shell(r, mir(lid), "$case")
        r.poly(mir(left_of(lid, G.x0)), "$case.shade", stroke="none")
        seam = [p(0, Hb - 1, 0), p(1, Hb - 1, 0), p(1, Hb + 4, 0), p(0, Hb + 4, 0)]
        r.poly(mir(seam), "$line", stroke="none")
        r.poly(mir(left_of(clip([p(0, Hb - 1, 1), p(0, Hb - 1, 0), p(0, Hb + 4, 0), p(0, Hb + 4, 1)], lid),
                           G.x0)), "$line", stroke="none")
        for u in (0.15, 0.85):
            x, y = G.pt(u, Hb, 0)
            r.poly(mir(fillet([[x - 8, y - 15], [x + 8, y - 15], [x + 8, y + 7], [x - 8, y + 7]], 3.5)), "$metal",
                   stroke="none")
            r.poly(mir(fillet([[x - 4.5, y - 11], [x + 4.5, y - 11], [x + 4.5, y - 5], [x - 4.5, y - 5]], 2)),
                   "$metal.shade", stroke="none")

    closed(lambda q: q)
    r.draw("down")
    closed(G.mirror)
    empty(r, "down@side", "open", "open@side", "side")
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side")
    S = P["S"]
    shell(r, corners([[-S / 2, -Hb - L], [S / 2, -Hb - L], [S / 2, -Hb + 1], [S / 2 - 2, -Hb + 5],
                      [-S / 2 + 2, -Hb + 5], [-S / 2, -Hb + 1]], (rr, rr, 0, 0, 0, 0)), "$case")
    r.poly([[-S / 2, -Hb - 3], [S / 2, -Hb - 3], [S / 2, -Hb + 2], [-S / 2, -Hb + 2]], "$line", stroke="none")
    r.draw()
    t, a, hh = P["ht"], P["ha"], P["hh"]
    cx, cy = hc
    grip = [[cx - a, cy + 3], [cx - a, cy - hh], [cx + a, cy - hh], [cx + a, cy + 3],
            [cx + a - t, cy + 3], [cx + a - t, cy - hh + t], [cx - a + t, cy - hh + t], [cx - a + t, cy + 3]]
    grip = corners(grip, (0, 7, 7, 0, 0, 3, 3, 0))
    handle_part(r, J, G, P, lambda mir: shell(r, mir(grip), "$metal"),
                lambda: r.capsule([0, -Hb - L + 3], [0, -Hb - L - hh + t / 2], t / 2, fill="$metal"))


def draw_simple(r, J, P):
    G = Geo(P)
    Hb, L = P["Hb"], P["L"]
    part(r, J, "body")
    r.poly(G.hull(0, Hb), "$case")
    r.poly(G.end(0, Hb), "$case.shade", stroke="none")
    dark = chord_split(G.front(0, Hb), G.pt(0.45, 0, 0), G.pt(1, Hb * 0.7, 0), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$case.shade", stroke="none")
    r.poly(G.top(Hb, 0.04, 0.96, 0.1, 0.9), "$inside", stroke="none")
    base, lid = side_parts(P)
    r.draw("side").poly(base, "$case")
    S = P["S"]
    dark = chord_split(base, (-S * 0.1, 0), (S / 2, -Hb * 0.7), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$case.shade", stroke="none")
    r.poly([[S / 2 - 7, -Hb + 3], [S / 2 - 2, -Hb + 3], [S / 2 - 2, -Hb + 12], [S / 2 - 7, -Hb + 12]], "$metal",
           stroke="none")
    r.draw()
    part(r, J, "rim")
    i = P["rr"] + 1
    x0, x1 = G.pt(0, Hb, 1)[0] + i, G.pt(1, Hb, 1)[0] - i
    r.poly([[x0, G.HY - L + 1], [x1, G.HY - L + 1], [x1, G.HY + 2], [x0, G.HY + 2]], "$case")
    empty(r, "side")
    part(r, J, "lid_face")
    r.draw("face")
    r.poly(G.face(0, 1, 0, 1), "$case")
    r.poly(G.face(0.06, 0.94, 0.1, 0.9), "$case.shade", stroke="none")
    empty(r, "face@side", "shut", "shut@side", "side")
    part(r, J, "tools")
    sd, wr = tool_shapes(G, P)

    def bar(a, b, w):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        nx, ny = -dy / n * w, dx / n * w
        return [[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny], [b[0] - nx, b[1] - ny], [a[0] - nx, a[1] - ny]]

    r.draw("out")
    r.poly(bar(sd["shaft"][:2], sd["shaft"][2:], 3), "$metal")
    r.poly(bar(sd["handle"][:2], sd["handle"][2:], 7.5), "$grip")
    r.poly(bar(wr["shank"][:2], wr["shank"][2:], 4.5), "$metal")
    hx, hy = wr["head"]
    r.poly(wrench_head(hx, hy, 12, n=6), "$metal")
    r.draw("out@side")
    r.poly(bar((2, -Hb - 2), (0, -Hb - 22), 3), "$metal")
    r.poly(bar((0, -Hb - 22), (-3, -Hb - 46), 7.5), "$grip")
    empty(r, "side")
    part(r, J, "lid")
    s = lid_shapes(G, P)
    hc = s["hc"]

    def closed(mir):
        r.poly(mir(s["hull"]), "$case")
        r.poly(mir(s["end"]), "$case.shade", stroke="none")
        dark = chord_split(s["front"], G.pt(0.5, Hb, 0), G.pt(1, Hb + L * 0.85, 0), least=5)[1]
        if dark:
            r.poly(mir([list(p) for p in dark]), "$case.shade", stroke="none")
        for u in (0.15, 0.85):
            x, y = G.pt(u, Hb + L * 0.5, 0)
            r.poly(mir([[x - 5, y - 8], [x + 5, y - 8], [x + 5, y + 8], [x - 5, y + 8]]), "$metal", stroke="none")

    closed(lambda p: p)
    r.draw("down")
    closed(G.mirror)
    empty(r, "down@side", "open", "open@side", "side")
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side").poly(lid, "$case")
    r.draw()
    t, top = P["ht"] / 2, -Hb - L - P["hh"] - 4
    handle_part(r, J, G, P,
                lambda mir: r.poly(mir(handle_u(hc[0], hc[1], P["ha"], P["hh"], P["ht"], c=4)), "$metal"),
                lambda: r.poly([[-t, -Hb - L + 3], [-t, top + 2], [-t + 2, top], [t - 2, top], [t, top + 2],
                                [t, -Hb - L + 3]], "$metal"))


def draw_professional(r, J, P):
    G = Geo(P)
    Hb, L = P["Hb"], P["L"]
    part(r, J, "body")
    r.poly(G.hull(0, Hb), "$case")
    r.poly(G.end(0, Hb), "$case.shade")
    r.poly(G.top(Hb, 0.03, 0.97, 0.08, 0.92), "$inside")
    r.poly(G.front(0, 7), "$case.shade", stroke="none")
    r.poly(G.front(Hb * 0.55, Hb * 0.55 + 3), "$case.shade", stroke="none")
    base, lid = side_parts(P)
    S = P["S"]
    r.draw("side").poly(base, "$case")
    r.poly([[-S / 2, -7], [S / 2, -7], [S / 2, 0], [-S / 2, 0]], "$case.shade", stroke="none")
    r.poly([[-S / 2, -Hb * 0.55 - 3], [S / 2, -Hb * 0.55 - 3], [S / 2, -Hb * 0.55], [-S / 2, -Hb * 0.55]],
           "$case.shade", stroke="none")
    r.rrect(S / 2 - 5, -Hb + 3, 5, 9, 1, "$metal")
    r.draw()
    part(r, J, "rim")
    i = P["rr"] + 1
    x0, x1 = G.pt(0, Hb, 1)[0] + i, G.pt(1, Hb, 1)[0] - i
    r.poly([[x0, G.HY - L + 1], [x1, G.HY - L + 1], [x1, G.HY + 2], [x0, G.HY + 2]], "$case")
    empty(r, "side")
    part(r, J, "lid_face")
    r.draw("face")
    r.poly(G.face(0, 1, 0, 1), "$case")
    r.poly(G.face(0.05, 0.95, 0.08, 0.92), "$case.shade")
    empty(r, "face@side", "shut", "shut@side", "side")
    part(r, J, "tools")
    sd, wr = tool_shapes(G, P)
    r.draw("out")
    r.capsule(list(sd["shaft"][:2]), list(sd["shaft"][2:]), 2.2, fill="$metal")
    r.capsule(list(sd["handle"][:2]), list(sd["handle"][2:]), 6.5, fill="$grip")
    hx, hy = sd["handle"][2:]
    r.capsule([hx + 1, hy + 10], [hx - 0.5, hy + 3], 1.6, fill="$grip.light", stroke="none")
    r.capsule(list(wr["shank"][:2]), list(wr["shank"][2:]), 4, fill="$metal")
    r.poly(wrench_head(*wr["head"], 11, n=16), "$metal")
    r.draw("out@side")
    r.capsule([2, -Hb - 2], [0, -Hb - 22], 2.2, fill="$metal")
    r.capsule([0, -Hb - 22], [-3, -Hb - 46], 6.5, fill="$grip")
    empty(r, "side")
    part(r, J, "lid")
    s = lid_shapes(G, P)
    hc = s["hc"]

    def closed(mir):
        r.poly(mir(s["hull"]), "$case")
        r.poly(mir(s["end"]), "$case.shade")
        r.poly(mir(s["top"]), "$case.light")
        r.poly(mir(G.front(Hb, Hb + 4)), "$case.shade", stroke="none")
        a, b = G.pt(0.05, Hb + L * 0.72, 0), G.pt(0.2, Hb + L * 0.72, 0)
        c, d = G.pt(0.18, Hb + L * 0.5, 0), G.pt(0.05, Hb + L * 0.5, 0)
        r.poly(mir([a, b, c, d]), "$case.light", stroke="none")
        for u in (0.15, 0.85):
            x, y = G.pt(u, Hb + L * 0.45, 0)
            r.poly(mir([[x - 6, y - 5], [x + 6, y - 5], [x + 6, y + 8], [x - 6, y + 8]]), "$metal")

    def handle3q(mir):
        r.poly(mir(handle_u(hc[0], hc[1], P["ha"], P["hh"], P["ht"], c=6)), "$metal")
        for sgn in (-1, 1):
            x = hc[0] + sgn * (P["ha"] - P["ht"] / 2)
            r.poly(mir([[x - 5, hc[1] - 3], [x + 5, hc[1] - 3], [x + 5, hc[1] + 2], [x - 5, hc[1] + 2]]),
                   "$metal.shade")

    closed(lambda p: p)
    r.draw("down")
    closed(G.mirror)
    empty(r, "down@side", "open", "open@side", "side")
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side").poly(lid, "$case")
    r.poly([[-S / 2, -Hb - L], [S / 2, -Hb - L], [S / 2, -Hb - L + 3], [-S / 2, -Hb - L + 3]], "$case.light",
           stroke="none")
    r.draw()
    t, top = P["ht"] / 2, -Hb - L - P["hh"] - 4
    handle_part(r, J, G, P, handle3q,
                lambda: r.poly([[-t, -Hb - L + 3], [-t, top + 3], [-t + 3, top], [t - 3, top], [t, top + 3],
                                [t, -Hb - L + 3]], "$metal"))


COLOURS = {
    "rounded": {"case": "#e8443a", "metal": "#b8c4d2", "inside": "#4a4f5a", "grip": "#ffd23f", "line": "#5a1410"},
    "simple": {"case": "#e8443a", "metal": "#b8c4d2", "inside": "#4a4f5a", "grip": "#ffd23f", "line": "#8b2923"},
    "professional": {"case": "#c94a3f", "metal": "#c4cad1", "inside": "#555a63", "grip": "#e2b843",
                     "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the toolbox: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G, P)
    r = Rig("Toolbox", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "rim": {"swap": "side"}, "lid_face": {"swap": "side"},
                    "tools": {"swap": "side"}, "lid": {"swap": "side"}, "lid_side": {"swap": "side"},
                    "handle": {"swap": "side"}})
    b = G.b
    r.state("closed", {"lid": {"swap": "down", "scale_y": -b}, "handle": {"swap": "down", "scale_y": -b}, "lid_face": {"swap": "shut", "scale_y": -b},
                       "tools": {"swap": "plain"}, "hinge_side": {"rotate": 0}})
    r.state("open", {"lid": {"swap": "open", "scale_y": 1}, "handle": {"swap": "open", "scale_y": 1}, "lid_face": {"swap": "face", "scale_y": 1},
                     "tools": {"swap": "out"}, "hinge_side": {"rotate": 0}})
    r.state("closed@side", {"lid": {"swap": "side", "scale_y": 1}, "handle": {"swap": "side", "scale_y": 1}, "lid_face": {"swap": "side", "scale_y": 1},
                            "tools": {"swap": "side"}, "hinge_side": {"rotate": 0}})
    r.state("open@side", {"lid": {"swap": "side", "scale_y": 1}, "handle": {"swap": "side", "scale_y": 1}, "lid_face": {"swap": "side", "scale_y": 1},
                          "tools": {"swap": "out@side"}, "hinge_side": {"rotate": -P["lean"]}})
    r.data["description"] = (f"{style.capitalize()} red metal toolbox with a silver handle on the lid, three-quarter "
                             "view from the front; side view; states closed and open (the lid swings back on its "
                             "back hinge, a screwdriver and a wrench inside).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "toolbox"),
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
        sheet.save(os.path.join(a.out, f"toolbox-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
