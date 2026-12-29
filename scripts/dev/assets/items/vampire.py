#!/usr/bin/env python3
"""vampire in every style (rounded, simple, professional), on the shared person body.

Body, head, hair, face, proportions and the gender / hair_style / skin_tone / beard / headwear variants come from
``_person_base.py``; this role adds a red waistcoat over a white shirt, a charcoal cape with a red lining and a
scalloped bat-wing hem (part "cape"), its tall pointed collar with a gold medallion (part "cape_collar"), a widow's
peak on every hair drawing and two fangs in every mouth drawing. Hands stay free for every motion.

States: folded (rest, the cape hangs) | spread (the cape opened out like bat wings).

    python scripts/dev/assets/items/vampire.py                         # check sheets for every style (no save)
    python scripts/dev/assets/items/vampire.py --variants              # + variant grids (light + dark)
    python scripts/dev/assets/items/vampire.py --style simple --save   # save when the self-check is clear

Rig coords face right, y down, ground at y 0; _r = near side (z > 0), _l = far side (z < 0, shade tone).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _person_base as PB  # noqa: E402

META = dict(id="vampire", name="vampire", emoji="1F9DB", group="people_body", subgroup="person-fantasy",
            kind="character", template="biped", size_cm=180, plan="upright", drawn="side", main="cape", tier=3,
            tags=["vampire", "dracula", "undead", "fangs", "cape", "count", "halloween", "horror", "night", "fantasy",
                  "people", "character"],
            aliases=["dracula", "count dracula"])

COLOURS = {
    "rounded": {"cape": "#565b68", "shirt": "#e8443a", "sleeve": "#fff8f0", "shoe": "#747a87", "gold": "#ffd23f",
                "skin": "#f6dfd3", "hair": "#565b68", "scarf": "#e8443a", "line": "#22242c"},
    "simple": {"cape": "#5a5f6b", "shirt": "#e8443a", "sleeve": "#fbf6ee", "shoe": "#747a87", "gold": "#ffd23f",
               "skin": "#f4dccf", "hair": "#5a5a66", "scarf": "#e8443a", "line": "#3a3e49"},
    "professional": {"cape": "#555a63", "shirt": "#b23c36", "sleeve": "#f4f1ea", "shoe": "#747a87", "gold": "#e2b843",
                     "skin": "#efdacd", "hair": "#5a5a66", "scarf": "#c94a3f", "line": "#262b33"},
}


def _mirror(half):
    """A symmetric outline from its right half (top centre to bottom centre)."""
    return half + [[-x, y] for x, y in reversed(half) if abs(x) > 1e-6]


def _cloth(c, pts, fill, cut=2.0, **kw):
    """A cloth shape with pointed corners in the style's own edge: soft, cut card or crisp contour."""
    if c.style == "rounded":
        from outis_anim import even, fillet
        return c.r.poly(even(fillet(pts, 4.0), 2.4), fill, smooth=True, **kw)
    return c.r.poly(PB.chamfer(pts, cut if c.style == "simple" else 0.8), fill, smooth=False, **kw)


def _scallops(style, tips, rise):
    """The hem through its points: between two tips the cloth arches up by ``rise`` (a bat wing's edge)."""
    out = [tips[0]]
    for a, b in zip(tips, tips[1:]):
        for t, k in (((0.5, 1.0),) if style == "simple" else ((0.22, 0.68), (0.5, 1.0), (0.78, 0.68))):
            out.append([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t - rise * k])
        out.append(b)
    return out


def _inset(pts, d):
    """The outline moved inwards by d (either winding)."""
    import math
    n = len(pts)
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    s = 1 if area > 0 else -1
    out = []
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % n]
        n1 = (-(p[1] - a[1]) * s, (p[0] - a[0]) * s)
        n2 = (-(b[1] - p[1]) * s, (b[0] - p[0]) * s)
        l1, l2 = math.hypot(*n1) or 1, math.hypot(*n2) or 1
        u1, u2 = (n1[0] / l1, n1[1] / l1), (n2[0] / l2, n2[1] / l2)
        k = d / max(0.5, 1 + u1[0] * u2[0] + u1[1] * u2[1])
        out.append([p[0] + (u1[0] + u2[0]) * k, p[1] + (u1[1] + u2[1]) * k])
    return out


# ── cape and its collar ───────────────────────────────────────────────────

def _shoulder(c):
    """(y of the cape's top, half width at the shoulders) for the style's torso."""
    P, st = c.P, c.style
    if st == "rounded":
        return P["Sy"] - 8, {"side": 16, "front": 25, "three_quarter": 20}[c.view]
    w = {"side": P["tw"], "front": P["fw"], "three_quarter": (P["tw"] + P["fw"]) / 2}[c.view]
    return P["Sy"] + (1 if st == "simple" else 2), w * 0.44


EDGE = {"rounded": 5.5, "simple": 4.6, "professional": 3.4}


def cape(c, spread=False) -> None:
    """Behind the body, shoulders to shins: the charcoal outside from the side, the red lining from the front."""
    P, v, st = c.P, c.view, c.style
    top, half = _shoulder(c)
    hem = P["Ky"] + (P["Ay"] - P["Ky"]) * 0.6
    L = hem - top
    rise = {"rounded": 7, "simple": 8, "professional": 9}[st]
    if v == "front":
        w = half + {"rounded": 24, "simple": 20, "professional": 19}[st]
        if spread:
            W = half + L * 0.62
            tips = [[W, top + L * 0.08], [W * 0.93, top + L * 0.48], [W * 0.66, top + L * 0.82], [W * 0.26, hem]]
            half_pts = [[0, top - 3], [half * 0.7, top - 2], [half + L * 0.2, top + L * 0.04]] + \
                _arch(st, tips, rise * 1.15) + [[0, hem - rise]]
        else:
            tips = [[w, hem], [w * 0.52, hem + 1], [0, hem]]
            half_pts = [[0, top - 3], [half * 0.6, top - 3], [half + 2, top + 4], [half + (w - half) * 0.62, top + L * 0.5]] + \
                _scallops(st, tips, rise)
        pts = _mirror(half_pts)
        _cloth(c, pts, "$cape")
        _cloth(c, _inset(pts, EDGE[st]), "$shirt.shade", stroke="none")
        return
    k = 1.0 if v == "side" else 0.85
    flare = {"rounded": 25, "simple": 20, "professional": 19}[st]
    x1 = half * (0.2 if v == "side" else 0.75)
    head = [[half * 0.3, top - 3], [-half * 0.8, top - 1]]
    if spread:
        W = -half - L * 0.72 * k
        tips = [[W, top + L * 0.1], [W * 0.96, top + L * 0.5], [W * 0.66, top + L * 0.84], [W * 0.26, hem], [x1, hem - 2]]
        pts = head + [[-half - L * 0.24 * k, top + L * 0.05]] + _arch(st, tips, rise * 1.15)
    else:
        xb = -half - flare * 1.2 * k
        span = x1 - xb
        tips = [[xb, hem], [xb + span * 0.36, hem + 1], [xb + span * 0.7, hem], [x1, hem - 3]]
        pts = head + [[-half - flare * 0.32 * k, top + L * 0.3], [-half - flare * 0.75 * k, top + L * 0.68]] + \
            _scallops(st, tips, rise)
    _cloth(c, pts, "$cape")
    if spread:
        _cloth(c, _inset(pts, EDGE[st]), "$shirt.shade", stroke="none")


def _arch(style, tips, rise):
    """Like _scallops, the arches bent towards the wearer's chest (the wing's bones fan out from there)."""
    import math
    out = [tips[0]]
    for a, b in zip(tips, tips[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy) or 1
        nx, ny = dy / ln, -dx / ln
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if nx * -mx + ny * (-100 - my) < 0:
            nx, ny = -nx, -ny
        for t, k in (((0.5, 1.0),) if style == "simple" else ((0.22, 0.68), (0.5, 1.0), (0.78, 0.68))):
            out.append([a[0] + dx * t + nx * rise * k, a[1] + dy * t + ny * rise * k])
        out.append(b)
    return out


def collar(c) -> None:
    """The tall collar beside the head, red inside with a charcoal edge, closed by a gold medallion."""
    r, st, v = c.r, c.style, c.view
    cx, cy, rx, ry = c.head
    chin = cy + ry
    top, half = _shoulder(c)
    S = c.P["Sy"]
    out = {"rounded": 11, "simple": 10, "professional": 8}[st]
    drop = {"rounded": 13, "simple": 12, "professional": 12}[st]
    ytip = cy + ry * {"rounded": 0.12, "simple": 0.05, "professional": 0.0}[st]
    nw = rx * 0.5
    d = EDGE[st] * 0.72

    def flap(pts):
        _cloth(c, pts, "$cape")
        _cloth(c, _inset(pts, d), "$shirt", stroke="none")
    if v == "side":
        _cloth(c, [[cx - rx - out, ytip], [-half * 0.95, top + 5], [-half * 0.1, S + drop * 0.55],
                   [half * 0.72, S + drop * 0.5], [cx + nw * 1.1, chin + (S - chin) * 0.35], [cx - nw * 0.8, chin - 1],
                   [cx - rx * 0.7, cy + ry * 0.45]], "$cape")
        gx, gy = half * (0.62 if st == "professional" else 0.8), S + drop * (0.3 if st == "professional" else 0.12)
    elif v == "front":
        for s in (-1, 1):
            flap([[cx + s * x, y] for x, y in (
                (rx + out, ytip), (half * 0.98, top + 5), (half * 0.45, S + drop * 0.85), (0.5, S + drop),
                (nw * 0.75, chin + (S - chin) * 0.5), (rx * 0.8, cy + ry * 0.62))])
        gx, gy = cx, S + drop * 0.85
    else:
        flap([[cx - rx - out, ytip], [-half * 0.98, top + 5], [-half * 0.3, S + drop * 0.85], [cx + 3.5, S + drop],
              [cx - nw * 0.5, chin + (S - chin) * 0.5], [cx - rx * 0.7, cy + ry * 0.62]])
        flap([[cx + rx + out * 0.45, ytip + ry * 0.2], [half * 0.98, top + 6], [half * 0.6, S + drop * 0.8],
              [cx + 2.5, S + drop], [cx + nw * 0.9, chin + (S - chin) * 0.5], [cx + rx * 0.75, cy + ry * 0.62]])
        gx, gy = cx + 3, S + drop * 0.85
    g = {"rounded": 4.6, "simple": 4.0, "professional": 3.2}[st]
    if st == "simple":
        r.poly(PB.chamfer([[gx - g, gy - g], [gx + g, gy - g], [gx + g, gy + g], [gx - g, gy + g]], 2.0), "$gold",
               stroke="none", smooth=False)
    else:
        r.ellipse(gx, gy, g, g, "$gold", stroke="none")


# ── waistcoat: white shirt front, buttons ─────────────────────────────────

def waistcoat(c) -> None:
    r, st, v = c.r, c.style, c.view
    x0, x1, _top, waist, _hem = c.torso
    S, w = c.P["Sy"], x1 - x0
    H = c.P["Hy"]
    yv = S + (H - S) * {"rounded": 0.62, "simple": 0.55, "professional": 0.52}[st]
    ya = S - (2 if st != "rounded" else 4)
    if v == "side":
        if st != "professional":      # white on the white near sleeve would melt into one patch
            return
        a, b = x1 - w * 0.46, x1 - 2.6
        r.poly([[a, ya + 4], [b, ya + 6], [b, yv - 5], [b - w * 0.08, yv]], "$sleeve", stroke="none", smooth=False)
        return
    cx = c.head[0] + (2 if v == "three_quarter" else 0)
    hw = w * 0.24
    r.poly([[cx - hw, ya], [cx + hw, ya], [cx, yv]], "$sleeve", stroke="none", smooth=False)
    if st == "rounded":
        return
    g = {"simple": 2.1, "professional": 1.5}[st]
    for i in (1, 2):
        r.ellipse(cx, yv + (H - yv) * 0.3 * i + 1, g, g, "$gold", stroke="none")


# ── widow's peak, fangs ───────────────────────────────────────────────────

def _shapes(p, name):
    return p.get("shapes") if not name else ((p.get("swaps") or {}).get(name) or {}).get("shapes")


def _key(base, view):
    return PB.dname(base, view) or ""


def widows_peak(p, ctxs) -> None:
    """The hairline's point on the forehead, in the same fill as the hair (bald and the headscarf have none)."""
    for v, c in ctxs.items():
        cx, cy, rx, ry = c.head
        up = {"rounded": -0.74, "simple": -0.66, "professional": -0.68}[c.style]
        low = {"rounded": -0.42, "simple": -0.34, "professional": -0.32}[c.style]
        x, w = {"side": (0.5, 0.3), "front": (0.0, 0.34), "three_quarter": (0.32, 0.32)}[v]
        tip = x + (0.36 if v == "side" else 0)
        if v == "side":      # in profile the point runs down the forehead's edge
            low -= 0.08
        pts = [[cx + (x - w) * rx, cy + up * ry], [cx + (x + w * (0.8 if v == "side" else 1)) * rx, cy + up * ry],
               [cx + tip * rx, cy + low * ry]]
        for kind in ("", "short", "cropped", "long", "curly", "bun"):
            got = _shapes(p, _key(kind, v))
            if got:
                got.append({"shape": "poly", "points": [[round(a, 2), round(b, 2)] for a, b in pts], "fill": "$hair",
                            "stroke": "none"})


def _widen(got, k, anchor) -> None:
    """A mouth drawing k times as wide (and opened a little further), its ``anchor`` x kept."""
    for sh in got:
        if "points" in sh:
            sh["points"] = [[round(anchor + (x - anchor) * k, 2), y] for x, y in sh["points"]]
        if "cx" in sh:
            sh["cx"], sh["rx"] = round(anchor + (sh["cx"] - anchor) * k, 2), round(sh["rx"] * k, 2)
            sh["cy"], sh["ry"] = round(sh["cy"] + sh["ry"] * 0.35, 2), round(sh["ry"] * 1.35, 2)


def fangs(p, ctxs) -> None:
    """A wider mouth with fangs from the upper lip in every mouth drawing (two set well apart; in profile the near
    one): expressions and lip sync keep them."""
    from src.gallery.visuals import face_rig as FR
    names = {n.split("@")[0] for n in p.get("swaps") or {}} - set(PB.VIEWS)
    for v, c in ctxs.items():
        st, hd = c.style, c.head[3] * 2
        fw = hd * {"rounded": 0.095, "simple": 0.105, "professional": 0.105}[st]
        fh, e = fw * {"rounded": 1.12, "simple": 1.2, "professional": 1.4}[st], hd * 0.013
        fh += 3 * e  # the lip line covers the root
        wide = {"rounded": 1.75, "simple": 2.0, "professional": 1.9}[st]
        rest = FR._bbox(_shapes(p, _key("", v)))
        anchor = (rest[0] + rest[2]) / 2 if v == "front" else rest[2]
        for name in [""] + sorted(names):
            got = _shapes(p, _key(name, v))
            if not got:
                continue
            _widen(got, wide, anchor)
            x0, y0, x1, _y1 = FR._bbox(got)
            mx, hw = (x0 + x1) / 2, (x1 - x0) / 2
            line = got[0]["points"] if got[0].get("shape") == "line" else []
            teeth = []
            for s in ((0,) if v == "side" else (-1, 1)):
                x = mx + s * max(hw * 0.62, fw * 0.95)
                y = y0 + (0 if line else (0.18 * (_y1 - y0)))
                q = sorted(line)
                for a, b in zip(q, q[1:]):
                    if a[0] <= x <= b[0] and b[0] > a[0]:
                        y = a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])
                for g, fill in ((e, "$eye"), (0, "$sleeve")):
                    teeth.append({"shape": "poly", "fill": fill, "stroke": "none", "points": [
                        [round(x - fw / 2 - g, 2), round(y, 2)], [round(x + fw / 2 + g, 2), round(y, 2)],
                        [round(x + g * 0.4, 2), round(y + fh + g * 1.6, 2)],
                        [round(x - g * 0.4, 2), round(y + fh + g * 1.6, 2)]]})
            got[:] = teeth + got if line else got + teeth  # the lip line runs over the fangs' roots


# ── build ─────────────────────────────────────────────────────────────────

def _recolour(p, old, new):
    for d in [p] + list((p.get("swaps") or {}).values()):
        for sh in d.get("shapes") or []:
            for key in ("fill", "stroke"):
                if isinstance(sh.get(key), str) and sh[key].startswith(old):
                    sh[key] = sh[key].replace(old, new)


def build(style: str):
    ctxs = {}
    outfit = PB.Outfit(top="shirt", sleeves="long", bottom="trousers", collar=False, colours=dict(COLOURS[style]),
                       legs_under=True, details=waistcoat, headwear=lambda c: ctxs.__setitem__(c.view, c))
    r = PB.build(style, META, preset="adult", outfit=outfit, hair="cropped")
    # headwear only lent its drawing contexts: no hat on this role
    r.data["parts"] = [p for p in r.data["parts"] if p["id"] != "headwear"]
    for pose in r.data["views"].values():
        pose.pop("headwear", None)
    r.data["variants"]["headwear"].pop("none", None)
    parts = {p["id"]: p for p in r.data["parts"]}
    for p in r.data["parts"]:
        if p["id"].startswith("arm_"):
            _recolour(p, "$shirt", "$sleeve")
        _recolour(p, "$trousers", "$cape")
    for slot in ("trousers", "collar"):
        r.data["colours"].pop(slot, None)
    widows_peak(parts["hair"], ctxs)
    fangs(parts["mouth"], ctxs)

    def extra(pid, z, fn, drawings=(("", {}),), front_z=None):
        r.part(pid, list(parts["neck"]["joint"]), parent="spine", z=z)
        for v in PB.ALL_VIEWS:
            for name, kw in drawings:
                PB.into(r, name, v)
                fn(ctxs[v], **kw)
        r.draw()
        for v in PB.VIEWS:
            r.data["views"][v][pid] = {"swap": v, **({"z": front_z} if v == "front" and front_z is not None else {})}

    extra("cape", -1, cape, (("", {}), ("spread", {"spread": True})), front_z=-25)
    extra("cape_collar", 5.5, collar)
    r.state("folded", {"cape": {"swap": "plain"}})
    r.state("spread", {"cape": {"swap": "spread"}})
    r.data["description"] = r.data["description"].replace(
        "variants gender", "charcoal cape with a red lining and a tall pointed collar, red waistcoat, white shirt, gold "
        "medallion, widow's peak and fangs (in every mouth shape); states folded (rest) / spread (the cape opens "
        "like bat wings); hands free; variants gender")
    return r


def main(argv=None) -> int:
    return PB.main(build, META, argv, default_out=os.path.join(PB.ROOT, "referencematerial", "polish", "shots",
                                                               "night", "I2", "vampire"))


if __name__ == "__main__":
    sys.exit(main())
