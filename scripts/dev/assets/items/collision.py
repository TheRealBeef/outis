#!/usr/bin/env python3
"""collision (comic impact burst) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole burst: a jagged outer burst, an inner burst, a hot core), the same in every
  style; one rigid piece, so the built-in prop clips (pulse by default, spin, float, drift) move the whole drawing;
- ``PROPS``: proportions per style (spike count, reach, notch depth, irregularity, inner layers);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/collision.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/collision.py --style simple --save

Styles differ by shape language: rounded = a puffy toy burst (9 fat soft-tipped spikes, a soft yellow burst inside, a
cream core blob), flat, thick deep ink; simple = a crisp cut-card burst (10 straight spikes with small tips, a
faceted yellow burst and core) with a straight-chord shade on the lower right; professional = a sharp irregular
13-spike burst in three colour areas (red, orange, yellow; the renderer edges them), the lower-right spike halves
in the shade tone and a white gloss streak on the upper left of the yellow centre.
A flat graphic effect: no face, no ground shadow (row shadow none), placed beside a character (attach to a part's
top / centre). No real size: size_cm is a nominal effect size next to a person's head.

Rig coords: y down, lowest spike tip on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, fillet, soft  # noqa: E402

META = dict(id="collision", name="collision", emoji="1F4A5", group="smileys_emotion", subgroup="emotion",
            tags=["collision", "boom", "bang", "crash", "impact", "explosion", "comic", "effect", "pow"],
            kind="prop", template="object_rigid", size_cm={"h": 50, "w": 56}, drawn="side", main="burst", tier=1,
            aliases=["boom", "explosion", "crash", "bang"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"n": 9, "R": 80, "k": 0.5, "sx": 1.12, "phase": -76,
                "jag": [1.0, 0.82, 0.95, 0.78, 1.0, 0.86, 0.92, 0.8, 0.9], "tip": 8, "notch": 7,
                "inner": (0.56, 0.56, 9, 20.0), "core": 0.2},
    "simple": {"n": 10, "R": 78, "k": 0.6, "sx": 1.1, "phase": -72,
               "jag": [1.0, 0.85, 0.96, 0.8, 0.98, 0.87, 0.92, 0.82, 1.0, 0.86], "tip": 2.5,
               "inner": (0.55, 0.6, 10, 18.0), "core": 0.24},
    "professional": {"n": 13, "R": 80, "k": 0.52, "sx": 1.1, "phase": -86,
                     "jag": [1.0, 0.78, 0.92, 0.84, 0.99, 0.74, 0.9, 0.86, 0.97, 0.76, 0.94, 0.82, 0.88],
                     "tip": 1.0, "mid": (0.74, 0.6, 13, 13.8), "inner": (0.47, 0.62, 9, 6.0)},
}


def joints(P):
    return {"body": (0.0, -P["R"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def burst(C, n, R, k, sx, phase, jag=None, kjag=None):
    """Corner points (tip, notch, tip ...) of an n-spike burst round C, clockwise (y down)."""
    cx, cy = C
    out = []
    for i in range(2 * n):
        a = math.radians(phase + 180.0 * i / n)
        if i % 2 == 0:
            rr = R * (jag[(i // 2) % len(jag)] if jag else 1.0)
        else:
            rr = R * k * (kjag[(i // 2) % len(kjag)] if kjag else 1.0)
        out.append((round(cx + rr * math.cos(a) * sx, 2), round(cy + rr * math.sin(a), 2)))
    return out


def draw_rounded(r, J, P):
    C = J["body"]
    outer = burst(C, P["n"], P["R"], P["k"], P["sx"], P["phase"], P["jag"])
    rads = [P["tip"] if i % 2 == 0 else P["notch"] for i in range(len(outer))]
    part(r, J, "body").poly(soft(outer, rads, 90), "$burst", smooth=True)
    share, k, n, off = P["inner"]
    inner = burst(C, n, P["R"] * share, k, P["sx"], P["phase"] + off, P["jag"][::-1])
    r.poly(soft(inner, [5 if i % 2 == 0 else 4 for i in range(len(inner))], 72), "$flash", smooth=True,
           stroke="none")
    cr = P["R"] * P["core"]
    r.ellipse(C[0] - 2, C[1] - 1, cr * 1.15, cr, "$core", rotate=-12, stroke="none")


def draw_simple(r, J, P):
    C = J["body"]
    cx, cy = C
    outer = fillet(burst(C, P["n"], P["R"], P["k"], P["sx"], P["phase"], P["jag"]),
                   [P["tip"] if i % 2 == 0 else 0 for i in range(2 * P["n"])], 3)
    part(r, J, "body").poly(outer, "$burst")
    _, dark = chord_split(outer, (cx - 90, cy + 70), (cx + 95, cy - 40), least=6)
    if dark:
        r.poly(dark, "$burst.shade", stroke="none")
    share, k, n, off = P["inner"]
    inner = fillet(burst(C, n, P["R"] * share, k, P["sx"], P["phase"] + off, P["jag"][3:] + P["jag"][:3]),
                   [1.5 if i % 2 == 0 else 0 for i in range(2 * n)], 3)
    r.poly(inner, "$flash", stroke="none")
    _, dark = chord_split(inner, (cx - 60, cy + 46), (cx + 62, cy - 22), least=6)
    if dark:
        r.poly(dark, "$flash.shade", stroke="none")
    cr = P["R"] * P["core"]
    core = [(round(cx + cr * 1.12 * math.cos(math.radians(a)), 2), round(cy + cr * math.sin(math.radians(a)), 2))
            for a in range(-75, 285, 45)]
    r.poly(core, "$core", stroke="none")


def draw_professional(r, J, P):
    C = J["body"]
    cx, cy = C
    corners = burst(C, P["n"], P["R"], P["k"], P["sx"], P["phase"], P["jag"], [1.0, 0.9, 1.06, 0.95])
    outer = fillet(corners, [P["tip"] if i % 2 == 0 else 0 for i in range(len(corners))], 2)
    part(r, J, "body").poly(outer, "$burst")
    light = (-math.sqrt(0.5), -math.sqrt(0.5))
    m = len(corners)
    for i in range(0, m, 2):
        tip, n0, n1 = corners[i], corners[i - 1], corners[(i + 1) % m]
        ax, ay = tip[0] - cx, tip[1] - cy
        al = math.hypot(ax, ay)
        if (ax * light[0] + ay * light[1]) / al > -0.25:
            continue
        base = (cx + ax * 0.5, cy + ay * 0.5)
        ins = (tip[0] - ax * 0.04, tip[1] - ay * 0.04)
        r.poly([base, ins, (n1[0] - (n1[0] - cx) * 0.04, n1[1] - (n1[1] - cy) * 0.04)], "$burst.shade",
               stroke="none")
    share, k, n, off = P["mid"]
    mid = burst(C, n, P["R"] * share, k, P["sx"], P["phase"] + off, P["jag"][5:] + P["jag"][:5])
    r.poly(fillet(mid, [0.8 if i % 2 == 0 else 0 for i in range(len(mid))], 2), "$fire")
    share, k, n, off = P["inner"]
    inner = burst(C, n, P["R"] * share, k, P["sx"], P["phase"] + off, [1.0, 0.86, 0.95, 0.9])
    r.poly(fillet(inner, [0.8 if i % 2 == 0 else 0 for i in range(len(inner))], 2), "$flash")
    r.part("gloss", [cx, cy], parent="body", z=1, steady=True)
    g0 = (cx - P["R"] * 0.27, cy - P["R"] * 0.02)
    g1 = (cx - P["R"] * 0.08, cy - P["R"] * 0.24)
    r.poly([g0, (cx - P["R"] * 0.24, cy - P["R"] * 0.17), g1, (cx - P["R"] * 0.19, cy - P["R"] * 0.12)], "#ffffff",
           smooth=True, stroke="none")


COLOURS = {
    "rounded": {"burst": "#e8443a", "flash": "#ffd23f", "core": "#fff3dc", "line": "#5a1410"},
    "simple": {"burst": "#e8443a", "flash": "#ffd23f", "core": "#fff3dc", "line": "#8c2a22"},
    "professional": {"burst": "#c94a3f", "fire": "#d9843a", "flash": "#e2b843", "line": "#5a1f1a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "puffy toy burst with fat soft spikes and a cream core",
        "simple": "crisp cut-card burst with a straight-chord shade",
        "professional": "sharp three-colour burst with shaded spike halves and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Collision", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.data["description"] = (f"{style.capitalize()} collision: {LOOK[style]}. One piece (pulse by default; spin / "
                             "float / drift move it too). No face, no ground shadow: a flat effect to place beside "
                             "a character (attach to a part's top or centre).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "collision"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"collision-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
