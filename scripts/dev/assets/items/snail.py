#!/usr/bin/env python3
"""The snail in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/snake.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded soft pills and a round shell, simple faceted card pieces, professional
real-ratio contours).

    python scripts/dev/assets/items/snail.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/snail.py --style simple --save  # check, and save when the self-check is clear

Snake template (legless: the catalogue's object_rigid has no spine to glide on), side view facing right: hips
(root, the foot's middle, flat on the ground) -> tail_1 .. tail_3 back along the ground to a pointed foot tip;
neck rises from the front of the foot to the head (template neck). The built-in slither clip is the slow glide
(a low wave along the foot, the shell rocking on the hips). Extra parts (no std): shell (on the hips, over the
foot) and stalk_l (the far eye stalk, behind the head, shade tone); the near stalk and its eye tip are the head's.
States: out (as drawn) / hide (head and stalks pulled in under the shell). Colour variant yellow = a golden shell.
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

from outis_anim import Rig, chord_split, crescent, even, thick, in_px  # noqa: E402

META = dict(id="snail", name="snail", emoji="1F40C", group="animals_nature", subgroup="animal-bug",
            tags=["snail", "animal", "bug", "mollusc", "slow", "shell", "garden"], kind="creature",
            template="snake", plan="creeping", drawn="side", main="shell", tier=1)

SKELETON = {
    "hips": (None, 0), "tail_1": ("hips", -2), "tail_2": ("tail_1", -3), "tail_3": ("tail_2", -4),
    "neck": ("hips", 2), "stalk_l": ("head", 3), "head": ("neck", 4), "shell": ("hips", 12), "eye_r": ("head", 8),
}
EXTRA = ("shell", "stalk_l")
NONE = {"stroke": "none"}


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid in EXTRA else pid, z=z)


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


def states(r):
    r.state("out", {"neck": {"x": 0, "scale": 1}, "tail_1": {"x": 0, "scale": 1}, "hips": {"scale_x": 1}})
    r.state("hide", {"neck": {"x": in_px(-46), "scale": 0.5}, "tail_1": {"x": in_px(26), "scale": 0.45},
                     "hips": {"scale_x": 0.7}})


def spiral(cx, cy, r0, r1, a0, turns, n_per_turn=24):
    """Archimedean spiral centre line from the outer end (radius r1 at angle a0, degrees) in to r0."""
    n = max(4, int(turns * n_per_turn))
    out = []
    for k in range(n + 1):
        t = k / n
        a = math.radians(a0 + 360 * turns * t)
        rr = r1 + (r0 - r1) * t
        out.append((round(cx + rr * math.cos(a), 2), round(cy + rr * math.sin(a), 2)))
    return out


# ── shared structure: the foot's spine (tip -> head joint, with widths) cut into the skeleton's parts ───

KNOT = {"tail_3": 1, "tail_2": 2, "tail_1": 3, "neck": 5, "head": 8}
RANGE = {"tail_3": (0, 1), "tail_2": (1, 2), "tail_1": (2, 3), "hips": (3, 5), "neck": (5, 8)}


def body(r, ctrl, hips_at, n, fill_part):
    """The foot / neck parts along the spine; fill_part(pid, seg) draws one part's shapes. Returns the head joint."""
    import snake as SN
    pts, at = SN.dense(ctrl, n)
    reach = max(1, n // 2)
    for pid in ("hips", "tail_1", "tail_2", "tail_3", "neck"):
        i0, i1 = RANGE[pid]
        a, b = at[i0], at[i1]
        if pid == "neck":
            a = max(0, a - reach)
        elif pid != "hips":
            b = min(len(pts) - 1, b + reach)
        seg = [list(q) for q in pts[a:b + 1]]
        if pid in ("hips", "tail_1", "tail_2"):
            seg[0][2] *= 0.88
        joint = hips_at if pid == "hips" else pts[at[KNOT[pid]]][:2]
        part(r, pid, joint)
        fill_part(pid, seg)
    return pts[at[KNOT["head"]]][:2]


def band(seg, **kw):
    import snake as SN
    return SN.band(seg, **kw)


# ── rounded: a soft pill foot, a big round shell with a groove spiral, round head, stalks with knob eyes ───

R_SPINE = [(-112, -7, 8), (-94, -10, 14), (-72, -11, 19), (-48, -12, 23), (-6, -12, 24), (34, -12, 24),
           (52, -17, 24), (62, -30, 24), (66, -44, 24)]


def draw_rounded(r):
    import _rounded as RD

    def fill(pid, seg):
        r.poly(even(band(seg), 3), "$body", smooth=True)
        if pid == "hips":
            r.ellipse(40, -24, 15, 13, "$body")
    hj = body(r, R_SPINE, (0, -12), 6, fill)
    part(r, "stalk_l", (74, -62)).capsule((74, -62), (80, -94), 4.2, 3.6, "$body.shade")
    r.circle(80, -97, 7.5, "$body.shade")
    part(r, "head", hj).circle(72, -50, 19, "$body")
    r.capsule((78, -64), (88, -94), 4.4, 3.8, "$body")
    r.circle(89, -98, 8.5, "$body")
    r.capsule((84, -44), (100, -50), 3.6, 3.2, "$body")
    r.line([[90, -38.5], [82, -36]], "$line", 3.2)
    eye(r, (90, -98.5), lambda r_, x, y: r_.ellipse(x, y, 5.0, 6.0, "$eye", **NONE).circle(x + 1.6, y - 2.0, 2.8,
                                                                                         "#ffffff", **NONE),
        lambda r_, x, y: RD.closed_eye(r_, x, y, 5.0))
    part(r, "shell", (-14, -22)).ellipse(-14, -72, 54, 52, "$shell")
    r.poly(crescent(-14, -72, 47, 45, 0, 115, 13), "$shell.shade", smooth=True, **NONE)
    r.poly(thick(spiral(-8, -76, 5, 36, 150, 2.1), 5.5), "$groove", smooth=True, **NONE)
    return r


# ── simple: a faceted card shell with a square-cut spiral, block foot, faceted head, tapered stalks ───

S_SPINE = [(-116, -8, 8), (-96, -11, 14), (-74, -12, 19), (-50, -12, 22), (-6, -12, 23), (34, -12, 23),
           (52, -17, 23), (62, -30, 23), (66, -44, 23)]


def _facets(cx, cy, rx, ry, n, a0=0.0, flat_y=None):
    pts = []
    for k in range(n):
        a = math.radians(a0 + 360 * k / n)
        x, y = cx + rx * math.cos(a), cy + ry * math.sin(a)
        if flat_y is not None:
            y = min(y, flat_y)
        pts.append([round(x, 2), round(y, 2)])
    return pts


def draw_simple(r):
    import dog as D

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=7)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)

    def fill(pid, seg):
        outline = band(seg, cap="facet")
        if pid == "hips":
            shaded(outline, (-60, -6), (60, -5))
        else:
            r.poly(outline, "$body")
    hj = body(r, S_SPINE, (0, -12), 2, fill)
    part(r, "stalk_l", (74, -62)).poly([[71, -62], [77, -62], [82, -92], [77, -93]], "$body.shade")
    r.poly(_facets(80, -97, 7.5, 7.5, 6, 0), "$body.shade")
    head = [[54, -56], [60, -66], [72, -70], [84, -66], [92, -56], [94, -46], [90, -38], [78, -34], [62, -36],
            [54, -44]]
    part(r, "head", hj)
    shaded(head, (56, -30), (98, -58))
    r.poly([[76, -64], [83, -66], [92, -95], [85, -96]], "$body")
    r.poly(_facets(89, -98, 8.5, 8.5, 6, 0), "$body")
    r.poly([[88, -48], [102, -54], [104, -50], [90, -43]], "$body")
    r.line([[92, -40], [83, -37]], "$line", 3.3)
    eye(r, (90, -98.5), lambda r_, x, y: D._eye_plain(r_, x, y, 50), lambda r_, x, y: D._blink(2.8)(r_, x, y, 50))
    shell = _facets(-14, -72, 55, 52, 12, 15, flat_y=-22)
    part(r, "shell", (-14, -22))
    shaded(shell, (-62, -6), (40, -108), "$shell")
    sq = spiral(-8, -76, 5, 36, 150, 2.1, n_per_turn=6)
    r.poly(thick(sq, 6, join="mitre"), "$groove", **NONE)
    return r


# ── professional: a real-ratio garden snail: slim long foot, glossy coiled shell, small head, thin ink ───

P_SPINE = [(-132, -5, 5), (-110, -8, 11), (-84, -10, 16), (-56, -11, 19), (-8, -11, 21), (34, -11, 21),
           (54, -15, 20), (66, -26, 18), (72, -38, 17)]


def draw_professional(r):
    import dog as D

    def fill(pid, seg):
        r.poly(band(seg), "$body")
        if pid == "neck":
            r.poly(band(seg[3:-3], k0=0.2, k1=0.8, side=1), "$body.shade", **NONE)
    hj = body(r, P_SPINE, (0, -11), 6, fill)
    part(r, "stalk_l", (78, -54)).capsule((78, -54), (82, -86), 2.4, 1.9, "$body.shade")
    r.circle(82.5, -88, 4.6, "$body.shade")
    head = [[62, -44], [66, -52], [74, -56], [84, -54], [92, -48], [96, -40], [94, -34], [86, -31], [74, -31],
            [64, -36]]
    part(r, "head", hj).poly(head, "$body", smooth=True)
    r.capsule((82, -52), (90, -88), 2.5, 2.0, "$body")
    r.circle(91, -90, 5.6, "$body")
    r.capsule((90, -40), (104, -44), 2.0, 1.6, "$body")
    r.ellipse(78, -51, 6, 1.6, "$body.light", rotate=-12, **NONE)
    r.line([[95, -35], [87, -33.5]], "$line", 1.6)
    eye(r, (91.5, -90), lambda r_, x, y: D._eye_oval(r_, x, y, 54), lambda r_, x, y: D._blink(1.8)(r_, x, y, 34))
    part(r, "shell", (-14, -20)).ellipse(-14, -66, 50, 46, "$shell", rotate=-8)
    r.poly(crescent(-14, -66, 47, 43, -5, 120, 14, rotate=-8), "$shell.shade", **NONE)
    r.poly(thick(spiral(-6, -70, 4, 36, 155, 2.6, 30), 2.4), "$groove", smooth=True, **NONE)
    r.poly([[-50, -84], [-44, -98], [-32, -107], [-26, -105], [-36, -96], [-44, -84]], "$shell.light", smooth=True,
           **NONE)
    return r


COLOURS = {
    "rounded": {"shell": "#e8853a", "groove": "#a4501c", "body": "#f2c987", "eye": "#2b2118", "line": "#5a2a10"},
    "simple": {"shell": "#e8853a", "groove": "#a4501c", "body": "#f2c987", "eye": "#2b2118", "line": "#8a4a1c"},
    "professional": {"shell": "#975f3c", "groove": "#5e3820", "body": "#cfb48c", "eye": "#262b33", "line": "#3c2414"},
}
VARIANTS = {
    "rounded": {"yellow": {"shell": "#f0b040", "groove": "#a8701c", "line": "#5a4410"}},
    "simple": {"yellow": {"shell": "#f0b040", "groove": "#a8701c", "line": "#8a6a18"}},
    "professional": {"yellow": {"shell": "#c99a3e", "groove": "#7a5a20", "line": "#4a3814"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 4, "w": 7}, "simple": {"h": 4, "w": 7}, "professional": {"h": 4, "w": 8}}


def _build_body(style: str) -> Rig:
    r = Rig("Snail", "snake", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    states(r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.data["gait"] = "slither"
    r.data["description"] = (f"{style.capitalize()} garden snail gliding on its foot under a coiled shell, eye "
                             "stalks up, side view facing right; glides (slither), pulls its head in (states out / "
                             "hide), blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b5",
                                                  "snail"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"snail-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
