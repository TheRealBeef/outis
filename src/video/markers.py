"""Audio markers on edit_video edit lists, shared with the scenes in its animation clips.

- ``pre(spec, chk)``: pops and checks ``markers`` (beat / downbeat / onset / sfx / cue / viseme), then resolves
  time references (``{"beat": 8}``, ``{"marker": "crash"}`` ...) in the tracks against them plus one sfx marker
  per ``sfx:`` audio clip with a plain start. Returns (spec, markers).
- ``add_scene_sounds(out)``: an animation clip whose scene lists ``sounds`` [{t, sfx, volume}] gets those as
  audio clips on one generated track (``auto: true``, rebuilt on every save; each keeps ``clip`` / ``at`` and
  spec.place starts it at that clip's placed start + at, so it follows the clip's real (probed) start).
- ``for_clip(placed, clip)``: the timeline markers in that clip's own time (scene t = 0 at the clip start);
  jobs set them on ``soundsync.MARKERS`` while the clip's scene renders, so its references hit the same beats.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals import soundsync as S

AUTO_TRACK = "Animation sounds"


_sfx_markers = S.sfx_markers


def pre(spec: Dict[str, Any], chk) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    try:
        marks = S.clean_markers(spec.pop("markers", None))
    except S.SoundError as exc:
        chk.err("markers", str(exc).split(": ", 1)[-1])
        marks = []
    if len(marks) > C.SOUND_MARKERS_MAX:
        chk.err("markers", f"at most {C.SOUND_MARKERS_MAX}")
        marks = marks[:C.SOUND_MARKERS_MAX]
    tracks = spec.get("tracks")
    if isinstance(tracks, list):
        tracks = [t for t in tracks if not (isinstance(t, dict) and t.get("auto"))]
        spec["tracks"] = tracks
        refs = S.has_refs(tracks)
        if refs:
            every = sorted(marks + _sfx_markers(tracks), key=lambda m: m["t"])
            resolved = []
            for ti, tr in enumerate(tracks):
                if not isinstance(tr, dict) or not isinstance(tr.get("clips"), list):
                    resolved.append(tr)
                    continue
                clips = []
                end: Optional[float] = 0.0
                for ci, c in enumerate(tr["clips"]):
                    if isinstance(c, dict):
                        c, end = _clip_refs(c, every, f"tracks[{ti}].clips[{ci}]", end, chk)
                    clips.append(c)
                resolved.append({**tr, "clips": clips})
            spec["tracks"] = resolved
    for key in ("duration",):
        if S.is_ref(spec.get(key)):
            spec[key] = _ref(spec[key], marks, key, chk)
    if isinstance(spec.get("chapters"), list):
        spec["chapters"] = [{**ch, **{k: _ref(ch[k], marks, f"chapters[{i}].{k}", chk)
                                      for k in ("t", "start") if S.is_ref(ch.get(k))}}
                            if isinstance(ch, dict) else ch for i, ch in enumerate(spec["chapters"])]
    return spec, marks


_NO_REFS = ("in", "out", "fade_in", "fade_out", "transition", "speed")


def _ref(v: Any, every: List[Dict[str, Any]], where: str, chk) -> Any:
    try:
        return S.resolve_times(v, every, where, source=S.MARKS_FROM_TIMELINE)
    except S.SoundError as exc:
        w, _sep, msg = str(exc).partition(": ")
        chk.err(w, msg or w)
        return None


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        try:
            return float(str(v).strip().rstrip("s"))
        except (TypeError, ValueError):
            return None
    return float(v)


def _clip_refs(c: Dict[str, Any], every: List[Dict[str, Any]], where: str, end: Optional[float], chk
               ) -> Tuple[Dict[str, Any], Optional[float]]:
    """Resolve one clip's references. ``start`` is a timeline time; ``duration`` given as a reference is the end
    point (duration = that time - the clip's start); ``volume_keys`` t count from the clip's start; lengths and
    source seconds (in, out, fade_in, fade_out, transition) refuse references. A clip's own scene keeps its
    references (resolved at render)."""
    keep = {k: c[k] for k in ("visual",) if k in c}
    rest = {k: v for k, v in c.items() if k not in keep}
    for k in _NO_REFS:
        if S.has_refs(rest.get(k)):
            chk.err(f"{where}.{k}", f"{k} is a length in seconds (source seconds for in / out), not a time on "
                                    "the timeline; beat / marker references work on start, duration (the end "
                                    "point) and volume_keys t")
            rest.pop(k)
    start = rest.get("start")
    if S.is_ref(start):
        start = rest["start"] = _ref(start, every, f"{where}.start", chk)
    t0 = _num(start) if start not in (None, "") else end
    dur_ref = S.is_ref(rest.get("duration"))
    keys_ref = S.has_refs(rest.get("volume_keys"))
    if (dur_ref or keys_ref) and t0 is None:
        chk.err(where, "a beat / marker duration or volume_keys time needs the clip's start (give start; the "
                       "clip before has no fixed end yet)")
        return {**rest, **keep}, None
    if dur_ref:
        t_end = _ref(rest["duration"], every, f"{where}.duration", chk)
        if t_end is not None:
            d = round(float(t_end) - float(t0), 4)
            if d <= 0:
                chk.err(f"{where}.duration", f"the reference is at {float(t_end):g} s, not after the clip's start "
                                              f"({float(t0):g} s); a beat / marker duration is where the clip ends")
            rest["duration"] = d
    if keys_ref and isinstance(rest.get("volume_keys"), list):
        keys = []
        for i, kv in enumerate(rest["volume_keys"]):
            if isinstance(kv, (list, tuple)) and kv and S.is_ref(kv[0]):
                t = _ref(kv[0], every, f"{where}.volume_keys[{i}][0]", chk)
                kv = [round(float(t) - float(t0), 4) if t is not None else 0.0, *kv[1:]]
            keys.append(kv)
        rest["volume_keys"] = keys
    rest = _ref(rest, every, where, chk) or rest
    d = _num(rest.get("duration")) if rest.get("duration") not in (None, "") else None
    return {**rest, **keep}, (t0 + d if t0 is not None and d is not None else None)


def _scene_of(c: Dict[str, Any]):
    vis = c.get("visual")
    if isinstance(vis, dict):
        sc = vis.get("scene")
        return sc if isinstance(sc, dict) else None
    return None


def add_scene_sounds(out: Dict[str, Any], marks: List[Dict[str, Any]]) -> List[str]:
    """Generated audio track for scene ``sounds``; returns notes."""
    from src.video.spec import place
    notes: List[str] = []
    anim = [c for tr in out.get("tracks", []) if tr["kind"] == "animation" for c in tr["clips"]
            if (_scene_of(c) or {}).get("sounds")]
    if not anim:
        return notes
    placed = place(out, {})
    starts = {c["id"]: c["start"] for tr in placed["tracks"] for c in tr["clips"]}
    clips = []
    for c in anim:
        t0 = starts.get(c["id"], 0.0)
        local = for_clip({"markers": marks, "tracks": placed["tracks"]}, {"start": t0, "dur": 1e9})
        for k, snd in enumerate(_scene_of(c)["sounds"]):
            if not isinstance(snd, dict) or not snd.get("sfx"):
                notes.append(f"clip {c['id']}: sounds[{k}] needs sfx (a library name)")
                continue
            try:
                t = S.resolve_times(snd.get("t", 0), local, f"clip {c['id']} sounds[{k}].t",
                                    source=S.MARKS_FROM_TIMELINE)
                t = float(t)
            except (S.SoundError, TypeError, ValueError) as exc:
                notes.append(str(exc))
                continue
            row = {"id": f"s{c['id']}_{k}"[:40], "src": "sfx:" + str(snd["sfx"]).strip(), "start": round(t0 + t, 4),
                   "clip": c["id"], "at": round(t, 4)}
            if isinstance(snd.get("volume"), (int, float)):
                row["volume"] = max(0.0, min(C.VIDEO_VOLUME_MAX, float(snd["volume"])))
            clips.append(row)
    if clips:
        out["tracks"].append({"kind": "audio", "name": AUTO_TRACK, "auto": True, "clips": clips})
        notes.append(f"{len(clips)} sound(s) from animation clips on the '{AUTO_TRACK}' track")
    return notes


def for_clip(placed: Dict[str, Any], clip: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Timeline markers (+ sfx clips) inside the clip, in its own time: {"beat": 1} = the clip's first beat."""
    t0, dur = float(clip.get("start") or 0.0), float(clip.get("dur") or 0.0)
    every = list(placed.get("markers") or []) + _sfx_markers(placed.get("tracks") or [])
    out = []
    for m in sorted(every, key=lambda m: m["t"]):
        if t0 - 1e-3 <= m["t"] <= t0 + dur + 1e-3:
            out.append({**copy.deepcopy(m), "t": round(m["t"] - t0, 4)})
    return out
