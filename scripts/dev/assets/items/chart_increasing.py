#!/usr/bin/env python3
""""chart increasing" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/chart_increasing.py                        # every style: check sheets
    python scripts/dev/assets/items/chart_increasing.py --style simple --save  # check, and save when clear

A chart card standing on its edge, seen face on (object_rigid, drawn side): white sheet with grid lines and two
axes; a red rising zigzag trend line whose arrow tip pokes out past the top right corner (the silhouette tell).
Parts: body (root, the card) and trend (the line, its own part: it sticks out of the card in another material).
Nothing moves.

Styles differ by construction: rounded = one soft hull, pill grid / axes, a fat trend line with round joins and a
soft arrow, flat; simple = cut-card block with small corners, straight bars, a mitred trend line with a sharp
arrow, one straight-chord shade on the card; professional = real ratio, silver frame round the sheet, fine grid,
slim trend line, frame underside shade + gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="chart_increasing", name="chart increasing", emoji="1F4C8", group="objects", subgroup="office",
            tags=["chart", "graph", "increasing", "growth", "trend", "up", "rising", "statistics", "office"],
            kind="object", template="object_rigid", drawn="side", main="sheet", tier=1,
            aliases=["chart", "line chart", "growth chart", "trending up"])

PANEL_CM = 30

SKELETON = {"body": (None, 0), "trend": ("body", 1)}

PROPS = {
    "rounded": {"W": 136, "H": 118, "r": 22, "lw": 15, "head": (20, 26), "grid": 3, "gw": 4.5, "aw": 7,
                "m": 18},
    "simple": {"W": 136, "H": 116, "r": 6, "lw": 12, "head": (17, 24), "grid": 3, "gw": 4, "aw": 6, "m": 16},
    "professional": {"W": 148, "H": 112, "r": 4, "lw": 7, "head": (12, 19), "grid": 4, "gw": 2, "aw": 3,
                     "m": 16, "frame": 7},
}
TREND = [(0.0, 0.08), (0.27, 0.40), (0.46, 0.26), (0.72, 0.62), (1.07, 1.08)]


def joints(P):
    return {"body": (0, -P["H"] / 2), "trend": plot_pt(P, *TREND[0])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def plot_pt(P, u, v):
    m = P["m"]
    x0, x1 = -P["W"] / 2 + m + P["aw"], P["W"] / 2 - m
    y0, y1 = -m - P["aw"], -P["H"] + m
    return (x0 + (x1 - x0) * u, y0 + (y1 - y0) * v)


def _unit(dx, dy):
    d = math.hypot(dx, dy) or 1.0
    return dx / d, dy / d


def _meet(p, d, q, e):
    """Intersection of lines p + t d and q + s e (falls back to q when parallel)."""
    den = d[0] * e[1] - d[1] * e[0]
    if abs(den) < 1e-9:
        return q
    t = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / den
    return (p[0] + d[0] * t, p[1] + d[1] * t)


def arrow_poly(pts, w, head):
    """A thick polyline (mitred joins, square start) ending in an arrow head: one closed polygon."""
    hw, hl = head
    segs = [_unit(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
    norms = [(-d[1], d[0]) for d in segs]

    def side(s):
        out = []
        for i, p in enumerate(pts):
            if i == 0:
                n = norms[0]
                out.append((p[0] + n[0] * w / 2 * s, p[1] + n[1] * w / 2 * s))
            elif i == len(pts) - 1:
                n = norms[-1]
                out.append((p[0] + n[0] * w / 2 * s, p[1] + n[1] * w / 2 * s))
            else:
                n0, n1 = norms[i - 1], norms[i]
                a = (pts[i - 1][0] + n0[0] * w / 2 * s, pts[i - 1][1] + n0[1] * w / 2 * s)
                b = (p[0] + n1[0] * w / 2 * s, p[1] + n1[1] * w / 2 * s)
                out.append(_meet(a, segs[i - 1], b, segs[i]))
        return out
    left, right = side(1), side(-1)
    b, d, n = pts[-1], segs[-1], norms[-1]
    tip = (b[0] + d[0] * hl, b[1] + d[1] * hl)
    head_pts = [(b[0] + n[0] * hw, b[1] + n[1] * hw), tip, (b[0] - n[0] * hw, b[1] - n[1] * hw)]
    return [(round(x, 2), round(y, 2)) for x, y in left + head_pts + right[::-1]]


def fillet(poly, rad, n=5):
    """Round every corner of a polygon with a tangent arc of radius rad (shrunk where the edges are short)."""
    out = []
    k = len(poly)
    for i in range(k):
        p, v, q = poly[i - 1], poly[i], poly[(i + 1) % k]
        a = _unit(p[0] - v[0], p[1] - v[1])
        b = _unit(q[0] - v[0], q[1] - v[1])
        cosang = max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1]))
        ang = math.acos(cosang)
        if ang < 1e-3 or abs(ang - math.pi) < 1e-3:
            out.append(v)
            continue
        t = rad / math.tan(ang / 2)
        t = min(t, 0.48 * math.dist(p, v), 0.48 * math.dist(q, v))
        rr = t * math.tan(ang / 2)
        bis = _unit(a[0] + b[0], a[1] + b[1])
        c = (v[0] + bis[0] * rr / math.sin(ang / 2), v[1] + bis[1] * rr / math.sin(ang / 2))
        t1 = (v[0] + a[0] * t, v[1] + a[1] * t)
        t2 = (v[0] + b[0] * t, v[1] + b[1] * t)
        a1 = math.atan2(t1[1] - c[1], t1[0] - c[0])
        a2 = math.atan2(t2[1] - c[1], t2[0] - c[0])
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        for j in range(n + 1):
            ang_j = a1 + da * j / n
            out.append((round(c[0] + rr * math.cos(ang_j), 2), round(c[1] + rr * math.sin(ang_j), 2)))
    return out


def resample(poly, step):
    """Evenly spaced points round a closed polygon (smooth polys overshoot into knobs on uneven spacing)."""
    out = []
    k = len(poly)
    for i in range(k):
        a, b = poly[i], poly[(i + 1) % k]
        n = max(1, round(math.dist(a, b) / step))
        out += [(round(a[0] + (b[0] - a[0]) * j / n, 2), round(a[1] + (b[1] - a[1]) * j / n, 2)) for j in range(n)]
    return out


def rr_pts(x, y, w, h, rad, n=4):
    """Rounded rectangle polygon (corner arcs of rad)."""
    out = []
    for cx, cy, a0 in ((x + w - rad, y + h - rad, 0), (x + rad, y + h - rad, 90), (x + rad, y + rad, 180),
                       (x + w - rad, y + rad, 270)):
        out += [(cx + rad * math.cos(math.radians(a0 + 90 * j / n)), cy + rad * math.sin(math.radians(a0 + 90 * j / n)))
                for j in range(n + 1)]
    return out


def trend_pts(P):
    return [plot_pt(P, u, v) for u, v in TREND]


def card(P):
    return -P["W"] / 2, -P["H"], P["W"], P["H"]


def draw_rounded(r, J, P):
    x, y, w, h = card(P)
    m, aw = P["m"], P["aw"]
    part(r, J, "body")
    r.rrect(x, y, w, h, P["r"], "$sheet")
    for i in range(1, P["grid"] + 1):
        gy = -m - aw - (h - 2 * m - aw) * i / P["grid"]
        r.capsule((x + m + aw + 4, gy), (x + w - m, gy), P["gw"] / 2, fill="$grid", stroke="none")
    r.capsule((x + m + aw / 2, y + m - 2), (x + m + aw / 2, -m - aw / 2), aw / 2, fill="$axis", stroke="none")
    r.capsule((x + m + aw / 2, -m - aw / 2), (x + w - m + 2, -m - aw / 2), aw / 2, fill="$axis", stroke="none")
    part(r, J, "trend")
    r.poly(resample(fillet(arrow_poly(trend_pts(P), P["lw"], P["head"]), P["lw"] * 0.42), 3), "$trend",
           smooth=True)


def draw_simple(r, J, P):
    x, y, w, h = card(P)
    m, aw = P["m"], P["aw"]
    part(r, J, "body")
    r.rrect(x, y, w, h, P["r"], "$sheet")
    face = rr_pts(x, y, w, h, P["r"])
    _, dark = chord_split(face, (x + w * 0.38, 0), (x + w, -h * 0.5), least=6)
    if dark:
        r.poly(dark, "$sheet.shade", stroke="none")
    for i in range(1, P["grid"] + 1):
        gy = -m - aw - (h - 2 * m - aw) * i / P["grid"]
        r.rrect(x + m + aw + 3, gy - P["gw"] / 2, w - 2 * m - aw - 3, P["gw"], 0.5, "$grid", stroke="none")
    r.rrect(x + m, y + m - 2, aw, h - 2 * m + 2, 0.8, "$axis", stroke="none")
    r.rrect(x + m, -m - aw, w - 2 * m + 2, aw, 0.8, "$axis", stroke="none")
    part(r, J, "trend")
    r.poly(arrow_poly(trend_pts(P), P["lw"], P["head"]), "$trend")


def draw_professional(r, J, P):
    x, y, w, h = card(P)
    m, aw, f = P["m"], P["aw"], P["frame"]
    part(r, J, "body")
    r.rrect(x, y, w, h, P["r"], "$frame")
    r.poly([(x + 2, -f), (x + w - 2, -f), (x + w - 2, -2), (x + w - 3, -1), (x + 3, -1), (x + 2, -2)],
           "$frame.shade", stroke="none")
    r.poly([(x + w - f, y + f), (x + w - 1.5, y + 3), (x + w - 1.5, -f), (x + w - f, -f)], "$frame.shade",
           stroke="none")
    r.rrect(x + f, y + f, w - 2 * f, h - 2 * f, 1.5, "$sheet")
    r.poly([(x + w - f - 6, y + f), (x + w - f, y + f), (x + w - f, -f), (x + w - f - 6, -f)], "$sheet.shade",
           stroke="none")
    r.ellipse(x + w * 0.2, y + f / 2, w * 0.11, 1.6, "#ffffff", stroke="none")
    for i in range(1, P["grid"] + 1):
        gy = -m - aw - (h - 2 * m - aw) * i / P["grid"]
        r.rrect(x + m + aw + 2, gy - P["gw"] / 2, w - 2 * m - aw - 2, P["gw"], 0.3, "$grid", stroke="none")
    for i in range(1, 5):
        gx = x + m + aw + (w - 2 * m - aw) * i / 5
        r.rrect(gx - P["gw"] / 2, y + m, P["gw"], h - 2 * m - aw, 0.3, "$grid", stroke="none")
    r.rrect(x + m, y + m - 2, aw, h - 2 * m + 2, 0.5, "$axis", stroke="none")
    r.rrect(x + m, -m - aw, w - 2 * m + 2, aw, 0.5, "$axis", stroke="none")
    part(r, J, "trend")
    r.poly(fillet(arrow_poly(trend_pts(P), P["lw"], P["head"]), 1.2, n=2), "$trend")


COLOURS = {
    "rounded": {"sheet": "#ffffff", "grid": "#dfe4ea", "axis": "#9aa3ad", "trend": "#e8443a", "line": "#2f343c"},
    "simple": {"sheet": "#ffffff", "grid": "#dfe4ea", "axis": "#9aa3ad", "trend": "#e8443a", "line": "#4f5560"},
    "professional": {"sheet": "#fbfbf9", "frame": "#c4cad1", "grid": "#e1e4e8", "axis": "#9b9ea3",
                     "trend": "#c94a3f", "line": "#3a3f47"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def drawn_box(P):
    pts = arrow_poly(trend_pts(P), P["lw"], P["head"])
    top = min(-P["H"], min(p[1] for p in pts))
    right = max(P["W"] / 2, max(p[0] for p in pts))
    return -top, right + P["W"] / 2


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Chart increasing", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    h, w = drawn_box(P)
    meta = dict(META)
    hc = PANEL_CM * h / P["H"]
    meta["size_cm"] = {"h": round(hc, 1), "w": round(hc * w / h, 1), "d": 2}
    r.asset(style=style, **meta)
    DRAW[style](r, J, P)
    look = {"rounded": "soft rounded", "simple": "crisp cut-card", "professional": "clean framed"}[style]
    r.data["description"] = (f"{style.capitalize()} chart increasing: a {look} white chart card standing on "
                             "its edge, grid lines and grey axes, a red zigzag trend line rising to an arrow "
                             "that pokes out past the top right corner. One rigid piece.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "chart_increasing"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"chart_increasing-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
