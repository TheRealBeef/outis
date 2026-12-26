"""Scene pre-pass for camera and staging, sound sync and frame effects.

``expand(fields)`` runs first in ``scene.validate`` (no-op unless one of these is present) and returns a plain
scene: the elements wrapped in camera groups, letterbox bars / safe-area guides on top, finish layers on top,
``_post`` = frame effects for ``effects.apply``, and time references resolved.

Scene keys (all optional):
- element ``depth`` (top-level elements: 0 = the camera plane, 1 = moves half as much, "screen" = fixed to the
  frame) and ``layers`` [{name, depth, elements}] (drawn first, back to front).
- ``finish``: the frame effect stack (``effects.py``: passes + look finish layers).
- ``markers`` / ``audio`` / ``snap`` / ``sounds``: ``soundsync`` (``audio`` and ``markers: "video"`` are read for
  the owner in ``resolve_sources`` before validation).

Camera maths: the camera looks at (cx, cy) with zoom z and roll r. A layer of depth d moves with factor
p = 1 / (1 + d): its group has origin (W/2, H/2), scale z^p, rotate r (+ = the picture turns clockwise, like every
rotate) and offset -p * (c - (W/2, H/2)).
"""
from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals.schema import VisualError
from src.gallery.visuals.words import close as _close, snake as _snake

KEYS = ("camera", "layers", "finish", "markers", "audio", "snap", "sounds")
_CAM_KEYS = ("framing", "shot", "subject", "other", "follow", "lag", "lead", "deadzone", "zoom", "x", "y", "rotate",
             "bounds", "shake", "keys", "letterbox", "safe", "ease", "lead_room")
_CAM_ROTATE_ALIASES = ("rotation", "angle", "roll")
_KEY_KEYS = ("t", "length", "framing", "shot", "subject", "other", "follow", "zoom", "x", "y", "rotate", "ease", "cut")
_FRAMING_ALIASES = {"ws": "wide", "long": "wide", "establishing": "wide", "fs": "full", "ms": "medium",
                    "mid": "medium", "cu": "close", "close_up": "close", "closeup": "close", "ecu": "extreme_close",
                    "extreme_close_up": "extreme_close", "ots": "over_the_shoulder", "over_shoulder": "over_the_shoulder",
                    "two": "two_shot", "twoshot": "two_shot"}


def _has_depth(els: Any) -> bool:
    return isinstance(els, list) and any(isinstance(e, dict) and "depth" in e for e in els)


def wants(fields: Any) -> bool:
    if not isinstance(fields, dict) or fields.get("_staged"):
        return False
    from src.gallery.visuals import soundsync as S
    low = {_snake(k) for k in fields}
    return bool(low & set(KEYS)) or _has_depth(fields.get("elements")) or S.has_refs(fields)


# ── sources (owner-side, before validation) ───────────────────────────────

def resolve_sources(fields: Any, owner: Optional[str], session_id: Optional[str]) -> Tuple[Any, List[str]]:
    """``audio`` (a music file: beats detected, cached) and ``markers: "video"`` (the chat's timeline) -> a
    markers list in ``_markers``; the stored spec keeps the names. (fields, notes)."""
    if not isinstance(fields, dict):
        return fields, []
    inner = fields.get("scene") if isinstance(fields.get("scene"), dict) else fields
    audio, marks_raw = inner.get("audio"), inner.get("markers")
    if audio in (None, "") and not isinstance(marks_raw, str):
        return fields, []
    from src.gallery.visuals import soundsync as S
    notes: List[str] = []
    found: List[Dict[str, Any]] = []
    if audio not in (None, ""):
        from src.gallery.visual_sources import _workspace_path
        src = audio.get("src") if isinstance(audio, dict) else audio
        meter = int(audio.get("meter") or 4) if isinstance(audio, dict) else 4
        path = _workspace_path({"source": str(src)}, owner, session_id, label="audio")
        try:
            res = S.analyse_file(path, decode=S.sandbox_decoder, meter=meter)
        except S.SoundError as exc:
            raise VisualError(f"audio: {exc}")
        found += S.markers_of(res, source="audio")
        notes.append(f"audio: {res['tempo']:g} BPM, {len(res['beats'])} beats ({res['duration']:g}s)")
    if isinstance(marks_raw, str):
        found += _video_markers(marks_raw, owner, session_id)
    out = dict(inner)
    out["_markers"] = found
    if isinstance(marks_raw, str):
        out.pop("markers", None)
    return ({**fields, "scene": out} if inner is not fields else out), notes


def check_sounds(sounds: Any, owner: Optional[str]) -> None:
    """Each ``sounds[].sfx`` names a sound in the owner's library (bundled + their own), checked when visual-tool
    makes the visual rather than when a video render plays it (the Studio preview only notes it:
    routes/visuals._sfx_notes). VisualError lists the names."""
    if not isinstance(sounds, list) or not sounds:
        return
    from src.gallery import sfx as SFX
    names: Optional[List[str]] = None
    bad: List[str] = []
    for i, snd in enumerate(sounds):
        if not isinstance(snd, dict):
            continue
        raw = snd.get("sfx")
        if raw in (None, ""):
            bad.append(f"sounds[{i}].sfx: needed (a sound name)")
            continue
        if names is None:
            names = [r["name"] for r in SFX.list_sounds(owner)]
        if not isinstance(raw, str) or SFX.clean_name(raw) not in names:
            bad.append(f"sounds[{i}].sfx: no sound {raw!r}{_close(SFX.clean_name(raw), names)}")
    if bad:
        joined = "; ".join(bad)
        raise VisualError(joined + ("" if joined.endswith("?") else ".") + " Sounds: " + ", ".join(names or [r["name"] for r in SFX.list_sounds(owner)])
                          + " (find_cuts action=sfx lists them with tags)")


def _video_markers(raw: str, owner, session_id) -> List[Dict[str, Any]]:
    """The chat's video timeline markers (+ its sound-effect clips) through the ``video.timeline_markers`` hook
    (src/app/core_hooks.py: video sits above the gallery)."""
    from core import hooks
    word, _sep, vid = raw.partition(":")
    if _snake(word) != "video":
        raise VisualError('markers: a list of {t, kind, label} or "video" / "video:<id>" (the chat\'s timeline)')
    found = [r for r in hooks.run("video.timeline_markers", owner, session_id, vid or None) if r is not None]
    if not found:
        raise VisualError("markers: no video timeline in this chat to read markers from (edit_video makes one)")
    if isinstance(found[0], str):
        raise VisualError(f"markers: {found[0]}")
    return found[0]


# ── the pre-pass ──────────────────────────────────────────────────────────

def expand(fields: Any) -> Any:
    """Plain scene fields (see the module docstring); VisualError with path-named fixes."""
    if not wants(fields):
        return fields
    from src.gallery.visuals import soundsync as S
    if isinstance(fields.get("scene"), dict):
        fields = {**{k: v for k, v in fields.items() if k != "scene"}, **fields["scene"]}
    low = {_snake(k): v for k, v in fields.items() if not str(k).startswith("_")}
    out = {k: v for k, v in fields.items() if _snake(k) not in KEYS
           and k not in ("_markers", "_cast", "_pair_note", "_auto_camera", "_route", "_duration_fixed")}
    low["_cast"] = [c for c in (fields.get("_cast") or []) if isinstance(c, str)]
    low["_pair_note"] = str(fields.get("_pair_note") or "")
    low["_auto_camera"] = bool(fields.get("_auto_camera"))
    low["_route"] = str(fields.get("_route") or "scene")
    # The clip length was asked (a cutout's duration / fit; a scene's own duration): camera keys never
    # lengthen it
    low["_duration_fixed"] = bool(fields["_duration_fixed"]) if "_duration_fixed" in fields else \
        low["_route"] == "scene" and low.get("duration") not in (None, "")
    notes: List[str] = []
    errs: List[str] = []
    marks: List[Dict[str, Any]] = []
    try:
        if isinstance(low.get("markers"), list):
            marks += S.clean_markers(low["markers"])
        elif low.get("markers") not in (None, ""):
            errs.append('markers: a list of {t, kind, label} ("video" is read when the visual is made in a chat)')
    except S.SoundError as exc:
        errs.append(str(exc))
    marks += list(fields.get("_markers") or [])
    marks += list(S.MARKERS.get() or [])
    if low.get("audio") not in (None, "") and not fields.get("_markers"):
        errs.append("audio: the music file is read when the visual is made (draw_custom / animate_puppets in a chat, or the Gallery); "
                    "here give markers [{t, kind}] instead")
    marks.sort(key=lambda m: m["t"])
    if S.has_refs(out):
        try:
            out = S.resolve_times(out, marks)
        except S.SoundError as exc:
            errs.append(str(exc))
    for key in ("finish", "layers", "camera"):
        if S.has_refs(low.get(key)):
            try:
                low[key] = S.resolve_times(low[key], marks, "effects" if key == "finish" else key)
            except S.SoundError as exc:
                errs.append(str(exc))
    sounds = low.get("sounds")
    if sounds not in (None, "", []):
        if not isinstance(sounds, list):
            errs.append('sounds: [{"t": 1.2, "sfx": "pop"}]')
        else:
            try:
                out["_sounds"] = S.resolve_times(sounds, marks, "sounds")
            except S.SoundError as exc:
                errs.append(str(exc))
            notes.append(f"Sounds are silent here ({len(sounds)} timed); use this visual as an edit_video "
                         "animation clip to hear them")
    snap = low.get("snap")
    if snap not in (None, "", False):
        to, within = _snap_args(snap, errs)
        if to and marks:
            out, moved = S.snap_scene(out, marks, to, within)
            notes.append(f"snap: {moved} key time(s) moved onto the nearest {to}")
        elif to:
            notes.append("snap: no markers here (give audio or markers); keys left as they are")
    passes: List[Dict[str, Any]] = []
    top: List[Dict[str, Any]] = []
    W, H = _size(low)
    if low.get("finish") not in (None, "", []):
        from src.gallery.visuals import effects as SP
        passes, elem_parts, ferrs = SP.clean(low["finish"], frame=(W, H), notes=notes)
        errs += ferrs
        if elem_parts and not ferrs:
            layers, lerrs = SP.element_layers(elem_parts, W, H)
            errs += lerrs
            top += layers
    cam_raw = low.get("camera")
    layered = low.get("layers") not in (None, "", []) or _has_depth(out.get("elements"))
    if errs:
        raise VisualError(f"Invalid {low['_route']}:\n- " + "\n- ".join(errs[:12]) + _reference("camera", describe()))
    if cam_raw not in (None, "", False) or layered:
        out, cnotes, extra = _stage(out, low, cam_raw, W, H)
        notes += cnotes
        top = extra + top
    if top:
        out["elements"] = list(out.get("elements") or []) + top
    last = out.pop("_post_last", None) or []
    if passes or last:
        out["_post"] = passes + last
    out["_staged"] = True
    out["_staging_notes"] = notes
    return out


def _size(low: Dict[str, Any]) -> Tuple[int, int]:
    from src import constants as C
    dw, dh = C.VISUAL_SCENE_DEFAULT_SIZE
    try:
        return int(float(low.get("width") or dw)), int(float(low.get("height") or dh))
    except (TypeError, ValueError):
        return dw, dh


def _snap_args(raw: Any, errs: List[str]) -> Tuple[Optional[str], float]:
    from src import constants as C
    from src.gallery.visuals.soundsync import SNAP_TO
    if raw is True:
        raw = "beat"
    if isinstance(raw, str):
        raw = {"to": raw}
    if not isinstance(raw, dict):
        errs.append('snap: "beat" or {"to": beat|downbeat|onset|marker|any, "within": 0.15}')
        return None, 0.0
    to = _snake(raw.get("to") or "beat")
    if to not in SNAP_TO:
        errs.append(f"snap.to: one of {', '.join(SNAP_TO)}" + _close(to, SNAP_TO))
        return None, 0.0
    try:
        within = float(raw.get("within", C.SOUND_SNAP_WITHIN))
    except (TypeError, ValueError):
        errs.append("snap.within: seconds (a number)")
        return None, 0.0
    return to, max(0.0, min(2.0, within))


# ── camera ────────────────────────────────────────────────────────────────

def _framing(raw: Any, path: str, errs: List[str]) -> Optional[str]:
    from src import constants as C
    f = _snake(raw)
    f = _FRAMING_ALIASES.get(f, f)
    if f not in C.CAMERA_SHOTS:
        errs.append(f"{path}: {raw!r} is not one of {', '.join(C.CAMERA_SHOTS)}" + _close(f, C.CAMERA_SHOTS))
        return None
    return f


def _num(errs: List[str], path: str, v: Any, lo: float, hi: float) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float("x" if isinstance(v, bool) else v)
    except (TypeError, ValueError):
        errs.append(f"{path}: a number from {lo:g} to {hi:g}, got {v!r}")
        return None
    if not math.isfinite(f) or not lo <= f <= hi:
        errs.append(f"{path}: {f:g} is out of range ({lo:g} to {hi:g})")
        return None
    return f


def _cam_aliases(low: Dict[str, Any]) -> Dict[str, Any]:
    """rotate's aliases (rotation, angle; roll on the camera) as on elements."""
    for k in _CAM_ROTATE_ALIASES:
        if k in low:
            v = low.pop(k)
            low.setdefault("rotate", v)
    return low


def clean_camera(raw: Any, ids: List[str], errs: List[str], cast: Optional[List[str]] = None) -> Dict[str, Any]:
    """Checked camera dict; ``ids`` = element ids it may point at; ``cast`` = a cutout's acting characters (wide /
    full with no subject frame them all)."""
    from src import constants as C
    from src.gallery.visuals.scene import EASINGS
    if isinstance(raw, str):
        raw = {"framing": raw}
    if isinstance(raw, list):
        errs.append('camera: an object, not a list; moves go in its keys: {"keys": [{"t": 0, "framing": "wide", '
                    '"subject": "<id>"}, {"t": 6, "length": 1.5, "framing": "close", "subject": "<id>"}]}')
        return {}
    if not isinstance(raw, dict):
        errs.append('camera: a framing name or {"follow": "<id>", "framing": "medium", "lag": 0.4}')
        return {}
    cam: Dict[str, Any] = {}
    low = _cam_aliases({_snake(k): v for k, v in raw.items()})
    for k in low:
        if k not in _CAM_KEYS:
            errs.append(f"camera.{k}: not a camera setting; use {', '.join(_CAM_KEYS)}" + _close(k, _CAM_KEYS))

    def idref(path: str, v: Any) -> Optional[str]:
        if v in (None, ""):
            return None
        s = str(v).strip()
        if s not in ids and not any(i.startswith(s + "-") for i in ids):
            names = _id_names(ids)
            errs.append(f"{path}: no element with id {s!r}" + (f"; ids: {', '.join(names[:24])}" if names
                                                              else "; give the element an \"id\"")
                        + _close(s, names))
            return None
        return s

    def state(src: Dict[str, Any], path: str) -> Dict[str, Any]:
        st: Dict[str, Any] = {}
        f = src.get("framing", src.get("shot"))
        if f not in (None, ""):
            st["framing"] = _framing(f, path + ".framing", errs)
        for k in ("subject", "other", "follow"):
            if k in src:
                st[k] = None if src[k] in (None, "", False) else idref(f"{path}.{k}", src[k])
        if "zoom" in src:
            st["zoom"] = _num(errs, path + ".zoom", src["zoom"], *C.CAMERA_ZOOM_RANGE)
        for k, (lo, hi) in (("x", (-1e5, 1e5)), ("y", (-1e5, 1e5)), ("rotate", (-3600, 3600))):
            if k in src:
                st[k] = _num(errs, f"{path}.{k}", src[k], lo, hi)
        if st.get("framing") in ("over_the_shoulder", "two_shot") and not (st.get("other") and (st.get("subject") or st.get("follow"))):
            errs.append(f"{path}: {st['framing']} needs subject (or follow) and other (the second element id)")
        if st.get("framing") in C.CAMERA_CAST_FRAMINGS and not (st.get("subject") or st.get("follow")) and cast:
            st["subject"], st["cast_frame"] = cast[0], True
        if st.get("framing") and not (st.get("subject") or st.get("follow")):
            errs.append(f"{path}.framing: say whom it frames: \"subject\": \"<id>\" (or follow)"
                        + ("; on a cutout wide / full alone frame the whole cast" if cast is None else ""))
        return {k: v for k, v in st.items() if v is not None}
    cam["base"] = state(low, "camera")
    cam["lag"] = _num(errs, "camera.lag", low.get("lag", 0.35 if low.get("follow") else 0.0), 0, C.CAMERA_LAG_MAX) or 0.0
    cam["lead"] = _num(errs, "camera.lead", low.get("lead", 0.0), 0, C.CAMERA_LEAD_MAX) or 0.0
    cam["deadzone"] = _num(errs, "camera.deadzone", low.get("deadzone", 0.0), 0, 2000) or 0.0
    lr = low.get("lead_room")
    cam["lead_room"] = None if lr in (None, "") else (_num(errs, "camera.lead_room", lr, 0, 1e5) or 0.0)
    ease = _snake(low.get("ease") or "in_out")
    if ease not in EASINGS:
        errs.append(f"camera.ease: one of {', '.join(EASINGS)}")
        ease = "in_out"
    cam["ease"] = ease
    b = low.get("bounds")
    if isinstance(b, str) and _snake(b) in ("none", "off"):
        cam["bounds"] = None
    elif b not in (None, ""):
        if isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                         for x in b) and b[2] > b[0] and b[3] > b[1]:
            cam["bounds"] = [float(x) for x in b]
        else:
            errs.append('camera.bounds: [x0, y0, x1, y1] (the world area the camera may show: px, "NN%" or position '
                        'words, x1 right of x0, y1 below y0) or "none" (default: the drawing and the frame)')
    sh = low.get("shake")
    if sh not in (None, "", False, 0):
        sh = {"amount": sh} if isinstance(sh, (int, float)) and not isinstance(sh, bool) else sh
        sh = {"amount": 6} if sh is True else sh
        if isinstance(sh, dict):
            cam["shake"] = {"amount": _num(errs, "camera.shake.amount", sh.get("amount", 6), 0, 200) or 0.0,
                            "speed": _num(errs, "camera.shake.speed", sh.get("speed", 9), 0.1, 60) or 9.0}
        else:
            errs.append('camera.shake: px or {"amount": 6, "speed": 9}')
    keys = low.get("keys")
    cam["keys"] = []
    if keys not in (None, "", []):
        if not isinstance(keys, list):
            errs.append('camera.keys: [{"t": 2, "framing": "close", "subject": "fox"}, ...]')
        elif len(keys) > C.CAMERA_KEYS_MAX:
            errs.append(f"camera.keys: at most {C.CAMERA_KEYS_MAX}")
        else:
            for i, k in enumerate(keys):
                p = f"camera.keys[{i}]"
                if not isinstance(k, dict):
                    errs.append(f"{p}: {{t, length, framing | x | y | zoom | rotate | follow, ease, cut}}")
                    continue
                kl = _cam_aliases({_snake(a): b for a, b in k.items()})
                for a in kl:
                    if a not in _KEY_KEYS:
                        errs.append(f"{p}.{a}: a key takes {', '.join(_KEY_KEYS)}" + _close(a, _KEY_KEYS))
                if isinstance(kl.get("t"), dict) and any(_snake(x) == "at_beat" for x in kl["t"]):
                    errs.append(f"{p}.t: at_beat times a key to a cutout's beats[] (recipe cutout); here give "
                                "seconds or a music time")
                    continue
                t = _num(errs, p + ".t", kl.get("t"), 0, 3600)
                if t is None:
                    if "t" not in kl:
                        errs.append(f"{p}.t: seconds, when this move starts")
                    continue
                ln = _num(errs, p + ".length", kl.get("length"), 0, C.CAMERA_KEY_LENGTH_MAX) \
                    if kl.get("length") is not None else None
                st = state(kl, p)
                for a in ("follow", "other"):
                    if a in kl and kl[a] in (None, "", False):
                        st[a] = None
                e = _snake(kl.get("ease") or ease)
                if e not in EASINGS:
                    errs.append(f"{p}.ease: one of {', '.join(EASINGS)}")
                    e = ease
                cut = bool(kl.get("cut"))
                cam["keys"].append({"i": i, "t": t, "state": st, "ease": e, "cut": cut,
                                    "length": 0.0 if cut else (ln if ln is not None else C.CAMERA_KEY_LENGTH_SECONDS),
                                    "length_given": ln is not None})
            cam["keys"].sort(key=lambda k: k["t"])
            for a, b in zip(cam["keys"], cam["keys"][1:]):
                if abs(a["t"] - b["t"]) < 1e-6 and (a["t"] > 1e-9 or (a["length_given"] and b["length_given"])):
                    errs.append(f"camera.keys[{b['i']}]: starts at {b['t']:g}s like camera.keys[{a['i']}]; put both "
                                "in one key (one move per start time)")
    lb = low.get("letterbox")
    if lb not in (None, "", False):
        cam["letterbox"] = _letterbox(lb, errs)
    cam["safe"] = bool(low.get("safe"))
    return cam


def _letterbox(raw: Any, errs: List[str]) -> Dict[str, Any]:
    from src import constants as C
    lb = {"ratio": C.CAMERA_LETTERBOX_DEFAULT, "colour": "#000000", "at": None, "duration": 0.6}
    if raw is True:
        return lb
    if isinstance(raw, (int, float)):
        raw = {"ratio": raw}
    if not isinstance(raw, dict):
        errs.append('camera.letterbox: true, a ratio (2.39) or {"ratio": 2.39, "at": 1.5, "duration": 0.6}')
        return lb
    r = _num(errs, "camera.letterbox.ratio", raw.get("ratio", lb["ratio"]), 1.0, 4.0)
    lb["ratio"] = r or lb["ratio"]
    if raw.get("colour") or raw.get("color"):
        from src.gallery.visuals.scene import _V
        chk = _V()
        lb["colour"] = chk.colour("camera.letterbox.colour", raw.get("colour") or raw.get("color"), allow_none=False) or "#000000"
        errs += chk.errors
    if raw.get("at") is not None:
        lb["at"] = _num(errs, "camera.letterbox.at", raw["at"], 0, 3600)
    lb["duration"] = _num(errs, "camera.letterbox.duration", raw.get("duration", 0.6), 0.0, 10) or 0.0
    return lb


def _id_names(ids: List[str]) -> List[str]:
    out: List[str] = []
    for i in [x for x in ids if not x.startswith("_")]:
        head = i.split("-", 1)[0] if "-" in i else i
        name = head if sum(1 for j in ids if j.startswith(head + "-")) > 1 else i
        if name not in out:
            out.append(name)
    return out


def _ids(els: Any, out: Optional[List[str]] = None) -> List[str]:
    out = [] if out is None else out
    if isinstance(els, list):
        for e in els:
            if isinstance(e, dict):
                if e.get("id"):
                    out.append(str(e["id"]))
                for k in ("children", "elements"):
                    _ids(e.get(k), out)
    return out


def world_box(d: Dict[str, Any], eid: str, t: float, visible: bool = False) -> Tuple[float, float, float, float]:
    """Scene-px bounds of element ``eid`` at ``t`` (after every parent transform); ``visible`` as in
    ``world_boxes``. KeyError when absent (or, visible, showing nothing)."""
    got = world_boxes(d, [eid], t, visible=visible)
    if eid not in got:
        raise KeyError(eid)
    return got[eid]


def _world_prep(d: Dict[str, Any]):
    """(validated dict, render context, group -> descendant ids) for repeated ``world_boxes`` calls."""
    from src.gallery.visuals import scene as SC
    dd, dflt = SC._with_defaults(d)
    r = SC._R(dd, SC._palette(None, dflt.theme, "classic"), {}, 1.0)
    r.font, r.app_font = dflt.font, dflt.app_font
    r.head = (dflt.heading[0], dflt.heading[1])
    inside: Dict[int, set] = {}

    def ids(nodes):
        out = set()
        for n in nodes:
            if n.id:
                out.add(n.id)
            if n.type == "group":
                sub = ids(n.children)
                inside[id(n)] = sub
                out |= sub
        return out
    ids(dd["nodes"])
    return dd, r, inside


def world_boxes(d: Dict[str, Any], eids: Any, t: float, prep=None, visible: bool = False
                ) -> Dict[str, Tuple[float, float, float, float]]:
    """``visible`` = drawn content only (scene._node_bbox visible: hidden variants, a faded group's children and
    background fills do not count; an element showing nothing is left out)."""
    from src.gallery.visuals import scene as SC
    dd, r, inside = prep or _world_prep(d)
    want = set(eids)
    out: Dict[str, Tuple[float, float, float, float]] = {}

    def walk(nodes, tt, m):
        for n in nodes:
            nt = tt - n.tshift
            if n.id in want:
                b = SC._node_bbox(n, r, nt, False, visible)
                if b is not None:
                    out[n.id] = SC._px_bounds(m, b)
            if n.type == "group" and inside.get(id(n), set()) & want:
                pr = SC._props(n, nt, r)
                if visible and (pr.get("opacity", 1) or 0) <= 1e-3:
                    continue
                loc = SC._local(n, pr, r, nt)
                mn = m if loc is None else SC._mul(m, loc)
                walk(n.children, nt, SC._move(mn, pr["x"], pr["y"]))
    walk(dd["nodes"], float(t), SC._ID)
    return out


def _wide_cast(ctx: "_Ctx", who: str, t: float, z: float, cx: float, cy: float) -> Tuple[float, float, float]:
    from src import constants as C
    spans, on = [], []
    for c in [who] + [c for c in ctx.cast if c != who]:
        try:
            b = ctx.box(c, t)
        except VisualError:
            continue
        feet = b[3] + ctx.lift(c, t)
        spans.append((b[0], b[2], feet - ctx.steady(c)[1], feet))
        if 0.0 <= (b[0] + b[2]) / 2 <= ctx.W:
            on.append(spans[-1])
    if len(spans) < 2:
        return z, cx, cy
    ux0, ux1 = min(s[0] for s in spans), max(s[1] for s in spans)
    uy0, uy1 = min(s[2] for s in spans), max(s[3] for s in spans)
    fit = 1.0 - 2 * C.CAMERA_SAFE_ACTION
    z = min(z, ctx.W * fit / max(1.0, ux1 - ux0), ctx.H * fit / max(1.0, uy1 - uy0))
    z = max(z, getattr(ctx, "zmin", 0.0))
    if on and len(on) < len(spans):
        ux0, ux1 = min(s[0] for s in on), max(s[1] for s in on)
        uy0, uy1 = min(s[2] for s in on), max(s[3] for s in on)

    def hold(c: float, a: float, b: float, size: float) -> float:
        half, pad = size / 2 / z, size * C.CAMERA_SAFE_ACTION / z
        lo, hi = b - half + pad, a + half - pad
        return min(max(c, lo), hi) if lo <= hi else (a + b) / 2
    return z, hold(cx, ux0, ux1, ctx.W), hold(cy, uy0, uy1, ctx.H)


def _frame_state(st: Dict[str, Any], t: float, ctx: "_Ctx") -> Tuple[float, float, float, float]:
    """(cx, cy, zoom, rotate) a key's state asks for at time t."""
    from src import constants as C
    W, H = ctx.W, ctx.H
    cx, cy, z = W / 2.0, H / 2.0, 1.0
    who = st.get("follow") or st.get("subject")
    f = st.get("framing")
    stand = None
    if who:
        x0, y0, x1, y1 = ctx.box(who, t)
        bw, bh = max(1.0, x1 - x0), max(1.0, y1 - y0)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        head = ctx.head(who, t) if f in C.CAMERA_HEAD_SHARE else None
        if st.get("other") and not f:
            b = ctx.box(st["other"], t)
            ux0, uy0, ux1, uy1 = min(x0, b[0]), min(y0, b[1]), max(x1, b[2]), max(y1, b[3])
            safe = 1.0 - 2 * C.CAMERA_SAFE_TITLE
            tall = max(ctx.steady(who)[1], ctx.steady(st["other"])[1])
            z = min(C.CAMERA_PAIR_MAX_ZOOM, C.CAMERA_PAIR_HEIGHT_FILL * H / tall,
                    W * safe / max(1.0, ux1 - ux0), H * safe / (tall * 1.6))
            cx, cy = (ux0 + ux1) / 2, uy1 - tall * 0.55
            stand = (uy1, tall)
            ctx.pair[round(t, 4)] = (ux0, ux1)
            ctx.slack[round(t, 4)] = max(0.0, (W * safe / z - (ux1 - ux0)) / 2)
        elif head is not None:
            hx0, hy0, hx1, hy1 = head
            share = C.CAMERA_HEAD_SHARE[f]
            hw, hh = ctx.steady(who, head=True)
            z = min(share * H / hh, share * 1.5 * W / hw)
            cx = (hx0 + hx1) / 2
            cy = (hy0 + hy1) / 2 + ctx.jump_lift(who, t) + (H / 2 - H * C.CAMERA_HEAD_AIM) / z
        elif f in C.CAMERA_FRAMINGS:
            sw, sh = ctx.steady(who)
            z = C.CAMERA_FRAMINGS[f] * H / sh
            if f in C.CAMERA_FRAMING_WIDTH:
                z = min(z, C.CAMERA_FRAMING_WIDTH[f] * W / sw)
            if f in C.CAMERA_FRAMING_LONG and sw > sh * 1.3:
                z = min(z, C.CAMERA_FRAMING_LONG[f] * W / sw)
            casted = (f == "wide" or st.get("cast_frame")) and bool(getattr(ctx, "cast", None))
            if casted:
                z, cx, cy = _wide_cast(ctx, who, t, z, cx, cy)
            feet = y1 + ctx.jump_lift(who, t)
            cy = feet - sh + sh * C.CAMERA_FRAMING_AIM[f]
            if f in C.CAMERA_FRAMING_WIDTH:
                stand = (feet, sh)
            if f not in C.CAMERA_FRAMING_WIDTH:
                cy += (H / 2 - H / 3) / z
            if st.get("other") and not (casted and st["other"] in ctx.cast):
                b = ctx.box(st["other"], t)
                ux0, ux1 = min(x0, b[0]), max(x1, b[2])
                safe = 1.0 - 2 * C.CAMERA_SAFE_TITLE
                z = min(z, W * safe / max(1.0, ux1 - ux0))
                cx = (ux0 + ux1) / 2
                cy = max(y1, b[3]) - sh * (1.0 - C.CAMERA_FRAMING_AIM[f])
                if f in C.CAMERA_FRAMING_WIDTH:
                    stand = (max(y1, b[3]), sh)
                if f not in C.CAMERA_FRAMING_WIDTH:
                    cy += (H / 2 - H / 3) / z
        elif f in ("over_the_shoulder", "two_shot"):
            a = (x0, y0, x1, y1)
            b = ctx.box(st["other"], t)
            if f == "two_shot":
                ux0, uy0, ux1, uy1 = min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])
                tall = max(ctx.steady(who)[1], ctx.steady(st["other"])[1])
                ctx.lift(who, t), ctx.lift(st["other"], t)
                foot = max(ctx._ground[who], ctx._ground[st["other"]])
                z = min(W * 0.8 / max(1.0, ux1 - ux0), H * 0.8 / max(1.0, tall * 1.15))
                cx, cy = (ux0 + ux1) / 2, foot - tall * 0.575
                ctx.two[round(t, 4)] = True
                stand = (foot, tall)
            else:
                bx, by = (b[0] + b[2]) / 2, b[1] + (b[3] - b[1]) * 0.3
                ax = (a[0] + a[2]) / 2
                z = C.CAMERA_OTS_FILL * H / max(1.0, b[3] - b[1])
                side = 1.0 if ax < bx else -1.0
                cx = bx - side * W * 0.12 / z
                cy = by + (H / 2 - H / 3) / z
                z = min(z, (W * 0.62) / max(1.0, abs(bx - ax)))
        if who and not f and not st.get("other"):
            cy += ctx.lift(who, t)
    if st.get("zoom") is not None:
        z = st["zoom"]
    zr = C.CAMERA_ZOOM_RANGE
    z = max(zr[0], min(zr[1], z))
    if stand is not None:
        cy = _feet_line(cy, z, stand[0], stand[1], H)
    if st.get("x") is not None:
        cx = st["x"]
    if st.get("y") is not None:
        cy = st["y"]
    return cx, cy, z, float(st.get("rotate") or 0.0)


def _feet_line(cy: float, z: float, ground: float, tall: float, H: float) -> float:
    """A whole-body framing at any zoom (a call's closer zoom included) keeps the ground line above the title-safe
    bottom (room under the feet; subtitles live there); when the body is too tall for that, its head stays
    inside action-safe instead (the feet crop first). A look-at already clear stays."""
    from src import constants as C
    feet_cy = ground - H * (0.5 - C.CAMERA_SAFE_TITLE) / z
    head_cy = ground - tall + H * (0.5 - C.CAMERA_SAFE_ACTION) / z
    want = max(cy, feet_cy)
    return want if want <= head_cy else max(cy, head_cy)


class _Ctx:
    def __init__(self, inner: Dict[str, Any], W: int, H: int):
        from src.gallery.visuals import scene as SC
        self.W, self.H = W, H
        spec = {k: v for k, v in inner.items() if k not in ("_staged",)}
        spec["_staged"] = True
        self.d = SC.validate(spec)
        self._cache: Dict[Tuple[str, float], Tuple[float, float, float, float]] = {}
        self.slack: Dict[float, float] = {}
        self.pair: Dict[float, Tuple[float, float]] = {}
        self.two: Dict[float, bool] = {}
        self.clamps: List[Tuple[float, float, float]] = []
        self.raised_at: List[Tuple[float, float]] = []
        self.moving: List[bool] = []

    def box(self, eid: str, t: float):
        key = (eid, round(t, 4))
        if key not in self._cache:
            if not hasattr(self, "_prep"):
                self._prep = _world_prep(self.d)
            if not hasattr(self, "_ids"):
                self.parts("")
            got = {}
            if eid in self._ids:
                got = world_boxes(self.d, [eid], t, self._prep, visible=True) or world_boxes(self.d, [eid], t,
                                                                                               self._prep)
            if eid in got:
                self._cache[key] = got[eid]
            else:
                parts = self.parts(eid)
                boxes = list((world_boxes(self.d, parts, t, self._prep, visible=True)
                              or world_boxes(self.d, parts, t, self._prep)).values())
                if not boxes:
                    raise VisualError(f"camera: element {eid!r} is not in the scene")
                self._cache[key] = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                                    max(b[2] for b in boxes), max(b[3] for b in boxes))
        return self._cache[key]

    def steady(self, eid: str, head: bool = False) -> Tuple[float, float]:
        """The subject's (or its head's) median (w, h) over the clip, for framing zooms."""
        if not hasattr(self, "_steady"):
            self._steady: Dict[Tuple[str, bool], Tuple[float, float]] = {}
        key = (eid, head)
        if key not in self._steady:
            dur = float(self.d.get("duration") or 0.0)
            get = (lambda t: self.head(eid, t)) if head else (lambda t: self.box(eid, t))
            boxes = [b for b in ([get(dur * i / 8) for i in range(9)] if dur > 0 else [get(0.0)]) if b]
            ws = sorted(b[2] - b[0] for b in boxes)
            hs = sorted(b[3] - b[1] for b in boxes)
            self._steady[key] = (max(1.0, ws[len(ws) // 2]), max(1.0, hs[len(hs) // 2]))
        return self._steady[key]

    def lift(self, eid: str, t: float) -> float:
        """Px the subject's feet are above its usual ground (median bottom over the clip) at t; 0 when on or below it."""
        if not hasattr(self, "_ground"):
            self._ground: Dict[str, float] = {}
        if eid not in self._ground:
            dur = float(self.d.get("duration") or 0.0)
            ys = sorted(self.box(eid, dur * i / 12)[3] for i in range(13)) if dur > 0 else [self.box(eid, 0.0)[3]]
            self._ground[eid] = ys[len(ys) // 2]
        return max(0.0, self._ground[eid] - self.box(eid, t)[3])

    def jump_lift(self, eid: str, t: float) -> float:
        """Px the subject is above where it took off, inside its jump windows (0 elsewhere: a walk that changes ground
        line is not a jump)."""
        for a, b in (getattr(self, "jumps", None) or {}).get(eid, []):
            if a - 0.05 <= t <= b + 0.25:
                try:
                    return max(0.0, self.box(eid, max(0.0, a - 0.05))[3] - self.box(eid, t)[3])
                except VisualError:
                    return 0.0
        return 0.0

    def head(self, eid: str, t: float) -> Optional[Tuple[float, float, float, float]]:
        """Box of a cutout character's head part (None: no such part)."""
        if not self.parts(eid):
            return None
        from src import constants as C
        boxes = []
        for part in C.CAMERA_HEAD_PARTS:
            try:
                boxes.append(self.box(f"{eid}-{part}", t))
            except VisualError:
                if part == "head":
                    return None
        return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                max(b[3] for b in boxes))

    def parts(self, eid: str) -> List[str]:
        if not hasattr(self, "_all"):
            from src.gallery.visuals.scene import _walk
            self._all = [n.id for n in _walk(self.d["nodes"]) if n.id]
            self._ids = set(self._all)
        return [i for i in self._all if i.startswith(eid + "-")]


def _key_ends(cam: Dict[str, Any], dur: float, fixed: bool, notes: List[str]) -> float:
    """Camera keys against the clip's end. Length asked (``fixed``): a key starting at or after the end is dropped
    and one arriving after it is cut mid-move, both noted. Not asked: the clip runs until the last key
    arrives (noted). Returns the length the camera needs (0 = none)."""
    def name(k):
        return f"camera.keys[{k['i']}]" if k.get("i") is not None else "a camera key"

    def arrive(k):
        return k["t"] + (0.0 if k.get("cut") else float(k.get("length") or 0.0))
    if fixed:
        late = [k for k in cam["keys"] if k["t"] >= dur - 1e-6 and k["t"] > 1e-9]
        for k in late:
            notes.append(f"{name(k)} starts at {k['t']:g}s, after the clip ends at {dur:g}s: not played (give an "
                         "earlier t, or a longer duration / fit)")
        cam["keys"] = [k for k in cam["keys"] if k not in late]
        for k in cam["keys"]:
            if arrive(k) > dur + 1e-6:
                notes.append(f"{name(k)} arrives at {arrive(k):g}s, after the clip ends at {dur:g}s: the move is "
                             f"cut part-way (give a shorter length or an earlier t)")
        return 0.0
    need = max([arrive(k) for k in cam["keys"]] + [0.0])
    if need > dur + 1e-6 and cam["keys"]:
        k = max(cam["keys"], key=arrive)
        notes.append(f"camera: the clip runs {need:g}s (was {dur:g}s) so {name(k)} arrives (starts "
                     f"{k['t']:g}s, length {float(k.get('length') or 0.0):g}s); give duration or fit to set the "
                     "length")
        return need
    return 0.0


def _merged_keys(cam: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Keys with full states: each key carries the state before it, updated by what it sets."""
    keys = [{"t": 0.0, "state": dict(cam["base"]), "ease": cam["ease"], "cut": False, "length": 0.0}]
    for k in cam["keys"]:
        if k["t"] <= 1e-9 and (k.get("cut") or not k.get("length_given")):
            keys[0] = {**keys[0], "state": {**keys[0]["state"], **k["state"]}, "ease": k["ease"]}
        else:
            keys.append(k)
    out, cur = [], {}
    for k in keys:
        st, ks = dict(cur), k["state"]
        aims = any(a in ks for a in ("framing", "subject", "follow"))
        if aims:
            st.pop("x", None)
            st.pop("y", None)
        elif "x" in ks or "y" in ks:
            for a in ("follow", "subject", "framing"):
                st.pop(a, None)
        if "framing" in ks and "zoom" not in ks:
            st.pop("zoom", None)
        if ks.get("subject") and "follow" not in ks:
            st.pop("follow", None)
        if ("framing" in ks or "subject" in ks) and "cast_frame" not in ks:
            st.pop("cast_frame", None)
        if ("framing" in ks or "subject" in ks) and "other" not in ks:
            st.pop("other", None)
        st.update(ks)
        for a in ("follow", "other"):
            if st.get(a) is None:
                st.pop(a, None)
        cur = st
        out.append({**k, "state": st})
    return out


def _track(cam: Dict[str, Any], ctx: _Ctx, fps: float, dur: float,
           breathe: Optional[Dict[Any, Tuple[float, float, float, float, float]]] = None,
           tilt: Optional[Dict[Any, Dict[float, float]]] = None
           ) -> List[Tuple[float, float, float, float, float]]:
    """(t, cx, cy, zoom, rotate) per frame. A key's move starts at its t and arrives ``length`` seconds later
    (eased), then holds: after a key has arrived the zoom never creeps closer (a pair that spreads may still
    widen it). Every move sets off from where the camera is (held, smoothed, kept inside bounds; a later key
    starting mid-move from that move's pose): the passes repeat until those starts agree.
    ``breathe``: {id: (t0, t_up, t_down, t1, share)} jump windows where the zoom eases out to share x itself;
    ``tilt``: {id: {t: dy}} where the look-at rises dy world px."""
    from src import constants as C
    keys = _merged_keys(cam)
    bounds = cam["bounds"] if "bounds" in cam else ctx.world()
    if bounds:
        ctx.zmin = max(ctx.W / max(1.0, bounds[2] - bounds[0]), ctx.H / max(1.0, bounds[3] - bounds[1]))
    ctx.bounds = bounds
    offs: Dict[int, Tuple[float, float, float, float]] = {}
    for _ in range(len(keys) + 1):
        out, raw, starts = _track_pass(keys, cam, ctx, fps, dur, breathe, bounds, offs, tilt)
        new = {}
        for q, (i0, _s) in starts.items():
            if i0:
                got, was = out[i0 - 1], raw[i0 - 1]
                new[q] = (got[1] - was[1], got[2] - was[2], got[3] / max(1e-9, was[3]), got[4] - was[4])
        same = all(q in offs and abs(new[q][0] - offs[q][0]) < C.CAMERA_START_TOL_PX
                   and abs(new[q][1] - offs[q][1]) < C.CAMERA_START_TOL_PX
                   and abs(math.log(new[q][2] / offs[q][2])) < C.CAMERA_START_TOL_ZOOM for q in new)
        if same:
            break
        offs = new
    if cam.get("shake") and cam["shake"]["amount"] > 0:
        amt, sp = cam["shake"]["amount"], cam["shake"]["speed"]
        for row in out:
            t = row[0]
            row[1] += amt / row[3] * (math.sin(t * sp * 2.1) * 0.6 + math.sin(t * sp * 3.7 + 1.3) * 0.4)
            row[2] += amt / row[3] * (math.sin(t * sp * 2.6 + 0.7) * 0.6 + math.sin(t * sp * 4.3 + 2.1) * 0.4)
    return [tuple(r) for r in out]


def _track_pass(keys, cam, ctx, fps: float, dur: float, breathe, bounds, offs, tilt=None):
    """One pass of _track: rows, the rows before holding / smoothing / bounds, and per move (first frame, chain
    pose before ``offs``). ``offs`` {key index: (dx, dy, zoom ratio, drotate)} move each move's starting pose
    onto where the camera was."""
    from src.gallery.visuals.scene import ease
    n = max(2, int(round(dur * fps)) + 1) if dur > 0 else 1
    ctx.raised_at, ctx.clamps, ctx.raised, ctx.held = [], [], False, False

    def at(k, t):
        return _frame_state(k["state"], t, ctx)

    def arrived(k, t):
        return k["cut"] or t >= k["t"] + k.get("length", 0.0) - 1e-9
    out, seg, moving, starts = [], [], [], {}
    for i in range(n):
        t = min(dur, i / fps) if n > 1 else 0.0
        j = max(q for q in range(len(keys)) if keys[q]["t"] <= t + 1e-9)
        base = next((q for q in range(j, 0, -1) if arrived(keys[q], t)), 0)
        s = list(at(keys[base], t))
        mv = False
        for q in range(base + 1, j + 1):
            k = keys[q]
            starts.setdefault(q, (i, list(s)))
            d = offs.get(q)
            if d is not None:  # the held / smoothed / bounded pose; its zoom never creeps closer meanwhile
                s = [s[0] + d[0], s[1] + d[1], min(starts[q][1][2] * d[2], s[2] * d[2]), s[3] + d[3]]
            u = (t - k["t"]) / max(1e-6, k.get("length", 0.0))
            mv = mv or u < 1.0
            u = ease(k["ease"], max(0.0, min(1.0, u)))
            sb = at(k, t)
            z = math.exp(math.log(s[2]) + (math.log(sb[2]) - math.log(s[2])) * u)
            s = [s[r] + (sb[r] - s[r]) * u for r in range(4)]
            s[2] = z
        out.append([t] + s)
        seg.append(j)
        moving.append(mv)
    raw = [list(r) for r in out]
    ctx.moving = moving
    follow = [bool(keys[j]["state"].get("follow")) for j in seg]
    resets = [i == 0 or (seg[i] != seg[i - 1] and keys[seg[i]]["cut"]) for i in range(n)]
    free = [r or m for r, m in zip(resets, moving)]
    _follow_smooth(out, follow, resets, cam, ctx, fps, free)
    if ctx.two:
        _steady_zoom(out, free, ctx, fps)
    hold = None
    keyed = len(keys) > 1
    for i, row in enumerate(out):
        free0 = seg[i] == 0 and not keyed
        if free0 or moving[i] or resets[i] or (i and seg[i] != seg[i - 1]):
            hold = None if moving[i] or free0 else row[3]
            continue
        hold = row[3] if hold is None else min(hold, row[3])
        row[3] = hold
    for (t0, t_up, t_down, t1, share) in (breathe or {}).values():
        for row in out:
            t = row[0]
            if not t0 < t < t1:
                continue
            w = 1.0 if t_up <= t <= t_down else (
                (t - t0) / max(1e-6, t_up - t0) if t < t_up else (t1 - t) / max(1e-6, t1 - t_down))
            w = w * w * (3 - 2 * w)
            row[3] *= 1.0 - (1.0 - share) * w
    for prof in (tilt or {}).values():
        for row in out:
            row[2] -= prof.get(round(row[0], 4), 0.0)
    if bounds:
        x0, y0, x1, y1 = bounds
        zmin = ctx.zmin
        for row in out:
            if row[3] < zmin - 1e-9:  # never so wide that the edge of the drawing shows
                ctx.raised_at.append((row[0], row[3]))
                row[3] = zmin
                ctx.raised = True
            hw, hh = ctx.W / 2 / row[3], ctx.H / 2 / row[3]
            was = (row[1], row[2])
            row[1] = (x0 + x1) / 2 if x1 - x0 < 2 * hw else max(x0 + hw, min(x1 - hw, row[1]))
            row[2] = (y0 + y1) / 2 if y1 - y0 < 2 * hh else max(y0 + hh, min(y1 - hh, row[2]))
            if abs(was[0] - row[1]) > 0.5 or abs(was[1] - row[2]) > 0.5:
                ctx.held = True
                ctx.clamps.append((row[0], (was[0] - row[1]) * row[3], (was[1] - row[2]) * row[3]))
    return out, raw, starts


def _follow_smooth(out, follow: List[bool], resets: List[bool], cam, ctx, fps: float,
                   free: Optional[List[bool]] = None) -> None:
    """Following frames: lead (look ahead by the target's velocity, room ahead of it), dead zone, lag
    (exponential follow, time constant ``lag``). Cut keys restart the follow at the target."""
    from src import constants as C
    lag, lead, dz, room = cam["lag"], cam["lead"], cam["deadzone"], cam["lead_room"]
    room = C.CAMERA_LEAD_ROOM_DEFAULT * ctx.W if room is None else min(room, C.CAMERA_LEAD_ROOM_MAX * ctx.W)
    if not any(follow):
        return
    dt = 1.0 / fps
    xs, ys = [r[1] for r in out], [r[2] for r in out]
    for i in range(len(out)):
        if not follow[i] or not (lead > 0 or room > 0):
            continue
        i0, i1 = max(0, i - 2), min(len(out) - 1, i + 2)
        span = max(1, i1 - i0) * dt
        vx, vy = (xs[i1] - xs[i0]) / span, (ys[i1] - ys[i0]) / span
        sp = math.hypot(vx, vy)
        if sp > 1e-3:
            ahead = room / out[i][3] * min(1.0, sp / (ctx.W * 0.05))
            ahead = min(ahead, ctx.slack.get(round(out[i][0], 4), ahead))
            out[i][1] += vx * lead + vx / sp * ahead
            out[i][2] += vy * lead
    if ctx.pair:
        _steady_zoom(out, [r or not f for r, f in zip(free or resets, follow)], ctx, fps,
                     lambda t: round(t, 4) in ctx.pair)
    if lag <= 0 and dz <= 0:
        _keep_pair(out, follow, ctx)
        return
    k = 1.0 - math.exp(-dt / lag) if lag > 0 else 1.0
    cx, cy = out[0][1], out[0][2]
    for i, row in enumerate(out):
        if resets[i] or not follow[i]:
            cx, cy = row[1], row[2]
            continue
        tx, ty = row[1], row[2]
        if dz > 0:
            w = dz / row[3]
            ex, ey = tx - cx, ty - cy
            tx = cx + (math.copysign(abs(ex) - w, ex) if abs(ex) > w else 0.0)
            ty = cy + (math.copysign(abs(ey) - w, ey) if abs(ey) > w else 0.0)
        cx += (tx - cx) * k
        cy += (ty - cy) * k
        row[1], row[2] = cx, cy
    _keep_pair(out, follow, ctx)


def _steady_zoom(out, resets: List[bool], ctx, fps: float, on=None) -> None:
    """two_shot / pair-follow zoom: looks ahead CAMERA_TWO_ZOOM_AHEAD_SECONDS and zooms out at a capped rate before
    the pair spreads, back in slowly and only past a hysteresis band, so short distance changes (a leap, a
    flinch) do not breathe."""
    from src import constants as C
    on = on or (lambda t: bool(ctx.two.get(round(t, 4))))
    dt = 1.0 / fps
    out_step = math.log(1.0 + C.CAMERA_TWO_ZOOM_OUT_RATE) * dt
    k_in = 1.0 - math.exp(-dt / C.CAMERA_TWO_ZOOM_IN_SECONDS)
    ahead = max(0, int(round(C.CAMERA_TWO_ZOOM_AHEAD_SECONDS * fps)))
    raw = [row[3] for row in out]
    zp = None
    for i, row in enumerate(out):
        if not on(row[0]) or resets[i] or zp is None:
            zp = row[3]
            continue
        j1 = i + 1
        while j1 < min(len(out), i + ahead + 1) and on(out[j1][0]) and not resets[j1]:
            j1 += 1
        want = min(raw[i:j1])
        if want < zp:
            zp = math.exp(max(math.log(want), math.log(zp) - out_step))
        elif want > zp * (1.0 + C.CAMERA_TWO_ZOOM_HYSTERESIS):
            zp = math.exp(math.log(zp) + (math.log(want / (1.0 + C.CAMERA_TWO_ZOOM_HYSTERESIS)) - math.log(zp)) * k_in)
        row[3] = zp


def _keep_pair(out, follow: List[bool], ctx) -> None:
    """After lag, a followed pair stays inside title-safe (the camera catches up)."""
    from src import constants as C
    for i, row in enumerate(out):
        span = ctx.pair.get(round(row[0], 4)) if follow[i] else None
        if span is None:
            continue
        hw = ctx.W / 2 / row[3] * (1 - 2 * C.CAMERA_SAFE_TITLE)
        ux0, ux1 = span
        if ux1 - ux0 >= 2 * hw:
            row[1] = (ux0 + ux1) / 2
        elif ux0 < row[1] - hw:
            row[1] = ux0 + hw
        elif ux1 > row[1] + hw:
            row[1] = ux1 - hw


def _thin(keys: List[List[float]], tol: float) -> List[List[float]]:
    """Drop keys that linear interpolation of their neighbours reproduces within ``tol``."""
    if len(keys) <= 2:
        return keys
    out = [keys[0]]
    for i in range(1, len(keys) - 1):
        a, b, c = out[-1], keys[i], keys[i + 1]
        u = (b[0] - a[0]) / max(1e-9, c[0] - a[0])
        if abs(a[1] + (c[1] - a[1]) * u - b[1]) > tol:
            out.append(b)
    out.append(keys[-1])
    return out


def _explicit_xy(cam: Dict[str, Any]) -> bool:
    """A look-at x / y the agent gave (base or any key)."""
    states = [cam.get("base") or {}] + [k.get("state") or {} for k in cam.get("keys") or []]
    return any(st.get("x") is not None or st.get("y") is not None for st in states)


def _depth_factor(dv: Any, path: str, errs: List[str]) -> float:
    from src import constants as C
    if isinstance(dv, str) and _snake(dv) in ("screen", "fixed", "hud"):
        return 0.0
    try:
        d = float(dv)
    except (TypeError, ValueError):
        errs.append(f"{path}: a number ({C.CAMERA_DEPTH_RANGE[0]:g} to {C.CAMERA_DEPTH_RANGE[1]:g}: 0 = with the "
                    "camera, 1 = half as fast, negative = nearer) or \"screen\"")
        return 1.0
    lo, hi = C.CAMERA_DEPTH_RANGE
    if not lo <= d <= hi:
        errs.append(f"{path}: {d:g} is out of range ({lo:g} to {hi:g})")
        d = max(lo, min(hi, d))
    return 1.0 / (1.0 + d)


def _stage(out: Dict[str, Any], low: Dict[str, Any], cam_raw: Any, W: int, H: int):
    """(fields with camera groups, notes, elements to draw on top)."""
    from src import constants as C
    errs: List[str] = []
    notes: List[str] = []
    groups: List[Tuple[float, List[Dict[str, Any]], str]] = []
    layers = low.get("layers")
    if layers not in (None, "", []):
        if not isinstance(layers, list):
            errs.append('layers: [{"name": "sky", "depth": 8, "elements": [...]}, ...] (back to front)')
            layers = []
        for i, L in enumerate(layers):
            if not isinstance(L, dict) or not isinstance(L.get("elements"), list):
                errs.append(f"layers[{i}]: {{name, depth, elements: [...]}}")
                continue
            groups.append((_depth_factor(L.get("depth", 0), f"layers[{i}].depth", errs), L["elements"],
                           str(L.get("name") or f"layer{i}")))
    from src.gallery.visuals import layering as LY
    plain = list(out.get("elements") or [])
    order = LY.plane_order(plain, lambda e: e.get("depth", 0) if isinstance(e, dict) else 0, "elements",
                           errs)
    paths = {id(e): i for i, e in enumerate(plain)}
    marked: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = []
    for e in order:
        i = paths[id(e)]
        if isinstance(e, dict) and not e.get("_path"):
            e = {**e, "_path": f"elements[{i}]"}
        if isinstance(e, dict) and "depth" in e:
            p = _depth_factor(e["depth"], f"elements[{i}].depth", errs)
            e = {k: v for k, v in e.items() if k != "depth"}
        else:
            p = 1.0
        if isinstance(e, dict) and ("_subtitle" in e or "_bubble" in e):
            mark = ("sub", e["_subtitle"]) if "_subtitle" in e else ("bub", e["_bubble"])
            e = {k: v for k, v in e.items() if k not in ("_subtitle", "_bubble")}
            marked.append((mark[0], mark[1], e))
        if groups and groups[-1][2].startswith("_els") and abs(groups[-1][0] - p) < 1e-9:
            groups[-1][1].append(e)
        else:
            groups.append((p, [e], f"_els{i}"))
    all_els = [e for _p, els, _n in groups for e in els]
    cast = [c for c in low.get("_cast") or [] if isinstance(c, str)] or None
    cam = clean_camera(cam_raw, _ids(all_els), errs, cast) if cam_raw not in (None, "", False) else None
    if errs:
        raise VisualError(f"Invalid {low.get('_route') or 'scene'}:\n- " + "\n- ".join(errs[:12]) + _reference("camera", describe()))
    fps = float(low.get("fps") or C.VISUAL_SCENE_DEFAULT_FPS)
    inner = {**out, "elements": all_els}
    dur = None
    if cam is not None:
        plane = [e for p, els, _n in groups if abs(p - 1.0) < 1e-9 for e in els]
        breathe: Dict[Any, Tuple[float, float, float, float, float]] = {}
        tilt: Dict[Any, Dict[float, float]] = {}
        ctx = _Ctx(inner, W, H)
        ctx.cast = [c for c in low.get("_cast") or [] if isinstance(c, str)]
        ctx.world = (lambda: _world_of(out, plane, W, H)) if plane else (lambda: (0.0, 0.0, float(W), float(H)))
        ctx.raised = ctx.held = False
        ctx.jumps = _jump_windows(all_els, ctx)
        dur = float(low.get("duration") or ctx.d["duration"] or 0.0)
        # The cutout's own pan never lengthens the clip or names keys
        cam_end = 0.0 if low.get("_auto_camera") else _key_ends(cam, dur, bool(low.get("_duration_fixed")), notes)
        dur = max(dur, cam_end)
        merged = _merged_keys(cam)

        def key_at(t: float) -> Dict[str, Any]:
            return [k for k in merged if k["t"] <= t + 1e-9][-1]
        moves = [] if low.get("_auto_camera") else [
            (k["t"], k["t"] + (0.0 if k.get("cut") else float(k.get("length") or 0.0)), k.get("i"))
            for k in cam["keys"] if k["t"] > 1e-9]
        track = _track(cam, ctx, fps, dur, breathe, tilt)
        for _pass in range(3):
            more = _breathe_need(track, ctx, breathe, moves,
                                 lambda t: key_at(t)["state"].get("zoom") is not None) if _pass < 2 else {}
            if more:
                breathe.update(more)
                track = _track(cam, ctx, fps, dur, breathe, tilt)
            up = _tilt_need(track, ctx, tilt, lambda t: key_at(t)["state"].get("y") is not None)
            if up:
                tilt.update(up)
                track = _track(cam, ctx, fps, dur, breathe, tilt)
            if not more and not up:
                break
        kept = _jumps_out(track, ctx, key_at)
        rises = {}
        zoom_at = {round(r[0], 4): r[3] for r in track}
        for (eid, _a), prof in tilt.items():
            on = sorted(t for t, v in prof.items() if v > 0.5)
            if on:
                rises[(eid, _a)] = (on[0], on[-1], max(v * zoom_at.get(t, 1.0) for t, v in prof.items()))
        for (eid, _a), (t0, t1, px) in sorted(rises.items(), key=lambda kv: kv[1][0]):
            notes.append(f"camera: rises {px:.0f} px on screen round {eid}'s jump ({max(0.0, t0):.2f}-{t1:.2f}s) "
                         "so its head stays in frame (the jump as asked)")
        for eid, (t0, _u, _d, t1, share) in sorted(breathe.items(), key=lambda kv: kv[1][0]):
            notes.append(f"camera: eases out to {share:.2f}x its zoom round {eid[0]}'s jump ({t0:.2f}-{t1:.2f}s) so "
                         "the whole jump stays in frame")
        given = "bounds" in cam and cam["bounds"] is not None

        def framing_at(t: float) -> str:
            return str([k for k in merged if k["t"] <= t + 1e-9][-1]["state"].get("framing") or "")
        if ctx.raised and ctx.raised_at and not all(framing_at(r[0]) == "wide" for r in ctx.raised_at):
            ts = [r[0] for r in ctx.raised_at]
            low_z = min(r[1] for r in ctx.raised_at)
            where = "the camera bounds" if given else "the drawing"
            fix = 'widen bounds or bounds "none"' if given else 'draw a wider backdrop, or bounds "none"'
            notes.append(f"camera: zoom held at {ctx.zmin:.2f} {ts[0]:.1f}-{ts[-1]:.1f}s (the framing asked down to "
                         f"{low_z:.2f}) so the frame stays inside {where}; {fix}")
        zoom_at = {round(r[0], 4): r[3] for r in track}
        ctx.clamps = [c for c in ctx.clamps if not (framing_at(c[0]) == "wide"
                                                    and zoom_at.get(round(c[0], 4), 9.0) <= getattr(ctx, "zmin", 0.0) + 1e-6)]
        if ctx.clamps:
            worst = max(math.hypot(c[1], c[2]) for c in ctx.clamps)
            if worst > C.CAMERA_HELD_NOTE_SHARE * W or (_explicit_xy(cam) and worst > 0.5):
                where = "the camera bounds" if given else "the drawing's edges"
                fix = ('widen bounds or bounds "none"' if given else
                       'draw a wider backdrop, zoom in, or bounds "none"')
                notes.append(f"camera: framing held inside {where} {ctx.clamps[0][0]:.1f}-{ctx.clamps[-1][0]:.1f}s, up "
                             f"to {worst:.0f} px on screen from where it aimed (the subject sits off-centre); {fix}")
        if any(k["state"].get("follow") for k in cam["keys"]) or cam["base"].get("follow"):
            notes.append(f"camera follows with lag {cam['lag']:g}s, lead {cam['lead']:g}s")

        def followed(t: float) -> set:
            st = [k for k in merged if k["t"] <= t + 1e-9][-1]["state"]
            return {st.get(f) for f in ("follow", "subject", "other")} - {None, ""}
        from src.gallery.visuals import render_report
        render_report.record_camera(keys=[{"t": k["t"], "state": _told(k["state"]), "cut": bool(k.get("cut")),
                                           "length": float(k.get("length") or 0.0)} for k in merged],
                                    auto=bool(low.get("_auto_camera")),
                                    track=[tuple(r) for r in track], clamps=list(ctx.clamps),
                                    raised=bool(ctx.raised), W=W, H=H, fps=fps, jump_kept=kept,
                                    breathe=[(b[0], b[3]) for b in breathe.values()])
        off = _left_frame(track, ctx, low.get("_cast") or [], fps, followed)
        notes += _zoom_cuts(track, ctx, key_at, fps)
        if low.get("_pair_note") and not off:
            notes.append(low["_pair_note"])
        notes += off
    else:
        track = [(0.0, W / 2, H / 2, 1.0, 0.0)]
    if marked:
        if cam is None:
            ctx = _Ctx(inner, W, H)
            ctx.cast = [c for c in low.get("_cast") or [] if isinstance(c, str)]
        notes += _place_words(marked, track, ctx, fps, W, H)
    moving = len(track) > 1 and any(abs(track[i][q] - track[0][q]) > 1e-6 for i in range(len(track)) for q in (1, 2, 3, 4))
    els: List[Dict[str, Any]] = []
    for p, members, name in groups:
        g: Dict[str, Any] = {"type": "group", "id": f"_cam_{_snake(name)}"[:60], "origin": [W / 2, H / 2],
                             "children": members}
        if p == 0:
            els.append(g)
            continue
        rows = [(t, -p * (cx - W / 2), -p * (cy - H / 2), min(19.5, z ** p), r) for t, cx, cy, z, r in track]
        if moving:
            anim = {}
            for q, prop, tol in ((1, "x", 0.05), (2, "y", 0.05), (3, "scale", 0.0005), (4, "rotate", 0.01)):
                ks = _thin([[round(rw[0], 4), round(rw[q], 4)] for rw in rows], tol)
                if any(abs(k[1] - ks[0][1]) > 1e-9 for k in ks):
                    anim[prop] = [[k[0], k[1], "linear"] for k in ks]
                else:
                    g[prop] = ks[0][1]
            if anim:
                g["animate"] = anim
        else:
            g.update({"x": rows[0][1], "y": rows[0][2], "scale": rows[0][3], "rotate": rows[0][4]})
        els.append(g)
    res = {**out, "elements": els}
    if dur:
        res["duration"] = max(float(low.get("duration") or 0.0), dur)
    top: List[Dict[str, Any]] = []
    post: List[Dict[str, Any]] = []  # drawn after the style passes: bars and guides are never inked or boiled
    if cam is not None and cam.get("letterbox"):
        post.append({"kind": "_bars", **cam["letterbox"]})
        notes.append(f"letterbox {cam['letterbox']['ratio']:g}:1")
    if cam is not None and cam.get("safe"):
        from src import constants as C
        post.append({"kind": "_guides", "action": C.CAMERA_SAFE_ACTION, "title": C.CAMERA_SAFE_TITLE})
    if post:
        res["_post_last"] = post
    return res, notes, top


def _place_words(marked, track, ctx: "_Ctx", fps: float, W: int, H: int) -> List[str]:
    """Say lines placed on the framed picture. A bubble's tail tip sits its gap above the speaker's drawn head
    (head, ears, hair: visible parts) each frame. A subtitle (bottom title-safe band) whose box the cast
    covers (CUTOUT_CAPTION_CLEAR_SHARE) moves to the top title-safe band when that is clearer; covered in
    both: a note. Moves the elements in place; the notes."""
    from src import constants as C
    notes: List[str] = []

    def cam(t: float):
        r = track[min(len(track) - 1, max(0, int(round(t * fps))))] if len(track) > 1 else track[0]
        return r[1], r[2], max(1e-3, r[3])

    def times(a: float, b: float, step: float) -> List[float]:
        n = max(1, int(math.ceil((b - a) / step)))
        return [a + (b - a) * i / n for i in range(n + 1)]
    for kind, info, e in marked:
        if kind != "bub":
            continue
        who, gap = info.get("who"), float(info.get("gap") or 0.0)
        a, b = max(0.0, float(info["t0"]) - 0.1), float(info["t1"]) + 0.1
        kids = e.get("children") or []
        rect = next((c for c in kids if c.get("type") == "rect"), None)
        heads = []
        for t in times(a, b, 1.0 / fps):
            try:
                heads.append((t, ctx.head(who, t) or ctx.box(who, t)))
            except VisualError:
                continue
        if not heads or rect is None:
            continue
        box_w, box_h, tail = float(rect["w"]), float(rect["h"]), -float(rect["y"]) - float(rect["h"])
        edge = _edge_bubble(e, info, heads, cam, W, H, box_w, box_h, tail)
        if edge:
            notes.append(edge)
            continue
        side = 0
        for t, hb in heads:
            cx, cy, z = cam(t)
            if H / 2 + (hb[1] - gap - tail - box_h - cy) * z < C.CAMERA_SAFE_ACTION * H:
                room_r = W - (W / 2 + (hb[2] - cx) * z)
                room_l = W / 2 + (hb[0] - cx) * z
                side = 1 if room_r >= room_l else -1
                fit = (max(room_r, room_l) - gap * z) / max(1e-6, (box_w + tail) * z)
                if fit < 1.0:  # the box shrinks to the room beside the head (never past the frame edge)
                    k = max(0.3, fit)
                    _scale_parts(kids, k)
                    box_w, box_h, tail = box_w * k, box_h * k, tail * k
                break
        xs, ys = [], []
        for t, hb in heads:
            if not side:
                ys.append([round(t, 4), round(hb[1] - gap, 2)])
                continue
            cx, cy, z = cam(t)
            top = cy - H / 2 / z + C.CAMERA_SAFE_ACTION * H / z + box_h / 2
            xs.append([round(t, 4), round((hb[2] + gap) if side > 0 else (hb[0] - gap), 2)])
            ys.append([round(t, 4), round(max(top, hb[1] + (hb[3] - hb[1]) * 0.3), 2)])
        if side:
            _side_bubble(kids, side, box_w, box_h, tail)
            info["band"] = f"beside {who}'s head (no room above it in the frame)"
        anim = dict(e.get("animate") or {})
        for prop, keys in (("x", xs), ("y", ys)):
            if not keys:
                continue
            ks = _thin(keys, 0.5)
            e[prop] = ks[0][1]
            if len(ks) > 1:
                anim[prop] = [[k[0], k[1], "linear"] for k in ks]
            else:
                anim.pop(prop, None)
        e["animate"] = anim
    top_spans: List[Tuple[float, float, float]] = []
    for kind, info, e in marked:
        if kind != "sub":
            continue
        kids = e.get("children") or []
        rect = next((c for c in kids if c.get("type") == "rect"), None)
        if rect is None:
            continue
        t0, t1 = float(info["t0"]), float(info["t1"])
        rx, ry, rw, rh = float(rect["x"]), float(rect["y"]), float(rect["w"]), float(rect["h"])

        def cover(x: float, y: float):
            worst = (0.0, None, t0)
            for t in times(t0, t1, 0.1):
                cx, cy, z = cam(t)
                for cid in ctx.cast:
                    try:
                        x0, y0, x1, y1 = ctx.box(cid, t)
                    except VisualError:
                        continue
                    sx0, sx1 = W / 2 + (x0 - cx) * z, W / 2 + (x1 - cx) * z
                    sy0, sy1 = H / 2 + (y0 - cy) * z, H / 2 + (y1 - cy) * z
                    hit = max(0.0, min(sx1, x + rw) - max(sx0, x)) * max(0.0, min(sy1, y + rh) - max(sy0, y))
                    if hit / max(1.0, rw * rh) > worst[0]:
                        worst = (hit / max(1.0, rw * rh), cid, t)
            return worst
        low_cov = cover(rx, ry)
        if low_cov[0] <= C.CUTOUT_CAPTION_CLEAR_SHARE:
            continue
        drop = sum(h + rh * 0.2 for a, b, h in top_spans if a < t1 and b > t0)
        y_top = H * C.CAMERA_SAFE_TITLE + drop
        x_l, x_r = W * C.CAMERA_SAFE_TITLE, W * (1 - C.CAMERA_SAFE_TITLE) - rw
        tries = [("top", rx, y_top), ("bottom left", x_l, ry), ("bottom right", x_r, ry), ("top left", x_l, y_top),
                 ("top right", x_r, y_top)]
        side = _speaker_side(info.get("who"), t0, t1, ctx, cam, W)
        if side:  # first (never top centre beside a listener's head)
            tries = sorted(tries, key=lambda tr: (side not in tr[0], tr[0] == "top"))
        best = ("bottom", rx, ry, low_cov)
        for name, x, y in tries:
            got = cover(x, y)
            if got[0] < best[3][0] - 1e-6:
                best = (name, x, y, got)
            if got[0] <= C.CUTOUT_CAPTION_CLEAR_SHARE:
                break
        text = next((c for c in kids if c.get("type") == "text"), {})
        said = str(text.get("text") or "").replace("\n", " ")[:40]
        name, x, y, got = best
        if name != "bottom":
            dx, dy = x - rx, y - ry
            for c in kids:
                for k, d in (("x", dx), ("y", dy)):
                    if isinstance(c.get(k), (int, float)):
                        c[k] = round(float(c[k]) + d, 2)
            if y < H / 2:
                top_spans.append((t0, t1, rh))
            info["band"] = f"moved {name} (the cast covers the bottom centre then)"
        if got[0] > C.CUTOUT_CAPTION_CLEAR_SHARE:
            notes.append(f'caption "{said}" overlaps {got[1]} at {got[2]:.2f}s wherever it goes (shown {name}, the '
                         'least covered); caption "bubble" on its beat puts the line over its speaker')
    return notes


def _scale_parts(kids: List[Dict[str, Any]], k: float) -> None:
    """A bubble's box, outline and text sizes x ``k`` (_side_bubble lays them out)."""
    for c in kids:
        for key in ("w", "h", "r", "stroke_width", "size"):
            if isinstance(c.get(key), (int, float)):
                c[key] = round(float(c[key]) * k, 2)


def _speaker_side(who: Any, t0: float, t1: float, ctx: "_Ctx", cam, W: int) -> str:
    """"left" / "right": the frame half the speaker stands in mid-line ("" unknown)."""
    if not who:
        return ""
    t = (t0 + t1) / 2
    try:
        x0, _y0, x1, _y1 = ctx.box(who, t)
    except VisualError:
        return ""
    cx, _cy, z = cam(t)
    return "left" if W / 2 + ((x0 + x1) / 2 - cx) * z < W / 2 else "right"


def _edge_bubble(e: Dict[str, Any], info: Dict[str, Any], heads, cam, W: int, H: int, box_w: float, box_h: float,
                 tail: float) -> str:
    """A bubble whose speaker is off the live frame (CUTOUT_BUBBLE_EDGE_SHARE of the line) sits at the frame edge
    on the speaker's side, its tail pointing out of the frame and the speaker's name over the box; the info
    note ("" when the speaker is in view)."""
    from src import constants as C
    kids = e.get("children") or []
    off, sides = 0, 0.0
    for t, hb in heads:
        cx, cy, z = cam(t)
        sx0, sx1 = W / 2 + (hb[0] - cx) * z, W / 2 + (hb[2] - cx) * z
        sy0, sy1 = H / 2 + (hb[1] - cy) * z, H / 2 + (hb[3] - cy) * z
        if sx1 < 0 or sx0 > W or sy1 < 0 or sy0 > H:
            off += 1
            sides += -1.0 if (sx0 + sx1) / 2 < W / 2 else 1.0
    if not heads or off < C.CUTOUT_BUBBLE_EDGE_SHARE * len(heads):
        return ""
    side = -1 if sides < 0 else 1
    zs = [cam(t)[2] for t, _hb in heads]
    k = min(1.0, len(zs) / sum(zs))
    _scale_parts(kids, k)
    box_w, box_h, tail = box_w * k, box_h * k, tail * k
    _side_bubble(kids, -side, box_w, box_h, tail)
    text = next((c for c in kids if c.get("type") == "text"), {})
    size = float(text.get("size") or 12.0)
    name = str(info.get("name") or info.get("who") or "")
    rect = next(c for c in kids if c.get("type") == "rect")
    from src.gallery.visuals import text as T
    from src.gallery.visuals.defaults import current
    label, fs = name[:1].upper() + name[1:], size * 0.8
    tw = T.measure(label, fs, 700, current().font) + fs * 0.8
    tx, ty = float(rect["x"]) + (box_w - tw if side > 0 else 0.0), float(rect["y"]) - fs * 1.5
    kids += [{"type": "rect", "x": round(tx, 2), "y": round(ty, 2), "w": round(tw, 2), "h": round(fs * 1.4, 2),
              "r": round(fs * 0.4, 2), "fill": "#1a1a1a"},
             {"type": "text", "x": round(tx + tw / 2, 2), "y": round(ty + fs * 1.05, 2), "text": label,
              "size": round(fs, 2), "weight": 700, "anchor": "baseline", "colour": "#ffffff"}]
    xs, ys = [], []
    for t, hb in heads:
        cx, cy, z = cam(t)
        sx = 0.0 if side < 0 else float(W)
        lo = C.CAMERA_SAFE_ACTION * H + (box_h / 2 + size) * z
        hi = H * (1 - C.CAMERA_SAFE_ACTION) - box_h / 2 * z
        sy = min(max(H / 2 + ((hb[1] + hb[3]) / 2 - cy) * z, lo), max(lo, hi))
        xs.append([round(t, 4), round(cx + (sx - W / 2) / z, 2)])
        ys.append([round(t, 4), round(cy + (sy - H / 2) / z, 2)])
    anim = dict(e.get("animate") or {})
    for prop, keys in (("x", xs), ("y", ys)):
        ks = _thin(keys, 0.5)
        e[prop] = ks[0][1]
        if len(ks) > 1:
            anim[prop] = [[k[0], k[1], "linear"] for k in ks]
        else:
            anim.pop(prop, None)
    e["animate"] = anim
    info["band"] = f"at the {'left' if side < 0 else 'right'} frame edge with {name}'s name ({name} off screen)"
    said = str(text.get("text") or "").replace("\n", " ")[:40]
    return (f'{info.get("who")} says "{said}" while off screen ({info["t0"]:.2f}-{info["t1"]:.2f}s): its bubble sits '
            f"at the {'left' if side < 0 else 'right'} frame edge with its name")


def _side_bubble(kids: List[Dict[str, Any]], side: int, box_w: float, box_h: float, tail: float) -> None:
    """A speech bubble's parts redrawn with the box beside its origin (``side`` 1 = to the right, -1 = left),
    vertically centred, the tail pointing back at the origin (the head's side)."""
    rect = next(c for c in kids if c.get("type") == "rect")
    sw = float(rect.get("stroke_width") or 1.5)
    x0 = tail if side > 0 else -tail - box_w
    rest = [c for c in kids if c is not rect]
    rect.update({"x": round(x0, 2), "y": round(-box_h / 2, 2)})
    for c in rest:
        if c.get("type") == "path":
            c["d"] = (f"M {side * (tail + 1):.1f} {-tail * 0.35:.1f} L 0 0 L {side * (tail + 1):.1f} "
                      f"{tail * 0.35:.1f} Z")
        elif c.get("type") == "rect":
            c.update({"x": round(side * tail - sw, 2), "y": round(-tail * 0.3, 2),
                      "w": round(sw * 2, 2), "h": round(tail * 0.6, 2)})
        elif c.get("type") == "text":
            size = float(c.get("size") or 12.0)
            c.update({"x": round(x0 + box_w / 2, 2), "y": round(-box_h / 2 + size * 0.4 + size, 2)})


def _told(st: Dict[str, Any]) -> Dict[str, Any]:
    """A key's state as the report names it."""
    st = dict(st)
    if st.pop("cast_frame", None):
        st["subject"] = "the cast"
    return st


def _jump_lists(els: Any, cast: List[str], out: List[Tuple[str, Dict[str, Any]]]) -> List[Tuple[str, Dict[str, Any]]]:
    """(element id, jump options) of every cast character's L1 jump (cutout physics group, nested anywhere)."""
    for e in els if isinstance(els, list) else []:
        if not isinstance(e, dict):
            continue
        if e.get("id") in cast and isinstance(e.get("jump"), list):
            out += [(str(e["id"]), j) for j in e["jump"] if isinstance(j, dict)]
        _jump_lists(e.get("children"), cast, out)
    return out


def _jump_windows(els: Any, ctx: "_Ctx") -> Dict[str, List[Tuple[float, float]]]:
    """{cast id: [(take-off, landing)]} of its L1 jumps (in place)."""
    from src import constants as C
    from src.gallery.visuals import physics as PH
    out: Dict[str, List[Tuple[float, float]]] = {}
    for eid, opt in _jump_lists(els, list(getattr(ctx, "cast", None) or []), []):
        at = opt.get("at")
        if not isinstance(at, (int, float)) or opt.get("to") is not None or opt.get("dx"):
            continue
        air = opt.get("air")
        if not isinstance(air, (int, float)):
            try:
                stand = ctx.box(eid, max(0.0, float(at) - 0.35))
            except (VisualError, KeyError):
                continue
            name = _snake(opt.get("preset") or opt.get("size") or "jump")
            h = opt.get("height")
            h = float(h) if isinstance(h, (int, float)) else C.CUTOUT_JUMP_HEIGHTS.get(name, 0.5) * (stand[3] - stand[1])
            air = PH.arc((0.0, 0.0), (0.0, 0.0), 0.0, height=h, gravity=PH.gravity_for(ctx.H))["air"]
        out.setdefault(eid, []).append((float(at), float(at) + float(air)))
    return out


def _breathe_need(track, ctx: "_Ctx", have: Dict[Any, Any], moves: Optional[List[Tuple[float, float]]] = None,
                  zoomed=None) -> Dict[Any, Tuple[float, float, float, float, float]]:
    """Jumps whose body would pass the live frame top (CUTOUT_JUMP_FRAME_MARGIN): a window where the zoom eases out
    (CAMERA_JUMP_BREATHE_SECONDS before / after) just enough, at most to CAMERA_JUMP_BREATHE_MIN x itself
    (the rest: _tilt_need). Keyed (id, take-off)."""
    from src import constants as C
    out = {}
    m = C.CUTOUT_JUMP_FRAME_MARGIN
    B = C.CAMERA_JUMP_BREATHE_SECONDS
    for eid, wins in (getattr(ctx, "jumps", None) or {}).items():
        for a, b in wins:
            hit = next((m for m in moves or [] if m[0] < b + B and m[1] > a - B), None)
            if hit is not None or (zoomed and (zoomed(a) or zoomed(b))):
                continue
            key = (eid, round(a, 3))
            share = 1.0
            for row in track:
                if not a <= row[0] <= b:
                    continue
                try:
                    top = ctx.box(eid, row[0])[1]
                except VisualError:
                    continue
                z = max(1e-3, row[3])
                reach = row[2] - top  # the frame's half height must cover this (with the margin)
                if reach <= 0:
                    continue
                need = ctx.H * (0.5 - m) / reach
                if need < z * 0.995:
                    share = min(share, need / z)
            if share < 0.995:
                old = have.get(key)
                got = max(C.CAMERA_JUMP_BREATHE_MIN, share * (old[4] if old else 1.0))
                if old is None or got < old[4] - 1e-3:
                    B = C.CAMERA_JUMP_BREATHE_SECONDS
                    out[key] = (a - B, a, b, b + B, round(got, 3))
    return out


def _jump_over(track, ctx: "_Ctx", eid: str, a: float, b: float, skip=None) -> List[Tuple[float, float, float]]:
    """(t, world px, zoom) where ``eid``'s body in the air (a..b) passes the live frame top less
    CUTOUT_JUMP_FRAME_MARGIN; a character whose standing head is already out of frame is not counted (the
    off-frame note says that). ``skip(t)``: rows left out."""
    from src import constants as C
    try:
        stand = ctx.box(eid, max(0.0, a - 0.35))
    except (VisualError, KeyError):
        return []
    out = []
    for row in track:
        if not a <= row[0] <= b or (skip and skip(row[0])):
            continue
        z = max(1e-3, row[3])
        top = row[2] - ctx.H / 2 / z + C.CUTOUT_JUMP_FRAME_MARGIN * ctx.H / z
        if stand[1] <= top:
            continue
        try:
            bt = ctx.box(eid, row[0])[1]
        except (VisualError, KeyError):
            continue
        if (top - bt) * z > 1.0:
            out.append((row[0], top - bt, z))
    return out


def _tilt_need(track, ctx: "_Ctx", have: Dict[Any, Any], fixed) -> Dict[Any, Dict[float, float]]:
    """Jumps still passing the live frame top after any ease-out: the camera rises (look-at up) with the body, by
    the overshoot at each frame (a short max + mean smoothing, CAMERA_JUMP_RISE_SMOOTH_SECONDS; it comes
    down with the landing); never at a time the call fixes the camera's y (``fixed(t)``). {(id, take-off):
    {t: world px}}, adding to ``have``'s rise."""
    from src import constants as C
    B = C.CAMERA_JUMP_BREATHE_SECONDS
    dt = (track[1][0] - track[0][0]) if len(track) > 1 else 1.0
    R = max(1, int(round(C.CAMERA_JUMP_RISE_SMOOTH_SECONDS / max(1e-6, dt))))
    out = {}
    for eid, wins in (getattr(ctx, "jumps", None) or {}).items():
        for a, b in wins:
            hits = _jump_over(track, ctx, eid, a, b, fixed)
            if not hits:
                continue
            key = (eid, round(a, 3))
            prev = have.get(key) or {}
            need = {round(t, 4): o + 1.0 / z for t, o, z in hits}
            ts = [round(r[0], 4) for r in track if a - B <= r[0] <= b + B]
            raw = [prev.get(t, 0.0) + need.get(t, 0.0) for t in ts]
            mx = [max(raw[max(0, q - R):q + R + 1]) for q in range(len(raw))]
            sm = [sum(mx[max(0, q - R):q + R + 1]) / len(mx[max(0, q - R):q + R + 1]) for q in range(len(mx))]
            room = {}  # never so far that the feet leave the frame bottom (a body taller than the frame: noted)
            for r in track:
                t = round(r[0], 4)
                if a - B <= r[0] <= b + B:
                    try:
                        feet = ctx.box(eid, r[0])[3]
                    except VisualError:
                        continue
                    room[t] = max(0.0, prev.get(t, 0.0) + r[2] + ctx.H / 2 / max(1e-3, r[3]) - feet)
            got = {t: round(min(max(r_, m), room.get(t, max(r_, m))), 2) for t, r_, m in zip(ts, raw, sm)}
            got = {t: v for t, v in got.items() if v > 0.0}
            if got != {t: v for t, v in prev.items() if v > 0.0}:
                out[key] = got
    return out


def _jumps_out(track, ctx: "_Ctx", key_at) -> List[Dict[str, Any]]:
    """Jumps kept as asked whose head still leaves the frame (the call's camera y holds the frame, or the drawing's
    top edge does): who, when, how far on screen, why, which key."""
    out = []
    for eid, wins in (getattr(ctx, "jumps", None) or {}).items():
        for a, b in wins:
            hits = _jump_over(track, ctx, eid, a, b)
            if not hits:
                continue
            t, over, z = max(hits, key=lambda h: h[1] * h[2])
            k = key_at(t)
            try:
                bx = ctx.box(eid, t)
            except VisualError:
                bx = (0.0, 0.0, 0.0, 0.0)
            from src import constants as C
            tall = (bx[3] - bx[1]) * z > ctx.H * (1 - C.CUTOUT_JUMP_FRAME_MARGIN)
            why = "y" if k["state"].get("y") is not None else ("tall" if tall else "edge")
            out.append({"who": eid, "t": round(t, 2), "over": round(over * z), "zoom": round(z, 2), "why": why,
                        "key": k.get("i")})
    return out


def _on_share(ctx: "_Ctx", cid: str, row) -> Optional[float]:
    """Share of ``cid``'s box inside the camera frame of track ``row`` (None: not measurable)."""
    t, cx, cy, z = row[0], row[1], row[2], max(1e-3, row[3])
    try:
        x0, y0, x1, y1 = ctx.box(cid, t)
    except VisualError:
        return None
    vx0, vx1, vy0, vy1 = cx - ctx.W / 2 / z, cx + ctx.W / 2 / z, cy - ctx.H / 2 / z, cy + ctx.H / 2 / z
    seen = max(0.0, min(x1, vx1) - max(x0, vx0)) * max(0.0, min(y1, vy1) - max(y0, vy0))
    return seen / max(1.0, (x1 - x0) * (y1 - y0))


def _zoom_cuts(track, ctx: "_Ctx", key_at, fps: float) -> List[str]:
    """A zoom the call gave is kept even when the characters its key frames do not fit: one note per key naming who
    is cut, the least share on screen, when, and the fix (over CAMERA_OFF_FRAME_SECONDS below
    CAMERA_ZOOM_CUT_SHARE)."""
    from src import constants as C
    cut: Dict[Any, Dict[str, Any]] = {}
    B = C.CAMERA_JUMP_BREATHE_SECONDS
    wins = [w for ws in (getattr(ctx, "jumps", None) or {}).values() for w in ws]
    for row in track:
        k = key_at(row[0])
        st = k["state"]
        if st.get("zoom") is None or any(a - B <= row[0] <= b + B for a, b in wins):
            continue
        for cid in {st.get(f) for f in ("subject", "other", "follow")} - {None, ""}:
            if not ctx.parts(cid):
                continue
            share = _on_share(ctx, cid, row)
            if share is None or share >= C.CAMERA_ZOOM_CUT_SHARE:
                continue
            c = cut.setdefault(k.get("i"), {"zoom": st["zoom"], "who": {}, "ts": []})
            c["who"][cid] = min(share, c["who"].get(cid, 1.0))
            c["ts"].append(row[0])
    notes = []
    for i, c in cut.items():
        ts = sorted(set(c["ts"]))
        if len(ts) / max(1.0, fps) < C.CAMERA_OFF_FRAME_SECONDS:
            continue
        key = f"camera.keys[{i}]" if i is not None else "camera"
        who = " and ".join(f"{cid} {100 * s:.0f}%" for cid, s in sorted(c["who"].items()))
        notes.append(f"camera: {key}'s zoom {c['zoom']:g} is kept as asked, so its framing cuts {who} on screen at "
                     f"the least ({ts[0]:.1f}-{ts[-1]:.1f}s); a lower zoom, framing wide, or one subject shows them "
                     "whole")
    return notes


def _left_frame(track, ctx: "_Ctx", cast: List[str], fps: float, framed: Optional[set] = None) -> List[str]:
    """A note per acting character that is more than half outside the camera's view for over
    CAMERA_OFF_FRAME_SECONDS (the camera framed someone else)."""
    framed = framed or set()
    framed_at = framed if callable(framed) else (lambda _t: framed)
    from src import constants as C
    notes = []
    for cid in cast:
        if not ctx.parts(cid):
            continue
        out_t: List[float] = []
        for t, cx, cy, z, _r in track:
            try:
                x0, y0, x1, y1 = ctx.box(cid, t)
            except VisualError:
                continue
            vx0, vx1 = cx - ctx.W / 2 / z, cx + ctx.W / 2 / z
            vy0, vy1 = cy - ctx.H / 2 / z, cy + ctx.H / 2 / z
            area = max(1.0, (x1 - x0) * (y1 - y0))
            seen = max(0.0, min(x1, vx1) - max(x0, vx0)) * max(0.0, min(y1, vy1) - max(y0, vy0))
            if seen / area < 0.5:
                out_t.append(t)
        runs, start, last = [], None, None
        for t in out_t:
            if start is None or t - last > 1.5 / fps:
                if start is not None:
                    runs.append((start, last))
                start = t
            last = t
        if start is not None:
            runs.append((start, last))
        long = [r for r in runs if r[1] - r[0] >= C.CAMERA_OFF_FRAME_SECONDS]
        if long:
            a, b = long[0]
            if cid in framed_at(a):
                notes.append(f"camera: {cid} is mostly out of frame {a:.1f}-{b:.1f}s although the camera follows / "
                             'frames it (camera fault, not your staging); framing "two_shot" with subject and '
                             "other keeps both in view")
            else:
                notes.append(f"camera: {cid} is mostly out of frame {a:.1f}-{b:.1f}s; frame both (camera other "
                             f'"{cid}"), or a wider framing')
    return notes


_STILL_TRACKS = ("blur", "opacity", "fill", "stroke", "colour", "color")


def _still_nodes(nodes, depth: int = 0):
    """top-level nodes for the world bounds; a group that only animates its look (depth_of_field's blur / opacity,
    no move) is opened, so a focus pull never shrinks the world to the frame."""
    for n in nodes:
        if n.type == "group" and n.children and depth < 6 and n.animated() and not n.along and not n.live \
                and not n.props.get("_fx_live") and all(k in _STILL_TRACKS for k in n.tracks) \
                and not n.props.get("x") and not n.props.get("y") and n.props.get("scale", 1) in (1, 1.0, None) \
                and not n.props.get("rotate"):
            yield from _still_nodes(n.children, depth + 1)
        else:
            yield n


def _world_of(out: Dict[str, Any], els: List[Dict[str, Any]], W: int, H: int) -> Tuple[float, float, float, float]:
    """Union of the frame and the boxes of the camera-plane elements at t = 0."""
    from src.gallery.visuals import scene as SC
    spec = {k: v for k, v in out.items() if k not in ("elements", "_staged")}
    spec.update(elements=els, _staged=True)
    try:
        d = SC.validate(spec)
    except VisualError:
        return 0.0, 0.0, float(W), float(H)
    dd, dflt = SC._with_defaults(d)
    r = SC._R(dd, SC._palette(None, dflt.theme, "classic"), {}, 1.0)
    r.font, r.app_font = dflt.font, dflt.app_font
    r.head = (dflt.heading[0], dflt.heading[1])
    x0, y0, x1, y1 = 0.0, 0.0, float(W), float(H)
    for n in _still_nodes(dd["nodes"]):
        if n.animated():
            continue
        try:
            b = SC._node_bbox(n, r, 0.0, False)
        except Exception:  # noqa: BLE001
            continue
        x0, y0, x1, y1 = min(x0, b[0]), min(y0, b[1]), max(x1, b[2]), max(y1, b[3])
    bleed_x, bleed_y = W * 0.12, H * 0.12
    x0 = 0.0 if x0 > -bleed_x else x0
    y0 = 0.0 if y0 > -bleed_y else y0
    x1 = float(W) if x1 < W + bleed_x else x1
    y1 = float(H) if y1 < H + bleed_y else y1
    return x0, y0, x1, y1


def _bars(lb: Dict[str, Any], W: int, H: int) -> List[Dict[str, Any]]:
    bar = max(0.0, (H - W / lb["ratio"]) / 2)
    if bar < 1:
        return []
    out = []
    for top in (True, False):
        el = {"type": "rect", "x": 0, "y": 0 if top else H - bar, "w": W, "h": bar, "fill": lb["colour"]}
        if lb.get("at") is not None and lb["duration"] > 0:
            a, b = lb["at"], lb["at"] + lb["duration"]
            el["h"] = 0
            el["animate"] = {"h": [[a, 0, "in_out"], [b, round(bar, 2)]]}
            if not top:
                el["y"] = H
                el["animate"]["y"] = [[a, H, "in_out"], [b, round(H - bar, 2)]]
        out.append(el)
    return out


def _guides(W: int, H: int) -> List[Dict[str, Any]]:
    from src import constants as C
    out = []
    for share, colour in ((C.CAMERA_SAFE_ACTION, "accent2"), (C.CAMERA_SAFE_TITLE, "accent")):
        out.append({"type": "rect", "x": W * share, "y": H * share, "w": W * (1 - 2 * share), "h": H * (1 - 2 * share),
                    "fill": None, "stroke": colour, "stroke_width": 1.5, "opacity": 0.8})
    return out


def _reference(about: str, body: str) -> str:
    from src.gallery.visuals.library_refs import reference
    return reference(about, body)


def describe() -> str:
    from src import constants as C
    return "\n".join([
        "Camera and staging (scene keys; ids are the elements' \"id\"):",
        f"- camera: a framing or {{...}}. L1: \"camera\": {{\"follow\": \"fox\"}} or {{\"framing\": \"medium\", "
        f"\"subject\": \"fox\"}}. Framings: {', '.join(C.CAMERA_SHOTS)} (over_the_shoulder / two_shot also take "
        "\"other\"); wide on a cutout also keeps every acting character on the canvas inside the frame (one still "
        "off screen, at offscreen_left, walks in); on a cutout wide / full with no subject frame the whole acting "
        "cast, every other framing names its subject. Framings aim from the "
        "subject's ground line (a jump does not lift the camera); round a cast jump that would leave the frame the "
        f"camera eases out (a framing's own zoom only, to {C.CAMERA_JUMP_BREATHE_MIN:g}x at most), then rises with what "
        "is left (noted); a zoom you give is kept (it rises instead). The jump is never lowered (a camera y you fix, "
        "or a body taller than the frame, leaves the head out: noted). A zoom you give that cuts the characters its "
        "key frames is kept and noted (who, share on screen, when). Whole-body framings "
        "(two_shot, wide, full, medium, a pair follow) keep the feet above the title-safe bottom at any zoom, the "
        "head inside action-safe first when both cannot fit.",
        "  L2 numbers: lag s (0-3, follow smoothing; default 0.35 when following), lead s (look ahead), deadzone px, "
        "zoom (0.1-12, 2 = twice as close; numbers may be numeric text: \"1.5\"), x / y (look-at point put at the frame centre: px, \"NN%\" or position words), rotate "
        "(roll, degrees; + turns the picture clockwise, like every rotate), lead_room (space ahead of a moving subject: px or \"NN%\" of the width, default 12%, at most 40%), "
        "bounds [x0, y0, x1, y1] (world positions in px, \"NN%\" or words; never show past the backdrop), shake px or {amount, speed}.",
        "  L3 keys: [{\"t\": 0, \"framing\": \"wide\", \"subject\": \"fox\"}, {\"t\": 3, \"length\": 2, \"framing\": "
        "\"close\", \"subject\": \"rabbit\", \"ease\": \"in_out\"}, {\"t\": 5, \"cut\": true, \"x\": 900, \"y\": 400, "
        "\"zoom\": 2}, {\"t\": 6, \"follow\": \"fox\"}]: t = when the move STARTS, length = seconds to arrive (default "
        f"{C.CAMERA_KEY_LENGTH_SECONDS:g}), then the camera holds (no creep); a key at t 0 without length is the "
        "opening shot; cut = jump at t; t and length are clip seconds (what the viewer sees: fit / duration never "
        "rescale them; at_beat keys follow the beats); every move sets off from where the camera is; the report lists start -> arrival and when each zoom was reached (measured). "
        "One move per start time. A key keeps what it does not set from the key before, except that a key setting "
        "framing or subject drops the earlier other (\"other\": false clears it, \"follow\": false stops a follow). "
        "With duration / fit the clip never grows for a key (a later key is dropped, noted); without, it runs until "
        "the last key arrives (noted). t may be a music time "
        "({\"beat\": 8} = beat 8 of the audio / markers, not a beats[] entry) or, on a cutout, a beat's realised time: "
        "{\"at_beat\": 2, \"at\": \"start\" | \"end\" | \"apex\", \"offset\": 0.2} (beats[2]). A key moving "
        "round a jump keeps its zoom (the camera rises for the jump instead, noted). camera is an object: "
        "a list of moves goes in its keys.",
        "  letterbox: true | ratio | {ratio, colour, at, duration} (bars slide in at `at`); safe: true draws the "
        f"action-safe ({C.CAMERA_SAFE_ACTION:g}) and title-safe ({C.CAMERA_SAFE_TITLE:g}) lines (drafts).",
        "- depth (top-level element) or layers [{name, depth}] (elements nested or layer: name; about=layers): "
        "parallax. 0 = the drawing's own plane (pans with the camera), 1 = "
        "half as much, 9 = a tenth (sky), -0.5 = twice as fast (foreground grass), \"screen\" = fixed (titles).",
        "Make the backdrop wider than the frame when the camera travels (or set bounds).",
        "Axes, units and signs on every surface: about=coordinates.",
    ])


TOPICS = {"camera": ("camera", "staging", "parallax", "depth", "layers", "letterbox", "framing", "follow", "follow_cam"),
          "finish": ("finish", "style", "styles", "style_passes", "passes", "line_boil", "boil", "cel", "rim", "ink",
                     "paper", "film", "grade", "colour_grade"),
          "sound": ("sound", "sounds", "audio", "beats", "beat", "markers", "snap", "sfx", "sound_sync"),
          "autorig": ("autorig", "auto_rig", "rig_from_picture", "rig_from_image"),
          "mocap": ("mocap", "motion_from_video", "pose", "pose_track", "motion_capture")}


def describe_topic(topic: str) -> Optional[str]:
    for key, words in TOPICS.items():
        if topic in words:
            if key == "camera":
                return describe()
            if key == "finish":
                from src.gallery.visuals.effects import describe as d
                return d(topic)
            if key == "sound":
                from src.gallery.visuals.soundsync import describe as d
                from src.gallery.sfx import describe as sfx
                return d() + "\n" + sfx()
            if key == "autorig":
                from src.gallery.visuals.autorig import describe as d
                return d()
            from src.gallery.visuals.mocap import describe as d
            return d()
    return None


def needs(fields: Dict[str, Any]) -> Dict[str, int]:
    low = {_snake(k): v for k, v in (fields or {}).items() if not str(k).startswith("_")}
    out: Dict[str, int] = {}
    cam = low.get("camera")
    if isinstance(cam, dict):
        keys = {_snake(k) for k in cam}
        if "keys" in keys:
            out["camera keys"] = 3
        elif keys & {"lag", "lead", "deadzone", "zoom", "x", "y", "rotate", "bounds", "shake", "lead_room"} or \
                isinstance(cam.get("letterbox"), (int, float, dict)) and not isinstance(cam.get("letterbox"), bool):
            out["camera numbers"] = 2
    els = low.get("elements") if isinstance(low.get("elements"), list) else []
    if any(isinstance(e, dict) and isinstance(e.get("depth"), (int, float)) for e in els) or low.get("layers"):
        out["depth"] = 2
    from src.gallery.visuals import effects as FX
    out.update(FX.needs(fields or {}))
    if isinstance(low.get("snap"), dict):
        out["snap window"] = 2
    if isinstance(low.get("markers"), list) and low["markers"]:
        out["markers"] = 3
    return out
