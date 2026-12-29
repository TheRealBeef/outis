#!/usr/bin/env python3
""""lotion bottle" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the bottle with its label and screw collar, standing on y 0) + pump (stem, head and nozzle,
  behind the collar, slides down into it) + lotion (child of the pump at the nozzle's mouth, drawn only in a state)
  + grip (drawing-less: the holding hand), the same in every style;
- ``PROPS``: per style the sizes; ``draw_<style>(r, P)``: that style's own construction;
- states ``idle`` (pump up) and ``pressed`` (pump down on the collar, a dollop of lotion grown out of the nozzle).

    python scripts/dev/assets/items/lotion_bottle.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/lotion_bottle.py --style simple --save

Side view, nozzle to the right. Rounded = a fat soft bottle under a chunky pill pump; simple = a straight-sided bottle
with cut shoulders, a wedge nozzle and one straight-chord shade; professional = a real-ratio slim bottle with smooth
shoulders, a ribbed collar, a thin stem, a wrap-round label, shade and a gloss streak.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, fillet, in_px, shade_split, soft, spline  # noqa: E402

META = dict(id="lotion_bottle", name="lotion bottle", emoji="1F9F4", group="objects", subgroup="household",
            tags=["lotion", "lotion bottle", "pump bottle", "hand cream", "moisturizer", "sunscreen", "shampoo",
                  "liquid soap", "bathroom", "household"],
            kind="object", template="object_rigid", drawn="side", main="bottle", tier=2)
SIZE = {"h": 20, "w": 11}

SKELETON = {"body": (None, 0, "body"), "pump": ("body", -1, None), "lotion": ("pump", -2, None),
            "grip": ("body", 0, None)}

# hw / bh: bottle half width / height; cw / ch: collar; sw / sh: stem half width / free length; hh: pump head height;
# back: the head's back edge; tip: the nozzle mouth's centre x; lip: how far the nozzle hangs under the head
PROPS = {
    "rounded": {"hw": 39, "bh": 98, "cw": 21, "ch": 19, "sw": 8, "sh": 18, "hh": 23, "back": -21, "tip": 52, "lip": 8},
    "simple": {"hw": 35, "bh": 100, "cw": 20, "ch": 17, "sw": 7, "sh": 17, "hh": 20, "back": -20, "tip": 45, "lip": 9},
    "professional": {"hw": 29, "bh": 108, "cw": 15.5, "ch": 16, "sw": 4, "sh": 16, "hh": 13, "back": -13, "tip": 41,
                     "lip": 9},
}
COLOURS = {
    "rounded": {"bottle": "#ff8fa3", "collar": "#e8557a", "pump": "#fff8ee", "label": "#fff3dc", "leaf": "#5cc46a",
        "cream": "#fffdf6",
                "line": "#6b1f33"},
    "simple": {"bottle": "#ff8fa3", "collar": "#e8557a", "pump": "#fff8ee", "label": "#fff3dc", "leaf": "#5cc46a",
        "cream": "#fffdf6",
               "line": "#a03a52"},
    "professional": {"bottle": "#d98a9f", "collar": "#a9526b", "pump": "#f6f3ee", "label": "#fbf6ea", "leaf": "#4e9a58",
                     "cream": "#fdfaf2", "line": "#693543"},
}
VARIANTS = {
    "light_blue": {"rounded": ("#6cc3ff", "#174468", "#2f8be0"), "simple": ("#6cc3ff", "#2a6a96", "#2f8be0"),
                   "professional": ("#7fb0d2", "#2f4f66", "#46779c")},
    "green": {"rounded": ("#7ed98a", "#1f4a24", "#3fa552"), "simple": ("#7ed98a", "#33753d", "#3fa552"),
              "professional": ("#86b88c", "#33543a", "#4f8557")},
    "yellow": {"rounded": ("#ffd23f", "#5e4310", "#f29a1f"), "simple": ("#ffd23f", "#94690f", "#f29a1f"),
               "professional": ("#e2bd5c", "#66501c", "#b88a2c")},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def levels(P):
    """y of the collar's top, the head's underside, the nozzle's mouth and the head's top."""
    collar = -P["bh"] - P["ch"]
    under = collar - P["sh"]
    return collar, under, under + P["lip"], under - P["hh"]


def skeleton(r, P, pid):
    parent, z, std = SKELETON[pid]
    collar, _under, mouth, _top = levels(P)
    at = {"body": (0, -P["bh"] / 2), "pump": (0, collar), "lotion": (P["tip"], mouth - 5), "grip": (0, -P["bh"] * 0.5)}
    return r.part(pid, list(at[pid]), parent=parent, std=std, z=z)


def mirror(right):
    """A symmetric outline from its right side, bottom to top."""
    return list(right) + [(-x, y) for x, y in reversed(right)]


def leaf(r, x, y, ln, w, up, smooth):
    """One leaf from its base (x, y) along (ln, -up): a pointed lens (cut to a kite in simple)."""
    dx, dy = ln, -up
    d = (dx * dx + dy * dy) ** 0.5
    nx, ny = -dy / d * w, dx / d * w
    if smooth:
        def edge(k):
            return spline([(x, y), (x + dx * 0.2 + nx * 0.8 * k, y + dy * 0.2 + ny * 0.8 * k),
                           (x + dx * 0.55 + nx * k, y + dy * 0.55 + ny * k), (x + dx, y + dy)], per=8, closed=False)
        r.poly(edge(1) + edge(-1)[-2:0:-1], "$leaf", stroke="none")
    else:
        r.poly([(x, y), (x + dx * 0.5 + nx, y + dy * 0.5 + ny), (x + dx, y + dy), (x + dx * 0.5 - nx,
            y + dy * 0.5 - ny)],
               "$leaf", stroke="none")


def dollop(w, h, y0):
    """A drop of lotion hanging from y0: right side of its outline, bottom to top."""
    return [(w * 0.55, y0 + h * 0.95), (w, y0 + h * 0.68), (w * 0.82, y0 + h * 0.38), (w * 0.5, y0)]


def draw_rounded(r, P):
    hw, bh, cw, ch, sw, hh, tip = (P[k] for k in ("hw", "bh", "cw", "ch", "sw", "hh", "tip"))
    collar, under, mouth, top = levels(P)
    skeleton(r, P, "body")
    r.rrect(-cw, collar, 2 * cw, ch + 12, 8, "$collar")
    hull = soft([(-hw, 0), (hw, 0), (hw * 0.96, -bh), (-hw * 0.96, -bh)], [20, 20, 32, 32], 48)
    r.poly(hull, "$bottle", smooth=True)
    band = spline([(hw - 8, -bh * 0.7), (hw - 6.5, -bh * 0.45), (hw - 6.5, -bh * 0.22), (hw - 12, -11), (hw * 0.4,
            -6.5),
                   (-hw * 0.1, -7), (hw * 0.36, -bh * 0.13), (hw * 0.6, -bh * 0.3), (hw * 0.7, -bh * 0.5)], per=6,
                           closed=True)
    r.poly(band, "$bottle.shade", stroke="none", smooth=True)
    r.rrect(-hw * 0.64, -bh * 0.72, hw * 1.28, bh * 0.5, 15, "$label", stroke="none")
    y = -bh * 0.33
    leaf(r, 0, y, 15, 5.8, 17, True)
    leaf(r, 0, y, -15, 5.8, 17, True)
    skeleton(r, P, "pump")
    r.rrect(-sw, under - 6, 2 * sw, P["sh"] + 16, 5, "$pump.shade")
    head = [(P["back"], under), (P["back"], top), (tip + 10, top + 2), (tip + 10, mouth), (tip - 9, mouth),
            (tip - 11, under)]
    r.poly(soft(head, [10, 10, 14, 6, 6, 4], 48), "$pump", smooth=True)
    skeleton(r, P, "lotion")
    r.draw("drop")
    drop = soft(mirror(dollop(8.5, 21, mouth - 6)), 4, 28)
    r.poly([(tip + x, y) for x, y in drop], "$cream", smooth=True)
    r.draw()


def draw_simple(r, P):
    hw, bh, cw, ch, sw, tip = (P[k] for k in ("hw", "bh", "cw", "ch", "sw", "tip"))
    collar, under, mouth, top = levels(P)
    a, b = (-hw * 0.5, 14), (hw * 1.15, -bh * 0.82)
    skeleton(r, P, "body")
    c = fillet(mirror([(cw, -bh + 4), (cw * 0.94, collar)]), [0, 2.5, 2.5, 0], 3)
    r.poly(c, "$collar")
    _lit, dark = shade_split(c, (cw * 0.1, -bh + 8), (cw * 0.75, collar - 4), least=5)
    if dark:
        r.poly(dark, "$collar.shade", stroke="none")
    hull = fillet(mirror([(hw * 0.94, 0), (hw, -bh * 0.74), (cw * 1.12, -bh)]), [4, 4, 3, 3, 4, 4], 3)
    r.poly(hull, "$bottle")
    _lit, dark = shade_split(hull, a, b, least=6)
    if dark:
        r.poly(dark, "$bottle.shade", stroke="none")
    lw = hw * 0.66
    lab = fillet([(-lw, -bh * 0.18), (lw, -bh * 0.18), (lw, -bh * 0.68), (-lw, -bh * 0.68)], 3, 3)
    r.poly(lab, "$label", stroke="none")
    _lit, dark = shade_split(lab, a, b, least=5)
    if dark:
        r.poly(dark, "$label.shade", stroke="none")
    y = -bh * 0.31
    leaf(r, 0, y, 14, 5.5, 18, False)
    leaf(r, 0, y, -14, 5.5, 18, False)
    skeleton(r, P, "pump")
    r.rect(-sw, under - 4, 2 * sw, P["sh"] + 12, "$pump.shade")
    head = fillet([(P["back"], under), (P["back"] + 3, top), (cw * 0.7, top), (tip + 8, top + 7), (tip + 8, mouth),
                   (tip - 7, mouth), (tip - 9, under)], [2, 3, 2, 2.5, 1.5, 1.5, 0], 3)
    r.poly(head, "$pump")
    r.poly([(P["back"] + 1.5, under - 1), (P["back"] + 2, under - 7), (tip + 6.5, under - 3), (tip + 6.5, mouth - 1),
            (tip - 6, mouth - 1), (tip - 8, under - 1)], "$pump.shade", stroke="none")
    skeleton(r, P, "lotion")
    r.draw("drop")
    m = mouth - 5
    r.poly([(tip + x, y) for x, y in mirror([(5, m + 23), (9, m + 15), (5, m)])], "$cream")
    r.draw()


def pro_side(P, k=0.0):
    """Right wall of the bottle, bottom to top: small foot radius, straight wall, smooth shoulder into the neck."""
    hw, bh, cw = P["hw"] - k, P["bh"], P["cw"] - k
    foot = fillet([(0, -k), (hw, -k), (hw, -bh * 0.74)], [0, 6, 0], 7)[1:]
    return foot + spline([(hw, -bh * 0.74), (hw - 1.8, -bh * 0.83), (hw * 0.8, -bh * 0.915), (cw * 1.12, -bh * 0.97),
                          (cw * 0.96, -bh)], per=5, closed=False)[1:]


def draw_professional(r, P):
    hw, bh, cw, ch, sw, tip = (P[k] for k in ("hw", "bh", "cw", "ch", "sw", "tip"))
    collar, under, mouth, top = levels(P)
    skeleton(r, P, "body")
    hull = mirror(pro_side(P))
    r.poly(hull, "$bottle")
    inner = mirror(pro_side(P, 0.8))
    r.poly(clip(inner, [(hw * 0.52, -200), (200, -200), (200, 20), (hw * 0.52, 20)]), "$bottle.shade", stroke="none")
    y0, y1 = -bh * 0.2, -bh * 0.68
    r.poly([(-hw + 0.8, y0), (hw - 0.8, y0), (hw - 0.8, y1), (-hw + 0.8, y1)], "$label", stroke="none")
    r.poly([(hw * 0.52, y0), (hw - 0.8, y0), (hw - 0.8, y1), (hw * 0.52, y1)], "$label.shade", stroke="none")
    x = -hw * 0.12
    y = -bh * 0.42
    leaf(r, x, y, 9.5, 3.6, 13, True)
    leaf(r, x, y, -9.5, 3.6, 13, True)
    r.rect(x - 11, -bh * 0.36, 22, 2.6, "$bottle.shade", r=1, stroke="none")
    r.rect(x - 7, -bh * 0.3, 14, 2.4, "$bottle.shade", r=1, stroke="none")
    gloss = spline([(-hw * 0.82, -bh * 0.72), (-hw * 0.79, -bh * 0.82), (-hw * 0.6, -bh * 0.9)], per=8, closed=False)
    back = spline([(-hw * 0.5, -bh * 0.885), (-hw * 0.65, -bh * 0.81), (-hw * 0.68, -bh * 0.72)], per=8, closed=False)
    r.poly(gloss + back, "#ffffff", stroke="none")
    r.poly(fillet(mirror([(cw, -bh + 1), (cw, collar)]), [1, 2, 2, 1], 3), "$collar")
    r.rect(cw * 0.5, collar + 0.8, cw * 0.5 - 0.8, ch - 0.6, "$collar.shade", stroke="none")
    for k in range(4):
        r.rect(cw * (0.34 * k - 0.8), collar + 4, 2.2, ch - 6.5, "$collar.shade", r=1, stroke="none")
    skeleton(r, P, "pump")
    r.rect(-sw, under - 3, 2 * sw, P["sh"] + 12, "$pump")
    r.rect(sw * 0.15, under - 3, sw * 0.8, P["sh"] + 12, "$pump.shade", stroke="none")
    upper = spline([(cw * 0.7, top), (tip * 0.62, top + 1.4), (tip * 0.9, top + 4.5), (tip + 3.6, top + 11),
                    (tip + 4, mouth)], per=5, closed=False)
    lower = spline([(tip - 4, mouth), (tip - 4.6, top + 14.5), (tip - 9, under - 1.6), (cw * 0.95, under)],
                   per=5, closed=False)
    head = [(P["back"], under - 2), (P["back"], top + 3), (P["back"] + 3, top)]
    r.poly(head + upper + lower + [(P["back"] + 2, under)], "$pump")
    r.poly(lower + [(P["back"] + 2, under - 0.8), (P["back"] + 0.8, under - 4), (cw * 0.95, under - 4),
                    (tip - 8, under - 5), (tip - 2.4, top + 10), (tip - 1, top + 14), (tip - 0.4, mouth - 0.8)],
                            "$pump.shade", stroke="none")
    skeleton(r, P, "lotion")
    r.draw("drop")
    m = mouth - 4
    drop = soft(mirror(dollop(5.6, 17, m)), 2.5, 28)
    r.poly([(tip + x, y) for x, y in drop], "$cream", smooth=True)
    r.draw()


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a fat soft bottle under a chunky pill pump",
        "simple": "a straight-sided bottle with cut shoulders, a wedge nozzle and one chord shade",
        "professional": "a slim real-ratio bottle with smooth shoulders, a ribbed collar, a thin stem and a curved "
                        "nozzle, a wrap-round label and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Lotion bottle", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    skeleton(r, P, "grip")
    r.ground()
    r.view("side", {})
    r.state("idle", {"pump": {"y": in_px(0)}, "lotion": {"swap": "drop", "scale_x": 0.08, "scale_y": 0.08}})
    r.state("pressed", {"pump": {"y": in_px(P["sh"] + 1)}, "lotion": {"swap": "drop", "scale_x": 1, "scale_y": 1}})
    for name, tones in VARIANTS.items():
        main, line, collar = tones[style]
        r.variant("colour", name, colours={"bottle": main, "line": line, "collar": collar})
    r.asset(style=style, size_cm=dict(SIZE), **META)
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} lotion bottle with a pump, side view, nozzle to the right: "
                             f"{LOOK[style]}; pink bottle, deeper pink collar, white pump, cream label with a "
                             "green leaf sprig. States idle "
                             "and pressed (the pump goes down and a dollop of lotion comes out of the nozzle): do them "
                             "in turn to pump. Colours pink / light_blue / green / yellow. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "lotion_bottle"),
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
        sheet.save(os.path.join(a.out, f"lotion_bottle-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
