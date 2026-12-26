"""edit_video edit list: validation (path-named, repair-friendly errors), normalisation and clip timing. The
stored edit list is the normalised form (clip ids filled, aliases folded); numbers stay as given.

Shape::

    {"title": str, "preset": yt_1080p30|yt_1080p60|4k30|shorts_1080x1920, "format": mp4|webm,
     "background": "#000000", "loudness": true | {"target": -14} | false, "chapters": [{"t", "title"}],
     "tracks": [{"kind": video|image|animation|text|audio, "name", "muted", "hidden", "locked", "clips": [...]}]}

Track order = layers: later visual tracks draw over earlier ones (reorder tracks to restack; ``hidden``
leaves a track's picture out, its sound stays; ``locked`` only stops edits in the timeline window); a clip's
``z`` orders the clips of its own track that overlap (higher in front; ties keep list order). Times in
seconds. Placement: the shared convention (src/video/placement.py, units.py): px of the authoring frame
(1920 x 1080, portrait 1080 x 1920), "NN%", words; ``anchor``; ``scale``; ``rotate`` + = clockwise; no
placement key = fit the whole frame. Stored lists carry ``"units": 2``; older ones convert once
(placement.upgrade).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals import units as U
from src.video import placement as P

ERRORS_MAX = 12
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_COLOUR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

EXAMPLE = {
    "title": "Launch teaser", "preset": "yt_1080p30",
    "tracks": [
        {"kind": "video", "clips": [{"src": "/workspace/clip.mp4", "in": 2, "out": 12},
                                    {"src": "gallery:<id>", "in": 0, "out": 8,
                                     "transition": {"type": "crossfade", "duration": 0.5}}]},
        {"kind": "text", "clips": [{"text": "Launch day", "style": "title", "start": 0, "duration": 3}]},
        {"kind": "audio", "clips": [{"narration": "Here is what changed.", "start": 1},
                                    {"src": "/workspace/music.mp3", "start": 0, "volume": 0.4, "duck": True}]},
    ],
}

_COMMON = {"id", "start", "duration", "fade_in", "fade_out", "transition", "label"}
_VISUAL = {"fit", "opacity", "crop", "effects", "z", *P.PLACE_KEYS}
# Stacking relations inside the track; align / valign kept to be refused (use anchor)
_ORDER = {"above", "below", "front", "back", "align", "valign"}
_KIND_KEYS = {
    "video": _COMMON | _VISUAL | _ORDER | {"src", "in", "out", "speed", "volume", "volume_keys", "mute", "voice"},
    "image": _COMMON | _VISUAL | _ORDER | {"src", "ken_burns"},
    "animation": _COMMON | _VISUAL | _ORDER | {"src", "visual", "loop"},
    "text": _COMMON | _ORDER | {"text", "subtitle", "style", "x", "y", "anchor", "w", "z", "size", "font", "theme",
                                "scale", "scale_x", "scale_y", "rotate", "origin"},
    "audio": _COMMON | {"src", "narration", "voice_name", "in", "out", "speed", "volume", "volume_keys", "duck",
                        "voice", "captions", "caption_style", "caption_font"},
}
# A narration clip is spoken text: source seconds and speed do not apply to it
_NARRATION_KEYS = _KIND_KEYS["audio"] - {"src", "in", "out", "speed"}
_TOP_KEYS = {"title", "preset", "format", "background", "loudness", "duration", "chapters", "tracks", "clips",
             "markers", "units"}
_TRACK_KEYS = {"kind", "type", "name", "muted", "hidden", "locked", "clips", "auto"}
_ALIASES = {"trim_in": "in", "trim_out": "out", "source": "src", "path": "src", "file": "src", "length": "duration",
            "kenburns": "ken_burns", "ken": "ken_burns", "pan_zoom": "ken_burns", "transition_in": "transition",
            "tts": "narration", "say": "narration", "keys": "volume_keys", "ducking": "duck", "voice_id": "voice_name",
            "rotation": "rotate", "angle": "rotate", "pivot": "origin"}
_KIND_ALIASES = {"music": "audio", "sfx": "audio", "narration": "audio", "voice": "audio", "titles": "text",
                 "captions": "text", "overlay": "animation", "visual": "animation", "images": "image",
                 "photo": "image", "clip": "video", "videos": "video"}


class VideoError(ValueError):
    """Invalid edit list; message is model-facing (errors + reference + example)."""

    head = "Edit list not accepted"

    def __init__(self, errors: List[str] | str, *, head: str = ""):
        self.errors = [errors] if isinstance(errors, str) else list(errors)
        if head:
            self.head = head
        super().__init__(self.text())

    def text(self) -> str:
        lines = self.errors[:ERRORS_MAX]
        more = len(self.errors) - len(lines)
        head = f"{self.head}:\n- " + "\n- ".join(lines)
        if more > 0:
            head += f"\n- ... {more} more"
        return head + "\nEvery field: edit_video action=help."


def unknown_key(key: str, options, where: str) -> str:
    """"<where>.<key>: not a field here; did you mean 'x'? (fields: ...)"."""
    from src.gallery.visuals.words import close
    opts = sorted(o for o in options if not str(o).startswith("_"))
    return f"{where + '.' if where else ''}{key}: not a field here{close(key, opts, 0.6)} (fields: {', '.join(opts)})"


def reference() -> str:
    presets = ", ".join(f"{k} ({w}x{h} {f} fps)" for k, (w, h, f) in C.VIDEO_PRESETS.items())
    return ("Reference: preset " + presets + "; format mp4|webm; tracks[] {kind video|image|animation|text|audio, "
            "name, muted, hidden (picture not drawn), locked (timeline window), clips[]}: tracks are the layers, "
            "later visual tracks draw over earlier ones (move a track to restack); unknown keys are errors (clip fields flat: {\"visual\": {...}, \"duration\": 8}, never {\"animation\": {...}}); times in seconds; clip start defaults to the end of the clip before it on its track. "
            "Placement (video / image / animation clips): px of the authoring frame 1920x1080 (shorts 1080x1920; export "
            "scales it, 4k30 = x2), \"NN%\" of the frame or words (x left_edge|left|centre|right|right_edge, y "
            "top_edge|top|middle|bottom|bottom_edge, offscreen_left|right|top|bottom); x, y = the clip's anchor point "
            "(anchor top_left default, top, top_right, left, centre, right, bottom_left, bottom, bottom_right, "
            "baseline_left, baseline, baseline_right: baseline = the bottom of a picture, the first line's baseline "
            "of text); a "
            "missing x or y centres that axis; w, h sizes (px, \"NN%\", full|half|third|quarter...; one alone keeps "
            "the picture's aspect; both = that box, fit cover|contain|stretch); no x, y, w, h, scale, rotate = fill "
            "the frame by fit contain|cover; scale multiplier about the pivot (negative mirrors), scale_x, scale_y; "
            "rotate degrees, + = clockwise, about the box centre (origin: an anchor word, \"xy\", [x, y] or "
            "{anchor, dx, dy}); opacity 0-1; z orders overlapping clips inside their track (higher in front; same z: "
            "above / below a clip id of the track, then list order; front / back = top / bottom of the track; the "
            "result's stacking line gives the order). No bare "
            "0-1 fractions: 0.5 is half a pixel. video: src, in, out, speed, crop{x,y,w,h} (about the source: a "
            "number = source px, \"NN%\" of the source), volume, volume_keys [[t, v]], mute, voice. image: src, "
            "duration, ken_burns {from: {zoom 1-5, x, y}, to: {...}} (x, y = the point looked at: source px or "
            "\"NN%\", default 50%) or true (with x / y / w / h the moving view keeps the picture's aspect). animation: visual "
            "{tool: make_graphic | draw_custom | animate_puppets, ...that tool's args} (tool required, e.g. {tool: "
            "draw_custom, scene: {...}}) or src (gallery id of an animated visual, a /workspace/... "
            ".webp / .gif / .png, or a video file, played without its sound), duration, loop; an animated image on "
            "an image / video track plays its frames too; an engine scene keeps its own background (alpha only "
            "over picture on a lower track); its "
            "crop is in px of its own picture (an inline scene's width x height). video / image / animation clips: effects [names or {kind, ...}] (draw_custom "
            "about=effects; blur, motion_blur, chromatic, vignette, grain, sharpen, grade, curves, levels, hue_sat, "
            "pixelate, posterise, ink, scanlines, letterbox, flicker, film run as video filters; a saved stack by name). text: text, subtitle, style title|lower_third|caption, x, y = the anchor point of the words' block "
            "(defaults: title centre, 28% anchor centre; lower_third 6%, 76% anchor top_left (the plate); caption "
            "centre, 86% anchor centre; lines align to the anchor's side; align / valign are not keys), anchor, w (wrap "
            "width; a caption shows 2 lines), size (px), scale / scale_x / scale_y / rotate / origin as picture clips "
            "(pivot default the words' block centre), z, "
            "duration, font (Visuals font id, default the Visuals setting), theme dark|light|app. "
            "audio: src (in, out, speed) or narration (spoken text, cut to the clip's duration; it captions itself, "
            "captions false turns that off: caption text clips are for lines with no voice), volume, volume_keys, "
            "duck (lower under narration / voice clips). Video / audio clips: out (source end) or duration, not "
            "both. Any clip: fade_in, fade_out, transition "
            "{type cut|fade|crossfade|wipe, duration} into the clip before it (crossfade needs the two to "
            "overlap by its duration; fade and crossfade fade the sound too; wipe is picture only). Times (start, chapters t, duration) may be {beat: n} / {marker: label}; a "
            "clip's duration as a reference is where it ends, volume_keys t count from the clip's start; in, out "
            "and fades are lengths (seconds only). src: /workspace/... path in this chat's or project's folder, "
            "gallery:<id> (action media lists ids), or sfx:<name> (audio). Axes and units on every "
            "surface: draw_custom about=coordinates. Example: " + json.dumps(EXAMPLE))


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    if isinstance(v, str):
        s = v.strip()
        m = re.match(r"^(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)$", s)
        if m:
            h, mi, se = m.groups()
            return int(h or 0) * 3600 + int(mi) * 60 + float(se)
        try:
            f = float(s.rstrip("s"))
        except ValueError:
            return None
        return f if math.isfinite(f) else None
    return None


class _Check:
    def __init__(self):
        self.errors: List[str] = []
        self.notes: List[str] = []

    def err(self, where: str, msg: str) -> None:
        self.errors.append(f"{where}: {msg}")

    def num(self, d: Dict[str, Any], key: str, where: str, *, lo: float = None, hi: float = None,
            default: Any = None) -> Optional[float]:
        if d.get(key) in (None, ""):
            return default
        v = _num(d[key])
        if v is None:
            self.err(f"{where}.{key}", f"needs a number, got {json.dumps(d[key])[:40]}")
            return default
        if lo is not None and v < lo or hi is not None and v > hi:
            self.err(f"{where}.{key}", f"{v:g} is out of range {lo:g}..{hi:g}")
            return default
        d[key] = v
        return v


def _fold(d: Dict[str, Any]) -> Dict[str, Any]:
    out = {}
    for k, v in d.items():
        k2 = re.sub(r"(?<!^)(?=[A-Z])", "_", str(k)).lower()
        out[_ALIASES.get(k2, k2)] = v
    return out


def _transition(chk: _Check, raw: Any, where: str) -> Optional[Dict[str, Any]]:
    if raw in (None, "", False):
        return None
    if isinstance(raw, str):
        raw = {"type": raw}
    if not isinstance(raw, dict):
        chk.err(where, 'give {"type": "crossfade", "duration": 0.5} or a type name')
        return None
    t = str(raw.get("type") or raw.get("kind") or "fade").strip().lower()
    t = {"dissolve": "crossfade", "xfade": "crossfade", "slide": "wipe", "fade_black": "fade"}.get(t, t)
    if t not in C.VIDEO_TRANSITIONS:
        chk.err(where + ".type", f"{t!r} is not one of {', '.join(C.VIDEO_TRANSITIONS)}")
        return None
    out = {"type": t, "duration": 0.0 if t == "cut" else 0.5}
    if t != "cut":
        d = chk.num(dict(raw), "duration", where, lo=0.04, hi=C.VIDEO_TRANSITION_MAX_SECONDS)
        if d is not None:
            out["duration"] = d
    return out


def _keys(chk: _Check, raw: Any, where: str) -> Optional[List[List[float]]]:
    if raw in (None, "", []):
        return None
    if not isinstance(raw, list):
        chk.err(where, "give [[t, volume], ...] (t from the clip's start)")
        return None
    out = []
    for i, k in enumerate(raw):
        if isinstance(k, dict):
            k = [k.get("t"), k.get("v", k.get("volume"))]
        if not isinstance(k, (list, tuple)) or len(k) < 2 or _num(k[0]) is None or _num(k[1]) is None:
            chk.err(f"{where}[{i}]", "give [t, volume]")
            continue
        t, v = _num(k[0]), _num(k[1])
        if t < 0 or not 0 <= v <= C.VIDEO_VOLUME_MAX:
            chk.err(f"{where}[{i}]", f"t >= 0 and volume 0..{C.VIDEO_VOLUME_MAX:g}")
            continue
        out.append([t, v])
    out.sort(key=lambda k: k[0])
    return out or None


def _src(chk: _Check, c: Dict[str, Any], where: str) -> None:
    src = c.get("src")
    if isinstance(src, dict):
        src = src.get("id") and f"gallery:{src['id']}" or src.get("path")
    if not isinstance(src, str) or not src.strip():
        chk.err(where + ".src", "give a /workspace/... path or gallery:<id> (action media lists them)")
        return
    src = src.strip()
    if re.fullmatch(r"[0-9a-f]{8}-[0-9a-f-]{27}", src):
        src = "gallery:" + src
    c["src"] = src


def _clip(chk: _Check, kind: str, raw: Any, where: str, used: set,
          frame: Tuple[float, float] = C.VISUAL_FRAME_DEFAULT) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        chk.err(where, "a clip is an object")
        return None
    c = _fold(raw)
    keys = _NARRATION_KEYS if kind == "audio" and c.get("narration") not in (None, "") else _KIND_KEYS[kind]
    for k in sorted(set(c) - keys):
        if kind == "audio" and k in _KIND_KEYS["audio"]:
            chk.err(f"{where}.{k}", "not used on a narration clip (spoken text has no source seconds or speed); "
                                    "give src for a sound file")
            c.pop(k)
            continue
        other = [kd for kd, ks in _KIND_KEYS.items() if k in ks and kd != kind]
        chk.errors.append(unknown_key(k, keys, where) + (f"; {k} is a {' / '.join(other)} clip field" if other else ""))
        c.pop(k)
    cid = str(c.get("id") or "").strip()
    if not cid or not _ID_RE.match(cid) or cid in used:
        n = len(used) + 1
        while f"c{n}" in used:
            n += 1
        if cid:
            chk.notes.append(f"{where}.id: {cid!r} replaced by c{n} (ids are unique, letters / digits / _ -)")
        cid = f"c{n}"
    used.add(cid)
    c["id"] = cid
    chk.num(c, "start", where, lo=0, hi=C.VIDEO_MAX_SECONDS)
    chk.num(c, "duration", where, lo=0.04, hi=C.VIDEO_MAX_SECONDS)
    chk.num(c, "fade_in", where, lo=0, hi=C.VIDEO_TRANSITION_MAX_SECONDS)
    chk.num(c, "fade_out", where, lo=0, hi=C.VIDEO_TRANSITION_MAX_SECONDS)
    tr = _transition(chk, c.get("transition"), where + ".transition")
    if tr is None:
        c.pop("transition", None)
    elif kind == "audio" and tr["type"] == "wipe":
        chk.err(where + ".transition", "wipe moves pictures; a sound takes cut, fade or crossfade")
        c.pop("transition", None)
    else:
        c["transition"] = tr
    if kind in ("video", "image", "animation"):
        chk.num(c, "opacity", where, lo=0.0, hi=1.0)
        P.check_visual(chk, c, where, frame)
        if c.get("effects") not in (None, "", []):
            from src.gallery.visuals import effects as FX
            stack, _layers, errs = FX.clean(c["effects"], where + ".effects", "clip", frame=frame)
            chk.errors += errs
            if not errs:
                _vf, fx_notes = FX.ffmpeg_filters(stack, 1920, 1080, 30)
                chk.notes += [f"{where}.effects: {n}" for n in fx_notes]
        else:
            c.pop("effects", None)
    if kind in ("video", "audio"):
        if kind == "video" or not c.get("narration"):
            _src(chk, c, where)
        chk.num(c, "in", where, lo=0, hi=24 * 3600)
        chk.num(c, "out", where, lo=0.04, hi=24 * 3600)
        if _num(c.get("in")) is not None and _num(c.get("out")) is not None and c["out"] <= c["in"]:
            chk.err(where, f"out ({c['out']:g}) must be after in ({c['in']:g})")
        if c.get("out") not in (None, "") and c.get("duration") not in (None, ""):
            chk.err(where, "give out (where the clip ends in the source, seconds) or duration (its length on the "
                           "timeline), not both")
        chk.num(c, "speed", where, lo=C.VIDEO_SPEED_RANGE[0], hi=C.VIDEO_SPEED_RANGE[1])
        chk.num(c, "volume", where, lo=0, hi=C.VIDEO_VOLUME_MAX)
        keys = _keys(chk, c.get("volume_keys"), where + ".volume_keys")
        if keys is None:
            c.pop("volume_keys", None)
        else:
            c["volume_keys"] = keys
    if kind == "audio" and c.get("narration") not in (None, ""):
        text = " ".join(str(c["narration"]).split())
        if not text:
            chk.err(where + ".narration", "spoken text is empty")
        if len(text) > C.TTS_TEXT_MAX_CHARS:
            chk.err(where + ".narration", f"{len(text)} characters; at most {C.TTS_TEXT_MAX_CHARS} a clip "
                                          "(split the text over several narration clips)")
        c["narration"] = text[:C.TTS_TEXT_MAX_CHARS]
        c.pop("src", None)
        c.setdefault("voice", True)
        c.setdefault("captions", True)
        if c.get("caption_style") not in (None, *C.VIDEO_TEXT_STYLES):
            chk.err(where + ".caption_style", " | ".join(C.VIDEO_TEXT_STYLES))
        _font_id(chk, c, "caption_font", where)
    if kind == "image":
        _src(chk, c, where)
        kb = c.get("ken_burns")
        a, b = {"zoom": 1.0, "x": "50%", "y": "50%"}, {"zoom": 1.15, "x": "50%", "y": "50%"}
        if kb is True:
            c["ken_burns"] = {"from": a, "to": b}
        elif kb in (None, False, ""):
            c.pop("ken_burns", None)
        elif isinstance(kb, dict):
            c["ken_burns"] = {"from": P.check_look(chk, kb.get("from"), where + ".ken_burns.from", a),
                              "to": P.check_look(chk, kb.get("to"), where + ".ken_burns.to", b)}
        else:
            chk.err(where + ".ken_burns", 'true or {"from": {"zoom": 1, "x": "50%", "y": "50%"}, "to": {...}} '
                                          '(x, y = the point looked at: source px or "NN%")')
    if kind == "animation":
        if c.get("visual") in (None, "", {}):
            if isinstance(raw.get("animation"), dict) and not c.get("src"):
                chk.err(where, 'clip fields are flat: {"visual": {"tool": "draw_custom", ...its args}, "duration": 8}, '
                        'not {"animation": {"visual": ...}} (the track\'s kind already says animation)')
                return None
            if not c.get("src"):
                chk.err(where, 'an animation clip needs visual (a make tool and its args, e.g. {"tool": '
                        '"animate_puppets", "recipe": "cutout", ...}) or src (gallery:<id> of an animated visual, or a '
                        "/workspace/... .webp / .gif or video file)")
                return None
            _src(chk, c, where)
        else:
            vis = c["visual"]
            if isinstance(vis, str):
                try:
                    vis = json.loads(vis)
                except ValueError:
                    vis = None
            from src.tools.impl.visual_tools import clip_visual_error
            bad = clip_visual_error(vis)
            if bad:
                field, _sep, fix = bad.partition(": ")
                chk.err(f"{where}.{field}", fix)
            else:
                c["visual"] = vis
                c.pop("src", None)
        c["loop"] = bool(c.get("loop", False))
    if kind == "text":
        text = str(c.get("text") or "").strip()
        if not text:
            chk.err(where + ".text", "a text clip needs text")
        c["text"] = text[:300]
        if c.get("subtitle"):
            c["subtitle"] = str(c["subtitle"]).strip()[:200]
        style = str(c.get("style") or "title").strip().lower().replace(" ", "_").replace("-", "_")
        style = {"lower": "lower_third", "lowerthird": "lower_third", "subtitle": "caption"}.get(style, style)
        if style not in C.VIDEO_TEXT_STYLES:
            chk.err(where + ".style", " | ".join(C.VIDEO_TEXT_STYLES))
        c["style"] = style
        P.check_text(chk, c, where, frame)
        chk.num(c, "size", where, lo=8, hi=400)
        chk.num(c, "z", where, lo=-1e6, hi=1e6)
        for k in ("font", "theme"):
            if c.get(k) not in (None, ""):
                c[k] = str(c[k]).strip()[:40]
        _font_id(chk, c, "font", where)
        if c.get("theme") not in (None, "dark", "light", "app"):
            chk.err(where + ".theme", "dark, light or app (default: the Visuals setting)")
    for flag in ("mute", "voice", "duck", "captions"):
        if flag in c:
            c[flag] = bool(c[flag])
    return c


def _font_id(chk, c: Dict[str, Any], key: str, where: str) -> None:
    """A text clip's ``font`` / narration ``caption_font`` is a Visuals font id (was: an unknown name fell back to
    the Visuals setting without a word)."""
    from src.gallery.visuals import defaults as VD
    from src.gallery.visuals.words import close
    v = c.get(key)
    if v in (None, "") or VD.font_family(v) is not None:
        return
    ids = ("theme", *VD.T.CSS_FAMILY)
    chk.err(f"{where}.{key}", f"{v!r} is no Visuals font{close(str(v), ids, 0.6)}; one of {', '.join(ids)}")


def validate(raw: Any) -> Tuple[Dict[str, Any], List[str]]:
    """(normalised edit list, notes); raises VideoError listing every problem."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as exc:
            raise VideoError(f"the edit list is not valid JSON ({exc.msg} at char {exc.pos})")
    if not isinstance(raw, dict):
        raise VideoError('the edit list is an object like {"preset": "yt_1080p30", "tracks": [...]}')
    if len(json.dumps(raw, ensure_ascii=False)) > C.VIDEO_MAX_SPEC_BYTES:
        raise VideoError(f"the edit list is over {C.VIDEO_MAX_SPEC_BYTES // 1024} KB")
    chk = _Check()
    if "units" in raw and U.version(raw) < C.VISUAL_UNITS_VERSION:
        raw = P.upgrade(raw)
    spec = _fold(copy.deepcopy(raw))
    spec.pop("units", None)
    for k in sorted(set(spec) - _TOP_KEYS):
        chk.errors.append(unknown_key(k, _TOP_KEYS - {"units"}, ""))
    from src.video import markers as MK
    spec, marks = MK.pre(spec, chk)
    out: Dict[str, Any] = {"title": " ".join(str(spec.get("title") or "").split())[:120]}
    preset = str(spec.get("preset") or C.VIDEO_DEFAULT_PRESET).strip().lower()
    preset = {"1080p": "yt_1080p30", "1080p30": "yt_1080p30", "1080p60": "yt_1080p60", "4k": "4k30",
              "shorts": "shorts_1080x1920", "vertical": "shorts_1080x1920"}.get(preset, preset)
    if preset not in C.VIDEO_PRESETS:
        chk.err("preset", f"{preset!r} is not one of {', '.join(C.VIDEO_PRESETS)}")
        preset = C.VIDEO_DEFAULT_PRESET
    out["preset"] = preset
    frame = P.frame_of(preset)
    fmt = str(spec.get("format") or "mp4").strip().lower().lstrip(".")
    if fmt not in C.VIDEO_FORMATS:
        chk.err("format", "mp4 (h264 / aac) or webm (vp9 / opus)")
        fmt = "mp4"
    out["format"] = fmt
    bg = str(spec.get("background") or "#000000").strip()
    if not _COLOUR_RE.match(bg):
        chk.err("background", "a #rrggbb colour")
        bg = "#000000"
    out["background"] = bg.lower()
    loud = spec.get("loudness", False)
    if isinstance(loud, dict):
        t = chk.num(dict(loud), "target", "loudness", lo=-40, hi=-5, default=C.VIDEO_LOUDNESS_TARGET)
        out["loudness"] = {"target": t}
    elif loud:
        out["loudness"] = {"target": C.VIDEO_LOUDNESS_TARGET}
    if spec.get("duration") not in (None, ""):
        out["duration"] = chk.num(spec, "duration", "", lo=0.1, hi=C.VIDEO_MAX_SECONDS)
    chapters = spec.get("chapters")
    if chapters not in (None, "", []):
        if not isinstance(chapters, list):
            chk.err("chapters", '[{"t": 0, "title": "Intro"}, ...]')
        else:
            got = []
            for i, ch in enumerate(chapters):
                if not isinstance(ch, dict) or _num(ch.get("t", ch.get("start"))) is None or not ch.get("title"):
                    chk.err(f"chapters[{i}]", '{"t": seconds, "title": "..."}')
                    continue
                got.append({"t": _num(ch.get("t", ch.get("start"))), "title": str(ch["title"]).strip()[:100]})
            out["chapters"] = sorted(got, key=lambda c: c["t"])
    tracks = spec.get("tracks")
    if tracks is None and isinstance(spec.get("clips"), list):
        tracks = [{"kind": c.get("kind", "video"), "clips": [c]} for c in spec["clips"] if isinstance(c, dict)]
    if not isinstance(tracks, list):
        chk.err("tracks", "a list of tracks, each {kind, clips}")
        tracks = []
    if len(tracks) > C.VIDEO_MAX_TRACKS:
        chk.err("tracks", f"at most {C.VIDEO_MAX_TRACKS} tracks")
        tracks = tracks[:C.VIDEO_MAX_TRACKS]
    used: set = set()
    n_clips = 0
    out["tracks"] = []
    for ti, tr in enumerate(tracks):
        where = f"tracks[{ti}]"
        if not isinstance(tr, dict):
            chk.err(where, "a track is {kind, clips}")
            continue
        tr = _fold(tr)
        for k in sorted(set(tr) - _TRACK_KEYS):
            chk.errors.append(unknown_key(k, _TRACK_KEYS - {"type", "auto"}, where))
        kind = str(tr.get("kind") or tr.get("type") or "").strip().lower()
        kind = _KIND_ALIASES.get(kind, kind)
        if kind not in C.VIDEO_TRACK_KINDS:
            chk.err(where + ".kind", f"{kind!r} is not one of {', '.join(C.VIDEO_TRACK_KINDS)}")
            continue
        clips = tr.get("clips") or []
        if not isinstance(clips, list):
            chk.err(where + ".clips", "a list of clips")
            clips = []
        n_clips += len(clips)
        track = {"kind": kind, "clips": []}
        if tr.get("name"):
            track["name"] = str(tr["name"]).strip()[:40]
        if tr.get("muted"):
            track["muted"] = True
        for k in ("hidden", "locked"):
            if tr.get(k) is True:
                track[k] = True
        for ci, raw_clip in enumerate(clips):
            c = _clip(chk, kind, raw_clip, f"{where}.clips[{ci}]", used, frame)
            if c is not None:
                track["clips"].append(c)
        out["tracks"].append(track)
    for ti, track in enumerate(out["tracks"]):
        _check_order(chk, track, f"tracks[{ti}]")
    line = "" if chk.errors else stacking_line(out)
    if line:
        chk.notes.append(line)
    if not chk.errors:
        chk.notes += tie_notes(out, frame)
    if marks:
        out["markers"] = marks
    chk.notes += MK.add_scene_sounds(out, marks)
    if n_clips > C.VIDEO_MAX_CLIPS:
        chk.err("tracks", f"{n_clips} clips; at most {C.VIDEO_MAX_CLIPS}")
    if not chk.errors:
        placed = place(out, {})
        total = placed["duration"]
        if total > C.VIDEO_MAX_SECONDS:
            chk.err("tracks", f"the timeline runs {total / 60:.1f} min; at most {C.VIDEO_MAX_SECONDS // 60} min")
        _check_crossfades(chk, placed)
        chk.notes += caption_clash_notes(placed)
    if chk.errors:
        raise VideoError(chk.errors)
    out["units"] = C.VISUAL_UNITS_VERSION
    return out, chk.notes


_RELS = ("above", "below", "front", "back")


def _check_order(chk: _Check, track: Dict[str, Any], where: str) -> None:
    """Stacking relations of a track's clips: above / below a clip id of the same track, front / back = the top /
    bottom of the track; a fixed z that contradicts one is refused (as scene)."""
    from src.gallery.visuals import layering as LY
    clips = track["clips"]
    ids = {c["id"]: i for i, c in enumerate(clips)}
    target: Dict[int, Tuple[str, int]] = {}
    items = []
    for i, c in enumerate(clips):
        w = f"{where}.clips[{i}]"
        for how in ("above", "below"):
            if c.get(how) in (None, ""):
                c.pop(how, None)
                continue
            ref = str(c[how]).strip()
            if ref not in ids or ids[ref] == i:
                chk.err(f"{w}.{how}", f"{ref!r} is not another clip id on this track (ids: "
                                      f"{', '.join(k for k in ids if ids[k] != i) or 'none'}); tracks are the "
                                      "layers: move the clip to another track to cross")
                c.pop(how)
                continue
            if i in target:
                chk.err(w, "give one of above / below")
                continue
            c[how] = ref
            target[i] = (how, ids[ref])
        for end in ("front", "back"):
            if end in c:
                if c[end] is True:
                    continue
                c.pop(end)
        if c.get("front") and c.get("back"):
            chk.err(w, "front or back, not both")
        z = c.get("z")
        items.append({"where": w, "id": c["id"], "z": float(z) if isinstance(z, (int, float)) else None,
                      "front": c.get("front") is True, "back": c.get("back") is True})
    errs: List[str] = []
    LY._z_conflicts(items, target, {i: "track" for i in range(len(items))}, errs)
    chk.errors += errs


def track_order(clips: List[Dict[str, Any]]) -> List[Tuple[int, Dict[str, Any]]]:
    """(index, clip) of a track back to front: z (higher in front, none = 0), then above / below, then list order;
    front / back = the top / bottom among equal z."""
    seq = list(range(len(clips)))
    for end in ("back", "front"):
        for i in [i for i in seq if clips[i].get(end) is True]:
            seq.remove(i)
            seq.insert(0 if end == "back" else len(seq), i)
    ids = {c.get("id"): i for i, c in enumerate(clips)}
    for i, c in enumerate(clips):
        for how in ("above", "below"):
            t = ids.get(c.get(how))
            if t is None or t == i:
                continue
            seq.remove(i)
            k = seq.index(t)
            seq.insert(k + 1 if how == "above" else k, i)
    rank = {i: n for n, i in enumerate(seq)}
    return sorted(((i, clips[i]) for i in range(len(clips))),
                  key=lambda ic: (float(ic[1].get("z") or 0.0), rank[ic[0]]))


def stacking_line(spec: Dict[str, Any]) -> str:
    """"stacking (back to front): <track>: c1 (z 1), c2; <track>: ..." when the order is not plain (a z or relation
    is set, or more than one picture track draws)."""
    vis = [t for t in spec.get("tracks") or [] if t.get("kind") != "audio" and not t.get("hidden") and t["clips"]]
    if not vis:
        return ""
    if len(vis) < 2 and not any(c.get(k) not in (None, "", False) for t in vis for c in t["clips"]
                                for k in ("z", *_RELS)):
        return ""
    parts = []
    for n, t in enumerate(vis, 1):
        name = t.get("name") or f"{t['kind']} track {n}"
        row = [c["id"] + (f" (z {float(c['z']):g})" if c.get("z") not in (None, "") else "")
               for _i, c in track_order(t["clips"])]
        parts.append(f"{name}: {', '.join(row)}")
    return "stacking (back to front): " + "; ".join(parts)


def tie_notes(spec: Dict[str, Any], frame: Tuple[float, float]) -> List[str]:
    """Picture clips of one track that overlap in time and on screen with the same z (or none) and no above / below
    / front / back: list order decides, so say so (capped). Only clips with a given start and duration
    (others follow each other); a crossfade's overlap is meant. Boxes of placed clips use the frame's aspect
    where the picture's is not known yet."""
    out: List[str] = []
    for n, t in enumerate(spec.get("tracks") or [], 1):
        if t.get("kind") not in ("video", "image", "animation") or t.get("hidden"):
            continue
        rows = []
        for c in t["clips"]:
            st, du = _num(c.get("start")), _num(c.get("duration"))
            if st is None or du is None or any(c.get(k) not in (None, "", False) for k in _RELS):
                continue
            b = P.clip_box(c, frame, frame) if P.has_place(c) else {"left": 0.0, "top": 0.0, "w": frame[0],
                                                                       "h": frame[1]}
            rows.append((c, st, st + du, (b["left"], b["top"], b["left"] + b["w"], b["top"] + b["h"])))
        name = t.get("name") or f"{t['kind']} track {n}"
        for i, (a, a0, a1, ab) in enumerate(rows):
            for b, b0, b1, bb in rows[i + 1:]:
                if float(a.get("z") or 0) != float(b.get("z") or 0) or min(a1, b1) - max(a0, b0) <= 1e-3:
                    continue
                if (b.get("transition") or {}).get("type") == "crossfade":
                    continue
                if min(ab[2], bb[2]) - max(ab[0], bb[0]) > 0.5 and min(ab[3], bb[3]) - max(ab[1], bb[1]) > 0.5:
                    z = float(a.get("z") or 0)
                    zs = f"the same z ({z:g})" if z else "no z on either"
                    out.append(f"{a['id']} and {b['id']} overlap in {name} with {zs}; list order put {b['id']} "
                               "in front. Give them different z values.")
    if len(out) > C.VISUAL_TIE_MAX_NOTES:
        out = out[:C.VISUAL_TIE_MAX_NOTES] + [f"... {len(out) - C.VISUAL_TIE_MAX_NOTES} more overlapping pairs "
                                              "decided by list order"]
    return out


def _check_crossfades(chk: _Check, placed: Dict[str, Any]) -> None:
    for ti, tr in enumerate(placed["tracks"]):
        prev = None
        for ci, c in enumerate(tr["clips"]):
            t = c.get("transition") or {}
            if t.get("type") == "crossfade":
                if prev is None:
                    chk.err(f"tracks[{ti}].clips[{ci}].transition", "crossfade needs a clip before it on the track")
                elif prev["end"] < c["start"] + t["duration"] - 1e-6 and not c.get("_auto_start"):
                    want = max(0.0, prev["end"] - t["duration"])
                    chk.err(f"tracks[{ti}].clips[{ci}].start",
                            f"crossfade of {t['duration']:g}s needs this clip to start by {want:g} "
                            f"(the clip before ends at {prev['end']:g}); or leave start out")
            prev = c


def caption_clash_notes(placed: Dict[str, Any]) -> List[str]:
    """Caption text clips that show while a narration's own captions do (they share the bottom of the frame; the
    render moves the narration's cue above the caption clip). Narration lengths before render are estimates
    (about 15 characters a second)."""
    caps = [c for t in placed.get("tracks") or [] if t["kind"] == "text" and not t.get("hidden")
            for c in t["clips"] if c.get("style") == "caption"]
    lines = [c for t in placed.get("tracks") or [] if t["kind"] == "audio" and not t.get("muted")
             for c in t["clips"] if c.get("narration") and c.get("captions", True)]
    out = []
    for n in lines:
        for c in caps:
            a, b = max(n["start"], c["start"]), min(n["end"], c["end"])
            if b - a > 1e-3:
                out.append(f"caption clip {c['id']} shows while narration {n['id']} captions itself "
                           f"(about {a:.1f}-{b:.1f} s): its cue moves above the caption clip; narration already "
                           "captions itself (captions false on it, or drop the caption clip)")
    return out[:C.VISUAL_TIE_MAX_NOTES]


def source_seconds(c: Dict[str, Any], probes: Dict[str, Dict[str, Any]]) -> Optional[float]:
    """Source length used by ``c`` (out - in), from out or the source's probed duration."""
    pin = float(c.get("in") or 0)
    out = c.get("out")
    if out is None:
        dur = (probes.get(c.get("src") or "") or {}).get("duration")
        if dur is None:
            return None
        out = float(dur)
    return max(0.0, float(out) - pin)


def clip_seconds(kind: str, c: Dict[str, Any], probes: Dict[str, Dict[str, Any]]) -> Tuple[float, bool]:
    """(timeline seconds, known). Unknown lengths count VIDEO_DEFAULT_IMAGE_SECONDS until probed."""
    if c.get("duration") is not None:
        return float(c["duration"]), True
    if kind in ("video", "audio"):
        if kind == "audio" and c.get("narration"):
            d = (probes.get("tts:" + c["id"]) or {}).get("duration")
            if d is None:
                return max(1.0, len(c["narration"]) / 15.0), False
            return float(d), True
        src = source_seconds(c, probes)
        if src is None:
            return C.VIDEO_DEFAULT_IMAGE_SECONDS, False
        return src / float(c.get("speed") or 1.0), True
    if kind == "animation":
        vis = c.get("visual") or {}
        scene = vis.get("scene") if isinstance(vis, dict) else None
        d = _num((scene or {}).get("duration")) if isinstance(scene, dict) else None
        d = d or (probes.get("anim:" + c["id"]) or {}).get("duration")
        d = d or (probes.get(c.get("src") or "") or {}).get("duration")
        return (float(d), True) if d else (C.VIDEO_DEFAULT_IMAGE_SECONDS, False)
    return C.VIDEO_DEFAULT_IMAGE_SECONDS, True


def place(spec: Dict[str, Any], probes: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Copy of ``spec`` with start / dur / end on every clip (start defaults to the previous clip's end; a
    crossfade without start overlaps the clip before by its duration) and the total ``duration``."""
    out = copy.deepcopy(spec)
    total = 0.0
    unknown = []
    starts: Dict[str, float] = {}
    for tr in out.get("tracks", []):
        cursor = 0.0
        for c in tr["clips"]:
            dur, known = clip_seconds(tr["kind"], c, probes)
            if not known:
                unknown.append(c["id"])
            start = c.get("start")
            if tr.get("auto") and c.get("clip") in starts:
                start = starts[c["clip"]] + float(c.get("at") or 0.0)
            if start is None:
                t = c.get("transition") or {}
                start = cursor - (t.get("duration", 0) if t.get("type") == "crossfade" and cursor > 0 else 0)
                c["_auto_start"] = True
            c["start"] = round(max(0.0, float(start)), 4)
            c["dur"] = round(dur, 4)
            c["end"] = round(c["start"] + dur, 4)
            starts[c["id"]] = c["start"]
            cursor = c["end"]
            total = max(total, c["end"])
    total = _fit_overlays(out, unknown, total)
    if not spec.get("duration"):
        total, out["trimmed"] = _end_with_picture(out, total)
    out["duration"] = round(float(spec.get("duration") or total), 4)
    out["unknown"] = unknown
    return out


def _fit_overlays(out: Dict[str, Any], unknown: List[str], total: float) -> float:
    """An inline ``visual`` clip over picture on a lower track is an overlay (``_overlay``: default exit fade).
    Without its own duration, the last one on its track ends on the picture under it when it would run past
    that end or stop within VIDEO_OVERLAY_SNAP_SECONDS of it, or when its length is unknown (a still);
    ``_fit`` = that length (a recipe is drawn to it, so its own exit lands there)."""
    below = 0.0
    for tr in out.get("tracks", []):
        if tr["kind"] == "audio":
            continue
        top = below
        for k, c in enumerate(tr["clips"]):
            if tr["kind"] == "animation" and c.get("visual") and below > 0:
                c["_overlay"] = True
                last = k == len(tr["clips"]) - 1
                if c.get("duration") is None and _is_title_card(c["visual"]) and below > c["start"] + 0.04:
                    hold = min(C.VIDEO_OVERLAY_TITLE_HOLD_SECONDS + C.VIDEO_OVERLAY_TITLE_FADE_SECONDS,
                               C.VIDEO_OVERLAY_TITLE_MAX_SHARE * below, below - c["start"])
                    c["dur"], c["end"], c["_fit"], c["_title_hold"] = round(hold, 4), round(c["start"] + hold, 4), \
                        round(hold, 4), True
                    if c["id"] in unknown:
                        unknown.remove(c["id"])
                elif last and c.get("duration") is None and below > c["start"] + 0.04 and (
                        c["id"] in unknown or c["end"] > below - C.VIDEO_OVERLAY_SNAP_SECONDS):
                    c["dur"] = round(below - c["start"], 4)
                    c["end"] = round(below, 4)
                    c["_fit"] = c["dur"]
                    if c["id"] in unknown:
                        unknown.remove(c["id"])
            top = max(top, c["end"])
        below = top
    ends = [c["end"] for tr in out.get("tracks", []) for c in tr["clips"]]
    return max(ends) if ends else total


def _is_title_card(vis: Any) -> bool:
    """Inline visual is the title_card block (any alias)."""
    if not isinstance(vis, dict):
        return False
    from src.gallery.visuals.blocks import ALIASES
    name = str(vis.get("recipe") or vis.get("template") or "").strip().lower().replace("-", "_").replace(" ", "_")
    return ALIASES.get(name, name) == "title_card"


def hold_note(placed: Dict[str, Any]) -> str:
    """Result line for overlay title cards given the default hold ("" when none)."""
    held = [c for tr in placed.get("tracks", []) for c in tr["clips"] if c.get("_title_hold")]
    if not held:
        return ""
    return "; ".join(f"Title card {c['id']} holds {c['dur']:.1f} s over the picture (set duration to change)"
                     for c in held)


def _end_with_picture(out: Dict[str, Any], total: float) -> Tuple[float, List[Dict[str, Any]]]:
    """(timeline end, trimmed audio): with any picture clip (video / image / animation / text) the timeline ends
    where the last one ends; audio clips running past it are cut there with a fade-out (was: black tail)."""
    pic = [c["end"] for tr in out.get("tracks", []) if tr["kind"] != "audio" for c in tr["clips"]]
    if not pic or max(pic) >= total - 1e-3:
        return total, []
    end, trimmed = max(pic), []
    for tr in out.get("tracks", []):
        if tr["kind"] != "audio":
            continue
        keep = []
        for c in tr["clips"]:
            if c["end"] <= end + 1e-3:
                keep.append(c)
                continue
            trimmed.append({"id": c["id"], "over": round(c["end"] - end, 2)})
            if c["start"] >= end - 0.05:
                continue
            keep.append(c)
            c["dur"] = round(end - c["start"], 4)
            c["end"] = round(end, 4)
            given = c.get("fade_out")
            c["fade_out"] = min(float(given) if given is not None else C.VIDEO_AUDIO_TAIL_FADE_SECONDS, c["dur"])
            trimmed[-1]["fade"] = round(c["fade_out"], 2)
        tr["clips"] = keep
    return end, trimmed


def trimmed_note(placed: Dict[str, Any]) -> str:
    """Result line for audio cut at the picture's end ("" when none)."""
    cut = placed.get("trimmed") or []
    if not cut:
        return ""
    what = ", ".join(f"{t['id']} runs {t['over']:.1f} s past it" for t in cut)
    fades = {t.get("fade") for t in cut if t.get("fade") is not None}
    how = f"fades out over its last {fades.pop():.1f} s" if len(fades) == 1 else "fades out at the end"
    return (f"The picture ends at {placed['duration']:.1f} s; {what} and {how} (set duration, "
            "in seconds, to make the video longer)")


def size_of(spec: Dict[str, Any], preview: bool = False) -> Tuple[int, int, int]:
    """(width, height, fps) of the render; preview = shorter side VIDEO_PREVIEW_HEIGHT, even sizes."""
    w, h, fps = C.VIDEO_PRESETS[spec.get("preset") or C.VIDEO_DEFAULT_PRESET]
    if preview:
        k = C.VIDEO_PREVIEW_HEIGHT / min(w, h)
        w, h = int(round(w * k / 2)) * 2, int(round(h * k / 2)) * 2
        fps = min(fps, C.VIDEO_PREVIEW_FPS_MAX)
    return w, h, fps


def digest(spec: Dict[str, Any]) -> str:
    """Version hash of an edit list (stable key order)."""
    return hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def chapters_of(placed: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Explicit chapters, else one per title text clip (YouTube wants the first at 0:00)."""
    chs = list(placed.get("chapters") or [])
    if not chs:
        for tr in placed.get("tracks", []):
            if tr["kind"] == "text":
                chs += [{"t": c["start"], "title": c["text"]} for c in tr["clips"] if c.get("style") == "title"]
        chs.sort(key=lambda c: c["t"])
    if chs and chs[0]["t"] > 0:
        chs.insert(0, {"t": 0.0, "title": placed.get("title") or "Start"})
    return chs


def stamp(t: float) -> str:
    """0:00 / 1:02:03 for chapter lines."""
    t = int(round(t))
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def sources(spec: Dict[str, Any]) -> List[str]:
    """Every distinct src the edit list uses."""
    seen: List[str] = []
    for tr in spec.get("tracks", []):
        for c in tr["clips"]:
            s = c.get("src")
            if s and s not in seen:
                seen.append(s)
    return seen
