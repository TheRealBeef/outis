#!/usr/bin/env python3
""""memo" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/memo.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/memo.py --style simple --save  # check, and save when clear

A memo pad seen face on (template object_rigid, drawn side): a white sheet with a blue top strip, the next
sheets peeking out behind the lower right, lines of writing, and a yellow pencil leaning on it, its point on the
page and its eraser end sticking out over the top edge.

Parts: body (the pad), text (the writing: states "written" = plain, "blank" = empty), prop (the pencil, pivot at
its point: the built-in sway rocks it like writing).

Styles differ by construction: rounded = one soft hull, pill writing, a soft pencil hull with a round eraser, flat
front; simple = cut-card block with small corners, bar writing, a straight hexagon-ish pencil, straight-chord
shades; professional = real ratio, ruled lines + slim handwriting, thin pencil with a shade facet and a gloss
streak.

Rig coords: y down, ground at y 0, x 0 under the pad's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="memo", name="memo", emoji="1F4DD", group="objects", subgroup="writing",
            tags=["memo", "note", "notepad", "pencil", "write", "writing", "list", "office"], kind="object",
            template="object_rigid", size_cm={"h": 18, "w": 12.5}, drawn="side", main="paper", tier=1,
            aliases=["note", "notepad", "pad and pencil"])

SKELETON = {"body": (None, 0), "sheets": ("body", -1), "text": ("body", 1), "prop": ("body", 2)}

PROPS = {
    "rounded": {"W": 112, "H": 128, "r": 18, "band": 26, "back": 7, "tip": (-20, -30), "ang": 68, "L": 140,
                "hw": 11, "rows": 4, "gap": 20, "y0": 20, "txt": 4.0},
    "simple": {"W": 106, "H": 132, "r": 5, "band": 24, "back": 6, "tip": (-18, -30), "ang": 68, "L": 140,
               "hw": 9.5, "rows": 4, "gap": 20, "y0": 19, "txt": 3.4},
    "professional": {"W": 100, "H": 136, "r": 3.5, "band": 16, "back": 4, "tip": (-16, -32), "ang": 68, "L": 140,
                     "hw": 5.5, "rows": 7, "gap": 13, "y0": 14, "txt": 1.3},
}


def page_box(P):
    """Front sheet: x, y, w, h (the next sheets peek out by back to the lower right, standing on y 0)."""
    b = P["back"]
    return (-P["W"] / 2 - b / 2, -P["H"], P["W"], P["H"] - b)


def joints(P):
    return {"body": (0, -P["H"] / 2), "sheets": (0, -P["H"] / 2), "text": (0, -P["H"] / 2), "prop": tuple(P["tip"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid in ("body", "prop") else None, z=z)


def axis(P):
    """Pencil frame: at(u, v) = the point u px from the point along the pencil, v px to its lower-right side."""
    tx, ty = P["tip"]
    a = math.radians(P["ang"])
    d = (math.cos(a), -math.sin(a))
    n = (-d[1], d[0])

    def at(u, v):
        return (round(tx + u * d[0] + v * n[0], 2), round(ty + u * d[1] + v * n[1], 2))
    return at


def arc(at, cu, rad, a0, a1, n=8):
    """Points on a round end centred cu px along the pencil (angles in the pencil frame, 0 = along it)."""
    return [at(cu + rad * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
               rad * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def band(at, u0, u1, v0, v1):
    return [at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)]


def rr_pts(x, y, w, h, rt, rb, n=4):
    """Rectangle polygon with top corner radius rt and bottom corner radius rb (evenly spaced arc points)."""
    def a(cx, cy, rad, a0, a1):
        if rad <= 0:
            return [(cx, cy)]
        return [(cx + rad * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                 cy + rad * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    return (a(x + rt, y + rt, rt, 180, 270) + a(x + w - rt, y + rt, rt, 270, 360)
            + a(x + w - rb, y + h - rb, rb, 0, 90) + a(x + rb, y + h - rb, rb, 90, 180))


def text_rows(P):
    """Writing rows: (x0, x1, y) per row, ragged right like handwriting, the last one short."""
    x, y, w, h = page_box(P)
    lens = [0.78, 0.62, 0.72, 0.4, 0.7, 0.55, 0.3]
    out = []
    for i in range(P["rows"]):
        ry = y + P["band"] + P["y0"] + i * P["gap"]
        x0 = x + 14 if P["W"] > 104 else x + 12
        out.append((x0, x0 + (w - 28) * lens[i], ry))
    return out


def draw_rounded(r, J, P):
    x, y, w, h = page_box(P)
    b, rad = P["back"], P["r"]
    part(r, J, "sheets")
    r.rrect(x + b, y + b, w, h, rad, "$paper.shade")
    part(r, J, "body")
    r.rrect(x, y, w, h, rad, "$paper")
    r.rrect(x, y, w, P["band"] + 2 * rad, rad, "$band", stroke="none")
    r.rrect(x, y + P["band"], w, 2 * rad + 2, 2, "$paper", stroke="none")
    part(r, J, "text")
    for x0, x1, ry in text_rows(P):
        r.capsule((x0 + P["txt"], ry), (x1, ry), P["txt"], fill="$text", stroke="none")
    r.draw("blank")
    r.draw()
    part(r, J, "prop")
    at, L, hw = axis(P), P["L"], P["hw"]
    cone, er, fe = 30, 16, 12
    side = [at(cone + (L - hw - cone) * i / 8, hw) for i in range(8)]
    back = [at(cone + (L - hw - cone) * i / 8, -hw) for i in range(8, 0, -1)]
    hull = ([at(0, -1.5), at(0, 1.5), at(cone / 2, hw / 2 + 0.8)] + side + arc(at, L - hw, hw, 90, -90, 6)[1:-1]
            + back + [at(cone, -hw), at(cone / 2, -hw / 2 - 0.8)])
    r.poly(hull, "$pencil", smooth=True)
    r.poly([at(0, -1.5), at(0, 1.5), at(cone, hw), at(cone, -hw)], "$wood", stroke="none")
    r.poly([at(0, -1.5), at(0, 1.5), at(11, hw * 11 / cone + 0.6), at(11, -hw * 11 / cone - 0.6)], "$lead",
           stroke="none")
    r.poly(band(at, L - er - fe, L - er, -hw, hw), "$metal", stroke="none")
    r.poly([at(L - er, -hw), at(L - er, hw)] + arc(at, L - hw, hw, 90, -90)[1:-1], "$eraser", stroke="none")


def draw_simple(r, J, P):
    x, y, w, h = page_box(P)
    b, rad = P["back"], P["r"]
    part(r, J, "sheets")
    r.rrect(x + b, y + b, w, h, rad, "$paper.shade")
    part(r, J, "body")
    page = rr_pts(x, y, w, h, rad, rad, n=3)
    lit, dark = chord_split(page, (x + w * 0.5, y + h), (x + w, y + h * 0.62), least=6)
    r.poly(page, "$paper")
    r.poly(dark, "$paper.shade", stroke="none")
    top = rr_pts(x, y, w, P["band"], rad, 0, n=3)
    r.poly(top, "$band", stroke="none")
    _, bdark = chord_split(top, (x + w * 0.6, y + P["band"]), (x + w, y + P["band"] * 0.2), least=4)
    r.poly(bdark, "$band.shade", stroke="none")
    part(r, J, "text")
    t = P["txt"]
    for x0, x1, ry in text_rows(P):
        r.rrect(x0, ry - t, x1 - x0, 2 * t, 1, "$text", stroke="none")
    r.draw("blank")
    r.draw()
    part(r, J, "prop")
    at, L, hw = axis(P), P["L"], P["hw"]
    cone, er, fe = 28, 14, 12
    body = [at(0, 0), at(cone, hw), at(L - 2, hw), at(L, hw - 2), at(L, -hw + 2), at(L - 2, -hw), at(cone, -hw)]
    r.poly(body, "$pencil")
    r.poly(band(at, cone, L - er - fe, hw * 0.25, hw), "$pencil.shade", stroke="none")
    r.poly([at(0, 0), at(cone, hw), at(cone, -hw)], "$wood", stroke="none")
    r.poly([at(0, 0), at(10, hw * 10 / cone), at(10, -hw * 10 / cone)], "$lead", stroke="none")
    r.poly(band(at, L - er - fe, L - er, -hw, hw), "$metal", stroke="none")
    r.poly([at(L - er, -hw), at(L - er, hw), at(L - 2, hw), at(L, hw - 2), at(L, -hw + 2), at(L - 2, -hw)],
           "$eraser", stroke="none")


def wavy(x0, x1, y, t, amp=1.6, step=5.0):
    """A handwriting stroke as a thin filled strip (t thick) wobbling along y (never a line shape)."""
    n = max(2, int((x1 - x0) / step))
    mid = [(x0 + (x1 - x0) * i / n, y + amp * math.sin(i * 1.9)) for i in range(n + 1)]
    return [(px, py - t / 2) for px, py in mid] + [(px, py + t / 2) for px, py in reversed(mid)]


def draw_professional(r, J, P):
    x, y, w, h = page_box(P)
    b, rad = P["back"], P["r"]
    part(r, J, "sheets")
    r.rrect(x + b, y + b, w, h, rad, "$paper.shade")
    part(r, J, "body")
    r.rrect(x, y, w, h, rad, "$paper")
    r.poly([(x + w - 6, y + P["band"]), (x + w, y + P["band"]), (x + w, y + h - rad), (x + w - rad, y + h),
            (x + w * 0.2, y + h), (x + w * 0.2, y + h - 5), (x + w - 6, y + h - 5)], "$paper.shade",
           stroke="none")
    r.poly(rr_pts(x, y, w, P["band"], rad, 0, n=3), "$band")
    r.poly([(x, y + P["band"] - 4), (x + w, y + P["band"] - 4), (x + w, y + P["band"]), (x, y + P["band"])],
           "$band.shade", stroke="none")
    for i in range(P["rows"] + 1):
        ry = y + P["band"] + P["y0"] + i * P["gap"] + 3.5
        if ry < y + h - 8:
            r.rrect(x + 6, ry, w - 13, 2.0, 0, "$rule", stroke="none")
    r.rrect(x + 15, y + P["band"] + 2, 2.0, h - P["band"] - 10, 0, "$eraser", stroke="none")
    part(r, J, "text")
    for i, (x0, x1, ry) in enumerate(text_rows(P)):
        r.poly(wavy(x0 + 8, x1 + 6, ry, 1.9, amp=1.3 + 0.2 * (i % 2)), "$text", stroke="none")
    r.draw("blank")
    r.draw()
    part(r, J, "prop")
    at, L, hw = axis(P), P["L"], P["hw"]
    cone, er, fe = 20, 10, 11
    r.poly([at(0, -0.6), at(0, 0.6), at(cone, hw), at(L, hw), at(L, -hw), at(cone, -hw)], "$pencil")
    r.poly(band(at, cone, L - er - fe + 1, hw * 0.3, hw), "$pencil.shade", stroke="none")
    r.poly(band(at, cone + 8, L - er - fe - 18, -hw * 0.62, -hw * 0.25), "$pencil.light", stroke="none")
    r.poly([at(0, -0.6), at(0, 0.6), at(cone, hw), at(cone, -hw)], "$wood")
    r.poly([at(0, 0), at(cone, hw), at(cone, hw * 0.3)], "$wood.shade", stroke="none")
    r.poly([at(0, -0.6), at(0, 0.6), at(7, hw * 7 / cone + 0.3), at(7, -hw * 7 / cone - 0.3)], "$lead",
           stroke="none")
    r.poly(band(at, L - er - fe, L - er, -hw, hw), "$metal")
    for k in (3.5, 7.5):
        r.poly(band(at, L - er - fe + k, L - er - fe + k + 1.3, -hw, hw), "$metal.shade", stroke="none")
    r.poly([at(L - er - 0.5, -hw), at(L - er - 0.5, hw)] + arc(at, L - 3, 3, 90, 0, 3)[1:]
           + arc(at, L - 3, 3, 0, -90, 3)[1:], "$eraser")


COLOURS = {
    "rounded": {"paper": "#ffffff", "band": "#3d8bff", "text": "#9aa3ad", "pencil": "#ffd23f", "wood": "#ffd2a8",
                "lead": "#4a4f5a", "metal": "#b8c4d2", "eraser": "#ff8fa3", "line": "#143468"},
    "simple": {"paper": "#ffffff", "band": "#3d8bff", "text": "#9aa3ad", "pencil": "#ffd23f", "wood": "#ffd2a8",
               "lead": "#4a4f5a", "metal": "#b8c4d2", "eraser": "#ff8fa3", "line": "#25539a"},
    "professional": {"paper": "#fbfaf6", "band": "#3a7cc4", "rule": "#cfdcec",
                     "text": "#4f5f78", "pencil": "#e2b843", "wood": "#e0b98c", "lead": "#3a3f47",
                     "metal": "#c4cad1", "eraser": "#df8c8a", "line": "#17324e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Memo", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("written", {"text": {"swap": "plain"}})
    r.state("blank", {"text": {"swap": "blank"}})
    look = {"rounded": "soft rounded", "simple": "crisp cut-card", "professional": "clean ruled"}[style]
    r.data["description"] = (f"{style.capitalize()} memo pad, {look}: a white sheet with a blue top strip and "
                             "lines of writing, a yellow pencil leaning on it with its point on the page. States "
                             "written, blank; the pencil (prop) rocks about its point.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "memo"),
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
        sheet.save(os.path.join(a.out, f"memo-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
