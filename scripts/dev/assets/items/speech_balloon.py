#!/usr/bin/env python3
"""Speech balloon in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, the balloon: an oval with a pointed tail down-left, the tail tip on y 0), piece_1-3 (the
  typing dots: empty main drawings, drawing "dots" for the typing state; ``ripple`` bobs them one
  after another, played in the typing state), text (a drawing-less spot at the
  balloon's centre: scenes attach a text element there), the same in every style; the built-in ``pulse`` (its
  default motion: the balloon pops in) grows it about the drawing centre, ``float`` bobs it;
- ``PROPS``: proportions per style (oval radii, tail drop / reach, facets);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (empty / typing).

    python scripts/dev/assets/items/speech_balloon.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/speech_balloon.py --style simple --save

Styles differ by shape language: rounded = one soft fat oval hull with a short blunt tail, thick dark-grey ink,
a soft shade crescent lower right; simple = a faceted oval (cut card) with a straight tail, one straight chord
shading the lower right; professional = a smooth wide oval with a slim curved tail, a hard shade crescent lower
right and a white gloss streak top left.
No face. An effect next to a character: attach it beside the head ({"attach": {"to": <id>, "part": "head",
"point": "top", "at": [dx, dy]}}), tail towards the speaker (mirror it with scale_x -1 for a speaker on the
right). Text: rig drawings hold no text shape, so the balloon keeps a drawing-less ``text`` part at its centre
(attach a text element to it). It casts no ground shadow (items row). Nominal size h 20 cm: scale it in the scene.

Rig coords: y down, the tail tip on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, fillet, soft, spline  # noqa: E402

META = dict(id="speech_balloon", name="speech balloon", emoji="1F4AC", group="smileys_emotion", subgroup="emotion",
            tags=["speech", "balloon", "bubble", "talk", "say", "chat", "comic", "effect", "emotion", "symbol"],
            kind="prop", template="object_rigid", size_cm={"h": 20, "w": 24}, drawn="side", main="balloon", tier=1)

SKELETON = {"body": (None, 0, "body"), "piece_1": ("body", 2, None), "piece_2": ("body", 2, None),
            "piece_3": ("body", 2, None), "text": ("body", 3, None)}

PROPS = {
    "rounded": {"rx": 72, "ry": 52, "drop": 26, "reach": 0.46, "a0": 100, "a1": 146, "dr": 8.5, "gap": 27},
    "simple": {"rx": 74, "ry": 50, "drop": 30, "reach": 0.56, "a0": 106, "a1": 136, "dr": 7.5, "gap": 27},
    "professional": {"rx": 78, "ry": 48, "drop": 34, "reach": 0.62, "a0": 108, "a1": 128, "dr": 6, "gap": 22},
}


def centre(P):
    return 0.0, -(P["ry"] + P["drop"])


def joints(P):
    C = centre(P)
    return {"body": C, "text": C, **{f"piece_{k}": d for k, d in enumerate(dot_centres(C, P), 1)}}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def at(C, P, a, k=1.0):
    return (C[0] + P["rx"] * k * math.cos(math.radians(a)), C[1] + P["ry"] * k * math.sin(math.radians(a)))


def tip(C, P):
    return (C[0] - P["rx"] * P["reach"], 0.0)


def oval_with_tail(C, P, n):
    """The balloon's outline: n points round the oval from the tail's left root (a1) the long way to its right
    root (a0 + 360), then the tail tip."""
    a0, a1 = P["a0"], P["a1"]
    span = 360 - (a1 - a0)
    pts = [at(C, P, a1 + span * i / (n - 1)) for i in range(n)]
    return pts + [tip(C, P)]


def dot_centres(C, P):
    return [(C[0] + P["gap"] * k, C[1]) for k in (-1, 0, 1)]


def dots(r, J, one):
    """The three typing dots, each its own part (ripple bobs them in turn), drawn only in drawing "dots"."""
    for k in (1, 2, 3):
        part(r, J, f"piece_{k}")
        r.draw("dots")
        one(*J[f"piece_{k}"])
        r.draw()


def draw_rounded(r, J, P):
    C = J["body"]
    part(r, J, "body")
    hull = oval_with_tail(C, P, 26)
    rads = [0] * 26 + [9]
    rads[0] = rads[-2] = 7
    r.poly(soft(hull, rads, count=40), "$balloon", smooth=True)
    r.poly(crescent(C[0], C[1], P["rx"] - 6, P["ry"] - 6, -15, 80, 11), "$balloon.shade", smooth=True,
           stroke="none")
    dots(r, J, lambda x, y: r.circle(x, y, P["dr"], "$dots", stroke="none"))
    part(r, J, "text")


def draw_simple(r, J, P):
    C = J["body"]
    part(r, J, "body")
    hull = fillet(oval_with_tail(C, P, 13), 3)
    r.poly(hull, "$balloon")
    a, b = (C[0] - P["rx"] * 0.25, C[1] + P["ry"] * 1.4), (C[0] + P["rx"] * 1.25, C[1] - P["ry"] * 0.45)
    _, dark = chord_split(hull, a, b, least=6)
    if dark:
        r.poly(dark, "$balloon.shade", stroke="none")
    s = P["dr"]
    dots(r, J, lambda x, y: r.poly(fillet([(x - s, y - s), (x + s, y - s), (x + s, y + s), (x - s, y + s)], 2),
                                   "$dots", stroke="none"))
    part(r, J, "text")


def draw_professional(r, J, P):
    C = J["body"]
    part(r, J, "body")
    a0, a1 = P["a0"], P["a1"]
    span = 360 - (a1 - a0)
    n = 56
    ring = [at(C, P, a1 + span * i / (n - 1)) for i in range(n)]
    t = tip(C, P)
    rr, rl = ring[-1], ring[0]
    mid_r = ((rr[0] + t[0]) / 2 + 6, (rr[1] + t[1]) / 2 - 2)
    mid_l = ((rl[0] + t[0]) / 2 + 3, (rl[1] + t[1]) / 2 - 4)
    tail = [rr, mid_r, t, mid_l, rl]
    side_r = spline(tail[:3], per=5, closed=False)[1:]
    side_l = spline(tail[2:], per=5, closed=False)[1:-1]
    r.poly(ring + side_r + side_l, "$balloon")
    r.poly(crescent(C[0], C[1], P["rx"] - 3, P["ry"] - 3, -20, 95, 9), "$balloon.shade", smooth=True,
           stroke="none")
    r.poly(crescent(C[0], C[1], P["rx"] - 7, P["ry"] - 7, 195, 245, 4.5), "#ffffff", smooth=True, stroke="none")
    dots(r, J, lambda x, y: r.circle(x, y, P["dr"], "$dots", stroke="none"))
    part(r, J, "text")


COLOURS = {
    "rounded": {"balloon": "#ffffff", "dots": "#4a4f5a", "line": "#2e323a"},
    "simple": {"balloon": "#ffffff", "dots": "#4a4f5a", "line": "#4d525b"},
    "professional": {"balloon": "#eef2f6", "dots": "#4a4f5a", "line": "#353a42"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft fat white oval with a short blunt tail", "simple": "a faceted white oval with a "
        "straight tail and a straight-chord shade", "professional": "a smooth wide oval with a slim curved tail, "
        "a hard shade crescent and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Speech balloon", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.view("side", {})
    r.state("empty", {f"piece_{k}": {"swap": "plain"} for k in (1, 2, 3)})
    r.state("typing", {f"piece_{k}": {"swap": "dots"} for k in (1, 2, 3)})
    r.data["description"] = (f"{style.capitalize()} speech balloon: {LOOK[style]}, tail down-left towards the "
                             "speaker. States empty / typing (three dots; ripple bobs them in turn). One piece (pulse pops it; float bobs "
                             "it). No face. An effect beside a character: attach it next to the head, point top; "
                             "mirror it (scale_x -1) for a speaker on the right. Text: attach a text element to "
                             "the drawing-less 'text' part at the balloon's centre. Nominal size: scale it in the "
                             "scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "method_b6",
                                                  "speech_balloon"),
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
        sheet.save(os.path.join(a.out, f"speech_balloon-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
