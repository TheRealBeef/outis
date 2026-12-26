#!/usr/bin/env python3
"""The jellyfish in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r, P) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded soft dome and pill tentacles, simple faceted card dome with a zigzag rim and straight-cut
tentacles, professional a flat real-ratio bell with marks, a gloss, ruffled oral arms and thin tentacles).

    python scripts/dev/assets/items/jellyfish.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/jellyfish.py --style simple --save  # check, and save when the self-check is clear

Fish template (items row template fish, shadow none: it lives in the water; the catalogue's object_rigid has
nothing to drift with), side view facing right, hanging in the water with its tentacle tips at y 0:
hips (root) = the dome bell; head = the lower bell and its frilled rim (eye, mouth); the two ruffled oral arms
are the template's swimming chains, braided down the middle: tail_1 -> tail_2 -> tail_3 and arm_front_1 -> 2 -> 3
(std tail_1 .. tail_3 too, a phase lag); fin_r = the near front tentacles, fin_top = the near back tentacles,
fin_l = the far tentacles (shade tone). Swim sways the oral arms; colour variant blue (moon jelly).
Rig coords face right, y down, ground at y 0, x 0 under the bell.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent, even  # noqa: E402

META = dict(id="jellyfish", name="jellyfish", emoji="1FABC", group="animals_nature", subgroup="animal-marine",
            tags=["jellyfish", "animal", "marine", "sea", "ocean", "tentacles", "jelly"], kind="creature",
            template="fish", plan="finned", drawn="side", main="bell", tier=2)

# part id: (parent, z); every id is its std name. Far tentacles behind everything; the oral arms and near
# tentacles hang under the bell rim (head), which covers their roots.
SKELETON = {
    "hips": (None, 0), "fin_l": ("hips", -4), "tail_1": ("hips", 4), "tail_2": ("tail_1", 3),
    "tail_3": ("tail_2", 2), "fin_top": ("hips", 5), "fin_r": ("hips", 6), "head": ("hips", 8),
    "eye_r": ("head", 9),
}
FRONT_ARM = {"arm_front_1": ("hips", 7.2), "arm_front_2": ("arm_front_1", 7.1), "arm_front_3": ("arm_front_2", 7.0)}
FRONT_IDS = tuple(FRONT_ARM)
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent, std=pid, z=z)


def dense(ctrl, n):
    import snake as SN
    return SN.dense(ctrl, n)


def band(pts, **kw):
    import snake as SN
    return SN.band(pts, **kw)


def chain(r, ctrl, n, fill_part, ids=("tail_1", "tail_2", "tail_3")):
    """An oral arm along its centre line cut into three chained pieces (joints at control points 0 / 2 / 4), std
    tail_1 .. tail_3; each piece runs past the next joint over the piece after it, so a bend never opens a notch.
    fill_part(std name, centre points)."""
    pts, at = dense(ctrl, n)
    reach = max(1, n // 2)
    cuts = {"tail_1": (0, 2), "tail_2": (2, 4), "tail_3": (4, len(ctrl) - 1)}
    for pid, (std, (i0, i1)) in zip(ids, cuts.items()):
        a, b = at[i0], min(len(pts) - 1, at[i1] + (reach if std != "tail_3" else 0))
        if pid == std:
            part(r, pid, pts[at[i0]][:2])
        else:
            parent, z = FRONT_ARM[pid]
            r.part(pid, [round(pts[at[i0]][0], 2), round(pts[at[i0]][1], 2)], parent=parent, std=std, z=z,
                   lag=0.2)
        fill_part(std, pts[a:b + 1])


def braid(x0, y0, y1, amp, w0, w1, n, phase):
    out = []
    for k in range(n):
        t = k / (n - 1)
        out.append((round(x0 + amp * math.sin(phase + t * (n - 1) / 2 * math.pi) + t * 4, 2), round(y0 + (y1 - y0) * t, 2),
                    round(w0 + (w1 - w0) * t, 2)))
    return out


def tentacle(x0, y0, y1, amp, w0, w1, n, phase=0.0, drift=0.0):
    out = []
    for k in range(n):
        t = k / (n - 1)
        out.append((round(x0 + amp * math.sin(phase + t * 2.2 * math.pi) + drift * t, 2), round(y0 + (y1 - y0) * t, 2),
                    round(w0 + (w1 - w0) * t, 2)))
    return out


# ── per-style proportions: joints, bell, arm / tentacle centre lines (x, y, width) ───
PROPS = {
    "rounded": {
        "hips": (0, -132), "head": (0, -116), "eye": (28, -126),
        "arm_a": braid(0, -104, -8, 5, 24, 9, 6, 0.0), "arm_b": braid(0, -102, -6, 5, 23, 8, 6, math.pi),
        "back": tentacle(-46, -104, -6, 3, 12, 6, 6, 0.4), "front": tentacle(48, -104, -6, 3, 12, 6, 6, 2.0),
        "far": [tentacle(-40, -104, -34, 3, 11, 7, 5, 0.4), tentacle(42, -104, -34, 3, 11, 7, 5, 2.0)],
    },
    "simple": {
        "hips": (0, -130), "head": (0, -118), "eye": (28, -128),
        "arm_a": braid(2, -104, -6, 6, 22, 8, 6, 0.0), "arm_b": braid(2, -102, -4, 6, 21, 7, 6, math.pi),
        "back": tentacle(-42, -104, -4, 4, 11, 5, 6, 0.4), "front": tentacle(44, -104, -4, 4, 11, 5, 6, 2.0),
        "far": [tentacle(-36, -104, -32, 4, 10, 6, 5, 0.4), tentacle(38, -104, -32, 4, 10, 6, 5, 2.0)],
    },
    "professional": {
        "hips": (0, -134), "head": (0, -124), "eye": (34, -132),
        "arm_a": braid(0, -114, -10, 5, 16, 6, 7, 0.0), "arm_b": braid(0, -112, -8, 5, 15, 5, 7, math.pi),
        "back": [tentacle(-48, -112, -2, 3, 5, 3.5, 7, 0.4), tentacle(-30, -114, -20, 3, 4.5, 3.2, 7, 2.4)],
        "front": [tentacle(50, -112, -4, 3, 5, 3.5, 7, 2.0), tentacle(30, -114, -22, 3, 4.5, 3.2, 7, 4.0)],
        "far": [tentacle(-40, -114, -12, 3, 4.5, 3.2, 7, 1.2), tentacle(-12, -114, -30, 3, 4.5, 3.2, 7, 3.0),
                tentacle(16, -114, -26, 3, 4.5, 3.2, 7, 5.0), tentacle(42, -114, -14, 3, 4.5, 3.2, 7, 0.8)],
    },
}


def _half_dome(cx, cy, rx, ry, n):
    """The upper half of an ellipse from the left (n points, left -> top -> right)."""
    return [[round(cx - rx * math.cos(math.pi * k / (n - 1)), 2), round(cy - ry * math.sin(math.pi * k / (n - 1)), 2)]
            for k in range(n)]


# ── rounded: a big soft dome, a scalloped rim, braided pill oral arms and two pill tentacles ───

def draw_rounded(r, P):
    import _rounded as RD

    part(r, "hips", P["hips"]).ellipse(0, -132, 58, 40, "$bell")
    part(r, "fin_l", P["far"][0][0])
    for ctrl in P["far"]:
        r.poly(even(band(dense(ctrl, 6)[0]), 3), "$bell.shade", smooth=True)

    def fill(pid, seg):
        r.poly(even(band(seg), 3), "$arm", smooth=True)
    chain(r, P["arm_a"], 6, fill)
    part(r, "fin_top", P["back"][0])
    r.poly(even(band(dense(P["back"], 6)[0]), 3), "$tentacle", smooth=True)
    part(r, "fin_r", P["front"][0])
    r.poly(even(band(dense(P["front"], 6)[0]), 3), "$tentacle", smooth=True)
    chain(r, P["arm_b"], 6, fill, FRONT_IDS)
    part(r, "head", P["head"]).ellipse(0, -114, 52, 20, "$bell")
    for x in (-44, -26, -9, 9, 26, 44):
        r.circle(x, -100, 9, "$bell")
    r.line([[23, -110], [28, -106], [33, -110]], "$line", 3.2)
    ex, ey = P["eye"]
    part(r, "eye_r", (ex, ey))
    RD.eye(r, ex, ey, 5.5, 7.5)
    r.draw("closed")
    RD.closed_eye(r, ex, ey, 5.5)
    r.draw()
    return r


# ── simple: a faceted card dome with a chord shade, a zigzag rim block, straight-cut tapered arms ───

def draw_simple(r, P):
    import dog as D

    def shaded(pts, a, b, fill="$bell"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)

    dome = _half_dome(0, -122, 58, 46, 9) + [[56, -118], [-56, -118]]
    part(r, "hips", P["hips"])
    shaded(dome, (8, -112), (66, -150))
    part(r, "fin_l", P["far"][0][0])
    for ctrl in P["far"]:
        r.poly(band(dense(ctrl, 2)[0], cap="facet"), "$bell.shade")

    def fill(pid, seg):
        r.poly(band(seg, cap="facet"), "$arm")
    chain(r, P["arm_a"], 2, fill)
    part(r, "fin_top", P["back"][0])
    r.poly(band(dense(P["back"], 2)[0], cap="facet"), "$tentacle")
    part(r, "fin_r", P["front"][0])
    r.poly(band(dense(P["front"], 2)[0], cap="facet"), "$tentacle")
    chain(r, P["arm_b"], 2, fill, FRONT_IDS)
    part(r, "head", P["head"])
    rim = [[-50, -140], [50, -140], [58, -122], [56, -106]]
    xs = [48, 36, 24, 12, 0, -12, -24, -36, -48]
    for i, x in enumerate(xs):
        rim.append([x, -96 if i % 2 == 0 else -104])
    rim += [[-56, -106], [-58, -122]]
    shaded(rim, (14, -94), (64, -126))
    r.line([[23, -112], [28, -108], [33, -112]], "$line", 3.0)
    ex, ey = P["eye"]
    part(r, "eye_r", (ex, ey))
    D._eye_plain(r, ex, ey, 60)
    r.draw("closed")
    D._blink(2.8)(r, ex, ey, 60)
    r.draw()
    return r


# ── professional: a flat real-ratio bell with horseshoe marks, a hard shade and a gloss; ruffled oral arms ───

def draw_professional(r, P):
    import dog as D

    def strand(ctrl, fill):
        r.poly(even(band(dense(ctrl, 6)[0]), 2.5), fill, smooth=True)

    dome = _half_dome(0, -124, 62, 40, 17) + [[58, -120], [30, -117], [0, -116], [-30, -117], [-58, -120]]
    part(r, "hips", P["hips"]).poly(even(dome, 3), "$bell", smooth=True)
    r.poly(crescent(0, -124, 60, 38, -40, 30, 9), "$bell.shade", smooth=True, **NONE)
    for x, y, rot in ((-26, -142, -20), (-6, -148, -5), (14, -148, 8), (32, -140, 22)):
        r.ellipse(x, y, 6.5, 4.5, "$mark", rotate=rot, **NONE)
    r.poly([[-50, -134], [-42, -150], [-28, -159], [-24, -155], [-36, -146], [-44, -132]], "$bell.light",
           smooth=True, **NONE)
    part(r, "fin_l", P["far"][0][0])
    for ctrl in P["far"]:
        strand(ctrl, "$tentacle.shade")

    def fill(pid, seg):
        r.poly(even(band(seg), 2.5), "$arm", smooth=True)
    chain(r, P["arm_a"], 6, fill)
    part(r, "fin_top", P["back"][0][0])
    for ctrl in P["back"]:
        strand(ctrl, "$tentacle")
    part(r, "fin_r", P["front"][0][0])
    for ctrl in P["front"]:
        strand(ctrl, "$tentacle")
    chain(r, P["arm_b"], 6, fill, FRONT_IDS)
    rim = [[-54, -138], [54, -138], [60, -126], [58, -117]]
    for x in range(52, -56, -13):
        rim += [[x, -110], [x - 6.5, -114]]
    rim += [[-58, -117], [-60, -126]]
    part(r, "head", P["head"]).poly(even(rim, 2.5), "$bell", smooth=True)
    r.poly([[-55, -121], [55, -121], [53, -117.5], [-53, -117.5]], "$fringe", **NONE)
    r.line([[30, -123.5], [34, -121.5], [38, -123.5]], "$line", 1.6)
    ex, ey = P["eye"]
    part(r, "eye_r", (ex, ey))
    D._eye_oval(r, ex, ey, 64)
    r.draw("closed")
    D._blink(2)(r, ex, ey, 60)
    r.draw()
    return r


COLOURS = {
    "rounded": {"bell": "#ff7fbf", "arm": "#c45ce0", "tentacle": "#ffc2de", "eye": "#2b2118", "line": "#5c1238"},
    "simple": {"bell": "#f77fb6", "arm": "#b25ad6", "tentacle": "#ffcfe4", "eye": "#2b2118", "line": "#8a1f55"},
    "professional": {"bell": "#d98ab6", "arm": "#9a5aa8", "tentacle": "#ecc3d8", "mark": "#b45e92",
                     "fringe": "#b8679a", "eye": "#262b33", "line": "#5e2a4a"},
}
VARIANTS = {
    "rounded": {"blue": {"bell": "#6fb4ff", "arm": "#7a6bff", "tentacle": "#cfe6ff", "line": "#14346a"}},
    "simple": {"blue": {"bell": "#6aaef5", "arm": "#7b6be0", "tentacle": "#d2e8ff", "line": "#24528a"}},
    "professional": {"blue": {"bell": "#8ab4dc", "arm": "#6a74b8", "tentacle": "#cfe0f0", "mark": "#7a8ec4",
                              "fringe": "#6f92c0", "line": "#2c4462"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
# a moon jelly hanging with its arms down: bell about 30 cm across, about 45 cm from bell top to arm tips
SIZE = {"rounded": {"h": 45, "w": 32}, "simple": {"h": 45, "w": 32}, "professional": {"h": 45, "w": 40}}


def _build_body(style: str) -> Rig:
    r = Rig("Jellyfish", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r, PROPS[style])
    r.ground()
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["merge_outline"] = ["fin_l", "tail_1", "fin_top", "fin_r", "arm_front_1"]
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} jellyfish drifting with its oral arms and tentacles hanging "
                             "under a dome bell, side view facing right; swims (the arms sway), blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "jellyfish"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"jellyfish-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
