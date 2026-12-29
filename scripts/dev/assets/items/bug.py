#!/usr/bin/env python3
"""The bug (a caterpillar) in every style (rounded, simple, professional) from ONE shared structure (asset
prompt, Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r) + build(style), as
items/snail.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own bodies (rounded overlapping ball segments, simple faceted card segments, professional a
real-ratio segmented tube).

    python scripts/dev/assets/items/bug.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/bug.py --style simple --save  # check, and save when the self-check is clear

Snake template (a legless chain: the crawl is a wave along the body, the slither clip), side view facing right:
hips (root, the body's middle on the ground) -> tail_1 .. tail_4 back along the ground to the round rear end;
neck = the front segments rising to the head (template neck). Short stubby legs are drawn under the segments of
each piece. Extra part antenna_l (no std): the far antenna behind the head, shade tone; the near one is the head's.
States: up (as drawn, front raised) / down (front lowered to graze). Colour variant brown.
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

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="bug", name="bug", emoji="1F41B", group="animals_nature", subgroup="animal-bug",
            tags=["bug", "caterpillar", "larva", "insect", "animal", "garden", "crawl"], kind="creature",
            template="snake", plan="creeping", drawn="side", main="body", tier=3)

SKELETON = {
    "hips": (None, 0), "tail_1": ("hips", -2), "tail_2": ("tail_1", -3), "tail_3": ("tail_2", -4),
    "tail_4": ("tail_3", -5), "neck": ("hips", 2), "antenna_l": ("head", 3), "head": ("neck", 4),
    "eye_r": ("head", 8),
}
EXTRA = ("antenna_l",)
NONE = {"stroke": "none"}

PIECES = {"tail_4": (0,), "tail_3": (1,), "tail_2": (2,), "tail_1": (3,), "hips": (4, 5), "neck": (6, 7, 8)}
ORDER = ("tail_4", "tail_3", "tail_2", "tail_1", "hips", "neck")
LEGS = (0, 2, 4, 6)


def part(r, pid, joint):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(joint[0], 2), round(joint[1], 2)], parent=parent,
                  std=None if pid in EXTRA else pid, z=z)


def _mid(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def joint_of(pid, segs):
    i = PIECES[pid][0]
    if pid == "hips":
        return _mid(segs[4], segs[5])
    return _mid(segs[i], segs[i + 1]) if pid != "neck" else _mid(segs[5], segs[6])


def body(r, segs, head_c, draw_piece):
    """Every body piece in z order; draw_piece(pid, idx) draws its segments (and legs). Returns the head joint."""
    for pid in ORDER:
        part(r, pid, joint_of(pid, segs))
        draw_piece(pid, PIECES[pid])
    return _mid(segs[8], head_c)


def eye(r, at, draw_open, draw_closed):
    part(r, "eye_r", at)
    draw_open(r, *at)
    r.draw("closed")
    draw_closed(r, *at)
    r.draw()


def states(r):
    r.state("up", {"neck": {"rotate": 0}, "head": {"rotate": 0}})
    r.state("down", {"neck": {"rotate": 28}, "head": {"rotate": 10}})


def _facets(cx, cy, rx, ry, n, a0=0.0, flat_y=None):
    pts = []
    for k in range(n):
        a = math.radians(a0 + 360 * k / n)
        x, y = cx + rx * math.cos(a), cy + ry * math.sin(a)
        if flat_y is not None:
            y = min(y, flat_y)
        pts.append([round(x, 2), round(y, 2)])
    return pts


# ── rounded: a row of overlapping balls (a bead chain), a big round head, pill legs, flat bright green ───

R_SEGS = [(-94, -15, 7), (-80, -18, 11), (-62, -20, 14), (-40, -21, 16), (-19, -21, 16), (2, -21, 16),
          (22, -23, 16), (38, -35, 15.5), (48, -53, 15)]
R_HEAD = (58, -76, 23)


def draw_rounded(r):
    import _rounded as RD
    segs = R_SEGS

    def piece(pid, idx):
        for i in idx:
            x, y, rr = segs[i]
            r.circle(x, y, rr, "$body")
        for i in idx:
            x, y, rr = segs[i]
            if i in LEGS:
                r.capsule((x + 2, y + rr - 6), (x + 3, y + rr + 5), 5, 4.5, "$body")
            if 0 < i < 8:
                r.ellipse(x + 1, y + rr * 0.3, rr * 0.32, rr * 0.28, "$spot", **NONE)
    hj = body(r, segs, R_HEAD, piece)
    hx, hy, hr = R_HEAD
    part(r, "antenna_l", (hx - 6, hy - hr + 4)).capsule((hx - 6, hy - hr + 4), (hx - 18, hy - hr - 16), 3.6, 3.2,
                                                         "$body.shade")
    r.circle(hx - 19, hy - hr - 19, 5.2, "$body.shade").circle(hx - 19, hy - hr - 19, 3.4, "$tip", **NONE)
    part(r, "head", hj).circle(hx, hy, hr, "$body")
    r.capsule((hx + 2, hy - hr + 4), (hx + 6, hy - hr - 19), 3.8, 3.4, "$body")
    r.circle(hx + 6.5, hy - hr - 22, 5.6, "$body").circle(hx + 6.5, hy - hr - 22, 3.7, "$tip", **NONE)
    r.line([[hx + 19, hy + 9], [hx + 11, hy + 12]], "$line", 3.2)
    eye(r, (hx + 10, hy - 5), lambda r_, x, y: r_.ellipse(x, y, 5.2, 6.4, "$eye", **NONE).circle(
        x + 1.7, y - 2.2, 2.9, "#ffffff", **NONE), lambda r_, x, y: RD.closed_eye(r_, x, y, 5.2))
    return r


# ── simple: faceted card segments (octagons), straight-chord shade lower right, block legs, faceted head ───

S_SEGS = [(-96, -15, 7), (-82, -18, 11), (-63, -20, 14), (-39, -21, 16), (-18, -21, 16), (3, -21, 16),
          (23, -23, 16), (39, -35, 15.5), (49, -53, 15)]
S_HEAD = (59, -76, 22)


def draw_simple(r):
    import dog as D
    segs = S_SEGS

    def shaded(pts, a, b, fill="$body"):
        r.poly(pts, fill)
        _, dark = chord_split(pts, a, b, least=6)
        if dark:
            r.poly(dark, fill + ".shade", **NONE)

    def piece(pid, idx):
        for i in idx:
            x, y, rr = segs[i]
            if i in LEGS:
                r.poly([[x - 3, y + rr - 6], [x + 6, y + rr - 6], [x + 7, y + rr + 6], [x - 3, y + rr + 6]],
                       "$body")
        for i in idx:
            x, y, rr = segs[i]
            pts = _facets(x, y, rr, rr, 8, 22.5)
            shaded(pts, (x - rr, y + rr * 0.7), (x + rr, y - rr * 0.1))
            if 0 < i < 8:
                r.poly(_facets(x, y + rr * 0.05, rr * 0.3, rr * 0.3, 6, 0), "$spot", **NONE)
    hj = body(r, segs, S_HEAD, piece)
    hx, hy, hr = S_HEAD
    part(r, "antenna_l", (hx - 6, hy - hr + 4)).poly(
        [[hx - 9, hy - hr + 5], [hx - 3, hy - hr + 3], [hx - 15, hy - hr - 16], [hx - 20, hy - hr - 13]],
        "$body.shade")
    r.poly(_facets(hx - 19, hy - hr - 18, 5.4, 5.4, 6, 0), "$body.shade")
    r.poly(_facets(hx - 19, hy - hr - 18, 3.4, 3.4, 6, 0), "$tip", **NONE)
    head = _facets(hx, hy, hr, hr, 10, 18)
    part(r, "head", hj)
    shaded(head, (hx - hr, hy + hr * 0.75), (hx + hr, hy - hr * 0.1))
    r.poly([[hx - 1, hy - hr + 5], [hx + 5, hy - hr + 6], [hx + 9, hy - hr - 18], [hx + 3, hy - hr - 19]], "$body")
    r.poly(_facets(hx + 6, hy - hr - 21, 5.8, 5.8, 6, 0), "$body")
    r.poly(_facets(hx + 6, hy - hr - 21, 3.7, 3.7, 6, 0), "$tip", **NONE)
    r.line([[hx + 18, hy + 9], [hx + 10, hy + 12]], "$line", 3.3)
    eye(r, (hx + 9, hy - 5), lambda r_, x, y: D._eye_plain(r_, x, y, 54),
        lambda r_, x, y: D._blink(2.8)(r_, x, y, 54))
    return r


# ── professional: a real-ratio caterpillar: a slim segmented tube, small round head, prolegs, thin ink ───

P_SEGS = [(-106, -9, 5), (-93, -11, 9.5), (-73, -12.5, 13.5), (-47, -12.5, 15), (-24, -12.5, 15), (-1, -12.5, 15),
          (21, -13.5, 14.5), (39, -21, 14), (51, -34, 13.5)]
P_HEAD = (60, -48, 12.5)


def draw_professional(r):
    import dog as D
    import snake as SN
    segs = P_SEGS
    ctrl = [(x, y, 2 * rr) for x, y, rr in segs] + [(P_HEAD[0] - 2, P_HEAD[1] + 4, 2 * P_HEAD[2])]
    pts, at = SN.dense(ctrl, 6)

    def piece(pid, idx):
        i0, i1 = idx[0], idx[-1]
        a = max(0, at[i0] - (3 if i0 == 0 else 2))
        b = min(len(pts) - 1, at[i1] + (3 if pid == "neck" else 6))
        if pid == "neck":  # reaches well back into the hips so a lowered front never opens a notch
            a = max(0, at[i0] - 8)
        seg = [list(q) for q in pts[a:b + 1]]
        r.poly(SN.band(seg), "$body")
        for i in idx:
            x, y, rr = segs[i]
            if i in LEGS or i in (1, 3, 5):
                r.capsule((x + 2, y + rr - 2), (x + 3, y + rr + 2.5), 3.6, 3.0, "$body")
        r.poly(SN.band(seg[1:-1], k0=0.55, k1=0.95, side=1), "$body.shade", **NONE)
        for i in idx:
            x, y, rr = segs[i]
            if i > 0:
                r.ellipse(x - rr * 0.68, y - rr * 0.05, 1.4, rr * 0.7, "$body.shade", **NONE)
            if 0 < i < 8:
                r.ellipse(x, y + rr * 0.12, 2.6, 2.2, "$spot", **NONE)
            if pid == "hips":
                r.ellipse(x, y - rr * 0.62, rr * 0.45, 1.5, "$body.light", **NONE)
    hj = body(r, segs, P_HEAD, piece)
    hx, hy, hr = P_HEAD
    part(r, "antenna_l", (hx - 4, hy - hr + 3)).capsule((hx - 4, hy - hr + 3), (hx - 12, hy - hr - 12), 1.8, 1.4,
                                                         "$body.shade")
    r.circle(hx - 12.5, hy - hr - 13.5, 2.6, "$body.shade").circle(hx - 12.5, hy - hr - 13.5, 1.7, "$tip", **NONE)
    head = _facets(hx, hy, hr * 1.02, hr, 24, 0)
    part(r, "head", hj).poly(head, "$head", smooth=True)
    r.poly(even([[hx - hr * 0.2, hy + hr * 0.95], [hx + hr * 0.6, hy + hr * 0.75], [hx + hr * 0.95, hy + hr * 0.2],
                 [hx + hr * 0.7, hy + hr * 0.55]], 2), "$head.shade", smooth=True, **NONE)
    r.ellipse(hx - 4, hy - hr * 0.62, 4.2, 1.4, "$head.light", rotate=-20, **NONE)
    r.capsule((hx + 1, hy - hr + 2), (hx + 4, hy - hr - 13), 1.9, 1.5, "$head")
    r.circle(hx + 4.3, hy - hr - 14.5, 2.8, "$head").circle(hx + 4.3, hy - hr - 14.5, 1.8, "$tip", **NONE)
    r.line([[hx + 12, hy + 5], [hx + 6, hy + 7]], "$line", 1.6)
    eye(r, (hx + 5.5, hy - 2.5), lambda r_, x, y: D._eye_oval(r_, x, y, 40),
        lambda r_, x, y: D._blink(1.8)(r_, x, y, 30))
    return r


COLOURS = {
    "rounded": {"body": "#5cc46a", "spot": "#ffd23f", "tip": "#4a4f5a", "eye": "#2b2118", "line": "#1f4a24"},
    "simple": {"body": "#5cc46a", "spot": "#ffd23f", "tip": "#4a4f5a", "eye": "#2b2118", "line": "#357a40"},
    "professional": {"body": "#6aa84f", "head": "#4e9a58", "spot": "#e2b843", "tip": "#4a4f5a",
                     "eye": "#262b33", "line": "#26421c"},
}
VARIANTS = {
    "rounded": {"brown": {"body": "#c98a4b", "line": "#4a2a12"}},
    "simple": {"brown": {"body": "#c98a4b", "line": "#7a4e24"}},
    "professional": {"brown": {"body": "#a8724a", "head": "#975f3c", "line": "#3c2618"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE = {"rounded": {"h": 2.2, "w": 3.2}, "simple": {"h": 2.2, "w": 3.2}, "professional": {"h": 1.5, "w": 3.4}}


def _build_body(style: str) -> Rig:
    r = Rig("Bug", "snake", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE[style], **META)
    r = DRAW[style](r)
    states(r)
    for name, cols in VARIANTS[style].items():
        r.variant("colour", name, colours=cols)
    r.ground()
    r.data["gait"] = "slither"
    r.data["description"] = (f"{style.capitalize()} green caterpillar (bug) with yellow side spots and short legs, "
                             "front raised, side view facing right; crawls (slither), lowers its front to graze "
                             "(states up / down), blinks, talks.")
    return r


def build(style: str) -> Rig:
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "bug"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bug-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
