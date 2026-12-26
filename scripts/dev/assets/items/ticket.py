#!/usr/bin/env python3
""""ticket" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the main part of an admission ticket, standing on its long edge on y 0, scooped
  corners, a half notch at the perforation top and bottom) + stub (the tear-off end right of the perforation,
  pivot at its lower left corner) + grip (drawing-less: where a hand holds it), the same in every style;
- ``PROPS``: per style the ticket size, corner scoop, notch and perforation x;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states whole / torn (the stub tears off along the perforation
  and tips away). Default motion: float (items table).

    python scripts/dev/assets/items/ticket.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/ticket.py --style simple --save

Rounded = one soft toy hull with big round scoops, a chunky cream frame band and a fat soft red star, cream dot
perforation; simple = cut card: straight chamfered corners and V notches, a crisp star, block bars on the stub, one
straight chord shade over the lower right; professional = real ticket ratio, muted orange, small round scoops, a
thin red frame line, a star over "admit one" print bars, a barcode on the stub, a hard shade strip along the lower /
right edge and one light streak top left.

Rig coords: y down, ground at y 0, x 0 under the ticket centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, even, fillet, shade_split, soft, split_pieces, in_px  # noqa: E402

META = dict(id="ticket", name="ticket", emoji="1F3AB", group="activities", subgroup="event",
            tags=["ticket", "admission", "admit one", "event", "cinema", "concert", "show", "pass", "stub"],
            kind="prop", template="object_rigid", drawn="side", main="card", tier=1,
            size_cm={"h": 6, "w": 15}, aliases=["admission ticket", "ticket stub", "movie ticket"])

SKELETON = {"body": (None, 0), "stub": ("body", 1)}

PROPS = {
    "rounded": {"W": 232, "H": 100, "C": 17, "N": 15, "XP": 50, "SEG": 10, "OVER": 6},
    "simple": {"W": 236, "H": 96, "C": 14, "N": 11, "XP": 52, "SEG": 1, "OVER": 4},
    "professional": {"W": 240, "H": 96, "C": 10, "N": 7, "XP": 56, "SEG": 10, "OVER": 3},
}

COLOURS = {
    "rounded": {"card": "#ff7a2e", "print": "#fff3dc", "star": "#e8443a", "line": "#5a2410"},
    "simple": {"card": "#ff9a2e", "print": "#fff3dc", "star": "#e8443a", "line": "#99531a"},
    "professional": {"card": "#d9843a", "print": "#f8efdc", "star": "#c94a3f", "line": "#5a3214"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    return {"body": (0, 0), "stub": (P["XP"], 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def arc(cx, cy, rad, a0, a1, seg):
    return [(cx + rad * math.cos(math.radians(a0 + (a1 - a0) * i / seg)),
             cy + rad * math.sin(math.radians(a0 + (a1 - a0) * i / seg))) for i in range(seg + 1)]


def outline(P):
    """The whole ticket, clockwise from the top left: corner scoops (concave quarter circles centred on the
    corners) and a half notch at the perforation top and bottom; SEG 1 = straight chamfers, 2 = V notches."""
    W, H, C, N, XP, seg = P["W"], P["H"], P["C"], P["N"], P["XP"], P["SEG"]
    L, R = -W / 2, W / 2
    nseg = max(seg, 2)
    pts = []
    pts += arc(XP, -H, N, 180, 0, nseg)
    pts += arc(R, -H, C, 180, 90, seg)
    pts += arc(R, 0, C, 270, 180, seg)
    pts += arc(XP, 0, N, 0, -180, nseg)
    pts += arc(L, 0, C, 0, -90, seg)
    pts += arc(L, -H, C, 90, 0, seg)
    out = []
    for p in pts:
        if not out or math.dist(p, out[-1]) > 0.5:
            out.append(p)
    return out


def halves(P, hull):
    """Main part (to the perforation + OVER, tucked under the stub) and stub (from the perforation)."""
    H, W, XP = P["H"], P["W"], P["XP"]
    main = split_pieces(clip(hull, [(-W, -2 * H), (XP + P["OVER"], -2 * H), (XP + P["OVER"], H), (-W, H)]))
    stub = split_pieces(clip(hull, [(XP, -2 * H), (W, -2 * H), (W, H), (XP, H)]))
    return max(main, key=len), max(stub, key=len)


def star(cx, cy, ro, ri, rot=-90):
    return [(cx + (ro if i % 2 == 0 else ri) * math.cos(math.radians(rot + 36 * i)),
             cy + (ro if i % 2 == 0 else ri) * math.sin(math.radians(rot + 36 * i))) for i in range(10)]


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def draw_rounded(r, J, P):
    W, H, XP = P["W"], P["H"], P["XP"]
    L, cy = -W / 2, -H / 2
    main, stub = halves(P, outline(P))
    part(r, J, "body").poly(even(fillet(main, 6), 3), "$card", smooth=True)
    fr = [(L + 14, -H + 12), (XP - 14, -H + 12), (XP - 14, -12), (L + 14, -12)]
    inner = [(L + 23, -H + 21), (XP - 23, -H + 21), (XP - 23, -21), (L + 23, -21)]
    r.poly(even(fillet(fr, 12), 3), "$print", smooth=True, holes=[even(fillet(inner, 8), 3)], stroke="none")
    sx = (L + XP) / 2
    r.poly(soft(star(sx, cy + 2, 30, 14), 4), "$star", smooth=True, stroke="none")
    part(r, J, "stub").poly(even(fillet(stub, 6), 3), "$card", smooth=True)
    for k in range(5):
        r.ellipse(XP + 1, -H + 22 + k * 14, 3.6, 3.6, "$print", stroke="none")
    for k in range(2):
        r.rrect(XP + 18, -H + 30 + k * 26, W / 2 - XP - 36, 13, 6.5, "$print", stroke="none")


def draw_simple(r, J, P):
    W, H, XP = P["W"], P["H"], P["XP"]
    L, cy = -W / 2, -H / 2
    main, stub = halves(P, outline(P))
    part(r, J, "body").poly(main, "$card")
    _lit, dark = shade_split(main, (L + W * 0.25, 1), (XP + 4, -H * 0.62), least=6)
    for pc in [dark] if dark else []:
        r.poly(pc, "$card.shade", stroke="none")
    fr = box(L + 13, -H + 11, XP - 26 - L, H - 22)
    r.poly(fr, "$print", holes=[box(L + 21, -H + 19, XP - 42 - L, H - 38)], stroke="none")
    r.poly(star((L + XP) / 2, cy + 2, 28, 12), "$star", stroke="none")
    part(r, J, "stub").poly(stub, "$card")
    _lit, dark = shade_split(stub, (XP + 4, 1), (W / 2 + 1, -H * 0.55), least=6)
    if dark:
        r.poly(dark, "$card.shade", stroke="none")
    for k in range(5):
        r.rect(XP - 1, -H + 17 + k * 14, 6.5, 9, "$print", stroke="none")
    for k in range(2):
        r.rect(XP + 18, -H + 28 + k * 26, W / 2 - XP - 34, 12, "$print", r=1.5, stroke="none")


def draw_professional(r, J, P):
    W, H, XP = P["W"], P["H"], P["XP"]
    L, R, cy = -W / 2, W / 2, -H / 2
    main, stub = halves(P, outline(P))
    part(r, J, "body").poly(fillet(main, 1.5), "$card")
    strip = clip(main, [(L + 4, -6), (XP + P["OVER"], -6), (XP + P["OVER"], 1), (L + 4, 1)])
    if strip:
        r.poly(strip, "$card.shade", stroke="none")
    r.ellipse(L + 52, -H + 6, 30, 1.8, "$card.light", stroke="none")
    fr = box(L + 15, -H + 12, XP - 30 - L, H - 24)
    r.poly(fr, "$star", holes=[box(L + 16.8, -H + 13.8, XP - 33.6 - L, H - 27.6)], stroke="none")
    sx = (L + XP) / 2
    r.poly(fillet(star(sx, cy - 8, 20, 8.5), 1), "$star")
    r.poly([(sx - 14, cy - 14), (sx - 9, cy - 19), (sx - 7, cy - 17), (sx - 12, cy - 12)], "$print",
           stroke="none")
    for k, w in enumerate((70, 50)):
        r.rect(sx - w / 2, cy + 18 + k * 9, w, 4.5, "$print", stroke="none")
    part(r, J, "stub").poly(fillet(stub, 1.5), "$card")
    s2 = clip(stub, [(XP, -6), (R - 4, -6), (R, 1), (XP, 1)])
    s3 = clip(stub, [(R - 6, -H + 4), (R + 1, -H + 4), (R + 1, 1), (R - 6, 1)])
    for pc in (s2, s3):
        if pc:
            r.poly(pc, "$card.shade", stroke="none")
    for k in range(7):
        r.rect(XP - 0.5, -H + 13 + k * 11, 3, 5.5, "$print", stroke="none")
    bx = XP + 15
    for k, w in enumerate((4.5, 3, 3, 5, 3, 4, 3)):
        r.rect(bx, -H + 22, w, H - 44, "$print", stroke="none")
        bx += w + 3


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "soft toy hull, big round scoops, chunky cream frame and a fat soft red star",
        "simple": "crisp cut card, chamfered corners and V notches, block bars, one chord shade",
        "professional": "real ticket ratio, muted orange, thin red frame, print bars, barcode stub, edge shade"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Ticket", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("whole", {"stub": {"rotate": 0, "x": 0, "y": 0}})
    r.state("torn", {"stub": {"rotate": -12, "x": in_px(36), "y": in_px(-3)}})
    r.ground()
    W, H = P["W"], P["H"]
    r.wear("hand_r", "centre", fit="held", spot=(-W * 0.3, -H / 2))
    r.data["description"] = (f"{style.capitalize()} orange admission ticket standing on its long edge "
                             f"({LOOK[style]}): scooped corners, a notch each side of the dashed perforation, a red "
                             "star on the main part, the stub on the right; states whole / torn (the stub tears off "
                             "along the perforation and tips away); default motion float. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "ticket"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ticket-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
