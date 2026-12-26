"""Where edit_video picture and text clips sit, in the shared placement convention
(src/gallery/visuals/units.py): px of the authoring frame (1920 x 1080; portrait 1080 x 1920; generally the
preset's aspect with the short side 1080), "NN%" of the frame, position / size words, ``anchor`` (default
top_left), ``scale`` about the pivot (negative mirrors), ``rotate`` degrees clockwise about the box centre
(``origin`` moves the pivot), ``z`` inside the clip's track. Export at the preset scales the authoring frame
(4k30 = x2; the preview is smaller still): output scaling only.

- ``check_visual`` / ``check_text``: validation (errors name the accepted forms); values stay as given.
- ``clip_box``: a picture clip's box in authoring px (size, top-left, pivot, centre after scale and rotation).
- ``crop_px`` / ``look_at``: crop and ken_burns points about the SOURCE (number = source px, "NN%" of the source).
- ``text_block``: where a text clip's words block goes (x, y = the anchor point of the block, as scene text).
- ``upgrade``: a stored edit list written before units 2 (fractions of the frame) in this convention, once."""
from __future__ import annotations

import copy
import math
from typing import Any, Dict, Optional, Sequence, Tuple

from src import constants as C
from src.gallery.visuals import units as U

PLACE_KEYS = ("x", "y", "w", "h", "anchor", "scale", "scale_x", "scale_y", "rotate", "origin")
FITS = ("contain", "cover", "stretch")
ORIGIN_HELP = ('origin (pivot of scale / rotate; default the box centre): an anchor word, "xy" (the placed x, y '
               'point), [x, y] (a point of the frame) or {"anchor": word, "dx": px | "NN%", "dy": px | "NN%"}')

Frame = Tuple[float, float]


def frame_of(spec_or_preset: Any) -> Frame:
    """Authoring frame of an edit list (or a preset name): the preset's aspect with the short side 1080."""
    preset = spec_or_preset if isinstance(spec_or_preset, str) else (spec_or_preset or {}).get("preset")
    w, h, _fps = C.VIDEO_PRESETS.get(preset or "", C.VIDEO_PRESETS[C.VIDEO_DEFAULT_PRESET])
    return frame_for_size(w, h)


def frame_for_size(w: float, h: float) -> Frame:
    """Authoring frame for a render size (a preview's rounded size snaps to its preset's frame)."""
    short = float(C.VIDEO_AUTHORING_SHORT_SIDE)
    for pw, ph, _f in C.VIDEO_PRESETS.values():
        if abs(pw / ph - w / h) < 0.01:
            k = short / min(pw, ph)
            return float(round(pw * k)), float(round(ph * k))
    k = short / min(w, h)
    return float(round(w * k)), float(round(h * k))


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    try:
        f = float(str(v).strip())
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def _origin_ok(raw: Any) -> Optional[str]:
    """None when ``raw`` is a usable origin, else the error text."""
    if isinstance(raw, str):
        if U._snake(raw) == "xy":
            return None
        try:
            U.anchor(raw, where="origin")
            return None
        except U.UnitError:
            return f"{raw!r} is not an origin; {ORIGIN_HELP}"
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        try:
            U.position(raw[0], "x", C.VISUAL_FRAME_DEFAULT, where="origin[0]")
            U.position(raw[1], "y", C.VISUAL_FRAME_DEFAULT, where="origin[1]")
            return None
        except U.UnitError as exc:
            return str(exc)
    if isinstance(raw, dict):
        try:
            U.anchor(raw.get("anchor"), where="origin.anchor", default="centre")
        except U.UnitError as exc:
            return str(exc)
        for k, axis in (("dx", "x"), ("dy", "y")):
            if raw.get(k) is not None:
                try:
                    U.offset(raw[k], axis, C.VISUAL_FRAME_DEFAULT, where=f"origin.{k}")
                except U.UnitError as exc:
                    return str(exc)
        return None
    return ORIGIN_HELP


def refuse_align(chk, c: Dict[str, Any], where: str, what: str = "the text block") -> None:
    """Align / valign are refused on every clip, with scene's words (anchor says it)."""
    for gone in ("align", "valign"):
        if gone in c:
            c.pop(gone)
            chk.err(f"{where}.{gone}", f"{gone} is not a key: x, y are the anchor point of {what}; "
                                       + U.ANCHOR_HELP)


def check_visual(chk, c: Dict[str, Any], where: str, frame: Frame) -> None:
    """Placement keys of a video / image / animation clip (``chk``: spec._Check)."""
    refuse_align(chk, c, where, "the clip's box")
    for k in ("x", "y"):
        if c.get(k) in (None, ""):
            c.pop(k, None)
            continue
        try:
            U.position(c[k], k, frame, where=f"{where}.{k}", box=1.0)
        except U.UnitError as exc:
            chk.errors.append(str(exc))
            continue
        note = U.fraction_note(k, c[k])
        if note:
            chk.notes.append(f"{where}: {note}")
    for k in ("w", "h"):
        if c.get(k) in (None, ""):
            c.pop(k, None)
            continue
        try:
            v = U.length(c[k], "x" if k == "w" else "y", frame, where=f"{where}.{k}")
        except U.UnitError as exc:
            chk.errors.append(str(exc))
            continue
        if v <= 0:
            chk.err(f"{where}.{k}", "a size above 0")
        note = U.fraction_note(k, c[k])
        if note:
            chk.notes.append(f"{where}: {note}")
    if c.get("anchor") not in (None, ""):
        try:
            c["anchor"] = U.anchor(c["anchor"], where=f"{where}.anchor")
        except U.UnitError as exc:
            chk.errors.append(str(exc))
    else:
        c.pop("anchor", None)
    check_turn(chk, c, where)
    if c.get("z") not in (None, ""):
        if isinstance(c["z"], str) and U._snake(c["z"]) == C.VISUAL_Z_GROUND:
            chk.err(f"{where}.z", "a clip's z is a number (order among the clips of its track that overlap; "
                                  "tracks are the layers); ground is for scene elements")
        else:
            chk.num(c, "z", where, lo=-1e6, hi=1e6)
    if c.get("fit") not in (None,) + FITS:
        chk.err(where + ".fit", "contain (whole clip, bars), cover (fill, cropped) or stretch")
    crop = c.get("crop")
    if crop in (None, "", {}):
        c.pop("crop", None)
    elif not isinstance(crop, dict):
        chk.err(where + ".crop", 'give {"x": "10%", "y": 0, "w": "80%", "h": "100%"} (about the source: a number = '
                                 'source px, "NN%" = percent of the source)')
    else:
        crop = {k: crop[k] for k in ("x", "y", "w", "h") if crop.get(k) not in (None, "")}
        pct: Dict[str, float] = {}
        for k, v in crop.items():
            try:
                U.value(k, v, (1000.0, 1000.0), where=f"{where}.crop.{k}")
            except U.UnitError as exc:
                chk.errors.append(str(exc).replace("of the frame", "of the source"))
                continue
            n = _num(v)
            if n is not None and (n < 0 or k in "wh" and n <= 0):
                chk.err(f"{where}.crop.{k}", "source px at or above 0" if k in "xy" else "source px above 0")
            if n is not None and k in "wh" and 0 < n <= 1:
                chk.notes.append(f"{where}.crop: {k} {n:g} is {n:g} px of the source; for a share write "
                                 f"\"{n * 100:g}%\"")
            p = U.percent(v)
            if p is not None:
                pct[k] = p
                if p < 0 or p > 1 or k in "wh" and p <= 0:
                    chk.err(f"{where}.crop.{k}", "a percent 0-100% of the source")
        if pct.get("x", 0) + pct.get("w", 0) > 1.0001 and "x" in pct and "w" in pct or \
                pct.get("y", 0) + pct.get("h", 0) > 1.0001 and "y" in pct and "h" in pct:
            chk.err(where + ".crop", "x + w and y + h must stay within 100% of the source")
        c["crop"] = crop


def check_turn(chk, c: Dict[str, Any], where: str) -> None:
    """``scale`` / ``scale_x`` / ``scale_y`` / ``rotate`` / ``origin`` of a picture or text clip ."""
    for k in ("scale", "scale_x", "scale_y"):
        if c.get(k) in (None, ""):
            c.pop(k, None)
            continue
        try:
            s = U.scale(c[k], where=f"{where}.{k}")
        except U.UnitError as exc:
            chk.errors.append(str(exc))
            continue
        if not C.VIDEO_CLIP_SCALE_RANGE[0] <= abs(s) <= C.VIDEO_CLIP_SCALE_RANGE[1]:
            chk.err(f"{where}.{k}", f"{s:g}: a multiplier {C.VIDEO_CLIP_SCALE_RANGE[0]:g} to "
                                    f"{C.VIDEO_CLIP_SCALE_RANGE[1]:g} (negative mirrors); size the clip with w / h")
    if c.get("rotate") not in (None, ""):
        r = _num(c["rotate"])
        if r is None:
            chk.err(f"{where}.rotate", "degrees (+ = clockwise)")
        else:
            c["rotate"] = r
    else:
        c.pop("rotate", None)
    if c.get("origin") not in (None, ""):
        bad = _origin_ok(c["origin"])
        if bad:
            chk.err(f"{where}.origin", bad)
    else:
        c.pop("origin", None)


def check_look(chk, raw: Any, where: str, default: Dict[str, Any]) -> Dict[str, Any]:
    """A ken_burns end {zoom 1-5, x, y}: x, y = the look-at point in the picture (source px or "NN%")."""
    if raw in (None, ""):
        return dict(default)
    if not isinstance(raw, dict):
        chk.err(where, 'give {"zoom": 1.2, "x": "50%", "y": "50%"} (x, y: the point looked at, source px or "NN%")')
        return dict(default)
    p = dict(default)
    z = chk.num(dict(raw), "zoom", where, lo=1.0, hi=5.0)
    if z is not None:
        p["zoom"] = z
    for k in ("x", "y"):
        if raw.get(k) in (None, ""):
            continue
        try:
            U.position(raw[k], k, (1000.0, 1000.0), where=f"{where}.{k}", box=0.0)
        except U.UnitError as exc:
            chk.errors.append(str(exc).replace("of the frame", "of the source"))
            continue
        note = U.fraction_note(k, raw[k])
        if note:
            chk.notes.append(f"{where}: {note.replace('of the frame', 'of the source')}")
        p[k] = raw[k]
    return p


def check_text(chk, c: Dict[str, Any], where: str, frame: Frame) -> None:
    refuse_align(chk, c, where)
    check_turn(chk, c, where)
    for k in ("x", "y"):
        if c.get(k) in (None, ""):
            c.pop(k, None)
            continue
        try:
            U.position(c[k], k, frame, where=f"{where}.{k}", box=1.0)
        except U.UnitError as exc:
            chk.errors.append(str(exc))
            continue
        note = U.fraction_note(k, c[k])
        if note:
            chk.notes.append(f"{where}: {note}")
    if c.get("w") not in (None, ""):
        try:
            if U.length(c["w"], "x", frame, where=f"{where}.w") <= 0:
                chk.err(f"{where}.w", "a wrap width above 0")
        except U.UnitError as exc:
            chk.errors.append(str(exc))
    else:
        c.pop("w", None)
    if c.get("anchor") not in (None, ""):
        try:
            c["anchor"] = U.anchor(c["anchor"], where=f"{where}.anchor")
        except U.UnitError as exc:
            chk.errors.append(str(exc))
    else:
        c.pop("anchor", None)


def _pos(raw: Any, axis: str, frame: Frame, box: float = 0.0, fa: float = 0.0) -> float:
    return U.position(raw, axis, frame, box=box, anchor_frac=fa)


def crop_px(c: Dict[str, Any], src: Sequence[float]) -> Optional[Tuple[float, float, float, float]]:
    """(x, y, w, h) in source px of ``c['crop']`` (None: no crop), kept inside the source."""
    cr = c.get("crop")
    if not cr:
        return None
    sw, sh = float(src[0]), float(src[1])
    x = U.value("x", cr.get("x", 0), (sw, sh))
    y = U.value("y", cr.get("y", 0), (sw, sh))
    x, y = min(max(0.0, x), sw - 1), min(max(0.0, y), sh - 1)
    w = U.value("w", cr["w"], (sw, sh)) if cr.get("w") is not None else sw - x
    h = U.value("h", cr["h"], (sw, sh)) if cr.get("h") is not None else sh - y
    return x, y, max(1.0, min(w, sw - x)), max(1.0, min(h, sh - y))


def look_at(p: Dict[str, Any], src: Sequence[float]) -> Tuple[float, float]:
    """A ken_burns end's look-at point in picture px (default the middle)."""
    sw, sh = float(src[0]), float(src[1])
    return (_pos(p.get("x", "50%"), "x", (sw, sh)), _pos(p.get("y", "50%"), "y", (sw, sh)))


def has_place(c: Dict[str, Any]) -> bool:
    return any(c.get(k) not in (None, "") for k in PLACE_KEYS)


def clip_box(c: Dict[str, Any], src: Sequence[float], frame: Frame) -> Dict[str, Any]:
    """A placed picture clip in authoring px: {w, h (box after scale, unsigned), left, top (that box unrotated),
    cx, cy (its centre after rotation), rotate (deg, clockwise), flip_x, flip_y, fit, base (w, h before scale)}.
    ``src`` = the picture's size (its aspect sets a missing w or h; neither = the picture fitted in the frame)."""
    FW, FH = float(frame[0]), float(frame[1])
    sw, sh = max(1e-6, float(src[0])), max(1e-6, float(src[1]))
    wr, hr = c.get("w"), c.get("h")
    if wr not in (None, "") and hr not in (None, ""):
        bw, bh = U.length(wr, "x", frame), U.length(hr, "y", frame)
        fit = c.get("fit") or "cover"
    elif wr not in (None, ""):
        bw = U.length(wr, "x", frame)
        bh = bw * sh / sw
        fit = "stretch"
    elif hr not in (None, ""):
        bh = U.length(hr, "y", frame)
        bw = bh * sw / sh
        fit = "stretch"
    else:
        k = min(FW / sw, FH / sh)
        bw, bh, fit = sw * k, sh * k, "stretch"
    word = U.anchor(c.get("anchor"))
    fx, fy = U.anchor_frac(word)
    if c.get("x") in (None, ""):
        left = (FW - bw) / 2.0
        X = left + fx * bw
    else:
        X = _pos(c["x"], "x", frame, bw, fx)
        left = X - fx * bw
    if c.get("y") in (None, ""):
        top = (FH - bh) / 2.0
        Y = top + fy * bh
    else:
        Y = _pos(c["y"], "y", frame, bh, fy)
        top = Y - fy * bh
    px, py = pivot(c.get("origin"), (left, top, bw, bh), (X, Y), frame)
    s = U.scale(c["scale"]) if c.get("scale") not in (None, "") else 1.0
    sx = s * (U.scale(c["scale_x"]) if c.get("scale_x") not in (None, "") else 1.0)
    sy = s * (U.scale(c["scale_y"]) if c.get("scale_y") not in (None, "") else 1.0)
    xs = sorted((px + sx * (left - px), px + sx * (left + bw - px)))
    ys = sorted((py + sy * (top - py), py + sy * (top + bh - py)))
    nl, nt, nw, nh = xs[0], ys[0], xs[1] - xs[0], ys[1] - ys[0]
    cx, cy = nl + nw / 2.0, nt + nh / 2.0
    rot = float(c.get("rotate") or 0.0)
    if rot:
        a = math.radians(rot)
        dx, dy = cx - px, cy - py
        cx, cy = px + dx * math.cos(a) - dy * math.sin(a), py + dx * math.sin(a) + dy * math.cos(a)
    return {"w": nw, "h": nh, "left": nl, "top": nt, "cx": cx, "cy": cy, "rotate": rot, "flip_x": sx < 0,
            "flip_y": sy < 0, "fit": fit, "base": (bw, bh), "anchor": word}


def pivot(raw: Any, box: Tuple[float, float, float, float], xy: Tuple[float, float], frame: Frame
          ) -> Tuple[float, float]:
    """The pivot point of a box (left, top, w, h): default its centre."""
    left, top, bw, bh = box
    if raw in (None, ""):
        return left + bw / 2.0, top + bh / 2.0
    if isinstance(raw, str):
        if U._snake(raw) == "xy":
            return xy
        ox, oy = U.anchor_frac(U.anchor(raw))
        return left + ox * bw, top + oy * bh
    if isinstance(raw, (list, tuple)):
        return _pos(raw[0], "x", frame), _pos(raw[1], "y", frame)
    if isinstance(raw, dict):
        ox, oy = U.anchor_frac(U.anchor(raw.get("anchor"), default="centre"))
        dx = U.offset(raw.get("dx") or 0, "x", frame)
        dy = U.offset(raw.get("dy") or 0, "y", frame)
        return left + ox * bw + dx, top + oy * bh + dy
    return left + bw / 2.0, top + bh / 2.0


def text_defaults(style: str) -> Tuple[Any, Any, str]:
    return C.VIDEO_TEXT_PLACE.get(style) or C.VIDEO_TEXT_PLACE["title"]


def text_anchor(c: Dict[str, Any]) -> str:
    return U.anchor(c.get("anchor"), default=text_defaults(c.get("style") or "title")[2])


def text_point(c: Dict[str, Any], frame: Frame) -> Tuple[float, float, bool]:
    """(x, y, y given) of a text clip's anchor point in authoring px (the style's defaults fill the gaps)."""
    dx, dy, _a = text_defaults(c.get("style") or "title")
    x = _pos(c.get("x") if c.get("x") not in (None, "") else dx, "x", frame)
    given = c.get("y") not in (None, "")
    y = _pos(c["y"] if given else dy, "y", frame)
    return x, y, given


def text_block(word: str, x: float, y: float, bw: float, bh: float, ascent: float = 0.0
               ) -> Tuple[float, float, float]:
    """(left, top, line side 0 | 0.5 | 1) of a words block bw x bh whose ``word`` point is (x, y); baseline words
    put the first line's baseline at y (``ascent`` = top of the block to that baseline). Same rule as scene text."""
    fx, fy = C.VISUAL_ANCHORS[word]
    left = x - fx * bw
    top = y - ascent if fy is None else y - fy * bh
    return left, top, fx


def line_x(left: float, bw: float, lw: float, side: float) -> float:
    """x of one line of width lw inside a block (lines align to the anchor's side)."""
    return left + side * (bw - lw)


def _pct(v: float) -> str:
    return f"{round(float(v) * 100.0, 4):g}%"


def _isnum(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _look_v1(p: Any) -> Any:
    """Old ken_burns end {zoom, x, y (0-1 pan of the zoomed view)} -> look-at point as percent of the picture."""
    if not isinstance(p, dict):
        return p
    out = dict(p)
    z = float(p.get("zoom") or 1.0) if _isnum(p.get("zoom")) else 1.0
    z = max(1.0, z)
    for k in ("x", "y"):
        if _isnum(p.get(k)):
            out[k] = _pct(float(p[k]) * (1.0 - 1.0 / z) + 0.5 / z)
    return out


def _visual_v1(vis: Any) -> Any:
    if not isinstance(vis, dict):
        return vis
    if isinstance(vis.get("scene"), dict) or vis.get("recipe") in ("cutout", "annotate") + U._LAYOUT_RECIPES \
            or "elements" in vis or "layers" in vis:
        return U.upgrade_visual(vis)
    return vis


def upgrade(raw: Any) -> Any:
    """A stored edit list from before units 2 in this convention (same picture), with ``units: 2``: picture clips'
    x, y (fractions, top-left) -> "NN%", scale (clip width / frame width) -> w "NN%" (x or y alone without scale ->
    w "100%", as drawn before), crop fractions -> "NN%" of the source, ken_burns pan fractions -> look-at "NN%",
    inline visuals through units.upgrade_visual; text clips: title x = line left edge, y = block centre -> anchor
    left (x alone) / centre (y alone); lower_third x, y = box top-left -> anchor top_left; caption (x was ignored)
    -> y "NN%" of its centre, anchor centre. Lists already at units 2 come back unchanged."""
    if not isinstance(raw, dict) or U.version(raw) >= C.VISUAL_UNITS_VERSION:
        return raw
    out = copy.deepcopy(raw)
    from src.video.spec import _KIND_ALIASES, _fold
    for ti, tr in enumerate(out.get("tracks") or []):
        if not isinstance(tr, dict):
            continue
        kind = str(tr.get("kind") or tr.get("type") or "").strip().lower()
        kind = _KIND_ALIASES.get(kind, kind)
        clips = tr.get("clips")
        if not isinstance(clips, list):
            continue
        new = []
        for c in clips:
            if not isinstance(c, dict):
                new.append(c)
                continue
            c = _fold(c)
            if kind in ("video", "image", "animation"):
                _clip_v1(c)
            elif kind == "text":
                _text_v1(c)
            new.append(c)
        tr["clips"] = new
    out["units"] = C.VISUAL_UNITS_VERSION
    return out


def _clip_v1(c: Dict[str, Any]) -> None:
    moved = _isnum(c.get("x")) or _isnum(c.get("y"))
    for k in ("x", "y"):
        if _isnum(c.get(k)):
            c[k] = _pct(c[k])
    if _isnum(c.get("scale")):
        c["w"] = _pct(c.pop("scale"))
    elif moved and c.get("w") is None:
        c["w"] = "100%"
    if isinstance(c.get("crop"), dict):
        c["crop"] = {k: (_pct(v) if _isnum(v) else v) for k, v in c["crop"].items()}
    kb = c.get("ken_burns")
    if isinstance(kb, dict):
        c["ken_burns"] = {k: (_look_v1(v) if k in ("from", "to") else v) for k, v in kb.items()}
    if isinstance(c.get("visual"), dict):
        c["visual"] = _visual_v1(c["visual"])


def _text_v1(c: Dict[str, Any]) -> None:
    style = str(c.get("style") or "title").strip().lower().replace(" ", "_").replace("-", "_")
    style = {"lower": "lower_third", "lowerthird": "lower_third", "subtitle": "caption"}.get(style, style)
    hx, hy = _isnum(c.get("x")), _isnum(c.get("y"))
    if style == "caption":
        c.pop("x", None)
        if hy:
            c["y"] = _pct(c["y"])
            c["anchor"] = "centre"
        return
    for k in ("x", "y"):
        if _isnum(c.get(k)):
            c[k] = _pct(c[k])
    if style == "lower_third":
        if hx or hy:
            c["anchor"] = "top_left"
        return
    if hx:
        c["anchor"] = "left"
    elif hy:
        c["anchor"] = "centre"


def board_clip(block: Dict[str, Any], board: Frame, frame: Frame) -> Dict[str, Any]:
    """Placement keys of a video clip standing for a storyboard block (board px -> authoring px; rotation kept);
    {} for a block that covers the board (the clip fills the frame by fit)."""
    BW, BH = float(board[0]), float(board[1])
    kx, ky = float(frame[0]) / BW, float(frame[1]) / BH
    w = U.length(block.get("w") or 0, "x", board)
    h = U.length(block.get("h") or 0, "y", board)
    word = U.anchor(block.get("anchor"))
    fx, fy = U.anchor_frac(word)
    x = U.position(block.get("x") or 0, "x", board, box=w, anchor_frac=fx)
    y = U.position(block.get("y") or 0, "y", board, box=h, anchor_frac=fy)
    left, top = x - fx * w, y - fy * h
    rot = float(_num(block.get("rotation", block.get("rotate"))) or 0.0)
    if w >= BW * 0.95 and h >= BH * 0.95 and abs(left) < BW * 0.03 and abs(top) < BH * 0.03 and not rot:
        return {}
    out: Dict[str, Any] = {"x": round(left * kx, 1), "y": round(top * ky, 1), "w": round(max(w, 1.0) * kx, 1),
                           "h": round(max(h, 1.0) * ky, 1)}
    if rot:
        out["rotate"] = rot
        o = board_origin(block.get("origin"), kx, ky)
        if o is not None:
            out["origin"] = o
    z = block.get("z")
    if isinstance(z, str) and U._snake(z) == C.VISUAL_Z_GROUND:
        z = round(top + h, 1)
    if z not in (None, ""):
        out["z"] = float(z)
    return out


def board_origin(o: Any, kx: float, ky: float) -> Any:
    """A storyboard block's stored origin (an anchor word, [x, y] board px, {anchor, dx, dy}) as a clip origin in
    the authoring frame (None: the box centre)."""
    if o in (None, ""):
        return None
    if isinstance(o, (list, tuple)) and len(o) == 2:
        return [round(float(o[0]) * kx, 1), round(float(o[1]) * ky, 1)]
    if isinstance(o, dict):
        return {"anchor": o.get("anchor") or "centre", "dx": round(float(o.get("dx") or 0) * kx, 1),
                "dy": round(float(o.get("dy") or 0) * ky, 1)}
    return o


def clip_box_on_board(c: Dict[str, Any], src: Sequence[float], frame: Frame, board: Frame
                      ) -> Tuple[float, float, float, float, float]:
    """A picture clip's (left, top, w, h, rotate) in board px (no placement = the whole board)."""
    if not has_place(c):
        return 0.0, 0.0, float(board[0]), float(board[1]), 0.0
    b = clip_box(c, src, frame)
    kx, ky = float(board[0]) / float(frame[0]), float(board[1]) / float(frame[1])
    left, top = b["cx"] - b["w"] / 2.0, b["cy"] - b["h"] / 2.0
    return left * kx, top * ky, b["w"] * kx, b["h"] * ky, b["rotate"]
