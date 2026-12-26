#!/usr/bin/env python3
""""musical keyboard" (a portable electronic keyboard) in every style (rounded, simple, professional) from one
shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the case, its keys and the panel behind them), piece_1-3 (music notes over the
  panel: empty main drawings, drawing "note" in state playing; ``ripple`` bobs them one after another), grip
  (drawing-less hand point at the middle of the front edge), the same in every style;
- ``PROPS``: per style the slab (front width, depth on screen, thickness, back-edge narrowing), the white key count
  and the key / panel bands;
- ``draw_<style>(r, G, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + view + states (silent, playing).

    python scripts/dev/assets/items/musical_keyboard.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/musical_keyboard.py --style simple --save

Drawn "side" (its long face), seen from the front and a little above (edge-on it is a line): white keys with the
black keys in twos and threes along the front, a panel with speaker grilles and a small display behind. Rounded =
one chunky soft toy hull with fat keys; simple = a cut-card slab, one straight-chord shade; professional = a slim
real-ratio case, keys edged by the renderer, a gloss streak. Default motion ripple (items row): it plays in the
playing state (the notes bob in turn). Holdable: attach it to a person's hand by the ``grip`` part.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split  # noqa: E402

META = dict(id="musical_keyboard", name="musical keyboard", emoji="1F3B9", group="objects",
            subgroup="musical-instrument", kind="object", template="object_rigid", drawn="side", main="case",
            tier=1, tags=["musical keyboard", "keyboard", "piano", "synthesizer", "keys", "music", "instrument",
                          "play", "holdable"],
            aliases=["piano keyboard", "keyboard instrument", "synth", "electric piano"])
REAL_W, REAL_D = 94.0, 30.0

SKELETON = {"body": (None, 0, "body"), "grip": ("body", 1, None),
            "piece_1": ("body", 2, None), "piece_2": ("body", 2, None), "piece_3": ("body", 2, None)}

PROPS = {
    "rounded": {"W": 236, "k": 0.1, "dy": 86, "T": 26, "n": 8, "m": 0.06, "kv": 0.56, "kt": 8, "bl": 0.6,
                "bw": 0.56, "gap": 0.13, "rr": 14, "note": (30, 9.5, 7)},
    "simple": {"W": 252, "k": 0.08, "dy": 86, "T": 20, "n": 10, "m": 0.05, "kv": 0.56, "kt": 7, "bl": 0.6,
               "bw": 0.56, "gap": 0.11, "rr": 3, "note": (30, 9, 6)},
    "professional": {"W": 276, "k": 0.07, "dy": 84, "T": 15, "n": 15, "m": 0.045, "kv": 0.58, "kt": 5,
                     "bl": 0.62, "bw": 0.58, "gap": 0.0, "rr": 3, "note": (28, 7.5, 3.4)},
}

COLOURS = {
    "rounded": {"case": "#e8443a", "keys": "#fffaf2", "black": "#4a4f5a", "grille": "#9aa3ad",
                "screen": "#bfe3ff", "line": "#5a1410"},
    "simple": {"case": "#e8443a", "keys": "#fbf8f3", "black": "#4a4f5a", "grille": "#9aa3ad",
               "screen": "#bfe3ff", "line": "#8c2a22"},
    "professional": {"case": "#c94a3f", "keys": "#f6f5f2", "black": "#30343b", "grille": "#9b9ea3",
                     "screen": "#a8cfe8", "line": "#511e19"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
BLACK_AFTER = {0, 1, 3, 4, 5}


class Geo:
    """The view shared by every style: top(u, v) is a point on the top face (u 0..1 left to right, v 0..1 front
    to back), ground(u, v) the point under it on y 0."""

    def __init__(self, P):
        self.P = P

    def top(self, u, v, lift=0.0):
        P = self.P
        x = (u - 0.5) * P["W"] * (1 - v * P["k"])
        return [round(x, 2), round(-P["T"] - v * P["dy"] - lift, 2)]

    def ground(self, u, v):
        x, y = self.top(u, v)
        return [x, round(y + self.P["T"], 2)]

    def quad(self, u0, u1, v0, v1, lift=0.0):
        return [self.top(u0, v0, lift), self.top(u1, v0, lift), self.top(u1, v1, lift), self.top(u0, v1, lift)]

    def hull(self):
        """The slab's outer shape (front face + top) as one outline."""
        return [self.ground(0, 0), self.ground(1, 0), self.top(1, 0), self.top(1, 1), self.top(0, 1),
                self.top(0, 0)]

    def front(self):
        return [self.top(0, 0), self.top(1, 0), self.ground(1, 0), self.ground(0, 0)]

    def key_front(self):
        """The white keys' front edge: a strip along the top of the front face, inside the side margins."""
        P = self.P
        a, b = self.top(P["m"], 0), self.top(1 - P["m"], 0)
        return [a, b, [b[0], b[1] + P["kt"]], [a[0], a[1] + P["kt"]]]

    def unit(self):
        return (1 - 2 * self.P["m"]) / self.P["n"]

    def white(self):
        """Each white key's."""
        P, w = self.P, self.unit()
        g = w * P["gap"] / 2
        return [(P["m"] + i * w + g, P["m"] + (i + 1) * w - g, 0.0, P["kv"]) for i in range(P["n"])]

    def black(self):
        P, w = self.P, self.unit()
        out = []
        for i in range(P["n"] - 1):
            if i % 7 in BLACK_AFTER:
                c = P["m"] + (i + 1) * w
                out.append((c - w * P["bw"] / 2, c + w * P["bw"] / 2, P["kv"] * (1 - P["bl"]), P["kv"]))
        return out

    def panel(self):
        """The panel behind the keys:."""
        return self.P["kv"] + 0.07, 0.93


def joints(G):
    P = G.P
    v0, v1 = G.panel()
    y_top = G.top(0.5, 1)[1]
    xs = [G.top(u, 1)[0] for u in (0.25, 0.5, 0.75)]
    dys = (P["note"][0] * 0.9, P["note"][0] * 1.35, P["note"][0] * 0.9)
    J = {"body": (0.0, -(P["T"] + P["dy"]) / 2), "grip": tuple(G.top(0.5, 0))}
    for k, (x, d) in enumerate(zip(xs, dys), 1):
        J[f"piece_{k}"] = (round(x, 2), round(y_top - d, 2))
    return J


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def rnd(pts, rad):
    """Rounded's soft outline: filleted corners, evenly spaced points for smooth=True."""
    return even(fillet(pts, rad), 3)


def chord_shade(pts, a, b, dark_at, least=6):
    """(lit, dark) of ``pts`` cut by a -> b, the dark side the one holding ``dark_at``. shade_split hands back a
    shape the line misses as all dark even when it lies on the lit side, so pick the side by the centroid."""
    one, two = shade_split(pts, a, b, least)
    if one and two:
        return one, two
    whole = one or two
    if not whole:
        return [], []

    def side(p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    cx = sum(p[0] for p in whole) / len(whole)
    cy = sum(p[1] for p in whole) / len(whole)
    return ([], whole) if side((cx, cy)) * side(dark_at) > 0 else (whole, [])


def notes(r, J, draw_note):
    """piece_1-3: empty main drawing, the note drawn in its own swap (state playing)."""
    for k in (1, 2, 3):
        part(r, J, f"piece_{k}")
        r.draw("note")
        draw_note(*J[f"piece_{k}"], k)
        r.draw()


def draw_rounded(r, G, P, J):
    part(r, J, "body")
    r.poly(rnd(G.hull(), P["rr"]), "$case", smooth=True)
    r.poly(rnd(G.front(), P["rr"] - 4), "$case.shade", smooth=True, stroke="none")
    r.poly(G.key_front(), "$keys.shade", stroke="none")
    m = P["m"]
    r.poly(rnd(G.quad(m - 0.012, 1 - m + 0.012, 0.0, P["kv"] + 0.04), 5), "$case.shade", smooth=True,
           stroke="none")
    for u0, u1, v0, v1 in G.white():
        r.poly(rnd(G.quad(u0, u1, v0, v1), 3), "$keys", smooth=True, stroke="none")
    for u0, u1, v0, v1 in G.black():
        r.poly(rnd(G.quad(u0, u1, v0, v1, lift=1.5), 3.5), "$black", smooth=True, stroke="none")
    v0, v1 = G.panel()
    vc, ry = (v0 + v1) / 2, (v1 - v0) * P["dy"] * 0.42
    for u in (0.17, 0.83):
        c = G.top(u, vc)
        r.ellipse(c[0], c[1], ry * 1.7, ry, "$grille", stroke="none")
    r.poly(rnd(G.quad(0.37, 0.63, v0 + 0.03, v1 - 0.03), 5), "$screen", smooth=True, stroke="none")
    part(r, J, "grip")

    def note(cx, cy, k):
        h, rx, sw = P["note"]
        hx, hy = cx - sw * 0.2, cy + h * 0.5
        r.capsule([cx + rx * 0.62, hy - 2], [cx + rx * 0.62, cy - h * 0.5], sw / 2, fill="$case")
        r.poly(rnd([[cx + rx * 0.62 - 1, cy - h * 0.5 - sw * 0.5], [cx + rx * 0.62 + 13, cy - h * 0.5 + 6],
                    [cx + rx * 0.62 + 12, cy - h * 0.5 + 16], [cx + rx * 0.62 - 1, cy - h * 0.5 + 9]], 3),
               "$case", smooth=True)
        r.ellipse(hx, hy, rx, rx * 0.75, "$case", rotate=-22)
    notes(r, J, note)


def draw_simple(r, G, P, J):
    part(r, J, "body")
    r.poly(fillet(G.hull(), P["rr"]), "$case")
    r.poly(G.front(), "$case.shade", stroke="none")
    a, b = G.top(0.66, 0), G.top(1, 0.66)
    _, dark = shade_split(G.quad(0, 1, 0, 1), a, b, least=6)
    if dark:
        r.poly(dark, "$case.shade", stroke="none")
    r.poly(G.key_front(), "$keys.shade", stroke="none")
    m = P["m"]
    r.poly(G.quad(m - 0.01, 1 - m + 0.01, 0.0, P["kv"] + 0.035), "$case.shade", stroke="none")
    for u0, u1, v0, v1 in G.white():
        lit, shade = chord_shade(G.quad(u0, u1, v0, v1), a, b, G.top(1, 0))
        if lit:
            r.poly(lit, "$keys", stroke="none")
        if shade:
            r.poly(shade, "$keys.shade", stroke="none")
    for u0, u1, v0, v1 in G.black():
        r.poly(G.quad(u0, u1, v0, v1, lift=1.5), "$black", stroke="none")
    v0, v1 = G.panel()
    vc, ry = (v0 + v1) / 2, (v1 - v0) * P["dy"] * 0.42
    for u in (0.16, 0.84):
        c = G.top(u, vc)
        pts = [[c[0] + ry * 1.7 * dx, c[1] + ry * dy] for dx, dy in
               ((1, 0), (0.7, 0.7), (0, 1), (-0.7, 0.7), (-1, 0), (-0.7, -0.7), (0, -1), (0.7, -0.7))]
        r.poly(pts, "$grille", stroke="none")
    r.poly(G.quad(0.37, 0.63, v0 + 0.03, v1 - 0.03), "$screen", stroke="none")
    part(r, J, "grip")

    def note(cx, cy, k):
        h, rx, sw = P["note"]
        sx = cx + rx * 0.6
        hy = cy + h * 0.5
        r.poly([[sx - sw, cy - h * 0.5], [sx + 12, cy - h * 0.5 + 6], [sx + 12, cy - h * 0.5 + 14],
                [sx, cy - h * 0.5 + 8], [sx, hy], [sx - sw, hy]], "$case")
        r.poly([[cx - rx, hy - 1], [cx - rx * 0.55, hy - rx * 0.7], [cx + rx * 0.45, hy - rx * 0.85],
                [cx + rx, hy - rx * 0.2], [cx + rx * 0.55, hy + rx * 0.55], [cx - rx * 0.45, hy + rx * 0.7]],
               "$case")
    notes(r, J, note)


def draw_professional(r, G, P, J):
    part(r, J, "body")
    r.poly(fillet(G.hull(), P["rr"]), "$case")
    r.poly(G.front(), "$case.shade", stroke="none")
    r.poly(G.key_front(), "$keys.shade")
    for u0, u1, v0, v1 in G.white():
        r.poly(G.quad(u0, u1, v0, v1), "$keys")
    for u0, u1, v0, v1 in G.black():
        q = G.quad(u0, u1, v0, v1, lift=2)
        r.poly(q, "$black", stroke="none")
        w = q[1][0] - q[0][0]
        r.poly([[q[3][0] + w * 0.12, q[3][1] + 2], [q[3][0] + w * 0.56, q[3][1] + 2],
                [q[0][0] + w * 0.56, q[0][1] - 4], [q[0][0] + w * 0.12, q[0][1] - 4]], "$black.light",
               stroke="none")
    v0, v1 = G.panel()
    vc, ry = (v0 + v1) / 2, (v1 - v0) * P["dy"] * 0.4
    for u in (0.14, 0.86):
        c = G.top(u, vc)
        r.ellipse(c[0], c[1], ry * 1.9, ry, "$grille")
        r.ellipse(c[0] + ry * 0.3, c[1] + ry * 0.25, ry * 1.4, ry * 0.62, "$grille.shade", stroke="none")
    r.poly(G.quad(0.38, 0.62, v0 + 0.05, v1 - 0.05), "$screen")
    s = G.quad(0.395, 0.47, v1 - 0.16, v1 - 0.08)
    r.poly(s, "$screen.light", stroke="none")
    for u in (0.27, 0.31, 0.69, 0.73):
        c = G.top(u, vc)
        r.ellipse(c[0], c[1], 4.2, 2.8, "$grille")
    r.poly([G.top(0.04, 0.975), G.top(0.3, 0.975), G.top(0.29, 0.93), G.top(0.05, 0.93)], "$case.light",
           stroke="none")
    part(r, J, "grip")

    def note(cx, cy, k):
        h, rx, sw = P["note"]
        sx = cx + rx * 0.72
        hy = cy + h * 0.5
        r.poly([[sx - sw, cy - h * 0.5], [sx, cy - h * 0.5], [sx + 4, cy - h * 0.5 + 6], [sx + 10, cy - h * 0.5 + 10],
                [sx + 11, cy - h * 0.5 + 18], [sx + 7, cy - h * 0.5 + 12], [sx, cy - h * 0.5 + 10], [sx, hy - 2],
                [sx - sw, hy - 2]], "$case")
        r.ellipse(cx, hy, rx, rx * 0.68, "$case", rotate=-22)
    notes(r, J, note)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky soft toy keyboard with fat keys", "simple": "a crisp cut-card keyboard",
        "professional": "a slim real-ratio keyboard with two octaves of keys"}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Musical keyboard", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, G, P, J)
    bx0, by0, bx1, by1 = bounds(r.shapes())
    k = REAL_W / (bx1 - bx0)
    meta = dict(META)
    meta["size_cm"] = {"h": round((by1 - by0) * k, 1), "w": REAL_W, "d": REAL_D}
    r.asset(style=style, **meta)
    r.view("side", {})
    r.state("silent", {f"piece_{k}": {"swap": "plain"} for k in (1, 2, 3)})
    r.state("playing", {f"piece_{k}": {"swap": "note"} for k in (1, 2, 3)})
    r.data["description"] = (
        f"{style.capitalize()} musical keyboard seen from the front and a little above: {LOOK[style]}, a red case "
        "with white keys and black keys in twos and threes, speaker grilles and a small display behind. States "
        "silent / playing (three music notes over it; ripple bobs them in turn, the default motion). Holdable: the "
        "drawing-less part 'grip' at the middle of the front edge is the hand point; attach it to a person with "
        "{\"to\": <person>, \"part\": \"hand_r\", \"point\": \"centre\"} (or a scene attaches a hand to the "
        "keyboard's 'grip').")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "musical_keyboard"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"musical_keyboard-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
