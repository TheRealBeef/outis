#!/usr/bin/env python3
""""notebook" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the page block, standing on y 0), cover (hinged at the spine), spiral (the wire coils
  over the spine), the same in every style;
- ``PROPS``: per style the page size, corner radius, page peek, coil count / size and label box;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states closed / open + colour variants blue / green.

    python scripts/dev/assets/items/notebook.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/notebook.py --style simple --save

A spiral notebook standing upright, seen face on: an orange card cover with a white name label, the white page
block peeking out at the right and bottom edges, silver wire coils looping over the left spine. State "open": the
cover swings about the spine (scale_x 1 -> -1, passing edge-on; the inside drawing shows after the crossing) and
the first page shows its light blue rules and red margin rule.

Rounded = one soft toy hull, chunky coils, flat; simple = cut card with small corners, one straight chord shade on
the cover's lower right; professional = real A5 ratio, thin coils, a hard shade strip along the right / bottom edge
and a light gloss streak top left, a stroked label (renderer edges it).

Rig coords: y down, ground at y 0, x 0 under the notebook's centre; light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, fillet, shade_split, in_px  # noqa: E402

META = dict(id="notebook", name="notebook", emoji="1F4D3", group="objects", subgroup="book-paper",
            tags=["notebook", "spiral notebook", "exercise book", "notes", "school", "study", "writing"],
            kind="object", template="object_rigid", drawn="side", main="cover", tier=1,
            aliases=["spiral notebook", "exercise book", "jotter"])

SKELETON = {"body": (None, 0), "cover": ("body", 1), "spiral": ("body", 3)}

PROPS = {
    "rounded": {"W": 112, "H": 136, "rad": 16, "peek": 6, "n": 5, "cr": 5.0, "out": 11, "inn": 11, "m": 18,
                "label": (0.3, 0.2, 0.56, 0.22), "rows": (26, 18), "hole": 3.4},
    "simple": {"W": 108, "H": 140, "rad": 5, "peek": 5, "n": 7, "cr": 3.6, "out": 9, "inn": 10, "m": 15,
               "label": (0.3, 0.18, 0.56, 0.2), "rows": (24, 15), "hole": 2.6},
    "professional": {"W": 104, "H": 148, "rad": 3, "peek": 3, "n": 11, "cr": 2.2, "out": 6, "inn": 7, "m": 11,
                     "label": (0.3, 0.16, 0.54, 0.17), "rows": (22, 10), "hole": 1.6},
}

COLOURS = {
    "rounded": {"cover": "#ff7a2e", "label": "#fff3dc", "paper": "#ffffff", "rule": "#9cc8ff",
                "margin": "#ff8fa3", "wire": "#b8c4d2", "hole": "#5a2a0c", "text": "#9aa3ad", "line": "#5a2a0c"},
    "simple": {"cover": "#ff9a2e", "label": "#fff3dc", "paper": "#ffffff", "rule": "#9cc8ff",
               "margin": "#ff8fa3", "wire": "#b8c4d2", "hole": "#6b3d10", "text": "#9aa3ad", "line": "#995c1c"},
    "professional": {"cover": "#d9843a", "label": "#f8efdc", "paper": "#fbfaf6", "rule": "#a9c6e6",
                     "margin": "#d77a72", "wire": "#c4cad1", "hole": "#4a2c14", "text": "#7d8796",
                     "line": "#573517"},
}
BLUE = {"rounded": {"cover": "#3d8bff", "hole": "#143468", "line": "#143468"},
        "simple": {"cover": "#3d8bff", "hole": "#1d4b8f", "line": "#25539a"},
        "professional": {"cover": "#3a7cc4", "hole": "#17324e", "line": "#17324e"}}
GREEN = {"rounded": {"cover": "#5cc46a", "hole": "#1f4a24", "line": "#1f4a24"},
         "simple": {"cover": "#5cc46a", "hole": "#2c6a34", "line": "#2f6e38"},
         "professional": {"cover": "#4e9a58", "hole": "#1f3e23", "line": "#1f3e23"}}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Geo:
    """Shared frame: x0 = spine (left edge of cover and pages), top = -H, cover bottom = -peek."""

    def __init__(self, P):
        self.P = P
        self.W, self.H, self.pk = P["W"], P["H"], P["peek"]
        span = P["out"] + P["cr"] + P["W"] + P["peek"]
        self.x0 = -span / 2 + P["out"] + P["cr"]
        self.top = -P["H"]
        self.cb = -P["peek"]
        n = P["n"]
        step = (P["H"] - P["peek"] - 2 * P["m"]) / (n - 1)
        self.coils = [self.top + P["m"] + i * step for i in range(n)]

    def label(self):
        fx, fy, fw, fh = self.P["label"]
        ch = self.cb - self.top
        return self.x0 + self.W * fx, self.top + ch * fy, self.W * fw, ch * fh


def joints(G):
    mid = (G.top + G.cb) / 2
    return {"body": (G.x0 + G.W / 2, -G.H / 2), "cover": (G.x0, mid), "spiral": (G.x0, mid)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, [round(J[pid][0], 2), round(J[pid][1], 2)], parent=parent,
                  std="body" if pid == "body" else None, z=z)


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def page(r, G, P, rule_w, margin_w):
    """The page block (body): white hull, then the first page's rules and margin rule (hidden under the cover)."""
    y0, gap = P["rows"]
    y = G.top + y0
    while y < G.cb - 10:
        r.rect(G.x0 + 12, y, G.W - 18, rule_w, "$rule", stroke="none")
        y += gap
    r.rect(G.x0 + 12 + G.W * 0.16, G.top + 8, margin_w, G.H - G.pk - 14, "$margin", stroke="none")


def coils(r, G, P, under=None):
    for y in G.coils:
        r.capsule((G.x0 - P["out"], y), (G.x0 + P["inn"], y), P["cr"], fill="$wire")
        if under:
            r.capsule((G.x0 - P["out"] + 1, y + P["cr"] * 0.45), (G.x0 + P["inn"] - 1, y + P["cr"] * 0.45),
                      P["cr"] * 0.45, fill=under, stroke="none")


def holes(r, G, P):
    for y in G.coils:
        r.circle(G.x0 + P["inn"] + P["cr"] * 0.2, y, P["hole"], "$hole", stroke="none")


def draw_rounded(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    r.rrect(G.x0, G.top, G.W + G.pk, G.H, P["rad"], "$paper")
    page(r, G, P, 3.6, 3.6)
    part(r, J, "cover")
    r.rrect(G.x0, G.top, G.W, G.H - G.pk, P["rad"], "$cover")
    lx, ly, lw, lh = G.label()
    r.rrect(lx, ly, lw, lh, 7, "$label", stroke="none")
    for k, f in enumerate((0.36, 0.68)):
        r.capsule((lx + 9, ly + lh * f), (lx + lw * (0.8 - 0.25 * k), ly + lh * f), 2.4, fill="$text",
                  stroke="none")
    holes(r, G, P)
    r.draw("inside")
    r.rrect(G.x0, G.top, G.W, G.H - G.pk, P["rad"], "$cover")
    holes(r, G, P)
    r.draw()
    part(r, J, "spiral")
    coils(r, G, P)


def draw_simple(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    pg = fillet(box(G.x0, G.top, G.W + G.pk, G.H), P["rad"], n=3)
    r.poly(pg, "$paper")
    page(r, G, P, 3.6, 3.6)
    part(r, J, "cover")
    ch = G.H - G.pk
    cv = fillet(box(G.x0, G.top, G.W, ch), P["rad"], n=3)
    r.poly(cv, "$cover")
    _, dark = shade_split(cv, (G.x0 + G.W * 0.35, G.cb), (G.x0 + G.W, G.top + ch * 0.5), least=6)
    if dark:
        r.poly(dark, "$cover.shade", stroke="none")
    lx, ly, lw, lh = G.label()
    lb = fillet(box(lx, ly, lw, lh), 3, n=2)
    r.poly(lb, "$label", stroke="none")
    _, ldark = shade_split(lb, (lx + lw * 0.55, ly + lh), (lx + lw, ly + lh * 0.3), least=4)
    if ldark:
        r.poly(ldark, "$label.shade", stroke="none")
    for k, f in enumerate((0.34, 0.66)):
        r.rect(lx + 8, ly + lh * f - 1.8, lw * (0.7 - 0.25 * k), 3.6, "$text", stroke="none")
    holes(r, G, P)
    r.draw("inside")
    r.poly(cv, "$cover")
    cx2 = 2 * G.x0 + G.W
    _, idark = shade_split(cv, (G.x0 + G.W * 0.35, G.cb), (G.x0 + G.W, G.top + ch * 0.5), least=6)
    idark = [(cx2 - x, y) for x, y in idark]
    if idark:
        r.poly(idark, "$cover.shade", stroke="none")
    holes(r, G, P)
    r.draw()
    part(r, J, "spiral")
    coils(r, G, P)


def draw_professional(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    r.rrect(G.x0, G.top, G.W + G.pk, G.H, P["rad"], "$paper")
    page(r, G, P, 2.0, 2.0)
    part(r, J, "cover")
    ch = G.H - G.pk
    r.rrect(G.x0, G.top, G.W, ch, P["rad"], "$cover")
    s = 6.0
    x1 = G.x0 + G.W
    r.poly([(x1 - s, G.top + 6), (x1 - 0.8, G.top + 3), (x1 - 0.8, G.cb - 3), (x1 - 3, G.cb - 0.8),
            (G.x0 + P["inn"] + 8, G.cb - 0.8), (G.x0 + P["inn"] + 12, G.cb - s), (x1 - s, G.cb - s)],
           "$cover.shade", stroke="none")
    r.poly([(G.x0 + P["inn"] + 8, G.top + 4), (G.x0 + G.W * 0.62, G.top + 4), (G.x0 + G.W * 0.6, G.top + 7.5),
            (G.x0 + P["inn"] + 10, G.top + 7.5)], "$cover.light", stroke="none")
    lx, ly, lw, lh = G.label()
    r.rrect(lx, ly, lw, lh, 2, "$label")
    for k, f in enumerate((0.38, 0.7)):
        r.rect(lx + 6, ly + lh * f - 1.0, lw * (0.72 - 0.28 * k), 2.0, "$text", stroke="none")
    holes(r, G, P)
    r.draw("inside")
    r.rrect(G.x0, G.top, G.W, ch, P["rad"], "$cover")
    r.rrect(G.x0 + P["inn"] + 8, G.top + 6, G.W - 6 - P["inn"] - 8, ch - 12, 2, "$cover.light", stroke="none")
    holes(r, G, P)
    r.draw()
    part(r, J, "spiral")
    coils(r, G, P, under="$wire.shade")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Notebook", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    w = P["out"] + P["cr"] + P["W"] + P["peek"]
    meta = dict(META)
    meta["size_cm"] = {"h": 21, "w": round(21 * w / P["H"], 1), "d": 1.5}
    r.asset(style=style, **meta)
    DRAW[style](r, J, P)
    shift = round(-(G.x0 + P["peek"] / 2), 2)
    r.state("closed", {"body": {"x": 0, "y": 0}, "cover": {"swap": "plain", "scale_x": 1}})
    r.state("open", {"body": {"x": in_px(shift), "y": 0},
                     "cover": {"swap": "inside", "scale_x": -1}})
    r.variant("colour", "blue", colours=BLUE[style])
    r.variant("colour", "green", colours=GREEN[style])
    look = {"rounded": "soft toy hull, chunky coils, flat", "simple": "crisp cut card, one chord shade",
            "professional": "real A5 ratio, thin coils, edge shade and gloss streak"}[style]
    r.data["description"] = (f"{style.capitalize()} spiral notebook standing upright, face on ({look}): orange "
                             "cover with a white name label, white pages peeking out right and bottom, silver wire "
                             "coils over the left spine. States closed / open (the cover swings about the spine "
                             "and the ruled first page shows); colour variants blue and green.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "notebook"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"notebook-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
