#!/usr/bin/env python3
"""Camera in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the camera box with its prism hump, on y 0) + lens (barrel and glass) + flash (the
  flash window: plain / lit drawings) + button (shutter button on the top plate: plain / pressed), the same in
  every style;
- ``PROPS``: proportions per style (box size, hump, lens radius);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded one soft hull, simple cut-card blocks with a
  faceted barrel and chord shades, professional real-ratio body with a grip, inner colour edges and a lens gloss);
- ``build(style)``: skeleton + drawing + metadata + states ready / flash (+ the flash glow).

    python scripts/dev/assets/items/camera.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/camera.py --style simple --save

Drawn side = the lens face (the face a camera is known by). Rig coords: y down, ground at y 0, x 0 under the
centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, ellipse_points, fillet, shade_split, soft  # noqa: E402

META = dict(id="camera", name="camera", emoji="1F4F7", group="objects", subgroup="light & video",
            tags=["camera", "photo", "photograph", "picture", "snapshot", "flash", "dslr"], kind="object",
            template="object_rigid", size_cm={"h": 10, "w": 14}, drawn="side", main="body", tier=1,
            aliases=["photo camera", "digital camera"])

SKELETON = {"body": (None, 0, "body"), "button": ("body", -1, None), "flash": ("body", 2, None),
            "lens": ("body", 3, None)}

PROPS = {
    "rounded": {"W": 82, "H": 100, "hw": 26, "hb": 38, "hh": 20, "L": 42, "ly": 52, "band": (82, 18)},
    "simple": {"W": 84, "H": 96, "hw": 24, "hb": 36, "hh": 20, "L": 39, "ly": 50, "band": (78, 16)},
    "professional": {"W": 86, "H": 90, "hw": 22, "hb": 34, "hh": 24, "L": 37, "ly": 47, "band": (66, 12)},
}


def joints(P):
    W, H = P["W"], P["H"]
    return {"body": (0, 0), "lens": (0, -P["ly"]), "flash": (-W * 0.68, -H * 0.83),
            "button": (W * 0.62, -H)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def hull_pts(P):
    """Box + prism hump corners (clockwise from the lower left)."""
    W, H, hw, hb, hh = P["W"], P["H"], P["hw"], P["hb"], P["hh"]
    return [(-W, 0), (-W, -H), (-hb, -H), (-hw, -H - hh), (hw, -H - hh), (hb, -H), (W, -H), (W, 0)]


def draw_rounded(r, J, P):
    W, H, L = P["W"], P["H"], P["L"]
    lx, ly = J["lens"]
    fx, fy = J["flash"]
    bx, by = J["button"]
    part(r, J, "body")
    r.poly(soft(hull_pts(P), [20, 20, 6, 9, 9, 6, 20, 20], 44), "$body", smooth=True)
    bt, bb = P["band"]
    r.rrect(-W + 7, -bt, (W - 7) * 2, bt - bb, 12, "$band", stroke="none")
    r.rrect(-14, -H - P["hh"] + 7, 28, 10, 5, "$band", stroke="none")
    part(r, J, "button")
    r.rrect(bx - 13, by - 11, 26, 18, 8, "$button")
    r.draw("pressed")
    r.rrect(bx - 13, by - 5, 26, 12, 6, "$button")
    r.draw()
    part(r, J, "flash")
    r.rrect(fx - 15, fy - 9, 30, 18, 7, "$flash", stroke="none")
    r.draw("lit")
    r.rrect(fx - 15, fy - 9, 30, 18, 7, "$flash_lit", stroke="none")
    r.draw()
    part(r, J, "lens")
    r.circle(lx, ly, L, "$lens")
    r.circle(lx, ly, L * 0.74, "$lens.shade", stroke="none")
    r.circle(lx, ly, L * 0.52, "$glass", stroke="none")
    r.poly(crescent(lx, ly, L * 0.48, L * 0.48, -30, 140, L * 0.2), "$glass.shade", smooth=True, stroke="none")


def facets(cx, cy, rad, n, start=0.0):
    return [(round(cx + rad * math.cos(math.radians(start + 360 * k / n)), 2),
             round(cy + rad * math.sin(math.radians(start + 360 * k / n)), 2)) for k in range(n)]


def draw_simple(r, J, P):
    W, H, L = P["W"], P["H"], P["L"]
    lx, ly = J["lens"]
    fx, fy = J["flash"]
    bx, by = J["button"]
    part(r, J, "body")
    hull = fillet(hull_pts(P), [6, 6, 3, 3, 3, 3, 6, 6], 4)
    r.poly(hull, "$body")
    lit, dark = shade_split(hull, (W * 0.05, 8), (W + 10, -H * 0.62), least=6)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    bt, bb = P["band"]
    r.rect(-W + 5, -bt, (W - 5) * 2, bt - bb, "$band", r=3, stroke="none")
    r.rect(-13, -H - P["hh"] + 6, 26, 9, "$band", r=1, stroke="none")
    part(r, J, "button")
    r.rect(bx - 12, by - 10, 24, 16, "$button", r=2)
    r.draw("pressed")
    r.rect(bx - 12, by - 4, 24, 10, "$button", r=1.5)
    r.draw()
    part(r, J, "flash")
    r.rect(fx - 15, fy - 8, 30, 16, "$flash", r=2, stroke="none")
    r.draw("lit")
    r.rect(fx - 15, fy - 8, 30, 16, "$flash_lit", r=2, stroke="none")
    r.draw()
    part(r, J, "lens")
    barrel = facets(lx, ly, L, 12, 15)
    r.poly(barrel, "$lens")
    ring = facets(lx, ly, L * 0.74, 12, 15)
    r.poly(ring, "$lens.shade", stroke="none")
    glass = facets(lx, ly, L * 0.52, 10, 0)
    lit, dark = shade_split(glass, (lx - L * 0.4, ly + L * 0.45), (lx + L * 0.45, ly - L * 0.3), least=5)
    r.poly(glass, "$glass", stroke="none")
    if dark:
        r.poly(dark, "$glass.shade", stroke="none")


def draw_professional(r, J, P):
    W, H, L = P["W"], P["H"], P["L"]
    lx, ly = J["lens"]
    fx, fy = J["flash"]
    bx, by = J["button"]
    part(r, J, "body")
    hull = fillet(hull_pts(P), [7, 7, 3, 4, 4, 3, 7, 7], 5)
    r.poly(hull, "$body")
    r.poly([(W - 9, -H + 8), (W - 2, -H + 10), (W - 2, -6), (W - 8, -2), (-W + 8, -2), (-W + 6, -8),
            (W - 9, -8)], "$body.shade", stroke="none")
    bt, bb = P["band"]
    r.rect(-W + 1.5, -bt, (W - 1.5) * 2, bt - bb, "$band", r=2)
    r.rect(-W + 1.5, -bt - 4, 24, bt - bb + 8, "$band", r=4)
    r.rect(-12, -H - P["hh"] + 6, 24, 9, "$band", r=1.5)
    r.ellipse(-P["hw"] + 3, -H - P["hh"] + 7, 2.2, 6, "$body.light", rotate=30, stroke="none")
    part(r, J, "button")
    r.rect(bx - 10, by - 8, 20, 12, "$button", r=2.5)
    r.rect(bx - 6, by - 7, 6, 2.5, "$button.light", r=1, stroke="none")
    r.draw("pressed")
    r.rect(bx - 10, by - 3, 20, 7, "$button", r=2)
    r.draw()
    part(r, J, "flash")
    r.rect(fx - 13, fy - 7, 26, 14, "$flash", r=1.5)
    r.rect(fx - 13, fy + 2, 26, 5, "$flash.shade", r=1.5, stroke="none")
    r.draw("lit")
    r.rect(fx - 13, fy - 7, 26, 14, "$flash_lit", r=1.5)
    r.draw()
    part(r, J, "lens")
    r.circle(lx, ly, L, "$mount")
    r.circle(lx, ly, L * 0.86, "$lens")
    r.poly(crescent(lx, ly, L * 0.84, L * 0.84, -40, 140, L * 0.14), "$lens.shade", smooth=True, stroke="none")
    r.circle(lx, ly, L * 0.66, "$ring", stroke="none")
    r.circle(lx, ly, L * 0.52, "$glass")
    r.poly(crescent(lx, ly, L * 0.5, L * 0.5, -20, 150, L * 0.18), "$glass.shade", smooth=True, stroke="none")
    r.ellipse(lx - L * 0.22, ly - L * 0.24, L * 0.07, L * 0.18, "#ffffff", rotate=45, stroke="none")


COLOURS = {
    "rounded": {"body": "#9aa3ad", "band": "#4a4f5a", "lens": "#5d636e", "glass": "#3d8bff", "flash": "#dfe7f0",
                "flash_lit": "#ffffff", "button": "#e8443a", "line": "#2b3038"},
    "simple": {"body": "#9aa3ad", "band": "#4a4f5a", "lens": "#5d636e", "glass": "#3d8bff", "flash": "#dfe7f0",
               "flash_lit": "#ffffff", "button": "#e8443a", "line": "#474d57"},
    "professional": {"body": "#c4cad1", "band": "#5a5f68", "mount": "#9b9ea3", "lens": "#5a5f68", "ring": "#3f444c",
                     "glass": "#2c4c7c", "flash": "#eef1f4", "flash_lit": "#ffffff", "button": "#c94a3f",
                     "line": "#3e434a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {"rounded": "#fffbe6", "simple": "#fff8dc", "professional": "#fffbe6"}
GLOW_RAYS = {"rounded": 8, "simple": 8, "professional": 12}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SHAPE = {"rounded": "soft chunky", "simple": "cut-card", "professional": "real-ratio"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Camera", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("ready", {"flash": {"swap": "plain"}, "button": {"swap": "plain"}})
    r.state("flash", {"flash": {"swap": "lit"}, "button": {"swap": "pressed"}})
    r.glow(J["flash"], 22, GLOW[style], states=("flash",), rays=GLOW_RAYS[style], parent="body", z=1)
    r.data["description"] = (f"{style.capitalize()} camera, lens face: a {SHAPE[style]} grey camera body with a "
                             "prism hump, dark leatherette band, big black lens with blue glass, white flash "
                             "window and red shutter button; states ready / flash (button pressed, flash lit "
                             "with a glow).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "camera"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"camera-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
