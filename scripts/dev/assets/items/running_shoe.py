#!/usr/bin/env python3
""""running shoe" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) = the near (right) shoe, shoe_l = the far (left) shoe behind it, the same in
  every style (nothing moves on its own);
- ``PROPS``: per style the shoe's length, heel / toe heights and sole thickness;
- ``draw_<style>(r, P)``: that style's side construction (one shoe); ``front_<style>``: one shoe toe-on;
- ``build(style)``: skeleton + drawings + views / states + metadata.

    python scripts/dev/assets/items/running_shoe.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/running_shoe.py --style simple --save

A pair of blue trainers. Side view: the near (right) shoe, toe to the right (the way a person rig faces), the far
(left) shoe set back behind it in the shade tones, its heel and collar peeking out. Front view: both shoes toe-on,
side by side. Blue mesh upper, thick white midsole (higher at the heel), grey outsole, white laces across the
instep, an orange side stripe, the collar opening in the shade tone. Rounded = one soft toy hull with the sole and
stripe laid on; simple = straight-sided card cut with small corners and one straight chord shade; professional =
a real-ratio trainer (heel counter, tongue, toe spring, tread notches), hard shade along the lower upper and one
gloss streak on the toe box.

Worn: the pair's spacing matches the style's person (its feet in the side and front views, read from the person
pack), so attach {"to": <person>} alone (asset.wear: the near shoe's sole centre on foot_r bottom) covers both
feet while the person stands. Walking feet part: then attach one copy per foot in state "one" (the far shoe
hidden): {"attach": {"to": <person>, "part": "foot_l"}, "state": "one"} and the same on foot_r.

Rig coords: y down, ground at y 0, x 0 under the pair centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, fillet, in_px, shade_split, soft, spline  # noqa: E402

META = dict(id="running_shoe", name="running shoe", emoji="1F45F", group="objects", subgroup="clothing",
            tags=["running shoe", "shoe", "trainer", "sneaker", "athletic shoe", "footwear", "clothing", "sport",
                  "running", "wearable", "pair"],
            kind="object", template="object_rigid", drawn="side", main="upper", tier=1,
            aliases=["sneaker", "trainer", "athletic shoe", "tennis shoe"])
REAL_L = 29.0

SKELETON = {"body": (None, 0), "shoe_l": ("body", -1)}

PROPS = {
    "rounded": {"L": 112, "sh": 34, "st": 22},
    "simple": {"L": 114, "heel": 88, "tongue": 100, "toe": 34, "sh": 30, "st": 20},
    "professional": {"L": 118, "heel": 80, "tongue": 92, "toe": 26, "sh": 24, "st": 14},
}

COLOURS = {
    "rounded": {"upper": "#3d8bff", "sole": "#fff3dc", "stripe": "#ff7a2e", "lace": "#ffffff",
                "line": "#143468"},
    "simple": {"upper": "#3d8bff", "sole": "#fff3dc", "stripe": "#ff9a2e", "lace": "#ffffff",
               "line": "#1f4f9c"},
    "professional": {"upper": "#3a7cc4", "sole": "#f4f2ec", "outsole": "#9b9ea3", "stripe": "#d9843a",
                     "lace": "#ffffff", "line": "#1a3858", "gloss": "#ffffff"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


FAR = {"$upper": "$upper.shade", "$sole": "$sole.shade", "$outsole": "$outsole.shade", "$stripe": "$stripe.shade",
       "$lace": "$lace.shade"}
SHOE_COVER = {"rounded": 1.4, "simple": 1.4, "professional": 1.6}
FRONT_W = 1.15
STANCE = {"rounded": {"side": -9.92, "front": 17.57}, "simple": {"side": -11.67, "front": 32.69},
          "professional": {"side": -15.79, "front": 42.32}}


def person_feet(style):
    """The style's pack person, measured the way attach measures it (its rest pose; the front view baked): per view
    the foot_r width attach fits to, the foot_r -> foot_l step (STANCE: as a scene stands it) and how far the foot_r
    attach point sits above the sole (a poly foot's "bottom" point can land on its top edge), in the person's px."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import rigs as R
    rig = AS.pack_rig(f"{style}/person")
    out = {}
    for view in ("side", "front"):
        b = AS.bake(rig, rig["views"]["front"], "running_shoe", view="front")[0] if view == "front" else rig
        T = R.pose_transforms(b, {})
        got = {}
        for f in ("foot_r", "foot_l"):
            p = AT.find_part(b, f)
            x, y = R.apply(T[p["id"]], *AT.part_point(b, p, "bottom"))
            sole = max(R.apply(T[p["id"]], *q)[1] for pts, _c in R._all_points(p["drawing"]) for q in pts)
            got[f] = (x, y, sole, AT.width(b, p))
        r_, l_ = got["foot_r"], got["foot_l"]
        out[view] = {"w": r_[3], "step": STANCE[style][view], "lift": r_[2] - r_[1]}
    return out


def far_copy(shapes, dx):
    """The near shoe's shapes moved dx and every fill one tone down (the far shoe); gloss dropped."""
    out = []
    for sh in shapes:
        if sh.get("fill") == "$gloss":
            continue
        q = __import__("outis_anim")._moved(sh, dx, 0.0)
        q["fill"] = FAR.get(q.get("fill"), q.get("fill"))
        out.append(q)
    return out


def lace_bars(a, b, n, inset, turn=35.0, t0=0.14, t1=0.66):
    """n lace centres along the instep edge a -> b (heel side to toe side), ``inset`` px into the shoe, each with
    its bar direction (unit): the edge direction turned ``turn`` degrees down."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy)
    ux, uy = dx / d, dy / d
    nx, ny = -uy, ux
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    bx, by = ux * c - uy * s, ux * s + uy * c
    out = []
    for i in range(n):
        t = t0 + (t1 - t0) * i / max(1, n - 1)
        out.append((a[0] + dx * t + nx * inset, a[1] + dy * t + ny * inset, bx, by))
    return out


def band_cut(pts, y_heel, y_toe, L, below=True):
    """pts clipped under (or over) the straight line from (-L, y_heel) to (L, y_toe)."""
    k = (y_toe - y_heel) / (2 * L)
    a, b = (-3 * L, y_heel - 2 * L * k), (3 * L, y_toe + 2 * L * k)
    win = [a, b, (3 * L, 80), (-3 * L, 80)] if below else [a, b, (3 * L, -400), (-3 * L, -400)]
    return clip(pts, win)


def draw_rounded(r, P):
    L, sh, st = P["L"], P["sh"], P["st"]
    r.ellipse(-0.5 * L, -54, 0.5 * L + 2, 44, "$upper", rotate=-6)
    r.circle(-0.47 * L, -88, 17, "$upper")
    r.ellipse(0.08 * L, -44, 0.6 * L, 30, "$upper", rotate=14)
    r.ellipse(0.64 * L, -26, 0.4 * L, 21, "$upper")
    sole = soft([(-L - 4, -sh), (L + 4, -st), (L + 8, -9), (L - 6, 0), (-L + 6, 0), (-L - 8, -12)],
                [14, 12, 10, 10, 10, 14], 40)
    r.poly(sole, "$sole", smooth=True)
    stripe = soft([(-0.84 * L, -sh - 8), (-0.12 * L, -60), (0.04 * L, -56), (-0.04 * L, -46),
                   (-0.58 * L, -sh - 6)], [4, 8, 8, 8, 4], 26)
    r.poly(stripe, "$stripe", stroke="none", smooth=True)
    r.ellipse(-0.62 * L, -88, 16, 7, "$upper.shade", rotate=-10, stroke="none")
    for x, y, bx, by in lace_bars((-0.36 * L, -100), (0.34 * L, -58), 3, 13, 40):
        r.capsule((x - bx * 7, y - by * 7), (x + bx * 7, y + by * 7), 4.8, fill="$lace", stroke="none")


def draw_simple(r, P):
    L, H, T, sh, st = P["L"], P["heel"], P["tongue"], P["sh"], P["st"]
    upper = fillet([(-L + 2, -sh + 4), (-L - 2, -0.72 * H), (-L + 8, -H), (-0.68 * L, -0.9 * H),
                    (-0.62 * L, -T), (-0.44 * L, -T), (-0.4 * L, -0.86 * T), (0.32 * L, -0.5 * T),
                    (0.78 * L, -P["toe"] - 6), (L + 2, -P["toe"] + 6), (L + 4, -st + 4)],
                   [0, 4, 4, 3, 3, 3, 3, 6, 6, 5, 0], 3)
    r.poly(upper, "$upper")
    _l, dark = shade_split(upper, (-0.3 * L, -sh + 6), (L + 10, -0.66 * T), least=6)
    if dark:
        r.poly(dark, "$upper.shade", stroke="none")
    sole = fillet([(-L - 3, -sh), (L + 6, -st), (L + 4, -7), (L - 6, 0), (-L + 3, 0), (-L - 6, -9)],
                  [3, 3, 4, 3, 3, 3], 3)
    r.poly(sole, "$sole")
    _l2, sd = shade_split(sole, (0.1 * L, 2), (L + 10, -st + 2), least=4)
    if sd:
        r.poly(sd, "$sole.shade", stroke="none")
    stripe = [(-0.86 * L, -sh - 6), (-0.12 * L, -0.55 * T), (0.0, -0.49 * T), (-0.62 * L, -sh - 5)]
    r.poly(stripe, "$stripe", stroke="none")
    r.poly([(-0.9 * L, -0.87 * H), (-0.82 * L, -0.93 * H), (-0.7 * L, -0.85 * H), (-0.66 * L, -0.79 * H),
            (-0.86 * L, -0.8 * H)], "$upper.shade", stroke="none")
    for x, y, bx, by in lace_bars((-0.4 * L, -0.86 * T), (0.32 * L, -0.5 * T), 3, 12, 40):
        vx, vy = -by * 3.5, bx * 3.5
        r.poly([(x - bx * 9 + vx, y - by * 9 + vy), (x + bx * 9 + vx, y + by * 9 + vy),
                (x + bx * 9 - vx, y + by * 9 - vy), (x - bx * 9 - vx, y - by * 9 - vy)], "$lace", stroke="none")


def draw_professional(r, P):
    L, H, T, sh, st = P["L"], P["heel"], P["tongue"], P["sh"], P["st"]
    upper = spline([(-L + 2, -sh + 4), (-L - 3, -0.6 * H), (-L + 2, -0.88 * H), (-L + 12, -H),
                    (-0.8 * L, -0.95 * H), (-0.68 * L, -0.85 * H), (-0.57 * L, -0.92 * T), (-0.48 * L, -T),
                    (-0.41 * L, -0.95 * T), (-0.2 * L, -0.74 * T), (0.2 * L, -0.53 * T), (0.56 * L, -0.4 * T),
                    (0.86 * L, -P["toe"] + 2), (L, -st - 4), (L - 2, -st + 6), (0.0, -0.5 * (sh + st) + 6)], 5)
    r.poly(upper, "$upper")
    r.poly(band_cut(upper, -sh - 8, -st - 8, L), "$upper.shade", stroke="none")
    counter = clip(upper, [(-3 * L, -400), (-0.88 * L, -400), (-0.6 * L, 80), (-3 * L, 80)])
    r.poly(counter, "$upper.shade", stroke="none")
    sole = fillet([(-L - 4, -sh), (L + 4, -st), (L + 7, -9), (L - 4, 0), (-L + 4, 0), (-L - 7, -9)],
                  [3, 6, 6, 4, 3, 4], 4)
    r.poly(sole, "$sole")
    r.poly(band_cut(sole, -8, -12, L), "$outsole")
    for i in range(6):
        r.rect(-0.78 * L + i * 0.27 * L, -4.6, 8, 4.6, "$outsole.shade", stroke="none")
    stripe = spline([(-0.84 * L, -sh - 5), (-0.4 * L, -0.42 * T), (-0.06 * L, -0.57 * T),
                     (0.02 * L, -0.52 * T), (-0.3 * L, -0.34 * T), (-0.62 * L, -sh - 4)], 5)
    r.poly(stripe, "$stripe", stroke="none")
    r.ellipse(-0.77 * L, -0.82 * H, 11, 4, "$upper.shade", rotate=-6, stroke="none")
    for x, y, bx, by in lace_bars((-0.41 * L, -0.95 * T), (0.2 * L, -0.53 * T), 4, 11, 40, 0.18, 0.78):
        r.capsule((x - bx * 6, y - by * 6), (x + bx * 6, y + by * 6), 2.4, fill="$lace", stroke="none")
    g = spline([(0.4 * L, -0.46 * T + 9), (0.62 * L, -0.38 * T + 6), (0.8 * L, -P["toe"] + 6),
                (0.62 * L, -0.38 * T + 9), (0.42 * L, -0.46 * T + 12)], 4)
    r.poly(g, "$gloss", stroke="none")


def front_rounded(r, P, cx, w, h, out):
    sh = P["sh"]
    r.ellipse(cx, -0.56 * h, 0.36 * w, 0.42 * h, "$upper")
    r.ellipse(cx, -0.34 * h, 0.47 * w, 0.26 * h, "$upper")
    r.poly(soft([(cx - 0.52 * w, -sh), (cx + 0.52 * w, -sh), (cx + 0.5 * w, 0), (cx - 0.5 * w, 0)],
                [12, 12, 10, 10], 30), "$sole", smooth=True)
    r.ellipse(cx + out * 0.33 * w, -0.4 * h, 0.09 * w, 0.13 * h, "$stripe", rotate=out * 18, stroke="none")
    r.ellipse(cx, -0.9 * h, 0.2 * w, 0.06 * h, "$upper.shade", stroke="none")
    for y in (-0.7 * h, -0.56 * h):
        r.capsule((cx - 0.15 * w, y), (cx + 0.15 * w, y), 4.8, fill="$lace", stroke="none")


def front_simple(r, P, cx, w, h, out):
    sh = P["sh"]
    upper = fillet([(cx - 0.47 * w, -sh + 2), (cx - 0.49 * w, -0.4 * h), (cx - 0.3 * w, -0.74 * h),
                    (cx - 0.22 * w, -h), (cx + 0.22 * w, -h), (cx + 0.3 * w, -0.74 * h), (cx + 0.49 * w, -0.4 * h),
                    (cx + 0.47 * w, -sh + 2)], [0, 5, 4, 3, 3, 4, 5, 0], 3)
    r.poly(upper, "$upper")
    _l, dark = shade_split(upper, (cx + 0.1 * w, -h - 4), (cx + 0.5 * w, -sh), least=6)
    if dark:
        r.poly(dark, "$upper.shade", stroke="none")
    sole = fillet([(cx - 0.53 * w, -sh), (cx + 0.53 * w, -sh), (cx + 0.5 * w, 0), (cx - 0.5 * w, 0)], 3, 3)
    r.poly(sole, "$sole")
    _l2, sd = shade_split(sole, (cx + 0.2 * w, 2), (cx + 0.56 * w, -sh), least=3)
    if sd:
        r.poly(sd, "$sole.shade", stroke="none")
    x = cx + out * 0.4 * w
    r.poly([(x - out * 0.04 * w, -0.52 * h), (x + out * 0.06 * w, -0.48 * h), (x + out * 0.05 * w, -sh - 4),
            (x - out * 0.03 * w, -sh - 4)], "$stripe", stroke="none")
    r.poly([(cx - 0.18 * w, -0.94 * h), (cx + 0.18 * w, -0.94 * h), (cx + 0.14 * w, -0.86 * h),
            (cx - 0.14 * w, -0.86 * h)], "$upper.shade", stroke="none")
    for y in (-0.74 * h, -0.6 * h):
        r.rect(cx - 0.16 * w, y - 3.5, 0.32 * w, 7, "$lace", stroke="none")


def front_professional(r, P, cx, w, h, out):
    sh = P["sh"]
    upper = spline([(cx - 0.47 * w, -sh + 3), (cx - 0.49 * w, -0.3 * h), (cx - 0.42 * w, -0.52 * h),
                    (cx - 0.28 * w, -0.76 * h), (cx - 0.15 * w, -0.95 * h), (cx, -h), (cx + 0.15 * w, -0.95 * h),
                    (cx + 0.28 * w, -0.76 * h), (cx + 0.42 * w, -0.52 * h), (cx + 0.49 * w, -0.3 * h),
                    (cx + 0.47 * w, -sh + 3)], 5)
    r.poly(upper, "$upper")
    r.poly(clip(upper, [(cx - w, -sh - 10), (cx + w, -sh - 10), (cx + w, 40), (cx - w, 40)]), "$upper.shade",
           stroke="none")
    r.poly(clip(upper, [(cx + 0.22 * w, -2 * h), (cx + w, -2 * h), (cx + w, 40), (cx + 0.3 * w, 40)]),
           "$upper.shade", stroke="none")
    sole = fillet([(cx - 0.52 * w, -sh), (cx + 0.52 * w, -sh), (cx + 0.5 * w, 0), (cx - 0.5 * w, 0)], 4, 4)
    r.poly(sole, "$sole")
    r.poly(clip(sole, [(cx - w, -8), (cx + w, -8), (cx + w, 40), (cx - w, 40)]), "$outsole")
    x = cx + out * 0.38 * w
    r.poly(spline([(x, -0.5 * h), (x + out * 0.03 * w, -0.42 * h), (x + out * 0.02 * w, -sh - 4),
                   (x - out * 0.02 * w, -sh - 5)], 4), "$stripe", stroke="none")
    r.ellipse(cx, -0.92 * h, 0.13 * w, 0.05 * h, "$upper.shade", stroke="none")
    for y in (-0.8 * h, -0.69 * h, -0.58 * h):
        r.capsule((cx - 0.12 * w, y), (cx + 0.12 * w, y), 2.4, fill="$lace", stroke="none")
    r.poly(spline([(cx - 0.36 * w, -0.4 * h), (cx - 0.28 * w, -0.56 * h), (cx - 0.24 * w, -0.55 * h),
                   (cx - 0.32 * w, -0.38 * h)], 4), "$gloss", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
FRONT = {"rounded": front_rounded, "simple": front_simple, "professional": front_professional}

LOOK = {"rounded": "a pair of chunky soft toy trainers with cream soles, orange stripes and chunky laces",
        "simple": "a pair of straight-cut card trainers with cream soles, orange wedge stripes and one chord shade",
        "professional": "a pair of real-ratio trainers with white midsoles, grey treaded outsoles, heel counters, "
                        "orange stripes and a gloss streak on each toe box"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Running shoe", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.part("body", [0, 0], std="body", z=SKELETON["body"][1])
    DRAW[style](r, P)
    body = r._cur
    x0, y0, x1, _y1 = bounds(body["shapes"])
    near_l, xc, h = x1 - x0, (x0 + x1) / 2, -y0
    feet = person_feet(style)
    k_side = SHOE_COVER[style] * feet["side"]["w"] / near_l
    k_front = SHOE_COVER[style] * feet["front"]["w"] / near_l
    back = feet["side"]["step"] / k_side
    step = feet["front"]["step"] / k_front
    r.part("shoe_l", [xc + back, 0], parent=SKELETON["shoe_l"][0], z=SKELETON["shoe_l"][1])
    shoe_l = r._cur
    shoe_l["shapes"] = far_copy(body["shapes"], back)
    w = FRONT_W * feet["front"]["w"] / k_front
    side = 1 if step > 0 else -1
    r.draw("none")
    r.draw("none@front")
    r.draw("front")
    FRONT[style](r, P, xc + step / 2, w, h * 0.9, side)
    r._cur, r._into = body, "front"
    FRONT[style](r, P, xc - step / 2, w, h * 0.9, -side)
    r._into = None
    gdx, _gdy = r.ground()
    bx0, by0, bx1, by1 = bounds(r.shapes())
    cm = REAL_L / near_l
    fr = bounds([sh for q in r.data["parts"] for sh in ((q.get("swaps") or {}).get("front") or {}).get("shapes", [])])
    meta = dict(META)
    meta["size_cm"] = {"h": round(cm * (by1 - by0), 1), "w": round(cm * (bx1 - bx0), 1), "d": round(cm * (fr[2] - fr[0]), 1)}
    r.view("front", {"body": "front", "shoe_l": "front"})
    r.state("one", {"shoe_l": "none"})
    r.asset(style=style, **meta)
    lift_s, lift_f = feet["side"]["lift"] / k_side, feet["front"]["lift"] / k_front
    r.wear("foot_r", "bottom", fit=round(SHOE_COVER[style] * (bx1 - bx0) / near_l, 3), spot=(xc + gdx, round(-lift_s, 3)),
           pair=("foot_r", "foot_l"), pair_state="one")
    r.data["views"]["front"]["wear"] = {"x": in_px(round(-step / 2, 3)), "y": in_px(round(lift_s - lift_f, 3))}
    r.data["description"] = (
        f"{style.capitalize()} blue running shoes, a pair: {LOOK[style]}. Side view: the near (right) shoe, toe "
        "to the right, the far (left) shoe set back behind it in the shade tones; front view: both toe-on, side by "
        "side, spaced like the person's feet. " + r.wear_text() + " One attach puts a shoe on each foot (walks "
        "in every view); an attach with its own part (foot_r) puts the whole pair there.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "running_shoe"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"running_shoe-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
