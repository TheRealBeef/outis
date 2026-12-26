#!/usr/bin/env python3
""""syringe" (a medical syringe) in every style (rounded, simple, professional) from one shared structure (the
asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: clear barrel + finger flange + nose, the main mass), needle (thin steel, behind the
  nose), plunger (rod + thumb rest, behind the barrel: it slides), stopper (rubber, a child of the plunger drawn
  over the barrel), liquid (the medicine: its drawings are the fill states), glass (ticks, shade, gloss over the
  liquid), drop (a squirted drop at the needle tip, drawn only in the squirt state); the same in every style;
- ``PROPS``: per style the barrel length / radius, flange, needle, plunger sizes and tilt;
- ``draw_<style>(r, F, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states full / half / empty / squirt (the plunger slides along
  the axis, the liquid swaps to its level, the root drops so the lowest point stays on y 0).

    python scripts/dev/assets/items/syringe.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/syringe.py --style simple --save

Side view leaning about 40 deg like the emoji: the needle up and right, the thumb rest at the lower left on the
ground. Rounded = one chunky soft hull with a fat flange and a soft shade band, flat; simple = cut-card straight
sides, small corners, one straight chord along the axis; professional = slim real-ratio barrel, fine ticks, hard
underside shade + a white gloss streak, ribbed stopper.

Rig coords: y down, ground at y 0 (r.ground()); light from the top left. Syringe frame: u along the axis from the
thumb rest (u 0) to the needle tip, v across it (v > 0 = the lower-right side).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, fillet, shade_split, soft, in_px  # noqa: E402

LENGTH_CM = 14.0
META = dict(id="syringe", name="syringe", emoji="1F489", group="objects", subgroup="medical",
            tags=["syringe", "needle", "injection", "jab", "shot", "vaccine", "vaccination", "medicine", "doctor",
                  "nurse", "hospital", "medical", "health"],
            kind="object", template="object_rigid", drawn="side", main="barrel", tier=1,
            aliases=["hypodermic needle", "injection", "jab", "shot"])

SKELETON = {"body": (None, 0, "body"), "needle": ("body", -2, None), "plunger": ("body", -1, None),
            "liquid": ("body", 1, None), "stopper": ("plunger", 2, None), "glass": ("body", 3, None),
            "drop": ("body", 4, None)}

PROPS = {
    "rounded": {"tilt": 40, "B": 92, "R": 19, "FW": 33, "ft": 10, "nose": 13, "hr": 8, "hub": 9, "N": 38,
                "nr": 3.4, "TW": 25, "tt": 10, "rw": 8, "sw": 13, "i": 5, "s0": 0.24, "sh": 0.55, "gap": 7},
    "simple": {"tilt": 40, "B": 96, "R": 17, "FW": 31, "ft": 8, "nose": 12, "hr": 7, "hub": 9, "N": 42,
               "nr": 2.6, "TW": 23, "tt": 8, "rw": 7, "sw": 12, "i": 4.5, "s0": 0.24, "sh": 0.55, "gap": 6},
    "professional": {"tilt": 40, "B": 104, "R": 13.5, "FW": 25, "ft": 5, "nose": 11, "hr": 5.2, "hub": 9, "N": 46,
                     "nr": 1.3, "TW": 17, "tt": 5, "rw": 5, "sw": 10, "i": 3, "s0": 0.24, "sh": 0.55, "gap": 4},
}

COLOURS = {
    "rounded": {"barrel": "#c8e8ff", "liquid": "#e8443a", "plunger": "#f6f7fa", "rubber": "#4a4f5a",
                "metal": "#b8c4d2", "tick": "#1e3f66", "line": "#1e3f66"},
    "simple": {"barrel": "#c8e8ff", "liquid": "#e8443a", "plunger": "#f4f6f8", "rubber": "#4a4f5a",
               "metal": "#b8c4d2", "tick": "#3a6590", "line": "#3a6590"},
    "professional": {"barrel": "#d2e5f5", "liquid": "#c94a3f", "plunger": "#f1f2f4", "rubber": "#555a63",
                     "metal": "#c4cad1", "tick": "#3a5670", "line": "#3a5670"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def stations(P):
    """Axis stations (u px): thumb rest front, flange back, barrel front, nose end, hub end, needle tip, stopper
    at rest / half / empty."""
    B, tt, sw, i = P["B"], P["tt"], P["sw"], P["i"]
    s_empty = None
    s0 = P["s0"] * B
    s_empty_rel = B - sw - i - 1
    d_empty = s_empty_rel - s0
    b0 = tt + d_empty + P["gap"]
    b1 = b0 + B
    s_empty = b0 + s_empty_rel
    return {"tt": tt, "b0": b0, "b1": b1, "n1": b1 + P["nose"], "h1": b1 + P["nose"] + P["hub"],
            "tip": b1 + P["nose"] + P["hub"] + P["N"], "s0": b0 + s0, "sh": b0 + P["sh"] * B, "se": s_empty}


class Frame:
    """Syringe frame (u, v) -> rig px, axis tilted up to the right by ``tilt`` degrees (r.ground() centres)."""

    def __init__(self, P):
        a = math.radians(P["tilt"])
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, u, v):
        return (round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2))

    def pts(self, uv):
        return [self(u, v) for u, v in uv]

    def shift(self, d):
        """Rig px offset of a slide d px along the axis."""
        return (round(d * self.c, 2), round(-d * self.s, 2))


def part(r, F, S, pid):
    joints = {"body": ((S["b0"] + S["b1"]) / 2, 0), "needle": (S["h1"], 0), "plunger": (S["tt"], 0),
              "liquid": ((S["b0"] + S["b1"]) / 2, 0), "stopper": (S["s0"], 0),
              "glass": ((S["b0"] + S["b1"]) / 2, 0), "drop": (S["tip"], 0)}
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(F(*joints[pid])), parent=parent, std=std, z=z)


def hull_uv(P, S):
    """Barrel + flange + nose + hub outline in (u, v): lower-right side out, upper-left side back."""
    R, FW, ft, hr = P["R"], P["FW"], P["ft"], P["hr"]
    b0, b1, n1, h1 = S["b0"], S["b1"], S["n1"], S["h1"]
    half = [(b0, FW), (b0 + ft, FW), (b0 + ft, R), (b1, R), (n1, hr), (h1, hr)]
    return half + [(u, -v) for u, v in reversed(half)]


def liquid_uv(P, S, s):
    """The liquid between the stopper's front face (stopper back at s) and the barrel front."""
    R, i = P["R"], P["i"]
    return [(s + P["sw"] - 1, R - i), (S["b1"] - i * 0.6, R - i), (S["b1"] - i * 0.6, -R + i),
            (s + P["sw"] - 1, -R + i)]


def needle_uv(P, S):
    nr = P["nr"]
    return [(S["n1"] - 4, nr), (S["tip"] - nr * 3.2, nr), (S["tip"], -nr * 0.4), (S["tip"] - nr * 0.8, -nr),
            (S["n1"] - 4, -nr)]


def plunger_uv(P, S):
    """Thumb rest (a disc edge-on) and rod in one outline, the rod reaching into the barrel to the stopper."""
    TW, tt, rw = P["TW"], P["tt"], P["rw"]
    end = S["s0"] + 2
    half = [(0, TW), (tt, TW), (tt, rw), (end, rw)]
    return half + [(u, -v) for u, v in reversed(half)]


def stopper_uv(P, S, s):
    R, i, sw = P["R"], P["i"], P["sw"]
    return [(s, R - i + 0.5), (s + sw, R - i + 0.5), (s + sw, -R + i - 0.5), (s, -R + i - 0.5)]


def drop_uv(P, S):
    """A teardrop squirted off the tip, pointing back at it (clear of the tip by a few outline widths)."""
    k = P["R"] / 19.0
    u0 = S["tip"] + 9 * k
    pts = [(u0, 0)]
    for t in range(-150, 151, 30):
        a = math.radians(t)
        pts.append((u0 + 9 * k + 7 * k * math.cos(a), 7 * k * math.sin(a)))
    return [pts[0]] + sorted(pts[1:], key=lambda p: math.atan2(p[1], p[0] - u0 - 9 * k))


def ticks_uv(P, S, n, long_len, short_len, w):
    """Volume ticks from the upper-left wall: long and short in turn."""
    R, i = P["R"], P["i"]
    out = []
    for k in range(n):
        u = S["b0"] + P["ft"] + 6 + (S["b1"] - S["b0"] - P["ft"] - 14) * k / (n - 1)
        ln = long_len if k % 2 == 0 else short_len
        out.append([(u - w / 2, -R + i), (u + w / 2, -R + i), (u + w / 2, -R + i + ln), (u - w / 2, -R + i + ln)])
    return out


def add_liquid(r, F, P, S, draw_one):
    """The liquid part's drawings: plain = full (stopper at rest), half, empty (nothing), squirt (a little in)."""
    for name, s in (("plain", S["s0"]), ("half", S["sh"]), ("squirt", S["s0"] + squirt_d(P))):
        r.draw(None if name == "plain" else name)
        draw_one(liquid_uv(P, S, s))
    r.draw("empty")
    r.draw()


def squirt_d(P):
    return round(P["B"] * 0.08, 2)


def draw_rounded(r, F, P, S):
    R, i = P["R"], P["i"]
    part(r, F, S, "body")
    hull = hull_uv(P, S)
    rads = [5, 4, 3, 6, 6, 3, 3, 6, 6, 3, 4, 5]
    r.poly(soft(F.pts(hull), rads, 64), "$barrel", smooth=True)
    band = [(S["b0"] + P["ft"] + 3, R * 0.42), (S["b1"] - 3, R * 0.42), (S["b1"] - 3, R - i), (S["b0"] + P["ft"] + 3, R - i)]
    r.poly(soft(F.pts(band), 4, 24), "$barrel.shade", smooth=True, stroke="none")
    part(r, F, S, "needle")
    nr = P["nr"]
    r.capsule(F(S["n1"] - 4, 0), F(S["tip"] - nr, 0), nr, nr * 0.72, fill="$metal")
    part(r, F, S, "plunger")
    r.poly(soft(F.pts(plunger_uv(P, S)), [4, 4, 3, 0, 0, 3, 4, 4], 48), "$plunger", smooth=True)
    part(r, F, S, "liquid")

    def one(uv):
        r.poly(soft(F.pts(uv), [0, 5, 5, 0], 30), "$liquid", smooth=True, stroke="none")
        u0, u1 = uv[0][0], uv[1][0]
        if u1 - u0 > 12:
            r.poly(soft(F.pts([(u0 + 1, R * 0.42), (u1 - 3, R * 0.42), (u1 - 3, R - i), (u0 + 1, R - i)]), 3, 20),
                   "$liquid.shade", smooth=True, stroke="none")
    add_liquid(r, F, P, S, one)
    part(r, F, S, "stopper")
    r.poly(soft(F.pts(stopper_uv(P, S, S["s0"])), 4, 24), "$rubber", smooth=True, stroke="none")
    part(r, F, S, "glass")
    for t in ticks_uv(P, S, 3, R * 0.62, R * 0.4, 4.5):
        r.poly(soft(F.pts(t), 2, 12), "$tick", smooth=True, stroke="none")
    part(r, F, S, "drop")
    r.draw("drop")
    r.poly(soft(F.pts(drop_uv(P, S)), [1] + [3] * 11, 24), "$liquid", smooth=True)
    r.draw()


def _chord(r, F, uv, fill, v_cut):
    lit, dark = shade_split(F.pts(uv), F(-60, v_cut), F(400, v_cut), least=3)
    if dark:
        r.poly(dark, fill, stroke="none")


def draw_simple(r, F, P, S):
    R, i = P["R"], P["i"]
    part(r, F, S, "body")
    hull = fillet(hull_uv(P, S), [2, 2, 0, 0, 0, 1.5, 1.5, 0, 0, 0, 2, 2], 2)
    r.poly(F.pts(hull), "$barrel")
    inner = [(S["b0"] + P["ft"], R - i), (S["b1"] - 1, R - i), (S["b1"] - 1, -R + i), (S["b0"] + P["ft"], -R + i)]
    _chord(r, F, inner, "$barrel.shade", R * 0.3)
    part(r, F, S, "needle")
    r.poly(F.pts(needle_uv(P, S)), "$metal")
    part(r, F, S, "plunger")
    pl = fillet(plunger_uv(P, S), [2, 2, 0, 0, 0, 0, 2, 2], 2)
    r.poly(F.pts(pl), "$plunger")
    _chord(r, F, [(0, P["TW"]), (P["tt"], P["TW"]), (P["tt"], -P["TW"]), (0, -P["TW"])], "$plunger.shade", P["TW"] * 0.3)
    part(r, F, S, "liquid")

    def one(uv):
        r.poly(F.pts(uv), "$liquid", stroke="none")
        _chord(r, F, uv, "$liquid.shade", R * 0.3)
    add_liquid(r, F, P, S, one)
    part(r, F, S, "stopper")
    r.poly(F.pts(fillet(stopper_uv(P, S, S["s0"]), 1.5, 2)), "$rubber", stroke="none")
    part(r, F, S, "glass")
    for t in ticks_uv(P, S, 4, R * 0.6, R * 0.38, 4):
        r.poly(F.pts(t), "$tick", stroke="none")
    part(r, F, S, "drop")
    r.draw("drop")
    k = P["R"] / 19.0
    u0 = S["tip"] + 8 * k
    r.poly(F.pts([(u0, 0), (u0 + 8 * k, 6.5 * k), (u0 + 15 * k, 5 * k), (u0 + 17 * k, 0), (u0 + 15 * k, -5 * k),
                  (u0 + 8 * k, -6.5 * k)]), "$liquid")
    r.draw()


def draw_professional(r, F, P, S):
    R, i = P["R"], P["i"]
    part(r, F, S, "body")
    hull = fillet(hull_uv(P, S), [1.5, 1.5, 0, 0, 1, 1, 1, 1, 0, 0, 1.5, 1.5], 3)
    r.poly(F.pts(hull), "$barrel")
    r.poly(F.pts([(S["b0"] + P["ft"] + 1, R * 0.5), (S["b1"], R * 0.5), (S["n1"] - 1, P["hr"] * 0.45),
                  (S["h1"] - 0.6, P["hr"] * 0.45), (S["h1"] - 0.6, P["hr"] - 0.5), (S["n1"], P["hr"] - 0.5),
                  (S["b1"], R - 0.6), (S["b0"] + P["ft"] + 1, R - 0.6)]), "$barrel.shade", stroke="none")
    r.poly(F.pts([(S["b0"] + 0.6, P["FW"] * 0.45), (S["b0"] + P["ft"] - 0.6, P["FW"] * 0.45),
                  (S["b0"] + P["ft"] - 0.6, P["FW"] - 0.6), (S["b0"] + 0.6, P["FW"] - 0.6)]), "$barrel.shade",
           stroke="none")
    part(r, F, S, "needle")
    r.poly(F.pts(needle_uv(P, S)), "$metal")
    part(r, F, S, "plunger")
    r.poly(F.pts(fillet(plunger_uv(P, S), [1, 1, 0, 0, 0, 0, 1, 1], 2)), "$plunger")
    r.poly(F.pts([(P["tt"], P["rw"] * 0.15), (S["s0"], P["rw"] * 0.15), (S["s0"], P["rw"] * 0.15 + 1.6),
                  (P["tt"], P["rw"] * 0.15 + 1.6)]), "$plunger.shade", stroke="none")
    r.poly(F.pts([(P["tt"], P["rw"] * 0.55), (S["s0"], P["rw"] * 0.55), (S["s0"], P["rw"] - 0.5),
                  (P["tt"], P["rw"] - 0.5)]), "$plunger.shade", stroke="none")
    r.poly(F.pts([(0.5, P["TW"] * 0.45), (P["tt"] - 0.5, P["TW"] * 0.45), (P["tt"] - 0.5, P["TW"] - 0.5),
                  (0.5, P["TW"] - 0.5)]), "$plunger.shade", stroke="none")
    part(r, F, S, "liquid")

    def one(uv):
        r.poly(F.pts(fillet(uv, [0, 1.5, 1.5, 0], 2)), "$liquid", stroke="none")
        u0, u1 = uv[0][0], uv[1][0]
        r.poly(F.pts([(u0, R * 0.42), (u1, R * 0.42), (u1, R - i), (u0, R - i)]), "$liquid.shade", stroke="none")
    add_liquid(r, F, P, S, one)
    part(r, F, S, "stopper")
    s, sw = S["s0"], P["sw"]
    r.poly(F.pts(fillet(stopper_uv(P, S, s), 1.2, 2)), "$rubber", stroke="none")
    for f in (0.33, 0.66):
        u = s + sw * f
        r.poly(F.pts([(u - 0.7, R - i), (u + 0.7, R - i), (u + 0.7, -R + i), (u - 0.7, -R + i)]), "$rubber.shade",
               stroke="none")
    part(r, F, S, "glass")
    for t in ticks_uv(P, S, 7, R * 0.55, R * 0.32, 1.6):
        r.poly(F.pts(t), "$tick", stroke="none")
    u0, u1 = S["b0"] + P["ft"] + 8, S["b1"] - 12
    r.poly(F.pts(fillet([(u0, -R * 0.15), (u1, -R * 0.15), (u1, R * 0.08), (u0, R * 0.08)], 1.5, 2)), "#ffffff",
           stroke="none")
    part(r, F, S, "drop")
    r.draw("drop")
    k = 0.75
    u0 = S["tip"] + 6
    pts = [(u0, 0)] + [(u0 + 8 * k + 6 * k * math.cos(math.radians(t)), 6 * k * math.sin(math.radians(t)))
                       for t in range(-140, 141, 20)]
    r.poly(F.pts(fillet(pts, [0.5] + [0] * (len(pts) - 1), 2)), "$liquid")
    r.draw()


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky soft barrel with a fat flange and a soft shade band",
        "simple": "a cut-card straight barrel with a straight-chord shade",
        "professional": "a slim barrel with fine ticks, a ribbed stopper, a hard shade and a gloss streak"}


def _lowest(parts, which):
    b = bounds([sh for p in parts if p["id"] in which for sh in p.get("shapes") or []])
    return b[3] if b else -1e9


def build(style: str) -> Rig:
    P = PROPS[style]
    F = Frame(P)
    S = stations(P)
    r = Rig("Syringe", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, F, P, S)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = LENGTH_CM / S["tip"]
    meta = dict(META)
    meta["size_cm"] = {"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": round(2 * P["FW"] * k, 1)}
    r.asset(style=style, **meta)
    r.view("side", {})
    parts = r.data["parts"]
    rest = _lowest(parts, {"body", "needle", "plunger", "stopper", "liquid", "glass"})
    still = _lowest(parts, {"body", "needle", "liquid", "glass"})
    plunger = _lowest(parts, {"plunger", "stopper"})
    for name, d, liquid, drop in (("full", 0.0, "plain", "plain"), ("half", S["sh"] - S["s0"], "half", "plain"),
                                  ("empty", S["se"] - S["s0"], "empty", "plain"),
                                  ("squirt", squirt_d(P), "squirt", "drop")):
        dx, dy = F.shift(d)
        low = max(still, plunger + dy)
        r.state(name, {"body": {"y": in_px(round(rest - low, 2))}, "plunger": {"x": in_px(dx), "y": in_px(dy)},
                       "liquid": {"swap": liquid}, "drop": {"swap": drop}})
    r.data["description"] = (f"{style.capitalize()} medical syringe, side view leaning with the needle up and right: "
                             f"{LOOK[style]}; clear light-blue barrel of red medicine, white plunger, grey rubber "
                             "stopper, silver needle. States full / half / empty (the plunger slides in) and squirt "
                             "(a drop off the needle tip). Holdable: a person holds it at hand_r (point centre).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "syringe"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"syringe-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
