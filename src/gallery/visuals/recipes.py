"""ready-made animations (``visual-tool`` kind ``recipe``), each compiled to a scene spec.

transfer (things move A -> B), cycle (stages in a loop), before_after, counter / progress, field (1-D row or 2-D
grid of values over time from data frames, a maths formula of x, y, t, i, j, or a workspace values file the
python route wrote; colours from ``colourscale``), particles (dots streaming along a path), annotate (a picture
with hotspots and callout cards; ``annotate.py``).
``to_scene(name, fields, theme, style) -> (scene dict, notes)``.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.gallery.visuals import text as T
from src.gallery.visuals.schema import VisualError
from src.gallery.visuals.theme import PALETTES
from src.gallery.visuals.words import snake as _snake

RECIPES = ("transfer", "cycle", "before_after", "counter", "progress", "field", "particles", "annotate",
           "title_card", "lower_third", "end_card", "bumper", "cutout")
_ALIASES = {"move": "transfer", "send": "transfer", "loop": "cycle", "stages": "cycle", "compare": "before_after",
            "beforeafter": "before_after", "count": "counter", "count_up": "counter", "number": "counter",
            "progress_bar": "progress", "grid": "field", "cells": "field", "heatmap": "field",
            "stream": "particles", "particle": "particles", "callouts": "annotate", "hotspots": "annotate",
            "annotated": "annotate", "annotation": "annotate", "labelled": "annotate",
            "cutout_animation": "cutout", "cut_out": "cutout", "characters": "cutout", "rig": "cutout",
            "puppet": "cutout"}
from src.gallery.visuals.blocks import ALIASES as _BLOCK_ALIASES, BLOCKS as _BLOCKS  # noqa: E402
_ALIASES.update(_BLOCK_ALIASES)

_COMMON_DOC = ("common: title, width, height (px, default 1920x1080; layout recipes draw at 800x450 and scale to it; lengths you give are px of your frame), duration (s), fps, loop (true | false | "
               "count), background, font mono|sans, alt, theme dark|light; colour (theme token or #rrggbb) on "
               "transfer, cycle, before_after, counter, progress, particles; any other key is an error")
_DOCS = {
    "transfer": ("things move from A to B: from* (label or {label, icon}), to*, items (count, default 6, or a "
                 "list of short labels), label (on the arrow), icon (app icon for each thing), step (s between "
                 "things, 0.5), travel (s per trip, 1.4), arc (px of the frame the path bows up; 0 = on the line), counter "
                 "(true: k/N at B)",
                 '{"recipe": "transfer", "from": "Phone", "to": "Server", "items": 5, "label": "uploads", '
                 '"icon": "file-text"}'),
    "cycle": ("stages in a loop, a marker goes round and each stage lights up: stages* (2-10 labels or "
              "{label, detail}), centre (label in the middle), step (s per stage, 1.2)",
              '{"recipe": "cycle", "stages": ["Plan", "Build", "Test", "Ship"], "centre": "Release"}'),
    "before_after": ("two states: before* and after* (text, list of lines or {label, value, items, caption}), "
                     "mode side (default; after builds line by line) | swap (cross-fade in place), step (s per line), "
                     "before_label / after_label (the headings, default Before / After)",
                     '{"recipe": "before_after", "before": {"value": "12 s", "items": ["3 servers"]}, '
                     '"after": {"value": "2 s", "items": ["1 server", "cache"]}}'),
    "counter": ("numbers count up: to* (or items [{label, from, to, prefix, suffix, decimals}], up to 4), from "
                "(0), label, prefix, suffix, decimals, count (s, 2), hold (s the end stays, 1.5); with items, a "
                "top-level from / prefix / suffix / decimals is every item's default",
                '{"recipe": "counter", "items": [{"label": "Users", "to": 12840}, {"label": "Uptime", "to": 99.9, '
                '"suffix": "%"}]}'),
    "progress": ("a bar fills with its number: to* (value), max (100), label, suffix (default %), from (0), "
                 "count (s, 2), hold (s the end stays, 1.5); items [{label, to, max, suffix, from}] for up to 4 "
                 "bars (a top-level max / suffix / prefix / decimals / from is every item's default)",
                 '{"recipe": "progress", "label": "Upload", "to": 72}'),
    "field": ("a 1-D row or 2-D grid of values over time, cells coloured by a scale. One of: values (a frame "
              "[..] / [[..], ..] or a list of frames; times (s) optional; in-between frames interpolated), formula "
              "(maths string of x, y (cell position across x_range / y_range, default 0-1), t (s), i, j (column, "
              "row), n, m (columns, rows), dur; cols (40 1-D / 32 2-D), rows (makes it 2-D), frames (samples, "
              "default 10/s); no t = a still), source (workspace .csv / .tsv / .json of frames, e.g. from "
              "outis_anim export_field; or from_workspace with recipe field). interpolate value|colour|step; "
              "scale (palette name, stops or {palette, range, min, max, centre, percentile, reverse}; or min, max, "
              "range auto|fixed|frame|log|symmetric|percentile beside it); show cells|bars|both (1-D); unit; "
              "legend (true; labels update when the range moves); frame_label (true) / frame_labels [..]; duration "
              "(s, the whole length, end hold included); hold (s the last frame stays, inside duration); grid "
              "auto|lines|none (gaps between cells; auto: only on big cells)",
              '{"recipe": "field", "title": "Travelling wave", "formula": "sin(6.28*(2*x - t/dur))", "cols": 60, '
              '"scale": {"palette": "coolwarm", "range": "symmetric"}, "duration": 4}'),
    "particles": ("dots stream along a path: path (SVG d, points [[x, y], ...], or line|arc|wave|circle), n (24), "
                  "travel (s per trip, 3), spread (px of the frame; default 1.8% of the height), r (dot radius px; default 0.8% of the height), show_path (true), from_label, to_label, "
                  "fade (true; open paths)",
                  '{"recipe": "particles", "path": "arc", "n": 30, "from_label": "Source", "to_label": "Sink"}'),
}
from src.gallery.visuals.annotate import doc as _annotate_doc  # noqa: E402
_DOCS["annotate"] = _annotate_doc()
from src.gallery.visuals.blocks import doc as _blocks_doc  # noqa: E402
_DOCS.update(_blocks_doc())
_DOCS["cutout"] = ("rigged characters (fox, rabbit, dog, cat, person, bird, plants + saved rigs) act out beats: "
                   "characters [{id, rig, at}], beats [{who, do (walk, run, gallop, hop, idle, look_around, "
                   "crouch_pounce, jump, wave, nod, tail_wag, ...), to, start, speed}], scenery; names only "
                   "(L1), numbers (L2), poses / paths (L3), own rigs / motions (L4): about=cutout",
                   '{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "fox", "rig": "fox", "at": '
                   '"left"}], "beats": [{"who": "fox", "do": "walk", "to": "right"}]}')


def describe(name: Any = None) -> str:
    key = _name(name, quiet=True)
    if key == "cutout":
        from src.gallery.visuals.cutout import describe as cutout_doc
        return cutout_doc()
    if key:
        doc, ex = _DOCS[key]
        extra = []
        if key == "field":
            from src.gallery.visuals.colourscale import describe as scale_doc
            from src.gallery.visuals.expr import help_text
            extra = ["  " + scale_doc() + ".", "  formula: " + help_text(FIELD_NAMES) + ".",
                     '  More: {"formula": "exp(-((x-0.5)^2 + (y-0.5)^2)/(0.02 + 0.05*t))", "rows": 24} (2-D); '
                     '{"values": [[0, 5, 0], [2, 1, 2]], "times": [0, 3]}; {"source": "data/frames.csv"}.']
        return "\n".join([f"recipe {key}: {doc}.", "  " + _COMMON_DOC + "."] + extra + ["Example: " + ex])
    lines = ["recipe: ready animations in one call; fields.recipe (or template) = one of " + ", ".join(RECIPES)
             + "; " + _COMMON_DOC + "."]
    for k in RECIPES:
        doc, ex = _DOCS[k]
        lines.append(f"  {k}: {doc}. e.g. {ex}")
    return "\n".join(lines)


def recipe_name(name: Any, fields: Optional[Dict[str, Any]] = None) -> str:
    """Canonical recipe for a kind name (``recipe`` reads ``fields.recipe``); VisualError when unknown."""
    return _name(name, fields)


def _name(name: Any, fields: Optional[Dict[str, Any]] = None, quiet: bool = False) -> str:
    key = _snake(name)
    if key in ("recipe", "", "none") and isinstance(fields, dict):
        key = _snake(fields.get("recipe") or fields.get("kind") or "")
    key = _ALIASES.get(key, key)
    if key in RECIPES:
        return key
    if quiet:
        return ""
    from src.gallery.visuals.library_refs import reference
    from src.gallery.visuals.words import close
    raise VisualError(f"unknown recipe {key or '(missing)'!r}" + close(key, RECIPES + tuple(_ALIASES), 0.6)
                      + f": give recipe = one of {', '.join(RECIPES)}." + reference("recipe"))


# ── validation helpers ────────────────────────────────────────────────────

class _V:
    def __init__(self, recipe: str, raw: Dict[str, Any]):
        self.recipe = recipe
        self.low = {_snake(k): v for k, v in raw.items()}
        self.errors: List[str] = []
        self.notes: List[str] = []
        self.primary: set = set()
        self.summary = ""
        self.loaded: Optional[Dict[str, Any]] = None
        self.images: Dict[str, Any] = {}
        self.used = {"recipe", "kind", "template", "theme", "style", "title", "width", "height", "duration", "fps",
                     "loop", "background", "bg", "font", "alt"}

    def err(self, path: str, msg: str):
        if len(self.errors) < 12:
            self.errors.append(f"{path}: {msg}")

    def get(self, *names, default=None):
        if names:
            self.primary.add(names[0])
        for n in names:
            self.used.add(n)
            if n in self.low and self.low[n] not in (None, ""):
                return self.low[n]
        return default

    def num(self, path: str, v: Any, lo: Optional[float] = None, hi: Optional[float] = None,
            default: Optional[float] = None) -> Optional[float]:
        if v is None or v == "":
            return default
        if isinstance(v, bool):
            self.err(path, f"expected a number, got {v!r}")
            return default
        try:
            n = float(str(v).replace(",", "").strip().rstrip("%s")) if isinstance(v, str) else float(v)
        except (TypeError, ValueError):
            self.err(path, f"expected a number, got {v!r}")
            return default
        if math.isnan(n) or math.isinf(n):
            self.err(path, "expected a finite number")
            return default
        if lo is not None and n < lo or hi is not None and n > hi:
            rng = f"{lo:g} to {hi:g}" if lo is not None and hi is not None else (f">= {lo:g}" if lo is not None
                                                                                else f"<= {hi:g}")
            self.err(path, f"{n:g} is out of range ({rng})")
            return default
        return n

    def length(self, path: str, v: Any, lo: float, hi: float, default: float, design: Tuple[float, float]
               ) -> float:
        """A length the agent gives (px of the frame, "NNpx", "NN%" of the height), returned in the recipe's design
        units (frame px / design_k); ``lo`` / ``hi`` / ``default`` are design units, the range in the error
        is frame px."""
        if v is None or v == "":
            return default
        from src.gallery.visuals import units as U
        k = float(getattr(self, "design_k", 1.0) or 1.0)
        try:
            px = U.length(v, "y", (design[0] * k, design[1] * k), where=path)
        except U.UnitError as exc:
            self.err(path, str(exc).split(": ", 1)[-1] if str(exc).startswith(path) else str(exc))
            return default
        if not lo * k - 1e-9 <= px <= hi * k + 1e-9:
            self.err(path, f"{px:g} px is out of range ({lo * k:g} to {hi * k:g} px)")
            return default
        note = U.fraction_note(path, v)
        if note:
            self.notes.append(note)
        return px / k

    def text(self, v: Any, limit: int = 120) -> str:
        return T.clean(v, limit) if v not in (None, "") else ""

    def done(self):
        if self.errors:
            from src.gallery.visuals.library_refs import reference
            raise VisualError(f"Invalid {self.recipe if self.recipe == 'cutout' else 'recipe ' + self.recipe}:\n- " + "\n- ".join(self.errors)
                              + reference(self.recipe, describe(self.recipe)))
        unknown = [k for k in self.low if k not in self.used]
        if unknown:  # An unknown key is an error, never a render without it
            from src.gallery.visuals.library_refs import reference
            from src.gallery.visuals.words import close
            known = sorted(k for k in self.used if k not in ("kind", "template", "image_sizes", "library"))
            what = "cutout" if self.recipe == "cutout" else "recipe " + self.recipe
            raise VisualError(f"Invalid {what}:\n- " + "\n- ".join(
                f"{k}: unknown key" + (close(k, known, 0.72) or f"; {what} takes {', '.join(known)}")
                for k in unknown[:10]) + reference(self.recipe, describe(self.recipe)))


def c_max_duration() -> float:
    from src.constants import VISUAL_SCENE_MAX_DURATION
    return float(VISUAL_SCENE_MAX_DURATION)


def _frame(v: _V, theme: str, style: str, dflt) -> Dict[str, Any]:
    """Common fields; unset font / fps follow the Visuals settings (``dflt`` = defaults.Defaults)."""
    from src import constants as c
    from src.gallery.visuals.defaults import font_family
    dw, dh = c.VISUAL_FRAME_DEFAULT
    w = int(v.num("width", v.get("width"), c.VISUAL_SCENE_MIN_SIDE, c.VISUAL_SCENE_MAX_SIDE, dw))
    h = int(v.num("height", v.get("height"), c.VISUAL_SCENE_MIN_SIDE, c.VISUAL_SCENE_MAX_SIDE, dh))
    fps = v.num("fps", v.get("fps"), 1, c.VISUAL_SCENE_MAX_FPS, None)
    loop = _loop(v, v.get("loop", default=True))
    if str(theme).lower() not in PALETTES:  # A bad theme is an error, never the default
        v.err("theme", f"expected one of {', '.join(PALETTES)}, got {theme!r}")
    raw_font = v.get("font")
    font = font_family(raw_font) if raw_font not in (None, "") else None
    if raw_font not in (None, "") and font is None:
        v.err("font", f"one of theme, {', '.join(T.CSS_FAMILY)}")
    return {"width": w, "height": h, "fps": fps, "fps_default": dflt.fps, "loop": loop,
            "font_field": raw_font if font else None, "font": font or dflt.font,
            "title": v.text(v.get("title"), 160),
            "alt": v.text(v.get("alt"), 400), "background": v.get("background", "bg", default="bg"),
            "colour": str(v.low.get("colour") or v.low.get("color") or "accent"), "theme": theme, "style": style}


def _loop(v: _V, raw: Any) -> Any:
    """loop = true | false | a play count (yes / no / on / off as words)."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)) and raw >= 0 and float(raw).is_integer():
        return int(raw)
    word = _snake(raw)
    if word in ("true", "yes", "on"):
        return True
    if word in ("false", "no", "off"):
        return False
    if word.isdigit():
        return int(word)
    v.err("loop", f"true, false or a play count, got {raw!r}")
    return True


def _scene(fr: Dict[str, Any], elements: List[Dict[str, Any]], duration: float,
           notes: Optional[List[str]] = None) -> Dict[str, Any]:
    from src import constants as c
    asked = duration
    duration = round(min(float(c.VISUAL_SCENE_MAX_DURATION), max(0.1, duration)), 3)
    if notes is not None and asked > float(c.VISUAL_SCENE_MAX_DURATION) + 1e-6:  # A clamp is never silent
        notes.append(f"the recipe runs {asked:.1f}s; cut to the {c.VISUAL_SCENE_MAX_DURATION:g}s limit (shorter "
                     "step / travel / fewer items to fit)")
    fps = fr["fps"] or fr["fps_default"]
    cap = math.floor(c.VISUAL_SCENE_MAX_FRAMES / duration)
    if fps > cap:
        if fr["fps"]:  # The fps asked is never lowered in silence (as on a scene)
            raise VisualError(f"fps: {duration * fps:.0f} frames (duration {duration:g}s x {fps:g} fps) is over "
                              f"{c.VISUAL_SCENE_MAX_FRAMES}; at most {cap} fps for {duration:g}s, or a shorter "
                              "duration.")
        if notes is not None:
            notes.append(f"default fps {fps:g} lowered to {cap} to stay within {c.VISUAL_SCENE_MAX_FRAMES} frames "
                         f"({duration:g}s)")
    fps = max(1, min(fps, cap))
    out = {"width": fr["width"], "height": fr["height"], "background": fr["background"],
           "fps": fps, "duration": duration, "loop": fr["loop"], "elements": elements}
    if fr["font_field"]:
        out["font"] = fr["font_field"]
    if fr["title"]:
        out["title"] = fr["title"]
    if fr["alt"]:
        out["alt"] = fr["alt"]
    if fr.get("poster") is not None:
        out["poster"] = round(min(fr["poster"], duration), 3)
    if fr.get("finish"):
        out["finish"] = fr["finish"]
    return out


def _title(fr, els) -> float:
    """Title text; returns the content top."""
    if not fr["title"]:
        return 24.0
    els.append({"type": "text", "x": fr["width"] / 2, "y": 40, "text": fr["title"], "size": 22, "font": "heading",
                "anchor": "baseline", "colour": "text"})
    return 64.0


def _k(pairs, ease: str = "") -> List[List[Any]]:
    by_t: Dict[float, Any] = {}
    for t, val in pairs:
        by_t[round(max(0.0, t), 3)] = val
    return [[t, by_t[t], ease] if ease else [t, by_t[t]] for t in sorted(by_t)]


def _ease_io(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 4 * u ** 3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2


def _ease_out(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 1 - (1 - u) ** 3


def _r(x: float) -> float:
    return round(float(x), 2)


def _icon_ok(v: _V, path: str, name: Any) -> str:
    from src.gallery.visuals import icons
    if name in (None, ""):
        return ""
    key = _snake(name).replace("_", "-")
    if not icons.has(key):
        close = [n for n in icons.names() if len(key) > 2 and (key in n or n in key)][:6]
        v.err(path, f"unknown icon {key!r}" + (f"; close: {', '.join(close)}" if close else
                                                "; app icons such as file-text, mail, user, server, database, cloud"))
        return ""
    return key


def _stepped_text(texts: Sequence[str], times: Sequence[float], base: Dict[str, Any],
                  first_shown: int = 0) -> List[Dict[str, Any]]:
    from src.gallery.visuals.colourscale import stepped_text
    return stepped_text(texts, times, base, first_shown)


# ── transfer ──────────────────────────────────────────────────────────────

def _transfer(v: _V, fr) -> Tuple[List[Dict[str, Any]], float]:
    v.used.update({"colour", "color"})
    from src import constants as c
    W, H = fr["width"], fr["height"]

    def end(key):
        raw = v.get(key, *(("source", "a") if key == "from" else ("target", "b")))
        if isinstance(raw, dict):
            low = {_snake(k): x for k, x in raw.items()}
            return v.text(low.get("label") or low.get("name"), 40), _icon_ok(v, f"{key}.icon", low.get("icon"))
        if raw in (None, ""):
            v.err(key, f"required: a label like \"Phone\" or {{\"label\": \"Phone\", \"icon\": \"user\"}}")
            return "", ""
        return v.text(raw, 40), ""
    a_label, a_icon = end("from")
    b_label, b_icon = end("to")
    items = v.get("items", "count", "things", default=6)
    labels: List[str] = []
    if isinstance(items, list):
        labels = [v.text(x, 24) for x in items][:c.VISUAL_RECIPE_MAX_ITEMS]
        n = len(labels)
        if not n:
            v.err("items", "an empty list; give a count or labels")
    else:
        n = int(v.num("items", items, 1, c.VISUAL_RECIPE_MAX_ITEMS, 6) or 6)
    icon = _icon_ok(v, "icon", v.get("icon"))
    step = v.num("step", v.get("step"), 0.05, 10, 0.5)
    travel = v.num("travel", v.get("travel"), 0.2, 20, 1.4)
    caption = v.text(v.get("label", "caption"), 60)
    counter = v.get("counter", default=True) is not False
    v.summary = (f"{n} {caption or 'items'} move from {a_label} to {b_label}"
                 + (f" ({', '.join(labels[:5])})" if labels else ""))
    colour = fr["colour"]
    top = _title(fr, els := [])
    bw, bh = min(200.0, W * 0.24), 112.0
    cy = top + (H - top - 24) / 2
    ax, bx = 32.0, W - 32.0 - bw
    pulse_keys: List[Tuple[float, float]] = [(0, 1.0)]
    lead, hold = 0.4, 1.0
    arrivals = [lead + i * step + travel for i in range(n)]
    for t in arrivals:
        pulse_keys += [(t - 0.02, 1.0), (t + 0.1, 1.06), (t + 0.3, 1.0)]

    def box(x, label, ic, pulse):
        kids = [{"type": "rect", "x": 0, "y": 0, "w": bw, "h": bh, "r": 14, "fill": "surface", "stroke": "border",
                 "stroke_width": 1.5}]
        if ic:
            kids.append({"type": "icon", "name": ic, "x": bw / 2 - 14, "y": 18, "size": 28, "colour": "text2"})
        kids.append({"type": "text", "x": bw / 2, "y": bh - 26 if ic else bh / 2 + 6, "text": label, "size": 17,
                     "weight": 600, "anchor": "baseline", "colour": "text"})
        g = {"type": "group", "x": x, "y": cy - bh / 2, "children": kids}
        if pulse:
            g["animate"] = {"scale": _k(pulse_keys)}
        return g
    els.append(box(ax, a_label, a_icon, False))
    els.append(box(bx, b_label, b_icon, True))
    x0, x1 = ax + bw + 14, bx - 14
    els.append({"type": "arrow", "x": x0, "y": cy, "x2": x1, "y2": cy, "stroke": "muted", "stroke_width": 2,
                "dash": [6, 5]})
    if caption:
        els.append({"type": "text", "x": (x0 + x1) / 2, "y": cy + 34, "text": caption, "size": 14,
                    "anchor": "baseline", "colour": "text2"})
    arc = v.length("arc", v.get("arc"), 0, (H - top) / 2, 0.0, (W, H))
    m = 18
    for i in range(n):
        t0 = lead + i * step
        pts, times = [], []
        for j in range(m):
            u = _ease_io(j / (m - 1))
            x = ax + bw - 12 + (bx + 12 - (ax + bw - 12)) * u
            y = cy - 4 * arc * u * (1 - u)
            pts.append((x, y))
            times.append(t0 + travel * j / (m - 1))
        if labels:
            tw = T.measure(labels[i], 13, 600, fr["font"]) + 20
            kids = [{"type": "rect", "x": -tw / 2, "y": -13, "w": tw, "h": 26, "r": 13, "fill": colour},
                    {"type": "text", "x": 0, "y": 5, "text": labels[i], "size": 13, "weight": 600,
                     "anchor": "baseline", "colour": "bg"}]
        elif icon:
            kids = [{"type": "circle", "anchor": "centre", "x": 0, "y": 0, "r": 16, "fill": colour},
                    {"type": "icon", "name": icon, "x": -10, "y": -10, "size": 20, "colour": "bg"}]
        else:
            kids = [{"type": "circle", "anchor": "centre", "x": 0, "y": 0, "r": 9, "fill": colour, "stroke": "bg", "stroke_width": 2}]
        fade = min(0.15, travel / 5)
        els.append({"type": "group", "x": _r(pts[0][0]), "y": _r(pts[0][1]), "children": kids, "animate": {
            "x": _k([(t, _r(p[0])) for t, p in zip(times, pts)], "linear"),
            "y": _k([(t, _r(p[1])) for t, p in zip(times, pts)], "linear"),
            "opacity": _k([(0, 0), (t0, 0), (t0 + fade, 1), (t0 + travel - fade, 1), (t0 + travel, 0)])}})
    if counter:
        texts = [f"{j}/{n}" for j in range(n + 1)]
        times = [0.0] + arrivals
        els += _stepped_text(texts, times, {"type": "text", "x": bx + bw / 2, "y": cy + bh / 2 + 28, "size": 16,
                                            "weight": 600, "anchor": "baseline", "colour": colour})
    return els, arrivals[-1] + hold if arrivals else 2.0


# ── cycle ─────────────────────────────────────────────────────────────────

def _cycle(v: _V, fr):
    v.used.update({"colour", "color"})
    W, H = fr["width"], fr["height"]
    raw = v.get("stages", "steps", "items")
    stages: List[Tuple[str, str]] = []
    if not isinstance(raw, list) or not 2 <= len(raw) <= 10:
        v.err("stages", 'required: 2-10 stages, e.g. ["Plan", "Build", "Test", "Ship"]')
        raw = []
    for i, s in enumerate(raw):
        if isinstance(s, dict):
            low = {_snake(k): x for k, x in s.items()}
            stages.append((v.text(low.get("label") or low.get("title") or low.get("name"), 32),
                           v.text(low.get("detail") or low.get("text"), 60)))
        else:
            stages.append((v.text(s, 32), ""))
        if not stages[-1][0]:
            v.err(f"stages[{i}]", "needs a label")
    step = v.num("step", v.get("step"), 0.2, 10, 1.2)
    centre = v.text(v.get("centre", "center", "label"), 40)
    colour = fr["colour"]
    if not stages:
        return [], 1.0
    v.summary = ("Cycle" + (f" of {centre}" if centre else "") + ": " + ", ".join(s[0] for s in stages)
                 + ", then back to the start")
    els: List[Dict[str, Any]] = []
    top = _title(fr, els)
    n = len(stages)
    cx, cy = W / 2, top + (H - top) / 2
    R = max(60.0, min((H - top) / 2 - 48, W / 2 - 130))
    D = n * step
    ang = [(-90 + 360 * i / n) for i in range(n)]
    pos = [(cx + R * math.cos(math.radians(a)), cy + R * math.sin(math.radians(a))) for a in ang]
    gap = min(24.0, 160.0 / n)
    for i in range(n):
        a0, a1 = math.radians(ang[i] + gap), math.radians(ang[i] + 360 / n - gap)
        p0 = (cx + R * math.cos(a0), cy + R * math.sin(a0))
        p1 = (cx + R * math.cos(a1), cy + R * math.sin(a1))
        large = 1 if (a1 - a0) > math.pi else 0
        els.append({"type": "path", "d": f"M{_r(p0[0])} {_r(p0[1])} A{_r(R)} {_r(R)} 0 {large} 1 "
                                         f"{_r(p1[0])} {_r(p1[1])}", "stroke": "muted", "stroke_width": 2})
        tx, ty = -math.sin(a1), math.cos(a1)
        hx, hy = p1[0] + tx * 2, p1[1] + ty * 2
        nx, ny = math.cos(a1), math.sin(a1)
        els.append({"type": "path", "d": f"M{_r(hx)} {_r(hy)} L{_r(hx - tx * 10 + nx * 5)} {_r(hy - ty * 10 + ny * 5)} "
                                         f"L{_r(hx - tx * 10 - nx * 5)} {_r(hy - ty * 10 - ny * 5)} Z",
                    "fill": "muted"})
    if centre:
        els.append({"type": "text", "x": cx, "y": cy + 6, "text": centre, "size": 18, "weight": 600,
                    "anchor": "baseline", "colour": "text2"})
    dot_at = len(els)
    for i, ((label, detail), (x, y)) in enumerate(zip(stages, pos)):
        w = min(200.0, max(110.0, T.measure(label, 16, 600, fr["font"]) + 36))
        h = 44.0
        on = 0.22
        t_on = i * step
        if i == 0:
            keys = [(0, on), (step * 0.7, on), (step * 0.7 + 0.2, 0), (D - 0.2, 0), (D, on)]
        else:
            keys = [(0, 0), (t_on - 0.15, 0), (t_on + 0.05, on), (t_on + step * 0.7, on),
                    (t_on + step * 0.7 + 0.2, 0)]
        kids = [{"type": "rect", "x": -w / 2, "y": -h / 2, "w": w, "h": h, "r": h / 2, "fill": "surface",
                 "stroke": "border", "stroke_width": 1.5},
                {"type": "rect", "x": -w / 2, "y": -h / 2, "w": w, "h": h, "r": h / 2, "fill": colour,
                 "animate": {"opacity": _k(keys)}},
                {"type": "text", "x": 0, "y": 6, "text": label, "size": 16, "weight": 600, "anchor": "baseline",
                 "colour": "text"}]
        if detail:
            kids.append({"type": "text", "x": 0, "y": h / 2 + 18, "text": detail, "size": 12, "anchor": "baseline",
                         "colour": "muted"})
        els.append({"type": "group", "x": _r(x), "y": _r(y), "children": kids})
    m = max(24, n * 12)
    pts = [(cx + R * math.cos(math.radians(-90 + 360 * j / m)), cy + R * math.sin(math.radians(-90 + 360 * j / m)))
           for j in range(m + 1)]
    times = [D * j / m for j in range(m + 1)]
    els.insert(dot_at, {"type": "circle", "anchor": "centre", "x": _r(pts[0][0]), "y": _r(pts[0][1]), "r": 7, "fill": colour,
                        "stroke": "bg", "stroke_width": 2, "animate": {
                            "x": _k([(t, _r(p[0])) for t, p in zip(times, pts)], "linear"),
                            "y": _k([(t, _r(p[1])) for t, p in zip(times, pts)], "linear")}})
    return els, D


# ── before / after ────────────────────────────────────────────────────────

def _side(v: _V, key: str):
    raw = v.get(key)
    if raw in (None, ""):
        v.err(key, 'required: text, a list of lines or {"label": ..., "value": ..., "items": [...]}')
        return {"label": "", "value": "", "items": [], "caption": ""}
    if isinstance(raw, str):
        return {"label": "", "value": "", "items": [v.text(raw, 200)], "caption": ""}
    if isinstance(raw, list):
        return {"label": "", "value": "", "items": [v.text(x, 200) for x in raw][:10], "caption": ""}
    if isinstance(raw, dict):
        low = {_snake(k): x for k, x in raw.items()}
        items = low.get("items") or low.get("lines") or low.get("points") or []
        if isinstance(items, str):
            items = [items]
        if not isinstance(items, list):
            v.err(f"{key}.items", "expected a list of short lines")
            items = []
        return {"label": v.text(low.get("label") or low.get("title"), 40), "value": v.text(low.get("value"), 24),
                "items": [v.text(x, 200) for x in items][:10], "caption": v.text(low.get("caption"), 120)}
    v.err(key, "expected text, a list or an object")
    return {"label": "", "value": "", "items": [], "caption": ""}


def _panel(side, x, y, w, h, chip: str, chip_colour: str, font: str):
    """(container children, [item element lists]) relative to the panel group at x, y."""
    box = [{"type": "rect", "x": 0, "y": 0, "w": w, "h": h, "r": 14, "fill": "surface", "stroke": "border",
            "stroke_width": 1.5},
           {"type": "text", "anchor": "baseline_left", "x": 20, "y": 32, "text": chip.upper(), "size": 13, "weight": 600, "colour": chip_colour}]
    yy = 52.0
    if side["value"]:
        box.append({"type": "text", "anchor": "baseline_left", "x": 20, "y": yy + 40, "text": side["value"], "size": 40, "weight": 600,
                    "colour": "text"})
        yy += 60
    items = []
    for s in side["items"]:
        lines = T.wrap(s, w - 56, 15, 400, font, 3)
        els = [{"type": "circle", "anchor": "centre", "x": 26, "y": yy + 12, "r": 3.5, "fill": chip_colour}]
        for j, ln in enumerate(lines):
            els.append({"type": "text", "anchor": "baseline_left", "x": 40, "y": yy + 17 + j * 21, "text": ln, "size": 15, "colour": "text2"})
        items.append(els)
        yy += 21 * max(1, len(lines)) + 8
    if side["caption"]:
        box.append({"type": "text", "anchor": "baseline_left", "x": 20, "y": h - 18, "text": side["caption"], "size": 12, "colour": "muted",
                    "width": w - 40})
    return box, items, yy


def _before_after(v: _V, fr):
    v.used.update({"colour", "color"})
    W, H = fr["width"], fr["height"]
    before, after = _side(v, "before"), _side(v, "after")
    mode = _snake(v.get("mode", "layout") or "side")
    if mode not in ("side", "swap"):
        v.err("mode", "side (default) or swap")
        mode = "side"
    step = v.num("step", v.get("step"), 0.05, 5, 0.4)
    lb = v.text(v.get("before_label") or before["label"] or "Before", 30)
    la = v.text(v.get("after_label") or after["label"] or "After", 30)
    colour = fr["colour"]
    def gist(side):
        return ", ".join(x for x in [side["value"]] + side["items"][:3] if x)
    v.summary = f"{lb}: {gist(before)}. {la}: {gist(after)}"
    els: List[Dict[str, Any]] = []
    top = _title(fr, els)
    h = H - top - 24
    lead, out_t = 1.2, 0.3
    w = (W - 48 - 70.0) / 2 if mode == "side" else min(W - 48, 520.0)
    need = max(_panel(sd, 0, 0, w, h, "", "muted", fr["font"])[2] + (44 if sd["caption"] else 16)
               for sd in (before, after))
    if need < h:
        top, h = top + (h - need) / 2, need
    if mode == "side":
        gap = 70.0
        bx, ax = 24.0, 24.0 + w + gap
        b_box, b_items, _ = _panel(before, 0, 0, w, h, lb, "muted", fr["font"])
        a_box, a_items, _ = _panel(after, 0, 0, w, h, la, colour, fr["font"])
        els.append({"type": "group", "x": bx, "y": top, "children": b_box + [e for it in b_items for e in it]})
        t_arrow = lead + out_t + 0.2
        els.append({"type": "arrow", "x": bx + w + 12, "y": top + h / 2, "x2": ax - 12, "y2": top + h / 2,
                    "stroke": colour, "stroke_width": 2.5,
                    "animate": {"reveal": _k([(0, 1), (lead, 1), (lead + out_t, 0), (t_arrow, 0),
                                              (t_arrow + 0.5, 1)])}})
        t_box = t_arrow + 0.5
        els.append({"type": "group", "x": ax, "y": top, "children": a_box,
                    "animate": {"opacity": _k([(0, 1), (lead, 1), (lead + out_t, 0), (t_box, 0),
                                               (t_box + 0.3, 1)])}})
        t = t_box + 0.3
        for it in a_items:
            els.append({"type": "group", "x": ax, "y": top, "children": it,
                        "animate": {"opacity": _k([(0, 1), (lead, 1), (lead + out_t, 0), (t, 0),
                                                   (t + min(0.3, step), 1)])}})
            t += step
        return els, t + 2.0
    x = (W - w) / 2
    b_box, b_items, _ = _panel(before, 0, 0, w, h, lb, "muted", fr["font"])
    a_box, a_items, _ = _panel(after, 0, 0, w, h, la, colour, fr["font"])
    hold = 1.6
    t1 = hold
    t2 = t1 + 0.6 + hold * 1.4
    D = t2 + 0.6
    els.append({"type": "group", "x": x, "y": top, "children": b_box + [e for it in b_items for e in it],
                "animate": {"opacity": _k([(0, 1), (t1, 1), (t1 + 0.6, 0), (t2, 0), (D, 1)])}})
    els.append({"type": "group", "x": x, "y": top, "children": a_box + [e for it in a_items for e in it],
                "animate": {"opacity": _k([(0, 0), (t1, 0), (t1 + 0.6, 1), (t2, 1), (D, 0)])}})
    return els, D


# ── counter / progress ────────────────────────────────────────────────────

def _fmt_num(x: float, decimals: int, prefix: str, suffix: str) -> str:
    s = f"{x:,.{decimals}f}"
    return f"{prefix}{s}{suffix}"


def _counter(v: _V, fr, bar: bool):
    v.used.update({"colour", "color"})
    from src import constants as c
    W, H = fr["width"], fr["height"]
    raw_items = v.get("items", "counters", "values")
    if raw_items is None:
        raw_items = [{k: v.low[k] for k in ("label", "from", "to", "prefix", "suffix", "decimals", "max", "value",
                                            "start", "end") if k in v.low}]
        for k in ("label", "from", "to", "prefix", "suffix", "decimals", "max", "value", "start", "end"):
            v.used.add(k)
    elif isinstance(raw_items, list):
        shared = {k: v.low[k] for k in ("from", "prefix", "suffix", "decimals", "max") if k in v.low}
        v.used.update(shared)
        raw_items = [{**shared, **{_snake(k): x for k, x in it.items()}} if isinstance(it, dict)
                     else {**shared, "to": it} for it in raw_items]
    if not isinstance(raw_items, list) or not 1 <= len(raw_items) <= 4:
        v.err("items", "1-4 counters like [{\"label\": \"Users\", \"to\": 1200}]")
        raw_items = []
    count = v.num("count", v.get("count", "count_time"), 0.2, 30, 2.0)
    hold = v.num("hold", v.get("hold"), 0, 20, 1.5)
    colour = fr["colour"]
    items = []
    for i, it in enumerate(raw_items):
        p = f"items[{i}]" if len(raw_items) > 1 or v.get("items") is not None else ""
        if not isinstance(it, dict):
            it = {"to": it}
        low = {_snake(k): x for k, x in it.items()}
        to = v.num(f"{p}.to" if p else "to", low.get("to", low.get("value", low.get("end"))))
        if to is None:
            v.err(f"{p}.to" if p else "to", "required: the number to count to")
            continue
        frm = v.num(f"{p}.from" if p else "from", low.get("from", low.get("start")), default=0.0)
        mx = v.num(f"{p}.max" if p else "max", low.get("max"), 1e-9, None, 100.0)
        dec_raw = low.get("decimals")
        if dec_raw in (None, ""):
            dec = max(_decimals(to), _decimals(frm))
        else:
            dec = int(v.num(f"{p}.decimals" if p else "decimals", dec_raw, 0, 6, 0) or 0)
        suffix = v.text(low.get("suffix"), 8) if low.get("suffix") is not None else ("%" if bar else "")
        items.append({"label": v.text(low.get("label") or low.get("name"), 40), "from": frm, "to": to, "max": mx,
                      "dec": dec, "prefix": v.text(low.get("prefix"), 6), "suffix": suffix})
    v.summary = ("Fills to " if bar else "Counts up to ") + ", ".join(
        _fmt_num(it["to"], it["dec"], it["prefix"], it["suffix"]) + (f" ({it['label']})" if it["label"] else "")
        for it in items)
    els: List[Dict[str, Any]] = []
    top = _title(fr, els)
    if not items:
        return els, 1.0
    fps = fr["fps"] or fr["fps_default"]
    lead = 1.0
    steps = max(2, min(120, int(count * fps) + 1))
    times = [lead + count * j / (steps - 1) for j in range(steps)]
    n = len(items)
    col = (W - 48) / n
    cy = top + (H - top) / 2 - (10 if bar else 0)
    for i, it in enumerate(items):
        x = 24 + col * i + col / 2
        vals = [it["from"] + (it["to"] - it["from"]) * _ease_out(j / (steps - 1)) for j in range(steps)]
        texts = [_fmt_num(x_, it["dec"], it["prefix"], it["suffix"]) for x_ in vals]
        size = 56 if n <= 2 else 40
        longest = max(T.measure(t_, size, 600, fr["font"]) for t_ in texts)
        while size > 18 and longest > col - 24:
            size -= 4
            longest = max(T.measure(t_, size, 600, fr["font"]) for t_ in texts)
        els += _stepped_text(texts, times, {"type": "text", "x": _r(x), "y": _r(cy + size * 0.35), "size": size,
                                            "weight": 600, "anchor": "baseline", "colour": "text"},
                             first_shown=steps - 1)
        if it["label"]:
            els.append({"type": "text", "x": _r(x), "y": _r(cy + size * 0.35 + 34), "text": it["label"], "size": 16,
                        "anchor": "baseline", "colour": "text2"})
        if bar:
            bw = col * 0.8
            by = cy + size * 0.35 + (52 if it["label"] else 24)
            frac = max(0.0, min(1.0, it["to"] / it["max"]))
            f0 = max(0.0, min(1.0, it["from"] / it["max"]))
            els.append({"type": "rect", "x": _r(x - bw / 2), "y": _r(by), "w": _r(bw), "h": 14, "r": 7,
                        "fill": "surface_alt", "stroke": "border", "stroke_width": 1})
            els.append({"type": "rect", "x": _r(x - bw / 2), "y": _r(by), "w": _r(bw * frac), "h": 14, "r": 7,
                        "fill": colour, "animate": {"w": [[0, _r(bw * frac), "step"], [lead, _r(bw * f0), "out"],
                                                          [round(lead + count, 3), _r(bw * frac)]]}})
    return els, lead + count + hold


def _decimals(x: Optional[float]) -> int:
    if x is None or float(x).is_integer():
        return 0
    s = f"{x:.6f}".rstrip("0")
    return min(6, len(s.split(".")[1])) if "." in s else 0


# ── field ─────────────────────────────────────────────────────────────────

FIELD_NAMES = ("x", "y", "t", "i", "j", "n", "m", "dur")
_FIELD_OPTS = ("scale", "min", "max", "range", "centre", "percentile", "unit", "title", "show", "legend",
               "frame_label", "frame_labels", "times", "interpolate", "hold", "alt")


def _grid(v: _V, path: str, raw: Any):
    """list -> 1-D, list of lists -> 2-D (equal rows); numpy array or None."""
    import numpy as np
    from src import constants as c
    if not isinstance(raw, list) or not raw:
        v.err(path, "expected a list of numbers (1-D row) or a list of rows (2-D grid)")
        return None
    try:
        if all(isinstance(r, list) for r in raw):
            widths = {len(r) for r in raw}
            if len(widths) != 1:
                v.err(path, f"rows differ in length ({', '.join(str(w) for w in sorted(widths))}); every row needs "
                            "the same number of cells")
                return None
            arr = np.array([[float(x) for x in r] for r in raw], dtype=float)
            if arr.size > c.VISUAL_RECIPE_FIELD_MAX_CELLS:
                v.err(path, f"{arr.shape[0]}x{arr.shape[1]} = {arr.size} cells, max "
                            f"{c.VISUAL_RECIPE_FIELD_MAX_CELLS}")
                return None
        else:
            arr = np.array([float(x) for x in raw], dtype=float)
            if arr.size > c.VISUAL_RECIPE_FIELD_MAX_ROW:
                v.err(path, f"{arr.size} cells, max {c.VISUAL_RECIPE_FIELD_MAX_ROW} in a row")
                return None
    except (TypeError, ValueError):
        v.err(path, "every cell must be a number")
        return None
    if not np.all(np.isfinite(arr)):
        v.err(path, "every cell must be a finite number")
        return None
    return arr


def _frames_of(v: _V, path: str, values: Any) -> List[Any]:
    """values = a frame (row / grid) or a list of frames -> arrays of one shape."""
    from src import constants as c
    if not isinstance(values, list) or not values:
        v.err(path, "a list of frames; each frame is a row [..] or a grid [[..], [..]]")
        return []
    if all(isinstance(x, (int, float, str)) and not isinstance(x, bool) for x in values):
        values = [values]
    if len(values) > c.VISUAL_RECIPE_FIELD_MAX_KEYFRAMES:
        v.err(path, f"{len(values)} frames, max {c.VISUAL_RECIPE_FIELD_MAX_KEYFRAMES} (fewer frames: the field "
                    "interpolates between them)")
        return []
    out: List[Any] = []
    for i, fr_ in enumerate(values):
        arr = _grid(v, f"{path}[{i}]", fr_)
        if arr is None:
            continue
        if out and arr.shape != out[0].shape:
            v.err(f"{path}[{i}]", f"shape {arr.shape} differs from the first frame {out[0].shape}")
            continue
        out.append(arr)
    return out


def parse_values_file(name: str, text: str) -> Dict[str, Any]:
    """A field values file -> {values, times?, frame_labels?, ...options}. JSON: a frame, a list of frames, or
    {values, times, frame_labels, ...field options} (outis_anim export_field). CSV / TSV: one row per 1-D frame;
    blank lines split 2-D frames (each block a grid); optional header; columns t / time -> times, label / frame
    -> frame labels."""
    import json
    ext = (name.rsplit(".", 1)[-1] if "." in name else "").lower()
    if ext == "json":
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise VisualError(f"field source {name}: not valid JSON ({exc}).")
        if isinstance(data, list):
            return {"values": data}
        if isinstance(data, dict) and "values" in data:
            return {_snake(k): x for k, x in data.items() if _snake(k) in _FIELD_OPTS + ("values",)}
        raise VisualError(f"field source {name}: a list of frames or an object with values.")
    delim = "\t" if ext == "tsv" or ("\t" in text and "," not in text) else ","
    blocks: List[List[List[str]]] = [[]]
    for line in text.splitlines():
        if not line.strip():
            if blocks[-1]:
                blocks.append([])
            continue
        blocks[-1].append([c_.strip() for c_ in line.split(delim)])
    blocks = [b for b in blocks if b]
    if not blocks:
        raise VisualError(f"field source {name}: no rows.")

    def numeric(cell: str) -> bool:
        try:
            float(cell)
            return True
        except ValueError:
            return False
    header = None
    if not all(numeric(x) for x in blocks[0][0] if x):
        header = [_snake(h) for h in blocks[0][0]]
        blocks[0] = blocks[0][1:]
        blocks = [b for b in blocks if b]
    tcol = next((k for k, h in enumerate(header or []) if h in ("t", "time", "seconds", "s")), None)
    lcol = next((k for k, h in enumerate(header or []) if h in ("label", "frame", "frame_label", "step")), None)
    skip = {k for k in (tcol, lcol) if k is not None}
    times: List[Any] = []
    labels: List[str] = []

    def row_vals(r: List[str], where: str) -> List[float]:
        out = []
        for k, cell in enumerate(r):
            if k in skip:
                continue
            try:
                out.append(float(cell))
            except ValueError:
                raise VisualError(f"field source {name}: {where} column {k + 1} is not a number ({cell[:20]!r}).")
        return out
    two_d = len(blocks) > 1
    frames: List[Any] = []
    for bi, b in enumerate(blocks):
        rows = [row_vals(r, f"row {ri + 1}" + (f" of block {bi + 1}" if two_d else "")) for ri, r in enumerate(b)]
        if two_d:
            frames.append(rows)
            first = b[0]
            if tcol is not None and tcol < len(first):
                times.append(first[tcol])
            if lcol is not None and lcol < len(first):
                labels.append(first[lcol])
        else:
            frames.extend(rows)
            if tcol is not None:
                times += [r[tcol] for r in b if tcol < len(r)]
            if lcol is not None:
                labels += [r[lcol] for r in b if lcol < len(r)]
    out: Dict[str, Any] = {"values": frames}
    if times and len(times) == len(frames):
        out["times"] = times
    if labels and len(labels) == len(frames):
        out["frame_labels"] = labels
    return out


def _formula(v: _V, src: Any, dur: float):
    """formula -> (frames, times, shape); a formula without t is a still."""
    import numpy as np
    from src import constants as c
    from src.gallery.visuals.expr import ExprError, compile_expr, help_text
    try:
        e = compile_expr(str(src), FIELD_NAMES, vector=True)
    except ExprError as exc:
        v.err("formula", f"bad expression {str(src)[:80]!r}: {exc}. Allowed: {help_text(FIELD_NAMES)}. "
                         'Example: "sin(6.28*(x - t/dur))"')
        return [], [], None
    rows_raw = v.get("rows")
    two_d = rows_raw is not None or "y" in e.names or "j" in e.names or "m" in e.names
    cols = int(v.num("cols", v.get("cols", "n", "cells"), 2, c.VISUAL_RECIPE_FIELD_MAX_ROW, 32 if two_d else 40)
               or 40)
    rows = int(v.num("rows", rows_raw, 2, 512, 24) or 24) if two_d else 1
    if two_d and rows * cols > c.VISUAL_RECIPE_FIELD_MAX_CELLS:
        v.err("rows", f"{rows}x{cols} = {rows * cols} cells, max {c.VISUAL_RECIPE_FIELD_MAX_CELLS}")
        return [], [], None

    def rng(key):
        raw = v.get(key)
        if raw is None:
            return 0.0, 1.0
        if not isinstance(raw, list) or len(raw) != 2:
            v.err(key, "[from, to], e.g. [0, 6.28]")
            return 0.0, 1.0
        a, b = v.num(f"{key}[0]", raw[0], default=0.0), v.num(f"{key}[1]", raw[1], default=1.0)
        return a or 0.0, 1.0 if b is None else b
    x0, x1 = rng("x_range")
    y0, y1 = rng("y_range")
    animated = "t" in e.names
    k_default = min(c.VISUAL_RECIPE_FIELD_MAX_KEYFRAMES, int(round(dur * c.VISUAL_RECIPE_FIELD_KEY_RATE)) + 1)
    K = int(v.num("frames", v.get("frames", "keyframes"), 2, c.VISUAL_RECIPE_FIELD_MAX_KEYFRAMES, k_default)
            or k_default) if animated else 1
    if v.errors:
        return [], [], None
    jj, ii = np.mgrid[0:rows, 0:cols].astype(float)
    if not two_d:
        jj, ii = jj[0], ii[0]
    env = {"i": ii, "j": jj, "n": float(cols), "m": float(rows), "dur": dur,
           "x": x0 + (x1 - x0) * ii / max(1, cols - 1), "y": y0 + (y1 - y0) * jj / max(1, rows - 1)}
    times = [dur * k / max(1, K - 1) for k in range(K)] if animated else [0.0]
    frames = []
    for t in times:
        try:
            arr = e.eval_array({**env, "t": t})
        except ExprError as exc:
            v.err("formula", f"{str(src)[:80]!r}: {exc} at t={t:g}s; guard it (e.g. max(x, 0.001))")
            return [], [], None
        frames.append(np.broadcast_to(arr, ii.shape).astype(float))
    v.notes.append(f"Formula sampled on {'x'.join(str(s) for s in ii.shape)} cells at {K} time(s).")
    return frames, times, ii.shape


def _interpolate(frames: List[Any], times: List[float], labels: Optional[List[str]], rate: float):
    """Value-linear frames between keyframes at about ``rate`` per second (labels: the keyframe's own until
    the next)."""
    out_f, out_t, out_l = [frames[0]], [times[0]], [labels[0]] if labels else None
    for k in range(1, len(frames)):
        gap = times[k] - times[k - 1]
        q = max(0, int(math.ceil(gap * rate)) - 1)
        for s in range(1, q + 1):
            u = s / (q + 1)
            out_f.append(frames[k - 1] + (frames[k] - frames[k - 1]) * u)
            out_t.append(times[k - 1] + gap * u)
            if out_l is not None:
                out_l.append(labels[k - 1])
        out_f.append(frames[k])
        out_t.append(times[k])
        if out_l is not None:
            out_l.append(labels[k])
    return out_f, out_t, out_l


def _field(v: _V, fr):
    import numpy as np
    from src import constants as c
    from src.gallery.visuals import colourscale as CS
    from src.gallery.visuals.theme import palette
    W, H = fr["width"], fr["height"]
    loaded = v.loaded
    values = v.get("values", "data")
    formula = v.get("formula", "expr", "expression", "f")
    source = v.get("source", "from_workspace", "path", "session_id")
    v.used.update(("path", "session_id"))
    given = [k for k, x in (("values", values), ("formula", formula), ("source", source)) if x is not None]
    dur = v.num("duration", v.get("duration"), 0.2, float(c.VISUAL_SCENE_MAX_DURATION), None)
    hold = v.num("hold", v.get("hold"), 0, 20, 1.5)
    if dur is not None:
        if v.get("hold") in (None, ""):
            hold = min(hold, dur * c.VISUAL_RECIPE_FIELD_HOLD_SHARE)
        elif hold > dur - 0.2:
            v.notes.append(f"hold cut to {max(0.0, dur - 0.2):g}s to fit duration {dur:g}s (duration is the whole "
                           "length, hold included)")
        hold = max(0.0, min(hold, dur - 0.2))
    span = dur - hold if dur is not None else c.VISUAL_RECIPE_FIELD_DURATION
    frames: List[Any] = []
    times: Optional[List[float]] = None
    how = "data"
    if len(given) > 1:
        v.err(given[1], f"give one of values, formula or source, not {' and '.join(given)}")
    elif not given:
        v.err("values", "required: values (frames of numbers), formula (maths of x, y, t, i, j) or source "
                        '(workspace .csv / .json of frames). Example: {"formula": "sin(6.28*(x - t/dur))", '
                        '"cols": 60}')
    elif formula is not None:
        frames, times, _shape = _formula(v, formula, span)
        how = "formula"
    else:
        if source is not None:
            if not isinstance(loaded, dict):
                v.err("source", "read when the visual is made (make_graphic / Gallery); here give values")
                loaded = {}
            values = loaded.get("values")
            how = "source"
        if values is not None or source is None:
            frames = _frames_of(v, "values", values)
    times_raw = v.get("times")
    frame_labels = v.get("frame_labels", "labels")
    show = _snake(v.get("show") or "both")
    if show not in ("cells", "bars", "both"):
        v.err("show", "cells, bars or both (1-D)")
        show = "both"
    unit = v.text(v.get("unit", "units"), 12)
    legend = v.get("legend", default=True) is not False
    frame_label = v.get("frame_label", default=True) is not False
    grid = _snake(v.get("grid", "gaps") or "auto")
    if grid not in ("auto", "lines", "none"):
        v.err("grid", "auto (default: hairline gaps only on cells of 16 px or more), lines or none")
        grid = "auto"
    interp = _snake(v.get("interpolate", "interpolation") or "value")
    if interp not in ("value", "colour", "color", "step"):
        v.err("interpolate", "value (default: in-between frames computed from the numbers), colour (blend the "
                             "colours) or step (hold each frame)")
        interp = "value"
    errs: List[str] = []
    spec = CS.clean(v.get("scale", "palette", "colours", "colors"), errs=errs, min=v.get("min"),
                    max=v.get("max"), range=v.get("range", "range_mode"), centre=v.get("centre", "center"),
                    percentile=v.get("percentile"))
    for e_ in errs:
        p_, _, m_ = e_.partition(": ")
        v.err(p_, m_)
    if v.errors or not frames:
        return [], 1.0
    K = len(frames)
    if times is None:
        if times_raw is not None:
            if not isinstance(times_raw, list) or len(times_raw) != K:
                v.err("times", f"a list of {K} times in seconds (one per frame)")
                return [], 1.0
            times = [v.num(f"times[{i}]", t, 0, float(c.VISUAL_SCENE_MAX_DURATION), 0.0) or 0.0
                     for i, t in enumerate(times_raw)]
            if any(b < a for a, b in zip(times, times[1:])):
                v.err("times", "must not go down")
                return [], 1.0
        else:
            times = [span * i / max(1, K - 1) for i in range(K)] if K > 1 else [0.0]
    if frame_labels is not None and (not isinstance(frame_labels, list) or len(frame_labels) != K):
        v.err("frame_labels", f"a list of {K} short labels (one per frame)")
        return [], 1.0
    labels = [v.text(x, 30) for x in frame_labels] if frame_labels else None
    if labels is None and how != "formula" and K > 1:
        labels = [f"frame {i + 1} / {K}" for i in range(K)]
    shape = frames[0].shape
    cells_n = int(np.prod(shape))
    raster = len(shape) == 2 and cells_n > c.VISUAL_RECIPE_FIELD_RASTER_ABOVE
    max_samples = c.VISUAL_RECIPE_FIELD_RASTER_SAMPLES if raster else c.VISUAL_RECIPE_FIELD_MAX_SAMPLES
    if spec["mode"] == "auto":
        try:
            spec = {**spec, "mode": CS.fit(spec, frames).mode}
        except VisualError as exc:
            v.err("scale", str(exc))
            return [], 1.0
    given_k = len(frames)
    if how != "formula" and K > 1 and interp == "value":
        rate = float(c.VISUAL_RECIPE_FIELD_KEY_RATE)
        while rate > 0.5:
            est = K + sum(max(0, int(math.ceil((b - a) * rate)) - 1) for a, b in zip(times, times[1:]))
            if est <= c.VISUAL_RECIPE_FIELD_MAX_KEYFRAMES and est * cells_n <= max_samples:
                break
            rate /= 2
        if rate > 0.5:
            frames, times, labels = _interpolate(frames, times, labels, rate)
    if len(frames) * cells_n > max_samples:
        v.err("values", f"{cells_n} cells x {len(frames)} frames is too big (max {max_samples:,}); fewer cells "
                        "or frames")
        return [], 1.0
    try:
        sc = CS.fit(spec, frames, palette(fr["theme"], fr["style"]))
    except VisualError as exc:
        v.err("scale", str(exc))
        return [], 1.0
    K = len(frames)
    ease = "step" if interp == "step" else "linear"
    if sc.moves:
        v.notes.append(f"Colour range {sc.mode}: each frame's own range (legend labels update).")
    cols_k = [] if raster else [CS.colours(sc, a, k) for k, a in enumerate(frames)]
    els: List[Dict[str, Any]] = []
    top = _title(fr, els)
    two_d = len(shape) == 2
    pad = 32.0
    legend_h = 48.0 if legend else 0.0
    label_h = 26.0 if frame_label and K > 1 else 0.0
    area_top = top + label_h
    area_h = H - area_top - legend_h - 20
    area_w = W - 2 * pad

    def colour_keys(idx):
        keys, last = [], None
        for k, t in enumerate(times):
            col = cols_k[k][idx]
            if col != last:
                keys.append((t, col))
            last = col
        if keys and keys[-1][0] != times[-1]:
            keys.append((times[-1], last))
        return keys

    def cell_el(x, y, w, h, idx):
        keys = colour_keys(idx)
        el = {"type": "rect", "x": _r(x), "y": _r(y), "w": _r(w), "h": _r(h), "fill": keys[0][1]}
        if len(keys) > 1:
            el["animate"] = {"fill": _k(keys, ease)}
        return el
    def gap(size):
        if grid == "none":
            return 0.0
        if grid == "lines":
            return 1.0 if size >= 4 else 0.0
        return 1.0 if size >= c.VISUAL_RECIPE_FIELD_GAP_MIN_CELL else 0.0
    if two_d and raster:
        rows, cols = shape
        cell = min(area_w / cols, area_h / rows)
        gx = (W - cell * cols) / 2
        gy = area_top + (area_h - cell * rows) / 2
        sheet, scols, srows = _field_sheet(sc, frames)
        v.images[_FIELD_SHEET] = sheet
        el = {"type": "sprite", "ref": _FIELD_SHEET, "x": _r(gx), "y": _r(gy), "w": _r(cell * cols),
              "h": _r(cell * rows), "cols": scols, "rows": srows, "count": K, "smooth": False, "fps": 0,
              "frame": 0}
        if K > 1:
            el["animate"] = {"frame": _k([(t, k) for k, t in enumerate(times)], "step")}
        els.append(el)
        legend_x = W / 2
    elif two_d:
        rows, cols = shape
        cell = min(area_w / cols, area_h / rows)
        gx = (W - cell * cols) / 2
        gy = area_top + (area_h - cell * rows) / 2
        inset = gap(cell) / 2
        over = 0.0 if inset else 0.5
        for r in range(rows):
            for col_ in range(cols):
                els.append(cell_el(gx + col_ * cell + inset, gy + r * cell + inset, cell - 2 * inset + over,
                                   cell - 2 * inset + over, r * cols + col_))
        legend_x = W / 2
    else:
        n = shape[0]
        cell_w = area_w / n
        bars = show in ("bars", "both")
        cells = show in ("cells", "both")
        cell_h = min(56.0, max(14.0, cell_w)) if cells else 0.0
        bar_h = (area_h - cell_h - (12 if cells else 0)) if bars else 0.0
        y_cells = area_top + (area_h - cell_h) if bars else area_top + (area_h - cell_h) / 2
        base_y = (y_cells - 12) if cells else area_top + area_h
        if bars:
            els.append({"type": "line", "x": pad, "y": _r(base_y), "x2": W - pad, "y2": _r(base_y),
                        "stroke": "border", "stroke_width": 1})
        gapw = gap(cell_w)
        legend_x = None
        for i in range(n):
            x = pad + i * cell_w
            if cells:
                els.append(cell_el(x + gapw / 2, y_cells, cell_w - gapw + (0.0 if gapw else 0.5), cell_h, i))
            if bars:
                hs = [max(0.0, min(1.0, sc.norm(float(a[i]), k))) * bar_h for k, a in enumerate(frames)]
                hk, yk, last = [], [], None
                for t, h_ in zip(times, hs):
                    if last is None or abs(h_ - last) > 0.05:
                        hk.append((t, _r(h_)))
                        yk.append((t, _r(base_y - h_)))
                        last = h_
                if hk[-1][0] != times[-1]:
                    hk.append((times[-1], _r(hs[-1])))
                    yk.append((times[-1], _r(base_y - hs[-1])))
                keys = colour_keys(i)
                el = {"type": "rect", "x": _r(x + gapw / 2), "y": yk[0][1], "w": _r(max(0.5, cell_w - gapw)),
                      "h": hk[0][1], "fill": keys[0][1]}
                anim = {}
                if len(hk) > 1:
                    anim = {"h": _k(hk, ease), "y": _k(yk, ease)}
                if len(keys) > 1:
                    anim["fill"] = _k(keys, ease)
                if anim:
                    el["animate"] = anim
                els.append(el)
    if legend:
        lw = min(280.0, W * 0.4)
        lx = legend_x - lw / 2 if legend_x is not None else W - pad - lw
        els += CS.legend_elements(sc, lx, H - 44, lw, times, unit)
    if K > 1 and frame_label:
        texts = labels or [f"t = {t:.1f} s" for t in times]
        els += CS.stepped_text(texts, times, {"type": "text", "x": W - pad, "y": _r(top + 14), "size": 13,
                                              "anchor": "baseline_right", "colour": "text2"})
    lo, hi = sc.bounds[0]
    tween = f" ({K - given_k} in-between frames added)" if K > given_k else ""
    v.notes.append(f"Field: {'x'.join(str(s) for s in shape)} cells, {given_k} frames{tween}, scale {sc.mode} "
                   f"{lo:g} to {hi:g}.")
    u = f" {unit}" if unit else ""
    what = f"{shape[0]}x{shape[1]} grid of cells" if two_d else f"Row of {shape[0]} cells"
    src_txt = {"formula": f" from {str(formula)[:60]}", "source": "", "data": ""}[how]
    v.summary = (f"{what} coloured by value{src_txt} ({CS.fmt_value(lo)}{u} to {CS.fmt_value(hi)}{u})"
                 + (f" over {given_k} frames" if given_k > 1 else "")
                 + ("; colour range follows each frame" if sc.moves else ""))
    if K > 1 and dur is not None and times[-1] > dur + 1e-6:
        v.notes.append(f"times run to {times[-1]:g}s, past duration {dur:g}s: the field lasts {times[-1]:g}s")
    end = max(dur, times[-1]) if dur is not None else times[-1] + hold
    return els, end if K > 1 else 0.0


_FIELD_SHEET = "_field_frames"  # in-memory sprite sheet ref (never a Gallery id)


def _field_sheet(sc, frames):
    """(RGB sheet image, sheet cols, sheet rows): frame k = cell k row by row, one pixel per field cell."""
    import numpy as np
    from PIL import Image
    from src import constants as c
    from src.gallery.visuals import colourscale as CS
    rows, cols = frames[0].shape
    K = len(frames)
    per_row = max(1, min(K, c.VISUAL_SCENE_SPRITE_SIDE // cols, math.ceil(math.sqrt(K))))
    srows = math.ceil(K / per_row)
    if srows * rows > c.VISUAL_SCENE_SPRITE_SIDE:
        per_row = max(1, min(K, c.VISUAL_SCENE_SPRITE_SIDE // cols))
        srows = math.ceil(K / per_row)
    sheet = np.zeros((srows * rows, per_row * cols, 3), dtype=np.uint8)
    for k, a in enumerate(frames):
        r0, c0 = (k // per_row) * rows, (k % per_row) * cols
        sheet[r0:r0 + rows, c0:c0 + cols] = CS.rgb_array(sc, a, k).reshape(rows, cols, 3)
    return Image.fromarray(sheet, "RGB").convert("RGBA"), per_row, srows


# ── particles ─────────────────────────────────────────────────────────────

def _path_points(v: _V, raw: Any, W: float, H: float, top: float) -> Tuple[List[Tuple[float, float]], bool]:
    from src.gallery.visuals import geom
    cy = top + (H - top) / 2
    if raw in (None, ""):
        raw = "arc"
    if isinstance(raw, str) and _snake(raw) in ("line", "arc", "wave", "circle", "loop"):
        key = _snake(raw)
        x0, x1 = 90.0, W - 90.0
        if key == "line":
            return [(x0 + (x1 - x0) * i / 40, cy) for i in range(41)], False
        if key == "arc":
            h = (H - top) * 0.32
            return [(x0 + (x1 - x0) * i / 60, cy + h * 0.5 - 4 * h * (i / 60) * (1 - i / 60)) for i in range(61)], False
        if key == "wave":
            a = (H - top) * 0.18
            return [(x0 + (x1 - x0) * i / 80, cy + a * math.sin(2 * math.pi * 2 * i / 80)) for i in range(81)], False
        R = min(W, H - top) * 0.34
        return [(W / 2 + R * math.cos(2 * math.pi * i / 72), cy + R * math.sin(2 * math.pi * i / 72))
                for i in range(73)], True
    k = float(getattr(v, "design_k", 1.0) or 1.0)
    real = (W * k, H * k)
    if isinstance(raw, list):
        from src.gallery.visuals import units as U
        try:
            pts = [(U.position(p[0], "x", real, where="path") / k, U.position(p[1], "y", real, where="path") / k)
                   for p in raw]
        except U.UnitError as exc:
            v.err("path", str(exc))
            return [], False
        except (TypeError, ValueError, IndexError):
            v.err("path", "points must be [[x, y], ...] (px of the frame, \"NN%\" or position words)")
            return [], False
        if len(pts) < 2:
            v.err("path", "needs at least 2 points")
        return pts, len(pts) > 2 and pts[0] == pts[-1]
    try:
        subs = geom.parse(str(raw))
    except geom.PathError as exc:
        v.err("path", f"{exc}; give SVG path data (M L C Q A Z), points [[x, y], ...] or line|arc|wave|circle")
        return [], False
    pts: List[Tuple[float, float]] = []
    closed = False
    for p, cl in subs:
        run = [(a / k, b / k) for a, b in p] + ([(p[0][0] / k, p[0][1] / k)] if cl and p else [])
        pts += run if not pts else run[1:]
        closed = closed or cl
    if len(pts) < 2:
        v.err("path", "the path has no length")
    return pts, closed


class _Walk:
    def __init__(self, pts):
        self.pts = pts
        self.acc = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.acc.append(self.acc[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        self.total = self.acc[-1] or 1.0

    def at(self, u: float):
        import bisect
        d = max(0.0, min(1.0, u)) * self.total
        k = max(1, min(len(self.acc) - 1, bisect.bisect_left(self.acc, d)))
        a, b = self.pts[k - 1], self.pts[k]
        seg = (self.acc[k] - self.acc[k - 1]) or 1.0
        f = (d - self.acc[k - 1]) / seg
        nx, ny = -(b[1] - a[1]) / seg, (b[0] - a[0]) / seg
        return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, nx, ny


def _particles(v: _V, fr):
    v.used.update({"colour", "color"})
    from src import constants as c
    W, H = fr["width"], fr["height"]
    els: List[Dict[str, Any]] = []
    top = _title(fr, els)
    pts, closed = _path_points(v, v.get("path", "d", "points", "along"), W, H, top)
    n = int(v.num("n", v.get("n", "count"), 1, c.VISUAL_RECIPE_MAX_PARTICLES, 24) or 24)
    travel = v.num("travel", v.get("travel", "speed"), 0.2, float(c.VISUAL_SCENE_MAX_DURATION), 3.0) or 3.0
    spread = v.length("spread", v.get("spread"), 0, 200, 8.0, (W, H))
    r = v.length("r", v.get("r", "size"), 0.5, 40, 3.5, (W, H))
    show_path = v.get("show_path", default=True) is not False
    fade = v.get("fade", default=True) is not False and not closed
    a_label = v.text(v.get("from_label", "start_label"), 30)
    b_label = v.text(v.get("to_label", "end_label"), 30)
    colour = fr["colour"]
    if v.errors or len(pts) < 2:
        return els, 1.0
    walk = _Walk(pts)
    v.summary = f"{n} dots stream along a path" + (f" from {a_label}" if a_label else "") + (
        f" to {b_label}" if b_label else "")
    if show_path:
        els.append({"type": "path", "d": "M" + " L".join(f"{_r(x)} {_r(y)}" for x, y in pts), "stroke": "border",
                    "stroke_width": 2})
    for label, (x, y) in ((a_label, pts[0]), (b_label, pts[-1])):
        if label:
            els.append({"type": "text", "x": _r(x), "y": _r(y + 28), "text": label, "size": 15, "weight": 600,
                        "anchor": "baseline", "colour": "text"})
    m = 30
    for i in range(n):
        phase = i / n
        rnd = math.modf(math.sin((i + 1) * 12.9898) * 43758.5453)[0]
        off = spread * (2 * abs(rnd) - 1)
        samples = sorted({round(travel * j / m, 4) for j in range(m + 1)})
        tw = (1 - phase) * travel
        if 0 < tw < travel:
            samples = sorted(set(samples) | {round(max(0.0, tw - 0.001), 4), round(tw, 4)})
        xs, ys, ops = [], [], []
        for t in samples:
            u = (t / travel + phase) % 1.0
            if abs(t - round(max(0.0, tw - 0.001), 4)) < 1e-9 and 0 < tw < travel:
                u = 0.9999
            x, y, nx, ny = walk.at(u)
            xs.append((t, _r(x + nx * off)))
            ys.append((t, _r(y + ny * off)))
            ops.append((t, round(min(1.0, u / 0.08, (1 - u) / 0.08), 3) if fade else 1.0))
        el = {"type": "circle", "anchor": "centre", "x": xs[0][1], "y": ys[0][1], "r": r, "fill": colour,
              "animate": {"x": _k(xs, "linear"), "y": _k(ys, "linear")}}
        if fade:
            el["animate"]["opacity"] = _k(ops, "linear")
        els.append(el)
    return els, travel


# ── entry ─────────────────────────────────────────────────────────────────

def _annotate(v: _V, fr):
    from src.gallery.visuals.annotate import build
    return build(v, fr)


def _block(kind: str):
    def run(v: _V, fr):
        from src.gallery.visuals.blocks import build
        return build(kind, v, fr)
    return run


def _cutout(v: _V, fr):
    from src.gallery.visuals.cutout import build
    from src.gallery.visuals import rig_still
    v.used.add("still")
    els, duration = build(v, fr)
    if els and rig_still.wants(v.low):
        return rig_still.freeze(v, fr, els, duration)
    return els, duration


_DESIGNED = ("transfer", "cycle", "before_after", "field", "particles")
_BUILDERS = {"cutout": _cutout, "transfer": _transfer, "cycle": _cycle, "before_after": _before_after, "field": _field,
             "particles": _particles, "annotate": _annotate, **{k: _block(k) for k in _BLOCKS}}


def to_scene(name: Any, fields: Dict[str, Any], theme: Optional[str] = None, style: str = "classic"
             ) -> Tuple[Dict[str, Any], List[str]]:
    """(scene spec, notes) or VisualError. Unset theme / font / fps follow the Visuals settings and the app
    theme (``defaults.of_fields``: ``fields["_defaults"]`` or the render in progress)."""
    from src.gallery.visuals.defaults import of_fields
    if not isinstance(fields, dict):
        from src.gallery.visuals.library_refs import reference
        raise VisualError("recipe fields must be an object." + reference("recipe", describe()))
    dflt = of_fields(fields)
    loaded = fields.get("_source_values")
    given_images = fields.get("_images") or {}
    fields = {k: val for k, val in fields.items() if k not in ("_defaults", "_source_values", "_images")}
    call_finish = fields.pop("finish", None)
    call_fx = fields.pop("effects", None)
    if call_fx not in (None, "", []):
        call_finish = ([] if call_finish in (None, "", []) else call_finish if isinstance(call_finish, list)
                       else [call_finish]) + (call_fx if isinstance(call_fx, list) else [call_fx])
    staged = {k: fields.pop(k) for k in ("camera", "snap", "sounds", "audio", "_markers") if k in fields}
    board = bool(fields.pop("_board", False))
    if isinstance(loaded, dict):  # field source file: its options are defaults, the call's own win
        have = {_snake(k) for k in fields}
        fields.update({k: x for k, x in loaded.items() if k != "values" and _snake(k) not in have})
    key = _name(name, fields)
    moved = []
    if key == "cutout" and isinstance(call_finish, list) and isinstance(fields.get("characters"), list):
        from src.gallery.visuals.effects import kind_of as _fx_kind
        moved = [x for x in call_finish if _fx_kind(x) == "cel"]
        if moved:
            call_finish = [x for x in call_finish if _fx_kind(x) != "cel"]
            fields["characters"] = [
                ({**c, "effects": (c["effects"] if isinstance(c.get("effects"), list) else
                                   [] if c.get("effects") in (None, "") else [c["effects"]]) + moved}
                 if isinstance(c, dict) else c) for c in fields["characters"]]
    v = _V(key, fields)
    if moved:
        v.notes.append("cel shading drawn on each character (tone bands from its own outline)")
    v.loaded = loaded
    v.images = dict(given_images)
    v.board = board
    v.staged = staged
    if key == "annotate":
        from src.constants import VISUAL_FRAME_DEFAULT as _AF
        v.auto_height = v.low.get("height") in (None, "")
        v.low.setdefault("width", _AF[0])
        v.low.setdefault("height", _AF[1])
    if key in _BLOCKS or key == "cutout":
        from src.constants import VISUAL_FRAME_DEFAULT as _BS
        v.low.setdefault("width", _BS[0])
        v.low.setdefault("height", _BS[1])
    fr = _frame(v, theme or fields.get("theme") or dflt.theme, style or "classic", dflt)
    from src.gallery.visuals import soundsync as SS
    mtok = SS.MARKERS.set(list(SS.MARKERS.get() or []) + list(staged.get("_markers") or [])) \
        if staged.get("_markers") else None
    design = key in _DESIGNED or key in ("counter", "progress") or key == "annotate"
    bfr = fr
    if design:
        from src.constants import VISUAL_RECIPE_DESIGN_SIZE
        from src.gallery.visuals.annotate import DEFAULT_SIZE as _ANN
        dw, dh = _ANN if key == "annotate" else VISUAL_RECIPE_DESIGN_SIZE
        v.design_k = min(fr["width"] / dw, fr["height"] / dh)
        bfr = {**fr, "width": fr["width"] / v.design_k, "height": fr["height"] / v.design_k}
    try:
        if key in ("counter", "progress"):
            els, duration = _counter(v, bfr, key == "progress")
        else:
            els, duration = _BUILDERS[key](v, bfr)
        if design and bfr["height"] * v.design_k > fr["height"] + 0.5:
            from src.constants import VISUAL_SCENE_MAX_SIDE as _MS
            fr["height"] = int(min(_MS, round(bfr["height"] * v.design_k)))
        if design and abs(v.design_k - 1.0) > 1e-9 and els:
            from src.gallery.visuals import units as U
            els = U.scale_elements(els, v.design_k)
    finally:
        if mtok is not None:
            SS.MARKERS.reset(mtok)
    d_raw = v.get("duration")
    if d_raw is not None and key not in ("field",):
        want = v.num("duration", d_raw, 0.2, c_max_duration(), None)
        if want is not None and want < duration and not getattr(v, "duration_noted", False):
            v.notes.append(f"duration {want:g}s is shorter than the recipe needs ({duration:.1f}s); kept "
                           f"{duration:.1f}s (lower step / travel to shorten).")
        elif want is not None:
            duration = want
    v.done()
    if not els:
        from src.gallery.visuals.library_refs import reference
        raise VisualError(f"recipe {key} drew nothing." + reference(key, describe(key)))
    timed = False
    if not fr["alt"] and v.summary:
        fr["alt"] = T.clean(f"Animation: {fr['title'] + '. ' if fr['title'] else ''}{v.summary}.", 400)
        timed = bool(getattr(v, "alt_timed", False))
    scene = _scene(fr, els, duration, v.notes)
    if timed:
        scene["_alt_timed"] = True
    if getattr(v, "scene_layers", None):
        scene["layers"] = v.scene_layers
    for k, val in staged.items():
        scene[k] = val
    scene["_route"] = key
    if isinstance(fields.get("markers"), list):
        scene["markers"] = fields["markers"]
    if call_finish not in (None, "", []):
        scene["finish"] = list(scene.get("finish") or []) + (call_finish if isinstance(call_finish, list)
                                                             else [call_finish])
    if v.images:
        scene["_images"] = v.images
    scene["_compiled"] = True
    if getattr(v, "tie_ids", None):
        scene["_tie_ids"] = list(v.tie_ids)
    if getattr(v, "scenery_ids", None):
        scene["_scenery_ids"] = list(v.scenery_ids)
    if getattr(v, "tie_ground", None):  # ground-line pairs never tie-noted
        scene["_tie_ground"] = list(v.tie_ground)
    if getattr(v, "tie_pairs", None):  # Attached pairs never tie-noted
        scene["_tie_pairs"] = [list(p) for p in v.tie_pairs]
    return scene, v.notes
