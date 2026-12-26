"""Video building blocks (``visual-tool`` recipes ``title_card``, ``lower_third``, ``end_card``, ``bumper``),
compiled to a scene (the same spec renders in the Gallery, as a transparent edit_video layer and in Gallery
re-renders).

The look is a composition of parts (``looks.py``: catalogue, presets, validation, random mixes); ``compose.py``
draws the parts. This module reads the block's fields, resolves the look and assembles the layers in order:
background (+ picture treatments, camera parallax) -> layout shapes -> graphics -> logo -> text (treatments +
motion per role) -> graphics on top -> transitions -> finish. Design checks: contrast, title-safe fitting, a
minimum readable hold before any exit.
"""
from __future__ import annotations

import contextvars
import math
import random
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals.looks import (ALIASES as LOOK_ALIASES, PRESETS, describe_looks, part_catalogue,  # noqa: F401
                                       random_look, resolve_look)
from src.gallery.visuals.words import snake as _snake

BLOCKS = ("title_card", "lower_third", "end_card", "bumper")
ALIASES = {"title": "title_card", "titlecard": "title_card", "intro": "title_card", "intro_card": "title_card",
           "opener": "title_card", "lowerthird": "lower_third", "name_strap": "lower_third", "strap": "lower_third",
           "chyron": "lower_third", "endcard": "end_card", "outro": "end_card", "end_screen": "end_card",
           "credits": "end_card", "section": "bumper", "chapter": "bumper", "section_bumper": "bumper",
           "interstitial": "bumper"}
from src.constants import VISUAL_FRAME_DEFAULT as DEFAULT_SIZE  # noqa: E402
_DURATION = {"title_card": 5.0, "lower_third": 5.5, "end_card": 6.0, "bumper": 3.0}
_OUT = {"title_card": True, "lower_third": True, "end_card": True, "bumper": True}
STYLES = tuple(PRESETS)
STYLE_ALIASES = LOOK_ALIASES
LOOKS = PRESETS


def doc() -> Dict[str, Tuple[str, str]]:
    common = ("look (preset " + "|".join(PRESETS) + ", default minimal; or a composition {base, colour, type, treatment, "
              "layout, background, image, graphics, motion, camera, enter, exit, finish, strap, timing, seed}: about=look "
              "lists every part), palette (theme = app colours, a dict of bg, text, muted, accent, accent2, plate, plate_text, "
              "plate_muted, or a list [bg, text, accent, accent2]), logo (Gallery image id / wiki path), logo_shape auto|circle, "
              "background (colour, picture: Gallery id / wiki path / {\"image\": id} / {\"generate\": \"prompt\"}), "
              "transparent (true: no background, a transparent layer on top of edit_video clips), hold (s before the out), "
              "out (animate out at the end), kicker (small line above), subtitle, align centre|left|right, side "
              "left|right (where a strap sits), checks (the look's design checks switched per call, about=look), "
              "default size 1920x1080 at 30 fps")
    return {
        "title_card": ("an intro / title card: title*, subtitle, kicker (small line above), " + common + "; 5 s",
                       '{"recipe": "title_card", "title": "Signal and Noise", "subtitle": "Episode 3", '
                       '"look": {"base": "editorial", "layout": {"kind": "split"}, "motion": {"title": {"effect": '
                       '"wipe_up", "unit": "word"}}}}'),
        "lower_third": ("a name strap: title* (name), subtitle (role), side left|right, " + common
                        + "; transparent by default; 5.5 s with in and out",
                        '{"recipe": "lower_third", "title": "Ada Lovelace", "subtitle": "Analyst", "look": "editorial"}'),
        "end_card": ("an outro: title* (e.g. Thanks for watching), subtitle, next (call to action: accent, larger), "
                     "items (links / handles: strings or {text, kind next|link|credit}), credits (small, dim); up to 5 "
                     "lines, grouped by kind, " + common + "; 6 s with in and out",
                     '{"recipe": "end_card", "title": "Thanks for watching", "next": "Next: part 2", "items": '
                     '["outis.example", "@outis"], "credits": ["Music: CC0 library"], "look": "editorial"}'),
        "bumper": ("a section / chapter bumper: title*, number (\"02\", \"Part 2\"), kicker, " + common
                   + "; 3 s with in and out",
                   '{"recipe": "bumper", "number": "02", "title": "Results", "look": {"base": "glitch", "layout": '
                   '{"kind": "giant"}}}'),
    }


def image_refs(fields: Dict[str, Any]) -> List[str]:
    """Picture refs the block draws (logo, picture background) for visual_sources to decode."""
    from src.gallery.visuals.scene import _is_picture
    low = {_snake(k): v for k, v in (fields or {}).items()}
    out = []
    logo = low.get("logo")
    if isinstance(logo, str) and logo.strip():
        out.append(logo.strip())
    bg = low.get("background", low.get("bg"))
    if _is_picture(bg):
        ref = bg if isinstance(bg, str) else next((bg.get(k) for k in ("image", "ref", "src", "id")
                                                    if isinstance(bg.get(k), str)), None)
        if ref:
            out.append(ref.strip())
    return out


def _brush(c: _C, x: float, y: float, w: float, h: float, seed: int = 1) -> str:
    """Ragged stripe path (dry-brush edges), deterministic per seed."""
    def rnd(i):
        z = math.sin((i + seed * 101) * 12.9898) * 43758.5453
        return z - math.floor(z)
    n = 90

    def edge(i, off):
        slow = math.sin(i * 0.21 + seed) * 0.025 + math.sin(i * 0.53 + seed * 2) * 0.015
        return h * (slow + 0.035 * (rnd(i + off) - 0.5) + (0.03 * rnd(i + off + 7) if rnd(i + off + 3) > 0.85 else 0))
    top = [(x + w * i / n, y + edge(i, 0)) for i in range(n + 1)]
    bot = [(x + w * i / n, y + h - edge(i, 50)) for i in range(n, -1, -1)]
    tail_r = [(x + w + h * 0.08 * rnd(90 + j), y + h * j / 6) for j in range(1, 6)]
    tail_l = [(x - h * 0.1 * rnd(120 + j), y + h * (6 - j) / 6) for j in range(1, 6)]
    pts = top + tail_r + bot + tail_l
    return "M" + " L".join(f"{px:.1f} {py:.1f}" for px, py in pts) + " Z"


def _glitch_line(c: _C, ln: Line, t0: float, k: int) -> List[Dict[str, Any]]:
    """RGB split copies with jitter bursts, sliced displacement, flicker-in."""
    burst = f"max(0, rand(floor(t*7) + {k * 13}) - 0.82)*6"
    settle = f"max(0, 1 - (t - {t0:g})/0.7)"
    amp = c.px(14 if ln.size > c.px(60) else 6)
    jx = f"{amp:g}*({settle} + {burst})*noise(t*31 + {k * 7})"
    out = []
    for colour, sign in (("accent2", -1), ("accent", 1)):
        out.append(ln.el(c, colour=c.c(colour), blend="screen",
                         x=f"{ln.x:g} + {sign}*({c.px(3 if ln.size > c.px(60) else 1.5):g} + {jx})",
                         opacity=f"clamp((t - {t0:g})*6, 0, 1)*0.9"))
    flick = f"clamp(floor(rand(floor(t*30)) + (t - {t0:g})*2.4), 0, 1)"
    out.append(ln.el(c, opacity=flick))
    bx, by, bw, bh = ln.box(c.px(8))
    for s in range(3):
        sy = by + bh * (0.18 + 0.3 * s)
        shift = f"{c.px(26 if ln.size > c.px(60) else 10):g}*{burst.replace('floor(t*7)', f'floor(t*9) + {s * 5}')}" \
                f"*sign(noise(t*13 + {s}))"
        out.append({"type": "group", "clip": [round(bx - c.px(80), 2), round(sy, 2), round(bw + c.px(160), 2),
                                              round(bh * 0.12, 2)], "x": shift,
                    "children": [ln.el(c, opacity=flick)]})
    return out


def _jitter(c: _C, ln: Line, t0: float, k: int) -> List[Dict[str, Any]]:
    """Stop-motion jitter (8 positions a second), flicker in, slight turn."""
    fps = 8
    j = c.px(3.5 if ln.size > c.px(60) else 1.5)
    el = ln.el(c, x=f"{ln.x:g} + {j:g}*(rand(floor(t*{fps}) + {k * 3})*2 - 1)",
               y=f"{ln.y:g} + {j:g}*(rand(floor(t*{fps}) + {k * 3 + 1})*2 - 1)",
               rotate=f"0.5*(rand(floor(t*{fps}) + {k * 3 + 2})*2 - 1)",
               opacity=f"clamp(floor(rand(floor(t*24) + {k}) + (t - {t0:g})*2.2), 0, 1)")
    return [el]


def _flag(v, path: str, raw: Any) -> bool:
    """True / false (yes / no / on / off / 1 / 0); anything else is an error."""
    if isinstance(raw, bool):
        return raw
    word = str(raw).strip().lower()
    if word in ("true", "yes", "on", "1"):
        return True
    if word in ("false", "no", "off", "0", "", "none"):
        return False
    v.err(path, f"true or false, got {raw!r}")
    return False


def _fields(v, kind: str) -> Dict[str, Any]:
    F: Dict[str, Any] = {}
    F["title"] = v.text(v.get("title", "name", "text", "heading", "headline"), 120)
    if not F["title"]:
        v.err("title", "required: the main line (a name for lower_third)")
    F["subtitle"] = v.text(v.get("subtitle", "role", "tagline", "caption", "subheading", "description"), 160)
    F["kicker"] = v.text(v.get("kicker", "eyebrow", "overline", "label"), 60)
    F["number"] = v.text(v.get("number", "chapter", "section", "index", "part"), 24) if kind == "bumper" else ""
    if kind == "end_card":
        F["items"] = _end_items(v)
    logo = v.get("logo", "image", "picture")
    F["logo"] = logo.strip() if isinstance(logo, str) and logo.strip() else ""
    F["side"] = _snake(v.get("side", default="left"))
    if F["side"] not in ("left", "right"):
        v.err("side", "left or right")
    return F


ITEM_KINDS = ("next", "link", "credit")


def _end_items(v) -> List[Tuple[str, str]]:
    """[(text, kind)]: ``next`` (call to action), ``items`` / ``links`` (strings or {text, kind}), ``credits``."""
    raw: List[Tuple[Any, str]] = []

    def add(val, kind):
        for x in (val if isinstance(val, list) else [val]):
            if isinstance(x, dict):
                k = _snake(x.get("kind") or kind)
                if k not in ITEM_KINDS:
                    v.err("items", f"kind {k!r}: one of {', '.join(ITEM_KINDS)}")
                    k = kind
                raw.append((x.get("text") or x.get("label") or "", k))
            elif x not in (None, ""):
                raw.append((x, kind))
    add(v.get("next", "cta", "up_next", default=[]), "next")
    add(v.get("items", "lines", "links", default=[]), "link")
    add(v.get("credits", default=[]), "credit")
    out = [(v.text(t, 80), k) for t, k in raw if v.text(t, 80)]
    if len(out) > 5:
        v.notes.append("end_card shows 5 items; the rest were left out.")
    out = out[:5]
    return sorted(out, key=lambda tk: ITEM_KINDS.index(tk[1]))


def _look_arg(v) -> Any:
    """look (name or composition); a style field naming a preset counts too (the visual styles classic / outline /
    ... are another axis and are left alone)."""
    look = v.get("look")
    if look not in (None, ""):
        return look
    style = _snake(v.get("style", default=""))
    style = LOOK_ALIASES.get(style, style)
    return style if style in PRESETS else "minimal"


def _merge_tracks(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Animate dicts joined (enter keys early, exit keys late on the same prop)."""
    out = {k: list(val) for k, val in a.items()}
    for k, keys in b.items():
        if k == "origin":
            out[k] = keys
            continue
        out[k] = sorted(out.get(k, []) + list(keys), key=lambda kk: kk[0])
    return out


def _clean(els: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    for e in els:
        for k in [k for k in e if k.startswith("_") and k != "_item"]:
            e.pop(k)
        if isinstance(e.get("children"), list):
            _clean(e["children"])
    return els


def _logo(c, L, ref: str, shape: str, t0: float) -> List[Dict[str, Any]]:
    from src.gallery.visuals.compose import _k, _r
    if not L.logo:
        return []
    x, y, size = L.logo
    pic = c.v.images.get(ref)
    aspect = (pic.width / pic.height) if pic is not None and pic.height else 1.0
    w, h = (size * aspect, size) if aspect <= 1.6 else (size * 1.6, size * 1.6 / aspect)
    img = {"type": "image", "ref": ref, "x": _r(x), "y": _r(y + (size - h) / 2), "w": _r(w), "h": _r(h), "fit": "contain"}
    if shape == "circle":
        img.update({"fit": "cover", "w": _r(size), "h": _r(size), "r": _r(size / 2), "y": _r(y)})
    cx, cy = img["x"] + img["w"] / 2, img["y"] + img["h"] / 2
    img["origin"] = [_r(cx), _r(cy)]
    m = c.look["motion"].get("logo") or {"effect": "scale", "duration": 0.8, "ease": "expo"}
    eff, d, ease = m["effect"], c.t(m["duration"]), m.get("ease", "expo")
    if eff in ("scale", "slam", "counter", "split_flap"):
        img["animate"] = {"scale": _k((t0, 0.6 if eff != "slam" else 1.5, ease), (t0 + d, 1)), "opacity": _k((t0, 0), (t0 + d * 0.4, 1))}
    elif eff in ("rise", "drop"):
        img["animate"] = {"y": _k((t0, _r(img["y"] + (size * 0.3 if eff == "rise" else -size * 0.3)), ease), (t0 + d, img["y"])),
                          "opacity": _k((t0, 0), (t0 + d * 0.5, 1))}
    elif eff == "rotate":
        img["animate"] = {"rotate": _k((t0, -30, ease), (t0 + d, 0)), "opacity": _k((t0, 0), (t0 + d * 0.5, 1))}
    elif eff in ("blur", "tracking_in", "tracking_out"):
        img["animate"] = {"blur": _k((t0, c.px(16), "out"), (t0 + d, 0)), "opacity": _k((t0, 0), (t0 + d * 0.7, 1))}
    elif eff in ("glitch", "jitter"):
        img["opacity"] = f"clamp(floor(rand(floor(t*30) + 3) + (t - {t0:g})*2.4), 0, 1)"
    elif eff.startswith("wipe_"):
        img.update({"clip_x": img["x"], "clip_y": img["y"], "clip_h": img["h"], "clip_w": 0,
                    "animate": {"clip_w": _k((t0, 0, ease), (t0 + d, img["w"]))}})
    else:
        img["animate"] = {"opacity": _k((t0, 0), (t0 + d, 1))}
    return [img]


def _avoid_boxes(raw: Any, W: float, H: float, notes: Optional[List[str]] = None
                 ) -> List[Tuple[float, float, float, float]]:
    from src.gallery.visuals import units as U
    out = []
    for i, b in enumerate(raw if isinstance(raw, list) else []):
        where = f"avoid[{i}]"
        if not isinstance(b, (list, tuple)) or len(b) != 4:
            if notes is not None:
                notes.append(f"{where} ignored: a box is [x0, y0, x1, y1] (px, \"NN%\" or words)")
            continue
        try:
            x0, y0, x1, y1 = (U.position(v, ax, (W, H), where=f"{where}[{k}]")
                              for k, (v, ax) in enumerate(zip(b, ("x", "y", "x", "y"))))
        except U.UnitError as exc:
            if notes is not None:
                notes.append(f"{exc} (box ignored)")
            continue
        if notes is not None:
            for k, (v, key) in enumerate(zip(b, ("x", "y", "x2", "y2"))):
                note = U.fraction_note(key, v)
                if note:
                    notes.append(f"{where}[{k}]: {note}")
        if x1 > x0 and y1 > y0:
            out.append((x0, y0, x1, y1))
        elif notes is not None:
            notes.append(f"{where} ignored: x1, y1 must be right of and below x0, y0")
    return out


PLACEMENT_NOTES: "contextvars.ContextVar[Optional[List[str]]]" = contextvars.ContextVar("block_placement_notes",
                                                                                       default=None)


def _avoid_subjects(c, L, v) -> None:
    """An overlay title (transparent title_card over picture) with ``avoid`` boxes (the subjects; edit_video fills
    them from the animation under it when it knows its characters): the text block moves to the corner band
    (lower left, lower right, upper left, upper right) that overlaps them least; without boxes it keeps the
    lower-left band."""
    mx, my = c.W * 0.02, c.H * 0.05
    boxes = [(b[0] - mx, b[1] - my, b[2] + mx, b[3] + my + c.H * 0.03)
             for b in _avoid_boxes(v.get("avoid", default=None), c.W, c.H, v.notes)]
    if not boxes:
        return
    x0 = min(ln.left() for ln in L.lines)
    x1 = max(ln.left() + ln.w for ln in L.lines)
    y0 = min(ln.top() for ln in L.lines)
    y1 = max(ln.bottom() for ln in L.lines)
    pad = c.H * 0.03
    w, h = x1 - x0 + 2 * pad, y1 - y0 + 2 * pad
    sx, sy = c.W * c.safe, c.H * c.safe_y

    def cost(bx: float, by: float) -> float:
        return sum(max(0.0, min(bx + w, b[2]) - max(bx, b[0])) * max(0.0, min(by + h, b[3]) - max(by, b[1]))
                   for b in boxes)
    here = (x0 - pad, y0 - pad)
    edge = c.H * 0.05
    names = ["lower left", "lower right", "upper left", "upper right", "lower left", "lower right",
             "upper left", "upper right", "lower left", "lower right"]
    low_t = max(here[1], c.H - sy - h)
    low_a = max(here[1], c.H - edge - h)
    spots = [here, (c.W - sx - w, here[1]), (sx, sy), (c.W - sx - w, sy), (sx, low_t), (c.W - sx - w, low_t),
             (sx, edge), (c.W - sx - w, edge), (sx, low_a), (c.W - sx - w, low_a)]

    def pick(pool):
        return min(pool, key=lambda p: (round(cost(*p) / max(1.0, w * h), 2), spots.index(p)))
    best = pick(spots[:6])  # title-safe first; the action-safe edge only when it clears what they cannot
    if cost(*best) > 0.5:
        edge_best = pick(spots[6:])
        if cost(*edge_best) <= 0.5:
            best = edge_best
    dx, dy = best[0] - here[0], best[1] - here[1]
    if abs(dx) < 1 and abs(dy) < 1:
        return
    for ln in L.lines:
        ln.x += dx
        ln.y += dy
    if L.logo:
        lx, ly, ls = L.logo
        L.logo = (lx + dx, ly + dy, ls)
    bx, by, bw, bh = L.box
    L.box = (bx + dx, by + dy, bw, bh)
    k = spots.index(best)
    where = names[k] + ("" if k < 6 else " (action-safe edge: every title-safe spot overlaps them)")
    note = f"title moved to the {where} to keep clear of the subjects (avoid)"
    v.notes.append(note)
    sink = PLACEMENT_NOTES.get()
    if sink is not None:
        sink.append(note)


def build(kind: str, v, fr) -> Tuple[List[Dict[str, Any]], float]:
    """(elements, duration); sets fr["background"] / fr["poster"] / fr["fps"] and v.summary."""
    from src import constants as cst
    from src.gallery.visuals import compose as K
    from src.gallery.visuals.scene import _is_picture
    errs: List[str] = []
    spec = _look_arg(v)
    call_checks = v.get("checks", "design_checks")
    if call_checks not in (None, "", {}):
        own = spec.get("checks") if isinstance(spec, dict) else None
        merged = {**own, **call_checks} if isinstance(own, dict) and isinstance(call_checks, dict) else call_checks
        spec = {**spec, "checks": merged} if isinstance(spec, dict) else {"base": spec, "checks": merged}
    _name, look = resolve_look(spec, errs, v.notes)
    for e in errs:
        where, _sep, msg = e.partition(": ")
        v.err(where, msg)
    from src.gallery.visuals.looks import checks_off
    off = checks_off(look["checks"])
    if off:
        v.notes.append("Design checks off: " + ", ".join(f"{k} ({look['checks'][k]})" if k == "fit" else k for k in off)
                       + "; the given values are used as they are.")
    F = _fields(v, kind)
    trans = v.get("transparent", "overlay", default=(kind == "lower_third"))
    transparent = _flag(v, "transparent", trans)
    bg = v.get("background", "bg")
    picture = bg if _is_picture(bg) and not transparent else None
    align = _snake(v.get("align", default=""))
    if align:
        if align not in ("center", "centre", "middle", "left", "start", "right", "end"):
            v.err("align", "centre, left or right")
        else:
            look["layout"]["align"] = {"center": "centre", "middle": "centre", "start": "left", "end": "right"}.get(align, align)
    hold = v.num("hold", v.get("hold"), 0, float(cst.VISUAL_SCENE_MAX_DURATION), None)
    out_raw = v.get("out", "exit", "animate_out", default=_OUT[kind])
    want_out = _flag(v, "out", out_raw)
    v.used.update({"logo_shape", "duration", "colours", "colors", "look", "exit", "animate_out", "overlay",
                   "avoid"})
    overlay = kind == "title_card" and transparent
    if overlay:
        lay = look["layout"]
        if lay.get("kind") not in ("centred", "asymmetric"):
            look["layout"] = lay = {**lay, "kind": "asymmetric", "column": 1}
        look["layout"] = {**lay, "y": f"{float(cst.VISUAL_BLOCK_OVERLAY_Y) * 100:g}%"}
        look["graphics"] = [g for g in look["graphics"] if g.get("kind") in ("rule", "bar", "brackets")]
    c = K.Ctx(v, fr, kind, look, v.get("palette", "colours", "colors"), transparent, picture)
    c.overlay = overlay
    if v.errors or not F["title"]:
        return [], 1.0
    strap = kind == "lower_third"
    L = K.layout_strap(c, F) if strap else K.layout(c, F)
    c.align = next((ln.anchor for ln in L.lines if ln.role == "title"), "start")
    if overlay and L.lines:
        _avoid_subjects(c, L, v)
    scrim: List[Dict[str, Any]] = []
    if overlay and L.lines:
        x0 = min(ln.left() for ln in L.lines)
        x1 = max(ln.left() + ln.w for ln in L.lines)
        y0 = min(ln.top() for ln in L.lines)
        y1 = max(ln.bottom() for ln in L.lines)
        pad = max(0.0, min(c.H * 0.025, (c.H * 0.2 - (y1 - y0)) / 2))
        padx = max(pad, c.W * 0.015)
        t_sc = 0.3 if strap else float(look["timing"]["start"])
        scrim = [{"type": "rect", "x": K._r(x0 - padx), "y": K._r(y0 - pad), "w": K._r(x1 - x0 + 2 * padx),
                  "h": K._r(y1 - y0 + 2 * pad), "r": K._r(pad * 0.5), "fill": c.c("plate"), "opacity": 0.86,
                  "animate": {"opacity": K._k((max(0.0, t_sc - 0.05), 0), (t_sc + c.t(0.3), 0.86))}}]
        for ln in L.lines:
            ln.colour = K.plate_ink(c, c.c("plate_text" if ln.role == "title" else
                                           "plate_muted" if ln.role != "kicker" else "accent"), "plate", 0.86, ln.weight)
    strap_els = K.strap(c, L) if strap else []
    tm = look["timing"]
    t_in = 0.3 if strap else float(tm["start"])
    enter = look["enter"]
    if not strap and enter["kind"] in ("wipe", "colour_block", "iris", "blinds") and not transparent:
        t_in = 0.0
    order = [ln for ln in L.lines if ln.role in ("kicker", "number")] + [ln for ln in L.lines if ln.role == "title"] + \
        [ln for ln in L.lines if ln.role not in ("kicker", "number", "title")]
    t = t_in + (0.3 if F["logo"] and not strap else 0.0)
    text_els: List[Dict[str, Any]] = []
    under_t: List[Dict[str, Any]] = []
    over_t: List[Dict[str, Any]] = []
    settle = t
    t_title = None
    prev_role = None
    starts: Dict[str, float] = {}
    for k, ln in enumerate(order):
        if prev_role is not None and ln.role != prev_role:
            t += c.t(tm["gap"])
        if ln.role == "title" and t_title is None:
            t_title = t
        starts.setdefault(ln.role, t)
        els, end = K.text_motion(c, ln, t, k)
        els = [{**e, "_item": ln.role} for e in els]
        if strap and ln.role == "title" and L.role("subtitle"):
            els = [{"type": "group", "_name": True, "children": els}]
        u, o = K.treatments(c, ln, t)
        if getattr(ln, "vertical", None) is not None:
            els = K._vertical(c, els, ln)
        if getattr(ln, "ticker", None) is not None:
            els = K._ticker(c, els, ln)
        text_els += els
        under_t += u
        over_t += o
        settle = max(settle, end)
        mot = look["motion"].get(ln.role) or look["motion"]["default"]
        t += c.t(mot["stagger"]) * 2 + (c.t(0.12) if ln.role == prev_role else 0)
        prev_role = ln.role
    ring = getattr(L, "radial_text", None)
    if ring:
        text_els += K._ring_text(c, ring, t_in)
    t_title = t_title if t_title is not None else t_in
    want = v.num("duration", v.low.get("duration"), 0.5, float(cst.VISUAL_SCENE_MAX_DURATION), None)
    min_hold = max(float(look["guard"]["min_hold"]), float(tm["hold_min"]))
    out_len = c.t(look["exit"]["duration"]) if want_out and look["exit"]["kind"] != "cut" else (0.05 if want_out else 0.0)
    if not look["checks"]["min_hold"]:
        min_hold = 0.0
    base = max(want or _DURATION[kind], settle + min_hold + out_len) if look["checks"]["min_hold"] else \
        (want or max(_DURATION[kind], settle + out_len))
    duration = base if hold is None else settle + max(hold, 0.0) + out_len
    duration = min(float(cst.VISUAL_SCENE_MAX_DURATION), duration)
    last = 1.0 / min(float(fr.get("fps") or cst.VISUAL_BLOCK_FPS), float(cst.VISUAL_SCENE_DRAFT_FPS))
    t_out = max(settle, duration - out_len - last) if want_out else None
    fr["poster"] = round(min(settle + 0.2, (t_out or duration) - 0.05), 3)
    fr["background"] = "none" if transparent else c.pal["bg"]
    ground: List[Dict[str, Any]] = [] if strap else K.background(c)
    if picture is not None:
        ref = picture if isinstance(picture, str) else next((picture.get(k) for k in ("image", "ref", "src", "id")
                                                              if isinstance(picture.get(k), str)), "")
        new, layers, motion = K.treated_picture(c, ref)
        dim = [] if any(p["kind"] == "dim" for p in look["image"]) else [
            {"type": "rect", "x": 0, "y": 0, "w": c.W, "h": c.H, "fill": "#000000", "opacity": 0.4}]
        ground = [{"type": "image", "ref": new, "x": 0, "y": 0, "w": c.W, "h": c.H, "fit": "cover",
                   "origin": [c.W / 2, c.H / 2], **motion}] + layers + dim
    g_under, g_over = K.graphics(c, L, t_title) if not strap else ([], [])
    content: List[Dict[str, Any]] = list(scrim)
    content += strap_els
    if strap and L.role("subtitle") and "subtitle" in starts:
        name_ln = L.role("title")
        _x, by, _w, bh = L.box
        dy = K._r((by + bh / 2) - (name_ln[0].top() + name_ln[-1].bottom()) / 2)
        ts, tr = starts.get("title", t_in), starts["subtitle"]
        for e in text_els:
            if e.pop("_name", None) and dy:
                e["animate"] = {"y": K._k((ts, dy, "step"), (tr, dy, "in_out"), (tr + c.t(0.45), 0))}
    for i, e in enumerate(L.under):
        if "_card" in e or "_cell" in e:
            tt = 0.1 + 0.06 * max(0, int(e.get("_card", e.get("_cell", 0))))
            e.setdefault("animate", {})["opacity"] = K._k((tt, 0), (tt + c.t(0.4), e.get("opacity", 1)))
    content += L.under + g_under + under_t
    if F["logo"]:
        shape = _snake(v.get("logo_shape", default="auto"))
        content += _logo(c, L, F["logo"], "circle" if shape == "circle" else "auto", 0.1 if strap else t_in - 0.15)
    content += text_els + over_t
    if L.wrap:
        content = [{"type": "group", **L.wrap, "children": content}]
    cam, cam_bg = K.camera(c)
    bg_group = {"type": "group", "children": ground, **cam_bg} if ground else None
    main = {"type": "group", "children": content}
    enter_layers, enter_props = K.transition(c, "enter", 0.0)
    anim: Dict[str, Any] = {}
    for kk, val in enter_props.items():
        if kk == "origin":
            main["origin"] = val
        else:
            anim[kk] = val
    exit_layers: List[Dict[str, Any]] = []
    if t_out is not None:
        exit_layers, exit_props = K.transition(c, "exit", t_out)
        anim = _merge_tracks(anim, {kk: vv for kk, vv in exit_props.items() if kk != "origin"})
        if "origin" in exit_props:
            main["origin"] = exit_props["origin"]
    if anim:
        main["animate"] = anim
    scene_kids = ([bg_group] if bg_group else []) + [main]
    els: List[Dict[str, Any]] = [{"type": "group", "children": scene_kids, **cam}] if cam else scene_kids
    els += g_over + enter_layers + exit_layers + K.finish(c)
    fr["fps"] = fr["fps"] or float(cst.VISUAL_BLOCK_FPS)
    what = {"title_card": "Title card", "lower_third": "Name strap", "end_card": "End card",
            "bumper": "Section bumper"}[kind]
    v.summary = f"{what}: {F['title']}" + (f", {F['subtitle']}" if F["subtitle"] else "")
    return _clean(els), round(duration, 2)
