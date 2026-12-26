#!/usr/bin/env python3
""""umbrella" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: shaft + J handle, the hook's bottom on y 0) + canopy (std lid, the moving piece: its
  joint on the shaft, so the fold turns about the shaft line) + prop (rain drops, state rain only), the same in
  every style;
- ``PROPS``: proportions per style (apex height, canopy radius / dome depth, rim tilt, ribs, shaft and hook);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (open, closed, rain, on_ground).

    python scripts/dev/assets/items/umbrella.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/umbrella.py --style simple --save

Drawn three_quarter: the canopy seen a little from below its rim (front rib tips lower than the back ones); side
view = the rim edge-on. Closing folds the canopy about the shaft (scale_x 1 -> -k): the open dome narrows to
edge-on, then the furled drawing (pre-stretched by 1 / k, mirrored) takes over and narrows to the slim furled
cone, so the swap happens at the edge-on crossing (no snap). on_ground = the beach-umbrella look: the shaft ends
in a spike planted on the ground (hook gone), canopy open.
Rig coords: y down, ground at y 0, x 0 on the shaft; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="umbrella", name="umbrella", emoji="2602 FE0F", group="travel_places", subgroup="sky & weather",
            tags=["umbrella", "rain", "weather", "parasol", "beach umbrella"], kind="object",
            template="object_hinged", size_cm={"h": 85}, drawn="three_quarter", main="canopy", tier=1,
            aliases=["brolly", "parasol", "beach umbrella", "umbrella with rain drops"])

SKELETON = {"body": (None, 0), "canopy": ("body", 1), "prop": ("body", 3)}

PROPS = {
    "rounded": {"top": -150, "R": 84, "D": 66, "e": 13, "ribs": 6, "sc": 10, "sw": 9, "hr": 15, "hw": 12,
                "grip": 30, "gw": 15, "fin": 11, "L": 84, "fw": 15, "k": 0.18},
    "simple": {"top": -158, "R": 88, "D": 58, "e": 11, "ribs": 8, "sc": 9, "sw": 7, "hr": 14, "hw": 10,
               "grip": 30, "gw": 12, "fin": 10, "L": 92, "fw": 13, "k": 0.15},
    "professional": {"top": -168, "R": 96, "D": 50, "e": 10, "ribs": 8, "sc": 7, "sw": 4.5, "hr": 13, "hw": 7,
                     "grip": 34, "gw": 9, "fin": 9, "L": 100, "fw": 11, "k": 0.12},
}

TILT = {"three_quarter": 1.0, "side": 0.0}


def joints(P):
    return {"body": (0.0, -P["hr"] * 2), "canopy": (0.0, P["top"] + P["D"]), "prop": (0.0, P["top"] + P["D"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"body": "body", "canopy": "lid", "prop": "prop"}[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def dome(P, th, t, tilt=1.0):
    """Point on the canopy: th = round angle (0 = right, 90 = front), t = 0 apex .. 1 rim."""
    rho = P["R"] * math.sin(t * math.pi / 2)
    y = P["top"] + P["D"] * (1 - math.cos(t * math.pi / 2))
    return [round(rho * math.cos(math.radians(th)), 2),
            round(y + tilt * P["e"] * (rho / P["R"]) * math.sin(math.radians(th)), 2)]


def tips(P):
    """Visible rib tip angles, right to left (front half: 0 .. 180)."""
    n = P["ribs"]
    return [180.0 * i / (n // 2) for i in range(n // 2 + 1)]


def outline(P, tilt=1.0, meridian=12, lobe=8, flat=False):
    """The canopy silhouette: left meridian up to the apex, right meridian down to the right rib tip, then the
    scalloped rim back left (each lobe rises sc between its rib tips)."""
    pts = [dome(P, 180, 1 - i / meridian, tilt) for i in range(meridian)]
    pts += [dome(P, 0, i / meridian, tilt) for i in range(meridian + 1)]
    ang = tips(P)
    for a0, a1 in zip(ang, ang[1:]):
        for j in range(1, lobe + 1):
            f = j / lobe
            th = a0 + (a1 - a0) * f
            rise = P["sc"] * (math.sin(math.pi * f) if not flat else (1 - abs(2 * f - 1)))
            x, y = dome(P, th, 1, tilt)
            pts.append([x, round(y - rise, 2)])
    return pts[:-1]


def meridian_pts(P, th, tilt, t0=0.0, t1=1.0, n=10):
    return [dome(P, th, t0 + (t1 - t0) * i / n, tilt) for i in range(n + 1)]


def clip(pts, a, b):
    """The part of polygon pts on the left of a -> b (rig px): outis_anim.chord_split."""
    return [list(p) for p in chord_split(pts, a, b)[1]]


def inset(pts, f=0.94):
    """Shrink a shade shape towards its centre, so its smoothed edge stays inside the hull's outline band."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [[round(cx + (x - cx) * f, 2), round(cy + (y - cy) * f, 2)] for x, y in pts]


def furled_pts(P, n=8, facet=False):
    """The closed canopy as it should look (a slim cone from the apex down the shaft), pre-stretched by 1 / k
    (the closed state's scale_x -k squeezes it back; symmetric, so the mirror does not matter)."""
    top, L, fw, k = P["top"], P["L"], P["fw"], P["k"]
    prof = [(0.0, 0.0), (0.18, 0.55), (0.42, 1.0), (0.7, 0.92), (0.9, 0.62), (1.0, 0.42)] if not facet else \
        [(0.0, 0.0), (0.3, 0.85), (0.55, 1.0), (0.85, 0.7), (1.0, 0.45)]
    right = [[fw * w / k, top + L * s] for s, w in prof]
    left = [[-x, y] for x, y in right[::-1]]
    return [[round(x, 2), round(y, 2)] for x, y in right[1:] + left[:-1]] + [[0.0, round(top, 2)]]


def strap(P, w=None):
    """The furled canopy's strap band (stretched like the furled drawing), across the cone's widest part."""
    top, L, fw, k = P["top"], P["L"], P["fw"], P["k"]
    y0, h = top + L * 0.5, w or 7
    hw = fw * 0.98 / k
    return [[-hw, y0], [hw, y0], [hw * 0.96, y0 + h], [-hw * 0.96, y0 + h]]


def hook_pts(P, n=14, chamfer=False):
    """J handle: a grip down the shaft line then a hook curling right (bottom on y 0)."""
    hr, hw, grip, gw = P["hr"], P["hw"], P["grip"], P["gw"]
    cx, cy = hr, -(hr + hw / 2)
    ro, ri = hr + hw / 2, hr - hw / 2
    angs = [180 - 200 * i / n for i in range(n + 1)] if not chamfer else [180, 135, 90, 45, 0, -20]
    outer = [[cx + ro * math.cos(math.radians(a)), cy + ro * math.sin(math.radians(a))] for a in angs]
    inner = [[cx + ri * math.cos(math.radians(a)), cy + ri * math.sin(math.radians(a))] for a in angs[::-1]]
    gtop = cy - grip
    g = gw / 2
    pts = [[-g, gtop], [-g, cy]] + outer[1:] + inner[:-1] + [[g, cy], [g, gtop]]
    return [[round(x, 2), round(y, 2)] for x, y in pts]


def drops(P, kind="round"):
    """Rain drops above and beside the canopy: (x, y top, length)."""
    top, R = P["top"], P["R"]
    spots = [(-R * 0.66, top - 30, 15), (-R * 0.2, top - 46, 17), (R * 0.36, top - 36, 15), (R * 0.86, top - 12, 14),
             (-R * 1.04, top - 4, 13)]
    out = []
    for x, y, h in spots:
        w = h * 0.36
        if kind == "facet":
            out.append([[x, y], [x + w, y + h * 0.62], [x + w * 0.6, y + h], [x - w * 0.6, y + h], [x - w, y + h * 0.62]])
        else:
            pts = [[x, y]]
            for i in range(11):
                a = math.radians(-20 + 220 * i / 10)
                pts.append([x + w * math.cos(a), y + h - w + w * math.sin(a)])
            out.append([[round(a, 2), round(b, 2)] for a, b in pts])
    return out


def shaft(r, P, fill, planted=False, rad=0.0):
    """The shaft from just above the apex (finial) down to the grip, or to a ground spike when planted."""
    sw = P["sw"]
    y0 = P["top"] - 2
    y1 = -(P["hr"] + P["hw"] / 2) - P["grip"] + 3
    if planted:
        r.poly([[-sw / 2, y0], [sw / 2, y0], [sw / 2, -10], [0, 0], [-sw / 2, -10]], fill)
    elif rad:
        r.rrect(-sw / 2, y0, sw, y1 - y0, rad, fill)
    else:
        r.poly([[-sw / 2, y0], [sw / 2, y0], [sw / 2, y1], [-sw / 2, y1]], fill)


def _r_canopy(r, P, tilt):
    o = outline(P, tilt, meridian=14, lobe=10)
    r.poly(o, "$canopy", smooth=True)
    sh = clip(o, [P["R"] * 0.18, P["top"] + P["D"] + P["e"] * tilt + 4], [P["R"] * 0.98, P["top"] + P["D"] * 0.18])
    r.poly(inset(sh), "$canopy.shade", smooth=True, stroke="none")


def draw_rounded(r, J, P):
    part(r, J, "body")
    shaft(r, P, "$shaft", rad=P["sw"] / 2)
    r.circle(0, P["top"] - P["fin"] * 0.55, P["fin"] * 0.62, "$handle")
    r.poly(hook_pts(P), "$handle", smooth=True)
    r.draw("planted")
    shaft(r, P, "$shaft", planted=True)
    r.circle(0, P["top"] - P["fin"] * 0.55, P["fin"] * 0.62, "$handle")
    r.draw()
    part(r, J, "canopy")
    _r_canopy(r, P, 1.0)
    r.draw("side")
    _r_canopy(r, P, 0.0)
    for nm in ("furled", "furled@side"):
        r.draw(nm)
        f = furled_pts(P)
        r.poly(f, "$canopy", smooth=True)
        r.poly(clip(f, [P["fw"] * 0.1 / P["k"], P["top"] + P["L"]], [P["fw"] * 0.35 / P["k"], P["top"]]),
               "$canopy.shade", smooth=True, stroke="none")
        r.poly(strap(P, 8), "$strap", stroke="none")
    r.draw()
    part(r, J, "prop")
    r.draw("drops")
    for d in drops(P):
        r.poly(d, "$rain", smooth=True, stroke="none")
    r.draw()


def _s_canopy(r, P, tilt):
    o = outline(P, tilt, meridian=3, lobe=2, flat=True)
    r.poly(o, "$canopy")
    sh = clip(o, [P["R"] * 0.12, P["top"] + P["D"] + P["e"] * tilt + 6], [P["R"] * 1.02, P["top"] + P["D"] * 0.3])
    r.poly(sh, "$canopy.shade", stroke="none")


def draw_simple(r, J, P):
    part(r, J, "body")
    shaft(r, P, "$shaft")
    f = P["fin"]
    r.poly([[-3, P["top"] + 2], [3, P["top"] + 2], [2, P["top"] - f], [-2, P["top"] - f]], "$shaft")
    r.poly(hook_pts(P, chamfer=True), "$handle")
    r.draw("planted")
    shaft(r, P, "$shaft", planted=True)
    r.poly([[-3, P["top"] + 2], [3, P["top"] + 2], [2, P["top"] - f], [-2, P["top"] - f]], "$shaft")
    r.draw()
    part(r, J, "canopy")
    _s_canopy(r, P, 1.0)
    r.draw("side")
    _s_canopy(r, P, 0.0)
    for nm in ("furled", "furled@side"):
        r.draw(nm)
        fp = furled_pts(P, facet=True)
        r.poly(fp, "$canopy")
        r.poly(clip(fp, [P["fw"] * 0.05 / P["k"], P["top"] + P["L"]], [P["fw"] * 0.3 / P["k"], P["top"]]),
               "$canopy.shade", stroke="none")
        r.poly(strap(P, 7), "$strap", stroke="none")
    r.draw()
    part(r, J, "prop")
    r.draw("drops")
    for d in drops(P, "facet"):
        r.poly(d, "$rain", stroke="none")
    r.draw()


def _p_canopy(r, P, tilt):
    o = outline(P, tilt, meridian=14, lobe=8)
    r.poly(o, "$canopy", smooth=True)
    ang = tips(P)
    a0, a1 = ang[0], ang[1]
    pan = meridian_pts(P, a0, tilt)
    for j in range(1, 8):
        fth = j / 8
        x, y = dome(P, a0 + (a1 - a0) * fth, 1, tilt)
        pan.append([x, round(y - P["sc"] * math.sin(math.pi * fth), 2)])
    pan += meridian_pts(P, a1, tilt)[::-1]
    r.poly(pan, "$canopy.shade", stroke="none")
    for a in ang[2:-1]:
        m = meridian_pts(P, a, tilt, 0.08, 0.98, 8)
        w = 1.3
        r.poly([[x - w, y] for x, y in m] + [[x + w, y] for x, y in m[::-1]], "$canopy.shade", stroke="none")
    g0, g1 = dome(P, 150, 0.28, tilt), dome(P, 150, 0.62, tilt)
    g2, g3 = dome(P, 138, 0.62, tilt), dome(P, 140, 0.3, tilt)
    r.poly([g0, g1, g2, g3], "$canopy.light", smooth=True, stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body")
    shaft(r, P, "$shaft")
    f = P["fin"]
    r.poly([[-2.6, P["top"] + 2], [2.6, P["top"] + 2], [1.4, P["top"] - f], [-1.4, P["top"] - f]], "$shaft")
    r.poly(hook_pts(P, n=20), "$handle")
    r.poly([[-P["gw"] / 2 + 1.5, -(P["hr"] + P["hw"] / 2) - P["grip"] + 4], [-P["gw"] / 2 + 4.6,
            -(P["hr"] + P["hw"] / 2) - P["grip"] + 4], [-P["gw"] / 2 + 4.6, -(P["hr"] + P["hw"] / 2) - 4],
            [-P["gw"] / 2 + 1.5, -(P["hr"] + P["hw"] / 2) - 4]], "$handle.light", stroke="none")
    r.draw("planted")
    shaft(r, P, "$shaft", planted=True)
    r.poly([[-2.6, P["top"] + 2], [2.6, P["top"] + 2], [1.4, P["top"] - f], [-1.4, P["top"] - f]], "$shaft")
    r.draw()
    part(r, J, "canopy")
    _p_canopy(r, P, 1.0)
    r.draw("side")
    _p_canopy(r, P, 0.0)
    for nm in ("furled", "furled@side"):
        r.draw(nm)
        fp = furled_pts(P)
        r.poly(fp, "$canopy", smooth=True)
        r.poly(clip(fp, [P["fw"] * 0.1 / P["k"], P["top"] + P["L"]], [P["fw"] * 0.3 / P["k"], P["top"]]),
               "$canopy.shade", smooth=True, stroke="none")
        r.poly(strap(P, 6), "$strap")
    r.draw()
    part(r, J, "prop")
    r.draw("drops")
    for d in drops(P):
        r.poly(d, "$rain", smooth=True, stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"canopy": "#e8443a", "handle": "#ffd23f", "shaft": "#9aa3ad", "strap": "#fff3dc", "rain": "#3d8bff",
                "line": "#5a1410"},
    "simple": {"canopy": "#e8443a", "handle": "#c98a4b", "shaft": "#b8c4d2", "strap": "#fff3dc", "rain": "#3d8bff",
               "line": "#891710"},
    "professional": {"canopy": "#c94a3f", "handle": "#975f3c", "shaft": "#c4cad1", "strap": "#a63c33",
                     "rain": "#3a7cc4", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the umbrella: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Umbrella", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {"canopy": {"swap": "side"}})
    k = P["k"]
    sets = {
        "open": ({"swap": "plain"}, {"swap": "plain", "scale_x": 1}, {"swap": "plain"}),
        "closed": ({"swap": "plain"}, {"swap": "furled", "scale_x": -k}, {"swap": "plain"}),
        "rain": ({"swap": "plain"}, {"swap": "plain", "scale_x": 1}, {"swap": "drops"}),
        "on_ground": ({"swap": "planted"}, {"swap": "plain", "scale_x": 1}, {"swap": "plain"}),
    }
    for name, (b, c, p) in sets.items():
        r.state(name, {"body": dict(b), "canopy": dict(c), "prop": dict(p)})
        cs = dict(c, swap="side") if c["swap"] == "plain" else dict(c)
        r.state(f"{name}@side", {"body": dict(b), "canopy": cs, "prop": dict(p)})
    r.data["description"] = (f"{style.capitalize()} red umbrella, three-quarter view and side view; states open, "
                             "closed (the canopy folds round the shaft), rain (drops fall), on_ground (planted).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "umbrella"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"umbrella-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
