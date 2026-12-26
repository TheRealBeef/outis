#!/usr/bin/env python3
"""The octopus in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r, P) + build(style). Only the
skeleton (part ids, parents, z), joint names and metadata are shared; every style builds its own bodies
(rounded soft blobs and pill arms, simple faceted card pieces and straight-cut arms, professional real-ratio
contours with suckers, spots and a gloss).

    python scripts/dev/assets/items/octopus.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/octopus.py --style simple --save  # check, and save when the self-check is clear

Fish template (the catalogue's object_rigid has nothing to swim with; items row template fish, shadow none: it
lives in the water), side view facing right, resting on its arm curls at y 0: hips (root) = the mantle (the big
head bulb, leaning back); head = the eye band at the mantle's base (eye bump, mouth); the arms are the template's
swimming joints: tail_1 -> tail_2 -> tail_3 = the near back arm (one curve cut in three, swim waves it),
arm_front_1 -> 2 -> 3 (std tail_1 .. tail_3 too, a phase lag) = the near front arm curling forward, fin_top = the near middle arm, fin_l = the far arms (shade tone, one raised in
front). The built-in swim clip sweeps the arm chain and paddles the other arms. Colour variant purple.
Rig coords face right, y down, ground at y 0, x 0 under the body.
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

META = dict(id="octopus", name="octopus", emoji="1F419", group="animals_nature", subgroup="animal-marine",
            tags=["octopus", "animal", "marine", "sea", "ocean", "tentacles", "mollusc"], kind="creature",
            template="fish", plan="finned", drawn="side", main="body", tier=1)

SKELETON = {
    "hips": (None, 0), "fin_l": ("hips", -4), "tail_1": ("hips", 4), "tail_2": ("tail_1", 3),
    "tail_3": ("tail_2", 2), "fin_top": ("hips", 5), "head": ("hips", 8),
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
    """An arm along its centre line cut into three chained pieces (joints at control points 0 / 2 / 4), std
    tail_1 .. tail_3 (the near back arm; the near front arm too, ids FRONT_ARM: every arm chain sharing the std
    names waves in swim, a lag staggers it); each piece runs past the next joint over the piece after it, so a
    bend never opens a notch. fill_part(std name, centre points)."""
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
                   lag=0.18)
        fill_part(std, pts[a:b + 1])


def suckers(pts, side, every, k=0.62):
    """Points along the arm's underside (side = +1 / -1 normal), one per ``every`` samples, with the local width."""
    out = []
    for i in range(max(1, every // 2), len(pts) - 1, every):
        x0, y0 = pts[i - 1][:2]
        x1, y1, w = pts[i]
        x2, y2 = pts[i + 1][:2]
        dx, dy = x2 - x0, y2 - y0
        L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L * side, dx / L * side
        out.append((x1 + nx * w / 2 * k, y1 + ny * w / 2 * k, w))
    return out


# ── per-style proportions: joints + arm centre lines (x, y, width) ────────
PROPS = {
    "rounded": {
        "hips": (0, -78), "head": (8, -62), "eye": (30, -76),
        "back": [(-14, -46, 26), (-34, -28, 23), (-52, -14, 20), (-72, -11, 16), (-88, -20, 13), (-92, -34, 11),
                 (-82, -41, 9)],
        "front": [(20, -46, 26), (40, -26, 22), (58, -13, 18), (78, -12, 15), (92, -24, 12), (90, -38, 10),
                  (80, -40, 8)],
        "mid": [(2, -42, 24), (6, -22, 21), (14, -11, 18), (30, -11, 14), (38, -22, 11)],
        "far": [[(-4, -48, 22), (-18, -24, 19), (-26, -11, 15), (-42, -11, 12), (-48, -22, 10)],
                [(26, -66, 20), (50, -70, 17), (68, -82, 14), (72, -98, 11), (62, -104, 9)]],
    },
    "simple": {
        "hips": (0, -78), "head": (8, -62), "eye": (30, -76),
        "back": [(-14, -46, 24), (-34, -26, 21), (-54, -11, 18), (-76, -10, 14), (-92, -20, 11), (-93, -34, 9),
                 (-83, -38, 7)],
        "front": [(20, -46, 24), (40, -24, 20), (60, -11, 16), (82, -11, 13), (95, -22, 11), (93, -36, 9),
                  (83, -38, 7)],
        "mid": [(2, -42, 22), (8, -20, 19), (18, -9, 15), (34, -10, 11), (40, -22, 8), (32, -27, 7)],
        "far": [[(-4, -48, 20), (-20, -24, 17), (-30, -9, 13), (-46, -12, 10), (-50, -26, 7)],
                [(26, -66, 18), (50, -70, 15), (68, -84, 12), (70, -102, 8)]],
    },
    "professional": {
        "hips": (-6, -84), "head": (8, -60), "eye": (24, -70),
        "back": [(-12, -46, 16), (-34, -30, 14), (-58, -16, 12), (-84, -9, 9), (-104, -12, 7), (-116, -24, 5),
                 (-110, -34, 4), (-100, -31, 3)],
        "front": [(18, -46, 16), (40, -30, 14), (62, -16, 11), (86, -9, 9), (104, -14, 7), (112, -28, 5),
                  (104, -36, 4), (96, -30, 3)],
        "mid": [(2, -44, 15), (8, -24, 13), (20, -9, 10), (40, -6, 8), (54, -12, 6), (56, -22, 4)],
        "far": [[(-4, -48, 14), (-20, -26, 12), (-34, -10, 10), (-54, -6, 8), (-68, -12, 6), (-70, -22, 4)],
                [(26, -62, 13), (50, -66, 11), (72, -76, 9), (84, -94, 7), (80, -108, 5), (70, -110, 4)]],
    },
}


# ── rounded: a big egg mantle, a round eye band with a bump, chunky pill arms curling at the tips ───

def draw_rounded(r, P):
    import _rounded as RD

    def arm(ctrl, fill, cups=True, n=6):
        pts, _ = dense(ctrl, n)
        r.poly(even(band(pts), 3), fill, smooth=True)
        if cups:
            for x, y, w in suckers(pts[n:], -1, 6)[:4]:
                if w >= 11:
                    r.circle(x, y, max(3.0, w * 0.2), "$sucker", **NONE)
        return pts

    part(r, "hips", P["hips"]).ellipse(-6, -104, 42, 44, "$body", rotate=-14)
    part(r, "fin_l", P["far"][0][0])
    for ctrl in P["far"]:
        arm(ctrl, "$body.shade", cups=False)

    def fill(pid, seg):
        r.poly(even(band(seg), 3), "$body", smooth=True)
        if pid == "tail_3":
            for x, y, w in suckers(seg, 1, 6)[:2]:
                r.circle(x, y, max(3.0, w * 0.22), "$sucker", **NONE)
    chain(r, P["back"], 6, fill)
    part(r, "fin_top", P["mid"][0])
    arm(P["mid"], "$body", cups=False)
    chain(r, P["front"], 6, fill, FRONT_IDS)
    part(r, "head", P["head"]).ellipse(6, -56, 40, 24, "$body")
    r.circle(30, -74, 15, "$body")
    r.line([[30, -52], [35, -48], [40, -52]], "$line", 3.2)
    ex, ey = P["eye"]
    part(r, "eye_r", (ex, ey))
    RD.eye(r, ex, ey, 6.5, 8.5)
    r.draw("closed")
    RD.closed_eye(r, ex, ey, 6.5)
    r.draw()
    return r


# ── simple: a faceted mantle with a chord shade, a block eye band, straight-cut tapered arms ───

def _facets(cx, cy, rx, ry, n, a0=0.0, rotate=0.0, flat_y=None):
    c, s = math.cos(math.radians(rotate)), math.sin(math.radians(rotate))
    pts = []
    for k in range(n):
        a = math.radians(a0 + 360 * k / n)
        x, y = rx * math.cos(a), ry * math.sin(a)
        x, y = cx + x * c - y * s, cy + x * s + y * c
        if flat_y is not None:
            y = min(y, flat_y)
        pts.append([round(x, 2), round(y, 2)])
    return pts


def draw_simple(r, P):
    import dog as D

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)

    mantle = _facets(-6, -104, 42, 45, 12, 0, rotate=-14)
    part(r, "hips", P["hips"])
    shaded(mantle, (-60, -60), (40, -150))
    part(r, "fin_l", P["far"][0][0])
    for ctrl in P["far"]:
        r.poly(band(dense(ctrl, 2)[0], cap="facet"), "$body.shade")

    def fill(pid, seg):
        r.poly(band(seg, cap="facet"), "$body")
    chain(r, P["back"], 2, fill)
    part(r, "fin_top", P["mid"][0])
    r.poly(band(dense(P["mid"], 2)[0], cap="facet"), "$body")
    chain(r, P["front"], 2, fill, FRONT_IDS)
    part(r, "head", P["head"])
    head = [[-30, -64], [-20, -78], [20, -80], [38, -70], [46, -54], [40, -40], [-24, -36], [-34, -48]]
    shaded(head, (0, -30), (52, -64))
    r.poly(_facets(30, -76, 14, 14, 8, 22.5), "$body")
    r.line([[28, -50], [34, -46], [40, -50]], "$line", 3.0)
    ex, ey = P["eye"]
    part(r, "eye_r", (ex, ey))
    D._eye_plain(r, ex, ey, 60)
    r.draw("closed")
    D._blink(2.8)(r, ex, ey, 60)
    r.draw()
    return r


# ── professional: a real-ratio octopus: a long mantle leaning back, thin tapering arms with sucker rows ───

def draw_professional(r, P):
    import dog as D

    def arm(ctrl, fill, side=1, cups=0, skip=6):
        pts, _ = dense(ctrl, 6)
        r.poly(even(band(pts), 2.5), fill, smooth=True)
        if cups:
            for x, y, w in suckers(pts[skip:], side, 4, k=0.5)[:cups]:
                if w >= 4.5:
                    r.ellipse(x, y, max(1.8, w * 0.22), max(1.6, w * 0.2), "$sucker", **NONE)
        return pts

    part(r, "hips", P["hips"]).ellipse(-12, -110, 34, 47, "$body", rotate=-16)
    r.poly(crescent(-14, -108, 34, 44, -20, 110, 10, rotate=-14), "$body.shade", smooth=True, **NONE)
    for x, y, rx, ry in ((-30, -128, 5, 3.6), (-14, -138, 4, 3), (-36, -104, 4.5, 3.2), (-2, -120, 3.6, 2.8),
                         (-20, -112, 3.2, 2.4)):
        r.ellipse(x, y, rx, ry, "$spot", rotate=-20, **NONE)
    r.poly([[-44, -128], [-38, -142], [-24, -150], [-20, -146], [-34, -138], [-40, -124]], "$body.light",
           smooth=True, **NONE)
    part(r, "fin_l", P["far"][0][0])
    for ctrl in P["far"]:
        arm(ctrl, "$body.shade")

    def fill(pid, seg):
        r.poly(even(band(seg), 2.5), "$body", smooth=True)
        if pid in ("tail_2", "tail_3"):
            for x, y, w in suckers(seg, 1, 4, k=0.5)[:3]:
                if w >= 4.5:
                    r.ellipse(x, y, max(1.8, w * 0.22), max(1.6, w * 0.2), "$sucker", **NONE)
    chain(r, P["back"], 6, fill)
    part(r, "fin_top", P["mid"][0])
    arm(P["mid"], "$body", side=1, cups=3, skip=8)
    chain(r, P["front"], 6, fill, FRONT_IDS)
    head = [[-26, -60], [-20, -70], [0, -74], [14, -82], [26, -84], [36, -78], [40, -64], [36, -50], [20, -42],
            [-10, -40], [-24, -48]]
    part(r, "head", P["head"]).poly(even(head, 3), "$body", smooth=True)
    r.poly([[-22, -50], [0, -46], [24, -46], [36, -54], [34, -48], [20, -43], [-8, -41], [-20, -46]], "$body.shade",
           smooth=True, **NONE)
    r.poly([[-8, -66], [-22, -62], [-26, -56], [-12, -58]], "$body.shade", smooth=True, **NONE)
    r.line([[36, -56], [40, -53], [44, -55]], "$line", 1.6)
    ex, ey = P["eye"]
    part(r, "eye_r", (ex, ey))
    D._eye_oval(r, ex, ey, 70)
    r.draw("closed")
    D._blink(2)(r, ex, ey, 60)
    r.draw()
    return r


COLOURS = {
    "rounded": {"body": "#ff6a48", "sucker": "#ffe4d6", "eye": "#2b2118", "line": "#5a1c10"},
    "simple": {"body": "#f2603e", "sucker": "#fff3dc", "eye": "#2b2118", "line": "#8e3420"},
    "professional": {"body": "#cc5a44", "sucker": "#f8e2d4", "spot": "#a43e30", "eye": "#262b33",
                     "line": "#52241b"},
}
VARIANTS = {
    "rounded": {"purple": {"body": "#a66bff", "sucker": "#f2e6ff", "line": "#2e1460"}},
    "simple": {"purple": {"body": "#9b6bff", "sucker": "#f2e6ff", "line": "#4a2c8a"}},
    "professional": {"purple": {"body": "#8a5ea8", "sucker": "#efe2f4", "spot": "#6a4286", "line": "#372544"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 40, "w": 52}, "simple": {"h": 40, "w": 52}, "professional": {"h": 40, "w": 58}}


def _build_body(style: str) -> Rig:
    r = Rig("Octopus", "fish", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r, PROPS[style])
    r.data["parts"].append({"id": "fin_r", "std": "fin_r", "parent": "hips", "joint": list(PROPS[style]["front"][0][:2]),
                            "z": 6, "shapes": []})
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["merge_outline"] = ["fin_l", "tail_1", "fin_top", "arm_front_1"]
    r.data["gait"] = "swim"
    r.data["description"] = (f"{style.capitalize()} octopus resting on its curled arms, mantle leaning back, side "
                             "view facing right; swims (the arms sweep and paddle), blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "octopus"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"octopus-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
