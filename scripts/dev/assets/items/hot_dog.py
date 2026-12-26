#!/usr/bin/env python3
"""Hot dog in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = the far bun half, its crest showing above the sausage), sausage (lying in the bun,
  poking out at both ends, a wavy sauce line along its top), bun_front (the near bun half); the same part ids,
  parents and z order in every style;
- ``PROPS``: proportions per style (bun half length, sausage half length and radius, layer heights);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the ketchup sauce variant (mustard is the default).

    python scripts/dev/assets/items/hot_dog.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/hot_dog.py --style simple --save

Styles differ by shape language: rounded = soft blobs (a pill sausage between two big soft bun slabs, a round
wavy sauce line), flat with the far bun half in the shade tone, no gloss; simple = cut card (chamfered block
bun halves, a faceted sausage, a zigzag sauce line), one straight-chord shade; professional = real ratios, thin
line, a pale crumb edge on the near half, shade bands underneath and white gloss streaks on bun and sausage.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, soft, thick  # noqa: E402

META = dict(id="hot_dog", name="hot dog", emoji="1F32D", group="food_drink", subgroup="food-prepared",
            tags=["hot dog", "hotdog", "sausage", "frankfurter", "bun", "mustard", "food", "fast food", "snack"],
            kind="food", template="object_rigid", drawn="side", main="bun", tier=1,
            aliases=["hotdog", "frankfurter"])

SKELETON = {"body": (None, 0), "sausage": ("body", 1), "bun_front": ("body", 2)}

PROPS = {
    "rounded": {"L": 104, "S": 114, "R": 23, "f": 58, "c": 66, "k": 104, "size": {"h": 6, "w": 17.5}},
    "simple": {"L": 112, "S": 124, "R": 21, "f": 56, "c": 64, "k": 100, "size": {"h": 6, "w": 17.5}},
    "professional": {"L": 116, "S": 130, "R": 19, "f": 56, "c": 66, "k": 98, "size": {"h": 6, "w": 17.5}},
}


def joints(P):
    return {"body": (0, -P["k"] / 2), "sausage": (0, -P["c"]), "bun_front": (0, -P["f"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def wave(x0, x1, y, amp, n, k=8):
    """Points of a wavy line from x0 to x1 (n full waves, k points per wave)."""
    m = n * k
    return [(x0 + (x1 - x0) * i / m, y + amp * math.sin(2 * math.pi * n * i / m)) for i in range(m + 1)]


def zigzag(x0, x1, y, amp, n):
    """A sharp zigzag from x0 to x1 (n teeth)."""
    return [(x0 + (x1 - x0) * i / (2 * n), y + (amp if i % 2 else -amp)) for i in range(2 * n + 1)]


def draw_rounded(r, J, P):
    L, S, R, f, c, k = P["L"], P["S"], P["R"], P["f"], P["c"], P["k"]
    part(r, J, "body")
    r.poly(soft([(-L + 4, -k), (L - 4, -k), (L - 4, -24), (-L + 4, -24)], 30), "$bun", smooth=True)
    r.poly(soft([(-L + 9, -k + 5), (L - 9, -k + 5), (L - 9, -30), (-L + 9, -30)], 25), "$bun.shade",
           smooth=True, stroke="none")
    part(r, J, "sausage")
    r.capsule((-S, -c), (S, -c), R, fill="$sausage")
    r.poly(thick(wave(-S + 4, S - 4, -c - R * 0.42, 4.2, 5), 8), "$sauce", stroke="none")
    part(r, J, "bun_front")
    r.poly(soft([(-L, -f), (L, -f), (L, 0), (-L, 0)], 27), "$bun", smooth=True)


def capsule_facets(cx0, cx1, cy, R, facets=3):
    """A capsule whose round ends are cut into flat facets."""
    pts = []
    for i in range(facets + 1):
        a = math.radians(-90 + 180 * i / facets)
        pts.append((cx1 + R * math.cos(a), cy + R * math.sin(a)))
    for i in range(facets + 1):
        a = math.radians(90 + 180 * i / facets)
        pts.append((cx0 + R * math.cos(a), cy + R * math.sin(a)))
    return pts


def draw_simple(r, J, P):
    L, S, R, f, c, k = P["L"], P["S"], P["R"], P["f"], P["c"], P["k"]
    part(r, J, "body")
    r.poly([(-L + 14, -k), (L - 14, -k), (L - 4, -k + 12), (L - 4, -28), (-L + 4, -28), (-L + 4, -k + 12)],
           "$bun")
    r.poly([(-L + 16, -k + 4), (L - 16, -k + 4), (L - 8, -k + 14), (L - 8, -32), (-L + 8, -32),
            (-L + 8, -k + 14)], "$bun.shade", stroke="none")
    part(r, J, "sausage")
    r.poly(capsule_facets(-S, S, -c, R), "$sausage")
    r.poly(thick(zigzag(-S + 6, S - 6, -c - R * 0.42, 4, 9), 6, join="mitre"), "$sauce", stroke="none")
    part(r, J, "bun_front")
    front = [(-L, -f), (L, -f), (L, -14), (L - 14, 0), (-L + 14, 0), (-L, -14)]
    r.poly(front, "$bun")
    _lit, dk = chord_split([(x * 0.97, y - 1.5) for x, y in front], (L * 0.05, 0), (L, -f * 0.62), least=6)
    r.poly(dk, "$bun.shade", stroke="none")


def draw_professional(r, J, P):
    L, S, R, f, c, k = P["L"], P["S"], P["R"], P["f"], P["c"], P["k"]
    part(r, J, "body")
    r.poly(soft([(-L + 4, -k), (L - 4, -k), (L - 2, -26), (-L + 2, -26)], 20), "$bun", smooth=True)
    r.poly([(-L + 14, -k + 5), (L - 14, -k + 5), (L - 6, -k + 14), (L - 6, -30), (-L + 6, -30), (-L + 6, -k + 14)],
           "$bun.shade", stroke="none")
    part(r, J, "sausage")
    r.capsule((-S, -c), (S, -c), R, fill="$sausage")
    r.poly([(-S, -c + R * 0.35), (S, -c + R * 0.35), (S - 6, -c + R - 3), (-S + 6, -c + R - 3)],
           "$sausage.shade", stroke="none")
    r.poly(thick(wave(-S + 8, S - 8, -c - R * 0.38, 3.6, 6), 5), "$sauce", stroke="none")
    r.poly(thick([(-S + 4, -c - R * 0.5), (-S + 26, -c - R * 0.62)], 4), "#ffffff", stroke="none")
    part(r, J, "bun_front")
    r.poly(soft([(-L, -f), (L, -f), (L - 2, -2), (-L + 2, -2)], [22, 22, 26, 26]), "$bun", smooth=True)
    r.poly(soft([(-L + 10, -f + 1.5), (L - 10, -f + 1.5), (L - 12, -f + 7), (-L + 12, -f + 7)], 3), "$crumb",
           smooth=True, stroke="none")
    r.poly([(-L + 14, -13), (L - 6, -13), (L - 16, -4), (-L + 22, -4)], "$bun.shade", stroke="none")
    r.poly(thick([(-L + 18, -f + 15), (-L + 52, -f + 13)], 5), "#ffffff", stroke="none")


COLOURS = {
    "rounded": {"bun": "#f0a840", "sausage": "#d0553a", "sauce": "#ffd23f", "line": "#5a3410"},
    "simple": {"bun": "#f0a840", "sausage": "#d0553a", "sauce": "#ffd23f", "line": "#8c5a1c"},
    "professional": {"bun": "#d9963e", "sausage": "#b04a34", "sauce": "#e2b843", "crumb": "#ecc98e",
                     "line": "#573614"},
}
KETCHUP = {"rounded": "#e8443a", "simple": "#e8443a", "professional": "#c94a3f"}
SAUSAGE_K = {"rounded": "#b0603a", "simple": "#b0603a", "professional": "#985a3c"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft blob", "simple": "cut-card faceted", "professional": "clean clipart"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Hot dog", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("sauce", "ketchup", colours={"sauce": KETCHUP[style], "sausage": SAUSAGE_K[style]})
    r.data["description"] = (f"{style.capitalize()} {LOOK[style]} hot dog seen from the side: a reddish-brown "
                             f"sausage in a split golden bun, poking out at both ends, a wavy mustard line along "
                             f"its top; sauce variant ketchup.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "hot_dog"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"hot_dog-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
