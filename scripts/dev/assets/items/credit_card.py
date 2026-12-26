#!/usr/bin/env python3
""""credit card" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the card, standing on its long edge on y 0) + face (the printed side: chip, number
  groups, brand dot; drawing "back" = magnetic stripe + signature strip), the same in every style;
- ``PROPS``: per style the card size and corner radius;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states front / back (the card turns over: the body folds through
  edge-on with scale_x, the face swaps at the crossing) + colour variants gold / silver.

    python scripts/dev/assets/items/credit_card.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/credit_card.py --style simple --save

Rounded = one soft toy hull, flat, chunky chip and number pills; simple = cut card, small corners, one straight chord
shade across the lower right; professional = real ID-1 ratio, thin ink, chip contact pads, a light wave band, a
hard shade along the lower / right edge and a white gloss streak top left.

Rig coords: y down, ground at y 0, x 0 under the card centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="credit_card", name="credit card", emoji="1F4B3", group="objects", subgroup="money",
            tags=["credit card", "card", "bank card", "debit card", "payment", "pay", "money", "shopping"],
            kind="object", template="object_rigid", drawn="side", main="card", tier=1,
            size_cm={"h": 5.4, "w": 8.56}, aliases=["debit card", "bank card", "payment card"])

SKELETON = {"body": (None, 0), "face": ("body", 1)}

PROPS = {
    "rounded": {"W": 164, "H": 108, "R": 18},
    "simple": {"W": 168, "H": 106, "R": 9},
    "professional": {"W": 172, "H": 108.5, "R": 6.5},
}

COLOURS = {
    "rounded": {"card": "#3d8bff", "chip": "#ffd23f", "mark": "#bfe3ff", "dot": "#ffd23f", "stripe": "#4a4f5a",
                "sign": "#fff3dc", "line": "#143468"},
    "simple": {"card": "#3d8bff", "chip": "#ffd23f", "mark": "#fff3dc", "dot": "#ffd23f", "stripe": "#4a4f5a",
               "sign": "#fff3dc", "line": "#1f4f9e"},
    "professional": {"card": "#3a7cc4", "chip": "#e2b843", "mark": "#e4edf7", "dot": "#e2b843",
                     "stripe": "#3f434a", "sign": "#f8efdc", "line": "#183253"},
}
GOLD = {"rounded": {"card": "#f0b040", "chip": "#fff3dc", "dot": "#fff3dc", "mark": "#fff3dc", "line": "#5a3a10"},
        "simple": {"card": "#f0b040", "chip": "#fff3dc", "dot": "#fff3dc", "mark": "#fff3dc", "line": "#8a5a14"},
        "professional": {"card": "#cf9f45", "chip": "#f8efdc", "dot": "#f8efdc", "mark": "#f8efdc",
                         "line": "#523a12"}}
SILVER = {"rounded": {"card": "#b8c4d2", "line": "#3a4250", "mark": "#ffffff"},
          "simple": {"card": "#b8c4d2", "line": "#5d6673", "mark": "#ffffff"},
          "professional": {"card": "#c4cad1", "line": "#4a5058", "mark": "#ffffff"}}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    return {"body": (0, 0), "face": (0, 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def rrect_pts(x, y, w, h, rad, n=4):
    """Points of a rounded rectangle (each corner an n-step arc), for chord_split / poly."""
    pts = []
    for cx, cy, a0 in ((x + w - rad, y + h - rad, 0), (x + rad, y + h - rad, 90), (x + rad, y + rad, 180),
                       (x + w - rad, y + rad, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((round(cx + rad * math.cos(a), 2), round(cy + rad * math.sin(a), 2)))
    return pts


class Mirror:
    """Draws on the rig mirrored about x 0: the back face is drawn pre-flipped, so the turned-over card
    (scale_x -1) shows it the right way round, shade still lower right."""

    def __init__(self, r):
        self.r = r

    def rrect(self, x, y, w, h, rad, fill, **k):
        return self.r.rrect(-x - w, y, w, h, rad, fill, **k)

    def poly(self, pts, fill, **k):
        return self.r.poly([(-px, py) for px, py in pts], fill, **k)

    def circle(self, cx, cy, rad, fill, **k):
        return self.r.circle(-cx, cy, rad, fill, **k)

    def ellipse(self, cx, cy, rx, ry, fill, rotate=0, **k):
        return self.r.ellipse(-cx, cy, rx, ry, fill, rotate=-rotate, **k)

    def capsule(self, a, b, ra, rb, fill, **k):
        return self.r.capsule([-a[0], a[1]], [-b[0], b[1]], ra, rb, fill, **k)


def rim(r, J, P, rad):
    """Edge-on slab: a drawing-less-looking strip behind the card (hidden at rest) that shows while the card turns
    over through edge-on, so the flip never thins to a hairline."""
    r.part("rim", [0, 0], parent="body", z=-1)
    r.rrect(-6, -P["H"], 12, P["H"], rad, "$card.shade")


def rounded_face(d, P, back=False):
    W, H, R = P["W"], P["H"], P["R"]
    L = -W / 2
    if back:
        d.rrect(L + 1.5, -H + R + 4, W - 3, 24, 0, "$stripe", stroke="none")
        d.rrect(L + 16, -H * 0.42, W * 0.5, 18, 8, "$sign", stroke="none")
        d.circle(W / 2 - 30, -H * 0.42 + 9, 11, "$dot", stroke="none")
        return
    d.rrect(L + 18, -H * 0.78, 34, 26, 7, "$chip", stroke="none")
    d.rrect(L + 22, -H * 0.78 + 11, 26, 4.5, 2.2, "$chip.shade", stroke="none")
    gy = -H * 0.47
    for i in range(4):
        x0 = L + 18 + i * 33
        d.capsule([x0 + 5, gy], [x0 + 22, gy], 5, 5, "$mark", stroke="none")
    d.circle(W / 2 - 26, -22, 11, "$dot", stroke="none")


def draw_rounded(r, J, P):
    part(r, J, "body").rrect(-P["W"] / 2, -P["H"], P["W"], P["H"], P["R"], "$card")
    rim(r, J, P, 6)
    part(r, J, "face")
    r.draw()
    rounded_face(r, P)
    r.draw("back")
    rounded_face(Mirror(r), P, back=True)
    r.draw()


def simple_face(d, P, back=False):
    W, H, R = P["W"], P["H"], P["R"]
    L = -W / 2
    face = rrect_pts(L + 1.5, -H + 1.5, W - 3, H - 3, R - 1.5)
    _lit, dark = chord_split(face, (W * 0.02, 1), (W / 2 + 1, -H * 0.62), least=6)
    if dark:
        d.poly(dark, "$card.shade", stroke="none")
    if back:
        d.rrect(L + 1.5, -H + R + 6, W - 3, 22, 0, "$stripe", stroke="none")
        d.rrect(L + 16, -H * 0.44, W * 0.52, 17, 0, "$sign", stroke="none")
        d.rrect(W / 2 - 42, -H * 0.44, 26, 17, 2, "$dot", stroke="none")
        return
    cx, cy, cw, ch = L + 18, -H * 0.8, 34, 26
    d.rrect(cx, cy, cw, ch, 3, "$chip", stroke="none")
    _lit, dk = chord_split(rrect_pts(cx, cy, cw, ch, 3, 2), (cx + 6, cy + ch), (cx + cw, cy + 6), least=4)
    if dk:
        d.poly(dk, "$chip.shade", stroke="none")
    d.rrect(cx + 4, cy + ch / 2 - 2.5, cw - 8, 5, 0, "$chip.shade", stroke="none")
    gy = -H * 0.47
    for i in range(4):
        d.rrect(L + 18 + i * 34, gy - 4.5, 26, 9, 1, "$mark", stroke="none")
    d.rrect(L + 18, -26, 48, 8, 1, "$mark", stroke="none")
    d.poly([(W / 2 - 26 + 11 * math.cos(math.radians(a)), -24 + 11 * math.sin(math.radians(a)))
            for a in range(0, 360, 45)], "$dot", stroke="none")


def draw_simple(r, J, P):
    part(r, J, "body").rrect(-P["W"] / 2, -P["H"], P["W"], P["H"], P["R"], "$card")
    rim(r, J, P, 2)
    part(r, J, "face")
    r.draw()
    simple_face(r, P)
    r.draw("back")
    simple_face(Mirror(r), P, back=True)
    r.draw()


def _bez(p0, p1, p2, p3, n=12):
    return [tuple((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t ** 2 * c + t ** 3 * e
                  for a, b, c, e in zip(p0, p1, p2, p3)) for t in (i / n for i in range(n + 1))]


def professional_face(d, P, back=False):
    W, H, R = P["W"], P["H"], P["R"]
    L, Rt = -W / 2, W / 2
    top = _bez((L + 1, -H * 0.30), (L + W * 0.35, -H * 0.52), (L + W * 0.6, -H * 0.05), (Rt - 1, -H * 0.40))
    bot = _bez((Rt - 1, -H * 0.22), (L + W * 0.62, H * 0.08 - 10), (L + W * 0.36, -H * 0.36), (L + 1, -H * 0.14))
    d.poly(top + bot, "$card.light", stroke="none")
    edge = rrect_pts(L + 1, -H + 1, W - 2, H - 2, R - 1, 3)
    inner = rrect_pts(L + 1, -H + 1, W - 5, H - 5, R - 1, 3)
    d.poly([(Rt - 1, -H + R + 2)] + edge[:4] + [(L + R, -1), (L + R, -4)] + inner[:4][::-1]
           + [(Rt - 4, -H + R + 2)], "$card.shade", stroke="none")
    if back:
        d.rrect(L + 1, -H + 11, W - 2, 21, 0, "$stripe", stroke="none")
        d.rrect(L + 14, -H * 0.56, W * 0.55, 16, 0, "$sign")
        for k in range(3):
            d.rrect(L + 18, -H * 0.56 + 3.5 + k * 4.2, W * 0.55 - 8, 2.2, 0, "$sign.shade", stroke="none")
        d.rrect(Rt - 44, -H * 0.56, 26, 16, 2, "$dot")
        return
    d.ellipse(L + W * 0.2, -H * 0.88, 20, 3.2, "#ffffff", rotate=-8, stroke="none")
    cx, cy, cw, ch = L + 17, -H * 0.72, 30, 23
    d.rrect(cx, cy, cw, ch, 3.5, "$chip")
    for dx in (cw / 3, 2 * cw / 3):
        d.rrect(cx + dx - 1.1, cy + 2, 2.2, ch - 4, 0, "$chip.shade", stroke="none")
    for dy in (ch / 3, 2 * ch / 3):
        d.rrect(cx + 2, cy + dy - 1.1, cw - 4, 2.2, 0, "$chip.shade", stroke="none")
    for k in range(3):
        rad = 6 + k * 4.5
        a = [math.radians(t) for t in range(-40, 41, 10)]
        ox, oy = cx + cw + 8, cy + ch / 2
        outer = [(ox + (rad + 1.2) * math.cos(t), oy + (rad + 1.2) * math.sin(t)) for t in a]
        inn = [(ox + (rad - 1.2) * math.cos(t), oy + (rad - 1.2) * math.sin(t)) for t in a[::-1]]
        d.poly(outer + inn, "$mark", stroke="none")
    gy = -H * 0.42
    for i in range(4):
        for j in range(4):
            d.rrect(L + 17 + i * 36 + j * 7, gy - 3.5, 5, 7, 1, "$mark", stroke="none")
    d.rrect(L + 17, -21, 52, 4, 1, "$mark", stroke="none")
    d.rrect(L + 75, -21, 18, 4, 1, "$mark", stroke="none")
    d.circle(Rt - 24, -22, 9.5, "$dot")
    d.ellipse(Rt - 27, -25.5, 1.6, 4.2, "#ffffff", rotate=40, stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body").rrect(-P["W"] / 2, -P["H"], P["W"], P["H"], P["R"], "$card")
    rim(r, J, P, 2)
    part(r, J, "face")
    r.draw()
    professional_face(r, P)
    r.draw("back")
    professional_face(Mirror(r), P, back=True)
    r.draw()


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Credit card", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("front", {"body": {"scale_x": 1}, "face": {"swap": "plain", "scale_x": 1}})
    r.state("back", {"body": {"scale_x": -1}, "face": {"swap": "back", "scale_x": -1}})
    r.variant("colour", "gold", colours=GOLD[style])
    r.variant("colour", "silver", colours=SILVER[style])
    look = {"rounded": "soft toy hull, flat", "simple": "crisp cut card, one chord shade",
            "professional": "real card ratio, wave band, chip pads, gloss streak"}[style]
    r.data["description"] = (f"{style.capitalize()} blue credit card standing on its long edge ({look}): gold chip, "
                             "number groups, brand dot; states front / back (turns over: magnetic stripe and "
                             "signature strip); colour variants gold and silver.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch2",
                                                  "credit_card"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"credit_card-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
