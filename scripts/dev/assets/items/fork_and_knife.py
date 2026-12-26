#!/usr/bin/env python3
""""fork and knife" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = the fork, pivot at the crossing, on y 0) and knife (its own part over the fork,
  pivot at the crossing, so it keeps its own outline where it lies across the fork); the same in every style;
- ``PROPS``: per style the fork / knife lengths, handle, neck and head widths, tines and blade;
- ``draw_<style>(r, F, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/fork_and_knife.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/fork_and_knife.py --style simple --save

A table fork and a table knife crossed in an X, both leaning about 40 deg off upright (the long thin object
rule), handles down: the fork's tines up and left, the knife's blade up and right (the working end of the front
piece up and right), the knife lying over the fork. Rounded = chunky toy cutlery, a fat handle, a wide three-tine
head with round tine tips and round slot floors, a blunt round-tipped blade, flat silver with a soft shade band
along each lower edge; simple = cut-card cutlery, straight-sided handle and neck, four square tines with flat slot
floors, a straight-backed blade cut square to a bevelled tip, one straight chord shade along each lower-right side;
professional = real-ratio stainless cutlery, slim handle swelling to the butt, thin neck, four tapering tines, a
long blade with a curved belly, a hard shade along each lower edge, a white gloss streak on each handle.

Rig coords: y down, ground at y 0, x 0 under the crossing; light from the top left. Utensil frame: u along the
axis from the butt (u 0) to the working end, v across it (v > 0 = the side towards the upper left of the knife).
Default motion: pulse (food_drink).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, even, fillet  # noqa: E402

META = dict(id="fork_and_knife", name="fork and knife", emoji="1F374", group="food_drink", subgroup="dishware",
            tags=["fork", "knife", "cutlery", "silverware", "dinner", "meal", "eat", "restaurant", "food", "lunch"],
            kind="object", template="object_rigid", drawn="side", main="metal", tier=1,
            aliases=["cutlery", "knife and fork", "silverware"])
KNIFE_CM = 22.0

SKELETON = {"body": (None, 0), "knife": ("body", 1)}

PROPS = {
    "rounded": {"fork": {"L": 150, "hb": 13, "hh": 11, "u1": 56, "un": 78, "hn": 7.5, "uh": 96, "hH": 35,
                         "us": 112, "n": 3, "sw": 21, "tip": 5.5},
                "knife": {"L": 172, "kb": 13, "kh": 10.5, "ub": 72, "bs": 12, "be": -13, "tip": 13},
                "tilt": 50, "cross": 62},
    "simple": {"fork": {"L": 174, "hb": 10, "hh": 8.5, "u1": 72, "un": 98, "hn": 5.0, "uh": 116, "hH": 26,
                        "us": 130, "n": 4, "sw": 8.5, "tip": 0},
               "knife": {"L": 198, "kb": 10, "kh": 8.0, "ub": 88, "bs": 9.5, "be": -10.5, "tip": 0},
               "tilt": 50, "cross": 72},
    "professional": {"fork": {"L": 180, "hb": 7.5, "hh": 5.4, "u1": 74, "un": 104, "hn": 2.9, "uh": 124,
                              "hH": 12.5, "us": 140, "n": 4, "sw": 3.3, "tip": 0.9},
                     "knife": {"L": 208, "kb": 7.5, "kh": 5.6, "ub": 96, "bs": 6.6, "be": -7.4, "tip": 0},
                     "tilt": 50, "cross": 76},
}

COLOURS = {
    "rounded": {"metal": "#b8c4d2", "line": "#28313d"},
    "simple": {"metal": "#b8c4d2", "line": "#4f5a6b"},
    "professional": {"metal": "#c4cad1", "line": "#4c5158", "gloss": "#ffffff"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def arc(c, R, a0, a1, n=8):
    """Points on a circle (u, v frame, degrees CCW) from a0 to a1."""
    return [(c[0] + R * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             c[1] + R * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def handle_edge(H, side, square=False):
    """One handle edge (side -1 = v-, +1 = v+) from the butt to the neck / blade root, as (u, v) points."""
    if "hn" in H:
        pts = [(H["hb"] if not square else 2.0, side * H["hb"]), (H["u1"], side * H["hh"]),
               (H["un"], side * H["hn"])]
        if not square:
            for i in range(1, 6):
                t = i / 6
                pts.append((H["un"] + (H["uh"] - H["un"]) * t,
                            side * (H["hn"] + (H["hH"] - H["hn"]) * (1 - math.cos(t * math.pi / 2)) ** 1.3)))
        pts.append((H["uh"], side * H["hH"]))
        return pts
    return [(H["kb"] if not square else 2.0, side * H["kb"]), (H["ub"], side * H["kh"])]


def butt(H, rad, square=False):
    """The butt end from v+ round to v- (u 0 end)."""
    hb = H.get("hb", H.get("kb"))
    if square:
        c = 3.0
        return [(c, hb), (0, hb - c), (0, -hb + c), (c, -hb)]
    return arc((hb, 0), hb, 90, 270, 10)


def fork_uv(H, style):
    """Closed fork outline (u, v), CCW: v- edge from the butt up, the tines, v+ edge back down, the butt."""
    sq = style == "simple"
    n, sw, L, hH, us = H["n"], H["sw"], H["L"], H["hH"], H["us"]
    tw = (2 * hH - (n - 1) * sw) / n
    pts = handle_edge(H, -1, sq)
    for i in range(n):
        v0 = -hH + i * (tw + sw)
        v1 = v0 + tw
        if style == "professional":
            inset = tw * 0.18
            pts += [(L - 9, v0 + (inset if i else 0)), (L - 1.2, v0 + inset + 0.4),
                    (L, (v0 + v1) / 2), (L - 1.2, v1 - inset - 0.4), (L - 9, v1 - (inset if i < n - 1 else 0))]
        elif style == "simple":
            c = 2.0
            pts += [(L - c, v0), (L, v0 + c), (L, v1 - c), (L - c, v1)]
        else:
            R = tw / 2
            pts += arc((L - R, (v0 + v1) / 2), R, -90, 90, 8)
        if i < n - 1:
            if style == "simple":
                pts += [(us, v1), (us, v1 + sw)]
            else:
                pts += [(p[0], p[1]) for p in arc((us, v1 + sw / 2), sw / 2, 90, 270, 6)[::-1]]
    pts += list(reversed(handle_edge(H, 1, sq)))
    pts += butt(H, 0, sq)[1:-1] if sq else butt(H, 0)[1:-1]
    return pts


def knife_uv(K, style):
    """Closed knife outline (u, v), CCW: v- (edge) side from the butt, blade edge, tip, spine, handle v+, butt."""
    sq = style == "simple"
    L, ub, bs, be, kh = K["L"], K["ub"], K["bs"], K["be"], K["kh"]
    pts = handle_edge(K, -1, sq)
    root = ub + (6 if style != "simple" else 4)
    if style == "rounded":
        pts += [(root, be), (L - K["tip"] * 1.6, be)]
        pts += arc((L - K["tip"], bs - K["tip"]), K["tip"], -55, 90, 8)[1:]
    elif style == "simple":
        pts += [(root, be), (L - 26, be), (L, bs - 6), (L - 4, bs)]
    else:
        pts += [(root, be)]
        for i in range(1, 11):
            t = i / 10
            u = L - 44 + 44 * t
            v = be + (bs - be) * (t ** 2.2)
            pts.append((u, v))
        pts += [(L - 2.5, bs)]
    pts += [(ub + 2, bs), (ub, kh)]
    pts += list(reversed(handle_edge(K, 1, sq)))[1:]
    pts += butt(K, 0, sq)[1:-1] if sq else butt(K, 0)[1:-1]
    return pts


class Frame:
    """Utensil frame (u, v) -> rig px about the crossing (x 0, y 0 before grounding). theta = axis angle (deg,
    CCW from +x, y up)."""

    def __init__(self, theta, cross):
        a = math.radians(theta)
        self.c, self.s, self.cross = math.cos(a), math.sin(a), cross

    def __call__(self, u, v):
        du = u - self.cross
        return (round(du * self.c - v * self.s, 2), round(-(du * self.s + v * self.c), 2))

    def pts(self, uv):
        return [self(u, v) for u, v in uv]


def strip(edge, width, inward):
    """A strip inside an edge polyline (u, v): the edge plus the edge moved ``inward`` (+1 = towards +v) by
    ``width``, tapering at both ends."""
    edge = even(edge, max(2.0, sum(math.dist(a, b) for a, b in zip(edge, edge[1:])) / 12), closed=False)
    n = len(edge) - 1
    inner = []
    for i, (u, v) in enumerate(edge):
        k = width * min(1.0, 3.0 * min(i, n - i) / max(1, n)) if n > 1 else width
        inner.append((u, v + inward * k))
    return list(edge) + inner[::-1][1:-1]


def frames(P):
    t = P["tilt"]
    return {"fork": Frame(180 - t, P["cross"]), "knife": Frame(t, P["cross"])}


def parts(r):
    r.part("body", [0, 0], parent=None, std="body", z=0)


def knife_part(r):
    r.part("knife", [0, 0], parent="body", z=1)


def dense(pts, step):
    """Extra points on long straight edges (closed)."""
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        k = max(1, int(math.dist(p, q) / step))
        out += [(p[0] + (q[0] - p[0]) * j / k, p[1] + (q[1] - p[1]) * j / k) for j in range(k)]
    return out


def draw_rounded(r, F, P):
    f, k = P["fork"], P["knife"]
    parts(r)
    r.poly(F["fork"].pts(even(fillet(fork_uv(f, "rounded"), 4, 4), 2.5)), "$metal", smooth=True)
    band = strip([(f["hb"] + 4, -f["hb"] + 1.5), (f["u1"], -f["hh"] + 1.5), (f["un"] - 4, -f["hn"] + 1.2)], 5.0, 1)
    r.poly(F["fork"].pts(band), "$metal.shade", stroke="none", smooth=True)
    knife_part(r)
    r.poly(F["knife"].pts(even(fillet(knife_uv(k, "rounded"), 4, 4), 2.5)), "$metal", smooth=True)
    band = strip([(k["kb"] + 4, -k["kb"] + 1.5), (k["ub"] - 4, -k["kh"] + 1.5)], 5.0, 1)
    r.poly(F["knife"].pts(band), "$metal.shade", stroke="none", smooth=True)
    band = strip([(k["ub"] + 12, k["be"] + 1.5), (k["L"] - k["tip"] * 1.8, k["be"] + 1.5)], 5.5, 1)
    r.poly(F["knife"].pts(band), "$metal.shade", stroke="none", smooth=True)


def draw_simple(r, F, P):
    f, k = P["fork"], P["knife"]
    parts(r)
    body = F["fork"].pts(fillet(fork_uv(f, "simple"), 1.5, 3))
    r.poly(body, "$metal")
    a, b = F["fork"](-20, -f["hh"] * 0.3), F["fork"](f["L"] + 20, -f["hh"] * 0.3)
    lit, dark = chord_split(body, a, b, least=0)
    shade = dark if _lower_right(dark, lit) else lit
    if shade:
        r.poly(shade, "$metal.shade", stroke="none")
    knife_part(r)
    body = F["knife"].pts(fillet(knife_uv(k, "simple"), 1.5, 3))
    r.poly(body, "$metal")
    a, b = F["knife"](-20, -k["kh"] * 0.3), F["knife"](k["L"] + 20, -k["kh"] * 0.3)
    lit, dark = chord_split(body, a, b, least=0)
    shade = dark if _lower_right(dark, lit) else lit
    if shade:
        r.poly(shade, "$metal.shade", stroke="none")


def _lower_right(a, b):
    """True when point list a lies more to the lower right (x + y bigger) than b."""
    if not a or not b:
        return bool(a)

    def m(pts):
        return sum(p[0] + p[1] for p in pts) / len(pts)
    return m(a) > m(b)


def draw_professional(r, F, P):
    f, k = P["fork"], P["knife"]
    parts(r)
    r.poly(F["fork"].pts(fillet(fork_uv(f, "professional"), 1.0, 3)), "$metal")
    band = strip([(f["hb"] + 2, -f["hb"] + 0.9), (f["u1"], -f["hh"] + 0.9), (f["un"], -f["hn"] + 0.7)], 2.4, 1)
    r.poly(F["fork"].pts(band), "$metal.shade", stroke="none")
    band = strip([(f["uh"] - 2, -f["hH"] + 0.9), (f["L"] - 10, -f["hH"] + 0.9)], 1.6, 1)
    r.poly(F["fork"].pts(band), "$metal.shade", stroke="none")
    streak = [(f["hb"] + 6, f["hb"] * 0.45), (f["u1"] - 20, f["hh"] * 0.5), (f["u1"] - 8, f["hh"] * 0.35),
              (f["u1"] - 20, f["hh"] * 0.15), (f["hb"] + 8, f["hb"] * 0.25)]
    r.poly(F["fork"].pts(streak), "$gloss", stroke="none")
    knife_part(r)
    r.poly(F["knife"].pts(fillet(knife_uv(k, "professional"), 1.0, 3)), "$metal")
    band = strip([(k["kb"] + 2, -k["kb"] + 0.9), (k["ub"] - 2, -k["kh"] + 0.9)], 2.4, 1)
    r.poly(F["knife"].pts(band), "$metal.shade", stroke="none")
    band = strip([(k["ub"] + 10, k["be"] + 0.9), (k["L"] - 40, k["be"] + 0.9)], 2.6, 1)
    r.poly(F["knife"].pts(band), "$metal.shade", stroke="none")
    streak = [(k["kb"] + 6, k["kb"] * 0.45), (k["ub"] - 30, k["kh"] * 0.5), (k["ub"] - 16, k["kh"] * 0.35),
              (k["ub"] - 30, k["kh"] * 0.15), (k["kb"] + 8, k["kb"] * 0.25)]
    r.poly(F["knife"].pts(streak), "$gloss", stroke="none")
    streak = [(k["ub"] + 20, k["bs"] * 0.55), (k["L"] - 60, k["bs"] * 0.62), (k["L"] - 48, k["bs"] * 0.45),
              (k["L"] - 60, k["bs"] * 0.3), (k["ub"] + 22, k["bs"] * 0.35)]
    r.poly(F["knife"].pts(streak), "$gloss", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "chunky toy cutlery, a three-tine fork and a blunt round-tipped knife",
        "simple": "cut-card cutlery with square tines and a bevelled blade",
        "professional": "slim real-ratio stainless cutlery with four tapering tines and a bellied blade"}


def build(style: str) -> Rig:
    P = PROPS[style]
    F = frames(P)
    r = Rig("Fork and knife", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, F, P)
    r.ground()
    xs, ys = [], []
    for p in r.data["parts"]:
        for sh in p["shapes"]:
            for q in sh.get("points") or []:
                xs.append(q[0])
                ys.append(q[1])
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    k = KNIFE_CM / P["knife"]["L"]
    meta = dict(META)
    meta["size_cm"] = {"h": round(h * k, 1), "w": round(w * k, 1), "d": 1.5}
    r.asset(style=style, **meta)
    r.data["description"] = (f"{style.capitalize()} silver fork and knife crossed in an X, side view: {LOOK[style]}; "
                             "the fork's tines up left, the knife's blade up right, the knife over the fork.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "fork_and_knife"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"fork_and_knife-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
