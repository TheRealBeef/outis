#!/usr/bin/env python3
"""Mailbox in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the post and the tunnel box, its dark inside behind the door) + door (std door:
  the arched front end, its joint on the bottom hinge) + flag (std prop: the red signal flag, pivot on the near
  side) + hinge_side / door_side (the door as the side view shows it, on the side-view hinge), the same in every
  style;
- ``PROPS``: proportions per style (front face, arch rise, box length, depth shift, post);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (closed / open x flag up / down).

    python scripts/dev/assets/items/mailbox.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/mailbox.py --style simple --save

Drawn three-quarter: a rural tunnel mailbox on a post, the arched door end facing the viewer at the right, the
long near side receding up-left (the back end shifted by -L, -k). The door drops forward about its bottom hinge
(three-quarter: scale_y through edge-on to a negative, foreshortened depth; side: hinge_side turns). The flag
stands up (main drawing) or lies back along the side (rotate -90).
Rig coords: y down, ground at y 0, x 0 under the post; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, thick  # noqa: E402

META = dict(id="mailbox", name="mailbox", emoji="1F4EB", group="objects", subgroup="mail",
            tags=["mailbox", "mail", "post", "letterbox", "letter", "delivery"], kind="object",
            template="object_hinged", size_cm=125, drawn="three_quarter", main="box", tier=1,
            aliases=["closed mailbox with raised flag", "closed mailbox with lowered flag",
                     "open mailbox with raised flag", "open mailbox with lowered flag", "letterbox", "postbox"])

SKELETON = {"body": (None, 0), "post": ("body", -1), "door": ("body", 2), "flag": ("body", 3), "hinge_side": ("body", 2),
            "door_side": ("hinge_side", 2)}
DOOR_OPEN = -0.42
FLAG_DOWN = -90
DOOR_SIDE_OPEN = 92

PROPS = {
    "rounded": {"Wf": 68, "Hr": 30, "ar": 31, "L": 98, "k": 14, "Hp": 92, "pw": 22, "arch_n": 16, "rr": 10,
                "Ls": 128, "fl": 66, "fw": 13, "fh": 24, "aw": 8, "dt": 7},
    "simple": {"Wf": 64, "Hr": 32, "ar": 28, "L": 104, "k": 13, "Hp": 94, "pw": 18, "arch_n": 4, "rr": 3,
               "Ls": 132, "fl": 64, "fw": 12, "fh": 22, "aw": 6, "dt": 6},
    "professional": {"Wf": 56, "Hr": 30, "ar": 23, "L": 112, "k": 12, "Hp": 100, "pw": 13, "arch_n": 16, "rr": 2,
                     "Ls": 138, "fl": 60, "fw": 11, "fh": 20, "aw": 4, "dt": 4},
}


class Geo:
    """Three-quarter layout shared by every style: front(dx, dy, e) = the arched end (inset e), shifted."""

    def __init__(self, P):
        self.P = P
        self.fx0 = (P["L"] - P["Wf"]) / 2
        self.fx1 = self.fx0 + P["Wf"]
        self.by = -P["Hp"]
        self.top = self.by - P["Hr"] - P["ar"]
        self.pivot = (round(self.fx0 - 13, 2), round(self.by - P["Hr"] * 0.8, 2))
        self.side_top = self.by - P["Hr"] - P["ar"]

    def front(self, dx=0.0, dy=0.0, e=0.0, n=None):
        P = self.P
        n = n or P["arch_n"]
        x0, x1, by = self.fx0 + e + dx, self.fx1 - e + dx, self.by - e + dy
        cx, cy = (x0 + x1) / 2, self.by - P["Hr"] + dy
        rx, ry = (x1 - x0) / 2, P["ar"] - e
        pts = [(x0, by), (x1, by), (x1, cy)]
        pts += [(cx + rx * math.cos(math.pi * i / n), cy - ry * math.sin(math.pi * i / n)) for i in range(1, n)]
        pts += [(x0, cy)]
        return [(round(x, 2), round(y, 2)) for x, y in pts]

    def back(self, e=0.0):
        return self.front(-self.P["L"], -self.P["k"], e)

    def hull(self):
        return convex(self.front() + self.back())

    def side_at(self, u, v):
        """A point on the near side face: u 0 (front) .. 1 (back), v 0 (bottom) .. 1 (top of the straight part)."""
        P = self.P
        return (round(self.fx0 - u * P["L"], 2), round(self.by - u * P["k"] - v * P["Hr"], 2))


def convex(pts):
    pts = sorted(set(pts))

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


def soft(pts, rad, n=3):
    """Rounded: each corner replaced by a short quadratic fillet of about ``rad``."""
    out = []
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % len(pts)]
        da, db = math.dist(a, p) or 1, math.dist(b, p) or 1
        ka, kb = min(rad, da * 0.45) / da, min(rad, db * 0.45) / db
        p0 = [p[0] + (a[0] - p[0]) * ka, p[1] + (a[1] - p[1]) * ka]
        p1 = [p[0] + (b[0] - p[0]) * kb, p[1] + (b[1] - p[1]) * kb]
        for k in range(n + 1):
            t = k / n
            out.append([round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p[0] + t * t * p1[0], 2),
                        round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p[1] + t * t * p1[1], 2)])
    return out


def even(pts, step):
    """Extra points along long edges (smooth polys overshoot where a short fillet meets a long edge)."""
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n = max(1, int(math.dist(p, q) // max(step, 1)))
        out += [[round(p[0] + (q[0] - p[0]) * k / n, 2), round(p[1] + (q[1] - p[1]) * k / n, 2)] for k in range(n)]
    return out


def blob(r, pts, fill, rad, **kw):
    """Rounded's soft polygon: filleted, evenly spaced, smoothed."""
    return r.poly(even(soft(pts, rad), max(rad * 0.6, 4)), fill, smooth=True, **kw)


def joints(G):
    P = G.P
    return {"body": (0.0, 0.0), "post": (0.0, G.by), "door": (round((G.fx0 + G.fx1) / 2, 2), G.by), "flag": G.pivot,
            "hinge_side": (P["Ls"] / 2, G.by), "door_side": (P["Ls"] / 2, G.by)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"body": "body", "door": "door", "flag": "prop"}.get(pid)
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def empty_views(r, *names):
    for n in names:
        r.draw(n)
    return r.draw()


def flag_pts(G, P):
    """The flag standing up: arm from the pivot, the plate at its tip on the back side (lies down when turned)."""
    x, y = G.pivot
    aw, fl, fw, fh = P["aw"], P["fl"], P["fw"], P["fh"]
    arm = [(x - aw / 2, y + aw / 2), (x + aw / 2, y + aw / 2), (x + aw / 2, y - fl + 2), (x - aw / 2, y - fl + 2)]
    plate = [(x + aw / 2, y - fl - fh * 0.15), (x - fw - aw / 2, y - fl - fh * 0.15),
             (x - fw - aw / 2, y - fl + fh * 0.85), (x + aw / 2, y - fl + fh * 0.85)]
    return arm, plate


def side_box(G, P):
    """Side view: the box as a long block (tunnel seen side-on) from -Ls/2 to Ls/2."""
    Ls, H = P["Ls"], P["Hr"] + P["ar"]
    return [(-Ls / 2, G.by), (Ls / 2, G.by), (Ls / 2, G.by - H), (-Ls / 2, G.by - H)]


def draw_rounded(r, J, P):
    G = Geo(P)
    pw = P["pw"]
    part(r, J, "post")
    r.rrect(-pw / 2, G.by - P["k"], pw, -G.by + P["k"], pw * 0.4, "$post")
    r.rrect(-pw / 2 - 6, -12, pw + 12, 12, 6, "$post")
    part(r, J, "body")
    blob(r, G.hull(), "$box.shade", P["rr"])
    blob(r, G.front(), "$box", P["rr"] * 0.6, stroke="none")
    blob(r, G.front(e=6), "$inside", 5, stroke="none")
    r.rrect(G.fx0 + 12, G.by - 26, P["Wf"] - 24, 18, 4, "$letter", stroke="none")
    sx, sy = G.side_at(0.06, 0.1), G.side_at(0.96, 0.1)
    r.capsule([sx[0] - 2, sx[1] - P["Hr"] * 0.2], [sy[0] + 4, sy[1] - P["Hr"] * 0.2], 3, 3, "$dark", stroke="none")
    side = r.draw("side")
    Ls, H = P["Ls"], P["Hr"] + P["ar"]
    r.rrect(-Ls / 2, G.by - H, Ls, H, 18, "$box")
    r.capsule([-Ls / 2 + 14, G.by - H * 0.3], [Ls / 2 - 14, G.by - H * 0.3], 3, 3, "$dark", stroke="none")
    side.draw()
    part(r, J, "door")
    blob(r, G.front(), "$box", P["rr"] * 0.6)
    cx = (G.fx0 + G.fx1) / 2
    r.capsule([cx - 7, G.top + 9], [cx + 7, G.top + 9], 3.5, 3.5, "$latch", stroke="none")
    r.draw("inside")
    blob(r, G.front(), "$box.shade", P["rr"] * 0.6)
    empty_views(r, "side", "inside@side")
    part(r, J, "hinge_side")
    part(r, J, "door_side")
    r.draw("side")
    r.rrect(Ls / 2 - 2, G.by - H, P["dt"], H, P["dt"] / 2, "$box")
    r.draw()
    part(r, J, "flag")
    arm, plate = flag_pts(G, P)
    blob(r, arm, "$flag", 3)
    blob(r, plate, "$flag", 4)
    r.circle(G.pivot[0], G.pivot[1], 4, "$latch", stroke="none")


def draw_simple(r, J, P):
    G = Geo(P)
    pw = P["pw"]
    part(r, J, "post")
    r.rrect(-pw / 2, G.by - P["k"], pw, -G.by + P["k"], 2, "$post")
    r.poly([(pw / 2 - pw * 0.35, G.by - P["k"] + 1), (pw / 2, G.by - P["k"] + 1), (pw / 2, -1), (pw / 2 - pw * 0.35, -1)],
           "$post.shade", stroke="none")
    part(r, J, "body")
    hull = G.hull()
    r.poly(hull, "$box")
    lit, dark = chord_split(hull, G.side_at(0.55, 0), (G.fx0 + 2, G.by - P["Hr"] * 0.45), least=6)
    if dark:
        r.poly(dark, "$box.shade", stroke="none")
    r.poly(G.front(), "$box.shade", stroke="none")
    r.poly(G.front(e=5), "$inside", stroke="none")
    r.rrect(G.fx0 + 11, G.by - 24, P["Wf"] - 22, 16, 1.5, "$letter", stroke="none")
    side = r.draw("side")
    Ls, H = P["Ls"], P["Hr"] + P["ar"]
    box = side_box(G, P)
    box = [box[0], box[1], (box[2][0], box[2][1] + 8), (box[2][0] - 8, box[2][1]), (box[3][0] + 8, box[3][1]),
           (box[3][0], box[3][1] + 8)]
    r.poly(box, "$box")
    lit, dark = chord_split(box, (-Ls * 0.05, G.by), (Ls / 2, G.by - H * 0.55), least=6)
    if dark:
        r.poly(dark, "$box.shade", stroke="none")
    side.draw()
    part(r, J, "door")
    face = G.front()
    r.poly(face, "$box")
    lit, dark = chord_split(G.front(e=1.5), (G.fx0 + P["Wf"] * 0.3, G.by), (G.fx1, G.by - P["Hr"] * 0.8), least=6)
    if dark:
        r.poly(dark, "$box.shade", stroke="none")
    seam = clip(thick([face[0], face[-1], face[-2], face[-3]], 6, join="mitre", cap="butt"), face)
    if seam:
        r.poly(seam, "$box.shade", stroke="none")
    cx = (G.fx0 + G.fx1) / 2
    r.rrect(cx - 6, G.top + 5, 12, 7, 1, "$latch", stroke="none")
    r.draw("inside")
    r.poly(face, "$box.shade")
    empty_views(r, "side", "inside@side")
    part(r, J, "hinge_side")
    part(r, J, "door_side")
    r.draw("side")
    r.rrect(Ls / 2 - 2, G.by - H, P["dt"], H, 1, "$box.shade")
    r.draw()
    part(r, J, "flag")
    arm, plate = flag_pts(G, P)
    r.poly(arm, "$flag")
    r.poly(plate, "$flag")
    r.rrect(G.pivot[0] - 3.5, G.pivot[1] - 3.5, 7, 7, 1, "$latch", stroke="none")


def draw_professional(r, J, P):
    G = Geo(P)
    pw = P["pw"]
    part(r, J, "post")
    r.rrect(-pw / 2, G.by - P["k"], pw, -G.by + P["k"], 1, "$post")
    r.poly([(pw * 0.15, G.by - P["k"] + 1), (pw / 2 - 0.8, G.by - P["k"] + 1), (pw / 2 - 0.8, -0.8), (pw * 0.15, -0.8)],
           "$post.shade", stroke="none")
    part(r, J, "body")
    r.poly(G.hull(), "$box")
    b0, b1 = G.side_at(0.0, 0.0), G.side_at(1.0, 0.0)
    r.poly([b0, b1, (b1[0], b1[1] - 9), (b0[0], b0[1] - 9)], "$box.shade", stroke="none")
    g0, g1 = G.side_at(0.2, 1.0), G.side_at(0.85, 1.0)
    lift = P["ar"] * 0.55
    r.poly([(g0[0], g0[1] - lift), (g1[0], g1[1] - lift), (g1[0] + 4, g1[1] - lift - 3.5),
            (g0[0] + 4, g0[1] - lift - 3.5)], "$box.light", stroke="none")
    r.poly(G.front(), "$door.shade", stroke="none")
    r.poly(G.front(e=3.5), "$inside", stroke="none")
    r.rrect(G.fx0 + 9, G.by - 21, P["Wf"] - 18, 14, 1, "$letter", stroke="none")
    side = r.draw("side")
    Ls, H = P["Ls"], P["Hr"] + P["ar"]
    r.rrect(-Ls / 2, G.by - H, Ls, H, 7, "$box")
    r.poly([(-Ls / 2 + 2, G.by - 1), (Ls / 2 - 2, G.by - 1), (Ls / 2 - 2, G.by - 9), (-Ls / 2 + 2, G.by - 9)],
           "$box.shade", stroke="none")
    r.poly([(-Ls / 2 + 14, G.by - H + 5), (Ls / 2 - 30, G.by - H + 5), (Ls / 2 - 33, G.by - H + 9),
            (-Ls / 2 + 11, G.by - H + 9)], "$box.light", stroke="none")
    side.draw()
    part(r, J, "door")
    face = G.front()
    r.poly(face, "$door")
    r.poly([(G.fx1 - 1, G.by - 1), (G.fx1 - 1, G.by - P["Hr"] * 0.9), (G.fx1 - 9, G.by - P["Hr"] * 0.8),
            (G.fx1 - 9, G.by - 1)], "$door.shade", stroke="none")
    cx = (G.fx0 + G.fx1) / 2
    r.rrect(cx - 5, G.top + 4, 10, 6, 1, "$latch")
    r.draw("inside")
    r.poly(face, "$door.shade")
    empty_views(r, "side", "inside@side")
    part(r, J, "hinge_side")
    part(r, J, "door_side")
    r.draw("side")
    r.rrect(Ls / 2 - 2, G.by - H, P["dt"], H, 1, "$door")
    r.draw()
    part(r, J, "flag")
    arm, plate = flag_pts(G, P)
    r.poly(arm, "$flag")
    r.poly(plate, "$flag")
    r.circle(G.pivot[0], G.pivot[1], 2.5, "$latch", stroke="none")


COLOURS = {
    "rounded": {"box": "#3d8bff", "dark": "#2f6fd6", "flag": "#e8443a", "post": "#c98a4b", "inside": "#22324d",
                "letter": "#fff3dc", "latch": "#b8c4d2", "line": "#143468"},
    "simple": {"box": "#3d8bff", "flag": "#e8443a", "post": "#c98a4b", "inside": "#27354d", "letter": "#fff3dc",
               "latch": "#b8c4d2", "line": "#2556a0"},
    "professional": {"box": "#3a7cc4", "door": "#3a7cc4", "flag": "#c94a3f", "post": "#975f3c", "inside": "#26303d",
                     "letter": "#f8efdc", "latch": "#c4cad1", "line": "#1d3e62"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Mailbox", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "door": {"swap": "side"}, "door_side": {"swap": "side"},
})
    door = {True: {"swap": "inside", "scale_y": DOOR_OPEN}, False: {"swap": "plain", "scale_y": 1}}
    flag = {True: {"rotate": 0}, False: {"rotate": FLAG_DOWN}}
    for opened in (False, True):
        for up in (True, False):
            name = f"{'open' if opened else 'closed'}_flag_{'up' if up else 'down'}"
            r.state(name, {"door": door[opened], "flag": flag[up], "hinge_side": {"rotate": 0}})
            r.state(f"{name}@side", {"door": {"swap": "side", "scale_y": 1}, "flag": flag[up],
                                     "hinge_side": {"rotate": DOOR_SIDE_OPEN if opened else 0}})
    for name, (opened, up) in (("closed", (False, True)), ("open", (True, True))):
        r.state(name, {"door": door[opened], "flag": flag[up], "hinge_side": {"rotate": 0}})
        r.state(f"{name}@side", {"door": {"swap": "side", "scale_y": 1}, "flag": flag[up],
                                 "hinge_side": {"rotate": DOOR_SIDE_OPEN if opened else 0}})
    look = {"rounded": "chunky toy", "simple": "crisp cut-card", "professional": "clean"}[style]
    r.data["description"] = (f"{style.capitalize()} {look} blue rural mailbox on a wooden post, red flag; "
                             "three-quarter view (door end at the right) and side view; states closed / open "
                             "(door drops forward on its bottom hinge, a letter inside) x flag up / down.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "mailbox"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mailbox-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
