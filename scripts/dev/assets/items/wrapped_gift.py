#!/usr/bin/env python3
"""Wrapped gift in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the wrapped box with its ribbon band and the dark inside on its top) + lid
  (std lid: the cap with its ribbon cross, joint on the hinge at the lid's front left bottom corner) + bow (on the
  lid: loops, knot, tails), the same in every style;
- ``PROPS``: proportions per style (box width / height / depth, lid height and overhang, ribbon width, bow size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views (three_quarter, side) + states closed / open.

    python scripts/dev/assets/items/wrapped_gift.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/wrapped_gift.py --style simple --save

Drawn three-quarter from a little above: the front face to the viewer, the depth receding up-right (the top and the
right end show; the right end takes the shade). Open = the lid pops up and tips back about its left hinge corner,
the dark inside of the box shows. Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, in_px  # noqa: E402

META = dict(id="wrapped_gift", name="wrapped gift", emoji="1F381", group="activities", subgroup="event",
            tags=["wrapped gift", "gift", "present", "box", "ribbon", "bow", "birthday", "christmas", "party"],
            kind="prop", template="object_hinged", size_cm={"h": 30}, drawn="three_quarter", main="paper", tier=1,
            aliases=["present", "gift box"])

SKELETON = {"body": (None, 0, "body"), "lid": ("body", 2, "lid"), "bow": ("lid", 3, None),
            "hinge_side": ("body", 2, None), "lid_side": ("hinge_side", 2, None), "bow_side": ("lid_side", 3, None)}

EX, EY = 0.6, -0.55
PROPS = {
    "rounded": {"W": 112, "H": 78, "D": 56, "Hl": 24, "o": 5, "rw": 20, "bl": 38, "bh": 26, "S": 104, "rr": 12,
                "tip": -24, "lift": -10},
    "simple": {"W": 116, "H": 80, "D": 56, "Hl": 22, "o": 4, "rw": 18, "bl": 38, "bh": 24, "S": 108, "rr": 3,
               "tip": -24, "lift": -10},
    "professional": {"W": 124, "H": 78, "D": 58, "Hl": 18, "o": 3.5, "rw": 14, "bl": 32, "bh": 19, "S": 116,
                     "rr": 2, "tip": -24, "lift": -10},
}


class Box:
    """A three-quarter box: pt(u, h, v) = a point on it (u 0..1 left to right, h 0..1 bottom to top, v 0..1 front
    to back); (ox, oy) = the front bottom left corner."""

    def __init__(self, ox, oy, W, H, D):
        self.ox, self.oy, self.W, self.H, self.D = ox, oy, W, H, D

    def pt(self, u, h, v):
        return [round(self.ox + u * self.W + v * self.D * EX, 2), round(self.oy - h * self.H + v * self.D * EY, 2)]

    def hull(self):
        p = self.pt
        return [p(0, 0, 0), p(1, 0, 0), p(1, 0, 1), p(1, 1, 1), p(0, 1, 1), p(0, 1, 0)]

    def front(self, u0=0.0, u1=1.0, h0=0.0, h1=1.0):
        p = self.pt
        return [p(u0, h0, 0), p(u1, h0, 0), p(u1, h1, 0), p(u0, h1, 0)]

    def end(self, v0=0.0, v1=1.0, h0=0.0, h1=1.0):
        """The right end."""
        p = self.pt
        return [p(1, h0, v0), p(1, h0, v1), p(1, h1, v1), p(1, h1, v0)]

    def top(self, u0=0.0, u1=1.0, v0=0.0, v1=1.0):
        p = self.pt
        return [p(u0, 1, v0), p(u1, 1, v0), p(u1, 1, v1), p(u0, 1, v1)]


def geo(P):
    """The box and the lid (the lid a cap over the box's top, overhanging by o on every side)."""
    W, H, D, Hl, o = P["W"], P["H"], P["D"], P["Hl"], P["o"]
    ox = -(W + D * EX) / 2
    box = Box(ox, 0.0, W, H, D)
    lid = Box(ox - o - o * EX, -(H - Hl) - o * EY, W + 2 * o, Hl + 2, D + 2 * o)
    return box, lid


def joints(P):
    box, lid = geo(P)
    sj = side_joint(P)
    return {"body": (0.0, 0.0), "lid": tuple(lid.pt(0, 0, 0)), "bow": tuple(lid.pt(0.5, 1, 0.5)),
            "hinge_side": sj, "lid_side": sj, "bow_side": (0.0, -side_h(P) - 2)}


def side_joint(P):
    """The side view's lid hinge: the lid's back (left) bottom corner."""
    S, o = P["S"], P["o"]
    return -S / 2 - o, -(side_h(P) - P["Hl"])


def side_h(P):
    """Side-view box height: the three-quarter box plus half its depth rise, so both views stand as tall."""
    return P["H"] + P["D"] * -EY * 0.5


def side_pivot(r, J):
    """Side view: the lid and bow drawings move from lid / bow onto lid_side / bow_side (on the drawing-less
    hinge_side pivot), so a state can tip them; lid / bow keep an empty side drawing."""
    for pid in ("hinge_side", "lid_side", "bow_side"):
        part(r, J, pid)
        r.draw("side")
        r.draw()
    by = {p["id"]: p for p in r.data["parts"]}
    for src, dst in (("lid", "lid_side"), ("bow", "bow_side")):
        sw = by[src]["swaps"]["side"]
        by[dst]["swaps"]["side"]["shapes"] = sw["shapes"]
        sw["shapes"] = []


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def band(B, rw):
    """Ribbon band fractions: across the width, across the depth."""
    du, dv = rw / (2 * B.W), rw / (2 * B.D)
    return (0.5 - du, 0.5 + du), (0.5 - dv, 0.5 + dv)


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
    """Extra points along long edges about ``step`` apart (smoothing overshoots where short and long edges meet)."""
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n = max(1, int(math.dist(p, q) // max(step, 1)))
        out += [[round(p[0] + (q[0] - p[0]) * j / n, 2), round(p[1] + (q[1] - p[1]) * j / n, 2)] for j in range(n)]
    return out


def spoly(r, pts, fill, rad, **kw):
    """Rounded's soft poly: filleted corners, evenly spaced points, smoothed."""
    return r.poly(even(soft(pts, rad), max(rad * 0.6, 3)), fill, smooth=True, **kw)


def side_rects(P):
    """Side view: box and lid rectangles, the ribbon band's x range."""
    S, o, Hl, Hs = P["S"], P["o"], P["Hl"], side_h(P)
    box = (-S / 2, -Hs, S / 2, 0.0)
    lid = (-S / 2 - o, -Hs - 2, S / 2 + o, -(Hs - Hl))
    return box, lid, (-P["rw"] / 2, P["rw"] / 2)


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def loop_pts(cx, cy, s, L, h, n=14, pinch=0.18):
    """A bow loop from the knot (cx, cy) out to side s (+1 right, -1 left): a teardrop L long, h tall, rising."""
    out = []
    for j in range(n + 1):
        t = math.pi * 2 * j / n
        x = (1 - math.cos(t)) / 2
        w = (pinch + (1 - pinch) * math.sin(math.pi * x) ** 0.7) * h / 2
        y = math.sin(t)
        out.append([round(cx + s * x * L, 2), round(cy - x * L * 0.35 + y * w, 2)])
    return out[:-1]


def draw_rounded(r, J, P):
    box, lid = geo(P)
    rr, rw = P["rr"], P["rw"]
    (u0, u1), (v0, v1) = band(box, rw)
    part(r, J, "body")
    spoly(r, box.hull(), "$paper", rr)
    spoly(r, box.end(), "$paper.shade", 4, stroke="none")
    r.poly(box.front(u0, u1), "$ribbon", stroke="none")
    r.poly(box.end(v0, v1), "$ribbon.shade", stroke="none")
    spoly(r, box.top(0.07, 0.93, 0.1, 0.9), "$inside", 6, stroke="none")
    (bx0, by0, bx1, by1), (lx0, ly0, lx1, ly1), (rx0, rx1) = side_rects(P)
    r.draw("side")
    spoly(r, rect(bx0, by0, bx1, by1), "$paper", rr)
    r.poly(rect(rx0, by0 + 2, rx1, by1 - 2), "$ribbon", stroke="none")
    r.draw()
    part(r, J, "lid")
    (lu0, lu1), (lv0, lv1) = band(lid, rw)
    spoly(r, lid.hull(), "$paper", rr * 0.7)
    spoly(r, lid.end(), "$paper.shade", 3, stroke="none")
    r.poly(lid.front(lu0, lu1), "$ribbon", stroke="none")
    r.poly(lid.end(lv0, lv1), "$ribbon.shade", stroke="none")
    r.poly(lid.top(lu0, lu1), "$ribbon", stroke="none")
    r.poly(lid.top(0, 1, lv0, lv1), "$ribbon", stroke="none")
    r.draw("side")
    spoly(r, rect(lx0, ly0, lx1, ly1), "$paper", rr * 0.6)
    r.poly(rect(rx0, ly0 + 2, rx1, ly1 - 2), "$ribbon", stroke="none")
    r.draw()
    part(r, J, "bow")
    cx, cy = J["bow"]
    L, h = P["bl"], P["bh"]
    for s in (-1, 1):
        r.capsule([cx, cy - 2], [cx + s * L * 0.55, cy + h * 0.45], 5.5, 4.5, fill="$ribbon.shade")
    r.ellipse(cx - L * 0.46, cy - L * 0.32, L * 0.5, h * 0.5, "$ribbon.shade", rotate=26)
    r.ellipse(cx + L * 0.46, cy - L * 0.32, L * 0.5, h * 0.5, "$ribbon", rotate=-26)
    r.circle(cx, cy - 6, 9, "$ribbon")
    r.draw("side")
    sx, sy = 0.0, -side_h(P) - 2
    r.ellipse(sx - L * 0.4, sy - L * 0.3, L * 0.44, h * 0.5, "$ribbon.shade", rotate=28)
    r.ellipse(sx + L * 0.4, sy - L * 0.3, L * 0.44, h * 0.5, "$ribbon", rotate=-28)
    r.circle(sx, sy - 6, 9, "$ribbon")
    r.draw()


def draw_simple(r, J, P):
    box, lid = geo(P)
    rw = P["rw"]
    (u0, u1), (v0, v1) = band(box, rw)
    part(r, J, "body")
    r.poly(box.hull(), "$paper")
    r.poly(box.end(), "$paper.shade", stroke="none")
    dark = chord_split(box.front(), box.pt(0.45, 0, 0), box.pt(1, 0.7, 0), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$paper.shade", stroke="none")
    r.poly(box.front(u0, u1), "$ribbon", stroke="none")
    r.poly(box.end(v0, v1), "$ribbon.shade", stroke="none")
    r.poly(box.top(0.06, 0.94, 0.08, 0.92), "$inside", stroke="none")
    (bx0, by0, bx1, by1), (lx0, ly0, lx1, ly1), (rx0, rx1) = side_rects(P)
    r.draw("side")
    side = rect(bx0, by0, bx1, by1)
    r.poly(side, "$paper")
    dark = chord_split(side, (bx0 + P["S"] * 0.45, 0), (bx1, by0 * 0.7), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$paper.shade", stroke="none")
    r.poly(rect(rx0, by0 + 1, rx1, by1 - 1), "$ribbon", stroke="none")
    r.draw()
    part(r, J, "lid")
    (lu0, lu1), (lv0, lv1) = band(lid, rw)
    r.poly(lid.hull(), "$paper")
    r.poly(lid.end(), "$paper.shade", stroke="none")
    r.poly(lid.front(lu0, lu1), "$ribbon", stroke="none")
    r.poly(lid.end(lv0, lv1), "$ribbon.shade", stroke="none")
    r.poly(lid.top(lu0, lu1), "$ribbon", stroke="none")
    r.poly(lid.top(0, 1, lv0, lv1), "$ribbon", stroke="none")
    r.draw("side")
    r.poly(rect(lx0, ly0, lx1, ly1), "$paper")
    r.poly(rect(rx0, ly0 + 1, rx1, ly1 - 1), "$ribbon", stroke="none")
    r.draw()
    part(r, J, "bow")

    def wedges(cx, cy, L, h):
        for s in (-1, 1):
            tip = cx + s * L
            r.poly([[cx + s * 3, cy - 3], [cx + s * L * 0.55, cy - L * 0.62 - h * 0.25], [tip, cy - L * 0.5],
                    [tip - s * 2, cy - L * 0.22], [cx + s * L * 0.5, cy - 2], [cx + s * 3, cy + 1]], "$ribbon")
            r.poly([[cx + s * L * 0.55, cy - L * 0.5], [tip - s * 5, cy - L * 0.44], [tip - s * 6, cy - L * 0.3],
                    [cx + s * L * 0.5, cy - L * 0.26]], "$ribbon.shade", stroke="none")
        r.poly([[cx - 7, cy - 12], [cx + 7, cy - 12], [cx + 7, cy + 2], [cx - 7, cy + 2]], "$ribbon")

    cx, cy = J["bow"]
    wedges(cx, cy, P["bl"], P["bh"])
    r.draw("side")
    wedges(0.0, -side_h(P) - 2, P["bl"] * 0.85, P["bh"])
    r.draw()


def draw_professional(r, J, P):
    box, lid = geo(P)
    rw = P["rw"]
    (u0, u1), (v0, v1) = band(box, rw)
    part(r, J, "body")
    r.poly(box.hull(), "$paper")
    r.poly(box.end(), "$paper.shade")
    r.poly(box.front(u0, u1), "$ribbon")
    r.poly(box.end(v0, v1), "$ribbon.shade")
    r.poly(box.top(0.05, 0.95, 0.07, 0.93), "$inside")
    r.poly(box.front(0, 1, 0.84, 1.0), "$paper.shade", stroke="none")
    (bx0, by0, bx1, by1), (lx0, ly0, lx1, ly1), (rx0, rx1) = side_rects(P)
    r.draw("side")
    r.poly(rect(bx0, by0, bx1, by1), "$paper")
    r.poly(rect(bx0, by0, bx1, by0 + P["Hl"] * 0.5), "$paper.shade", stroke="none")
    r.poly(rect(rx0, by0, rx1, by1), "$ribbon")
    r.draw()
    part(r, J, "lid")
    (lu0, lu1), (lv0, lv1) = band(lid, rw)
    r.poly(lid.hull(), "$paper")
    r.poly(lid.end(), "$paper.shade")
    r.poly(lid.top(), "$paper.light")
    r.poly(lid.front(lu0, lu1), "$ribbon")
    r.poly(lid.end(lv0, lv1), "$ribbon.shade")
    r.poly(lid.top(lu0, lu1), "$ribbon")
    r.poly(lid.top(0, 1, lv0, lv1), "$ribbon")
    a, b = lid.pt(0.05, 0.72, 0), lid.pt(0.22, 0.72, 0)
    c, d = lid.pt(0.2, 0.5, 0), lid.pt(0.05, 0.5, 0)
    r.poly([a, b, c, d], "$paper.light", stroke="none")
    r.draw("side")
    r.poly(rect(lx0, ly0, lx1, ly1), "$paper")
    r.poly(rect(rx0, ly0, rx1, ly1), "$ribbon")
    r.draw()
    part(r, J, "bow")

    def bow(cx, cy, L, h, tails=True):
        if tails:
            for s in (-1, 1):
                r.poly([[cx - 2 * s, cy - 2], [cx + s * L * 0.45, cy + h * 0.55], [cx + s * L * 0.35, cy + h * 0.85],
                        [cx + s * L * 0.2, cy + h * 0.6], [cx + 2 * s, cy + 2]], "$ribbon.shade")
        for s in (-1, 1):
            r.poly(loop_pts(cx, cy - 3, s, L, h), "$ribbon", smooth=True)
            r.poly(loop_pts(cx + s * L * 0.2, cy - 3 - L * 0.07, s, L * 0.6, h * 0.42), "$ribbon.shade",
                   smooth=True, stroke="none")
        r.ellipse(cx, cy - 4, 6, 5, "$ribbon")

    cx, cy = J["bow"]
    bow(cx, cy, P["bl"], P["bh"])
    r.draw("side")
    bow(0.0, -side_h(P) - 2, P["bl"] * 0.85, P["bh"], tails=False)
    r.draw()


COLOURS = {
    "rounded": {"paper": "#e8443a", "ribbon": "#ffd23f", "inside": "#7a1e18", "line": "#5a1410"},
    "simple": {"paper": "#e8443a", "ribbon": "#ffd23f", "inside": "#8a2a22", "line": "#8a2620"},
    "professional": {"paper": "#c94a3f", "ribbon": "#e2b843", "inside": "#6e2620", "line": "#521d18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the wrapped gift: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Wrapped gift", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    side_pivot(r, J)
    r.view("three_quarter", {})
    r.view("side", {pid: {"swap": "side"} for pid in ("body", "lid", "bow", "lid_side", "bow_side")})
    shut, up = {"rotate": 0, "y": 0}, {"rotate": P["tip"], "y": in_px(P["lift"])}
    r.state("closed", {"lid": shut, "hinge_side": shut})
    r.state("open", {"lid": up, "hinge_side": shut})
    r.state("closed@side", {"lid": dict(shut, swap="side"), "hinge_side": shut})
    r.state("open@side", {"lid": dict(shut, swap="side"), "hinge_side": up})
    r.data["description"] = (f"{style.capitalize()} wrapped gift: a red box with a gold ribbon cross and a bow on "
                             "its lid, three-quarter view from a little above; side view; states closed and open "
                             "(the lid pops up and tips back, the dark inside shows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "wrapped_gift"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"wrapped_gift-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
