#!/usr/bin/env python3
""""tiger" in every style (rounded, simple, professional) from one shared structure (Making assets prompt),
built on the cat builder's quadruped skeleton (paw plan: lion / tiger / wolf share these bones, so the paw
gaits retarget). Front view (every style): standing, head over a short barrel chest, each leg one whole
shape (forelegs on arm_lower, hind legs on the foot, view joint_x / joint_y), every limb root merged.

- ``SKELETON``: part ids, parents, std names, depth: the same in every style;
- ``PROPS``: proportions per style; ``joints(P)`` places the joints from them;
- ``draw_<style>(r, J, P)``: that style's shapes (side, front, blink drawings);
- ``build(style)``: skeleton + drawing + metadata + views / variants.

    python scripts/dev/assets/items/tiger.py                        # check sheets, every style (no save)
    python scripts/dev/assets/items/tiger.py --style simple --save  # check, save when the self-check is clear

Items table: orange coat, black stripes (back, face, tail rings), white belly / muzzle / cheeks, black tail tip,
amber eyes, pink nose; variant colour=white (white coat, dark grey stripes, blue eyes). A big cat: longer, heavier
body than the cat, thick legs and big paws, small round ears, a long tail hanging low with a curl at the tip.
Side view facing right, ground y 0; _r near (z > 0), _l far.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

META = dict(id="tiger", name="tiger", emoji="1F405", group="animals_nature", subgroup="animal-mammal",
            tags=["tiger", "big cat", "animal", "mammal", "wild", "jungle", "stripes"], kind="creature",
            template="quadruped", size_cm={"h": 110, "w": 190, "d": 60}, plan="paw", drawn="side", main="fur", tier=1,
            aliases=["tiger2"])

SKELETON = {
    "hips": (None, 0), "chest": ("hips", 2), "head": ("chest", 6), "eye_r": ("head", 9),
    "ear_l": ("head", 3), "ear_r": ("head", 5),
    "tail_1": ("hips", -4), "tail_2": ("tail_1", -5), "tail_3": ("tail_2", -6),
    "arm_upper_l": ("chest", -20), "arm_lower_l": ("arm_upper_l", -19), "hand_l": ("arm_lower_l", -18),
    "leg_upper_l": ("hips", -20), "leg_lower_l": ("leg_upper_l", -19), "foot_l": ("leg_lower_l", -18),
    "arm_upper_r": ("chest", -3), "arm_lower_r": ("arm_upper_r", -2), "hand_r": ("arm_lower_r", -1),
    "leg_upper_r": ("hips", 20), "leg_lower_r": ("leg_upper_r", 21), "foot_r": ("leg_lower_r", 22),
}
FRONT_Z = {"leg_upper_l": -30, "leg_upper_r": -30, "leg_lower_l": -30, "leg_lower_r": -30, "foot_l": -4,
           "foot_r": -4, "hips": -2, "arm_upper_l": 20, "arm_upper_r": 20, "arm_lower_l": 21, "arm_lower_r": 21,
           "hand_l": 22, "hand_r": 22, "ear_l": 3, "ear_r": 5, "tail_1": -10}
PROPS = {
    "rounded": {"bl": 62, "bh": 34, "leg": 20, "head": 50, "ear": 9, "tail": 44, "lw": 13, "far": 5},
    "simple": {"bl": 80, "bh": 36, "leg": 30, "head": 40, "ear": 9, "tail": 50, "lw": 15, "far": 5},
    "professional": {"bl": 100, "bh": 34, "leg": 40, "head": 32, "ear": 8, "tail": 72, "lw": 13, "far": 5},
}
X = 6
FRONT_DROP = 0.14
ZOVR = {}
PRO_Z = {"chest": -1, "leg_upper_r": -3, "leg_lower_r": -2, "foot_r": -1}
FRONT_ZOVR = {}
FRONT = {
    "rounded": {"fore": (0.155, 0.175, 0.92), "hind": (0.2, 0.22, 0.85), "chest": 0.25, "rump": 0.27, "low": 0.97,
                "bib": "bib", "tail": "curl", "shade": False},
    "simple": {"fore": (0.12, 0.155, 0.95), "hind": (0.2, 0.225, 0.85), "chest": 0.25, "rump": 0.26, "low": 0.97,
               "bib": "bib", "tail": "curl", "shade": False},
    "professional": {"fore": (0.08, 0.085, 0.95), "hind": (0.115, 0.125, 0.85), "chest": 0.21, "rump": 0.22,
                     "low": 0.6, "leg_top": 0.72, "bib": "oval", "tail": "curl", "shade": True},
}
F = dict(FRONT["simple"])


def joints(P):
    bl, bh, L, hd, T = P["bl"], P["bh"], P["leg"], P["head"], P["tail"]
    top = L + bh
    hx, hy = bl * 0.46, -(top + hd * 0.22)
    J = {"hips": (-bl * 0.22, -(L + bh * 0.5)), "chest": (bl * 0.2, -(L + bh * 0.5)),
         "head": (bl * 0.36, -(L + bh * 0.85)), "eye_r": (hx + hd * 0.22, hy - hd * 0.04),
         "ear_r": (hx + hd * 0.06, hy - hd * 0.42), "ear_l": (hx - hd * 0.24, hy - hd * 0.32), "_hx": (hx, hy)}
    t0 = (-bl * 0.5, -(L + bh * 0.8))
    J["tail_1"] = t0
    J["tail_2"] = (t0[0] - T * 0.3, t0[1] + T * 0.12)
    J["tail_3"] = (t0[0] - T * 0.52, t0[1] + T * 0.3)  # hanging low
    J["_tip"] = (t0[0] - T * 0.74, t0[1] + T * 0.16)
    for s, dx in (("l", P["far"]), ("r", 0)):
        ax, gx = bl * 0.3 + dx, -bl * 0.3 + dx
        J[f"arm_upper_{s}"] = (ax, -(L + bh * 0.4))
        J[f"arm_lower_{s}"] = (ax, -L * 0.55)
        J[f"hand_{s}"] = (ax + 1, -L * 0.18)
        J[f"leg_upper_{s}"] = (gx, -(L + bh * 0.45))
        J[f"leg_lower_{s}"] = (gx - 3, -L * 0.5)
        J[f"foot_{s}"] = (gx - 2, -L * 0.18)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=ZOVR.get(pid, z))


def quad(cx, cy, w0, w1, h):
    return [[cx - w0 / 2, cy], [cx + w0 / 2, cy], [cx + w1 / 2, cy + h], [cx - w1 / 2, cy + h]]


def seg(a, b, wa, wb, ext=3.0, tip=False):
    """A tapered piece from a to b (wa wide at a, wb at b), reaching ext past a into its parent; tip = pointed
    rounded end."""
    import math
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    px, py = -uy, ux
    a0 = (a[0] - ux * ext, a[1] - uy * ext)
    pts = [[a0[0] + px * wa / 2, a0[1] + py * wa / 2], [b[0] + px * wb / 2, b[1] + py * wb / 2]]
    if tip:
        pts.append([b[0] + ux * wb * 0.7, b[1] + uy * wb * 0.7])
    pts += [[b[0] - px * wb / 2, b[1] - py * wb / 2], [a0[0] - px * wa / 2, a0[1] - py * wa / 2]]
    return pts


FRONT_JOINTS = {}


def front_view(r):
    pose = {}
    for p in r.data["parts"]:
        if "front" in (p.get("swaps") or {}):
            pose[p["id"]] = {"swap": "front", **({"z": FRONT_ZOVR.get(p["id"], FRONT_Z.get(p["id"]))}
                                                        if p["id"] in FRONT_Z or p["id"] in FRONT_ZOVR else {})}
            if p["id"] in FRONT_JOINTS:
                jx, jy = FRONT_JOINTS[p["id"]]
                pose[p["id"]].update(joint_x=round(jx, 2), joint_y=round(jy, 2))
    return r.view("front", pose)


def back_stripes(r, P, n, smooth, x0=-0.34, step=0.14, crisp=False, depth=0.42):
    """n thin tabby stripes, each a tapered curve from the spine down the flank, leaning back (chevrons that
    follow the back), pointed at the lower end; drawn just inside the back edge, so nothing sticks out.
    crisp = straight-sided wedges (simple: cut card)."""
    bl, bh, L = P["bl"], P["bh"], P["leg"]
    for i in range(n):
        x = bl * (x0 + step * i)
        top = -(L + bh * (0.95 if x > -bl * 0.38 else 0.88))
        if crisp:
            w = bh * 0.2
            r.poly([[x - w * 0.5, top], [x + w * 0.5, top], [x - bh * 0.14, top + bh * depth]], "$stripe",
                   smooth=False, stroke="none")
            continue
        g = _spline([[x, top], [x - bh * 0.06, top + bh * depth * 0.48], [x - bh * 0.15, top + bh * depth]])
        r.poly(ribbon(g, 0, 2, lambda u: bh * 0.17 * (1 - u / 2) + 0.4, steps=6), "$stripe", smooth=smooth,
               stroke="none")


def body(r, J, P, smooth, stripes, torso=False, front="box", belly=True, blob=False):
    """torso = the hips draw the whole body (the chest sits behind it): no seam line where they overlap.
    front: "box" = standing front view; "pear" = a seated cat (narrow shoulders, wide haunches, the forelegs one
    merged pair on the chest, no outlined leg panels)."""
    bl, bh, L = P["bl"], P["bh"], P["leg"]
    fr = [[bl * 0.3, -(L + bh * 1.02)], [bl * 0.44, -(L + bh * 0.7)], [bl * 0.42, -(L + bh * 0.25)],
          [bl * 0.32, -(L - 1)], [bl * 0.12, -(L - bh * 0.16)], [-bl * 0.14, -(L - bh * 0.12)]] if torso else [[bl * 0.06, -(L + bh * 0.98)], [bl * 0.06, -(L + bh * 0.08)]]
    if blob:
        part(r, J, "hips").ellipse(-bl * 0.18, -(L + bh * 0.5), bl * 0.36, bh * 0.52, "$fur")
    else:
        part(r, J, "hips").poly([[-bl * 0.52, -(L + bh * 0.2)], [-bl * 0.55, -(L + bh * 0.82)],
                                  [-bl * 0.42, -(L + bh * 1.0)], *fr, [-bl * 0.4, -(L - 1)]], "$fur", smooth=smooth)
    if torso and belly:
        top = _spline([[-bl * 0.53, -(L + bh * 0.36)], [-bl * 0.2, -(L + bh * 0.27)], [bl * 0.12, -(L + bh * 0.25)],
                       [bl * 0.41, -(L + bh * 0.3)]])
        edge = [top(u / 4) for u in range(13)]
        r.poly([[round(x, 2), round(y, 2)] for x, y in edge] + [
            [bl * 0.415, -(L + bh * 0.25)], [bl * 0.31, -(L + 0.2)], [bl * 0.12, -(L - bh * 0.13)],
            [-bl * 0.14, -(L - bh * 0.09)], [-bl * 0.39, -(L + 0.2)], [-bl * 0.51, -(L + bh * 0.22)]],
            "$fur.shade", smooth=smooth, stroke="none")
    if stripes:
        back_stripes(r, P, stripes, smooth, crisp=not smooth, depth=0.6, x0=-0.4, step=0.75 / stripes)
    r.draw("front")
    if front == "pear":
        pear_front(r, P, smooth)
    elif front == "stand":
        rw = F["rump"]
        r.poly([[X - bl * rw * 0.9, -(L - bh * 0.05)], [X - bl * rw, -(L + bh * 0.4)],
                [X - bl * rw * 0.67, -(L + bh * 0.85)], [X + bl * rw * 0.67, -(L + bh * 0.85)],
                [X + bl * rw, -(L + bh * 0.4)], [X + bl * rw * 0.9, -(L - bh * 0.05)]], "$fur", smooth=smooth)
    else:
        r.poly([[X - bl * 0.3, -L * 0.12], [X - bl * 0.31, -(L + bh * 0.4)], [X - bl * 0.22, -(L + bh * 0.8)],
                [X + bl * 0.22, -(L + bh * 0.8)], [X + bl * 0.31, -(L + bh * 0.4)], [X + bl * 0.3, -L * 0.12]],
               "$fur", smooth=smooth)
    r.draw()
    if blob:
        part(r, J, "chest").ellipse(bl * 0.17, -(L + bh * 0.56), bl * 0.3, bh * 0.5, "$fur")
        import math

        def low(x):
            ys = [cy + ry * math.sqrt(max(0.0, 1 - ((x - cx) / rx) ** 2))
                  for cx, cy, rx, ry in ((-bl * 0.18, -(L + bh * 0.5), bl * 0.36, bh * 0.52),
                                         (bl * 0.17, -(L + bh * 0.56), bl * 0.3, bh * 0.5))]
            return max(ys) - 0.6
        xs = [bl * (-0.1 + 0.035 * i) for i in range(10)]
        edge = [[x, low(x)] for x in xs]
        arc = [[x, low(x) - bh * 0.15 * math.sin(math.pi * i / 9)] for i, x in enumerate(xs)]
        r.poly([[round(x, 2), round(y, 2)] for x, y in edge + arc[::-1][1:-1]], "$fur.shade", smooth=True,
               stroke="none")
    else:
        part(r, J, "chest").poly([[-bl * 0.06, -(L + bh * 0.98)], [bl * 0.3, -(L + bh * 1.02)],
                                   [bl * 0.44, -(L + bh * 0.7)], [bl * 0.42, -(L + bh * 0.25)], [bl * 0.32, -(L - 1)],
                                   [-bl * 0.06, -(L + bh * 0.08)]], "$fur", smooth=smooth)
        if not torso:
            r.poly([[-bl * 0.13, -(L + bh * 0.2)], [bl * 0.37, -(L + bh * 0.2)], [bl * 0.33, -(L + 0.2)],
                    [bl * 0.06, -(L + 1.7)], [-bl * 0.13, -(L + 1.4)]], "$fur.shade", smooth=False, stroke="none")
    r.draw("front")
    if front == "pear":
        pear_chest(r, P, smooth)
    elif front == "stand":
        cw, lo, top = F["chest"], -L * F["low"], -(L + bh * 1.0)
        mid = (lo + top) / 2
        r.poly([[X - bl * cw * 0.8, lo], [X - bl * cw, mid], [X - bl * cw * 0.6, top], [X + bl * cw * 0.6, top],
                [X + bl * cw, mid], [X + bl * cw * 0.8, lo], [X, lo - bh * 0.1]], "$fur", smooth=smooth)
        if F["shade"]:
            low = lo + (mid - lo) * 0.12
            r.poly([[X + bl * cw * 0.62, top + bh * 0.08], [X + bl * cw * 0.97, mid], [X + bl * cw * 0.86, low],
                    [X + bl * cw * 0.78, mid]], "$fur.shade", smooth=smooth, stroke="none")
        if F["bib"] == "oval":
            r.ellipse(X, mid + bh * 0.05, bl * cw * 0.42, (lo - top) * 0.3, "$belly", stroke="none")
        else:
            r.poly([[X - bl * 0.09, -(L + bh * 0.14)], [X - bl * 0.12, -(L + bh * 0.55)], [X, -(L + bh * 0.8)],
                    [X + bl * 0.12, -(L + bh * 0.55)], [X + bl * 0.09, -(L + bh * 0.14)], [X, -(L + bh * 0.06)]],
                   "$belly", smooth=smooth, stroke="none")
    else:
        r.poly([[X - bl * 0.2, -L * 0.6], [X - bl * 0.23, -(L + bh * 0.7)], [X - bl * 0.14, -(L + bh * 1.05)],
                [X + bl * 0.14, -(L + bh * 1.05)], [X + bl * 0.23, -(L + bh * 0.7)], [X + bl * 0.2, -L * 0.6]],
               "$fur", smooth=smooth)
        r.poly([[X - bl * 0.1, -(L + bh * 0.1)], [X - bl * 0.12, -(L + bh * 0.6)], [X, -(L + bh * 0.85)],
                [X + bl * 0.12, -(L + bh * 0.6)], [X + bl * 0.1, -(L + bh * 0.1)]], "$belly", smooth=smooth,
               stroke="none")
    r.draw()


def pear_front(r, P, smooth):
    """Seated front body (hips): a pear, narrow at the shoulders, widest over the haunches near the ground, with
    a soft haunch curve each side (shade crescents, no outlined panel)."""
    bl, top = P["bl"], -(P["leg"] + P["bh"] * 0.95)
    half = [(0.27, 0), (0.335, 0.16), (0.32, 0.34), (0.25, 0.56), (0.17, 0.8), (0.13, 1.0)]
    left = [[X - bl * x, top * k] for x, k in half]
    right = [[X + bl * x, top * k] for x, k in reversed(half)]
    r.poly(left + right, "$fur", smooth=True)
    for sg in (-1, 1):
        h = [(0.26, 0.0), (0.335, 0.16), (0.32, 0.34), (0.26, 0.5), (0.2, 0.36), (0.17, 0.16), (0.135, 0.0)]
        r.poly([[X + sg * bl * x, top * k] for x, k in h], "$fur.shade", smooth=True, stroke="none")


def pear_chest(r, P, smooth):
    """Seated front chest: belly bib and the two forelegs as one merged shape down to the paws (a crease between
    them), drawn inside the pear so the body keeps one outline."""
    bl, top = P["bl"], -(P["leg"] + P["bh"] * 0.95)
    r.ellipse(X, top * 0.72, bl * 0.12, -top * 0.2, "$belly", stroke="none")
    w = bl * 0.12
    r.poly([[X - w, top * 0.5], [X - w * 1.05, top * 0.2], [X - w * 1.22, top * 0.05], [X - w * 1.1, 0],
            [X + w * 1.1, 0], [X + w * 1.22, top * 0.05], [X + w * 1.05, top * 0.2], [X + w, top * 0.5],
            [X, top * 0.56]], "$fur", smooth=True)
    g = _spline([[X, top * 0.46], [X, top * 0.2], [X, 0]])
    r.poly(ribbon(g, 0, 2, lambda u: 2.2 * min(1.0, u * 1.5) + 0.2, steps=6), "$fur.shade", smooth=True,
           stroke="none")


def muzzle(r, kind, cx, cy, hd, w, h):
    """Muzzle patch: "oval" (rounded / professional) or "cut" (simple: a flat-topped cut-card hexagon)."""
    if kind == "cut":
        r.poly([[cx - w * 0.8, cy - h * 0.7], [cx + w * 0.8, cy - h * 0.7], [cx + w * 1.05, cy + h * 0.05],
                [cx + w * 0.5, cy + h * 0.8], [cx - w * 0.5, cy + h * 0.8], [cx - w * 1.05, cy + h * 0.05]], "$belly",
               smooth=False, stroke="none")
    else:
        r.ellipse(cx, cy, w, h, "$belly", stroke="none")


def head(r, J, P, smooth, eye_kind, extra=None, drop=0.0, round_ears=False, snout="oval", snout_x=0.36,
         cheeks=False):
    """Head side + front; muzzle (snout "oval" | "cut", centre snout_x x head forward in the side view), nose,
    eyes (eye_kind dot = dot + catchlight | flat = plain dot, no catchlight | iris / oval), blink drawings, ears;
    cheeks = a blush oval under each eye (rounded's face kit)."""
    hd = P["head"]
    hx, hy = J["_hx"]
    side = [[hx - hd * 0.5, hy + hd * 0.04], [hx - hd * 0.42, hy - hd * 0.34], [hx - hd * 0.02, hy - hd * 0.46],
            [hx + hd * 0.38, hy - hd * 0.32], [hx + hd * 0.56, hy + hd * 0.02], [hx + hd * 0.5, hy + hd * 0.3],
            [hx + hd * 0.18, hy + hd * 0.46], [hx - hd * 0.34, hy + hd * 0.4]]
    part(r, J, "head").poly(side, "$fur", smooth=True)
    if cheeks:
        r.ellipse(hx + hd * 0.1, hy + hd * 0.17, hd * 0.1, hd * 0.07, "$cheek", stroke="none")
    k = snout_x / 0.36
    muzzle(r, snout, hx + hd * snout_x, hy + hd * 0.25, hd, hd * 0.2 * k, hd * 0.15 * min(1.0, k * 1.04))
    r.poly([[hx + hd * 0.47, hy + hd * 0.06], [hx + hd * 0.58, hy + hd * 0.06], [hx + hd * 0.54, hy + hd * 0.15]],
           "$nose", smooth=smooth, stroke="none")
    if extra:
        extra(r, "side", hx, hy, hd)
    hy += hd * drop
    front = [[X - hd * 0.56, hy + hd * 0.04], [X - hd * 0.46, hy - hd * 0.34], [X, hy - hd * 0.44],
             [X + hd * 0.46, hy - hd * 0.34], [X + hd * 0.56, hy + hd * 0.04], [X + hd * 0.4, hy + hd * 0.38],
             [X, hy + hd * 0.48], [X - hd * 0.4, hy + hd * 0.38]]
    r.draw("front").poly(front, "$fur", smooth=True)
    if cheeks:
        for sg in (-1, 1):
            r.ellipse(X + sg * hd * 0.33, hy + hd * 0.17, hd * 0.09, hd * 0.06, "$cheek", stroke="none")
    muzzle(r, snout, X, hy + hd * 0.26, hd, hd * 0.24, hd * 0.15)
    r.poly([[X - hd * 0.07, hy + hd * 0.12], [X + hd * 0.07, hy + hd * 0.12], [X, hy + hd * 0.2]], "$nose",
           smooth=smooth, stroke="none")
    if extra:
        extra(r, "front", X, hy, hd)
    r.draw()
    ex, ey = J["eye_r"]
    fey = ey + hd * drop
    fe = (X - hd * 0.22, X + hd * 0.22)

    def eye(x, y):
        if eye_kind == "flat":
            r.ellipse(x, y, hd * 0.065, hd * 0.085, "$eye", stroke="none")
        elif eye_kind == "dot":
            r.ellipse(x, y, hd * 0.08, hd * 0.11, "$eye", stroke="none")
            r.circle(x + hd * 0.03, y - hd * 0.045, hd * 0.05, "#ffffff", stroke="none")
        else:
            rx, ry = hd * (0.1 if eye_kind == "iris" else 0.09), hd * (0.12 if eye_kind == "iris" else 0.12)
            r.ellipse(x, y, rx, ry, "$eye", stroke="none")
            r.ellipse(x, y, rx * 0.36, ry * 0.8, "$pupil", stroke="none")
            r.circle(x + rx * 0.35, y - ry * 0.4, max(1.2, rx * 0.3), "#ffffff", stroke="none")

    def shut(x, y):
        w = hd * 0.1
        r.line([[x - w, y], [x, y + w * 0.6], [x + w, y]], "$lid", max(1.6, hd * 0.05))

    part(r, J, "eye_r")
    eye(ex, ey)
    r.draw("front")
    for e in fe:
        eye(e, fey)
    r.draw("closed")
    shut(ex, ey)
    r.draw("closed@front")
    for e in fe:
        shut(e, fey)
    r.draw()
    el = P["ear"]
    for s in ("l", "r"):
        x0, y0 = J[f"ear_{s}"]
        fill = "$fur.shade" if s == "l" else "$fur"
        part(r, J, f"ear_{s}").poly([[x0 - hd * 0.19, y0 + hd * 0.12], [x0 - hd * 0.17, y0 - el * 0.85],
                                     [x0 - hd * 0.03, y0 - el], [x0 + hd * 0.13, y0 - el * 0.85],
                                     [x0 + hd * 0.17, y0 + hd * 0.08]], fill, smooth=round_ears)
        if s == "r":
            r.poly([[x0 - hd * 0.1, y0 + hd * 0.08], [x0 - hd * 0.09, y0 - el * 0.35], [x0 - hd * 0.02, y0 - el * 0.6],
                    [x0 + hd * 0.06, y0 - el * 0.3], [x0 + hd * 0.08, y0 + hd * 0.06]],
                   "$inner", smooth=round_ears, stroke="none")
        sg = 1 if s == "l" else -1
        fx = X + sg * hd * 0.32
        r.draw("front").poly([[fx - sg * hd * 0.17, hy - hd * 0.36], [fx - sg * hd * 0.14, hy - hd * 0.34 - el * 0.95],
                              [fx + sg * hd * 0.04, hy - hd * 0.34 - el * 1.05],
                              [fx + sg * hd * 0.19, hy - hd * 0.3 - el * 0.9], [fx + sg * hd * 0.22, hy - hd * 0.16]],
                             "$fur", smooth=round_ears)
        r.poly([[fx - sg * hd * 0.07, hy - hd * 0.34], [fx - sg * hd * 0.04, hy - hd * 0.32 - el * 0.55],
                [fx + sg * hd * 0.06, hy - hd * 0.32 - el * 0.7], [fx + sg * hd * 0.14, hy - hd * 0.28 - el * 0.3],
                [fx + sg * hd * 0.14, hy - hd * 0.22]], "$inner", smooth=round_ears, stroke="none").draw()


def _spline(pts):
    """Catmull-Rom centre line through pts: f(u) for u in [0, len(pts) - 1] (straight past the ends)."""
    ext = [[2 * pts[0][0] - pts[1][0], 2 * pts[0][1] - pts[1][1]], *pts,
           [2 * pts[-1][0] - pts[-2][0], 2 * pts[-1][1] - pts[-2][1]]]

    def f(u):
        if u < 0:
            a, b = pts[0], pts[1]
            return [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u]
        i = min(int(u), len(pts) - 2)
        t = u - i
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        return [0.5 * (2 * p1[k] + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t ** 3) for k in (0, 1)]
    return f


def ribbon(f, u0, u1, width, steps=8, cap=False):
    import math
    us = [u0 + (u1 - u0) * k / steps for k in range(steps + 1)]
    left, right = [], []
    for u in us:
        a, b = f(u - 0.01), f(u + 0.01)
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1.0
        px, py = -dy / n, dx / n
        c, w = f(u), width(u) / 2
        left.append([c[0] + px * w, c[1] + py * w])
        right.append([c[0] - px * w, c[1] - py * w])
    tip = []
    if cap:
        c, w = f(u1), width(u1) / 2
        a = math.atan2(left[-1][1] - c[1], left[-1][0] - c[0])
        sweep = math.atan2(right[-1][1] - c[1], right[-1][0] - c[0]) - a
        sweep = sweep - 2 * math.pi if sweep > 0 else sweep
        tip = [[c[0] + w * math.cos(a + sweep * k / 4), c[1] + w * math.sin(a + sweep * k / 4)] for k in (1, 2, 3)]
    return [[round(x, 2), round(y, 2)] for x, y in left + tip + right[::-1]]


TAIL_IDS = ("tail_1", "tail_2", "tail_3")


def tail_widths(P):
    """Tail width at its base and at the tip (the tail tapers to a soft point)."""
    return P["lw"] * 1.0, P["lw"] * 0.3


def tail_bands(r, f, width, us, smooth, k=0.86, half=0.09):
    """Dark tiger rings across the tail at centre-line positions us (inside the tail: k of its width)."""
    for u in us:
        r.poly(ribbon(f, u - half, u + half, lambda v: width(v) * k, steps=2), "$stripe", smooth=smooth,
               stroke="none")


def tail(r, J, P, smooth, ring=False, seam_discs=False, front="beside"):
    """One S-curved tail tapering to a soft tip, cut into three pieces along one smooth centre line (each piece
    reaches back into its parent along the same curve, so a bend opens no gap); seam_discs = a stroke-none disc
    at each joint over the seam (inner-line styles: no panel line across the tail). front: "beside" = the tail
    curls up beside the haunch; "wrap" = it lies round the front paws (seated front view)."""
    bl, L, bh = P["bl"], P["leg"], P["bh"]
    wb, wt = tail_widths(P)
    pts = [J["tail_1"], J["tail_2"], J["tail_3"], J["_tip"]]
    f = _spline(pts)

    def width(u):
        return wb + (wt - wb) * max(0.0, min(1.0, u / 3)) ** 0.8

    for i, pid in enumerate(TAIL_IDS):
        u0 = -0.25 if i == 0 else i - 0.22
        part(r, J, pid).poly(ribbon(f, u0, i + 1, width, cap=i == 2), "$fur", smooth=smooth)
        if seam_discs and i < 2:
            c = f(i + 1)
            r.circle(c[0], c[1], width(i + 1) * 0.42, "$fur", stroke="none")
        tail_bands(r, f, width, [i + 0.5] if i < 2 else [2.3], smooth)
        if i == 2:
            r.poly(ribbon(f, 2.62, 3, lambda u: width(u) * 0.78, steps=4, cap=True), "$stripe", smooth=smooth,
                   stroke="none")
        if i == 0:
            r.draw("front")
            if front == "wrap":
                tail_wrap(r, P, smooth)
            elif F["tail"] == "curl":
                x1 = X + bl * 0.2
                g = _spline([[x1, -L * 0.45], [x1 + bl * 0.2, -L * 0.62], [x1 + bl * 0.33, -(L + bh * 0.25)],
                             [x1 + bl * 0.27, -(L + bh * 0.72)]])
                r.poly(ribbon(g, 0, 3, lambda u: wb + (wt * 1.4 - wb) * u / 3, steps=12, cap=True), "$fur",
                       smooth=smooth)
                tail_bands(r, g, lambda u: wb + (wt * 1.4 - wb) * u / 3, [1.0, 1.9], smooth, half=0.12)
                r.poly(ribbon(g, 2.62, 3, lambda u: (wb + (wt * 1.4 - wb) * u / 3) * 0.78, steps=4, cap=True),
                       "$stripe", smooth=smooth, stroke="none")
            else:
                x1 = X + bl * 0.26
                g = _spline([[x1, -L * 0.3], [x1 + wb * 0.9, -(L + bh * 0.4)], [x1 + wb * 0.5, -(L + bh * 1.2)],
                             [x1 - wb * 0.2, -(L + bh * 1.55)]])
                r.poly(ribbon(g, 0, 3, lambda u: wb + (wt * 1.4 - wb) * u / 3, steps=12, cap=True), "$fur",
                       smooth=smooth)
                tail_bands(r, g, lambda u: wb + (wt * 1.4 - wb) * u / 3, [1.0, 1.9], smooth, half=0.12)
                if True:
                    r.poly(ribbon(g, 2.62, 3, lambda u: (wb + (wt * 1.4 - wb) * u / 3) * 0.78, steps=4, cap=True),
                           "$stripe", smooth=smooth, stroke="none")
            r.draw()
        else:
            r.draw("front").draw()


def tail_wrap(r, P, smooth):
    """Seated front view: the tail comes round the right haunch and lies over the front paws, tapering to its
    dark tip past the left paw; its lower half in shade and two tabby rings keep it apart from the same-fur
    body (no outline inside the silhouette)."""
    bl = P["bl"]
    wb, wt = tail_widths(P)
    g = _spline([[X + bl * 0.3, -wb * 0.75], [X + bl * 0.12, -wb * 0.5], [X - bl * 0.14, -wb * 0.5],
                 [X - bl * 0.37, -wb * 0.85]])

    def width(u):
        return wb * 0.9 + (wt * 1.4 - wb * 0.9) * max(0.0, u) / 3

    def low(u):
        c = g(u)
        return [c[0], c[1] + width(u) * 0.22]

    r.poly(ribbon(g, 0, 3, width, steps=16, cap=True), "$fur", smooth=smooth)
    r.poly(ribbon(low, 0, 2.62, lambda u: width(u) * 0.5, steps=12), "$fur.shade", smooth=smooth, stroke="none")
    for u in (0.75, 1.4, 2.05):
        c = g(u)
        r.ellipse(c[0], c[1], width(u) * 0.15, width(u) * 0.47, "$stripe", stroke="none")
    r.poly(ribbon(g, 2.62, 3, lambda u: width(u) * 0.8, steps=4, cap=True), "$stripe", smooth=smooth, stroke="none")


def front_leg(r, xt, yt, xb, w, shape, fill, smooth):
    """One whole front-view leg from (xt, yt) down to a paw at (xb, 0), w wide (one piece: no stacked panels).
    shape "pill" = capsule + round paw; "quad" = tapered sides + flat-bottomed block paw; "one" = smooth tapered
    leg ending in a rounded paw."""
    sx = 1 if xb >= xt else -1
    if shape == "pill":
        r.capsule([xt, yt], [xb, -w * 0.55], w * 0.5, w * 0.47, fill)
        r.ellipse(xb + sx * w * 0.08, -w * 0.4, w * 0.62, w * 0.4, fill)
        return
    h = -yt
    if shape == "quad":
        r.poly([[xt - w * 0.5, yt], [xt + w * 0.5, yt], [xb + w * 0.42, -w * 0.5], [xb + w * 0.58, -w * 0.45],
                [xb + w * 0.6, 0], [xb - w * 0.6, 0], [xb - w * 0.58, -w * 0.45], [xb - w * 0.42, -w * 0.5]],
               fill, smooth=False)
        return
    r.poly([[xt - w * 0.5, yt], [xt + w * 0.5, yt], [xb + w * 0.36, -h * 0.4], [xb + w * 0.34, -h * 0.2],
            [xb + w * 0.58, -h * 0.07], [xb + w * 0.52, 0], [xb - w * 0.52, 0], [xb - w * 0.58, -h * 0.07],
            [xb - w * 0.34, -h * 0.2], [xb - w * 0.36, -h * 0.4]], fill, smooth=True)


def legs(r, J, P, smooth, paw_r, socks=None, shape="quad", taper=1.0, seam_discs=False):
    """Four legs. Side: upper / lower / paw pieces (shape "pill" = capsules and round paws; "quad" = tapered
    quads and block paws; "one" = tapered smooth pieces). Front (standing): each foreleg one whole shape on
    arm_lower (splayed: paw wider than the shoulder), each hind leg one whole shade shape on the foot, peeking
    out behind; arm_upper / hand / leg_upper / leg_lower front drawings empty (merged parts show nothing there,
    so both sides stay alike). taper < 1 narrows the lower leg; seam_discs = a stroke-none disc over each
    piece's top edge (inner-line styles)."""
    bl, L, bh, lw = P["bl"], P["leg"], P["bh"], P["lw"]
    lo = lw * 0.9 * taper
    pill = shape == "pill"

    def disc(x, y, w, fill):
        if seam_discs:
            r.circle(x, y, w * 0.4, fill, stroke="none")

    for s in ("l", "r"):
        fill = "$fur.shade" if s == "l" else "$fur"
        sx = 1 if s == "l" else -1
        ax, ay = J[f"arm_upper_{s}"]
        lx, ly = J[f"arm_lower_{s}"]
        hx_, hy_ = J[f"hand_{s}"]
        part(r, J, f"arm_upper_{s}")
        if pill:
            r.capsule([ax, ay - 5], [lx, ly], lw * 0.55, lw * 0.5, fill)
        else:
            r.poly(quad(ax, ay - 5, lw * 1.25, lw * 0.9, -ay - L * 0.55 + 7), fill, smooth=smooth)
        r.draw("front").draw()
        part(r, J, f"arm_lower_{s}")
        if pill:
            r.capsule([lx, ly], [hx_, hy_], lw * 0.5, lw * 0.47, fill)
        else:
            r.poly(quad(lx, ly - 3, lw * 0.9, lo, ly * -1 - L * 0.18 + 4), fill, smooth=smooth)
        disc(lx, ly - 3, lw * 0.9, fill)
        (ft, fb, fw), (ht0, hb0, hw) = F["fore"], F["hind"]
        xt, yt = X + sx * bl * ft, -(L * F["leg_top"] if F.get("leg_top") else L + bh * 0.12)
        r.draw("front")
        front_leg(r, xt, yt, X + sx * bl * fb, lw * fw, shape, socks or "$fur", smooth)
        r.draw()
        FRONT_JOINTS[f"arm_lower_{s}"] = (xt, yt)
        part(r, J, f"hand_{s}")
        if pill:
            r.ellipse(hx_ + lw * 0.2, -lw * 0.4, lw * 0.68, lw * 0.4, socks or fill)
        else:
            r.rrect(hx_ - lw * 0.5, hy_ - 2, lw * 1.35, -hy_ + 2, paw_r, socks or fill)
        disc(hx_, hy_ - 2, lo, socks or fill)
        r.draw("front").draw()
        gx, gy = J[f"leg_upper_{s}"]
        part(r, J, f"leg_upper_{s}")
        if pill:
            r.ellipse(gx - 2, gy + bh * 0.18, bl * 0.17, bh * 0.4, fill, rotate=-12)
        else:
            r.poly([[gx - bl * 0.17, gy - 4], [gx + bl * 0.12, gy - 7], [gx + bl * 0.1, gy + bh * 0.45],
                    [gx + lw * 0.45, -L * 0.45], [gx - lw * 0.75, -L * 0.45], [gx - bl * 0.19, gy + bh * 0.25]], fill,
                   smooth=True)
        r.draw("front").draw()
        kx, ky = J[f"leg_lower_{s}"]
        fx, fy = J[f"foot_{s}"]
        part(r, J, f"leg_lower_{s}")
        if pill:
            r.capsule([kx, ky], [fx, fy], lw * 0.5, lw * 0.47, fill)
        else:
            r.poly(quad(kx, ky - 4, lw * 0.95, lo * 0.95, -ky - L * 0.18 + 5), fill, smooth=smooth)
        disc(kx, ky - 4, lw * 0.95, fill)
        r.draw("front").draw()
        part(r, J, f"foot_{s}")
        if pill:
            r.ellipse(fx + lw * 0.2, -lw * 0.4, lw * 0.68, lw * 0.4, socks or fill)
        else:
            r.rrect(fx - lw * 0.55, fy - 2, lw * 1.4, -fy + 2, paw_r, socks or fill)
        disc(fx, fy - 2, lo, socks or fill)
        ht, hb = (X + sx * bl * ht0, -(L + bh * 0.1)), X + sx * bl * hb0
        r.draw("front")
        front_leg(r, ht[0], ht[1], hb, lw * hw, shape, "$fur.shade", smooth)
        r.draw()
        FRONT_JOINTS[f"foot_{s}"] = ht


def draw_simple(r, J, P):
    body(r, J, P, smooth=False, stripes=5, front="stand")
    head(r, J, P, smooth=False, eye_kind="flat", drop=FRONT_DROP, snout="cut", snout_x=0.31,
         extra=tiger_face(False, sw=0.06))
    tail(r, J, P, smooth=False)
    legs(r, J, P, smooth=False, paw_r=0.9, shape="quad")


def tiger_face(smooth, gloss=False, ruff=False, brow=False, sw=0.045):
    """Tiger face markings on the head (stroke none, inside the head): forehead stripes, cheek stripes from the
    back of the head; ruff = white cheek ruff (side); brow = white spot over the eye; gloss = $fur.light streak."""
    def extra(r, view, x, y, hd):
        if view == "side":
            if ruff:
                r.ellipse(x - hd * 0.2, y + hd * 0.24, hd * 0.15, hd * 0.09, "$belly", rotate=-12, stroke="none")
            if gloss:
                r.ellipse(x - hd * 0.2, y - hd * 0.3, hd * 0.14, hd * 0.05, "$fur.light", rotate=-20, stroke="none")
            if brow:
                r.ellipse(x + hd * 0.2, y - hd * 0.19, hd * 0.08, hd * 0.045, "$belly", rotate=-10, stroke="none")
            for dx, ln in ((-hd * 0.04, 0.24), (hd * 0.12, 0.17)):
                r.poly([[x + dx - hd * sw, y - hd * 0.42], [x + dx + hd * sw, y - hd * 0.42],
                        [x + dx - hd * 0.01, y - hd * (0.42 - ln)]], "$stripe", smooth=smooth, stroke="none")
            for dy in (-hd * 0.02, hd * 0.13):
                r.poly([[x - hd * 0.44, y + dy - hd * sw * 1.2], [x - hd * 0.2, y + dy + hd * 0.01],
                        [x - hd * 0.44, y + dy + hd * sw]], "$stripe", smooth=smooth, stroke="none")
            return
        if gloss:
            r.ellipse(x - hd * 0.3, y - hd * 0.24, hd * 0.12, hd * 0.05, "$fur.light", rotate=-20, stroke="none")
        if brow:
            for sg in (-1, 1):
                r.ellipse(x + sg * hd * 0.22, y - hd * 0.19, hd * 0.075, hd * 0.04, "$belly", stroke="none")
        for dx, ln in ((-hd * 0.13, 0.15), (0.0, 0.22), (hd * 0.13, 0.15)):
            r.poly([[x + dx - hd * sw, y - hd * 0.42], [x + dx + hd * sw, y - hd * 0.42],
                    [x + dx, y - hd * (0.42 - ln)]], "$stripe", smooth=smooth, stroke="none")
        for sg in (-1, 1):
            for dy in (-hd * 0.02, hd * 0.13):
                r.poly([[x + sg * hd * 0.5, y + dy - hd * sw * 1.2], [x + sg * hd * 0.3, y + dy + hd * 0.01],
                        [x + sg * hd * 0.49, y + dy + hd * sw]], "$stripe", smooth=smooth, stroke="none")
    return extra


def draw_professional(r, J, P):
    body(r, J, P, smooth=True, stripes=6, torso=True, front="stand")
    head(r, J, P, smooth=True, eye_kind="oval", extra=tiger_face(True, gloss=True, ruff=True, brow=True),
         drop=FRONT_DROP, round_ears=True)
    tail(r, J, P, smooth=True, ring=True, seam_discs=True)
    legs(r, J, P, smooth=True, paw_r=4, shape="one", taper=0.72, seam_discs=True)


def _top(cx, cy, rx, ry, x, inset=2.0):
    """y of an ellipse's top edge at x, inset px inside."""
    import math
    return cy - ry * math.sqrt(max(0.0, 1 - ((x - cx) / rx) ** 2)) + inset


def _wedge(r, x, y, w, ln, lean=-2.0, fill="$stripe"):
    """A soft stripe wedge hanging from (x, y): w wide at the top, ln long, tip leaning back by lean."""
    r.poly([[x - w / 2, y], [x + w / 2, y], [x + lean + w * 0.12, y + ln * 0.6], [x + lean, y + ln],
            [x + lean - w * 0.12, y + ln * 0.6]], fill, smooth=True, stroke="none")


def draw_rounded() -> Rig:
    import _rounded as RD
    r = Rig("Tiger", "quadruped", line={"colour": "$line", "width": 3}, colours=COLOURS["rounded"])
    r.asset(style="rounded", **{**META, "size_cm": {"h": 110, "w": 143, "d": 60}})
    X = 6
    HIPS, CHEST, HEAD = (-16, -42, 31, 19), (12, -46, 23, 21), (31, -79, 27, 23)
    r.part("hips", [-14, -42], std="hips", z=0).ellipse(*HIPS, "$fur")
    for x in (-38, -27, -16):
        _wedge(r, x, _top(*HIPS, x), 6, 13)
    r.draw("front").ellipse(X, -40, 17, 17, "$fur").draw()
    r.part("chest", [12, -46], parent="hips", std="chest", z=2).ellipse(*CHEST, "$fur")
    _wedge(r, -3, _top(*CHEST, -3), 6, 13)
    r.ellipse(24, -40, 9, 12, "$belly", rotate=-15, stroke="none")
    r.draw("front").ellipse(X, -45, 18, 18, "$fur").ellipse(X, -39, 11, 13, "$belly", stroke="none")
    for sg in (-1, 1):
        r.poly([[X + sg * 18, -52], [X + sg * 18, -45], [X + sg * 13, -48]], "$stripe", smooth=True, stroke="none")
    r.draw()
    r.part("head", [24, -62], parent="chest", std="head", z=6).ellipse(*HEAD, "$fur")
    r.ellipse(44, -70, 12, 10, "$belly", stroke="none")
    r.ellipse(20, -68, 11, 8, "$belly", rotate=-10, stroke="none")
    r.path("M 53 -78 Q 58 -79 57 -75 Q 55 -72 53 -74 Z", "$nose", stroke="none")
    for x, ln in ((27, 10), (36, 8)):
        _wedge(r, x, _top(*HEAD, x), 5, ln, lean=-1)
    for y in (-82, -75):
        r.poly([[6, y - 2.5], [16, y + 0.5], [6, y + 2.5]], "$stripe", smooth=True, stroke="none")
    r.draw("front").ellipse(X, -79, 27, 23, "$fur")
    for sg in (-1, 1):
        r.ellipse(X + sg * 8, -68, 11, 8, "$belly", stroke="none")
    r.ellipse(X, -73, 4.5, 3.5, "$nose", stroke="none")
    for dx, ln in ((-7, 8), (0, 11), (7, 8)):
        _wedge(r, X + dx, -100, 4.5, ln, lean=0)
    for sg in (-1, 1):
        for y in (-84, -77):
            r.poly([[X + sg * 25, y - 2.5], [X + sg * 17, y + 0.5], [X + sg * 25, y + 2.5]], "$stripe",
                   smooth=True, stroke="none")
    r.draw()
    r.part("eye_r", [43, -84], parent="head", std="eye_r", z=9)
    RD.eye(r, 43, -84, 4.4, 6)
    r.draw("front")
    for ex in (X - 11, X + 11):
        RD.eye(r, ex, -83, 4.4, 6)
    r.draw("closed")
    RD.closed_eye(r, 43, -84, 4.4)
    r.draw("closed@front")
    for ex in (X - 11, X + 11):
        RD.closed_eye(r, ex, -83, 4.4)
    r.draw()
    r.part("ear_l", [14, -97], parent="head", std="ear_l", z=3).ellipse(13, -99, 7.5, 7.5, "$fur.shade")
    r.draw("front").ellipse(X + 19, -98, 8, 8, "$fur").ellipse(X + 19, -97, 4, 4, "$belly", stroke="none").draw()
    r.part("ear_r", [22, -99], parent="head", std="ear_r", z=8).ellipse(22, -100, 8, 8, "$fur")
    r.ellipse(22, -99, 4, 4, "$belly", stroke="none")
    r.draw("front").ellipse(X - 19, -98, 8, 8, "$fur").ellipse(X - 19, -97, 4, 4, "$belly", stroke="none").draw()
    # tail: three capsules hanging low behind the haunch, tapering, the tip curling up; dark rings + tip
    r.part("tail_1", [-40, -48], parent="hips", std="tail_1", z=-4).capsule([-40, -48], [-58, -40], 6.5, 6, "$fur")
    r.ellipse(-52, -42.5, 2.6, 5.4, "$stripe", rotate=-24, stroke="none")
    r.draw("front").path(f"M {X + 16} -24 Q {X + 41} -26 {X + 41} -46 Q {X + 41} -61 {X + 31} -63 "
                         f"Q {X + 24} -58 {X + 19} -48 Q {X + 17} -36 {X + 14} -34 Z", "$fur")
    r.ellipse(X + 33, -37, 6.5, 2.6, "$stripe", rotate=-10, stroke="none")
    r.ellipse(X + 31, -58, 3.5, 2.6, "$stripe", rotate=30, stroke="none").draw()
    r.part("tail_2", [-58, -40], parent="tail_1", std="tail_2", z=-5).capsule([-58, -40], [-74, -38], 6, 5.5, "$fur")
    r.ellipse(-66, -39, 2.6, 5.0, "$stripe", rotate=4, stroke="none")
    r.draw("front").draw()
    r.part("tail_3", [-74, -38], parent="tail_2", std="tail_3", z=-6).capsule([-74, -38], [-80, -54], 5.5, 4,
                                                                              "$fur")
    r.circle(-79.6, -53.5, 3.2, "$stripe", stroke="none")
    r.draw("front").draw()
    RD.quad_legs(r, fx=17, hx=-25, top_f=-32, top_h=-42, X=X, limb=7.2, low="$fur", paw="$fur", knee=-17,
                 thigh=(17, 15), front_sep=9.5, hind_sep=20)
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "arm_upper_r", "arm_upper_l"]
    r.variant("colour", "white", colours=WHITE["rounded"])
    r.data["gait"] = "walk"
    r.data["description"] = ("Rounded (picture-book) tiger, side view facing right; front view; walks; blinks; "
                             "colour white = white tiger.")
    return RD.views(r, "front", RD.QUAD_FRONT_Z)


COLOURS = {
    "rounded": {"fur": "#ff7a2e", "stripe": "#3a1c10", "belly": "#fff3dc", "nose": "#ff8fa3", "eye": "#2b2118",
                "line": "#5a2410"},
    "simple": {"fur": "#ff9a2e", "stripe": "#3a2416", "belly": "#fff3dc", "inner": "#fff3dc", "nose": "#ff8fa3",
               "eye": "#2b2118", "lid": "#2b2118", "line": "#994f00"},
    "professional": {"fur": "#d9843a", "stripe": "#2e2420", "belly": "#f8efdc", "inner": "#f8efdc",
                     "nose": "#c96a6a", "eye": "#e2b843", "pupil": "#262b33", "lid": "#262b33", "line": "#573417"},
}
WHITE = {
    "rounded": {"fur": "#f2f0ea", "stripe": "#4a4f5a", "belly": "#ffffff", "line": "#4a4f5a"},
    "simple": {"fur": "#f2f0ea", "stripe": "#4a4f5a", "belly": "#ffffff", "inner": "#ffffff", "line": "#5c6370"},
    "professional": {"fur": "#eceae4", "stripe": "#3a3d42", "belly": "#fbfaf6", "inner": "#fbfaf6",
                     "eye": "#5aa0d8", "line": "#4a4d52"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
DEPTH = {"simple": {"d": 90}, "professional": {"d": 75}}


def build(style: str) -> Rig:
    sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
    if style == "rounded":
        return draw_rounded()
    ZOVR.clear()
    FRONT_ZOVR.clear()
    FRONT_JOINTS.clear()
    if style == "professional":
        ZOVR.update(PRO_Z)
    F.clear()
    F.update(FRONT[style])
    P = PROPS[style]
    J = joints(P)
    r = Rig("Tiger", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **{**META, "size_cm": {**META["size_cm"], **DEPTH[style]}})
    DRAW[style](r, J, P)
    r.variant("colour", "white", colours=WHITE[style])
    r.data["gait"] = "walk"
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "arm_upper_r", "arm_upper_l"]
    r.data["description"] = (f"{style.capitalize()} tiger, side view facing right; front view; "
                             "colour white = white tiger.")
    return front_view(r)


def tail_taper_issues(raw, share=0.6):
    """Tail chain (std tail_*) check: the width over the last quarter of the last piece must be at most ``share``
    of the width over the first quarter of the first piece (a rod of even width fails). Widths are measured
    across each piece's axis (its joint to its farthest point), on the main drawing's first shape."""
    import math
    parts = [p for p in raw.get("parts") or [] if str(p.get("std") or "").startswith("tail")]
    if not parts:
        return []

    def width(p, lo, hi):
        sh = next((s for s in p.get("shapes") or [] if s.get("points")), None)
        if not sh:
            return None
        jx, jy = p["joint"]
        far = max(sh["points"], key=lambda q: math.hypot(q[0] - jx, q[1] - jy))
        n = math.hypot(far[0] - jx, far[1] - jy) or 1.0
        ux, uy = (far[0] - jx) / n, (far[1] - jy) / n
        span = [((q[0] - jx) * ux + (q[1] - jy) * uy, (q[0] - jx) * -uy + (q[1] - jy) * ux) for q in sh["points"]]
        top = max(a for a, _ in span) or 1.0
        side = [b for a, b in span if lo <= a / top <= hi]
        return max(side) - min(side) if len(side) >= 2 else None

    base, tip = width(parts[0], -1.0, 0.25), width(parts[-1], 0.75, 1.0)
    if base and tip is not None and tip > base * share:
        return [f"tail does not taper: tip {tip:.1f} wide vs base {base:.1f} (max {share:.0%})"]
    return []


_build_body = build


def build(style: str) -> Rig:
    sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
    import _faces
    r = _faces.add(_build_body(style), style)
    if style == "simple":
        for p in r.data["parts"]:
            if p["id"] == "mouth":
                for dr in [p.get("drawing") or {"shapes": p.get("shapes") or []}, *(p.get("swaps") or {}).values()]:
                    for sh in dr.get("shapes") or []:
                        if sh.get("shape") == "line":
                            sh["width"] = max(sh["width"], 1.9)
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4", "tiger"))
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        found = list(found or []) + tail_taper_issues(raw)
        sheet.save(os.path.join(a.out, f"tiger-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
