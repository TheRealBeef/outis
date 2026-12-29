"""Shared kit for room fixtures and furniture drawn front-on (counters, cupboards, cookers, tables, shelves,
wardrobes, blackboards ...), one construction per style. Structure only: each item script keeps its own
SKELETON / PROPS / META and calls these per style (rounded soft slabs, simple cut-card blocks with one
straight-chord shade, professional real-ratio panels with a shade edge and one gloss streak).

Front view, rig coords: y down, ground at y 0, x 0 under the centre; light from the top left. A surface seen from
just above eye height (a worktop, a table top) shows as a thin ``top`` band receding up: the room camera's eye is
about 1.3-1.5 m up, so anything lower shows its top, anything above (wall cupboards, shelves up high) shows none.

    from _fixture import slab, door, handle, top_band, plinth, LINE_W
"""
from __future__ import annotations

from outis_anim import bounds, shade_split, soft

LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
RADIUS = {"rounded": 0.16, "simple": 0.06, "professional": 0.02}


def _r(style, w, h, most=14.0):
    return round(min(most, RADIUS[style] * min(w, h)), 2)


def poly(r, style, pts, fill, rad=4.0, **kw):
    """Any other outline in the style: rounded fillets its corners and draws it smooth; the others as given."""
    if style == "rounded":
        return r.poly([list(q) for q in soft(pts, rad)], fill, smooth=True, **kw)
    return r.poly([list(q) for q in pts], fill, **kw)


def slab(r, style, x, y, w, h, fill, shade=True, gloss=False, stroke=None):
    """A box face (carcass, door, drawer, top) at top-left (x, y), size w x h, filled with ``fill`` ("$wood") in the
    style's construction: rounded a soft rounded block (a lower band one tone darker on big faces), simple a crisp
    block cut by one straight chord shade (lower right), professional a near-square panel with a shade edge on the
    right and bottom and (gloss=True) one light streak top left."""
    kw = {} if stroke is None else {"stroke": stroke}
    rad = _r(style, w, h)
    if style == "rounded":
        r.rrect(x, y, w, h, rad, fill, **kw)
        if shade and h > 40:
            r.rrect(x + 3, y + h * 0.78, w - 6, h * 0.22 - 3, max(1.0, rad * 0.6), f"{fill}.shade", stroke="none")
        return
    if style == "simple":
        pts = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
        r.rect(x, y, w, h, fill, r=rad, **kw)
        if shade:
            _lit, dark = shade_split(pts, (x + w * 0.62, y + h + 2), (x + w + 2, y + h * 0.62), least=4)
            if dark:
                r.poly([list(q) for q in dark], f"{fill}.shade", stroke="none")
        return
    r.rect(x, y, w, h, fill, r=rad, **kw)
    if shade:
        e = max(2.0, min(w, h) * 0.07)
        r.poly([[x + w - e, y + e], [x + w, y], [x + w, y + h], [x, y + h], [x + e, y + h - e], [x + w - e, y + h - e]],
               f"{fill}.shade", stroke="none")
    if gloss:
        g = max(2.0, min(w, h) * 0.06)
        r.poly([[x + g, y + g], [x + g + w * 0.22, y + g], [x + g * 2, y + g * 2], [x + g * 2, y + h * 0.5],
                [x + g, y + h * 0.55]], f"{fill}.light", stroke="none")


def _grow(r):
    """1 up to 160 px drawn so far (draw the carcass first), then with the size: thin details keep the style's least
    feature share."""
    x0, y0, x1, y1 = bounds(r.shapes()) if r.shapes() else (0, 0, 0, 0)
    return max(1.0, max(x1 - x0, y1 - y0) / 160.0)


def handle(r, style, cx, cy, length, vertical=True, fill="$metal"):
    """A pull handle centred on (cx, cy): rounded a fat capsule, simple a squared bar, professional a slim bar
    with a light line. Its thickness grows with a big item."""
    g = _grow(r)
    t = {"rounded": 6.0, "simple": 5.0, "professional": 3.4}[style] * g
    a, b = ((cx, cy - length / 2), (cx, cy + length / 2)) if vertical else ((cx - length / 2, cy), (cx + length / 2, cy))
    if style == "rounded":
        r.capsule(list(a), list(b), t / 2, fill=fill)
    elif style == "simple":
        w, h = (t, length) if vertical else (length, t)
        r.rect(cx - w / 2, cy - h / 2, w, h, fill)
    else:
        w, h = (t, length) if vertical else (length, t)
        r.rrect(cx - w / 2, cy - h / 2, w, h, t / 2, fill)
        if vertical:
            r.rect(cx - g, cy - h / 2 + 2, 2.0 * g, h * 0.5, f"{fill}.light", stroke="none")
        else:
            r.rect(cx - w / 2 + 2, cy - g, w * 0.5, 2.0 * g, f"{fill}.light", stroke="none")


def door(r, style, x, y, w, h, fill, hinge="left", knob="$metal"):
    """A cupboard door face with its handle at the opening edge (hinge left = handle right)."""
    slab(r, style, x, y, w, h, fill, shade=style != "rounded", gloss=style == "professional")
    inset = {"rounded": 0.0, "simple": 0.0, "professional": max(3.0, w * 0.1)}[style]
    if inset:
        r.rect(x + inset, y + inset, w - 2 * inset, h - 2 * inset, fill, stroke=f"{fill}.shade", stroke_width=1.2)
    hx = x + w - max(6.0, w * 0.14) if hinge == "left" else x + max(6.0, w * 0.14)
    handle(r, style, hx, y + h * 0.5 if h < 60 else y + min(h * 0.3, 28), min(h * 0.4, 24), True, knob)


def drawer(r, style, x, y, w, h, fill, knob="$metal"):
    slab(r, style, x, y, w, h, fill, shade=style == "simple", gloss=False)
    handle(r, style, x + w / 2, y + h / 2, min(w * 0.35, 30), False, knob)


def top_band(r, style, x, y, w, depth, fill, back_inset=None):
    """A top surface seen from just above (worktop, table top): a band ``depth`` px high above y (y = its front
    edge), its back edge inset ``back_inset`` px each side (perspective; default depth x 0.6). Returns the band's
    polygon (front-left, front-right, back-right, back-left)."""
    k = depth * 0.6 if back_inset is None else back_inset
    pts = [[x, y], [x + w, y], [x + w - k, y - depth], [x + k, y - depth]]
    poly(r, style, pts, fill, rad=min(4.0, depth * 0.3))
    if style == "professional":
        g = max(3.0, depth * 0.3)
        r.poly([[x + k + 2, y - depth + 1.5], [x + w * 0.35, y - depth + 1.5], [x + w * 0.33, y - depth + 1.5 + g],
                [x + k + 3, y - depth + 1.5 + g]], f"{fill}.light", stroke="none")
    return pts


def plinth(r, style, x, w, h, fill="$plinth", inset=4.0):
    """The recessed kick board under a unit (y from -h to 0)."""
    if style == "rounded":
        r.rrect(x + inset, -h, w - 2 * inset, h, min(3.0, h / 2), fill)
    else:
        r.rect(x + inset, -h, w - 2 * inset, h, fill)


def run(item, build, argv=None, styles=("rounded", "simple", "professional")):
    """The item scripts' command line: check sheets for every style (``--style`` some), ``--save`` writes the packs
    whose self-check is clear (asset_tool.py save does the same for one rig file)."""
    import argparse
    import os
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(
        __file__))))))
    ap = argparse.ArgumentParser(description=f"{item} in every style (room fixture kit)")
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(root, "_scratch", "assets"))
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    bad = 0
    for name in a.style or list(styles):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"{item}-{name}-sheet.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
        bad += bool(found)
    return 1 if bad else 0
