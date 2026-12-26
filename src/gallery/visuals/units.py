"""The one placement convention every visual surface uses (scene, cutout, attach, storyboard, video, camera).
Spec: ``resources/manual/Agent/Coordinates and placement guide.md`` (top section).

- Frame: (0, 0) top-left, +x right, +y down; default ``VISUAL_FRAME_DEFAULT`` (1920 x 1080) on every surface.
  Render / export size is a separate scale (drafts, video presets), never a different coordinate space.
- Values, the same on every key that takes a position or size: a number = px of the surface's frame; ``"NN%"`` =
  percent of the frame (width for x-like keys, height for y-like keys and radii / font sizes); ``"NNpx"`` = px;
  position words (``VISUAL_POSITION_WORDS_X`` / ``_Y``), ``offscreen_*`` (just outside, by the element's box);
  size words for w / h (``VISUAL_SIZE_WORDS``). No bare 0-1 fractions: 0.5 is half a pixel.
- ``anchor``: which point of the element's box x, y name (``VISUAL_ANCHORS``; default top_left, characters bottom).
- Pivot of rotate / scale: the box centre unless ``origin`` names another point; rotate + = clockwise.
- ``z``: absolute in the element's layer (higher = in front); ``"ground"`` sorts by the bottom edge.

``upgrade_scene`` / ``upgrade_cutout`` convert units-1 documents (stored before this convention) once."""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, Optional, Sequence, Tuple, Union

from src import constants as C

X_KEYS = frozenset({"x", "x2", "w", "dx", "clip_x", "clip_w", "width", "cx"})
WORDS_X = C.VISUAL_POSITION_WORDS_X
WORDS_Y = C.VISUAL_POSITION_WORDS_Y
OFFSCREEN = C.VISUAL_OFFSCREEN_WORDS
SIZE_WORDS = C.VISUAL_SIZE_WORDS
SCALE_WORDS = C.VISUAL_SCALE_WORDS
ANCHORS = C.VISUAL_ANCHORS
_PCT = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*%\s*$")
_PX = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*px\s*$")

POSITION_HELP = ("a position is a number (px of the frame), \"NN%\" (percent of the frame: width for x, height for y) "
                 "or a word: x " + ", ".join(k for k in WORDS_X if k != "middle") + "; y "
                 + ", ".join(k for k in WORDS_Y if k != "centre") + "; offscreen_left / offscreen_right / "
                 "offscreen_top / offscreen_bottom (just outside)")
SIZE_HELP = ("a size is a number (px), \"NN%\" (percent of the frame: width for w, height for h) or a word: "
             + ", ".join(SIZE_WORDS))
OFFSET_HELP = ("a distance is a number (px), \"NNpx\" or \"NN%\" (percent of the frame: width across, height "
               "down); position words name places, not distances")
SCALE_HELP = "scale is a multiplier (1 = as drawn, negative mirrors) or a word: " + ", ".join(
    f"{k} {v:g}" for k, v in SCALE_WORDS.items())
ANCHOR_HELP = ("anchor names which point of the element's box x, y are: " + ", ".join(ANCHORS)
               + " (default top_left; characters bottom; baseline = the first text line's baseline, the bottom on "
                 "anything without text)")
DRAW_ORDER_HELP = ("How draw order is decided: 1. layer; 2. z (higher = in front); 3. above / below; 4. list order: "
                   "later in the list draws on top. List order is only the tie-breaker: give every item that may "
                   "overlap another in the same layer its own z.")
GROUND_HELP = ("z \"ground\" = whoever stands lower on the screen (feet nearer the bottom) is in front; it is "
               "re-checked every frame, so a character walking down past a tree moves in front of it (characters and "
               "props on a floor, seen from a slight top-down view)")
Z_HELP = (f"z is the depth inside the element's layer: a number (higher = in front, any list order) or "
          f"\"{C.VISUAL_Z_GROUND}\" (sorted by its visible bottom: the lowest drawn part, lower on screen = in front); not the camera "
          "parallax depth (that key is depth)")

Number = Union[int, float]


class UnitError(ValueError):
    pass


def _snake(raw: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(raw or "").strip().lower()).strip("_")


def frame_for(width: Any = None, height: Any = None, portrait: bool = False) -> Tuple[float, float]:
    w, h = C.VISUAL_FRAME_DEFAULT
    if portrait:
        w, h = h, w
    return float(width or w), float(height or h)


def axis_of(key: str) -> str:
    return "x" if key in X_KEYS else "y"


def is_unit(raw: Any) -> bool:
    """True for a string this module resolves (percent, px, a position / size / offscreen word)."""
    if not isinstance(raw, str):
        return False
    if _PCT.match(raw) or _PX.match(raw):
        return True
    k = _snake(raw)
    return k in WORDS_X or k in WORDS_Y or k in OFFSCREEN or k in SIZE_WORDS


def percent(raw: Any) -> Optional[float]:
    m = _PCT.match(raw) if isinstance(raw, str) else None
    return float(m.group(1)) / 100.0 if m else None


OFFSCREEN_NO_BOX = "this element has no fixed size (w / h / r)"
OFFSCREEN_POINT = "a line end is a point, not a box"
OFFSCREEN_CAMERA = "the camera has no box (x, y is the point it looks at)"


def position(raw: Any, axis: str, frame: Sequence[float], *, where: str = "",
             box: Optional[float] = None, anchor_frac: float = 0.0, nobox: str = OFFSCREEN_NO_BOX) -> float:
    """px for one coordinate. ``box`` = the element's size on that axis (offscreen words: the whole box just
    outside the frame, ``anchor_frac`` = where x, y sit on the box); ``nobox`` = why there is no box (the
    refusal of an offscreen word says it)."""
    side = float(frame[0] if axis == "x" else frame[1])
    if isinstance(raw, bool) or raw is None:
        raise UnitError(f"{where}: {POSITION_HELP}")
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw)
    p = percent(s)
    if p is not None:
        return p * side
    m = _PX.match(s)
    if m:
        return float(m.group(1))
    k = _snake(s)
    words = WORDS_X if axis == "x" else WORDS_Y
    if k in words:
        return words[k] * side
    if k in OFFSCREEN and OFFSCREEN[k] == axis:
        if box is None:
            raise UnitError(f"{where}: {k} puts a whole box just outside the frame, but {nobox}; give px, "
                            "\"NN%\" or a position word")
        low = k.endswith(("left", "top"))
        return -box * (1.0 - anchor_frac) if low else side + box * anchor_frac
    try:
        return float(s.strip())
    except ValueError:
        pass
    other = WORDS_Y if axis == "x" else WORDS_X
    hint = f" ({k} is a {'y' if axis == 'x' else 'x'} word)" if k in other or k in OFFSCREEN else ""
    raise UnitError(f"{where}: {raw!r} is not a position{hint}; {POSITION_HELP}")


def length(raw: Any, axis: str, frame: Sequence[float], *, where: str = "") -> float:
    """px for a size (w, h, r, font size)."""
    side = float(frame[0] if axis == "x" else frame[1])
    if isinstance(raw, bool) or raw is None:
        raise UnitError(f"{where}: {SIZE_HELP}")
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw)
    p = percent(s)
    if p is not None:
        return p * side
    m = _PX.match(s)
    if m:
        return float(m.group(1))
    k = _snake(s)
    if k in SIZE_WORDS:
        return SIZE_WORDS[k] * side
    try:
        return float(s.strip())
    except ValueError:
        raise UnitError(f"{where}: {raw!r} is not a size; {SIZE_HELP}") from None


def value(key: str, raw: Any, frame: Sequence[float], *, where: str = "") -> float:
    """A position or a size by key name (w, h, r, size, width are sizes; the rest positions)."""
    if key in ("w", "h", "r", "size", "width", "clip_w", "clip_h"):
        return length(raw, axis_of(key), frame, where=where)
    return position(raw, axis_of(key), frame, where=where)


def offset(raw: Any, axis: str, frame: Sequence[float], *, where: str = "") -> float:
    """px for a distance or offset (dx, dy, attach at, gap): a number or "NNpx" = px, "NN%" = percent of the frame
    (width for x, height for y). Position words name places, not distances: refused."""
    side = float(frame[0] if axis == "x" else frame[1])
    if isinstance(raw, bool) or raw is None:
        raise UnitError(f"{where}: {OFFSET_HELP}")
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw)
    p = percent(s)
    if p is not None:
        return p * side
    m = _PX.match(s)
    if m:
        return float(m.group(1))
    try:
        return float(s.strip())
    except ValueError:
        raise UnitError(f"{where}: {raw!r} is not a distance; {OFFSET_HELP}") from None


def is_offset(raw: Any) -> bool:
    """True for a "NN%" / "NNpx" string (``offset`` resolves it)."""
    return isinstance(raw, str) and bool(_PCT.match(raw) or _PX.match(raw))


def share(raw: Any, axis: str, frame: Sequence[float], *, where: str = "") -> float:
    """A position as a share of the frame side (0 = left / top, 1 = right / bottom) for code that works in shares
    (effects, look layouts): ``position`` divided by the side."""
    side = float(frame[0] if axis == "x" else frame[1])
    return position(raw, axis, frame, where=where) / side if side else 0.0


def scale(raw: Any, *, where: str = "") -> float:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    k = _snake(raw)
    if k in SCALE_WORDS:
        return SCALE_WORDS[k]
    try:
        return float(str(raw).strip())
    except ValueError:
        raise UnitError(f"{where}: {raw!r}: {SCALE_HELP}") from None


def anchor(raw: Any, *, where: str = "", default: str = C.VISUAL_ANCHOR_DEFAULT) -> str:
    """A checked anchor word (UnitError names the set)."""
    if raw in (None, ""):
        return default
    k = _snake(raw)
    if k in ANCHORS:
        return k
    from src.gallery.visuals.words import close
    raise UnitError(f"{where}: unknown anchor {raw!r}" + close(k, tuple(ANCHORS)) + f". {ANCHOR_HELP}")


def anchor_frac(word: str) -> Tuple[float, float]:
    """(fx, fy) on the box; baseline words count as the bottom (text maps them itself)."""
    fx, fy = ANCHORS[word]
    return fx, 1.0 if fy is None else fy


def text_anchor(word: str) -> Tuple[str, str]:
    """(line side start|middle|end, vertical top|middle|bottom|baseline) of a text block for an anchor word."""
    fx, fy = ANCHORS[word]
    side = {0.0: "start", 0.5: "middle", 1.0: "end"}[fx]
    vert = "baseline" if fy is None else {0.0: "top", 0.5: "middle", 1.0: "bottom"}[fy]
    return side, vert


def word_for_text(side: str, vert: str) -> str:
    """The anchor word of a text block's (start|middle|end, top|middle|bottom|baseline)."""
    fx = {"start": 0.0, "middle": 0.5, "end": 1.0}[side]
    fy = {"top": 0.0, "middle": 0.5, "bottom": 1.0, "baseline": None}[vert]
    return next(k for k, v in ANCHORS.items() if v == (fx, fy))


def fraction_note(key: str, raw: Any) -> str:
    """A hint when a position or size looks like a 0-1 fraction (px now): "" otherwise."""
    if isinstance(raw, str):
        try:
            raw = float(raw.strip())
        except ValueError:
            return ""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and 0 < abs(raw) < 1:
        return (f"{key} {raw:g} is {raw:g} px; for a share of the frame write \"{raw * 100:g}%\"")
    return ""


# ── units 1 -> 2 (stored documents written before this convention) ────────

def version(doc: Any) -> int:
    """The document's units version: its ``units`` key, else 1 (stored before the key existed)."""
    try:
        return int((doc or {}).get("units") or 1)
    except (TypeError, ValueError, AttributeError):
        return 1


def _neg(v: Any) -> Any:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return -v
    if isinstance(v, str) and v.strip():
        return f"-({v})"
    return v


_ORIGIN_FRACS = {(v[0], v[1]): k for k, v in ANCHORS.items() if v[1] is not None}


def _upgrade_origin(o: Any) -> Any:
    if isinstance(o, (list, tuple)) and len(o) == 2 and all(isinstance(a, str) and percent(a) is not None
                                                             for a in o):
        fx, fy = percent(o[0]), percent(o[1])
        word = _ORIGIN_FRACS.get((fx, fy))
        if word:
            return word
        return _ORIGIN_FRACS[min(_ORIGIN_FRACS, key=lambda f: (f[0] - fx) ** 2 + (f[1] - fy) ** 2)]
    if isinstance(o, dict):
        return {k: _upgrade_origin(v) if k in ("at",) else v for k, v in o.items()}
    return o


_FX_SHARES = ("x", "y", "focus", "band")


def _upgrade_fx(stack: Any) -> Any:
    """Units-1 effect points / lengths (0-1 shares) as "NN%" (numbers and key values; expressions kept)."""
    if isinstance(stack, dict):
        stack = [stack]
    if not isinstance(stack, list):
        return stack
    from src.gallery.visuals import effects as FX
    out = []
    for it in stack:
        if isinstance(it, dict):
            kind = FX.ALIASES.get(_snake(it.get("kind") or it.get("type") or ""), _snake(it.get("kind") or
                                                                                             it.get("type") or ""))
            specs = (FX.CATALOGUE.get(kind) or {}).get("params") or {}
            it = dict(it)
            for k in list(it):
                kk = _snake(k)
                if kk in _FX_SHARES and (specs.get(kk) or {}).get("type") in ("pos", "len"):
                    v = it[k]
                    if isinstance(v, list):
                        it[k] = [[a[0], _pct(a[1]), *a[2:]] if isinstance(a, (list, tuple)) and len(a) >= 2 else a
                                 for a in v]
                    else:
                        it[k] = _pct(v)
        out.append(it)
    return out


def _upgrade_gradient(out: Dict[str, Any]) -> None:
    """Units-1 gradient keys: ``angle`` (the colour direction) -> ``direction``; ``cx`` / ``cy`` (0-1 of the box)
    -> ``centre`` {anchor top_left, dx, dy} in px of the box (box centre when its size is not a number)."""
    low = {_snake(k): k for k in out}
    if "angle" in low and "direction" not in low:
        out["direction"] = out.pop(low["angle"])
    if "cx" in low or "cy" in low:
        fx, fy = out.pop(low.get("cx", ""), 0.5), out.pop(low.get("cy", ""), 0.5)
        w, h = out.get("w", out.get("width")), out.get("h", out.get("height"))
        try:
            out["centre"] = {"anchor": "top_left", "dx": float(fx) * float(w), "dy": float(fy) * float(h)}
        except (TypeError, ValueError):
            out["centre"] = "centre"


def _upgrade_element(e: Any) -> Any:
    if not isinstance(e, dict):
        return e
    out = dict(e)
    for fk in [k for k in out if _snake(k) in ("effects", "fx")]:
        out[fk] = _upgrade_fx(out[fk])
    t = _snake(out.get("type") or out.get("kind") or "")
    if t in ("circle", "ellipse", "dot") and "anchor" not in out:
        out["anchor"] = "centre"
    if t in ("text", "label"):
        side = {"start": "start", "left": "start", "middle": "middle", "center": "middle", "centre": "middle",
                "end": "end", "right": "end"}.get(_snake(out.get("anchor", out.get("align",
                                                                               out.get("text_anchor", "start")))),
                                                  "start")
        vert = _snake(out.pop("valign", "baseline")) or "baseline"
        vert = vert if vert in ("top", "middle", "bottom", "baseline") else "baseline"
        for k in ("align", "text_anchor"):
            out.pop(k, None)
        out["anchor"] = word_for_text(side, vert)
    if t in ("gradient", "linear_gradient", "radial_gradient"):
        _upgrade_gradient(out)
    if "origin" in out:
        out["origin"] = _upgrade_origin(out["origin"])
    for k in ("children", "elements", "element", "template"):
        if isinstance(out.get(k), list):
            out[k] = [_upgrade_element(c) for c in out[k]]
        elif isinstance(out.get(k), dict):
            out[k] = _upgrade_element(out[k])
    return out


def _upgrade_camera(cam: Any) -> Any:
    if not isinstance(cam, dict):
        return cam
    out = dict(cam)
    for k in ("rotate", "rotation", "roll"):
        if k in out:
            out[k] = _neg(out[k])
    if isinstance(out.get("lead_room"), (int, float)) and not isinstance(out["lead_room"], bool):
        out["lead_room"] = _pct(out["lead_room"])
    if isinstance(out.get("keys"), list):
        out["keys"] = [_upgrade_camera(k) for k in out["keys"]]
    for k in ("from", "to"):
        if isinstance(out.get(k), dict):
            out[k] = _upgrade_camera(out[k])
    return out


def upgrade_scene(spec: Any, default_frame: Optional[Tuple[int, int]] = None) -> Any:
    """A units-1 scene in this convention (same pixels): the old default frame written out, circles anchored at
    their centre, text anchors from anchor + valign, camera roll sign flipped, box-fraction origins as words.
    A scene already at units 2 comes back unchanged."""
    if not isinstance(spec, dict) or version(spec) >= C.VISUAL_UNITS_VERSION:
        return spec
    if isinstance(spec.get("scene"), dict):
        return {**{k: v for k, v in spec.items() if k != "units"}, "scene": upgrade_scene(
            {**spec["scene"], "units": spec.get("units", spec["scene"].get("units"))}, default_frame),
            "units": C.VISUAL_UNITS_VERSION}
    if spec.get("recipe") == "cutout":
        return upgrade_cutout(spec)
    out = copy.deepcopy(spec)
    fw, fh = default_frame or C.VISUAL_FRAME_V1["scene"]
    if "elements" in out or "layers" in out:
        out.setdefault("width", fw)
        out.setdefault("height", fh)
    if isinstance(out.get("elements"), list):
        out["elements"] = [_upgrade_element(e) for e in out["elements"]]
    if isinstance(out.get("layers"), list):
        out["layers"] = [{**L, "elements": [_upgrade_element(e) for e in L["elements"]]}
                         if isinstance(L, dict) and isinstance(L.get("elements"), list) else L
                         for L in out["layers"]]
    if "camera" in out:
        out["camera"] = _upgrade_camera(out["camera"])
    for fk in [k for k in out if _snake(k) in ("effects", "fx", "finish")]:
        out[fk] = _upgrade_fx(out[fk])
    if isinstance(out.get("layers"), list):
        out["layers"] = [{**L, **{k: _upgrade_fx(x) for k, x in L.items() if _snake(k) in ("effects", "fx")}}
                         if isinstance(L, dict) else L for L in out["layers"]]
    if isinstance(out.get("states"), list):
        out["states"] = [{**s, "elements": [_upgrade_element(e) for e in s["elements"]]}
                         if isinstance(s, dict) and isinstance(s.get("elements"), list) else s
                         for s in out["states"]]
    out["units"] = C.VISUAL_UNITS_VERSION
    return out


def upgrade_cutout(spec: Any) -> Any:
    """A units-1 cutout recipe: the old default frame written out, character ``size`` -> ``scale``, camera roll
    sign flipped, element lists (elements_back / elements_front) upgraded like a scene's."""
    if not isinstance(spec, dict) or version(spec) >= C.VISUAL_UNITS_VERSION:
        return spec
    out = copy.deepcopy(spec)
    fw, fh = C.VISUAL_FRAME_V1["cutout"]
    out.setdefault("width", fw)
    out.setdefault("height", fh)
    for ch in out.get("characters") or []:
        if isinstance(ch, dict) and "size" in ch and "scale" not in ch:
            ch["scale"] = ch.pop("size")
    if isinstance(out.get("ground"), (int, float)) and not isinstance(out["ground"], bool):
        out["ground"] = _pct(out["ground"])
    for fk in [k for k in out if _snake(k) in ("effects", "fx", "finish")]:
        out[fk] = _upgrade_fx(out[fk])
    for k in ("elements_back", "elements_front", "elements"):
        if isinstance(out.get(k), list):
            out[k] = [_upgrade_element(e) for e in out[k]]
    if "camera" in out:
        out["camera"] = _upgrade_camera(out["camera"])
    out["units"] = C.VISUAL_UNITS_VERSION
    return out


_LAYOUT_RECIPES = ("transfer", "cycle", "before_after", "field", "particles", "counter", "progress")


def _pct(v: Any) -> Any:
    return f"{v * 100:g}%" if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def upgrade_recipe(fields: Dict[str, Any]) -> Dict[str, Any]:
    """A units-1 layout recipe (old 800x450 default written out) or annotate (1280x720 written out; hotspot and
    card x, y shares -> "NN%"). Only for fields inside a stamped container (template, edit list)."""
    out = copy.deepcopy(fields)
    kind = _snake(out.get("recipe"))
    if kind == "annotate":
        out.setdefault("width", C.VISUAL_FRAME_V1["annotate"][0])
        out.setdefault("height", C.VISUAL_FRAME_V1["annotate"][1])
        for key in ("hotspots", "points", "callouts", "parts", "items"):
            for h in out.get(key) or [] if isinstance(out.get(key), list) else []:
                if not isinstance(h, dict):
                    continue
                for a in ("x", "y"):
                    if a in h:
                        h[a] = _pct(h[a])
                if isinstance(h.get("card"), dict):
                    h["card"] = {a: (_pct(b) if a in ("x", "y") else b) for a, b in h["card"].items()}
    elif kind in _LAYOUT_RECIPES:
        out.setdefault("width", C.VISUAL_FRAME_V1["recipe"][0])
        out.setdefault("height", C.VISUAL_FRAME_V1["recipe"][1])
    return out


def upgrade_visual(fields: Any) -> Any:
    """Any stored visual's fields (scene or recipe) at units 2."""
    if not isinstance(fields, dict) or version(fields) >= C.VISUAL_UNITS_VERSION:
        return fields
    if fields.get("recipe") == "cutout":
        return upgrade_cutout(fields)
    if fields.get("recipe") not in (None, ""):
        return upgrade_recipe(fields)
    if "elements" in fields or isinstance(fields.get("scene"), dict) or "layers" in fields:
        return upgrade_scene(fields)
    return {**fields, "units": C.VISUAL_UNITS_VERSION}


# ── scene pre-pass: unit strings -> px before any geometry reads the raw elements ───

_POS_KEYS = ("x", "y", "x2", "y2", "clip_x", "clip_y")
_SIZE_KEYS = ("w", "h", "r", "size", "width", "height", "radius", "clip_w", "clip_h")
_ELEMENT_LISTS = ("children", "elements", "element", "template")


def _static_box(e: Dict[str, Any], axis: str) -> Optional[float]:
    t = _snake(e.get("type") or "")

    def num(k):
        v = e.get(k)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    if t in ("circle", "ellipse", "dot"):
        r = num("r") if num("r") is not None else num("radius")
        return None if r is None else 2 * r
    if t == "icon":
        return num("size")
    return num("w" if axis == "x" else "h") if num("w" if axis == "x" else "h") is not None else \
        num("width" if axis == "x" else "height")


def _resolve(key: str, raw: Any, frame, where: str, e: Dict[str, Any], errs: list) -> Any:
    if not is_unit(raw):
        return raw
    k = "w" if key == "width" else "h" if key == "height" else "r" if key == "radius" else key
    try:
        if k in ("x", "y") and _snake(raw) in OFFSCREEN:
            try:
                fx, fy = anchor_frac(anchor(e.get("anchor")))
            except UnitError:
                fx, fy = 0.0, 0.0
            return round(position(raw, k, frame, where=where, box=_static_box(e, k),
                                  anchor_frac=fx if k == "x" else fy), 3)
        if k in ("x2", "y2") and _snake(raw) in OFFSCREEN:
            return round(position(raw, "x" if k == "x2" else "y", frame, where=where, nobox=OFFSCREEN_POINT), 3)
        return round(value(k, raw, frame, where=where), 3)
    except UnitError as exc:
        errs.append(str(exc))
        return raw


def _points(pts: Any, frame, where: str, errs: list) -> Any:
    """[[x, y], ...] with unit strings resolved (px, "NN%", position words); other shapes as given."""
    if not isinstance(pts, list):
        return pts
    out = []
    for i, pt in enumerate(pts):
        if isinstance(pt, (list, tuple)) and len(pt) == 2 and any(is_unit(a) for a in pt):
            got = []
            for a, axis in zip(pt, ("x", "y")):
                if is_unit(a):
                    try:
                        a = round(position(a, axis, frame, where=f"{where}[{i}][{0 if axis == 'x' else 1}]",
                                           nobox="a point is not a box"), 3)
                    except UnitError as exc:
                        errs.append(str(exc))
                got.append(a)
            pt = got
        out.append(pt)
    return out


def resolve_element(e: Any, frame, where: str, errs: list) -> Any:
    """One raw element (and its children / animate keys, path and along points) with unit strings resolved to px."""
    if not isinstance(e, dict):
        return e
    out = dict(e)
    for k in _POS_KEYS + _SIZE_KEYS:
        if k in out:
            out[k] = _resolve(k, out[k], frame, f"{where}.{k}", out, errs)
    if isinstance(out.get("points"), list):
        out["points"] = _points(out["points"], frame, f"{where}.points", errs)
    for ak in [k for k in out if _snake(k) in ("along", "follow", "motion_path")]:
        if isinstance(out[ak], dict) and isinstance(out[ak].get("points"), list):
            out[ak] = {**out[ak], "points": _points(out[ak]["points"], frame, f"{where}.{ak}.points", errs)}
        elif isinstance(out[ak], list):
            out[ak] = _points(out[ak], frame, f"{where}.{ak}", errs)
    anim = out.get("animate")
    if isinstance(anim, dict):
        new = {}
        for k, keys in anim.items():
            kk = _snake(k)
            if kk in _POS_KEYS + _SIZE_KEYS and isinstance(keys, list):
                fixed = []
                for i, key in enumerate(keys):
                    if isinstance(key, (list, tuple)) and len(key) >= 2:
                        key = [key[0], _resolve(kk, key[1], frame, f"{where}.animate.{k}[{i}]", out, errs),
                               *key[2:]]
                    elif isinstance(key, dict):
                        vk = next((x for x in ("v", "value", "to") if x in key), None)
                        if vk:
                            key = {**key, vk: _resolve(kk, key[vk], frame, f"{where}.animate.{k}[{i}]", out, errs)}
                    fixed.append(key)
                new[k] = fixed
            else:
                new[k] = keys
        out["animate"] = new
    for k in _ELEMENT_LISTS:
        if isinstance(out.get(k), list):
            out[k] = [resolve_element(c, frame, f"{where}.{k}[{i}]", errs) for i, c in enumerate(out[k])]
        elif isinstance(out.get(k), dict):
            out[k] = resolve_element(out[k], frame, f"{where}.{k}", errs)
    return out


def resolve_scene(fields: Any) -> Tuple[Any, list]:
    """(scene fields with every element's unit strings as px, errors). The frame is the scene's width x height."""
    if not isinstance(fields, dict):
        return fields, []
    inner = fields.get("scene") if isinstance(fields.get("scene"), dict) else None
    f = inner if inner is not None else fields
    try:
        frame = (float(f.get("width") or C.VISUAL_FRAME_DEFAULT[0]), float(f.get("height") or C.VISUAL_FRAME_DEFAULT[1]))
    except (TypeError, ValueError):
        frame = tuple(float(a) for a in C.VISUAL_FRAME_DEFAULT)
    errs: list = []
    out = dict(f)
    if isinstance(out.get("elements"), list):
        out["elements"] = [resolve_element(e, frame, f"elements[{i}]", errs) for i, e in enumerate(out["elements"])]
    if isinstance(out.get("layers"), list):
        out["layers"] = [{**L, "elements": [resolve_element(e, frame, f"layers[{j}].elements[{i}]", errs)
                                            for i, e in enumerate(L["elements"])]}
                         if isinstance(L, dict) and isinstance(L.get("elements"), list) else L
                         for j, L in enumerate(out["layers"])]
    if isinstance(out.get("states"), list):
        out["states"] = [{**S, "elements": [resolve_element(e, frame, f"states[{j}].elements[{i}]", errs)
                                            for i, e in enumerate(S["elements"])]}
                         if isinstance(S, dict) and isinstance(S.get("elements"), list) else S
                         for j, S in enumerate(out["states"])]
    if isinstance(out.get("camera"), dict):
        cam_notes: list = []
        out["camera"] = resolve_camera(out["camera"], frame, errs, notes=cam_notes)
        if cam_notes:
            out["_unit_notes"] = cam_notes
    if inner is not None:
        return {**fields, "scene": out}, errs
    return out, errs


def resolve_camera(cam: Dict[str, Any], frame, errs: list, where: str = "camera",
                   notes: Optional[list] = None) -> Dict[str, Any]:
    """``notes`` gets the fraction hints."""
    out = dict(cam)
    for k in ("x", "y"):
        if is_unit(out.get(k)):
            try:
                out[k] = round(position(out[k], k, frame, where=f"{where}.{k}", nobox=OFFSCREEN_CAMERA), 3)
            except UnitError as exc:
                errs.append(str(exc))
        elif notes is not None and fraction_note(f"{where}.{k}", out.get(k)):
            notes.append(fraction_note(f"{where}.{k}", out[k]))
    b = out.get("bounds")
    if isinstance(b, (list, tuple)) and len(b) == 4 and any(is_unit(a) for a in b):
        got = []
        for i, a in enumerate(b):
            if is_unit(a):
                try:
                    a = round(position(a, "x" if i % 2 == 0 else "y", frame, where=f"{where}.bounds[{i}]",
                                       nobox="bounds are points, not boxes"), 3)
                except UnitError as exc:
                    errs.append(str(exc))
            got.append(a)
        out["bounds"] = got
    if is_offset(out.get("lead_room")):
        try:
            out["lead_room"] = round(offset(out["lead_room"], "x", frame, where=f"{where}.lead_room"), 3)
        except UnitError as exc:
            errs.append(str(exc))
    elif notes is not None and fraction_note(f"{where}.lead_room", out.get("lead_room")):
        notes.append(fraction_note(f"{where}.lead_room", out["lead_room"]))
    if isinstance(out.get("keys"), list):
        out["keys"] = [resolve_camera(k, frame, errs, f"{where}.keys[{i}]", notes) if isinstance(k, dict) else k
                       for i, k in enumerate(out["keys"])]
    return out


# ── uniform scaling of drawn elements (layout recipes drawn at a design size) ───

_LEN_PROPS = ("x", "y", "x2", "y2", "w", "h", "r", "size", "stroke_width", "width", "blur", "clip_x", "clip_y",
              "clip_w", "clip_h", "head", "frame_w", "frame_h")
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _mul(v: Any, k: float) -> Any:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return round(v * k, 4)
    if isinstance(v, str) and v.strip() and not is_unit(v):
        try:
            return round(float(v) * k, 4)
        except ValueError:
            return f"({v})*{k:g}"
    return v


def scale_path(d: str, k: float) -> str:
    """SVG path data with every length times k (arc radii and ends; arc angle and flags kept)."""
    out, cmd, idx = [], "", 0
    for tok in re.findall(r"[A-Za-z]|" + _NUM.pattern, str(d)):
        if tok.isalpha():
            cmd, idx = tok, 0
            out.append(tok)
            continue
        n = float(tok)
        if cmd in ("A", "a") and idx % 7 in (2, 3, 4):
            out.append(f"{n:g}")
        else:
            out.append(f"{round(n * k, 4):g}")
        idx += 1
    return " ".join(out)


def scale_elements(els: Any, k: float) -> Any:
    """Elements (and children, animate keys, paths, points, origin, along, clip, dash) with every length x k: the
    same drawing at k times the size about (0, 0)."""
    if isinstance(els, list):
        return [scale_elements(e, k) for e in els]
    if not isinstance(els, dict):
        return els
    out = dict(els)
    for p in _LEN_PROPS:
        if p in out:
            out[p] = _mul(out[p], k)
    if isinstance(out.get("d"), str):
        out["d"] = scale_path(out["d"], k)
    if isinstance(out.get("points"), list):
        out["points"] = [[_mul(a, k) for a in pt] if isinstance(pt, (list, tuple)) else pt for pt in out["points"]]
    if isinstance(out.get("origin"), (list, tuple)):
        out["origin"] = [_mul(a, k) for a in out["origin"]]
    elif isinstance(out.get("origin"), dict):
        out["origin"] = {a: (_mul(b, k) if a in ("dx", "dy") else b) for a, b in out["origin"].items()}
    if isinstance(out.get("clip"), (list, tuple)):
        out["clip"] = [_mul(a, k) for a in out["clip"]]
    if isinstance(out.get("dash"), list):
        out["dash"] = [_mul(a, k) for a in out["dash"]]
    if isinstance(out.get("along"), dict):
        al = dict(out["along"])
        if isinstance(al.get("d"), str):
            al["d"] = scale_path(al["d"], k)
        if isinstance(al.get("points"), list):
            al["points"] = [[_mul(a, k) for a in pt] for pt in al["points"]]
        out["along"] = al
    elif isinstance(out.get("along"), str):
        out["along"] = scale_path(out["along"], k)
    anim = out.get("animate")
    if isinstance(anim, dict):
        new = {}
        for p, keys in anim.items():
            if p in _LEN_PROPS and isinstance(keys, list):
                new[p] = [[key[0], _mul(key[1], k), *key[2:]] if isinstance(key, (list, tuple)) and len(key) >= 2
                          else key for key in keys]
            else:
                new[p] = keys
        out["animate"] = new
    for ck in ("children", "element", "elements"):
        if ck in out:
            out[ck] = scale_elements(out[ck], k)
    return out
