"""Sound sync: beat detection, audio markers, time references and snapping.

Markers ``[{t, kind, label?, n?}]`` (kind beat | downbeat | onset | sfx | cue | viseme) are shared by edit_video
edit lists (``markers``; beats from ``action=beats``, one sfx marker per SFX clip) and scenes / cutout timelines
(``markers`` list, ``audio`` = a music file whose beats are detected and cached, ``markers: "video"`` = the
chat's video timeline). Any time slot may then be a reference: ``{"beat": 8}`` (1-based), ``{"downbeat": 2}``,
``{"bar": 3, "beat": 2}``, ``{"onset": 5}``, ``{"marker": "crash"}`` (a marker's label), each with an optional
``offset`` (s). ``snap`` {to: beat | downbeat | onset | marker | any, within: s} moves animate keys / keyframes
within ``within`` seconds onto the nearest marker.

Beat tracking (numpy only): spectral-flux onset envelope (full band + low band, equal weight), tempo by
autocorrelation with a prior near 120 BPM, beats by dynamic programming (Ellis 2007), the grid carried out to
the first / last onsets, downbeats = the beat phase with the strongest low end.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import wave
from contextvars import ContextVar
from typing import Any, Dict, Iterable, List, Optional, Tuple

REF_KEYS = ("beat", "downbeat", "bar", "onset", "marker")
_REF_ALL = set(REF_KEYS) | {"offset"}
KINDS = ("beat", "downbeat", "onset", "sfx", "cue", "viseme")
SNAP_TO = ("beat", "downbeat", "onset", "marker", "any")
SR = 22050
ANALYSIS_VERSION = 3
HOP = 256
NFFT = 1024
MARKERS: ContextVar[Optional[List[Dict[str, Any]]]] = ContextVar("sound_markers", default=None)


class SoundError(ValueError):
    """Model-facing: names the slot and the allowed values."""


# ── audio decode ──────────────────────────────────────────────────────────

def decode_wav(data: bytes) -> Tuple[Any, int]:
    """(mono float32 samples -1..1, sample rate) from PCM WAV bytes (8 / 16 / 24 / 32-bit)."""
    import numpy as np
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            ch, width, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            raw = w.readframes(n)
    except (wave.Error, EOFError) as exc:
        raise SoundError(f"not a PCM WAV file ({exc})")
    if width == 1:
        a = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif width == 2:
        a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        a = (np.where(v >= 1 << 23, v - (1 << 24), v)).astype(np.float32) / float(1 << 23)
    elif width == 4:
        a = np.frombuffer(raw, dtype="<i4").astype(np.float32) / float(1 << 31)
    else:
        raise SoundError(f"unsupported WAV sample width {width}")
    if ch > 1:
        a = a[: len(a) // ch * ch].reshape(-1, ch).mean(axis=1)
    return a, int(sr)


def resample(a, sr: int, to: int = SR):
    import numpy as np
    if sr == to or len(a) == 0:
        return a.astype(np.float32)
    n = int(round(len(a) * to / sr))
    x = np.linspace(0, len(a) - 1, n, dtype=np.float64)
    return np.interp(x, np.arange(len(a)), a).astype(np.float32)


# ── analysis ──────────────────────────────────────────────────────────────

def onset_envelope(a, sr: int = SR):
    """(envelope per hop, low-band envelope, frame rate). Log-magnitude spectral flux, mean-removed."""
    import numpy as np
    a = np.pad(a, (NFFT // 2, max(0, NFFT - len(a)) + NFFT // 2))
    n = 1 + (len(a) - NFFT) // HOP
    idx = np.arange(NFFT)[None, :] + HOP * np.arange(n)[:, None]
    frames = a[idx] * np.hanning(NFFT).astype(np.float32)[None, :]
    mag = np.log1p(np.abs(np.fft.rfft(frames, axis=1)) * 10.0)
    # Before the audio is the track's own floor (each bin's quiet level), so a sound on the first sample rises
    # from it while steady noise does not (prepend=mag[:1] gave frame 0 zero flux: a first beat at t = 0 was
    # never an onset)
    floor = np.percentile(mag, 10, axis=0)[None, :]
    flux = np.maximum(0.0, np.diff(mag, axis=0, prepend=floor))
    full = flux.sum(axis=1)
    low_bins = max(2, int(200 / (sr / NFFT)))
    low = flux[:, :low_bins].sum(axis=1)
    fr = sr / HOP
    win = max(1, int(fr * 0.5))
    kern = np.ones(win, dtype=np.float32) / win

    def peaks(x):
        x = np.maximum(0.0, x - np.convolve(x, kern, mode="same"))
        return x / (x.max() or 1.0)
    env = peaks(full) + peaks(low)
    return env / (env.max() or 1.0), low / (low.max() or 1.0), fr


def tempo(env, fr: float, lo: float = 60.0, hi: float = 200.0, prior: float = 120.0) -> float:
    """BPM: autocorrelation peak (with its double-period echo) weighted by a log-normal prior, sub-lag refined."""
    import numpy as np
    if len(env) < 8 or env.max() <= 0:
        return prior
    g = np.exp(-0.5 * (np.arange(-4, 5) / 1.5) ** 2)
    e = np.convolve(env, g / g.sum(), mode="same")
    e = e - e.mean()
    ac = np.correlate(e, e, mode="full")[len(e) - 1:]
    lags = range(max(2, int(fr * 60 / hi)), min(len(ac) - 2, int(fr * 60 / lo)) + 1)
    best, best_lag = -1e18, None
    for lag in lags:
        w = math.exp(-0.5 * (math.log2(60.0 * fr / lag / prior) / 0.9) ** 2)
        score = (ac[lag] + 0.5 * (ac[2 * lag] if 2 * lag < len(ac) else 0.0)) * w
        if score > best:
            best, best_lag = score, lag
    if best_lag is None:
        return prior
    a, b, c = ac[best_lag - 1], ac[best_lag], ac[best_lag + 1]
    den = a - 2 * b + c
    shift = 0.5 * (a - c) / den if den < 0 else 0.0
    return float(60.0 * fr / (best_lag + max(-0.5, min(0.5, shift))))


def track_beats(env, fr: float, bpm: float, tightness: float = 100.0) -> List[float]:
    """Beat times (s) by dynamic programming over the onset envelope."""
    import numpy as np
    n = len(env)
    if n == 0:
        return []
    period = 60.0 * fr / bpm
    score = env.astype(np.float64).copy()
    back = np.full(n, -1, dtype=np.int64)
    lo, hi = max(1, int(round(period / 2))), max(2, int(round(period * 2)))
    for i in range(lo, n):
        prev = np.arange(max(0, i - hi), i - lo + 1)
        cand = score[prev] - tightness * np.log((i - prev) / period) ** 2
        j = int(np.argmax(cand))
        score[i] += cand[j]
        back[i] = prev[j]
    tail = max(0, n - int(period) - 1)
    i = tail + int(np.argmax(score[tail:]))
    beats = []
    while i >= 0:
        beats.append(i)
        i = int(back[i])
    beats.reverse()
    return [b / fr for b in beats]


def _settle(env, fr: float, beats: List[float], period: float) -> List[float]:
    """Each beat onto the envelope peak within period / 6; weak beats at either end dropped."""
    import numpy as np
    if not beats:
        return []
    w = max(1, int(round(period * fr / 6)))
    out, strength = [], []
    for b in beats:
        i = int(round(b * fr))
        a, z = max(0, i - w), min(len(env), i + w + 1)
        j = a + int(np.argmax(env[a:z])) if z > a else i
        out.append(j / fr)
        strength.append(float(env[j]) if 0 <= j < len(env) else 0.0)
    med = float(np.median(strength)) if strength else 0.0
    lo, hi = 0, len(out)
    while lo < hi and strength[lo] < 0.35 * med:
        lo += 1
    while hi > lo and strength[hi - 1] < 0.35 * med:
        hi -= 1
    return out[lo:hi]


def _extend(env, fr: float, beats: List[float], period: float, onsets: List[float]) -> List[float]:
    """The grid carried back to the first onset and on to the last one: a beat one period before the first (after
    the last) is added while an onset sits within period / 4 of it."""
    if not beats or not onsets:
        return beats
    tol = period / 4.0
    out = list(beats)
    while True:
        want = out[0] - period
        hit = [o for o in onsets if abs(o - want) <= tol]
        if want < -tol or not hit:
            break
        out.insert(0, min(hit, key=lambda o: abs(o - want)))
    end = len(env) / fr
    while True:
        want = out[-1] + period
        hit = [o for o in onsets if abs(o - want) <= tol]
        if want > end + tol or not hit:
            break
        out.append(min(hit, key=lambda o: abs(o - want)))
    return out


def analyse(a, sr: int = SR, *, meter: int = 4, bpm: Optional[float] = None) -> Dict[str, Any]:
    """{tempo, beats, downbeats, onsets, duration, meter} from mono samples."""
    import numpy as np
    if sr != SR:
        a, sr = resample(a, sr), SR
    env, low, fr = onset_envelope(a, sr)
    t = float(bpm) if bpm else tempo(env, fr)
    peaks = []
    thr = 0.3
    for i in range(0, len(env) - 1):
        if env[i] > thr and (i == 0 or env[i] >= env[i - 1]) and env[i] > env[i + 1]:
            if not peaks or (i / fr) - peaks[-1] > 0.08:
                peaks.append(i / fr)
    beats = _extend(env, fr, _settle(env, fr, track_beats(env, fr, t), 60.0 / t), 60.0 / t, peaks)
    meter = max(1, int(meter))
    phase = 0
    if len(beats) >= meter:
        w = max(1, int(round(fr * 0.03)))
        idx = [min(len(low) - 1, int(round(b * fr))) for b in beats]
        lowpk = [float(low[max(0, i - w):i + w + 1].max()) for i in idx]
        phase = int(np.argmax([sum(lowpk[p::meter]) / len(lowpk[p::meter]) for p in range(min(meter, len(idx)))]))
    lag = (NFFT / 4) / sr
    beats, peaks = [b + lag for b in beats], [p + lag for p in peaks]
    downs = beats[phase::meter]
    return {"tempo": round(t, 2), "meter": meter, "beats": [round(b, 3) for b in beats],
            "downbeats": [round(b, 3) for b in downs], "onsets": [round(p, 3) for p in peaks],
            "duration": round(len(a) / sr, 3)}


def markers_of(analysis: Dict[str, Any], *, source: str = "") -> List[Dict[str, Any]]:
    """Beat / downbeat markers from an analysis (onsets kept out: they are many; ask for them by number)."""
    downs = set(analysis.get("downbeats") or [])
    out = []
    for n, t in enumerate(analysis.get("beats") or [], 1):
        m = {"t": t, "kind": "downbeat" if t in downs else "beat", "n": n}
        if source:
            m["source"] = source
        out.append(m)
    return out


# ── cache + files ─────────────────────────────────────────────────────────

def _cache_path(digest: str) -> str:
    from src import constants as C
    return os.path.join(C.SOUND_ANALYSIS_CACHE_DIR, digest[:2], digest + ".json")


def analyse_file(path: str, *, decode=None, meter: int = 4) -> Dict[str, Any]:
    """Cached analysis of an audio file (sha256 of its bytes + meter). WAV is read here; other formats go
    through ``decode(path) -> wav bytes`` (the sandbox's ffmpeg; the app image has none)."""
    from src import constants as C
    size = os.path.getsize(path)
    if size > C.SOUND_ANALYSIS_MAX_BYTES:
        raise SoundError(f"{os.path.basename(path)} is over {C.SOUND_ANALYSIS_MAX_BYTES // (1024 * 1024)} MB")
    with open(path, "rb") as fh:
        data = fh.read()
    digest = hashlib.sha256(data + f"|m{meter}|v{ANALYSIS_VERSION}".encode()).hexdigest()
    cp = _cache_path(digest)
    try:
        with open(cp, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        pass
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        wav = data
    elif decode is not None:
        wav = decode(path)
    else:
        raise SoundError(f"{os.path.basename(path)}: only WAV is read without the sandbox (ffmpeg decodes the "
                         "rest there); give a .wav or set up the sandbox")
    a, sr = decode_wav(wav)
    a = a[: int(sr * C.SOUND_ANALYSIS_MAX_SECONDS)]
    out = analyse(a, sr, meter=meter)
    out["file"] = os.path.basename(path)
    try:
        os.makedirs(os.path.dirname(cp), exist_ok=True)
        with open(cp + ".part", "w", encoding="utf-8") as fh:
            json.dump(out, fh)
        os.replace(cp + ".part", cp)
    except OSError:
        pass
    return out


def decode_command(src: str, out: str, seconds: int) -> str:
    """App-built ffmpeg line (never agent text): any audio / video file -> 22.05 kHz mono WAV."""
    import shlex
    from src import constants as C
    # Local files in a media container only (a playlist / concat list named .mp3 would make ffmpeg open URLs
    # or other files inside the sandbox)
    safe = f"-protocol_whitelist file,pipe -format_whitelist {C.FFMPEG_SAFE_INPUT_FORMATS}"
    return (f"ffmpeg -nostdin -hide_banner -loglevel error -y {safe} -i {shlex.quote(src)} -vn -ac 1 -ar {SR} "
            f"-t {int(seconds)} -f wav {shlex.quote(out)}")


def sandbox_decoder(path: str) -> bytes:
    """Decode through the sandbox's ffmpeg into a hidden file beside the source; read and remove it."""
    import secrets
    from src import constants as C
    from src.gallery.visual_import import _run_coro
    from src.sandbox.remote_shell import remote_target, run_remote, sandbox_path
    name = os.path.basename(path)
    if not remote_target():
        raise SoundError(f"{name}: only WAV is read without the sandbox (ffmpeg decodes other formats there)")
    stage = os.path.join(os.path.dirname(path), f".outis-audio-{secrets.token_hex(4)}.wav")
    rsrc, rdir = sandbox_path(path), sandbox_path(os.path.dirname(path))
    if not rsrc or not rdir:
        raise SoundError(f"{name} is outside the shared workspace, so the sandbox cannot read it")
    try:
        res = _run_coro(run_remote(decode_command(rsrc, f"{rdir}/{os.path.basename(stage)}",
                                                  C.SOUND_ANALYSIS_MAX_SECONDS),
                                   tool="bash", timeout=C.SOUND_DECODE_TIMEOUT_SECONDS, pyenv=False))
        if int(res.get("exit_code") or 0) != 0 or not os.path.isfile(stage):
            raise SoundError(f"ffmpeg could not read {name} in the sandbox "
                             f"({str(res.get('error') or res.get('output') or '')[-200:]})")
        with open(stage, "rb") as fh:
            return fh.read()
    finally:
        try:
            os.remove(stage)
        except OSError:
            pass


# ── references + snapping ─────────────────────────────────────────────────

def is_ref(v: Any) -> bool:
    return isinstance(v, dict) and bool(v) and set(v) <= _REF_ALL and any(k in v for k in REF_KEYS)


_MARKER_KEYS = ("t", "time", "kind", "label", "n", "source")


def clean_markers(raw: Any, path: str = "markers") -> List[Dict[str, Any]]:
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list):
        raise SoundError(f'{path}: a list like [{{"t": 1.5, "kind": "cue", "label": "pounce"}}]')
    out = []
    for i, m in enumerate(raw):
        if isinstance(m, (int, float)) and not isinstance(m, bool):
            m = {"t": m}
        if not isinstance(m, dict):
            raise SoundError(f"{path}[{i}]: {{t, kind, label}}")
        from src.gallery.visuals.words import close as _close
        for k in m:  # An unknown marker key is an error, never dropped
            if k not in _MARKER_KEYS:
                raise SoundError(f"{path}[{i}].{k}: a marker takes {', '.join(_MARKER_KEYS)}"
                                 + _close(str(k), _MARKER_KEYS))
        try:
            t = float(m.get("t", m.get("time")))
        except (TypeError, ValueError):
            raise SoundError(f"{path}[{i}].t: seconds (a number)")
        if t < 0:
            raise SoundError(f"{path}[{i}].t: seconds from 0")
        kind = str(m.get("kind") or "cue").strip().lower()
        if kind not in KINDS:
            raise SoundError(f"{path}[{i}].kind: one of {', '.join(KINDS)}" + _close(kind, KINDS))
        row = {"t": round(max(0.0, t), 4), "kind": kind}
        if m.get("label"):
            row["label"] = str(m["label"]).strip()[:60]
        if m.get("n") is not None:
            row["n"] = int(m["n"])
        if m.get("source"):
            row["source"] = str(m["source"]).strip()[:200]
        out.append(row)
    return sorted(out, key=lambda r: r["t"])


def sfx_markers(tracks: Any) -> List[Dict[str, Any]]:
    """One sfx marker per sound-effect clip (src ``sfx:<name>``) with a plain start, on a video edit list's tracks."""
    out = []
    for tr in tracks or []:
        if not isinstance(tr, dict) or tr.get("auto"):
            continue
        for c in tr.get("clips") or []:
            src = str((c or {}).get("src") or "") if isinstance(c, dict) else ""
            st = c.get("start") if isinstance(c, dict) else None
            if src.startswith("sfx:") and isinstance(st, (int, float)) and not isinstance(st, bool):
                out.append({"t": float(st), "kind": "sfx", "label": src[4:]})
    return out


def collect(fields: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every marker a spec can refer to: its own ``markers`` list + the timeline / music markers in force
    (``MARKERS``: an edit_video clip's timeline, or the beats of the call's ``audio`` file)."""
    own = fields.get("markers") if isinstance(fields, dict) else None
    out = clean_markers(own) if isinstance(own, list) else []
    return sorted(out + list(MARKERS.get() or []), key=lambda m: m["t"])


def _beats(markers: List[Dict[str, Any]]) -> List[float]:
    return [m["t"] for m in markers if m["kind"] in ("beat", "downbeat")]


MARKS_FROM_SCENE = "\"audio\" or a \"markers\" list, not beats[] entries"
MARKS_FROM_TIMELINE = "find_cuts action=beats (the music's beats saved as markers) or the spec's \"markers\" list"


def ref_time(ref: Dict[str, Any], markers: List[Dict[str, Any]], path: str, meter: int = 4,
             source: str = MARKS_FROM_SCENE) -> float:
    """Seconds for a time reference; SoundError naming what exists."""
    off = float(ref.get("offset") or 0.0)
    beats = _beats(markers)
    downs = [m["t"] for m in markers if m["kind"] == "downbeat"]

    def nth(seq: List[float], n: Any, what: str) -> float:
        try:
            k = int(n)
        except (TypeError, ValueError):
            raise SoundError(f"{path}.{what}: a number from 1")
        if not seq:
            raise SoundError(f"{path}: no {what} markers here (a {{\"{what}\": n}} time counts music {what}s from "
                             f"{source}); give one of those, or seconds")
        if not 1 <= k <= len(seq):
            raise SoundError(f"{path}.{what}: {k} is out of range (1 to {len(seq)}: {len(seq)} {what}s)")
        return seq[k - 1]
    if "marker" in ref:
        label = str(ref["marker"]).strip()
        hits = [m["t"] for m in markers if m.get("label") == label]
        if not hits:
            names = sorted({m["label"] for m in markers if m.get("label")})
            raise SoundError(f"{path}.marker: no marker labelled {label!r}"
                             + (f"; labels: {', '.join(names[:20])}" if names else "; no labelled markers"))
        return round(hits[0] + off, 4)
    if "onset" in ref:
        return round(nth([m["t"] for m in markers if m["kind"] == "onset"], ref["onset"], "onset") + off, 4)
    if "bar" in ref:
        bar = nth(downs or beats[::meter], ref["bar"], "bar")
        if "beat" in ref:
            k = int(ref["beat"])
            later = [b for b in beats if b >= bar - 1e-6]
            if not 1 <= k <= len(later):
                raise SoundError(f"{path}.beat: {k} is past the last beat")
            return round(later[k - 1] + off, 4)
        return round(bar + off, 4)
    if "downbeat" in ref:
        return round(nth(downs, ref["downbeat"], "downbeat") + off, 4)
    return round(nth(beats, ref["beat"], "beat") + off, 4)


def resolve_times(spec: Any, markers: List[Dict[str, Any]], path: str = "", source: str = MARKS_FROM_SCENE) -> Any:
    """Copy of ``spec`` with every time reference replaced by seconds."""
    if is_ref(spec):
        return ref_time(spec, markers, path or "t", source=source)
    if isinstance(spec, dict):
        return {k: resolve_times(v, markers, f"{path}.{k}" if path else str(k), source) for k, v in spec.items()}
    if isinstance(spec, list):
        return [resolve_times(v, markers, f"{path}[{i}]", source) for i, v in enumerate(spec)]
    return spec


def has_refs(spec: Any) -> bool:
    """A marker reference anywhere in ``spec``. One walk with a stack, numbers and strings skipped at once (a long
    cutout's keyframe lists made the recursive walk ~0.1 s a call)."""
    stack = [spec]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            if is_ref(v):
                return True
            stack.extend(x for x in v.values() if isinstance(x, (dict, list)))
        elif isinstance(v, list):
            stack.extend(x for x in v if isinstance(x, (dict, list)))
    return False


def nearest(t: float, times: Iterable[float], within: float) -> float:
    best, gap = t, within + 1e-9
    for x in times:
        g = abs(x - t)
        if g <= gap:
            best, gap = x, g
    return best


def snap_times(markers: List[Dict[str, Any]], to: str) -> List[float]:
    if to == "any":
        return [m["t"] for m in markers]
    if to == "beat":
        return _beats(markers)
    if to == "marker":
        return [m["t"] for m in markers if m["kind"] in ("sfx", "cue") or m.get("label")]
    return [m["t"] for m in markers if m["kind"] == to]


def snap_scene(spec: Dict[str, Any], markers: List[Dict[str, Any]], to: str, within: float) -> Tuple[Dict[str, Any], int]:
    """Snap animate key times ([[t, v], ...] / [{t, v}]) and scene keyframes [{t}] onto markers. (spec, moved)."""
    times = snap_times(markers, to)
    moved = [0]
    if not times:
        return spec, 0

    def key_list(keys):
        out = []
        last = [-1e9]

        def snapped(t0: float) -> float:  # Keys keep their order (two never snap onto one time)
            nt = nearest(t0, times, within)
            if nt <= last[0] + 1e-4 < t0:
                nt = t0
            last[0] = max(last[0], nt)
            moved[0] += nt != t0
            return nt
        for k in keys:
            if isinstance(k, list) and k and isinstance(k[0], (int, float)) and not isinstance(k[0], bool):
                out.append([round(snapped(float(k[0])), 4)] + k[1:])
            elif isinstance(k, dict) and isinstance(k.get("t"), (int, float)) and not isinstance(k.get("t"), bool):
                out.append({**k, "t": round(snapped(float(k["t"])), 4)})
            else:
                out.append(k)
        return out

    def walk(el):
        if isinstance(el, list):
            return [walk(x) for x in el]
        if not isinstance(el, dict):
            return el
        out = {}
        for k, v in el.items():
            if k == "animate" and isinstance(v, dict):
                out[k] = {p: key_list(ks) if isinstance(ks, list) else ks for p, ks in v.items()}
            elif k in ("elements", "children", "element", "layers"):
                out[k] = walk(v)
            else:
                out[k] = v
        return out
    spec = dict(spec)
    for key in ("elements", "layers"):
        if key in spec:
            spec[key] = walk(spec[key])
    if isinstance(spec.get("keyframes"), list):
        spec["keyframes"] = key_list(spec["keyframes"])
    return spec, moved[0]


def describe() -> str:
    return ("Sound sync: \"audio\": <music file in the chat folder> detects beats (cached); \"markers\": "
            "[{t, kind beat|downbeat|onset|sfx|cue, label}] or \"video\" (the chat's video timeline markers). "
            "Any time may then be {\"beat\": 8} (1-based), {\"downbeat\": 2}, {\"bar\": 3, \"beat\": 2}, "
            "{\"onset\": 5} or {\"marker\": \"crash\"}, + optional \"offset\" (s). \"snap\": \"beat\" or "
            "{\"to\": beat|downbeat|onset|marker|any, \"within\": 0.15} moves animate keys / keyframes onto the "
            "nearest marker. \"sounds\": [{\"t\": 1.2 or {\"beat\": 4}, \"sfx\": \"pop\", \"volume\": 0.8}] play "
            "when the scene is an edit_video animation clip (find_cuts action=sfx lists the sounds).")
