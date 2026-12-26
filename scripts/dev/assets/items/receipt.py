#!/usr/bin/env python3
""""receipt" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/receipt.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/receipt.py --style simple --save  # check, and save when clear

A till receipt seen face on (template object_rigid, drawn side = its printed face): a long white paper strip with
torn zigzag ends, a shop header, item rows with prices on the right, a dashed rule and a darker total row.

Parts: body (the paper strip), text (the print: states "printed" = plain, "blank" = empty), stamp (a red PAID
stamp frame: empty at rest, shown in state "paid"). No moving parts: the built-in prop clips move the whole strip.

Styles differ by construction: rounded = one soft hull with wavy torn ends, pill print, flat front; simple =
cut-card strip with sharp zigzag teeth, bar print, a straight-chord shade lower right; professional = real ratio
(narrow and long), fine teeth, thin print rows + a barcode, a shade strip down the right edge and a fold crease.

Rig coords: y down, ground at y 0 (the lower teeth's tips), x 0 under the strip's centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, fillet, shade_split, soft  # noqa: E402

META = dict(id="receipt", name="receipt", emoji="1F9FE", group="objects", subgroup="money",
            tags=["receipt", "bill", "invoice", "till", "purchase", "shopping", "paid", "money", "expense"],
            kind="object", template="object_rigid", size_cm={"h": 16, "w": 8}, drawn="side", main="paper",
            tier=1, aliases=["bill", "till receipt", "sales slip"])

SKELETON = {"body": (None, 0), "text": ("body", 1), "stamp": ("body", 2)}

PROPS = {
    "rounded": {"W": 80, "H": 150, "n": 4, "d": 8, "pad": 12, "rows": 4, "t": 7.0, "gap": 16,
                "stamp": (60, 30, -14)},
    "simple": {"W": 84, "H": 156, "n": 6, "d": 7, "pad": 12, "rows": 5, "t": 5.5, "gap": 16,
               "stamp": (56, 26, -14)},
    "professional": {"W": 76, "H": 160, "n": 9, "d": 4.5, "pad": 9, "rows": 5, "t": 3.0, "gap": 11,
                     "stamp": (52, 22, -14)},
}

ROWS = [(0.5, 0.2), (0.34, 0.18), (0.44, 0.22), (0.28, 0.16), (0.4, 0.2)]


def joints(P):
    return {"body": (0, -P["H"] / 2), "text": (0, -P["H"] / 2), "stamp": (0, -P["H"] * 0.5)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def strip(P):
    """The paper outline: torn zigzag top (tips on y -H) and bottom (tips on y 0), straight sides."""
    W, H, n, d = P["W"], P["H"], P["n"], P["d"]
    x0, tw = -W / 2, W / n
    top = []
    for i in range(n):
        top += [(x0 + i * tw, -H + d), (x0 + (i + 0.5) * tw, -H)]
    top.append((W / 2, -H + d))
    bot = []
    for i in range(n, 0, -1):
        bot += [(x0 + i * tw, -d), (x0 + (i - 0.5) * tw, 0)]
    bot.append((x0, -d))
    return [(round(x, 2), round(y, 2)) for x, y in top + bot]


def layout(P):
    """Print rows top to bottom: (kind, y) with kind header / sub / item i / rule / total / extra."""
    H, d, g = P["H"], P["d"], P["gap"]
    y = -H + d + P["pad"] + P["t"]
    out = [("header", y)]
    y += g * 0.85
    out.append(("sub", y))
    y += g * 1.05
    for i in range(P["rows"]):
        out.append((f"item{i}", y))
        y += g
    out.append(("rule", y - g * 0.3))
    y += g * 0.45
    out.append(("total", y))
    return out


def stamp_frame(P, cx, cy, rad):
    """The stamp's frame outline and inner hole (rotated), corner radius rad."""
    w, h, turn = P["stamp"]
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))

    def box(hw, hh, rr):
        pts = fillet([(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)], rr, 4)
        return [(round(cx + x * c - y * s, 2), round(cy + x * s + y * c, 2)) for x, y in pts]

    def bar(x0, x1, hh):
        pts = [(x0, -hh), (x1, -hh), (x1, hh), (x0, hh)]
        return [(round(cx + x * c - y * s, 2), round(cy + x * s + y * c, 2)) for x, y in pts]
    return box, bar


def draw_rounded(r, J, P):
    W, t = P["W"], P["t"] / 2
    part(r, J, "body")
    r.poly(soft(strip(P), 5, count=72), "$paper", smooth=True)
    part(r, J, "text")
    x0, x1 = -W / 2 + P["pad"], W / 2 - P["pad"]
    pw = x1 - x0
    for kind, y in layout(P):
        if kind == "header":
            r.capsule((-pw * 0.3, y), (pw * 0.3, y), t + 0.5, fill="$total", stroke="none")
        elif kind == "sub":
            r.capsule((-pw * 0.18, y), (pw * 0.18, y), t * 0.75, fill="$print", stroke="none")
        elif kind.startswith("item"):
            a, b = ROWS[int(kind[4:])]
            r.capsule((x0 + t, y), (x0 + pw * a, y), t, fill="$print", stroke="none")
            r.capsule((x1 - pw * b, y), (x1 - t, y), t, fill="$print", stroke="none")
        elif kind == "rule":
            for k in range(5):
                cx = x0 + 3 + k * (pw - 6) / 4
                r.circle(cx, y, 2.4, "$print", stroke="none")
        else:
            r.capsule((x0 + t, y), (x0 + pw * 0.36, y), t + 0.5, fill="$total", stroke="none")
            r.capsule((x1 - pw * 0.3, y), (x1 - t, y), t + 0.5, fill="$total", stroke="none")
    r.draw("blank")
    r.draw()
    part(r, J, "stamp")
    r.draw("paid")
    cx, cy = J["stamp"]
    box, bar = stamp_frame(P, cx, cy, 0)
    w, h, _ = P["stamp"]
    r.poly(box(w / 2, h / 2, 9), "$stamp", holes=[box(w / 2 - 5, h / 2 - 5, 5)], stroke="none")
    r.poly(box(w / 2 - 11, 3.5, 3.5), "$stamp", stroke="none")
    r.draw()


def draw_simple(r, J, P):
    W, H, t = P["W"], P["H"], P["t"]
    part(r, J, "body")
    paper = strip(P)
    lit, dark = shade_split(paper, (-W * 0.05, 2), (W / 2 + 2, -H * 0.42), least=6)
    r.poly(paper, "$paper")
    r.poly(dark, "$paper.shade", stroke="none")
    part(r, J, "text")
    x0, x1 = -W / 2 + P["pad"], W / 2 - P["pad"]
    pw = x1 - x0
    for kind, y in layout(P):
        if kind == "header":
            r.rrect(-pw * 0.32, y - t * 0.6, pw * 0.64, t * 1.2, 0.6, "$total", stroke="none")
        elif kind == "sub":
            r.rrect(-pw * 0.2, y - t * 0.4, pw * 0.4, t * 0.8, 0.6, "$print", stroke="none")
        elif kind.startswith("item"):
            a, b = ROWS[int(kind[4:])]
            r.rrect(x0, y - t / 2, pw * a, t, 0.6, "$print", stroke="none")
            r.rrect(x1 - pw * b, y - t / 2, pw * b, t, 0.6, "$print", stroke="none")
        elif kind == "rule":
            for k in range(6):
                r.rect(x0 + k * pw / 5.6, y - 2, pw / 9, 4, "$print", stroke="none")
        else:
            r.rrect(x0, y - t * 0.6, pw * 0.36, t * 1.2, 0.6, "$total", stroke="none")
            r.rrect(x1 - pw * 0.3, y - t * 0.6, pw * 0.3, t * 1.2, 0.6, "$total", stroke="none")
    r.draw("blank")
    r.draw()
    part(r, J, "stamp")
    r.draw("paid")
    cx, cy = J["stamp"]
    box, bar = stamp_frame(P, cx, cy, 0)
    w, h, _ = P["stamp"]
    r.poly(box(w / 2, h / 2, 2.5), "$stamp", holes=[box(w / 2 - 4.5, h / 2 - 4.5, 1)], stroke="none")
    r.poly(bar(-w / 2 + 10, w / 2 - 10, 3), "$stamp", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    W, H, t, d = P["W"], P["H"], P["t"], P["d"]
    part(r, J, "body")
    paper = strip(P)
    r.poly(paper, "$paper")
    _, edge = shade_split(paper, (W / 2 - 7, -H), (W / 2 - 4, 0), least=2)
    r.poly(edge, "$paper.shade", stroke="none")
    part(r, J, "text")
    x0, x1 = -W / 2 + P["pad"], W / 2 - P["pad"]
    pw = x1 - x0
    last = 0.0
    for kind, y in layout(P):
        last = y
        if kind == "header":
            r.rect(-pw * 0.34, y - t * 0.75, pw * 0.68, t * 1.5, "$total", stroke="none")
        elif kind == "sub":
            r.rect(-pw * 0.24, y - t * 0.35, pw * 0.48, t * 0.7, "$print", stroke="none")
        elif kind.startswith("item"):
            a, b = ROWS[int(kind[4:])]
            r.rect(x0, y - t / 2, pw * a, t, "$print", stroke="none")
            r.rect(x1 - pw * b, y - t / 2, pw * b, t, "$print", stroke="none")
        elif kind == "rule":
            for k in range(9):
                r.rect(x0 + k * pw / 8.6, y - 1.05, pw / 14, 2.1, "$print", stroke="none")
        else:
            r.rect(x0, y - t * 0.7, pw * 0.34, t * 1.4, "$total", stroke="none")
            r.rect(x1 - pw * 0.28, y - t * 0.7, pw * 0.28, t * 1.4, "$total", stroke="none")
    bt, bb = last + 12, -d - 8
    widths = [3, 2, 2, 3.6, 2, 3, 2, 3.6, 2, 3, 2, 3.6]
    gaps = [2, 2, 2.4, 2, 2, 2, 2.4, 2, 2, 2.4, 2]
    total = sum(widths) + sum(gaps)
    bx = -total / 2
    for i, bw in enumerate(widths):
        r.rect(bx, bt, bw, bb - bt, "$total", stroke="none")
        bx += bw + (gaps[i] if i < len(gaps) else 0)
    r.draw("blank")
    r.draw()
    part(r, J, "stamp")
    r.draw("paid")
    cx, cy = J["stamp"]
    box, bar = stamp_frame(P, cx, cy, 0)
    w, h, _ = P["stamp"]
    r.poly(box(w / 2, h / 2, 2), "$stamp", holes=[box(w / 2 - 2.6, h / 2 - 2.6, 1)], stroke="none")
    r.poly(box(w / 2 - 5, h / 2 - 5, 0.5), "$stamp", holes=[box(w / 2 - 7.2, h / 2 - 7.2, 0)], stroke="none")
    r.poly(bar(-w / 2 + 11, w / 2 - 11, 2.6), "$stamp", stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"paper": "#ffffff", "print": "#9aa3ad", "total": "#4a4f5a", "stamp": "#e8443a", "line": "#2f3a48"},
    "simple": {"paper": "#ffffff", "print": "#9aa3ad", "total": "#4a4f5a", "stamp": "#e8443a", "line": "#4d5563"},
    "professional": {"paper": "#fbfaf6", "print": "#8a9099", "total": "#3d434c", "stamp": "#c94a3f",
                     "line": "#3a3f47"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Receipt", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("printed", {"text": {"swap": "plain"}, "stamp": {"swap": "plain"}})
    r.state("paid", {"text": {"swap": "plain"}, "stamp": {"swap": "paid"}})
    r.state("blank", {"text": {"swap": "blank"}, "stamp": {"swap": "plain"}})
    look = {"rounded": "soft wavy-edged", "simple": "crisp cut-card", "professional": "clean fine-toothed"}[style]
    r.data["description"] = (f"{style.capitalize()} till receipt, {look}: a long white paper strip with torn "
                             "zigzag ends, a shop header, item rows with prices, a dashed rule and a darker total "
                             "row. States printed, paid (a red PAID stamp frame), blank. One piece: prop clips "
                             "move the whole strip.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "receipt"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"receipt-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
