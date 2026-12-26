"""Lip sync: mouth shapes (visemes) timed from speech.

Viseme set (Preston Blair, the cutout standard): ``VISEMES``. A mouth part set names a drawing per viseme.

Timing sources, best first:
    words with times    TTS word timings (Kokoro tokens) or STT word timestamps (faster-whisper / an
                        OpenAI-style endpoint ``timestamp_granularities=word``) -> phonemes spread over each word.
    text + audio        text-to-phoneme estimate aligned to the audio's voiced stretches (WAV loudness) and length.
    text only           estimate at CUTOUT_LIPSYNC_CHARS_PER_SECOND.
    audio only          loudness drives the jaw (rest / E / A) when there is no text at all.

    phonemes(word) -> [viseme, ...]                 letter rules (English), not a dictionary
    word_times(text, duration, envelope=None, start=0) -> [{word, start, end}]
    visemes(words, *, start=0) -> [[t, viseme], ...]   merged, rests in gaps, shortest hold CUTOUT_LIPSYNC_MIN_VISEME
    from_envelope(env, step, *, start=0) -> [[t, viseme], ...]
    envelope(wav_bytes) -> (values 0-1, step seconds, duration) | None
    track(source, *, start=0) -> {"visemes": [[t, v]], "end": s, "how": "tts|stt|estimate|loudness"}
        source = {text, duration?, audio? (bytes), words? [{word, start, end}]}
    NARRATION: context var {line id: {"visemes", "start", "end", "how"}} (render_video sets it per render), so a
        scene's ``lipsync: "<id>"`` resolves to the real narration line.
"""
from __future__ import annotations

import contextvars
import io
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

VISEMES = ("rest", "A", "E", "O", "U", "MBP", "FV", "L", "WQ", "etc")
VISEME_HELP = ("rest (closed, silence), A (A / I: open wide), E (E: wide, teeth), O (O: round), U (U / OO: small "
               "round), MBP (M B P: lips pressed), FV (F V: lip under teeth), L (L / TH: tongue up), WQ (W / Q: "
               "pucker), etc (C D G K N R S T Y Z: slightly open)")
_ALIASES = {"ai": "A", "a": "A", "i": "A", "e": "E", "o": "O", "u": "U", "oo": "U", "m": "MBP", "b": "MBP",
            "p": "MBP", "mbp": "MBP", "f": "FV", "v": "FV", "fv": "FV", "l": "L", "th": "L", "w": "WQ", "q": "WQ",
            "wq": "WQ", "rest": "rest", "x": "rest", "closed": "rest", "etc": "etc", "cdgknrsthyz": "etc",
            "consonant": "etc"}

NARRATION: contextvars.ContextVar = contextvars.ContextVar("cutout_narration", default=None)

_WEIGHT = {"A": 1.4, "E": 1.2, "O": 1.4, "U": 1.2, "MBP": 0.8, "FV": 0.9, "L": 0.8, "WQ": 1.0, "etc": 0.7,
           "rest": 1.0}
_DIGRAPHS = (("tion", ["etc", "U", "etc"]), ("ough", ["O"]), ("augh", ["A"]), ("igh", ["A"]), ("eigh", ["E"]),
             ("th", ["L"]), ("sh", ["etc"]), ("ch", ["etc"]), ("ph", ["FV"]), ("wh", ["WQ"]), ("qu", ["WQ"]),
             ("ck", ["etc"]), ("ng", ["etc"]), ("oo", ["U"]), ("ou", ["A", "U"]), ("ow", ["O", "U"]),
             ("oa", ["O"]), ("oi", ["O", "E"]), ("oy", ["O", "E"]), ("ee", ["E"]), ("ea", ["E"]), ("ai", ["E"]),
             ("ay", ["E"]), ("ie", ["A"]), ("ue", ["U"]), ("ew", ["U"]), ("au", ["A"]), ("aw", ["A"]))
_SINGLE = {"a": "A", "e": "E", "i": "A", "o": "O", "u": "U", "y": "E", "b": "MBP", "m": "MBP", "p": "MBP",
           "f": "FV", "v": "FV", "l": "L", "w": "WQ", "r": "etc", "c": "etc", "d": "etc", "g": "etc", "h": "",
           "j": "etc", "k": "etc", "n": "etc", "q": "WQ", "s": "etc", "t": "etc", "x": "etc", "z": "etc"}
_DIGITS = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
           "8": "eight", "9": "nine"}


def viseme_name(value: Any) -> Optional[str]:
    """Canonical viseme for a name or alias, else None."""
    s = str(value or "").strip()
    if s in VISEMES:
        return s
    low = re.sub(r"[^a-z]+", "", s.lower())
    if low in _ALIASES:
        return _ALIASES[low]
    for v in VISEMES:
        if v.lower() == low:
            return v
    return None


def phonemes(word: str) -> List[str]:
    if re.fullmatch(_CJK, str(word or "")):
        return ["etc", "A"]
    w = re.sub(r"[^a-z0-9']", "", str(word or "").lower()).replace("'", "")
    if w.isdigit():
        w = "".join(_DIGITS[c] for c in w)
    out: List[str] = []
    i = 0
    while i < len(w):
        for dg, vs in _DIGRAPHS:
            if w.startswith(dg, i):
                out += vs
                i += len(dg)
                break
        else:
            c = w[i]
            if c.isdigit():
                out += phonemes(_DIGITS[c])
            elif c == "e" and i == len(w) - 1 and len(w) > 3:
                pass
            else:
                v = _SINGLE.get(c, "")
                if v:
                    out.append(v)
            i += 1
    collapsed: List[str] = []
    for v in out:
        if not collapsed or collapsed[-1] != v:
            collapsed.append(v)
    return collapsed or ["etc"]


_CJK = "[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]"
_WORD = rf"{_CJK}|(?:(?!{_CJK})[\w'])+"


def _words(text: str) -> List[str]:
    return [w for w in re.findall(_WORD, str(text or "")) if w]


def _cjk(word: str) -> bool:
    return bool(re.fullmatch(_CJK, word))


def _syllables(word: str) -> float:
    vs = [p for p in phonemes(word) if p in ("A", "E", "O", "U")]
    return max(1.0, len(vs)) + 0.15 * len(word)


def _pauses(text: str) -> List[float]:
    """Extra pause weight after each word (punctuation)."""
    out: List[float] = []
    for m in re.finditer(rf"({_WORD})([^\w']*)", str(text or "")):
        tail = m.group(2)
        out.append(1.2 if re.search(r"[.!?。！？]", tail) else 0.6 if re.search(r"[,;:，、；：]", tail) else 0.0)
    return out


def voiced_spans(env: Sequence[float], step: float, *, silence: Optional[float] = None,
                 min_gap: float = 0.15) -> List[Tuple[float, float]]:
    from src.constants import CUTOUT_LIPSYNC_SILENCE
    thr = CUTOUT_LIPSYNC_SILENCE if silence is None else silence
    spans: List[Tuple[float, float]] = []
    start = None
    for i, v in enumerate(env):
        if v >= thr and start is None:
            start = i
        elif v < thr and start is not None:
            spans.append((start * step, i * step))
            start = None
    if start is not None:
        spans.append((start * step, len(env) * step))
    merged: List[Tuple[float, float]] = []
    for a, b in spans:
        if merged and a - merged[-1][1] < min_gap:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return [(a, b) for a, b in merged if b - a >= 0.04]


def word_times(text: str, duration: Optional[float] = None, envelope: Optional[Tuple[Sequence[float], float]] = None,
               start: float = 0.0) -> List[Dict[str, Any]]:
    """Estimated word spans: weights by syllables + punctuation pauses, laid over the voiced audio when known."""
    from src.constants import CUTOUT_LIPSYNC_CHARS_PER_SECOND
    ws = _words(text)
    if not ws:
        return []
    weights = [_syllables(w) for w in ws]
    pauses = _pauses(text)[:len(ws)] + [0.0] * max(0, len(ws) - len(_pauses(text)))
    if duration is None or duration <= 0:
        from src.constants import CUTOUT_LIPSYNC_CJK_PER_SECOND
        cjk = sum(1 for w in ws if _cjk(w))
        latin = " ".join(w for w in ws if not _cjk(w))
        duration = max(0.4, len(latin) / CUTOUT_LIPSYNC_CHARS_PER_SECOND + cjk / CUTOUT_LIPSYNC_CJK_PER_SECOND
                       + sum(pauses) * 0.15)
    spans = voiced_spans(*envelope) if envelope else []
    if not spans:
        spans = [(0.0, float(duration))]
    voiced = sum(b - a for a, b in spans) or float(duration)
    total_w = sum(weights) + sum(pauses[:-1])

    def at(frac: float) -> float:
        want = frac * voiced
        for a, b in spans:
            if want <= b - a:
                return a + want
            want -= b - a
        return spans[-1][1]
    out: List[Dict[str, Any]] = []
    acc = 0.0
    for i, w in enumerate(ws):
        s = at(acc / total_w)
        acc += weights[i]
        e = at(acc / total_w)
        out.append({"word": w, "start": round(start + s, 3), "end": round(start + e, 3)})
        if i < len(ws) - 1:
            acc += pauses[i]
    return out


def visemes(words: Sequence[Dict[str, Any]], *, start: float = 0.0) -> List[List[Any]]:
    """[[t, viseme], ...] from timed words; rest in gaps; holds shorter than the minimum merged."""
    from src.constants import CUTOUT_LIPSYNC_GAP_REST, CUTOUT_LIPSYNC_MIN_VISEME
    keys: List[List[Any]] = []
    prev_end: Optional[float] = None
    for w in words:
        try:
            ws, we = float(w["start"]) + start, float(w["end"]) + start
        except (KeyError, TypeError, ValueError):
            continue
        if we <= ws:
            continue
        if prev_end is not None and ws - prev_end > CUTOUT_LIPSYNC_GAP_REST:
            keys.append([round(prev_end, 3), "rest"])
        ps = phonemes(str(w.get("word") or ""))
        tot = sum(_WEIGHT[p] for p in ps)
        t = ws
        for p in ps:
            keys.append([round(t, 3), p])
            t += (we - ws) * _WEIGHT[p] / tot
        prev_end = we
    if prev_end is not None:
        keys.append([round(prev_end, 3), "rest"])
    return _tidy(keys, CUTOUT_LIPSYNC_MIN_VISEME)


def _tidy(keys: List[List[Any]], min_hold: float) -> List[List[Any]]:
    """Sorted, repeats collapsed, shapes held under ``min_hold`` dropped (the shape before keeps the time);
    starts closed."""
    keys = sorted(keys, key=lambda k: k[0])
    out: List[List[Any]] = []
    for k in keys:
        if out and out[-1][1] == k[1]:
            continue
        if out and k[0] - out[-1][0] < min_hold and out[-1][1] != "rest" and len(out) > 1:
            out.pop()
            if out and out[-1][1] == k[1]:
                continue
        out.append(list(k))
    if out and out[0][1] != "rest" and out[0][0] > 0:
        out.insert(0, [0.0, "rest"])
    return out


def from_envelope(env: Sequence[float], step: float, *, start: float = 0.0) -> List[List[Any]]:
    """Jaw flap from loudness: rest / etc / E / A by level."""
    from src.constants import CUTOUT_LIPSYNC_MIN_VISEME, CUTOUT_LIPSYNC_SILENCE
    keys: List[List[Any]] = []
    for i, v in enumerate(env):
        vis = "rest" if v < CUTOUT_LIPSYNC_SILENCE else "etc" if v < 0.3 else "E" if v < 0.6 else "A"
        keys.append([round(start + i * step, 3), vis])
    keys.append([round(start + len(env) * step, 3), "rest"])
    out = _tidy(keys, CUTOUT_LIPSYNC_MIN_VISEME)
    if out and out[-1][1] != "rest":
        out.append([round(start + len(env) * step, 3), "rest"])
    return out


def envelope(data: bytes) -> Optional[Tuple[List[float], float, float]]:
    """(loudness per window 0-1, window seconds, duration) of a PCM WAV; None for anything else."""
    import array
    import wave
    from src.constants import CUTOUT_LIPSYNC_ENVELOPE_STEP, CUTOUT_LIPSYNC_MAX_SECONDS
    if not data or data[:4] != b"RIFF":
        return None
    try:
        with wave.open(io.BytesIO(data)) as w:
            rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
            frames = min(w.getnframes(), int(rate * CUTOUT_LIPSYNC_MAX_SECONDS))
            raw = w.readframes(frames)
    except Exception:
        return None
    if width != 2 or rate <= 0:
        return None
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) // 2 * 2])
    if ch > 1:
        samples = array.array("h", samples[::ch])
    step = CUTOUT_LIPSYNC_ENVELOPE_STEP
    win = max(1, int(rate * step))
    vals: List[float] = []
    for i in range(0, len(samples), win):
        chunk = samples[i:i + win]
        if not chunk:
            break
        vals.append(math.sqrt(sum(s * s for s in chunk) / len(chunk)))
    peak = max(vals) if vals else 0.0
    if peak <= 0:
        return [0.0] * len(vals), step, len(samples) / rate
    sm = [(vals[max(0, i - 1)] + 2 * vals[i] + vals[min(len(vals) - 1, i + 1)]) / 4 for i in range(len(vals))]
    return [round(v / peak, 4) for v in sm], step, len(samples) / rate


def track(source: Dict[str, Any], *, start: float = 0.0) -> Dict[str, Any]:
    """Viseme keys for one spoken line. ``source``: {text?, words?, audio? (bytes), duration?, how?}."""
    text = str(source.get("text") or "")
    words = source.get("words")
    audio = source.get("audio")
    env = envelope(audio) if isinstance(audio, (bytes, bytearray)) else None
    duration = source.get("duration")
    if duration is None and env:
        duration = env[2]
    if words:
        vis = visemes(words, start=start)
        how = source.get("how") or "words"
    elif text:
        wt = word_times(text, duration, (env[0], env[1]) if env else None, start=start)
        vis = visemes(wt)
        how = "estimate+audio" if env else "estimate"
    elif env:
        vis = from_envelope(env[0], env[1], start=start)
        how = "loudness"
    else:
        vis, how = [], "none"
    end = max([float(k[0]) for k in vis], default=start)
    if duration:
        end = max(end, start + float(duration))
    return {"visemes": vis, "end": round(end, 3), "how": how}


# ── speech services (TTS / STT word timings) ──────────────────────────────

def narration_track(text: str, *, voice: Optional[str] = None, start: float = 0.0) -> Dict[str, Any]:
    """Speak ``text`` with the server TTS (cached) and time visemes from its word timings or its audio.
    Without server TTS: text estimate."""
    try:
        from src.speech.tts.service import get_tts_service
        svc = get_tts_service()
        if svc.available:
            res = svc.synthesize_timed(text, voice=voice)
            if res and res.get("audio"):
                return track({"text": text, "audio": res["audio"], "words": res.get("words"),
                              "how": "tts"}, start=start)
    except Exception:
        pass
    return track({"text": text}, start=start)


def audio_track(data: bytes, *, text: Optional[str] = None, filename: Optional[str] = None,
                start: float = 0.0) -> Dict[str, Any]:
    """Visemes for uploaded audio: STT word timings when speech to text is on, else text estimate / loudness."""
    words = None
    try:
        from src.speech.stt.service import get_stt_service
        svc = get_stt_service()
        if svc.available:
            words = svc.transcribe_words(data, filename=filename)
    except Exception:
        words = None
    if words:
        return track({"words": words, "audio": data, "how": "stt"}, start=start)
    return track({"text": text or "", "audio": data}, start=start)
