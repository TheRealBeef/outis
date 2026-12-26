#!/usr/bin/env python3
""""bird" (1F426) in every library style (rounded, simple, professional) from one shared structure
(Manual/Agent/Guides/Making assets): SKELETON (ids, parents, std names, z), PROPS per style, draw_<style>(r,
J, P), build(style).

Sparrow-like songbird: warm brown back and wings, pale buff breast, grey cheek (rounded only), dark eye, yellow-orange beak;
variant colour black = a blackbird with an orange beak. Side view only (bird template), facing right.

    python scripts/dev/assets/items/bird.py                       # every style: check sheets (no save)
    python scripts/dev/assets/items/bird.py --style simple --save # check, and save when the self-check is clear
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="bird", name="bird", emoji="1F426", group="animals_nature", subgroup="animal-bird",
            tags=["bird", "animal", "songbird", "sparrow"], kind="creature", template="bird",
            size_cm={"h": 11, "w": 16}, plan="perching", drawn="side", main="body", tier=1, aliases=["songbird", "sparrow"])

SKELETON = {
    "hips": (None, 0), "head": ("hips", 6), "eye_r": ("head", 9), "jaw": ("head", 8),
    "tail_1": ("hips", -6),
    "wing_l": ("hips", -8), "wing_tip_l": ("wing_l", -9),
    "wing_r": ("hips", 12), "wing_tip_r": ("wing_r", 11),
    "leg_upper_l": ("hips", -14), "leg_lower_l": ("leg_upper_l", -13), "foot_l": ("leg_lower_l", -12),
    "leg_upper_r": ("hips", 2), "leg_lower_r": ("leg_upper_r", 3), "foot_r": ("leg_lower_r", 4),
}
PROPS = {
    "rounded": {"leg": 17, "bw": 40, "bh": 30, "hr": 28, "tail": 19, "beak": 11, "far": 7, "hip": 0.1},
    "simple": {"leg": 20, "bw": 42, "bh": 27, "hr": 25, "tail": 17, "beak": 13, "far": 7, "hip": 0.1},
    "professional": {"leg": 21, "bw": 47, "bh": 25, "hr": 20, "tail": 31, "beak": 12, "far": 6, "hip": -0.65},
}


def joints(P):
    """Joint positions from the proportions: the same skeleton, stretched per style."""
    leg, bw, bh, hr = P["leg"], P["bw"], P["bh"], P["hr"]
    cy = -(leg + bh)
    hc = (bw * 0.6, cy - bh - hr * 0.35)
    J = {"hips": (0, cy), "head": (bw * 0.5, cy - bh * 0.7), "_c": (0, cy), "_hc": hc,
         "eye_r": (hc[0] + hr * 0.3, hc[1] - hr * 0.12), "jaw": (hc[0] + hr * 0.82, hc[1] + hr * 0.02),
         "tail_1": (-bw * 0.78, cy - bh * 0.1)}
    for s, dx in (("l", -P["far"]), ("r", 0)):
        J[f"wing_{s}"] = (bw * 0.34 + dx, cy - bh * 0.6)
        J[f"wing_tip_{s}"] = (-bw * 0.4 + dx, cy - bh * 0.05)
        lx = bw * 0.08 + dx
        J[f"leg_upper_{s}"] = (lx, cy + bh * P["hip"])
        J[f"_thigh_{s}"] = (lx, cy + bh * 0.55)
        J[f"leg_lower_{s}"] = (lx + 1, -leg + 2)
        J[f"foot_{s}"] = (lx + 2, -3)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def quad(x0, y0, x1, y1, w0, w1):
    """A tapered limb quad from to."""
    import math
    dx, dy = x1 - x0, y1 - y0
    n = math.hypot(dx, dy) or 1
    nx, ny = -dy / n, dx / n
    return [[x0 + nx * w0 / 2, y0 + ny * w0 / 2], [x1 + nx * w1 / 2, y1 + ny * w1 / 2],
            [x1 - nx * w1 / 2, y1 - ny * w1 / 2], [x0 - nx * w0 / 2, y0 - ny * w0 / 2]]


def body_pts(P):
    bw, bh = P["bw"], P["bh"]
    cy = -(P["leg"] + bh)
    return [[bw * 0.98, cy - bh * 0.15], [bw * 0.62, cy - bh * 0.92], [-bw * 0.2, cy - bh * 0.88],
            [-bw * 0.92, cy - bh * 0.22], [-bw * 0.62, cy + bh * 0.55], [0, cy + bh], [bw * 0.62, cy + bh * 0.68]]


def breast_pts(P):
    bw, bh = P["bw"], P["bh"]
    cy = -(P["leg"] + bh)
    return [[bw * 0.96, cy - bh * 0.3], [bw * 0.62, cy + bh * 0.66], [0, cy + bh * 0.98], [-bw * 0.4, cy + bh * 0.7],
            [-bw * 0.05, cy + bh * 0.2], [bw * 0.45, cy - bh * 0.2]]


def shard_wing(P, J):
    """simple: the folded wing and its primaries as ONE straight-sided shard, tip lying over the tail base."""
    bw, bh = P["bw"], P["bh"]
    cy = J["_c"][1]
    pts = [[0.42, -0.55], [0.08, -0.8], [-0.52, -0.6], [-1.02, -0.24], [-0.42, 0.16], [0.08, 0.3], [0.38, 0.05]]
    return [[x * bw, cy + y * bh] for x, y in pts]


def far_wing_pts(P, J):
    """The far wing as an open blade lying inside the body outline: hidden at rest, it rises above the back when
    fly / flap lift the wings (the open-wing read in flight)."""
    bw, bh = P["bw"], P["bh"]
    cy, dx = J["_c"][1], -P["far"]
    pts = [[0.42, -0.6], [0.12, -0.72], [-0.3, -0.68], [-0.64, -0.3], [-0.56, -0.3], [-0.5, -0.22], [-0.36, -0.27],
           [-0.28, -0.18], [-0.12, -0.26], [0.05, -0.2], [0.3, -0.38]]
    return [[x * bw + dx, cy + y * bh] for x, y in pts]


def spread_wing(P, J, s, kind, notch=True):
    """A long blade, round leading edge in front, feather notches on the trailing edge."""
    bw, bh = P["bw"], P["bh"]
    sx, sy = J[f"wing_{s}"]
    far = s == "l"
    ang = math.radians({"open": -112 if far else -122, "down": 100 if far else 108}[kind])
    if notch == "scallop" and kind == "open":
        ang = math.radians(-140 if far else -104)
    ln, wd = bw * (1.45 if kind == "open" else 1.4), bh * 0.95
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    lead = 1 if kind == "open" else -1
    if nx * lead < 0:
        lead = -lead
    rows = [(-0.08, 0.28), (0.25, 0.5), (0.62, 0.38), (0.92, 0.12), (1.0, -0.05)]
    if notch == "scallop":
        trail = []
        for a0, a1, depth in ((0.96, 0.64, 0.4), (0.64, 0.36, 0.34), (0.36, 0.08, 0.28)):
            for i in range(1, 9):
                t = i / 8
                a = a0 + (a1 - a0) * t
                base = -0.14 - 0.16 * (0.96 - a) / 0.88
                trail.append((a, base - depth * math.sin(math.pi * t)))
    elif notch:
        trail = [(0.86, -0.3), (0.76, -0.14), (0.64, -0.4), (0.52, -0.2), (0.38, -0.44), (0.24, -0.24),
                 (0.06, -0.36)]
    else:
        trail = [(0.8, -0.32), (0.5, -0.46), (0.15, -0.4)]
    return [[sx + ux * a * ln + nx * b * wd * lead, sy + uy * a * ln + ny * b * wd * lead] for a, b in rows + trail]


def spread(r, J, P, smooth, fill_near="$wing", notch=True):
    """The open / down drawings of both wings, empty tips while spread (the tips are in the spread blade)."""
    for s, fill in (("l", "$wing.shade"), ("r", fill_near)):
        for kind in ("open", "down"):
            _sel(r, f"wing_{s}").draw(kind).poly(spread_wing(P, J, s, kind, notch), fill, smooth=smooth)
            _sel(r, f"wing_tip_{s}").draw(kind)
    r.draw()


def _sel(r, pid):
    """Select an existing part again (later shapes / draw() go to it)."""
    r._cur = next(p for p in r.data["parts"] if p["id"] == pid)
    r._into = None
    return r


def tip_pts(P, J, s):
    """Primary feathers: a tapered blade from under the wing back to the rump."""
    bw, bh = P["bw"], P["bh"]
    tx, ty = J[f"wing_tip_{s}"]
    return [[tx + bw * 0.1, ty - bh * 0.3], [tx - bw * 0.4, ty - bh * 0.15], [tx - bw * 0.58, ty + bh * 0.04],
            [tx - bw * 0.22, ty + bh * 0.26], [tx + bw * 0.12, ty + bh * 0.25]]


def tail_pts(P, J, kind="taper"):
    """Tail from under the rump: taper = narrows to a squared tip; fan = widens to a notched, fanned tip."""
    tx, ty = J["tail_1"]
    t, bh = P["tail"], P["bh"]
    if kind == "fan":
        return [[tx + 6, ty - bh * 0.3], [tx - t * 0.55, ty - bh * 0.34], [tx - t, ty - bh * 0.46],
                [tx - t * 0.86, ty - bh * 0.16], [tx - t * 1.02, ty + bh * 0.1], [tx - t * 0.5, ty + bh * 0.16],
                [tx + 6, ty + bh * 0.3]]
    return [[tx + 6, ty - bh * 0.32], [tx - t * 0.6, ty - bh * 0.3], [tx - t, ty - bh * 0.3],
            [tx - t * 1.02, ty - bh * 0.06], [tx - t * 0.55, ty + bh * 0.02], [tx + 6, ty + bh * 0.3]]


def head_pts(P, J):
    hx, hy = J["_hc"]
    hr = P["hr"]
    return [[hx + hr * 0.95, hy + hr * 0.05], [hx + hr * 0.62, hy - hr * 0.78], [hx - hr * 0.1, hy - hr],
            [hx - hr * 0.82, hy - hr * 0.55], [hx - hr * 0.98, hy + hr * 0.2], [hx - hr * 0.45, hy + hr * 0.95],
            [hx + hr * 0.55, hy + hr * 0.82]]


def beak_pts(P, J):
    hx, hy = J["_hc"]
    hr, b = P["hr"], P["beak"]
    x0 = hx + hr * 0.78
    return [[x0, hy - hr * 0.3], [x0 + b * 0.55, hy - hr * 0.16], [x0 + b, hy + hr * 0.06], [x0 + b * 0.45, hy + hr * 0.2],
            [x0 - 1, hy + hr * 0.3]]


def legs(r, J, P, w, foot_w, smooth=False, thigh="$breast", toes=False, thigh_top=None, round_feet=False,
         thigh_w=(14, 8)):
    """Thigh (feathered, merges into the body), thin shank, toes forward and back (toes=True: thin toe quads,
    three forward and one back, instead of one foot slab; thigh_top = px above the belly line where the thigh
    starts, so a body-coloured thigh does not cover the breast)."""
    for s in ("l", "r"):
        lg = "$leg.shade" if s == "l" else "$leg"
        bd = f"{thigh}.shade" if s == "l" else thigh
        x, y = J[f"_thigh_{s}"]
        y0 = y - 8 if thigh_top is None else -P["leg"] - thigh_top
        part(r, J, f"leg_upper_{s}").poly(quad(x, y0, x + 1, -P["leg"] + 4, *thigh_w), bd, smooth=smooth)
        x, y = J[f"leg_lower_{s}"]
        if round_feet:
            part(r, J, f"leg_lower_{s}").capsule([x, y - 3], [x + 1, -3], w / 2, w * 0.42, lg)
        else:
            part(r, J, f"leg_lower_{s}").poly(quad(x, y - 3, x + 1, -2, w, w * 0.85), lg)
        x, y = J[f"foot_{s}"]
        part(r, J, f"foot_{s}")
        if round_feet:
            r.ellipse(x + 3, -foot_w / 2, 9, foot_w / 2, lg)
        elif toes:
            for ex, ey in ((x + 13, -0.4), (x + 10, 0), (x + 6, 0), (x - 7, 0)):
                r.poly(quad(x + 1, -1.6, ex, ey - 0.6, 1.9, 1.1), lg)
        else:
            r.poly([[x - 7, 0], [x - 6, -foot_w], [x + 1, -foot_w - 1.5], [x + 12, -foot_w * 0.7], [x + 13, 0]], lg)


def eye(r, J, rx, ry, glint, closed_w, iris=None):
    ex, ey = J["eye_r"]
    part(r, J, "eye_r")
    if iris:
        r.circle(ex, ey, rx, iris)
        r.circle(ex + rx * 0.1, ey, rx * 0.62, "$eye", stroke="none")
    else:
        r.ellipse(ex, ey, rx, ry, "$eye", stroke="none")
    r.circle(ex + rx * 0.35, ey - ry * 0.35, glint, "#ffffff", stroke="none")
    r.draw("closed").line([[ex - rx * 1.1, ey], [ex, ey + ry * 0.55], [ex + rx * 1.1, ey]], "$eye", closed_w)
    r.draw()


def wings(r, J, P, near, tip_near, smooth=False, fill="$body", stroke=None):
    """Far wing (open blade, hidden at rest) and the near folded wing; tips empty where tip_near is None.
    stroke "none" = the folded wing is a borderless tone patch on the body (rounded / simple)."""
    part(r, J, "wing_l").poly(far_wing_pts(P, J), "$wing.shade", smooth=smooth)
    part(r, J, "wing_tip_l")
    extra = {"stroke": stroke} if stroke else {}
    part(r, J, "wing_r").poly(near, fill, smooth=smooth, **extra)
    yield
    part(r, J, "wing_tip_r")
    if tip_near is not None:
        r.poly(tip_near, "$wing", smooth=smooth)


SIMPLE_BODY = [(0.92, -0.42), (0.5, -0.86), (-0.62, -0.62), (-0.96, -0.2), (-0.58, 0.7), (0.38, 0.94), (0.96, 0.3)]
SIMPLE_BREAST = [(0.95, -0.36), (0.96, 0.3), (0.38, 0.94), (-0.42, 0.78), (-0.08, 0.2), (0.48, -0.16)]
SIMPLE_UNDER = [(0.9, 0.37), (0.38, 0.94), (-0.42, 0.74), (0.3, 0.66)]
SIMPLE_HEAD = [(0.98, -0.12), (0.58, -0.8), (-0.12, -0.98), (-0.8, -0.62), (-0.98, 0.16), (-0.48, 0.9),
               (0.58, 0.84), (0.98, 0.32)]


def _at(pts, cx, cy, sx, sy):
    return [[cx + x * sx, cy + y * sy] for x, y in pts]


def draw_simple(r, J, P):
    bw, bh, hr = P["bw"], P["bh"], P["hr"]
    cy = J["_c"][1]
    part(r, J, "hips").poly(_at(SIMPLE_BODY, 0, cy, bw, bh), "$body")
    r.poly(_at(SIMPLE_BREAST, 0, cy, bw, bh), "$breast")
    r.poly(_at(SIMPLE_UNDER, 0, cy, bw, bh), "$breast.shade", stroke="none")
    hx, hy = J["_hc"]
    part(r, J, "head").poly(_at(SIMPLE_HEAD, hx, hy, hr, hr), "$body")
    part(r, J, "jaw").poly(beak_pts(P, J), "$beak")
    ex, ey = J["eye_r"]
    part(r, J, "eye_r").ellipse(ex, ey, hr * 0.13, hr * 0.16, "$eye", stroke="none")
    r.draw("closed").line([[ex - hr * 0.14, ey], [ex, ey + hr * 0.08], [ex + hr * 0.14, ey]], "$eye", 2.2)
    r.draw()
    part(r, J, "tail_1").poly(tail_pts(P, J), "$wing")
    g = wings(r, J, P, shard_wing(P, J), None, fill="$wing", stroke="none")
    next(g)
    next(g, None)
    legs(r, J, P, 5, 5)
    spread(r, J, P, False)


def teardrop_wing(P, J):
    """Clipart wing: round front at the shoulder, tapering back to a point, 3 feather notches on the trailing
    (lower) edge."""
    bw, bh = P["bw"], P["bh"]
    cy = J["_c"][1]
    pts = [[0.46, -0.45], [0.36, -0.72], [0.1, -0.8], [-0.25, -0.66], [-0.6, -0.38], [-0.98, -0.05],
           [-0.72, 0.02], [-0.66, 0.1], [-0.42, 0.08], [-0.36, 0.2], [-0.12, 0.17], [-0.04, 0.3], [0.22, 0.24],
           [0.42, 0.05]]
    return [[x * bw, cy + y * bh] for x, y in pts]


def draw_professional(r, J, P):
    part(r, J, "hips").poly(body_pts(P), "$body", smooth=True)
    r.poly(breast_pts(P), "$breast", smooth=True)
    part(r, J, "head").poly(head_pts(P, J), "$body", smooth=True)
    hx, hy = J["_hc"]
    hr = P["hr"]
    r.ellipse(hx - hr * 0.35, hy - hr * 0.55, hr * 0.32, hr * 0.13, "$body.light", rotate=-28, stroke="none")
    part(r, J, "jaw").poly(beak_pts(P, J), "$beak")
    eye(r, J, hr * 0.13, hr * 0.18, hr * 0.06, 2)
    part(r, J, "tail_1").poly(tail_pts(P, J), "$wing", smooth=True)
    g = wings(r, J, P, teardrop_wing(P, J), None, smooth=True, fill="$wing")
    next(g)
    next(g, None)
    legs(r, J, P, 3, 3, smooth=True, thigh="$body", thigh_top=3, toes=True, thigh_w=(10, 6))
    spread(r, J, P, True)


COLOURS = {
    "rounded": {"body": "#c98a4b", "wing": "#9c5f2c", "breast": "#fff3dc", "cheek": "#cfd4d9", "beak": "#ffb02e",
                "leg": "#d9906a", "eye": "#2b2118", "line": "#5a3418"},
    "simple": {"body": "#c98a4b", "wing": "#9c5f2c", "breast": "#fff3dc", "beak": "#ffb02e",
               "leg": "#d9906a", "eye": "#2b2118", "line": "#4a2a12"},
    "professional": {"body": "#975f3c", "wing": "#784829", "breast": "#f8efdc", "beak": "#e2b843",
                     "leg": "#d4a184", "eye": "#262b33", "line": "#52301a"},
}
BLACK = {
    "rounded": {"body": "#3b3a40", "wing": "#2c2b30", "breast": "#46454c", "cheek": "#3b3a40", "beak": "#ff9a2e",
                "leg": "#4a4f5a", "line": "#141317"},
    "simple": {"body": "#3b3a40", "wing": "#2c2b30", "breast": "#46454c", "beak": "#ff9a2e",
               "leg": "#4a4f5a", "line": "#141317"},
    "professional": {"body": "#3a3d44", "wing": "#2b2d33", "breast": "#454850",
                     "beak": "#fb8c00", "leg": "#4a4f5a", "line": "#141519"},
}
SIZE_W = {"rounded": {"w": 12}, "simple": {"w": 12}}
DRAW = {"rounded": None, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the bird: the shared skeleton and metadata, that style's drawing."""
    if style == "rounded":
        sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
        import _rounded
        return _rounded.build("bird")
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bird", "bird", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    meta = dict(META, size_cm={**META["size_cm"], **SIZE_W.get(style, {})})
    r.asset(style=style, **meta)
    DRAW[style](r, J, P)
    r.variant("colour", "black", colours=BLACK[style])
    r.data["gait"] = "hop"
    r.data["merge_outline"] = ["leg_upper_r", "wing_l", "leg_upper_l"] + (["wing_r"] if style != "professional" else [])
    r.data["description"] = (f"{style.capitalize()} sparrow-like songbird, side view facing right; "
                             "hops, flaps, flies; colour black = blackbird.")
    return r


def fly_strip(raw, n=8):
    """The fly clip at a size that stays in frame (the check sheet's fly row renders the bird "huge", so it leaves
    the tile after take-off): n frames, each cropped to bird + ground shadow."""
    from PIL import Image
    from src.gallery.visuals import asset_sheet as SH
    frames = []
    for i in range(n):
        t = 3.2 * (i + 0.5) / n
        im, _ = SH._shot(raw, t=t, beats=[{"who": SH._ID, "do": "fly"}], extra={"size": "tiny"}, wide=3.0)
        frames.append(im)
    h = max(f.height for f in frames)
    out = Image.new("RGB", (sum(f.width for f in frames) + 12 * n, h + 8), (244, 241, 235))
    x = 4
    for f in frames:
        out.paste(f, (x, h - f.height + 4), f)
        x += f.width + 12
    return out


_build_body = build


def build(style: str) -> Rig:
    sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
    import _faces
    return _faces.add(_build_body(style), style)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c", "bird"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="suffix for the sheet file names (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    rests = []
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bird-{name}-sheet{a.tag}.png"))
        rests.append(SH._shot(raw, extra={"size": "large"})[0])
        fly_strip(raw).save(os.path.join(a.out, f"bird-{name}-fly{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    from PIL import Image
    h = max(im.height for im in rests)
    grid = Image.new("RGB", (sum(im.width + 24 for im in rests) + 24, h + 24), (244, 241, 235))
    x = 24
    for im in rests:
        grid.paste(im, (x, 12 + h - im.height), im)
        x += im.width + 24
    grid.save(os.path.join(a.out, f"bird-rest-grid{a.tag}.png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
