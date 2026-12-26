#!/usr/bin/env python3
""""video camera" (a camcorder) in every style (rounded, simple, professional) from one shared structure (the
asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the housing with the hand strap) + handle (the top carry handle, behind the
  housing) + viewfinder (the eyepiece at the back) + lens (the barrel and hood, lens to the right) + tally (the
  record light on the housing's front top) + glow (the tally's glow, shown while recording), the same in every
  style;
- ``PROPS``: proportions per style (housing box, corner radius, lens barrel / hood, handle, eyepiece);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded one soft toy hull per solid, simple
  straight-sided blocks with a chord shade, professional real-ratio contours with a gloss streak);
- ``build(style)``: skeleton + drawing + metadata + the side view + states (off, rec = the red light on + glow).

    python scripts/dev/assets/items/video_camera.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/video_camera.py --style simple --save

Drawn side (catalogue): lens to the right, the hand-strap side to the viewer. Rig coords: y down, ground at y 0,
x 0 under the housing; light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, fillet, shade_split, soft  # noqa: E402

META = dict(id="video_camera", name="video camera", emoji="1F4F9", group="objects", subgroup="light & video",
            tags=["video camera", "camcorder", "camera", "video", "film", "record", "recording", "movie"],
            kind="object", template="object_rigid", drawn="side", main="body", tier=1,
            aliases=["camcorder", "video recorder", "handycam"])
PX_PER_CM = 8.0

SKELETON = {"body": (None, 0, "body"), "handle": ("body", -2, None), "viewfinder": ("body", -1, None),
            "lens": ("body", 2, None), "tally": ("body", 3, None)}

PROPS = {
    "rounded": {"x0": -94, "x1": 34, "top": -82, "rad": 24, "ly": -42, "lr": 28, "hood": 6, "hl": 24, "lx": 96,
                "hx0": -76, "hx1": 16, "hh": 40, "ht": 13, "vf": (-114, -76, -84, -46), "tr": 6.5},
    "simple": {"x0": -94, "x1": 36, "top": -80, "rad": 9, "ly": -42, "lr": 26, "hood": 6, "hl": 22, "lx": 98,
               "hx0": -74, "hx1": 18, "hh": 34, "ht": 11, "vf": (-112, -74, -84, -48), "tr": 5.5},
    "professional": {"x0": -92, "x1": 36, "top": -76, "rad": 7, "ly": -40, "lr": 23, "hood": 6, "hl": 20,
                     "lx": 100, "hx0": -72, "hx1": 22, "hh": 28, "ht": 8, "vf": (-110, -70, -82, -50),
                     "tr": 4.0},
}


def joints(P):
    return {"body": (0.0, P["top"] / 2),
            "handle": ((P["hx0"] + P["hx1"]) / 2, P["top"]),
            "viewfinder": (P["vf"][2], (P["vf"][1] + P["vf"][3]) / 2),
            "lens": (P["x1"] - 6, P["ly"]),
            "tally": (P["x1"] - 22, P["top"] + 15)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def handle_pts(P, inset=0.0):
    """The carry handle: outer box from the housing top up hh, with its see-through hole (inset = the grip)."""
    top = P["top"]
    outer = box(P["hx0"], top - P["hh"], P["hx1"], top + 10)
    hole = box(P["hx0"] + P["ht"] * 1.3, top - P["hh"] + P["ht"], P["hx1"] - P["ht"] * 1.3, top + 2)
    return outer, hole


def lens_outline(P):
    """Barrel (from inside the housing to the hood) + the flared hood at the front."""
    ly, lr, hood, hl, lx = P["ly"], P["lr"], P["hood"], P["hl"], P["lx"]
    xb, xh = P["x1"] - 10, lx - hl
    return [[xb, ly - lr], [xh, ly - lr], [lx, ly - lr - hood], [lx, ly + lr + hood], [xh, ly + lr],
            [xb, ly + lr]]


def draw_rounded(r, J, P):
    x0, x1, top, rad = P["x0"], P["x1"], P["top"], P["rad"]
    part(r, J, "body")
    r.poly(soft(box(x0, top, x1, 0), rad, 32), "$body", smooth=True)
    r.poly(soft(box(x0 + 32, -52, x1 - 10, -26), 12, 24), "$strap", smooth=True, stroke="none")
    r.poly(soft(box(x0 + 10, top + 12, x0 + 26, -14), 7, 18), "$panel", smooth=True, stroke="none")
    r.circle(x0 + 18, -26, 4.5, "$body.shade", stroke="none")
    part(r, J, "handle")
    outer, hole = handle_pts(P)
    r.poly(soft(outer, 14, 32), "$body", smooth=True, holes=[soft(hole, 7, 20)])
    r.poly(soft(box(P["hx1"] - 8, top - P["hh"] + 3, P["hx1"] + 12, top - P["hh"] + P["ht"] - 2), 5, 16),
           "$body", smooth=True)
    part(r, J, "viewfinder")
    vx0, vy0, vx1, vy1 = P["vf"]
    r.poly(soft(box(vx0, vy0, vx1, vy1), 10, 22), "$rubber", smooth=True)
    part(r, J, "lens")
    pts = lens_outline(P)
    r.poly(soft(pts, [0, 6, 6, 6, 6, 0], 32), "$lens", smooth=True)
    r.poly(soft(box(P["x1"] + 2, P["ly"] - P["lr"] + 1, P["x1"] + 12, P["ly"] + P["lr"] - 1), 4, 16), "$ring",
           smooth=True, stroke="none")
    r.ellipse(P["lx"] - 7, P["ly"], 5.0, P["lr"] + P["hood"] - 9, "$glass", stroke="none")
    part(r, J, "tally")
    r.circle(J["tally"][0], J["tally"][1], P["tr"], "$tally_off", stroke="none")
    r.draw("rec")
    r.circle(J["tally"][0], J["tally"][1], P["tr"], "$tally", stroke="none")
    r.draw()


def draw_simple(r, J, P):
    x0, x1, top, rad = P["x0"], P["x1"], P["top"], P["rad"]
    part(r, J, "body")
    hull = fillet(box(x0, top, x1, 0), rad, 3)
    r.poly(hull, "$body")
    _, dark = shade_split(hull, (x0 + 30, 0), (x1, top + 40), least=6)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.poly(fillet(box(x0 + 32, -50, x1 - 10, -27), 4, 2), "$strap", stroke="none")
    r.poly(fillet(box(x0 + 10, top + 12, x0 + 24, -14), 3, 2), "$panel", stroke="none")
    r.poly(fillet(box(x0 + 12, -31, x0 + 22, -21), 2, 2), "$body.shade", stroke="none")
    part(r, J, "handle")
    outer, hole = handle_pts(P)
    r.poly(fillet(outer, 6, 3), "$body", holes=[fillet(hole, 3, 2)])
    r.poly(fillet(box(P["hx1"] - 8, top - P["hh"] + 2, P["hx1"] + 12, top - P["hh"] + P["ht"] - 1), 3, 2),
           "$body")
    part(r, J, "viewfinder")
    vx0, vy0, vx1, vy1 = P["vf"]
    r.poly(fillet(box(vx0, vy0, vx1, vy1), 4, 2), "$rubber")
    part(r, J, "lens")
    pts = lens_outline(P)
    pts = fillet(pts, [0, 2, 3, 3, 2, 0], 2)
    r.poly(pts, "$lens")
    _, dark = shade_split(pts, (P["x1"], P["ly"] + P["lr"] * 0.3), (P["lx"], P["ly"] - P["lr"] * 0.1), least=5)
    if dark:
        r.poly(dark, "$lens.shade", stroke="none")
    r.poly(box(P["x1"] + 2, P["ly"] - P["lr"] + 2, P["x1"] + 11, P["ly"] + P["lr"] - 2), "$ring", stroke="none")
    gx = P["lx"] - 4
    gy0, gy1 = P["ly"] - P["lr"] - P["hood"] + 6, P["ly"] + P["lr"] + P["hood"] - 6
    r.poly([[gx - 6, gy0 + 3], [gx, gy0], [gx, gy1], [gx - 6, gy1 - 3]], "$glass", stroke="none")
    part(r, J, "tally")
    tx, ty, s = J["tally"][0], J["tally"][1], P["tr"]
    r.poly(box(tx - s, ty - s, tx + s, ty + s), "$tally_off", stroke="none")
    r.draw("rec")
    r.poly(box(tx - s, ty - s, tx + s, ty + s), "$tally", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    x0, x1, top, rad = P["x0"], P["x1"], P["top"], P["rad"]
    part(r, J, "body")
    hull = fillet(box(x0, top, x1, 0), rad, 4)
    r.poly(hull, "$body")
    r.poly(fillet(box(x0 + 1, -14, x1 - 1, -1), [0, 0, 5, 5], 3), "$body.shade", stroke="none")
    r.poly(fillet(box(x0 + 5, top + 3, x0 + 58, top + 8), 2, 2), "$body.light", stroke="none")
    r.poly(fillet(box(x0 + 34, -46, x1 - 10, -24), 6, 3), "$strap")
    r.poly(fillet(box(x0 + 8, top + 12, x0 + 26, -18), 3, 3), "$panel")
    r.poly(box(x0 + 11, top + 16, x0 + 23, top + 19), "$panel.shade", stroke="none")
    r.poly(box(x0 + 11, top + 23, x0 + 23, top + 26), "$panel.shade", stroke="none")
    r.circle(x0 + 17, -28, 4.2, "$tally")
    part(r, J, "handle")
    outer, hole = handle_pts(P)
    r.poly(fillet(outer, 5, 3), "$body", holes=[fillet(hole, 3, 2)])
    r.poly(fillet(box(P["hx0"] + 3, top - P["hh"] + 1.5, P["hx1"] - 24, top - P["hh"] + 5), 1.5, 2),
           "$body.light", stroke="none")
    r.poly(fillet(box(P["hx1"] - 6, top - P["hh"] + 1, P["hx1"] + 14, top - P["hh"] + P["ht"] - 1), 3, 3),
           "$rubber")
    r.poly(fillet(box(P["hx0"] + 20, top - P["hh"] - 3, P["hx0"] + 34, top - P["hh"] + 1), 2, 2),
           "$panel")
    part(r, J, "viewfinder")
    vx0, vy0, vx1, vy1 = P["vf"]
    r.poly(fillet(box(vx0 + 8, vy0, vx1, vy1), 3, 3), "$body")
    r.poly(fillet(box(vx0, vy0 - 2, vx0 + 10, vy1 + 2), 4, 3), "$rubber")
    part(r, J, "lens")
    pts = lens_outline(P)
    ly, lr, hood, lx = P["ly"], P["lr"], P["hood"], P["lx"]
    xh = lx - P["hl"]
    r.poly(fillet(pts, [0, 2, 2, 2, 2, 0], 3), "$lens")
    r.poly(box(P["x1"] + 3, ly - lr + 0.5, P["x1"] + 13, ly + lr - 0.5), "$ring")
    for k in range(4):
        xr = P["x1"] + 20 + k * 6
        r.poly(box(xr, ly - lr + 2, xr + 3, ly + lr - 2), "$lens.shade", stroke="none")
    r.poly([[P["x1"] + 14, ly + lr * 0.55], [xh, ly + lr * 0.55], [xh, ly + lr - 0.5],
            [P["x1"] + 14, ly + lr - 0.5]], "$lens.shade", stroke="none")
    r.poly(fillet(box(P["x1"] + 16, ly - lr + 3, xh - 2, ly - lr + 6.5), 1.5, 2), "$lens.light", stroke="none")
    gy0, gy1 = ly - lr - hood + 3, ly + lr + hood - 3
    r.poly(fillet([[lx - 6, gy0 + 2], [lx - 1, gy0], [lx - 1, gy1], [lx - 6, gy1 - 2]], 1.5, 2), "$glass")
    r.poly([[lx - 5.2, gy0 + 5], [lx - 2.2, gy0 + 4], [lx - 2.2, gy0 + 16], [lx - 5.2, gy0 + 17]], "#ffffff",
           stroke="none")
    part(r, J, "tally")
    tx, ty = J["tally"]
    r.circle(tx, ty, P["tr"], "$tally_off")
    r.draw("rec")
    r.circle(tx, ty, P["tr"], "$tally")
    r.ellipse(tx - 1.2, ty - 1.4, 1.6, 1.0, "#ffffff", stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"body": "#7a8494", "strap": "#454b56", "panel": "#b8c4d2", "rubber": "#5d636e", "lens": "#555a63",
                "ring": "#b8c4d2", "glass": "#5aa8ff", "tally": "#ff4a3a", "tally_off": "#8a2f2a",
                "line": "#22262d"},
    "simple": {"body": "#7a8494", "strap": "#4a505b", "panel": "#b8c4d2", "rubber": "#5d636e", "lens": "#575c66",
               "ring": "#b8c4d2", "glass": "#3d8bff", "tally": "#ff4a3a", "tally_off": "#8a2f2a",
               "line": "#3a414c"},
    "professional": {"body": "#6e7581", "strap": "#555a63", "panel": "#c4cad1", "rubber": "#555a63",
                     "lens": "#555a63", "ring": "#c4cad1", "glass": "#3a7cc4", "tally": "#e0453a",
                     "tally_off": "#7a2e2a", "line": "#262b33"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {"rounded": "#ff6a5a", "simple": "#ff6050", "professional": "#ee5a4c"}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky toy camcorder of soft blobs", "simple": "crisp cut-card blocks with a chord shade",
        "professional": "clean clipart at a real camcorder's ratio with a focus ring and gloss"}


def build(style: str) -> Rig:
    """One style of the camcorder: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Video camera", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, _ = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": round(-y0 / PX_PER_CM, 1), "w": round((x1 - x0) / PX_PER_CM, 1)}, **META)
    r.view("side", {})
    r.state("off", {"tally": {"swap": "plain"}})
    r.state("rec", {"tally": {"swap": "rec"}})
    r.glow(J["tally"], max(9.0, P["tr"] * 1.8), GLOW[style], states=("rec",), rays=8, parent="body", z=4)
    r.data["description"] = (f"{style.capitalize()} grey video camera (camcorder), side view, lens to the right, "
                             "top carry handle, eyepiece at the back, dark hand strap; states off and rec (the red "
                             f"record light lit with a glow); {LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "video_camera"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"video_camera-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
