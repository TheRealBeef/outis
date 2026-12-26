#!/usr/bin/env python3
""""identification card" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the card, standing on its long edge on y 0) + rim (edge-on slab, hidden at rest) + face
  (the printed side: white info panel, lanyard slot, photo box with a head-and-shoulders portrait, name and detail
  lines; drawing "back" = barcode + lines) + grip (drawing-less, where a hand holds it), the same in every style;
- ``PROPS``: per style the card size and corner radius;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states front / back (the card turns over: the body folds through
  edge-on with scale_x, the face swaps at the crossing) + colour variants green / red + r.wear (held in hand_r).

    python scripts/dev/assets/items/identification_card.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/identification_card.py --style simple --save

Rounded = one soft toy hull, chunky rounded panel, a blob portrait (circle head, egg shoulders); simple = cut card,
small corners, faceted head, straight chord shades over the lower right; professional = real ID-1 ratio, thin ink,
colour areas edged by the renderer, hard shade strip along the lower / right edge and a white gloss streak.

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

META = dict(id="identification_card", name="identification card", emoji="1FAAA", group="objects",
            subgroup="other-object",
            tags=["identification card", "id card", "id", "badge", "identity", "pass", "staff card",
                  "student card", "license", "photo id"],
            kind="object", template="object_rigid", drawn="side", main="card", tier=1,
            size_cm={"h": 5.4, "w": 8.56}, aliases=["id card", "identity card", "id badge", "photo id"])

SKELETON = {"body": (None, 0), "rim": ("body", -1), "face": ("body", 1), "grip": ("body", 2)}

PROPS = {
    "rounded": {"W": 164, "H": 108, "R": 18, "B": 9, "T": 30},
    "simple": {"W": 168, "H": 106, "R": 9, "B": 8, "T": 28},
    "professional": {"W": 172, "H": 108.5, "R": 6.5, "B": 6, "T": 26},
}

COLOURS = {
    "rounded": {"card": "#3d8bff", "panel": "#ffffff", "photo": "#bfe3ff", "skin": "#ffd2a8", "hair": "#a0622e",
                "text": "#9aa3ad", "name": "#4a4f5a", "hole": "#1d4a8f", "line": "#143468"},
    "simple": {"card": "#3d8bff", "panel": "#ffffff", "photo": "#bfe3ff", "skin": "#ffd2a8", "hair": "#a0643a",
               "text": "#9aa3ad", "name": "#4a4f5a", "hole": "#24508f", "line": "#1f4f9e"},
    "professional": {"card": "#3a7cc4", "panel": "#f7f8fa", "photo": "#d6e6f5", "skin": "#efc6a2",
                     "hair": "#975f3c", "text": "#9b9ea3", "name": "#3f434a", "hole": "#1d3a5f", "line": "#183253"},
}
GREEN = {"rounded": {"card": "#5cc46a", "line": "#1f4a24", "hole": "#2a6a33"},
         "simple": {"card": "#5cc46a", "line": "#2f7a3a", "hole": "#2f7a3a"},
         "professional": {"card": "#4e9a58", "line": "#1f3d23", "hole": "#24492a"}}
RED = {"rounded": {"card": "#e8443a", "line": "#5a1410", "hole": "#8a2018"},
       "simple": {"card": "#e8443a", "line": "#8e2a22", "hole": "#8e2a22"},
       "professional": {"card": "#c94a3f", "line": "#501d19", "hole": "#5e231d"}}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    return {"body": (0, 0), "rim": (0, 0), "face": (0, 0), "grip": (P["W"] * 0.26, -10)}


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


def facets(cx, cy, rx, ry, n=8, a0=22.5):
    return [(cx + rx * math.cos(math.radians(a0 + 360 * i / n)), cy + ry * math.sin(math.radians(a0 + 360 * i / n)))
            for i in range(n)]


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


def rim(r, P, rad):
    """Edge-on slab behind the card (hidden at rest) that shows while the card turns over through edge-on."""
    r.part("rim", [0, 0], parent="body", z=-1)
    r.rrect(-6, -P["H"], 12, P["H"], rad, "$card.shade")


def panel_box(P):
    """The white info panel: under the blue header band, inside the blue frame."""
    W, H, B, T = P["W"], P["H"], P["B"], P["T"]
    return -W / 2 + B, -H + T, W - 2 * B, H - T - B


def photo_box(P):
    x, y, w, h = panel_box(P)
    ph = h - 16
    return x + 8, y + 8, ph * 0.82, ph


def rounded_face(d, P, back=False):
    W, H = P["W"], P["H"]
    px, py, pw, ph = panel_box(P)
    if back:
        d.rrect(px, -H + 14, pw, H - 14 - P["B"], 10, "$panel", stroke="none")
        bx = px + 12
        for k, w in enumerate((6, 4.5, 8, 4.5, 6, 9, 4.5, 6, 4.5, 8, 6, 4.5, 6)):
            d.rrect(bx, -H + 24, w, 34, 0, "$name", stroke="none")
            bx += w + 4.5
        for k, ln in enumerate((0.78, 0.55)):
            d.capsule([px + 14, -40 + k * 14], [px + 14 + (pw - 28) * ln, -40 + k * 14], 4, 4, "$text",
                      stroke="none")
        return
    d.rrect(px, py, pw, ph, 12, "$panel", stroke="none")
    d.capsule([-14, -H + 15], [14, -H + 15], 5, 5, "$hole", stroke="none")
    fx, fy, fw, fh = photo_box(P)
    d.rrect(fx, fy, fw, fh, 6, "$photo", stroke="none")
    cx = fx + fw / 2
    rx, ry = fw * 0.36, fh * 0.3
    d.poly([(cx + rx * math.cos(math.radians(a)), fy + fh - 0.5 - ry * math.sin(math.radians(a)))
            for a in range(0, 181, 10)], "$card", stroke="none")
    d.circle(cx, fy + fh * 0.44, fh * 0.21, "$skin", stroke="none")
    d.ellipse(cx, fy + fh * 0.3, fh * 0.22, fh * 0.12, "$hair", stroke="none")
    tx = fx + fw + 12
    te = px + pw - 12
    d.capsule([tx + 4, fy + 9], [te - 6, fy + 9], 6, 6, "$name", stroke="none")
    for k, ln in enumerate((1.0, 0.72, 0.86)):
        y = fy + 27 + k * 13
        d.capsule([tx + 4, y], [tx + 4 + (te - tx - 10) * ln, y], 4, 4, "$text", stroke="none")


def draw_rounded(r, J, P):
    part(r, J, "body").rrect(-P["W"] / 2, -P["H"], P["W"], P["H"], P["R"], "$card")
    rim(r, P, 6)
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
    _lit, dark = chord_split(face, (W * 0.06, 1), (W / 2 + 1, -H * 0.66), least=6)
    if dark:
        d.poly(dark, "$card.shade", stroke="none")
    px, py, pw, ph = panel_box(P)
    if back:
        py, ph = -H + 12, H - 12 - P["B"]
    pan = rrect_pts(px, py, pw, ph, 3, 2)
    d.poly(pan, "$panel", stroke="none")
    _lit, pd = chord_split(pan, (px + pw * 0.5, py + ph + 1), (px + pw + 1, py + ph * 0.25), least=6)
    if pd:
        d.poly(pd, "$panel.shade", stroke="none")
    if back:
        bx = px + 12
        for w in (6, 4, 8, 4, 6, 9, 4, 6, 4, 8, 6, 4, 6, 4):
            d.rrect(bx, -H + 22, w, 34, 0, "$name", stroke="none")
            bx += w + 4.5
        for k, ln in enumerate((0.78, 0.55)):
            d.rrect(px + 12, -44 + k * 13, (pw - 24) * ln, 7, 1, "$text", stroke="none")
        return
    d.rrect(-15, -H + 10, 30, 8, 1.2, "$hole", stroke="none")
    fx, fy, fw, fh = photo_box(P)
    d.rrect(fx, fy, fw, fh, 2, "$photo", stroke="none")
    cx = fx + fw / 2
    d.poly([(fx + 4, fy + fh), (fx + 6, fy + fh - 12), (cx - 6, fy + fh - 19), (cx + 6, fy + fh - 19),
            (fx + fw - 6, fy + fh - 12), (fx + fw - 4, fy + fh)], "$card", stroke="none")
    hr = fh * 0.2
    hy = fy + fh * 0.44
    d.poly(facets(cx, hy, hr, hr * 1.08, 8), "$skin", stroke="none")
    d.poly([(cx - hr * 1.05, hy - hr * 0.15), (cx - hr * 0.8, hy - hr * 1.0), (cx, hy - hr * 1.3),
            (cx + hr * 0.8, hy - hr * 1.0), (cx + hr * 1.05, hy - hr * 0.15), (cx + hr * 0.4, hy - hr * 0.6),
            (cx - hr * 0.4, hy - hr * 0.6)], "$hair", stroke="none")
    tx = fx + fw + 11
    te = px + pw - 10
    d.rrect(tx, fy + 3, te - tx, 11, 1.5, "$name", stroke="none")
    for k, ln in enumerate((1.0, 0.7, 0.85)):
        d.rrect(tx, fy + 22 + k * 13, (te - tx) * ln, 7, 1, "$text", stroke="none")


def draw_simple(r, J, P):
    part(r, J, "body").rrect(-P["W"] / 2, -P["H"], P["W"], P["H"], P["R"], "$card")
    rim(r, P, 2)
    part(r, J, "face")
    r.draw()
    simple_face(r, P)
    r.draw("back")
    simple_face(Mirror(r), P, back=True)
    r.draw()


def professional_face(d, P, back=False):
    W, H, R = P["W"], P["H"], P["R"]
    L, Rt = -W / 2, W / 2
    edge = rrect_pts(L + 1, -H + 1, W - 2, H - 2, R - 1, 3)
    inner = rrect_pts(L + 1, -H + 1, W - 4.5, H - 4.5, R - 1, 3)
    d.poly([(Rt - 1, -H + R + 2)] + edge[:4] + [(L + R, -1), (L + R, -3.5)] + inner[:4][::-1]
           + [(Rt - 3.5, -H + R + 2)], "$card.shade", stroke="none")
    px, py, pw, ph = panel_box(P)
    if back:
        py, ph = -H + 10, H - 10 - P["B"]
        d.rrect(px, py, pw, ph, 3, "$panel")
        d.rrect(px + 3, py + ph - 5, pw - 6, 3.5, 1, "$panel.shade", stroke="none")
        bx = px + 12
        for w in (3, 2, 4, 2, 3, 5, 2, 3, 2, 4, 3, 2, 5, 2, 3, 2, 4, 3, 2):
            d.rrect(bx, -H + 20, w, 30, 0, "$name", stroke="none")
            bx += w + 3
        for k, ln in enumerate((0.8, 0.62, 0.7)):
            d.rrect(px + 12, -48 + k * 10, (pw - 30) * ln, 4, 1, "$text", stroke="none")
        return
    d.ellipse(L + W * 0.22, -H + 8, 20, 2.6, "#ffffff", rotate=-4, stroke="none")
    d.rrect(-14, -H + 9, 28, 6.5, 3.2, "$hole", stroke="none")
    d.rrect(Rt - 40, -H + 9, 26, 3.5, 1, "$panel", stroke="none")
    d.rrect(Rt - 40, -H + 15, 18, 3, 1, "$panel", stroke="none")
    d.rrect(px, py, pw, ph, 3, "$panel")
    d.rrect(px + 3, py + ph - 5, pw - 6, 3.5, 1, "$panel.shade", stroke="none")
    fx, fy, fw, fh = photo_box(P)
    d.rrect(fx, fy, fw, fh, 2, "$photo")
    cx = fx + fw / 2
    sh = [(fx + 2, fy + fh - 1), (fx + 3, fy + fh - 9), (cx - 9, fy + fh - 17), (cx + 9, fy + fh - 17),
          (fx + fw - 3, fy + fh - 9), (fx + fw - 2, fy + fh - 1)]
    d.poly(sh, "$card")
    d.poly([(cx - 5, fy + fh - 17), (cx + 5, fy + fh - 17), (cx, fy + fh - 9)], "$panel")
    d.rrect(cx - 3.5, fy + fh * 0.52, 7, fh * 0.2, 1, "$skin", stroke="none")
    d.ellipse(cx, fy + fh * 0.4, fh * 0.15, fh * 0.19, "$skin")
    d.poly([(cx - fh * 0.16, fy + fh * 0.42), (cx - fh * 0.17, fy + fh * 0.27), (cx - fh * 0.08, fy + fh * 0.18),
            (cx + fh * 0.08, fy + fh * 0.18), (cx + fh * 0.17, fy + fh * 0.28), (cx + fh * 0.16, fy + fh * 0.36),
            (cx + fh * 0.05, fy + fh * 0.29), (cx - fh * 0.1, fy + fh * 0.31)], "$hair")
    tx = fx + fw + 9
    te = px + pw - 14
    d.rrect(tx, fy + 3, te - tx, 7, 1, "$name", stroke="none")
    for k, ln in enumerate((0.9, 0.62, 0.78, 0.5)):
        d.rrect(tx, fy + 17 + k * 10, (te - tx) * ln, 4, 1, "$text", stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body").rrect(-P["W"] / 2, -P["H"], P["W"], P["H"], P["R"], "$card")
    rim(r, P, 2)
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
    r = Rig("Identification card", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("front", {"body": {"scale_x": 1}, "face": {"swap": "plain", "scale_x": 1}})
    r.state("back", {"body": {"scale_x": -1}, "face": {"swap": "back", "scale_x": -1}})
    r.variant("colour", "green", colours=GREEN[style])
    r.variant("colour", "red", colours=RED[style])
    r.wear("hand_r", "centre", fit="held", spot=J["grip"])
    look = {"rounded": "soft toy hull, blob portrait, pill lines", "simple": "crisp cut card, faceted portrait, "
            "chord shades", "professional": "real card ratio, thin colour edges, shade strip, gloss streak"}[style]
    r.data["description"] = (f"{style.capitalize()} blue identification card standing on its long edge ({look}): "
                             "blue header band with a lanyard slot, white info panel, photo box with a "
                             "head-and-shoulders portrait, name and detail lines; states front / back (turns over: "
                             "barcode and lines); colour variants green and red. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "identification_card"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"identification_card-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
