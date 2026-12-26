#!/usr/bin/env python3
"""Backpack in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the pack, pivot at its middle) + straps (the shoulder straps peeking out at both sides,
  behind the pack) + handle (the grab loop on top, behind the pack: another material that sticks out of the
  silhouette) + pocket (the front pocket with its zip) + prop (std prop: the zip pull tab hanging from the pocket
  zip; pivot at its ring, the default sway swings it) + wear (drawing-less: the wear point, see below);
- ``PROPS``: proportions per style (pack width, height, pocket, straps, handle);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata. Default motion: sway (items table: the pull tab swings).

    python scripts/dev/assets/items/backpack.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/backpack.py --style simple --save

Drawn face-on (the face it is known by: the front pocket), in the catalogue's ``side`` view slot.
Wearable: part ``wear`` (drawing-less) sits on the back panel between the strap tops; a scene attaches the pack to
the person rig's ``spine`` part (point centre), placed behind the person (lower z), so it hangs on the back.
Styles differ by shape language: rounded = one soft dome hull, a pill pocket, round strap lobes and a pill handle,
one lower-right shade band, no gloss; simple = a faceted cut-card pack with a squared pocket, tapered-quad straps
and a squared handle, one straight-chord shade; professional = a real-ratio pack with a zipped dome, an edged pocket,
side straps with buckles, a hard shade + one gloss streak.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, shade_split, soft, thick  # noqa: E402

META = dict(id="backpack", name="backpack", emoji="1F392", group="objects", subgroup="clothing",
            tags=["backpack", "bag", "rucksack", "school bag", "school", "pack", "wearable"], kind="object",
            template="object_rigid", drawn="side", main="pack", tier=1, aliases=["rucksack", "school backpack"])

SKELETON = {"body": (None, 0, "body"), "wear": ("body", -3, None), "handle": ("body", -2, None),
            "straps": ("body", -1, None), "pocket": ("body", 1, None), "prop": ("pocket", 2, "prop")}

PROPS = {
    "rounded": {"W": 56, "H": 146, "py": 70, "pw": 42, "sx": 9, "hw": 22, "hh": 30, "ht": 10,
                "size": {"h": 45, "w": 33}},
    "simple": {"W": 54, "H": 148, "py": 68, "pw": 40, "sx": 8, "hw": 17, "hh": 22, "ht": 8,
               "size": {"h": 45, "w": 32}},
    "professional": {"W": 50, "H": 156, "py": 66, "pw": 36, "sx": 6, "hw": 14, "hh": 18, "ht": 6,
                     "size": {"h": 46, "w": 30}},
}


def joints(P):
    H, py = P["H"], P["py"]
    return {"body": (0, -H / 2), "wear": (0, -H * 0.66), "handle": (0, -H), "straps": (0, -H * 0.6),
            "pocket": (0, -py / 2), "prop": (P["pw"] * 0.55, -py + 4)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(right):
    """Right-side outline (top to bottom) -> the closed shape (right down, left back up)."""
    return list(right) + [(-x, y) for x, y in reversed(right) if abs(x) > 0.01]


def handle_path(P):
    """The grab loop's centre line: two legs into the pack and a round arch over the top."""
    hw, H, hh = P["hw"], P["H"], P["hh"]
    top = -H - hh + hw
    arch = [(-hw * math.cos(math.radians(a)), top - hw * math.sin(math.radians(a))) for a in range(0, 181, 15)]
    return [(-hw, -H + 12)] + arch + [(hw, -H + 12)]


def draw_rounded(r, J, P):
    W, H, py, pw, sx = P["W"], P["H"], P["py"], P["pw"], P["sx"]
    part(r, J, "body")
    right = [(0, -H), (W * 0.62, -H + 6), (W * 0.92, -H + 34), (W, -H * 0.5), (W, -22), (W * 0.84, 0), (0, 0)]
    r.poly(soft(mirror(right), 14, 30), "$pack", smooth=True)
    r.poly(crescent(0, -H * 0.52, W - 7, H * 0.46, -45, 38, 15), "$pack.shade", smooth=True, stroke="none")
    r.poly(thick([(-W * 0.66, -H + 40), (-W * 0.36, -H + 18), (0, -H + 12), (W * 0.36, -H + 18),
                  (W * 0.66, -H + 40)], 4.2), "$line", smooth=True, stroke="none")
    part(r, J, "wear")
    part(r, J, "handle")
    r.poly(thick(handle_path(P), P["ht"]), "$strap", smooth=True)
    part(r, J, "straps")
    for s in (-1, 1):
        r.ellipse(s * (W - 4 + sx / 2), -H * 0.5, 9 + sx / 2, H * 0.36, "$strap")
    part(r, J, "pocket")
    r.rrect(-pw, -py, 2 * pw, py - 12, 16, "$pocket", stroke="none")
    r.rrect(-pw + 6, -py + 7, 2 * pw - 12, 4, 2, "$line", stroke="none")
    part(r, J, "prop")
    x, y = J["prop"]
    r.capsule((x, y), (x + 1, y + 20), 5.5, fill="$pull")


def draw_simple(r, J, P):
    W, H, py, pw, sx = P["W"], P["H"], P["py"], P["pw"], P["sx"]
    part(r, J, "body")
    right = [(0, -H), (W * 0.5, -H + 4), (W * 0.84, -H + 22), (W, -H + 52), (W, -8), (W * 0.94, 0), (0, 0)]
    pack = mirror(right)
    r.poly(pack, "$pack")
    _, dark = shade_split(pack, (W * 0.3, 6), (W * 0.72, -H - 6), least=6)
    if dark:
        r.poly(dark, "$pack.shade", stroke="none")
    r.poly(thick([(-W * 0.7, -H + 36), (-W * 0.42, -H + 15), (W * 0.42, -H + 15), (W * 0.7, -H + 36)], 4.6,
                 join="mitre", cap="butt"), "$line", stroke="none")
    part(r, J, "wear")
    part(r, J, "handle")
    r.poly(thick([(-P["hw"], -H + 10), (-P["hw"], -H - P["hh"]), (P["hw"], -H - P["hh"]), (P["hw"], -H + 10)],
                 P["ht"], join="mitre", cap="butt"), "$strap")
    part(r, J, "straps")
    for s in (-1, 1):
        r.poly([(s * (W - 6), -H + 44), (s * (W + sx), -H + 58), (s * (W + sx), -30), (s * (W - 6), -18)],
               "$strap")
    part(r, J, "pocket")
    pk = [(-pw, -py + 3), (-pw + 3, -py), (pw - 3, -py), (pw, -py + 3), (pw, -14), (pw - 3, -11), (-pw + 3, -11),
          (-pw, -14)]
    r.poly(pk, "$pocket", stroke="none")
    _, pd = shade_split(pk, (pw * 0.1, -8), (pw * 1.2, -py * 0.85), least=6)
    if pd:
        r.poly(pd, "$pocket.shade", stroke="none")
    r.rect(-pw + 6, -py + 6, 2 * pw - 12, 5, "$line", stroke="none")
    part(r, J, "prop")
    x, y = J["prop"]
    r.poly([(x - 4, y), (x + 4, y), (x + 5, y + 18), (x - 5, y + 18)], "$pull")


def draw_professional(r, J, P):
    W, H, py, pw, sx = P["W"], P["H"], P["py"], P["pw"], P["sx"]
    part(r, J, "body")
    right = [(0, -H), (W * 0.6, -H + 5), (W * 0.9, -H + 30), (W, -H * 0.55), (W, -10), (W * 0.9, 0), (0, 0)]
    pack = soft(mirror(right), 8, 64)
    r.poly(pack, "$pack")
    _, dark = shade_split(pack, (W * 0.5, 6), (W * 0.62, -H - 6), least=4)
    if dark:
        r.poly(dark, "$pack.shade", stroke="none")
    r.poly(thick([(-W * 0.72, -H + 36), (-W * 0.4, -H + 15), (0, -H + 10), (W * 0.4, -H + 15),
                  (W * 0.72, -H + 36)], 2.2), "$pack.shade", smooth=True, stroke="none")
    r.ellipse(-W * 0.6, -H * 0.66, 4, 17, "$pack.light", rotate=12, stroke="none")
    part(r, J, "wear")
    part(r, J, "handle")
    r.poly(thick(handle_path(P), P["ht"]), "$strap", smooth=True)
    part(r, J, "straps")
    for s in (-1, 1):
        cx, sw = s * (W + sx / 2 - 3), 8 + sx
        r.rrect(cx - sw / 2, -H * 0.8, sw, H * 0.7, 3, "$strap")
    part(r, J, "pocket")
    r.rrect(-pw, -py, 2 * pw, py - 10, 8, "$pocket")
    r.rect(-pw + 4, -py + 3, 2 * pw - 8, py - 16, "$pocket.shade", r=5, stroke="none")
    r.rect(-pw + 6, -py + 5, 2 * pw - 12, py - 20, "$pocket", r=4, stroke="none")
    r.rect(-pw + 6, -py + 6, 2 * pw - 12, 2.4, "$zip", stroke="none")
    for s in (-1, 1):
        r.rrect(s * (pw + 1) - 6 + (2 if s < 0 else -2), -py * 0.55, 12, 9, 2, "$pull")
    part(r, J, "prop")
    x, y = J["prop"]
    r.rrect(x - 3.5, y, 7, 17, 3, "$pull")


COLOURS = {
    "rounded": {"pack": "#e8443a", "pocket": "#c9322b", "strap": "#a82a22", "pull": "#b8c4d2", "line": "#5a1410"},
    "simple": {"pack": "#e8443a", "pocket": "#c93a30", "strap": "#ad3027", "pull": "#b8c4d2", "line": "#8e2a22"},
    "professional": {"pack": "#c94a3f", "pocket": "#b03e34", "strap": "#8c3229", "pull": "#c4cad1",
                     "zip": "#6e2a23", "line": "#50201a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft dome pack with a pill pocket, round strap lobes and a pill grab handle",
        "simple": "a faceted cut-card pack with a squared pocket, tapered straps and a squared handle",
        "professional": "a zipped dome pack with an edged front pocket, side straps with buckles and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Backpack", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    wx, wy = J["wear"]
    r.wear("spine", "back", fit=0.95, behind=True)
    r.data["description"] = (
        f"{style.capitalize()} red backpack seen face-on: {LOOK[style]}; the zip pull tab swings (sway). "
        f"" + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "backpack"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"backpack-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
