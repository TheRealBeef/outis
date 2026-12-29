"""Cutout animation (``visual-tool`` recipe ``cutout``): rigged characters from the library playing motion
clips on one story timeline (a beat follows the one above unless started with it or at seconds), compiled to
a plain scene.

One spec, four depths (the level is read from what a call uses; route memory keeps the one that works per model):

  L1  names only: characters (library rigs) + beats {who, do (motion name), to / at (place words or a character),
      start (with_previous; none = after the beat above), wait / length (instant | short | medium | long | very_long),
      speed (slow | normal | fast | very_fast), gap (touch | close | near | far)}, scenery preset. No numbers.
  L2  the same with numbers: start / length / wait seconds, speed / scale multipliers, at / to x or [x, y],
      params {stride, bounce, ...}, blend seconds, times (cycles).
  L3  poses and keyframes: beat pose {joint: degrees} / keys [{t, pose, root}], path [[x, y], ...] with
      speed_curve, per-pose z / swap; storyboards compile to this.
  L4  inline rigs / motions (dicts), expressions, joint mappings; save them with visual-tool action=save_rig /
      save_motion so L1 calls can use them by name.

``to_scene(v, fr)`` (recipes.py builder) -> (elements, duration). Saved rigs / motions arrive resolved in
``fields["_library"]`` (visual_sources.prepare); pictures in ``_images`` (+ ``_image_sizes``).
"""
from __future__ import annotations

import bisect
import copy
import hashlib
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals import motions as M
from src.gallery.visuals import rigs as R
from src.gallery.visuals import depth as DEPTH
from src.gallery.visuals import pose_read as _PR_REG  # noqa: F401
from src.gallery.visuals import cover as _COVER_REG  # noqa: F401

from src import constants as _C  # noqa: E402
from src.gallery.visuals.words import close as _close, snake as _snake  # noqa: E402
from src.gallery.visuals import units as _U  # noqa: E402
import contextvars as _cv  # noqa: E402
_DARK_GROUND: "_cv.ContextVar[bool]" = _cv.ContextVar("cutout_dark_ground", default=False)
PLACES = _C.CUTOUT_PLACES
OFFSCREEN = _C.CUTOUT_OFFSCREEN
SPEEDS = _C.CUTOUT_SPEEDS
TIMINGS = _C.CUTOUT_TIMINGS
GAPS = _C.CUTOUT_GAPS
SIZES = _C.CUTOUT_SIZES
STARTS = _C.CUTOUT_STARTS
FACINGS = _C.CUTOUT_FACINGS
CURVES = _C.CUTOUT_CURVES
SCENERY = _C.CUTOUT_SCENERY
AMOUNTS = _C.CUTOUT_AMOUNTS
WINDS = _C.CUTOUT_WINDS
GROUNDS = _C.CUTOUT_GROUNDS
_PLACE_WORDS = tuple(PLACES) + OFFSCREEN
_BEAT_KEYS = {"who", "do", "to", "from", "start", "wait", "length", "speed", "times", "gap", "path", "speed_curve",
              "facing", "blend", "params", "pose", "keys", "layer", "map",
              "expression", "say", "line", "look_at", "jump", "land", "bounce", "settle", "plant",
              "flee",
              "react",
              "hold",
              "attach", "detach",
              "above", "below", "front", "back",
              "z",
              "temporary",
              "caption",
              "hand", "then", "what",
              "with", "repeats", "pace", "grip", "release", "meet", "tip", "tilt", "plays"}
_AIM_KEYS = ("with", "repeats", "pace", "grip", "release", "meet", "tip", "tilt", "plays")
_FX_KEYS = ("jump", "land", "bounce", "settle")
_BEAT_ALIASES = {"duration": "length", "delay": "wait", "action": "do", "motion": "do", "character": "who",
                 "target": "to", "destination": "to", "at": "from", "clip": "do"}
_CHAR_KEYS = {"id", "rig", "at", "facing", "scale", "anchor", "z", "colours", "colors", "params", "rest", "vary", "map", "shadow",
              "blink", "label", "y", "face", "effects",
              "enter", "emphasis",
              "style", "variant", "view", "state",
              "attach",
              "layer", "above", "below", "front", "back",
              "cover"}
_BEAT_KEY = 'a beat key: put it in beats[{"who": "<id>", ...}]'
_CHAR_KEY = "a character key: put it in characters[{\"id\": ...}]"
_CAM_KEY = 'a camera setting: top-level camera {"keys": [{"t": 2, "framing": "close", "subject": "<id>"}]}'
_MISPLACED_BEAT = {
    "face": "a character key (its starting face); on a beat use expression (stays until another beat sets one)",
    "rig": _CHAR_KEY, "scale": _CHAR_KEY, "size": _CHAR_KEY, "colours": _CHAR_KEY, "colors": _CHAR_KEY,
    "id": "a character key; a beat names its character with who",
    "y": "a character key (its ground line); a beat moves with to (a place, [x, y] or a character) or path",
    "x": "a beat moves with to (a place word, px, \"NN%\", [x, y] or a character id)",
    "position": "a beat moves with to (a place word, px, \"NN%\", [x, y] or a character id)",
    "camera": _CAM_KEY, "zoom": _CAM_KEY, "framing": _CAM_KEY, "shot": _CAM_KEY,
    "fit": "top-level: fit <seconds> fits the whole clip", "end_hold": "top-level end_hold (seconds after the beats)", "fps": "top-level fps", "captions": "top-level captions (every line); one line: caption",
    "direction": 'use facing (left | right | turn | a character id)', "turn": 'use facing "turn" (or facing "<character id>")',
    "emotion": "use expression", "mood": "use expression", "face_expression": "use expression",
    "text": "use say", "speech": "use say", "says": "use say", "dialogue": "use say", "dialog": "use say",
}
_MISPLACED_CHAR = {
    **{k: _BEAT_KEY for k in ("do", "to", "say", "speed", "length", "start", "wait", "jump", "temporary", "look_at",
                              "path", "times", "gap", "who", "hold", "land", "bounce", "line")},
    "expression": "a beat key; on a character use face (its starting face)",
    "x": 'use at (a place word, px or "NN%")', "position": 'use at (a place word, px or "NN%")',
    "camera": _CAM_KEY, "zoom": _CAM_KEY, "framing": _CAM_KEY,
}
_MISPLACED_TOP = {
    **{k: _BEAT_KEY for k in ("do", "who", "to", "say", "expression", "speed", "jump", "temporary", "look_at")},
    **{k: _CHAR_KEY for k in ("rig", "at", "face", "facing")},
    "keys": _CAM_KEY, "framing": _CAM_KEY, "zoom": _CAM_KEY,
}


def _unknown(v: "_V", where: str, k: str, table: Dict[str, str], known) -> None:
    """Unknown key error: where it belongs when it is a known key of another place."""
    if k in table:
        v.err(f"{where}.{k}" if where else k, table[k])
    else:
        v.err(f"{where}.{k}" if where else k, f"unknown key; use {', '.join(sorted(known))}" + _close(k, known))


LEVEL_EXAMPLES = {
    1: '{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "rabbit", "rig": "rabbit", "at": '
       '"centre"}, {"id": "fox", "rig": "fox", "at": "left_edge"}], "beats": [{"who": "fox", "do": "look_around"}, '
       '{"who": "fox", "do": "gallop", "to": "rabbit", "gap": "close", "flee": true}, {"who": "fox", "do": '
       '"crouch_pounce", "to": "rabbit", "gap": "touch"}]}',
    2: '{"recipe": "cutout", "characters": [{"id": "dog", "rig": "dog", "at": 200}], "beats": [{"who": "dog", '
       '"do": "walk", "to": 900, "speed": 0.8, "params": {"stride": 1.2}}, {"who": "dog", "do": "tail_wag", '
       '"length": 2}]}',
    3: '{"recipe": "cutout", "characters": [{"id": "cat", "rig": "cat", "at": 300}], "beats": [{"who": "cat", '
       '"do": "walk", "path": [[300, 560], [700, 520], [1000, 560]], "speed_curve": "ease_in_out"}, {"who": '
       '"cat", "do": "pose", "length": 1, "pose": {"head": -20, "tail_1": -30}}]}',
    4: '{"recipe": "cutout", "characters": [{"id": "blob", "rig": {"name": "Blob", "kind": "object", "parts": '
       '[{"id": "body", "std": "hips", "joint": [0, -40], "shapes": [{"shape": "ellipse", "cx": 0, "cy": -40, '
       '"rx": 40, "ry": 40, "fill": "#58a"}]}]}}], "beats": [{"who": "blob", "do": {"name": "wobble", "kind": '
       '"cycle", "length": 1, "channels": {"hips": {"rotate": "10*sin(tau*p)"}}}, "length": 3}]}'}
LAYERS_EXAMPLE = ('{"recipe": "cutout", "layers": [{"name": "far", "depth": 1}], "scenery": {"preset": "meadow", '
                  '"grass": "lots", "front_rows": 2, "layer": {"backdrop": "background", "back_grass": "far", '
                  '"front_grass": "foreground", "front_grass_2": "foreground"}}, "characters": [{"id": "oak1", "rig": '
                  '"deciduous_tree", "at": "left_edge", "layer": "far"}, {"id": "oak2", "rig": "deciduous_tree", '
                  '"at": "centre", "layer": "far"}, {"id": "oak3", "rig": "deciduous_tree", "at": "right_edge", '
                  '"layer": "far"}, {"id": "pip", "rig": "person", "at": "right"}, {"id": "fox", "rig": "fox", "at": '
                  '"left", "below": "pip"}, {"id": "tuft1", "rig": "grass", "at": "left", "above": "fox"}, {"id": '
                  '"tuft2", "rig": "grass", "at": "centre", "above": "fox"}], "beats": [{"who": "fox", "do": "walk", '
                  '"to": "pip", "gap": "close"}, {"who": "pip", "do": "wave", "length": '
                  '"long"}]}')
L1_TALK_EXAMPLE = ('{"recipe": "cutout", "scenery": "park", "characters": [{"id": "pip", "rig": "person", "at": '
                   '"centre", "face": "happy"}], "beats": [{"who": "pip", "do": "wave", "say": "Hello! Watch '
                   'this."}, {"who": "pip", "do": "idle", "jump": true, "land": true}, {"who": "pip", "do": '
                   '"nod", "expression": "surprised", "say": "Wow!"}]}')


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _seed(*parts: Any) -> float:
    h = hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF


def _smooth(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


# ── levels ────────────────────────────────────────────────────────────────

def _eased_stops(colour: str, a0: float, a1: float, s0: float, s1: float, n: int = 12) -> List[List[Any]]:
    """Gradient stops easing opacity a0 -> a1 over s0..s1 (smoothstep; no slope kinks)."""
    out: List[List[Any]] = [] if s0 <= 0 else [[0, colour, round(a0, 4)]]
    for i in range(n + 1):
        u = i / n
        out.append([round(s0 + (s1 - s0) * u, 4), colour, round(a0 + (a1 - a0) * _smooth(u), 4)])
    if s1 < 1:
        out.append([1, colour, round(a1, 4)])
    return out


def needs(fields: Dict[str, Any]) -> Dict[str, int]:
    """What a call uses above L1: {feature: level}. Structural only (keys and value types)."""
    low = {_snake(k): v for k, v in (fields or {}).items()}
    chars = low.get("characters") if isinstance(low.get("characters"), list) else []
    beats = low.get("beats") if isinstance(low.get("beats"), list) else []
    out: Dict[str, int] = {}

    def isnum(x):
        return (isinstance(x, (int, float)) and not isinstance(x, bool)) or isinstance(x, list)
    for c in chars:
        if not isinstance(c, dict):
            continue
        if isinstance(c.get("rig"), dict):
            out["own rig"] = 4
        if c.get("map"):
            out["joint map"] = 4
        if any(isnum(c.get(k)) for k in ("at", "y")):
            out["positions"] = 2
        if isnum(c.get("scale")) or c.get("params"):
            out["params"] = 2
    for b in beats:
        if not isinstance(b, dict):
            continue
        do = b.get("do")
        if isinstance(do, dict):
            out["own motion"] = 4
        if b.get("map"):
            out["joint map"] = 4
        if b.get("keys"):
            out["keyed poses"] = 3
        elif b.get("pose"):
            out["poses"] = 3
        if b.get("path"):
            out["paths"] = 3
        if any(isnum(b.get(k)) for k in ("start", "wait", "length", "blend", "times")):
            out["seconds"] = 2
        if any(isnum(b.get(k)) for k in ("to", "from", "gap")):
            out["positions"] = 2
        if isnum(b.get("speed")) or b.get("params"):
            out["params"] = 2
    if low.get("elements_back") or low.get("elements_front"):
        out["scene elements"] = 3
    if isinstance(low.get("layers"), list) and any(
            isinstance(L, dict) and any(_snake(k) in ("depth", "opacity", "blur") for k in L) for L in low["layers"]):
        out["layer options"] = 2
    from src.gallery.visuals.staging import needs as staging_needs
    out.update(staging_needs(fields))
    return out


def level_of(fields: Dict[str, Any]) -> int:
    """1-4 from what the call uses (see module doc)."""
    return max([1] + list(needs(fields).values()))


NEXT_ADDS = {
    1: "Exact seconds, x positions, speed / scale numbers and motion params (stride, bounce, ...) need L2 numbers; "
       "a particular pose, per-joint timing or a custom path needs L3 (do pose with pose / keys, path); a new "
       "character or motion needs L4 (about=rig / about=motion), saved so L1 can use it by name.",
    2: "L3 adds held or keyed poses per joint (do pose, keys [{t, pose}]), custom paths with speed curves and "
       "scene elements behind / in front.",
    3: "L4 adds your own rigs and motions (inline dicts, expressions, joint maps); save them (action=save_rig / "
       "save_motion) and later calls use them by name at L1.",
    4: "Save what you built (action=save_rig / save_motion) so any later call, at L1, uses it by name.",
}


def level_note(fields: Dict[str, Any], adds: bool = True) -> str:
    """Result line: the level used and (``adds``) what the next one adds (the agent escalates only for what is
    missing)."""
    level = level_of(fields)
    used = needs(fields)
    what = f" (for {', '.join(sorted(used))})" if used else ""
    return f"Cutout level L{level}{what}." + (f" {NEXT_ADDS[level]}" if adds else "")


_ABOVE_L1_KEYS = ("map", "params", "keys", "pose", "path", "speed_curve")
_ABOVE_L1_SHAPED = ("rig", "do")
_ABOVE_L1_NUMBERS = ("at", "y", "scale", "start", "wait", "length", "blend", "times", "to", "from", "gap", "speed")
_ERR_PATH = re.compile(r"^- (characters|beats)\[(\d+)\]\.([A-Za-z_]+)|^- (elements_back|elements_front|layers)\b")


def above_l1(fields: Dict[str, Any], msg: str) -> List[str]:
    """The listed error paths that sit in an L2+ value of the call (numbers, poses, paths, own rigs ...): the only
    errors a step down to L1 can fix."""
    low = {_snake(k): v for k, v in (fields or {}).items()} if isinstance(fields, dict) else {}
    out: List[str] = []
    for ln in str(msg or "").splitlines():
        m = _ERR_PATH.match(ln)
        if not m:
            continue
        if m.group(4):
            hit = m.group(4)
        else:
            items = low.get(m.group(1)) if isinstance(low.get(m.group(1)), list) else []
            i, key = int(m.group(2)), _snake(m.group(3))
            item = items[i] if i < len(items) and isinstance(items[i], dict) else {}
            val = {_snake(k): v for k, v in item.items()}.get(key)
            num = (isinstance(val, (int, float)) and not isinstance(val, bool)) or isinstance(val, list)
            above = (key in _ABOVE_L1_KEYS and val is not None) or (key in _ABOVE_L1_SHAPED and isinstance(val, dict)) \
                or (key in _ABOVE_L1_NUMBERS and num)
            hit = f"{m.group(1)}[{i}].{key}" if above else ""
        if hit and hit not in out:
            out.append(hit)
    return out


def step_down(paths: List[str]) -> str:
    """Error-ladder line for errors in L2+ values only: drop them for L1 words unless the request needs them."""
    if not paths:
        return ""
    return (f"Simpler, if {', '.join(paths[:4])} is not what the request needs: drop it and say it at L1 (library "
            "names and words; the engine places and times them). L1 example: " + LEVEL_EXAMPLES[1])


# ── library ───────────────────────────────────────────────────────────────

class Lib:
    """Rigs / motions by name: the call's inline dicts, the owner's saved ones (``_library``), the asset packs
    (rigs) and built-in motions."""

    def __init__(self, library: Optional[Dict[str, Any]]):
        lib = library or {}
        self.rigs = {self.key(k): v for k, v in (lib.get("rigs") or {}).items()}
        self.motions = {self.key(k): v for k, v in (lib.get("motions") or {}).items()}
        from src.gallery.visuals import assets as AS
        self.off = lib.get("disabled") if isinstance(lib.get("disabled"), dict) else AS.OFF.get()
        self._rig_cache: Dict[str, Any] = {}
        self._clip_cache: Dict[str, Any] = {}

    @staticmethod
    def key(name: Any) -> str:
        return re.sub(r"[\s_-]+", " ", str(name or "").strip().casefold())

    def rig_names(self) -> List[str]:
        from src.gallery.visuals import assets as AS
        return AS.item_ids(off=self.off) + [v.get("name") or k for k, v in self.rigs.items()]

    def rig_note(self, raw: Any, style: Any = None) -> str:
        """Why a library name drew another pack than asked (turned off), or ""."""
        if self.key(raw) in self.rigs:
            return ""
        from src.gallery.visuals import assets as AS
        return AS.find_note(raw, style, self.off)

    def param_names(self) -> List[str]:
        """Every motion param name a character's params may set (shared + each clip's own)."""
        out = list(M.COMMON_PARAMS)
        for n in self.motion_names():
            clip = self._clip(n)[0]
            out += [k for k in (clip or {}).get("params") or {} if k not in out]
        return out

    def motion_names(self) -> List[str]:
        return list(M.names()) + [v.get("name") or k for k, v in self.motions.items()]

    def rig(self, raw: Any, style: Any = None) -> Tuple[Optional[Dict[str, Any]], List[str]]:
        if isinstance(raw, dict):
            rig, errors = R.validate_rig(raw)
            return (rig if not errors else None), errors
        k = self.key(raw)
        from src.gallery.visuals import assets as AS
        ck = f"{k}|{AS.split_name(raw)[0] or AS._style(style or '') or AS.default_on(self.off)}"
        if ck in self._rig_cache:
            return self._rig_cache[ck], []
        if k in self.rigs:
            rig, errors = R.validate_rig(self.rigs[k])
            if errors:
                return None, [f"saved rig {raw!r}: " + "; ".join(errors[:3])]
        else:
            bad = style_error(AS.split_name(raw)[0] or style)
            if bad:
                return None, [bad]
            try:
                rig = AS.pack_rig(raw, style, self.off)
            except ValueError as exc:
                return None, [str(exc)]
            if rig is None and AS.find_note(raw, style, self.off):
                return None, [f"rig {raw!r}: " + AS.find_note(raw, style, self.off)]
            if rig is None:
                note = AS.unknown_note(raw, style)
                close = _close(_snake(raw), self.rig_names())
                return None, [f"unknown rig {raw!r}" + (f" in style {style!r}" if style else "") + "; one of "
                              + ', '.join(self.rig_names()[:_C.CUTOUT_RIG_EXAMPLES])
                              + ' ... (every one: find_visual action=list kind=rig)'
                              + ("" if close and close in note else close)
                              + "." + note
                              + ' A new character is L4: a rig dict, e.g. {"base": "dog", "colours": {"fur": '
                              '"#222222"}} (about=rig), or a new library asset (about=guide_assets); save it '
                              '(action=save_rig) to use its name at L1']
        self._rig_cache[ck] = rig
        return rig, []

    def clip(self, raw: Any, rig: Optional[Dict[str, Any]] = None) -> Tuple[Optional[Dict[str, Any]], List[str]]:
        """A clip by name / dict; with ``rig``: as played on it."""
        clip, errors = self._clip(raw)
        return (M.for_rig(clip, rig) if clip is not None and rig else clip), errors

    def _clip(self, raw: Any) -> Tuple[Optional[Dict[str, Any]], List[str]]:
        if isinstance(raw, dict):
            clip, errors = M.validate_clip(raw)
            return (clip if not errors else None), errors
        k = self.key(raw)
        if k in self._clip_cache:
            return self._clip_cache[k], []
        if k in self.motions:
            clip, errors = M.validate_clip(self.motions[k])
            if errors:
                return None, [f"saved motion {raw!r}: " + "; ".join(errors[:3])]
        else:
            clip = M.builtin(raw)
            if clip is None:
                return None, [f"unknown motion {raw!r}; one of {', '.join(self.motion_names())}, pose"
                              + _close(_snake(raw), self.motion_names())
                              + ". A held / keyed pose is L3 (do pose); a new motion is L4 (about=motion), saved "
                              "with action=save_motion to use its name at L1"]
        self._clip_cache[k] = clip
        return clip, []


# ── timeline ──────────────────────────────────────────────────────────────

def _feet_together(clip: Dict[str, Any]) -> bool:
    """A gait of leaps: both feet land and leave as one (most of one's contact is the other's)."""
    c = clip.get("contacts") or {}
    a, b = c.get("foot_l") or (), c.get("foot_r") or ()
    both = sum(max(0.0, min(p[1], q[1]) - max(p[0], q[0])) for p in a for q in b)
    return both > 0.5 * max(1e-6, sum(p[1] - p[0] for p in a), sum(q[1] - q[0] for q in b))


class Seg:
    """One beat on a character's timeline."""

    def __init__(self, **kw):
        self.clip = None
        self.bound = None
        self.t0 = 0.0
        self.t1 = 0.0
        self.x0 = self.x1 = 0.0
        self.y0 = self.y1 = 0.0
        self.path: Optional[List[Tuple[float, float]]] = None
        self.curve = "linear"
        self.facing = 1
        self.env: Dict[str, float] = {}
        self.rate = 1.0
        self.phase0 = 0.0
        self.travel_px = 0.0
        self.blend = 0.2
        self.additive = False
        self.moves = False
        self.idle = False
        self.__dict__.update(kw)
        if self.bound is not None and self.clip is not None:
            self.clip = self.bound.clip

    def u(self, t: float) -> float:
        t1 = getattr(self, "u_t1", None) or self.t1
        return max(0.0, min(1.0, (t - self.t0) / max(1e-6, t1 - self.t0)))

    def dist_u(self, t: float) -> float:
        """Share of the way done at t (speed curve / one-shot advance)."""
        u = self.u(t)
        if self.clip["kind"] == "once" and self.moves:
            return M.advance(self.clip, u, self.env)
        from src.gallery.visuals.scene import ease
        return ease(self.curve, u)

    def pos(self, t: float) -> Tuple[float, float]:
        s = self.dist_u(t)
        if (self.moves and self.clip["kind"] == "cycle" and self.clip.get("advance") is not None
                and self.travel_px > 0):
            s = self._cycle_advance(s)
        if self.path:
            return _along(self.path, s)
        return self.x0 + (self.x1 - self.x0) * s, self.y0 + (self.y1 - self.y0) * s

    def _cycle_advance(self, s: float) -> float:
        """A travelling cycle with its own ``advance`` profile (a hop moves in the air, not on the ground): the share
        of the way at steady share ``s``, by the clip phase there (the phase ``phase`` gives). F5: the
        beat's whole advance is scaled to its way, so it still ends where it was sent and a planted stretch
        moves nothing at any cadence (was: eased onto the steady share over the last cycle, the body slid on
        planted feet)."""
        L = self.path_len()
        stride = self.stride()
        if L <= 0 or stride <= 0:
            return s

        def D(q: float) -> float:
            n = math.floor(q)
            return n + M.advance(self.clip, q - n, self.env)

        def Q(share: float) -> float:
            return self.phase0 + self._done(share) / stride
        d0 = D(self.phase0)
        total = D(Q(1.0)) - d0
        if total <= _C.CUTOUT_ADVANCE_MIN_SHARE * (Q(1.0) - self.phase0):
            return s
        return max(0.0, min(1.0, (D(Q(s)) - d0) / total))

    def stride(self) -> float:
        """Px per cycle the phase follows (stride matched to the rig's legs, _match_strides)."""
        return getattr(self, "stride_px", None) or self.travel_px

    def phase(self, t: float) -> float:
        if self.clip["kind"] == "once":
            play = getattr(self, "play", None)
            if play:
                return max(0.0, min(1.0, (t - self.t0) / play))
            rep = getattr(self, "repeat", None)
            if rep and t <= self.t1:
                q = self.u(t) * rep
                return 1.0 if q >= rep - 1e-9 else q - math.floor(q)
            return self.u(t) if t <= self.t1 else 1.0
        if self.moves and self.travel_px > 0:
            done = self._done(self.dist_u(min(t, self.t1)))
            # blending out: the legs walk on; a hop has landed (no next leap)
            extra = 0.0 if _feet_together(self.clip) else \
                max(0.0, t - self.t1) * self.env.get("speed", 1.0) / self.clip["length"]
            return self.phase0 + done / self.stride() + extra
        if (self.t1 - self.t0) * self.rate < 1.0 - 1e-6 and _feet_together(self.clip):
            return self.phase0  # no time for one whole leap: stays down
        return self.phase0 + (t - self.t0) * self.rate

    def _done(self, s: float) -> float:
        """Way done by share ``s`` as the strides count it: ground covered (_ground_table), else px."""
        rows = self._ground_table()
        if rows is None:
            return self._depth_done(s) if getattr(self, "depth", None) else s * self.path_len()
        i = max(1, min(len(rows) - 1, bisect.bisect_left(rows, (s,))))
        (s0, d0), (s1, d1) = rows[i - 1], rows[i]
        return d0 + (d1 - d0) * max(0.0, min(1.0, (s - s0) / max(1e-9, s1 - s0)))

    def in_depth(self) -> bool:
        """A gait on the ground whose way goes up or down the picture."""
        if not (self.moves and self.clip and self.clip["kind"] == "cycle" and self.clip.get("contacts")
                and self.travel_px > 0) or any(a <= 0.0 and b >= 1.0 for a, b in self.clip.get("air") or ()):
            return False
        ys = [p[1] for p in self.path] if self.path else [self.y0, self.y1]
        return max(ys) - min(ys) > 0.5

    def ground_len(self) -> float:
        """Px of ground the way covers: up the picture the floor is seen at a slant (CUTOUT_FLOOR_SLANT)."""
        if not self.in_depth():
            return self.path_len()
        pts = self.path or [(self.x0, self.y0), (self.x1, self.y1)]
        return sum(math.hypot(b[0] - a[0], (b[1] - a[1]) / _C.CUTOUT_FLOOR_SLANT) for a, b in zip(pts, pts[1:]))

    def _ground_table(self) -> Optional[List[Tuple[float, float]]]:
        """[(share of the way, ground covered in px of the start size)] of a way in depth, else None."""
        key = (self.x0, self.y0, self.x1, self.y1, id(self.path), getattr(self, "depth", None) is not None)
        got = getattr(self, "_ground_rows", None)
        if got is None or got[0] != key:
            rows, L = None, self.path_len()
            if self.in_depth() and L > 0:
                rows, way, done = [(0.0, 0.0)], 0.0, 0.0
                pts, n = self.path or [(self.x0, self.y0), (self.x1, self.y1)], _C.CUTOUT_DEPTH_STEPS
                for a, b in zip(pts, pts[1:]):
                    far = math.dist(a, b)
                    if far < 1e-6:
                        continue
                    ground = math.hypot(b[0] - a[0], (b[1] - a[1]) / _C.CUTOUT_FLOOR_SLANT)
                    for i in range(n):
                        done += ground / n / self.drawn_size(a[1] + (b[1] - a[1]) * (i + 0.5) / n)
                        rows.append(((way + far * (i + 1) / n) / L, done))
                    way += far
            got = self._ground_rows = (key, rows)
        return got[1]

    def floor_dir(self, t: float) -> Optional[Tuple[float, float]]:
        """Where a px of the side-on step goes on a way in depth: (px across, px down the picture per px ahead in
        the drawing); None on a level way."""
        if not self.in_depth():
            return None
        w = _C.CUTOUT_FLOOR_TURN_SECONDS
        (xa, ya), (xb, yb) = (self.pos_at_share(self.dist_u(max(self.t0, min(self.t1, t + d)))) for d in (-w, w))
        dx, dy = xb - xa, yb - ya
        ground = math.hypot(dx, dy / _C.CUTOUT_FLOOR_SLANT)
        if ground < 1e-6:
            return 1.0, 0.0
        ahead = self.facing if abs(dx) < 0.05 * ground else math.copysign(1, dx)
        return abs(dx) / ground, ahead * dy / ground

    def _depth_done(self, s: float) -> float:
        """The way done by share ``s`` in strides of the character's start size: each bit of ground divided by the
        depth there relative to the start (further back = smaller strides = more of them)."""
        L = self.path_len()
        n = _C.CUTOUT_DEPTH_STEPS
        vals = [1.0 / self.drawn_size(self.pos_at_share(s * i / n)[1]) for i in range(n + 1)]
        return L * s * (sum(vals) - (vals[0] + vals[-1]) / 2) / n

    def drawn_size(self, y: float) -> float:
        """Drawn size on ground line ``y`` relative to the character's start (1 without perspective on this beat)."""
        dep = getattr(self, "depth", None)
        return _depth_r(dep, y) if dep else 1.0

    def pos_at_share(self, s: float) -> Tuple[float, float]:
        if self.path:
            return _along(self.path, s)
        return self.x0 + (self.x1 - self.x0) * s, self.y0 + (self.y1 - self.y0) * s

    def path_len(self) -> float:
        if self.path:
            return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(self.path, self.path[1:]))
        return math.hypot(self.x1 - self.x0, self.y1 - self.y0)


def _along(pts: List[Tuple[float, float]], s: float) -> Tuple[float, float]:
    segs = [(a, b, math.hypot(b[0] - a[0], b[1] - a[1])) for a, b in zip(pts, pts[1:])]
    total = sum(L for _a, _b, L in segs) or 1e-6
    want = max(0.0, min(1.0, s)) * total
    for a, b, L in segs:
        if want <= L or (a, b, L) == segs[-1]:
            f = want / L if L else 0.0
            return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
        want -= L
    return pts[-1]


class Char:
    def __init__(self, cid: str, rig: Dict[str, Any], **kw):
        self.id = cid
        self.rig = rig
        self.x = 0.0
        self.y = 0.0
        self.k = 1.0
        self.facing = 1
        self.colours: Dict[str, str] = {}
        self.params: Dict[str, float] = {}
        self.rest = "idle"
        self.vary = True
        self.mapping: Dict[str, str] = {}
        self.shadow = True
        self.shadow_spec: Dict[str, Any] = {}
        self.emits = False
        self.blink = True
        self.segs: List[Seg] = []
        self.face: Optional[Dict[str, Any]] = None
        self.fx: Dict[str, Any] = {}
        self.attach_events: List[Dict[str, Any]] = []
        self.busy: List[Tuple[float, float, str]] = []
        self.__dict__.update(kw)

    def rig_bounds(self) -> Tuple[float, float, float, float]:
        """R.bounds of the rig, kept while the rig (and its parts list) is the same object: depth slots, ground lines
        and aims ask it per sample ."""
        key = (id(self.rig), id(self.rig.get("parts")))
        got = self.__dict__.get("_bounds")
        if got is None or got[0] != key:
            got = self.__dict__["_bounds"] = (key, R.bounds(self.rig))
        return got[1]

    @property
    def body(self) -> float:
        x0, _y0, x1, _y1 = self.rig_bounds()
        return (x1 - x0) * self.k

    def height_px(self) -> float:
        """Standing height on the stage."""
        _x0, y0, _x1, y1 = self.rig_bounds()
        return max(1.0, y1 - y0) * self.k

    def end(self) -> float:
        return max([s.t1 for s in self.segs if not s.additive] or [0.0])

    def pos_at(self, t: float) -> Tuple[float, float]:
        """The latest beat started by t places the character; a beat starting off the current spot eases in over
        CUTOUT_SWITCH_BLEND_SECONDS."""
        moving = sorted((s for s in self.segs if not s.additive and not s.idle and s.t0 <= t + 1e-9),
                        key=lambda s: s.t0)
        if not moving:
            return self.x, self.y
        cur = moving[-1]
        x, y = cur.pos(t)
        u = (t - cur.t0) / _C.CUTOUT_SWITCH_BLEND_SECONDS
        if len(moving) > 1 and u < 1 and not getattr(cur, "pivot", False):
            px, py = moving[-2].pos(cur.t0)
            sx, sy = cur.pos(cur.t0)
            k = 1.0 - _smooth(max(0.0, u))
            x, y = x + (px - sx) * k, y + (py - sy) * k
        return x, y

    def carrier_at(self, t: float) -> Optional[Tuple[Dict[str, Any], "Char"]]:
        """(attach event, carrier) it is on at t, up to the moment it is gripped off it; None: on its own place, or
        gripped / thrown in the call."""
        cast = getattr(self, "cast", None) or {}
        for e in self.attach_events:
            if e["t0"] <= t + 1e-9 and t <= e["t1"] + 1e-6 and e["to"] in cast \
                    and not any(e.get(k) for k in ("keep", "flight", "slide")):
                return e, cast[e["to"]]
        return None

    def rest_at(self, t: float, depth: int = 0) -> Tuple[float, float]:
        """pos_at, or for a thing carried at t its place on the carrier at rest (on a table: raised)."""
        on = self.carrier_at(t) if self.attach_events and depth <= _C.ATTACH_MAX_DEPTH else None
        if on is None:
            return self.pos_at(t)
        e, by = on
        x, y = _attach_rest_point(by, e, t, depth + 1)
        ox, oy = _self_off(self, e, t, 0.0, 1.0)
        return x - ox, y - oy

    def stands_on(self, t: float) -> "Char":
        """Whose ground it is over at t: itself, or the last carrier under it."""
        who = self
        for _ in range(_C.ATTACH_MAX_DEPTH):
            on = who.carrier_at(t) if who.attach_events else None
            if on is None:
                break
            who = on[1]
        return who

    def facing_at(self, t: float) -> int:
        if self.attach_events:
            held = self._held_facing(t)
            if held is not None:
                return held
        f = self.facing
        live = [s for s in self.segs if not s.additive and not s.idle
                and getattr(s, "face_from", s.t0) <= t + 1e-9]
        if live:
            f = max(enumerate(live), key=lambda p: (getattr(p[1], "face_from", p[1].t0), p[0]))[1].facing
        return f

    def _holds(self, t1: float) -> List[Tuple[Dict[str, Any], "Char"]]:
        """[(attach event begun by t1, holder)] of a thing that turns with its holder (AT.turns_with)."""
        from src.gallery.visuals import attach as AT
        cast = getattr(self, "cast", None) or {}
        return [(e, cast[e["to"]]) for e in self.attach_events if e["t0"] <= t1 + 1e-9 and e["to"] in cast
                and AT.turns_with(AT.find_part(cast[e["to"]].rig, e.get("part") or ""), e)]

    def _held_facing(self, t: float) -> Optional[int]:
        """The way a thing in a hand / mouth faces at t: its holder's way when it starts out held; gripped, handed
        over or caught: as it stood, mirrored whenever the holder turns round; let go: as it was. A facing the call
        gave it while held stays. None: never held by t."""
        holds = self._holds(t)
        if not holds or getattr(self, "_facing_busy", False):  # a loop of holders is refused later
            return None
        own = sorted((getattr(s, "face_from", s.t0), s.facing) for s in self.segs
                     if not s.additive and not s.idle and getattr(s, "faces", True))
        own = [(a, f) for a, f in own if a <= t + 1e-9]
        f, given, done = self.facing, getattr(self, "facing_given", False), -1.0
        self._facing_busy = True
        try:
            for e, by in holds:
                before = [x for a, x in own if done < a <= e["t0"] + 1e-9]
                if before:
                    f, given = before[-1], True
                done = t if t < e["t1"] else e["t1"] - 1e-6
                inside = [x for a, x in own if e["t0"] + 1e-9 < a <= done]
                if inside:
                    f, given = inside[-1], True
                elif e.get("keep") or e.get("handed"):
                    f *= by.facing_at(e["t0"] - 1e-6) * by.facing_at(done)
                elif not given:
                    f = by.facing_at(done)
        finally:
            self._facing_busy = False
        after = [x for a, x in own if a > done]
        return after[-1] if after else f

    def turn_spans(self) -> List[Tuple[float, float, "Char"]]:
        """[(from, to, whose)] of the squash turns it is drawn in: its own, and its holder's while held."""
        out = [(*s.turn, self) for s in self.segs if getattr(s, "turn", None)]
        for e, by in self._holds(math.inf) if self.attach_events else ():
            out += [(a, b, by) for a, b in (s.turn for s in by.segs if getattr(s, "turn", None))
                    if e["t0"] - 1e-6 <= a and b <= e["t1"] + 1e-6]
        return out


class _V:
    def __init__(self):
        self.errors: List[str] = []
        self.notes: List[str] = []
        self.refused: set = set()
        self.frame: Optional[Tuple[float, float]] = None

    def err(self, where: str, msg: str):
        if len(self.errors) < 14:
            self.errors.append(f"{where}: {msg}" if where else msg)

    def frac(self, where: str, raw: Any) -> None:
        """A bare 0-1 number is px; say so (units.fraction_note)."""
        note = _U.fraction_note(where, raw)
        if note and note not in self.notes:
            self.notes.append(note)


def _word(v: _V, where: str, raw: Any, table: Dict[str, float], what: str, lo: float = 0.0,
          hi: float = 1e9) -> Optional[float]:
    if raw is None or raw == "":
        return None
    n = _num(raw)
    if n is not None:
        if not lo <= n <= hi:
            v.err(where, f"{n:g} is out of range ({lo:g}-{hi:g}); or one of {', '.join(table)}")
            return None
        return n
    k = _snake(raw)
    if k in table:
        return table[k]
    v.err(where, f"{what}: one of {', '.join(table)} (or a number)" + _close(k, table))
    return None


def _z_value(v: _V, where: str, raw: Any) -> Any:
    """A character / piece z: a number or "ground" (units.Z_HELP); None when not given."""
    if raw in (None, ""):
        return None
    if _snake(raw) == _C.VISUAL_Z_GROUND:
        return _C.VISUAL_Z_GROUND
    n = _num(raw)
    if n is None:
        v.err(where, _U.Z_HELP)
    return n


class Stage:
    def __init__(self, W: int, H: int, ground: float, x0: float = 0.0, x1: Optional[float] = None):
        self.W, self.H, self.ground = W, H, ground
        self.unit = H / 720.0
        self.x0, self.x1 = x0, (W if x1 is None else x1)
        self.perspective = _C.CUTOUT_PERSPECTIVE_DEFAULT


def _goal_y(me: Optional[Char], target: Char, t: float, own: float, up: bool = False) -> float:
    """The ground line a beat to ``target`` ends on: the target's (someone further back is met there), but a thing
    raised above the walker's own line is reached for from there (``up``: it goes up to it, a flight)."""
    root = target.stands_on(t)
    y = root.pos_at(t)[1]
    flat = getattr(getattr(root, "depth_stage", None), "perspective", 0.0) <= 0.0
    return own if y < own and flat and not up and me is not None and not alive_kind(root) else y


def _place_x(v: _V, where: str, raw: Any, stage: Stage, chars: Dict[str, Char], me: Optional[Char],
             t: float) -> Optional[Tuple[float, float, Optional[Char]]]:
    """(x, y, target character or None) of a place word / number / "NN%" / [x, y] or [x, y, z] / character id."""
    if isinstance(raw, (list, tuple)) and len(raw) in (2, 3):
        v.frac(where + "[0]", raw[0])
        v.frac(where + "[1]", raw[1])
        try:
            return (_U.position(raw[0], "x", (stage.W, stage.H), where=where + "[0]"),
                    _U.position(raw[1], "y", (stage.W, stage.H), where=where + "[1]"), None)
        except _U.UnitError as exc:
            v.err("", str(exc))
            return None
    if isinstance(raw, str) and (_U.percent(raw) is not None or raw.strip().endswith("px")):
        try:
            raw = _U.position(raw, "x", (stage.W, stage.H), where=where)
        except _U.UnitError as exc:
            v.err("", str(exc))
            return None
    ground = getattr(me, "own_ground", None)
    ground = stage.ground if ground is None else ground
    n = _num(raw)
    if n is not None:
        v.frac(where, raw)
        return n, ground, None
    k = _snake(raw)
    if k in PLACES:
        x = PLACES[k] * stage.W
        if me is not None:
            edge = k in ("left_edge", "right_edge")
            pad = _C.CUTOUT_SAFE_MARGIN * stage.W * (1.0 if edge else 0.5) + (0.1 * me.body if edge else 0.0)
            lo, hi = pad + _reach(me, -1, me.facing), stage.W - pad - _reach(me, 1, me.facing)
            if k in ("left", "right") and lo < hi:  # Never past its edge word
                e_pad = _C.CUTOUT_SAFE_MARGIN * stage.W + 0.1 * me.body
                e_lo, e_hi = e_pad + _reach(me, -1, me.facing), stage.W - e_pad - _reach(me, 1, me.facing)
                if e_lo < e_hi:
                    lo, hi = (max(lo, e_lo), hi) if k == "left" else (lo, min(hi, e_hi))
            if k in ("left_edge", "right_edge") and lo < hi:
                x = lo if k == "left_edge" else hi
            elif lo < hi and not lo <= x <= hi:
                y = min(hi, max(lo, x))
                v.notes.append(f"{where}: {me.id} moved in {abs(y - x):.0f} px at {k} to stay whole in the frame; "
                               f"use offscreen_{'left' if y > x else 'right'} to enter from outside")
                x = y
        return x, ground, None
    if k in OFFSCREEN:
        pad = (me.body * 0.8 if me else 150 * stage.unit)
        return (-pad if k == "offscreen_left" else stage.W + pad), ground, None
    if k in chars and (me is None or chars[k] is not me):
        return chars[k].rest_at(t)[0], _goal_y(me, chars[k], t, ground), chars[k]
    opts = list(_PLACE_WORDS) + [c for c in chars if not me or chars[c] is not me]
    v.err(where, f"a place: one of {', '.join(opts)} (or x: px, \"NN%\" of the width; [x, y] / [x, y, z] at L2)"
          + _close(k, opts))
    return None


# ── build ─────────────────────────────────────────────────────────────────

def style_error(style: Any) -> str:
    """"" when ``style`` is empty or an asset art style (aliases too: cute, office ...), else the error naming it
    and the art styles."""
    if style in (None, ""):
        return ""
    from src.gallery.visuals import assets as AS
    if AS._style(style) in _C.ASSET_STYLES:
        return ""
    return f"unknown style {style!r}; art styles: {', '.join(_C.ASSET_STYLES)}"


def cast_art_style(v: Optional[_V], low: Dict[str, Any]) -> Optional[str]:
    """The call's top-level ``style`` when it names an asset art style (rounded, simple, professional): every
    character without its own style and the scenery plants. A visual palette style (classic, ocean ...)
    stays the palette; anything else is noted, never dropped silently."""
    raw = low.get("style")
    if raw in (None, ""):
        return None
    key = _snake(raw)
    if key in _C.ASSET_STYLES:
        return key
    from src.gallery.visuals.theme import STYLES as PALETTES
    if key not in PALETTES and v is not None:
        v.notes.append(f"style {raw!r}: an art style ({', '.join(_C.ASSET_STYLES)}) for the cast or a palette "
                       f"({', '.join(PALETTES)}); neither, so the cast uses the default art style")
    return None


def _pair_wear(raw: List[Any], lib: Lib, cast_style: Any) -> List[Any]:
    """Anything else is unchanged."""
    out: List[Any] = []
    for c in raw:
        cl = {_snake(k): x for k, x in c.items()} if isinstance(c, dict) else {}
        att = cl.get("attach")
        if not isinstance(att, dict) or not att.get("to") or any(_snake(k) in ("part", "joint", "to_part")
                                                                 for k in att):
            out.append(c)
            continue
        try:
            rig, _errs = lib.rig(cl.get("rig") or cl.get("id"), cl.get("style") or cast_style)
        except Exception:
            rig = None
        hint = ((rig or {}).get("asset") or {}).get("wear") or {}
        pair = hint.get("pair") or []
        if len(pair) != 2:
            out.append(c)
            continue
        base = _snake(cl.get("id") or cl.get("rig") or "pair")
        for k, part in enumerate(pair):
            one = {key: x for key, x in c.items() if _snake(key) != "attach"}
            one["id"] = base if k == 0 else f"{base}_2"
            one["attach"] = {**att, "part": part}
            if hint.get("pair_state") and not cl.get("state"):
                one["state"] = hint["pair_state"]
            out.append(one)
    return out


def _worn_view(cl: Dict[str, Any], rig: Dict[str, Any], raw: List[Any], lib: Lib, cast_style: Any) -> str:
    """The view a worn thing takes from its wearer (none given for it, and it has a drawing for that one)."""
    att = cl.get("attach")
    first = att[0] if isinstance(att, list) and att else att
    to = _snake((first.get("to") if isinstance(first, dict) else first) or "")
    if not to or cl.get("view") not in (None, "") or not (rig.get("asset") or {}).get("wear"):
        return ""
    for c in raw:
        w = {"rig": c, "id": c} if isinstance(c, str) else {_snake(k): x for k, x in c.items()} if isinstance(c, dict) else {}
        if _snake(w.get("id") or (w.get("rig") if isinstance(w.get("rig"), str) else "") or "") == to:
            view = _snake(w.get("view"))
            own = lib.rig(w.get("rig") or w.get("id"), w.get("style") or cast_style)[0] or {}
            view = view or own.get("_view") or ""
            return view if view in (rig.get("views") or {}) and view != (rig.get("asset") or {}).get("drawn") else ""
    return ""


def _cast(v: _V, low: Dict[str, Any], lib: Lib, stage: Stage, auto: bool = False) -> Dict[str, Char]:
    chars: Dict[str, Char] = {}
    raw = low.get("characters")
    if not isinstance(raw, list) or not raw:
        v.err("characters", 'a list like [{"id": "fox", "rig": "fox", "at": "left"}]; rigs: '
              + ", ".join(lib.rig_names()[:_C.CUTOUT_RIG_EXAMPLES]) + ' ... (every one: find_visual action=list kind=rig)')
        return chars
    from src.gallery.visuals import prop_motion as PM
    scene_shadow = low.get("shadow", low.get("shadows"))
    for e in PM.shadow_spec(scene_shadow)[1]:
        v.err(*e.split(": ", 1))
    cast_style = cast_art_style(v, low)
    raw = _pair_wear(raw, lib, cast_style)
    for i, c in enumerate(raw):
        where = f"characters[{i}]"
        if isinstance(c, str):
            c = {"id": c, "rig": c}
        if not isinstance(c, dict):
            v.err(where, '{"id": "fox", "rig": "fox", "at": "left"}')
            continue
        cl = {_snake(k): x for k, x in c.items()}
        for k in cl:
            if k not in _CHAR_KEYS and k != "size":
                _unknown(v, where, k, _MISPLACED_CHAR, _CHAR_KEYS - {"colors"})
        rig_raw = cl.get("rig") or cl.get("id")
        ch_style = cl.get("style") or cast_style  # The character's own style wins
        if style_error(cl.get("style")):
            v.err(f"{where}.style", style_error(cl["style"]))
            v.refused.add(_snake(cl.get("id") or cl.get("rig")))
            continue
        rig, errs = lib.rig(rig_raw, ch_style)
        for e in errs[:4]:
            v.err(f"{where}.rig", e)
        if rig is not None and isinstance(rig_raw, str):
            from src.gallery.visuals import assets as AS
            sn = AS.style_note(rig_raw, ch_style)
            if sn and sn not in v.notes:
                v.notes.append(f"{where}: {sn}")
            on = lib.rig_note(rig_raw, ch_style)
            if on and f"{where}: {on}" not in v.notes:
                v.notes.append(f"{where}: {on}")
        if rig is None:
            v.refused.add(_snake(cl.get("id") or (rig_raw if isinstance(rig_raw, str) else "")))
            continue
        seen = _worn_view(cl, rig, raw, lib, cast_style)
        if seen:
            cl["view"] = seen
        if any(cl.get(k) not in (None, "", {}) for k in ("variant", "view", "state")):
            from src.gallery.visuals import assets as AS
            rig, a_errs, a_notes = AS.prepare(rig, cl, where)
            for e in a_errs[:4]:
                v.err(where, e)
            v.notes.extend(n for n in a_notes if n not in v.notes)
        from src.gallery.visuals import rig_render as RR
        rig = RR.colour_edges(rig)
        from src.gallery.visuals import face_rig as FR
        rig = FR.with_tongue(rig)
        cid = _snake(cl.get("id") or (rig_raw if isinstance(rig_raw, str) else rig.get("name")) or f"c{i}")
        if cid in chars:
            cid = f"{cid}_{i}"
        if "size" in cl:
            v.err(f"{where}.size", "size is not a character key: scale (" + ", ".join(SIZES) + " or a multiplier "
                                   "0.1-10 on top of the fit; real sizes keep their ratio without it)")
        size = _word(v, f"{where}.scale", cl.get("scale"), SIZES, "scale", 0.1, 10) or 1.0
        anc = cl.get("anchor")
        if anc not in (None, "") and _snake(anc) not in ("bottom", "baseline"):
            v.err(f"{where}.anchor", "a character stands on its feet: anchor bottom (the default; x, y = the feet "
                                     "on its ground line); its height changes as it moves, so other anchors are "
                                     "not taken; " + _U.ANCHOR_HELP)
        ch_z = _z_value(v, f"{where}.z", cl.get("z"))
        for e in PM.shadow_spec(cl.get("shadow"), f"{where}.shadow")[1]:
            v.err(*e.split(": ", 1))
        sh = PM.resolve_shadow(rig, scene_shadow, cl.get("shadow"))
        rig = PM.expand(_emit_marked(v, where, rig, cid, low, lib))
        rig = PM.apply_shadow(rig, sh)
        ch = Char(cid, rig, k=stage.unit * size, size=size, label=str(cl.get("label") or cid))
        ch.shadow_spec = sh
        ch.emits = any(p.get("_emit") for p in rig["parts"])
        ch.label_given = str(cl.get("label") or "")
        ch.said: List[Tuple[float, float, str, str]] = []
        ch.size_word = _snake(cl.get("scale")) if isinstance(cl.get("scale"), str) else ""
        ch.size_given = cl.get("scale") not in (None, "")
        ch.z = ch_z
        ch.z_keys: List[Tuple[float, float]] = []
        cols = cl.get("colours", cl.get("colors")) or {}
        if isinstance(cols, dict):
            ch.colours = {_snake(k): str(x) for k, x in cols.items()}
            bad = [k for k in ch.colours if k not in rig["colours"]]
            if bad:
                v.err(f"{where}.colours", f"{rig['name']} colour slots: {', '.join(rig['colours'])}")
        params = cl.get("params") or {}
        if isinstance(params, dict):
            known = lib.param_names()
            for k, x in params.items():
                if _snake(k) not in known:
                    v.err(f"{where}.params.{k}", f"one of {', '.join(known)}" + _close(_snake(k), known))
                elif _num(x) is None:
                    v.err(f"{where}.params.{k}", "a number")
            ch.params = {k: n for k, n in ((_snake(k), _num(x)) for k, x in params.items()) if n is not None}
        else:
            v.err(f"{where}.params", "{name: number}; names: " + ", ".join(lib.param_names()))
        ch.vary = cl.get("vary") is not False
        ch.shadow = ch.shadow_spec.get("kind") != "none" and (rig["kind"] != "plant" or bool(rig.get("asset")))
        ch.blink = cl.get("blink") is not False
        ch.blink_spec = None
        if cl.get("blink") not in (None, True, False):
            from src.gallery.visuals import rig_face as RF
            try:
                RF.clean_blink(cl["blink"], f"{where}.blink")
                ch.blink_spec = cl["blink"]
            except RF.FaceError as exc:
                v.err(*str(exc).split(": ", 1))
        if cl.get("effects") not in (None, "", []):
            ch.fx["effects"] = cl["effects"]
        ch.enter = _enter_of(v, f"{where}.enter", cl.get("enter"))
        ch.emphasis = _emphasis_of(v, f"{where}.emphasis", cl.get("emphasis"))
        rest = cl.get("rest")
        ch.rest = rest if rest not in (None, "") else ("sway" if rig["kind"] == "plant" else "idle")
        mp = cl.get("map") or {}
        ch.mapping = {_snake(k): _snake(x) for k, x in mp.items()} if isinstance(mp, dict) else {}
        _map_check(v, f"{where}.map", mp, rig)
        f = _snake(cl.get("facing") or "right")
        if f not in ("left", "right"):
            v.err(f"{where}.facing", "left or right")
        ch.facing = -1 if f == "left" else 1
        ch.facing_given = cl.get("facing") not in (None, "")
        if cl.get("face") not in (None, False, ""):
            ch.face = _face_of(v, f"{where}.face", cl["face"], rig)
            if ch.face is not None and ch.blink_spec is not None and not (
                    isinstance(cl["face"], dict) and "blink" in cl["face"]):  # the face's own blink wins
                ch.face["blink"] = ch.blink_spec
        ch.place = {k: cl[k] for k in ("layer", "above", "below", "front", "back") if k in cl}
        from src.gallery.visuals import assets as AS
        if not any(k in ch.place for k in ("layer", "above", "below")) and AS.layer_of(rig):
            ch.place["layer"] = _C.ASSET_LAYER_USES[AS.layer_of(rig)]
            ch.backdrop = AS.layer_of(rig) == "backdrop"
        ch.place_given = any(k in cl for k in ("layer", "above", "below", "front", "back", "z"))
        ch.attach_given = cl.get("attach") not in (None, "", [], False)
        ch.where = where
        chars[cid] = ch
    from src.gallery.visuals import assets as AS
    rel = AS.relative_sizes({c.id: c.rig for c in chars.values() if not c.size_given})
    far = {"background"} | {_snake(ly.get("name") or "") for ly in (low.get("layers") or [])
                            if isinstance(ly, dict) and (_num(ly.get("depth")) or 0) > 0}
    for c in chars.values():
        c.far_plane = (_snake((getattr(c, "place", None) or {}).get("layer") or "") or "midground") in far
    apart = _apart_ids(chars)
    top = max([f for cid, f in rel.items() if cid not in apart] or [0.0])
    for cid, f in rel.items():
        f = f / top if top > 0 and apart else f
        chars[cid].size *= f
        chars[cid].real = f
    _frame_fit(chars, stage, solo=_solo_talk(chars, low), jumpers=_jumpers(chars, low), talk=_says(low),
               auto=auto)
    for c in chars.values():
        x0, y0, x1, y1 = AS.fit_box(c.rig)
        tall = (y1 - y0) * c.k
        if not c.size_given and not c.attach_given and len(chars) > 1 and tall < _C.CUTOUT_TINY_NOTE_SHARE * stage.H:
            v.notes.append(f"{c.id} is {tall:.0f} px tall at its real size beside the others; give it scale "
                           '"large" or "huge" (or a number) to show it bigger')
    _pixel_cast(chars)
    for i, c in enumerate(raw):
        cid = list(chars)[i] if i < len(chars) else None
        if cid is None or not isinstance(c, dict):
            continue
        ch = chars[cid]
        at = c.get("at", "centre")
        ch.enters = isinstance(at, str) and _snake(at) in _C.CUTOUT_OFFSCREEN
        if isinstance(at, str) and _snake(at) in PLACES:
            ch.start_word = _snake(at)
        got = _place_x(v, f"characters[{i}].at", at, stage, chars, ch, 0.0)
        at_xy = isinstance(at, (list, tuple))
        if got:
            ch.x, ch.y = got[0], got[1]
            if at_xy:
                ch.own_ground = got[1]
            if got[2] is not None:
                ch.x -= ch.facing * (got[2].body * 0.5 + ch.body * 0.5 + 10 * stage.unit)
        y_raw = c.get("y")
        v.frac(f"characters[{i}].y", y_raw)
        if _U.is_unit(y_raw):
            try:
                y_raw = _U.position(y_raw, "y", (stage.W, stage.H), where=f"characters[{i}].y")
            except _U.UnitError as exc:
                v.err("", str(exc))
                y_raw = None
        if isinstance(at, (list, tuple)) and len(at) == 3 and ch.z is None:
            ch.z = _z_value(v, f"characters[{i}].at[2]", at[2])
        if _num(y_raw) is not None:
            ch.y = ch.own_ground = float(y_raw)
        elif ((ch.rig.get("asset") or {}).get("id") in _C.CUTOUT_SKY_ITEMS and (got is None or got[2] is None)
              and not c.get("attach") and not at_xy):
            ch.y = ch.own_ground = round(stage.H * _C.CUTOUT_SKY_GROUND, 1)
        att = {_snake(k): x for k, x in c.items()}.get("attach")
        if att not in (None, "", [], False):
            from src.gallery.visuals import attach as AT
            evs, errs = AT.parse(att, f"characters[{i}].attach", chars, ch.id, rider=True, hint=AT.hint_of(ch.rig),
                                 frame=v.frame)
            for e in errs[:4]:
                v.err("", e)
            for e in evs:
                _attach_part_check(v, e, chars)
            ch.attach_events = evs
            if evs and not ch.facing_given and evs[0]["to"] in chars and alive_kind(ch):
                on = AT.find_part(chars[evs[0]["to"]].rig, evs[0]["part"])
                if on is not None and on.get("use") in ("sit", "astride", "stand"):
                    ch.facing = _seat_facing(chars[evs[0]["to"]], on, 0.0)
            if evs and evs[0].get("z") is not None and ch.z is None:
                ch.z = evs[0]["z"]
            if evs and evs[0].get("behind") and not getattr(ch, "place", None):
                ch.place = {"below": evs[0]["to"]}
                ch.behind_wearer = True
    for ch in chars.values():
        ch.cast = chars
    _perspective(chars, stage)
    _attach_fit(v, chars)
    return chars


def _perspective(chars: Dict[str, "Char"], stage: Stage) -> None:
    """A character, prop or listed plant standing on another ground line than the scene's is drawn at depth_factor
    of its size there (further back = higher on screen = smaller), before its beats (strides match the drawn
    size). Riders take their carrier's; sky items and far-plane / backdrop pieces (their own parallax depth)
    keep theirs."""
    got: Dict[str, float] = {}
    for c in chars.values():
        sky = (c.rig.get("asset") or {}).get("id") in _C.CUTOUT_SKY_ITEMS
        if c.attach_events or sky or getattr(c, "far_plane", False) or getattr(c, "backdrop", False):
            continue
        got[c.id] = depth_factor(stage, c.y)
    for c in chars.values():
        if c.attach_events and c.attach_events[0].get("to") in got:
            got[c.id] = got[c.attach_events[0]["to"]]
    for cid, f in got.items():
        chars[cid].depth_f0 = f
        chars[cid].depth_stage = stage
        if abs(f - 1.0) > 1e-3:
            chars[cid].k *= f
            chars[cid].depth_k = f


def _depth_r(dep: Tuple["Stage", float], y: float) -> float:
    """Drawn size at ground line ``y`` relative to the start (Seg.depth = stage, start factor)."""
    stage, f0 = dep
    return depth_factor(stage, y) / f0


def _depth_strides(chars: Dict[str, "Char"], stage: Stage) -> None:
    """A travelling beat off the character's starting ground line counts its strides in drawn size
    (Seg._depth_done), so planted feet stay put while it shrinks / grows with depth. Nothing to do without
    perspective (the size never changes)."""
    for c in chars.values():
        f0 = getattr(c, "depth_f0", None)
        if f0 is None:
            continue
        for s in c.segs:
            if not (s.moves and not s.additive and s.travel_px > 0):
                continue
            ys = [s.pos_at_share(i / 8)[1] for i in range(9)]
            if any(abs(depth_factor(stage, y) / f0 - 1.0) > 1e-3 for y in ys):
                s.depth = (stage, f0)


def _drawn_at(ch: "Char", chars: Dict[str, "Char"], t: float, x: float, y: float) -> Tuple[float, float, float]:
    """(x, y, scale) of a point on ``ch`` at time ``t`` where it is drawn: scaled about the feet (its carrier's for
    a rider) like _depth_group; unchanged without a size change."""
    who = ch
    if ch.attach_events and ch.attach_events[0].get("to") in chars:
        who = chars[ch.attach_events[0]["to"]]
    f0, st = getattr(who, "depth_f0", None), getattr(who, "depth_stage", None)
    if f0 is None or st is None:
        return x, y, 1.0
    fx, fy = who.pos_at(t)
    r = depth_factor(st, fy) / f0
    return fx + r * (x - fx), fy + r * (y - fy), r


def _depth_group(ch: "Char", chars: Dict[str, "Char"], stage: Stage, times: List[float]) -> Optional[Dict[str, Any]]:
    """The character drawn at depth_factor of where it stands each frame, relative to its starting line (already in
    its size): scaled about its feet (ground point: a jump keeps its depth). A rider scales about its
    carrier's feet with it. None when its ground line never changes."""
    who = ch
    if ch.attach_events and ch.attach_events[0].get("to") in chars:
        who = chars[ch.attach_events[0]["to"]]
    f0 = getattr(who, "depth_f0", None)
    if f0 is None:
        return None
    rows = []
    for t in times:
        x, y = who.pos_at(t)
        rows.append((round(t, 4), round(x, 2), round(y, 2), round(depth_factor(stage, y) / f0, 5)))
    if all(abs(r[3] - 1.0) < 1e-3 for r in rows):
        return None
    xs, ys = _reduce([[r[0], r[1]] for r in rows], 0.05), _reduce([[r[0], r[2]] for r in rows], 0.05)
    ss = _reduce([[r[0], r[3]] for r in rows], 0.0005)
    inner = {"type": "group", "x": -rows[0][1], "y": -rows[0][2],
             "animate": _anim({"x": [[t, -v] for t, v in xs], "y": [[t, -v] for t, v in ys]}), "children": []}
    mid = {"type": "group", "x": 0, "y": 0, "origin": [0, 0], "scale": rows[0][3], "animate": _anim({"scale": ss}),
           "children": [inner]}
    return {"type": "group", "x": rows[0][1], "y": rows[0][2], "animate": _anim({"x": xs, "y": ys}),
            "children": [mid]}


def _attach_fit(v: _V, chars: Dict[str, Char]) -> None:
    from src.gallery.visuals import attach as AT
    done: set = set()

    def size(ch: Char, depth: int = 0) -> None:
        if ch.id in done or depth > _C.ATTACH_MAX_DEPTH:
            return
        done.add(ch.id)
        e = ch.attach_events[0] if ch.attach_events else None
        if e is None or not e.get("fit") or getattr(ch, "size_given", False) or e["to"] not in chars:
            return
        carrier = chars[e["to"]]
        size(carrier, depth + 1)
        if e["fit"] == "held":
            share = AT.held_share(ch.rig, carrier.rig)
            want, have = (AT.height(carrier.rig) * carrier.k * share if share else 0.0), AT.longest(ch.rig)
            if want > 0 and have > 0:
                ch.k = want / have
            else:
                v.notes.append(f"{e['where']}.fit: held needs a real size (asset size_cm) on {ch.id} and "
                               f"{e['to']}; {ch.id} keeps its size")
            return
        part = AT.find_part(carrier.rig, e.get("fit_to") or e["part"])
        want = AT.width(carrier.rig, part) * carrier.k * e["fit"] if part is not None else 0.0
        have = AT.width(ch.rig)
        if want > 0 and have > 0:
            ch.k = want / have
        else:
            v.notes.append(f"{e['where']}.fit: {e['to']}'s part {e.get('fit_to') or e['part'] or 'root'} has no "
                           "drawn width; "
                           f"{ch.id} keeps its size")
    for c in chars.values():
        size(c)


def _emit_marked(v: _V, where: str, rig: Dict[str, Any], cid: str, low: Dict[str, Any], lib: "Lib"
                 ) -> Dict[str, Any]:
    """A beat of this character plays an emitter clip (rain / snow / steam) and the rig has no emitter part: its
    prop part (std prop) becomes one with that preset (copied rig)."""
    from src.gallery.visuals import prop_motion as PM
    if PM.emitters(rig):
        return rig
    want = ""
    for b in low.get("beats") or []:
        if not isinstance(b, dict):
            continue
        bl = {_BEAT_ALIASES.get(_snake(k), _snake(k)): x for k, x in b.items()}
        if _snake(bl.get("who")) != cid or not isinstance(bl.get("do"), str):
            continue
        name = M.ALIASES.get(_snake(bl["do"]), _snake(bl["do"]))
        if name in _C.PROP_EMIT_PRESETS:
            want = name
            break
    if not want:
        return rig
    part = next((p for p in rig["parts"] if p.get("std") == "prop" or p["id"] == "prop"), None)
    if part is None:
        v.notes.append(f"{where}: {want} needs a part that emits: a prop part (std prop) or a part with emit; "
                       "nothing falls")
        return rig
    spec, _e = PM.emit_spec(want)
    return {**rig, "parts": [{**p, "emit": spec} if p is part else p for p in rig["parts"]]}


def _attach_part_check(v: _V, e: Dict[str, Any], chars: Dict[str, Char]) -> None:
    """The attach target's part exists (by id or standard joint)."""
    from src.gallery.visuals import attach as AT
    rig = chars[e["to"]].rig
    if AT.find_part(rig, e["part"]) is None:
        names = AT.part_names(rig)
        v.err(e["where"] + ".part", f"{e['to']} has parts {', '.join(names[:24])}" + _close(e["part"], names))


def _pixel_cast(chars: Dict[str, Char]) -> None:
    """pixel-style characters on one grid (rig_render.pixel_grid): each rig copy gets the pixel_cells that make its
    cell the cast's cell; tiny props grow to a few cells."""
    from src.gallery.visuals import rig_render as RR
    grid = RR.pixel_grid({c.id: (c.rig, c.k) for c in chars.values()})
    for cid, (cells, mult) in grid.items():
        c = chars[cid]
        c.k *= mult
        c.rig = {**c.rig, "render": {**(c.rig.get("render") or {}), "pixel_cells": cells}}
    if grid:
        c0 = chars[next(iter(grid))]
        chars_cell = RR.asset_size(c0.rig) * c0.k / grid[c0.id][0]
        for c in chars.values():
            c.pixel_cell = chars_cell
    return None


def _pixel_scenery(chars: Dict[str, Char], plant_chars: List[Tuple[str, Char]], back: List[Dict[str, Any]]
                   ) -> List[Dict[str, Any]]:
    """Every actor pixel style -> scenery plants and back layers on the same grid (a sprite on smooth vector grass
    clashed)."""
    actors = [c for c in chars.values() if c.rig.get("kind") not in ("plant", "object")] or list(chars.values())
    cell = getattr(actors[0], "pixel_cell", None) if actors else None
    from src.gallery.visuals import rig_render as RR
    if not cell or not all(RR.options(c.rig)["mode"] == "pixel" for c in actors):
        return back
    for _layer, pc in plant_chars:
        cells = max(1.0, RR.asset_size(pc.rig) * pc.k / cell)
        pc.rig = {**pc.rig, "render": {**(pc.rig.get("render") or {}), "mode": "pixel", "pixel_cells": cells,
                                       "pixel_palette": "rig"}}
    fx = [{"kind": "pixel_art", "size": round(cell, 3), "colours": "", "alpha": "cut"}]
    out: List[Dict[str, Any]] = []
    for e in back:
        if isinstance(e, dict) and e.get("type") == "group" and e.get("depth") is not None:
            out.append({**e, "effects": list(e.get("effects") or []) + fx})
        elif out and out[-1].get("_loose"):
            out[-1]["children"].append(e)
        else:
            out.append({"type": "group", "_loose": True, "children": [e], "effects": fx})
    for e in out:
        e.pop("_loose", None)
    return out


def _solo_talk(chars: Dict[str, Char], low: Dict[str, Any]) -> bool:
    """One character (scenery rigs aside) with a face or face beats (say / expression / line): framed tighter
    (CUTOUT_FRAME_FILL_SOLO) so the face reads."""
    actors = [c for c in chars.values() if c.rig.get("kind") not in ("plant", "object")]
    if len(actors) != 1:
        return False
    if actors[0].face:
        return True
    from src.gallery.visuals.face_rig import BEAT_KEYS
    beats = low.get("beats") if isinstance(low.get("beats"), list) else []
    return any(isinstance(b, dict) and any(_snake(k) in BEAT_KEYS for k in b) for b in beats)


def _jump_mult(val: Any) -> Optional[float]:
    """A beat's ``jump`` value -> its rise as a share of the character's height (None: explicit px height)."""
    if isinstance(val, dict):
        low = {_snake(k): x for k, x in val.items()}
        if _num(low.get("height")) is not None:
            return None
        val = low.get("preset") or low.get("size") or "jump"
    if isinstance(val, str):
        return float(_C.CUTOUT_JUMP_HEIGHTS.get(_snake(val), 1.0))
    return float(_C.CUTOUT_JUMP_HEIGHTS["jump"])


def _jumpers(chars: Dict[str, Char], low: Dict[str, Any]) -> Dict[str, float]:
    """Id -> the highest rise (x its height) on its beats: ``jump`` key = its preset (big = 1.6), ``do: jump`` =
    CUTOUT_JUMP_HEADROOM. They need that much room above the head."""
    out: Dict[str, float] = {}
    for b in low.get("beats") if isinstance(low.get("beats"), list) else []:
        if isinstance(b, dict):
            bl = {_snake(k): x for k, x in b.items()}
            who = _snake(bl.get("who") or "")
            m = 0.0
            if bl.get("jump") not in (None, False, ""):
                m = _jump_mult(bl["jump"]) or 0.0
            if _snake(bl.get("do") or "") in ("jump", "leap"):
                m = max(m, _C.CUTOUT_JUMP_HEADROOM)
            if m > 0:
                out[who] = max(out.get(who, 0.0), m)
    return out


def _says(low: Dict[str, Any]) -> bool:
    """Any beat speaks a line (say): framed medium-close unless a size is given."""
    beats = low.get("beats") if isinstance(low.get("beats"), list) else []
    return any(isinstance(b, dict) and b.get("say") not in (None, "", False) for b in beats)


def _apart_ids(chars: Dict[str, Char]) -> set:
    """Props and plants on a far plane (background, or a layer with depth > 0) that no actor shares (three oaks on
    a far layer) are scenery: they neither set the cast's scale nor shrink it."""
    actors = [c for c in chars.values() if c.rig.get("kind") not in ("plant", "object")]

    def plane(c) -> str:
        return _snake((getattr(c, "place", None) or {}).get("layer") or "") or "midground"
    planes = {plane(c) for c in actors}
    return {c.id for c in chars.values() if actors and c not in actors and plane(c) not in planes
            and getattr(c, "far_plane", False)}


def _frame_fit(chars: Dict[str, Char], stage: Stage, solo: bool = False,
               jumpers: Optional[Dict[str, float]] = None, talk: bool = False, auto: bool = False) -> None:
    """Sizes relative to the frame: the biggest rig at "medium" fills CUTOUT_FRAME_FILL of the frame (the tighter
    of height / width), everyone else keeps their size against it; words / numbers in ``size`` multiply
    that."""
    if not chars:
        return
    actors = [c for c in chars.values() if c.rig.get("kind") not in ("plant", "object")]
    cast = not solo and bool(actors) and not any(getattr(c, "size_given", False) for c in chars.values())
    auto = auto and not solo and any(not getattr(c, "size_given", False) for c in actors)
    talk = talk and not any(getattr(c, "size_given", False) for c in chars.values())
    apart = _apart_ids(chars)
    fit = [c for c in chars.values() if c.id not in apart and (not auto or not getattr(c, "size_given", False)
           or c.rig.get("kind") in ("plant", "object"))] or list(chars.values())
    k = fit_scale([c.rig for c in fit], stage.W, stage.H, solo=solo, cast=cast or auto, talk=talk, auto=auto,
                  scales=[getattr(c, "real", 1.0) for c in fit])
    room = stage.ground - _C.CUTOUT_SAFE_MARGIN * stage.H
    shrink = 1.0
    from src.gallery.visuals.assets import fit_box
    for c in chars.values():
        c.k = k * getattr(c, "size", 1.0)
        x0, y0, x1, y1 = fit_box(c.rig)
        tall = max(1.0, y1 - y0) * (1.0 + (jumpers or {}).get(c.id, 0.0))
        if room > 0 and tall * c.k > room and c.id not in apart:
            shrink = min(shrink, max(_C.CUTOUT_JUMP_MIN_FIT if c.id in (jumpers or {}) else 0.0, room / (tall * c.k)))
    for c in chars.values():
        if c.id in apart:
            x0, y0, x1, y1 = fit_box(c.rig)
            c.k = min(c.k, 0.98 * stage.ground / max(1.0, y1 - y0))
            continue
        c.k *= shrink
        if c.id in (jumpers or {}) and room > 0:
            x0, y0, x1, y1 = R.bounds(c.rig)
            h = max(1.0, y1 - y0) * c.k
            cap = room / h - 1.0
            if cap < jumpers[c.id] - 1e-6:
                c.jump_cap = max(0.0, cap)
            if h > room:
                c.k *= room / h


def fit_scale(rigs: List[Dict[str, Any]], W: float, H: float, solo: bool = False, cast: bool = False,
              talk: bool = False, auto: bool = False, scales: Optional[List[float]] = None) -> float:
    """The cast's frame-fit scale (rig units -> px) at size 1 / "medium" (see _frame_fit). Also used by storyboard
    character blocks (seeded box, default size). ``scales``: each rig's real-size factor."""
    from src.gallery.visuals.assets import fit_box
    sc = list(scales or [])
    boxes = [tuple(v * (sc[i] if i < len(sc) else 1.0) for v in fit_box(r)) for i, r in enumerate(rigs)] \
        or [(0.0, 0.0, 1.0, 1.0)]
    h = max(max(1.0, y1 - y0) for x0, y0, x1, y1 in boxes)
    w = max(max(1.0, x1 - x0) for x0, y0, x1, y1 in boxes)
    fh, fw = (_C.CUTOUT_FRAME_FILL_SOLO,) * 2 if solo else _C.CUTOUT_FRAME_FILL
    if cast and not solo:
        fh = max(fh, _C.CUTOUT_FRAME_FILL_AUTO if auto else _C.CUTOUT_FRAME_FILL_CAST)
        if auto and H > W:
            fh = min(fh, _C.CUTOUT_FRAME_FILL_PORTRAIT)
    if talk:
        fh = max(fh, _C.CUTOUT_FRAME_FILL_TALK)
    lo, hi = _C.CUTOUT_FRAME_FILL_CLAMP
    k = min(fh * H / h, fw * W / w)
    u = min(W, H) / 720.0
    return max(lo * u, min(hi * H / 720.0, k))


def _suits_note(v: _V, where: str, ch: "Char", name: Any) -> None:
    """A prop clip the item's group does not suit (ASSET_PROP_CLIP_RULES: no spinning beds) plays as asked (it may
    be on purpose) with a note, like a clip made for another kind."""
    from src.gallery.visuals import prop_motion as PM
    if not name or PM.clip_suits(ch.rig, name):
        return
    n = f"{where}: {name} does not suit {ch.rig.get('name') or ch.id} (its group stays still or moves another " \
        "way, e.g. no drifting birds or jumping fish; the check sheet leaves it out); played as asked"
    if n not in v.notes:
        v.notes.append(n)


def _map_check(v: _V, where: str, mp: Any, rig: Dict[str, Any]) -> None:
    """A ``map`` {clip joint: rig part} whose part the rig lacks is an error naming its parts (was dropped
    silently: the joint just did not move)."""
    if mp in (None, "", {}):
        return
    if not isinstance(mp, dict):
        v.err(where, '{clip joint: rig part}, e.g. {"tail_1": "scarf"}')
        return
    index = R.joint_index(rig)
    for k, x in mp.items():
        if _snake(x) not in index:
            have = list(index)
            v.err(f"{where}.{k}", f"{rig.get('name') or 'the rig'} has no part {x!r}; parts / joints: "
                  + ", ".join(have) + _close(_snake(x), have))


def _bind(ch: Char, clip: Dict[str, Any], extra_map: Optional[Dict[str, str]] = None) -> M.Bound:
    return M.retarget(clip, ch.rig, {**ch.mapping, **(extra_map or {})} or None)


def _pose_clip(v: _V, where: str, pose: Any, keys: Any, ch: Char) -> Optional[Dict[str, Any]]:
    """L3: a held pose or keyed poses -> a one-shot clip (times in s within the beat)."""
    chans: Dict[str, Dict[str, list]] = {}
    if pose:
        if not isinstance(pose, dict):
            v.err(where + ".pose", '{joint: degrees} or {joint: {rotate, x, y, scale, scale_x, scale_y, swap, z}}')
            return None
        for j, val in pose.items():
            props = val if isinstance(val, dict) else {"rotate": val}
            for p, x in props.items():
                chans.setdefault(_snake(j), {})[_snake(p)] = [[0, x], [1, x]] if _snake(p) not in M.STEP_PROPS \
                    else [[0, x]]
    length = 1.0
    if keys:
        if not isinstance(keys, list) or not all(isinstance(k, dict) for k in keys):
            v.err(where + ".keys", '[{"t": 0, "pose": {"head": 0}}, {"t": 0.5, "pose": {"head": 20}, "ease": "out"}]')
            return None
        ts = [_num(k.get("t")) for k in keys]
        if None in ts:
            v.err(where + ".keys", "every key needs t (seconds from the beat start)")
            return None
        length = max(0.05, max(ts))
        for k, t in zip(keys, ts):
            e = _snake(k.get("ease") or "in_out")
            for j, val in (k.get("pose") or {}).items():
                props = val if isinstance(val, dict) else {"rotate": val}
                for p, x in props.items():
                    chans.setdefault(_snake(j), {}).setdefault(_snake(p), []).append([t / length, x, e])
            for p, x in (k.get("root") or {}).items():
                lo, hi = -_C.CUTOUT_ROOT_KEY_UP_MAX, _C.CUTOUT_ROOT_KEY_DOWN_MAX
                n, u = _num(x), ch.rig["unit"]
                if _snake(p) == "y" and n is not None and not lo <= n <= hi:
                    x = max(lo, min(hi, n))
                    note = (f"{where}.keys: root y {n:g} read as {n:g} body units = {abs(n) * u:g} rig px; "
                            f"clamped to {x:g} ({abs(x) * u:g} rig px; down at most {hi:g}, up {-lo:g}). Root x / y "
                            f"are body units ({u:g} rig px each): about 0.05-0.3 is a dip or rise")
                    if note not in v.notes:
                        v.notes.append(note)
                elif _snake(p) == "x" and n is not None and abs(n) > -lo:
                    note = (f"{where}.keys: root x {n:g} is in body units ({u:g} rig px each), so {ch.id} "
                            f"moves {abs(n) * u:g} rig px; for a walk use a beat with to / path")
                    if note not in v.notes:
                        v.notes.append(note)
                chans.setdefault("root", {}).setdefault(_snake(p), []).append([t / length, x, e])
    if not chans:
        v.err(where, 'do "pose" needs pose {joint: degrees} or keys [{t, pose}]; joints of '
              + f"{ch.rig['name']}: " + ", ".join(dict.fromkeys(p["std"] or p["id"] for p in ch.rig["parts"])))
        return None
    clip, errors = M.validate_clip({"name": "pose", "kind": "once", "length": length, "channels": chans})
    for e in errors[:4]:
        v.err(where, e)
    return clip if not errors else None


def _face_approachers(v: _V, low: Dict[str, Any], chars: Dict[str, Char]) -> None:
    """A character with no facing of its own and no move of its own faces the first one whose beat goes ``to`` it."""
    beats = [b for b in low.get("beats") or [] if isinstance(b, dict)]
    movers = set()
    for b in beats:
        bl = {_snake(k): x for k, x in b.items()}
        if bl.get("to") not in (None, "") or bl.get("path") or bl.get("flee") not in (None, False, ""):
            movers.add(_snake(bl.get("who")))
        if bl.get("flee") not in (None, False, "") and isinstance(bl.get("to"), str):
            movers.add(_snake(bl["to"]))
    done = set()
    for b in beats:
        bl = {_snake(k): x for k, x in b.items()}
        who, to = _snake(bl.get("who")), bl.get("to")
        tgt = chars.get(_snake(to)) if isinstance(to, str) else None
        me = chars.get(who)
        if tgt is None or me is None or tgt is me or tgt.id in done or tgt.id in movers \
                or getattr(tgt, "facing_given", False) or tgt.rig.get("kind") in ("plant", "object") \
                or getattr(tgt, "attach_events", None):
            continue
        done.add(tgt.id)
        want = 1 if me.x > tgt.x else -1
        if want != tgt.facing:
            tgt.facing = want
            v.notes.append(f"{tgt.id} faces {me.id}, who comes to it (facing on {tgt.id} sets it)")


def _face_ensemble(v: _V, low: Dict[str, Any], lib: "Lib", chars: Dict[str, Char]) -> None:
    """An ensemble (3+ characters) standing in place: each one with no facing of its own faces the first speaker (a
    say beat), else the group's middle (was: everyone facing right in single file)."""
    cast = [c for c in chars.values() if c.rig.get("kind") not in ("plant", "object")]
    if len(cast) < 3:
        return
    beats = [{_snake(k): x for k, x in b.items()} for b in low.get("beats") or [] if isinstance(b, dict)]
    moving = set()
    for bl in beats:
        clip = lib.clip(bl.get("do"))[0] if isinstance(bl.get("do"), str) else None
        if bl.get("to") not in (None, "") or bl.get("path") or (clip or {}).get("travel"):
            moving.add(_snake(bl.get("who")))
    speaker = next((chars.get(_snake(bl.get("who"))) for bl in beats if bl.get("say") not in (None, "", False)), None)
    mid = sum(c.x for c in cast) / len(cast)
    turned = []
    for c in cast:
        if c.id in moving or getattr(c, "facing_given", False):
            continue
        tx = speaker.x if speaker is not None and speaker is not c else mid
        if abs(tx - c.x) < 1.0:
            continue
        want = 1 if tx > c.x else -1
        if want != c.facing:
            c.facing = want
            turned.append((c.id, f"{speaker.id}, who speaks" if speaker is not None and speaker is not c
                           else "the middle of the group"))
    for what in dict.fromkeys(w for _c, w in turned):
        who = [c for c, w in turned if w == what]
        v.notes.append(f"{', '.join(who)} face{'s' if len(who) == 1 else ''} {what} (an ensemble standing in place; "
                       "facing on a character sets it)")


def _solve_order(raw: List[Any]) -> List[int]:
    """Beats are solved in start order (a beat listed after a later-starting one of the same character read a
    position that did not exist yet and slid back). A numeric start opens a group; then / with_previous and
    unstarted beats stay with the beat listed before them (they read it). Groups sort by start, ties keep
    list order."""
    groups: List[Tuple[float, List[int]]] = []
    for i, b in enumerate(raw):
        st = None
        if isinstance(b, dict):
            for k, x in b.items():
                if _BEAT_ALIASES.get(_snake(k), _snake(k)) == "start":
                    st = _num(x)
        if st is not None or not groups:
            groups.append((max(0.0, st or 0.0), [i]))
        else:
            groups[-1][1].append(i)
    return [i for _k, g in sorted(groups, key=lambda kg: kg[0]) for i in g]


def _caption_style(v: _V, where: str, bl: Dict[str, Any]) -> str:
    """A say beat's caption: bubble | subtitle | false ("off"); "" = the top-level one."""
    raw = bl.get("caption")
    if raw in (None, ""):
        return ""
    if raw is False or _snake(raw) in ("false", "off", "none"):
        return "off"
    if isinstance(raw, str) and _snake(raw) in _C.CUTOUT_CAPTION_STYLES:
        return _snake(raw)
    v.err(where + ".caption", " | ".join(_C.CUTOUT_CAPTION_STYLES) + " | false (this line only), got "
          + repr(raw) + (_close(_snake(raw), _C.CUTOUT_CAPTION_STYLES) if isinstance(raw, str) else ""))
    return ""


class _Line:
    """A narration line (a say beat with no who) as a step of the story."""

    def __init__(self, t0: float, t1: float, text: str, where: str):
        self.t0, self.t1, self.text, self.where = t0, t1, text, where


def _narration(v: _V, where: str, bl: Dict[str, Any], step: List[Any], prev: Any, tempo: float
               ) -> Optional["_Line"]:
    """A say beat with no who: narration, a subtitle with no speaker; timed like a beat (start / wait / length;
    default: after the beat above, for its reading time)."""
    bad = [k for k in bl if k not in ("say", "start", "wait", "length", "caption", "who", "do")]
    for k in bad:
        v.err(f"{where}.{k}", "a narration line (say with no who) takes say, start, wait, length; give who to "
                              "have a character speak it")
    text = bl.get("say")
    if not isinstance(text, str) or not text.strip():
        v.err(where + ".say", "the line's text")
        return None
    if _caption_style(v, where, bl) == "bubble":
        v.err(where + ".caption", "a narration line is a subtitle (no speaker to point at); give who for a bubble")
    st = bl.get("start")
    if _num(st) is not None:
        start = max(0.0, float(st) / tempo)
    elif st not in (None, "") and _snake(st) == "with_previous" and prev is not None:
        start = getattr(prev, "turn", (prev.t0,))[0]
    elif st not in (None, ""):
        v.err(where + ".start", "with_previous (with the beat above), seconds, or leave it out (after the beat "
                                "above ends)")
        start = 0.0
    else:
        start = max([s.t1 for s in step] or [0.0])
    start += (_word(v, where + ".wait", bl.get("wait"), TIMINGS, "wait", 0, 60) or 0.0) / tempo
    length = _word(v, where + ".length", bl.get("length"), TIMINGS, "length", 0.05, 120)
    t1 = start + (length / tempo if length is not None else _read_seconds(text.strip()))
    line = _Line(start, t1, text.strip(), where)
    v.narration = getattr(v, "narration", []) + [line]
    return line


def _give_stand_gap(ch: Char, nxt: Optional[Dict[str, Any]], chars: Dict[str, Char], t: float) -> float:
    """The next beat a give of what ``ch`` holds (not hand to hand): its gap (aim.held_gap), so the walk stands
    that much further back; else 0."""
    from src.gallery.visuals import aim as _AIM
    if not nxt or nxt.get("tip") or _snake(nxt.get("do")) != "give" or _snake(nxt.get("what")) not in chars:
        return 0.0
    to = nxt.get("to")
    if isinstance(to, dict) and "hand" in str(to.get("part") or "") and _AIM.arms(ch.rig):
        return 0.0
    return _AIM.held_gap(ch, chars[_snake(nxt.get("what"))], t, _snake(nxt.get("with") or ""),
                         _snake(nxt.get("hand") or "near"))


def _free_hands(raw: List[Any], chars: Dict[str, Char]) -> None:
    """A body whose drawing holds something (a staff, a club) and whose near hand gets work here (a reach, a held
    thing, a clip that puts it somewhere) holds that in the far hand from the start."""
    from src.gallery.visuals import aim as _AIM
    from src.gallery.visuals import attach as AT
    full = {cid for cid, ch in chars.items() if _is_body(ch) and AT.in_hand(ch.rig, "near")}
    works = set()
    for b in raw if full else ():
        if isinstance(b, dict) and isinstance(b.get("do"), str) and _snake(b["do"]) in _C.CUTOUT_AIM_CLIPS \
                and _snake(b.get("hand") or "near") != "far" and _snake(b.get("with") or "hand") == "hand":
            works.add(_snake(b.get("who")))
        elif isinstance(b, dict):
            clip = b["do"] if isinstance(b.get("do"), dict) else M.builtin(b.get("do")) if isinstance(b.get("do"), str) \
                else None
            sets = [(clip or {}).get("channels")] + list(((clip or {}).get("by_kind") or {}).values())
            if any(isinstance(s, dict) and isinstance(s.get("hand_r"), dict)
                   and {"to", "ahead", "up"} & set(s["hand_r"]) for s in sets):
                works.add(_snake(b.get("who")))
    for cid in full:
        ch = chars[cid]
        near = {x for c in _AIM.arms(ch.rig, "near") for x in c}
        if cid in works or any(e.get("to") == cid and e.get("part") in near for c in chars.values()
                               for e in c.attach_events):
            ch.rig = AT.near_hand_free(ch.rig) or ch.rig


def _beats(v: _V, low: Dict[str, Any], lib: Lib, chars: Dict[str, Char], stage: Stage) -> None:
    raw = low.get("beats") or []
    if not isinstance(raw, list):
        v.err("beats", 'a list like [{"who": "fox", "do": "walk", "to": "right"}]')
        return
    from src.gallery.visuals import verbs as _VB
    raw = _VB.expand(v, raw, chars)
    low["beats"] = raw
    _free_hands(raw, chars)
    prev: Optional[Seg] = None
    step: List[Seg] = []
    for i in _solve_order(raw):
        b = raw[i]
        where = f"beats[{i}]"
        in_verb = isinstance(b, dict) and "_verb_where" in b
        if in_verb:
            where = b["_verb_where"]
            b = {k: x for k, x in b.items() if k != "_verb_where"}
        if not isinstance(b, dict):
            v.err(where, '{"who": "<character id>", "do": "<motion>", ...}')
            continue
        bl = {_BEAT_ALIASES.get(_snake(k), _snake(k)): x for k, x in b.items()}
        for k in bl:
            if k in M.COMMON_PARAMS and k not in _BEAT_KEYS:
                v.err(f"{where}.{k}", f'a motion param: params {{"{k}": 1.2}} (L2 numbers; params: '
                      + ", ".join(M.COMMON_PARAMS) + ")")
            elif k not in _BEAT_KEYS:
                _unknown(v, where, k, _MISPLACED_BEAT, _BEAT_KEYS)
        if bl.get("who") in (None, "") and bl.get("do") in (None, "") and bl.get("say") not in (None, "", False):
            line = _narration(v, where, bl, step, prev, getattr(stage, "tempo", 1.0))
            if line is not None:
                prev, step = line, [line]
            continue
        who = _snake(bl.get("who"))
        ch = chars.get(who)
        if ch is None:
            if who not in v.refused:  # A character already refused is not named again per beat
                v.err(where + ".who", f"one of {', '.join(chars) or '(no characters)'}" + _close(who, chars))
            continue
        do = bl.get("do")
        if do in (None, ""):
            v.err(where + ".do", "a motion: " + ", ".join(lib.motion_names()) + ", pose")
            continue
        seat = _seat_of(ch, bl, chars) if in_verb else None
        if seat is not None and seat[1].get("use") == "stand" and isinstance(do, dict):
            do = _upright_clip(do)
            for k in ("to", "attach"):
                if isinstance(bl.get(k), dict):
                    bl[k] = {**bl[k], "point": "top", **({"self": "ground"} if k == "attach" else {})}
        elif seat is not None and seat[1].get("use") == "sit" and isinstance(bl.get("attach"), dict):
            bl["attach"] = {**bl["attach"], "point": "top"}
        is_state = False
        if isinstance(do, str) and _snake(do) == "pose" or (do is None and (bl.get("pose") or bl.get("keys"))):
            clip = _pose_clip(v, where, bl.get("pose"), bl.get("keys"), ch)
        elif isinstance(do, str) and _snake(do) in (ch.rig.get("states") or {}):
            from src.gallery.visuals import assets as AS
            clip = AS.state_clip(ch.rig, do)
            is_state = True
        else:
            clip, errs = lib.clip(do, ch.rig)
            for e in errs[:4]:
                v.err(where + ".do", e)
            if clip is not None and (bl.get("pose") or bl.get("keys")):
                v.err(where, 'pose / keys go with do "pose" (a held or keyed pose)')
        if clip is None:
            continue
        if not M.suits(clip, ch.rig):
            out = M.left_out(clip, ch.rig)
            verb = _VB.find(clip["name"]) if out else None
            v.notes.append(f"{clip['name']} is not made for {out} bodies; {ch.id} ({_noun(ch)}) is one: it plays, but "
                           "may look wrong" + (_VB.instead(verb, ch.rig) if verb else " (pick another motion)")
                           if out else
                           f"{clip['name']} is made for {'/'.join(clip['for'])} rigs; {ch.id} "
                           f"({_noun(ch)}) is drawn as a {ch.rig['kind']} rig.")
        _suits_note(v, where, ch, clip.get("name"))
        mp = bl.get("map") if isinstance(bl.get("map"), dict) else None
        _map_check(v, where + ".map", bl.get("map"), ch.rig)
        if in_verb and getattr(where, "hide", None):
            clip = _look_out(ch, clip, chars, where.hide, _snake(bl.get("facing") or "") == "turn")
        bound = _bind(ch, clip, {_snake(k): _snake(x) for k, x in (mp or {}).items()})
        for n in bound.notes:
            if n not in v.notes:
                v.notes.append(n)
        clip = bound.clip
        seg = Seg(clip=clip, bound=bound)
        seg.where, seg.fixed = where, bl.get("length") is not None
        seg.paced = bl.get("speed") not in (None, "")  # An asked speed is never hurried
        seg.from_rest = seg.state = is_state
        # The call's own pose / keys / clip: measured by pose_read, never corrected
        seg.own = bool(isinstance(do, dict) or not isinstance(do, str) or _snake(do) == "pose"
                       or lib.key(do) in lib.motions)
        seg.verb = in_verb
        seg.amp_given = (isinstance(bl.get("params"), dict) and "amp" in bl["params"]) or "amp" in ch.params
        if not seg.own and not is_state:
            _head_gesture_gain(ch, seg)
        given = {**ch.params}
        params = bl.get("params") or {}
        if not isinstance(params, dict):
            v.err(where + ".params", "{name: number}; names: " + ", ".join(M.param_names(clip)))
            params = {}
        for k, x in params.items():
            if _snake(k) not in M.param_names(clip):
                v.err(f"{where}.params.{k}", f"one of {', '.join(M.param_names(clip))}" + _close(_snake(k),
                                                                                              M.param_names(clip)))
            elif _num(x) is None:
                v.err(f"{where}.params.{k}", "a number")
            else:
                given[_snake(k)] = _num(x)
        base_env = M.param_env(clip, given)
        sp = _word(v, where + ".speed", bl.get("speed"), SPEEDS, "speed", 0.1, 5)
        tempo = getattr(stage, "tempo", 1.0)
        sp_all = (sp if sp is not None else 1.0) * tempo
        if abs(sp_all - 1.0) > 1e-9:
            if clip["kind"] == "cycle" and clip.get("travel", 0) > 0 and sp_all > 1 and "stride" not in params:
                st = min(sp_all, _C.CUTOUT_SPEED_STRIDE_MAX)
                given["stride"] = given.get("stride", M.param_env(clip, {})["stride"]) * st
                sp_all /= st
            given["speed"] = given.get("speed", 1.0) * sp_all
        if clip["kind"] == "cycle" and clip.get("travel", 0) > 0:
            given["speed"] = given.get("speed", 1.0) * _readable_pace(clip, ch, stage, base_env)
        if ch.vary:
            for k, amt in (("speed", 0.06), ("stride", 0.06), ("amp", 0.12), ("bounce", 0.1)):
                if k not in params:
                    given[k] = given.get(k, M.param_env(clip, {})[k]) * (1 + amt * (2 * _seed(ch.id, k, clip["name"]) - 1))
        seg.env = M.param_env(clip, given)
        # Start  no start = when the step above ends (that beat and the beats started with it), never inside
        # this character's own running beat; with_previous = with the beat above; seconds
        st = bl.get("start")
        sk = "" if st in (None, "") or _num(st) is not None else _snake(st)
        if _num(st) is not None:
            if float(st) < 0:
                v.err(where + ".start", "seconds from 0 (or with_previous; leave it out to follow the beat above)")
            start = max(0.0, float(st) / tempo)
            step = []
        elif sk:
            if sk not in STARTS:
                v.err(where + ".start", "with_previous (with the beat above), seconds, or leave it out (after the "
                                        "beat above ends)" + _close(sk, STARTS))
                sk = ""
            if sk == "with_previous" and prev:
                start = getattr(prev, "turn", (prev.t0,))[0]
            else:
                start = ch.end()
        if not sk and _num(st) is None:
            start = max([s.t1 for s in step] + [ch.end()]) if step else ch.end()
            step = []
        wait = _word(v, where + ".wait", bl.get("wait"), TIMINGS, "wait", 0, 60)
        start += (wait or 0.0) / tempo
        said = bl.get("say")
        if said not in (None, "", False) and _num(st) is None:
            start = _after_busy(v, where, ch, chars, start)
        elif said not in (None, "", False):
            _busy_overlap_note(v, where, ch, chars, start)
        seg.t0 = start
        seg.additive = bool(clip.get("additive")) or _snake(bl.get("layer")) == "add"
        place = {k: bl[k] for k in ("layer", "above", "below", "front", "back") if bl.get(k) not in (None, "")
                 and not (k == "layer" and _snake(bl[k]) == "add")}
        if place:
            ch.restack = getattr(ch, "restack", []) + [(start, place, where)]
        if bl.get("z") not in (None, ""):
            bz = _num(bl.get("z"))
            if bz is None:
                v.err(where + ".z", "a number from the beat start (higher = in front in the layer); "
                                    "z \"ground\" goes on the character itself")
            else:
                ch.z_keys.append((start, bz))
        bw = _word(v, where + ".blend", bl.get("blend"), TIMINGS, "blend", 0, 3)
        seg.blend = bw if bw is not None else (clip.get("blend") if clip.get("blend") is not None else _C.CUTOUT_BLEND_SECONDS)
        x0, y0 = ch.pos_at(start)
        if bl.get("from") not in (None, ""):
            got = _place_x(v, where + ".from", bl["from"], stage, chars, ch, start)
            if got:
                x0, y0 = got[0], got[1]
        seg.x0, seg.y0 = seg.x1, seg.y1 = x0, y0
        unit_px = ch.rig["unit"] * ch.k
        cyc = clip["kind"] == "cycle"
        led = None  # the paced reach this layer plays over: its cycles and its end follow it
        if seg.additive and cyc and sk == "with_previous":
            led = next((s for s in reversed(step) if not s.additive), None)
            if getattr(led, "aim_beat", None) is None or led.aim_beat.cycle.get("path", "none") == "none":
                led = None
            elif led.aim_beat.pace_k != 1.0:
                seg.env["speed"] = seg.env.get("speed", 1.0) / led.aim_beat.pace_k
        speed = seg.env.get("speed", 1.0)
        stride = seg.env.get("stride", 1.0)
        seg.travel_px = clip.get("travel", 0.0) * unit_px * max(0.2, stride)
        length = _word(v, where + ".length", bl.get("length"), TIMINGS, "length", 0.05, 120)
        if length is not None:
            length /= tempo
        seg.brief = length is None and _state_only(bl)
        if seg.brief:
            length = _C.CUTOUT_STATE_BEAT_SECONDS / tempo
        times = _num(bl.get("times"))
        if bl.get("times") not in (None, "") and (times is None or times <= 0):
            v.err(where + ".times", "cycles to play, a number above 0 (e.g. 2)")
            times = None
        curve = _snake(bl.get("speed_curve") or "steady")
        if curve not in CURVES:
            v.err(where + ".speed_curve", f"one of {', '.join(c for c in CURVES if '_' in c or c == 'steady')}")
            curve = "steady"
        seg.curve = CURVES[curve]
        facing_raw = _snake(bl.get("facing") or "auto")
        face_to = chars.get(facing_raw) if facing_raw not in FACINGS and facing_raw != ch.id else None
        if facing_raw not in FACINGS and face_to is None:
            others = [c for c in chars if c != ch.id]
            v.err(where + ".facing", f"one of {', '.join(FACINGS)}"
                  + (f", or a character id to face ({', '.join(others[:6])})" if others else "")
                  + _close(facing_raw, tuple(FACINGS) + tuple(others)))
            facing_raw = "auto"
        if seat is not None and bl.get("attach") and (facing_raw == seat[0].id
                                                      or facing_raw == "turn" and seat[1].get("faces")):
            facing_raw, face_to = ("right" if _seat_facing(*seat, start) > 0 else "left"), None
        cur_face = ch.facing_at(start)
        target = None
        fled = None
        aim_kind = clip.get("name") if clip.get("builtin") and clip.get("name") in _C.CUTOUT_AIM_CLIPS else ""
        if aim_kind:
            from src.gallery.visuals import aim as _AIM
            seg.aim_beat = _AIM.parse(v, where, bl, aim_kind, ch, chars, stage)
            seg.aim_where = where
            seg.own = True  # the call's target: pose_read measures, never turns the arm off it
            if seg.aim_beat is not None and seg.aim_beat.repeats and length is None:
                seg.aim_beat.in_s = clip["length"] / speed * _C.CUTOUT_AIM_IN
                length = seg.aim_beat.in_s + seg.aim_beat.repeats * float(seg.aim_beat.cycle.get("period", 1.0))
        elif [k for k in _AIM_KEYS if bl.get(k) not in (None, "")]:
            k = next(k for k in _AIM_KEYS if bl.get(k) not in (None, ""))
            v.err(f"{where}.{k}", f"{k} goes with do {' | '.join(_C.CUTOUT_AIM_CLIPS)} (an action at a target), "
                                  f"not {clip.get('name') or 'this motion'}")
        elif bl.get("path") not in (None, "", []):
            pts = bl.get("path")
            clean = []
            for pi, p in enumerate(pts if isinstance(pts, list) else []):
                if not (isinstance(p, (list, tuple)) and len(p) == 2):
                    continue
                try:
                    clean.append((_U.position(p[0], "x", (stage.W, stage.H), where=f"{where}.path[{pi}][0]"),
                                  _U.position(p[1], "y", (stage.W, stage.H), where=f"{where}.path[{pi}][1]")))
                    v.frac(f"{where}.path[{pi}][0]", p[0])
                    v.frac(f"{where}.path[{pi}][1]", p[1])
                except _U.UnitError:
                    clean = []
                    break
            if len(clean) < 2:
                v.err(where + ".path", "[[x, y], ...] at least 2 points; each x, y in px, \"NN%\" of the frame "
                                       "or position words (x left_edge ... right_edge, y top_edge ... bottom_edge)")
            else:
                clean = _path_safe(v, where, ch, clean, stage)
                seg.path = clean
                seg.x0, seg.y0 = clean[0]
                seg.x1, seg.y1 = clean[-1]
                seg.moves = True
        elif isinstance(bl.get("to"), dict):
            from src.gallery.visuals import attach as AT
            evs, errs = AT.parse(bl["to"], where + ".to", chars, ch.id, timed=False, frame=v.frame)
            for e in errs[:3]:
                v.err("", e)
            if evs:
                _attach_part_check(v, evs[0], chars)
            if evs and AT.find_part(chars[evs[0]["to"]].rig, evs[0]["part"]) is not None:
                seg.aim = evs[0]
                seg.x1, seg.y1 = _attach_rest_point(chars[evs[0]["to"]], evs[0], start)
                seg.moves = True
                if cyc and clip.get("travel", 0) > 0 and not bl.get("attach") and not _leaves_ground(ch, seg) \
                        and (AT.find_part(chars[evs[0]["to"]].rig, evs[0]["part"]) or {}).get("use") != "stand":
                    high, seg.y1 = seg.y1, _goal_y(ch, chars[evs[0]["to"]], start, y0)
                    seg.aim = None
                    if seg.y1 - high > _C.CUTOUT_WALK_HIGH_SHARE * ch.height_px():
                        v.notes.append(f"{where}: {evs[0]['to']}'s {evs[0]['part'] or 'top'} is {seg.y1 - high:.0f}px up; "
                                       f"{ch.id} walks to under it and stays on the ground (jump or climb goes up to it)")
        elif bl.get("to") not in (None, ""):
            to_l = bl["to"]
            if isinstance(to_l, (list, tuple)) and len(to_l) == 3:
                tz = _num(to_l[2])
                if tz is None:
                    v.err(where + ".to[2]", "z, a number from the beat start (higher = in front in the layer)")
                elif bl.get("z") not in (None, "") and _num(bl.get("z")) != tz:
                    v.err(where + ".to[2]", f"z {tz:g} here but the beat's z is {bl.get('z')}; drop one of them")
                elif bl.get("z") in (None, ""):
                    ch.z_keys.append((start, tz))
            got = _place_x(v, where + ".to", bl["to"], stage, chars, ch, start)
            if got:
                seg.x1, seg.y1, target = got
                seg.moves = True
                seg.marked = target is None
                seg.exits = isinstance(bl["to"], str) and _snake(bl["to"]) in OFFSCREEN
                to_raw = bl["to"]
                if target is None and (_num(to_raw) is not None or isinstance(to_raw, (list, tuple))
                                       or (isinstance(to_raw, str) and (_U.percent(to_raw) is not None
                                                                        or to_raw.strip().endswith("px")))):
                    seg.x1 = _clamp_safe(v, where + ".to", ch, seg.x1, 1 if seg.x1 >= x0 else -1, stage, to_raw)
        elif seg.travel_px > 0 and not seg.additive:
            n = times if times else (length * speed / clip["length"] if length and cyc else (2.0 if cyc else 1.0))
            seg.x1 = x0 + cur_face * seg.travel_px * n
            if in_verb and times:
                goes = _hide_x(ch, raw[i + 1:], chars, lib, cur_face, start)
                seg.x1 = goes if goes is not None and (goes - x0) * cur_face > 0 else seg.x1
                most = _mouth_x(ch, raw[i + 1:], chars, cur_face, start) if goes is None else None
                if most is not None and (seg.x1 - most) * cur_face > 0:
                    seg.x1 = most if (most - x0) * cur_face > 0 else x0
            seg.moves = True
            if 0.0 <= x0 <= stage.W and not 0.0 <= seg.x1 <= stage.W:  # Say it, never silent
                v.notes.append(f"{where}: {clip['name']} travels (no to): {ch.id} goes {abs(seg.x1 - x0):.0f} px "
                               f"{'right' if seg.x1 > x0 else 'left'} and out of the frame; give to (a place) to stop "
                               "it there, or a motion that stays in place (jump: true on an idle)")
        gap_raw = bl.get("gap")
        if _U.is_offset(gap_raw):
            try:
                gap_raw = _U.offset(gap_raw, "x", (stage.W, stage.H), where=where + ".gap")
            except _U.UnitError as exc:
                v.err("", str(exc))
                gap_raw = None
        gap_reach = isinstance(gap_raw, str) and _snake(gap_raw) == "reach"
        seg.gap_reach = gap_reach
        gap_w = 0.01 if gap_reach else _word(v, where + ".gap", gap_raw, GAPS, "gap", -1000, 5000)
        if times and not cyc and not seg.moves:
            seg.repeat = times

        def dur_for(dist: float) -> float:
            if length is not None:
                return length
            if not cyc:
                return clip["length"] / speed * (getattr(seg, "repeat", None) or 1.0)
            if seg.moves and seg.travel_px > 0:
                dist *= seg.ground_len() / max(1e-6, seg.path_len()) if seg.in_depth() else 1.0
                return max(0.1, dist / (seg.travel_px * speed / clip["length"]))
            if times:
                return times * clip["length"] / speed
            return max(clip["length"] / speed, 1.0) if clip["travel"] == 0 else 2 * clip["length"] / speed
        if target is not None:
            gap = gap_w if gap_w is not None else GAPS["close"]
            gap_px = gap * ch.body if (gap_raw is None or _num(gap_raw) is None) else gap
            fled = None
            if bl.get("flee") not in (None, False, "", "no", "none"):
                fled = _flee(v, where + ".flee", bl["flee"], lib, ch, target, start, x0, dur_for, gap_px, stage)
            t1 = fled or start + dur_for(abs(seg.x1 - x0))
            flinch = lib.clip("flinch")[0]
            aloft = _leaves_ground(ch, seg)
            for _ in range(1 if fled else 24):
                tx = target.rest_at(t1)[0]
                ty = _goal_y(ch, target, t1, y0, up=aloft)
                d = 1 if tx >= x0 else -1
                # Stop with the chaser's front at the target's near outline + gap (never overlapping; "touch"
                # = nose to tail).
                tf = target.facing_at(t1)
                reach_t = _reach_pose(target, _seg_at(target, t1), -d, tf, None, t1)
                if gap <= 0 and not cyc and flinch is not None:
                    reach_t = max(reach_t, _reach_pose(target, Seg(clip=flinch, bound=_bind(target, flinch),
                                                                   env=M.param_env(flinch, {})), -d, tf, 1.0))
                own = max(_reach_pose(ch, seg, d, d, ph) for ph in _landed_phases(seg)) if not cyc else \
                    _reach_pose(ch, None, d, d, 1.0)
                pad = _C.CUTOUT_TOUCH_PAD * ch.body if gap <= 0 else 0.0
                seg.x1 = tx - d * (own + reach_t + gap_px + pad)
                seg.y1 = ty
                if gap <= 0 and not cyc:
                    from src.gallery.visuals import aim as _AIM
                    met = _AIM.lunge_x(ch, seg, target, t1, d)
                    if met is not None:
                        seg.x1 = met - d * gap_px
                if gap_reach:
                    from src.gallery.visuals import aim as _AIM
                    nxt = next((b for b in raw[i + 1:] if isinstance(b, dict) and _snake(b.get("who")) == ch.id),
                               None)
                    touch = _AIM.row_touch_x(ch, target, t1, d, ty, seg.x1)
                    under = target.stands_on(t1)
                    lo, hi = _C.CUTOUT_AIM_FRONT_SHARE
                    if _snake(bl.get("above")) in (target.id, under.id) and not alive_kind(under) \
                            and (nxt or {}).get("grip") in (None, "", False) \
                            and lo <= under.height_px() / max(1.0, ch.height_px()) <= hi:
                        touch = tx  # something to work on (a desk): it may step in before it
                    seg.x1 = _AIM.stand_x(ch, target, (nxt or {}).get("to"), t1, d, ty, touch,
                                          _snake((nxt or {}).get("hand") or "near"),
                                          _snake((nxt or {}).get("with") or ""),
                                          _snake((nxt or {}).get("meet") or ""), _snake((nxt or {}).get("do") or ""),
                                          _AIM._bool_word((nxt or {}).get("grip")),
                                          _give_stand_gap(ch, nxt, chars, t1),
                                          _AIM.tip_stand(ch, target, nxt, chars, t1))
                    seg.reach_touch = (seg.x1 - touch) * d >= -1e-6
                if (seg.x1 - x0) * d < 0:
                    seg.x1 = x0
                was, t1 = t1, start + dur_for(abs(seg.x1 - x0))
                if t1 == was:
                    break
        if target is not None and not cyc and not fled and length is None and seg.travel_px > 0 \
                and abs(seg.x1 - x0) > 1.35 * seg.travel_px:
            start, x0 = _run_up(v, where, lib, ch, seg, start, x0, clip)
        dist = seg.path_len()
        seg.t1 = start + dur_for(dist)
        if led is not None and length is None and led.t1 > start + 0.05:
            seg.t1 = led.t1 if led.aim_beat.repeats is None else min(seg.t1, led.t1)
        if target is not None and fled and seg.t1 < fled:
            seg.t1 = fled
        seg.asked_t1 = seg.t1
        seg.target = target.id if target is not None else None
        seg.gap_w = gap_w if target is not None else None
        if seg.moves and dist < 0.5 and not seg.path:
            seg.moves = False
            v.notes.append(_zero_beat_note(where, ch, clip, bl.get("to"), target, x0, stage))
        if (bl.get("length") is None and not seg.moves and not seg.additive and _chase_next(raw, i, who, chars)
                and seg.t1 - seg.t0 > _C.CUTOUT_CHASE_LEAD_SECONDS):
            lead = seg.t0 + _C.CUTOUT_CHASE_LEAD_SECONDS
            nxt = _chase_beat(raw, i, who, chars)
            tgt = chars.get(_snake(nxt.get("to"))) if nxt and nxt.get("flee") not in (None, False, "", "no", "none") \
                else None
            if tgt is not None:
                ends = [s.t1 for s in tgt.segs if getattr(s, "fixed", False) and not s.additive and not s.moves
                        and s.t1 > lead]
                if ends:
                    lead = max(lead, max(ends) - _C.CUTOUT_FLEE_REACTION_SECONDS)
            lead = max([lead] + [s_.t1 for s_ in step])
            seg.t1 = min(seg.t1, lead)
            seg.asked_t1 = seg.t1
        if not cyc and not seg.moves:
            _swing_room(v, where, ch, seg, clip, getattr(stage, "fps", 0.0), fixed=length is not None)
        if seg.moves:
            direction = 1 if seg.x1 >= seg.x0 else -1
            if seg.path:
                direction = 1 if seg.path[1][0] >= seg.path[0][0] else -1
            face = direction if facing_raw == "auto" else cur_face
        else:
            face = cur_face
            if target is not None and facing_raw == "auto" and not seg.additive:  # there already: turns to it
                dx = target.rest_at(seg.t1)[0] - x0
                face = cur_face if abs(dx) < 1.0 else (1 if dx > 0 else -1)
        if facing_raw in ("left", "right"):
            face = -1 if facing_raw == "left" else 1
        elif facing_raw == "turn":
            face = -cur_face
        elif face_to is not None:
            dx = face_to.rest_at(seg.t1)[0] - (seg.path[-1][0] if seg.path else seg.x1)
            face = cur_face if abs(dx) < 1.0 else (1 if dx > 0 else -1)
        seg.facing = face
        _look_turn(bl, ch, seg, chars)
        seg.faces = facing_raw != "auto" or seg.moves or seg.facing != cur_face
        _turn(ch, seg)
        natural = seg.t1 - seg.t0
        if said not in (None, "", False) and bl.get("length") is None:
            from src.gallery.visuals import lipsync
            words = lipsync.word_times(str(said))
            need = (words[-1]["end"] if words else 0.0) + _C.CUTOUT_SAY_TAIL_SECONDS
            if natural < need - 0.05:
                seg.t1 = seg.t0 + need
                if not cyc:
                    seg.play = natural
                elif clip.get("name") == "wave" and need > _C.CUTOUT_WAVE_SECONDS + 0.5:
                    seg.talk_from = seg.t0 + _C.CUTOUT_WAVE_SECONDS
                v.notes.append(f"{where}: {ch.id}'s line needs about {need:.2f}s, so the beat runs {need:.2f}s "
                               f"(its motion alone {natural:.2f}s). Give length to set it.")
        if isinstance(said, str) and said.strip():
            ch.said.append((seg.t0, seg.t1, said.strip(), _caption_style(v, where, bl)))
        if seg.moves and clip.get("travel", 0) == 0 and cyc and not seg.additive \
                and ch.rig.get("kind") not in ("object", "plant"):
            v.notes.append(f"{where}: {clip['name']} does not travel; {ch.id} glides to the target (use walk, run, "
                           "hop or gallop to move).")
        if seg.moves and not cyc and clip.get("travel", 0) == 0:
            v.notes.append(f"{where}: {clip['name']} moves {ch.id} along the way without steps.")
        if not cyc:
            seg.rate = 1.0 / max(1e-6, seg.t1 - seg.t0)
        else:
            seg.rate = speed / clip["length"]
            if seg.moves and seg.travel_px > 0 and length is not None:
                seg.travel_px = max(1e-6, dist) / max(1e-6, length * speed / clip["length"])
        same = [s for s in ch.segs if not s.additive and s.clip is clip and abs(s.t1 - start) < 1e-3]
        seg.phase0 = (same[-1].phase(start) if same else
                      (_seed(ch.id, clip["name"]) if ch.vary and cyc else 0.0))
        is_pose = isinstance(do, str) and _snake(do) == "pose" or (do is None and (bl.get("pose") or bl.get("keys")))
        hold_raw = bl.get("hold")
        seg.hold = (_bool(hold_raw, False, v, f"{where}.hold") if hold_raw is not None
                    else bool(is_pose or clip.get("hold"))) \
            and clip["kind"] == "once"
        seg.stay = hold_raw is not None and _bool(hold_raw, False)
        seg.aimed = target is not None
        _beat_touches(v, where, bl, ch, seg, chars, H=stage.H)
        _beat_attach(v, where, bl, ch, seg, chars)
        if is_state and not seg.additive and not seg.moves and not _is_body(ch) and any(
                not s.additive and not s.idle and not getattr(s, "state", False)
                and s.t0 <= seg.t0 + 1e-6 and s.t1 >= seg.t1 - 1e-6 for s in ch.segs):
            seg.additive = True  # a lamp switched on while it drives
        if not seg.additive:
            _cut_by(ch, seg, where)
        elif is_state:
            pass
        elif _snake(bl.get("layer")) != "add":
            if _layer_base(lib, ch, seg, where) and seg.moves:
                v.notes.append(f"{where}: {clip['name']} plays in place; {ch.id} glides to the target under it "
                               "(use walk, run, hop or gallop to move with steps).")
        ch.segs.append(seg)
        prev = seg
        step.append(seg)
        talk = lib.clip("talk")[0] if getattr(seg, "talk_from", None) else None
        if talk is not None and seg.rate > 0:
            frac = seg.phase(seg.talk_from) % 1.0
            d = ((0.75 - frac + 0.5) % 1.0 - 0.5) / seg.rate
            if seg.t0 + 0.5 < seg.talk_from + d < seg.t1 - 0.5:
                seg.talk_from += d
        if talk is not None:
            tk = Seg(clip=talk, bound=_bind(ch, talk), env=M.param_env(talk, dict(ch.params)), t0=seg.talk_from,
                     t1=seg.t1, x0=seg.x1, x1=seg.x1, y0=seg.y1, y1=seg.y1, facing=seg.facing, blend=talk["blend"])
            span = max(_C.CUTOUT_TALK_CYCLE_MIN_SECONDS, min(talk["length"], seg.t1 - seg.talk_from))
            tk.faces = seg.faces
            tk.rate, tk.where, tk.phase0 = 1.0 / span, where, _C.CUTOUT_TALK_PHASES[0]
            seg.t1 = seg.talk_from
            ch.segs.append(tk)
            prev = tk
            step.append(tk)
        elif isinstance(said, str) and said.strip() and ch.rig.get("kind") == "biped" and not seg.moves \
                and not _drives_arms(clip, ch.rig):
            hands = lib.clip("talk_hands")[0]
            if hands is not None:
                dur = max(0.1, seg.t1 - seg.t0)
                a, b = _C.CUTOUT_TALK_PHASES[1:]
                n = round(dur / hands["length"] * 1.25)
                th = Seg(clip=hands, bound=_bind(ch, hands), env=M.param_env(hands, {"amp": 1.0}), t0=seg.t0,
                         t1=seg.t1, x0=seg.x1, x1=seg.x1, y0=seg.y1, y1=seg.y1, facing=seg.facing, additive=True)
                th.rate, th.phase0, th.where = (n / dur if n else (b - a) / dur), a, where
                ch.segs.append(th)
        if target is not None and gap_w is not None and gap_w <= 0 and seg.moves and not cyc:
            seg.lands = _land_time(seg)
            _react(lib, target, seg, v=v, where=where, raw=bl.get("react"), stage=stage)


def _held_plays(v: _V, seg: Seg, aim, ch: Char, chars: Dict[str, Char], lib: Lib) -> None:
    """``plays`` on a reach / give: the thing held plays that state of its own (or a clip) from the hand's arrival to
    the beat's end, then goes back to the state it had."""
    from src.gallery.visuals import aim as _AIM
    from src.gallery.visuals import assets as AS
    where, t0 = seg.aim_where + ".plays", seg.t0 + _AIM.in_seconds(seg)
    got = _AIM._held_by(aim, ch, chars, seg.t0)
    if got is None:
        v.notes.append(f"{where}: {ch.id} holds nothing there to play it")
        return
    thing, name = got[0], _snake(aim.plays) if isinstance(aim.plays, str) else ""
    states = thing.rig.get("states") or {}

    def add(clip, a: float, b: float, state: bool) -> None:
        x, y = thing.pos_at(a)
        bound = _bind(thing, clip)
        s = Seg(clip=bound.clip, bound=bound, t0=a, t1=max(a + 0.05, b), x0=x, x1=x, y0=y, y1=y, additive=True,
                env=M.param_env(clip, dict(thing.params)), facing=thing.facing_at(a),
                rate=1.0 / max(0.05, b - a if clip["kind"] == "once" else clip["length"]),
                blend=clip["blend"] if clip.get("blend") is not None else _C.CUTOUT_BLEND_SECONDS)
        s.state = s.from_rest = state
        s.where, s.verb = seg.aim_where, getattr(seg, "verb", False)
        s.plays = not state
        thing.segs.append(s)
    if name in states:
        was = max((s for s in thing.segs if getattr(s, "state", False) and s.t0 <= t0), key=lambda s: s.t0, default=None)
        back = was.clip.get("name") if was is not None else thing.rig.get("_state") or next(iter(states))
        add(AS.state_clip(thing.rig, name), t0, seg.t1, True)
        if back in states and back != name:
            add(AS.state_clip(thing.rig, back), seg.t1, seg.t1 + _C.CUTOUT_STATE_BEAT_SECONDS, True)
        return
    clip, errs = lib.clip(aim.plays, thing.rig)
    if clip is not None:
        add(clip, t0, seg.t1, False)
        return
    if isinstance(aim.plays, dict):  # a clip written in the call: its own errors
        for e in errs[:4]:
            v.err(where, e)
        return
    msg = f"{thing.id} has no state or clip {str(aim.plays)[:40]!r} (its states: {', '.join(states) or 'none'})"
    if getattr(seg, "verb", False):
        v.notes.append(f"{where}: {msg}; it is only held")
    else:
        v.err(where, msg)


def _aim_beats(v: _V, chars: Dict[str, Char], lib: Lib) -> None:
    """Every reach / point / give beat: out of reach at its start -> error (no step-in); give: the prop (``what``,
    attached to the giver) moves to the target's part at the beat's end."""
    from src.gallery.visuals import aim as _AIM
    from src.gallery.visuals import attach as AT
    for ch in chars.values():
        for seg in ch.segs:
            aim = getattr(seg, "aim_beat", None)
            if aim is None:
                continue
            if not _AIM.arms(ch.rig, aim.hand, aim.use) and aim.hand != "near":
                paw = f"; with \"paw\" lifts its {'front legs' if aim.hand == 'both' else 'front leg'}" \
                    if not aim.use and _AIM.arms(ch.rig, aim.hand, "paw") else ""
                v.err(seg.aim_where + ".hand", f"{ch.id} has no {aim.hand} arm (it reaches with its muzzle / beak{paw})")
            if _AIM.reach_px(ch, aim.hand, aim.use) <= 0:
                v.err(seg.aim_where + ".do", f"{aim.kind}: {ch.id} has no arm, paw, leg or head to {aim.kind} with "
                      f"(drawn whole: kind {ch.rig.get('kind') or 'object'}): move all of it instead (walk to the target "
                      'with gap "touch", or a pose / keys beat)')  # crash, or a reach that did nothing
                continue
            _AIM.check(v, seg.aim_where, aim, ch, chars, seg.t0)
            seg.too_near = _AIM.near_note(aim, ch, chars, seg.t0)
            note = _AIM.handoff_note(aim, ch, chars, seg.t0) or seg.too_near
            if note:
                v.notes.append(f"{seg.aim_where}: {note}")
            snout = _AIM.snout_note(aim, ch)
            if snout:
                v.notes.append(f"{seg.aim_where}: {snout}")
            if aim.plays:
                _held_plays(v, seg, aim, ch, chars, lib)
            if aim.grip:
                _grip(v, seg, aim, ch, chars)
            if aim.release:
                _release(v, seg, aim, ch, chars)
            if aim.kind != "give" or aim.what not in chars or aim.ev is None:
                continue
            prop = chars[aim.what]
            held = [e for e in prop.attach_events if e["to"] == ch.id and e["t0"] <= seg.t1 < e["t1"]]
            if not held:
                v.err(seg.aim_where + ".what", f"{aim.what} is not attached to {ch.id} when the give ends "
                                               f"({seg.t1:.2f}s): attach it to {ch.id}'s hand first")
                continue
            held[0]["t1"] = seg.t1
            got = {**{k: x for k, x in aim.ev.items() if not k.startswith("_")}, "t0": seg.t1,
                   "t1": float("inf"), "handed": True}
            tp = AT.find_part(chars[got["to"]].rig, got.get("part") or "")
            if not got.get("point_given") and tp is not None and str(tp.get("std") or tp["id"]).startswith(
                    ("head", "jaw", "mouth", "beak")):
                got["point"] = "grip"
                AT.mark_hang(got, chars)
            prop.attach_events.append(got)


def _layer_base(lib: "Lib", ch: Char, seg: Seg, where: str) -> bool:
    """A layer motion (talk_hands) as a beat's ``do`` on a character with no main beat running then plays over its
    rest motion for the beat's length (was: a layer on nothing, the beat reported applied while the
    character idled and the clip ignored its length). Gesture layers open on the hands-down key."""
    covered = any(not s.additive and not s.idle and s.t0 <= seg.t0 + 1e-6 and s.t1 >= seg.t1 - 1e-6
                  for s in ch.segs)
    if covered:
        return False
    rest, _e = lib.clip(ch.rest, ch.rig)
    if rest is None:
        rest, _e = lib.clip("idle", ch.rig)
    if rest is None:
        return False
    base = Seg(clip=rest, bound=_bind(ch, rest), env=M.param_env(rest, dict(ch.params)), t0=seg.t0, t1=seg.t1,
               x0=seg.x0, x1=seg.x0, y0=seg.y0, y1=seg.y0, facing=seg.facing, blend=_C.CUTOUT_REST_BLEND_SECONDS)
    if seg.moves:
        base.x1, base.y1, base.path, base.curve, base.moves = seg.x1, seg.y1, seg.path, seg.curve, True
    base.faces = getattr(seg, "faces", True)
    base.rate = base.env.get("speed", 1.0) / rest["length"]
    base.where, base.label = where, seg.clip.get("name")
    base.asked_t1 = getattr(seg, "asked_t1", seg.t1)
    _cut_by(ch, base, where)
    ch.segs.append(base)
    if seg.clip.get("name") == "talk_hands":
        dur = max(0.1, seg.t1 - seg.t0)
        a, b = _C.CUTOUT_TALK_PHASES[1:]
        n = round(dur / seg.clip["length"] * 1.25)
        seg.rate, seg.phase0 = (n / dur if n else (b - a) / dur), a
    return True


def _cut_by(ch: Char, seg: Seg, where: str) -> None:
    """A beat starting inside an earlier main beat of the same character ends that one there (it keeps its pace up
    to the cut; the report says "cut by"); the later beat then hands over to rest at its own end instead of
    the earlier one's end."""
    at = getattr(seg, "turn", (seg.t0,))[0]
    for s in list(ch.segs):
        if s.additive or s.idle or getattr(s, "where", where) == where:
            continue
        if abs(s.t0 - at) <= 1e-6 and s.t1 > at + 1e-6:
            ch.segs.remove(s)
            ch.replaced = {**getattr(ch, "replaced", {}), s.where: where}
            continue
        if s.t0 < at - 1e-6 and s.t1 > at + 1e-6:
            if getattr(s, "u_t1", None) is None:
                s.u_t1 = s.t1
            s.t1 = at
            s.cut = (where, at)
            s.hold = False


def _look_turn(bl: Dict[str, Any], ch: Char, seg: Seg, chars: Dict[str, Char]) -> None:
    """A standing beat's look_at a character turns toward it (the eyes do the rest)."""
    la = bl.get("look_at")
    if not isinstance(la, str) or _snake(la) not in chars or seg.moves:
        return
    tx, _ty = chars[_snake(la)].pos_at(seg.t0)
    x, _y = ch.pos_at(seg.t0)
    if abs(tx - x) > 1:
        seg.facing = 1 if tx > x else -1


def _turn(ch: Char, seg: Seg) -> None:
    """A beat that changes the facing turns first: a squash turn of CUTOUT_TURN_SECONDS (mirrored half-way, at its
    thinnest), then the beat's own motion and face keys. A travelling beat that sets off the other way turns
    on the spot first too (was a one-frame flip)."""
    if seg.additive or seg.idle or getattr(seg, "pivot", False):
        return
    if seg.facing == ch.facing_at(seg.t0):
        return
    T = _C.CUTOUT_TURN_SECONDS
    seg.turn = (seg.t0, seg.t0 + T)
    seg.face_from = seg.t0 + T / 2
    ch.busy.append((seg.t0, seg.t0 + T, "turn"))
    seg.t0 += T
    if getattr(seg, "brief", False):
        seg.t1 = max(seg.t1, seg.t0 + 0.05)
        seg.asked_t1 = seg.t1
        return
    seg.t1 += T
    seg.asked_t1 = getattr(seg, "asked_t1", seg.t1 - T) + T


def _busy_at(ch: Char, chars: Dict[str, Char], t: float):
    """(other character, t0, t1, what) of another character's jump / turn running at t, else None."""
    for o in chars.values():
        if o is ch:
            continue
        for a, b, what in o.busy:
            if a - 1e-6 <= t < b - 1e-6:
                return o, a, b, what
    return None


def _after_busy(v: _V, where: str, ch: Char, chars: Dict[str, Char], start: float) -> float:
    """A say beat (not timed in seconds) that would start during another character's jump or turn starts once that
    settles (noted)."""
    was = start
    for _ in range(8):
        got = _busy_at(ch, chars, start)
        if got is None:
            break
        start = got[2]
    if start > was + 1e-6:
        o, _a, _b, what = _busy_at(ch, chars, was)
        v.notes.append(f"{where}: {ch.id}'s line waits for {o.id}'s {what} to settle (starts {start:.2f}s, was "
                       f"{was:.2f}s); give start in seconds to overlap them")
    return start


def _busy_overlap_note(v: _V, where: str, ch: Char, chars: Dict[str, Char], start: float) -> None:
    got = _busy_at(ch, chars, start)
    if got is not None:
        o, a, b, what = got
        v.notes.append(f"{where}: {ch.id}'s line starts at {start:.2f}s during {o.id}'s {what} ({a:.2f}-{b:.2f}s): "
                       "start was given in seconds, so they overlap")


def _swing_gap(clip: Dict[str, Any]) -> Optional[float]:
    """Shortest time share between turning points (peaks) of a one-shot clip's keyed channels."""
    best = None
    chans = [clip.get("channels") or {}] + list((clip.get("by_kind") or {}).values())
    for parts in chans:
        for props in (parts or {}).values():
            for ch in (props or {}).values() if isinstance(props, dict) else ():
                keys = getattr(ch, "keys", None) if not isinstance(ch, list) else ch
                if not isinstance(keys, list) or len(keys) < 3 or getattr(ch, "step", False):
                    continue
                try:
                    pts = [(float(k[0]), float(k[1])) for k in keys]
                except (TypeError, ValueError, IndexError):
                    continue
                turns = [pts[0][0]]
                for (_u0, a), (u1, b), (_u2, c) in zip(pts, pts[1:], pts[2:]):
                    if (b - a) * (c - b) < 0:
                        turns.append(u1)
                turns.append(pts[-1][0])
                for x, y in zip(turns, turns[1:]):
                    if y - x > 1e-6 and (best is None or y - x < best):
                        best = y - x
    return best


def head_travel(ch: Char, bound: "M.Bound", env: Dict[str, float]) -> float:
    """The most a clip moves the head drawing (its farthest point: snout, chin), as a share of the head's drawn
    height, over the clip's key phases."""
    head = next((p for p in ch.rig["parts"] if p["std"] == "head"), None)
    pts = [q for pp, _c in R._all_points(head["drawing"]) for q in pp] if head else []
    if not pts:
        return 0.0
    hh = max(1.0, max(q[1] for q in pts) - min(q[1] for q in pts))
    T0 = R.pose_transforms(ch.rig, {})
    rest = [R.apply(T0[head["id"]], *q) for q in pts]
    phases = sorted({float(k[0]) for _parts, _prop, c, _d, _g in bound.bindings
                     for k in (c.src if isinstance(getattr(c, "src", None), list) else [])
                     if isinstance(k, (list, tuple)) and k} | {0.25, 0.5, 0.75})
    best = 0.0
    for ph in phases:
        pose, _root = M.sample(bound, ph, 0.0, env)
        T = R.pose_transforms(ch.rig, pose)
        best = max(best, max(math.dist(R.apply(T[head["id"]], *q), r) for q, r in zip(pts, rest)))
    return best / hh


def _head_gesture_gain(ch: Char, seg: Seg) -> None:
    """An engine head gesture (a one-shot that turns only neck / head: nod) moves the head at least
    CUTOUT_HEAD_GESTURE_TRAVEL of its height, its turns scaled up to CUTOUT_HEAD_GESTURE_MAX_GAIN; the
    call's own amp sets the scale instead. ``seg.head_travel`` = what it moves."""
    clip, bound = seg.clip, seg.bound
    if clip.get("kind") != "once" or bound is None or not bound.bindings:
        return
    moved = {pid for parts, _prop, _c, _d, _g in bound.bindings for pid in parts}
    std = {p["id"]: p["std"] for p in ch.rig["parts"]}
    if not moved or any(std.get(pid) not in ("neck", "head") for pid in moved) or bound.root:
        return
    travel = head_travel(ch, bound, seg.env)
    if travel <= 1e-6:
        return
    if getattr(seg, "amp_given", False):
        g = float(seg.env.get("amp", 1.0))
    elif travel < _C.CUTOUT_HEAD_GESTURE_TRAVEL:
        g = min(_C.CUTOUT_HEAD_GESTURE_MAX_GAIN, _C.CUTOUT_HEAD_GESTURE_TRAVEL / travel)
    else:
        g = 1.0
    if abs(g - 1.0) > 1e-6:
        bound.bindings = [(parts, prop, c, d, gain * g if prop == "rotate" else gain)
                          for parts, prop, c, d, gain in bound.bindings]
    seg.head_travel = travel * g


def _dips(clip: Dict[str, Any]) -> int:
    """Swings of a one-shot gesture: peaks (at least half the largest turn) of its biggest rotate channel."""
    best = []
    for props in (clip.get("channels") or {}).values():
        c = props.get("rotate") if isinstance(props, dict) else None
        ks = getattr(c, "src", c)
        if not isinstance(ks, list):
            continue
        vals = [float(k[1]) for k in ks if isinstance(k, (list, tuple)) and len(k) > 1
                and isinstance(k[1], (int, float))]
        if vals and max(abs(x) for x in vals) > max([abs(x) for x in best] or [0.0]):
            best = vals
    if not best:
        return 0
    top = max(abs(x) for x in best)
    return sum(1 for i, x in enumerate(best) if abs(x) >= top / 2 and (i == 0 or abs(best[i - 1]) < abs(x))
               and (i == len(best) - 1 or abs(best[i + 1]) <= abs(x)))


def _swing_room(v: _V, where: str, ch: Char, seg: Seg, clip: Dict[str, Any], fps: float, fixed: bool = False) -> None:
    """A one-shot squeezed into a short beat (two nods in 0.5 s) swings between frames at the output fps
    (aliasing): it plays at a pace with CUTOUT_SWING_MIN_SAMPLES frames per swing (at most its own length).
    A beat without length runs that long; a given length is kept and the motion stops where the beat ends
    (both noted)."""
    gap = _swing_gap(clip) if fps > 0 else None
    if not gap:
        return
    need = min(float(clip.get("length") or 0.0), max(_C.CUTOUT_SWING_MIN_SAMPLES / (fps * gap),
                                                     _dips(clip) * _C.CUTOUT_GESTURE_MIN_SECONDS))
    have = seg.t1 - seg.t0
    if need <= have + 0.5 / fps + 1e-3:
        return
    if fixed:
        seg.play = need
        v.notes.append(f"{where}: {clip.get('name')} needs {need:.2f}s to read at {fps:g} fps; the beat keeps its "
                       f"{have:.2f}s and the motion stops there (leave length out, or raise fps, for all of it)")
    else:
        seg.t1 = seg.t0 + need
        v.notes.append(f"{where}: {clip.get('name')} needs {need:.2f}s to read at {fps:g} fps (its pace here "
                       f"{have:.2f}s); it runs {need:.2f}s")

def _drives_arms(clip: Dict[str, Any], rig: Dict[str, Any]) -> bool:
    """The clip moves the arms itself (its own or its rig kind's channels)."""
    chans = list(clip.get("channels") or {}) + list(((clip.get("by_kind") or {}).get(rig.get("kind")) or {}))
    return any(str(j).startswith("arm_") for j in chans)


def _run_up(v: _V, where: str, lib: "Lib", ch: Char, seg: Seg, start: float, x0: float, clip: Dict[str, Any]
            ) -> Tuple[float, float]:
    """A one-shot leap at a character (pounce ``to``) further off than the leap reaches: a run-up (gallop / run /
    walk) to its take-off distance first; (new start, new x0). The leap stays its own length (was: stretched
    across the whole gap, a long flat arc landing short)."""
    d = 1 if seg.x1 >= x0 else -1
    name = "gallop" if ch.rig.get("kind") == "quadruped" else "run"
    run, _e = lib.clip(name, ch.rig)
    if run is None or not M.suits(run, ch.rig):
        run, _e = lib.clip("walk", ch.rig)
    if run is None or not run.get("travel"):
        v.notes.append(f"{where}: {ch.id}'s {clip['name']} starts {abs(seg.x1 - x0):.0f} px off; it leaps "
                       f"about {seg.travel_px:.0f} px (give a run beat first)")
        return start, x0
    take = seg.x1 - d * seg.travel_px
    env = M.param_env(run, dict(ch.params))
    tp = run["travel"] * ch.rig["unit"] * ch.k * max(0.2, env.get("stride", 1.0))
    pace = tp * env.get("speed", 1.0) / run["length"]
    r = Seg(clip=run, bound=_bind(ch, run), env=env, t0=start, t1=start + abs(take - x0) / max(1e-6, pace),
            x0=x0, x1=take, y0=seg.y0, y1=seg.y1, facing=d, blend=_C.CUTOUT_BLEND_SECONDS)
    r.travel_px, r.moves, r.rate, r.where = tp, True, env.get("speed", 1.0) / run["length"], where
    r.phase0 = _seed(ch.id, run["name"]) if ch.vary else 0.0
    ch.segs.append(r)
    v.notes.append(f"{where}: {ch.id} {run['name']}s {abs(take - x0):.0f} px to take-off distance before the "
                   f"{clip['name']} (it leaps about {seg.travel_px:.0f} px)")
    seg.t0, seg.x0 = r.t1, take
    return r.t1, take


def _land_time(seg: Seg) -> float:
    """When a one-shot has gone its way (its hit)."""
    for k in range(1, 41):
        t = seg.t0 + (seg.t1 - seg.t0) * k / 40
        if seg.dist_u(t) >= 0.97:
            return t
    return seg.t1


def _react(lib: "Lib", target: Char, seg: Seg, v: Optional[_V] = None, where: str = "", raw: Any = None,
           stage: Optional["Stage"] = None) -> None:
    """The one a touch-gap one-shot (pounce) lands on flinches as it lands, unless its own beats already say what
    it does then."""
    mode = "flinch" if raw in (None, "", True) else "none" if raw is False else _snake(raw)
    if mode not in _C.CUTOUT_REACTIONS:
        if v is not None:
            v.err(where + ".react", "one of " + ", ".join(_C.CUTOUT_REACTIONS) + _close(mode, _C.CUTOUT_REACTIONS))
        return
    if mode == "none":
        return
    land = _land_time(seg)
    if any(not s.additive and not s.idle and s.t0 >= land - 1e-3 for s in target.segs):
        return
    toward = 1 if seg.x1 >= seg.x0 else -1
    off = next((seg.t0 + (seg.t1 - seg.t0) * k / 40 for k in range(1, 41) if seg.dist_u(
        seg.t0 + (seg.t1 - seg.t0) * k / 40) > 0.02), land)
    if mode == "flee":
        _react_flee(lib, target, seg, toward, min(land, off + _C.CUTOUT_FLEE_REACTION_SECONDS), stage)
        return
    clip, _e = lib.clip("flinch")
    if clip is None:
        return
    face, t_r = target.facing_at(land), land
    if face == toward:
        t_r = min(land, off + _C.CUTOUT_FLEE_REACTION_SECONDS)
        if any(not s.additive and not s.idle and s.t0 >= t_r - 1e-3 for s in target.segs):
            t_r = land
        face = -toward
    x, y = target.pos_at(t_r)
    r = Seg(clip=clip, bound=_bind(target, clip), env=M.param_env(clip, dict(target.params)), t0=t_r,
            t1=t_r + clip["length"], x0=x, x1=x, y0=y, y1=y, facing=face,
            blend=clip.get("blend") or 0.06)
    r.rate = 1.0 / clip["length"]
    r.hold = True
    r.reaction = True
    if stage is not None:
        _react_inside(target, seg, r, face, x, stage)
    target.segs.append(r)
    target.segs.sort(key=lambda s: s.t0)


def _react_inside(target: Char, seg: Seg, r: Seg, face: int, x: float, stage: "Stage") -> None:
    """Keep a flinch's outline inside the half safe margin at every phase (the hop back and the turned-round tail;
    was: end pose only: the tail left the frame mid-hop). Bounds = the world the camera can show (the frame,
    or wider with a follow camera). Turning round at an edge pivots on its back end (the start shifts in by
    what the turn adds), then the hop slides in as it goes. If that brings it nearer the pouncer than
    planned, the pouncer lands short by the difference (nose to nose, no overlap)."""
    pad = _C.CUTOUT_SAFE_MARGIN * stage.W * 0.5
    lo_b, hi_b = stage.x0 + pad, stage.x1 - pad
    phases = [k / 20 for k in range(21)]
    ext = [_extent_pose(target, r, face, ph) for ph in phases]
    adv = [max(0.0, min(1.0, float(M.advance(r.clip, ph, r.env)))) for ph in phases]
    early = [e for e, a in zip(ext, adv) if a < 0.05] or ext[:1]
    pre = min(0.0, hi_b - (x + max(hi for _lo, hi in early))) or max(0.0, lo_b - (x + min(lo for lo, _hi in early)))
    x0 = x + pre
    up, dn = math.inf, -math.inf
    for (lo, hi), a in zip(ext, adv):
        if a >= 0.05:
            up = min(up, x0 + (hi_b - hi - x0) / a)
            dn = max(dn, x0 + (lo_b - lo - x0) / a)
    x1 = min(up, max(dn, x0)) if dn <= up else (dn + up) / 2
    if abs(pre) <= 0.5 and abs(x1 - x) <= 0.5:
        return
    toward = 1 if seg.x1 >= seg.x0 else -1
    near = [(x + ex[0] if toward > 0 else -(x + ex[1])) for ex in ext]
    now = [((x0 + (x1 - x0) * a) + ex[0] if toward > 0 else -((x0 + (x1 - x0) * a) + ex[1]))
           for ex, a in zip(ext, adv)]
    intrude = max(0.0, min(near) - min(now))
    if intrude > 0.5:
        seg.x1 -= toward * min(intrude, 0.6 * abs(seg.x1 - seg.x0))
    r.x0, r.x1, r.moves = x0, x1, True
    r.pivot = abs(pre) > 0.5


def _extent_pose(c: Char, seg: Seg, facing: int, phase: float) -> Tuple[float, float]:
    """(left, right) stage px of a character's outline at a seg's phase, from its x, root x included (a hop back
    counts)."""
    try:
        pose, root = M.sample(seg.bound, phase, phase * seg.clip["length"], seg.env, None)
        _limb_targets(c.rig, pose, root)
        T = R.pose_transforms(c.rig, {**pose, "__root__": root})
        xs = [R.apply(T[p["id"]], *q)[0] for p in c.rig["parts"] for pts, _c in R._all_points(p["drawing"])
              for q in pts]
    except Exception:  # noqa: BLE001
        xs = []
    if not xs:
        return -_reach(c, -1, facing), _reach(c, 1, facing)
    a, b = min(xs) * c.k * facing, max(xs) * c.k * facing
    return min(a, b), max(a, b)


def _react_flee(lib: "Lib", target: Char, seg: Seg, toward: int, t_r: float, stage: Optional["Stage"]) -> None:
    """React flee: the target bolts with its gait from t_r away from the pouncer and runs out of the frame (the
    pounce lands on the empty spot)."""
    gait = target.rig.get("gait")
    clip = None
    for name in ([gait] if isinstance(gait, str) else []) + ["gallop" if target.rig.get("kind") == "quadruped"
                                                               else "run", "hop", "run", "walk"]:
        c, _e = lib.clip(name, target.rig)
        if c is not None and c.get("travel") and M.suits(c, target.rig):
            clip = c
            break
    if clip is None:
        return
    x, y = target.pos_at(t_r)
    W = stage.W if stage is not None else x + 2000
    edge = (stage.x1 if toward > 0 else stage.x0) if stage is not None else (W if toward > 0 else 0.0)
    x1 = edge + toward * (target.body * 1.2 + 40)
    env = M.param_env(clip, dict(target.params))
    env["speed"] = env.get("speed", 1.0) * _C.CUTOUT_REACT_FLEE_SPEED
    tp = clip["travel"] * target.rig["unit"] * target.k * max(0.2, env.get("stride", 1.0))
    pace = tp * env["speed"] / clip["length"]
    r = Seg(clip=clip, bound=_bind(target, clip), env=env, t0=t_r, t1=t_r + abs(x1 - x) / max(1e-6, pace), x0=x,
            x1=x1, y0=y, y1=y, facing=toward, blend=_C.CUTOUT_BLEND_SECONDS)
    r.travel_px, r.moves, r.rate = tp, True, env["speed"] / clip["length"]
    r.phase0 = _seed(target.id, clip["name"]) if target.vary else 0.0
    r.reaction = True
    target.segs.append(r)
    target.segs.sort(key=lambda s: s.t0)


def _chase_next(raw: List[Any], i: int, who: str, chars: Dict[str, Char]) -> bool:
    """The character's next beat chases another character (``to`` an id)."""
    return _chase_beat(raw, i, who, chars) is not None


def _chase_beat(raw: List[Any], i: int, who: str, chars: Dict[str, Char]) -> Optional[Dict[str, Any]]:
    """That next chase beat (snake keys), else None."""
    for b in raw[i + 1:]:
        if isinstance(b, dict):
            bl = {_snake(k): x for k, x in b.items()}
            if _snake(bl.get("who")) == who:
                to = bl.get("to")
                ok = isinstance(to, str) and _snake(to) in chars and _snake(to) != who
                return bl if ok else None
    return None


def _reach(c: Char, toward: int, facing: int) -> float:
    """Px from a character's x to its outline on the ``toward`` side (+1 right) when it faces ``facing`` (rig drawn
    facing right: front = bounds x1, back = -x0)."""
    x0, _y0, x1, _y1 = R.bounds(c.rig)
    return max(0.0, toward * facing * x0, toward * facing * x1) * c.k


def _landed_phases(seg: Seg) -> List[float]:
    """Phases of a one-shot from where its advance has arrived to its end."""
    out = [1.0]
    for k in range(20):
        ph = 0.5 + 0.5 * k / 20
        try:
            if M.advance(seg.clip, ph, seg.env) >= 0.995:
                out.append(ph)
        except Exception:  # noqa: BLE001
            break
    return out


def _seg_at(c: Char, t: float) -> Optional[Seg]:
    main = [s for s in c.segs if not s.additive and s.t0 <= t + 1e-9]
    return max(main, key=lambda s: s.t0) if main else None


def _reach_pose(c: Char, seg: Optional[Seg], toward: int, facing: int, phase: Optional[float] = None,
                t: float = 0.0) -> float:
    """Like _reach, measured on the pose ``seg`` has at ``phase`` (or at time t): the outline the character really
    shows there (rest pose without a seg)."""
    if seg is None or seg.bound is None:
        return _reach(c, toward, facing)
    try:
        ph = phase if phase is not None else seg.phase(t)
        if seg.clip["kind"] == "cycle":
            ph %= 1.0
        pose, root = M.sample(seg.bound, ph, max(0.0, t - seg.t0), seg.env, None)
        root = {k: x for k, x in root.items() if k != "x"}
        _limb_targets(c.rig, pose, root)
        T = R.pose_transforms(c.rig, {**pose, "__root__": root})
        xs = [R.apply(T[p["id"]], *q)[0] for p in c.rig["parts"] for pts, _c in R._all_points(p["drawing"])
              for q in pts]
    except Exception:  # noqa: BLE001
        return _reach(c, toward, facing)
    if not xs:
        return _reach(c, toward, facing)
    return max(0.0, toward * facing * min(xs), toward * facing * max(xs)) * c.k


def _hide_x(ch: Char, after: List[Any], chars: Dict[str, Char], lib: Lib, d: int, t: float) -> Optional[float]:
    """Where a verb's walk in behind a thing ends when its next step hides there (``hide``): the body, as that step
    holds it out of sight, just inside the edge it came in by; in the middle where it is wider than the thing."""
    nxt = next((b for b in after if isinstance(b, dict) and _snake(b.get("who")) == ch.id), None) or {}
    hide = getattr(nxt.get("_verb_where"), "hide", None)
    thing = chars.get((hide or {}).get("behind") or "")
    clip = lib.clip(nxt.get("do"), ch.rig)[0] if thing is not None and hide.get("hidden") else None
    if clip is None:
        return None
    face = -d if _snake(nxt.get("facing") or "") == "turn" else d
    seg = Seg(clip=clip, bound=_bind(ch, clip), env=M.param_env(clip, {}))
    ends = {1: 0.0, -1: 0.0}  # px the body goes toward + / - x while hidden
    for ph in {p for span in hide["hidden"] for p in span}:
        root = M.sample(seg.bound, ph, 0.0, seg.env, None)[1]
        off = face * float(root.get("x", 0.0)) * ch.k * float(ch.rig.get("unit") or 1.0)
        for way in ends:
            ends[way] = max(ends[way], _reach_pose(ch, seg, way, face, ph) + way * off)
    sides = _sides_beside(ch, thing, t)
    if sides is None:
        return None
    lo, hi = sides
    pad = _C.CUTOUT_HIDE_PAD * ch.body
    if ends[1] + ends[-1] + 2 * pad > hi - lo:
        return (lo + hi + ends[-1] - ends[1]) / 2
    return lo + ends[-1] + pad if d > 0 else hi - ends[1] - pad


def _sides_beside(ch: Char, thing: Char, t: float, widest: bool = False) -> Optional[Tuple[float, float]]:
    """(left, right) stage x of a thing at the body's own height (a worktop hangs over, corners are round): where it
    is narrowest there (``widest``: widest)."""
    from src.gallery.visuals import aim as _AIM
    at, ground = thing.rest_at(t)
    rows = _AIM._rows(thing, at, ground, thing.facing_at(t))
    low, high = (ground - s * ch.height_px() for s in _C.CUTOUT_HIDE_ROWS)
    beside = [e for r, e in rows.items() if high <= r * _C.CUTOUT_AIM_ROW_PX <= low] or list(rows.values())
    a, b = (min, max) if widest else (max, min)
    return (a(e[0] for e in beside), b(e[1] for e in beside)) if beside else None


def _look_out(ch: Char, clip: Dict[str, Any], chars: Dict[str, Char], hide: Dict[str, Any], turns: bool) -> Dict[str, Any]:
    """The clip of a step that hides and looks out (``hide.shown``) with its way out (the root's x) long enough for
    the whole face of this body to come past the thing's edge; as it is where it does already."""
    from src.gallery.visuals import pose_read as PR
    from src.gallery.visuals import rig_render as RR
    thing = chars.get(hide.get("behind") or "")
    way = ((clip.get("channels") or {}).get("root") or {}).get("x")
    keys = getattr(way, "keys", None)
    if thing is None or not hide.get("shown") or not keys or any(hasattr(q[1], "eval") for q in keys) or not PR.groups(ch.rig)["face"]:
        return clip
    far = max(float(q[1]) for q in keys)
    t = ch.end()
    f = ch.facing_at(t) * (-1 if turns else 1)
    sides = _sides_beside(ch, thing, t, widest=True)
    if far <= 0 or sides is None:
        return clip
    seg = Seg(clip=clip, bound=_bind(ch, clip), env=M.param_env(clip, {}))
    unit, pad = float(ch.rig.get("unit") or 1.0) * ch.k, _C.CUTOUT_LOOK_OUT_PAD * ch.body
    line = 0.0
    opts = RR.options(thing.rig)
    if opts["outline"] == "silhouette":  # drawn round the outside
        line = RR.outline_of(thing.rig, opts, None, RR.asset_size(thing.rig))[1] * thing.k
    short = 0.0
    for a, b in hide["shown"]:
        for ph in (a + (b - a) * n / 6 for n in range(7)):
            pose, root = M.sample(seg.bound, ph, 0.0, seg.env, None)
            T = R.pose_transforms(ch.rig, {**pose, "__root__": {k: x for k, x in root.items() if k != "x"}})
            back = min(q[0] for box in PR._face_boxes(ch.rig, T) for q in box) * ch.k + float(root.get("x", 0.0)) * unit
            short = max(short, f * (sides[1 if f > 0 else 0] - ch.pos_at(t)[0]) + line + pad - back)
    if short <= 0:
        return clip
    k = 1 + min(short, ch.body) / unit / far
    out = M.Channel([(u, x * k if x > 0 else x, e) for u, x, e in keys], step=way.step, cyclic=way.cyclic)
    return {**clip, "channels": {**clip["channels"], "root": {**clip["channels"]["root"], "x": out}}}


def _mouth_x(ch: Char, after: List[Any], chars: Dict[str, Char], d: int, t: float) -> Optional[float]:
    """The furthest a verb's step in goes before its next step reaches for a point with the mouth: the front of the
    face at that point, not past it (a long stride would end inside the other)."""
    from src.gallery.visuals import attach as AT
    nxt = next((b for b in after if isinstance(b, dict) and _snake(b.get("who")) == ch.id), None) or {}
    if _snake(nxt.get("do") or "") != "reach" or _snake(nxt.get("with") or "") != "mouth" \
            or not isinstance(nxt.get("to"), dict) or _snake(nxt["to"].get("id")) not in chars:
        return None
    evs, _errs = AT.parse(nxt["to"], "", chars, ch.id, timed=False)
    if not evs or evs[0]["to"] == ch.id or not alive_kind(chars[evs[0]["to"]]):
        return None
    return _attach_rest_point(chars[evs[0]["to"]], evs[0], t)[0] - d * _reach_pose(ch, None, d, d)


def _starts_inside(chars: Dict[str, Char], stage: Stage) -> None:
    pad = _C.CUTOUT_SAFE_MARGIN * stage.W * 0.5
    for c in chars.values():
        if not getattr(c, "start_word", None):
            continue
        firsts = [s for s in c.segs if not s.additive and s.t0 <= 1e-3]
        s0 = firsts[0] if firsts else None
        f = s0.facing if s0 is not None else c.facing
        lo = pad + _reach_pose(c, s0, -1, f, t=0.0)
        hi = stage.W - pad - _reach_pose(c, s0, 1, f, t=0.0)
        if lo >= hi or lo <= c.x <= hi:
            continue
        old = c.x
        c.x = min(hi, max(lo, c.x))
        for s in c.segs:
            if s.t0 <= 1e-3 and abs(s.x0 - old) < 1.0:
                s.x0 += c.x - old
                if s.path:
                    s.path = [(s.path[0][0] + c.x - old, s.path[0][1])] + list(s.path[1:])
                if not s.moves:
                    s.x1 += c.x - old


def _path_safe(v: _V, where: str, ch: Char, pts: List[Tuple[float, float]], stage: Stage
               ) -> List[Tuple[float, float]]:
    pad = _C.CUTOUT_SAFE_MARGIN * stage.W * 0.5
    out, moved = [], 0.0
    n = len(pts)
    for j, (px, py) in enumerate(pts):
        d = 1 if pts[min(j + 1, n - 1)][0] - pts[max(j - 1, 0)][0] >= 0 else -1
        lo, hi = pad + _reach(ch, -1, d), stage.W - pad - _reach(ch, 1, d)
        nx = min(hi, max(lo, px)) if lo < hi else px
        moved = max(moved, abs(nx - px))
        out.append((nx, py))
    if moved > 1:
        v.notes.append(f"{where}.path: points moved in up to {moved:.0f} px so {ch.id} stays whole in the frame "
                       "(use offscreen_left / offscreen_right to leave it)")
    return out


def _clamp_safe(v: _V, where: str, ch: Char, x: float, d: int, stage: Stage, raw: Any) -> float:
    """A numeric ``to`` keeps the whole character inside the safe area (note when moved)."""
    pad = _C.CUTOUT_SAFE_MARGIN * stage.W * 0.5
    lo, hi = pad + _reach(ch, -1, d), stage.W - pad - _reach(ch, 1, d)
    if lo >= hi:
        return x
    y = max(lo, min(hi, x))
    if abs(y - x) > 1:
        out = abs(y - x) / max(1.0, _reach(ch, 1, d) + _reach(ch, -1, d))
        v.notes.append(f"{where}: {ch.id} would end {min(100, round(out * 100))}% outside the frame at {raw}; "
                       f"moved to x {round(y)} (use offscreen_left / offscreen_right to leave the frame)")
    return y


def _zero_beat_note(where: str, ch: Char, clip: Dict[str, Any], to: Any, target: Optional[Char], x0: float,
                    stage: Stage) -> str:
    """A beat whose ``to`` is where the character already is (zero length, skipped): say so and name the nearest
    place word that is a real move."""
    what = f"{where} ({ch.id} {clip.get('name', 'beat')} to {to})"
    if target is not None:
        return (f"{what}: already {target.id}'s gap away, skipped; use a smaller gap, or give {target.id} a beat "
                "that moves it first")
    room = max(ch.body * 0.5, 0.05 * stage.W)
    far = [(abs(PLACES[k] * stage.W - x0), k) for k in PLACES if abs(PLACES[k] * stage.W - x0) >= room]
    hint = f"to: {min(far)[1]} or a distance (L2 x px)" if far else "a distance (L2 x px)"
    return f"{what}: already there (x {round(x0)}), skipped; use {hint}"


def _flee(v: _V, where: str, raw: Any, lib: Lib, ch: Char, target: Char, start: float, x0: float, dur_for,
          gap_px: float, stage: Stage) -> Optional[float]:
    """Beat ``flee`` on a chase (``to`` a character): the target reacts a moment after the chaser sets off and runs
    away from it towards the far edge with its gait (``flee: true``: the rig's ``gait``, else its last
    travelling motion, else run / walk) or the named motion, paced to reach the edge about when the chaser
    arrives (cornered there), never faster than CUTOUT_FLEE_SPEED_MAX x its normal pace (then caught on the
    way)."""
    if isinstance(raw, str) and _snake(raw) not in ("true", "yes"):
        name = _snake(raw)
    else:
        if raw is not True and _snake(raw) not in ("true", "yes"):
            v.err(where, 'true (its own gait) or a travelling motion name like "hop"')
            return
        last = [s.clip["name"] for s in target.segs if not s.additive and s.moves and s.travel_px > 0]
        name = target.rig.get("gait") or (last[-1] if last else "")
        if not name:
            run = lib.clip("run", target.rig)[0]
            name = "run" if run is not None and M.suits(run, target.rig) else "walk"
    clip, errs = lib.clip(name, target.rig)
    if clip is None or clip["kind"] != "cycle" or not clip.get("travel"):
        v.err(where, (errs[0] + "; " if errs else "") + 'a travelling motion (walk, run, hop, gallop) or true')
        return
    busy = [s for s in target.segs if not s.additive and s.moves and s.t1 > start + 1e-3]
    if busy:
        v.notes.append(f"{where}: {target.id} already moves then; it keeps its own beats.")
        return
    tx0, ty0 = target.pos_at(start)
    d = 1 if tx0 >= x0 else -1
    bx0, _by0, bx1, _by1 = R.bounds(target.rig)
    pad = _C.CAMERA_SAFE_TITLE * stage.W
    edge = (stage.x1 - pad - bx1 * target.k) if d > 0 else (stage.x0 + pad + bx1 * target.k)
    far = (edge - tx0) * d
    if far < target.body * 0.3:
        v.notes.append(f"{where}: {target.id} is at the edge already (cornered); it does not run.")
        return
    catch = edge - d * (_reach(ch, d, d) + _reach(target, -d, d) + gap_px)
    react = _C.CUTOUT_FLEE_REACTION_SECONDS
    t_run = max(0.5, dur_for(abs(catch - x0)) - react)
    seg = Seg(clip=clip, bound=_bind(target, clip))
    for n in seg.bound.notes:
        if n not in v.notes:
            v.notes.append(n)
    unit_px = target.rig["unit"] * target.k
    given = {**target.params}
    seg.env = M.param_env(clip, given)
    stride = seg.env.get("stride", 1.0)
    seg.travel_px = clip["travel"] * unit_px * max(0.2, stride)
    natural = seg.travel_px * seg.env.get("speed", 1.0) / clip["length"]
    pace = max(_C.CUTOUT_FLEE_SPEED_MIN, min(_C.CUTOUT_FLEE_SPEED_MAX, far / max(1e-6, natural * t_run)))
    given["speed"] = given.get("speed", 1.0) * pace
    seg.env = M.param_env(clip, given)
    seg.t0 = start + react
    seg.t1 = seg.t0 + far / (natural * pace)
    for s0 in target.segs:
        if getattr(s0, "fixed", False) and not s0.additive and s0.t0 < seg.t0 < s0.t1 - 0.05:
            v.notes.append(f"{s0.where} ({target.id} {s0.clip['name']}) cut to {seg.t0 - s0.t0:.1f}s by the flee "
                           f"({where}); give {ch.id}'s beat before the chase a length, or list the chase after it, to keep it")
    seg.x0, seg.y0, seg.x1, seg.y1 = tx0, ty0, edge, ty0
    seg.moves = True
    seg.facing = d
    seg.blend = min(_C.CUTOUT_BLEND_SECONDS, react)
    seg.rate = seg.env.get("speed", 1.0) / clip["length"]
    seg.phase0 = _seed(target.id, clip["name"]) if target.vary else 0.0
    target.segs.append(seg)
    cower, _e = lib.clip("cower")
    if cower is not None:
        c = Seg(clip=cower, bound=_bind(target, cower), env=M.param_env(cower, dict(target.params)), t0=seg.t1,
                t1=seg.t1 + cower["length"], x0=edge, x1=edge, y0=ty0, y1=ty0, facing=-d, blend=cower["blend"])
        c.rate = 1.0 / cower["length"]
        c.hold = True
        target.segs.append(c)
    target.segs.sort(key=lambda s: s.t0)
    return seg.t1


def _steady_walk(last: "Seg", marks: bool = True) -> bool:
    """A steady travelling cycle (not a character, path, aimed / held / timed stop); ``marks`` False: also not
    to a mark the call gave (a place word, x or %), which the engine never walks past."""
    return not (last.clip.get("kind") != "cycle" or not last.moves or last.travel_px <= 0 or last.path
                or getattr(last, "stay", False) or getattr(last, "aimed", False) or getattr(last, "fixed", False)
                or last.curve != "linear" or last.t1 - last.t0 < 0.2 or (not marks and getattr(last, "marked", False)))


def _walk_on(v: _V, chars: Dict[str, Char], stage: Stage) -> None:
    """No dead hold at the end: a walker with no mark (travel without ``to``) that ends more than
    CUTOUT_END_WAIT_NOTE_SECONDS before the others finish keeps walking at the same pace instead of
    standing; ``hold: true`` on the beat stops it there. A ``to`` the call gave is never walked past. Steady
    speed only (an eased stop is meant). The main character (first in the cast or the biggest) stays in
    shot: it walks on only to the safe-area edge, and a late walker that is not the main character then
    walks faster (up to CUTOUT_WALK_ON_HURRY_MAX) to finish with it; others may walk out of frame. Noted in
    the result (and the alt text says who walks out)."""
    acts = [(c, s) for c in chars.values() for s in c.segs if not s.additive and not s.idle]
    if not acts:
        return
    end = max(s.t1 for _c, s in acts)
    cast = [c for c in chars.values() if c.rig.get("kind") not in ("plant", "object")
            and any(not s.additive and not s.idle for s in c.segs)]
    if not cast:
        return
    big = max(cast, key=lambda c: c.height_px())
    main_ids = {cast[0].id, big.id}
    pad = _C.CUTOUT_SAFE_MARGIN * stage.W * 0.5
    stopped: List[Tuple[Char, Seg]] = []
    for c in cast:
        last = max((s for s in c.segs if not s.additive and not s.idle), key=lambda s: s.t1)
        gap = end - last.t1
        if gap <= _C.CUTOUT_END_WAIT_NOTE_SECONDS or not _steady_walk(last, marks=False):
            continue
        dist = last.path_len()
        pace = dist / (last.t1 - last.t0)
        d = 1 if last.x1 >= last.x0 else -1
        if pace <= 0:
            continue
        main = c.id in main_ids
        if main:
            edge = (stage.W - pad - _reach(c, 1, d)) if d > 0 else (pad + _reach(c, -1, d))
            for o in cast:
                ox = o.pos_at(end)[0] if o is not c else None
                if ox is not None and (ox - last.x1) * d > 0:
                    stop = ox - d * (_reach(c, d, d) + _reach(o, -d, d) + pad)
                    edge = min(edge, stop) if d > 0 else max(edge, stop)
        else:
            edge = (stage.W + c.body * 0.6) if d > 0 else -c.body * 0.6
        more = min(pace * gap, max(0.0, (edge - last.x1) * d))
        t_was = last.t1
        if more >= 1.0:
            last.x1 += d * more
            last.t1 += more / pace
        if main and end - last.t1 > _C.CUTOUT_END_WAIT_NOTE_SECONDS:
            stopped.append((c, last))
        if more < 1.0:
            continue
        exits = not main and last.t1 < end - 1e-3
        if exits:
            c.walked_out = True
        v.notes.append(f"{c.id} keeps walking ({last.where} has no to) "
                       + (f"and leaves the frame at {last.t1:.1f}s" if exits
                          else f"until {last.t1:.1f}s, staying in shot" if main and last.t1 < end - 1e-3
                          else "to the end")
                       + f" instead of standing {gap:.1f}s while the others finish (was done at {t_was:.1f}s); "
                       f'"hold": true on that beat (or a to) stops it')
    if stopped:
        _hurry_late(v, cast, stopped, end, main_ids)


def _hurry_late(v: _V, cast: List[Char], stopped: List[Tuple[Char, "Seg"]], end: float, main_ids: set) -> None:
    """The main character stopped in shot and would stand while a smaller / later walker finishes: that walker
    walks faster (distance-driven stride, so the feet stay planted) to finish CUTOUT_WALK_ON_HURRY_SLACK
    after the main character, at most CUTOUT_WALK_ON_HURRY_MAX times its pace."""
    want = max(s.t1 for _c, s in stopped) + _C.CUTOUT_WALK_ON_HURRY_SLACK
    for c in cast:
        if c.id in main_ids:
            continue
        last = max((s for s in c.segs if not s.additive and not s.idle), key=lambda s: s.t1)
        if last.t1 < end - 1e-3 or not _steady_walk(last) or want <= last.t0 + 0.2 or getattr(last, "paced", False):
            continue
        need = (last.t1 - last.t0) / (want - last.t0)
        f = min(_C.CUTOUT_WALK_ON_HURRY_MAX, need)
        if f < 1.05:
            continue
        was = last.t1
        last.t1 = last.t0 + (last.t1 - last.t0) / f
        who = ", ".join(m.id for m, _s in stopped)
        verb = _VERBS.get(str(last.clip.get("name") or ""), "") or "moves"
        if need > f + 0.05:
            v.notes.append(f"{c.id} {verb} {f:.2f}x faster ({last.where}) and arrives at {last.t1:.1f}s instead of "
                           f"{was:.1f}s (at most {_C.CUTOUT_WALK_ON_HURRY_MAX:g}x so its steps stay natural), so "
                           f"{who} (the main character) still waits; give {c.id} a speed number (e.g. "
                           f'"speed": {need:.1f}) or {who} "speed": "slow" to keep them together')
            continue
        v.notes.append(f"{c.id} walks {f:.2f}x faster ({last.where}) and arrives at {last.t1:.1f}s instead of "
                       f"{was:.1f}s, so {who} (the main character) is not left standing; "
                       'give it a speed (or "hold": true on the main beat) to choose')


def _group_span(cast: List[Char], t: float) -> Tuple[float, float]:
    """X span of the characters' outlines at t (facing taken into account)."""
    lo, hi = math.inf, -math.inf
    for c in cast:
        x = c.pos_at(t)[0]
        f = c.facing_at(t)
        lo, hi = min(lo, x - _reach(c, -1, f)), max(hi, x + _reach(c, 1, f))
    return lo, hi


def _rows_meet(a: Char, b: Char, t: float) -> bool:
    """The two outlines share screen height at t (a bird over a snake never does)."""
    spans = []
    for c in (a, b):
        y = c.pos_at(t)[1]
        _bx0, by0, _bx1, by1 = R.bounds(c.rig)
        spans.append((y + by0 * c.k, y + by1 * c.k))
    return spans[0][0] < spans[1][1] and spans[1][0] < spans[0][1]


def _spacing(chars: Dict[str, Char], stage: Stage) -> None:
    """Walkers placed by place words do not start or end inside each other (a narrow / portrait frame puts "left"
    and "left_edge" a body apart): at the start the one ahead starts further on, at the end the one arriving
    behind stops short; steady walks only, pace kept (the walk gets shorter)."""
    gap = _C.CUTOUT_SAFE_MARGIN * stage.W * 0.5
    cast = [c for c in chars.values() if c.rig.get("kind") not in ("plant", "object")
            and not getattr(c, "walked_out", False)]

    def acts(c):
        return sorted((s for s in c.segs if not s.additive and not s.idle), key=lambda s: s.t0)

    def shorten(s: "Seg", at_start: bool, by: float) -> bool:
        dist = s.path_len()
        if s.path or dist - by < max(1.0, 0.25 * dist):
            return False
        d = 1 if s.x1 >= s.x0 else -1
        dt = (s.t1 - s.t0) * by / dist
        if at_start:
            s.x0 += d * by
        else:
            s.x1 -= d * by
            s.t1 -= dt
        return True
    for at_start in (True, False):
        for _ in range(3):
            moved = False
            for a in cast:
                for b in cast:
                    if a is b:
                        continue
                    sa, sb = acts(a), acts(b)
                    if not sa or not sb:
                        continue
                    t = 0.0 if at_start else max(a.end(), b.end())
                    xa, xb = a.pos_at(t)[0], b.pos_at(t)[0]
                    if xa > xb or not _rows_meet(a, b, t):
                        continue
                    if at_start:
                        ra, rb = _reach_pose(a, sa[0], 1, a.facing_at(t), t=t), _reach_pose(b, sb[0], -1, b.facing_at(t), t=t)
                    else:
                        ra, rb = _reach(a, 1, a.facing_at(t)), _reach(b, -1, b.facing_at(t))
                    over = (xa + ra + gap) - (xb - rb)
                    if over <= 1.0:
                        continue
                    if at_start:
                        for c, s, d in ((b, sb[0], 1), (a, sa[0], -1)):
                            if s.t0 <= 1e-3 and _steady_walk(s) and getattr(c, "start_word", None) \
                                    and (1 if s.x1 >= s.x0 else -1) == d and shorten(s, True, over):
                                c.x = s.x0
                                moved = True
                                break
                    else:
                        for c, s, d in ((a, sa[-1], 1), (b, sb[-1], -1)):
                            if _steady_walk(s) and (1 if s.x1 >= s.x0 else -1) == d and s.t1 >= c.end() - 1e-6 \
                                    and shorten(s, False, over):
                                moved = True
                                break
            if not moved:
                break


def _travel_camera(v: _V, v_recipe, chars: Dict[str, Char], stage: Stage) -> float:
    """No camera in the call and the cast travels to one side, ending off-centre (two walkers bunched at the right
    edge): the camera pans with the group so it settles mid-frame. The pan keeps pace with the group's own
    progress (start framed as written, end centred), smoothed over CUTOUT_TRACK_SMOOTH_SECONDS; a character
    that walks out (_walk_on) walks the pan's distance further so it still leaves. Returns the pan in px (0:
    the frame stays still). ``"camera": false`` keeps the frame still."""
    staged = getattr(v_recipe, "staged", None)
    if not isinstance(staged, dict) or "camera" in staged:
        return 0.0
    cast = [c for c in chars.values() if c.rig.get("kind") not in ("plant", "object")]
    W = stage.W
    # One sent off screen (offscreen_left / right, an x past the frame) exits; the pan never follows it
    stay = [c for c in cast if not getattr(c, "walked_out", False) and 0.0 <= c.pos_at(c.end())[0] <= W]
    movers = [c for c in stay if any(s.moves and not s.additive for s in c.segs)]
    if not movers:
        return 0.0
    end = max(c.end() for c in cast)
    lo0, hi0 = _group_span(stay, 0.0)
    lo1, hi1 = _group_span(stay, end)
    g0, g1 = (lo0 + hi0) / 2, (lo1 + hi1) / 2
    off = g1 - W / 2
    if abs(off) < _C.CUTOUT_TRACK_MIN_OFFSET * W or abs(g1 - g0) < _C.CUTOUT_TRACK_MIN_TRAVEL * W \
            or (g1 - g0) * off <= 0:
        return 0.0
    shift = off
    hold = _C.CUTOUT_END_HOLD_SECONDS
    for c in cast:
        if not getattr(c, "walked_out", False):
            continue
        last = max((s for s in c.segs if not s.additive and not s.idle), key=lambda s: s.t1)
        d = 1 if last.x1 >= last.x0 else -1
        if d * shift > 0:
            pace = last.path_len() / max(1e-6, last.t1 - last.t0)
            last.x1 += shift
            last.t1 += abs(shift) / max(1e-6, pace)
    dur = _num((getattr(v_recipe, "low", None) or {}).get("duration")) or max(c.end() for c in cast) + hold
    dur = min(dur, _C.VISUAL_SCENE_MAX_DURATION)
    half = _C.CUTOUT_TRACK_SMOOTH_SECONDS / 2
    fine = 0.05
    ts = [i * fine for i in range(int(math.ceil((dur + half) / fine)) + 1)]

    def prog(t: float) -> float:
        lo, hi = _group_span(stay, max(0.0, min(end, t)))
        return max(0.0, min(1.0, ((lo + hi) / 2 - g0) / (g1 - g0)))
    raw = [prog(t) for t in ts]
    m = max(1, int(round(half / fine)))
    smooth = [sum(raw[max(0, i - m):min(len(raw), i + m + 1)]) / (min(len(raw), i + m + 1) - max(0, i - m))
              for i in range(len(raw))]
    smooth = [s - smooth[0] for s in smooth]
    top = smooth[-1] or 1.0
    step = max(0.1, dur / (_C.CAMERA_KEYS_MAX - 2))
    keys, t = [], 0.0
    while t < dur - 1e-6:
        i = min(len(smooth) - 1, int(round(min(dur, t + step) / fine)))
        keys.append({"t": round(t, 3), "length": round(min(step, dur - t), 3),
                     "x": round(W / 2 + shift * smooth[i] / top, 2), "ease": "linear"})
        t += step
    staged["camera"] = {"keys": keys}
    staged["_auto_camera"] = True
    pad = abs(shift) + 0.1 * W
    stage.x0, stage.x1 = min(stage.x0, -pad if shift < 0 else -0.1 * W), max(stage.x1, W + pad if shift > 0
                                                                               else W * 1.1)
    who = " and ".join(c.id for c in stay) if len(stay) <= 3 else "the cast"
    one = len(stay) == 1
    v.notes.append(f"camera: pans {abs(shift):.0f}px {'right' if shift > 0 else 'left'} with {who} so "
                   f"{'it settles' if one else 'they settle'} mid-frame ({'it ends' if one else 'they end'} "
                   f"{'right' if off > 0 else 'left'} of centre); \"camera\": false keeps the frame still")
    return shift


def _others_act(chars: Dict[str, Char], ch: Char, a: float, b: float) -> bool:
    """Another character has a beat inside [a, b] (a story's turn-taking wait)."""
    return any(s.t0 < b - 1e-3 and s.t1 > a + 1e-3 for o in chars.values() if o is not ch for s in o.segs
               if not s.additive and not s.idle)


def _fill_rest(chars: Dict[str, Char], lib: Lib, duration: float, v: _V) -> None:
    """Gaps in a character's timeline play its rest motion (idle / sway)."""
    for ch in chars.values():
        rest_clip, errs = lib.clip(ch.rest, ch.rig)
        if rest_clip is None:
            v.err(f"characters.{ch.id}.rest", errs[0] if errs else "unknown motion")
            continue
        _suits_note(v, f"characters.{ch.id}.rest", ch, rest_clip.get("name"))
        bound = _bind(ch, rest_clip)
        env = M.param_env(rest_clip, {"amp": ch.params.get("amp", 1.0), "lean": ch.params.get("lean", 0.0)})
        if ch.vary:
            env["speed"] = env.get("speed", 1.0) * (1 + 0.15 * (2 * _seed(ch.id, "rest") - 1))
        main = sorted([s for s in ch.segs if not s.additive], key=lambda s: s.t0)
        gaps, t, held = [], 0.0, False
        crouch = lib.clip("crouch")[0]
        stalk = lib.clip("stalk")[0]
        for s in main:
            if s.t0 > t + 1e-3 and not held:
                gaps.append((t, s.t0))
                if t > 1e-3 and s.t0 - t > _C.CUTOUT_WAIT_NOTE_SECONDS and alive_kind(ch) \
                        and not _others_act(chars, ch, t, s.t0):
                    doing = "breathes" if rest_clip.get("name") == "idle" else f"plays its rest {rest_clip.get('name')}"
                    v.notes.append(f"{ch.id} waits {s.t0 - t:.1f}s ({t:.1f}-{s.t0:.1f}s) between beats and {doing} "
                                   "there; start the next beat earlier (start with_previous, or a shorter wait / length before it) "
                                   "to keep the energy")
                if crouch is not None and s.clip.get("name") == "crouch_pounce" and s.t0 - t >= 0.3:
                    c0 = max(t, s.t0 - _C.CUTOUT_POUNCE_STALK_SECONDS)
                    gaps[-1] = (t, c0)
                    x, y = ch.pos_at(c0)
                    cs = Seg(clip=crouch, bound=_bind(ch, crouch), t0=c0, t1=s.t0, x0=x, x1=x, y0=y, y1=y,
                             env=M.param_env(crouch, dict(ch.params)), idle=True, facing=ch.facing_at(c0),
                             rate=1.0 / max(0.05, s.t0 - c0), blend=0.15)
                    ch.segs.append(cs)
                    if stalk is not None:
                        ln = s.t0 + 0.44 * (s.t1 - s.t0)
                        ch.segs.append(Seg(clip=stalk, bound=_bind(ch, stalk), t0=c0, t1=ln, x0=x, x1=x, y0=y,
                                           y1=y, env=M.param_env(stalk, dict(ch.params)), additive=True,
                                           rate=1.0 / stalk["length"], blend=0.12, facing=ch.facing_at(c0)))
            if s.t1 >= t:
                held = getattr(s, "hold", False)
            t = max(t, s.t1)
        if t < duration and not held:
            gaps.append((t, duration + 1.0))
        look = lib.clip("look_around")[0]
        alive = ch.rig.get("kind") in ("biped", "quadruped", "bird")
        for a, b in gaps:
            if b - a < 1e-3:
                continue
            x, y = ch.pos_at(a)
            env2 = dict(env, amp=env.get("amp", 1.0) * _C.CUTOUT_REST_LIVELY_AMP) if alive and \
                min(b, duration) - a > _C.CUTOUT_REST_LIVELY_SECONDS else env
            spans = [(a, b)]
            m0 = a + (min(b, duration) - a - (look["length"] if look is not None else 0.0)) / 2
            touched = look is not None and any(
                getattr(s2, "aim_beat", None) is not None and s2.aim_beat.ev is not None
                and s2.aim_beat.ev.get("to") == ch.id and s2.t0 < m0 + look["length"] and s2.t1 > m0
                for c2 in chars.values() if c2 is not ch for s2 in c2.segs)
            if alive and look is not None and min(b, duration) - a >= _C.CUTOUT_REST_LOOK_SECONDS and not touched:
                spans = [(a, m0), (m0 + look["length"], b)]
                ls = Seg(clip=look, bound=_bind(ch, look), t0=m0, t1=m0 + look["length"], x0=x, x1=x, y0=y, y1=y,
                         env=M.param_env(look, dict(ch.params)), idle=True, facing=ch.facing_at(m0),
                         rate=1.0 / look["length"], blend=_C.CUTOUT_REST_BLEND_SECONDS)
                ch.segs.append(ls)
            for a2, b2 in spans:
                seg = Seg(clip=rest_clip, bound=bound, t0=a2, t1=b2, x0=x, x1=x, y0=y, y1=y, env=env2, idle=True,
                          rate=env.get("speed", 1.0) / rest_clip["length"], facing=ch.facing_at(a2),
                          phase0=_seed(ch.id, "phase") if ch.vary else 0.0, blend=_C.CUTOUT_REST_BLEND_SECONDS)
                ch.segs.append(seg)
        ch.segs.sort(key=lambda s: (s.additive, s.t0))


def alive_kind(ch: Char) -> bool:
    return ch.rig.get("kind") in ("biped", "quadruped", "bird")


def _auto_layers(chars: Dict[str, Char], lib: Lib, duration: float) -> None:
    """Blinks (rigs with eye swaps) at seeded, irregular times."""
    blink, _e = lib.clip("blink")
    for ch in chars.values():
        if not ch.blink or blink is None or ch.face is not None:
            continue
        has = any(p["std"] in ("eye_l", "eye_r") and "closed" in p["swaps"] for p in ch.rig["parts"])
        if not has:
            continue
        bound = _bind(ch, blink)
        spec = getattr(ch, "blink_spec", None)
        if isinstance(spec, list):
            times = sorted(float(x) for x in spec if float(x) < duration)
        else:
            from src.gallery.visuals import rig_face as RF
            ev = {_snake(k): x for k, x in spec.items()}.get("every") if isinstance(spec, dict) else None
            lo, hi = RF.blink_every(ev, "blink") if ev is not None else _C.CUTOUT_SWAP_BLINK_EVERY
            times, t, k = [], 0.6 + 1.5 * _seed(ch.id, "blink0"), 0
            while t < duration:
                times.append(t)
                k += 1
                t += lo + (hi - lo) * _seed(ch.id, "blink", k)
            from src.gallery.visuals import face_rig as FR
            quiet, turns = _blink_windows(ch)
            times = FR.place_blinks(times, quiet, turns, blink["length"]) if quiet else times
        for t in times:
            ch.segs.append(Seg(clip=blink, bound=bound, t0=t, t1=t + blink["length"], additive=True,
                               env=M.param_env(blink, {}), rate=1.0 / blink["length"], blend=0.0))


def _held_life(chars: Dict[str, Char], lib: Lib, duration: float) -> None:
    """A character whose last beat holds its end pose (pin, cower, flinch) keeps breathing (and its tail swaying)
    through the end hold; a cowering / caught one trembles."""
    breathe, _e = lib.clip("hold_breathe")
    tremble, _e2 = lib.clip("tremble")
    for ch in chars.values():
        if ch.rig.get("kind") not in ("biped", "quadruped", "bird"):
            continue
        main = sorted([s for s in ch.segs if not s.additive], key=lambda s: s.t1)
        if not main or not getattr(main[-1], "hold", False) or main[-1].t1 >= duration - 0.2:
            continue
        last = main[-1]
        x, y = ch.pos_at(last.t1)
        if breathe is not None:
            ch.segs.append(Seg(clip=breathe, bound=_bind(ch, breathe), t0=last.t1, t1=duration + 1.0, x0=x, x1=x,
                               y0=y, y1=y, env=M.param_env(breathe, {"amp": 1.0}), additive=True,
                               rate=1.0 / breathe["length"], blend=0.3, facing=ch.facing_at(last.t1)))
        scared = [s for s in main if s.clip.get("name") in ("cower", "flinch") and getattr(s, "hold", False)]
        if tremble is not None and scared:
            t0 = min(s.t0 for s in scared) + 0.25
            ch.segs.append(Seg(clip=tremble, bound=_bind(ch, tremble), t0=t0, t1=duration + 1.0, x0=x, x1=x, y0=y,
                               y1=y, env=M.param_env(tremble, {"amp": 1.0}), additive=True,
                               rate=1.0 / tremble["length"], blend=0.15, facing=ch.facing_at(t0)))
        ch.segs.sort(key=lambda s: (s.additive, s.t0))


def _chase_camera(v_recipe, low: Dict[str, Any]) -> None:
    """A beat with ``flee`` and no camera in the call: the camera follows the chaser (with the chased one: pair
    follow) over a wider stage, so the chase runs past the frame edges and lasts (a still frame ends a chase
    in about a second). ``"camera": false`` keeps the frame still."""
    staged = getattr(v_recipe, "staged", None)
    if not isinstance(staged, dict) or "camera" in staged:
        return
    ids = {_snake(c.get("id") or c.get("rig")) for c in low.get("characters") or [] if isinstance(c, dict)}
    for b in low.get("beats") or []:
        if not isinstance(b, dict):
            continue
        bl = {_snake(k): x for k, x in b.items()}
        if bl.get("flee") in (None, False, "", "no", "none") or not isinstance(bl.get("to"), str):
            continue
        who = _snake(bl.get("who"))
        if who in ids and _snake(bl["to"]) in ids:
            staged["camera"] = {"follow": who}
            v_recipe.notes.append(f"camera: follows the chase ({who} after {_snake(bl['to'])}) so it can run past "
                                  'the frame edges; "camera": false keeps the frame still (a short chase)')
            return


def _face_of(v: _V, where: str, raw: Any, rig: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Character ``face``: true | expression name | {expression(s), blink, look, define, lipsync, slots}: drives
    the rig's OWN eye / brow / mouth parts (face_rig; no overlay face). A rig without face parts: error
    naming what to draw."""
    from src.gallery.visuals import face_rig as FR
    fp = FR.face_parts(rig)
    if not fp["eyes"] and not fp["mouth"]:
        v.err(where, f"{rig['name']} has no face parts (std eye_r / mouth with expression drawings); draw them on "
              "the rig (about=face)")
        return None
    try:
        return FR.config(raw, where)
    except FR.FaceError as exc:
        msg = str(exc)
        v.err(*msg.split(": ", 1)) if msg.startswith(where) and ": " in msg else v.err(where, msg)
        return None


def _jump_cap(v: _V, where: str, ch: Char, opt: Dict[str, Any]) -> None:
    cap = getattr(ch, "jump_cap", None)
    if cap is None or _num(opt.get("height")) is not None:
        return
    name = _snake(opt.get("preset") or opt.get("size") or "jump")
    m = _C.CUTOUT_JUMP_HEIGHTS.get(name)
    if m is None or m <= cap + 1e-6:
        return
    h = ch.height_px()
    opt.pop("size", None)
    opt["height"] = round(max(0.0, cap) * h, 1)
    what = f"to {opt['height']:.0f} px (a {name} is {m * h:.0f} px here)"
    v.notes.append(f"{where}: {ch.id}'s {name} jump capped {what} to keep the head in frame; give the character "
                   "scale small (or a taller frame) for the full jump")


def _jump_body(ch: Char, seg: Seg, opt: Dict[str, Any], H: Optional[float]) -> None:
    """The library jump clip's poses retimed to the physics (air time from the rise and gravity); the jump takes
    off after the crouch. Arms blend in from the previous beat (seg.blend), feet planted through the
    crouches (contacts)."""
    from src.gallery.visuals import physics as PH
    if ch.rig.get("kind") not in ("biped", "quadruped") or seg.moves or seg.additive or H is None:
        return
    if seg.clip.get("name") in ("jump", "hop", "crouch_pounce") or opt.get("at") is not None:
        return
    if isinstance(opt.get("to"), (list, str)) or _num(opt.get("dx")):
        return
    name = _snake(opt.get("preset") or opt.get("size") or "jump")
    px = _num(opt.get("height"))
    rise = px if px is not None else _C.CUTOUT_JUMP_HEIGHTS.get(name, 1.0) * ch.height_px()
    air = _num(opt.get("air")) or PH.arc((0.0, 0.0), (0.0, 0.0), 0.0, height=rise, gravity=PH.gravity_for(H))["air"]
    crouch = _C.CUTOUT_JUMP_CROUCH_SECONDS
    t_off = crouch + 0.05
    land = t_off + air
    L = land + 0.48
    anchors = [(0.0, 0.0), (0.3, crouch), (0.42, t_off), (0.6, t_off + air * 0.5), (0.84, land),
               (0.9, land + 0.13), (1.0, L)]

    def remap(u: float) -> float:
        for (a0, b0), (a1, b1) in zip(anchors, anchors[1:]):
            if u <= a1 + 1e-9:
                return round((b0 + (b1 - b0) * (u - a0) / max(1e-9, a1 - a0)) / L, 4)
        return 1.0

    # The action's size sets its pose: size = rise / (CUTOUT_JUMP_POSE_RISE x height), arms / legs / squash /
    # crouch dips scaled by it (floors: a hop still crouches); the call's own amp wins
    size = max(_C.CUTOUT_JUMP_POSE_SIZE[0], min(_C.CUTOUT_JUMP_POSE_SIZE[1],
                                                rise / max(1e-6, _C.CUTOUT_JUMP_POSE_RISE * ch.height_px())))
    if getattr(seg, "amp_given", False):
        size = float(seg.env.get("amp", 1.0))

    def gain(part: str, prop: str) -> float:
        lo, hi = _C.CUTOUT_JUMP_POSE_GAIN["arm" if part.startswith(("arm_", "hand_")) else "body"]
        return max(lo, min(hi, size))

    def keys(ks, part: str = "", prop: str = ""):
        if not isinstance(ks, list):
            return ks
        g = gain(part, prop) if prop in ("rotate", "scale_x", "scale_y") else 1.0
        base = 1.0 if prop.startswith("scale") else 0.0
        return [[remap(k[0]), (base + (k[1] - base) * g) if isinstance(k[1], (int, float)) else k[1]] + list(k[2:])
                for k in ks]
    raw = M.raw_of(M.builtin("jump"))
    chans = {}
    for part, props in (raw.get("channels") or {}).items():
        chans[part] = {p: keys(ks, part, p) for p, ks in props.items()}
    by_kind = {kd: {part: {p: keys(ks, part, p) for p, ks in props.items()} for part, props in parts.items()}
               for kd, parts in (raw.get("by_kind") or {}).items()}
    dip = gain("hips", "rotate")
    chans["root"] = {"y": [[0, 0], [remap(0.3), round(0.2 * dip, 3), "out"], [remap(0.42), round(0.04 * dip, 3)],
                           [remap(0.45), 0], [remap(0.84), 0], [remap(0.9), round(0.14 * dip, 3), "out"], [1, 0]]}
    seg.jump_size = size
    seg.own = False
    body = {**{k: x for k, x in raw.items() if k not in ("channels", "by_kind", "contacts", "follow")},
            "name": "jump_body", "length": round(L, 3), "channels": chans, "by_kind": by_kind,
            "contacts": {f: [[remap(a), remap(b)] for a, b in spans] for f, spans in (raw.get("contacts") or {}).items()}}
    if raw.get("follow"):
        body["follow"] = raw["follow"]
    clip, errs = M.validate_clip(body)
    if errs or clip is None:
        return
    seg.clip, seg.bound = clip, _bind(ch, clip)
    seg.env = M.param_env(clip, ch.params)
    seg.play = L
    if not getattr(seg, "fixed", False) and seg.t1 > seg.t0 + L:
        seg.t1 = seg.t0 + L
        seg.asked_t1 = seg.t1
    seg.blend = max(seg.blend or 0.0, _C.CUTOUT_SWITCH_BLEND_SECONDS)
    ch.busy.append((seg.t0, seg.t0 + L, "jump"))
    opt["at"] = round(seg.t0 + t_off, 3)
    opt.setdefault("anticipate", False)


def _ground_colour(back: List[Dict[str, Any]], x: float, y: float) -> Optional[str]:
    """The fill of the topmost backdrop rect under stage point (x, y) (hex only)."""
    for e in reversed(back or []):
        if not isinstance(e, dict) or e.get("type") != "rect" or e.get("animate"):
            continue
        fill = e.get("fill")
        try:
            ex, ey, ew, eh = (float(e.get(k) or 0.0) for k in ("x", "y", "w", "h"))
        except (TypeError, ValueError):
            continue
        if isinstance(fill, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", fill) and ex <= x <= ex + ew \
                and ey <= y <= ey + eh:
            return fill
    return None


def _dust_colours(chars: Dict[str, Char], back: List[Dict[str, Any]], stage: Stage) -> None:
    """A landing's dust (engine default colour) takes the ground under the feet, lightened (CUTOUT_DUST_LIGHTEN); a
    dust the call coloured stays."""
    from src.gallery.visuals.theme import mix
    for ch in chars.values():
        jumps = (ch.fx or {}).get("jump") or []
        for opt in jumps if isinstance(jumps, list) else []:
            if not isinstance(opt, dict) or opt.get("dust") not in (None, True):
                continue
            at = float(opt.get("at") or 0.0)
            x, y = ch.pos_at(at)
            col = _ground_colour(back, x, y + 1.0)
            if col:
                opt["dust"] = {"colour": mix(col, "#ffffff", _C.CUTOUT_DUST_LIGHTEN)}


def _blink_windows(ch: Char) -> Tuple[List[Tuple[float, float]], List[float]]:
    """(gesture windows an automatic blink stays out of, head-turn starts it moves to): beats playing
    CUTOUT_BLINK_QUIET_CLIPS, jumps, a line's first CUTOUT_BLINK_LINE_QUIET s; turns = facing turns and
    look_around beats."""
    quiet: List[Tuple[float, float]] = []
    turns: List[float] = []
    for s_ in ch.segs:
        name = str((s_.clip or {}).get("name") or "")
        if name in _C.CUTOUT_BLINK_QUIET_CLIPS:
            quiet.append((s_.t0, s_.t1))
        if name == "look_around":
            turns.append(s_.t0)
        if getattr(s_, "turn", None):
            turns.append(s_.turn[0])
    quiet += [(a, b) for a, b, what in ch.busy if what == "jump"]
    quiet += [(row[0], row[0] + _C.CUTOUT_BLINK_LINE_QUIET) for row in getattr(ch, "said", None) or []]
    return quiet, sorted(turns)


def _face_tracks(v: _V, chars: Dict[str, "Char"], duration: float, *, still: bool = False) -> None:
    """Each character with a face gets its face_rig.Track (lip sync timed here) and a note when its rig lacks
    drawings the call uses (it uses what it has)."""
    from src.gallery.visuals import face_rig as FR
    from src.gallery.visuals import motion_fx as MF
    for ch in chars.values():
        if ch.face is None:
            continue
        ch.cast = chars
        vis: List[List[Any]] = []
        from src.gallery.visuals import lipsync as _LS
        for j, src in enumerate(ch.face.get("lipsync") or []):
            if isinstance(src, str) and _LS.NARRATION.get() is None:
                continue
            try:
                vis += MF.lipsync_keys(src, f"characters.{ch.id}.lipsync[{j}]")
            except ValueError as exc:
                v.err(f"characters.{ch.id}", str(exc))
        vis.sort(key=lambda k: float(k[0]))
        try:
            quiet, turns = _blink_windows(ch)
            ch.face_track = FR.track(ch.rig, ch.face, duration=duration, seed=ch.id, blink=ch.blink and not still,
                                     visemes=vis, quiet=quiet, turns=turns)
            eyes = [FR._size(p) for p in FR.face_parts(ch.rig)["eyes"]]
            ch.face_track.half = not eyes or min(eyes) * ch.k >= _C.CUTOUT_BLINK_HALF_MIN_PX
            ch.face_track.px = ch.k
            ch.face_look = FR.look_keys(ch.face.get("look"), f"characters.{ch.id}.face.look")
        except FR.FaceError as exc:
            v.err(f"characters.{ch.id}.face", str(exc))
            continue
        line = FR.note(ch.rig, ch.id, used=FR.used_expressions(ch.face), talks=bool(vis))
        if line and line not in v.notes:
            v.notes.append(line)


def _head_top(ch: "Char") -> float:
    """Rig y of the head's drawn top: head, ears, hair, jaw parts (CAMERA_HEAD_PARTS; halos left out), the rig's
    top without a head part."""
    parts = [p for p in ch.rig["parts"] if p["std"] in _C.CAMERA_HEAD_PARTS and not R._halo(p)]
    ys = [q[1] for p in parts for pts, _c in R._all_points(p["drawing"]) for q in pts]
    return min(ys) if ys else R.bounds(ch.rig)[1]


def _head_point(ch: "Char") -> Tuple[float, float, float]:
    """(x, y, height) of the head drawing's centre in rig coords (look_at aims from / at it)."""
    got = getattr(ch, "_head_pt", None)
    if got is None:
        from src.gallery.visuals import geom
        head = next((p for p in ch.rig["parts"] if p["std"] == "head"), None)
        pts = [q for pts, _c in R._all_points(head["drawing"]) for q in pts] if head else []
        if pts:
            x0, y0, x1, y1 = geom.bounds(pts)
            got = ((x0 + x1) / 2, (y0 + y1) / 2, max(1.0, y1 - y0))
        else:
            x0, y0, x1, y1 = R.bounds(ch.rig)
            got = ((x0 + x1) / 2, y0 + (y1 - y0) * 0.15, max(1.0, (y1 - y0) * 0.3))
        ch._head_pt = got
    return got


def _look_at(ch: "Char", t: float, facing: int, xy: Tuple[float, float]) -> Optional[Tuple[float, float]]:
    """The gaze (-1..1, rig x toward the face's front) at t: a look_at target (character id or [x, y] stage point)
    from its beat on, else face.look keys; None = the expression's own look."""
    cur = None
    for t0, tgt in (ch.face or {}).get("look_at") or []:
        if t0 <= t + 1e-9:
            cur = tgt
    if cur is None:
        keys = getattr(ch, "face_look", None) or []
        if not keys:
            return None
        if t <= keys[0][0] or len(keys) == 1:
            return keys[0][1], keys[0][2]
        for (t0, x0, y0), (t1, x1, y1) in zip(keys, keys[1:]):
            if t0 <= t <= t1:
                u = (t - t0) / (t1 - t0) if t1 > t0 else 1.0
                return x0 + (x1 - x0) * u, y0 + (y1 - y0) * u
        return keys[-1][1], keys[-1][2]
    hx, hy, hh = _head_point(ch)
    cast = getattr(ch, "cast", None) or {}
    px, py, r = _drawn_at(ch, cast, t, xy[0] + facing * ch.k * hx, xy[1] + ch.k * hy)
    if isinstance(cur, str):
        other = cast.get(_snake(cur))
        if other is None or other is ch:
            return None
        ox, oy = other.pos_at(t)
        ohx, ohy, _h = _head_point(other)
        tx, ty, _r = _drawn_at(other, cast, t, ox + other.facing_at(t) * other.k * ohx, oy + other.k * ohy)
    elif isinstance(cur, (list, tuple)) and len(cur) == 2 and all(isinstance(q, (int, float)) for q in cur):
        tx, ty = float(cur[0]), float(cur[1])
    else:
        return None
    from src.gallery.visuals import face_rig as FR
    return FR.gaze((tx - px) * facing, ty - py, ch.k * hh * r)


def _beat_touches(v: _V, where: str, bl: Dict[str, Any], ch: Char, seg: Seg, chars: Dict[str, Char],
                  H: Optional[float] = None) -> None:
    """D's L1 names on a beat: face keys (expression, say, line, look_at) -> the character's face; jump / land /
    bounce / settle -> the character group; look_at without a face turns the character toward the target."""
    from src.gallery.visuals import face_rig as FR
    keys = {k: bl[k] for k in FR.BEAT_KEYS if bl.get(k) not in (None, "", False)}
    fp = FR.face_parts(ch.rig)
    has_face = bool(fp["eyes"] or fp["mouth"])
    if keys.get("look_at") and isinstance(keys["look_at"], str) and _snake(keys["look_at"]) in chars:
        keys["look_at"] = chars[_snake(keys["look_at"])].id
        if not has_face:
            keys.pop("look_at")
    face_keys = {k: x for k, x in keys.items() if k != "look_at" or has_face}
    for k in _FX_KEYS:
        val = bl.get(k)
        if val in (None, False, ""):
            continue
        if k == "jump":
            from src.gallery.visuals import motion_fx as MF
            try:
                MF._jump_opts(val, f"{where}.jump", 1.0)
            except ValueError as exc:
                v.err(*str(exc).split(": ", 1))
                continue
            opt = {"preset": val} if isinstance(val, str) else dict(val) if isinstance(val, dict) else {}
            _jump_cap(v, where, ch, opt)
            _jump_body(ch, seg, opt, H)
            opt.setdefault("at", round(seg.t0, 3))
            ch.fx.setdefault("jump", []).append(opt)
        elif k == "land":
            if bl.get("jump") not in (None, False, ""):
                continue
            ch.fx.setdefault("land", {"at": []})["at"].append(round(seg.t1, 3))
        elif k == "bounce":
            opt = dict(val) if isinstance(val, dict) else {}
            opt.setdefault("at", round(seg.t0, 3))
            ch.fx["bounce"] = opt
        else:
            ch.fx[k] = val
    if _temporary(bl.get("temporary")) is not None and not face_keys.get("expression"):
        v.err(where + ".temporary", "goes with expression (how long that expression lasts)")
    if face_keys:
        if not has_face:
            v.err(where, f"{', '.join(face_keys)} need face parts on {ch.id}'s rig ({ch.rig['name']}): std eye_r / "
                  "mouth parts with expression and mouth drawings (the rig's own face); about=face")
        else:
            if ch.face is None:
                ch.face = FR.config(True)
            tmp = _temporary(bl.get("temporary"))
            if tmp is not None and face_keys.get("expression"):
                if tmp is not True:
                    secs = _word(v, where + ".temporary", tmp, TIMINGS, "temporary", 0.05, 600)
                    face_keys["temporary"] = secs if secs is not None else True
                else:
                    face_keys["temporary"] = True
            FR.apply_beat(ch.face, seg.t0, face_keys, length=max(0.05, seg.t1 - seg.t0))
    if bl.get("plant") is False:
        seg.plant = False


def _temporary(raw: Any) -> Any:
    """Beat temporary as given (true | seconds | a timing word); "true" / "false" text from a form read as
    booleans."""
    if isinstance(raw, str) and _snake(raw) in ("true", "yes", "on"):
        return True
    if raw is None or raw is False or raw == "" or (isinstance(raw, str) and _snake(raw) in ("false", "no", "off")):
        return None
    return raw

def _plant(ch: Char, frames: List[Dict[str, Any]], times: List[float],
           needs: Optional[Dict[int, float]] = None, holds: Optional[Dict[int, Dict[str, Any]]] = None,
           only: Optional[List[Any]] = None) -> None:
    """Feet / paws stay put while a travelling motion has them on the ground (clip contacts): the two bones above
    each contact joint are re-solved (ik.two_bone) so the joint holds where it touched down. ``needs`` (F5) gets,
    per frame, the stage px the hips must come down for every held end to reach its spot (_stretch_dip); ``holds``
    gets {frame: {end: stage point it is held at}} (_root_ease)."""
    from src.gallery.visuals import ik
    rig = ch.rig
    by_id = {p["id"]: p for p in rig["parts"]}
    idx = R.joint_index(rig)
    blend = _C.CUTOUT_PLANT_FADE_SECONDS
    lims = R.joint_limits(rig)
    grounds = {e[0] for e in ground_ends(rig)}
    T0 = R.pose_transforms(rig, {})
    for seg in [s for s in ch.segs if not s.additive and not s.idle and s.clip.get("contacts")
                and getattr(s, "plant", True) and (s.clip["kind"] == "once" or s.moves)
                and (only is None or s in only)]:
        for joint, spans in seg.clip["contacts"].items():
            for end in R.resolve_joint(idx, joint, ch.mapping or None):
                if (seg.clip.get("builtin") and (rig["kind"] == "biped" or end not in grounds)
                        and re.match(r"^hand_", by_id[end]["std"] or "")):
                    continue  # A library clip's front-paw contacts never pin
                if not any(R._all_points(by_id[end]["drawing"])):
                    continue  # no foot drawn there (a ghost, the other leg of a fish tail)
                lower = by_id[end]["parent"]
                upper = by_id[lower]["parent"] if lower else None
                if not upper:
                    continue
                pu, pl, pe = by_id[upper], by_id[lower], by_id[end]
                l1 = math.dist(pu["joint"], pl["joint"]) * ch.k
                l2 = math.dist(pl["joint"], pe["joint"]) * ch.k
                lower_y = R.apply(T0[lower], *pe["joint"])[1] if end in grounds else None
                rest1 = math.degrees(math.atan2(pl["joint"][1] - pu["joint"][1], pl["joint"][0] - pu["joint"][0]))
                rest2 = math.degrees(math.atan2(pe["joint"][1] - pl["joint"][1], pe["joint"][0] - pl["joint"][0]))
                hold = None
                for fi, t in enumerate(times):
                    if not (seg.t0 <= t <= seg.t1):
                        hold = None
                        continue
                    ph = seg.phase(t) if seg.clip["kind"] == "once" else seg.phase(t) % 1.0
                    inside = any(a <= ph <= b for a, b in spans)
                    fr = frames[fi]
                    if (fr.get("att") or (0, 0, 0, 1, 0))[4] > 0:
                        hold = None
                        continue
                    T = fr["T"]
                    jx, jy = _stage_pt(ch, fr, *R.apply(T[lower], *pe["joint"]))
                    way = seg.floor_dir(t)
                    if not inside:
                        hold = None
                        if way is not None:
                            step = _floor_step(ch, fr, upper, jx, way)
                            fr.setdefault("floor", {})[end] = step[1]
                            _reach_to(ch, fr, end, lower, upper, (step[0], jy + step[1]), (T0[end][1], way[0]))
                        continue
                    dep = getattr(seg, "depth", None)
                    if (hold is None or way is not None) and lower_y is not None:
                        jy = fr["xy"][1] + lower_y * ch.k
                    level = jy
                    if way is not None:
                        jx, dy = _floor_step(ch, fr, upper, jx, way)
                        jy += dy
                    if hold is None:
                        if dep:
                            fx, fy = ch.pos_at(t)
                            r = _depth_r(dep, fy)
                            hold = (fx + r * (jx - fx), fy + r * (jy - fy), t)
                        else:
                            hold = (jx, jy, t)
                    u_left = min((b - ph) for a, b in spans if a <= ph <= b)
                    rate = abs(seg.phase(t + 1e-3) - seg.phase(t)) / 1e-3
                    w = max(0.0, min(1.0, u_left / max(1e-6, rate) / blend + 0.2))
                    par = T[pu["parent"]] if pu["parent"] else R.IDENT
                    ux, uy = _stage_pt(ch, fr, *R.apply(par, *pu["joint"]))
                    goal = hold[:2]
                    if dep:
                        fx, fy = ch.pos_at(t)
                        r = _depth_r(dep, fy)
                        goal = (fx + (goal[0] - fx) / r, fy + (goal[1] - fy) / r)
                    if way is not None:
                        goal = (jx + (goal[0] - jx) * w, jy + (goal[1] - jy) * w)
                        fr.setdefault("floor", {})[end] = goal[1] - level
                    if holds is not None:
                        holds.setdefault(fi, {})[end] = goal
                    far = math.dist((ux, uy), goal)
                    if (needs is not None and seg.clip["kind"] == "cycle" and far > (l1 + l2) * 0.999
                            and abs(goal[0] - ux) < (l1 + l2) * 0.999):
                        down = goal[1] - math.sqrt(((l1 + l2) * 0.999) ** 2 - (goal[0] - ux) ** 2) - uy
                        needs[fi] = max(needs.get(fi, 0.0), down)
                    if way is not None:
                        _reach_to(ch, fr, end, lower, upper, goal, (T0[end][1], way[0]))
                        continue
                    if far > (l1 + l2) * 0.999:
                        if far > (l1 + l2) * 1.6:
                            continue
                        f = (l1 + l2) * 0.999 / far
                        goal = (ux + (goal[0] - ux) * f, uy + (goal[1] - uy) * f)
                    kx, ky = _stage_pt(ch, fr, *R.apply(T[upper], *pl["joint"]))
                    bend = _ik_bend(rig, lower, fr["face"], (ux, uy), (kx, ky), (jx, jy))
                    a1, a2 = ik.two_bone((ux, uy), goal, l1, l2, bend)
                    f = fr["face"]
                    w1 = a1 if f > 0 else 180.0 - a1
                    w2 = (a1 + a2) if f > 0 else 180.0 - (a1 + a2)
                    a_par = par[1] if pu["parent"] else 0.0
                    r1 = R.near_limits(rig, upper, w1 - rest1 - a_par - pu["rest"])
                    a_u = a_par + pu["rest"] + r1
                    r2 = R.near_limits(rig, lower, w2 - rest2 - a_u - pl["rest"])
                    pose = fr["pose"]
                    o1 = pose.get(upper, {}).get("rotate", 0.0)
                    o2 = pose.get(lower, {}).get("rotate", 0.0)
                    pose.setdefault(upper, {})["rotate"] = o1 + (r1 - o1 if upper in lims else _wrap180(r1 - o1)) * w
                    pose.setdefault(lower, {})["rotate"] = o2 + (r2 - o2 if lower in lims else _wrap180(r2 - o2)) * w
                    R.limit_pose(rig, pose)
                    fr["T"] = R.pose_transforms(rig, {**pose, "__root__": fr["root"]})


def _floor_step(ch: Char, fr: Dict[str, Any], upper: str, x: float, way: Tuple[float, float]) -> Tuple[float, float]:
    """(stage x, px down the picture) of a foot drawn at stage ``x`` side-on, its step taken along the way
    (Seg.floor_dir) from under its hip."""
    joint = next(p["joint"] for p in ch.rig["parts"] if p["id"] == upper)
    hip = _stage_pt(ch, fr, *R.apply(fr["T"][upper], *joint))[0]
    return hip + (x - hip) * way[0], (x - hip) * way[1]


def fold_cos(rig: Dict[str, Any], lower: str) -> float:
    """Cos of the most a leg's lower joint folds (thigh to shin): CUTOUT_PLANT_MAX_FOLD_DEG for the rig's kind, or
    its drawn bend + CUTOUT_PLANT_FOLD_OVER_DRAWN_DEG where drawn more bent."""
    by_id = {p["id"]: p for p in rig["parts"]}
    cap = _C.CUTOUT_PLANT_MAX_FOLD_DEG.get(rig.get("kind") or "", _C.CUTOUT_PLANT_MAX_FOLD_DEG["default"])
    drawn = abs(R.drawn_bend(rig, lower, by_id) or 0.0)
    return math.cos(math.radians(min(170.0, max(cap, drawn + _C.CUTOUT_PLANT_FOLD_OVER_DRAWN_DEG))))


def _fold_cap(ch: Char, frames: List[Dict[str, Any]], times: List[float]) -> bool:
    """IK knee-fold cap in the planting step. Where planting / grounding folded a leg's lower joint past
    CUTOUT_PLANT_MAX_FOLD_DEG (per rig kind) the whole body rises just enough that the leg reaches its
    planted foot at the cap; smoothed over a few frames. True when any frame moved (the caller plants /
    grounds again)."""
    rig = ch.rig
    cap = _C.CUTOUT_PLANT_MAX_FOLD_DEG.get(rig.get("kind") or "", _C.CUTOUT_PLANT_MAX_FOLD_DEG["default"])
    ends = ground_ends(rig)
    segs = [s for s in ch.segs if not s.additive and not s.idle and s.clip.get("contacts")
            and getattr(s, "plant", True) and s.clip["kind"] == "cycle" and s.moves]
    if not ends or not segs:
        return False
    by_id = {p["id"]: p for p in rig["parts"]}
    cos_cap = math.cos(math.radians(cap))
    leg_cos = {lower: fold_cos(rig, lower) for _end, lower, _upper, _low, _pts in ends}
    lifts = [0.0] * len(frames)
    idx = R.joint_index(rig)
    pins: Dict[int, List[Tuple[str, str, str, Tuple[float, float]]]] = {}
    downs: Dict[int, set] = {}
    room: Dict[int, float] = {}
    for fi, (t, fr) in enumerate(zip(times, frames)):
        seg = next((s for s in segs if s.t0 <= t <= s.t1), None)
        if seg is None or (fr.get("att") or (0, 0, 0, 1, 0))[4] > 0:
            continue
        ph = seg.phase(t) if seg.clip["kind"] == "once" else seg.phase(t) % 1.0
        down = {e for joint, spans in seg.clip["contacts"].items() if any(a <= ph <= b for a, b in spans)
                for e in R.resolve_joint(idx, joint, ch.mapping or None)}
        downs[fi] = down
        T = fr["T"]
        for end, lower, upper, _low, _pts in ends:
            if end not in down:
                continue
            pu, pl, pe = by_id[upper], by_id[lower], by_id[end]
            hx, hy = R.apply(T[upper], *pu["joint"])
            fx, fy = R.apply(T[end], *pe["joint"])
            reach = (math.dist(pu["joint"], pl["joint"]) + math.dist(pl["joint"], pe["joint"])) * 0.999
            if abs(fx - hx) < reach:
                room[fi] = min(room.get(fi, math.inf), max(0.0, math.sqrt(reach * reach - (fx - hx) ** 2) - (fy - hy)))
            cos_leg = leg_cos.get(lower, cos_cap)
            pu, pl, pe = by_id[upper], by_id[lower], by_id[end]
            hx, hy = R.apply(T[upper], *pu["joint"])
            kx, ky = R.apply(T[lower], *pl["joint"])
            fx, fy = R.apply(T[end], *pe["joint"])
            l1, l2 = math.dist((hx, hy), (kx, ky)), math.dist((kx, ky), (fx, fy))
            if l1 < 1e-6 or l2 < 1e-6:
                continue
            c = ((kx - hx) * (fx - kx) + (ky - hy) * (fy - ky)) / (l1 * l2)
            if c >= cos_leg:
                continue
            d_min = math.sqrt(max(0.0, l1 * l1 + l2 * l2 + 2 * l1 * l2 * cos_leg))
            dx, dy = fx - hx, fy - hy
            if dy <= 0 or abs(dx) >= d_min:
                continue
            lifts[fi] = max(lifts[fi], math.sqrt(d_min * d_min - dx * dx) - dy)
            pins.setdefault(fi, []).append((end, lower, upper, _stage_pt(ch, fr, fx, fy)))
    if not any(x > 0.05 for x in lifts):
        return False
    n = len(lifts)
    wide = [max(lifts[max(0, i - 2):i + 3]) for i in range(n)]
    smooth = [sum(wide[max(0, i - 2):i + 3]) / len(wide[max(0, i - 2):i + 3]) for i in range(n)]
    # F5: never past a planted leg's reach (a fold over the cap reads; a foot dragged along does not)
    smooth = [min(x, room.get(i, math.inf)) for i, x in enumerate(smooth)]
    unit = rig["unit"] or 1.0
    for fi, (fr, lift) in enumerate(zip(frames, smooth)):
        if lift <= 0.05:
            continue
        feet = {}
        for end, lower, upper, _low, _pts in ends:
            if end in downs.get(fi, ()):
                feet[end] = (lower, upper, _stage_pt(ch, fr, *R.apply(fr["T"][end], *by_id[end]["joint"])))
        fr["root"] = {**fr["root"], "y": fr["root"].get("y", 0.0) - lift / unit}
        fr["T"] = R.pose_transforms(rig, {**fr["pose"], "__root__": fr["root"]})
        for end, (lower, upper, target) in feet.items():
            _reach_to(ch, fr, end, lower, upper, target)
    return True


def leg_spans(rig: Dict[str, Any]) -> Dict[str, Tuple[float, float]]:
    """{ground end: (hip-to-end rig px with the lower joint folded to its natural joint limit (0 = no limit), at
    full stretch x 0.999)}. Cached on the rig (its parts list)."""
    got = rig.get("_leg_spans")
    if got is not None and got[0] is rig.get("parts"):
        return got[1]
    lims = R.joint_limits(rig)
    by_id = {p["id"]: p for p in rig["parts"]}
    out: Dict[str, Tuple[float, float]] = {}
    for end, lower, upper, _low, _pts in ground_ends(rig):
        lim = lims.get(lower)
        least = 0.0
        if lim:
            lo, hi, side = lim
            T = R.pose_transforms(rig, {lower: {"rotate": hi if side > 0 else lo}})
            least = math.dist(R.apply(T[upper], *by_id[upper]["joint"]), R.apply(T[lower], *by_id[end]["joint"]))
        out[end] = (least, (math.dist(by_id[upper]["joint"], by_id[lower]["joint"])
                            + math.dist(by_id[lower]["joint"], by_id[end]["joint"])) * 0.999)
    rig["_leg_spans"] = (rig.get("parts"), out)
    return out


def _on_ground(hip: Tuple[float, float], spot: Tuple[float, float], span: Tuple[float, float], k: float
               ) -> Tuple[float, float]:
    """The point on the ground line through ``spot`` (stage px) nearest it that a leg from ``hip`` reaches within
    its span (folded no further than its limit, no further than its length)."""
    least, most = span[0] * k, span[1] * k
    dy = spot[1] - hip[1]
    d = math.dist(hip, spot)
    side = 1.0 if spot[0] >= hip[0] else -1.0
    if d > most and abs(dy) < most:
        return hip[0] + side * math.sqrt(most * most - dy * dy), spot[1]
    if d < least and abs(dy) < least:
        return hip[0] + side * math.sqrt(least * least - dy * dy), spot[1]
    return spot


def _root_ease(ch: Char, frames: List[Dict[str, Any]], times: List[float],
               holds: Optional[Dict[int, Dict[str, Any]]] = None) -> bool:
    """Planted and grounded ends win over the keyed body. A leg reaches no further than its length and folds no
    further than its joint limit; where the keyed root (height, tilt, shift) leaves a planted end
    (``holds``) or a grounded one (on or under the ground) out of that range (a heavy bear's crouch or play
    bow, a cat curled lower than its hocks fold), the root eases toward rest just enough that every one is
    reached, eased over CUTOUT_PLANT_DIP_EASE_SECONDS; the ends then reach back to their spots. The least
    share kept per beat goes on the segment (``root_kept``) for the render notes. Any clip, any body plan.
    True when moved."""
    rig = ch.rig
    ends = ground_ends(rig)
    if not ends:
        return False
    by_id = {p["id"]: p for p in rig["parts"]}
    span = leg_spans(rig)
    tol = max(0.75, 0.6 * ch.k)
    slack = 0.5

    def root_at(fr: Dict[str, Any], s: float) -> Dict[str, Any]:
        return {**fr["root"], **{k: fr["root"][k] * s for k in ("x", "y", "rotate") if k in fr["root"]}}

    def fits(fr: Dict[str, Any], goals: Dict[str, Any], s: float) -> bool:
        T = R.pose_transforms(rig, {**fr["pose"], "__root__": root_at(fr, s)})
        for end, (_lower, upper, goal) in goals.items():
            hx, hy = _stage_pt(ch, {**fr, "T": T}, *R.apply(T[upper], *by_id[upper]["joint"]))
            d = math.dist((hx, hy), goal)
            least, most = span[end]
            if d < least * ch.k - slack or d > most * ch.k + slack:
                return False
        return True

    keep = [1.0] * len(frames)
    goals_at: Dict[int, Dict[str, Tuple[str, str, Tuple[float, float]]]] = {}
    for fi, fr in enumerate(frames):
        if (fr.get("att") or (0, 0, 0, 1, 0))[4] > 0 or not any(fr["root"].get(k) for k in ("x", "y", "rotate")):
            continue
        T = fr["T"]
        held = (holds or {}).get(fi, {})
        goals: Dict[str, Tuple[str, str, Tuple[float, float]]] = {}
        for ge in ends:
            end, lower, upper = ge[0], ge[1], ge[2]
            sink = _sink_px(ch, fr, end, ge)
            if end not in held and (sink < -tol or fr.get("air")):
                continue
            jx, jy = _stage_pt(ch, fr, *R.apply(T[lower], *by_id[end]["joint"]))
            if end in held:
                goals[end] = (lower, upper, held[end])
            else:  # free on the ground: onto it, along it where the leg cannot reach straight up
                hip = _stage_pt(ch, fr, *R.apply(T[upper], *by_id[upper]["joint"]))
                goals[end] = (lower, upper, _on_ground(hip, (jx, jy - max(0.0, sink)), span[end], ch.k))
        goals_at[fi] = goals
        if not goals or fits(fr, goals, 1.0):
            continue
        ok = next((x / 20.0 for x in range(19, -1, -1) if fits(fr, goals, x / 20.0)), None)
        if ok is None:
            continue
        lo_s, hi_s = ok, ok + 0.05
        for _ in range(6):
            mid = (lo_s + hi_s) / 2
            lo_s, hi_s = (mid, hi_s) if fits(fr, goals, mid) else (lo_s, mid)
        keep[fi] = lo_s
    if all(k >= 1.0 for k in keep):
        return False
    ease = _C.CUTOUT_PLANT_DIP_EASE_SECONDS

    def near(i: int) -> List[int]:
        return [j for j in range(len(times)) if abs(times[j] - times[i]) <= ease + 1e-9]
    wide = [min(keep[j] for j in near(i)) for i in range(len(keep))]
    smooth = [sum(wide[j] for j in near(i)) / len(near(i)) for i in range(len(wide))]
    moved = False
    for fi, (fr, s) in enumerate(zip(frames, smooth)):
        if s >= 1.0 - 1e-6:
            continue
        fr["root"] = root_at(fr, s)
        fr["T"] = R.pose_transforms(rig, {**fr["pose"], "__root__": fr["root"]})
        for end, (lower, upper, goal) in (goals_at.get(fi) or {}).items():
            _reach_to(ch, fr, end, lower, upper, goal)
        seg = next((g for g in ch.segs if not g.additive and g.t0 <= times[fi] <= g.t1), None)
        if seg is not None:
            seg.root_kept = min(getattr(seg, "root_kept", 1.0), s)
        moved = True
    return moved


def _stretch_dip(ch: Char, frames: List[Dict[str, Any]], times: List[float], needs: Dict[int, float]) -> bool:
    """The mirror of _fold_cap. Where a held foot is past its leg's reach (the gait's stance outlasts a short or
    straight-drawn leg: the gallop's trailing hind), the body comes down just enough that the leg reaches
    it, at most CUTOUT_PLANT_MAX_DIP of the height, eased over CUTOUT_PLANT_DIP_EASE_SECONDS (was: the foot
    dragged along with the hips at any cadence). True when any frame moved."""
    cap = _C.CUTOUT_PLANT_MAX_DIP * ch.height_px()
    raw = [min(cap, max(0.0, needs.get(i, 0.0))) for i in range(len(frames))]
    if not any(x > 0.05 for x in raw):
        return False
    ease = _C.CUTOUT_PLANT_DIP_EASE_SECONDS

    def near(i: int) -> List[int]:
        return [j for j in range(len(times)) if abs(times[j] - times[i]) <= ease + 1e-9]
    wide = [max(raw[j] for j in near(i)) for i in range(len(raw))]
    smooth = [sum(wide[j] for j in near(i)) / len(near(i)) for i in range(len(wide))]
    per = 1.0 / (max(1e-6, ch.k) * float(ch.rig.get("unit") or 1.0))
    for fr, d in zip(frames, smooth):
        if d > 0.05:
            fr["root"] = {**fr["root"], "y": fr["root"].get("y", 0.0) + d * per}
    return True


def _reach_to(ch: Char, fr: Dict[str, Any], end: str, lower: str, upper: str, target: Tuple[float, float],
              roll: Optional[Tuple[float, float]] = None) -> None:
    """two-bone IK of one leg so its end joint lands on a stage point (natural bend). ``roll`` (level angle, share):
    the end keeps that share of its turn from level."""
    from src.gallery.visuals import ik
    rig = ch.rig
    by_id = {p["id"]: p for p in rig["parts"]}
    pu, pl, pe = by_id[upper], by_id[lower], by_id[end]
    T = fr["T"]
    pose = fr["pose"]
    par = T[pu["parent"]] if pu["parent"] else R.IDENT
    ux, uy = _stage_pt(ch, fr, *R.apply(par, *pu["joint"]))
    kx, ky = _stage_pt(ch, fr, *R.apply(T[upper], *pl["joint"]))
    jx, jy = _stage_pt(ch, fr, *R.apply(T[lower], *pe["joint"]))
    l1 = math.dist(pu["joint"], pl["joint"]) * ch.k
    l2 = math.dist(pl["joint"], pe["joint"]) * ch.k
    if l1 < 1e-3 or l2 < 1e-3:
        return
    far = math.dist((ux, uy), target)
    if far >= (l1 + l2) * 0.999:
        f = (l1 + l2) * 0.999 / far
        target = (ux + (target[0] - ux) * f, uy + (target[1] - uy) * f)
    bend = _ik_bend(rig, lower, fr["face"], (ux, uy), (kx, ky), (jx, jy))
    a1, a2 = ik.two_bone((ux, uy), target, l1, l2, bend)
    f = fr["face"]
    w1 = a1 if f > 0 else 180.0 - a1
    w2 = (a1 + a2) if f > 0 else 180.0 - (a1 + a2)
    rest1 = math.degrees(math.atan2(pl["joint"][1] - pu["joint"][1], pl["joint"][0] - pu["joint"][0]))
    rest2 = math.degrees(math.atan2(pe["joint"][1] - pl["joint"][1], pe["joint"][0] - pl["joint"][0]))
    a_par = par[1] if pu["parent"] else 0.0
    end_world = T[end][1]
    if roll is not None:
        end_world = roll[0] + _wrap180(end_world - roll[0]) * roll[1]
    r1 = R.near_limits(rig, upper, w1 - rest1 - a_par - pu["rest"])
    pose.setdefault(upper, {})["rotate"] = r1
    pose.setdefault(lower, {})["rotate"] = R.near_limits(rig, lower, w2 - rest2 - (a_par + pu["rest"] + r1) - pl["rest"])
    R.limit_pose(rig, pose)
    fr["T"] = R.pose_transforms(rig, {**pose, "__root__": fr["root"]})
    pose.setdefault(end, {})["rotate"] = _wrap180(end_world - fr["T"][lower][1] - pe["rest"])
    fr["T"] = R.pose_transforms(rig, {**pose, "__root__": fr["root"]})


def ground_ends(rig: Dict[str, Any]) -> List[Tuple[str, str, str, float, List[Tuple[float, float]]]]:
    """The parts that stand on the ground at rest (feet, paws): (end, lower, upper, rest bottom y in rig px,
    drawing points). Parts whose lowest point at rest is within 8 % of the rig's height of the ground line
    (y 0), with two bones above them. Cached on the rig (its parts list)."""
    got = rig.get("_ground_ends")
    if got is not None and got[0] is rig.get("parts"):
        return got[1]
    out = []
    if rig.get("kind") not in ("plant", "object"):
        by_id = {p["id"]: p for p in rig["parts"]}
        T0 = R.pose_transforms(rig, {})
        _x0, y0, _x1, y1 = R.bounds(rig)
        near = 0.08 * max(1.0, y1 - y0)
        soft = R.ground_parts(rig)[1]
        for p in rig["parts"]:
            if p["id"] in soft:
                continue  # drapes (_drape), never tips what it hangs from
            lower = p["parent"]
            upper = by_id[lower]["parent"] if lower else None
            if not upper or any(q["parent"] == p["id"] for q in rig["parts"]):
                continue
            if not by_id[upper]["parent"]:
                continue  # (bird) would tip the whole body to plant the foot
            pts = [q for pts, _c in R._all_points(p["drawing"]) for q in pts]
            if not pts:
                continue
            low = max(R.apply(T0[p["id"]], *q)[1] for q in pts)
            if low >= -near:
                out.append((p["id"], lower, upper, max(0.0, low), pts))
    rig["_ground_ends"] = (rig.get("parts"), out)
    return out


def _sink_px(ch: Char, fr: Dict[str, Any], end: str, ge: Tuple[Any, ...]) -> float:
    """Stage px a ground end's lowest point sits under the character's ground line."""
    pts = R.as_drawn(ch.rig, fr["pose"], {end: ge[4]})[end]
    low = max(_stage_pt(ch, fr, *R.apply(fr["T"][end], *q))[1] for q in pts)
    return low - (fr["xy"][1] + ge[3] * ch.k + (fr.get("floor") or {}).get(end, 0.0))


def _ground(ch: Char, frames: List[Dict[str, Any]]) -> None:
    """No foot or paw below the ground (where there is one: ``no_ground``). After the clip, blends, keyed poses and planting, an end part whose lowest
    point sinks under the character's ground line (its stage y) is lifted back onto it: the two bones above
    are re-solved (ik.two_bone, knee bent the way it already bends) and the end is laid flat at its rest
    angle."""
    from src.gallery.visuals import ik
    rig = ch.rig
    ends = ground_ends(rig)
    if not ends:
        return
    by_id = {p["id"]: p for p in rig["parts"]}
    rest_world = R.pose_transforms(rig, {})
    spans = leg_spans(rig)
    tol = max(0.75, 0.6 * ch.k)
    for fr in frames:
        gy, air = fr["xy"][1], fr.get("air", 0.0)
        if air >= 1.0:
            continue
        for end, lower, upper, rest_low, outline in ends:
            pu, pl, pe = by_id[upper], by_id[lower], by_id[end]
            pose, hangs = fr["pose"], 0.0
            floor = gy + (fr.get("floor") or {}).get(end, 0.0)
            pts = R.as_drawn(rig, pose, {end: outline})[end]

            def sink() -> float:
                T = fr["T"]
                low = max(_stage_pt(ch, fr, *R.apply(T[end], *q))[1] for q in pts)
                return low - (floor + rest_low * ch.k + tol) - hangs

            def flat() -> None:
                was = pose.setdefault(end, {}).get("rotate", 0.0) if air else 0.0
                level = _wrap180(rest_world[end][1] - fr["T"][lower][1] - pe["rest"])
                pose.setdefault(end, {})["rotate"] = was + _wrap180(level - was) * (1.0 - air) if air else level
                fr["T"] = R.pose_transforms(rig, {**pose, "__root__": fr["root"]})

            if sink() <= 0:
                continue
            hangs = air * sink()
            flat()
            over = sink()
            if over <= 0:
                continue
            T = fr["T"]
            jx, jy = _stage_pt(ch, fr, *R.apply(T[lower], *pe["joint"]))
            par = T[pu["parent"]] if pu["parent"] else R.IDENT
            ux, uy = _stage_pt(ch, fr, *R.apply(par, *pu["joint"]))
            kx, ky = _stage_pt(ch, fr, *R.apply(T[upper], *pl["joint"]))
            l1 = math.dist(pu["joint"], pl["joint"]) * ch.k
            l2 = math.dist(pl["joint"], pe["joint"]) * ch.k
            target = _on_ground((ux, uy), (jx, jy - over), spans[end], ch.k)
            if l1 < 1e-3 or l2 < 1e-3 or math.dist((ux, uy), target) >= (l1 + l2) * 0.999 + 1e-6:
                continue
            bend = _ik_bend(rig, lower, fr["face"], (ux, uy), (kx, ky), (jx, jy))
            a1, a2 = ik.two_bone((ux, uy), target, l1, l2, bend)
            f = fr["face"]
            w1 = a1 if f > 0 else 180.0 - a1
            w2 = (a1 + a2) if f > 0 else 180.0 - (a1 + a2)
            rest1 = math.degrees(math.atan2(pl["joint"][1] - pu["joint"][1], pl["joint"][0] - pu["joint"][0]))
            rest2 = math.degrees(math.atan2(pe["joint"][1] - pl["joint"][1], pe["joint"][0] - pl["joint"][0]))
            a_par = par[1] if pu["parent"] else 0.0
            r1 = R.near_limits(rig, upper, w1 - rest1 - a_par - pu["rest"])
            pose.setdefault(upper, {})["rotate"] = r1
            pose.setdefault(lower, {})["rotate"] = R.near_limits(rig, lower,
                                                                 w2 - rest2 - (a_par + pu["rest"] + r1) - pl["rest"])
            fr["T"] = R.pose_transforms(rig, {**pose, "__root__": fr["root"]})
            flat()


def aloft_share(rig: Dict[str, Any], clip: Dict[str, Any], phase: float, root: Dict[str, float]) -> float:
    """0-1: how far a clip has the whole body off the ground on purpose at ``phase``: its own ``air``, else its root
    keyed above rest (more room while the body is turned over, where the keyed height fits one figure only)."""
    air = clip.get("air")
    if air is not None:
        p = phase if clip["kind"] == "once" else phase % 1.0
        return 1.0 if any(a - 1e-9 <= p <= b + 1e-9 for a, b in air) else 0.0
    _x0, y0, _x1, y1 = R.rest_bounds(rig)
    up = -root.get("y", 0.0) * rig["unit"] / max(1.0, y1 - y0)
    turned = min(1.0, abs(_wrap180(root.get("rotate", 0.0))) / _C.CUTOUT_SETTLE_TURNED_DEG)
    most = _C.CUTOUT_SETTLE_ALOFT + (_C.CUTOUT_SETTLE_ALOFT_TURNED - _C.CUTOUT_SETTLE_ALOFT) * _smooth(turned)
    return max(0.0, min(1.0, 2.5 * up / most - 1.5))


def _leaves_ground(ch: Char, seg: "Seg") -> bool:
    """Its clip takes the body off the ground (a flight, a leap), or the body never stands on it (a fish, a sky thing)."""
    if not R.on_ground(ch.rig):
        return True
    return any(aloft_share(ch.rig, seg.clip, i / 8, M.sample(seg.bound, i / 8, 0.0, seg.env, None)[1]) > 0.5
               for i in range(9))


def no_ground(ch: Char, t: float) -> bool:
    """The clip at ``t`` is in the air from end to end (``air`` true: it climbs, hangs, swims): nothing under the body
    to stand on. A leap (``air`` spans) still has the ground under it."""
    seg = _seg_at(ch, t)
    return seg is not None and any(a <= 0.0 and b >= 1.0 for a, b in seg.clip.get("air") or ())


def on_support(ch: Char, t: float) -> bool:
    """Carried standing on its ground point (a perch, a nest, a bed): what carries it is its ground."""
    from src.gallery.visuals import attach as AT
    seg = next((s for s in ch.segs if not s.additive and s.t0 <= t + 1e-9 < s.t1), None)
    e = (getattr(seg, "attach_in", None) or getattr(seg, "detach_from", None)) if seg is not None else None
    e = e or AT.active(ch.attach_events, t)
    return e is not None and not any(e.get(k) for k in ("flight", "keep", "hang", "slide", "fit")) \
        and AT.self_part(ch.rig, e) is None


def ground_share(ch: Char, fr: Dict[str, Any], t: float) -> float:
    """0-1: how far the body is meant to rest on the ground at ``t``. 0 = carried, in a gait (its planted feet and
    flight phases are the clip's), a pose or clip of the call's own, a named state, or in the air on purpose (aloft_share)."""
    seg = _seg_at(ch, t)
    if not R.on_ground(ch.rig) or seg is None:
        return 0.0
    share = max(0.0, 1.0 - (fr.get("att") or (0, 0, 0, 1, 0))[4])
    if share < 1 and on_support(ch, t):
        share = 1.0
    elif getattr(seg, "attach_in", None):
        return 0.0
    clip = seg.clip
    gait = clip["kind"] == "cycle" and (seg.moves or (clip.get("contacts") and clip.get("travel")))
    if gait or (getattr(seg, "own", False) and not getattr(seg, "verb", False)) or getattr(seg, "from_rest", False):
        return 0.0
    return share * (1.0 - aloft_share(ch.rig, clip, seg.phase(t), fr.get("keyed") or fr["root"]))


def _in_gait(ch: Char, fr: Dict[str, Any], t: float) -> bool:
    """Walking, running, creeping over the ground in a library clip."""
    seg = _seg_at(ch, t)
    return seg is not None and seg.clip["kind"] == "cycle" and seg.moves and bool(seg.clip.get("contacts")) \
        and not fr.get("air") and (fr.get("att") or (0, 0, 0, 1, 0))[4] <= 0 \
        and (getattr(seg, "verb", False) or not getattr(seg, "own", False))


def rest_line(rig: Dict[str, Any]) -> float:
    """Rig y the body's lowest bearing point keeps to: the ground (0), or as high as a body that is drawn off it
    (a ghost, a flying state, feet a hair above the line)."""
    got = rig.get("_rest_line")
    if got is None or got[0] is not rig.get("parts"):
        bear = R.ground_parts(rig)[0]
        low = min(0.0, R.lowest(R.pose_transforms(rig, {}), bear)[0]) if bear else 0.0
        _x0, y0, _x1, y1 = R.rest_bounds(rig)
        gap = -low / max(1.0, y1 - y0)
        off = M.plan_of(rig) == "hovering" or gap > 0.08 or gap <= _C.MOTION_MATRIX_FLOAT_MAX
        got = rig["_rest_line"] = (rig.get("parts"), low if off else 0.0)
    return got[1]


def _lies_turned(rig: Dict[str, Any], frames: List[Dict[str, Any]], times: List[float], idx: List[int],
                 share: List[float]) -> List[List[int]]:
    """Runs of frames in which a level body (an animal's; an upright one lies at a quarter turn) lies turned over on
    the ground, at least CUTOUT_SETTLE_LIES_SECONDS each."""
    out: List[List[int]] = []
    run: List[int] = []
    if rig.get("kind") == "biped":
        return out
    least = _C.CUTOUT_SETTLE_LIES_DEG
    for i in list(idx) + [-1]:
        turn = frames[i].get("keyed", frames[i]["root"]).get("rotate", 0.0) if i >= 0 else 0.0
        if i >= 0 and share[i] >= 0.999 and least < abs(turn) < 360.0 - least:
            run.append(i)
            continue
        if run and times[run[-1]] - times[run[0]] >= _C.CUTOUT_SETTLE_LIES_SECONDS:
            out.append(run)
        run = []
    return out


def _keys_stop(frames: List[Dict[str, Any]], times: List[float], idx: List[int], seg: "Seg") -> float:
    """Clip phase from which the body's own keys (root height and turn) stand still."""
    last = frames[idx[-1]].get("keyed") or {}
    unit = {"rotate": _C.CUTOUT_SETTLE_STILL_DEG, "y": _C.CUTOUT_SETTLE_STILL_Y}
    for i in reversed(idx):
        now = frames[i].get("keyed") or {}
        if any(abs(now.get(k, 0.0) - last.get(k, 0.0)) > tol for k, tol in unit.items()):
            return max(0.1, min(1.0, seg.phase(times[i])))
    return max(0.1, min(1.0, (seg.blend or 0.0) / max(1e-3, seg.t1 - seg.t0)))


def _tilts(ch: Char, frames: List[Dict[str, Any]], times: List[float], share: List[float]
           ) -> Tuple[List[float], List[float]]:
    """Degrees per frame the body leans so a held lying / sitting pose rests on parts either side of its middle (a
    big head and a flat back: the trunk comes down to the ground). Only a pose that would tip over, eased in
    until its keys stand still and out over the next beat's blend. A body that lies turned over for a while in
    a clip comes down on its trunk, with its turn. -> (degrees, how far it lies turned over 0-1) per frame."""
    rig, outlines = ch.rig, R.ground_parts(ch.rig)[0]
    out, lays = [0.0] * len(frames), [0.0] * len(frames)
    if -rest_line(rig) > _C.MOTION_MATRIX_FLOAT_MAX * R.ground_size(rig) or not R.can_tip(rig):
        return out, lays
    size = R.ground_size(rig)
    held = _C.CUTOUT_SETTLE_BALANCE * size + R.rest_past(rig)

    unit, free, band = rig["unit"] or 1.0, _C.CUTOUT_SETTLE_FREE * size, _C.MOTION_MATRIX_CONTACT_BAND * size

    def turned(fr: Dict[str, Any], by: float) -> None:
        fr["root"] = {**fr["root"], "rotate": fr["root"].get("rotate", 0.0) + by}
        fr["T"] = R.pose_transforms(rig, {**fr["pose"], "__root__": fr["root"]})

    def fall(fr: Dict[str, Any], bear: Dict[str, Any], heads: bool) -> float:
        """Degrees ``fr`` turns until ``bear`` holds it up."""
        lean, first, best = 0.0, 0.0, None
        feet = R.on_feet(rig, fr["T"], bear, band)
        most = _C.CUTOUT_SETTLE_TILT_MAX_DEG if feet or abs(_wrap180(fr["root"].get("rotate", 0.0))) <= M.LAYS_DEG \
            else _C.CUTOUT_SETTLE_ROLL_MAX_DEG
        if heads:
            _head_up(ch, fr, bear, rest_line(rig), free, 1.0)
        for _ in range(8):
            past, turn = R.balance(fr["T"], bear, band)
            first = past if best is None else first
            if best is None or past < best[0]:
                best = (past, lean)
            if past <= max(held, R.feet_hold(turn) * size if feet and lean == 0 else 0.0) or abs(turn) < 0.1:
                break
            if abs(lean + turn) > most:
                break
            lean += turn
            turned(fr, turn)
            if heads:
                _head_up(ch, fr, bear, rest_line(rig), free, 1.0)
            _lower(fr, -R.lowest(fr["T"], bear)[0], unit)
            _ground(ch, [fr])
        got = best[1] if best[0] <= 0.5 * first else 0.0
        turned(fr, got - lean)
        return got

    def lean_of(k: int, lies: bool = False) -> float:
        fr = {**frames[k], "pose": {pid: dict(x) for pid, x in frames[k]["pose"].items()}}
        bear = R.as_drawn(rig, fr["pose"], outlines)
        if not lies:
            return fall(fr, bear, True)
        flat = {pid: o for pid, o in bear.items() if pid not in _headed(rig)}
        lean = fall(fr, flat, False)
        _lower(fr, rest_line(rig) - R.lowest(fr["T"], flat)[0], unit)
        _bend_less(ch, fr, bear, rest_line(rig), free, 1.0, ("neck", "head", "jaw"), turned=True)
        return lean + fall(fr, bear, False)
    main = [s for s in ch.segs if not s.additive]
    prev = 0.0
    for n, seg in enumerate(main):
        end = main[n + 1].t0 if n + 1 < len(main) else times[-1] + 1.0
        idx = [i for i, t in enumerate(times) if seg.t0 - 1e-9 <= t < end - 1e-9]
        if not idx:
            continue
        once, lean = seg.clip["kind"] == "once", 0.0
        still = [i for i in idx if not once or times[i] >= seg.t1 - 1e-6] or idx[-1:]
        k = still[0] if once else still[len(still) // 2]
        if (seg.clip.get("hold") if once else not (seg.idle or seg.clip.get("contacts"))) and share[k] >= 0.999 and getattr(seg, "aim_beat", None) is None \
                and not (n + 1 < len(main) and getattr(main[n + 1], "aim_beat", None) is not None):  # about to lean on it
            lean = lean_of(k)
        runs = []
        for run in _lies_turned(rig, frames, times, idx, share) if once else []:
            if run[-1] >= k and seg.clip.get("hold"):
                continue  # it stays so: the held pose's lean
            some = run[::max(1, len(run) // _C.CUTOUT_SETTLE_ROLL_SAMPLES)]
            runs.append((run[0], run[-1], sorted(lean_of(n, True) for n in some)[len(some) // 2]))
        stop = _keys_stop(frames, times, idx, seg) if once and lean else 1.0
        start = _C.CUTOUT_SETTLE_TILT_FROM * stop
        if runs:
            start = min(max(start, seg.phase(times[runs[-1][1]])), stop - 0.05)
        for i in idx:
            t = times[i]
            into = 1.0 if not once else (seg.phase(t) - start) / (stop - start)
            left = 1.0 - _smooth((t - seg.t0) / max(1e-3, seg.blend or 1e-3))
            out[i] = lean * _smooth(into) + prev * left if once or prev else lean
            for a, b, roll in runs:
                turn = frames[i]["root"].get("rotate", 0.0)
                near = 0.0 if a <= i <= b else abs(turn - frames[a if i < a else b]["root"].get("rotate", 0.0))
                w = _smooth(1.0 - near / _C.CUTOUT_SETTLE_ROLL_MAX_DEG)
                out[i] += roll * w
                lays[i] = max(lays[i], w)
        prev = out[idx[-1]]
    return out, lays


def _free_limbs(ch: Char, t: float) -> set:
    """Limbs a cycle on the spot does not plant while it plants others (a digging paw): they lift the body less."""
    seg = _seg_at(ch, t)
    if seg is None or seg.clip["kind"] != "cycle" or not seg.clip.get("contacts"):
        return set()
    index = R.joint_index(ch.rig)
    planted = {e for j in seg.clip["contacts"] for e in R.resolve_joint(index, j, ch.mapping or None)}
    ends = ground_ends(ch.rig)
    if not any(e[0] in planted for e in ends):
        return set()
    return {pid for e in ends if e[0] not in planted for pid in e[:3] if pid}


def _headed(rig: Dict[str, Any]) -> set:
    return {p["id"] for p in rig["parts"] if R._part_word(p) in ("neck", "head", "jaw")}


def _head_up(ch: Char, fr: Dict[str, Any], bear: Dict[str, Any], line: float, free: float, w: float) -> None:
    """A head (or an insect's hind body) that dips under the ground while the body stands on its feet or lies on its
    belly bends down less, instead of lifting the body."""
    for words in (("neck", "head", "jaw"), ("tail",)):
        _bend_less(ch, fr, bear, line, free, w, words)


def _bend_less(ch: Char, fr: Dict[str, Any], bear: Dict[str, Any], line: float, free: float, w: float,
               words: Tuple[str, ...], turned: bool = False,
               gait: bool = False) -> None:
    """``turned``: the body lies turned over; its head comes off the ground either way round. ``gait``: its feet
    may all be off the ground."""
    rig = ch.rig
    ends = [p["id"] for p in rig["parts"] if R._part_word(p) in words]
    top = {pid: o for pid, o in bear.items() if pid in ends}
    rest = {pid: o for pid, o in bear.items() if pid not in top}
    if "head" in words and getattr(_seg_at(ch, fr["t"]), "aim_beat", None) is None:
        top = {**top, **R.face_parts(rig)}
    if not top or not rest or R.lowest(fr["T"], top)[0] <= line + free:
        return
    if not turned and (
            (not gait and R.lowest(fr["T"], rest)[0] < line - 2 * free)
            or abs(_wrap180(fr["root"].get("rotate", 0.0))) > M.LAYS_DEG):
        return
    was = {pid: fr["pose"][pid]["rotate"] for pid in ends if (fr["pose"].get(pid) or {}).get("rotate")}
    deep = R.lowest(fr["T"], top)[0]

    def lowers(pid: str) -> bool:
        T = R.pose_transforms(rig, {**fr["pose"], pid: {**fr["pose"][pid], "rotate": 0.0}, "__root__": fr["root"]})
        return R.lowest(T, top)[0] < deep
    was = {pid: a for pid, a in was.items() if lowers(pid)}  # a turn that holds it up stays
    base = {pid: dict(fr["pose"].get(pid) or {}) for pid in ends}
    raised = [p["id"] for p in rig["parts"] if R._part_word(p) in ("neck", "head") and p["id"] in ends]
    way = 1.0
    if turned and raised:
        neck = raised[0]
        T = R.pose_transforms(rig, {**fr["pose"], neck: {**base[neck], "rotate": base[neck].get("rotate", 0.0) - 5.0},
                                    "__root__": fr["root"]})
        way = 1.0 if R.lowest(T, top)[0] < deep else -1.0

    def at(keep: float) -> float:
        """The lowering turns at this share; under 0: none of them, and the head raised."""
        up = _C.CUTOUT_SETTLE_HEAD_UP_DEG * max(0.0, -keep) / max(1, len(raised))
        for pid in set(was) | set(raised if up or keep < 0 else ()):
            a = base[pid].get("rotate", 0.0) + was.get(pid, 0.0) * (max(0.0, keep) - 1.0)
            fr["pose"].setdefault(pid, {})["rotate"] = a - (way * up if pid in raised else 0.0)
        if up:
            R.limit_pose(rig, fr["pose"])
        fr["T"] = R.pose_transforms(rig, {**fr["pose"], "__root__": fr["root"]})
        return R.lowest(fr["T"], top)[0] - line - free
    lo, hi = 0.0, 1.0
    if raised and at(0.0) > 0 and getattr(_seg_at(ch, fr["t"]), "aim_beat", None) is None:
        lo, hi = -1.0, 0.0
    if lo == 0.0 or at(lo) <= 0:
        for _ in range(7):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if at(mid) <= 0 else (lo, mid)
    for pid in raised:
        fr["pose"].setdefault(pid, {})["rotate"] = base[pid].get("rotate", 0.0)
    at(1.0 + (lo - 1.0) * w)


def _lower(fr: Dict[str, Any], by: float, unit: float) -> None:
    """The whole body ``by`` rig px down."""
    fr["root"] = {**fr["root"], "y": fr["root"].get("y", 0.0) + by / unit}
    fr["T"] = {pid: (s, a, tx, ty + by) for pid, (s, a, tx, ty) in fr["T"].items()}


def _settle(ch: Char, frames: List[Dict[str, Any]], times: List[float], tilts: bool = True) -> None:
    """The body rests on the ground with the parts that carry it (rigs.ground_parts): a clip keys the root's height
    for one figure, so on another a lying or sitting body hung over the ground or sank into it. Where the
    clip keeps to the ground (ground_share) the root goes down or up until the lowest bearing part touches;
    feet re-planted. Within CUTOUT_SETTLE_FREE of the ground nothing moves."""
    rig = ch.rig
    if not R.on_ground(rig):
        return
    outlines = R.ground_parts(rig)[0]
    if not outlines:
        return
    share = [ground_share(ch, fr, t) for fr, t in zip(frames, times)]
    if tilts:
        for fr, t, on in zip(frames, times, share):
            if not on and _in_gait(ch, fr, t):
                _bend_less(ch, fr, R.as_drawn(rig, fr["pose"], outlines), rest_line(rig),
                           _C.CUTOUT_SETTLE_FREE * R.rest_height(rig), 1.0, ("neck", "head", "jaw"), gait=True)
    if not any(share):
        return
    ease = _C.CUTOUT_SETTLE_EASE_SECONDS

    def near(i: int) -> List[int]:
        return [j for j in range(max(0, i - 12), min(len(times), i + 13)) if abs(times[j] - times[i]) <= ease + 1e-9]
    _x0, y0, _x1, y1 = R.rest_bounds(rig)
    free = _C.CUTOUT_SETTLE_FREE * max(1.0, y1 - y0)
    line, unit = rest_line(rig), rig["unit"] or 1.0
    moved: set = set()
    tilt, lays = _tilts(ch, frames, times, share) if tilts else ([0.0] * len(frames), [0.0] * len(frames))
    trunk = {pid: o for pid, o in outlines.items() if pid not in _headed(rig)}
    for i, fr in enumerate(frames):
        around = near(i)
        w = min(share[i], sum(share[j] for j in around) / len(around)) if share[i] < 1 else \
            sum(share[j] for j in around) / len(around)
        if w <= 0:
            continue
        bear = R.as_drawn(rig, fr["pose"], outlines)
        if abs(tilt[i]) > 0.05:
            fr["root"] = {**fr["root"], "rotate": fr["root"].get("rotate", 0.0) + tilt[i] * w}
            fr["T"] = R.pose_transforms(rig, {**fr["pose"], "__root__": fr["root"]})
        if lays[i] > 0 and trunk:
            _lower(fr, (line - R.lowest(fr["T"], R.as_drawn(rig, fr["pose"], trunk))[0]) * w * lays[i], unit)
            _bend_less(ch, fr, bear, line, free, w * lays[i], ("neck", "head", "jaw"), turned=True)
        else:
            _head_up(ch, fr, bear, line, free, w)
        if abs(tilt[i]) > 0.05:
            _lower(fr, (line - R.lowest(fr["T"], bear)[0]) * w, unit)
            _ground(ch, [fr])
            moved.add(i)
        loose = _free_limbs(ch, times[i])
        swing = {pid: o for pid, o in bear.items() if pid in loose}
        stand = {pid: o for pid, o in bear.items() if pid not in loose}
        for _ in range(3):
            low = R.lowest(fr["T"], stand if swing and stand else bear)[0]
            if swing and stand:
                low = max(low, R.lowest(fr["T"], swing)[0] - _C.CUTOUT_SETTLE_SWING_DIP * max(1.0, y1 - y0))
            off = line - low
            move = math.copysign(min(abs(off), max(0.0, 2 * (abs(off) - free))), off) * w
            if abs(move) < 0.05:
                break
            _lower(fr, move, unit)
            if move > 0:
                _ground(ch, [fr])
            moved.add(i)
    if not tilts or not moved:
        return
    held = [s for s in ch.segs if not s.additive and s.clip.get("contacts")
            and (s.clip["kind"] == "once" or not (s.moves or s.clip.get("travel")))
            and any(s.t0 <= times[i] <= s.t1 for i in moved)]
    if held:  # the body came to another height over its planted feet
        _plant(ch, frames, times, only=held)
        _ground(ch, frames)
        _settle(ch, frames, times, tilts=False)


def _stretches(low: List[int], times: List[float], room: float) -> List[List[int]]:
    """Runs of frames round ``low`` (each widened by ``room`` seconds, joined where they meet)."""
    out: List[List[int]] = []
    for i in low:
        a = b = i
        while a > 0 and times[i] - times[a - 1] <= room:
            a -= 1
        while b < len(times) - 1 and times[b + 1] - times[i] <= room:
            b += 1
        if out and a <= out[-1][1] + 1:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [list(range(a, b + 1)) for a, b in out]


def _swing(frames: List[Dict[str, Any]], times: List[float], span: List[int], outline: List[Tuple[float, float]],
           joint: Tuple[float, float], pid: str, base: float, tol: float, behind: List[bool], level: List[bool]
           ) -> List[float]:
    """Degrees a soft part turns in each frame of ``span`` so it lies on the ground: the path with the least of
    part under the ground, turn and swing (no whip from one side to the other for a hair's depth). ``level``: the
    trunk is upright, so a thick root just lies there."""
    import numpy as np
    turns = np.arange(-_C.CUTOUT_DRAPE_MAX_DEG, _C.CUTOUT_DRAPE_MAX_DEG + 1, 5.0)
    pts = np.asarray(outline, dtype=float) - np.asarray(joint, dtype=float)
    size = 100.0 * tol
    move = np.abs(turns[:, None] - turns[None])
    cost, came = np.where(turns == 0, 0.0, 1e6 if span[0] else 0.0), []
    for n, i in enumerate(span):
        s, a, _tx, _ty = frames[i]["T"][pid]
        props = frames[i]["pose"].get(pid) or {}
        r = np.radians(a + turns)
        top = R.apply(frames[i]["T"][pid], *joint)[1]
        low = top + (pts[:, 0:1] * float(props.get("scale_x", 1.0)) * s * np.sin(r)
                     + pts[:, 1:2] * float(props.get("scale_y", 1.0)) * s * np.cos(r)).max(axis=0)
        under = np.maximum(0.0, low - max(base, top + tol)) / size
        dt = max(1e-3, times[i] - times[i - 1]) if i else 1 / 15
        flat = np.abs(turns) <= _C.CUTOUT_DRAPE_FLAT_DEG
        thick = float(under[flat].min())  # a thick root lies a little under: never turned on end for it
        lies = level[n] and 3 * tol / size < thick <= _C.CUTOUT_DRAPE_THICK
        shallow = np.minimum(under, max(3 * tol / size, 1.1 * thick if lies else 0.0))
        seen = max(dt, _C.CUTOUT_DRAPE_SEEN_SECONDS)  # one frame of it shows, however short
        here = (_C.CUTOUT_DRAPE_SHALLOW_COST * shallow + np.abs(turns) / 180) * min(dt, 0.1) \
            + _C.CUTOUT_DRAPE_UNDER_COST * (under - shallow) * min(seen, 0.1)
        if lies:
            here = here + np.where(flat, 0.0, min(dt, 0.1))
        if behind[n]:
            here = here + np.where(turns < 0, 1e3, 0.0)
        step = cost[None] + _C.CUTOUT_DRAPE_SWING_COST * (move / 180
                                                         + np.maximum(0.0, move / seen / _C.CUTOUT_SWITCH_MAX_DEG_PER_S - 1))
        came.append(step.argmin(axis=1))
        cost = step.min(axis=1) + here
    k = int(np.argmin(cost)) if span[-1] == len(times) - 1 else int(np.argmin(cost + np.where(turns == 0, 0.0, 1e6)))
    out = []
    for back in reversed(came):
        out.append(float(turns[k]))
        k = int(back[k])
    return out[::-1]


def _drape(ch: Char, frames: List[Dict[str, Any]], times: List[float]) -> None:
    """Tails, wings, hems and capes never go through the ground or hold the body up: each one that would swings
    about its joint (a skirt with the thighs, then gathered) until it lies on the ground; the next part down the chain follows from there."""
    rig = ch.rig
    if not R.on_ground(rig):
        return
    soft = R.ground_parts(rig)[1]
    if not soft:
        return
    by_id = {p["id"]: p for p in rig["parts"]}
    order = [p["id"] for p in rig["parts"] if p["id"] in soft]
    T0 = R.pose_transforms(rig, {})
    _x0, y0, _x1, y1 = R.rest_bounds(rig)
    tol = 0.01 * max(1.0, y1 - y0)
    base = {pid: max(0.0, R.lowest(T0, {pid: soft[pid]})[0]) + tol for pid in order}
    thighs = [p["id"] for p in rig["parts"] if (p["std"] or "").startswith("leg_upper")]

    def lean(pid: str, fr: Dict[str, Any]) -> float:
        """How far the thighs turned from a skirt."""
        T = fr["T"]
        return _wrap180(sum(_wrap180(T[q][1] - T0[q][1]) for q in thighs) / len(thighs) - (T[pid][1] - T0[pid][1]))

    for pid in order:
        p, word = by_id[pid], R._part_word(by_id[pid])
        gathers = word in ("skirt", "gown", "hem") and bool(thighs)
        room = 0.03 * (y1 - y0) if p["std"] == "prop" else 0.0

        def under(fr: Dict[str, Any], turn: float, qx: float = 1.0, qy: float = 1.0) -> float:
            s, a, _tx, _ty = fr["T"][pid]
            jx, jy = p["joint"]
            top = R.apply(fr["T"][pid], jx, jy)[1]
            props = fr["pose"].get(pid) or {}
            r = math.radians(a + turn)
            sn = s * math.sin(r) * qx * float(props.get("scale_x", 1.0))
            cs = s * math.cos(r) * qy * float(props.get("scale_y", 1.0))
            return top + max((x - jx) * sn + (y - jy) * cs for x, y in soft[pid]) - max(base[pid], top + tol)

        def clear(fr: Dict[str, Any], side: int, most: float) -> float:
            """Least turn that way that clears the ground, or comes as near to it as any (a thick part)."""
            step = 5.0
            seen = [under(fr, side * k * step) for k in range(int(most / step) + 1)]
            least = max(0.0, min(seen) + 3 * tol)
            hit = next(k for k, u in enumerate(seen) if u <= least)
            lo, hi = max(0, hit - 1) * step, hit * step
            for _ in range(5):
                mid = (lo + hi) / 2
                lo, hi = (lo, mid) if under(fr, side * mid) <= least else (mid, hi)
            return hi
        low = [i for i, fr in enumerate(frames) if fr.get("air", 0.0) < 0.5 and under(fr, 0.0) > room]
        if not low:
            continue
        goals = [0.0] * len(frames)
        if gathers:
            for i in low:
                way = lean(pid, frames[i])
                side = 1 if way > 0 else -1
                goals[i] = side * clear(frames[i], side, min(100.0, abs(way)))
        else:
            back = 0.0
            if p["parent"] not in soft:
                back = (_C.CUTOUT_DRAPE_BACK_DEG if word in ("cape", "cloak", "veil", "train") else
                        _C.CUTOUT_DRAPE_TAIL_BACK_DEG if word in ("tail", "tails") else 0.0)
            for span in _stretches(low, times, _C.CUTOUT_DRAPE_JOIN_SECONDS):
                lean_by = [abs(_wrap180(frames[i]["T"][p["parent"]][1])) for i in span]
                behind = [d < back for d in lean_by]
                level = [d < _C.CUTOUT_DRAPE_BACK_DEG for d in lean_by]
                for i, goal in zip(span, _swing(frames, times, span, soft[pid], p["joint"], pid, max(base[pid], 0.0),
                                                tol, behind, level)):
                    keep = math.copysign(max(0.0, abs(goal) - 10.0), goal)
                    if goal and under(frames[i], keep) > max(0.0, under(frames[i], goal)):
                        for _ in range(5):  # between the steps of the grid: just touching
                            mid = (keep + goal) / 2
                            if under(frames[i], mid) <= max(0.0, under(frames[i], goal)):
                                goal = mid
                            else:
                                keep = mid
                    goals[i] = goal
        for i, fr in enumerate(frames):
            near = [j for j in range(max(0, i - 12), min(len(times), i + 13))
                    if abs(times[j] - times[i]) <= _C.CUTOUT_DRAPE_EASE_SECONDS + 1e-9]
            goal, qx, qy = sum(goals[j] for j in near) / len(near), 1.0, 1.0
            if not gathers and under(fr, goal) > max(3 * tol, under(fr, goals[i])):
                goal = goals[i]  # eased into the ground
            if gathers and under(fr, goal) > 0:
                level = abs(math.sin(math.radians(fr["T"][pid][1] + goal))) > 0.7
                while min(qx, qy) > _C.CUTOUT_DRAPE_MIN_SQUASH and under(fr, goal, qx, qy) > 0:
                    qx, qy = (qx - 0.05, qy) if level else (qx, qy - 0.05)
            if abs(goal) < 0.01 and qx == qy == 1.0:
                continue
            dst = fr["pose"].setdefault(pid, {})
            dst["rotate"] = dst.get("rotate", 0.0) + goal
            if qx < 1.0:
                dst["scale_x"] = float(dst.get("scale_x", 1.0)) * qx
            if qy < 1.0:
                dst["scale_y"] = float(dst.get("scale_y", 1.0)) * qy
            fr["T"] = R.pose_transforms(rig, {**fr["pose"], "__root__": fr["root"]})


def _ik_bend(rig: Dict[str, Any], lower: str, face: int, u, k, j) -> int:
    """Ik.two_bone side (stage, y down) for the joint at ``lower``: its natural side (rigs.joint_limits; mirrored
    when facing left), else the side it bends to now. Was the opposite of the current side, so a planted /
    grounded knee or elbow flipped backwards (and picked at random when straight)."""
    nat = R.natural_bend(rig, lower)
    if nat:
        return nat if face > 0 else -nat
    cross = (k[0] - u[0]) * (j[1] - u[1]) - (k[1] - u[1]) * (j[0] - u[0])
    return 1 if cross > 0 else -1


def _wrap180(d: float) -> float:
    return ((d + 180.0) % 360.0) - 180.0


# ── sampling ──────────────────────────────────────────────────────────────

def _eval(seg: Seg, ch: Char, t: float) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, float]]:
    lags = None
    if getattr(seg, "state", False):
        return M.sample(seg.bound, seg.phase(t), max(0.0, t - seg.t0), seg.env, None)
    if any(p["lag"] for p in ch.rig["parts"]):
        per_phase = seg.rate if seg.clip["kind"] == "cycle" and not seg.moves else 1.0 / max(0.05, seg.clip["length"])
        lags = {p["id"]: p["lag"] * per_phase for p in ch.rig["parts"] if p["lag"]}
    pose, root = M.sample(seg.bound, seg.phase(t), max(0.0, t - seg.t0), seg.env, lags)
    if (ch.rig["kind"] != "biped" and seg.clip.get("builtin") and seg.moves and seg.clip["kind"] == "cycle"
            and any(str(k).startswith("hand_") for k in seg.clip.get("contacts") or {})):
        for pid in _raised_arms(ch.rig):
            pose.pop(pid, None)
    for p in ch.rig["parts"]:
        sw = p.get("swing")
        if sw is not None and sw != 1 and "rotate" in pose.get(p["id"], {}):
            pose[p["id"]] = {**pose[p["id"]], "rotate": pose[p["id"]]["rotate"] * sw}
    _calm(ch, seg, pose, root)
    placed = _limb_targets(ch.rig, pose, root)
    if placed:
        seg.placed = placed
    if not seg.additive:
        R.limit_pose(ch.rig, pose)  # before a blend: two poses in range never meet round the back
    return pose, root


def _raised_arms(rig: Dict[str, Any]) -> List[str]:
    """The arm chains (upper, lower, hand) of a four-legged body whose hand it does not stand on at rest (a
    lobster's / crab's raised claws): a library gait neither swings nor plants them."""
    got = rig.get("_raised_arms")
    if got is None:
        grounds = {e[0] for e in ground_ends(rig)}
        by_std = {p["std"]: p["id"] for p in rig["parts"] if p["std"]}
        got = []
        for s in ("_l", "_r"):
            ids = [by_std.get(n + s) for n in ("arm_upper", "arm_lower", "hand")]
            if all(ids) and ids[2] not in grounds:
                got += ids
        rig["_raised_arms"] = got
    return got


def face_point(rig: Dict[str, Any], name: str) -> Optional[Tuple[str, Tuple[float, float]]]:
    """(head part, point in its drawing coordinates) of ``brow`` (over the front eye) or ``ear`` (its drawn ear, else
    on the side of the head level with the eyes), the same spot on every drawn style; None: no such point here."""
    if name not in _C.CUTOUT_FACE_POINTS:
        return None
    got = rig.setdefault("_face_points", {})
    if name not in got:
        std = {p["std"]: p for p in rig["parts"] if p.get("std")}
        head, eye = std.get("head"), std.get("eye_r") or std.get("eye_l")
        part = std.get("ear_r") if name == "ear" else None
        T0 = R.pose_transforms(rig, {})

        def box(p):
            pts = [R.apply(T0[p["id"]], *q) for pp, _c in R._all_points(p["drawing"]) for q in pp] if p else []
            return (min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts)) \
                if pts else None
        hb, eb, own = box(head), box(eye), box(part)
        at = None
        if own:
            at = (own[0] + own[2]) / 2, (own[1] + own[3]) / 2
        elif hb and eb and name == "ear":
            at = hb[0] + _C.CUTOUT_FACE_EAR_BACK * (hb[2] - hb[0]), (eb[1] + eb[3]) / 2 + (eb[3] - eb[1])
        elif hb and eb:
            at = eb[2], eb[1] - _C.CUTOUT_FACE_BROW_UP * (hb[3] - hb[1])
        got[name] = None
        if at and head:
            sc, a, tx, ty = T0[head["id"]]
            got[name] = head["id"], R._rot(-a, (at[0] - tx) / sc, (at[1] - ty) / sc)
    return got[name]


def _limb_targets(rig: Dict[str, Any], pose: Dict[str, Dict[str, Any]], root: Dict[str, float]) -> List[str]:
    """A clip's ``to`` / ``ahead`` / ``up`` on a hand / foot = where it goes: ``to`` one of the body's own parts
    (its drawn centre; an eye, the mouth, the chest), else its shoulder / hip, plus ``ahead`` / ``up``
    shares of the body's height (the aim beat's {"ahead", "up"}): the two bones above bend to put it there
    (natural side), so a hand to the face lands at the face on long arms and short (was arm angles: an
    orangutan's forearm overshot its face). Out of reach: as near as the limb gets. The props are consumed
    here. Returns the bones it set."""
    from src.gallery.visuals import ik
    want = {pid: props for pid, props in pose.items() if any(k in props for k in M.TARGET_PROPS)}
    placed: List[str] = []
    if not want:
        return placed
    by_id = {p["id"]: p for p in rig["parts"]}
    lims = R.joint_limits(rig)
    _x0, y0, _x1, y1 = R.bounds(rig)
    h = max(1.0, y1 - y0)
    for pid, props in want.items():
        ahead, up, to = props.pop("ahead", 0.0), props.pop("up", 0.0), props.pop("to", "")
        w = max(0.0, min(1.0, props.pop("reach", 1.0)))
        pe = by_id.get(pid)
        lower = pe["parent"] if pe else None
        upper = by_id[lower]["parent"] if lower else None
        if not upper:
            continue
        pu, pl = by_id[upper], by_id[lower]
        T = R.pose_transforms(rig, {**pose, "__root__": root})
        par = T[pu["parent"]] if pu["parent"] else R.IDENT
        ux, uy = R.apply(T[upper], *pu["joint"])
        kx, ky = R.apply(T[upper], *pl["joint"])
        jx, jy = R.apply(T[lower], *pe["joint"])
        l1, l2 = math.dist(pu["joint"], pl["joint"]), math.dist(pl["joint"], pe["joint"])
        if l1 < 1e-6 or l2 < 1e-6:
            continue
        bx, by = ux, uy
        spot = face_point(rig, to) if to else None
        ref = R.resolve_joint(R.joint_index(rig), to, None) if to and spot is None else []
        hand = (0.0, 0.0)
        if spot is not None:  # the hand itself arrives: its tip at the brow, its palm at the ear; offsets x the arm
            from src.gallery.visuals import aim as _AIM
            from src.gallery.visuals import attach as AT
            bx, by = R.apply(T[spot[0]], *spot[1])
            away = pe["joint"][0] - pl["joint"][0], pe["joint"][1] - pl["joint"][1]
            end = AT.grip_point(rig, pe) if to == "ear" else _AIM._tip(rig, pe, away)
            hand = end[0] - pe["joint"][0], end[1] - pe["joint"][1]
            h_ = l1 + l2
        else:
            h_ = h
        if ref and ref[0] in T:
            pts = [R.apply(T[ref[0]], *q) for pp, _c in R._all_points(by_id[ref[0]]["drawing"]) for q in pp]
            if pts:
                bx = (min(q[0] for q in pts) + max(q[0] for q in pts)) / 2
                by = (min(q[1] for q in pts) + max(q[1] for q in pts)) / 2
            else:
                bx, by = R.apply(T[ref[0]], *by_id[ref[0]]["joint"])
        aim_at = (bx + ahead * h_, by - up * h_)
        rest2 = math.degrees(math.atan2(pe["joint"][1] - pl["joint"][1], pe["joint"][0] - pl["joint"][0]))
        bend = _ik_bend(rig, lower, 1, (ux, uy), (kx, ky), (jx, jy))
        off, lift = hand, (0.0, 0.0)
        for _ in range(4 if spot is not None else 1):
            goal = (aim_at[0] - off[0], aim_at[1] - off[1])
            far = math.dist((ux, uy), goal)
            lift = (0.0, 0.0)
            if far > (l1 + l2) * 0.999:
                f = (l1 + l2) * 0.999 / far
                near = (ux + (goal[0] - ux) * f, uy + (goal[1] - uy) * f)
                if spot is not None:  # a short arm: the shoulder comes up the rest of the way
                    short = math.dist(near, goal)
                    g = min(1.0, _C.CUTOUT_FACE_SHRUG_MAX * h / max(1e-6, short))
                    lift = (goal[0] - near[0]) * g, (goal[1] - near[1]) * g
                goal = near
            a1, a2 = ik.two_bone((ux, uy), goal, l1, l2, bend)
            off = R._rot(a1 + a2 - rest2 + pe["rest"] + float(props.get("rotate") or 0.0), *hand)
        rest1 = math.degrees(math.atan2(pl["joint"][1] - pu["joint"][1], pl["joint"][0] - pu["joint"][0]))
        a_par = par[1] if pu["parent"] else 0.0
        r1 = R.near_limits(rig, upper, a1 - rest1 - a_par - pu["rest"])
        r2 = R.near_limits(rig, lower, a1 + a2 - rest2 - (a_par + pu["rest"] + r1) - pl["rest"])
        for pid_, r_ in ((upper, r1), (lower, r2)):
            was = pose.setdefault(pid_, {}).get("rotate", 0.0)
            pose[pid_]["rotate"] = was + w * (r_ - was if pid_ in lims else _wrap180(r_ - was))
        if any(lift):
            dx, dy = R._rot(-a_par, *lift)
            up_ = pose.setdefault(upper, {})
            up_["x"], up_["y"] = up_.get("x", 0.0) + w * dx / rig["unit"], up_.get("y", 0.0) + w * dy / rig["unit"]
        if w > 0:
            placed += [upper, lower]
        if not props:
            pose.pop(pid, None)
    return placed


def _mix(a: Dict[str, Dict[str, Any]], b: Dict[str, Dict[str, Any]], w: float,
         forward: Any = (), limited: Any = ()) -> Dict[str, Dict[str, Any]]:
    """Blend two poses; ``forward`` = part ids that turn only clockwise, ``limited`` = those with joint limits (straight
    through their range); other joints take the shortest arc."""
    if w >= 1:
        return b
    if w <= 0:
        return a
    out: Dict[str, Dict[str, Any]] = {}
    for pid in set(a) | set(b):
        pa, pb = a.get(pid, {}), b.get(pid, {})
        props = {}
        flip = None
        for k in ("scale_y", "scale_x"):
            va, vb = pa.get(k, 1.0), pb.get(k, 1.0)
            if va * vb < 0:
                flip = va / (va - vb)
        for prop in set(pa) | set(pb):
            if prop in M.STEP_PROPS:
                if flip is not None:
                    v = pb.get(prop, pa.get(prop)) if w >= flip else pa.get(prop)
                    if v is not None:
                        props[prop] = v
                    continue
                props[prop] = pb.get(prop, pa.get(prop)) if w >= 0.5 else pa.get(prop, pb.get(prop))
                continue
            dflt = 1.0 if prop in M.SCALE_PROPS else 0.0
            va, vb = pa.get(prop, dflt), pb.get(prop, dflt)
            d = _wrap180(vb - va) if prop == "rotate" and pid not in limited else vb - va
            if prop == "rotate" and pid in forward:
                d = (vb - va) % 360.0
            props[prop] = va + d * w
        out[pid] = props
    return out


def _forward_parts(rig: Dict[str, Any]) -> frozenset:
    return frozenset(p["id"] for p in rig.get("parts") or []
                     if p["id"] in _C.ASSET_CLOCK_HANDS or (p.get("std") or "") in _C.ASSET_CLOCK_HANDS)


def _mix_root(a: Dict[str, float], b: Dict[str, float], w: float) -> Dict[str, float]:
    out = {}
    for k in set(a) | set(b):
        va, vb = a.get(k, 0.0), b.get(k, 0.0)
        out[k] = va + (_wrap180(vb - va) if k == "rotate" else vb - va) * w
    return out


def _calm(ch: Char, seg: Seg, pose: Dict[str, Dict[str, Any]], root: Dict[str, float]) -> None:
    """A clip never turns a part that stays still (nor what that part hangs on); a wide thing rocks less, so its
    ends stay by the ground."""
    calm = ch.__dict__.get("calm_parts")
    if calm is None:
        calm = ch.calm_parts = R.still_parts(ch.rig)[1]
    for pid in calm:
        if pid in pose:
            pose[pid] = {k: x for k, x in pose[pid].items() if k not in ("rotate", "y")}
    if root.get("rotate") and seg.clip.get("builtin") and seg.clip.get("name") in _C.CUTOUT_STANDING_CLIPS:
        x0, y0, x1, y1 = R.rest_bounds(ch.rig)
        lift = (x1 - x0) / 2 * math.sin(math.radians(5.0))
        root["rotate"] *= min(1.0, _C.CUTOUT_ROCK_LIFT * (y1 - y0) / max(1e-6, lift))


def _is_body(ch: Char) -> bool:
    return ch.rig.get("kind") not in ("object", "vehicle", "plant")


def _steps(ch: Char, seg: Seg) -> Dict[str, Dict[str, float]]:
    """{part: {late, early, arc, fade}} of a named state's beat: how its own parts come in, and how the parts of the
    state it leaves go (what came late leaves first)."""
    got = getattr(seg, "steps", None)
    if got is None:
        was = max((s for s in ch.segs if getattr(s, "state", False) and s.t0 < seg.t0), key=lambda s: s.t0, default=None)
        name = was.clip.get("name") if was is not None else ch.rig.get("_state") or next(iter(ch.rig.get("states") or {}), "")
        got = {pid: {("early" if k == "delay" else k): x for k, x in how.items()}
               for pid, how in ((seg.clip.get("steps_back") or {}).get(name) or {}).items()}
        for pid, how in (seg.clip.get("steps") or {}).items():
            got[pid] = {("late" if k == "delay" else k): x for k, x in how.items()}
        seg.steps = got
    return got


def _mix_state(a: Dict[str, Dict[str, Any]], b: Dict[str, Dict[str, Any]], w: float, seg: Seg, ch: Char
               ) -> Dict[str, Dict[str, Any]]:
    """``_mix`` into a named state, each part at its own time: late or early, over an arc, fading in or out."""
    out = _mix(a, b, w, _forward_parts(ch.rig), R.joint_limits(ch.rig))
    if not 0 < w < 1:
        return out
    out = dict(out)
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    for pid, how in _steps(ch, seg).items():
        pa, pb = a.get(pid, {}), b.get(pid, {})
        if "swap" in pb and "swap" not in pa:
            pa = {**pa, "swap": ""}
        late, early = how.get("late", 0.0), how.get("early", 0.0)
        u = max(0.0, (w - late) / (1.0 - late)) if late else min(1.0, w / (1.0 - early))
        got = dict(_mix({pid: pa}, {pid: pb}, u, _forward_parts(ch.rig), R.joint_limits(ch.rig)).get(pid, {}))
        if how.get("arc") and any(abs(pa.get(k, 0.0) - pb.get(k, 0.0)) > 1e-6 for k in ("x", "y")):
            got["y"] = got.get("y", 0.0) - how["arc"] * 4.0 * u * (1.0 - u)
        if how.get("fade") and pid in by_id and (pa.get("swap") or "") != (pb.get("swap") or ""):
            shown = [bool(_swap_drawing(by_id[pid], q.get("swap")).get("shapes")) for q in (pa, pb)]
            if shown[0] != shown[1]:
                got["swap"] = (pb if shown[1] else pa).get("swap") or "plain"
                got["_fade"] = u if shown[1] else 1.0 - u
        out[pid] = got
    return out


def _swap_drawing(p: Dict[str, Any], swap: Any) -> Dict[str, Any]:
    return (p["swaps"].get(swap) if swap else None) or p["drawing"]


def _held_state(ch: Char, seg: Optional[Seg], t: float) -> Dict[str, Dict[str, Any]]:
    """The pose of the named states in force under ``seg`` at ``t``: the last one its timeline passed before
    ``seg``, then the ones played over it since."""
    states = ch.__dict__.get("state_segs")
    if states is None or states[0] != len(ch.segs):
        states = ch.state_segs = (len(ch.segs), sorted((s for s in ch.segs if getattr(s, "state", False)),
                                                       key=lambda s: s.t0))
    pose: Dict[str, Dict[str, Any]] = {}
    for s in states[1]:
        if s.t0 > t + 1e-9 or s is seg or (not s.additive and seg is not None and s.t0 > seg.t0):
            continue
        if seg is not None and getattr(seg, "state", False) and s.t0 <= seg.t0:
            continue
        w = _smooth((t - s.t0) / s.blend) if s.blend > 0 else 1.0
        pose = _mix_state(pose, _eval(s, ch, t)[0], w, s, ch)
    return pose


def _over_state(ch: Char, held: Dict[str, Dict[str, Any]], pose: Dict[str, Dict[str, Any]]
                ) -> Dict[str, Dict[str, Any]]:
    """A clip's pose on top of the state in force. A thing's clip moves it from where the state holds it; a body's
    own motion takes over the parts it moves, and a posture ends once a clip moves its legs."""
    if not held:
        return pose
    body = _is_body(ch)
    if body:
        std = {p["id"]: p.get("std") or "" for p in ch.rig["parts"]}
        if any(std.get(pid, "").startswith("leg_") and "rotate" in props for pid, props in pose.items()):
            held = {pid: {k: x for k, x in props.items() if k in M.STEP_PROPS}
                    if std.get(pid, "").startswith(_C.CUTOUT_POSTURE_STDS) else props for pid, props in held.items()}
    out = {pid: dict(props) for pid, props in held.items() if props}
    for pid, props in pose.items():
        dst = out.setdefault(pid, {})
        for prop, x in props.items():
            if body or prop in M.STEP_PROPS or prop not in dst:
                dst[prop] = x
            elif prop in M.SCALE_PROPS or prop == "_fade":
                dst[prop] *= x
            else:
                dst[prop] += x
    return out


def _main_pose(ch: Char, seg: Seg, t: float) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, float]]:
    pose, root = _eval(seg, ch, t)
    held = _held_state(ch, seg, t)
    if getattr(seg, "state", False):
        return (_over_state(ch, pose, held) if held and _is_body(ch) else {**pose, **held}), root
    return _over_state(ch, held, pose), root


def _pose_at(ch: Char, t: float):
    """(pose, root, facing, (x, y)) at time t."""
    main = [s for s in ch.segs if not s.additive and s.t0 <= t + 1e-9]
    if not main:
        main = [s for s in ch.segs if not s.additive][:1]
    cur = main[-1]
    pose, root = _main_pose(ch, cur, t)
    w = _smooth((t - cur.t0) / cur.blend) if cur.blend > 0 else 1.0
    target = pose
    if w < 1 and len(main) > 1:
        pp, pr = _main_pose(ch, main[-2], t)
        pose, root = _mix_state(pp, pose, w, cur, ch), _mix_root(pr, root, w)
    elif w < 1 and getattr(cur, "from_rest", False) and t >= cur.t0:
        own = _steps(ch, cur)
        pose = {pid: {k: x for k, x in props.items() if k not in M.STEP_PROPS or w >= 0.5 or pid in own}
                for pid, props in _mix_state({}, pose, w, cur, ch).items()}
        root = _mix_root({}, root, w)
    held = set(getattr(cur, "placed", ()) or ())
    for s in ch.segs:
        if not s.additive or getattr(s, "state", False) or not (s.t0 <= t <= s.t1 + 1e-9):
            continue
        ap, ar = _eval(s, ch, t)
        for pid, props in ap.items():
            if pid in held:
                props = {k: x for k, x in props.items() if k != "rotate"}
            dst = pose.setdefault(pid, {})
            for prop, val in props.items():
                if prop in M.STEP_PROPS:
                    dst[prop] = val
                elif prop in M.SCALE_PROPS:
                    dst[prop] = dst.get(prop, 1.0) * val
                else:
                    dst[prop] = dst.get(prop, 0.0) + val
        for k, val in ar.items():
            root[k] = root.get(k, 0.0) + val
    if ch.emits:
        from src.gallery.visuals import prop_motion as PM
        PM.emit_swaps(ch.rig, pose, target if w < 1 else None)
        PM.emit_pose(ch.rig, pose, t)
    x, y = ch.pos_at(t)
    return pose, root, ch.facing_at(t), (x, y)


def _springs(ch: Char, frames: List[Dict[str, Any]], dt: float) -> None:
    """Spring secondary motion on chains (tails, ears, stems, hair): lag behind moves, overshoot stops."""
    rig = ch.rig
    chains = [p for p in rig["parts"] if re.match(r"^(tail_\d|ear_[lr]|hair|stem_\d)$", p["std"] or "")]
    if not chains or len(frames) < 3:
        return
    gain = ch.params.get("overlap", 1.0)
    by_id = {p["id"]: p for p in rig["parts"]}
    tail = M.tail_chain(rig, ch.mapping or None)
    bx, base = 0.0, []
    for i, fr in enumerate(frames):
        if i:
            bx += fr["face"] * (fr["xy"][0] - frames[i - 1]["xy"][0])
        base.append(bx)

    def body_pt(i, fr, px, py):
        return base[i] + ch.k * px, fr["xy"][1] + ch.k * py
    # A frame's transforms are redrawn only before a chain below a changed part reads them (ears never wait on
    # the tail), and once at the end (was: the whole rig per chain per frame)
    def above(pid):
        out = []
        while pid:
            out.append(pid)
            pid = by_id[pid]["parent"] if pid in by_id else None
        return set(out)
    tail_ids = {pid for pid, _up in tail[0]}
    dirty: List[set] = [set() for _ in frames]
    k_lag = 1.0 - math.exp(-dt / max(1e-6, _C.CUTOUT_EAR_LAG_SECONDS)) if dt > 0 else 1.0
    for p in chains:
        if not (p["std"] or "").startswith("ear_") or not p["parent"]:
            continue
        lagged = None
        for i, fr in enumerate(frames):
            a = fr["T"][p["parent"]][1]
            lagged = a if lagged is None else lagged + _wrap180(a - lagged) * k_lag
            d = _C.CUTOUT_EAR_LAG_GAIN * gain * _wrap180(lagged - a)
            if abs(d) > 1e-3:
                fr["pose"].setdefault(p["id"], {})
                fr["pose"][p["id"]]["rotate"] = fr["pose"][p["id"]].get("rotate", 0.0) + d
                dirty[i].add(p["id"])
    for p in chains:
        positions, dirs = [], []
        reads = above(p["id"])
        for i, fr in enumerate(frames):
            if dirty[i] & reads:
                fr["T"] = R.pose_transforms(rig, {**fr["pose"], "__root__": fr["root"]})
                dirty[i] = set()
            T = fr["T"]
            par = T[p["parent"]] if p["parent"] else R.IDENT
            jx, jy = body_pt(i, fr, *R.apply(par, *p["joint"]))
            tx, ty = body_pt(i, fr, *R.apply(T[p["id"]], *_tip(p, by_id)))
            L = math.hypot(tx - jx, ty - jy) or 1.0
            positions.append((jx, jy))
            dirs.append(((tx - jx) / L, (ty - jy) / L))
        length = (p.get("length") or 10.0) * ch.k
        stiff = 140.0 if p["std"].startswith("ear") else 70.0 if p["std"].startswith("tail") else 45.0
        defl = M.spring_chain([], positions, dirs, length, dt, stiffness=stiff, damping=0.3,
                              gain=0.6 * gain, limit=20.0 if p["std"].startswith("tail") else 18.0)
        for i, (fr, d) in enumerate(zip(frames, defl)):
            if abs(d) < 1e-3:
                continue
            fr["pose"].setdefault(p["id"], {})
            fr["pose"][p["id"]]["rotate"] = fr["pose"][p["id"]].get("rotate", 0.0) + d
            dirty[i].add(p["id"])
            if tail[0]:
                M.cap_tail(tail, fr["pose"])
                dirty[i] |= tail_ids
    for i, fr in enumerate(frames):
        if dirty[i]:
            fr["T"] = R.pose_transforms(rig, {**fr["pose"], "__root__": fr["root"]})


def _tip(p: Dict[str, Any], by_id) -> Tuple[float, float]:
    kids = [q for q in by_id.values() if q["parent"] == p["id"]]
    if kids:
        return kids[0]["joint"]
    pts = [pt for pts, _c in R._all_points(p["drawing"]) for pt in pts]
    jx, jy = p["joint"]
    return max(pts, key=lambda q: math.hypot(q[0] - jx, q[1] - jy)) if pts else (jx, jy - 10)


def _reduce(keys: List[List[float]], tol: float) -> List[List[float]]:
    """Drop keys a straight line through their neighbours already gives."""
    if len(keys) <= 2:
        return keys
    out = [keys[0]]
    for i in range(1, len(keys) - 1):
        a, b, c = out[-1], keys[i], keys[i + 1]
        span = c[0] - a[0]
        guess = a[1] + (c[1] - a[1]) * ((b[0] - a[0]) / span if span else 0)
        if abs(guess - b[1]) > tol:
            out.append(b)
    out.append(keys[-1])
    if len(out) == 2 and abs(out[0][1] - out[1][1]) <= tol:
        return out[:1]
    return out


def _shadow_floor(rig: Dict[str, Any], x0: float, y0: float, x1: float, y1: float) -> float:
    """The smallest ground-shadow half-width of an asset (rig px): past its footprint (what touches the ground: a
    mug's foot, a person's shoes) by ASSET_SHADOW_FOOT_SHARE, and at least a share of its height for tall
    narrow things, capped by its drawn width (the ellipse was 0.72 x the drawn width: hidden under a
    straight-walled mug or a person's outline)."""
    h, w = y1 - y0, x1 - x0
    low = [x for p in rig["parts"] if not R._halo(p) for pp, _c in R._all_points(p["drawing"]) for x, y in pp
           if y >= y1 - _C.ASSET_SHADOW_FOOT_BAND * h]
    foot = (max(low) - min(low)) if low else 0.0
    return max(foot * _C.ASSET_SHADOW_FOOT_SHARE,
               min(h * _C.ASSET_SHADOW_MIN_HEIGHT_SHARE, w * _C.ASSET_SHADOW_MAX_WIDTH_SHARE))


def _emit(ch: Char, frames: List[Dict[str, Any]], times: List[float], images: Dict[str, Any],
          image_key) -> List[Dict[str, Any]]:
    """Scene elements of one character: one group per part variant (facing, drawing, z), shadow first."""
    rig = ch.rig
    out: List[Dict[str, Any]] = []
    order = {p["id"]: i for i, p in enumerate(rig["parts"])}
    place = R.still_parts(rig)[0]
    variants: Dict[Tuple[str, int, str, float], List[int]] = {}
    view = rig.get("_view") or ""
    for fi, fr in enumerate(frames):
        for p in rig["parts"]:
            props = fr["pose"].get(p["id"], {})
            swap = props.get("swap") or ""
            if swap == "plain" and view:
                b = p.get("baked") or {}  # there (variant / view drawing), never the drawn view's main drawing
                if b.get("variant") or b.get("view_swap"):
                    from src.gallery.visuals.assets import view_drawing
                    swap = view_drawing(p, b.get("variant") or b["view_swap"], view, b.get("view_swap") or "")
            if swap and view and not swap.endswith("_" + view):
                if f"{swap}_{view}" in p["swaps"]:
                    swap = f"{swap}_{view}"
                elif p["std"] in ("eye_l", "eye_r") and (p.get("baked") or {}).get("view_swap"):
                    swap = ""
            if swap and swap not in p["swaps"]:
                fb = _C.MOTION_SWAP_FALLBACK.get(swap, "")
                swap = (f"{fb}_{view}" if view and f"{fb}_{view}" in p["swaps"] else fb) if fb else ""
                swap = swap if swap in p["swaps"] else ""
            z = props.get("z", p["z"])
            variants.setdefault((p["id"], fr["face"], swap, float(z)), []).append(fi)
    if ch.shadow:
        x0, y0b, x1, y1b = R.bounds(rig)
        sx, sy, ss, so = [], [], [], []
        tall = max(40.0, (y1b - y0b) * ch.k)
        bear = R.ground_parts(rig)[0] if R.on_ground(rig) else {}
        floor = min(0.0, R.lowest(R.pose_transforms(rig, {}), bear)[0]) if bear else 0.0
        prints = _footprints(ch, frames, times)
        for fi, (t, fr) in enumerate(zip(times, frames)):
            gx, gy = fr["xy"]
            lift = max(0.0, -fr["root"].get("y", 0.0) * rig["unit"] * ch.k)
            if bear:  # a pose or state that holds the body up without moving its root
                lift = max(lift, (floor - R.lowest(fr["T"], R.as_drawn(rig, fr["pose"], bear))[0]) * ch.k - 0.1 * tall)
            sc = max(0.35, 1.0 - 0.55 * lift / tall)
            if prints:
                gx += fr["face"] * ch.k * prints[fi][0]
                sc *= prints[fi][1]
            sx.append([t, round(gx, 2)])
            sy.append([t, round(gy, 2)])
            ss.append([t, round(sc, 3)])
            ride = (fr.get("att") or (0, 0, 0, 1, 0))[4]
            so.append([t, round(max(0.3, 1.0 - 0.7 * lift / tall) * (1.0 - ride), 3)])
        rx = (x1 - x0) * ch.k * 0.36
        if rig.get("asset"):
            rx = max(rx, _shadow_floor(rig, x0, y0b, x1, y1b) * ch.k)
        from src.gallery.visuals import prop_motion as PM
        rx *= ch.shadow_spec.get("size") or 1.0
        out.append({"type": "group", "x": sx[0][1], "y": sy[0][1],
                    "animate": _anim({"x": _reduce(sx, 0.3), "y": _reduce(sy, 0.3)}), "children": [
                        {"type": "group", "origin": [0, 0], "x": 0, "y": 0, "scale": ss[0][1], "opacity": so[0][1],
                         "animate": _anim({"scale": _reduce(ss, 0.01), "opacity": _reduce(so, 0.02)}),
                         "children": PM.ellipse_shapes(rx, ch.shadow_spec)}]})
    from src.gallery.visuals import rig_render as RR
    merged = RR.silhouette_groups(rig)
    under: Dict[str, List[Dict[str, Any]]] = {}
    owner: List[Optional[str]] = [None] * len(out)
    lined: List[Tuple[Dict[str, Any], str, set, List[Dict[str, Any]], float]] = []
    edged = RR.edge_frames(rig, frames, merged)
    for key in sorted(variants, key=lambda k: (k[3], order[k[0]], k[1])):
        pid, face, swap, z = key
        p = rig["parts"][order[pid]]
        drawing = p["swaps"][swap] if swap else p["drawing"]
        if not swap and pid in merged and merged.get(pid) == merged.get(p.get("parent")) and any(
                abs(float((fr["pose"].get(pid) or {}).get("rotate") or 0.0)) > _C.RIG_ROOT_BEND for fr in frames):
            drawing = RR.round_root(rig, p, drawing)
        kids = R.drawing_elements(rig, drawing, mirror=face < 0, colours=ch.colours, image_key=image_key,
                                  scale=ch.k)
        if _DARK_GROUND.get() and (pid == "glow" or pid.startswith("glow_")):
            kids = RR.glow_on_dark(kids)
        line_kids = RR.split_outline(kids, rig) if pid in merged else []
        if not kids:
            continue
        xs, ys, rs, ss, ops = [], [], [], [], []
        qx, qy = [], []
        shown = set(variants[key])
        jd = (p["joint"][0] * face, p["joint"][1])
        a_prev = None
        stays = pid in place and not ch.attach_events
        for fi, (t, fr) in enumerate(zip(times, frames)):
            props = fr["pose"].get(pid) or {}
            qx.append([t, round(float(props.get("scale_x", 1.0)), 4)])
            qy.append([t, round(float(props.get("scale_y", 1.0)), 4)])
            s, a, tx, ty = _part_stage(ch, fr, pid)
            if a_prev is not None:
                a = a_prev + _wrap180(a - a_prev)
            a_prev = a
            if stays:
                tx, ty = tx + frames[0]["xy"][0] - fr["xy"][0], ty + frames[0]["xy"][1] - fr["xy"][1]
            jx, jy = R._rot(a, jd[0] * s, jd[1] * s)
            xs.append([t, round(tx + jx, 2)])
            ys.append([t, round(ty + jy, 2)])
            rs.append([t, round(a, 2)])
            ss.append([t, round(s, 4)])
            ops.append([t, (1.0 if fi in shown else 0.0) * float(props.get("_fade", 1.0))])
        if len(shown) < len(frames):
            for fi in range(len(frames)):
                if fi in shown:
                    continue
                src = fi - 1 if fi - 1 in shown else fi + 1 if fi + 1 in shown else None
                if src is not None:
                    for arr in (xs, ys, rs, ss, qx, qy):
                        arr[fi] = [arr[fi][0], arr[src][1]]
        if any(abs(k[1] - 1.0) > 1e-3 for k in qx + qy):
            _unscaled_strokes(kids + line_kids, qx, qy)
            kq = {"type": "group", "origin": [round(p["joint"][0] * face, 2), round(p["joint"][1], 2)],
                  "scale_x": qx[0][1], "scale_y": qy[0][1], "children": kids}
            qa = _anim({"scale_x": _reduce(qx, 0.002), "scale_y": _reduce(qy, 0.002)})
            if qa:
                kq["animate"] = qa
            kids = [kq]
        anim = {"x": _reduce(xs, 0.15), "y": _reduce(ys, 0.15), "rotate": _reduce(rs, 0.08),
                "scale": _reduce(ss, 0.0004)}
        el: Dict[str, Any] = {"type": "group", "id": f"{ch.id}-{pid}" + (f"-{swap}" if swap else "")
                              + ("-m" if face < 0 else "") + (f"-z{int(z)}" if z != p["z"] else ""),
                              "origin": "xy", "x": xs[0][1], "y": ys[0][1], "rotate": rs[0][1], "scale": ss[0][1],
                              "children": [{"type": "group", "x": round(-jd[0], 3), "y": round(-jd[1], 3),
                                            "children": kids}]}
        if any(0.0 < k[1] < 1.0 for k in ops):
            anim["opacity"] = _reduce([[k[0], round(k[1], 3)] for k in ops], 0.02)
            el["opacity"] = round(ops[0][1], 3)
        elif len(shown) < len(frames):
            opk = [ops[0]] + [[round((ops[i - 1][0] + ops[i][0]) / 2, 4), ops[i][1]] for i in range(1, len(ops))
                              if ops[i][1] != ops[i - 1][1]]
            anim["opacity"] = [[k[0], k[1], "step"] for k in opk]
            el["opacity"] = opk[0][1]
        el["animate"] = _anim(anim)
        if _has_picture(kids):
            from src.gallery.visuals import vector as VEC
            VEC.note_source(el["id"], f"rig {rig.get('name') or ch.label} is drawn from a picture (part images)")
        out.append(el)
        owner.append(merged.get(pid))
        if edged and pid in merged:
            lined.append((el, pid, shown, copy.deepcopy(line_kids), face))
        if line_kids:
            inner = el["children"][0]["children"]
            if len(inner) == 1 and inner[0].get("type") == "group" and "scale_x" in inner[0]:
                line_kids = [{**inner[0], "children": line_kids}]
            under.setdefault(merged[pid], []).append({**el, "id": el["id"] + "-line",
                                                      "children": [{**el["children"][0], "children": line_kids}]})
    paper = RR.part_effects(rig, ch.k)
    if paper:
        for e in out:
            if str(e.get("id") or "").startswith(f"{ch.id}-"):
                e["effects"] = paper
    if edged:
        for el, extra in RR.overlap_edges(rig, lined, edged, times):
            at = next(i for i, e in enumerate(out) if e is el)
            out[at:at] = extra
            owner[at:at] = [None] * len(extra)
    for at, g in sorted(((owner.index(g), g) for g in under if g in owner), reverse=True):
        out[at:at] = under[g]
    return RR.body_wrap(out, rig, ch.k, f"{ch.id}-body", ch.colours)


def _has_picture(els: List[Dict[str, Any]]) -> bool:
    return any(isinstance(e, dict) and (e.get("type") in ("image", "sprite") or _has_picture(e.get("children") or []))
               for e in els)


def _unscaled_strokes(els: List[Dict[str, Any]], qx: List[List[float]], qy: List[List[float]]) -> None:
    """A squashed part drawing (state blend scale_x / scale_y) keeps its stroke width: the renderer scales strokes
    by sqrt |scale_x * scale_y|, so each stroked element gets a stroke_width track divided by that."""
    def k(i: int) -> float:
        return 1.0 / max(0.05, math.sqrt(abs(qx[i][1] * qy[i][1])))
    for el in els:
        sw = el.get("stroke_width")
        if not sw or el.get("stroke") in (None, "none"):
            continue
        track = [[qx[i][0], round(float(sw) * k(i), 3)] for i in range(len(qx))]
        el["stroke_width"] = track[0][1]
        got = _anim({"stroke_width": _reduce(track, 0.01)})
        if got:
            el["animate"] = {**(el.get("animate") or {}), **got}


def _anim(tracks: Dict[str, List[List[Any]]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for prop, keys in tracks.items():
        if len(keys) > 1:
            out[prop] = [[k[0], k[1], k[2] if len(k) > 2 else "linear"] for k in keys]
    return out


# ── attach ────────────────────────────────────────────────────────────────

def _attach_q(carrier: Char, e: Dict[str, Any]) -> Tuple[str, Tuple[float, float]]:
    """(part id, attach point in its drawing coordinates), cached on the event."""
    if "_q" not in e:
        from src.gallery.visuals import attach as AT
        p = AT.find_part(carrier.rig, e["part"])
        e["_q"] = (p["id"], AT.part_point(carrier.rig, p, AT.point_for(p, e)))
    return e["_q"]


def _attach_rest_point(carrier: Char, e: Dict[str, Any], t: float, depth: int = 0) -> Tuple[float, float]:
    """Where the part's point is at rest when the carrier stands where its beats put it at t (beat planning; the
    live point replaces it frame by frame)."""
    pid, q = _attach_q(carrier, e)
    T0 = R.pose_transforms(carrier.rig, {})
    x, y = carrier.rest_at(t, depth)
    f = carrier.facing_at(t)
    px, py = R.apply(T0[pid], *q)
    dx, dy = e["at"]
    return x + f * carrier.k * px + f * dx, y + carrier.k * py + dy


def _attach_point(e: Dict[str, Any], i: int, chars: Dict[str, Char], carriers: Dict[str, List[Dict[str, Any]]]
                  ) -> Tuple[float, float, float, float]:
    """(x, y, stage turn from rest, scale from rest) of an event's target point in frame i (after the carrier's own
    attach: chains compose)."""
    from src.gallery.visuals import attach as AT
    carrier = chars[e["to"]]
    cfr = carriers[e["to"]][i]
    pid, q = _attach_q(carrier, e)
    if "_rest" not in e:
        e["_rest"] = R.pose_transforms(carrier.rig, {})[pid]
    T = cfr["T"][pid]
    rest = e["_rest"]
    x, y = _stage_pt(carrier, cfr, *R.apply(T, *q))
    rot, scl = AT.flags(e["follow"])
    rot = rot and not AT.held(AT.find_part(carrier.rig, pid), e)
    a = cfr["face"] * _wrap180(T[1] - rest[1]) if rot else 0.0
    s = (T[0] / rest[0] if rest[0] else 1.0) if scl else 1.0
    dx, dy = e["at"]
    if dx or dy:
        ox, oy = AT.turn(a, cfr["face"] * dx * s, dy * s)
        x, y = x + ox, y + oy
    return x, y, a, s


def _grip_part(ch: Char, aim: Any) -> str:
    """The part that holds: the reaching hand / paw / foot, else the mouth's part."""
    from src.gallery.visuals import aim as _AIM
    got = _AIM.arms(ch.rig, "near" if aim.hand == "both" else aim.hand, aim.use)
    return got[0][2] if got else _AIM.muzzle_tip(ch.rig)[0]


def _cut_events(prop: Char, t: float) -> None:
    """End whatever holds ``prop`` at t (it changes hands / lands), and drop events that start later."""
    for e in prop.attach_events:
        if e["t0"] <= t < e["t1"]:
            e["t1"] = t
    prop.attach_events[:] = [e for e in prop.attach_events if e["t0"] < t or e["t1"] <= t]


def _grip(v: _V, seg: "Seg", aim: Any, ch: Char, chars: Dict[str, Char]) -> None:
    """Grip true: at the beat's end the target (a prop / character) is held by the reaching part where the hand
    touched it (no pop to the palm), upright, until a release / give / another grip."""
    from src.gallery.visuals import attach as AT
    prop = chars.get(aim.ev["to"])
    if prop is None:
        return
    if any(e["to"] == prop.id for e in ch.attach_events if e["t0"] <= seg.t1 < e["t1"]):
        v.err(seg.aim_where + ".grip", f"{ch.id} rides on {prop.id} at {seg.t1:.2f}s: it cannot hold its carrier")
        return
    _cut_events(prop, seg.t1)
    prop.attach_events.append({"to": ch.id, "part": _grip_part(ch, aim), "point": "grip", "point_given": True,
                               "at": (0.0, 0.0), "follow": _C.ATTACH_DEFAULT_FOLLOW, "follow_given": False,
                               "t0": seg.t1, "t1": AT.INF, "where": seg.aim_where, "keep": True,
                               "slide": bool(getattr(aim, "slide", False))})
    prop.attach_events.sort(key=lambda e: e["t0"])


def _bite(e: Dict[str, Any], prop: Char, chars: Dict[str, Char]) -> None:
    """A thing thrown to a mouth / beak (no point given) is caught in it: the grip point lies in the thing, its
    middle for a small or flat one (a stick across the jaw), a bite's depth under its top for a long one, in from
    its near edge for one big all round (it sticks out ahead of the face, not over it)."""
    from src.gallery.visuals import attach as AT
    holder = chars[e["to"]]
    part = AT.find_part(holder.rig, e.get("part") or "")
    if part is None or e.get("point_given") or e.get("self") or AT.grips(part) \
            or not str(part.get("std") or part["id"]).startswith(("head", "jaw", "mouth", "nose", "beak")):
        return
    from src.gallery.visuals import aim as _AIM
    e["point"], e["hang"] = "grip", True
    e.pop("_q", None)
    bite = _C.ATTACH_BITE_SHARE * _AIM.head_px(holder) / max(1e-6, prop.k)
    x0, y0, x1, y1 = R.bounds(prop.rig)
    if (y1 - y0) / 2 > bite and (x1 - x0) / 2 > bite:
        e["at"] = (e["at"][0] + ((x1 - x0) / 2 - bite) * prop.k, e["at"][1])
        bite = (y1 - y0) / 2
    e["bite"] = bite


def _release(v: _V, seg: "Seg", aim: Any, ch: Char, chars: Dict[str, Char]) -> None:
    """Release at the beat's end: what this character holds lets go: place (keeps its world place), drop (falls to
    its ground line), or a throw (a gravity arc to a point, or into a part: caught there). ``what`` names
    the prop when it holds more than one."""
    from src.gallery.visuals import aim as _AIM
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import physics as PH
    rel = aim.release
    held = [(c, e) for c in chars.values() for e in c.attach_events
            if e["to"] == ch.id and e["t0"] <= seg.t1 < e["t1"] and (e.get("keep") or e.get("point") == "grip"
                                                                  or AT.grips(AT.find_part(ch.rig, e["part"])))
            and (not aim.what or c.id == aim.what)]
    if not held:
        v.err(seg.aim_where + ".release", f"{ch.id} holds nothing" + (f" called {aim.what}" if aim.what else "")
              + f" when the beat ends ({seg.t1:.2f}s): grip it first (grip true on a reach) or attach it to a hand")
        return
    if len(held) > 1:
        v.err(seg.aim_where + ".what", f"{ch.id} holds {', '.join(c.id for c, _e in held)}: what names the one "
                                       "it lets go")
        return
    prop, e = held[0]
    e["t1"] = seg.t1
    prop.attach_events[:] = [x for x in prop.attach_events if x is e or x["t0"] < seg.t1]
    if rel["how"] == "place":
        e["hold"] = True
        return
    p0 = aim.xy if aim.ev is None else _AIM.target_rest(aim, chars, seg.t1)
    if rel["how"] == "drop":
        p1, h, catch = (p0[0], prop.pos_at(seg.t1)[1]), 0.0, None
    elif rel.get("ev") is not None:
        catch = rel["ev"]
        _bite(catch, prop, chars)
        p1 = _attach_rest_point(chars[catch["to"]], catch, seg.t1)
        h = rel["height"]
    elif rel.get("ahead") is not None:
        x0 = ch.pos_at(seg.t1)[0]
        p1, h, catch = (x0 + ch.facing_at(seg.t1) * rel["ahead"] * ch.height_px(),
                        prop.pos_at(seg.t1)[1]), rel["height"], None
    else:
        p1, h, catch = rel["xy"], rel["height"], None
    if h is None:
        h = _C.CUTOUT_THROW_APEX_SHARE * abs(p1[0] - p0[0])
    H = (v.frame or (1920.0, 1080.0))[1]
    g = PH.gravity_for(H)
    top = min(p0[1], p1[1]) - h
    air = max(_C.CUTOUT_THROW_MIN_AIR, math.sqrt(2 * max(0.0, p0[1] - top) / g)
              + math.sqrt(2 * max(0.0, p1[1] - top) / g))
    t1 = seg.t1 + air
    fl = {"to": e["to"], "part": e["part"], "point": "grip", "at": (0.0, 0.0), "follow": e["follow"],
          "t0": seg.t1, "t1": t1, "where": seg.aim_where, "hold": catch is None,
          "flight": {"from": e, "xy": None if catch is not None else p1, "h": h, "spin": rel.get("spin", 0.0),
                     "catch": None}}
    prop.attach_events.append(fl)
    if catch is not None:
        cev = {k: x for k, x in catch.items() if not k.startswith("_")}
        cev.update({"t0": t1, "t1": AT.INF, "where": seg.aim_where, "handed": True})
        fl["flight"]["catch"] = cev
        prop.attach_events.append(cev)
    prop.attach_events.sort(key=lambda x: x["t0"])
    seg.throw_air = air


def _frame_at(frames: List[Dict[str, Any]], t: float) -> int:
    """The last frame at or before t (a grip / let-go at a beat's end reads the hand inside that beat, not the
    next beat's first frame, where the arm has already moved on)."""
    got = [n for n in range(len(frames)) if frames[n]["t"] <= t + 1e-6]
    return got[-1] if got else 0


def _anchor_before(ch: Char, t0: float, j: int, chars: Dict[str, Char], carriers) -> Tuple[float, float]:
    """Where a character's anchor is just before t0 (its own place or what held it)."""
    x, y = _pose_at(ch, t0)[3]
    st = _attach_state(ch, j, t0 - 1e-6, x, y, chars, carriers)
    return (st[0], st[1]) if st else (x, y)


def _keep_at(ch: Char, e: Dict[str, Any], chars: Dict[str, Char], carriers) -> None:
    """A grip holds the thing where the hand touched it: ``at`` = its anchor's offset from the grip point at the
    grip (upright: the offset stays in world terms, mirrored with the holder)."""
    j = _frame_at(carriers[e["to"]], e["t0"])
    bx, by = _anchor_before(ch, e["t0"], j, chars, carriers)
    e["at"] = (0.0, 0.0)
    px, py, a, sc = _attach_point(e, j, chars, carriers)
    ox, oy = _self_off(ch, e, e["t0"], a, sc)
    face = carriers[e["to"]][j]["face"]
    e["at"] = (face * (bx - (px - ox)), by - (py - oy))
    e["_keep"] = True


def _hold_fast(ch: Char, frames: List[Dict[str, Any]], times: List[float], chars: Dict[str, Char],
               carriers: Dict[str, List[Dict[str, Any]]]) -> None:
    """A gripped thing stays in the grip at the point the hand / mouth took: its own sway bends it round that point
    (a rose's stem swung out of the palm), and what the reach left between the two closes (a miss past the
    limit stays, the checks name it)."""
    for e in ch.attach_events:
        if not e.get("keep") or e.get("slide") or e.get("flight") or e["to"] not in carriers:
            continue
        holder = chars[e["to"]]
        seg = next((s for s in holder.segs if getattr(s, "aim_beat", None) is not None and s.aim_beat.grip
                    and s.aim_beat.ev is not None and s.aim_beat.ev["to"] == ch.id and abs(s.t1 - e["t0"]) < 1e-6), None)
        if seg is None:
            continue
        pid, q = _attach_q(ch, seg.aim_beat.ev)
        rest = R.apply(R.pose_transforms(ch.rig, {})[pid], *q)
        limit = _C.CUTOUT_AIM_MISS_PX * max(1.0, holder.k) * _C.VERB_GRIP_SLACK
        for i, t in enumerate(times):
            fr = frames[i]
            if not e["t0"] <= t < e["t1"] or fr.get("att") is None:
                continue
            gx, gy, _a, _s = _attach_point({**e, "at": (0.0, 0.0)}, i, chars, carriers)
            lx, ly = _stage_pt(ch, fr, *R.apply(fr["T"][pid], *q))
            st = fr["att"]
            rx, ry = _stage_pt(ch, fr, *(R.apply(R.about(0.0, 0.0, 1.0, fr["face"] * st[2]), *rest) if st[2] else rest))
            if math.dist((gx, gy), (rx, ry)) <= limit:
                w = _smooth((t - e["t0"]) / _C.CUTOUT_SWITCH_BLEND_SECONDS)
                rx, ry = rx + (gx - rx) * w, ry + (gy - ry) * w
            x, y = fr["xy"]
            fr["xy"] = (x + rx - lx, y + ry - ly)


def _flight_ends(ch: Char, e: Dict[str, Any], chars: Dict[str, Char], carriers) -> Tuple[Tuple[float, float],
                                                                                          Tuple[float, float]]:
    """(start, end) anchor points of a throw / drop: where the hand let go, where it lands (the catcher's part at
    the landing time when caught)."""
    fl = e["flight"]
    if "_p0" not in fl:
        src = fl["from"]
        j = _frame_at(carriers[src["to"]], e["t0"])
        if src.get("keep") and "_keep" not in src:
            _keep_at(ch, src, chars, carriers)
        px, py, fl["_a0"], _sc = _held_place(ch, src, j, e["t0"], chars, carriers)
        fl["_p0"] = (px, py)
    if "_p1" not in fl:
        c = fl.get("catch")
        if c is not None and c["to"] in carriers:
            k = _frame_at(carriers[c["to"]], e["t1"])
            px, py, a, sc = _attach_point(c, k, chars, carriers)
            ox, oy = _self_off(ch, c, e["t1"], a, sc)
            fl["_p1"] = (px - ox, py - oy)
        elif fl.get("xy") is not None:
            fl["_p1"] = fl["xy"]
        else:
            fl["_p1"] = fl["_p0"]
    return fl["_p0"], fl["_p1"]


def _flight_state(ch: Char, e: Dict[str, Any], t: float, chars: Dict[str, Char], carriers
                  ) -> Tuple[float, float, float, float, float]:
    """A thrown / dropped thing on its gravity arc at t."""
    from src.gallery.visuals import physics as PH
    (x0, y0), (x1, y1) = _flight_ends(ch, e, chars, carriers)
    u = max(0.0, min(1.0, (t - e["t0"]) / max(1e-6, e["t1"] - e["t0"])))
    k = PH._parabola_k(y0, y1, e["flight"]["h"])
    a = 360.0 * e["flight"].get("spin", 0.0) * u + _wrap180(e["flight"].get("_a0", 0.0)) * (1.0 - u)
    return x0 + (x1 - x0) * u, y0 + (y1 - y0) * u - k * u * (1 - u), a, 1.0, 1.0


def _seat_of(ch: Char, bl: Dict[str, Any], chars: Dict[str, Char]) -> Optional[Tuple[Char, Dict[str, Any]]]:
    """(carrier, its part) a beat puts ``ch`` on, or where it already is."""
    from src.gallery.visuals import attach as AT
    att = bl.get("attach")
    to = att if isinstance(att, dict) else bl.get("to") if att and isinstance(bl.get("to"), dict) else None
    if to is not None:
        low = {_snake(k): x for k, x in to.items()}
        cid, part = _snake(low.get("to") or low.get("id")), low.get("part") or ""
    else:
        e = ch.attach_events[-1] if ch.attach_events else None
        if e is None or e.get("t1") != AT.INF:
            return None
        cid, part = e["to"], e["part"]
    p = AT.find_part(chars[cid].rig, part) if cid in chars and cid != ch.id else None
    return None if p is None else (chars[cid], p)


def _seat_lift(ch: Char, leg: Optional[Dict[str, Any]], seat: Optional[Dict[str, Any]]) -> float:
    """How far (stage px) the hip is above a cushion (use "sit"): half the thigh's thickness, so it lies on it."""
    if leg is None or seat is None or seat.get("use") != "sit" or not str(leg.get("std") or "").startswith("leg_"):
        return 0.0
    xs = [q[0] for pts, _c in R._all_points(leg["drawing"]) for q in pts]
    return (max(xs) - min(xs)) / 2 * ch.k * _C.CUTOUT_SEAT_SINK if xs else 0.0


def _seat_facing(carrier: Char, part: Dict[str, Any], t: float) -> int:
    return carrier.facing_at(t) * (-1 if part.get("faces") == "back" else 1)


def _upright_clip(clip: Dict[str, Any]) -> Dict[str, Any]:
    """A clip that ends sitting, made to end standing: its turns run to the rest pose instead."""
    def level(keys: Any) -> Any:
        if isinstance(keys, (int, float)):
            return 0
        if not (isinstance(keys, list) and keys and all(isinstance(k, (list, tuple)) and len(k) >= 2 for k in keys)):
            return keys
        (u0, a), (u1, b) = keys[0][:2], keys[-1][:2]
        return [[k[0], round(k[1] - a - (b - a) * (k[0] - u0) / max(1e-6, u1 - u0), 2), *k[2:]] for k in keys]
    out = dict(clip)
    out["channels"] = {pid: {q: level(x) if q == "rotate" and pid != "root" else x for q, x in props.items()}
                       for pid, props in (clip.get("channels") or {}).items()}
    return out


def _hold_bars(ch: Char, frames: List[Dict[str, Any]], times: List[float], chars: Dict[str, Char],
               carriers: Dict[str, List[Dict[str, Any]]]) -> None:
    """A rider astride or on a deck keeps its hands on the carrier's handlebar (parts with use "hold"), one that sits
    has its feet on its floor (use "feet"), unless a beat of the call's gives them something else to do."""
    from src.gallery.visuals import aim as _AIM
    from src.gallery.visuals import attach as AT
    if not alive_kind(ch) or ch.rig.get("kind") != "biped":
        return
    for e in ch.attach_events:
        car = chars.get(e["to"])
        part = AT.find_part(car.rig, e["part"]) if car is not None and e["to"] in carriers else None
        if part is None or part.get("use") not in ("stand", "astride", "sit"):
            continue
        bars = [p for p in car.rig["parts"] if p.get("use") == "hold"] if part["use"] != "sit" else []
        floor = next((p for p in car.rig["parts"] if p.get("use") == "feet"), None) if part["use"] != "stand" else None
        legs = [(up_, lo_, end_, low_) for end_, lo_, up_, low_, _pts in ground_ends(ch.rig)] if floor else []
        if not bars and not legs:
            continue
        arms = _AIM.arms(ch.rig, "both") if bars else []
        w = 0.0
        for i, t in enumerate(times):
            seg = _seg_at(ch, t)
            busy = seg is not None and not (seg.idle or getattr(seg, "verb", False)) or any(
                s.additive and s.t0 <= t < s.t1 for s in ch.segs)
            on = e["t0"] - 1e-9 <= t < e["t1"] and not busy
            step = (times[i] - times[i - 1]) / _C.CUTOUT_HANDLE_SECONDS if i else 1.0
            w = max(0.0, min(1.0, w + (step if on else -step)))
            if i == 0 and on:
                w = 1.0
            if w <= 0 or frames[i].get("att") is None:
                continue
            for upper, lower, end, low in legs:
                cfr = carriers[car.id][i]
                _fx, fy = _stage_pt(car, cfr, *R.apply(cfr["T"][floor["id"]], *AT.part_point(car.rig, floor, "top")))
                joint = next(q for q in ch.rig["parts"] if q["id"] == end)["joint"]
                jx, jy = _stage_pt(ch, frames[i], *R.apply(frames[i]["T"][lower], *joint))
                ty = fy - (low - joint[1]) * ch.k
                _reach_to(ch, frames[i], end, lower, upper, (jx, jy + (ty - jy) * _smooth(w)), (0.0, 1.0 - _smooth(w)))
            for k, arm in enumerate(arms):
                upper, lower, end = arm[:3]
                p = bars[min(k, len(bars) - 1)]
                cfr = carriers[car.id][i]
                gx, gy = _stage_pt(car, cfr, *R.apply(cfr["T"][p["id"]], *AT.part_point(car.rig, p, "centre")))
                hx, hy = _stage_pt(ch, frames[i], *R.apply(frames[i]["T"][end], *AT.grip_point(ch.rig, next(
                    q for q in ch.rig["parts"] if q["id"] == end))))
                jx, jy = _stage_pt(ch, frames[i], *R.apply(frames[i]["T"][lower], *next(
                    q for q in ch.rig["parts"] if q["id"] == end)["joint"]))
                s = _smooth(w)
                _reach_to(ch, frames[i], end, lower, upper, (jx + (gx - hx) * s, jy + (gy - hy) * s))


def _track_note(v: _V, ch: Char, frames: List[Dict[str, Any]]) -> None:
    """A vehicle drawn with its own track (still parts) that runs off the end of it is named."""
    place = R.still_parts(ch.rig)[0]
    if not place or ch.attach_events or not frames:
        return
    T = R.pose_transforms(ch.rig, {})
    xs = [R.apply(T[p["id"]], *q)[0] for p in ch.rig["parts"] if p["id"] in place
          for pts, _c in R._all_points(p["drawing"]) for q in pts]
    run = max(abs(fr["xy"][0] - frames[0]["xy"][0]) for fr in frames)
    room = (max(xs) - min(xs)) / 2 * ch.k if xs else 0.0
    if run > room:
        bare = [s for s in ch.rig.get("states") or {} if s in ("car", "cabin_only", "ground")]
        v.notes.append(f"{ch.id} goes {run:.0f} px and its own drawn track is only {2 * room:.0f} px long: it leaves its end"
                       + (f" (state {bare[0]} shows it without the track)" if bare else ""))


def _over_riders(v: _V, chars: Dict[str, Char], char_els: Dict[str, List[Dict[str, Any]]], duration: float) -> None:
    """Parts of a carrier made to be in front of whoever rides it (use "over": an arm rest, a door edge) are drawn
    again after the rider, for as long as it is on."""
    from src.gallery.visuals import attach as AT

    def only(els: List[Dict[str, Any]], heads: Tuple[str, ...]) -> List[Dict[str, Any]]:
        out = []
        for el in els:
            eid = str(el.get("id") or "")
            if any(eid == h or eid.startswith(h + "-") for h in heads):
                out.append(copy.deepcopy(el))
            elif el.get("type") == "group" and el.get("children"):
                kids = only(el["children"], heads)
                if kids:
                    out.append({**el, "children": kids})
        return out

    def renamed(els: List[Dict[str, Any]], tail: str) -> List[Dict[str, Any]]:
        return [{**el, **({"id": f"{el['id']}{tail}"} if el.get("id") else {}),
                 **({"children": renamed(el["children"], tail)} if el.get("children") else {})} for el in els]
    for ch in chars.values():
        for n, e in enumerate(ch.attach_events if alive_kind(ch) else ()):
            car = chars.get(e["to"])
            over = [p["id"] for p in car.rig["parts"] if p.get("use") == "over"] if car is not None else []
            part = AT.find_part(car.rig, e["part"]) if over else None
            if part is None or part.get("use") not in ("sit", "astride", "stand"):
                continue
            got = renamed(only(char_els[car.id], tuple(f"{car.id}-{pid}" for pid in over)), f"-over-{ch.id}-{n}")
            if not got:
                continue
            into = next((s for s in ch.segs if getattr(s, "attach_in", None) is e), None)
            off = next((s for s in ch.segs if getattr(s, "detach_from", None) is e), None)
            t0 = e["t0"] if into is None else (into.t0 + into.t1) / 2
            t1 = e["t1"] if off is None else (off.t0 + off.t1) / 2
            keys = [[0.0, 1.0 if t0 <= 1e-6 else 0.0, "step"]]
            if t0 > 1e-6:
                keys.append([round(t0, 4), 1.0, "step"])
            if t1 < duration:
                keys.append([round(t1, 4), 0.0, "step"])
            wrap: Dict[str, Any] = {"type": "group", "opacity": keys[0][1], "children": got}
            if len(keys) > 1:
                wrap["animate"] = {"opacity": keys}
            char_els[ch.id] = char_els[ch.id] + [wrap]


def _beat_attach(v: _V, where: str, bl: Dict[str, Any], ch: Char, seg: "Seg", chars: Dict[str, Char]) -> None:
    """A beat's detach (at its start) and attach (at its end). A moving beat blends between the attach point and
    its own path, so any motion (jump, walk, hop) can leave from or land on a moving part."""
    from src.gallery.visuals import attach as AT
    det, att = bl.get("detach"), bl.get("attach")
    cur = AT.active(ch.attach_events, seg.t0)
    if _bool(det, False, v, f"{where}.detach") or (att not in (None, False, "", "no", "none") and cur is not None):
        if cur is None:
            v.notes.append(f"{where}: detach: {ch.id} is not attached to anything at {seg.t0:.1f}s")
        else:
            cur["t1"] = seg.t0
            if seg.moves:
                seg.detach_from = cur
            else:
                cur["hold"] = True
    if att in (None, False, "", "no", "none"):
        if getattr(seg, "aim", None) is not None:
            ch.attach_events.append({**seg.aim, "t0": seg.t1, "t1": seg.t1, "hold": True, "landed": True})
        return
    if att is True or _snake(att) in ("true", "yes", "on"):
        if getattr(seg, "aim", None) is None:
            v.err(where + ".attach", 'attach true goes with to {"id": "<character>", "part": "<part>"} (what the '
                  'beat lands on); or attach {"to": "<id>", "part": "<part>"}')
            return
        ev = {**seg.aim, "t0": seg.t1, "t1": AT.INF}
        seg.attach_in = ev
    else:
        evs, errs = AT.parse(att, where + ".attach", chars, ch.id, timed=False, rider=True, hint=AT.hint_of(ch.rig),
                             frame=v.frame)
        for e in errs[:3]:
            v.err("", e)
        if not evs:
            return
        _attach_part_check(v, evs[0], chars)
        ev = {**evs[0], "t0": seg.t1, "t1": AT.INF}
        if seg.verb and ev.get("self") and "at" not in {_snake(k) for k in att}:
            ev["at"] = (ev["at"][0], ev["at"][1] - _seat_lift(ch, AT.self_part(ch.rig, ev), AT.find_part(
                chars[ev["to"]].rig, ev["part"])))
        if getattr(seg, "aim", None) is not None and seg.aim["to"] == ev["to"]:
            seg.attach_in = ev
    later = [e for e in ch.attach_events if e["t0"] >= ev["t0"]]
    for e in later:
        ev["t1"] = min(ev["t1"], e["t0"])
    ch.attach_events.append(ev)
    ch.attach_events.sort(key=lambda e: e["t0"])


def _self_off(ch: Char, e: Dict[str, Any], t: float, a: float, sc: float) -> Tuple[float, float]:
    """(0, 0) when it rides on its ground point."""
    from src.gallery.visuals import attach as AT
    if "_self" not in e:
        p = AT.self_part(ch.rig, e)
        e["_self"] = R.apply(R.pose_transforms(ch.rig, {})[p["id"]], *p["joint"]) if p is not None else None
        if p is None and e.get("hang") and not e.get("self"):  # Hangs from a mouth
            T0 = R.pose_transforms(ch.rig, {})
            pts = [R.apply(T0[pp["id"]], *q) for pp in ch.rig["parts"] for seq, _c in R._all_points(pp["drawing"])
                   for q in seq]
            if pts:
                y0 = min(q[1] for q in pts)
                top = [q[0] for q in pts if q[1] <= y0 + 1e-6]
                e["_self"] = (sum(top) / len(top), y0)
                if e.get("bite"):
                    xs, y1 = [q[0] for q in pts], max(q[1] for q in pts)
                    e["_self"] = ((min(xs) + max(xs)) / 2, y0 + min((y1 - y0) / 2, e["bite"]))
            else:
                x0, y0, x1, _y1 = R.bounds(ch.rig)
                e["_self"] = ((x0 + x1) / 2, y0)
    q = e["_self"]
    if q is None:
        return 0.0, 0.0
    f = ch.facing_at(t)
    return AT.turn(a, f * ch.k * sc * q[0], ch.k * sc * q[1])


def _attach_order(chars: Dict[str, Char]) -> Tuple[List[Char], str]:
    """Carriers before what rides on them; ("", cycle text) when attach targets loop."""
    order: List[Char] = []
    state: Dict[str, int] = {}

    def visit(c: Char, path: List[str]) -> str:
        if state.get(c.id) == 2:
            return ""
        if state.get(c.id) == 1 or len(path) > _C.ATTACH_MAX_DEPTH:
            return " -> ".join(path + [c.id])
        state[c.id] = 1
        aims = [s.aim_beat.ev["to"] for s in c.segs if getattr(s, "aim_beat", None) is not None
                and s.aim_beat.ev is not None and s.aim_beat.ev["to"] in chars]
        mine = [e["to"] for e in c.attach_events]
        for to in mine + aims:
            if to in aims and state.get(to) == 1:
                continue
            if to in aims and to not in mine and any(e["to"] == c.id for e in chars[to].attach_events):
                continue
            bad = visit(chars[to], path + [c.id])
            if bad:
                return bad
        state[c.id] = 2
        order.append(c)
        return ""
    for c in chars.values():
        bad = visit(c, [])
        if bad:
            return [], bad
    return order, ""


def _held_place(ch: Char, e: Dict[str, Any], i: int, t: float, chars: Dict[str, Char],
                carriers: Dict[str, List[Dict[str, Any]]]) -> Tuple[float, float, float, float]:
    """(anchor x, y, stage turn, scale) of a thing on its carrier in frame i, turned about the grip point where the
    holder tilts it (aim: ``turns``)."""
    from src.gallery.visuals import attach as AT
    px, py, a, sc = _attach_point(e, i, chars, carriers)
    ox, oy = _self_off(ch, e, t, a, sc)
    x, y = px - ox, py - oy
    b = (carriers[e["to"]][i].get("turns") or {}).get(ch.id)
    if b:
        gx, gy, _a, _s = _attach_point({**e, "at": (0.0, 0.0)}, i, chars, carriers)
        dx, dy = AT.turn(b, x - gx, y - gy)
        x, y, a = gx + dx, gy + dy, a + b
    return x, y, a, sc


def _attach_state(ch: Char, i: int, t: float, x: float, y: float, chars: Dict[str, Char],
                  carriers: Dict[str, List[Dict[str, Any]]]) -> Optional[Tuple[float, float, float, float, float]]:
    """(x, y, stage turn, scale, attached weight 0-1) of a character in frame i, or None when nothing applies."""
    from src.gallery.visuals import attach as AT
    for s in ch.segs:
        if s.additive or not (s.t0 <= t + 1e-9 < s.t1):
            continue
        ev = getattr(s, "attach_in", None) or (getattr(s, "aim", None) if not getattr(s, "detach_from", None)
                                               else None)
        if ev is not None and ev["to"] in carriers:
            u = s.dist_u(t)
            px, py, a, sc = _attach_point(ev, i, chars, carriers)
            ax, ay = (s.x1, s.y1)
            w = u if getattr(s, "attach_in", None) is not None else 0.0
            if getattr(s, "attach_in", None) is not None:
                ox, oy = _self_off(ch, ev, t, a, sc)
                px, py = px - ox, py - oy
            return x + (px - ax) * u, y + (py - ay) * u, a * w, 1.0 + (sc - 1.0) * w, w
        ev = getattr(s, "detach_from", None)
        if ev is not None and ev["to"] in carriers:
            u = s.dist_u(t)
            px, py, a, sc = _attach_point(ev, i, chars, carriers)
            ox, oy = _self_off(ch, ev, t, a, sc)
            px, py = px - ox, py - oy
            k = 1.0 - u
            return x + (px - s.x0) * k, y + (py - s.y0) * k, a * k, 1.0 + (sc - 1.0) * k, k
    e = AT.active(ch.attach_events, t)
    if e is not None and e.get("flight") and e["to"] in carriers:
        return _flight_state(ch, e, t, chars, carriers)
    if e is not None and e["to"] in carriers:
        if e.get("keep") and "_keep" not in e:
            _keep_at(ch, e, chars, carriers)
        px, py, a, sc = _held_place(ch, e, i, t, chars, carriers)
        if e.get("slide"):
            return px, y, 0.0, 1.0, 1.0
        return px, py, a, sc, 1.0
    e = AT.last_ended(ch.attach_events, t)
    if e is not None and e.get("flight") and e["to"] in carriers:
        _p0, (x1, y1) = _flight_ends(ch, e, chars, carriers)
        nxt = [s for s in ch.segs if not s.additive and s.moves and s.t0 >= e["t1"] - 1e-9 and s.t0 <= t + 1e-9]
        k = (1.0 - nxt[0].dist_u(t) if t < nxt[0].t1 else 0.0) if nxt else 1.0
        return x + (x1 - x) * k, y + (y1 - y) * k, 0.0, 1.0, 0.0
    if e is None or not e.get("hold") or e["to"] not in carriers:
        return None
    if "_held" not in e:
        j = min(range(len(carriers[e["to"]])), key=lambda n: abs(carriers[e["to"]][n]["t"] - e["t1"]))
        px, py, a, sc = _held_place(ch, e, j, e["t1"], chars, carriers)
        ox, oy = ch.pos_at(e["t1"])
        if e.get("slide"):
            py, a = oy, 0.0
        e["_held"] = (px - ox, py - oy, 0.0 if e.get("landed") else a, 1.0 if e.get("landed") else sc)
    dx, dy, a, sc = e["_held"]
    nxt = [s for s in ch.segs if not s.additive and s.moves and s.t0 >= e["t1"] - 1e-9 and s.t0 <= t + 1e-9]
    k = 1.0
    if nxt:
        k = 1.0 - nxt[0].dist_u(t) if t < nxt[0].t1 else 0.0
    if alive_kind(ch):
        a *= max(0.0, 1.0 - (t - e["t1"]) / _C.ATTACH_UPRIGHT_SECONDS)
    return x + dx * k, y + dy * k, a * k, 1.0 + (sc - 1.0) * k, 0.0


def all_frames_of(chars: Dict[str, Char], times: List[float], dt: float
                  ) -> Tuple[Dict[str, List[Dict[str, Any]]], str]:
    """Every character's frames, carriers before what is attached to them (attach chains compose): ({id: frames},
    "") or ({}, loop text)."""
    order, loop = _attach_order(chars)
    if loop:
        return {}, loop
    out: Dict[str, List[Dict[str, Any]]] = {}
    from src.gallery.visuals import aim as _AIM
    for ch in order:
        out[ch.id] = _frames(ch, times, dt, chars, out)
        _hold_fast(ch, out[ch.id], times, chars, out)
        _hold_bars(ch, out[ch.id], times, chars, out)
        _AIM.solve(ch, out[ch.id], times, chars, out)
    for ch in order:
        _AIM.measure_touch(ch, chars, out, times)
    return out, ""


def _posed_outline(ch: Char, pose: Dict[str, Dict[str, Any]], T: Dict[str, Any], skip: Any = ()
                   ) -> List[Tuple[float, float]]:
    """Points of the solid parts as drawn in ``pose`` (its swaps and squashes; no lights, water, falling drops)."""
    kept = ch.__dict__.setdefault("hulls", {})
    out: List[Tuple[float, float]] = []
    for p in ch.rig["parts"]:
        pid = p["id"]
        if pid in skip or p.get("emit") or p.get("still") == "level":
            continue
        props = pose.get(pid) or {}
        key = (pid, props.get("swap") or "")
        if key not in kept:
            q = {**p, "drawing": _swap_drawing(p, key[1])}
            pts = [] if R._halo(q) or pid.startswith("glow") else R._filled(q)
            kept[key] = R._hull(pts) if len(pts) > 2 else pts
        pts = kept[key]
        if pts:
            pts = R.as_drawn(ch.rig, {pid: props}, {pid: pts})[pid]
            out += [R.apply(T[pid], *q) for q in pts]
    return out


def _stand_on(ch: Char, frames: List[Dict[str, Any]], times: List[float]) -> None:
    """A thing that tips into a state or rocks about its base keeps its lowest point on the ground (or on the
    straight way between where the two states have it)."""
    if _is_body(ch):
        return
    todo: Dict[int, Tuple[float, Any]] = {}
    for s in ch.segs:
        if getattr(s, "state", False) and s.blend > 0:
            idx = [i for i, t in enumerate(times) if s.t0 - 1e-9 <= t <= s.t0 + s.blend + 1e-9]
            if len(idx) < 3:
                continue
            a, b = frames[idx[0]]["pose"], frames[idx[-1]]["pose"]
            if any(abs(a.get(k, {}).get("rotate", 0.0) - b.get(k, {}).get("rotate", 0.0)) > 1.0
                   for k in set(a) | set(b)):
                late = {pid for pid, how in _steps(ch, s).items() if "arc" not in how}
                low = [max((q[1] for q in _posed_outline(ch, frames[i]["pose"], frames[i]["T"], late)), default=0.0)
                       for i in (idx[0], idx[-1])]
                for i in idx[1:-1]:
                    todo[i] = (low[0] + (low[1] - low[0]) * _smooth((times[i] - s.t0) / s.blend), late)
        elif not s.additive and s.clip.get("builtin") and s.clip.get("name") in _C.CUTOUT_STANDING_CLIPS:
            for i, t in enumerate(times):
                if s.t0 <= t <= s.t1 and frames[i]["root"].get("rotate") and i not in todo:
                    pose = frames[i]["pose"]
                    still = R.pose_transforms(ch.rig, pose)
                    todo[i] = (max((q[1] for q in _posed_outline(ch, pose, still)), default=0.0), ())
    for i, (want, skip) in todo.items():
        fr = frames[i]
        pts = _posed_outline(ch, fr["pose"], fr["T"], skip)
        off = max((q[1] for q in pts), default=want) - want
        if abs(off) > 0.05:
            fr["root"] = {**fr["root"], "y": fr["root"].get("y", 0.0) - off / ch.rig["unit"]}
            fr["T"] = R.pose_transforms(ch.rig, {**fr["pose"], "__root__": fr["root"]})


def _footprints(ch: Char, frames: List[Dict[str, Any]], times: List[float]) -> Optional[List[Tuple[float, float]]]:
    """[(how far its middle is from the rest one, shadow half-width as a share of the rest one)] per frame (rig px), None for
    a body or a thing without states."""
    states = [s for s in ch.segs if getattr(s, "state", False)]
    if _is_body(ch) or not ch.rig.get("states"):
        return None
    kept: Dict[Any, Tuple[float, float]] = {}

    def of(fr: Dict[str, Any]) -> Tuple[float, float]:
        key = tuple(sorted((pid, k, x if isinstance(x, str) else round(float(x), 2)) for pid, props in
                           fr["pose"].items() if pid not in flat for k, x in props.items() if x is not None
                           and k != "_fade" and k != "z"))
        if key not in kept:
            pts = _posed_outline(ch, fr["pose"], R.pose_transforms(ch.rig, fr["pose"]), flat)
            if not pts:
                kept[key] = (0.0, 1.0)
            else:
                x0, y0, x1, y1 = (f(q[k] for q in pts) for k, f in ((0, min), (1, min), (0, max), (1, max)))
                h, w = y1 - y0, x1 - x0
                foot = [q[0] for q in pts if q[1] >= y1 - _C.ASSET_SHADOW_FOOT_BAND * h]
                wide = max(foot) - min(foot)
                half = max(w * 0.36, wide * _C.ASSET_SHADOW_FOOT_SHARE,
                           min(h * _C.ASSET_SHADOW_MIN_HEIGHT_SHARE, w * _C.ASSET_SHADOW_MAX_WIDTH_SHARE))
                kept[key] = ((x0 + x1) / 2, half)
        return kept[key]
    flat = {pid for s in states for pid, how in _steps(ch, s).items() if "arc" not in how}
    out = []
    for fr, t in zip(frames, times):
        turning = any(s.t0 <= t <= s.t0 + s.blend + 0.2 for s in states)
        out.append(of(fr) if turning or not out else out[-1])
    first = R.rest_bounds(ch.rig)
    base = max(1e-6, max((first[2] - first[0]) * 0.36, _shadow_floor(ch.rig, *first)))
    mid0 = of({"pose": {}})[0]
    slack = _C.ASSET_SHADOW_OFF_MIDDLE * (first[2] - first[0])
    return [(m - mid0 if abs(m - mid0) > slack else 0.0, h / base) for m, h in out]


def _attach_turn(fr: Dict[str, Any]) -> None:
    """Turn / scale the whole posed character about its ground point (stage turn = facing x rig turn)."""
    st = fr.get("att")
    if not st or (abs(st[2]) < 1e-6 and abs(st[3] - 1.0) < 1e-6):
        return
    m = R.about(0.0, 0.0, st[3], fr["face"] * st[2])
    fr["T"] = {pid: R.compose(m, T) for pid, T in fr["T"].items()}


def _attached_elements(v: _V, els: List[Dict[str, Any]], where: str, chars: Dict[str, Char],
                       frames: Dict[str, List[Dict[str, Any]]], times: List[float]) -> List[Dict[str, Any]]:
    """Scene elements (elements_back / elements_front) with attach to a character's part: wrapped in a group keyed
    frame by frame to the part (its x, y sits on the point). Elements attached to other elements stay as they
    are: the scene renderer follows those (scene.py)."""
    from src.gallery.visuals import attach as AT
    out = []
    for i, el in enumerate(els):
        att = el.get("attach") if isinstance(el, dict) else None
        if att in (None, "", [], False):
            out.append(el)
            continue
        first = att[0] if isinstance(att, list) and att else att
        to = _snake((first.get("to") or first.get("id") or first.get("who") or "") if isinstance(first, dict)
                    else first)
        if to not in chars:
            out.append(el)
            continue
        evs, errs = AT.parse(att, f"{where}[{i}].attach", chars, "", point_default="centre", frame=v.frame)
        for e in errs[:3]:
            v.err("", e)
        for e in evs:
            _attach_part_check(v, e, chars)
        if errs or v.errors:
            out.append(el)
            continue
        el = dict(el)
        for k in ("x", "y"):
            if _U.is_unit(el.get(k)):
                try:
                    el[k] = _U.position(el[k], k, v.frame or _U.frame_for(), where=f"{where}[{i}].{k}")
                except _U.UnitError as exc:
                    v.err("", str(exc))
                    el[k] = 0.0
        ox, oy = float(_num(el.get("x")) or 0.0), float(_num(el.get("y")) or 0.0)
        xs, ys, rs, ss = [], [], [], []
        held = None
        for fi, t in enumerate(times):
            e = AT.active(evs, t)
            if e is not None:
                px, py, a, sc = _attach_point(e, fi, chars, frames)
                px, py, r = _drawn_at(chars[e["to"]], chars, t, px, py)
                sc *= r
                held = (px, py, a, sc)
                val = held
            elif held is not None:
                val = held
            else:
                val = None
            if val is None:
                val = (ox, oy, 0.0, 1.0)
            px, py, a, sc = val
            xs.append([t, round(px, 2)])
            ys.append([t, round(py, 2)])
            rs.append([t, round(a, 2)])
            ss.append([t, round(sc, 4)])
        inner = {k: x for k, x in el.items() if k != "attach"}
        turn = {"type": "group", "origin": [0, 0], "x": -ox, "y": -oy, "rotate": rs[0][1], "scale": ss[0][1],
                "children": [inner]}
        ta = _anim({"rotate": _reduce(rs, 0.08), "scale": _reduce(ss, 0.0004)})
        if ta:
            turn["animate"] = ta
        grp = {"type": "group", "x": xs[0][1], "y": ys[0][1], "children": [turn]}
        if el.get("id") not in (None, ""):
            grp["id"] = f"{_PIECE}{el['id']}"
        ga = _anim({"x": _reduce(xs, 0.15), "y": _reduce(ys, 0.15)})
        if ga:
            grp["animate"] = ga
        out.append(grp)
    return out


def _frames(ch: Char, times: List[float], dt: float, chars: Optional[Dict[str, Char]] = None,
            carriers: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> List[Dict[str, Any]]:
    rig = ch.rig
    _match_strides(ch, dt)
    _whole_leaps(ch)
    frames = []
    attached = carriers is not None and chars is not None and (
        bool(ch.attach_events) or any(getattr(s, "aim", None) is not None for s in ch.segs))
    switches = sorted({s.t0 for s in ch.segs if not s.additive} - {min([s.t0 for s in ch.segs] or [0.0])})
    cap = _C.CUTOUT_SWITCH_MAX_DEG_PER_S * dt
    prev = None
    track = getattr(ch, "face_track", None)
    lims = R.joint_limits(rig)
    for fi, t in enumerate(times):
        pose, root, face, (x, y) = _pose_at(ch, t)
        st = _attach_state(ch, fi, t, x, y, chars, carriers) if attached else None
        if st is not None:
            x, y = st[0], st[1]
        if track is not None:
            from src.gallery.visuals import face_rig as FR
            FR.apply(pose, track.state(t, _look_at(ch, t, face, (x, y))))
        _drop_jaw(rig, pose)
        if prev is not None and prev[1] == face and any(0 <= t - s0 < _C.CUTOUT_SWITCH_BLEND_SECONDS + dt
                                                        for s0 in switches):
            for pid, props in pose.items():
                if "rotate" in props:
                    was = prev[0].get(pid, {}).get("rotate", props["rotate"])
                    d = props["rotate"] - was if pid in lims else _wrap180(props["rotate"] - was)
                    if abs(d) > cap:
                        props["rotate"] = was + math.copysign(cap, d)
        R.limit_pose(rig, pose)
        prev = (pose, face)
        T = R.pose_transforms(rig, {**pose, "__root__": root})
        frames.append({"pose": pose, "root": root, "face": face, "xy": (x, y), "T": T, "t": t, "att": st,
                       "keyed": dict(root)})
    _ease_tongue(rig, frames, times)
    if any(s.clip.get("air") for s in ch.segs if not s.additive):
        hangs = [float(no_ground(ch, t)) for t in times]
        for fr, t in zip(frames, times):
            near = [h for h, u in zip(hangs, times) if abs(u - t) <= _C.CUTOUT_SETTLE_EASE_SECONDS + 1e-9]
            fr["air"] = sum(near) / len(near)
    _springs(ch, frames, dt)
    holds: Dict[int, Dict[str, Any]] = {}
    try:
        snap = [{pid: dict(p) if isinstance(p, dict) else p for pid, p in fr["pose"].items()} for fr in frames]
        needs: Dict[int, float] = {}
        _plant(ch, frames, times, needs, holds)
        if _stretch_dip(ch, frames, times, needs):
            for fr, pose in zip(frames, snap):
                fr["pose"] = pose
                fr["T"] = R.pose_transforms(rig, {**pose, "__root__": fr["root"]})
            holds.clear()
            _plant(ch, frames, times, None, holds)
    except Exception:
        pass
    _ground(ch, frames)
    if _root_ease(ch, frames, times, holds):
        _ground(ch, frames)
    _fold_cap(ch, frames, times)
    _ground(ch, frames)
    _settle(ch, frames, times)
    _drape(ch, frames, times)
    _stand_on(ch, frames, times)
    for fr in frames:
        R.limit_pose(rig, fr["pose"])
        _attach_turn(fr)
    return frames


def _ease_tongue(rig: Dict[str, Any], frames: List[Dict[str, Any]], times: List[float]) -> None:
    from src.gallery.visuals import face_rig as FR
    FR.ease_tongue(rig, frames, times)


def _drop_jaw(rig: Dict[str, Any], pose: Dict[str, Dict[str, Any]]) -> None:
    from src.gallery.visuals import face_rig as FR
    FR.drop_jaw(rig, pose)


def _match_strides(ch: Char, dt: float = 0.0) -> None:
    """Each travelling cycle with planted ends (contacts) steps at the rate this rig's legs need for the feet to
    stay put (motions.stride_travel): the position over time is the beat's own, the cadence changes (short
    legs: quicker steps)."""
    for seg in ch.segs:
        if (seg.additive or seg.idle or not seg.moves or seg.travel_px <= 0 or seg.clip["kind"] != "cycle"
                or getattr(seg, "stride_px", None) is not None):
            continue
        seg.stride_px = None
        nominal = seg.stride()
        try:
            got = M.stride_travel(seg.bound, ch.rig, seg.env)
        except Exception:
            got = None
        if got and got * ch.k > _C.CUTOUT_STRIDE_MIN_SHARE * nominal:
            seg.stride_px = got * ch.k
        if dt <= 0 or seg.t1 <= seg.t0:
            continue
        pace = seg.ground_len() / (seg.t1 - seg.t0)
        per = seg.stride()
        cad = pace / max(1e-6, per)
        cap = 1.0 / (dt * _C.CUTOUT_CYCLE_MIN_SAMPLES)
        if cad <= cap + 1e-6:
            continue
        st = seg.env.get("stride", 1.0)
        grow = min(cad / cap, _C.CUTOUT_STRIDE_HARD_MAX / max(1e-6, st))
        if grow > 1.0 + 1e-3 and seg.stride_px:
            seg.env = {**seg.env, "stride": st * grow}
            try:
                got = M.stride_travel(seg.bound, ch.rig, seg.env)
            except Exception:
                got = None
            if got and got > 0:
                seg.stride_px = got * ch.k
            cad = pace / max(1e-6, seg.stride())
        if cad > cap + 1e-6:
            seg.undersampled = (cad, 1.0 / (cad * dt))


def _whole_leaps(ch: Char) -> None:
    """A gait of leaps (moves in the air: its own ``advance``) lands where the beat ends: its leaps are stretched or
    shortened to a whole number of them."""
    for seg in ch.segs:
        if (seg.additive or seg.idle or not seg.moves or seg.travel_px <= 0 or seg.clip["kind"] != "cycle"
                or seg.clip.get("advance") is None or not _feet_together(seg.clip)):
            continue
        way = seg._done(1.0)
        end = round(seg.phase0 + way / seg.stride())
        if way > 0 and end - seg.phase0 > 0.25:
            seg.stride_px = way / (end - seg.phase0)


def _stage_pt(ch: Char, fr: Dict[str, Any], px: float, py: float) -> Tuple[float, float]:
    """Rig point -> stage (mirrored about the character's x when facing left)."""
    x, y = fr["xy"]
    return x + fr["face"] * ch.k * px, y + ch.k * py


def _part_stage(ch: Char, fr: Dict[str, Any], pid: str) -> Tuple[float, float, float, float]:
    """Stage similarity of a part (scale, angle, tx, ty) for its (mirrored when facing left) drawing."""
    s, a, tx, ty = fr["T"][pid]
    x, y = fr["xy"]
    f = fr["face"]
    return ch.k * s, f * a, x + f * ch.k * tx, y + ch.k * ty


# ── scenery ───────────────────────────────────────────────────────────────

def _cast_lines(chars: Dict[str, "Char"], stage: Stage) -> Dict[str, Any]:
    """The cast's ground lines over its beats: ``near`` (lowest feet on screen = nearest), ``far`` (highest),
    ``short`` (the shortest acting character's height, px) for scenery placed by depth."""
    cast = list(chars.values())
    if not cast:
        return {}
    end = max([c.end() for c in cast] + [0.0])
    n = max(1, int(end / _C.CUTOUT_GROUND_SAMPLE_SECONDS + 0.5))
    track = [(c.id,) + tuple(c.pos_at(min(end, i * _C.CUTOUT_GROUND_SAMPLE_SECONDS))) + (0.5 * c.body,)
             for c in cast for i in range(n + 1)]
    ys = [y for _i, _x, y, _h in track]
    acting = [c for c in cast if c.rig.get("kind") not in ("object", "plant")] or cast
    from src.gallery.visuals import assets as AS
    scales = []
    for c in acting:
        cm = AS.real_height_cm(c.rig)
        if cm and not getattr(c, "size_given", False):
            _x0, y0, _x1, y1 = AS.fit_box(c.rig)
            scales.append((y1 - y0) * c.k / getattr(c, "depth_k", 1.0) / cm)
    return {"near": max(ys), "far": min(ys), "short": min(c.height_px() for c in acting),
            "chars": {c.id: c for c in cast}, "px_cm": max(scales) if scales else None, "track": track}


def _near_at(lines: Dict[str, Any], x0: float, x1: float, g: float) -> float:
    """The nearest feet (largest ground y) of the cast over [x0, x1] at any time; the ground line where nobody
    stands."""
    ys = [y for _i, x, y, half in lines.get("track") or () if x + half >= x0 and x - half <= x1]
    return max(ys) if ys else g


def _plant_scale(v: _V, raw: Any, lines: Dict[str, Any], stage: Stage, rig: str = "grass",
                 cm: Optional[float] = None) -> float:
    """Grass / flower size factor (x CUTOUT_SCENERY_PLANT_PX[rig] at 720). Default = its real height (size_cm) at
    the cast's real scale. ``grass_size``: a character id (tufts about its height) or {"like": id, "times":
    share}."""
    tuft = _C.CUTOUT_SCENERY_PLANT_PX[rig] * stage.unit
    if raw in (None, ""):
        return cm * lines["px_cm"] / tuft if cm and lines.get("px_cm") else 1.0
    like, times = (raw, 1.0) if isinstance(raw, str) else (None, None)
    if isinstance(raw, dict):
        low = {_snake(k): x for k, x in raw.items()}
        like, times = low.get("like"), _num(low.get("times", 1.0))
    ch = (lines.get("chars") or {}).get(_snake(like)) if isinstance(like, str) else None
    if ch is None or times is None or not 0.05 <= times <= 4.0:
        v.err("scenery.grass_size", "a character id (tufts about its height) or {\"like\": \"<id>\", \"times\": "
              "0.5} (0.05-4 x its height); ids: " + (", ".join(lines.get("chars") or {}) or "(no characters)"))
        return 1.0
    return times * ch.height_px() / getattr(ch, "depth_k", 1.0) / tuft


def _tree_scale(v: _V, raw: Any) -> float:
    """Scenery ``tree_size``: a scale word (tiny ... huge) or a multiplier."""
    if raw in (None, ""):
        return 1.0
    k = _C.VISUAL_SCALE_WORDS.get(_snake(raw)) if isinstance(raw, str) else _num(raw)
    lo, hi = _C.CUTOUT_TREE_SIZE_RANGE
    if k is None or not lo <= k <= hi:
        v.err("scenery.tree_size", f"a scale word ({', '.join(_C.VISUAL_SCALE_WORDS)}) or a multiplier {lo:g}-{hi:g}")
        return 1.0
    return k


def _tree_plan(v: _V, low: Dict[str, Any], preset: str, stage: Stage) -> Tuple[Dict[str, Any], int]:
    """(scatter spec of scenery ``trees`` with its ``distance`` in metres, depth rows ``tree_rows`` 1 to
    CUTOUT_TREE_ROWS_MAX); forest: CUTOUT_FOREST's dense rows by default."""
    forest = preset == "forest"
    spec = _scatter(v, "scenery.trees", low.get("trees"),
                    _C.CUTOUT_FOREST["trees"] if forest else 1 if preset == "park" else 0, stage,
                    {"x": None, "y": _C.CUTOUT_TREE_VARY_Y * stage.unit, "size": _C.CUTOUT_TREE_VARY,
                     "rotate": 0.0, "flip": True}, extra=("distance",))
    raw = spec.get("distance")
    if raw in (None, ""):
        raw = _C.CUTOUT_PRESET_TREE_DISTANCE.get(preset, _C.CUTOUT_TREE_DISTANCE_DEFAULT)
    d = _C.CUTOUT_TREE_DISTANCES.get(_snake(raw)) if isinstance(raw, str) and _num(raw) is None else _num(raw)
    if d is None or not 0 <= d <= _C.CUTOUT_TREE_DISTANCE_MAX:
        v.err("scenery.trees.distance", f"{' | '.join(_C.CUTOUT_TREE_DISTANCES)} or metres 0-"
              f"{_C.CUTOUT_TREE_DISTANCE_MAX:g} behind the cast (near = right behind it at full size, far = a "
              f"distant treeline); got {raw!r}" + (_close(_snake(raw), tuple(_C.CUTOUT_TREE_DISTANCES))
                                                    if isinstance(raw, str) else ""))
        d = _C.CUTOUT_TREE_DISTANCES[_C.CUTOUT_TREE_DISTANCE_DEFAULT]
    spec["distance_m"] = float(d)
    rows = _num(low.get("tree_rows")) if low.get("tree_rows") not in (None, "") else (
        _C.CUTOUT_FOREST["rows"] if forest else 1)
    if rows is None or not 1 <= rows <= _C.CUTOUT_TREE_ROWS_MAX or rows != int(rows):
        v.err("scenery.tree_rows", f"1 to {_C.CUTOUT_TREE_ROWS_MAX} rows of trees, each further back and smaller")
        rows = 1
    return spec, int(rows)


def _tree_rows_y(stage: Stage, lines: Dict[str, Any], metres: float, rows: int) -> List[float]:
    """Base y of each tree row (0 = nearest), like the hills: a pinhole camera (CUTOUT_CAMERA_VFOV) at the distance
    where the cast's real scale (px_cm) is drawn sees ground ``metres`` behind the furthest cast feet (+
    CUTOUT_TREE_ROW_METRES a row) at this height; the nearest row at least CUTOUT_TREE_BACK_GAP behind those
    feet. Its drawn size is backdrop_factor(stage, y)."""
    H, g, u = stage.H, stage.ground, stage.unit
    yh = H * _C.CUTOUT_HORIZON
    f = H / (2 * math.tan(math.radians(_C.CUTOUT_CAMERA_VFOV) / 2))
    px_m = 100.0 * lines["px_cm"] if lines.get("px_cm") else None
    z0 = f / px_m if px_m else _C.CUTOUT_CAMERA_FALLBACK_M
    behind = min(g, lines.get("far", g)) - _C.CUTOUT_TREE_BACK_GAP * u
    z_feet = z0 * (g - yh) / max(1e-6, behind - yh)
    floor = yh + _C.CUTOUT_DEPTH_MIN * (g - yh)
    return [max(floor, yh + (g - yh) * z0 / (z_feet + metres + r * _C.CUTOUT_TREE_ROW_METRES))
            for r in range(rows)]


def backdrop_factor(stage: Stage, y: float) -> float:
    """Drawn size of a backdrop piece (scenery trees) standing on ground line ``y``: full perspective whatever the
    scene's ``perspective`` (far things look small, like the hills)."""
    yh = stage.H * _C.CUTOUT_HORIZON
    return max(_C.CUTOUT_DEPTH_MIN, (float(y) - yh) / max(1e-6, stage.ground - yh))


def _scatter_xs(spec: Dict[str, Any], key: str, n: int, x0: float, width: float, edge: float = 0.04
                ) -> List[float]:
    """X of ``n`` scattered items (grass, flowers, trees) over [x0, x0 + width], ``edge`` of it kept clear at each
    side: with no vary.x, natural uneven spacing (seeded exponential gaps, at least CUTOUT_SCATTER_GAP_MIN
    of the mean: clumps and clearings); with vary.x, even spacing (the caller adds that jitter, _jitter dx)."""
    if n <= 0:
        return []
    span = 1 - 2 * edge
    if spec["vary"].get("x") is not None:
        return [x0 + width * (edge + span * (i + 0.5) / n) for i in range(n)]
    gaps = [max(_C.CUTOUT_SCATTER_GAP_MIN, -math.log(max(1e-6, 1 - _seed(key, spec["seed"], "gap", i))))
            for i in range(n + 1)]
    total = sum(gaps)
    out, acc = [], 0.0
    for gp in gaps[:-1]:
        acc += gp
        out.append(x0 + width * (edge + span * acc / total))
    return out


def depth_factor(stage: Stage, y: float) -> float:
    """Perspective: on-screen size of something standing on ground line ``y`` relative to the scene's ground line
    (1 there): fully, it shrinks linearly towards the horizon (CUTOUT_HORIZON x height) and grows below the
    ground line (nearer); ``stage.perspective`` (0-1) is how much of that applies (0 = real size at any
    depth). One model for the cast, props and scenery plants."""
    yh = stage.H * _C.CUTOUT_HORIZON
    full = max(_C.CUTOUT_DEPTH_MIN, (float(y) - yh) / max(1e-6, stage.ground - yh))
    return 1.0 + (full - 1.0) * getattr(stage, "perspective", _C.CUTOUT_PERSPECTIVE_DEFAULT)


def _scatter(v: _V, path: str, raw: Any, default_n: int, stage: Stage, dflt: Dict[str, Any],
             extra: Tuple[str, ...] = ()) -> Dict[str, Any]:
    """A scattered scenery piece (grass, flowers, trees): a count, a word (few | some | lots), true / false, or
    {amount, only | except: [x0, x1], vary: {x, y, size, rotate, flip} | false, seed}. -> {n, only, except,
    vary, seed}; vary axes default to ``dflt`` (x None = a quarter of the spacing).
    ``extra``: this piece's own keys (trees: distance), passed through raw for its caller to check."""
    out: Dict[str, Any] = {"n": default_n, "only": None, "except": None, "vary": dict(dflt), "seed": ""}
    amount = raw
    if isinstance(raw, dict):
        low = {_snake(k): x for k, x in raw.items()}
        keys = _C.CUTOUT_SCATTER_KEYS + tuple(extra)
        for k in low:
            if k not in keys:
                v.err(f"{path}.{k}", "unknown key; keys: " + ", ".join(keys) + _close(k, keys))
        for k in extra:
            out[k] = low.get(k)
        amount = low.get("amount")
        if low.get("only") is not None and low.get("except") is not None:
            v.err(path, "only or except, not both (only = just there, except = everywhere but there)")
        for key in ("only", "except"):
            span = low.get(key)
            if span is None:
                continue
            if not isinstance(span, (list, tuple)) or len(span) != 2:
                v.err(f"{path}.{key}", '[x0, x1] across the ground: px, "NN%" of the width or position words, '
                      'e.g. ["55%", "85%"]')
                continue
            xs = []
            for j, val in enumerate(span):
                try:
                    xs.append(float(_U.position(val, "x", (stage.W, stage.H), where=f"{path}.{key}[{j}]"))
                              if _U.is_unit(val) else float(val))
                except (_U.UnitError, TypeError, ValueError) as exc:
                    v.err(f"{path}.{key}[{j}]", str(exc) if isinstance(exc, _U.UnitError) else
                          'px, "NN%" of the width or a position word')
            if len(xs) == 2:
                out[key] = (min(xs), max(xs))
        out["vary"], out["seed"] = _vary_seed(v, path, low, stage, dflt)
    if amount is True:
        n = default_n or AMOUNTS["some"]
    elif amount is False:
        n = 0
    elif amount in (None, ""):
        n = default_n
    elif isinstance(amount, str) and _snake(amount) in AMOUNTS:
        n = AMOUNTS[_snake(amount)]
    else:
        n = _num(amount)
        if n is None or not 0 <= n <= 60:
            v.err(path, f"a count 0-60, one of {', '.join(AMOUNTS)}, true / false, or {{amount, only | except, "
                        "vary, seed}")
            n = 0
    out["n"] = int(n)
    return out


def _vary_seed(v: _V, path: str, low: Dict[str, Any], stage: Stage, dflt: Dict[str, Any]
               ) -> Tuple[Dict[str, Any], str]:
    """One parser for ``vary`` ({x, y, size, rotate, flip} | false) and ``seed`` of anything the scenery scatter
    places (grass, flowers, trees, a character's cover, area copies); axes default to ``dflt``."""
    vary_out: Dict[str, Any] = dict(dflt)
    seed_out = ""
    vary = low.get("vary")
    if vary is False:
        vary_out = {"x": 0.0, "y": 0.0, "size": 0.0, "rotate": 0.0, "flip": False}
    elif isinstance(vary, dict):
        for k, val in {_snake(a): b for a, b in vary.items()}.items():
            if k not in _C.CUTOUT_VARY_KEYS:
                v.err(f"{path}.vary.{k}", "unknown key; keys: " + ", ".join(_C.CUTOUT_VARY_KEYS)
                      + _close(k, _C.CUTOUT_VARY_KEYS))
                continue
            if k == "flip":
                if not isinstance(val, bool):
                    v.err(f"{path}.vary.flip", "true (some mirrored at random) or false")
                else:
                    vary_out["flip"] = val
                continue
            lo, hi = _C.CUTOUT_VARY_RANGE[k]
            n = None
            if k == "x" and _U.is_unit(val):
                try:
                    n = float(_U.position(val, "x", (stage.W, stage.H), where=f"{path}.vary.x"))
                except _U.UnitError:
                    n = None
            elif not isinstance(val, bool):
                n = _num(val)
            if n is None or not lo <= n <= hi:
                v.err(f"{path}.vary.{k}", _C.CUTOUT_VARY_HELP[k])
                continue
            vary_out[k] = float(n)
    elif vary is not None:
        v.err(f"{path}.vary", "{x, y, size, rotate, flip} (each a most) or false (no randomness)")
    if low.get("seed") is not None:
        seed_out = str(low["seed"])
    return vary_out, seed_out


def _in_area(spec: Dict[str, Any], x: float) -> bool:
    """X is where the piece grows (``only`` span, outside ``except``)."""
    if spec["only"] is not None and not spec["only"][0] <= x <= spec["only"][1]:
        return False
    return not (spec["except"] is not None and spec["except"][0] <= x <= spec["except"][1])


def _jitter(spec: Dict[str, Any], key: str, i: int, spacing: float) -> Dict[str, float]:
    """One scattered item's seeded offsets within ``spec["vary"]``: dx (+-), dy (0..y, away from the cast), size
    factor (1 +- size), lean degrees (+-), mirrored."""
    va, s = spec["vary"], spec["seed"]
    xm = spacing / 4 if va.get("x") is None else va["x"]
    return {"dx": xm * (2 * _seed(key, s, "x", i) - 1), "dy": (va.get("y") or 0.0) * _seed(key, s, "y", i),
            "size": 1.0 + va.get("size", 0.0) * (2 * _seed(key, s, "s", i) - 1),
            "lean": va.get("rotate", 0.0) * (2 * _seed(key, s, "r", i) - 1),
            "flip": bool(va.get("flip")) and _seed(key, s, "f", i) < 0.5}


def _scenery(v: _V, raw: Any, stage: Stage, lib: Lib, lines: Optional[Dict[str, Any]] = None
             ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """(back elements, plant characters [{rig, x, layer}], background colour). ``lines`` (_cast_lines): front grass
    rows stand below the nearest feet, back plants at or above the furthest."""
    lines = lines or {}
    if raw in (None, ""):
        raw = "plain"
    spec = {"preset": raw} if isinstance(raw, str) else dict(raw) if isinstance(raw, dict) else None
    if spec is None:
        v.err("scenery", f"a preset ({', '.join(SCENERY)}) or {{preset, grass, grass_size, flowers, trees, tree_size, "
              "tree_rows, front_rows, clouds, sun, rainbow, wind, layer}")
        return [], [], "bg"
    low = {_snake(k): x for k, x in spec.items()}
    from src.gallery.visuals import interiors as IN
    if low.get("room") not in (None, ""):
        return IN.scenery(v, low, stage, lib, lines, getattr(stage, "art_style", None))
    for k in low:  # A misspelt scenery key is an error, never silently dropped
        if k not in _C.CUTOUT_SCENERY_KEYS:
            v.err(f"scenery.{k}", "unknown key; keys: " + ", ".join(_C.CUTOUT_SCENERY_KEYS)
                  + _close(k, _C.CUTOUT_SCENERY_KEYS))
    preset = _snake(low.get("preset") or "meadow")
    if preset not in SCENERY:
        rooms = IN.set_ids()
        v.err("scenery.preset", f"one of {', '.join(SCENERY)}" + (
            f'; {preset} is a room set: scenery {{"room": "{preset}"}} (about=rooms)' if preset in rooms
            else _close(preset, SCENERY)))
        preset = "plain"
    W, H, g = stage.W, stage.H, stage.ground
    u = stage.unit
    X0, SW = stage.x0, stage.x1 - stage.x0
    els: List[Dict[str, Any]] = []
    plants: List[Dict[str, Any]] = []
    bg = "bg"
    green = preset in ("meadow", "park", "forest", "night")
    trees, tree_rows = _tree_plan(v, low, preset, stage)
    tree_k = _tree_scale(v, low.get("tree_size"))
    tree_rigs = tuple(n for n in _C.CUTOUT_TREE_SPECIES if lib.rig(n, None)[0]) or _C.CUTOUT_TREE_SPECIES[:1]
    from src.gallery.visuals import assets as AS

    def cm_of(name: str) -> Optional[float]:
        rig, _e = lib.rig(name, None)
        return AS.real_height_cm(rig) if rig else None

    def real_px(name: str) -> float:
        """Its real height at the cast's scale on the ground line (size_cm); without one the drawn default."""
        cm, px_cm = cm_of(name), lines.get("px_cm")
        return cm * px_cm if cm and px_cm else 1.1 * _C.CUTOUT_SCENERY_PLANT_PX[name] * u

    def engine_px(name: str) -> float:
        """The tallest the scene engine scales this drawing (its scale range)."""
        rig, _e = lib.rig(name, None)
        _bx0, by0, _bx1, by1 = R.bounds(rig) if rig else (0.0, 0.0, 1.0, 1.0)
        return _C.CUTOUT_PLANT_SCALE_MAX * max(1.0, by1 - by0)
    tree_ys = _tree_rows_y(stage, lines, trees["distance_m"], tree_rows)
    if low.get("tree_size") in (None, "") and trees["n"]:  # default: real size unless the crowns would leave
        mean = sum(real_px(r) for r in tree_rigs) / len(tree_rigs) * backdrop_factor(stage, tree_ys[0])
        tree_k = min(1.0, (tree_ys[0] - _C.CUTOUT_TREE_CROWN_TOP * H) / max(1e-6, mean))
    floor = min(g, tree_ys[-1] - 6 * u) if trees["n"] else g
    if preset in ("meadow", "park", "forest"):
        bg = "#bfe3f5"
        els.append({"type": "gradient", "x": X0, "y": 0, "w": SW, "h": g + 2, "stops": ["#6fb6e8", "#a9d8f2", "#e3f3fa"],
                    "_layer": "sky"})
        els.append({"type": "rect", "x": X0, "y": g, "w": SW, "h": H - g, "fill": "#e3f3fa", "_layer": "sky"})
        # far layers reach the bottom: a camera aimed low never shows a gap under them (they move less)
    elif preset == "night":
        bg = "#0d1630"
        els.append({"type": "gradient", "x": X0, "y": 0, "w": SW, "h": g + 2, "stops": ["#0b1230", "#1d2c5c", "#3a4a7a"],
                    "_layer": "sky"})
        els.append({"type": "rect", "x": X0, "y": g, "w": SW, "h": H - g, "fill": "#3a4a7a", "_layer": "sky"})
        for i in range(40):
            els.append({"type": "circle", "anchor": "centre", "x": round(X0 + _seed("star", i) * SW, 1), "y": round(_seed("stary", i) * g * 0.7, 1),
                        "r": round(0.8 + 1.4 * _seed("starr", i), 2) * u, "fill": "#ffffff",
                        "opacity": f"{0.45 + 0.4 * _seed('o', i):.2f} + 0.2*sin(t*{1 + 2 * _seed('f', i):.2f} + {i})",
                        "_layer": "sky"})
    elif preset == "studio":
        bg = "#2b2f3a"
        els.append({"type": "gradient", "x": X0, "y": 0, "w": SW, "h": H, "shape": "radial",
                    "stops": ["#4a5163", "#2b2f3a"], "centre": {"anchor": "top", "dy": 0.4 * H}, "_layer": "sky"})
    elif preset == "plain":
        bg = "bg"
    if preset != "none" and _bool(low.get("sun"), preset in ("meadow", "park", "forest"), v, "scenery.sun"):
        sx, sy, sr = W * 0.82, H * 0.2, 46 * u
        moon = preset == "night"
        els += [{"type": "circle", "anchor": "centre", "x": sx, "y": sy, "r": sr * 2.2, "fill": "#fff6c8" if not moon else "#c9d4ff",
                 "opacity": 0.35, "blur": 30 * u, "_layer": "sun"},
                {"type": "circle", "anchor": "centre", "x": sx, "y": sy, "r": sr, "fill": "#ffe07a" if not moon else "#eef1ff", "_layer": "sun"}]
    if _bool(low.get("rainbow"), False, v, "scenery.rainbow"):
        cx, cy = W / 2, g + 10 * u
        for i, col in enumerate(("#e2504c", "#f39a3d", "#f5d547", "#62b65a", "#4a8fd8", "#7b5cc4")):
            r = W * 0.36 - i * 14 * u
            els.append({"type": "path", "d": f"M {cx - r:.1f} {cy:.1f} A {r:.1f} {r:.1f} 0 0 1 {cx + r:.1f} {cy:.1f}",
                        "stroke": col, "stroke_width": 14 * u, "opacity": 0.55})
    if _bool(low.get("clouds"), preset in ("meadow", "park", "forest"), v, "scenery.clouds"):
        for i in range(3):
            cx, cy = W * (0.12 + 0.3 * i + 0.1 * _seed("cloud", i)), H * (0.12 + 0.08 * _seed("cy", i))
            puffs = [{"type": "circle", "anchor": "centre", "x": dx * u, "y": dy * u, "r": r * u, "fill": "#ffffff"}
                     for dx, dy, r in ((0, 0, 34), (36, 8, 28), (-34, 10, 26), (12, -18, 26), (64, 14, 20))]
            els.append({"type": "group", "x": f"{cx:.1f} + {6 + 6 * _seed('cs', i):.1f}*t", "y": cy, "opacity": 0.9,
                        "children": puffs, "_layer": "clouds"})
    if green:
        far = {"night": "#1f3b33", "forest": "#3f7a45"}.get(preset, "#7fbf67")
        near = {"night": "#1b3329", "forest": "#5c9e4e"}.get(preset, "#6aae55")
        def hx(f: float) -> float:
            return X0 + f * SW
        hu = u * (3.0 if preset == "forest" else 1.0)
        els.append({"type": "path", "d": f"M {hx(0):.1f} {g:.1f} C {hx(0.2):.1f} {g - 120 * hu:.1f} {hx(0.45):.1f} "
                                         f"{g - 40 * hu:.1f} {hx(0.62):.1f} {g - 90 * hu:.1f} S {hx(1):.1f} {g - 70 * hu:.1f} "
                                         f"{hx(1):.1f} {g:.1f} L {hx(1):.1f} {H:.1f} L {hx(0):.1f} {H:.1f} Z",
                    "fill": far, "_layer": "hills"})
        top = min(g - 6 * u, floor)
        els.append({"type": "rect", "x": X0, "y": top, "w": SW, "h": H - top, "fill": near})
        els.append({"type": "gradient", "x": X0, "y": g + 30 * u, "w": SW, "h": H - g, "stops": [
            [0, "#000000", 0], [1, "#000000", 0.18]]})
    elif preset == "studio":
        els.append({"type": "rect", "x": X0, "y": floor, "w": SW, "h": H - floor, "fill": "#22252e"})
    elif preset == "plain":
        lt, vig = _C.CUTOUT_PLAIN_POOL_LIGHT, _C.CUTOUT_PLAIN_VIGNETTE
        fx = getattr(stage, "focus", W / 2)
        pcx, pcy = (W / 2 + 0.1 * (fx - W / 2)), g - 0.18 * H
        reach = 0.75 * max(W, H * 0.9)
        far = max(math.hypot(pcx - a, pcy - b) for a in (X0, X0 + SW) for b in (0, H))
        own = getattr(stage, "backdrop", None)
        own = own if isinstance(own, str) and own.strip().lower() not in ("", "bg", "none", "transparent") else "bg"
        els.append({"type": "rect", "x": X0, "y": 0, "w": SW, "h": H, "fill": own, "_layer": "sky"})
        els.append({"type": "gradient", "x": X0, "y": 0, "w": SW, "h": H, "shape": "radial",
                    "centre": [round(pcx, 2), round(pcy, 2)], "spread": round(reach / far, 4),
                    "stops": _eased_stops("#ffffff", lt, 0.0, 0.0, 0.62), "_layer": "sky"})
        els.append({"type": "gradient", "x": X0, "y": 0, "w": SW, "h": H, "shape": "radial",
                    "centre": [round(pcx, 2), round(pcy, 2)], "spread": round(reach / far, 4),
                    "stops": _eased_stops("#000000", 0.0, vig, 0.3, 1.0), "_layer": "sky"})
        els.append({"type": "rect", "x": X0, "y": floor, "w": SW, "h": H - floor, "fill": "text",
                    "opacity": _C.CUTOUT_PLAIN_FLOOR_TINT})
        fw = 0.5 * min(W, 1.6 * H)
        els.append({"type": "gradient", "x": fx - fw, "y": g, "w": 2 * fw, "h": H - g, "shape": "radial",
                    "centre": "top", "spread": round(fw / math.hypot(fw, H - g), 4),
                    "stops": [[0, "#ffffff", _C.CUTOUT_PLAIN_FLOOR_SPOT], [0.5, "#ffffff", _C.CUTOUT_PLAIN_FLOOR_SPOT * 0.4],
                              [1, "#ffffff", 0.0]]})
        gap = _C.CUTOUT_PLAIN_BOARD_SPACING * W
        n0, n1 = int(math.floor((X0 - fx) / gap)) - 2, int(math.ceil((X0 + SW - fx) / gap)) + 2
        seams = " ".join(f"M {fx + i * gap:.1f} {g:.1f} L {fx + i * gap * 1.9:.1f} {H:.1f}" for i in range(n0, n1 + 1))
        els.append({"type": "path", "d": seams, "stroke": "text", "stroke_width": 1.5 * min(W, H) / 720.0,
                    "opacity": _C.CUTOUT_PLAIN_BOARDS})
        els.append({"type": "gradient", "x": X0, "y": g, "w": SW, "h": H - g,
                    "stops": [[0, "#000000", 0.0], [1, "#000000", 0.16]]})
        els.append({"type": "noise", "x": X0, "y": 0, "w": SW, "h": H, "amount": _C.CUTOUT_PLAIN_POOL_GRAIN,
                    "grain": 1.5, "fps": 0})
        els.append({"type": "line", "x": X0, "y": g, "x2": X0 + SW, "y2": g, "stroke": "border", "stroke_width": 2 * u})
    wind = _word(v, "scenery.wind", low.get("wind"), WINDS, "wind", 0, 4)
    wind = WINDS["breeze"] if wind is None else wind
    PW = getattr(stage, "plants_w", SW)
    grass = _scatter(v, "scenery.grass", low.get("grass"), AMOUNTS["some"] if green else 0, stage,
                     dict(_C.CUTOUT_GRASS_VARY))
    flowers = _scatter(v, "scenery.flowers", low.get("flowers"), {"meadow": 4, "park": 4, "forest": 2}.get(preset, 0),
                       stage, {"x": None, "y": 6 * u, "size": 0.15, "rotate": 0.0, "flip": True})
    n_grass = min(60, int(round(grass["n"] * PW / W)))
    n_flowers = min(20, int(round(flowers["n"] * PW / W)))
    # One ground plane: back plants stand at or above the furthest cast feet (never nearer than someone drawn
    # over them), front rows below the nearest feet (nearer than everyone they cover)  up to the hills' lowest
    # top (40u), so a cast line set further back with y keeps the back plants behind it (was 6u: any y above
    # the default line stood behind the grass, noted)
    back_y = max(g - 40 * u, min(g, lines.get("far", g)))
    big: List[float] = []
    if preset == "forest":
        tx0, PW_t = X0, SW
        given = low.get("trees")
        if isinstance(given, dict):
            given = {_snake(k): x for k, x in given.items()}.get("amount")
        n_all = int(round(trees["n"] * SW / W)) if given in (None, "") else trees["n"]
    else:
        tx0, PW_t, n_all = X0 + (SW - PW) / 2, PW, trees["n"]
    weights = [1.0 + 0.3 * r for r in range(tree_rows)]
    counts = [int(round(n_all * w / sum(weights))) for w in weights] if n_all else [0] * tree_rows
    for r in reversed(range(tree_rows)):
        n_r, y_r = counts[r], tree_ys[r]
        key = "tree" if r == 0 else f"tree{r}"
        nxt = tree_ys[r + 1] if r + 1 < tree_rows else y_r - (tree_ys[r - 1] - y_r if r else 0.0)
        room = (y_r - nxt) * _C.CUTOUT_TREE_ROW_JITTER_SHARE if tree_rows > 1 else float("inf")  # rows never swap
        row: List[Dict[str, Any]] = []
        kinds = sorted(range(n_r), key=lambda i_: _seed(key, trees["seed"], "k", i_))
        kinds = {i_: tree_rigs[o % len(tree_rigs)] for o, i_ in enumerate(kinds)}
        for i, x in enumerate(_scatter_xs(trees, key, n_r, tx0 + 0.37 * r * PW_t / max(1, n_r), PW_t, 0.06)):
            j = _jitter(trees, key, i, 0.84 * PW_t / max(1, n_r))
            x += j["dx"] if trees["vary"].get("x") is not None else 0.0
            if not _in_area(trees, x):
                continue
            rig = kinds[i]
            y = y_r - min(j["dy"], room)
            px = real_px(rig) * tree_k * backdrop_factor(stage, y) * j["size"]
            most = engine_px(rig)
            if px > most:
                big.append(px / H)
                px = most
            row.append({"rig": rig, "x": x, "y": y, "layer": "back",
                        "size": px / (_C.CUTOUT_SCENERY_PLANT_PX[rig] * u), "amp": wind * 0.3,
                        "lean": 4.0 + j["lean"] / 0.4, "piece": "trees", "facing": -1 if j["flip"] else 1})
        plants.extend(sorted(row, key=lambda p_: p_["y"]))
    if big:
        v.notes.append(f"scenery trees: at real size they would be {max(big):.0f}x the frame height here; drawn as "
                       "large as the engine scales a drawing. trees.distance (\"middle\", \"far\" or metres), "
                       "tree_size or a bigger cast changes it")
    rows = _num(low.get("front_rows"))
    rows = 1 if rows is None else int(rows)
    if not 1 <= rows <= _C.CUTOUT_FRONT_ROWS_MAX:
        v.err("scenery.front_rows", f"1 to {_C.CUTOUT_FRONT_ROWS_MAX} rows of front grass")
        rows = 1
    k = _plant_scale(v, low.get("grass_size"), lines, stage, "grass", cm_of("grass"))
    k_flower = _plant_scale(v, None, lines, stage, "flower", cm_of("flower"))
    room = H - _C.CUTOUT_FRONT_ROW_ROOM * u
    dropped = 0
    gy_front = 10 * u if grass["vary"]["y"] is None else grass["vary"]["y"]
    gy_back = 4 * u if grass["vary"]["y"] is None else grass["vary"]["y"]

    half_tuft = 0.5 * _C.CUTOUT_SCENERY_PLANT_PX["grass"] * u * k

    def front_y(r: int, dy: float, x: float) -> Optional[float]:
        f0 = max(g, _near_at(lines, x - half_tuft, x + half_tuft, g)) + _C.CUTOUT_FRONT_ROW_GAP * u
        y = f0 + _C.CUTOUT_FRONT_ROW_STEP * (r - 1) * u + dy
        return y if y <= room else (min(room, f0) if r == 1 and f0 <= room else None)

    def tuft(key: str, i: int, n: int, x: float, front: bool, r: int, piece: str, grow: float) -> None:
        nonlocal dropped
        j = _jitter(grass, key, i, SW / max(1, n))
        x += j["dx"] if grass["vary"].get("x") is not None else 0.0
        if not _in_area(grass, x):
            return
        dy = (gy_front if front else gy_back) * _seed(key, grass["seed"], "y", i)
        y = front_y(r, dy, x) if front else back_y - dy
        if y is None:
            dropped += 1
            return
        plants.append({"rig": "grass", "x": x, "y": y, "layer": "front" if front else "back",
                       "size": j["size"] * grow * k * depth_factor(stage, y), "amp": wind,
                       "lean": 4.0 + j["lean"] / 0.4, "facing": -1 if j["flip"] else 1, "piece": piece})
    for i, x in enumerate(_scatter_xs(grass, "g", min(60, n_grass), X0, SW, 0.0)):
        front = i % 3 == 0
        tuft("g", i, n_grass, x, front, 1, "front_grass" if front else "back_grass", 1.0)
    for r in range(2, rows + 1):
        n_row = max(1, min(30, n_grass // 3 + 1))
        for i, x in enumerate(_scatter_xs(grass, f"g{r}", n_row, X0, SW, 0.0)):
            tuft(f"g{r}", i, n_row, x, True, r, f"front_grass_{r}", 1.0)
    if dropped:
        v.notes.append(f"scenery: {dropped} front grass tufts left out: there is no ground below the cast's nearest "
                       f"feet ({lines.get('near', g):.0f} px) inside the frame (front grass stands nearer than the "
                       "cast); raise the cast (a smaller y or ground) to have them")
    for i, x in enumerate(_scatter_xs(flowers, "fl", n_flowers, X0, SW, 0.05)):
        j = _jitter(flowers, "fl", i, 0.9 * SW / max(1, n_flowers))
        x += j["dx"] if flowers["vary"].get("x") is not None else 0.0
        if not _in_area(flowers, x):
            continue
        y = back_y - j["dy"]
        plants.append({"rig": "flower", "x": x, "y": y, "layer": "back",
                       "size": j["size"] * k_flower * depth_factor(stage, y), "amp": wind,
                       "lean": 4.0 + j["lean"] / 0.4, "facing": -1 if j["flip"] else 1, "piece": "flowers"})
    plants = _areas(v, low.get("areas"), plants, stage, lines)
    return _depth_layers(els), plants, bg


def _area_x(v: _V, path: str, val: Any, stage: Stage, lines: Dict[str, Any], what: str) -> Optional[float]:
    """px, "NN%" of the width, a position word, or a character id (where it stands at the start)."""
    if isinstance(val, str) and not _U.is_unit(val):
        cid = _snake(val)
        at = next((x for i, x, _y, _h in lines.get("track") or () if i == cid), None)
        if at is not None:
            return float(at)
    try:
        return float(_U.position(val, "x", (stage.W, stage.H), where=path)) if _U.is_unit(val) else float(val)
    except (_U.UnitError, TypeError, ValueError) as exc:
        ids = sorted({i for i, *_r in lines.get("track") or ()})
        v.err(path, str(exc) if isinstance(exc, _U.UnitError) else
              f'{what}: px, "NN%" of the width, a position word or a character id ({", ".join(ids) or "none"})')
        return None


def _areas(v: _V, raw: Any, plants: List[Dict[str, Any]], stage: Stage, lines: Dict[str, Any]
           ) -> List[Dict[str, Any]]:
    """Scenery areas [{at, width, plants, depth}]: every scenery plant (grass, flowers, trees, front rows) standing
    in the strip [at - width/2, at + width/2] is kept, thinned or doubled by the area's plants (open |
    sparse | thick, or {grass, flowers, trees: none | few | some | lots}); depth all | back
    | front picks which. Seeded (the same call draws the same); a note says what changed."""
    if raw in (None, "", []):
        return plants
    items = raw if isinstance(raw, list) else [raw]
    spans = []
    for i, a in enumerate(items):
        path = f"scenery.areas[{i}]"
        if not isinstance(a, dict):
            v.err(path, '{"at": "40%" | a character id, "width": "25%", "plants": "open" | "sparse" | "thick" | '
                        '{"grass": "lots", "trees": "none"}, "depth": "all" | "back" | "front"}')
            continue
        low = {_snake(k): x for k, x in a.items()}
        for k in low:
            if k not in _C.CUTOUT_AREA_KEYS:
                v.err(f"{path}.{k}", "unknown key; keys: " + ", ".join(_C.CUTOUT_AREA_KEYS)
                      + _close(k, _C.CUTOUT_AREA_KEYS))
        if low.get("at") is None or low.get("plants") is None:
            v.err(path, "at (where the strip is centred) and plants (what grows there) are both needed")
            continue
        x = _area_x(v, f"{path}.at", low["at"], stage, lines, "at")
        cid = _snake(low["at"]) if isinstance(low["at"], str) else ""
        body = next((2 * h for i_, _x, _y, h in lines.get("track") or () if i_ == cid), None)
        if low.get("width") is None:
            w = _C.CUTOUT_AREA_CAST_WIDTH * body if body else _C.CUTOUT_AREA_WIDTH * stage.W
        else:
            w = _area_x(v, f"{path}.width", low["width"], stage, lines, "width")
            if isinstance(low["width"], str) and _U.is_unit(low["width"]) and w is not None and \
                    str(low["width"]).strip().endswith("%"):
                w = float(str(low["width"]).strip()[:-1]) / 100.0 * stage.W
            if w is not None and w <= 0:
                v.err(f"{path}.width", "a width above 0 (px or \"NN%\" of the frame width)")
                w = None
        pl = low["plants"]
        if isinstance(pl, str) and _snake(pl) in _C.CUTOUT_AREA_PLANTS:
            f = _C.CUTOUT_AREA_PLANTS[_snake(pl)]
            fac = {"grass": f, "flowers": f, "trees": f}
        elif isinstance(pl, dict):
            fac = {}
            for k, val in {_snake(a_): b for a_, b in pl.items()}.items():
                if k not in ("grass", "flowers", "trees"):
                    v.err(f"{path}.plants.{k}", "grass, flowers or trees")
                elif _snake(val) not in _C.CUTOUT_AREA_AMOUNTS:
                    v.err(f"{path}.plants.{k}", " | ".join(_C.CUTOUT_AREA_AMOUNTS) + f", got {val!r}")
                else:
                    fac[k] = _C.CUTOUT_AREA_AMOUNTS[_snake(val)]
        else:
            v.err(f"{path}.plants", " | ".join(_C.CUTOUT_AREA_PLANTS) + ' or {"grass": "lots", "flowers": "few", '
                                    '"trees": "none"} (' + " | ".join(_C.CUTOUT_AREA_AMOUNTS) + ")")
            continue
        depth = _snake(low.get("depth") or "all")
        if depth not in _C.CUTOUT_AREA_DEPTHS:
            v.err(f"{path}.depth", " | ".join(_C.CUTOUT_AREA_DEPTHS) + f", got {low.get('depth')!r}")
            continue
        if x is None or w is None:
            continue
        x0, x1 = x - w / 2, x + w / 2
        if x1 < stage.x0 or x0 > stage.x1:
            v.err(f"{path}.at", f"the strip {x0:.0f}-{x1:.0f} px is outside the scenery ({stage.x0:.0f}-"
                                f"{stage.x1:.0f} px)")
            continue
        vary, seed = _vary_seed(v, path, low, stage, dict(_C.CUTOUT_GRASS_VARY))
        spans.append((i, x0, x1, fac, depth, pl, {"vary": vary, "seed": f"area{i}|{seed}"}))
    if not spans:
        return plants
    out: List[Dict[str, Any]] = []
    told = {i: [0, 0] for i, *_r in spans}
    for n, p in enumerate(plants):
        kind = _C.CUTOUT_AREA_PIECES.get(p.get("rig"), "trees")
        near = p.get("layer") == "front"
        hit = next((sp for sp in reversed(spans) if sp[1] <= p["x"] <= sp[2] and kind in sp[3]
                    and sp[4] in ("all", "front" if near else "back")), None)  # the last listed wins
        if hit is None or p.get("piece") == "cover":
            out.append(p)
            continue
        f = hit[3][kind]
        whole, part = int(f), f - int(f)
        copies = whole + (1 if _seed("area", n, p["x"]) < part else 0)
        if copies == 0:
            told[hit[0]][0] += 1
        for c in range(copies):
            if c == 0:
                out.append(p)
                continue
            j = _jitter(hit[6], f"c{c}", n, (hit[2] - hit[1]) / max(1.0, f * 3))
            out.append({**p, "x": min(hit[2], max(hit[1], p["x"] + 2 * j["dx"])), "size": p["size"] * j["size"],
                        "facing": -1 if j["flip"] else 1})
            told[hit[0]][1] += 1
    for i, x0, x1, _fac, depth, pl, _sp in spans:
        rm, add = told[i]
        what = pl if isinstance(pl, str) else ", ".join(f"{k} {val}" for k, val in pl.items())
        v.notes.append(f"scenery areas[{i}] {x0:.0f}-{x1:.0f} px ({depth}): {what}: {rm} plants left out, "
                       f"{add} added")
    out.sort(key=lambda p_: 0 if p_.get("piece") == "trees" else 1)
    return out


def _depth_layers(els: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Scenery in named groups at their depths (CUTOUT_SCENERY_DEPTHS): the follow camera gives parallax (hills
    slower than the grass) and depth_of_field focuses by id."""
    out: List[Dict[str, Any]] = []
    for k, e in enumerate(els):
        layer = e.pop("_layer", None)
        if layer is None:
            e.setdefault("id", f"ground-{k}")
            out.append(e)
        elif out and out[-1].get("id") == layer:
            out[-1]["children"].append(e)
        else:
            out.append({"type": "group", "id": layer, "depth": _C.CUTOUT_SCENERY_DEPTHS[layer], "children": [e]})
    return out


def _bool(v: Any, default: bool, chk: Optional["_V"] = None, path: str = "") -> bool:
    """true / false (yes / no / on / off / 1 / 0); anything else: an error on ``chk``, the default."""
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and v in (0, 1):
        return bool(v)
    word = _snake(v)
    if word in ("true", "yes", "on", "1"):
        return True
    if word in ("false", "no", "off", "0"):
        return False
    if chk is not None:
        chk.err(path, f"true or false, got {v!r}" + _close(word, ("true", "false")))
    return default


# ── named layers ──────────────────────────────────────────────────────────

_PLACE = ("layer", "above", "below", "front", "back")


def _place_of(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    return {_snake(k): x for k, x in raw.items() if _snake(k) in _PLACE and x not in (None, "")}


def _attach_z(raw: Any) -> Any:
    """The z of a piece's attach ``at [dx, dy, z]`` (first event), None without one."""
    if not isinstance(raw, dict):
        return None
    att = next((x for k, x in raw.items() if _snake(k) == "attach"), None)
    first = att[0] if isinstance(att, list) and att else att
    if not isinstance(first, dict):
        return None
    at = next((x for k, x in first.items() if _snake(k) in ("at", "offset")), None)
    return at[2] if isinstance(at, (list, tuple)) and len(at) == 3 else None


def wants_layers(low: Dict[str, Any]) -> bool:
    """True when a cutout uses layers / layer / above / below / front / back anywhere (else the old stacking)."""
    if low.get("layers") not in (None, "", []):
        return True
    for key in ("characters", "elements_back", "elements_front"):
        if isinstance(low.get(key), list) and any(_place_of(c) for c in low[key]):
            return True
    sc = low.get("scenery")
    if isinstance(sc, dict) and any(_snake(k) == "layer" for k in sc):
        return True
    for key in ("characters", "elements_back", "elements_front"):
        if isinstance(low.get(key), list) and any(isinstance(c, dict) and (
                c.get("z") not in (None, "") or isinstance(c.get("at"), list) and len(c["at"]) == 3
                or _attach_z(c) is not None) for c in low[key]):
            return True
    for b in low.get("beats") if isinstance(low.get("beats"), list) else []:
        if isinstance(b, dict) and (b.get("z") not in (None, "") or isinstance(b.get("to"), (list, tuple))
                                    and len(b["to"]) == 3):
            return True
        pl = _place_of(b)
        if pl and not (set(pl) == {"layer"} and _snake(pl["layer"]) == "add"):
            return True
    return False


def _unplaced(e: Dict[str, Any]) -> Dict[str, Any]:
    return {k: x for k, x in e.items() if _snake(k) not in _PLACE}


def _scenery_places(v: _V, raw: Any) -> Dict[str, Dict[str, Any]]:
    """scenery.layer: "<layer>" (every piece) or {piece: "<layer>" | {layer, above, below, front, back}}."""
    pieces = tuple(_C.CUTOUT_SCENERY_PIECES)
    sl = next((x for k, x in raw.items() if _snake(k) == "layer"), None) if isinstance(raw, dict) else None
    if sl in (None, ""):
        return {}
    if isinstance(sl, str):
        return {p: {"layer": sl} for p in pieces}
    if not isinstance(sl, dict):
        v.err("scenery.layer", f'a layer name, or {{piece: layer}} with pieces {", ".join(pieces)}, e.g. '
              '{"trees": "far", "front_grass": "foreground"}')
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for k, x in sl.items():
        pk = _snake(k)
        if pk not in pieces:
            v.err(f"scenery.layer.{k}", f"pieces: {', '.join(pieces)}" + _close(pk, pieces))
            continue
        if isinstance(x, str):
            out[pk] = {"layer": x}
        elif isinstance(x, dict):
            bad = [q for q in x if _snake(q) not in _PLACE]
            for q in bad:
                v.err(f"scenery.layer.{k}.{q}", f"keys: {', '.join(_PLACE)}" + _close(_snake(q), _PLACE))
            out[pk] = _place_of(x)
        else:
            v.err(f"scenery.layer.{k}", 'a layer name or {"layer": "far", "above": "<id>"}')
    return out


def _suffix_ids(e: Any, suf: str) -> Any:
    if isinstance(e, list):
        return [_suffix_ids(x, suf) for x in e]
    if not isinstance(e, dict):
        return e
    out = {k: _suffix_ids(x, suf) if k == "children" else x for k, x in e.items()}
    if out.get("id"):
        out["id"] = f"{out['id']}{suf}"
    return out


_PIECE = "_piece_"
_GROUND = "_ground"
_GROUND_FRONT = "_ground_front"
_PIECE_SPAN = "__s"


def _piece(cid: str, els: List[Dict[str, Any]]) -> Dict[str, Any]:
    """A character's elements as one group, so z (and "ground": its feet) sorts the character as one piece and its
    own part order stays as drawn."""
    return {"type": "group", "id": f"{_PIECE}{cid}", "children": els}


def _with_z(e: Dict[str, Any], z: Any, keys: Optional[List[Tuple[float, float]]]) -> Dict[str, Any]:
    """A piece's z (number | "ground") and its beat z keys (step from each beat start)."""
    if z is None and not keys:
        return e
    if not keys:
        return {**e, "z": z}
    z0 = z if isinstance(z, (int, float)) else 0.0
    track = [[0.0, z0, "step"]] + [[round(t, 4), zz, "step"] for t, zz in sorted(keys)]
    if track[1][0] <= 1e-9:
        track = track[1:]
    anim = dict(e.get("animate") or {})
    anim["z"] = track
    return {**{k: x for k, x in e.items() if k != "z"}, "animate": anim}


def _covers(v: _V, low: Dict[str, Any], chars: Dict[str, "Char"], stage: Stage, lib: Lib,
            plants: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Each character's cover asks parsed onto it (ch.cover, measured by the report) and placed as world-fixed
    scenery plants just nearer than it (cover.place)."""
    from src.gallery.visuals import cover as CV
    out: List[Dict[str, Any]] = []
    rows = low.get("characters") if isinstance(low.get("characters"), list) else []
    end = max([c.end() for c in chars.values()] or [0.0])
    amps = [p.get("amp", 1.0) for p in plants if p.get("rig") == "grass"]
    wind = sum(amps) / len(amps) if amps else 1.0
    for i, raw in enumerate(rows):
        if not isinstance(raw, dict):
            continue
        rl = {_snake(k): x for k, x in raw.items()}
        ch = chars.get(_snake(rl.get("id") or ""))
        if ch is None or "cover" not in rl:
            continue
        dflt = {**_C.CUTOUT_GRASS_VARY, "y": _C.CUTOUT_COVER_DEPTH_SPREAD * _C.CUTOUT_FRONT_ROW_GAP * stage.unit}
        ch.cover = CV.parse(v, f"characters[{i}].cover", rl["cover"], ch, lib,
                            lambda path, lw: _vary_seed(v, path, lw, stage, dflt))
        out += CV.place(ch, ch.cover, stage, lib, end, wind, depth_factor, _scatter_xs, _jitter)
    return out


def _stack_refs(low: Dict[str, Any]) -> set:
    """Ids an above / below in the call names (characters, elements, beats, scenery)."""
    out = set()
    rows = [x for key in ("characters", "elements_back", "elements_front", "beats")
            for x in (low.get(key) if isinstance(low.get(key), list) else [])]
    sl = next((x for k, x in low["scenery"].items() if _snake(k) == "layer"), None) \
        if isinstance(low.get("scenery"), dict) else None
    rows += [x for x in sl.values() if isinstance(x, dict)] if isinstance(sl, dict) else []
    for r in rows:
        for q, x in _place_of(r).items():
            if q in ("above", "below") and isinstance(x, str):
                out.add(_snake(x))
    known = {_snake(c.get("id")) for c in low.get("characters") or [] if isinstance(c, dict) and c.get("id")}
    known |= set(_C.CUTOUT_SCENERY_PIECES)
    import difflib
    for ref in list(out - known):
        out |= set(difflib.get_close_matches(ref, sorted(known), n=1))
    return out


def _ground_member(ch: "Char") -> bool:
    """With named layers, a character the ground line orders (no z, layer / above / below / front / back, beat
    restack, far backdrop or worn-behind place; an attached rider follows its carrier)."""
    return not (getattr(ch, "z", None) is not None or getattr(ch, "z_keys", None) or getattr(ch, "place", None)
                or getattr(ch, "restack", None) or getattr(ch, "backdrop", False)
                or getattr(ch, "behind_wearer", False))


def _ground_els(v: _V, movers: List["Char"], statics: List[Tuple[float, float, float, List[Dict[str, Any]], str, str]],
                char_els: Dict[str, List[Dict[str, Any]]], duration: float, stage: Stage
                ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Scenery plants and the cast in one ground-line order (DEPTH.ground_slots): the plants behind every mover as
    they are, the cast group (_cast: runs of plants a mover crosses as fixed-z groups, each mover at its
    slot with step z keys only when its place changes), then the plants nearer than every mover (front rows:
    their own nearer depth plane, parallax). -> (back + cast, front)."""
    order = sorted(range(len(statics)), key=lambda i: (statics[i][0], i))
    S = [statics[i] for i in order]
    carrier = {}
    for c in movers:
        tos = {e.get("to") for e in getattr(c, "attach_events", ()) or () if isinstance(e, dict)}
        if len(tos) == 1 and next(iter(tos)) in {m.id for m in movers}:
            carrier[c.id] = next(iter(tos))
    keys = {cid: ks for cid, ks in (getattr(v, "depth_keys", {}) or {}).items() if cid in {m.id for m in movers}}
    tracks, m = DEPTH.ground_slots([(y, x0, x1) for y, x0, x1, *_r in S], movers, keys, duration, stage.unit,
                                   carrier)
    if m > 1:
        v.notes.append(f"draw order: scenery plants are ordered against the cast in groups of {m} (a fixed SVG has "
                       f"at most {_C.VISUAL_VECTOR_Z_EXTRA_COPIES} extra copies for a changing order)")
    used = sorted({sl for tr in tracks.values() for _t, sl in tr}) or [
        next((i for i, st in enumerate(S) if st[5] == "front"), len(S))]
    lo, hi = used[0], used[-1]
    lead = [e for st in S[:lo] for e in st[3]]
    trail_plain: List[Dict[str, Any]] = []
    trail_front: List[Dict[str, Any]] = []
    for st in S[hi:]:
        (trail_front if st[5] == "front" or trail_front else trail_plain).extend(st[3])
    trail = trail_plain + ([{"type": "group", "id": "front", "depth": _C.CUTOUT_SCENERY_DEPTHS["front"],
                             "children": trail_front}] if trail_front else [])
    moving = any(len(tr) > 1 for tr in tracks.values()) or bool(keys)
    bounds = used + [hi]
    chunks = [(a, S[a:b]) for a, b in zip(bounds, bounds[1:]) if b > a]
    if not moving:
        at = {c.id: tracks[c.id][0][1] if tracks.get(c.id) else lo for c in movers}
        mid: List[Dict[str, Any]] = []
        for a, ch_ in chunks:
            mid += [e for c in movers if at[c.id] == a for e in char_els.get(c.id, [])]
            mid += [e for st in ch_ for e in st[3]]
        mid += [e for c in movers if at[c.id] == hi for e in char_els.get(c.id, [])]
        return lead + mid, trail
    step_t = sorted({0.0} | {t for tr in tracks.values() for t, _s in tr} | {t for ks in keys.values() for t, _z in ks})
    mid = [{"type": "group", "z": 2 * a, "children": [e for st in ch_ for e in st[3]]} for a, ch_ in chunks]
    for c in movers:
        zk: List[Tuple[float, float]] = []
        for t in step_t:
            sl = next((s_ for tt, s_ in reversed(tracks.get(c.id) or []) if tt <= t + 1e-9), lo)
            rank = [o.id for o in DEPTH._rank_at(movers, keys, t)].index(c.id)
            z = round(2 * sl - 1 + rank * _C.CUTOUT_GROUND_RANK_Z, 6)
            if not zk or zk[-1][1] != z:
                zk.append((t, z))
        mid.append({**_with_z(_piece(c.id, char_els.get(c.id, [])), zk[0][1], zk[1:] or None),
                    "_ground_order": "rank"})
    return lead + [{"type": "group", "id": "_cast", "children": mid}], trail


def _layered_scene(v: _V, v_recipe, low: Dict[str, Any], chars: Dict[str, Char], backdrop: List[Dict[str, Any]],
                   piece_els: Dict[str, List[Dict[str, Any]]], char_els: Dict[str, List[Dict[str, Any]]],
                   raw_back: List[Dict[str, Any]], els_back: List[Dict[str, Any]],
                   raw_front: List[Dict[str, Any]], els_front: List[Dict[str, Any]],
                   caps: List[Dict[str, Any]], ground: Optional[Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]] = None
                   ) -> List[Dict[str, Any]]:
    """Every piece tagged with its layer, in stacking order; the declared layers go to the scene (layering.expand
    draws them: order, hidden, opacity / blur / blend / effects, depth parallax). Without keys a piece keeps
    today's place: backdrop, elements_back, trees, back grass, flowers in background; the cast (cast order)
    in midground; front grass, elements_front in foreground; captions on top. Attached pieces without keys sit
    right over (elements_back: under) what carries them. A beat's layer / above / below / front / back
    restacks its character from the beat start (one copy per placement, shown in its time span)."""
    from src.gallery.visuals import layering as LY
    errs: List[str] = []
    raw_layers = low.get("layers")
    if raw_layers in (None, ""):
        raw_layers = []
    if not isinstance(raw_layers, list):
        v.err("layers", '[{"name": "far", "depth": 2}, {"name": "mist", "opacity": 0.5}] (back to front)')
        raw_layers = []
    if len(raw_layers) > _C.LAYER_MAX:
        v.err("layers", f"{len(raw_layers)} layers; at most {_C.LAYER_MAX}")
        raw_layers = raw_layers[:_C.LAYER_MAX]
    declared, opts, _nested = LY.parse_layers(raw_layers, errs, allow_elements=False)
    names = LY.order(declared)
    items: List[Dict[str, Any]] = []
    groups: List[List[Dict[str, Any]]] = []
    scen = _scenery_places(v, low.get("scenery"))

    def add(iid: Optional[str], place: Dict[str, Any], default: str, where: str, els: List[Dict[str, Any]],
            z: Any = None, z_keys: Optional[List[Tuple[float, float]]] = None):
        lay = place.get("layer")
        items.append({"id": iid, "layer": LY.clean_name(lay) if lay not in (None, "") else None,
                      "above": place.get("above"), "below": place.get("below"), "front": place.get("front"),
                      "back": place.get("back"), "default": default, "where": where,
                      "z": z if isinstance(z, (int, float)) and not z_keys else None, "_z": z, "_zk": z_keys})
        groups.append(els)

    merged = getattr(v, "ground_ids", set()) if ground is not None else set()
    ground_mid, ground_front = ground if ground is not None else ([], [])

    def piece(name: str, els: List[Dict[str, Any]]):
        if els and name not in merged:
            add(name, scen.get(name, {}), _C.CUTOUT_SCENERY_PIECES[name], f"scenery {name}", els)

    def ground_item():
        if ground_mid:
            add(_GROUND, {}, _C.LAYER_DEFAULT, "the ground-ordered cast and scenery", ground_mid)

    def carrier(raw: Dict[str, Any]) -> Optional[str]:
        att = next((x for k, x in raw.items() if _snake(k) == "attach"), None)
        first = att[0] if isinstance(att, list) and att else att
        to = _snake((first.get("to") or first.get("id") or first.get("who") or "") if isinstance(first, dict)
                    else first or "")
        return to if to in chars else None

    def element(raw: Dict[str, Any], el: Dict[str, Any], default: str, where: str, side: str):
        place = _place_of(raw)
        to = carrier(raw)
        if not place and to:
            place = {side: to}
        z_raw = raw.get("z") if raw.get("z") not in (None, "") else _attach_z(raw)
        add(str(raw["id"]) if raw.get("id") not in (None, "") else None, place, default, where, [el],
            _z_value(v, where + ".z", z_raw))

    piece("backdrop", backdrop)
    order = list(getattr(v, "depth_order", None) or _draw_order(chars, low.get("beats")))
    order = [c for c in order if getattr(c, "backdrop", False) and not getattr(c, "place_given", False)] + \
        [c for c in order if not (getattr(c, "backdrop", False) and not getattr(c, "place_given", False))]
    n_far = sum(1 for c in order if getattr(c, "backdrop", False) and not getattr(c, "place_given", False))
    for j, (raw, el) in enumerate(zip(raw_back, els_back)):
        element(raw, el, "background", f"elements_back[{j}]", "below")
    for idx, ch in enumerate(order):
        if idx == n_far:
            for name in ("trees", "back_grass", "flowers"):
                piece(name, piece_els.get(name, []))
            ground_item()
        if ch.id in merged:
            continue
        els = char_els.get(ch.id) or []
        place = dict(getattr(ch, "place", {}))
        if not place and ch.attach_events:
            place = {"above": ch.attach_events[0]["to"]}
        spans = [(0.0, place, getattr(ch, "where", ch.id))] + sorted(getattr(ch, "restack", []),
                                                                     key=lambda r: r[0])
        for k, (t0, pl, where) in enumerate(spans):
            if len(spans) == 1:
                z, zk = getattr(ch, "z", None), getattr(ch, "z_keys", None) or (getattr(v, "depth_keys", {})
                                                                               .get(ch.id))
                piece_el = [_piece(ch.id, els)] if els else els
                if z == _C.VISUAL_Z_GROUND and not zk and els:
                    z, piece_el = None, [{**piece_el[0], "animate": {"z": DEPTH.ground_track(ch, v.duration)},
                                          "_ground_order": "feet"}]
                elif zk and not getattr(ch, "z_keys", None) and piece_el:
                    piece_el = [{**piece_el[0], "_ground_order": "rank"}]
                if getattr(ch, "backdrop", False) and piece_el and not getattr(ch, "z_keys", None):
                    piece_el = [{**piece_el[0], "depth": _C.CUTOUT_SCENERY_DEPTHS["backdrop"]}]
                add(ch.id, pl, _C.LAYER_DEFAULT, where, piece_el, z, zk)
                break
            t1 = spans[k + 1][0] if k + 1 < len(spans) else None
            keys = ([[0.0, 0.0, "step"], [round(t0, 4), 1.0, "step"]] if t0 > 1e-9 else [[0.0, 1.0, "step"]])
            if t1 is not None:
                keys.append([round(max(t1, t0), 4), 0.0, "step"])
            grp: Dict[str, Any] = {"type": "group", "opacity": keys[0][1],
                                   "id": f"{_PIECE}{ch.id}" + (f"{_PIECE_SPAN}{k}" if k else ""),
                                   "children": els if k == 0 else _suffix_ids(copy.deepcopy(els), f"_s{k}")}
            if len(keys) > 1:
                grp["animate"] = {"opacity": keys}
            if k > 0 and not pl.get("layer") and not any(pl.get(q) for q in ("above", "below")):
                pl = {**{q: x for q, x in getattr(ch, "place", {}).items() if q == "layer"}, **pl}
            add(ch.id if k == 0 else None, pl, _C.LAYER_DEFAULT, where, [grp], getattr(ch, "z", None),
                getattr(ch, "z_keys", None))
    if n_far >= len(order):
        for name in ("trees", "back_grass", "flowers"):
            piece(name, piece_els.get(name, []))
        ground_item()
    for r, name in enumerate(("front_grass", "front_grass_2", "front_grass_3"), 1):
        if piece_els.get(name) and name not in merged:
            piece(name, [{"type": "group", "id": "front" if r == 1 else f"front_{r}",
                          "depth": round(_C.CUTOUT_SCENERY_DEPTHS["front"] * r, 3), "children": piece_els[name]}])
    if ground_front:
        add(_GROUND_FRONT, {}, _C.CUTOUT_SCENERY_PIECES["front_grass"], "the scenery nearer than the cast",
            ground_front)
    for j, (raw, el) in enumerate(zip(raw_front, els_front)):
        element(raw, el, "foreground", f"elements_front[{j}]", "above")
    for c in caps:
        add(None, {}, _C.LAYER_NAMES[-1], "captions", [c])
    ids = {it["id"] for it in items if it["id"]}
    for it in items:
        for q in ("above", "below"):
            t = it.get(q)
            if t not in (None, "") and str(t) not in ids and _snake(t) in ids:
                it[q] = _snake(t)

    rows = LY.stack(items, names, errs, what="character, scenery piece or element")
    for e in errs:
        if len(v.errors) < 14:
            v.errors.append(e)
    if v.errors:
        v.errors.append("layers: " + ", ".join(names) + "; ids: " + (", ".join(sorted(ids)) or "(none)")
                        + " (animate_puppets about=cutout: layers)")
        return []
    out: List[Dict[str, Any]] = []
    for n in names:
        for i in rows.get(n, []):
            for e in groups[i]:
                e = {**e, "layer": n}
                e = _with_z(e, items[i].get("_z"), items[i].get("_zk"))
                if str(items[i]["id"] or "").startswith("front_grass") and "depth" in opts.get(n, {}):
                    e.pop("depth", None)  # the layer's own depth wins over the grass's built-in one
                out.append(e)
    v_recipe.scene_layers = [{"name": n, **{k: x for k, x in opts[n].items() if not k.startswith("_")}}
                             for n in declared]
    return out


# ── entry ─────────────────────────────────────────────────────────────────

def _dark_theme(name: Any) -> bool:
    try:
        from src.gallery.visuals.theme import hex_rgb, palette
        r, g, b = hex_rgb(palette(str(name or "dark")).bg)
    except Exception:
        return True
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0 < 0.5


def _ground_share(v: _V, raw: Any, W: float, H: float) -> Optional[float]:
    """The ground line as a share of the height from low / middle / high, px, "NN%" or the y words (a bare 0-1
    number is px: noted); held to CUTOUT_GROUND_RANGE."""
    if raw in (None, ""):
        return None
    if isinstance(raw, str) and _snake(raw) in GROUNDS:
        return GROUNDS[_snake(raw)]
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and 0 < raw < 1:
        v.err("ground", f'{raw:g} is {raw:g} px (a number is px); for a share of the height write "{raw * 100:g}%"')
        return None
    try:
        px = _U.position(raw, "y", (W, H), where="ground")
    except _U.UnitError:
        v.err("ground", f"one of {', '.join(GROUNDS)}, px, \"NN%\" of the height or a y word (top_edge, top, "
                        "middle, bottom, bottom_edge)" + _close(_snake(raw), tuple(GROUNDS) + tuple(_U.WORDS_Y)))
        return None
    lo, hi = _C.CUTOUT_GROUND_RANGE
    share = px / H if H else 0.0
    if not lo <= share <= hi:
        v.err("ground", f"{raw!r} is {share * 100:.0f}% of the height; the ground line goes from {lo * 100:g}% to "
                        f"{hi * 100:g}% (or low, middle, high)")
        return None
    return share


def build(v_recipe, fr) -> Tuple[List[Dict[str, Any]], float]:
    """recipes.py builder: (elements, duration). ``v_recipe`` = recipes._V (fields, errors, notes, images)."""
    _DARK_GROUND.set(_dark_theme(fr.get("theme")))
    v = _V()
    v.frame = (float(fr["width"]), float(fr["height"]))
    low = v_recipe.low
    for k in ("characters", "beats", "scenery", "ground", "elements_back", "elements_front", "library",
              "image_sizes", "shadows", "shadow", "captions", "layers", "fit", "end_hold", "perspective"):
        v_recipe.used.add(k)
    for k in low:
        if k in _MISPLACED_TOP:
            _unknown(v, "", k, _MISPLACED_TOP, ())
    fit_s = _fit_of(v, low)
    hold_s = _hold_of(v, low)
    cap_mode = _captions_mode(v, low.get("captions"))
    lib = Lib(low.get("library"))
    v_recipe.used.update({"markers", "audio", "snap", "sounds", "camera", "finish"})
    layered = wants_layers(low)
    from src.gallery.visuals import soundsync
    for key in ("beats", "characters", "elements_back", "elements_front"):
        if soundsync.has_refs(low.get(key)):
            try:
                low = {**low, key: soundsync.resolve_times(low.get(key), soundsync.collect(low), key)}
            except ValueError as exc:
                v_recipe.err(key, str(exc))
                return [], 1.0
    low = _snap_beats(v_recipe, low)
    W, H = fr["width"], fr["height"]
    gr = _ground_share(v, low.get("ground"), W, H)
    plain = low.get("scenery") in (None, "") or _snake(low.get("scenery")) == "plain" or (
        isinstance(low.get("scenery"), dict) and _snake(low["scenery"].get("preset") or "") == "plain")
    if gr is None and plain:
        gr = _C.CUTOUT_PLAIN_GROUND if W >= H else _C.CUTOUT_PLAIN_GROUND_PORTRAIT
    from src.gallery.visuals import interiors as IN
    if gr is None and IN.wants(low):
        gr = _C.INTERIOR_GROUND
    stage = Stage(W, H, H * (gr if gr is not None else GROUNDS["middle"]))
    stage.fps = float(fr.get("fps") or fr.get("fps_default") or _C.VISUAL_SCENE_DEFAULT_FPS)
    stage.tempo = 1.0
    stage.perspective = _perspective_of(v, low)
    if IN.wants(low):
        stage.perspective = IN.perspective_of(v, low, stage.perspective)
    staged = getattr(v_recipe, "staged", None)
    auto = not (isinstance(staged, dict) and staged.get("camera") not in (None, False, "", {}, "none"))
    _chase_camera(v_recipe, low)
    if _follows_chase(v_recipe, low):
        ext = _C.CUTOUT_FOLLOW_WORLD * W
        stage.x0, stage.x1 = -ext, W + ext
    elif _frames_close(v_recipe):
        ext = _C.CUTOUT_FRAMED_WORLD * W
        stage.x0, stage.x1 = -ext, W + ext
        stage.plants_w = W
    if fit_s:
        _fit_tempo(v, low, lib, stage, auto, fit_s)
    chars = _cast(v, low, lib, stage, auto=auto)
    layered = layered or any(getattr(c, "behind_wearer", False) for c in chars.values())
    layered = layered or any(getattr(c, "backdrop", False) for c in chars.values())
    if not auto and any(not getattr(c, "size_given", False) for c in chars.values()
                        if c.rig.get("kind") not in ("plant", "object")):
        v.notes.append("sizes: the call has a camera, so the camera framing sets how big the characters look (no "
                       "auto framing); give a scale (or leave camera out) to choose")
    _face_approachers(v, low, chars)
    _face_ensemble(v, low, lib, chars)
    _beats(v, low, lib, chars, stage)
    layered = layered or any(getattr(c, "restack", None) or getattr(c, "z_keys", None) for c in chars.values())
    _aim_beats(v, chars, lib)
    _starts_inside(chars, stage)
    _walk_on(v, chars, stage)
    _pair_follow(v_recipe, low, chars)
    _spacing(chars, stage)
    pan = _travel_camera(v, v_recipe, chars, stage)
    stage.focus = W / 2 + pan
    if not pan:
        stay = [c for c in chars.values() if c.rig.get("kind") not in ("plant", "object")
                and not getattr(c, "walked_out", False)]
        if stay:
            lo, hi = _group_span(stay, max(c.end() for c in stay))
            stage.focus = max(0.35 * W, min(0.65 * W, (lo + hi) / 2))
    stage.backdrop = fr.get("background")
    styles = [str((c.rig.get("asset") or {}).get("style") or "") for c in chars.values()]
    styles = [x for x in styles if x]
    plant_style = cast_art_style(None, low) or (max(set(styles), key=styles.count) if styles else None)
    stage.art_style = plant_style
    back, plants, bg = _scenery(v, low.get("scenery"), stage, lib, _cast_lines(chars, stage))
    plants += _covers(v, low, chars, stage, lib, plants)
    v_recipe.tie_ids = list(chars)
    plant_chars: List[Tuple[str, Char]] = []
    for i, pl in enumerate(plants):
        rig, _e = lib.rig(pl["rig"], plant_style)
        if rig is None:
            continue
        if pl.get("room"):
            plant_chars.append((pl["layer"], IN.item_char(pl, rig, i, stage, v)))
            continue
        x0, py0, x1, py1 = R.bounds(rig)
        fit = _C.CUTOUT_SCENERY_PLANT_PX.get(pl["rig"], py1 - py0) / max(1.0, py1 - py0)
        pc = Char(f"{pl['rig']}{i}", rig, k=stage.unit * pl.get("size", 1.0) * fit, x=pl["x"],
                  y=pl.get("y", stage.ground), facing=pl.get("facing", 1),
                  shadow=False, blink=False, rest="sway", params={"amp": pl.get("amp", 1.0), "lean": pl.get("lean", 4.0)},
                  piece=pl.get("piece"))
        plant_chars.append((pl["layer"], pc))
    back = _pixel_scenery(chars, plant_chars, back)
    _dust_colours(chars, back, stage)
    v_recipe.scenery_ids = [pc.id for _l, pc in plant_chars] + [str(e.get("id")) for e in back
                                                                 if isinstance(e, dict) and e.get("id")]
    for e in v.errors:
        v_recipe.errors.append(e)
    if v.errors:
        return [], 1.0
    main_end = max([c.end() for c in chars.values()] or [0.0])
    v_recipe.main_end = main_end
    for c in chars.values():
        acts = [s for s in c.segs if not s.additive and not s.idle]
        gone = not (-c.body * 0.5 < c.pos_at(c.end())[0] < W + c.body * 0.5)
        running = any(s.t0 < c.end() - 1e-3 and s.t1 > c.end() + _C.CUTOUT_END_WAIT_NOTE_SECONDS
                      for o in chars.values() if o is not c for s in o.segs if not s.additive and not s.idle)
        if acts and main_end - c.end() > _C.CUTOUT_END_WAIT_NOTE_SECONDS and not gone and running:
            last = max(chars.values(), key=lambda o: o.end())
            if c.rig.get("kind") in ("object", "plant"):  # Props do not breathe
                v.notes.append(f"{c.id} stops {main_end - c.end():.1f}s before the end while {last.id} finishes; give "
                               f'its beat a longer length (seconds, or "very_long") or "rest": "<its motion>" to '
                               "keep it moving")
                continue
            doing = "it breathes and looks round" if c.rest == "idle" else f"it plays its rest {c.rest}"
            v.notes.append(f"{c.id} stands {main_end - c.end():.1f}s at the end while {last.id} finishes ({doing}); give {c.id} a slower speed or a longer length, start it later, or "
                           f"give {last.id} speed fast")
    d_raw = fit_s or _num(low.get("duration"))
    layer_end = max([s.t1 for c in chars.values() for s in c.segs if s.additive and getattr(s, "fixed", False)
                     and getattr(s, "where", None)] or [0.0])
    duration = d_raw if d_raw else max(2.0, max(main_end, layer_end) + hold_s)
    acted = max([s.t1 for c in chars.values() for s in c.segs if not s.additive and not s.idle
                 and not getattr(s, "reaction", False)] or [0.0])
    read = max([t0 + _read_seconds(text) for c in chars.values() for t0, _t1, text, _s in getattr(c, "said", [])]
               + [ln.t1 for ln in getattr(v, "narration", [])] or [0.0])
    if fit_s:  # Fit is the clip's length; never stretched
        if acted > fit_s + _C.CUTOUT_DURATION_SLACK:  # P8: the asked fit cannot be met -> error
            v.err("fit", f"{fit_s:g}s: the beats need {acted:.1f}s even at {stage.tempo:.2f}x their pace (the most "
                         f"fit speeds up is {_C.CUTOUT_FIT_RANGE[1]:g}x); drop a beat, give a longer fit, or give "
                         f"duration: {fit_s:g} to keep the pace and cut the beats at the end")
        elif abs(stage.tempo - 1.0) > 0.01:
            v.notes.append(f"fit {fit_s:g}s: beat timings x{1 / stage.tempo:.2f} ({'faster' if stage.tempo > 1 else 'slower'}"
                           f"; the beats end at {acted:.1f}s)")
    elif d_raw and acted > 0 and d_raw - _C.CUTOUT_LAND_SETTLE_SECONDS < max(acted, read - 0.2) < d_raw + _C.CUTOUT_DURATION_RUN_ON_SECONDS:
        duration = round(max(acted + _C.CUTOUT_LAND_SETTLE_SECONDS, read + 0.2, d_raw), 3)
        if duration > d_raw + 1e-3:
            v_recipe.low["duration"] = duration
            v_recipe.duration_noted = True
            if getattr(v_recipe, "board", False):
                v.notes.append(f"the clip runs {duration:.1f}s: the panels' {d_raw:g}s plus "
                               f"{duration - d_raw:.1f}s for the last act to settle")
            else:
                v.notes.append(f"duration {d_raw:g}s is shorter than the beats need ({duration:.1f}s with the last "
                               f"move settled and the last caption read): the clip runs {duration:.1f}s. To keep "
                               f"{d_raw:g}s give fit: {d_raw:g} instead (scales the beat timings to fit)")
    elif d_raw and acted >= d_raw + _C.CUTOUT_DURATION_RUN_ON_SECONDS:
        v.notes.append(f"duration {d_raw:g}s cuts the beats (they run to {acted:.1f}s; see the beat table); fit: "
                       f"{d_raw:g} scales them to fit instead, or give a longer duration")
    if not d_raw and main_end > 0:
        duration = max(duration, round(read + 0.2, 3))
        from src.gallery.visuals import rig_still as _RS0
        if low.get("end_hold") in (None, "") and not _RS0.wants(low):
            v.notes.append(f"ends {hold_s:g}s after the last beat ({duration:.1f}s); give end_hold (seconds) to hold "
                           "longer, or fit to set the length")
    from src import constants as K
    duration = min(duration, K.VISUAL_SCENE_MAX_DURATION)
    fps = fr["fps"] or fr["fps_default"]
    cap = max(1.0, math.floor(K.VISUAL_SCENE_MAX_FRAMES / max(duration, 0.1)))
    if float(fps) > cap:
        if fr["fps"]:
            v.err("fps", f"{float(fps):g} fps for {duration:g}s is over {K.VISUAL_SCENE_MAX_FRAMES} frames; at most "
                         f"{cap:g} fps for this length, or a shorter clip")
        else:
            v.notes.append(f"default fps {float(fps):g} lowered to {cap:g} to stay within "
                           f"{K.VISUAL_SCENE_MAX_FRAMES} frames for {duration:g}s")
    fps = max(1.0, min(float(fps), cap))
    fr["fps"] = fps
    duration = round(max(1, round(duration * fps)) / fps, 4)
    for c in chars.values():
        main = [s for s in c.segs if not s.additive]
        last = max(main, key=lambda s: s.t0) if main else None
        if last is not None and last.clip.get("kind") == "cycle" and not last.moves and not getattr(last, "fixed", False) \
                and not last.idle and last.clip.get("name") not in ("idle", "sway") and duration > last.t1:
            last.t1 = duration
    n = max(2, int(round(duration * fps)) + 1)
    times = [round(min(duration, i / fps), 4) for i in range(n)]
    allc = list(chars.values()) + [pc for _l, pc in plant_chars]
    _fill_rest({c.id: c for c in allc}, lib, duration, v)
    _auto_layers(chars, lib, duration)
    from src.gallery.visuals import rig_still as _RS
    if not _RS.wants(low):
        _held_life(chars, lib, duration)
    for e in v.errors:
        v_recipe.errors.append(e)
    if v.errors:
        return [], 1.0
    _face_tracks(v, chars, duration, still=_RS.wants(low))
    for e in v.errors:
        v_recipe.errors.append(e)
    if v.errors:
        return [], 1.0
    _depth_strides(chars, stage)
    _cut_fx(chars, duration)
    images = v_recipe.images
    sizes = low.get("image_sizes") or {}
    image_key = _image_keyer(images, sizes)
    out_back, out_main, out_front = [], [], []
    piece_els: Dict[str, List[Dict[str, Any]]] = {}
    char_els: Dict[str, List[Dict[str, Any]]] = {}
    statics: List[Tuple[float, float, float, List[Dict[str, Any]], str, str]] = []
    for layer, pc in sorted(plant_chars, key=lambda lp: lp[1].y):
        plant_times = times[::2] + ([times[-1]] if (len(times) - 1) % 2 else [])
        els = _emit(pc, _frames(pc, plant_times, 2.0 / fps), plant_times, images, image_key)
        if getattr(pc, "wall_affine", None):
            from src.gallery.visuals import interiors as IN
            els = IN.on_wall(els, pc.x, pc.y, pc.wall_affine)
        (out_front if layer == "front" else out_back).extend(els)
        name = getattr(pc, "piece", None) or ("front_grass" if layer == "front" else "trees")
        piece_els.setdefault(name, []).extend(els)
        statics.append((getattr(pc, "ground_y", pc.y), pc.x - pc.body / 2, pc.x + pc.body / 2, els, name, layer))
    all_frames, loop = all_frames_of(chars, times, 1.0 / fps)
    if loop:
        v_recipe.err("attach", f"attach goes round in a loop ({loop}); something has to stand on its own")
        return [], 1.0
    from src.gallery.visuals import pose_read as _PR
    carried = {e.get("to") for c in chars.values() for e in c.attach_events}
    for ch in chars.values():
        try:
            ch.pose_fixes = _PR.fix(ch, all_frames[ch.id], times)
            if ch.pose_fixes and not ch.attach_events and ch.id not in carried:  # a turned arm lay on the ground
                _settle(ch, all_frames[ch.id], times, tilts=False)
        except Exception:  # noqa: BLE001
            import logging
            logging.getLogger(__name__).warning("pose_read fix failed for %s", ch.id, exc_info=True)
    try:
        _PR.fix_held(chars, all_frames, times)
        layered = layered or any(getattr(c, "restack", None) for c in chars.values())
    except Exception:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).warning("pose_read fix_held failed", exc_info=True)
    for ch in chars.values():
        for seg in ch.segs:
            kept = getattr(seg, "root_kept", 1.0)
            if kept < _C.CUTOUT_ROOT_KEPT_NOTE:
                v.notes.append(f"{getattr(seg, 'where', ch.id)}: {ch.id}'s {seg.clip.get('name')} goes only "
                               f"{kept:.0%} of the way down / over: its legs hold its feet no further (joint limits, "
                               "leg length)")
            us = getattr(seg, "undersampled", None)
            if us:
                v.notes.append(f"{getattr(seg, 'where', ch.id)}: {ch.id}'s {seg.clip.get('name')} steps {us[0]:.1f} "
                               f"cycles/s, {math.floor(us[1] * 10) / 10:.1f} frames a cycle at {fps:g} fps (under "
                               f"{_C.CUTOUT_CYCLE_MIN_SAMPLES}): the legs jump between frames; lower speed, raise fps "
                               "or give fit a longer length")
    # A rider and its carrier are ordered by the attach (never tie-noted)
    v_recipe.tie_pairs = sorted({tuple(sorted((c.id, str(e.get("to"))))) for c in chars.values()
                                 for e in c.attach_events if e.get("to") in chars}
                                | {tuple(sorted((c.id, str(other)))) for c in chars.values()
                                   for pl in (getattr(c, "place", None) or {},
                                              *(p for _t, p, _w in getattr(c, "restack", None) or ()))
                                   for k, other in pl.items()
                                   if k in ("above", "below") and isinstance(other, str)})
    # Who stands lower on screen is drawn in front (depth.plan; the call's own z wins)
    v.depth_order, v.depth_keys = DEPTH.plan(_draw_order(chars, low.get("beats")), duration, stage.unit)
    # a pair both ordered by the ground line is never tie-noted (plants and explicit z / places still are)
    v_recipe.tie_ground = [cid for cid, ch in chars.items() if not DEPTH.explicit(ch)]
    v.duration = duration
    for ch in v.depth_order:
        els = _emit(ch, all_frames[ch.id], times, images, image_key)
        turns = ch.turn_spans()
        if ch.fx or turns:
            shadow = [e for e in els[:1] if e.get("id") is None and ch.shadow]
            body = els[len(shadow):]
            for a, b, whose in turns:
                body = [{**_turn_group(whose, a, b, times), "children": body}]
            els = shadow + ([{"type": "group", "id": ch.id, "children": body, **ch.fx}] if ch.fx else body)
        if getattr(ch, "enter", None) or getattr(ch, "emphasis", None):
            els = _whole_moves(ch, els, v)
        deep = _depth_group(ch, chars, stage, times)
        if deep is not None:
            deep["children"][0]["children"][0]["children"] = els
            if not any(isinstance(e, dict) and e.get("id") == ch.id for e in els):
                deep["id"] = ch.id
            els = [deep]
        char_els[ch.id] = els
    _over_riders(v, chars, char_els, duration)
    for ch in chars.values():
        _track_note(v, ch, all_frames[ch.id])
    refs = _stack_refs(low) if layered else set()
    refs |= {_snake(x) for c in chars.values() for _t, pl, _w in getattr(c, "restack", None) or ()
             for q, x in pl.items() if q in ("above", "below") and isinstance(x, str)}  # an action's own steps
    kept = (set(_scenery_places(_V(), low.get("scenery"))) | refs) if layered else set()
    movers = [c for c in v.depth_order if not layered or (_ground_member(c) and c.id not in refs)]
    held = {e.get("to") for c in v.depth_order if c not in movers for e in c.attach_events or ()}
    movers = [c for c in movers if c.id not in held]
    while True:
        ids_ = {c.id for c in movers}
        keep_ = [c for c in movers if all(e.get("to") in ids_ for e in c.attach_events or ())]
        if len(keep_) == len(movers):
            break
        movers = keep_
    ground, ground_front = _ground_els(v, movers, [st for st in statics if st[4] not in kept], char_els, duration, stage)
    v.ground_ids = {c.id for c in movers} | {st[4] for st in statics if st[4] not in kept}
    raw_back = _raw_list(v_recipe, low.get("elements_back"), "elements_back")
    raw_front = _raw_list(v_recipe, low.get("elements_front"), "elements_front")
    orig_back, orig_front = raw_back, raw_front
    if layered:
        raw_back, raw_front = [_unplaced(e) for e in raw_back], [_unplaced(e) for e in raw_front]
    backdrop = list(back)
    extra_back = _attached_elements(v, list(raw_back), "elements_back", chars, all_frames, times)
    back = list(back) + extra_back
    front = _attached_elements(v, list(raw_front), "elements_front", chars, all_frames, times)
    extra_front = list(front)
    if v.errors:
        for e in v.errors:
            if e not in v_recipe.errors:
                v_recipe.errors.append(e)
        return [], 1.0
    caps = _captions(chars, W, H, duration, mode=cap_mode, frames=all_frames, times=times,
                     narration=getattr(v, "narration", []))
    front += caps
    if not caps and low.get("captions") not in (None, "", False) and cap_mode != "off":
        v.notes.append("captions: no beat has say, so nothing to caption")
    elif caps:
        from src.gallery.visuals.words import Explain
        v.notes.append(Explain("say lines have no voice here (no TTS in an animation): shown as "
                               + ("subtitles" if cap_mode == "subtitle" else "speech bubbles")
                               + " (captions / a beat's caption: bubble, subtitle or false); to hear them, edit_video with "
                               "a narration clip and the beat's line: <clip id>"))
    elif any(getattr(c, "said", None) for c in chars.values()):
        v.notes.append("say lines are silent (mouth only, captions off); to hear them, edit_video with a narration "
                       "clip and the beat's line: <clip id>")
    if fr["background"] in (None, "", "bg") and bg != "bg":
        fr["background"] = bg
    fr["loop"] = fr["loop"] if low.get("loop") is not None else False
    for n_ in v.notes:
        if n_ not in v_recipe.notes:
            v_recipe.notes.append(n_)
    v_recipe.summary = alt_summary(low, chars, lib, duration)
    v_recipe.alt_timed = True
    v_recipe.cast_phrase = _cast_names(chars)[1]
    v_recipe.says = _say_lines(low)
    _camera_times(v, v_recipe, chars, stage, bool(d_raw))
    if d_raw and isinstance(getattr(v_recipe, "staged", None), dict):
        v_recipe.staged["_duration_exact"] = True  # (a cut beat's later keys never lengthen it)
    for e in v.errors:
        if e not in v_recipe.errors:
            v_recipe.errors.append(e)
    if v.errors:
        return [], 1.0
    from src.gallery.visuals import render_report
    render_report.record_cutout(chars=chars, plants=plant_chars, beats=low.get("beats"), duration=duration,
                                W=W, H=H, fps=fps, names=_cast_names(chars)[0], captions=caps,
                                asked_duration=d_raw, fit=bool(fit_s), narration=getattr(v, "narration", []),
                                poses=all_frames, times=times,
                                depth=([c.id for c in v.depth_order], dict(v.depth_keys or {})))
    if layered:
        out = _layered_scene(v, v_recipe, low, chars, backdrop, piece_els, char_els,
                             orig_back, extra_back, orig_front, extra_front, caps, (ground, ground_front))
        for e in v.errors:
            if e not in v_recipe.errors:
                v_recipe.errors.append(e)
        return (out, duration) if not v.errors else ([], 1.0)
    return back + ground + ground_front + front, duration


def _read_seconds(text: str) -> float:
    """How long a caption stays fully shown at least (reading speed)."""
    return _C.CUTOUT_CAPTION_BASE_SECONDS + _C.CUTOUT_CAPTION_PER_CHAR_SECONDS * len(str(text or ""))


def _hold_of(v: _V, low: Dict[str, Any]) -> float:
    """top-level end_hold: seconds the end holds after the beats (default CUTOUT_END_HOLD_SECONDS); with fit the
    beats end that long before it. With duration it is an error (duration already sets the end)."""
    raw = low.get("end_hold")
    if raw in (None, "", False):
        return _C.CUTOUT_END_HOLD_SECONDS
    h = _num(raw)
    if h is None or not 0.0 <= h <= _C.CUTOUT_HOLD_MAX_SECONDS:
        v.err("end_hold", f"seconds from 0 to {_C.CUTOUT_HOLD_MAX_SECONDS:g} that the end holds after the beats")
        return _C.CUTOUT_END_HOLD_SECONDS
    if low.get("duration") not in (None, ""):
        v.err("end_hold", "give end_hold (with fit, or alone) or duration (the whole length), not both")
    return h


def _perspective_of(v: _V, low: Dict[str, Any]) -> float:
    """top-level ``perspective`` 0-1: how much size changes with depth (0 = none)."""
    raw = low.get("perspective")
    if raw in (None, ""):
        return _C.CUTOUT_PERSPECTIVE_DEFAULT
    p = _num(raw)
    lo, hi = _C.CUTOUT_PERSPECTIVE_RANGE
    if p is None or not lo <= p <= hi:
        v.err("perspective", f"a number from {lo:g} to {hi:g}: how much a thing's size changes with its depth (0 = "
                             f"flat stage, real size at any depth; 1 = full perspective, smaller further back); "
                             f"got {raw!r}")
        return _C.CUTOUT_PERSPECTIVE_DEFAULT
    return p


def _fit_of(v: _V, low: Dict[str, Any]) -> Optional[float]:
    """top-level fit seconds (the clip's length; the beats scale to it)."""
    raw = low.get("fit")
    if raw in (None, "", False):
        return None
    f = _num(raw)
    if f is None or not 1.0 <= f <= _C.VISUAL_SCENE_MAX_DURATION:
        v.err("fit", f"seconds from 1 to {_C.VISUAL_SCENE_MAX_DURATION:g} (the clip's length; beat timings scale "
                     "to it)")
        return None
    if low.get("duration") not in (None, ""):
        v.err("fit", "give fit (beats scale to that length) or duration (beats keep their pace), not both")
        return None
    return f


def _fit_tempo(v: _V, low: Dict[str, Any], lib: "Lib", stage: Stage, auto: bool, fit: float) -> None:
    """Stage.tempo so the beats end CUTOUT_END_HOLD_SECONDS before ``fit`` (dry runs of the beats; speeds x tempo,
    lengths / waits / second starts / tempo), within CUTOUT_FIT_RANGE."""
    want = max(0.5, fit - _hold_of(_V(), low))
    lo, hi = _C.CUTOUT_FIT_RANGE
    for _ in range(5):
        dry = _V()
        dry.frame = v.frame
        chars = _cast(dry, low, lib, stage, auto=auto)
        _face_approachers(dry, low, chars)
        _face_ensemble(dry, low, lib, chars)
        _beats(dry, low, lib, chars, stage)
        if dry.errors:
            return
        end = max([c.end() for c in chars.values()] + [ln.t1 for ln in getattr(dry, "narration", [])] or [0.0])
        if end <= 0:
            return
        k = max(lo, min(hi, stage.tempo * end / want))
        if abs(k - stage.tempo) < 0.005 * stage.tempo:
            return
        stage.tempo = k


_STATE_KEYS = {"who", "do", "facing", "expression", "temporary", "start", "wait", "blend"}


def _state_only(bl: Dict[str, Any]) -> bool:
    """An idle beat that only sets facing and / or expression (no line, jump, move, length): it lasts
    CUTOUT_STATE_BEAT_SECONDS (was the idle clip's 3.2 s, pushing the next beats past the clip)."""
    if _snake(bl.get("do") or "") != "idle":
        return False
    keys = {_snake(k) for k, x in bl.items() if x not in (None, "", False)}
    return keys <= _STATE_KEYS and bool(keys & {"facing", "expression"})


def _readable_pace(clip: Dict[str, Any], ch: "Char", stage: Stage, env: Dict[str, float]) -> float:
    """A default: speed words, params and length apply on top of it."""
    band = _C.CUTOUT_GAIT_PACE.get(_snake(clip.get("name") or ""), _C.CUTOUT_GAIT_PACE["walk"])
    unit_px = float(ch.rig.get("unit") or 1.0) * ch.k
    natural = clip.get("travel", 0.0) * unit_px * max(0.2, env.get("stride", 1.0)) / max(1e-6, clip["length"])
    if natural <= 0 or stage.W <= 0:
        return 1.0
    pace = natural / stage.W
    want = min(max(pace, band[0]), band[1])
    lo, hi = _C.CUTOUT_GAIT_CADENCE
    return min(hi, max(lo, want / pace))


def _cut_fx(chars: Dict[str, "Char"], duration: float) -> None:
    """Physics touches (jump, land, bounce) of beats the clip end cuts off are dropped (their squash and dust keys
    would run past the end)."""
    for ch in chars.values():
        fx = ch.fx or {}
        if isinstance(fx.get("jump"), list):
            fx["jump"] = [j for j in fx["jump"] if not (isinstance(j, dict) and _num(j.get("at")) is not None
                                                        and _num(j.get("at")) >= duration)]
            if not fx["jump"]:
                fx.pop("jump")
        land = fx.get("land")
        if isinstance(land, dict) and isinstance(land.get("at"), list):
            land["at"] = [t for t in land["at"] if _num(t) is None or _num(t) < duration]
            if not land["at"]:
                fx.pop("land")
        bounce = fx.get("bounce")
        if isinstance(bounce, dict) and (_num(bounce.get("at")) or 0.0) >= duration:
            fx.pop("bounce")


def _turn_group(ch: Char, a: float, b: float, times: List[float]) -> Dict[str, Any]:
    """The character narrows to CUTOUT_TURN_MIN_SCALE about its feet over [a, b] and widens again (its drawing
    mirrors at the middle, the thinnest point), settling CUTOUT_TURN_DIP in height: a turn, not a one-frame
    flip."""
    x, y = ch.pos_at((a + b) / 2)
    T = max(1e-6, b - a)
    keys = [[0.0, 1.0, 1.0]] if a > 1e-6 else []
    for t in [a] + [t for t in times if a < t < b] + [b]:
        u = (t - a) / T
        keys.append([round(t, 4), round(max(_C.CUTOUT_TURN_MIN_SCALE, abs(math.cos(math.pi * u))), 4),
                     round(1.0 - _C.CUTOUT_TURN_DIP * math.sin(math.pi * u), 4)])
    return {"type": "group", "origin": [round(x, 2), round(y, 2)], "scale_x": 1.0, "scale_y": 1.0,
            "animate": {"scale_x": [[k[0], k[1], "linear"] for k in keys],
                        "scale_y": [[k[0], k[2], "linear"] for k in keys]}, "children": []}


def _captions_mode(v: _V, raw: Any) -> str:
    """top-level captions: bubble (default; true too) | subtitle | false -> style or "off"; a misspelt choice is an
    error."""
    if raw in (None, "") or raw is True:
        return _C.CUTOUT_CAPTION_STYLES[0]
    if raw is False:
        return "off"
    word = _snake(raw)
    if word in _C.CUTOUT_CAPTION_STYLES:
        return word
    if word in ("false", "no", "off", "0"):
        return "off"
    if word in ("true", "yes", "on", "1"):
        return _C.CUTOUT_CAPTION_STYLES[0]
    v.err("captions", " | ".join(_C.CUTOUT_CAPTION_STYLES) + f" | false, got {raw!r}"
          + _close(word, _C.CUTOUT_CAPTION_STYLES + ("false",)))
    return _C.CUTOUT_CAPTION_STYLES[0]


def _on_frame(chars: Dict[str, "Char"], t0: float, t1: float, W: float) -> int:
    """Acting characters standing inside the frame width during [t0, t1]."""
    mid = (t0 + t1) / 2
    return sum(1 for c in chars.values() if c.rig.get("kind") not in ("plant", "object")
               and any(-0.2 * c.body < c.pos_at(t)[0] < W + 0.2 * c.body for t in (t0, mid, t1)))


def _captions(chars: Dict[str, "Char"], W: float, H: float, duration: float, mode: str = "bubble",
              frames: Optional[Dict[str, List[Dict[str, Any]]]] = None,
              times: Optional[List[float]] = None, narration: Optional[List[Any]] = None) -> List[Dict[str, Any]]:
    from src import constants as K
    lines = sorted(((t0, t1, ch, text, style or mode) for ch in chars.values()
                    for t0, t1, text, style in getattr(ch, "said", [])), key=lambda r: (r[0], r[1]))
    lines += [(ln.t0, ln.t1, None, ln.text, "subtitle") for ln in narration or []]
    lines = [r for r in sorted(lines, key=lambda r: (r[0], r[1])) if r[4] != "off" and mode != "off"]
    if not lines:
        return []
    names, _cast = _cast_names(chars)
    size = max(14.0, H * K.CUTOUT_CAPTION_SIZE)
    width = W * (1 - 2 * K.CAMERA_SAFE_TITLE)
    fade = K.CUTOUT_CAPTION_FADE_SECONDS
    out: List[Dict[str, Any]] = []
    spans: List[Tuple[float, float, float]] = []
    for i, (t0, t1, ch, text, style) in enumerate(lines):
        if t0 + fade >= duration:  # Starts as the clip ends (a cut beat): never shown
            continue
        nxt = next((lt[0] for lt in lines[i + 1:] if lt[2] is ch), duration)
        t1 = min(max(t1, t0 + _read_seconds(text) + 2 * fade), max(nxt, t0 + 2 * fade + 0.1), duration)
        end = [max(t1, t0 + fade + 0.001), 0, "in"]
        if t1 >= duration - fade - 1e-6:
            end = [duration, 1, "linear"]
        op = [[0, 0, "linear"], [max(0.0, t0 - 0.001), 0, "linear"], [t0 + fade, 1, "out"],
              [max(t0 + fade, t1 - fade), 1, "linear"], end]
        if ch is not None and style == "bubble" and frames and times and frames.get(ch.id):
            out.append(_bubble(ch, i, text, op, frames[ch.id], times, t0, t1, W, H, chars))
            continue
        who = names.get(ch.id, ch.id) if ch is not None else ""
        named = bool(who) and _on_frame(chars, t0, t1, W) >= 2
        shown = (who[:1].upper() + who[1:] + ": " if named else "") + text
        fs, rows, line_w = _fit_text(shown, width - size * 1.2, size, 500, 3)
        box_w = min(width, line_w + fs * 1.2 + 2)
        box_h = len(rows) * fs * 1.35 + fs * 0.7
        lift = sum(hb + fs * 0.3 for a0, a1, hb in spans if a0 < t1 and a1 > t0)
        spans.append((t0, t1, box_h))
        y = H * (1 - K.CAMERA_SAFE_TITLE) - box_h - lift
        out.append({"type": "group", "id": f"caption-{i}", "depth": "screen", "animate": {"opacity": op},
                    "_subtitle": {"t0": t0, "t1": t1, "who": ch.id if ch is not None else None, "named": named},
                    "_says": [ch.id if ch is not None else _C.CUTOUT_NARRATION_ID, "subtitle"],
                    "children": [
                        {"type": "rect", "x": (W - box_w) / 2, "y": y, "w": box_w, "h": box_h, "r": fs * 0.4,
                         "fill": "#000000", "opacity": 0.62},
                        {"type": "text", "x": W / 2, "y": y + fs * 0.35 + fs, "text": "\n".join(rows), "size": fs,
                         "weight": 500, "anchor": "baseline", "colour": "#ffffff", "leading": 1.35}]})
    return out


def _fit_text(text: str, width: float, size: float, weight: int, max_lines: int
              ) -> Tuple[float, List[str], float]:
    """(font size, lines, widest line px) of ``text`` measured with the render's own font and word wrap: whole
    words only; past ``max_lines`` the size steps down (to 70 %), then the last line ends in an ellipsis
    (was a character-count guess: words split mid-word, text outside its box)."""
    from src.gallery.visuals import text as T
    from src.gallery.visuals.defaults import current
    fam = current().font
    fs = size
    for _ in range(4):
        rows = T.wrap(text, width, fs, weight, fam)
        if len(rows) <= max_lines:
            break
        fs = max(size * 0.7, fs * 0.9)
    rows = T.wrap(text, width, fs, weight, fam, max_lines=max_lines) or [text]
    return fs, rows, max(T.measure(r, fs, weight, fam) for r in rows)


def _bubble(ch: Char, i: int, text: str, op: List[List[Any]], frames: List[Dict[str, Any]], times: List[float],
            t0: float, t1: float, W: float = 0.0, H: float = 0.0,
            chars: Optional[Dict[str, Char]] = None) -> Dict[str, Any]:
    hx, hy, hh = _head_point(ch)
    size0 = max(12.0, _C.CUTOUT_BUBBLE_SIZE * ch.height_px())
    gap = _C.CUTOUT_BUBBLE_GAP * size0
    top = _head_top(ch)
    xs, ys = [], []
    for t, fr in zip(times, frames):
        if t < t0 - 0.1 or t > t1 + 0.1:
            continue
        x, y = fr["xy"]
        f = fr["face"]
        px, py, _r = _drawn_at(ch, chars or {}, t, x + f * ch.k * hx, y + ch.k * top - gap)
        xs.append([t, round(px, 2)])
        ys.append([t, round(py, 2)])
    if not xs:
        xs, ys = [[t0, ch.x]], [[t0, ch.y - ch.height_px() - gap]]
    room = min(y for _t, y in ys) - (_C.CAMERA_SAFE_ACTION * H if H > 0 else 0.0)
    size = size0
    while True:
        size, rows, line_w = _fit_text(text, 18 * size0 * 0.55, size, 600, 3)
        box_h = len(rows) * size * 1.3 + size * 0.8
        if H <= 0 or box_h + size * 0.7 <= room or size <= max(12.0, size0 * _C.CUTOUT_BUBBLE_MIN_SHARE):
            break
        size = max(12.0, size0 * _C.CUTOUT_BUBBLE_MIN_SHARE, size * 0.9)
    box_w = line_w + size * 0.8 + 2
    tail = size * 0.7
    g: Dict[str, Any] = {"type": "group", "id": f"caption-{i}", "x": xs[0][1], "y": ys[0][1], "opacity": 0,
                         "animate": {"opacity": op}, "depth": 0, "_bubble": {"who": ch.id, "gap": gap, "t0": t0,
                                                                            "t1": t1, "name": _cast_names(
                                                                                chars or {ch.id: ch})[0].get(
                                                                                ch.id, ch.id)},
                         "_says": [ch.id, "bubble"]}
    mv = _anim({"x": _reduce(xs, 0.5), "y": _reduce(ys, 0.5)})
    if mv:
        g["animate"].update(mv)
    bx, by = -box_w * 0.35, -tail - box_h
    if W > 0 and xs:
        lo, hi = _C.CAMERA_SAFE_ACTION * W, (1 - _C.CAMERA_SAFE_ACTION) * W
        far_r = max(x for _t, x in xs) + bx + box_w
        far_l = min(x for _t, x in xs) + bx
        if far_r > hi:
            bx -= min(far_r - hi, box_w * 0.6)
        elif far_l < lo:
            bx += min(lo - far_l, box_w * 0.6)
    g["children"] = [
        {"type": "rect", "x": bx, "y": by, "w": box_w, "h": box_h, "r": size * 0.6, "fill": "#ffffff",
         "stroke": "#1a1a1a", "stroke_width": max(1.5, size * 0.08)},
        {"type": "path", "d": f"M {-tail * 0.2:.1f} {-tail - 1:.1f} L 0 0 L {tail * 0.55:.1f} {-tail - 1:.1f} Z",
         "fill": "#ffffff", "stroke": "#1a1a1a", "stroke_width": max(1.5, size * 0.08)},
        {"type": "rect", "x": -tail * 0.15, "y": -tail - max(1.5, size * 0.08) * 1.5, "w": tail * 0.65,
         "h": max(1.5, size * 0.08) * 2, "fill": "#ffffff"},
        {"type": "text", "x": bx + box_w / 2, "y": by + size * 0.4 + size, "text": "\n".join(rows), "size": size,
         "weight": 600, "anchor": "baseline", "colour": "#1a1a1a", "leading": 1.3}]
    return g

_ENTERS = {"rise": "rise", "drop": "drop", "slam": "drop", "fade": "fade", "scale": "fade", "zoom": "fade",
           "pop": "fade", "grow": "fade", "blur": "fade", "appear": "fade"}


def _enter_of(v: _V, where: str, raw: Any) -> Optional[Dict[str, float]]:
    """Character ``enter``: "rise" | "drop" | "fade" or {effect, start, length}."""
    if raw in (None, "", False):
        return None
    d = raw if isinstance(raw, dict) else {"effect": raw}
    eff = _ENTERS.get(_snake(d.get("effect") or "rise"))
    if eff is None:
        v.err(where, 'rise | drop | fade, or {"effect": "rise", "start": 0, "length": 0.6}')
        return None
    return {"effect": eff, "start": max(0.0, _num(d.get("start")) or 0.0),
            "length": max(0.2, _num(d.get("length")) or 0.6)}


def _emphasis_of(v: _V, where: str, raw: Any) -> List[Dict[str, float]]:
    """Character ``emphasis``: {start, length, amount} or a list of them (a grounded swell: grows from its feet and
    settles back)."""
    if raw in (None, "", False, []):
        return []
    out = []
    for i, d in enumerate(raw if isinstance(raw, list) else [raw]):
        if not isinstance(d, dict) or _num(d.get("start")) is None:
            v.err(f"{where}[{i}]" if isinstance(raw, list) else where, '{"start": 1.0, "length": 0.5}')
            continue
        out.append({"start": max(0.0, _num(d["start"])), "length": max(0.2, _num(d.get("length")) or 0.5),
                    "amount": max(0.02, min(0.4, _num(d.get("amount")) or _C.CUTOUT_EMPHASIS_SCALE))})
    return out


def _whole_moves(ch: "Char", els: List[Dict[str, Any]], v: _V) -> List[Dict[str, Any]]:
    """The whole character (shadow apart) in a group that moves it in from below the ground line (rise, clipped
    there), from above the frame (drop) or fades in; emphasis swells it about its feet. Pose keys never
    scale it from nothing."""
    shadow = [e for e in els[:1] if e.get("id") is None and ch.shadow]
    body = els[len(shadow):]
    x0, y0, x1, y1 = R.bounds(ch.rig)
    tall = (y1 - y0) * ch.k
    anim: Dict[str, List[List[Any]]] = {}
    g: Dict[str, Any] = {"type": "group", "children": body}
    en = getattr(ch, "enter", None)
    if en:
        a, d = en["start"], en["length"]
        if en["effect"] in ("rise", "drop"):
            off = tall * 1.08 if en["effect"] == "rise" else -(ch.pos_at(a)[1] + tall * 0.2)
            anim["y"] = [[0, off, "linear"], [a, off, "linear"], [a + d * 0.8, -off * 0.03, "out"],
                         [a + d, 0, "in_out"]]
        anim["opacity"] = [[0, 0, "linear"], [a, 0, "linear"],
                           [a + d * (0.3 if en["effect"] == "rise" else 0.6), 1, "out"]]
        if shadow:
            shadow = [{"type": "group", "children": shadow,
                       "animate": {"opacity": [[0, 0, "linear"], [a + d * 0.5, 0, "linear"], [a + d, 1, "out"]]}}]
    if anim:
        g["animate"] = anim
    if en and en["effect"] == "rise":
        gy = ch.pos_at(en["start"] + en["length"])[1]
        g = {"type": "group", "children": [g], "clip_x": -1e5, "clip_y": -1e5, "clip_w": 2e5,
             "clip_h": 1e5 + gy + 1.0}
    for em in getattr(ch, "emphasis", None) or []:
        a, d, amt = em["start"], em["length"], em["amount"]
        fx, fy = ch.pos_at(a)
        g = {"type": "group", "children": [g], "origin": [round(fx, 2), round(fy, 2)],
             "animate": {"scale": [[0, 1, "linear"], [a, 1, "linear"], [a + d * 0.45, 1 + amt, "back"],
                                   [a + d, 1, "in_out"]]}}
    return shadow + [g]


# ── alt text ──────────────────────────────────────────────────────────────

_VERBS = {"walk": "walks", "run": "runs", "gallop": "gallops", "hop": "hops", "idle": "", "look_around": "looks around",
          "crouch": "crouches", "crouch_pounce": "pounces", "jump": "jumps", "wave": "waves", "graze": "grazes",
          "nod": "nods", "tail_wag": "wags its tail", "sway": "sways", "blink": "", "ear_flick": "flicks an ear",
          "cower": "cowers", "flinch": "flinches", "pose": "moves",
          "drift": "drifts", "float": "floats", "spin": "spins", "pulse": "pulses", "shake": "shakes",
          "flicker": "flickers", "rain": "rains", "snow": "snows", "steam": "steams", "drive": "drives",
          "sail": "sails", "flap": "flaps its wings", "fly": "flies", "talk": "talks", "talk_hands": "talks",
          "stalk": "stalks", "tremble": "trembles", "hold_breathe": "holds its breath",
          "fall": "falls", "slither": "slithers", "swim": "swims", "ripple": "ripples",
          "drum": "drums", "strum": "strums",
          "roll": "rolls", "bounce": "bounces", "hand_wave": "waves",
          "beacon": "flashes its lights", "rotor": "whirls its rotors", "tick": "ticks", "whirl": "whirls",
          "drop": "drops"}
_SCENES = {"meadow": "In a meadow", "park": "In a park", "forest": "In a forest", "night": "At night",
           "studio": "In a studio"}
_PLACE_WORDS = {"left_edge": "the left edge", "left": "the left", "centre": "the centre", "right": "the right",
                "right_edge": "the right edge", "offscreen_left": "off to the left", "offscreen_right": "off to the right"}
_SIZE_WORDS = {"tiny": "tiny", "small": "smaller", "large": "bigger", "huge": "huge"}


def _noun(c: "Char") -> str:
    """The rig's display noun; a picture rig's own name."""
    return str(c.rig.get("name") or c.rig.get("kind") or "character").strip().lower().replace("_", " ")


def _plural(noun: str) -> str:
    if noun == "person":
        return "people"
    return noun + ("es" if noun.endswith(("s", "x", "ch", "sh")) else "s")


def _cast_names(chars: Dict[str, "Char"]) -> Tuple[Dict[str, str], str]:
    """({id: name used in sentences}, cast phrase). A label, or an id that reads as a name (3+ letters), names a
    character; otherwise the rig noun ('the person', 'the smaller person'), duplicates counted."""
    names: Dict[str, str] = {}
    by_noun: Dict[str, List["Char"]] = {}
    for c in chars.values():
        lab = str(getattr(c, "label_given", "") or "").strip()
        word = c.id.replace("_", " ").strip()
        if lab:
            names[c.id] = lab
        elif word.replace(" ", "").isalpha() and len(word) >= 3 and word.lower() != _noun(c) \
                and not set(word.lower().split()) <= set(_noun(c).split()) \
                and c.rig.get("kind") not in ("object", "plant"):
            names[c.id] = word[:1].upper() + word[1:]
        else:
            by_noun.setdefault(_noun(c), []).append(c)
    phrases: List[str] = [names[c.id] for c in chars.values() if c.id in names]
    for noun, group in by_noun.items():
        if len(group) == 1:
            names[group[0].id] = f"the {noun}"
            phrases.append(f"a {noun}")
            continue
        sws = [_SIZE_WORDS.get(getattr(c, "size_word", ""), "") for c in group]
        if len(set(sws)) == len(group):
            for c, sw in zip(group, sws):
                names[c.id] = f"the {sw + ' ' if sw else ''}{noun}"
                phrases.append(f"a {sw + ' ' if sw else ''}{noun}")
            continue
        for j, c in enumerate(group):
            names[c.id] = f"one {noun}" if j == 0 else f"the other {noun}" if len(group) == 2 else f"{noun} {j + 1}"
        nums = {2: "two", 3: "three", 4: "four", 5: "five"}
        phrases.append(f"{nums.get(len(group), str(len(group)))} {_plural(noun)}")
    return names, (", ".join(phrases[:-1]) + " and " + phrases[-1]) if len(phrases) > 1 else \
        (phrases[0] if phrases else "")


def _say_lines(low: Dict[str, Any]) -> List[Tuple[str, str]]:
    out = []
    for b in low.get("beats") or []:
        if isinstance(b, dict) and isinstance(b.get("say"), str) and b["say"].strip():
            out.append((_snake(b.get("who") or ""), b["say"].strip()))
    return out


def alt_summary(low: Dict[str, Any], chars: Dict[str, "Char"], lib: "Lib", duration: float) -> str:
    """Alt text from the resolved beats: scenery, cast, each character's beats in order (verb + target, flee, say
    lines quoted) and the length. Capped at 400 characters by the caller."""
    names, cast = _cast_names(chars)
    sc = low.get("scenery")
    sc = sc.get("preset") if isinstance(sc, dict) else sc
    where = _SCENES.get(_snake(sc) if isinstance(sc, str) else "", "")
    lines: List[str] = []
    cur_who, acts = None, []

    def joined(items: List[str]) -> str:
        if len(items) == 1:
            return items[0]
        if any('"' in x for x in items):
            return "; then ".join(items)
        return ", ".join(items[:-1]) + ("," if any("," in x for x in items) else "") + " and " + items[-1]

    def flush():
        if cur_who is not None and acts:
            nm = names.get(cur_who, cur_who)
            lines.append(nm[:1].upper() + nm[1:] + " " + joined(acts) + ".")
    for b in low.get("beats") or []:
        if not isinstance(b, dict):
            continue
        bl = {_snake(k): x for k, x in b.items()}
        who = _snake(bl.get("who") or bl.get("character") or "")
        if who not in chars:
            continue
        do = bl.get("do")
        if isinstance(do, dict):
            name = _snake(do.get("name") or "")
        elif isinstance(do, str):
            clip, _e = lib.clip(do)
            name = clip.get("name", _snake(do)) if clip else _snake(do)
        else:
            name = "pose" if bl.get("keys") or bl.get("pose") else ""
        verb = _VERBS.get(name, ("does " + name.replace("_", " ")) if name else "")
        to = bl.get("to")
        tname = names.get(_snake(to)) if isinstance(to, str) and _snake(to) in chars else None
        flee = bl.get("flee") not in (None, False, "", "no", "none")
        bits: List[str] = []
        expr = bl.get("expression")
        if isinstance(expr, str) and expr.strip() and _snake(expr) not in ("neutral", "none"):
            bits.append("looks " + expr.strip().replace("_", " "))
        if tname and verb:
            act = f"{verb} on {tname}" if name == "crouch_pounce" else f"{verb} after {tname}" if flee else \
                f"{verb} to {tname}"
            if flee:
                act += ", which flees"
            if name == "crouch_pounce" and _snake(bl.get("gap") or "") == "touch":
                react = _snake(bl.get("react") or "flinch") if bl.get("react") is not False else "none"
                act += {"flee": f", but {tname} bolts and escapes",
                        "flinch": f" and lands nose to nose; {tname} jumps back and cowers"}.get(
                    react, " and lands nose to nose")
            bits.append(act)
        elif isinstance(to, str) and _snake(to) in _PLACE_WORDS and verb:
            bits.append(f"{verb} {_PLACE_WORDS[_snake(to)]}" if _snake(to) in OFFSCREEN
                        else f"{verb} to {_PLACE_WORDS[_snake(to)]}")
        elif verb:
            bits.append(verb)
        jump = bl.get("jump")
        if jump not in (None, False, "", "no", "none"):
            bits.append("jumps" + (" high" if _snake(str(jump)) in ("big", "leap", "high") else ""))
        said = bl.get("say")
        if isinstance(said, str) and said.strip():
            bits.append('says "' + said.strip().replace('"', "'") + '"')
        part = bits[0] if len(bits) == 1 else (", ".join(bits[:-1]) + " and " + bits[-1]) if bits else ""
        if not part:
            continue
        if who != cur_who:
            flush()
            cur_who, acts = who, []
        acts.append(part)
    flush()
    for c in chars.values():
        if getattr(c, "walked_out", False):
            nm = names.get(c.id, c.id)
            lines.append(f"{nm[:1].upper()}{nm[1:]} then walks out of frame.")
    head = f"{where}, {cast}." if where and cast else (f"{cast[:1].upper()}{cast[1:]}." if cast else "")
    text = " ".join([head] + lines).strip()
    cap = 380 - len("Animation: ")
    if len(text) > cap:
        text = text[:cap].rsplit(" ", 1)[0].rstrip(",;") + "..."
    return text.strip().rstrip(".")


def _draw_order(chars: Dict[str, "Char"], beats: Any) -> List["Char"]:
    """Cast order, except that a chased / pounced character (a beat's ``to`` naming it) is drawn in front of its
    chaser, so the caught one stays visible."""
    order = list(chars.values())
    for bl in beats if isinstance(beats, list) else []:
        if not isinstance(bl, dict):
            continue
        low = {_snake(k): x for k, x in bl.items()}
        who, to = low.get("who") or low.get("character"), low.get("to") or low.get("target")
        a = chars.get(_snake(who)) if isinstance(who, str) else None
        b = chars.get(_snake(to)) if isinstance(to, str) else None
        if a is not None and b is not None and a is not b and order.index(b) < order.index(a):
            order.remove(b)
            order.insert(order.index(a) + 1, b)
    for c in list(order):
        for e in getattr(c, "attach_events", ()):
            carrier = chars.get(e["to"])
            if carrier is not None and order.index(carrier) > order.index(c):
                order.remove(c)
                order.insert(order.index(carrier) + 1, c)
    return order


def _follows_chase(v_recipe, low: Dict[str, Any]) -> bool:
    """The camera follows someone and a beat has a flee (the chase may run past the frame): the scenery is drawn
    wider so the camera can keep the pair centred."""
    cam = (getattr(v_recipe, "staged", None) or {}).get("camera")
    if not isinstance(cam, dict):
        return False
    ck = {_snake(k): k for k in cam}
    follow = cam.get(ck["follow"]) if "follow" in ck else None
    keys = cam.get(ck["keys"]) if "keys" in ck else None
    if not follow and not any(isinstance(k, dict) and k.get("follow") for k in (keys if isinstance(keys, list) else [])):
        return False
    return any(isinstance(b, dict) and any(_snake(k) == "flee" and x not in (None, False, "", "no", "none")
                                           for k, x in b.items()) for b in (low.get("beats") or []))


def _frames_close(v_recipe) -> bool:
    """The call's camera frames a character closer than wide (a framing, a follow or a zoom above 1, at its base or
    in a key): the scenery runs CUTOUT_FRAMED_WORLD x the width past each side, so the bounds do not hold a
    subject near an edge off-centre."""
    cam = (getattr(v_recipe, "staged", None) or {}).get("camera")
    if isinstance(cam, str):
        return _snake(cam) not in ("wide", "none", "")
    if not isinstance(cam, dict):
        return False
    low = {_snake(k): x for k, x in cam.items()}
    states = [low] + [{_snake(k): x for k, x in k.items()} for k in (low.get("keys") or []) if isinstance(k, dict)]
    for st in states:
        f = _snake(st.get("framing") or st.get("shot") or "")
        if (f and f != "wide") or st.get("follow") or (_num(st.get("zoom")) or 0) > 1.0:
            return True
    return False


def _pair_follow(v_recipe, low: Dict[str, Any], chars: Dict[str, Char]) -> None:
    """``camera {follow: X}`` on a character that chases another (a beat ``to`` that character) follows the pair:
    both stay in frame (staging: follow + other = their centroid)."""
    staged = getattr(v_recipe, "staged", None) or {}
    cam = staged.get("camera")
    if not isinstance(cam, dict):
        return
    acting = {_snake(b.get("who")) for b in low.get("beats") or [] if isinstance(b, dict)} & set(chars)
    acting |= {_snake(b.get("to")) for b in low.get("beats") or [] if isinstance(b, dict)
               and isinstance(b.get("to"), str)} & set(chars)
    staged["_cast"] = sorted(acting)
    ck = {_snake(k): k for k in cam}
    fr = cam.get(ck.get("framing", ck.get("shot", "")))
    subj = cam.get(ck.get("subject", ck.get("follow", "")))
    if isinstance(fr, str) and _snake(fr) in ("wide", "full", "medium") and isinstance(subj, str) and subj in chars \
            and "other" not in ck and "keys" not in ck:
        for b in low.get("beats") or []:
            if not isinstance(b, dict):
                continue
            bl = {_snake(k): x for k, x in b.items()}
            w, to = _snake(bl.get("who")), _snake(bl.get("to")) if isinstance(bl.get("to"), str) else ""
            partner = to if w == subj else w if to == subj else ""
            if partner in chars and partner != subj:
                cam["other"] = partner
                v_recipe.notes.append(f"camera: {_snake(fr)} on {subj} keeps {partner} in frame too (they chase; "
                                      f'"other": "" frames {subj} alone)')
                return
        return
    who = cam.get(ck.get("follow", ""))
    if not isinstance(who, str) or who not in chars or any(k in ck for k in ("other", "framing", "shot", "keys")):
        return
    for b in low.get("beats") or []:
        if isinstance(b, dict):
            bl = {_snake(k): x for k, x in b.items()}
            to = bl.get("to")
            if str(bl.get("who")) == who and isinstance(to, str) and to in chars and to != who:
                cam["other"] = to
                staged["_pair_note"] = (f"camera: follows {who} and {to} together (a chase keeps both in frame; "
                                        f'"other": "" follows {who} alone)')
                return


def _snap_beats(v_recipe, low: Dict[str, Any]) -> Dict[str, Any]:
    """Snap on a cutout moves the beats' own second starts onto the nearest markers (was: every sampled engine key
    of every part snapped, hundreds of frames collapsed onto the beat times)."""
    staged = getattr(v_recipe, "staged", None)
    raw = staged.pop("snap", None) if isinstance(staged, dict) else None
    if raw in (None, "", False):
        return low
    from src.gallery.visuals import soundsync as SS
    from src.gallery.visuals.staging import _snap_args
    errs: List[str] = []
    to, within = _snap_args(raw, errs)
    for e in errs:
        v_recipe.err(*e.split(": ", 1)) if ": " in e else v_recipe.err("snap", e)
    if not to:
        return low
    try:
        times = SS.snap_times(SS.collect(low), to)
    except ValueError as exc:
        v_recipe.err("markers", str(exc))
        return low
    if not times:
        v_recipe.notes.append("snap: no markers here (give audio or markers); beat starts left as they are")
        return low
    beats, moved = [], 0
    for b in low.get("beats") or []:
        if isinstance(b, dict):
            k = next((x for x in b if _BEAT_ALIASES.get(_snake(x), _snake(x)) == "start"), None)
            st = _num(b.get(k)) if k is not None else None
            if st is not None:
                nt = SS.nearest(st, times, within)
                if nt != st:
                    moved += 1
                    b = {**b, k: round(nt, 4)}
        beats.append(b)
    v_recipe.notes.append(f"snap: {moved} beat start(s) moved onto the nearest {to}"
                          + ("" if moved else " (give beats start seconds near the markers)"))
    return {**low, "beats": beats}


_CUE_AT = ("start", "end", "apex")


def _camera_times(v: _V, v_recipe, chars: Dict[str, Char], stage: Stage, fixed: bool) -> None:
    """The call's camera keys. Numeric t / length are clip seconds (fit scales only the beats); t {"at_beat": i,
    "at": "start" | "end" | "apex", "offset": s} is when beats[i] realised that moment (its start, its end,
    its jump's apex: follows the scaled beats). Staging learns whether the clip length was asked
    (``_duration_fixed``: a key past the end is cut with a note, not a longer clip)."""
    staged = getattr(v_recipe, "staged", None)
    if not isinstance(staged, dict):
        return
    staged["_duration_fixed"] = bool(fixed)
    cam = staged.get("camera")
    if staged.get("_auto_camera") or not isinstance(cam, dict) or not isinstance(cam.get("keys"), list):
        return
    keys = []
    for i, k in enumerate(cam["keys"]):
        if not isinstance(k, dict):
            keys.append(k)
            continue
        k = dict(k)
        for name in list(k):
            what = _snake(name)
            val = k[name]
            if what == "t" and isinstance(val, dict) and any(_snake(x) == "at_beat" for x in val):
                got = _cue_time(v, f"camera.keys[{i}].t", val, chars, stage)
                if got is not None:
                    k[name] = got
        keys.append(k)
    staged["camera"] = {**cam, "keys": keys}


def _cue_time(v: _V, where: str, raw: Dict[str, Any], chars: Dict[str, Char], stage: Stage) -> Optional[float]:
    low = {_snake(a): b for a, b in raw.items()}
    for a in low:
        if a not in ("at_beat", "at", "offset"):
            v.err(f"{where}.{a}", 'a beat time takes at_beat (the beats[] index), at (start | end | apex) and '
                                  "offset (seconds)" + _close(a, ("at_beat", "at", "offset")))
            return None
    n = _num(low.get("at_beat"))
    if n is None or n != int(n) or n < 0:
        v.err(f"{where}.at_beat", "the index of a beats[] entry (0 = the first)")
        return None
    at = _snake(low.get("at") or "start")
    if at not in _CUE_AT:
        v.err(f"{where}.at", f"one of {', '.join(_CUE_AT)}" + _close(at, _CUE_AT))
        return None
    off = _num(low.get("offset")) if low.get("offset") not in (None, "") else 0.0
    if off is None:
        v.err(f"{where}.offset", "seconds (+ later, - earlier)")
        return None
    tag = f"beats[{int(n)}]"
    for ch in chars.values():
        main = [s for s in ch.segs if getattr(s, "where", None) == tag and not s.additive]
        if not main:
            continue
        t0 = min(getattr(s, "turn", (s.t0,))[0] for s in main)
        t1 = max(s.t1 for s in main)
        if at == "start":
            t = t0
        elif at == "end":
            t = t1
        else:
            from src.gallery.visuals import render_report as RRP
            jumps = [j for j in (ch.fx or {}).get("jump") or [] if isinstance(j, dict)
                     and t0 - 1e-6 <= float(j.get("at") or 0.0) <= t1 + 1e-6]
            if not jumps:
                v.err(f"{where}.at", f"apex needs a jump on {tag} ({ch.id}'s beat has none); use start or end")
                return None
            j = jumps[0]
            t = float(j["at"]) + RRP._air(ch, j, stage.H) / 2
        return round(max(0.0, t + off), 4)
    v.err(f"{where}.at_beat", f"{tag} did not run (no such beat, or it was refused)")
    return None


def _raw_list(v_recipe, raw: Any, where: str) -> List[Dict[str, Any]]:
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list):
        v_recipe.err(where, "a list of scene elements (drawn behind / in front of the characters)")
        return []
    return [e for e in raw if isinstance(e, dict)]


def _image_keyer(images: Dict[str, Any], sizes: Dict[str, Any]):
    """Part pictures: crop (source px) and mirror once into in-memory refs the scene draws."""
    def key(pic: Dict[str, Any], mirror: bool) -> str:
        ref = pic["ref"]
        crop = pic.get("crop")
        k = f"_cut:{ref}:{','.join(f'{c:g}' for c in crop) if crop else 'all'}:{'m' if mirror else 'n'}"
        if k in images:
            return k
        src = images.get(ref)
        if src is None:
            return ref
        img = src
        if crop:
            ow, oh = sizes.get(ref) or src.size
            fx, fy = src.width / max(1, ow), src.height / max(1, oh)
            x, y, w, h = crop
            img = src.crop((int(x * fx), int(y * fy), int(math.ceil((x + w) * fx)), int(math.ceil((y + h) * fy))))
        if mirror:
            from PIL import ImageOps
            img = ImageOps.mirror(img)
        images[k] = img
        return k
    return key


def image_refs(fields: Dict[str, Any]) -> List[str]:
    """Picture refs of inline rigs (saved rigs are resolved by visual_sources with the library)."""
    out: List[str] = []

    def walk(rig):
        for p in (rig.get("parts") or []) if isinstance(rig, dict) else []:
            if not isinstance(p, dict):
                continue
            for d in [p] + [s for s in (p.get("swaps") or {}).values() if isinstance(s, dict)]:
                for kind in ("image", "sprite"):
                    pic = d.get(kind)
                    if isinstance(pic, dict) and isinstance(pic.get("ref"), str):
                        out.append(pic["ref"].strip())
    for c in (fields.get("characters") or []) if isinstance(fields.get("characters"), list) else []:
        if isinstance(c, dict) and isinstance(c.get("rig"), dict):
            walk(c["rig"])
    for rig in ((fields.get("_library") or {}).get("rigs") or {}).values():
        walk(rig)
    return list(dict.fromkeys(out))


def library_names(fields: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """(rig names, motion names) a spec asks for by name (strings), for the owner's library lookup."""
    rigs, motions = [], []
    for c in (fields.get("characters") or []) if isinstance(fields.get("characters"), list) else []:
        if isinstance(c, dict) and isinstance(c.get("rig"), str):
            rigs.append(c["rig"])
        elif isinstance(c, str):
            rigs.append(c)
        if isinstance(c, dict) and isinstance(c.get("rest"), str):
            motions.append(c["rest"])
    for b in (fields.get("beats") or []) if isinstance(fields.get("beats"), list) else []:
        if isinstance(b, dict) and isinstance(b.get("do"), str):
            motions.append(b["do"])
    return list(dict.fromkeys(rigs)), list(dict.fromkeys(motions))


def _face_names() -> List[str]:
    from src.gallery.visuals.face_rig import EXPRESSIONS
    return list(EXPRESSIONS)


def probe_call() -> str:
    """The tiny probe call for "does X do Y" questions (seconds to render, cheap to look at)."""
    import json
    return json.dumps({"recipe": "cutout", "scenery": "plain", "duration": _C.VISUAL_PROBE_EXAMPLE_DURATION,
                       "fps": _C.VISUAL_PROBE_EXAMPLE_FPS,
                       "characters": [{"id": "a", "rig": "fox", "at": "left"}, {"id": "b", "rig": "person",
                                                                                "at": "right"}],
                       "beats": [{"who": "a", "do": "wave"}]})


def contract() -> str:
    """The cutout contract box, every value from the engine's constants (cannot drift). Guides link here instead of
    restating it."""
    from src import constants as K
    g = ", ".join(f"{k} {v * 100:g}%" for k, v in GROUNDS.items())
    lo, hi = _C.CUTOUT_FIT_RANGE
    return "\n".join([
        "Cutout contract (engine values; the guides link here):",
        f"- Vertical placement + depth: ground line = the height on screen where feet touch; lower on screen = "
        f"nearer the camera and drawn in front (z / layer / above / below override, noted). ground {g} of the frame "
        "height (default middle); a character's y or at [x, y] sets its own line; walk / move to a character ends "
        "on that character's line (noted). Size: real sizes set the starting proportions; scale / tree_size / "
        "speed give the scene its look (any value given is kept). Real size at any depth unless top-level "
        "perspective (0-1, default 0) shrinks what stands further back, also along a walk. One definition: Manual/Agent/Placement "
        "details guide#Vertical placement and depth (about=placement_details).",
        f"- Length: an idle beat that only sets facing / expression lasts {_C.CUTOUT_STATE_BEAT_SECONDS:g} s (a "
        f"turn plays inside it); no duration = the beats + end_hold (seconds the end holds, default "
        f"{_C.CUTOUT_END_HOLD_SECONDS:g}); "
        f"duration = the clip's length at the beats' own pace: beats past it are cut (noted; a line starting "
        f"past the end gets no caption), except that "
        f"beats needing at most {_C.CUTOUT_DURATION_RUN_ON_SECONDS:g} s more (a landing settling, a last caption "
        f"read) lengthen the clip to fit (noted; fit keeps the length); a shorter set holds the end; fit <seconds> = the clip's length with the beats scaled ({lo:g}x-{hi:g}x) to end end_hold seconds "
        f"before it (fit 10 + end_hold 2: beats in 8 s, then 2 s held); beats that need more than {hi:g}x: an error. "
        f"duration with fit or end_hold: an error. "
        f"Limits {K.VISUAL_SCENE_MAX_DURATION:g}s, {K.VISUAL_SCENE_MAX_FRAMES} frames (over them: an error). "
        "Choosing: a length the user states (\"8 seconds\", \"about 10 s\") is a target with leeway "
        "unless they say exact or give a bound (\"8 s max\" = a ceiling); readable beats beat squeezing: give duration (keeps the pace) or a fit near the "
        "beats' own length (the result's \"beat timings xN (faster)\" note: much faster = a nod or hop too quick "
        "to read); over it, drop or shorten a beat, or run a little long.",
        f"- fps: frames a second, 1-{K.VISUAL_SCENE_MAX_FPS} (top level or in the recipe object): fps N samples "
        f"the motion N times a second, so the file has N real frames a second (60 = 60); default the Visuals "
        f"setting (out of the box {K.VISUAL_SCENE_DEFAULT_FPS}). "
        "Higher fps = smoother and a larger SVG (more keyframes; detailed motion costs more than fps); an SVG over "
        f"the size cap (at most {K.VISUAL_IMPORT_SVG_MAX_BYTES // 1024 ** 2} MB) falls back to raster.",
        "- Beat timing: the list is the story: a beat with no start begins when the beat above ends (with the "
        "beats started with it, and never inside its own character's running beat); start with_previous = together "
        "with the beat above; start <seconds> = then. Beats run in start order (a numeric start may come later in "
        "the list); a beat starting "
        "while the same character's earlier beat still runs cuts that one short there (report: cut by). A say "
        "line shows until that speaker's next line; another speaker's overlapping line stacks above it. Words never sit "
        "on the cast (report Captions line).",
        "- Persistence: facing (auto | left | right | turn | a character id to face) and a beat's expression hold "
        "until another beat sets them; temporary true = only "
        "for the beat, temporary <seconds> = that long. A character's face = its starting face. Positions carry "
        "from beat to beat.",
        "- Output: vector SVG unless an input needs raster (named in the result's Measured output line): an image "
        "or sprite element, an effect with no SVG filter (about=effects; blur has one and stays vector), a format "
        "webp / png asked, an SVG over the size cap. A quality draft with any effect (finish / effects) is a quick "
        "raster WebP; its final is SVG again as a NEW item (a replace keeps the draft's file). z \"ground\" and a "
        f"changing draw order stay vector (up to {K.VISUAL_VECTOR_Z_EXTRA_COPIES} extra copies).",
        f"- Camera keys: t = when the move STARTS, in clip seconds (fit never rescales them: \"zoom in the last 2 s\" "
        f"of an 8 s clip = t 6), or {{\"at_beat\": i, \"at\": \"start|apex|end\", \"offset\": s}} = beats[i]'s "
        f"realised time + offset seconds (follows the scaled beats); length = seconds to arrive (default "
        f"{K.CAMERA_KEY_LENGTH_SECONDS:g}, cut true = 0); then it holds (about=camera); {{\"framing\": \"wide\"}} "
        "(or full) with no subject frames the whole cast; a whole-body framing at a closer zoom keeps the feet "
        "above the title-safe bottom (the head first). A jump is never lowered for the camera: it eases out or "
        "rises (a zoom you give is kept); a y you fix holds (noted). A zoom you give is never widened: a pair it "
        "cuts is noted. With duration or fit, keys "
        "never lengthen the clip (a key past the end is dropped or cut, noted); without, the clip runs until the last key arrives. The auto pan never follows a "
        "character sent off screen.",
        "- Check a render: the result's Measured lines and Report notes are engine facts (positions, draw order, "
        "expressions, camera); the alt text is the call, not proof. Look with the result's last line: inspect_media "
        "path=\"gallery:<id>\" at_beats=true (frames of the saved file at the beat times) or at=[seconds]. Never "
        "edit or parse the output file. Iterate on the spec file the first render wrote (result line Spec file: "
        "the whole spec): edit it, then from_workspace=<file> replace=<id>; a replace renders exactly what it is "
        "sent (no field carried over).",
        "- Does X do Y? Render a tiny probe and read its Measured lines: " + probe_call(),
    ])


TOP_KEYS = {
    "characters": "the cast", "beats": "what they do", "scenery": "backdrop", "ground": "ground line",
    "captions": "bubble (default)|subtitle|false (say lines)", "fit": "clip length, beats scaled", "duration": "clip length",
    "end_hold": "seconds held at the end", "fps": "frames per second", "loop": "true|false|count",
    "perspective": "0-1, size with depth (0 flat, default)",
    "width": "px", "height": "px", "title": "", "alt": "alt text", "background": "colour or none (transparent)",
    "font": "", "theme": "dark|light", "style": "art style", "layers": "named layers",
    "elements_back": "scene elements behind", "elements_front": "scene elements in front",
    "shadow": "ground shadows true|false (shadows the same)", "camera": "about=camera",
    "finish": "frame effects, about=effects (effects the same)", "audio": "about=sound", "sounds": "about=sound",
    "markers": "about=sound", "snap": "about=sound", "still": "seconds: one still frame at that time",
}


def top_keys_line() -> str:
    return ("Top level (anything else is an error): "
            + ", ".join(f"{k} ({v})" if v else k for k, v in TOP_KEYS.items()) + ".")


def describe(about: str = "") -> str:
    """Model-facing reference: the contract box, then L1 first and compact; about=rig / motion for the deeper
    levels."""
    from src.gallery.visuals import assets as AS
    rig_names = ", ".join(AS.item_ids())
    clip_names = ", ".join(M.names())
    l1 = contract() + "\n" + (
        "recipe cutout: rigged characters acting out beats (cutout animation). L1, names only: characters [{id, rig, "
        "at, facing left|right, scale " + "|".join(SIZES) + ", z; label, colours {part: colour}, anchor, cover {by, "
        "share | part " + "|".join(_C.CUTOUT_COVER_PARTS) + ", from, until, vary, seed} (scenery hides it that much, measured), shadow: "
        "about=rig}], beats [{who, do, to, start, wait, length, speed, "
        "gap, flee, react, facing, z}] in order (1920x1080 frame; at / y take px, \"NN%\" and the shared words; "
        "z = depth in the layer: a number, higher in front, or \"ground\"; a beat's z holds from its start); scenery " + "|".join(SCENERY) + " or {preset, grass, flowers, trees (each a count, " + "|".join(AMOUNTS)
        + " or {amount, only | except: [x0, x1] (px, \"NN%\" or position words), vary: {x, y, size, rotate, "
        "flip} (the most each item differs; false = none; default: uneven clumps and gaps, mixed sizes and kinds, some "
        "mirrored), seed}; trees also distance: near | middle | far | metres behind the cast (default middle, forest "
        "near)), grass_size (a character id, or {like: id, times: 0.5}; default: real size), tree_size (x real size: tiny ... huge or " + "-".join(f"{x:g}" for x in _C.CUTOUT_TREE_SIZE_RANGE)
        + "; default: real size, smaller only to keep the nearest crowns in view), tree_rows 1-4 (forest: 3), "
        "front_rows 1-3 (rows of "
        "front grass below the cast's feet), clouds, sun, rainbow (true/false), wind " + "|".join(WINDS) + ", areas "
        "[{at (px, \"NN%\", a position word or a character id), width, plants " + "|".join(_C.CUTOUT_AREA_PLANTS)
        + " or {grass, flowers, trees: " + "|".join(_C.CUTOUT_AREA_AMOUNTS) + "}, depth "
        + "|".join(_C.CUTOUT_AREA_DEPTHS) + ", vary, seed}] (every scenery plant in that strip: open ground, a path, a thicket); "
        "vary / seed are the same everywhere (scattered pieces, cover, what an area adds)}, or {room: <set> | {set, "
        "size, walls, floor, ceiling, slots}} (an interior: walls, floor, furniture in named slots; about=rooms); "
        "ground "
        + "|".join(GROUNDS) + " (or px, \"NN%\" of the height, a y word).\n"
        "  A beat to [x, y] moves onto that ground line. Front grass stands below the nearest feet, back grass "
        "at or above the furthest, trees in rows behind it, size x how far back they stand (distance, like the "
        "hills; only the backdrop shrinks with distance). Cast size = real size; top-level perspective 0-1 "
        "(default 0) makes it real size x depth: smaller further back (higher on screen), bigger nearer, changing "
        "along a walk.\n"
        f"  rigs (asset library): {rig_names} (+ your saved rigs). A plain name is drawn in the default art style "
        f"(setting); pick one with style {'|'.join(_C.ASSET_STYLES)} (top level: the whole cast and scenery; on a "
        f"character: that one) or rig \"<style>/<item>\"; variant "
        f"{{param: value}}, view, state (a state name is also a do: it eases from the drawn state). A prop motion "
        f"the item does not suit (a spinning bed) plays with a note. blink false | {{every: [min, max] s}}. "
        f"motions (do): {clip_names}, pose (+ saved motions). {_motion_kinds()}\n"
        "  at / to: " + ", ".join(_PLACE_WORDS) + " or a character id (to a character = chase it: stops gap "
        "behind it on its ground line, aiming where it will be; flee true = the chased one "
        "runs off with its own gait, or flee \"hop\" etc.; react on a touch pounce: flinch (default, jumps back and "
        "cowers) | flee (bolts out of the frame) | none). start: none (default) = after the beat above ends (and the beats started with it; never inside "
        "this character's own running beat: the list is the story) | with_previous (together with the beat above) | "
        "seconds. wait / length / blend: " + "|".join(TIMINGS) + ". speed: "
        + "|".join(SPEEDS) + " (default: a pace that reads on screen, walk about " + "-".join(f"{x:g}" for x in _C.CUTOUT_GAIT_PACE["walk"])
        + ", run " + "-".join(f"{x:g}" for x in _C.CUTOUT_GAIT_PACE["run"]) + " frame widths a second, by quicker "
        "or slower steps; faster = longer strides first, then quicker steps; a length is kept). gap: " + "|".join(GAPS)
        + ". facing: " + "|".join(FACINGS) + "|<character id> (auto = the way it moves; <id> = towards that "
        "character, turning if it must; a standing character that changes facing "
        f"turns in {_C.CUTOUT_TURN_SECONDS:g}s first, then the beat's motion and expression play). Characters idle "
        "between beats, blink, and get small per-character differences (vary false = exact). A say beat that would "
        "start during another character's jump or turn waits until it settles (start in seconds overlaps them).\n"
        "  fit / duration / fps (top level): the contract box above.\n"
        "  " + top_keys_line() + "\n"
        "  enter (on a character): rise | drop | fade, or {effect, start, length}: comes up from below its ground "
        "line, drops in or fades in. emphasis (on a character): {start, length}: grows ~12 % from its feet and "
        "settles.\n"
        "  face (on a character): true | an expression name (" + "|".join(_face_names()) + "): its starting "
        "face; the rig's own eyes, brows and mouth change drawings (blinks, lip sync, look_at too; nothing drawn over "
        "it; about=face).\n"
        "  say (on a beat): \"text\" the character speaks from the beat start (its mouth part follows "
        "the words; no voice in an animation). Each line shows as a speech bubble on its speaker (tail just above "
        "the drawn head; beside it with no room above; speaker off screen: at that frame edge with its name). "
        "captions (top level): bubble (default) | subtitle | false; caption (on the beat): the same, that line only. "
        "A say beat with no who = narration: a subtitle. A subtitle (bottom centre; covered: the speaker's side, "
        "then top) names its speaker when 2+ characters are in frame (report Captions line: who, where). Each stays fully shown at least "
        f"{_C.CUTOUT_CAPTION_BASE_SECONDS:g}s + {_C.CUTOUT_CAPTION_PER_CHAR_SECONDS:g}s a character. The alt text "
        "quotes them. To hear a line: edit_video narration clip + beat line.\n"
        "  expression (on a beat): an expression name from the beat start (how long: the contract box, temporary).\n"
        "  jump (on a beat): true | " + "|".join(f"{k} {x:g}" for k, x in _C.CUTOUT_JUMP_HEIGHTS.items())
        + " x its height - a gravity hop at the beat start (squash, stretch, dust), never lowered for the camera: a "
        "camera close on it eases out round the jump (its own framing zoom only: a zoom the call gives or a key "
        "moving then is kept), then rises with what is left (noted); a camera y the call fixes holds the frame (the head may leave "
        "it; the report names that key).\n"
        "  land (on a beat): true - squash + dust where it comes down at the beat end. bounce / settle (on a beat): "
        "about=physics.\n"
        "  Example: " + LEVEL_EXAMPLES[1] + "\n"
        "  Talk + jump example: " + L1_TALK_EXAMPLE + "\n"
        + describe_layers(short=True) + "\n"
        "  L2: numbers instead of words (seconds, x px or [x, y] / [x, y, z], speed / scale multipliers, gap px, "
        "\"NNpx\" or \"NN%\" of the width), params {"
        + ", ".join(M.COMMON_PARAMS) + "}, times (cycles), blend s. L3: do pose with pose {joint: deg} or keys "
        "[{t, pose, root {x, y, rotate}, ease}] (holds until the next beat; hold false = back to rest), "
        "path [[x, y], ...] (px, \"NN%\" or position words) + speed_curve steady|ease_in|ease_out|"
        "ease_in_out, elements_back / elements_front (scene elements). Attach (connect anything to another "
        "one's part): character / element attach {to, part, point "
        + "|".join(_C.ATTACH_POINTS) + " (default top for a character, centre for an element), at [dx, dy] or "
        "[dx, dy, z] (from the point: px, \"NNpx\" or \"NN%\" of the frame; dx mirrors with the carrier's facing; z = "
        "the rider's depth in its layer), follow position|position_rotation|position_rotation_scale, from, until "
        "(seconds or {\"beat\": n})} (a list = keyed "
        "attach / detach); a beat's to {id, part} aims any motion at a moving part, attach true connects at its end, "
        "detach true lets go at its start (a jump onto / off a sailing boat). L4: inline rig / motion dicts, map "
        "{clip joint: rig part}; save them (animate_puppets action=save_rig / save_motion) so any call can use them by "
        "name. about=rig, about=motion: formats. Units, ground line, at / to / gap, sizes and facing: about=placement; "
        "axes and rotation sign on every surface: about=coordinates.")
    if about in ("layers", "layer", "cutout_layers", "cutout_layer", "stacking"):
        return describe_layers()
    if about in ("rig", "rigs"):
        return describe_rigs()
    if about in ("motion", "motions", "clip", "clips"):
        return describe_motions()
    return l1


def _motion_kinds() -> str:
    """Which do motions travel and which are layers (the do list is names only)."""
    trav = [n for n in M.names() if (M.builtin(n) or {}).get("travel")]
    lay = [n for n in M.names() if (M.builtin(n) or {}).get("additive")]
    return (f"Travelling ({', '.join(trav)}): with to they stop there; without to they keep going "
            "(2 cycles, a one-shot once; times / length set how far) and may leave the frame (noted). Layers ("
            f"{', '.join(lay)}): play over the rest motion for the beat's length, or over a running beat with "
            "layer \"add\".")


def describe_layers(short: bool = False) -> str:
    """The named-layer keys on cutout pieces (layering.py does the drawing)."""
    pieces = "|".join(_C.CUTOUT_SCENERY_PIECES)
    line = (
        "  Layers (planes; about=cutout_layers): any character / prop / plant takes layer \"<name>\" (built-ins "
        + ", ".join(_C.LAYER_NAMES) + "; the cast is in " + _C.LAYER_DEFAULT + "; declare others in top-level layers "
        "[{name, depth (parallax with a camera), opacity, blur, blend, effects, hidden}], back to front), above / "
        "below \"<id>\" (right over / under that character, scenery piece or element, in its layer) or front / "
        "back true (top / bottom of its layer). scenery layer \"<name>\" (all of it) or {" + pieces + ": name} "
        "splits the scenery (default: front_grass foreground, the rest background; piece names are ids for "
        "above / below). elements_back / elements_front take the same keys. Attached pieces follow what carries "
        "them; z on any piece is its absolute depth in its layer (a number, higher = in front; \"ground\" = lower "
        "feet in front, every frame); a beat's z (number) holds from its start; "
        "a beat's layer / above / below / front / back restacks its character from the beat start (layer "
        "\"add\" stays an additive motion). No keys: the old order (cast order, attached over carrier).\n"
        "  Four planes example: " + LAYERS_EXAMPLE)
    if short:
        return line
    return "\n".join([
        "Cutout layers (the same keys as scene layers, about=layers):",
        line.strip(),
        "- In-layer order without above / below: backdrop, elements_back (background); the cast and the scenery "
        "plants by ground line (lower = in front; level: cast order, a chased one over its chaser, attached over "
        "carrier; midground); front grass nearer than everyone, elements_front (foreground); captions (top). A "
        "scenery piece named by layer / above / below keeps that place instead.",
        "- depth on a layer = parallax when a camera moves (0 = with the cast, 1 = half as fast, negative = "
        "nearer); the backdrop's sky / hills keep their own depths; front_grass takes its layer's depth if the "
        "layer has one.",
        "- hidden: true leaves a layer out (a note says what); opacity / blur / blend / effects act on the whole "
        "layer.",
        "- Beat restack: {\"who\": \"fox\", \"do\": \"walk\", \"to\": \"right\", \"layer\": \"foreground\"} "
        "draws the fox in foreground from that beat's start (before it: where the character said).",
    ])


def describe_rigs() -> str:
    return "\n".join([
        "Rigs (L4; build once, save, then any call uses the name at L1). A rig: {name, base (start from a "
        "library asset: fox, simple/fox, ...; colours merge, parts replace by id, remove [ids]), kind "
        + "|".join(R.KINDS) + ", unit (px = hip height; motion offsets / travel scale with it), root (part turned "
        "for whole-body moves), colours {slot: #rrggbb} (shapes use \"$slot\"), line {colour, width} (outline), "
        "gait (motion it flees with, e.g. hop), parts [...], map {part id: standard joint}}.",
        "Part: {id, parent, joint [x, y] (pivot), std (standard joint name), z (draw order; far limbs < 0 < near "
        "limbs), lag (s follow-through), shapes [...] | image {ref, crop [x, y, w, h], at [x, y], w, h} | sprite "
        "{ref, cols, rows, frame, at, w, h}, swaps {name: {shapes | image | sprite}} (eyes closed, mouths; motions "
        "pick them with swap)}. Coords: facing right, y down, ground y = 0, x = 0 under the body; list parents "
        "first.",
        "Shapes: ellipse {cx, cy, rx, ry, rotate}, circle {cx, cy, r}, capsule {a [x, y], b [x, y], r, r2} "
        "(tapered limb), poly {points, smooth}, line {points, width}, path {d}; each fill, stroke, stroke_width, "
        "opacity.",
        "Standard joints: " + ", ".join(R.STD) + ". Quadrupeds: front legs arm_*, hind legs leg_*; r = near "
        "side, l = far side. Missing joints just skip that channel.",
        "From a picture: generate_image, edit_image action=rembg (transparent background), animate_puppets "
        "action=split_image image_id=<id> (piece boxes), then one part per piece with image {ref, crop}. From a "
        "sprite sheet: sprite parts, swaps = other cells.",
        "Assets: asset {id, name, emoji, group, subgroup, tags, style " + "|".join(_C.ASSET_STYLES)
        + ", kind " + "|".join(_C.ASSET_KINDS) + ", template (standard joints per kind), size_cm (real height: "
        "real-size casts), ground [x, y], drawn (view)}, states {name: {joint: degrees | drawing | {rotate, x, y, "
        "swap}}} (beats: do \"<state>\"; character state), views {three_quarter|front: same} (character view), "
        "variants {param: {value: {colours, swaps}}} (character variant {skin_tone: dark}).",
        "Render (how it is drawn; a style sets it): render {outline silhouette (default: one outline round the "
        "body, near limbs outlined over it, no seams) | parts | none, outline_weight (share of size), shade tone "
        "(fills \"$slot.shade\" / \"$slot.light\" mark regions) | light (shadow edge away from the light, "
        "highlight 0-1: lit rim), light (deg), shade_amount, mode fill | line_icon (one line weight, paper fill, "
        "accent [slots]) | pixel (pixel_cells, rig palette; raster only), paper_shadow / grain / edge (papercraft)}.",
        "More part keys: swing (0-1.5 share of a clip's turns; 0 holds it), length (bone px), rest (deg at rest), "
        "label, emit (rain | snow | steam | {preset, dir down|up, copies 1-6, period, distance, drift, grow, fade}: "
        "falling / rising copies), steady (keeps its angle under a root spin); parts glow, glow_2 ... (flicker). "
        "More rig keys: gait, merge_outline [part ids] (one outline), limits {joint: [min, max] | false}, "
        "description, label. Library items: list_rigs; character style, variant {colour | skin_tone | hair | the "
        "item's own}, state, view, shadow (true | false | ellipse | long | none | {on, kind, opacity, size, "
        "softness}; also top level), attach (about=attach); about=guide_library_assets.",
        "Save: animate_puppets action=save_rig rig={...}; find_visual action=list kind=rig; action=show kind=rig name=fox (a library asset in full as "
        "an example); delete_rig / restore_rig name=. A new library asset in every style: about=guide_assets."])


def describe_motions() -> str:
    return "\n".join([
        "Motions (L4; build once, save, then any call uses the name at L1 on any rig with those joints). A "
        "motion: {name, kind cycle|once, length (s per cycle / whole one-shot), travel (rig units moved per cycle; "
        "the engine keeps feet planted, stepping at the pace the rig's legs need), advance [[u, 0-1]] (share of the "
        "travel by u: a one-shot's, or a travelling cycle's own profile per cycle, e.g. a hop moves in the air), "
        "additive (layer on top), for [rig kinds], blend (s), params {name: {default, min, max}}, channels {joint: "
        "{prop: keys | expression}}, by_kind {rig kind: {joint: ...}}, by_plan {body plan: {use (another clip's "
        "name), length, travel, contacts, params {name: default}, channels}} (hoofed, paw, hopping, long_neck, "
        "heavy, upright, hovering (no feet), leaning (trunk level over two legs), perching, waddling: the asset's plan "
        "picks it; walk on a cow = the hoofed walk), follow [{chain [joints], delay (phase), gain}], contacts "
        "{joint: [[u0, u1]]} (feet on the ground), air true | false | [[u0, u1]] (off the ground on purpose: a jump, a "
        "float; true = nothing under it: it climbs, hangs or swims, feet and tail may go below its line; left out: while root "
        "y is keyed above rest)}. Otherwise the body is set down on the ground on every "
        "figure (lying, sitting, rolling: the lowest limb, trunk or head touches; tails, wings, hems and capes trail), "
        "so root y needs no tuning per figure.",
        "joint: a standard joint, a part id, or root (whole body: x, y in rig units, y down; rotate). prop: rotate "
        "(deg, + clockwise), x, y (rig units; \"NNpx\" = rig px), scale, scale_x / scale_y (squash & stretch of that part's own drawing "
        "about its joint; children keep theirs), swap (drawing name, \"\" = default), z, aim (wing, tail, ear: where it "
        "points instead of how far it turns, the same on every drawing: keys [[u, degrees | \"rest\"]], a clock seen from "
        "the side: 0 up, 90 ahead, 180 down, 270 behind; it still turns with the body part it hangs on; the shorter way "
        "round from key to key, \"rest\" = as drawn; wins over rotate). keys [[u, value, "
        "ease]] with u = phase 0-1 (cycles wrap: make the last key match the first); expression strings of p "
        "(phase), t (s), dur, and params, e.g. \"-22*stride*sin(tau*p)\" (whole turns of p loop seamlessly).",
        "Common params (every motion): " + ", ".join(f"{k} (default {d:g}, {lo:g}-{hi:g})"
                                                     for k, (d, lo, hi) in M.COMMON_PARAMS.items()) + ".",
        "Tails, ears, stems and hair also spring after moves on their own (params overlap scales it).",
        "Props (objects, vehicles, sky): drift, float, spin, pulse, shake (ring / buzz), flicker (glow parts), "
        "rain / snow / steam (an emit part), sway; vehicles drive, sail. root also takes spin (turns about the "
        "drawing's centre) and pulse (grows about it). Body plans: walk / run / gallop on a library animal play its "
        "plan's gait (hoofed, hopping, long_neck, heavy, waddling ...). hold: a one-shot's last pose stays. Eases: "
        + ", ".join(M.EASES) + ". Using library items: about=guide_library_assets; building clips: "
        "about=guide_build_rigs.",
        "Save: animate_puppets action=save_motion motion={...}; find_visual action=list kind=motion; action=show kind=motion name=walk (built-in as an "
        "example); delete_motion / restore_motion name=. Python (L4): outis_anim rig helpers (Motion, wave, keys, "
        "save) write the JSON for save_motion.",
        "Built-in: " + "; ".join(M.describe_clip(M.builtin(n)) for n in M.names()),
        _verbs_line()])


def _verbs_line() -> str:
    """The verbs table's catalogue line (played as beats over the primitives)."""
    from src.gallery.visuals import verbs as VB
    return VB.describe()
